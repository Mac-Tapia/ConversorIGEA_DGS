"""Spec 114, RF-116 (T50): recompensa vectorial, valor presente, frente de Pareto y escalarización. Datos sintéticos."""
from __future__ import annotations

import ast
from pathlib import Path

import pytest

from convertersmartgrid.dominio import recompensa_vectorial as rv
from convertersmartgrid.dominio.metodologia_entregables import factor_valor_presente
from convertersmartgrid.dominio.util import frc

TASA = 0.12
PRECIOS = rv.Precios('USD', energia_perdidas_mwh=50.0, ens_mwh=300.0)
ANIOS = range(2026, 2037)


def _obra(nombre, anio, capex, oym, moneda='USD', cadena='escalera', origen=''):
    return rv.ObraCosteada(nombre, anio, capex, oym, moneda, cadena, origen)


def _ops(**por_anio):
    """La operación de los 11 años del horizonte, cada año declarado; ``por_anio`` cambia los que se nombran."""
    return [por_anio.get(f'a{a}') or rv.OperacionAnual(a) for a in ANIOS]


def _r(obras=(), operacion=None, precios=PRECIOS, **kw):
    base = {'fuente_costos': 'escalera', 'tasa': TASA, 'anio_base': 2026}
    base.update(kw)
    return rv.recompensa(list(obras), _ops() if operacion is None else list(operacion), precios, **base)


def _valorado(elemento, costo, moneda, codigo='CELDA60', modulo='Celda de línea 60 kV'):
    """La forma de un valorado de ``costos_fuentes.valorar_obra``: ``elemento`` es la obra y ``nombre`` el módulo."""
    return {'elemento': elemento, 'ambito': 'transmision', 'codigo': codigo, 'cantidad': 1.0, 'unidad': 'u',
            'costo_unitario': costo, 'costo': costo, 'moneda': moneda, 'fuente': 'resolución sintética',
            'factor': 1.0, 'nombre': modulo}


def test_114_rf116_cuatro_componentes_por_anio():
    """114:RF-116: cada año trae obras (CAPEX + O&M), pérdidas y ENS valorizadas, y violaciones."""
    obra = _obra('banco 1', 2027, 1000.0, 20.0)
    op = _ops(a2026=rv.OperacionAnual(2026, perdidas_mwh=10.0, ens_mwh=1.0, violaciones=3),
              a2028=rv.OperacionAnual(2028, perdidas_mwh=8.0, violaciones=0))
    r = _r([obra], op)
    assert [a.anio for a in r.anuales] == list(ANIOS)
    a26, a27, a28 = r.anuales[:3]
    assert a26.vector() == {'obras': 0.0, 'perdidas': 500.0, 'ens': 300.0, 'violaciones': 3.0}
    assert a27.capex == 1000.0 and a27.oym == 0.0
    assert a28.oym == 20.0 and a28.perdidas == 400.0
    assert set(r.valor_presente) == set(rv.COMPONENTES)
    assert r.a_dict()['obras'][0]['nombre'] == 'banco 1'


def test_114_rf116_anio_sin_flujo_es_un_dato_que_falta():
    """114:RF-116: un año del horizonte sin su flujo no se toma como cero: CostoFaltante dice qué años faltan."""
    solo_2026 = [rv.OperacionAnual(2026, perdidas_mwh=10.0)]
    with pytest.raises(rv.CostoFaltante) as e:
        _r(operacion=solo_2026)
    assert 'flujo (pérdidas, ENS y violaciones) del año 2027' in str(e.value)
    assert len(e.value.faltan) == 10
    # la operación de un año fuera del horizonte no suple un año que falta dentro
    with pytest.raises(rv.CostoFaltante, match='año 2036'):
        _r(operacion=[o for o in _ops() if o.anio != 2036] + [rv.OperacionAnual(2040)])


def test_114_rf116_vp_igual_que_la_metodologia_del_pit():
    """114:RF-116: una obra del año 0 vale en VP a 10 años lo mismo que con factor_valor_presente (114:RF-73)."""
    obra = _obra('terna', 2026, 1000.0, 1000.0 * 2.0 / 100)
    r = _r([obra])
    assert r.valor_presente['obras'] == pytest.approx(1000.0 * factor_valor_presente(TASA, 10, 2.0), rel=1e-12)


def test_114_rf116_descuento_por_anio_y_violaciones_sin_descontar():
    """114:RF-116: el dinero se descuenta a la tasa dada; las violaciones se suman tal cual."""
    op = [rv.OperacionAnual(a, perdidas_mwh=1.0, violaciones=1) for a in ANIOS]
    r = _r(operacion=op)
    esperado = sum(50.0 / (1 + TASA) ** t for t in range(11))
    assert r.valor_presente['perdidas'] == pytest.approx(esperado, rel=1e-12)
    assert r.valor_presente['violaciones'] == 11.0
    assert _r(operacion=op, tasa=0.08).valor_presente['perdidas'] > r.valor_presente['perdidas']


def test_114_rf116_anualidad_con_el_frc_del_conversor():
    """114:RF-116: en modo anualidad el CAPEX se reparte con util.frc y solo dentro del horizonte."""
    obra = _obra('sección', 2026, 1000.0, 0.0)
    r = _r([obra], modo_capex='anualidad', vida_util_anios=30)
    assert r.anuales[0].capex == 0.0
    assert r.anuales[1].capex == pytest.approx(1000.0 * frc(TASA, 30))
    with pytest.raises(rv.CostoFaltante, match='vida útil'):
        _r([obra], modo_capex='anualidad')
    with pytest.raises(rv.RecompensaError, match='vida útil imposible'):
        _r([obra], modo_capex='anualidad', vida_util_anios=0)


def test_114_rf116_anualidades_solo_en_la_vida_util():
    """114:RF-116: una obra de 5 años paga 5 anualidades (VP = su inversión), y una heredada ya amortizada, ninguna."""
    r = _r([_obra('banco', 2026, 1000.0, 0.0)], modo_capex='anualidad', vida_util_anios=5)
    assert [a.capex > 0 for a in r.anuales] == [False] + [True] * 5 + [False] * 5
    assert r.valor_presente['obras'] == pytest.approx(1000.0, rel=1e-12)
    vieja = _r([_obra('heredada', 2015, 1000.0, 0.0)], modo_capex='anualidad', vida_util_anios=10)
    assert vieja.valor_presente['obras'] == 0.0
    a_medias = _r([_obra('heredada', 2020, 1000.0, 0.0)], modo_capex='anualidad', vida_util_anios=10)
    assert [a.anio for a in a_medias.anuales if a.capex > 0] == [2026, 2027, 2028, 2029, 2030]


def test_114_rf116_costo_que_falta_dice_cual():
    """114:RF-116: sin un costo no se inventa: el error dice cuál falta, todos a la vez."""
    obras = [_obra('regulador A', 2028, None, 5.0), _obra('banco B', 2027, 10.0, None)]
    op = _ops(a2026=rv.OperacionAnual(2026, perdidas_mwh=5.0, ens_mwh=2.0))
    with pytest.raises(rv.CostoFaltante) as e:
        _r(obras, op, precios=rv.Precios('USD'))
    texto = str(e.value)
    for trozo in ('CAPEX de la obra «regulador A»', 'O&M de la obra «banco B»', 'energía de pérdidas',
                  'energía no suministrada'):
        assert trozo in texto
    assert len(e.value.faltan) == 4
    # sin energía que valorizar, el precio que falta no hace falta
    sin_energia = _ops(a2026=rv.OperacionAnual(2026, violaciones=1))
    assert _r(operacion=sin_energia, precios=rv.Precios('USD')).valor_presente['perdidas'] == 0.0


@pytest.mark.parametrize('precios, trozo', [
    (rv.Precios('USD', energia_perdidas_mwh=50.0, ens_mwh=-300.0), 'no suministrada imposible: -300'),
    (rv.Precios('USD', energia_perdidas_mwh=float('nan'), ens_mwh=300.0), 'pérdidas imposible'),
    (rv.Precios('USD', energia_perdidas_mwh=float('inf')), 'pérdidas imposible'),
])
def test_114_rf116_precio_negativo_o_no_finito_es_error(precios, trozo):
    """114:RF-116: un precio negativo o no finito haría que la ENS o las pérdidas premiaran: es error."""
    with pytest.raises(rv.RecompensaError, match=trozo):
        _r(operacion=_ops(a2026=rv.OperacionAnual(2026, ens_mwh=10.0, perdidas_mwh=1.0)), precios=precios)


def test_114_rf116_obras_desde_la_escalera_y_desde_el_sicodi():
    """114:RF-116: la obra se costea con la cadena de la escalera o con los módulos SICODI; lo que falta se nombra."""
    costos = {'cambio_seccion': {'costo_unitario': 40.0, 'unidad': 'km', 'origen': 'capex'}}
    o = rv.obra_de_la_escalera('sección X', 'cambio_seccion', 2.5, costos, 2027, 3.0, moneda='USD')
    assert (o.capex, o.oym_anual, o.origen, o.moneda, o.cadena) == (100.0, 3.0, 'capex', 'USD', 'escalera')
    with pytest.raises(rv.CostoFaltante, match='nueva_terna'):
        rv.obra_de_la_escalera('terna Y', 'nueva_terna', 1.0, costos, 2027, 3.0, moneda='USD')
    with pytest.raises(rv.CostoFaltante, match='COyM'):
        rv.obra_de_la_escalera('sección X', 'cambio_seccion', 1.0, costos, 2027, None, moneda='USD')
    # forma real de valorar_obra: el nombre de la obra es «elemento», no el «nombre» del módulo del catálogo
    costeo = {'valorados': [_valorado('celda SET A', 200.0, 'USD'), _valorado('celda SET B', 200.0, 'USD')],
              'sin_costo': []}
    a, b = rv.obras_de_los_modulos(costeo, 2026, 1.5)
    assert (a.nombre, b.nombre) == ('celda SET A', 'celda SET B')
    assert (a.capex, a.oym_anual, a.cadena, a.moneda) == (200.0, 3.0, 'sicodi', 'USD')
    assert 'CELDA60' in a.origen
    with pytest.raises(rv.CostoFaltante, match='celda SET C.*sin módulo'):
        rv.obras_de_los_modulos({'valorados': [], 'sin_costo': [
            {'elemento': 'celda SET C', 'codigo': 'X', 'motivo': 'clase sin módulo'}]}, 2026, 1.5)


def test_114_rf116_costo_por_confirmar_no_entra_sin_admitirlo():
    """114:RF-116: un costo de referencia o deducido («por confirmar», 042:RF-54) es un costo que falta; si quien
    llama lo admite, entra con su origen y la recompensa y el frente guardado lo listan."""
    costos = {'cambio_tension': {'costo_unitario': 40000.0, 'unidad': 'km', 'origen': 'referencia, por confirmar'},
              'nueva_terna': {'costo_unitario': 60000.0, 'unidad': 'km',
                              'origen': 'deducido del km del cambio de nivel por 1.5, por confirmar'}}
    with pytest.raises(rv.CostoFaltante, match='referencia o deducido'):
        rv.obra_de_la_escalera('nivel', 'cambio_tension', 10, costos, 2027, 3.0, moneda='USD')
    o = rv.obra_de_la_escalera('terna', 'nueva_terna', 2, costos, 2027, 3.0, moneda='USD',
                               admitir_por_confirmar=True)
    assert o.por_confirmar and o.capex == 120000.0
    r = _r([o])
    assert r.costos_por_confirmar == ('obra «terna» (2027): deducido del km del cambio de nivel por 1.5, por confirmar',)
    guardado = rv.frente_para_la_politica({'x': r})
    assert guardado['recompensas']['x']['costos_por_confirmar'] == list(r.costos_por_confirmar)
    assert guardado['recompensas']['x']['obras'][0]['origen'].endswith('por confirmar')


def test_114_rf116_no_mezcla_monedas_ni_cadenas_en_una_recompensa():
    """114:RF-116: una obra en otra moneda (sin tipo de cambio declarado) o de la otra cadena de costos es error."""
    costeo = {'valorados': [_valorado('celda D', 100.0, 'USD'), _valorado('red E', 300000.0, 'PEN')], 'sin_costo': []}
    obras = rv.obras_de_los_modulos(costeo, 2027, 3.0)
    assert [o.moneda for o in obras] == ['USD', 'PEN']
    with pytest.raises(rv.RecompensaError, match='tipo de cambio'):
        _r(obras, fuente_costos='sicodi')
    escalera = rv.obra_de_la_escalera('sección', 'cambio_seccion', 1.0,
                                      {'cambio_seccion': {'costo_unitario': 40.0, 'origen': 'capex'}}, 2027, 3.0,
                                      moneda='USD')
    with pytest.raises(rv.RecompensaError, match='no se mezclan'):
        _r([escalera, obras[0]], fuente_costos='escalera')
    with pytest.raises(rv.CostoFaltante, match='moneda del módulo'):
        rv.obras_de_los_modulos({'valorados': [{**_valorado('celda F', 1.0, 'USD'), 'moneda': ''}],
                                 'sin_costo': []}, 2027, 3.0)


def test_114_rf116_frente_de_pareto_no_mezcla_cadenas():
    """114:RF-116: el frente guarda las no dominadas y rechaza mezclar escalera y SICODI."""
    def alt(capex, perd, viol, fuente='escalera'):
        return _r([_obra('o', 2026, capex, 0.0, cadena=fuente)],
                  _ops(a2026=rv.OperacionAnual(2026, perdidas_mwh=perd, violaciones=viol)), fuente_costos=fuente)
    cand = {'a': alt(100, 10, 0), 'b': alt(50, 20, 0), 'c': alt(120, 12, 0), 'd': alt(10, 5, 2)}
    assert rv.frente_de_pareto(cand) == ['a', 'b', 'd']
    assert rv.domina(cand['a'].valor_presente, cand['c'].valor_presente)
    with pytest.raises(rv.RecompensaError, match='bases distintas'):
        rv.frente_de_pareto({**cand, 'e': alt(1, 1, 0, fuente='sicodi')})
    guardado = rv.frente_para_la_politica(cand)
    assert guardado['frente'] == ['a', 'b', 'd'] and len(guardado['huella']) == 64
    assert rv.frente_para_la_politica(dict(reversed(list(cand.items()))))['huella'] == guardado['huella']


def test_114_rf116_escalarizacion_con_pesos():
    """114:RF-116: la recompensa escalar es −Σ peso × componente; todos los pesos, ninguno negativo."""
    v = {'obras': 100.0, 'perdidas': 10.0, 'ens': 5.0, 'violaciones': 2.0}
    pesos = {'obras': 1.0, 'perdidas': 2.0, 'ens': 1.0, 'violaciones': 1000.0}
    assert rv.recompensa_escalar(v, pesos) == -(100 + 20 + 5 + 2000)
    with pytest.raises(rv.RecompensaError, match='violaciones'):
        rv.recompensa_escalar(v, {k: 1.0 for k in ('obras', 'perdidas', 'ens')})
    with pytest.raises(rv.RecompensaError, match='negativos'):
        rv.recompensa_escalar(v, {**pesos, 'ens': -1.0})


def test_114_rf116_entradas_imposibles_y_horizonte():
    """114:RF-116: cadena desconocida, tasa imposible o año repetido son error; lo de fuera del horizonte se lista."""
    with pytest.raises(rv.RecompensaError, match='cadena'):
        _r(fuente_costos='otra')
    with pytest.raises(rv.RecompensaError, match='tasa'):
        _r(tasa=-1.0)
    with pytest.raises(rv.RecompensaError, match='dos veces'):
        _r(operacion=_ops() + [rv.OperacionAnual(2026)])
    with pytest.raises(rv.RecompensaError, match='ENS del año 2026 imposibles'):
        _r(operacion=_ops(a2026=rv.OperacionAnual(2026, ens_mwh=float('nan'))))
    r = _r([_obra('tarde', 2040, 5.0, 1.0)], _ops() + [rv.OperacionAnual(2045, perdidas_mwh=1.0)])
    assert r.valor_presente['obras'] == 0.0 and len(r.fuera_del_horizonte) == 2


def test_114_rf116_determinista_y_dominio_puro():
    """114:RF-116: la misma entrada da la misma recompensa, y el módulo no importa de aplicación ni de adaptadores."""
    obras = [_obra('b', 2027, 7.0, 0.1), _obra('a', 2027, 3.0, 0.2)]
    op = [rv.OperacionAnual(a, perdidas_mwh=a - 2026, ens_mwh=0.5, violaciones=a % 2) for a in ANIOS]
    assert _r(obras, op).a_dict() == _r(list(reversed(obras)), list(reversed(op))).a_dict()
    fuente = Path(rv.__file__).read_text(encoding='utf-8')
    modulos = [n.module or '' for n in ast.walk(ast.parse(fuente)) if isinstance(n, ast.ImportFrom)]
    assert not any('aplicacion' in m or 'adaptadores' in m for m in modulos)

"""Spec 082 (RF-124): la clase de cada medida de DIgSILENT en la concordancia del oráculo (Pisco, 2026-12-12)."""
from __future__ import annotations

from convertersmartgrid.dominio import concordancia_oraculo as co
from convertersmartgrid.dominio import modelo_obras as mo
from convertersmartgrid.dominio import reglas_conversor as rc
from convertersmartgrid.presentacion.web import services
from test_oraculo_precision_087 import _tanda_medida

#: Medidas con la forma de la tabla de la escalera (nombres inventados).
#: Medidas con la forma de ``medidas_por_variante.jsonl`` de la escalera (nombres inventados).
NO_APLICADA = {'error': 'no aplicada: Obra_seccionX quedó inactiva en «Con proyecto»', 'motivos': [], 'maxima': False}
SIN_TENSION = {'error': None, 'maxima': False, 'motivos': ['la carga nueva en NODE_T_X queda a ? p.u.'],
               'u_cargas': {'NODE_T_X': None, 'NODE_T_Y': 0.98}}
CREACION = {'error': "no se pudo crear la obra: 'NoneType' object has no attribute 'aUsage'", 'motivos': []}
CUMPLE = {'error': None, 'maxima': True, 'motivos': [], 'u_cargas': {'NODE_T_X': 0.99}}
NO_CUMPLE = {'error': None, 'maxima': False, 'motivos': ['B1 sale de los límites: 0.96 → 0.93 p.u.'],
             'u_cargas': {'NODE_T_X': 0.93}}


def test_082_rf124_no_aplicada_y_sin_tension_son_etiquetas_negativas_del_oraculo():
    """082:RF-124 — en la concordancia, «no aplicada» y «carga nueva sin tensión» cuentan como rechazo de DIgSILENT
    (falso factible si el oráculo la aprobó); un error al crear la obra no entra; las filas de antes no cambian."""
    def f(medida, oraculo=1.0):
        return {'sistema': 'S', 'grupo': 'A1', 'rasgos': {'oraculo_cumple': oraculo}, 'medida': medida}

    filas = [co.fila(f(m)) for m in (NO_APLICADA, SIN_TENSION, CUMPLE, NO_CUMPLE)]
    assert [x['digsilent'] for x in filas] == [False, False, True, False]
    assert [x['clase'] for x in filas] == ['no_aplicada', 'carga_nueva_sin_tension', 'cumple', 'no_cumple']
    assert co.fila(f(CREACION)) is None
    vieja = co.fila({'sistema': 'S', 'grupo': 'A1', 'rasgos': {'oraculo_cumple': 1.0}, 'cumple': True})
    assert 'clase' not in vieja and vieja['digsilent'] is True
    r = co.concordancia(filas)
    assert r['falsos_factibles'] == 3 and r['por_clase'] == {'carga_nueva_sin_tension': 1, 'cumple': 1,
                                                             'no_aplicada': 1, 'no_cumple': 1}
    assert 'por_clase' not in co.concordancia([vieja])


def test_082_rf124_la_web_las_guarda_aparte_y_solo_las_lee_la_concordancia(tmp_path):
    """082:RF-124, 087:RF-63 — la variante no aplicada y la de la carga sin tensión no van a lo medido, que aprende el
    modelo de obras, sino a su fichero con su clase; la que no se pudo crear, a ninguno; la concordancia lee los dos."""
    fila, tanda, e = _tanda_medida()
    nombres = [t['nombre'] for t in fila['tabla'] if t['nombre'] in {v.nombre for v in tanda} and not t.get('no_aplicada')]
    antes = services._variantes_medidas('P', 'F1', fila, tanda, e)
    primera = next(t for t in fila['tabla'] if t['nombre'] == nombres[0])
    for medida, clase in ((NO_APLICADA, 'no_aplicada'), (SIN_TENSION, 'carga_nueva_sin_tension'), (CREACION, None)):
        otra = {**fila, 'tabla': [{**primera, 'factible': False, 'no_aplicada': None, **medida}
                                  if t['nombre'] == primera['nombre'] else t for t in fila['tabla']]}
        aparte: list = []
        medidas = services._variantes_medidas('P', 'F1', otra, tanda, e, sin_juicio=aparte)
        assert len(medidas) < len(antes) and all('clase' not in f for f in medidas)
        assert clase in [f['clase'] for f in aparte] if clase else all(f['clase'] != 'error_de_creacion' for f in aparte)
    mo.anadir(tmp_path / 'variantes_medidas.jsonl', antes)
    solo = co.congelar(co.leer_medidas(tmp_path))
    mo.anadir(tmp_path / co.FICHERO_SIN_JUICIO, [{**antes[0], 'cumple': False, 'clase': 'no_aplicada'}])
    for ruta in (tmp_path, tmp_path / 'variantes_medidas.jsonl'):
        r = co.concordancia(co.congelar(co.leer_medidas(ruta))['filas'])
        assert r['por_clase'] == {'no_aplicada': 1}
    assert len(mo.leer(tmp_path / 'variantes_medidas.jsonl')) == len(antes) and solo['filas']
    assert rc.clase_de_medida({'no_aplicada': 'no cambia nada', 'error': 'x'}) == 'no_aplicada'

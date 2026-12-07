"""082:RF-47 a RF-55 — el examen de la PINN por familia, más allá del error medio, y su intervalo conforme por familias.

Investigación del 2026-12-06 (P10 y P5): el candidato s13 mejoraba a la física en el error medio de cada familia, pero la
puerta no miraba la cola (percentil 95 y máximo de |ΔV|) ni la barra de tensión mínima, que es la que decide la norma; y
la cobertura del 90 % salía de las barras de 4 familias de calibración, cuando la unidad intercambiable es la familia.

Sin GPU: los modelos son dobles que dan errores conocidos sobre redes sintéticas de tamaño sorteado.
"""
from __future__ import annotations

import random
import re
from dataclasses import asdict

import numpy as np
import pytest

from apoyo import contrato_fisico
from convertersmartgrid.adaptadores.digital_twin import oraculo as orc
from convertersmartgrid.aplicacion.evaluacion_modelos import PoliticaDeError, evaluar_candidato, huella

SEMILLA = random.randrange(1_000_000)


def _red(prefijo: str, n: int, demanda: float = 0.05) -> tuple[dict, dict]:
    nodos = {f'{prefijo}{i}': {'kv': 10.0, 'p_mw': 0.0 if i == 0 else demanda, 'q_mvar': 0.0,
                               'fuente': i == 0, 'v_pu': 1.0 if i == 0 else None} for i in range(n)}
    ramas = [{'id': f'{prefijo}L{i}', 'desde': f'{prefijo}{i}', 'hasta': f'{prefijo}{i + 1}', 'cerrada': True,
              'r_ohm': 0.3, 'x_ohm': 0.2, 'inom_ka': 0.2} for i in range(n - 1)]
    tensiones = {f'{prefijo}{i}': 1.0 - 0.002 * i for i in range(n)}
    return {'nodos': nodos, 'ramas': ramas, 'version': orc.VERSION_GRAFO, **contrato_fisico()}, tensiones


def _muestra(prefijo: str, familia: str, n: int, demanda: float = 0.05) -> orc.Muestra:
    grafo, tensiones = _red(prefijo, n, demanda)
    return orc.muestra(grafo, tensiones, familia)


def _indice(nodo: str) -> int:
    return int(re.search(r'[0-9]+$', nodo).group())


def _clave(m) -> tuple[str, float]:
    """Red y demanda de un episodio, también en el grafo que se rehace para predecir (que no lleva la familia)."""
    return re.sub(r'[0-9]+$', '', m.ids[0]), round(float(m.s_carga.real.sum()), 9)


class _Fijo:
    """Da la tensión de DIgSILENT más un error por barra que decide la prueba; dispersión y residuo fijos."""

    def __init__(self, errores, sigma: float = 0.01):
        self.errores, self.sigma = errores, sigma
        self.cuantil, self.cfg = None, orc.Entrenamiento()

    def predecir(self, grafo):
        m = orc.muestra(grafo)
        verdad = np.array([1.0 - 0.002 * _indice(n) for n in m.ids])
        v = verdad + np.asarray(self.errores(m), dtype=float)
        return {'ids': m.ids, 'v': v, 'theta': np.zeros(len(m.ids)), 'incertidumbre': np.full(len(m.ids), self.sigma),
                'residuo': np.zeros(len(m.ids))}


def _rampa(escala: float):
    """Error creciente hacia la cola de la red: la última barra, la de tensión mínima, es la que más yerra."""
    return lambda m: np.array([escala * _indice(n) for n in m.ids])


def test_metricas_por_familia_dan_la_cola_y_la_tension_minima():
    """082:RF-47, 082:RF-48 — percentil 95 y máximo de |ΔV|, y el error de la tensión mínima, de los tres modelos."""
    rng = random.Random(SEMILLA)
    evaluacion = [_muestra('A', 'fa', rng.randint(4, 9)), _muestra('B', 'fa', rng.randint(4, 9)),
                  _muestra('C', 'fb', rng.randint(4, 9))]
    candidato, fisica, activo = _Fijo(_rampa(1e-4)), _Fijo(_rampa(3e-4)), _Fijo(_rampa(2e-4))
    salida = orc.metricas_por_familia(candidato, evaluacion, [0.0] * 3, fisica, activo)
    for familia, ms in (('fa', evaluacion[:2]), ('fb', evaluacion[2:])):
        for sufijo, escala in (('v', 1e-4), ('fisica', 3e-4), ('activo', 2e-4)):
            errores = np.concatenate([escala * np.arange(len(m.ids)) for m in ms])
            fila = salida[familia]
            assert fila[f'p95_{sufijo}'] == pytest.approx(float(np.percentile(errores, 95)), abs=1e-12), (SEMILLA, familia)
            assert fila[f'max_{sufijo}'] == pytest.approx(float(errores.max()), abs=1e-12)
            # La mínima de DIgSILENT es la última barra, y el modelo la da alta en escala·(n−1).
            assert fila[f'vmin_{sufijo}'] == pytest.approx(float(np.mean([escala * (len(m.ids) - 1) for m in ms])),
                                                           abs=1e-12)
    sin_activo = orc.metricas_por_familia(candidato, evaluacion, [0.0] * 3, fisica, None)
    assert all(f[f'{k}_activo'] is None for f in sin_activo.values() for k in ('p95', 'max', 'vmin', 'carga'))


def test_error_de_cargabilidad_solo_con_el_dato_de_digsilent():
    """082:RF-49 — con la cargabilidad del flujo de DIgSILENT se mide su error; sin ella, «sin dato» y no un cero."""
    flujo = {'cargabilidad': {'unidad': '%', 'valores': {'lineas': {'AL0': 12.5, 'AL1': 'x'},
                                                          'transformadores': {'T1': 40.0}}}}
    assert orc.cargabilidad_de_flujo(flujo) == {'AL0': 12.5, 'T1': 40.0}
    assert orc.cargabilidad_de_flujo({'cargabilidad': {'ausente': 'sin corrientes'}}) is None
    assert orc.cargabilidad_de_flujo({}) is None

    m = _muestra('A', 'fa', 5)
    modelo = _Fijo(lambda mm: np.zeros(len(mm.ids)))
    p = modelo.predecir(orc._grafo_de_muestra(m))
    pct = 100 * orc.corrientes_de_aristas(m, p['v'], p['theta']) / m.inom
    propia = max(float(pct[k]) for k, r in enumerate(m.ramas) if r == 'AL0')
    sin_dato = orc.metricas_por_familia(modelo, [m], [0.0], modelo, None)['fa']
    assert sin_dato['carga_v'] is None and sin_dato['carga_fisica'] is None
    m.cargabilidad = {'AL0': propia + 3.0, 'OTRA': 50.0}           # una rama que el grafo no tiene no cuenta
    con_dato = orc.metricas_por_familia(modelo, [m], [0.0], modelo, None)['fa']
    assert con_dato['carga_v'] == pytest.approx(3.0, abs=1e-9)


def _politica():
    return orc.politica_pinn(orc.Puertas(), orc.Entrenamiento(), None)


def _bien(**cambios):
    fila = {'ejemplos': 3, 'mae_v': .002, 'residuo': .01, 'mae_fisica': .003, 'mae_activo': .002,
            'p95_v': .004, 'p95_fisica': .006, 'p95_activo': .004}
    return {**fila, **cambios}


@pytest.mark.parametrize('referencia', ['fisica', 'activo'])
def test_cola_peor_que_su_referencia_en_una_familia_rechaza(referencia):
    """082:RF-50 — error medio dentro y mejor que todo, pero el percentil 95 de una familia peor: no se aprueba."""
    mala = _bien(**{'p95_v': .009, f'p95_{referencia}': .006})
    v = evaluar_candidato({'global': _bien(), 'familias': {'a': _bien(), 'b': mala}}, _politica())
    assert not v['approved'] and v['gates']['familias'] == {'a': True, 'b': False}
    assert any('familia b' in b and 'p95_v' in b and f'p95_{referencia}' in b for b in v['bloqueos']), v['bloqueos']
    assert evaluar_candidato({'global': _bien(), 'familias': {'a': _bien(), 'b': _bien()}}, _politica())['approved']


def test_sin_la_cola_de_la_fisica_no_se_aprueba():
    """082:RF-50 — la física es referencia obligatoria también en la cola; el modelo en uso, solo si lo hay."""
    sin_fisica = _bien(p95_fisica=None)
    assert not evaluar_candidato({'global': _bien(), 'familias': {'a': sin_fisica}}, _politica())['approved']
    sin_activo = _bien(p95_activo=None, mae_activo=None)
    assert evaluar_candidato({'global': _bien(), 'familias': {'a': sin_activo}}, _politica())['approved']


def test_las_politicas_de_antes_conservan_su_huella():
    """082:RF-50 — sin comparaciones de cola, la huella es la de antes; con ellas, otra."""
    antes = PoliticaDeError(topes=(('mae_v', .005), ('residuo', .05)))
    datos = {k: v for k, v in asdict(antes).items() if k != 'comparaciones'}
    assert antes.hash == huella(datos)
    pinn = _politica()
    assert pinn.comparaciones and pinn.hash != PoliticaDeError(**{**asdict(pinn), 'comparaciones': ()}).hash


def test_evaluacion_de_esquema_1_se_sigue_leyendo():
    """082:RF-51 — la evaluación nueva es la versión 2; la guardada en la 1 se lee con lo nuevo «sin medir»."""
    assert orc.ESQUEMA_EVALUACION == 2
    vieja = {'evaluacion': {'schema_version': 1, 'politica_hash': 'h',
                            'veredicto': {'familias': {'a': {'ejemplos': 2, 'mae_v': .002}}, 'global': {'mae_v': .002}}}}
    leida = orc.leer_evaluacion(vieja)
    assert leida['schema_version'] == 1 and leida['politica_hash'] == 'h'
    fila = leida['veredicto']['familias']['a']
    assert fila['mae_v'] == .002 and fila['p95_v'] is None and fila['vmin_fisica'] is None
    assert leida['veredicto']['global']['max_v'] is None
    assert vieja['evaluacion']['veredicto']['familias']['a'] == {'ejemplos': 2, 'mae_v': .002}   # sin tocar lo leído
    assert orc.leer_evaluacion({}) is None
    nueva = {'evaluacion': {'schema_version': 2, 'veredicto': {'familias': {'a': _bien()}, 'global': _bien()}}}
    assert orc.leer_evaluacion(nueva)['veredicto']['familias']['a']['p95_v'] == .004
    with pytest.raises(ValueError, match='versión 3'):
        orc.leer_evaluacion({'evaluacion': {'schema_version': 3}})


def _oraculo(cuantil, error, sigma=0.01):
    """Error constante en todas las barras de cada episodio, el que diga ``error``."""
    doble = _Fijo(lambda m: np.full(len(m.ids), error(m)), sigma=sigma)
    doble.cuantil = cuantil
    return doble


def _familias(n: int, prefijo: str, rng: random.Random):
    return [_muestra(f'{prefijo}{f}x', f'{prefijo}{f}', rng.randint(3, 6)) for f in range(n)]


def test_puntuacion_de_cada_familia_es_su_peor_barra():
    """082:RF-52 — la puntuación de una familia es el máximo de |e|/(σ+ε) de sus barras y episodios."""
    rng = random.Random(SEMILLA)
    calibracion = _familias(9, 'F', rng)
    # Otro episodio de la familia F0: la misma red con otra demanda.
    calibracion.append(_muestra('F0x', 'F0', len(calibracion[0].ids), demanda=0.08))
    errores = {_clave(m): rng.uniform(1e-4, 5e-3) for m in calibracion}
    oraculo = _oraculo(1.0, lambda m: errores.get(_clave(m), 1e-3))
    puntuaciones = orc.puntuaciones_por_familia(oraculo, calibracion)
    assert len(puntuaciones) == 9, SEMILLA
    for clave, s in puntuaciones.items():
        propias = [m for m in calibracion if (orc.red_de(m), m.familia) == clave]
        assert s == pytest.approx(max(errores[_clave(m)] for m in propias) / (0.01 + orc.EPS_CONFORME))
    informe = orc.informe_conforme(oraculo, calibracion, _familias(4, 'P', rng))
    assert informe['cuantil_familia'] == pytest.approx(orc.cuantil_conforme(list(puntuaciones.values()), .9))
    assert informe['puntuacion'] == 'máximo de |e|/(σ+ε) de cada familia'


@pytest.mark.parametrize(('cobertura', 'necesarias'), [(.9, 9), (.95, 19)])
def test_cobertura_por_familias_solo_con_las_que_pide(cobertura, necesarias):
    """082:RF-53 — publicable solo con ⌈(g+1)·cobertura⌉ ≤ g familias; con menos se dice cuántas y no se publica."""
    rng = random.Random(SEMILLA)
    prueba = _familias(3, 'P', rng)
    for g in (necesarias - 1, necesarias):
        oraculo = _oraculo(1.0, lambda m: 1e-3)
        oraculo.cfg = orc.Entrenamiento(cobertura=cobertura)
        r = orc.informe_conforme(oraculo, _familias(g, 'F', rng), prueba)
        assert r['publicable'] is (g >= necesarias), (g, r['motivo'])
        if g < necesarias:
            assert r['cobertura'] is None and f'{g} familias' in r['motivo']
        else:
            assert r['cobertura'] == cobertura and r['motivo'] is None


def test_la_prediccion_publica_el_intervalo_por_familia():
    """082:RF-54 — con la cobertura sostenida, el intervalo es el de la puntuación por familia; si no, el de antes."""
    sigma = np.array([0.01, 0.02])
    publicable = orc.OraculoPINN([], orc.Entrenamiento(), {}, cuantil=0.5, cuantil_familia=2.0,
                                 cobertura_justificada=True)
    semi, cobertura = orc.semiancho_conforme(publicable, sigma)
    assert semi == pytest.approx(2.0 * (sigma + orc.EPS_CONFORME)) and cobertura == .9
    sin_familias = orc.OraculoPINN([], orc.Entrenamiento(), {}, cuantil=0.5, cuantil_familia=2.0)
    semi, cobertura = orc.semiancho_conforme(sin_familias, sigma)
    assert semi == pytest.approx(0.5 * (sigma + orc.EPS_CONFORME)) and cobertura is None
    assert orc.semiancho_conforme(orc.OraculoPINN([], orc.Entrenamiento(), {}), sigma) == (None, None)


def test_cobertura_empirica_por_familias_en_la_prueba():
    """082:RF-54 — en la prueba se mide qué fracción de familias queda entera dentro de su intervalo."""
    rng = random.Random(SEMILLA)
    calibracion = _familias(9, 'F', rng)
    prueba = _familias(4, 'P', rng)
    # En calibración todas yerran 1e-3 (puntuación ≈ 0,099); en prueba, la P0 yerra 5e-3 y queda fuera.
    oraculo = _oraculo(1.0, lambda m: 5e-3 if _clave(m)[0] == 'P0x' else 1e-3)
    r = orc.informe_conforme(oraculo, calibracion, prueba)
    assert r['cobertura_empirica_familias'] == pytest.approx(3 / 4)
    assert r['denominadores']['prueba']['grupos'] == 4


def test_informe_conforme_versionado_y_el_de_antes_se_abre_igual():
    """082:RF-55 — el informe nuevo es la versión 2; un modelo de la 1 abre con su cuantil y su publicabilidad."""
    rng = random.Random(SEMILLA)
    r = orc.informe_conforme(_oraculo(1.0, lambda m: 1e-3), _familias(9, 'F', rng), _familias(2, 'P', rng))
    assert r['schema_version'] == orc.ESQUEMA_CONFORME == 2
    viejo = orc.leer_conforme({'conforme': {'cuantil': 1.7, 'publicable': True, 'metodo': 'conforme partida por barra'}})
    assert viejo == {**viejo, 'schema_version': 1, 'cuantil': 1.7, 'cuantil_familia': None, 'publicable': True}
    abierto = orc.OraculoPINN([], orc.Entrenamiento(), {}, cuantil=viejo['cuantil'], cuantil_familia=viejo['cuantil_familia'],
                              cobertura_justificada=viejo['publicable'])
    semi, cobertura = orc.semiancho_conforme(abierto, np.array([0.01]))
    assert semi == pytest.approx(1.7 * (0.01 + orc.EPS_CONFORME)) and cobertura == .9
    assert orc.leer_conforme({}) == {'schema_version': 1, 'cuantil': None, 'cuantil_familia': None, 'publicable': False}
    with pytest.raises(ValueError, match='versión 9'):
        orc.leer_conforme({'conforme': {'schema_version': 9}})

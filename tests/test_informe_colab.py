"""Estudio completo de cada corrida en Colab, por familia y en conjunto (spec 113, RF-35 a RF-50; spec 089, RF-122, RF-123).

El 2026-11-28 el usuario pidió que en el cuaderno estén todos los modelos de pronóstico, la estadística descriptiva e
inferencial, todas las métricas, gráficas, el benchmark y las validaciones para uso comercial. Cada medida se prueba con
su valor conocido, cada contraste con su caso de libro, y la corrida entera con candidatos sintéticos en carpetas
temporales: ningún dato de la distribuidora entra en el repositorio.
"""
from __future__ import annotations

import importlib
import importlib.util
import json
import sys
from pathlib import Path

import numpy as np
import pytest

from convertersmartgrid.adaptadores import pronostico_demanda as pd_
from convertersmartgrid.aplicacion import entrenamiento_remoto as er
from convertersmartgrid.dominio.evaluacion_harness import estadistica as est

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_pronostico_demanda import _Falso, _objetivos_ml

RAIZ = Path(__file__).resolve().parents[1]
REV = 'c' * 40


def _ic():
    """El módulo del estudio; su ausencia es un rojo por aserción, no un error de importación."""
    assert importlib.util.find_spec('convertersmartgrid.aplicacion.informe_colab') is not None, \
        'no hay estudio de la corrida de Colab (113:RF-35)'
    return importlib.import_module('convertersmartgrid.aplicacion.informe_colab')


# ---------------------------------------------------------------- descriptiva (113:RF-37)

def test_resumen_numerico_con_cifras_conocidas():
    """113:RF-37 — tamaño, faltantes, cuartiles y el atípico de Tukey de una columna con un valor de 100."""
    r = _ic().resumen_numerico([1, 2, 3, 4, 100, None, 'x'])
    assert r['n'] == 7 and r['faltantes'] == 2
    assert r['mediana'] == 3 and r['p25'] == 2 and r['p75'] == 4 and r['maximo'] == 100
    assert r['atipicos'] == 1 and r['limites_atipicos'] == [-1.0, 7.0]
    assert r['media'] == pytest.approx(22.0)


def test_la_descriptiva_reparte_categorias_y_no_repite_el_texto():
    """113:RF-37 — los categóricos con su reparto, los numéricos con sus cuantiles y el texto solo por su largo."""
    filas = [{'texto': 'una orden secreta', 'tarea': 'a', 'n': 1}, {'texto': 'otra', 'tarea': 'b', 'n': 3},
             {'tarea': 'a', 'n': None}]
    d = _ic().descriptiva_de_filas(filas)
    assert d['filas'] == 3
    assert d['campos']['tarea'] == {'tipo': 'categorico', 'faltantes': 0, 'distintos': 2, 'reparto': {'a': 2, 'b': 1}}
    assert d['campos']['n']['faltantes'] == 1 and d['campos']['n']['media'] == 2
    assert d['campos']['texto']['tipo'] == 'texto' and d['campos']['texto']['faltantes'] == 1
    assert 'secreta' not in json.dumps(d)


def test_la_estacionalidad_de_una_onda_diaria():
    """113:RF-37 — una onda de periodo un día da autocorrelación 1 a 1 y a 7 días; el ruido blanco, casi 0."""
    t = np.arange(96 * 21)
    onda = np.sin(2 * np.pi * t / 96)
    ruido = np.random.default_rng(1).normal(size=t.size)
    e = _ic().estacionalidad(np.vstack([onda, ruido]))
    assert e['series'] == 2
    assert e['acf_1d']['maximo'] == pytest.approx(1.0) and e['acf_7d']['maximo'] == pytest.approx(1.0)
    assert e['acf_1d']['minimo'] == pytest.approx(0.0, abs=0.1)


def test_la_descriptiva_del_corpus_cuenta_particiones_y_clases():
    """113:RF-37 — particiones, reparto por clase y partición, calidad, frases sin datos y su largo."""
    corpus = [{'particion': 'entrenamiento', 'tarea': 'a', 'quality': 'oro', 'texto': 'abcd', 'datos': [[0, 1, 'set']]},
              {'particion': 'seleccion', 'tarea': 'a', 'quality': 'plata', 'texto': 'ab', 'datos': []},
              {'particion': 'entrenamiento', 'tarea': 'b', 'quality': 'oro', 'texto': 'abc', 'datos': [],
               'del_maestro': True}]
    d = _ic().descriptiva_corpus(corpus)
    assert d['particiones'] == {'entrenamiento': 2, 'seleccion': 1}
    assert d['por_clase'] == {'a': {'entrenamiento': 1, 'seleccion': 1}, 'b': {'entrenamiento': 1}}
    assert d['sin_datos'] == 2 and d['del_maestro'] == 1 and d['datos_por_tipo'] == {'set': 1}
    assert d['largo_frase']['mediana'] == 3


# ---------------------------------------------------------------- inferencial (113:RF-39, RF-40)

def test_el_bootstrap_de_varias_medidas_es_el_de_una_con_la_misma_semilla():
    """113:RF-39 — con una sola medida, el sorteo y el intervalo son los de ``bootstrap_agrupado``."""
    assert hasattr(est, 'bootstrap_agrupado_varios'), 'falta el bootstrap de varias medidas (113:RF-39)'
    valores = [1.0, 2.0, 2.5, 4.0, 7.0, 8.0, 9.5, 3.0]
    grupos = ['a', 'a', 'b', 'c', 'c', 'd', 'e', 'f']
    uno = est.bootstrap_agrupado(valores, grupos, remuestras=500, semilla=7)
    varios = est.bootstrap_agrupado_varios(valores, grupos, remuestras=500, semilla=7,
                                           estadistico=lambda x: {'media': sum(x) / len(x), 'max': max(x)})
    assert varios['medidas']['media']['ic95'] == pytest.approx(uno['ic95'])
    assert varios['medidas']['media']['valor'] == pytest.approx(uno['valor'])
    assert varios['medidas']['max']['valor'] == 9.5
    poco = est.bootstrap_agrupado_varios([1.0], ['a'], estadistico=lambda x: {'m': x[0]})
    assert poco['status'] == 'BLOQUEADO_POR_DATOS' and poco['medidas']['m']['ic95'] is None


def test_los_intervalos_son_de_las_medidas_de_la_089():
    """113:RF-39 — el valor puntual es el de ``metricas_completas`` (089:RF-120) y el intervalo lo contiene."""
    ic = _ic()
    rng = np.random.default_rng(3)
    reales = 100 + 10 * rng.random((6, 96 * 2))
    pron = reales + rng.normal(0, 2, reales.shape)
    ref = reales + rng.normal(0, 6, reales.shape)
    r = ic.intervalos_bootstrap(reales, pron, ref, remuestras=300, semilla=5)
    m = pd_.metricas_completas(list(zip(reales, pron)), referencia=list(zip(reales, ref)))
    for k in ('mae', 'rmse', 'wape', 'smape', 'sesgo', 'r2', 'mejora_sobre_referencia'):
        assert r['medidas'][k]['valor'] == pytest.approx(m[k])
        bajo, alto = r['medidas'][k]['ic95']
        assert bajo <= m[k] <= alto
    assert r['grupos'] == 6 and r['semilla'] == 5
    assert r == ic.intervalos_bootstrap(reales, pron, ref, remuestras=300, semilla=5), 'la semilla fija reproduce'


def test_las_perdidas_diarias_son_el_error_absoluto_de_cada_dia():
    """113:RF-40 — el error absoluto medio de cada día en todas las series, en los instantes comunes."""
    reales = np.zeros((2, 8))
    a = np.array([[1.0] * 4 + [2.0] * 4, [3.0] * 4 + [np.nan] * 4])
    b = np.full((2, 8), 5.0)
    la, lb = _ic().perdidas_diarias(reales, a, b, paso_min=360)     # 4 instantes por día
    assert la == [2.0, 2.0] and lb == [5.0, 5.0]


def test_diebold_mariano_con_un_caso_de_libro():
    """113:RF-40 — el modelo que yerra menos cada día gana con p pequeño; dos iguales no se distinguen; y la cuenta
    es la de ``estadistica.diebold_mariano`` sobre las pérdidas diarias con h = 7."""
    ic = _ic()
    rng = np.random.default_rng(11)
    reales = 100 + rng.random((3, 96 * 28))
    bueno = reales + rng.normal(0, 1, reales.shape)
    malo = reales + rng.normal(0, 4, reales.shape)
    r = ic.contraste_dm(reales, bueno, malo, alternativa='menor')
    la, lb = ic.perdidas_diarias(reales, bueno, malo)
    assert r['status'] == 'OK' and r['dias'] == 28 and r['horizonte'] == 7
    assert r['p'] == pytest.approx(est.diebold_mariano(la, lb, horizonte=7, alternativa='menor')['p'])
    assert r['p'] < 0.01
    assert ic.contraste_dm(reales, bueno, bueno, alternativa='dos_colas')['status'] == 'SIN_VARIANZA'
    corto = ic.contraste_dm(reales[:, :96 * 2], bueno[:, :96 * 2], malo[:, :96 * 2], alternativa='menor')
    assert corto['status'] == 'BLOQUEADO_POR_DATOS'


# ---------------------------------------------------------------- intérprete (113:RF-41, RF-42)

def _preds(aciertos_por_clase: dict[str, tuple[int, int]], confianza: float = 0.9, prefijo: str = '') -> list[dict]:
    """``{clase: (aciertos, fallos)}``: los fallos se predicen como «ninguna»."""
    filas = []
    for c, (ok, mal) in aciertos_por_clase.items():
        filas += [{'id': f'{prefijo}{c}{i}', 'real': c, 'predicha': c, 'confianza': confianza} for i in range(ok)]
        filas += [{'id': f'{prefijo}{c}x{i}', 'real': c, 'predicha': 'ninguna', 'confianza': 0.4} for i in range(mal)]
    return filas


def test_la_clasificacion_con_cifras_conocidas():
    """113:RF-41 — exactitud con su Wilson, F1 por clase, matriz de confusión, abstención y calibración."""
    p = _preds({'a': (8, 2), 'ninguna': (5, 0)})
    c = _ic().clasificacion(p)
    assert c['n'] == 15 and c['exactitud'] == pytest.approx(13 / 15)
    assert c['exactitud_ic95'] == pytest.approx(list(est.intervalo_wilson(13, 15)))
    assert c['por_clase']['a'] == {'soporte': 10, 'precision': 1.0, 'exhaustividad': 0.8, 'f1': pytest.approx(16 / 18)}
    assert c['por_clase']['ninguna']['precision'] == pytest.approx(5 / 7)
    assert c['matriz_confusion'] == {'clases': ['a', 'ninguna'], 'filas_real_columnas_predicha': [[8, 2], [0, 5]]}
    assert c['abstencion']['predicha_ninguna'] == pytest.approx(7 / 15)
    assert c['abstencion']['ordenes_tragadas'] == pytest.approx(2 / 10)
    # 13 con confianza 0,9 y aciertan; 2 con 0,4 y fallan: ECE = 13/15·0,1 + 2/15·0,4.
    assert c['calibracion']['ece'] == pytest.approx(13 / 15 * 0.1 + 2 / 15 * 0.4)
    assert c['calibracion']['brier'] == pytest.approx((13 * 0.01 + 2 * 0.16) / 15)


def test_la_selectiva_da_cobertura_y_wilson_por_umbral():
    """113:RF-47 — por umbral, cuántas se ejecutarían solas y con qué acierto (como 069:RF-35)."""
    s = _ic().selectiva(_preds({'a': (8, 2)}), [0.5, 0.95])
    assert s['0.5'] == {'cobertura': 0.8, 'cubiertas': 8, 'acierto': 1.0,
                        'limite_inferior': pytest.approx(est.intervalo_wilson(8, 8)[0])}
    assert s['0.95']['cubiertas'] == 0 and s['0.95']['acierto'] is None


# ---------------------------------------------------------------- 089:RF-122, RF-123: pares e ingenuo estacional

def test_089_el_ingenuo_estacional_repite_la_ultima_semana():
    """089:RF-123 — lo de hace siete días, instante con instante; lo que no tiene pareja queda vacío."""
    assert hasattr(pd_, 'ingenuo_estacional'), 'la competición no tiene su ingenuo estacional (089:RF-123)'
    paso = np.timedelta64(15, 'm')
    t_h = np.datetime64('2026-01-01T00:00') + paso * np.arange(96 * 14)
    y_h = np.arange(96 * 14, dtype=float)
    t_f = t_h[-1] + paso * np.arange(1, 96 * 9 + 1)
    p = pd_.ingenuo_estacional(t_h, y_h, t_f)
    assert p[0] == y_h[96 * 7]                         # el primer instante futuro, el de hace una semana
    assert p[96 * 7] == y_h[96 * 7], 'pasada una semana, vuelve a repetir la última observada'
    corto = t_h[9] + paso * np.arange(1, 96)
    assert np.isnan(pd_.ingenuo_estacional(t_h[:10], y_h[:10], corto)).all(), "sin la semana anterior, vacío"


def test_089_rf123_050_rf61_el_ingenuo_con_huecos_se_mide_donde_tiene_pareja():
    """089:RF-123, 050:RF-61 — el 06-12 los 28 pronósticos de cabecera quedaron rechazados por «falta la referencia
    ingenua»: los huecos del ingenuo volvían NaN su WAPE. Se mide donde hay lo observado y lo pronosticado, y la cobertura
    lo dice."""
    y = np.array([10.0, 20.0, np.nan, 40.0])
    p = np.array([11.0, np.nan, 30.0, 36.0])
    m = pd_.medir(y, p)
    assert m['n'] == 2 and m['wape'] == (1.0 + 4.0) / (10.0 + 40.0)
    assert m['cobertura'] == 2 / 3
    assert pd_.medir(y, np.full(4, np.nan))['cobertura'] == 0.0


def test_089_la_competicion_deja_sus_pares_y_el_ingenuo_sin_tocar_la_puerta(tmp_path):
    """089:RF-122, RF-123 — los pares de prueba de cada método y el ingenuo como referencia, fuera de la elección."""
    assert hasattr(pd_, 'guardar_pares_prueba'), 'la competición no deja sus pares de prueba (089:RF-122)'
    pares: dict = {}
    r = pd_.backtest_modelos(_objetivos_ml(), ['bueno', 'malo'], horizonte_dias=7, origenes=3,
                             fabrica=lambda n, **k: _Falso(1.0 if n == 'bueno' else 1.5), pares=pares)
    assert 'ingenuo_estacional' in r['referencias'] and 'ingenuo_estacional' not in r['modelos']
    assert {'mae', 'wape', 'r2'} <= set(r['referencias']['ingenuo_estacional']['metricas']['7d'])
    assert pares['origen'] == r['origenes'][-1]
    assert {'bueno', 'malo', 'conjunto', 'semanal', 'perfil_calendario', 'perfil_anclado',
            'ingenuo_estacional'} <= set(pares['modelos'])
    huella = pd_.guardar_pares_prueba(pares, tmp_path / 'competicion_pares.npz')
    assert len(huella) == 64
    leidos = _ic().leer_pares(tmp_path / 'competicion_pares.npz')
    assert leidos['series'] == sorted(pares['reales']) and leidos['reales'].shape == (2, 7 * 96)
    s = leidos['series'][0]
    assert np.allclose(leidos['modelos']['bueno'][0], pares['modelos']['bueno'][s], equal_nan=True)


# ---------------------------------------------------------------- 113:RF-50: lo que deja cada familia

class _Modelo:
    def predecir(self, texto):
        return {'tarea': 'ninguna' if 'charla' in texto else 'cargar_fuente', 'confianza': 0.75}


def test_113_rf50_las_predicciones_de_la_seleccion_no_llevan_texto():
    """113:RF-50 — de cada fila, su identificador, la tarea real, la predicha y la confianza; nunca el texto."""
    from convertersmartgrid.aplicacion.asistente import destilacion_integral as di

    assert hasattr(di, 'predicciones_de'), 'el intérprete no deja lo que predijo en la selección (113:RF-50)'
    p = di.predicciones_de(_Modelo(), [{'record_id': 'r1', 'texto': 'carga la red secreta', 'tarea': 'cargar_fuente'},
                                        {'record_id': 'r2', 'texto': 'charla', 'tarea': 'cargar_fuente'}])
    assert p == [{'id': 'r1', 'real': 'cargar_fuente', 'predicha': 'cargar_fuente', 'confianza': 0.75},
                 {'id': 'r2', 'real': 'cargar_fuente', 'predicha': 'ninguna', 'confianza': 0.75}]
    fuente = (RAIZ / 'src/convertersmartgrid/aplicacion/asistente/destilacion_integral.py').read_text(encoding='utf-8')
    colab = fuente[fuente.index('def entrenar_para_colab('):]
    assert 'predicciones=True' in colab[:colab.index('\ndef ')], 'solo Colab deja sus predicciones'


def test_113_rf50_madrl_deja_su_curva_de_aprendizaje():
    """113:RF-50 — ``madrl_entrenar.py`` guarda en su resultado la curva que ya calcula ``entrenar_ppo``."""
    fuente = (RAIZ / 'tools/madrl_entrenar.py').read_text(encoding='utf-8')
    assert 'curva.extend(retornos)' in fuente and "'curva': [round(float(x), 4) for x in curva]" in fuente


# ---------------------------------------------------------------- la corrida entera, sintética

def _paquete(raiz: Path, familia: str, ficheros: dict[str, object]) -> dict:
    origen = raiz / f'origen_{familia}'
    for nombre, contenido in ficheros.items():
        (origen / nombre).parent.mkdir(parents=True, exist_ok=True)
        (origen / nombre).write_text(json.dumps(contenido, ensure_ascii=False), encoding='utf-8')
    # 114:RF-34: el estudio de la corrida no mide la red; la factibilidad se prueba con la red real aparte.
    return er.preparar_paquete(origen, familia=familia, revision=REV, destino=raiz / 'colab' / 'paquetes',
                               repositorio='dueno/proyecto', factibilidad=lambda *_a: {'factible': True})


def _candidato(raiz: Path, paquete: dict, semilla: int, escribir) -> Path:
    nombre = f"{paquete['familia']}_{REV[:8]}_{paquete['huella'][:8]}_e1_s{semilla}"
    salida = raiz / 'colab' / 'candidatos' / nombre
    salida.mkdir(parents=True)
    escribir(salida)
    m = er.manifiesto_candidato(familia=paquete['familia'], revision=REV, paquete=paquete['huella'], semilla=semilla,
                                entorno={'gpu': 'A100'}, hiperparametros={'epocas': 1}, metricas={}, carpeta=salida)
    (salida / 'candidato.json').write_text(json.dumps(m), encoding='utf-8')
    return salida


def _competicion(salida: Path) -> None:
    pares: dict = {}
    r = pd_.backtest_modelos(_objetivos_ml(3), ['bueno', 'malo'], horizonte_dias=14, origenes=3,
                             fabrica=lambda n, **k: _Falso(1.0 if n == 'bueno' else 1.3), pares=pares)
    r['pares_prueba'] = {'fichero': 'competicion_pares.npz',
                         'sha256': pd_.guardar_pares_prueba(pares, salida / 'competicion_pares.npz')}
    (salida / 'competicion.json').write_text(json.dumps(r, default=float), encoding='utf-8')


def _seleccion(salida: Path, semilla: int) -> None:
    base = salida / 'interprete'
    filas = [(f'{c}{i}', c) for c, n in (('cargar_fuente', 42), ('convertir', 33), ('ninguna', 20)) for i in range(n)]

    def predice(fallos: dict[str, int]) -> list[dict]:
        """Las mismas filas; las primeras ``fallos[clase]`` de cada clase se predicen «ninguna»."""
        return [{'id': i, 'real': c, 'predicha': 'ninguna' if int(i[len(c):]) < fallos.get(c, 0) else c,
                 'confianza': 0.4 if int(i[len(c):]) < fallos.get(c, 0) else 0.9} for i, c in filas]

    elegido = predice({'cargar_fuente': 2, 'convertir': 3})
    otro = predice({'cargar_fuente': 12, 'convertir': 8})
    seleccion = [{'semilla': semilla, 'metodo': 'destilado', 'path': 'x',
                  'seleccion': {'acierto_tarea': 0.95, 'f1_datos': 0.9, 'macro_tarea': 0.94}},
                 {'semilla': semilla, 'metodo': 'supervisado', 'path': 'y',
                  'seleccion': {'acierto_tarea': 0.79, 'f1_datos': 0.8, 'macro_tarea': 0.78}}]
    (base / 'predicciones_seleccion').mkdir(parents=True)
    (base / 'seleccion.json').write_text(json.dumps(seleccion), encoding='utf-8')
    (base / 'ganador_seleccion.json').write_text(json.dumps(seleccion[0]), encoding='utf-8')
    (base / 'predicciones_seleccion' / f'destilado-{semilla}.json').write_text(json.dumps(elegido), encoding='utf-8')
    (base / 'predicciones_seleccion' / f'supervisado-{semilla}.json').write_text(json.dumps(otro), encoding='utf-8')
    (salida / 'resumen.json').write_text(json.dumps({'status': 'PENDIENTE_PUERTA_LOCAL'}), encoding='utf-8')


def _obras(salida: Path, semilla: int) -> None:
    resultado = {'inicio': {'en_norma': False},
                 'escalera': {'control': 'escalera', 'en_norma': True, 'costo': 20.0, 'vm_min': 0.951, 'obras': [1, 2]},
                 'nsga2': {'control': 'nsga2', 'en_norma': True, 'costo': 18.0, 'vm_min': 0.952, 'obras': [1, 2]},
                 'gatv2': {'control': 'gatv2', 'en_norma': True, 'costo': 10.0 + semilla % 2, 'vm_min': 0.955,
                           'obras': [1], 'curva': [-5.0, -3.0, -1.5, -1.0]}}
    (salida / 'resultado.json').write_text(json.dumps(resultado), encoding='utf-8')


@pytest.fixture
def corrida(tmp_path, monkeypatch):
    """Tres familias con dos semillas cada una, como las deja el cuaderno en Drive, y un candidato de PINN y otro de
    QLoRA para los tipos que se reconocen por su contenido. Se construye al llamarla, después de comprobar el
    módulo: así su falta es un rojo por aserción y no un error del montaje."""
    def construir() -> Path:
        assert hasattr(pd_, 'guardar_pares_prueba'), 'la competición no deja sus pares de prueba (089:RF-122)'
        monkeypatch.setenv('CSG_ASISTENTE_DATA', str(tmp_path / 'asistente'))
        perfil = {'objetivos': 3, 'registros': 1000, 'por_clase': [{'clase': 'cabecera', 'magnitud': 'kW', 'series': 3}],
                  'por_serie': [{'objetivo': f'A{i}', 'dias': 200, 'cobertura_pct': 99.0 - i, 'nan_pct': i, 'cero_pct': 0,
                                 'negativos_pct': 0, 'huecos': i, 'cv': 0.3, 'max_sobre_p95': 1.2,
                                 'limpieza': {'atipico': i}} for i in range(3)], 'avisos': ['libro.xlsx']}
        pron = _paquete(tmp_path, 'pronostico_demanda', {
            'perfil.json': perfil, 'dataset.json': {'huella': 'h', 'objetivos': [], 'libros': ['L.xlsx']},
            'en_uso.json': {'nombre': 'perfil_anclado', 'metricas': {'wape_prueba': 0.2}}})
        madrl = _paquete(tmp_path, 'madrl_obras', {'grafo.json': {
            'nodos': [{'id': 'ElmTerm:Red\\B1.ElmTerm', 'vn_kv': 10.0}, {'id': 'ElmTerm:Red\\B2.ElmTerm', 'vn_kv': 10.0}],
            'ramas': [{'de': 0, 'a': 1, 'r_ohm': 0.3, 'x_ohm': None}]}})
        interp = _paquete(tmp_path, 'interprete_ordenes', {'corpus.json': [
            {'particion': 'entrenamiento', 'tarea': 'convertir', 'quality': 'oro', 'texto': 'convierte AB101',
             'datos': [[10, 15, 'alimentadores']]},
            {'particion': 'seleccion', 'tarea': 'ninguna', 'quality': 'oro', 'texto': 'hola', 'datos': []}],
            'dataset_manifest.json': {'schema': 'x'}})
        for s in (11, 12):
            _candidato(tmp_path, pron, s, _competicion)
            _candidato(tmp_path, madrl, s, lambda d, s=s: _obras(d, s))
            _candidato(tmp_path, interp, s, lambda d, s=s: _seleccion(d, s))
        # La PINN y el QLoRA aún no van en FAMILIAS de este árbol: se estudian por lo que deja su orden de tools/.
        _candidato(tmp_path, interp, 13, lambda d: (d / 'informe.json').write_text(json.dumps({
            'metricas': {'global': {'mae_v': 0.004, 'residuo': 0.01, 'mae_fisica': 0.02, 'mae_activo': 0.006},
                         'radial': {'mae_v': 0.003, 'mae_fisica': 0.01, 'mae_activo': 0.005}},
            'fallos': [], 'unidades': {'mae_v': 'p.u.'}}), encoding='utf-8'))
        _candidato(tmp_path, interp, 14, lambda d: (d / 'training_manifest.json').write_text(json.dumps({
            'status': 'RECHAZADO', 'checkpoints': [{'loss_media': 1.9}, {'loss_media': 1.4}]}), encoding='utf-8'))
        return tmp_path / 'colab'

    return construir


def test_113_la_corrida_deja_su_estudio_completo_en_drive(corrida):
    """113:RF-35, RF-38, RF-43, RF-44, RF-46, RF-47, RF-48 — el informe JSON con las cifras de cada familia, su
    benchmark, su robustez entre semillas y el veredicto informativo de cada candidato."""
    ic = _ic()
    corrida = corrida()
    rutas = ic.informe_de_carpeta(corrida / 'candidatos', corrida / 'paquetes', corrida / 'candidatos',
                                  revision_codigo=REV, remuestras=200)
    assert rutas['json'] == corrida / 'candidatos' / 'informe_colab.json'
    inf = json.loads(rutas['json'].read_text(encoding='utf-8'))
    assert inf['schema'] == 'csg-informe-colab-v1' and inf['revision_codigo'] == REV and inf['semilla'] == ic.SEMILLA
    assert {f['familia'] for f in inf['conjunto']} == {'pronostico_demanda', 'madrl_obras', 'interprete_ordenes'}
    # Pronóstico (RF-38, RF-39, RF-40): todos los métodos, sus medidas y tiempos de la 089, IC y Diebold–Mariano.
    p = inf['familias']['pronostico_demanda']
    c = p['candidatos'][0]['estudio']
    assert c['tipo'] == 'pronostico'
    metodos = {f['metodo']: f for f in c['metodos']}
    assert {'bueno', 'malo', 'conjunto', 'semanal', 'perfil_calendario', 'perfil_anclado',
            'ingenuo_estacional'} <= set(metodos)
    assert metodos['ingenuo_estacional']['clase'] == 'referencia' and metodos['conjunto']['clase'] == 'conjunto'
    assert {'mae', 'rmse', 'wape', 'smape', 'rmse_relativo', 'sesgo', 'sesgo_pct', 'r2', 'error_maxima_mediana',
            'desfase_maxima_h_mediana', 'mejora_sobre_referencia', 'cobertura', 'ancho_banda_relativo',
            'pinball_q05', 'pinball_q95'} <= set(metodos['bueno']['metricas'])
    assert metodos['bueno']['tiempos']['prediccion_s_mediana'] is not None
    assert c['intervalos']['bueno']['medidas']['wape']['ic95'] is not None
    dm = c['inferencial']['diebold_mariano']
    # 089:RF-129: el combinado con el perfil se mide frente al perfil como los demás conjuntos.
    assert set(dm['frente_al_perfil']) == {'bueno', 'malo', 'conjunto', 'combinado'} and 'bueno|malo' in dm['entre_modelos']
    assert metodos['combinado']['clase'] == 'conjunto' and metodos['combinado']['pesos_por_tramo']
    assert dm['frente_al_ingenuo']['bueno']['status'] == 'OK' and 'p_holm' in dm['frente_al_ingenuo']['bueno']
    # «bueno» gana en WAPE pero yerra más en la máxima que el perfil: la 089 no lo promueve (089:RF-64).
    assert c['ganador'] is None and metodos['bueno']['puerta'] == {'wape': True, 'maxima': False, 'cobertura': True}
    assert c['estacionalidad']['series'] == 3 and c['residuos']['metodo'] == 'bueno', 'residuos del de menor WAPE'
    assert len(c['residuos']['por_hora']) == 24
    # Descriptiva del dataset (RF-37) desde el paquete, sin los avisos con nombres de libros (113:RF-6).
    desc = next(iter(p['paquetes'].values()))['descriptiva']
    assert desc['series']['cobertura_pct']['mediana'] == 98.0 and desc['series']['atipicos_limpiados']['maximo'] == 2
    assert 'libro.xlsx' not in rutas['json'].read_text(encoding='utf-8')
    # Benchmark (RF-46) con el modelo en uso del paquete y robustez entre semillas (RF-47).
    assert any(f['clase'] == 'en_uso' and f['metodo'] == 'perfil_anclado' for f in p['benchmark'])
    assert {f['metodo'] for f in p['benchmark']} >= {'bueno', 'malo', 'ingenuo_estacional'}
    assert p['robustez']['semillas'] == [11, 12] and p['robustez']['mismo_ganador'] is True
    v = p['candidatos'][0]['veredicto']
    assert v['informativo'] is True and v['pasa'] is False, v
    assert v['puertas'][0] == {'puerta': 'precision_minima', 'pasa': False, 'regla': v['puertas'][0]['regla'],
                               'detalle': 'ningún modelo supera la puerta: queda el perfil perfil_anclado'}
    assert p['robustez']['robusto'] is False and p['robustez']['pasan'] == 0
    assert dm['frente_al_perfil']['malo']['p'] > 0.5, 'el malo no yerra menos que el perfil'
    # Intérprete (RF-41, RF-42): exactitud, F1, matriz, calibración y McNemar frente al elegido.
    i = inf['familias']['interprete_ordenes']
    est_i = next(x['estudio'] for x in i['candidatos'] if x['estudio']['tipo'] == 'interprete')
    el = next(x for x in est_i['candidatos'] if x['elegido'])
    assert el['clasificacion']['exactitud'] == pytest.approx(90 / 95)
    assert el['clasificacion']['matriz_confusion']['clases'] == ['cargar_fuente', 'convertir', 'ninguna']
    mc = est_i['inferencial']['mcnemar_frente_al_elegido']['supervisado-11']
    assert (mc['solo_elegido'], mc['solo_otro']) == (15, 0) and mc['p'] == pytest.approx(est.mcnemar_exacta(15, 0))
    # Obras (RF-43): controles, curva, la puerta de la 074 y Wilcoxon entre semillas frente a NSGA-II.
    o = inf['familias']['madrl_obras']
    eo = o['candidatos'][0]['estudio']
    assert eo['aprendido'] == 'gatv2' and eo['curva']['mejora'] == pytest.approx(4.0)
    assert eo['puerta']['nsga2']['sigue'] is True and o['candidatos'][0]['veredicto']['pasa'] is True
    assert o['robustez']['robusto'] is True and o['robustez']['wilcoxon_frente_a_nsga2']['status'] == 'OK'
    # PINN y QLoRA (RF-44): por su contenido.
    tipos = {x['candidato'][-4:]: x['estudio'] for x in i['candidatos']}
    assert tipos['_s13']['tipo'] == 'pinn' and tipos['_s13']['global']['mae_v'] == 0.004
    assert tipos['_s14']['tipo'] == 'redaccion' and tipos['_s14']['curva'] == [1.9, 1.4]
    assert inf['nota'].startswith('veredicto informativo')


def test_113_el_html_tiene_sus_secciones_y_sus_graficas(corrida):
    """113:RF-35, RF-45 — el HTML legible con el conjunto, la descriptiva, el benchmark, la robustez, los contrastes y
    las gráficas dentro (curvas, residuos, predicho frente a real, comparativas y matrices de confusión)."""
    pytest.importorskip('matplotlib')
    ic = _ic()
    corrida = corrida()
    rutas = ic.informe_de_carpeta(corrida / 'candidatos', corrida / 'paquetes', corrida / 'candidatos',
                                  revision_codigo=REV, remuestras=100)
    texto = rutas['html'].read_text(encoding='utf-8')
    for seccion in ('<h2 id="conjunto">Conjunto</h2>', 'Familia pronostico_demanda', 'Familia madrl_obras',
                    'Familia interprete_ordenes', 'Estadística descriptiva del dataset', '<h3>Benchmark</h3>',
                    'Robustez entre semillas', 'Diebold–Mariano frente al perfil elegido',
                    'Intervalos al 95 % por bootstrap', 'McNemar exacto frente al elegido', 'Por clase del elegido',
                    'Error frente a DIgSILENT', 'Veredicto informativo'):
        assert seccion in texto, seccion
    inf = json.loads(rutas['json'].read_text(encoding='utf-8'))
    nombres = {Path(g['fichero']).stem.split('_s1')[-1] for g in inf['graficas']}
    for g in ('1_wape', '1_predicho_real', '1_residuos', '1_residuo_hora', '1_serie', '1_confusion', '1_fiabilidad',
              '1_f1', '1_candidatos', '1_curva', '1_costos', '3_familias', '4_perdida'):
        assert g in nombres, (g, sorted(nombres))
    assert all((corrida / 'candidatos' / g['fichero']).is_file() for g in inf['graficas'])
    assert texto.count('data:image/png;base64,') == len(inf['graficas'])


def test_113_el_equipo_recalcula_el_mismo_estudio(corrida, tmp_path):
    """113:RF-36 — con los candidatos traídos a ``<familia>/<carpeta>`` y la misma semilla, las mismas cifras."""
    ic = _ic()
    corrida = corrida()
    a = ic.informe_de_carpeta(corrida / 'candidatos', corrida / 'paquetes', tmp_path / 'colab_inf',
                              revision_codigo=REV, remuestras=100)
    traidos = er.traer_candidatos(corrida / 'candidatos', tmp_path / 'traidos', revision=REV,
                                  paquetes=er.paquetes_de(corrida / 'paquetes'))
    assert traidos and all(t['aceptado'] and not t['activado'] for t in traidos)
    b = ic.informe_de_carpeta(tmp_path / 'traidos', corrida / 'paquetes', tmp_path / 'equipo_inf',
                              revision_codigo=REV, remuestras=100)

    def cifras(ruta):
        d = json.loads(ruta.read_text(encoding='utf-8'))
        d.pop('creado')
        d.pop('graficas')
        return d

    assert cifras(a['json']) == cifras(b['json'])


def test_113_la_cola_estudia_solo_sus_paquetes(corrida):
    """113:RF-35 — con los paquetes de la cola, solo sus candidatos."""
    ic = _ic()
    corrida = corrida()
    nombre = next(p.name for p in (corrida / 'paquetes').iterdir() if p.name.startswith('madrl_obras'))
    rutas = ic.informe_de_carpeta(corrida / 'candidatos', corrida / 'paquetes', corrida / 'solo',
                                  solo_paquetes=[nombre], remuestras=50)
    inf = json.loads(rutas['json'].read_text(encoding='utf-8'))
    assert list(inf['familias']) == ['madrl_obras'] and len(inf['familias']['madrl_obras']['candidatos']) == 2


def test_113_el_estudio_no_toca_los_candidatos_ni_activa_nada(corrida):
    """113:RF-48 — el veredicto informa: los artefactos de cada candidato siguen con sus huellas."""
    ic = _ic()
    corrida = corrida()
    ic.informe_de_carpeta(corrida / 'candidatos', corrida / 'paquetes', corrida / 'candidatos', remuestras=50)
    paquetes = er.paquetes_de(corrida / 'paquetes')
    for c in ic.candidatos_en(corrida / 'candidatos'):
        er.verificar_candidato(c, revision=REV, paquetes=paquetes)
    for p in (corrida / 'paquetes').iterdir():
        er.verificar_paquete(p)


def test_113_sin_matplotlib_el_estudio_sigue_y_lo_dice(corrida, monkeypatch):
    """113:RF-45 — sin matplotlib quedan las cifras, sin gráficas, y el informe lo dice."""
    import builtins

    ic = _ic()
    corrida = corrida()
    real = builtins.__import__

    def sin_matplotlib(nombre, *a, **k):
        if nombre.startswith('matplotlib'):
            raise ImportError('sin matplotlib')
        return real(nombre, *a, **k)

    monkeypatch.setattr(builtins, '__import__', sin_matplotlib)
    rutas = ic.informe_de_carpeta(corrida / 'candidatos', corrida / 'paquetes', corrida / 'sin', remuestras=50)
    inf = json.loads(rutas['json'].read_text(encoding='utf-8'))
    assert inf['graficas'] == [] and 'matplotlib' in inf['aviso_graficas']
    assert 'matplotlib no está instalado' in rutas['html'].read_text(encoding='utf-8')
    assert inf['familias']['pronostico_demanda']['candidatos'][0]['estudio']['intervalos']


def test_113_el_tipo_de_estudio_sale_de_lo_que_dejo_la_orden(tmp_path):
    """113:RF-38, RF-41, RF-43, RF-44 — una familia nueva con la misma orden de tools/ entra sola en su estudio."""
    ic = _ic()
    vacio = tmp_path / 'x'
    vacio.mkdir()
    assert ic.tipo_de_estudio(vacio) == 'sin_estudio'
    (vacio / 'resultado.json').write_text(json.dumps({'escalera': {'costo': 1, 'en_norma': True},
                                                      'nsga2': {'costo': 1, 'en_norma': True}}), encoding='utf-8')
    assert ic.tipo_de_estudio(vacio) == 'obras'
    (vacio / 'competicion.json').write_text('{}', encoding='utf-8')
    assert ic.tipo_de_estudio(vacio) == 'pronostico'


def test_113_el_cuaderno_y_el_equipo_usan_el_mismo_modulo():
    """113:RF-36 — ``tools/entrenamiento_remoto.py informe`` llama al mismo módulo que la celda final."""
    fuente = (RAIZ / 'tools/entrenamiento_remoto.py').read_text(encoding='utf-8')
    assert "sub.add_parser('informe'" in fuente and 'ic.informe_de_carpeta(' in fuente

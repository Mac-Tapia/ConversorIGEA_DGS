"""Calidad del dataset del RAG antes de salir a la H100 de Colab (072:RF-99).

Usuario, 2026-12-06: «el dataset debe tener todas las pruebas métricas, la limpieza, el procesamiento listo para
entrenamiento normalizado; debe hacerse tratamiento de dataset, matrices de correlación y otros», sobre la base de la
biblioteca de normas de PIDE, PIT, VAD y VNR, con CAPEX, SICODI, PIT y PIDE elaborados, obras propuestas y módulos del
PIT encima. Datos sintéticos: ningún nombre real.
"""
from __future__ import annotations

import csv
import json

import pytest

FUENTES = ('normas', 'capex', 'sicodi', 'pit', 'pide', 'obras', 'modulos_pit')
#: Una frase distinta por ejemplo: con solo las cifras cambiadas, dos ejemplos de la misma plantilla serían casi
#: duplicados y la comprobación de fuga los marcaría con razón.
_DISTINTAS = ('Se revisa en la temporada de lluvias con el equipo de mantenimiento preventivo.',
              'La memoria descriptiva acompaña los planos de planta y el diagrama unifilar firmado.',
              'El expediente técnico se presenta al regulador junto con su sustento económico.',
              'Los resultados del flujo de potencia muestran caídas de tensión dentro del rango admisible.',
              'Para el horizonte de largo plazo se considera la incorporación de clientes mayores.',
              'La evaluación económica compara el valor presente de cada alternativa a diez años.',
              'El cronograma de ejecución prioriza las obras que resuelven sobrecargas críticas.',
              'Las pérdidas técnicas se reducen al redistribuir la carga entre los circuitos vecinos.')


def _modulo():
    import importlib

    try:
        return importlib.import_module('convertersmartgrid.aplicacion.asistente.calidad_dataset_rag')
    except ModuleNotFoundError:
        raise AssertionError('falta aplicacion/asistente/calidad_dataset_rag.py: el dataset del RAG sale sin medir')


def _ejemplo(fuente, i, norma=None, **extra):
    textos = {
        'normas': f'El numeral {i}.2 de la norma de {norma} fija cómo se calcula la demanda máxima del año base, '
                  f'con la proyección por tasa de crecimiento y el diagnóstico de la red en el horizonte de {i + 5} años.',
        'capex': f'El costo unitario del módulo de línea {i} es de {1000 + 37 * i} por km, según el libro CAPEX vigente.',
        'sicodi': f'El SICODI asigna al armado tipo {i} un costo de {500 + 11 * i} con su código oficial de Osinergmin.',
        'pit': f'La alternativa {i} del PIT incorpora un transformador en paralelo de {20 + i} MVA en la subestación ‹set›.',
        'pide': f'El PIDE del año {2026 + i % 5} propone reforzar el alimentador ‹alimentador› con una terna de {i} km.',
        'obras': f'La obra {i} propuesta es un banco de condensadores de {300 * (1 + i % 3)} kvar en la barra ‹barra›.',
        'modulos_pit': f'El módulo estándar {i} de la Base de Datos de Módulos corresponde a una celda de {10 + i} kV.',
    }
    otra = _DISTINTAS[(i + FUENTES.index(fuente)) % len(_DISTINTAS)]
    return {'fuente': fuente, 'norma': norma, 'entrada': f'Pregunta {fuente} {i}', 'salida': f'{textos[fuente]} {otra}',
            'tokens': 40 + i, 'citas': [f'{norma}:{i}.2'] if norma else [], **extra}


def _dataset(n=6):
    ejemplos = []
    for f in FUENTES:
        for i in range(n):
            norma = ('PIDE', 'PIT', 'VAD', 'VNR')[i % 4] if f == 'normas' else None
            ejemplos.append(_ejemplo(f, i, norma))
    idx = list(range(len(ejemplos)))
    particiones = {'entrenamiento': [i for i in idx if i % 5 not in (3, 4)], 'validacion': [i for i in idx if i % 5 == 3],
                   'prueba': [i for i in idx if i % 5 == 4]}
    return ejemplos, particiones


def test_072_calidad_casi_duplicados_por_jaccard_de_ngramas():
    m = _modulo()
    a = 'El numeral 7.2 fija la demanda máxima del año base con su tasa de crecimiento anual.'
    pares = m.casi_duplicados([a, a.replace('7.2', '7.3'), 'Un texto que no se parece en nada a los demás ejemplos.'])
    assert [(i, j) for i, j, _s in pares] == [(0, 1)]
    assert pares[0][2] >= 0.85


def test_072_calidad_la_fuga_entre_particiones_se_detecta():
    m = _modulo()
    ejemplos, particiones = _dataset()
    assert m.fuga_entre_particiones(ejemplos, particiones) == []
    copia = dict(ejemplos[particiones['entrenamiento'][0]])
    ejemplos.append(copia)
    particiones = {**particiones, 'prueba': particiones['prueba'] + [len(ejemplos) - 1]}
    fugas = m.fuga_entre_particiones(ejemplos, particiones)
    assert fugas and {fugas[0]['a'], fugas[0]['b']} == {'entrenamiento', 'prueba'}


def test_072_calidad_informe_completo_con_metricas_y_matrices(tmp_path):
    m = _modulo()
    ejemplos, particiones = _dataset()
    r = m.informe_de_calidad(ejemplos, particiones, tmp_path, fuentes_obligatorias=FUENTES,
                             numerales={'PIDE': {'PIDE:0.2', 'PIDE:4.2', 'PIDE:9.2'}})
    assert r['pasa'] is True, r['motivos']
    assert r['recuento']['por_fuente'] == {f: 6 for f in FUENTES}
    assert set(r['recuento']['por_norma']) == {'PIDE', 'PIT', 'VAD', 'VNR'}
    for clave in ('caracteres', 'tokens'):
        assert {'p5', 'p50', 'p95', 'max'} <= set(r['longitudes'][clave])
    assert 0 < r['diversidad']['type_token'] <= 1 and r['diversidad']['bigramas_distintos'] > 0
    assert r['cobertura_numerales']['PIDE'] == pytest.approx(2 / 3)
    assert r['balance']['entropia_normalizada'] == pytest.approx(1.0)
    assert r['seudonimos']['nombres_a_la_vista'] == 0
    for nombre in ('calidad.json', 'calidad.md', 'correlacion_rasgos.csv', 'correlacion_rasgos.png',
                   'similitud_fuentes.csv', 'similitud_fuentes.png', 'similitud_particiones.csv',
                   'similitud_particiones.png'):
        assert (tmp_path / nombre).is_file() and (tmp_path / nombre).stat().st_size > 0, nombre
    with (tmp_path / 'similitud_fuentes.csv').open(encoding='utf-8') as f:
        filas = list(csv.reader(f))
    assert filas[0][1:] == list(FUENTES) and len(filas) == len(FUENTES) + 1
    diagonal = [float(filas[i + 1][i + 1]) for i in range(len(FUENTES))]
    assert all(d == pytest.approx(1.0) for d in diagonal)
    with (tmp_path / 'correlacion_rasgos.csv').open(encoding='utf-8') as f:
        rasgos = list(csv.reader(f))[0][1:]
    assert {'caracteres_entrada', 'caracteres_salida', 'tokens', 'cifras', 'citas'} <= set(rasgos)
    assert json.loads((tmp_path / 'calidad.json').read_text(encoding='utf-8'))['pasa'] is True


@pytest.mark.parametrize('cambio, motivo', [
    ('sin_fuente', 'modulos_pit'),
    ('sin_norma', 'VNR'),
    ('nombre_real', 'nombre real'),
    ('fuga', 'fuga'),
])
def test_072_calidad_el_paquete_no_pasa_si_falta_algo(tmp_path, cambio, motivo):
    m = _modulo()
    ejemplos, particiones = _dataset()
    if cambio == 'sin_fuente':
        quitar = {i for i, e in enumerate(ejemplos) if e['fuente'] == 'modulos_pit'}
    elif cambio == 'sin_norma':
        quitar = {i for i, e in enumerate(ejemplos) if e['norma'] == 'VNR'}
    else:
        quitar = set()
    if quitar:
        nuevo = {i: k for k, i in enumerate(i for i in range(len(ejemplos)) if i not in quitar)}
        ejemplos = [e for i, e in enumerate(ejemplos) if i not in quitar]
        particiones = {p: [nuevo[i] for i in idx if i in nuevo] for p, idx in particiones.items()}
    if cambio == 'nombre_real':
        ejemplos[0] = {**ejemplos[0], 'salida': ejemplos[0]['salida'] + ' Empresa Falsa del Sur.',
                       'nombres_reales': ['Empresa Falsa del Sur']}
    if cambio == 'fuga':
        ejemplos.append(dict(ejemplos[particiones['entrenamiento'][0]]))
        particiones['prueba'].append(len(ejemplos) - 1)
    r = m.informe_de_calidad(ejemplos, particiones, tmp_path, fuentes_obligatorias=FUENTES)
    assert r['pasa'] is False
    assert any(motivo in x for x in r['motivos']), r['motivos']


def test_072_calidad_rasgo_constante_no_rompe_la_correlacion(tmp_path):
    m = _modulo()
    ejemplos, particiones = _dataset()
    ejemplos = [{**e, 'tokens': 50} for e in ejemplos]
    r = m.informe_de_calidad(ejemplos, particiones, tmp_path, fuentes_obligatorias=FUENTES)
    assert 'tokens' in r['correlacion']['constantes']
    with (tmp_path / 'correlacion_rasgos.csv').open(encoding='utf-8') as f:
        assert 'nan' not in f.read().lower()

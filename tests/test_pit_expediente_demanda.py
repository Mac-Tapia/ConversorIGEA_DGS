"""Spec 107 T75 y T76 — lo que el armado del expediente deja de la demanda, de las fallas y del unifilar (107:RF-75,
107:RF-76 y 107:RF-82; Norma Tarifas, arts. 5.4 y 8, formatos F-104 a F-107, F-208 y F-212).

Antes, ``armar_expediente`` solo llenaba F-001 a F-003: la demanda, el F-208 y el F-212 tenían su código y sus pruebas
sueltas, pero el expediente los dejaba como plantilla. El caso es el sintético de ``test_pit_armado`` (perfil
inventado); la historia de las ventas se sortea con dos semillas."""
from __future__ import annotations

import copy
import json
import random
from pathlib import Path

import pytest

from test_pit_armado import _armar, _caso


def _historia(rep: int, seed: int) -> dict:
    rng = random.Random(seed)
    primero = rep - 15
    exo = {a: {'pbi': 500 * 1.03 ** (a - primero) * (1 + rng.uniform(-0.02, 0.02)),
               'poblacion': 2e4 * 1.01 ** (a - primero)} for a in range(primero, rep + 31)}
    ventas = {}
    for s in ('SIS-SINT-A', 'SIS-SINT-B'):
        f = rng.uniform(0.3, 1.0)
        ventas[s] = {a: {n: f * k * (exo[a]['pbi'] / 500) * (1 + rng.uniform(-0.01, 0.01))
                         for n, k in (('at', 1e4), ('mt', 3e4), ('bt', 5e4))} for a in range(primero, rep + 1)}
    return {'anio_representativo': rep, 'ventas': ventas, 'exogenas': exo}


def _con_demanda(x, seed):
    """El área declara su fecha de presentación y su historia; sin medida de cabecera, lo demás queda pendiente."""
    anio_1 = int(min(x['anios']))
    (x['espacio'] / 'demanda').mkdir(exist_ok=True)
    (x['espacio'] / 'demanda' / 'historia.json').write_text(
        json.dumps(_historia(anio_1 - 1, seed)),
        encoding='utf-8')
    x['perfil'] = copy.deepcopy(x['perfil'])
    area = next(a for a in x['perfil']['pit']['areas'] if a['codigo'] == x['caso']['area'])
    area['demanda'] = {'fecha_presentacion': f'{anio_1}-03-15', 'historia': 'demanda/historia.json'}
    return x


def _cuadros(r):
    return json.loads(Path(r['salidas']['cuadros']).read_text(encoding='utf-8'))


def _relacion(r):
    return {f['fichero'] for f in json.loads(Path(r['salidas']['relacion']).read_text(encoding='utf-8'))}


@pytest.mark.parametrize('seed', (3, 17))
def test_107_rf82_el_expediente_lleva_la_proyeccion_de_ventas_y_su_sustento(tmp_path, seed):
    """107:RF-82 — con la historia que declara el área, el expediente llena F-104 a F-107 (historia, tendencias y
    econométrico) y deja el cálculo de sustento con el Año Representativo citado (art. 3.1) en la relación (art. 5.4);
    lo que el área no declara (la medida de cabecera) queda pendiente con su causa."""
    x = _con_demanda(_caso(tmp_path), seed)
    r = _armar(x)
    cuadros = {c['cuadro'] for c in _cuadros(r)}
    assert {'F-104', 'F-106', 'F-107'} <= cuadros, sorted(cuadros)
    assert 'demanda_sustento.json' in _relacion(r)
    sustento = json.loads((Path(r['carpeta']) / 'demanda_sustento.json').read_text(encoding='utf-8'))
    assert sustento['anio_representativo']['anio'] == int(min(x['anios'])) - 1
    assert sustento['anio_representativo']['regla'] == 'pit.norma_tarifas.3.1'
    assert set(sustento['proyeccion_ventas']['ventas']) == {'SIS-SINT-A', 'SIS-SINT-B'}
    assert any('.medicion' in p and 'F-101 a F-103' in p for p in r['pendientes_del_armado']), r['pendientes_del_armado']
    sin = _armar(_caso(tmp_path / 'sin'))
    assert not {'F-104', 'F-106', 'F-107'} & {c['cuadro'] for c in _cuadros(sin)}
    assert any('.demanda' in p and 'plantilla' in p for p in sin['pendientes_del_armado'])


def test_107_rf76_el_f208_sale_de_la_estadistica_de_fallas_del_area(tmp_path):
    """107:RF-76 — F-208: con la estadística de fallas que declara el área, el expediente llena el formato con su
    fuente y su huella; sin ella, sale como plantilla y lo dice en los pendientes."""
    x = _caso(tmp_path)
    fallas = {'interrupciones': [{'nominacion': 'L-SINT-1', 'fecha': '2001-03-04', 'hora_inicio': '10:00',
                                  'hora_fin': '11:30', 'tipo': 'Forzada', 'ens_kwh': 321.0}],
              'indices': [{'nominacion': 'L-SINT-1', 'saifi': 2.0, 'saidi': 3.5, 'saifi_tolerancia': 3.0,
                           'saidi_tolerancia': 4.0}],
              'barras': []}
    (x['espacio'] / 'fallas.json').write_text(json.dumps(fallas), encoding='utf-8')
    sin = _armar(x)
    assert not any(c['cuadro'] == 'F-208' for c in _cuadros(sin))
    assert any('fallas' in p and 'F-208' in p for p in sin['pendientes_del_armado'])
    x['perfil'] = copy.deepcopy(x['perfil'])
    next(a for a in x['perfil']['pit']['areas'] if a['codigo'] == x['caso']['area'])['fallas'] = 'fallas.json'
    con = _armar(x, periodo='2025-2030')
    celdas = [c for c in _cuadros(con) if c['cuadro'] == 'F-208']
    assert any(c['valor'] == 321.0 for c in celdas) and any(c['valor'] == 'SI' for c in celdas)
    assert all(c['traza']['fuente']['nombre'] == 'fallas.json' for c in celdas)
    assert not any('fallas' in p and 'F-208' in p for p in con['pendientes_del_armado'])


def test_107_rf75_el_f212_del_expediente_con_el_flujo_de_cada_alternativa(tmp_path):
    """107:RF-75 — F-212: el expediente con comparación lleva el unifilar de la alternativa en su año 1 (la elegida),
    con su flujo, en la relación de sustento; los años del formato sin demanda proyectada (el 5, el 10…) quedan
    pendientes con su causa, sin dibujarse."""
    x = _caso(tmp_path)
    r = _armar(x)
    assert 'unifilar/F-212_unifilar.dxf' in _relacion(r), sorted(_relacion(r))
    import ezdxf

    doc = ezdxf.readfile(Path(r['carpeta']) / 'unifilar' / 'F-212_unifilar.dxf')
    anio_1 = int(min(x['anios']))
    assert f'refuerzo {anio_1}' in doc.layouts.names()
    assert any(f'F-212 refuerzo, año {anio_1 + 9}' in p and 'sin demanda' in p for p in r['pendientes_del_armado'])


@pytest.mark.parametrize('seed', (3, 17))
def test_107_rf82_la_cadena_entera_de_la_demanda_llena_f101_a_f122(tmp_path, monkeypatch, seed):
    """107:RF-82 — con la medida de cabecera, la historia y las cargas nuevas que declara el área, la demanda del
    expediente sale encadenada en el orden del art. 8: F-101 a F-103 de la medida del Año Representativo, F-104 a F-107
    de la proyección, F-108 a F-112 de la cadena regulatoria, F-113 a F-118 de los usuarios y F-119 a F-122 del resumen,
    con la demanda coincidente con el SEIN de cada año para las pérdidas (107:RF-74). La medida se sustituye por curvas
    sintéticas; el registro es el real (la máxima del SEIN de 2025 y las pérdidas de una fijación vigente)."""
    from datetime import datetime
    import importlib.util

    assert importlib.util.find_spec('convertersmartgrid.adaptadores.pit.demanda_expediente') is not None, \
        'el armado no encadena la demanda: falta convertersmartgrid.adaptadores.pit.demanda_expediente (107 T75)'
    from test_pit_demanda import _area, _curva, _leer_falso, _registro_real_y_empresa, FECHA_FIJACION
    from convertersmartgrid.adaptadores import pronostico_demanda
    from convertersmartgrid.adaptadores.pit.demanda_expediente import fuentes_de_demanda
    from convertersmartgrid.adaptadores.pit.llenado import llenar_formatos
    from convertersmartgrid.aplicacion.pit.red_area import RedArea

    registro, empresa, _ = _registro_real_y_empresa()
    t0 = datetime(2025, 3, 26, 18, 45)
    leidas = {a: {'curva': _curva(v, desde=t0), 'fuente': {'medidor': a}}
              for a, v in (('A1', [8, 8, 4, 2]), ('A2', [2, 2, 1, 1]))}
    monkeypatch.setattr(pronostico_demanda, 'curvas_de_cabecera', _leer_falso(leidas, [], []))
    area = _area({'SA': ('A1', 'A2')})
    red = RedArea('AREA-S', elementos={'barra': [{'id': 'BA', 'set': 'SA', 'rol': 'carga', 'kv': 10.0}],
                                       'trafo2': [{'id': 'TA', 'set': 'SA', 'hv': 'HA', 'lv': 'BA'}]})
    raiz = tmp_path / 'ws'
    raiz.mkdir()
    (raiz / 'cabecera.xlsx').write_bytes(b'sintetico')
    historia = _historia(2025, seed)
    historia['ventas'] = {'SIS': historia['ventas']['SIS-SINT-A']}
    (raiz / 'historia.json').write_text(json.dumps(historia), encoding='utf-8')
    (raiz / 'cargas.json').write_text(json.dumps([{'descripcion': 'Carga nueva sintética', 'sed': 'SED-X',
                                                   'alimentador': 'A1', 'kw': 1000.0, 'anio_ingreso': 2027}]),
                                      encoding='utf-8')
    perfil = {'pit': {'areas': [{'codigo': 'AREA-S', 'sistemas_electricos': {'SIS': ['SA']}, 'demanda': {
        'fecha_presentacion': '2026-04-01', 'empresa': empresa, 'historia': 'historia.json', 'cargas_nuevas': 'cargas.json',
        'medicion': {'libros': ['cabecera.xlsx'], 'convencion': 'inicio'}}}]}}
    carpeta = tmp_path / 'exp'
    carpeta.mkdir()
    r = fuentes_de_demanda(raiz, perfil, registro, area, red, carpeta, anio_0=2025, fecha=FECHA_FIJACION)
    assert {'demanda_3b', 'historia', 'tendencias', 'econometrico', 'cadena', 'usuarios', 'resumen'} <= set(r['fuentes']), \
        (sorted(r['fuentes']), r['pendientes'])
    hecho = llenar_formatos(registro, r['fuentes'], FECHA_FIJACION)
    estados = {f['codigo']: f['estado'] for f in hecho['formatos']}
    llenos = [f'F-{n}' for n in range(101, 123)]
    assert [c for c in llenos if estados.get(c) != 'llenado'] == [], {c: estados.get(c) for c in llenos}
    assert sorted(r['demanda_sein']) == list(range(2025, 2056)) and set(r['demanda_sein'][2030]) == {'BA'}
    assert r['demanda_sein'][2030]['BA'] > 0
    sustento = json.loads((carpeta / 'demanda_sustento.json').read_text(encoding='utf-8'))
    assert {'anio_representativo', 'medida_anio_representativo', 'proyeccion_ventas', 'cadena'} <= set(sustento)


def test_107_rf328_el_f100_publicado_es_el_libro_de_demanda_del_expediente(tmp_path):
    """107:RF-328 — la demanda del estudio sale de un F-100 publicado: el libro va entero al expediente, su F-120 alimenta las hojas
    por SET y el libro oficial no sale vacío; si la demanda es otra, sigue pidiendo las entradas."""
    import openpyxl
    from types import SimpleNamespace

    from datos_pit_pfd import libro_f100
    from convertersmartgrid.aplicacion import fuentes_empresa
    from convertersmartgrid.adaptadores.pit import procedimiento
    from convertersmartgrid.adaptadores.pit.demanda_expediente import fuentes_de_demanda

    origen = libro_f100(tmp_path / 'F-100_sintetico.xlsx')
    wb = openpyxl.load_workbook(origen)
    wb.copy_worksheet(wb['F-121']).title = 'F-120 (SET)'
    wb.save(origen)
    raiz = tmp_path / 'ws'
    fuentes_empresa.registrar(raiz, 'pit', origen, periodo='2025-2029')
    libro = procedimiento.libro_f100(raiz)
    carpeta = tmp_path / 'exp'
    carpeta.mkdir()
    area = SimpleNamespace(codigo='99')
    del_f100 = [{'alimentador': 'F100:B', 'origen': f'F-121 {libro["ruta"].name}'}]
    r = fuentes_de_demanda(raiz, {}, None, area, None, carpeta, anio_0=2025, proyeccion=del_f100)
    assert r['pendientes'] == [] and (carpeta / libro['nombre']).read_bytes() == libro['ruta'].read_bytes()
    assert libro['nombre'] in r['sustento'] and r['publicada']['hojas'] == ['F-121', 'F-120 (SET)']
    fila = next(f for f in r['resumen']['filas']['F-120'] if f['barra'] == 'ABC010')
    leida = next(f for f in libro['formato']['filas'] if f['barra'] == 'ABC010')
    assert fila['potencia_mw'] == leida['serie'][1:]                       # desde el año 0 pedido, no desde el del libro
    for otra in ([{'alimentador': 'A1'}], ()):
        r = fuentes_de_demanda(raiz, {}, None, area, None, carpeta, anio_0=2025, proyeccion=otra)
        assert r['publicada'] is None and 'no declara las entradas' in r['pendientes'][0]

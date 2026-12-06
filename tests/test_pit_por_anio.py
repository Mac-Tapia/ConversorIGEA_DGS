"""Spec 107, RF-44 a RF-51 (T63) — el PIT año a año, con la metodología de los estudios por año del corto plazo y del
PIDE, y lo propio del PIT desde la norma: los años y el horizonte del registro, la demanda del estudio PIT de cada año,
las obras heredadas con su año de entrada, la búsqueda solo para lo que no cumple y la definitiva cuando la corta deja
de aguantar. Perfiles A y B sintéticos (``tests/datos_pit.py``), registros y costos sintéticos: nada de un área."""
from __future__ import annotations

import copy
import importlib.util
import json
import math
import threading
from pathlib import Path

import pytest

from datos_pit import perfil_a, perfil_b

from convertersmartgrid.adaptadores.pit import unifilar
from convertersmartgrid.adaptadores.pit.por_anio import (CASOS, anios_del_estudio, estudiar_por_anios,
                                                         para_programa)
from convertersmartgrid.aplicacion.costos_fuentes import Costo, FuenteCostos, TablaCostos
from convertersmartgrid.aplicacion.pit.red_area import desde_ambito
from convertersmartgrid.dominio.pit import PitError
from convertersmartgrid.dominio.pit.ambito import areas_del_perfil, reunir
from convertersmartgrid.dominio.pit.programa import programar
from convertersmartgrid.dominio.registro_normativo import cargar_registro

RAIZ = Path(__file__).resolve().parents[1]
MONEDA = 'XTS'
LIMITES = {'cargabilidad_max_pct': {'valor': 100.0}, 'tension_min_pu': {'valor': 0.5},
           'tension_max_pu': {'valor': 1.5}}


def _registro(tmp_path, anios=(1, 2, 3), horizonte=10, sin=()):
    """Un registro sintético con los años de la programación y el horizonte que se pidan; ``sin``: claves que no trae.
    El N-1 solo por encima de una demanda que ningún elemento sintético alcanza, para estudiar el caso base."""
    def regla(clave, valor):
        return {'clave': clave, 'valor': valor, 'cita_literal': f'«{clave}»', 'pagina': '1'}
    reglas = [regla('pit.anios_programacion_demanda', list(anios)), regla('pit.horizonte_alternativas_anios', horizonte),
              regla('pit.vida_util_anios', 25), regla('pit.coym_pct', 3.0), regla('pit.tasa_actualizacion', 0.11),
              regla('pit.n1_demanda_min_mw', 1e9),
              regla('pit.criterio_alternativas', 'minimo_costo_total_inversion_coym_perdidas'),
              regla('pit.costo_total', 'valor_presente'), regla('pit.coym_metodo', 'porcentaje_de_la_inversion'),
              regla('pit.tasa_actualizacion_fuente', 'sintética')]
    reglas = [r for r in reglas if r['clave'] not in sin]
    carpeta = tmp_path / f'reg_{"_".join(map(str, anios))}_{len(sin)}'
    carpeta.mkdir(exist_ok=True)
    (carpeta / 'r.json').write_text(json.dumps({'esquema': 'registro_normativo_v1', 'normas': [
        {'acto': 'SINT-PIT', 'titulo': 'Norma sintética', 'estado_juridico': 'vigente_comprobada', 'sha256': 'a' * 64,
         'vigencia_desde': '2001-01-01', 'reglas': reglas}]}), encoding='utf-8')
    return cargar_registro(carpeta)


def _tablas():
    fuente = FuenteCostos('Módulos sintéticos', 'transmision', 'SINT-001', 2001, MONEDA, 'https://ejemplo.invalid',
                          '2001-01-01', 'f' * 64)
    filas = {('TP-SINT', '', '', ''): Costo('TP-SINT', '', '', '', 'Módulo sintético', {'total': 900.0}, fuente,
                                            unidad='u')}
    return {'transmision': TablaCostos(fuente, filas)}


def _caso(perfil, seed, factores):
    """El área con sus líneas holgadas (el estudio mira el transformador de una SET) y la demanda de cada año: la SET
    objetivo con ``factores[k]`` veces su transformación en el año k del horizonte y las demás con el 30 %."""
    caso = perfil(seed)
    elementos = copy.deepcopy(caso['elementos'])
    for e in elementos:
        if e['tipo'] == 'linea' and 'r_ohm_per_km' in e:
            e['max_i_ka'] = 5.0
    area = areas_del_perfil(caso['perfil'], caso['area'])[0]
    red = desde_ambito(reunir(area, elementos))
    trafo = {t['set']: t for t in red.de_tipo('trafo2')}
    objetivo = next(s for s in area.set_alimentadores if s in trafo)
    a0 = caso['anios'][0]
    filas = []
    for k, f in factores.items():
        for s, alims in area.set_alimentadores.items():
            mva = trafo[s]['sn_mva'] if s in trafo else 10.0
            p = (f if s == objetivo else 0.3) * mva * 1000 / len(alims)
            filas += [{'alimentador': a, 'anio_calendario': a0 + k - 1, 'p_kw': round(p, 1), 'q_kvar': 0.0}
                      for a in alims]
    return {'area': area, 'red': red, 'filas': filas, 'a0': a0, 'set': objetivo, 'trafo': trafo[objetivo],
            'otra_set': next((s for s in area.set_alimentadores if s != objetivo), objetivo)}


def _paralelo(x, nombre, *, escala=1.0, cantidad=1.0, **extra):
    t = x['trafo']
    nuevo = {**t, 'id': f'{t["id"]}-{nombre}', 'sn_mva': t['sn_mva'] * escala}
    return {'nombre': nombre, 'atiende': [t['id']], **extra,
            'cambios': [{'accion': 'alta', 'elemento': nuevo, 'titular': t['titular'], 'instalacion': x['set'],
                         'descripcion': f'transformador en paralelo ({nombre})',
                         'costo': {'codigo': 'TP-SINT', 'cantidad': cantidad, 'unidad': 'u'}}]}


def _otra(x):
    """Más barata, pero atiende un elemento que cumple: no se busca para lo que ya cumple (RF-46)."""
    linea = next(e for e in x['red'].de_tipo('linea') if 'r_ohm_per_km' in e)
    return {'nombre': 'otra', 'atiende': [linea['id']],
            'cambios': [{'accion': 'alta', 'elemento': {**linea, 'id': f'{linea["id"]}-otra'},
                         'titular': linea['titular'], 'instalacion': '', 'descripcion': 'línea en paralelo',
                         'costo': {'codigo': 'TP-SINT', 'cantidad': 0.1, 'unidad': 'u'}}]}


def _anios(x, n):
    return [x['a0'] + k for k in range(n)]


def test_107_rf51_los_anios_y_el_horizonte_salen_del_registro(tmp_path):
    """107:RF-51 — los mismos años pedidos con dos registros de programación distinta dan años distintos (el año 1 es
    el primero pedido), y sin la regla de los años o del horizonte el estudio no corre y nombra la que falta."""
    x = _caso(perfil_a, 7, {1: 0.4, 2: 0.4, 3: 0.4})
    pedidos = _anios(x, 3)
    tres = estudiar_por_anios(x['area'], x['red'], x['filas'], pedidos, LIMITES, _registro(tmp_path, (1, 2, 3)), [],
                              _tablas())
    dos = estudiar_por_anios(x['area'], x['red'], x['filas'], pedidos, LIMITES, _registro(tmp_path, (1, 3)), [],
                             _tablas())
    assert [f['anio'] for f in tres.anios] == pedidos
    assert [f['anio'] for f in dos.anios] == [pedidos[0], pedidos[2]]
    assert [f['carpeta'] for f in dos.anios] == ['PIT/Año 01', 'PIT/Año 03']
    assert anios_del_estudio(_registro(tmp_path, (1, 2, 3), horizonte=7), pedidos)['horizonte'] == 7
    for falta in ('pit.anios_programacion_demanda', 'pit.horizonte_alternativas_anios'):
        with pytest.raises(PitError, match=falta):
            estudiar_por_anios(x['area'], x['red'], x['filas'], pedidos, LIMITES,
                               _registro(tmp_path, sin=(falta,)), [], _tablas())


@pytest.mark.parametrize('perfil,seed', [(perfil_a, 11), (perfil_b, 23)])
def test_107_rf47_la_obra_del_anio_2_va_en_con_proyecto_desde_el_2_y_no_en_el_1(tmp_path, perfil, seed):
    """107:RF-44, RF-46, RF-47, RF-49, RF-50 — la SET objetivo se sobrecarga desde el año 2: la obra entra ese año y
    está en el «Con proyecto» de los años 2 y 3, no en el del 1 ni en «Sin proyecto» ni en «Cargas nuevas» de ningún
    año. La alternativa más barata que atiende otro elemento no se elige. El año de entrada llega al programa (RF-6) y
    al unifilar (RF-15), y la tabla da obra → año → caso y escenario en la carpeta del año."""
    x = _caso(perfil, seed, {1: 0.5, 2: 1.2, 3: 1.4})
    a1, a2, a3 = _anios(x, 3)
    e = estudiar_por_anios(x['area'], x['red'], x['filas'], [a1, a2, a3], LIMITES, _registro(tmp_path),
                           [_otra(x), _paralelo(x, 'paralelo', cantidad=2.0)], _tablas())
    assert [o.nombre for o in e.obras] == ['paralelo'] and e.obras[0].anio_entrada == a2
    por = {f['anio']: f['casos'] for f in e.anios}
    assert set(por[a1]) == set(CASOS) and {c['caso'] for c in por[a1].values()} == set(CASOS.values())
    assert por[a1]['con']['obras'] == [] and por[a2]['con']['obras'] == ['paralelo'] == por[a3]['con']['obras']
    assert all(por[a][r]['obras'] == [] for a in (a1, a2, a3) for r in ('sin', 'cargas'))
    assert e.obras_del_anio(a1) == [] and e.obras_del_anio(a3) == ['paralelo']
    assert all(por[a]['con']['cumple'] for a in (a1, a2, a3)) and not e.no_cumplen
    assert x['trafo']['id'] in {p['elemento'] for p in por[a2]['sin']['problemas']}
    cambios = e.cambios_programados()
    assert {c['anio'] for c in cambios} == {a2}
    ingresos, _avisos = unifilar.ingresos_de(cambios)
    assert ingresos == {f'{x["trafo"]["id"]}-paralelo': a2}
    programa = programar(x['area'], [para_programa(c) for c in cambios])
    assert [(f.anio, f.accion, f.elemento) for f in programa.filas] == [(a2, 'alta', f'{x["trafo"]["id"]}-paralelo')]
    assert e.tabla_de_obras() == [{'obra': 'paralelo', 'anio_entrada': a2, 'caso': 'Con proyecto',
                                   'escenario': f'Con proyecto · año 02 ({a2})', 'carpeta': 'PIT/Año 02',
                                   'retirada': None, 'definitiva': False}]


def test_107_rf48_la_corta_que_deja_de_aguantar_da_paso_a_la_definitiva(tmp_path):
    """107:RF-48 — la corta (más barata) entra en el año 2; en el 3 lo que falla es lo que ella atiende: deja de
    aguantar, entra la definitiva que la sustituye y la corta sale ese año, con su baja en el programa."""
    x = _caso(perfil_a, 31, {1: 0.5, 2: 1.2, 3: 1.7})
    a1, a2, a3 = _anios(x, 3)
    corta = _paralelo(x, 'corta', escala=0.5, cantidad=1.0)
    definitiva = _paralelo(x, 'definitiva', cantidad=3.0, definitiva=True, sustituye=['corta'])
    e = estudiar_por_anios(x['area'], x['red'], x['filas'], [a1, a2, a3], LIMITES, _registro(tmp_path),
                           [definitiva, corta], _tablas())
    obras = {o.nombre: o for o in e.obras}
    assert obras['corta'].anio_entrada == a2 and obras['corta'].retirada == a3
    assert obras['definitiva'].anio_entrada == a3
    assert e.obras_del_anio(a2) == ['corta'] and e.obras_del_anio(a3) == ['definitiva']
    assert any('«corta» dejó de aguantar' in a for a in e.avisos)
    assert not e.no_cumplen
    bajas = [c for c in e.cambios_programados() if c['accion'] == 'baja']
    assert [(c['anio'], c['elemento']['id'], c['descripcion']) for c in bajas] == [
        (a3, f'{x["trafo"]["id"]}-corta', 'sale por definitiva')]


def test_107_rf45_la_demanda_de_cada_anio_es_la_del_estudio_pit(tmp_path):
    """107:RF-45 — cada caso de cada año lleva la demanda de diagnóstico de ese año del estudio PIT; las cargas nuevas
    entran desde su año y se acumulan; la regulatoria (F-112) va al lado por SET, sin mezclarse, con su aviso en %."""
    x = _caso(perfil_b, 5, {1: 0.4, 2: 0.45, 3: 0.5})
    a1, a2, a3 = _anios(x, 3)
    alim = x['area'].set_alimentadores[x['otra_set']][0]
    nueva = {'nombre': 'CN-1', 'alimentador': alim, 'anio': a2, 'p_kw': 500.0}
    cadena = {'filas': {'F-112': [{'set': x['set'], 'potencia_mw': [None, 1.0, 2.0, 3.0]}]}}
    e = estudiar_por_anios(x['area'], x['red'], x['filas'], [a1, a2, a3], LIMITES, _registro(tmp_path), [],
                           _tablas(), cargas_nuevas=[nueva], cadena=cadena)
    for f in e.anios:
        base = sum(r['p_kw'] for r in x['filas'] if r['anio_calendario'] == f['anio']) / 1000
        extra = 0.5 if f['anio'] >= a2 else 0.0
        casos = f['casos']
        assert math.isclose(casos['sin']['demanda_mw'], base, rel_tol=1e-9)
        assert math.isclose(casos['cargas']['demanda_mw'], base + extra, rel_tol=1e-9)
        assert math.isclose(casos['con']['demanda_mw'], base + extra, rel_tol=1e-9)
        assert math.isclose(sum(f['demanda_diagnostico_set_mw'].values()), base, rel_tol=1e-9)
        assert f['demanda_regulatoria_set_mw'] == {x['set']: float(f['relativo'])}
    assert any('F-112' in a and '%' in a and x['set'] in a for a in e.avisos)


def test_107_rf44_cancelado_entre_anios(tmp_path):
    """107:RF-44 — el estudio por años es cancelable entre años (P7), como el diagnóstico."""
    x = _caso(perfil_a, 3, {1: 0.4, 2: 0.4})
    cancel = threading.Event()
    cancel.set()
    e = estudiar_por_anios(x['area'], x['red'], x['filas'], _anios(x, 2), LIMITES, _registro(tmp_path, (1, 2)), [],
                           _tablas(), cancel=cancel)
    assert e.cancelado and e.anios == []


def test_107_rf11_el_estudio_por_anios_no_lleva_valores_de_un_area():
    """107:RF-11, RF-51 — ``por_anio.py`` no escribe en su código tensiones, años, tasas ni números de área."""
    spec = importlib.util.spec_from_file_location('comprobar_entrega_107', RAIZ / 'tools' / 'comprobar_entrega.py')
    ce = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ce)
    rel = 'src/convertersmartgrid/adaptadores/pit/por_anio.py'
    assert ce.valores_fijos(rel, (RAIZ / rel).read_text(encoding='utf-8')) == []

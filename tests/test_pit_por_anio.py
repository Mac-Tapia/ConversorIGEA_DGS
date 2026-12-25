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
from dataclasses import replace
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


def _registro(tmp_path, anios=(1, 2, 3), horizonte=10, sin=(), extra=()):
    """Un registro sintético con los años de la programación y el horizonte que se pidan; ``sin``: claves que no trae;
    ``extra``: (clave, valor) que añade. El N-1 solo por encima de una demanda que ningún elemento sintético alcanza,
    para estudiar el caso base."""
    def regla(clave, valor):
        return {'clave': clave, 'valor': valor, 'cita_literal': f'«{clave}»', 'pagina': '1'}
    reglas = [regla('pit.anios_programacion_demanda', list(anios)), regla('pit.horizonte_alternativas_anios', horizonte),
              regla('pit.vida_util_anios', 25), regla('pit.coym_pct', 3.0), regla('pit.tasa_actualizacion', 0.11),
              regla('pit.n1_demanda_min_mw', 1e9),
              regla('pit.criterio_alternativas', 'minimo_costo_total_inversion_coym_perdidas'),
              regla('pit.costo_total', 'valor_presente'), regla('pit.coym_metodo', 'porcentaje_de_la_inversion'),
              regla('pit.tasa_actualizacion_fuente', 'sintética')]
    reglas = [r for r in reglas if r['clave'] not in sin] + [regla(k, v) for k, v in extra]
    carpeta = tmp_path / f'reg_{"_".join(map(str, anios))}_{len(sin)}_{len(extra)}'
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
    """107:RF-44, RF-46, RF-47, 107:RF-49, RF-50 — la SET objetivo se sobrecarga desde el año 2: la obra entra ese año y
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


def test_107_t64_la_regla_de_herencia_y_los_casos_son_los_de_la_030(tmp_path, monkeypatch):
    """107:RF-44 / 107:RF-47 — un solo motor por año: los casos del PIT son los de la 030 (``NOMBRE_DEL_CASO``) y la
    regla de qué obras ve cada «Con proyecto» es ``pide_corto_plazo.obras_hasta``; si se cambia la de la 030, cambia
    la del PIT. La retirada de la corta por su definitiva (RF-48) se aplica antes."""
    from convertersmartgrid.adaptadores.pit import por_anio
    from convertersmartgrid.aplicacion import pide_corto_plazo as pcp

    assert por_anio.CASOS == pcp.NOMBRE_DEL_CASO
    filas = [{'obra': 'corta', 'variacion': 'V-corta', 'anio': 2, 'retirada': 3},
             {'obra': 'definitiva', 'variacion': 'V-def', 'anio': 3, 'retirada': None}]
    assert [por_anio.variaciones_del_anio(filas, a) for a in (1, 2, 3)] == [[], ['V-corta'], ['V-def']]
    vistas = []
    monkeypatch.setattr(por_anio, 'obras_hasta', lambda f, a: vistas.append(a) or pcp.obras_hasta(f, a))
    x = _caso(perfil_a, 31, {1: 0.5, 2: 1.2, 3: 1.7})
    a1, a2, a3 = _anios(x, 3)
    corta = _paralelo(x, 'corta', escala=0.5, cantidad=1.0, variacion='Obra_corta')
    definitiva = _paralelo(x, 'definitiva', cantidad=3.0, definitiva=True, sustituye=['corta'])
    e = estudiar_por_anios(x['area'], x['red'], x['filas'], [a1, a2, a3], LIMITES, _registro(tmp_path),
                           [definitiva, corta], _tablas())
    assert vistas and e.obras_del_anio(a2) == ['corta'] and e.obras_del_anio(a3) == ['definitiva']
    plan = por_anio.plan_digsilent_por_anios(e, {a: f'C{a}' for a in (a1, a2, a3)})
    assert [a['carpeta'] for a in plan['anios']] == ['PIT/Año 01', 'PIT/Año 02', 'PIT/Año 03']
    assert {(o['variacion'], o['anio'], o['retirada']) for o in plan['obras']} == {('Obra_corta', a2, a3),
                                                                                  ('definitiva', a3, None)}


def test_107_rf11_el_estudio_por_anios_no_lleva_valores_de_un_area():
    """107:RF-11, RF-51 — ``por_anio.py`` no escribe en su código tensiones, años, tasas ni números de área."""
    spec = importlib.util.spec_from_file_location('comprobar_entrega_107', RAIZ / 'tools' / 'comprobar_entrega.py')
    ce = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ce)
    rel = 'src/convertersmartgrid/adaptadores/pit/por_anio.py'
    assert ce.valores_fijos(rel, (RAIZ / rel).read_text(encoding='utf-8')) == []


# ------------------------------------------------------------------ enganches de la escalera, el plan aprobado y el
# planeamiento (114:RF-78, RF-79, RF-85; 107:RF-150 a RF-152)
def _catalogo():
    from datos_norma import DECLARACION, tablas
    from convertersmartgrid.aplicacion.modulos_estandar import catalogo_de_obras
    return catalogo_de_obras(DECLARACION, tablas()), tablas()


def test_114_rf78_sin_alternativas_la_escalera_del_pit_propone_la_obra_del_anio(tmp_path):
    """114:RF-78, RF-80 — sin alternativas del operador, el estudio por años sube la escalera del PIT con los módulos
    del catálogo: la obra entra en el año en que la SET se sobrecarga, el «Con proyecto» cumple y la escalera queda
    para confirmarla en DIgSILENT. Sin catálogo, ningún año tiene obra y se dice por qué."""
    from convertersmartgrid.adaptadores.pit.escalera import EscaleraPit, confirmacion_en_digsilent
    x = _caso(perfil_a, 11, {1: 0.5, 2: 1.2, 3: 1.4})
    a1, a2, a3 = _anios(x, 3)
    cat, tab = _catalogo()
    e = estudiar_por_anios(x['area'], x['red'], x['filas'], [a1, a2, a3], LIMITES, _registro(tmp_path), [], tab,
                           catalogo=cat)
    assert e.escaleras and e.escaleras[0]['anio'] == a2
    assert e.obras and e.obras[0].anio_entrada == a2 and e.obras[0].variacion.startswith(f'PIT_{a2}_')
    assert all(c['costo']['codigo'] == 'TP-SINT' for c in e.obras[0].cambios)
    por = {f['anio']: f['casos'] for f in e.anios}
    assert por[a2]['con']['cumple'] and por[a1]['con']['obras'] == []
    plan = confirmacion_en_digsilent(EscaleraPit(**e.escaleras[0]['resultado']), proyecto='AD99_copia_prueba',
                                     casos_por_anio={a: f'C{a}' for a in (a1, a2, a3)})
    assert plan['elegida'] and plan['altas']
    sin = estudiar_por_anios(x['area'], x['red'], x['filas'], [a1, a2, a3], LIMITES, _registro(tmp_path), [], tab)
    assert not sin.obras and any('pit.modulos_obra' in a for a in sin.avisos)


def test_114_rf85_las_obras_del_pit_aprobado_entran_como_vinculantes_del_estudio_por_anios(tmp_path):
    """114:RF-79, RF-85 — el F-305 del PIT aprobado entra en el estudio por años como vinculante desde su año: cada
    año lo lista y la escalera no vuelve a proponer el transformador de esa SET."""
    x = _caso(perfil_a, 11, {1: 0.5, 2: 1.2, 3: 1.4})
    a1, a2, a3 = _anios(x, 3)
    cat, tab = _catalogo()
    plan = {'libro': 'F-300.xlsx', 'hoja': 'F-305 Alt1', 'sha256': 'b' * 64,
            'obras': [{'anio': a1, 'instalacion': f'SET {x["set"]}', 'escalon': 'transformador', 'modulo': 'TP-SINT',
                       'elemento': 'Transformador', 'codigo': 'SE001', 'nombre': 'Transformador'}]}
    e = estudiar_por_anios(x['area'], x['red'], x['filas'], [a1, a2, a3], LIMITES, _registro(tmp_path), [], tab,
                           catalogo=cat, plan_aprobado=plan)
    assert [v['origen'] for v in e.vinculantes] == ['pit_aprobado']
    assert all(f['vinculantes'] == [e.vinculantes[0]['nombre']] for f in e.anios)
    altas = {(c['elemento'].get('set'), c.get('tipo_obra')) for o in e.obras for c in o.cambios}
    assert (x['set'], 'transformador') not in altas
    assert any('repiten una obra vinculante' in a for a in e.avisos)


def test_107_rf151_rf150_las_bajas_salen_de_su_anio_y_el_horizonte_de_la_norma(tmp_path):
    """107:RF-150, RF-151 — una baja con su documento sale de la red desde su año (no antes) y el horizonte objetivo de
    la norma queda en el estudio; sin las reglas, el estudio sigue entero y lo dice."""
    x = _caso(perfil_a, 7, {1: 0.4, 2: 0.4, 3: 0.4})
    a1, a2, a3 = _anios(x, 3)
    linea = next(e for e in x['red'].de_tipo('linea') if 'r_ohm_per_km' in e)
    bajas = [{'id': linea['id'], 'anio_baja': a2, 'documento': 'DOC-SINT-1'}]
    extra = (('pit.norma_tarifas.11.7', 'bajas'), ('pit.norma_tarifas.5.9.4', 'programación'),
             ('pit.horizonte_demanda_anios', 30))
    e = estudiar_por_anios(x['area'], x['red'], x['filas'], [a1, a2, a3], LIMITES, _registro(tmp_path, extra=extra),
                           [], _tablas(), bajas=bajas)
    assert e.planeamiento['bajas'] == {a1: [], a2: [linea['id']], a3: [linea['id']]}
    assert e.planeamiento['horizonte']['objetivo'] == 30
    sin = estudiar_por_anios(x['area'], x['red'], x['filas'], [a1, a2, a3], LIMITES, _registro(tmp_path), [],
                             _tablas(), bajas=bajas)
    assert 'bajas' not in sin.planeamiento and len(sin.anios) == 3
    assert any(a.startswith('bajas del área') for a in sin.avisos)
    assert any(a.startswith('horizonte del planeamiento') for a in sin.avisos)


def test_107_rf152_la_alternativa_sin_modulo_estandar_no_entra_al_estudio(tmp_path):
    """107:RF-152 — una alternativa con un alta que no es un Módulo Estándar de la tabla vigente queda fuera del
    estudio por años y se dice; con la regla, la que sí lo es entra."""
    x = _caso(perfil_a, 11, {1: 0.5, 2: 1.2, 3: 1.4})
    a1, a2, a3 = _anios(x, 3)
    menor = _paralelo(x, 'menor', cantidad=2.0)
    menor['cambios'][0]['costo'] = {'codigo': 'XX-NO-MODULO', 'cantidad': 1.0, 'unidad': 'u'}
    reg = _registro(tmp_path, extra=(('pit.norma_tarifas.11.6', 'módulo mínimo'),))
    e = estudiar_por_anios(x['area'], x['red'], x['filas'], [a1, a2, a3], LIMITES, reg,
                           [menor, _paralelo(x, 'paralelo', cantidad=2.0)], _tablas())
    assert [o.nombre for o in e.obras] == ['paralelo']
    assert any('«menor» queda fuera' in a for a in e.avisos)


def test_107_rf272_el_n1_repartido_da_lo_mismo_que_en_serie():
    """107:RF-272 — las contingencias entre dos procesos salen en el mismo orden y con los mismos números que en serie, y
    en una red pequeña no se arrancan procesos."""
    from convertersmartgrid.adaptadores.pit.diagnostico import agregar_demanda
    from convertersmartgrid.adaptadores.pit.motores import RepartoN1, procesos_del_n1

    x = _caso(perfil_a, 11, {1: 0.9})
    cargas = agregar_demanda(x['area'], x['red'], x['filas'])[x['a0']]
    ids = [e['id'] for t in ('linea', 'trafo2') for e in x['red'].de_tipo(t)][:4]
    with RepartoN1(1) as serie, RepartoN1(2) as reparto:
        uno, dos = serie(x['red'], cargas, 'abierto', ids), reparto(x['red'], cargas, 'abierto', ids)
        assert reparto.avisos == []
    assert uno == dos and [r.fuera for r in dos] == [(i,) for i in ids]
    assert procesos_del_n1(x['red']) == 1


def test_107_rf272_si_los_procesos_caen_se_calcula_en_serie_y_se_dice(monkeypatch):
    """107:RF-272 — el reparto acelera, no decide: sin procesos, el mismo resultado y un aviso con la causa."""
    from convertersmartgrid.adaptadores.pit import motores
    from convertersmartgrid.adaptadores.pit.diagnostico import agregar_demanda

    def cae(*_a, **_k):
        raise OSError('sin memoria')

    monkeypatch.setattr(motores, 'ProcessPoolExecutor', cae)
    x = _caso(perfil_a, 11, {1: 0.9})
    cargas = agregar_demanda(x['area'], x['red'], x['filas'])[x['a0']]
    ids = [e['id'] for e in x['red'].de_tipo('trafo2')][:2]
    n1 = motores.RepartoN1(4)
    assert [r.fuera for r in n1(x['red'], cargas, 'abierto', ids)] == [(i,) for i in ids]
    assert len(n1.avisos) == 1 and 'sin memoria' in n1.avisos[0]


def test_107_rf272_el_mismo_estado_se_diagnostica_una_vez(tmp_path, monkeypatch):
    """107:RF-272 — sin cargas nuevas ni obras, los tres casos del año son la misma red con la misma demanda."""
    from convertersmartgrid.adaptadores.pit import por_anio

    veces = []
    real = por_anio.diagnosticar
    monkeypatch.setattr(por_anio, 'diagnosticar', lambda *a, **k: veces.append(a[3]) or real(*a, **k))
    x = _caso(perfil_a, 11, {1: 0.3, 2: 0.3, 3: 0.3})
    e = estudiar_por_anios(x['area'], x['red'], x['filas'], _anios(x, 3), LIMITES, _registro(tmp_path), [], {})
    assert not e.no_cumplen and veces == [[a] for a in _anios(x, 3)]


@pytest.mark.parametrize(('factor', 'con_n1', 'falla'), [(0.3, False, None), (0.3, True, 'N-1'), (5.0, True, 'base')])
def test_107_rf293_hasta_fallar_responde_lo_mismo_con_menos_flujos(tmp_path, factor, con_n1, falla):
    """107:RF-293 — pararse en la primera violación da el mismo «cumple» que el diagnóstico entero: el que cumple es
    idéntico, y el que no, se corta en su primera violación, del caso base o del N-1."""
    from convertersmartgrid.adaptadores.pit.diagnostico import diagnosticar
    from convertersmartgrid.adaptadores.pit.por_anio import _problemas

    x = _caso(perfil_a, 11, {1: factor})
    registro = _registro(tmp_path, sin=('pit.n1_demanda_min_mw',) if con_n1 else ())
    entero, corto = (diagnosticar(x['area'], x['red'], x['filas'], [x['a0']], LIMITES, registro=registro,
                                  anios_resueltos=True, hasta_fallar=h).anios[0] for h in (False, True))
    if falla is None:
        assert corto == entero and not _problemas(entero)
        return
    assert _problemas(entero)[0]['caso'].startswith(falla) and _problemas(corto)[0] == _problemas(entero)[0]
    n = len(corto.contingencias)
    assert n < len(entero.contingencias) and corto.contingencias == entero.contingencias[:n]
    assert (n == 0) == (falla == 'base')


def test_107_rf293_primero_la_contingencia_que_descarto_la_red_anterior(tmp_path):
    """107:RF-293 — la contingencia que descartó una red se mira primero en la siguiente: el mismo «cumple» con menos flujos; y
    la red que cumple da el resultado entero en el orden de siempre."""
    from convertersmartgrid.adaptadores.pit.diagnostico import diagnosticar
    from convertersmartgrid.adaptadores.pit.motores import RepartoN1
    from convertersmartgrid.adaptadores.pit.red_pandapower import calcular

    x = _caso(perfil_a, 11, {1: 0.3})
    registro, n1 = _registro(tmp_path, sin=('pit.n1_demanda_min_mw',)), RepartoN1()
    uno = lambda limites, h, r=n1: diagnosticar(x['area'], x['red'], x['filas'], [x['a0']], limites, registro=registro,  # noqa: E731
                                                anios_resueltos=True, hasta_fallar=h, n1=r).anios[0]
    primera, segunda = uno(LIMITES, True), uno(LIMITES, True)
    assert primera.contingencias[-1].violaciones and len(segunda.contingencias) == 1 <= len(primera.contingencias)
    assert segunda.contingencias[0] == primera.contingencias[-1] and n1.fallidas == [primera.contingencias[-1].fuera[0]]

    class Malla(RepartoN1):            # una red mallada: ninguna salida deja nada fuera de norma
        def __call__(self, red, cargas, motor, ids):
            return [replace(calcular(red, cargas), fuera=(i,)) for i in ids]
    con, sin = Malla(), Malla()
    con.fallidas[:] = [c.fuera[0] for c in reversed(uno(LIMITES, False).contingencias)]
    assert len(con.fallidas) > 1 and uno(LIMITES, True, con) == uno(LIMITES, True, sin) == uno(LIMITES, False, sin)


def test_107_rf293_el_avance_dice_el_anio_antes_de_estudiarlo(tmp_path):
    """107:RF-293 — el estudio por años dice qué año empieza y cuántos son."""
    x = _caso(perfil_a, 11, {1: 0.3, 2: 0.3})
    vistos = []
    estudiar_por_anios(x['area'], x['red'], x['filas'], _anios(x, 2), LIMITES, _registro(tmp_path), [], {},
                       on_progress=lambda i, n, a: vistos.append((i, n, a)))
    a1, a2 = _anios(x, 2)
    assert vistos == [(1, 2, a1), (2, 2, a2)]


def test_107_rf273_cancelar_a_mitad_de_un_anio_deja_los_anteriores(tmp_path, monkeypatch):
    """107:RF-273 — la cancelación se atiende entre contingencias: el año a medias no se entrega y los anteriores sí."""
    from convertersmartgrid.adaptadores.pit import motores

    x = _caso(perfil_a, 11, {1: 0.3, 2: 0.3, 3: 0.3})
    a1, a2, a3 = _anios(x, 3)
    cancel, real, vistas = threading.Event(), motores.ejecutar, []

    def ejecutar(estudio, red, cargas, **k):
        if estudio == 'n_1':
            vistas.append(k['fuera'])
            if len(vistas) == por_anio_n1 + 1:
                cancel.set()
        return real(estudio, red, cargas, **k)

    por_anio_n1 = len(x['red'].de_tipo('linea')) + len(x['red'].de_tipo('trafo2')) + len(x['red'].de_tipo('trafo3'))
    monkeypatch.setattr(motores, 'ejecutar', ejecutar)
    e = estudiar_por_anios(x['area'], x['red'], x['filas'], [a1, a2, a3], LIMITES,
                           _registro(tmp_path, sin=('pit.n1_demanda_min_mw',)), [], {}, cancel=cancel)
    assert e.cancelado and [a['anio'] for a in e.anios] == [a1]
    assert any(f'cancelado en el año {a2}' in a for a in e.avisos)
    assert len(vistas) == por_anio_n1 + 1


def test_107_rf274_la_barra_sin_tension_cuenta_solo_con_demanda():
    """107:RF-274 — una barra aislada sin carga se nombra y no cuenta; la misma barra con demanda es un incumplimiento."""
    from convertersmartgrid.adaptadores.pit.diagnostico import agregar_demanda, diagnosticar

    x = _caso(perfil_a, 11, {1: 0.3})
    barra = next(b for b in x['red'].de_tipo('barra') if b.get('rol') == 'carga')
    x['red'].elementos['barra'].append({**barra, 'id': 'MUERTA', 'nombre': 'MUERTA', 'rol': None, 'set': None})
    cargas = agregar_demanda(x['area'], x['red'], x['filas'])[x['a0']]

    def base(demanda):
        return diagnosticar(x['area'], x['red'], [], [x['a0']], LIMITES, anios_resueltos=True,
                            demanda={x['a0']: demanda}).anios[0].base

    sin, con = base(cargas), base({**cargas, 'MUERTA': (0.5, 0.1)})
    assert 'MUERTA' in sin.sin_tension and not [v for v in sin.violaciones if v['elemento'] == 'MUERTA']
    assert [v['magnitud'] for v in con.violaciones if v['elemento'] == 'MUERTA'] == ['sin_tension']


def _n1_declarado(**otros):
    return {'pit': {'limites': {'cargabilidad_max_pct': 100.0}, 'n1': {
        'elementos': ['linea'], 'cargabilidad_max_pct': {'linea': 120.0}, 'tension_desviacion_pu': 0.1,
        'sustento': {'documento': 'Estudio sintético', 'pagina': '6'}, **otros}}}


def test_107_rf275_el_n1_declarado_saca_solo_lo_suyo_con_su_limite():
    """107:RF-275 — con el criterio declarado solo salen líneas, con el 120 % en ellas y el límite de siempre en los
    transformadores, y el diagnóstico cita el documento; sin declararlo, salen también los transformadores."""
    from convertersmartgrid.adaptadores.pit.diagnostico import diagnosticar, limites_del_estudio, limites_n1

    x = _caso(perfil_a, 11, {1: 0.3})
    declarados = limites_del_estudio(None, _n1_declarado())
    tension = {k: LIMITES[k] for k in ('tension_min_pu', 'tension_max_pu')}
    lineas = {e['id'] for e in x['red'].de_tipo('linea')}
    con = diagnosticar(x['area'], x['red'], x['filas'], [x['a0']], {**declarados, **tension}, anios_resueltos=True)
    sin = diagnosticar(x['area'], x['red'], x['filas'], [x['a0']], LIMITES, anios_resueltos=True)
    assert {c.fuera[0] for c in con.anios[0].contingencias} == lineas
    assert {c.fuera[0] for c in sin.anios[0].contingencias} > lineas
    assert any('Estudio sintético, pág. 6' in a for a in con.avisos)
    assert limites_n1(declarados, x['red'])['cargabilidad_por_elemento'] == {i: 120.0 for i in lineas}


def test_107_rf275_sin_sustento_no_vale():
    """107:RF-275 — apartarse del art. 12.3.1 sin documento ni página se rechaza nombrando lo que falta."""
    from convertersmartgrid.adaptadores.pit.diagnostico import limites_del_estudio

    with pytest.raises(PitError, match='sustento'):
        limites_del_estudio(None, _n1_declarado(sustento={'documento': 'Estudio sintético'}))
    with pytest.raises(PitError, match='elementos'):
        limites_del_estudio(None, _n1_declarado(elementos=['barra']))


def test_107_rf276_la_falla_de_una_linea_pide_su_otra_terna():
    """107:RF-276 — la barra que se queda sin servicio en una contingencia se atiende en la línea que falló."""
    from types import SimpleNamespace as N

    from convertersmartgrid.adaptadores.pit.escalera import _escalon_de, violaciones_por_anio

    x = _caso(perfil_a, 11, {1: 0.3})
    linea = x['red'].de_tipo('linea')[0]
    barra = next(b for b in x['red'].de_tipo('barra') if b.get('rol') == 'carga')
    caida = N(caso='N-1', fuera=(linea['id'],), converge=True, barra_debil=None, margen_demanda=None,
              violaciones=[{'elemento': barra['id'], 'magnitud': 'sin_tension', 'valor': None, 'limite': None}])
    sin_solucion = N(caso='N-1 b', fuera=(linea['id'],), converge=False, barra_debil=None, margen_demanda=None,
                     violaciones=[])
    base = N(caso='base', fuera=(), converge=True, violaciones=[])
    lista = violaciones_por_anio(N(anios=[N(anio=1, base=base, contingencias=[caida, sin_solucion])]))[1]
    assert len(lista) == 2 and all(_escalon_de(x['red'], v) == ('terna', linea) for v in lista)


def _con_paralelo(x):
    """La red con el transformador objetivo repetido, los dos con toma automática en su lado de baja."""
    reg = {'reg_lado': 'lv', 'reg_vm_min_pu': 1.0, 'reg_vm_max_pu': 1.04, 'tap_min': -9, 'tap_max': 9, 'tap_neutral': 0,
           'tap_pos': 0, 'tap_step_percent': 1.5, 'tap_side': 'hv'}
    x['trafo'].update(reg)
    x['red'].elementos['trafo2'].append({**x['trafo'], 'id': f'{x["trafo"]["id"]}-B', 'sn_mva': x['trafo']['sn_mva'] / 2})
    return x['trafo']['id'], f'{x["trafo"]["id"]}-B'


def test_107_rf277_los_paralelos_mueven_la_toma_juntos():
    """107:RF-277 — de una en una, la toma de un transformador lleva consigo la de su paralelo, en el mismo sentido y sin
    pasar de su límite; la de otra SET no se toca."""
    import pandas as pd

    from convertersmartgrid.adaptadores.pit.red_pandapower import _con_sus_paralelos, en_paralelo

    x = _caso(perfil_a, 11, {1: 0.3})
    a, b = _con_paralelo(x)
    grupos = en_paralelo(x['red'])
    assert {t for t, g in grupos.items() if g == grupos[a]} == {a, b}
    r = [{'id': i, 'tabla': 'trafo', 'i': k, 'sube': -1, 'grupo': g, 'limites': (lo, 9)}
         for k, (i, g, lo) in enumerate(((a, 'g', -9), (b, 'g', -9), ('otra', None, -9), ('tope', 'g', 0)))]

    class Red(dict):
        trafo = property(lambda s: s['trafo'])

    net = Red(regulacion=r, trafo=pd.DataFrame({'in_service': [True] * 4, 'tap_pos': [0.0] * 4}))
    movidas = _con_sus_paralelos(net, (r[0], 0.0, -1.0), {})
    assert [(m[0]['id'], m[2]) for m in movidas] == [(a, -1.0), (b, -1.0)]
    assert [m[0]['id'] for m in _con_sus_paralelos(net, (r[0], 0.0, -1.0), {b: 'quieta'})] == [a]


def test_107_rf278_una_obra_por_grupo_en_paralelo(monkeypatch):
    """107:RF-278 — con los dos paralelos sobrecargados el paso propone uno, igual al mayor."""
    from convertersmartgrid.adaptadores.pit import escalera

    x = _caso(perfil_a, 11, {1: 0.3})
    a, b = _con_paralelo(x)
    monkeypatch.setattr(escalera, '_cambio', lambda _c, escalon, e, _r: {'elemento': e})
    viol = {x['a0']: [{'elemento': i, 'magnitud': 'cargabilidad_pct', 'valor': v, 'limite': 100.0}
                      for i, v in ((a, 110.0), (b, 160.0))]}
    paso = escalera._paso(x['red'], viol, None, 'compensacion', [])
    assert [(e, c['elemento']['id']) for e, c in paso] == [('transformador', a)]

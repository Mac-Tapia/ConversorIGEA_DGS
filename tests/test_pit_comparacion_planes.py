"""Spec 107, RF-323 y RF-324 — los planes del estudio por años son las alternativas del expediente, y el expediente propone sus
volúmenes. Redes y costos sintéticos."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from datos_norma import DECLARACION, tablas
from datos_pit import perfil_a
from test_pit_armado import _armar, _caso as _caso_armado
from test_pit_por_anio import LIMITES, _anios, _caso, _registro

from convertersmartgrid.adaptadores.pit import armado
from convertersmartgrid.adaptadores.pit.alternativas import MANIOBRA, ResultadoAlternativa
from convertersmartgrid.adaptadores.pit.comparacion_planes import cambios_del_programa, comparacion_de_planes
from convertersmartgrid.adaptadores.pit.expediente import MEDIO_ELECTRONICO, TIPO_ESTUDIO, filas_del_programa
from convertersmartgrid.adaptadores.pit.imprimible import organizacion_propuesta
from convertersmartgrid.aplicacion.modulos_estandar import catalogo_de_obras
from convertersmartgrid.dominio.pit.programa import programar


def test_107_rf323_los_planes_son_la_comparacion_del_expediente(tmp_path):
    """107:RF-323 — con el motor real, la comparación trae cada plan con su valor presente, la inversión del programa es la del
    plan elegido, cada obra va en su año y el estudio se escribe sin el resultado interno."""
    x = _caso(perfil_a, 11, {1: 0.5, 2: 1.2, 3: 2.4})
    anios = _anios(x, 3)
    r = armado.estudio_por_anios_del_expediente(
        tmp_path, x['area'], x['red'], x['filas'], anios, LIMITES, _registro(tmp_path), [], tablas(),
        catalogo=catalogo_de_obras(DECLARACION, tablas()))
    comp, planes = r['comparacion'], r['estudio']['planes']
    assert not any('resultado' in p['valor'] for p in planes)
    assert [a.nombre for a in comp.alternativas] == [p['plan'] for p in planes] and comp.orden[0] == r['elegida']
    for a, p in zip(comp.alternativas, planes):
        (moneda, vp), = a.valor_presente.items()
        d = a.valor_presente_desglose[moneda]
        assert vp == p['valor']['valor_presente'] and d['inversion'] == p['valor']['inversion']
        por_nivel = a.inversion_por_nivel.get(moneda)
        assert por_nivel is None or sum(por_nivel.values()) == pytest.approx(d['inversion'])
        assert a.inversion[moneda] == pytest.approx(sum(o['inversion'] for o in p['valor']['por_obra']))
    elegida = next(a for a in r['alternativas'] if a['nombre'] == r['elegida'])
    cambios = cambios_del_programa(elegida['cambios'])
    programa = programar(x['area'], [armado._para_programa(c) for c in cambios])
    filas = filas_del_programa(programa, comp, r['elegida'])['altas']
    assert {f['campos']['anio'] for f in filas} == {o['anio_entrada'] for o in r['estudio']['obras']}
    elegido = next(a for a in comp.alternativas if a.nombre == r['elegida'])
    assert sum(f['campos'].get('inversion', 0) for f in filas) == pytest.approx(sum(elegido.inversion.values()))
    assert all(f['campos']['instalacion'] and f['campos']['descripcion'] for f in filas)


def _fila(nombre, vp, no_cumplen=(), motivos=(), cambios=(), **otros):
    r = ResultadoAlternativa('', True, motivos=list(motivos), valor_presente={} if motivos else {'XTS': vp})
    return {'plan': nombre, 'no_cumplen': list(no_cumplen), 'cambios': list(cambios), 'elegido': False,
            'valor': {'resultado': r, 'avisos': []}, **otros}


def test_107_rf323_compiten_solo_los_planes_propios_que_cumplen(tmp_path):
    """107:RF-323 — el plan vigente es una referencia, el que deja un año fuera de norma no compite y el que no se valoró queda
    incompleto con su motivo; sin planes no hay comparación."""
    x = _caso(perfil_a, 11, {1: 0.5})
    filas = [_fila('a', 9.0, elegido=True), _fila('b', 1.0, no_cumplen=[2031]), _fila('c', 0, motivos=['falta su costo']),
             _fila('plan vigente', 5.0, referencia=True)]
    comp, alternativas, elegida = comparacion_de_planes(filas, {}, x['red'], _registro(tmp_path), motor='abierto')
    assert comp.orden == ['a'] and elegida == 'a' and comp.fuera_de_comparacion == ['b', 'c']
    assert [a['nombre'] for a in alternativas] == ['a', 'b', 'c'] and comp.alternativas[1].violaciones[0]['anio'] == 2031
    assert not any('resultado' in f['valor'] for f in filas)
    assert comparacion_de_planes([], {}, x['red'], _registro(tmp_path), motor='abierto') == (None, [], None)


def test_107_rf323_una_maniobra_no_se_programa_y_la_baja_va_por_su_id(tmp_path):
    """107:RF-323 — cerrar un enlace no es una instalación del programa; la baja de una obra retirada nombra su elemento."""
    x = _caso(perfil_a, 11, {1: 0.5})
    e = {'id': 'T-N', 'tipo': 'trafo2', 'titular': 'X', 'set': 'S1'}
    cambios = [{'accion': 'alta', 'anio': 2031, 'elemento': e, 'tipo_obra': 'transformador'},
               {'accion': MANIOBRA, 'anio': 2031, 'elemento': {'id': 'L', 'tipo': 'linea'}, 'sin_inversion': True},
               {'accion': 'baja', 'anio': 2033, 'elemento': e, 'descripcion': 'retirada'}]
    _comp, (alt,), _ = comparacion_de_planes([_fila('a', 1.0, cambios=cambios)], {}, x['red'], _registro(tmp_path), motor='abierto')
    alta, baja = cambios_del_programa(alt['cambios'])
    assert (alta['titular'], alta['instalacion'], alta['descripcion']) == ('X', 'S1', 'transformador T-N')
    assert baja['elemento'] == 'T-N' and baja['titular'] == 'X' and baja['descripcion'] == 'retirada'


def test_107_rf323_rf324_el_expediente_del_estudio_por_anios_sale_completo_en_sus_volumenes(tmp_path):
    """107:RF-323, RF-324 — sin alternativas del operador, el estudio por años deja el expediente como estudio, con su programa y
    su F-205, y ningún documento queda sin volumen."""
    x = _caso_armado(tmp_path)
    x['perfil']['pit']['modulos_obra'] = {'transformador': {'codigo': 'TP-S', 'unidad': 'u'}}
    x['caso']['proyeccion'] = [{**f, 'p_kw': f['p_kw'] * (2 if int(f['anio_calendario']) == x['anios'][1] else 1)}
                               for f in x['caso']['proyeccion']]
    r = _armar(x, por_anios=True, alternativas=None, alternativa_elegida=None)
    causas = [str(p) for p in [*r['pendientes'], *r['pendientes_del_armado']]]
    assert not any('sin alternativas' in c for c in causas), causas
    assert r['por_anios']['no_cumplen'] == [] and r['por_anios']['obras']
    assert r['tipo'] == TIPO_ESTUDIO and {'alternativas', 'programa', 'resumen_ejecutivo'} <= set(r['salidas'])
    # El Excel de la prueba no exporta PDF: ese libro, y solo ese, queda sin folio y dice por qué.
    sin_folio = [p for p in r['pendientes'] if p['campo'] in ('volumen', 'folios')]
    assert [p['fichero'][:6] for p in sin_folio] == ['F-000-'] and 'sin la versión impresa' in sin_folio[0]['causa']
    relacion = json.loads(Path(r['salidas']['relacion_documentos']).read_text(encoding='utf-8'))
    assert relacion['volumenes'][0]['folio_desde'] == 1
    assert MEDIO_ELECTRONICO in {v['volumen'] for v in relacion['volumenes']}


def test_107_rf324_se_imprime_el_texto_y_los_pdf_y_lo_demas_va_en_medio_electronico(tmp_path):
    """107:RF-324 — Word y PDF por volumen; el libro oficial que tiene su PDF, el JSON y el KMZ, electrónicos; el libro oficial sin
    PDF queda en su volumen para que la impresión lo nombre."""
    for n in ('memoria.docx', 'F-000-A.xlsx', 'F-000-A.pdf', 'F-200-A.xlsx', 'unifilar.pdf', 'obras.xlsx', 'red.kmz'):
        (tmp_path / n).write_bytes(b'x')
    (tmp_path / 'libros.json').write_text(json.dumps({'libros': [{'fichero': 'F-200-A.xlsx'}, {'fichero': None}]}), encoding='utf-8')
    o = organizacion_propuesta(tmp_path)
    assert o['documentos'] == {'memoria.docx': 'I', 'F-000-A.pdf': 'II', 'F-200-A.xlsx': 'II', 'unifilar.pdf': 'III'}
    assert o['electronicos'] == ['F-000-A.xlsx', 'libros.json', 'obras.xlsx', 'red.kmz']
    assert [v['volumen'] for v in o['volumenes']] == ['I', 'II', 'III']


def test_107_rf325_el_f212_dibuja_la_red_de_su_anio(tmp_path, monkeypatch):
    """107:RF-325 — la obra ya aprobada que entra en el año 5 no está en la hoja del año 1 y sí en la del 5."""
    from types import SimpleNamespace

    from convertersmartgrid.adaptadores.pit import unifilar

    x = _caso(perfil_a, 11, {1: 0.5})
    t = x['red'].de_tipo('trafo2')[0]
    partida = [{'anio': 2035, 'cambios': [{'accion': 'alta', 'elemento': {**t, 'id': 'T-APROBADO'}}]}]
    demanda = {a: {t['lv']: (0.1, 0.0)} for a in (2031, 2035)}
    hojas = []
    monkeypatch.setattr(unifilar, 'generar', lambda _c, h, **_k: hojas.extend(h) or SimpleNamespace(sustento={}, avisos=[]))
    comp = SimpleNamespace(alternativas=[SimpleNamespace(nombre='a', completa=True)])
    armado.unifilar_del_expediente(tmp_path, x['red'], [{'nombre': 'a', 'cambios': []}], comp, demanda, programa_de='a', anio_1=2031,
                                   area='8', perfil={}, motor='abierto', partida=partida)
    tiene = {h.anio: any(e['id'] == 'T-APROBADO' for e in h.red.de_tipo('trafo2')) for h in hojas}
    assert tiene == {2031: False, 2035: True}


def test_107_rf327_los_anios_despues_del_plan_llevan_obras_indicativas_sin_tocar_el_plan(tmp_path, monkeypatch):
    """107:RF-327 — el largo plazo parte del plan elegido, sin contingencias; sus obras se dibujan desde su año y no son del plan."""
    from types import SimpleNamespace

    from convertersmartgrid.adaptadores.pit import por_anio, unifilar

    x = _caso(perfil_a, 11, {1: 0.5})
    t = x['red'].de_tipo('trafo2')[0]
    alta = lambda i: {'accion': 'alta', 'elemento': {**t, 'id': i}}
    plan = por_anio.EstudioPorAnios('8', 'abierto', obras=[por_anio.Obra('del plan', 2031, [alta('T-PLAN')])])
    plan.planes = [{'estrategia': 'otra', 'elegido': False}, {'estrategia': 'lineas', 'elegido': True}]

    def estudiar(anios, **k):
        assert anios == [2045, 2060] and k['anio_1'] == 2031 and k['estrategia'] == 'lineas' and k['n1'](None, {}, 'abierto') == []
        k['obras_dadas'].append(por_anio.Obra('indicativa', 2045, [alta('T-LARGO')]))
        return por_anio.EstudioPorAnios('8', 'abierto', anios=[{'anio': a} for a in anios], obras=k['obras_dadas'], no_cumplen=[2060])
    largo = por_anio.obras_del_largo_plazo(estudiar, plan, [2060, 2045], 2031)
    assert largo['obras'] == ['indicativa'] and largo['no_cumplen'] == [2060] and [o.nombre for o in plan.obras] == ['del plan']
    assert por_anio.obras_del_largo_plazo(estudiar, plan, [], 2031) == {}

    hojas = []
    monkeypatch.setattr(unifilar, 'generar', lambda _c, h, **_k: hojas.extend(h) or SimpleNamespace(sustento={}, avisos=[]))
    armado.unifilar_del_expediente(
        tmp_path, x['red'], [{'nombre': 'a', 'cambios': []}, {'nombre': 'b', 'cambios': []}],
        SimpleNamespace(alternativas=[SimpleNamespace(nombre=n, completa=True) for n in 'ab']),
        {a: {t['lv']: (0.1, 0.0)} for a in (2031, 2040, 2045)}, programa_de='a', anio_1=2031, area='8', perfil={},
        motor='abierto', largo_plazo=largo['cambios'])
    assert {(h.alternativa, h.anio) for h in hojas if any(e['id'] == 'T-LARGO' for e in h.red.de_tipo('trafo2'))} == {('a', 2045)}


def test_107_rf327_se_estudian_los_anios_pedidos_aunque_no_sean_de_la_programacion(tmp_path):
    """107:RF-327 — con ``anio_1``, los años pedidos y su número dentro del plan; sin él, los de la norma."""
    from convertersmartgrid.adaptadores.pit.por_anio import estudiar_por_anios

    x = _caso(perfil_a, 11, {1: 0.5, 20: 0.5})
    e = estudiar_por_anios(x['area'], x['red'], x['filas'], [x['a0'] + 19], LIMITES, _registro(tmp_path), (), {}, anio_1=x['a0'])
    assert [(a['anio'], a['relativo']) for a in e.anios] == [(x['a0'] + 19, 20)]

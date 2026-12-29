"""Spec 082, RF-147: lo ya medido en DIgSILENT, juzgado otra vez con el oráculo vigente, sin volver a medir."""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from convertersmartgrid.adaptadores import optimizacion_oraculo as oo
from convertersmartgrid.adaptadores import rejuicio_oraculo as rj

PARAMETROS = {'escalera': {'cumplimiento': 0.95, 'sorteos': 2, 'semilla': 7, 'tolerancia_pu': 0.001,
                           'tolerancia_carga_pct': 1.0, 'max_variantes': 10},
              'planificacion': {'tasa_regulada': 0.12, 'vida_util_anios': 20},
              'estudios': {'tension_min_pu': 0.80, 'tension_max_pu': 1.10, 'cargabilidad_max_pct': 1000.0}}
BARRAS = {'A': ['A0', 'A1', 'A2', 'A3'], 'B': ['B0', 'B1', 'B2', 'B3']}


def _escribir(ruta, datos):
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(json.dumps(datos), encoding='utf-8')


def _banco(barra, kvar=50.0):
    return [{'clase': 'condensador', 'barra': barra, 'q_kvar': kvar}]


def _medida(nombre, cumple=True, **extra):
    return {'nombre': nombre, 'maxima': cumple, 'fraccion': 1.0 if cumple else None, 'valle': True, 'motivos': [],
            'u_cargas': {b: 1.0 for b in BARRAS['A']}, 'v_min': 1.0, **extra}


def _espacio(raiz, nombre, variantes, medidas, *, huella='abc123', version='vieja'):
    from test_oraculo_fases_gemelo import _sistema_de_dos

    grafo, nuevas = _sistema_de_dos()
    salida = raiz / nombre / 'runs' / 'r1' / 'salida'
    _escribir(salida / f'oraculo_datos_{nombre}.json', {'grafo': grafo, 'nuevas': nuevas, 'huella_red': huella,
              'alimentadores': {a: {'barras_media': b} for a, b in BARRAS.items()}})
    _escribir(raiz / nombre / 'planes' / f'escalera_evaluar_{nombre}.json', {
        'project': f'P_{nombre}', 'feeders': ['A'], 'huella_red': huella, 'version_oraculo': version, 'parametros': PARAMETROS,
        'variantes': variantes, 'sorteos': [{'factores': {'A': 1.0, 'B': 1.0}}], 'valle': None})
    _escribir(salida / f'escalera_evaluar_{nombre}.json', {'variantes': medidas})


def test_082_rf147_rejuzga_lo_medido_de_cualquier_sistema_una_vez_por_obra(tmp_path):
    """082:RF-147 — cuenta cada obra una vez aunque se midiera dos, en todos los espacios; deja fuera, por su motivo, lo
    que no se compara con la regla de hoy, y no repite lo que ya midió la versión vigente."""
    variantes = [{'nombre': n, 'obras': o} for n, o in (
        ('buena', _banco('A3')), ('rechazada', _banco('A2')), ('parcial', _banco('A1')), ('sin sortear', _banco('A1', 60.0)),
        ('no puesta', _banco('A1', 70.0)), ('regulada', [{'clase': 'regulador', 'tramo': 'LA2'}]))]
    medidas = [_medida('buena'), _medida('rechazada', cumple=False), _medida('parcial', u_cargas={'A0': 1.0}),
               _medida('sin sortear', fraccion=None), _medida('no puesta', no_aplicada='no cabe'), _medida('regulada')]
    _espacio(tmp_path, 'uno', variantes, medidas)
    _espacio(tmp_path, 'dos', variantes[:1], medidas[:1], huella='def456')
    _espacio(tmp_path, 'nueva', variantes[:1], medidas[:1], huella='fff000', version=oo.VERSION_ORACULO)
    log = []
    r = rj.rejuzgar(tmp_path, log=log.append, procesos=1)
    assert r['ordenes'] == 3 and sorted((f['sistema'], f['cumple']) for f in r['filas']) == [
        ('P_dos', True), ('P_uno', False), ('P_uno', True)], log
    assert {f['version_oraculo'] for f in r['filas']} == {oo.VERSION_ORACULO}
    assert sorted(r['fuera'].values()) == [1, 1, 1, 1] and 'medida sin la carga del regulador' in r['fuera']
    assert next(f for f in r['filas'] if f['sistema'] == 'P_dos')['rasgos']['oraculo_cumple'] == 1.0
    # La misma obra del mismo alimentador, medida otra vez con la red cambiada: una sola.
    _espacio(tmp_path, 'uno_bis', variantes[:1], medidas[:1], huella='aaa111')
    plan = tmp_path / 'uno_bis' / 'planes' / 'escalera_evaluar_uno_bis.json'
    plan.write_text(plan.read_text(encoding='utf-8').replace('P_uno_bis', 'P_uno'), encoding='utf-8')
    assert len(rj.rejuzgar(tmp_path, procesos=1)['filas']) == 3


def test_082_rf147_el_veredicto_de_digsilent_con_la_regla_de_hoy():
    """082:RF-147 — máxima, sorteos y, solo con bancos, valle (RF-138); el regulador vale si se leyó su carga (RF-145)."""
    linea, regulador = [{'clase': 'seccion'}], [{'clase': 'regulador'}]
    assert rj.cumple_en_digsilent(linea, {'maxima': True, 'fraccion': 1.0, 'valle': False}, 0.95)
    assert not rj.cumple_en_digsilent(_banco('A1'), {'maxima': True, 'fraccion': 1.0, 'valle': False}, 0.95)
    assert not rj.cumple_en_digsilent(linea, {'maxima': True, 'fraccion': 0.9}, 0.95)
    assert rj.motivo_de_exclusion(regulador, {'maxima': False}, [], False)
    assert rj.motivo_de_exclusion(regulador, {'maxima': False}, [], True) is None


def test_082_rf147_las_rejuzgadas_cuentan_para_el_objetivo_y_se_rehacen_enteras(tmp_path, monkeypatch):
    """082:RF-147 — la web las deja junto a lo medido y cuentan en la versión vigente; otra pasada no las suma dos veces."""
    pytest.importorskip('fastapi')
    from convertersmartgrid.presentacion.web import services

    raiz, medicion = tmp_path / 'espacios', tmp_path / 'medicion'
    medicion.mkdir()
    _espacio(raiz, 'uno', [{'nombre': 'v', 'obras': _banco('A3')}], [_medida('v')])
    monkeypatch.setattr(services, '_ruta_de_medicion', lambda nombre: medicion / nombre)
    ctx = SimpleNamespace(log=lambda _m: None, check_cancel=lambda: None)
    for _ in range(2):
        services.rejuzgar_lo_medido(SimpleNamespace(root=raiz / 'uno'), ctx)
        assert services.filas_de_la_version(oo.VERSION_ORACULO) == 1


def test_082_rf148_la_aprobada_sin_la_carga_de_su_regulador_no_se_reutiliza_ni_ensena_ni_cuenta(tmp_path):
    """082:RF-148 — la medida guardada que cumplía con un regulador sin leer su carga se mide otra vez, y su fila no entra en
    el aprendizaje ni en la concordancia; el rechazo y la que sí la leyó valen."""
    pytest.importorskip('fastapi')
    from convertersmartgrid.dominio import concordancia_oraculo as co
    from convertersmartgrid.dominio import modelo_obras as mo
    from convertersmartgrid.presentacion.web import services

    regulador = [{'clase': 'regulador', 'tramo': 'T1'}]
    plan = {'project': 'P', 'feeders': ['X'], 'estado_con_proyecto': [], 'huella_red': 'h', 'barras_cargas': ['A'],
            'variantes': [{'nombre': 'buena', 'obras': regulador}, {'nombre': 'mala', 'obras': regulador},
                          {'nombre': 'linea', 'obras': [{'clase': 'seccion'}]}]}
    medidas = [{'nombre': n, 'maxima': m, 'fraccion': 1.0, 'u_cargas': {'A': 0.97}}
               for n, m in (('buena', True), ('mala', False), ('linea', True))]
    ctx = SimpleNamespace(log=lambda _m: None)
    for marca, faltan in ((None, ['buena']), (True, [])):
        memo = {}
        services._guardar_medidas(plan, {'variantes': [dict(x) for x in medidas], 'mide_reguladores': marca}, memo)
        assert [v['nombre'] for v in services._medidas_ya_hechas(ctx, 'X', dict(plan), memo)[1]] == faltan

    rasgos = {**dict.fromkeys(mo.RASGOS, 0.0), 'reguladores': 1.0, 'oraculo_cumple': 1.0}
    filas = [mo.fila_medida('S', f'S/F{i}', rasgos, cumple, version_oraculo='v',
                            medido=mo.medido_en_digsilent({'maxima': cumple, 'mide_reguladores': marca}))
             for i, (cumple, marca) in enumerate(((True, None), (False, None), (True, True)))]
    ruta = tmp_path / 'variantes_medidas.jsonl'
    mo.anadir(ruta, filas)
    assert [f['grupo'] for f in mo.leer(ruta)] == ['S/F1', 'S/F2']
    assert sorted(f['alimentador'] for f in co.cargar(ruta)['filas']) == ['S/F1', 'S/F2']

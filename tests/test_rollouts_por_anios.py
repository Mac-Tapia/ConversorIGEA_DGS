"""Los episodios de entrenamiento por años con las obras aprobadas que entran tarde (spec 114, RF-142 y RF-143, T68).

La 114 T64 dejaba aprendida la distribución del retraso, pero los episodios de MASAC y MAPPO-GAT seguían en la red de un
año: el retraso solo lo veían sus pruebas. Redes sintéticas de ``red_sintetica`` y una cadena inventada: ningún dato de
la distribuidora.
"""
from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path

import pytest

from apoyo import cargar_herramienta
from convertersmartgrid.adaptadores.madrl_obras import EntornoObras, ParametrosObras, zonas_por_alimentador
from convertersmartgrid.adaptadores.masac_entorno import EntornoAgente, ParametrosAgente, red_sintetica
from convertersmartgrid.adaptadores.rollouts_por_anios import (
    ESQUEMA,
    PlanosPorAnio,
    RolloutsError,
    distribucion_de,
    entorno_por_anios,
    leer_anios_pide,
    resumen_masac,
)
from convertersmartgrid.dominio.retraso_obras import DistribucionRetraso

torch = pytest.importorskip('torch')

OBRAS = ParametrosObras(0.95, 1.05, 100.0, 0.3, 10.0, candidatos=3, max_bancos=3, max_pasos=4)
P = ParametrosAgente(OBRAS, 1.0, 5.0, factor_valle=0.4, max_tomas=0, max_transferencias=0, max_consignas=0,
                     paso_consigna_pu=None)
#: Siempre un año tarde: la acumulada da 0 a los 0 años y 1 al año.
SIEMPRE_TARDE = DistribucionRetraso((0.0, 1.0), 1, 1)


def _escribir(ruta: Path, dato) -> None:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(json.dumps(dato), encoding='utf-8')


def _red_masac(semilla: int = 7):
    return red_sintetica(semilla, sistemas=1, sets=1, alimentadores=1, barras=7, carga_mw=0.4)


def _banco_masac(grafo) -> str:
    e = EntornoAgente(grafo, P)
    return next(x.elemento for h in e.huecos.values() for x in h if x is not None and x.tipo == 'banco')


def _cadena(n: int = 7, p_mw: float = 0.35) -> dict:
    nodos = {f'A{i}': {'kv': 10.0, 'p_mw': p_mw, 'q_mvar': p_mw * 0.85} for i in range(1, n)}
    nodos['A0'] = {'kv': 10.0, 'fuente': True, 'v_pu': 1.0}
    ramas = [{'id': f'AL{i}', 'clase': 'ElmLne', 'desde': f'A{i}', 'hasta': f'A{i + 1}', 'r_ohm': 0.6, 'x_ohm': 0.5,
              'inom_ka': 1.0, 'cerrada': True} for i in range(n - 1)]
    return {'nodos': nodos, 'ramas': ramas}


def _banco_mappo(grafo) -> str:
    e = EntornoObras(grafo, zonas_por_alimentador(grafo), OBRAS)
    return next(x.elemento for lista in e.acciones.values() for x in lista if x.tipo == 'banco')


# ------------------------------------------------------------------ 114:RF-142: el --anios-pide
def test_114_rf142_el_anios_pide_se_comprueba_y_lo_que_falta_se_dice(tmp_path):
    """114:RF-142 — años crecientes, año base no posterior, aprobadas con año, tipo y elemento de la escalera; una
    aprobada más allá del último año no juega y un año sin ningún factor se dice; nada se supone."""
    datos = leer_anios_pide({'schema': ESQUEMA, 'anios': [2026, 2027, 2028], 'factores': {'F1': {'2027': 1.1}},
                             'vinculantes': [{'anio': 2027, 'tipo': 'banco', 'elemento': 'B1'},
                                             {'anio': 2031, 'tipo': 'terna', 'elemento': 'L1'}]})
    assert datos.anios == (2026, 2027, 2028) and datos.anio_base == 2026
    assert datos.vinculantes == ({'anio': 2027, 'tipo': 'banco', 'elemento': 'B1'},)
    assert any('2031' in a and 'no juega' in a for a in datos.avisos)
    assert any('2028' in a and 'año base' in a for a in datos.avisos), 'un año sin factor se dice'
    _escribir(tmp_path / 'a.json', {'anios': [2026], 'factores': {}})
    assert leer_anios_pide(tmp_path / 'a.json').vinculantes == ()
    for malo, motivo in (({'anios': [2027, 2026]}, 'crecientes'), ({'anios': [2026], 'anio_base': 2027}, 'posterior'),
                         ({'anios': [2026], 'vinculantes': [{'anio': 2026, 'tipo': 'set_nueva', 'elemento': 'X'}]},
                          'no es una obra'),
                         ({'anios': [2026], 'vinculantes': [{'anio': 2026, 'tipo': 'banco'}]}, 'elemento'),
                         ({'schema': 'otro', 'anios': [2026]}, 'otro esquema')):
        with pytest.raises(RolloutsError, match=motivo):
            leer_anios_pide(malo)
    assert distribucion_de(None) is None and distribucion_de({'usado': False, 'motivo': 'x'}) is None
    assert distribucion_de({'usado': True, 'distribucion': SIEMPRE_TARDE.como_dict()}) == SIEMPRE_TARDE


def test_114_rf142_masac_entrena_en_los_anios_y_la_aprobada_llega_tarde():
    """114:RF-142 — el mismo actor de un año entrena en el entorno por años (mismas dimensiones); la aprobada sin agente
    lo toma de la red; con la distribución «siempre tarde», todos los episodios del entrenamiento la tienen tarde y el
    resumen lo cuenta; sin distribución, ninguno."""
    from convertersmartgrid.adaptadores.masac_politica import ConfigMASAC, entrenar_masac
    grafo = _red_masac()
    banco = _banco_masac(grafo)
    datos = leer_anios_pide({'anios': [2026, 2027], 'factores': {},
                             'vinculantes': [{'anio': 2026, 'tipo': 'banco', 'elemento': banco}]})
    e = entorno_por_anios(grafo, P, datos, SIEMPRE_TARDE)
    uno = EntornoAgente(grafo, P)
    assert (e.dimensiones(), e.tam_estado) == (uno.dimensiones(), uno.tam_estado)
    assert e._vinculantes[0][1].agente.startswith('alimentador:'), 'el agente de la aprobada sale de la red'
    _agente, curva = entrenar_masac(e, ConfigMASAC(episodios=3, semilla=1, inicio=4, lote=4))
    assert len(curva) == 3
    r = resumen_masac(e, datos)
    assert r['episodios'] == 3 and r['con_retraso'] == 3 and r['obras_tarde'] == 3 and r['con_retraso_sorteado']
    a_tiempo = entorno_por_anios(grafo, P, datos, None)
    entrenar_masac(a_tiempo, ConfigMASAC(episodios=2, semilla=1, inicio=4, lote=4))
    assert resumen_masac(a_tiempo, datos)['con_retraso'] == 0
    assert a_tiempo.resultado()['costo'] == a_tiempo.resultado()['costo_obras'], 'la clave de RF-37, con su nombre'


def test_114_rf142_la_orden_de_masac_entrena_por_anios_y_lo_guarda(tmp_path, monkeypatch, capsys):
    """114:RF-142 — ``masac_agente.py entrenar --rollouts-por-anios`` con el dataset regulatorio del paquete juega los
    episodios por años con el retraso sorteado y deja lo sorteado en el resultado y en el manifiesto; sin --anios-pide,
    lo dice y entrena en la red de un año."""
    from convertersmartgrid.aplicacion import dataset_regulatorio as dr
    monkeypatch.setattr(dr, 'retraso_del_paquete', lambda _c: {'usado': True, 'distribucion': SIEMPRE_TARDE.como_dict(),
                                                              'validacion': {'medida': False, 'motivo': 'prueba'}})
    grafo = _red_masac()
    _escribir(tmp_path / 'd' / 'grafo.json', grafo)
    _escribir(tmp_path / 'd' / 'parametros.json', asdict(P))
    _escribir(tmp_path / 'anios.json', {'schema': ESQUEMA, 'anios': [2026, 2027], 'factores': {},
                                        'vinculantes': [{'anio': 2026, 'tipo': 'banco', 'elemento': _banco_masac(grafo)}]})
    base = ['entrenar', '--grafo', str(tmp_path / 'd' / 'grafo.json'), '--parametros', str(tmp_path / 'd' / 'parametros.json'),
            '--episodios', '2', '--semilla', '1', '--regulatorio', str(tmp_path / 'reg'), '--rollouts-por-anios']
    args = [*base, '--salida', str(tmp_path / 's' / 'r.json'), '--modelo-salida', str(tmp_path / 's' / 'm'),
            '--anios-pide', str(tmp_path / 'anios.json')]
    assert cargar_herramienta('masac_agente.py').main(args) == 0
    assert 'su retraso se sortea en cada episodio' in capsys.readouterr().out
    r = json.loads((tmp_path / 's' / 'r.json').read_text(encoding='utf-8'))
    ra = r['rollouts_por_anios']
    assert ra['usado'] and ra['episodios'] == 2 and ra['con_retraso'] == 2 and ra['anios'] == [2026, 2027]
    assert set(ra['evaluacion']) == {'en_norma', 'costo', 'violacion', 'retorno'}
    manifiesto = json.loads((tmp_path / 's' / 'm' / 'modelo.json').read_text(encoding='utf-8'))
    assert manifiesto['rollouts_por_anios']['episodios'] == 2 and manifiesto['retraso_obras']['usado']
    args = [*base, '--salida', str(tmp_path / 's2' / 'r.json'), '--modelo-salida', str(tmp_path / 's2' / 'm')]
    assert cargar_herramienta('masac_agente.py').main(args) == 0
    assert 'sin --anios-pide no hay años que jugar' in capsys.readouterr().out
    r2 = json.loads((tmp_path / 's2' / 'r.json').read_text(encoding='utf-8'))
    assert r2['rollouts_por_anios'] == {'usado': False, 'motivo': 'sin --anios-pide'}


# ------------------------------------------------------------------ 114:RF-143: MAPPO-GAT
def test_114_rf143_mappo_juega_un_anio_por_episodio_con_las_aprobadas_que_entraron():
    """114:RF-143 — cada episodio juega un año sorteado con la semilla; con «siempre tarde», la aprobada de 2026 no está
    en la red de 2026 y sí en la de 2027, dada por hecha (sus módulos cuentan para el tope); la misma semilla repite los
    años; una aprobada que el entorno no ofrece es un error."""
    grafo = _cadena()
    zonas = zonas_por_alimentador(grafo)
    banco = _banco_mappo(grafo)
    datos = leer_anios_pide({'anios': [2026, 2027], 'factores': {},
                             'vinculantes': [{'anio': 2026, 'tipo': 'banco', 'elemento': banco}]})

    def jugar(planos, n):
        anios = []
        for _ in range(n):
            planos.reiniciar()
            anios.append(planos.anio_actual)
            q = float(planos.e.original['nodos'][banco].get('banco_q_mvar') or 0.0)
            assert (q > 0) == (planos.anio_actual == 2027), 'la aprobada solo está desde su año más el retraso'
            for a, lista in planos.e.acciones.items():
                if q > 0 and any((x.tipo, x.elemento) == ('banco', banco) for x in lista):
                    assert planos.e.modulos[a][banco] == 1, 'el módulo aprobado cuenta para el tope'
        return anios

    planos = PlanosPorAnio(grafo, OBRAS, datos, SIEMPRE_TARDE, semilla=5, zonas=zonas)
    anios = jugar(planos, 12)
    assert set(anios) == {2026, 2027}
    r = planos.resumen()
    assert r['episodios'] == 12 and r['con_retraso'] == anios.count(2026) and r['redes_formadas'] == 2
    assert jugar(PlanosPorAnio(grafo, OBRAS, datos, SIEMPRE_TARDE, semilla=5, zonas=zonas), 12) == anios
    a_tiempo = PlanosPorAnio(grafo, OBRAS, datos, None, semilla=5, zonas=zonas)
    a_tiempo.reiniciar()
    assert float(a_tiempo.e.original['nodos'][banco]['banco_q_mvar']) > 0 and a_tiempo.resumen()['con_retraso'] == 0
    assert 'banco_q_mvar' not in grafo['nodos'][banco], 'la red de entrada no cambia'
    otra = leer_anios_pide({'anios': [2026], 'vinculantes': [{'anio': 2026, 'tipo': 'banco', 'elemento': 'NO_EXISTE'}]})
    with pytest.raises(RolloutsError, match='no ofrece'):
        PlanosPorAnio(grafo, OBRAS, otra, None, semilla=1, zonas=zonas)


def test_114_rf143_la_orden_de_mappo_entrena_por_anios_y_lo_guarda(tmp_path, monkeypatch, capsys):
    """114:RF-143 — ``madrl_entrenar.py --politica gatv2 --rollouts-por-anios`` entrena con los años y las aprobadas y
    deja lo sorteado en el resultado y en el manifiesto; con maskable_ppo, lo dice y no lo usa."""
    from convertersmartgrid.aplicacion import dataset_regulatorio as dr
    monkeypatch.setattr(dr, 'retraso_del_paquete', lambda _c: {'usado': True, 'distribucion': SIEMPRE_TARDE.como_dict(),
                                                              'validacion': {'medida': False, 'motivo': 'prueba'}})
    grafo = _cadena()
    _escribir(tmp_path / 'd' / 'grafo.json', grafo)
    _escribir(tmp_path / 'd' / 'parametros.json', {'obras': asdict(OBRAS)})
    _escribir(tmp_path / 'anios.json', {'anios': [2026, 2027], 'factores': {},
                                        'vinculantes': [{'anio': 2026, 'tipo': 'banco', 'elemento': _banco_mappo(grafo)}]})
    args = ['--grafo', str(tmp_path / 'd' / 'grafo.json'), '--parametros', str(tmp_path / 'd' / 'parametros.json'),
            '--politica', 'gatv2', '--iteraciones', '2', '--episodios-por-iteracion', '3', '--epocas', '1',
            '--semilla', '1', '--dispositivo', 'cpu', '--salida', str(tmp_path / 's' / 'r.json'),
            '--modelo-salida', str(tmp_path / 's' / 'm'), '--regulatorio', str(tmp_path / 'reg'),
            '--anios-pide', str(tmp_path / 'anios.json'), '--rollouts-por-anios']
    (tmp_path / 's').mkdir()
    assert cargar_herramienta('madrl_entrenar.py').main(args) == 0
    assert 'cada episodio juega un año de 2026–2027 con 1 obra aprobada' in capsys.readouterr().out
    r = json.loads((tmp_path / 's' / 'r.json').read_text(encoding='utf-8'))
    ra = r['gatv2']['rollouts_por_anios']
    assert ra['usado'] and ra['episodios'] >= 6 and sum(ra['por_anio'].values()) == ra['episodios']
    manifiesto = json.loads((tmp_path / 's' / 'm' / 'modelo.json').read_text(encoding='utf-8'))
    assert manifiesto['rollouts_por_anios']['vinculantes'] == 1

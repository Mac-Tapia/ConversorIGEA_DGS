"""Spec 114: las obras en sombra con MAPPO-GAT, imitando primero a la escalera (114:RF-55 a RF-58).

El 2026-12-03, tras las corridas de Colab en la red de Pisco (MASAC en norma en 0 de 3 semillas, MAPPO-GAT en 3 de 3),
el usuario pidió «has el cambio a MAPPO» para las obras. Redes sintéticas: ningún dato de la distribuidora. La política
es la GATv2 de torch, pequeña, en la CPU.
"""
from __future__ import annotations

import json

import pytest

pytest.importorskip('torch')
pytest.importorskip('torch_geometric')

from convertersmartgrid.adaptadores.madrl_obras import (  # noqa: E402
    EntornoObras,
    EntornoPlano,
    ParametrosObras,
    zonas_por_alimentador,
)
from convertersmartgrid.adaptadores.madrl_puerta import huella_grafo  # noqa: E402
from convertersmartgrid.adaptadores.masac_entorno import ParametrosAgente, red_sintetica  # noqa: E402
from convertersmartgrid.adaptadores.masac_sombra import RegistroExperiencia, SombraError  # noqa: E402

#: El juguete de la 114: un alimentador de 10 kV fuera de norma que la escalera arregla con bancos.
RED = red_sintetica(7, sistemas=1, sets=1, alimentadores=1, barras=7, carga_mw=0.4)
OBRAS = ParametrosObras(0.95, 1.05, 100.0, 0.3, 10.0, candidatos=3, max_bancos=2, max_pasos=5)
P = ParametrosAgente(obras=OBRAS, costo_maniobra=1.0, costo_perdidas_mw=5.0, factor_valle=0.4)


def plano_de(grafo, obras=OBRAS) -> EntornoPlano:
    return EntornoPlano(EntornoObras(grafo, zonas_por_alimentador(grafo), obras))


def demostracion_de_la_escalera(plano: EntornoPlano) -> list[tuple[str, str]]:
    """Lo que elige la escalera, paso a paso: la primera obra que la máscara permite (074:RF-2)."""
    plano.reiniciar()
    obras, fin = [], False
    while not fin:
        k = next((i for i, m in enumerate(plano.mascara()) if i and m), 0)
        if not k:
            break
        a, i = plano.todas[k - 1]
        obras.append((plano.e.acciones[a][i - 1].tipo, plano.e.acciones[a][i - 1].elemento))
        _o, _r, fin = plano.paso(k)
    return obras


def politica_de_la_escalera(grafo=RED, epocas: int = 80):
    """Una MAPPO-GAT pequeña que imita a la escalera en ``grafo``: la usan esta prueba y la de la web."""
    from convertersmartgrid.adaptadores.madrl_politica import preentrenar_por_imitacion

    plano = plano_de(grafo)
    politica, _stats = preentrenar_por_imitacion(plano, [demostracion_de_la_escalera(plano)], epocas=epocas)
    return politica


def instalar_politica_de_la_escalera(carpeta, grafo=RED) -> dict:
    from convertersmartgrid.adaptadores.madrl_obras import CONTRATO_ACCIONES
    from convertersmartgrid.adaptadores.madrl_politica import guardar_mappo

    # 114:RF-103: con el contrato de acciones de la escalera, como la guarda madrl_entrenar.py.
    return guardar_mappo(carpeta, politica_de_la_escalera(grafo), OBRAS, [('red.json', grafo)],
                         acciones=CONTRATO_ACCIONES)


def _episodio(tipo='obras', resultado='con_obra', etiqueta='motor_nativo', obras=()):
    return {'tipo': tipo, 'resultado': resultado, 'proyecto': 'PRUEBA', 'alimentador': 'S0T0F0',
            'procedencia': {'etiqueta': etiqueta}, 'elegida': {'obras': list(obras)}}


def test_114_rf56_imita_solo_lo_que_midio_digsilent_y_cuenta_lo_que_no_tiene_accion():
    """114:RF-56 — los episodios de la escalera con obra y medidos por DIgSILENT; condensador y terna se imitan, lo
    demás (regulador, SET nueva) se cuenta y se dice."""
    from convertersmartgrid.adaptadores.madrl_politica import demostraciones_de

    episodios = [
        _episodio(obras=[{'clase': 'terna', 'tramo': 'L3'}, {'clase': 'condensador', 'barra': 'B5'},
                         {'clase': 'transformador', 'sed': 'S1'}]),        # 114:RF-148: el regulador ya tiene acción
        _episodio(etiqueta='oraculo', obras=[{'clase': 'condensador', 'barra': 'B2'}]),
        _episodio(resultado='sin_obra'),
        _episodio(tipo='correccion', obras=[{'clase': 'condensador', 'barra': 'B9'}]),
    ]
    demos, avisos = demostraciones_de(episodios)
    assert demos == [[('banco', 'B5'), ('terna', 'L3')]], 'bancos primero, como la escalera'
    assert any('transformador' in a for a in avisos) and any('sin la medida de DIgSILENT' in a for a in avisos)


def test_114_rf56_tras_imitar_elige_lo_que_eligio_la_escalera():
    """114:RF-56 — la entropía cruzada baja y la política, sin azar, elige la primera obra de la escalera."""
    import torch

    from convertersmartgrid.adaptadores.madrl_politica import observacion_grafo, preentrenar_por_imitacion

    plano = plano_de(RED)
    demo = demostracion_de_la_escalera(plano)
    assert demo and demo[0][0] == 'banco'
    antes = dict(plano.e.lagrange.multiplicadores)
    politica, stats = preentrenar_por_imitacion(plano, [demo, [('banco', 'NO_EXISTE')]], epocas=80)
    assert stats['perdida_final'] < stats['perdida_inicial'] and stats['fuera'] == 1
    assert plano.e.lagrange.multiplicadores == antes, 'imitar no mueve los multiplicadores'
    plano.reiniciar()
    with torch.no_grad():
        k = int(torch.argmax(politica(observacion_grafo(plano))[0]))
    a, i = plano.todas[k - 1]
    # 114:RF-98: la escalera ofrece el banco en sus dos barras de la troncal (``PUNTOS_DE_BANCO``), que aquí son
    # vecinas; la observación de ``madrl_politica.observacion_grafo`` no las distingue antes del primer módulo, así que
    # se pide su escalón y una de sus barras.
    elegida = plano.e.acciones[a][i - 1]
    assert elegida.tipo == demo[0][0]
    assert elegida.elemento in {x.elemento for x in plano.e.acciones[a] if x.tipo == 'banco'}


def test_114_rf55_propone_las_obras_con_su_explicacion_sin_tocar_la_red(tmp_path):
    """114:RF-55, 114:RF-7, 114:RF-9, 114:RF-11 — cada obra con su probabilidad, el valor del crítico y la siguiente;
    medida junto a la regla actual; nada se aplica; lo deshecho por el operador no se vuelve a proponer."""
    from convertersmartgrid.adaptadores.mappo_sombra import proponer_mappo_en_sombra

    politica = politica_de_la_escalera()
    registro = RegistroExperiencia(tmp_path / 'registro')
    antes = huella_grafo(RED)
    r = proponer_mappo_en_sombra(RED, P, politica, registro=registro, contexto={'proyecto': 'PRUEBA'})
    assert huella_grafo(RED) == antes and r['aplicada'] is False
    assert r['agente']['control'] == 'mappo_gat' and r['agente']['metodo'] == 'MAPPO-GAT lagrangiano'
    assert r['regla']['obras'] and r['acierta'] in ('agente', 'regla', 'empate')
    assert r['decisiones'], 'en una red fuera de norma propone algo'
    primera = r['decisiones'][0]
    assert primera['agente'] == 'alimentador:S0T0F0' and primera['accion']['tipo'] == 'banco'
    assert primera['explicacion'].startswith('Propone ') and 'valor del crítico' in primera['explicacion']
    assert len(registro.decisiones()) == len(r['decisiones']) and registro.aciertos()
    registro.deshacer(primera['id'])
    otra = proponer_mappo_en_sombra(RED, P, politica, registro=registro)
    vetada = (primera['accion']['tipo'], primera['accion']['elemento'])
    assert vetada not in {(d['accion']['tipo'], d['accion']['elemento']) for d in otra['decisiones']}


def test_114_rf119_el_motor_abierto_juzga_la_propuesta_sin_aplicarla(tmp_path, monkeypatch):
    """114:RF-119, 117:RF-26 a RF-31 — la propuesta en sombra lleva el juicio del motor abierto sobre la red con sus
    obras: su flujo y el escudo de cortocircuito y fiabilidad frente a la de partida; la fiabilidad sin tasas queda
    pendiente con su motivo y no cuenta como cumplida. Si el motor abierto falla, se dice y la propuesta sigue."""
    from convertersmartgrid.adaptadores import mappo_sombra as ms
    from convertersmartgrid.adaptadores.motores_estudio import agentes

    registro = RegistroExperiencia(tmp_path / 'registro')
    antes = huella_grafo(RED)
    r = ms.proponer_mappo_en_sombra(RED, P, politica_de_la_escalera(), registro=registro)
    assert huella_grafo(RED) == antes and r['aplicada'] is False
    juez = r['juez']
    assert juez['estado'] == 'hecho' and juez['admitida'] in (True, False)
    assert juez['flujo']['estudio'] in ('flujo', 'flujo_desequilibrado') and juez['flujo']['motor']
    assert 'fiabilidad' in juez['pendientes'], 'sin las tasas de la empresa la fiabilidad no se da por cumplida'

    def falla(*_a, **_k):
        raise RuntimeError('motor roto')
    monkeypatch.setattr(agentes, 'flujo_para_agente', falla)
    r = ms.proponer_mappo_en_sombra(RED, P, politica_de_la_escalera(), registro=registro)
    assert r['juez']['estado'] == 'sin_juez' and 'motor roto' in r['juez']['motivo'] and r['decisiones']


def test_114_rf55_una_masac_no_propone_por_este_camino():
    """114:RF-55 — la propuesta de obras es de MAPPO-GAT; otra política se rechaza con su motivo."""
    from convertersmartgrid.adaptadores.mappo_sombra import es_mappo, proponer_mappo_en_sombra

    assert not es_mappo(object())
    with pytest.raises(SombraError, match='MAPPO-GAT'):
        proponer_mappo_en_sombra(RED, P, object())


def test_114_rf57_una_politica_de_otra_observacion_no_se_abre(tmp_path):
    """114:RF-57 — las de Colab de antes del 2026-12-03 no ven los multiplicadores: se piden de nuevo, no se adivinan."""
    from convertersmartgrid.adaptadores.madrl_politica import PoliticaError, cargar_mappo

    m = instalar_politica_de_la_escalera(tmp_path / 'm')
    assert cargar_mappo(tmp_path / 'm').familia == 'mappo_gat'
    (tmp_path / 'm' / 'modelo.json').write_text(json.dumps({**m, 'observacion': None}), encoding='utf-8')
    with pytest.raises(PoliticaError, match='vuelva a entrenarla'):
        cargar_mappo(tmp_path / 'm')
    with pytest.raises(PoliticaError, match='no hay una política'):
        cargar_mappo(tmp_path / 'vacia')


def test_114_rf58_la_puerta_instala_la_politica_en_el_modo_sombra(tmp_path, monkeypatch):
    """114:RF-58 — la que pasa la puerta de la 074 queda como la política de obras de la web, con la anterior guardada."""
    from apoyo import cargar_herramienta

    from convertersmartgrid.presentacion.web import agente_sombra

    monkeypatch.setenv('CSG_AGENTE_DATA', str(tmp_path / 'agente'))
    puerta = cargar_herramienta('madrl_puerta.py', tools_en_path=True)
    instalar_politica_de_la_escalera(tmp_path / 'traida')
    destino = puerta.instalar_en_sombra(tmp_path / 'traida')
    assert destino == agente_sombra.carpeta_politica_obras()
    assert agente_sombra.politica_de_obras().familia == 'mappo_gat'
    assert '[--instalar]' in puerta.__doc__
    # 114:RF-122: al instalarla queda el veredicto de su puerta de control; sin evidencia, en sombra.
    assert (destino / 'control.json').is_file() and agente_sombra.modo_de_la_politica()[0] == 'sombra'


def test_114_rf128_el_director_pasa_protegidos_y_modos_a_mappo_y_a_su_regla(tmp_path):
    """114:RF-128, 114:RF-112, 114:RF-109 — 'obras_del_operador_vinculantes', 'recalibracion_sin_cambios_fisicos': lo que
    el operador vetó no lo propone MAPPO-GAT ni lo pone la regla con que se le compara, y en recalibración ninguno de los
    dos propone obras. Hasta el 2026-12-07 el director solo daba los protegidos a MASAC."""
    from convertersmartgrid.adaptadores.coordinacion_agentes import Director

    politica = politica_de_la_escalera()
    libre = Director().coordinar(RED, P, politica)
    vetado = libre['decisiones'][0]['accion']['elemento']
    r = Director().coordinar(RED, P, politica, protegidos=[vetado])
    assert all(d['accion']['elemento'] != vetado for d in r['decisiones'])
    assert r['regla']['obras'] and all(o.rsplit(':', 1)[1] != vetado for o in r['regla']['obras'])
    quieto = Director().coordinar(RED, P, politica, modos={'S0T0F0': 'recalibracion'})
    assert quieto['decisiones'] == [] and quieto['regla']['obras'] == []
    assert 'maniobras_sin_uso' in quieto, '114:RF-129: la propuesta dice qué maniobras no tienen uso'

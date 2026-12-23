"""Los entrenamientos de las obras usan todo lo que lleva su paquete de Colab (auditoría del 2026-12-08).

Spec 114 (RF-132 a RF-134), 113 (RF-137) y 050 (RF-69). El paquete llevaba desde el 2026-12-07 las redes de todos los
sistemas (``sistemas.json``) y las demostraciones del coordinador (114:RF-123, RF-124), y ni ``madrl_entrenar.py`` ni
``masac_agente.py entrenar`` las leían; MASAC no llevaba los episodios de la escalera, y un MASAC promovido por el
aprendizaje continuo no quedaba en la sombra. Con redes sintéticas e inventadas: ningún dato de la distribuidora.
"""
from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path

import pytest

from apoyo import cargar_herramienta
from convertersmartgrid.adaptadores import sistemas_paquete as sp
from convertersmartgrid.adaptadores.madrl_pide import ESQUEMA_DEMOSTRACION, prior_de_tipos
from convertersmartgrid.aplicacion import entrenamiento_remoto as er

torch = pytest.importorskip('torch')


def _escribir(ruta: Path, dato) -> None:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(json.dumps(dato), encoding='utf-8')


def _episodio(obras: list[dict]) -> dict:
    """Un episodio de la escalera con obra medida en DIgSILENT, como los que deja la web (114:RF-45)."""
    return {'schema': 'convertersmartgrid-agent-episode-v1', 'tipo': 'obras', 'proyecto': 'P', 'alimentador': 'A',
            'resultado': 'con_obra', 'procedencia': {'etiqueta': 'motor_nativo'},
            'separacion': {'fuente': 'txt', 'empresa': 'E'}, 'elegida': {'obras': obras}}


def _episodios_en(carpeta: Path, episodios: list[dict]) -> None:
    ruta = carpeta / 'colab' / 'obras.jsonl'
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(''.join(json.dumps(e) + '\n' for e in episodios), encoding='utf-8')


def _demostraciones(carpeta: Path) -> None:
    """Dos carteras de PIDE inventadas: una aprobada con bancos y una SET nueva, otra anterior con una terna."""
    filas = [{'schema': ESQUEMA_DEMOSTRACION, 'empresa': 'E1', 'proyecto': 'P1', 'alimentador': 'A1', 'anio': 2027,
              'familias': ['bancos', 'nueva_set'], 'causas': [], 'inversion': 1.0, 'etiqueta': 'pide_aprobado',
              'peso': 1.0, 'cita': {}},
             {'schema': ESQUEMA_DEMOSTRACION, 'empresa': 'E2', 'proyecto': 'P2', 'alimentador': 'A2', 'anio': 2028,
              'familias': ['nueva_terna'], 'causas': [], 'inversion': 2.0, 'etiqueta': 'pide_anterior',
              'peso': 0.5, 'cita': {}}]
    ruta = carpeta / 'demostraciones.jsonl'
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(''.join(json.dumps(f) + '\n' for f in filas), encoding='utf-8')


def _sistemas(datos: Path, otros: dict[str, dict], parametros: dict | None = None) -> None:
    """Un ``sistemas.json`` como el de ``entrenar_colab._dataset_madrl``: la principal arriba y cada otra en su carpeta."""
    sistemas = [{'seudonimo': 'S000principal', 'carpeta': '.', 'principal': True, 'huella': 'h0', 'barras': 0}]
    for seudo, grafo in otros.items():
        _escribir(datos / 'sistemas' / seudo / 'grafo.json', grafo)
        if parametros is not None:
            _escribir(datos / 'sistemas' / seudo / 'parametros.json', parametros)
        sistemas.append({'seudonimo': seudo, 'carpeta': f'sistemas/{seudo}', 'principal': False, 'huella': 'h',
                         'barras': len(grafo['nodos'])})
    _escribir(datos / 'sistemas.json', {'schema': sp.ESQUEMA_SISTEMAS, 'sistemas': sistemas, 'fuera': []})


def _args(familia: str, datos: Path, salida: Path, **cambios: str) -> list[str]:
    """La orden de Colab de la familia, con sus carpetas en ``datos`` y ``salida`` (con espacios, como en el equipo) y
    los valores de ``cambios`` (``iteraciones='2'``) en lugar de los de la H100."""
    orden = er.orden_de_entrenamiento(familia, datos='D', salida='S', semilla=3).split()[1:]
    args = [f'{datos}{t[1:]}' if t.startswith('D/') else f'{salida}{t[1:]}' if t.startswith('S/') else t for t in orden]
    for clave, valor in cambios.items():
        args[args.index('--' + clave.replace('_', '-')) + 1] = valor
    return args


# ------------------------------------------------------------------ 114:RF-132: las redes del paquete
def test_114_rf132_el_paquete_da_todas_sus_redes_y_sin_sistemas_solo_la_de_arriba(tmp_path):
    """114:RF-132 — con ``sistemas.json`` salen la red principal (primero) y la de cada sistema, con su carpeta; sin él,
    solo la de ``--grafo``, como siempre; un sistema listado sin su grafo es un error, no una red menos en silencio."""
    datos = tmp_path / 'datos'
    _escribir(datos / 'grafo.json', {'nodos': {'a': {}}})
    assert [r.seudonimo for r in sp.redes_del_paquete(datos / 'grafo.json', None)[0]] == ['principal']
    redes, avisos = sp.redes_del_paquete(datos / 'grafo.json', datos / 'sistemas.json')
    assert len(redes) == 1 and 'sin sistemas.json' in avisos[0]
    _sistemas(datos, {'S1': {'nodos': {'b': {}, 'c': {}}}})
    redes, _ = sp.redes_del_paquete(datos / 'grafo.json', datos / 'sistemas.json')
    assert [(r.seudonimo, r.principal, len(r.grafo['nodos'])) for r in redes] == [
        ('S000principal', True, 1), ('S1', False, 2)]
    assert redes[1].episodios('episodios') == datos / 'sistemas' / 'S1' / 'episodios'
    (datos / 'sistemas' / 'S1' / 'grafo.json').unlink()
    with pytest.raises(sp.SistemasError, match='S1'):
        sp.redes_del_paquete(datos / 'grafo.json', datos / 'sistemas.json')
    _escribir(datos / 'sistemas.json', {'schema': 'otro', 'sistemas': []})
    with pytest.raises(sp.SistemasError, match='esquema'):
        sp.redes_del_paquete(datos / 'grafo.json', datos / 'sistemas.json')


def test_114_rf132_la_red_de_cada_episodio_se_elige_con_la_semilla():
    """114:RF-132 — la misma semilla elige las mismas redes; todas juegan, y con una sola red es siempre esa."""
    a, b = sp.EleccionDeRed(3, 7), sp.EleccionDeRed(3, 7)
    sa = [a.siguiente() for _ in range(60)]
    assert sa == [b.siguiente() for _ in range(60)] and set(sa) == {0, 1, 2} and sum(a.veces) == 60
    assert [sp.EleccionDeRed(1, 5).siguiente() for _ in range(4)] == [0, 0, 0, 0]


# ------------------------------------------------------------------ 114:RF-133: el coordinador
def test_114_rf133_el_reparto_de_las_carteras_es_por_tipo_de_obra_y_pesado():
    """114:RF-133 — las familias de las carteras pasan a los tipos de acción del entorno pesadas por cartera (aprobada 1,
    anterior 0,5); una SET nueva no es una acción del alimentador y se cuenta."""
    reparto, cuenta = prior_de_tipos([{'familias': ['bancos', 'nueva_set'], 'peso': 1.0},
                                      {'familias': ['nueva_terna'], 'peso': 0.5}])
    assert reparto == pytest.approx({'banco': 1 / 1.5, 'terna': 0.5 / 1.5})
    assert cuenta == {'demostraciones': 2, 'familias_sin_accion': {'nueva_set': 1}}


def test_114_rf149_transferencia_y_cambio_de_tension_de_las_carteras_ensenan_su_escalon():
    """114:RF-149 — las familias de las carteras de PIDE con escalón en ``escalera-v1`` enseñan todas: la transferencia
    a ``transferencia`` y el cambio de tensión a ``nivel``. Hasta el 2026-12-15 solo cinco familias tenían escalón y
    las transferencias y cambios de tensión de los PIDE de otras empresas se descartaban."""
    from convertersmartgrid.adaptadores.madrl_pide import prior_de_tipos
    reparto, cuenta = prior_de_tipos([{'familias': ['transferencia'], 'peso': 1.0},
                                      {'familias': ['cambio_tension', 'nueva_sed'], 'peso': 1.0}])
    assert reparto == pytest.approx({'nivel': 0.5, 'transferencia': 0.5})
    assert cuenta == {'demostraciones': 2, 'familias_sin_accion': {'nueva_sed': 1}}


# ------------------------------------------------------------------ MAPPO-GAT con todo el paquete
def _grafo_mappo(prefijo: str, n: int = 7, p_mw: float = 0.35) -> dict:
    nodos = {f'{prefijo}{i}': {'kv': 10.0, 'p_mw': p_mw, 'q_mvar': p_mw * 0.85} for i in range(1, n)}
    nodos[f'{prefijo}0'] = {'kv': 10.0, 'fuente': True, 'v_pu': 1.0}
    ramas = [{'id': f'{prefijo}L{i}', 'clase': 'ElmLne', 'desde': f'{prefijo}{i}', 'hasta': f'{prefijo}{i + 1}',
              'r_ohm': 0.6, 'x_ohm': 0.5, 'inom_ka': 1.0, 'cerrada': True} for i in range(n - 1)]
    return {'nodos': nodos, 'ramas': ramas}


def _banco_de(grafo: dict, parametros) -> str:
    """La barra del primer banco que el entorno de MAPPO-GAT ofrece en esa red."""
    from convertersmartgrid.adaptadores.madrl_obras import EntornoObras, zonas_por_alimentador
    e = EntornoObras(grafo, zonas_por_alimentador(grafo), parametros)
    return next(x.elemento for acciones in e.acciones.values() for x in acciones if x.tipo == 'banco')


def test_114_rf132_rf133_mappo_entrena_con_todas_las_redes_su_escalera_y_el_coordinador(tmp_path):
    """114:RF-132, RF-133, RF-56 — ``madrl_entrenar.py`` con el paquete entero: cada episodio de PPO juega una de las
    redes, imita la escalera de cada red con sus episodios, aprende del coordinador el reparto de las carteras y deja
    todas las redes como vistas en el manifiesto, con lo que jugó cada una."""
    pytest.importorskip('torch_geometric')
    from convertersmartgrid.adaptadores.madrl_obras import ParametrosObras
    p = ParametrosObras(0.95, 1.05, 100.0, 0.3, 10.0, candidatos=5, max_bancos=5)
    datos = tmp_path / 'datos'
    principal, otra = _grafo_mappo('A'), _grafo_mappo('B', p_mw=0.4)
    _escribir(datos / 'grafo.json', principal)
    _escribir(datos / 'parametros.json', {'obras': asdict(p)})
    _sistemas(datos, {'S1': otra}, {'obras': asdict(p)})
    _episodios_en(datos / 'episodios', [_episodio([{'clase': 'condensador', 'barra': _banco_de(principal, p)}])])
    _episodios_en(datos / 'sistemas' / 'S1' / 'episodios',
                  [_episodio([{'clase': 'condensador', 'barra': _banco_de(otra, p)}])])
    _demostraciones(datos / 'coordinador')
    args = _args('madrl_obras', datos, tmp_path / 's', iteraciones='2', dispositivo='cpu')
    args += ['--episodios-por-iteracion', '3', '--epocas', '1', '--epocas-imitacion', '2', '--epocas-coordinador', '2']
    assert cargar_herramienta('madrl_entrenar.py').main(args) == 0
    salida = json.loads((tmp_path / 's' / 'resultado.json').read_text(encoding='utf-8'))
    sistemas = salida['gatv2']['sistemas']
    assert [s['seudonimo'] for s in sistemas] == ['S000principal', 'S1']
    assert sum(s['episodios'] for s in sistemas) == 2 * 3, 'cada episodio de PPO juega una de las redes'
    manifiesto = json.loads((tmp_path / 's' / 'modelo' / 'modelo.json').read_text(encoding='utf-8'))
    assert len(manifiesto['entrenamiento']) == 2, 'las dos redes, vistas para la puerta'
    assert [r['seudonimo'] for r in manifiesto['imitacion']['redes']] == ['S000principal', 'S1']
    assert manifiesto['imitacion']['pasos'] >= 2
    c = manifiesto['coordinador']
    assert c['reparto'] == pytest.approx({'banco': 1 / 1.5, 'terna': 0.5 / 1.5})
    assert c['redes'] == 2 and c['familias_sin_accion'] == {'nueva_set': 1}
    assert manifiesto['retraso_obras']['usado'] is False, 'el paquete no trae el dataset regulatorio'


def test_114_rf132_mappo_sin_sistemas_ni_coordinador_entrena_como_antes(tmp_path):
    """114:RF-132 — un paquete de un proyecto (sin ``sistemas.json`` ni ``coordinador/``) entrena con la red de arriba
    y lo dice, sin fallar."""
    pytest.importorskip('torch_geometric')
    from convertersmartgrid.adaptadores.madrl_obras import ParametrosObras
    p = ParametrosObras(0.95, 1.05, 100.0, 0.3, 10.0, candidatos=5, max_bancos=5)
    datos = tmp_path / 'datos'
    _escribir(datos / 'grafo.json', _grafo_mappo('A'))
    _escribir(datos / 'parametros.json', {'obras': asdict(p)})
    args = _args('madrl_obras', datos, tmp_path / 's', iteraciones='1', dispositivo='cpu')
    assert cargar_herramienta('madrl_entrenar.py').main(args) == 0
    manifiesto = json.loads((tmp_path / 's' / 'modelo' / 'modelo.json').read_text(encoding='utf-8'))
    assert len(manifiesto['entrenamiento']) == 1 and 'coordinador' not in manifiesto
    assert 'sistemas' not in json.loads((tmp_path / 's' / 'resultado.json').read_text(encoding='utf-8'))['gatv2']


# ------------------------------------------------------------------ MASAC con todo el paquete
def _masac_red(semilla: int, parametros):
    from convertersmartgrid.adaptadores.masac_entorno import red_sintetica
    return red_sintetica(semilla, sistemas=1, sets=1, alimentadores=1, barras=7, carga_mw=0.4)


def _parametros_masac():
    from convertersmartgrid.adaptadores.madrl_obras import ParametrosObras
    from convertersmartgrid.adaptadores.masac_entorno import ParametrosAgente
    obras = ParametrosObras(0.95, 1.05, 100.0, 0.3, 10.0, candidatos=3, max_bancos=3, max_pasos=4)
    return ParametrosAgente(obras, 1.0, 5.0, factor_valle=0.4, max_tomas=0, max_transferencias=0, max_consignas=0,
                            paso_consigna_pu=None)


def _banco_masac(grafo: dict, p) -> str:
    """La barra de un banco que la máscara de un alimentador deja elegir al empezar el episodio."""
    from convertersmartgrid.adaptadores.masac_entorno import EntornoAgente
    e = EntornoAgente(grafo, p)
    obs, _ = e.reset(seed=1)
    for a in e.agents:
        m = obs[a]['action_mask']
        for i, x in enumerate(e.huecos[a]):
            if x is not None and x.tipo == 'banco' and m[i]:
                return x.elemento
    pytest.fail('la red sintética no ofrece ningún banco al empezar')


def test_114_rf134_las_obras_de_la_escalera_entran_en_la_memoria_de_sac():
    """114:RF-134 — las obras medidas de la escalera, jugadas en el entorno, dan transiciones para la memoria; una obra
    que el entorno no ofrece se cuenta y no se juega; los multiplicadores quedan como estaban."""
    from convertersmartgrid.adaptadores.masac_entorno import EntornoAgente
    from convertersmartgrid.adaptadores.masac_politica import transiciones_de_demostraciones
    p = _parametros_masac()
    g = _masac_red(7, p)
    e = EntornoAgente(g, p)
    antes = dict(e.lagrange.multiplicadores)
    banco = _banco_masac(g, p)
    nuevas, cuenta = transiciones_de_demostraciones(e, [[('banco', banco)], [('banco', 'Barra Fantasma')]])
    assert cuenta['demostraciones'] == 2 and cuenta['jugadas'] == 1 and cuenta['fuera'] == 1
    assert nuevas and cuenta['transiciones'] == len(nuevas)
    assert any(t['accion'] != 0 for _n, t in nuevas), 'la obra de la escalera es una de las transiciones'
    assert e.lagrange.multiplicadores == antes


def test_114_rf132_rf134_masac_entrena_con_todas_las_redes_su_memoria_y_el_coordinador(tmp_path):
    """114:RF-132 a RF-134, 113:RF-137 — ``masac_agente.py entrenar`` con la orden de Colab y el paquete entero: juega
    las dos redes, empieza con las transiciones de la escalera de cada una, aprende del coordinador y lo dice todo en su
    resultado y en su manifiesto."""
    p = _parametros_masac()
    datos = tmp_path / 'datos'
    principal, otra = _masac_red(7, p), _masac_red(8, p)
    _escribir(datos / 'grafo.json', principal)
    _escribir(datos / 'parametros.json', asdict(p))
    _sistemas(datos, {'S1': otra}, asdict(p))
    _episodios_en(datos / 'episodios', [_episodio([{'clase': 'condensador', 'barra': _banco_masac(principal, p)}])])
    _episodios_en(datos / 'sistemas' / 'S1' / 'episodios',
                  [_episodio([{'clase': 'condensador', 'barra': _banco_masac(otra, p)}])])
    _demostraciones(datos / 'coordinador')
    args = _args('masac_obras', datos, tmp_path / 's', episodios='4', dispositivo='cpu')
    args += ['--epocas-coordinador', '2']
    assert cargar_herramienta('masac_agente.py').main(args) == 0
    r = json.loads((tmp_path / 's' / 'resultado.json').read_text(encoding='utf-8'))
    assert [s['seudonimo'] for s in r['sistemas']] == ['S000principal', 'S1']
    assert sum(s['episodios'] for s in r['sistemas']) == 4
    assert r['transiciones_previas']['jugadas'] == 2 and r['transiciones_previas']['transiciones'] > 0
    assert r['coordinador']['reparto'] == pytest.approx({'banco': 1 / 1.5, 'terna': 0.5 / 1.5})
    assert r['coordinador']['familias_sin_accion'] == {'nueva_set': 1}
    manifiesto = json.loads((tmp_path / 's' / 'modelo' / 'modelo.json').read_text(encoding='utf-8'))
    assert manifiesto['sistemas'] == r['sistemas'] and manifiesto['transiciones_previas'] == r['transiciones_previas']


def test_114_rf132_masac_sin_sistemas_ni_episodios_entrena_como_antes(tmp_path):
    """114:RF-132 — sin ``sistemas.json``, sin episodios y sin coordinador, la misma orden entrena con la red de arriba."""
    p = _parametros_masac()
    datos = tmp_path / 'datos'
    _escribir(datos / 'grafo.json', _masac_red(7, p))
    _escribir(datos / 'parametros.json', asdict(p))
    args = _args('masac_obras', datos, tmp_path / 's', episodios='2', dispositivo='cpu')
    assert cargar_herramienta('masac_agente.py').main(args) == 0
    r = json.loads((tmp_path / 's' / 'resultado.json').read_text(encoding='utf-8'))
    assert 'sistemas' not in r and r['transiciones_previas']['transiciones'] == 0 and len(r['curva']) == 2


def test_114_rf118_rf115_masac_se_examina_en_el_arnes_y_por_anios_con_convergencia_y_patron(tmp_path, capsys):
    """114:RF-118, RF-115, RF-116, RF-94 y RF-110 — ``masac_agente.py entrenar`` con la penalidad de no convergencia, el
    patrón de las curvas medidas para la red sin medición y, al terminar, el examen de cada red en el arnés de hilos
    (registro junto a la política, con la huella de sus pesos) y el de los años del PIDE con la escalera de referencia.
    Sin los costos de la escalera, la recompensa vectorial se dice que falta y no se supone."""
    from convertersmartgrid.adaptadores.arnes_agentes import leer_registro
    from convertersmartgrid.adaptadores.masac_entorno import jerarquia
    p = _parametros_masac()
    datos = tmp_path / 'datos'
    principal, otra = _masac_red(7, p), _masac_red(8, p)
    _escribir(datos / 'grafo.json', principal)
    _escribir(datos / 'parametros.json', asdict(p))
    _sistemas(datos, {'S1': otra}, asdict(p))
    _escribir(tmp_path / 'patron.json', {'origen': 'curvas inventadas', 'periodo': 2,
                                         'curvas': {'X': {'2024': [1.0, 2.0, 3.0], '2025': [1.1, 2.2, 3.3]}}})
    def _codigos(g):
        return [ag.codigo for ag in jerarquia(g).values() if ag.nivel == 'alimentador']
    _escribir(tmp_path / 'anios.json', {'anios': [2026, 2027], 'anio_base': 2026,
                                        'factores': {c: {'2027': 1.1} for c in _codigos(principal)},
                                        'factores_por_red': {'S000principal': {c: {'2027': 1.1}
                                                                               for c in _codigos(principal)},
                                                             'S1': {c: {'2027': 1.2} for c in _codigos(otra)}}})
    args = _args('masac_obras', datos, tmp_path / 's', episodios='2', dispositivo='cpu')
    args += ['--penalidad-convergencia', '1', '--patron-curvas', str(tmp_path / 'patron.json'),
             '--anios-pide', str(tmp_path / 'anios.json')]
    assert cargar_herramienta('masac_agente.py').main(args) == 0
    texto = capsys.readouterr().out
    assert 'Convergencia: cada paso que no converge cuesta 1.0' in texto
    assert 'Patrón de demanda: 1 alimentadores medidos de curvas inventadas' in texto
    r = json.loads((tmp_path / 's' / 'resultado.json').read_text(encoding='utf-8'))
    assert set(r['arnes']) == {'masac_principal', 'masac_S1'}
    for nombre, examen in r['arnes'].items():
        assert examen['error'] is None and examen['episodios'] == 1, nombre
        linea = leer_registro(examen['registro'])[0]
        assert linea['politica'].startswith('masac:') and 'admitido' in linea
    anios = r['por_anios']
    assert 'escalera' in anios['politicas'], 'la escalera del conversor es la referencia por años'
    assert any('sin los costos de la escalera' in a for a in anios['avisos']) and anios['frente'] is False
    sistemas = r['por_anios_sistemas']
    assert sistemas['redes'] == 2 and 'en_norma' in sistemas, 'la escalera juega la red unida de los dos sistemas'
    assert (tmp_path / 's' / 'modelo' / 'arnes_sistemas' / 'anios_escalera.jsonl').is_file()
    _escribir(tmp_path / 'anios.json', {'anios': [2026], 'factores': {}})
    _escribir(tmp_path / 'patron.json', {'origen': 'curvas inventadas', 'periodo': 2, 'curvas': {'X': {'2025': [1]}}})
    args[args.index('--modelo-salida') + 1] = str(tmp_path / 's2')
    assert cargar_herramienta('masac_agente.py').main(args) == 0, 'lo que falta se dice y el entrenamiento sigue'
    texto = capsys.readouterr().out
    assert 'Patrón de demanda: no se usa' in texto


def test_114_rf132_una_red_que_no_encaja_con_el_actor_no_entra():
    """114:RF-132 — MASAC comparte el actor de cada nivel: una red cuyos parámetros dan otras dimensiones es un error
    en ``entrenar_masac`` (el guion la deja fuera antes y lo dice)."""
    from dataclasses import replace

    from convertersmartgrid.adaptadores.masac_entorno import EntornoAgente
    from convertersmartgrid.adaptadores.masac_politica import comprobar_compatibles
    p = _parametros_masac()
    a = EntornoAgente(_masac_red(7, p), p)
    b = EntornoAgente(_masac_red(8, p), replace(p, obras=replace(p.obras, candidatos=5)))
    comprobar_compatibles([a, EntornoAgente(_masac_red(8, p), p)])
    if b.dimensiones() != a.dimensiones():
        with pytest.raises(ValueError, match='dimensiones'):
            comprobar_compatibles([a, b])


# ------------------------------------------------------------------ 113:RF-137: el paquete y las órdenes
def test_113_rf137_las_ordenes_de_las_obras_leen_todo_el_paquete():
    """113:RF-137 — las órdenes de las dos familias de obras pasan las redes de los sistemas y el coordinador, y la de
    MASAC sus episodios para la memoria; la web prepara los dos paquetes con episodios y coordinador."""
    for familia in ('madrl_obras', 'masac_obras'):
        orden = er.orden_de_entrenamiento(familia, datos='D', salida='S', semilla=1)
        assert '--sistemas D/sistemas.json' in orden and '--demostraciones D/coordinador' in orden, familia
    assert '--transiciones D/episodios' in er.orden_de_entrenamiento('masac_obras', datos='D', salida='S', semilla=1)
    texto = (Path(__file__).resolve().parents[1] / 'src' / 'convertersmartgrid' / 'presentacion' / 'web'
             / 'entrenar_colab.py').read_text(encoding='utf-8')
    assert "con_episodios=familia == 'madrl_obras'" not in texto and 'con_episodios=True' in texto
    assert "con_coordinador=familia == 'madrl_obras'" not in texto and 'con_coordinador=True' in texto
    from convertersmartgrid.presentacion.web import entrenar_colab as ec
    assert ec.ESQUEMA_SISTEMAS == sp.ESQUEMA_SISTEMAS, 'lo que escribe la web es lo que leen los guiones'


# ------------------------------------------------------------------ 050:RF-69: el MASAC promovido, en la sombra
def test_050_rf69_el_masac_promovido_queda_en_la_sombra_y_el_rechazado_no(tmp_path, monkeypatch):
    """050:RF-69 — la puerta de MASAC del aprendizaje continuo no instala al examinar; si el registro lo promueve tras la
    puerta conjunta, queda como la política MASAC de la sombra con la anterior guardada; si no, nada cambia."""
    from test_vinculos_aprendizaje import PAQUETE, _traido

    from convertersmartgrid.aplicacion import aprendizaje_continuo as ac
    from convertersmartgrid.aplicacion.model_registry import RegistroModelo
    from convertersmartgrid.presentacion.web import agente_sombra

    sombra = tmp_path / 'agente' / agente_sombra.CARPETA_MASAC
    monkeypatch.setattr(agente_sombra, 'carpeta_politica_masac', lambda: sombra)
    herramienta = cargar_herramienta('aprendizaje_continuo.py', tools_en_path=True)
    red = tmp_path / 'red'
    _escribir(red / 'grafo.json', {'nodos': {}})
    _escribir(red / 'parametros.json', {})
    informes = iter([{'pasa': True, 'motivos': [], 'agente': {'costo': 5.0}},
                     {'pasa': False, 'motivos': ['pierde frente a la escalera'], 'agente': {'costo': 9.0}}])

    def informe(orden, salida):
        assert '--instalar' not in orden, 'al examinar no se instala: lo decide el registro'
        return 0, next(informes)
    monkeypatch.setattr(herramienta, '_informe_de', informe)
    traidos, registro = tmp_path / 'traidos', RegistroModelo(tmp_path / 'registro')
    preparados = {'masac_obras': {'huella': PAQUETE, 'origen': str(red)}}
    examinadores = {'masac_obras': herramienta._examinar_masac}
    r = ac.puerta_local_de_traido(_traido(traidos, 'masac_obras', 'c1'), registro=registro, preparados=preparados,
                                  examinadores=examinadores)
    assert r['activado'] is True and r['instalado'] == str(sombra)
    assert json.loads((sombra / 'modelo.json').read_text(encoding='utf-8')) == {'politica': 'masac'}
    # 114:RF-122: con la instalación queda su puerta de control; sin las reglas ni la evaluación, en sombra.
    from convertersmartgrid.adaptadores.registro_control import modo_registrado
    assert modo_registrado(sombra) == ('sombra', 'la puerta de control la dejó en sombra')
    r2 = ac.puerta_local_de_traido(_traido(traidos, 'masac_obras', 'c2'), registro=registro, preparados=preparados,
                                   examinadores=examinadores)
    assert r2['activado'] is False and 'instalado' not in r2
    assert not sombra.with_name(f'{sombra.name}_anterior').exists(), 'el rechazado no desplaza al instalado'

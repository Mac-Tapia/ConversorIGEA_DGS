"""Spec 114, RF-104 a RF-107: la política MAPPO-GAT ve el escalón de la escalera de cada obra y sus magnitudes.

Desde 114:RF-98 los agentes eligen entre los escalones de la escalera (banco, sección, terna, regulador…), pero la
observación de ``madrl_politica`` seguía marcando cada obra con 0 si era banco y 1 si era cualquier otra cosa: una
sección y una terna del mismo camino llegaban al actor idénticas, y la política no veía ni los kvar del banco ni el
largo ni el costo. Las funciones nuevas se piden con ``_de`` para que, sin ellas, la prueba falle por su aserción.
"""
from __future__ import annotations

import json
import math
import os
from pathlib import Path

import numpy as np
import pytest

torch = pytest.importorskip('torch')
pytest.importorskip('torch_geometric')

from convertersmartgrid.adaptadores import madrl_obras as mo
from convertersmartgrid.adaptadores import madrl_politica as mp
from convertersmartgrid.aplicacion import escalera_optima as eo


def _de(modulo, nombre: str):
    assert hasattr(modulo, nombre), f'{modulo.__name__} no tiene {nombre}: la política no ve el escalón de cada obra'
    return getattr(modulo, nombre)


def _plano() -> mo.EntornoPlano:
    """Un alimentador largo y delgado, con subtensión: la escalera le ofrece bancos, sección, terna y regulador."""
    n = 10
    nodos = {f'A{i}': {'kv': 10.0, 'p_mw': 0.3, 'q_mvar': 0.24} for i in range(1, n)}
    nodos['A0'] = {'kv': 10.0, 'fuente': True, 'v_pu': 1.0}
    ramas = [{'id': f'AL{i}', 'clase': 'ElmLne', 'desde': f'A{i}', 'hasta': f'A{i + 1}', 'r_ohm': 0.6, 'x_ohm': 0.3,
              'inom_ka': 0.2, 'cerrada': True, 'km': 2.0} for i in range(n - 1)]
    p = mo.ParametrosObras(0.95, 1.05, 100.0, 0.3, 10.0, costo_terna_km=50.0, candidatos=3, max_bancos=3, max_pasos=8,
                           conductores=(('AAAC 120', 10.0, 0.28, 0.35, 0.33), ('AAAC 240', 10.0, 0.14, 0.33, 0.5)),
                           costo_seccion_km=30.0, costo_regulador=900.0, regulador_min_km=15.0, margen_sin_tasa=1.0)
    plano = mo.EntornoPlano(mo.EntornoObras({'nodos': nodos, 'ramas': ramas}, {'A': list(nodos)}, p))
    plano.reiniciar()
    return plano


def _acciones(plano: mo.EntornoPlano) -> list[mo.Accion]:
    return [plano.e.acciones[a][i - 1] for a, i in plano.todas]


def _comprobar_observacion(plano: mo.EntornoPlano, o) -> None:
    """Lo que vale en cualquier red: un escalón por obra en one-hot y magnitudes finitas y acotadas."""
    tipos = _de(mp, 'TIPOS_OBRA')
    magnitudes = _de(mp, 'MAGNITUDES_OBRA')
    acciones = _acciones(plano)
    assert np.asarray(o['tipo']).shape == (len(acciones), len(tipos)), 'el tipo de cada obra, en one-hot'
    assert np.allclose(np.asarray(o['tipo']).sum(1), 1.0) and set(np.unique(o['tipo'])) <= {0.0, 1.0}
    assert [tipos[int(k)] for k in np.argmax(o['tipo'], 1)] == [a.tipo for a in acciones]
    m = np.asarray(o['magnitudes'])
    assert m.shape == (len(acciones), len(magnitudes)) and m.dtype == np.float32
    assert np.isfinite(m).all() and (m >= 0).all() and (m <= 10).all(), 'magnitudes normalizadas, sin miles ni negativos'


# ------------------------------------------------------------------ RF-104: el escalón de cada obra
def test_114_rf104_cada_obra_lleva_su_escalon_en_one_hot_con_todos_los_de_la_escalera():
    """114:RF-104 — el one-hot tiene un tipo por escalón de ``escalera_optima.ESCALONES``, en su orden, aunque la red no
    los ofrezca todos; la sección, la terna y el regulador ya no son el mismo «1»."""
    tipos = _de(mp, 'TIPOS_OBRA')
    assert tipos == tuple(mo.TIPO_DE_ESCALON[e] for e in eo.ESCALONES)
    plano = _plano()
    o = mp.observacion_grafo(plano)
    _comprobar_observacion(plano, o)
    vistos = {a.tipo for a in _acciones(plano)}
    assert {'banco', 'seccion', 'terna', 'regulador'} <= vistos, vistos


def test_114_rf104_una_seccion_y_una_terna_del_mismo_tramo_no_llegan_iguales_al_actor():
    """114:RF-104 — con 0/1, una sección y una terna que acaban en el mismo tramo daban el mismo logit."""
    plano = _plano()
    o = mp.observacion_grafo(plano)
    acciones = _acciones(plano)
    pares = [(i, j) for i, a in enumerate(acciones) for j, b in enumerate(acciones)
             if a.tipo == 'seccion' and b.tipo == 'terna' and o['sitio'][i] == o['sitio'][j]]
    assert pares, 'la red de prueba debe ofrecer una sección y una terna en el mismo tramo'
    torch.manual_seed(0)
    politica = mp.crear_politica()
    o_todo = {**o, 'mascara': np.ones_like(o['mascara'])}
    with torch.no_grad():
        logits, _v = politica(o_todo)
    i, j = pares[0]
    assert abs(float(logits[i + 1]) - float(logits[j + 1])) > 1e-6, 'la política no distingue la sección de la terna'


# ------------------------------------------------------------------ RF-105: las magnitudes, sin fuga del resultado
def test_114_rf105_las_magnitudes_de_cada_obra_normalizadas():
    """114:RF-105 — los Mvar del módulo de banco, la capacidad nueva de la sección y la terna, el largo, los tramos y el
    costo en módulos de banco, en escala logarítmica: una terna de 18 km vale 90 bancos y no puede llegar en miles."""
    magnitudes = _de(mp, 'MAGNITUDES_OBRA')
    plano = _plano()
    o = mp.observacion_grafo(plano)
    col = {k: n for n, k in enumerate(magnitudes)}
    assert {'costo', 'q_mvar', 'km', 'tramos', 'capacidad', 'modulos'} <= set(col)
    m = o['magnitudes']
    for k, a in enumerate(_acciones(plano)):
        assert m[k, col['costo']] == pytest.approx(math.log1p(a.costo / plano.e.escala), rel=1e-5)
        assert m[k, col['km']] == pytest.approx(math.log1p(a.km), rel=1e-5, abs=1e-6)
        if a.tipo == 'banco':
            assert m[k, col['q_mvar']] == pytest.approx(0.3) and m[k, col['capacidad']] == 0
        else:
            assert m[k, col['q_mvar']] == 0
        if a.tipo == 'terna':
            assert m[k, col['capacidad']] == pytest.approx(math.log(2.0), rel=1e-5), 'la terna duplica la capacidad'
        if a.tipo == 'seccion':
            # Del conductor de 0,2 kA al nuevo: el de 0,33 o el de 0,5 kA.
            assert m[k, col['capacidad']] == pytest.approx(math.log(a.conductor[3] / 0.2), rel=1e-5)
        if a.tipo in ('seccion', 'terna'):
            assert m[k, col['tramos']] == pytest.approx(math.log1p(len(a.ramas)), rel=1e-5) and a.km > 0


def test_114_rf105_las_magnitudes_no_dependen_del_estado_de_la_red_ni_del_resultado():
    """114:RF-105 — tras hacer una obra, la red cambia y las magnitudes de las obras no: son de la obra, no de lo que
    da el flujo después; solo cambian los módulos ya puestos en su barra. La observación no trae nada del resultado."""
    magnitudes = _de(mp, 'MAGNITUDES_OBRA')
    plano = _plano()
    antes = mp.observacion_grafo(plano)
    elegida = int(np.flatnonzero(antes['mascara'])[1])
    plano.paso(elegida)
    despues = mp.observacion_grafo(plano)
    assert not np.allclose(antes['x'][:, -1], despues['x'][:, -1]), 'la obra debía cambiar la tensión de la red'
    fijas = [n for n, k in enumerate(magnitudes) if k != 'modulos']
    assert np.array_equal(antes['magnitudes'][:, fijas], despues['magnitudes'][:, fijas])
    assert np.array_equal(antes['tipo'], despues['tipo'])
    prohibidas = {'en_norma', 'recompensa', 'costo_total', 'vm_min', 'violacion', 'resultado'}
    assert not prohibidas & set(despues), 'la observación no trae el resultado del episodio'


# ------------------------------------------------------------------ RF-106: la política con la nueva dimensión
def test_114_rf106_la_politica_acepta_la_nueva_dimension_y_aprende():
    """114:RF-106 — el actor recibe el one-hot, si ya se hizo, las magnitudes y los multiplicadores; respeta la máscara
    y el PPO y la imitación corren con la observación nueva."""
    tipos, magnitudes = _de(mp, 'TIPOS_OBRA'), _de(mp, 'MAGNITUDES_OBRA')
    assert mp.RASGOS_OBRA == len(tipos) + 1 + len(magnitudes) + len(mo.ORDEN_LAGRANGE)
    politica = mp.crear_politica()
    assert politica.actor[0].in_features == politica.g1.out_channels + mp.RASGOS_OBRA
    plano = _plano()
    o = mp.observacion_grafo(plano)
    with torch.no_grad():
        logits, valor = politica(o)
    assert logits.shape == (len(plano.todas) + 1,) and valor.shape == ()
    assert float(torch.softmax(logits, 0)[torch.as_tensor(~o['mascara'])].sum()) < 1e-6
    _p, curva = mp.entrenar_ppo(plano, mp.Entrenamiento(iteraciones=2, episodios_por_iteracion=2, epocas=1))
    assert len(curva) == 2
    banco = next(a.elemento for a in _acciones(plano) if a.tipo == 'banco')
    _p, info = mp.preentrenar_por_imitacion(plano, [[('banco', banco)]], epocas=2)
    assert info['pasos'] >= 1 and info['perdida_final'] is not None


# ------------------------------------------------------------------ RF-107: la versión de la observación
def test_114_rf107_una_politica_de_la_observacion_anterior_no_se_carga(tmp_path):
    """114:RF-107 — la observación nueva tiene otra versión; una política guardada con la anterior (``gatv2-lagrange-v2``,
    la del 0/1) se rechaza con un mensaje que pide reentrenarla, y su manifiesto se sigue leyendo."""
    assert mp.OBSERVACION != 'gatv2-lagrange-v2'
    plano = _plano()
    politica = mp.crear_politica()
    manifiesto = mp.guardar_mappo(tmp_path, politica, plano.e.p, [('red', plano.e.original)],
                                  acciones=mo.CONTRATO_ACCIONES)
    assert manifiesto['observacion'] == mp.OBSERVACION
    assert manifiesto.get('tipos_obra') == list(_de(mp, 'TIPOS_OBRA'))
    assert manifiesto.get('magnitudes_obra') == list(_de(mp, 'MAGNITUDES_OBRA'))
    assert mp.cargar_mappo(tmp_path).actor[0].in_features == politica.actor[0].in_features
    viejo = {k: v for k, v in manifiesto.items() if k not in ('tipos_obra', 'magnitudes_obra')}
    (tmp_path / mp.MANIFIESTO).write_text(json.dumps({**viejo, 'observacion': 'gatv2-lagrange-v2'}), encoding='utf-8')
    with pytest.raises(mp.PoliticaError, match='vuelva a entrenarla') as error:
        mp.cargar_mappo(tmp_path)
    assert 'gatv2-lagrange-v2' in str(error.value) and 'escalón' in str(error.value)
    assert json.loads((tmp_path / mp.MANIFIESTO).read_text(encoding='utf-8'))['observacion'] == 'gatv2-lagrange-v2'
    # La misma versión con otros tipos (una escalera con otro escalón): tampoco en silencio.
    (tmp_path / mp.MANIFIESTO).write_text(json.dumps({**manifiesto, 'tipos_obra': ['banco', 'terna']}),
                                          encoding='utf-8')
    with pytest.raises(mp.PoliticaError, match='vuelva a entrenarla'):
        mp.cargar_mappo(tmp_path)


# ------------------------------------------------------------------ la red real
RED_REAL = os.environ.get('CSG_RED_SISTEMA', '')


@pytest.mark.skipif(not RED_REAL, reason='sin CSG_RED_SISTEMA (la red real de un sistema, fuera de git)')
def test_114_rf104_rf106_la_observacion_de_la_red_real():
    """114:RF-104 a RF-106 — en la red real (Pisco) cada obra lleva su escalón y sus magnitudes acotadas, y la política
    puntúa todas sin salirse de la máscara."""
    from convertersmartgrid.adaptadores.masac_entorno import parametros_de

    carpeta = Path(RED_REAL)
    grafo = json.loads((carpeta / 'grafo.json').read_text(encoding='utf-8'))
    p = parametros_de(json.loads((carpeta / 'parametros.json').read_text(encoding='utf-8')))
    plano = mo.EntornoPlano(mo.EntornoObras(grafo, mo.zonas_por_alimentador(grafo), p.obras))
    plano.reiniciar()
    assert plano.todas, 'la red real debe tener obras que ofrecer'
    o = mp.observacion_grafo(plano)
    _comprobar_observacion(plano, o)
    with torch.no_grad():
        logits, _v = mp.crear_politica()(o)
    assert logits.shape == (len(plano.todas) + 1,)
    assert float(torch.softmax(logits, 0)[torch.as_tensor(~o['mascara'])].sum()) < 1e-6

"""Spec 002, RF-47: la preparación de la calibración, por alimentador en paralelo (T18).

Las fijas en el instante de la máxima, el reparto previsto y el sorteo de la 041 no usan DIgSILENT: se preparan por
alimentador en procesos aparte, con el mismo resultado byte a byte que en serie, y en el carril de la demanda mientras
otro trabajo tiene DIgSILENT. Los planes son sintéticos y sorteados (cuántos alimentadores, cuántas SED, sus kVA y sus
fijas): ningún tamaño fijo.
"""
from __future__ import annotations

import json
import random
import threading
import time
import zlib

import pytest

from convertersmartgrid.dominio.ajuste_cabecera import (MINIMO_PARALELO, PROCESOS_MAX, preparar_alimentador,
                                                        preparar_calibracion, procesos_de_la_preparacion)
from convertersmartgrid.presentacion.web import jobs as J
from test_ajuste_cabecera_web import _maxima, _plan, client  # noqa: F401  (el entorno de la web con el guion falso)

KVA = (5.0, 10.0, 15.0, 25.0, 37.5, 50.0, 75.0, 100.0, 160.0, 250.0, 400.0, 630.0)


def _planes(semilla: int, alimentadores: int | None = None) -> list[dict]:
    """Planes del ajuste sorteados, con lo que la web escribe para la preparación (``services.ajuste_plan``)."""
    azar = random.Random(semilla)
    n = alimentadores or azar.randint(MINIMO_PARALELO + 2, 3 * MINIMO_PARALELO)
    planes = []
    for i in range(n):
        feeder = f'AL{semilla % 97:02d}{i:03d}'
        seds = [f'E{i:03d}{j:04d}' for j in range(azar.randint(3, 260))]
        kva = {s: (azar.choice(KVA) if azar.random() > 0.03 else None) for s in seds}
        fijas = azar.sample(seds, k=min(len(seds), azar.choice((0, 2, 6, 12))))
        evidencia = [{'sed': s, 'p_kw': round(azar.uniform(5.0, 300.0), 3), 'q_kvar': round(azar.uniform(0.0, 90.0), 3),
                      'clientes': [f'C{i}{s}']} for s in fijas]
        total_kva = sum(v for v in kva.values() if v)
        kw = round(azar.uniform(0.15, 0.7) * total_kva + sum(f['p_kw'] for f in evidencia), 3)
        fecha = f'2026-0{azar.randint(1, 9)}-1{azar.randint(0, 9)} 1{azar.randint(0, 9)}:00'
        planes.append({
            'feeder': feeder,
            'objetivo': {'kw': kw, 'kvar': round(kw * azar.uniform(0.1, 0.45), 3), 'medidor': f'M{feeder}',
                         'alimentador': feeder, 'fecha': fecha},
            'fixed_load_evidence': evidencia,
            'sed_medidas': ([{'sed': seds[-1], 'kw': 40.0, 'kvar': 8.0}] if azar.random() < 0.2 else []),
            'kva_entrada': kva,
            'factor_potencia_cargas': azar.choice((None, 0.98, 0.95)),
            'probabilistico': {'n': azar.choice((50, 120, 200)), 'semilla': zlib.crc32(f'P|{feeder}|{fecha}'.encode()),
                               'perfil': azar.choice((None, {'dispersion': 0.35, 'pendiente': 0.0}))},
            # Lo que la preparación no lee y no debe viajar a los procesos.
            'clientes': [{'codigo': f'C{k}', 'registros': list(range(50))} for k in range(azar.randint(0, 30))],
        })
    return planes


def _bytes(preparados: list[dict]) -> bytes:
    return json.dumps(preparados, ensure_ascii=False, indent=2).encode('utf-8')


@pytest.mark.parametrize('semilla', [20261205, 7])
def test_002_rf47_el_mismo_plan_byte_a_byte_con_uno_y_con_varios_procesos(semilla, record_property, capsys):
    """002:RF-47 — por alimentador en paralelo, el mismo plan del ajuste byte a byte que en serie; se miden los dos."""
    planes = _planes(semilla)
    t0 = time.perf_counter()
    serie = preparar_calibracion(planes, procesos=1)
    t_serie = time.perf_counter() - t0
    t0 = time.perf_counter()
    paralelo = preparar_calibracion(planes, procesos=3)
    t_paralelo = time.perf_counter() - t0
    record_property('alimentadores', len(planes))
    record_property('serie_s', round(t_serie, 3))
    record_property('paralelo_3_s', round(t_paralelo, 3))
    with capsys.disabled():
        print(f'\n002:RF-47 {len(planes)} alimentadores: serie {t_serie:.2f} s, 3 procesos {t_paralelo:.2f} s')
    assert _bytes(serie) == _bytes(paralelo)
    assert [p['feeder'] for p in paralelo] == [p['feeder'] for p in planes]
    # No es un plan vacío: hay repartos con factor, sorteos con sus percentiles en orden y alguno de las fijas.
    con_sorteo = [p for p in serie if p.get('sorteo')]
    assert con_sorteo and any(p['factor'] > 0 for p in serie)
    assert any(p['sorteo']['fuente'].startswith('fijas') for p in con_sorteo)
    for p in con_sorteo:
        for p05, p50, p95, prob in p['sorteo']['sed'].values():
            assert p05 <= p50 <= p95 and 0.0 <= prob <= 1.0


def test_002_rf47_cada_alimentador_solo_con_su_plan():
    """002:RF-47 — un alimentador se prepara igual solo que entre otros, y sin los clientes de su plan."""
    planes = _planes(11, alimentadores=MINIMO_PARALELO + 1)
    juntos = preparar_calibracion(planes, procesos=2)
    sin_clientes = [{k: v for k, v in p.items() if k != 'clientes'} for p in planes]
    assert juntos == [preparar_alimentador(p) for p in sin_clientes]
    assert preparar_calibracion(planes[3:4], procesos=2) == [juntos[3]]


def test_002_rf47_en_automatico_en_serie_con_pocos_y_con_tope():
    """002:RF-47 — en automático, en serie por debajo del mínimo y con tope de procesos; uno fijado se respeta."""
    assert procesos_de_la_preparacion(0, MINIMO_PARALELO - 1) == 1
    assert 1 <= procesos_de_la_preparacion(0, 200) <= PROCESOS_MAX
    assert procesos_de_la_preparacion(3, 2) == 2
    assert procesos_de_la_preparacion(1, 200) == 1
    assert preparar_calibracion([]) == []


def test_002_rf47_un_plan_sin_reparto_dice_por_que_sin_parar_a_los_demas():
    """002:RF-47 — el alimentador que no se puede repartir lleva su error; los demás se preparan."""
    planes = _planes(5, alimentadores=MINIMO_PARALELO)
    planes[2] = {**planes[2], 'kva_entrada': {}, 'fixed_load_evidence': [], 'sed_medidas': []}
    preparados = preparar_calibracion(planes, procesos=2)
    assert 'error' in preparados[2] and preparados[2]['feeder'] == planes[2]['feeder']
    assert all('error' not in p for i, p in enumerate(preparados) if i != 2)


def test_002_rf47_la_preparacion_corre_en_el_carril_demanda_mientras_otro_tiene_digsilent():
    """002:RF-47 — la máxima y el plan de un sistema se preparan en el carril de la demanda, sin esperar a DIgSILENT."""
    eventos: list = []
    trabajos = J.JobManager(lambda w, k, d: eventos.append((w, k, dict(d))))
    soltar, en_pf = threading.Event(), threading.Event()

    def con_digsilent(_ctx):
        en_pf.set()
        soltar.wait(60)
        return {'ok': True}

    planes = _planes(3, alimentadores=MINIMO_PARALELO + 2)
    try:
        pf = trabajos.submit('W1', 'obras_con_proyecto', 'Con proyecto de un sistema', con_digsilent)
        assert en_pf.wait(10)
        prep = trabajos.submit('W2', 'demanda_cabecera', 'Máxima y preparación de otro sistema',
                               lambda _ctx: {'preparados': preparar_calibracion(planes, procesos=2)})
        assert prep.public().get('usa_digsilent') is False
        fin = time.monotonic() + 120
        while prep.status not in ('done', 'failed') and time.monotonic() < fin:
            time.sleep(0.05)
        assert prep.status == 'done', prep.error
        assert pf.status == 'running', 'la preparación esperó a que DIgSILENT quedara libre'
        assert _bytes(prep.result['preparados']) == _bytes(preparar_calibracion(planes, procesos=1))
    finally:
        soltar.set()
        trabajos.shutdown(timeout_s=10)


def test_002_rf47_el_plan_del_ajuste_lleva_su_preparacion(client):
    """002:RF-47 — la web escribe cada plan del ajuste con su preparación, la misma que da el dominio con ese plan."""
    pytest.importorskip('fastapi')
    from apoyo import esperar_trabajo

    wid, job = _maxima(client, (('A1', 'M1'), ('A2', 'M2')))
    token = _plan(client, wid, job).json()['token']
    estado = esperar_trabajo(client, client.post(f'/api/workspaces/{wid}/demanda/ajuste/{token}/simular').json())
    assert estado['status'] == 'done', estado
    informes = estado['result'].get('informes') or [estado['result']['informe']]
    recibidos = [i['recibido'] for i in informes]
    assert [r['preparacion']['feeder'] for r in recibidos] == [r['feeder'] for r in recibidos]
    for r in recibidos:
        assert r['preparacion'] == json.loads(json.dumps(preparar_alimentador(r), ensure_ascii=False))

"""042:RF-167 — los tipos de la biblioteca se leen una vez por trabajo y lo que falta se crea una vez por tensión.

Pisco (2026-12-12): la escalera pedía la biblioteca alimentador por alimentador, 6 veces de unos 44 s, y siempre daba
«0 creados, 7 ya estaban».
"""
from __future__ import annotations

import random
from pathlib import Path
from types import SimpleNamespace

from convertersmartgrid.presentacion.web import services

SEMILLA = 167


def _servicio_falso(monkeypatch, kv_por_alimentador: dict[str, float]):
    planes: list[dict] = []

    def guion(_ws, _ctx, _nombre, plan, **_kw):
        planes.append(dict(plan))
        kv = [kv_por_alimentador[f] for f in plan['feeders']]
        hechas = set(plan.get('tensiones_ya_preparadas') or ())
        informe = {'tensiones_kv': kv}
        if plan.get('sin_tipos') and set(kv) <= hechas:
            informe['tipos_omitidos'] = True
        else:
            informe['tipos'] = [{'nombre': 'AAAC_70'}]
        return 0, informe, Path('informe.json')

    monkeypatch.setattr(services, '_guion_pf', guion)
    monkeypatch.setattr(services, 'carpeta_de', lambda _ws, _p: 'carpeta')
    monkeypatch.setattr(services, 'native_action_context',
                        lambda _ws, _p, feeders, _a: {'feeders': list(feeders)})
    return planes


def _ws():
    import threading
    return SimpleNamespace(lock=threading.Lock(), pf_bibliotecas=None)


def test_042_rf167_los_tipos_se_leen_una_vez_por_trabajo(monkeypatch):
    rng = random.Random(SEMILLA)
    alims = [f'A{i}' for i in range(rng.randint(3, 8))]
    planes = _servicio_falso(monkeypatch, {f: 22.9 for f in alims})
    ctx = SimpleNamespace(log=lambda *_a, **_k: None)
    ws, memo = _ws(), {}
    leidos = [services.obras_bibliotecas(ws, ctx, 'P', [f], otro_proyecto='Bib', crear_reguladores=True,
                                         memo=memo)['informe'] for f in alims]
    assert not planes[0].get('sin_tipos')
    assert all(p.get('sin_tipos') and p['tensiones_ya_preparadas'] == [22.9] for p in planes[1:])
    # Cada alimentador recibe los tipos, aunque solo el primero los leyó.
    assert all(i['tipos'] == [{'nombre': 'AAAC_70'}] for i in leidos)


def test_042_rf167_otra_tension_se_prepara_y_sin_memoria_se_lee_siempre(monkeypatch):
    planes = _servicio_falso(monkeypatch, {'A': 22.9, 'B': 10.0})
    ctx = SimpleNamespace(log=lambda *_a, **_k: None)
    ws, memo = _ws(), {}
    services.obras_bibliotecas(ws, ctx, 'P', ['A'], crear_reguladores=True, memo=memo)
    informe = services.obras_bibliotecas(ws, ctx, 'P', ['B'], crear_reguladores=True, memo=memo)['informe']
    # La de 10 kV no estaba preparada: el guion la prepara y lee los tipos, que pueden haber cambiado.
    assert informe['tipos'] == [{'nombre': 'AAAC_70'}] and not informe.get('tipos_omitidos')
    services.obras_bibliotecas(ws, ctx, 'P', ['A'], crear_reguladores=True)
    assert not planes[-1].get('sin_tipos')

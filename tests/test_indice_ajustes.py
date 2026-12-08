"""091:RF-45: el último ajuste y la última calibración de cada alimentador se eligen con un índice del espacio.

Nasca (2026-12-08): leer los 467 informes del espacio en cada consulta tumbó la web con MemoryError.
"""
from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from types import SimpleNamespace

from convertersmartgrid.presentacion.web import services


def _espacio(tmp_path: Path):
    raiz = tmp_path / 'w'
    out = raiz / 'runs' / 'r2' / 'salida'
    out.mkdir(parents=True)
    return SimpleNamespace(root=raiz, out_dir=out, lock=threading.RLock())


def _informe(ws, run: str, token: str, n: int, feeder: str, mtime: float, **extra):
    carpeta = Path(ws.root) / 'runs' / run / 'salida'
    carpeta.mkdir(parents=True, exist_ok=True)
    ruta = carpeta / f'ajuste_cabecera_aplicacion_{token}_{n}.json'
    ruta.write_text(json.dumps({'project': 'P', 'feeder': feeder, 'objetivo': {'kw': n}, **extra}), encoding='utf-8')
    os.utime(ruta, (mtime, mtime))
    return ruta


def test_091_rf45_solo_se_leen_enteros_los_informes_elegidos(tmp_path, monkeypatch):
    ws = _espacio(tmp_path)
    for k in range(20):
        _informe(ws, 'r1', f'viejo{k}', 1, 'A', 1_000 + k)
    _informe(ws, 'r2', 'nuevo', 1, 'A', 5_000)
    _informe(ws, 'r2', 'nuevo', 2, 'B', 5_000)
    services._indice_de_ajustes(ws)                                     # el índice se arma una vez
    leidos = []
    original = services._cargar_entradas

    def contar(entradas):
        entradas = list(entradas)
        leidos.extend(e['token'] for e in entradas)
        return original(entradas)
    monkeypatch.setattr(services, '_cargar_entradas', contar)
    ajuste = services.ajuste_aplicado_en_disco(ws, 'P')
    assert ajuste['id'] == 'disco:nuevo' and ajuste['feeders'] == ['A', 'B']
    assert leidos == ['nuevo', 'nuevo'], 'solo el grupo elegido se lee entero'


def test_091_rf45_el_indice_solo_relee_lo_nuevo_o_cambiado(tmp_path, monkeypatch):
    ws = _espacio(tmp_path)
    _informe(ws, 'r1', 't1', 1, 'A', 1_000)
    services._indice_de_ajustes(ws)
    resumidos = []
    original = services._resumen_de_informe
    monkeypatch.setattr(services, '_resumen_de_informe', lambda p: resumidos.append(p.name) or original(p))
    services._indice_de_ajustes(ws)
    assert resumidos == [], 'lo ya indexado no se vuelve a leer'
    _informe(ws, 'r2', 't2', 1, 'B', 2_000)
    services._indice_de_ajustes(ws)
    assert resumidos == ['ajuste_cabecera_aplicacion_t2_1.json']
    assert (Path(ws.root) / 'indices' / 'ajustes_cabecera.json').is_file()


def test_091_rf45_la_ultima_aplicada_de_cada_alimentador_salta_los_fallidos(tmp_path):
    ws = _espacio(tmp_path)
    _informe(ws, 'r1', 'bueno', 1, 'A', 1_000)
    _informe(ws, 'r2', 'fallo', 1, 'A', 2_000, error='no existe el proyecto')
    ultimos = services.ultimo_informe_por_alimentador(ws, 'P')
    assert ultimos['A']['objetivo'] == {'kw': 1}

"""Compara los dos motores del flujo por fases del gemelo sobre la misma red y la misma demanda (spec 082, RF-104).

Por qué. El 2026-12-06 el usuario preguntó por qué OpenDSS no estaba operativo: estaba instalado y solo resolvía la red
equilibrada. Desde la 082:RF-99 resuelve también por fases (``flujo_fases.dss_fases``), con las ramas de una y dos fases
que trae el grafo; power-grid-model, el motor del oráculo de obras, las modela trifásicas con su secuencia cero (issue
1691). Esta herramienta mide los dos sobre la misma red antes de cambiar el de por defecto (082:RF-101): tiempo por flujo
y por lote, la diferencia de la tensión de cada fase en las barras de media y las ramas que cada uno da por encima del
100 %. Si la lectura trae la tensión de cada fase que dio DIgSILENT (``flujo.tensiones.fases`` de una lectura del
gemelo), mide además cada motor contra ella: un motor abierto no valida su propio cálculo.

Compara dos motores sobre una misma red, nunca una fuente de datos con otra.

Uso:
    python tools/comparar_motores_fases.py <grafo.json | gemelo_lectura_*.json> [--lote 8] [--repeticiones 3]
                                           [--salida informe.json]
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

RAIZ = Path(__file__).resolve().parents[1]
if str(RAIZ / 'src') not in sys.path:
    sys.path.insert(0, str(RAIZ / 'src'))

import numpy as np  # noqa: E402

from convertersmartgrid.adaptadores import optimizacion_oraculo as oo  # noqa: E402
from convertersmartgrid.adaptadores.digital_twin import flujo_fases as ff  # noqa: E402
from convertersmartgrid.adaptadores.digital_twin.evolutivo import nombre_corto  # noqa: E402
from convertersmartgrid.adaptadores.digital_twin.oraculo import S_BASE, muestra, sistema_de  # noqa: E402

MOTORES = ('pgm', 'dss')
#: Los factores de la demanda del lote: de la mitad del valle a la máxima con su margen, como los sorteos del oráculo.
FACTOR_MIN, FACTOR_MAX = 0.6, 1.2


def _demanda(grafo: Mapping[str, Any], ids: Sequence[str]) -> np.ndarray:
    """La demanda existente del oráculo de obras (``Oraculo._pedido``, 087:RF-66): la carga bruta, con los bancos aparte
    como admitancia; es la que DIgSILENT resolvió al leer el grafo."""
    nodos = grafo.get('nodos') or {}
    return np.array([complex(float(nodos[n].get('p_mw') or 0.0),
                             float(nodos[n].get('q_mvar') or 0.0) + float(nodos[n].get('banco_q_mvar') or 0.0))
                     for n in ids]) / S_BASE


def _tiempo(funcion, repeticiones: int) -> tuple[float, Any]:
    tiempos, salida = [], None
    for _ in range(max(int(repeticiones), 1)):
        t0 = time.perf_counter()
        salida = funcion()
        tiempos.append(time.perf_counter() - t0)
    return min(tiempos), salida


def _desviacion(a: np.ndarray, b: np.ndarray, mascara: np.ndarray, ids: Sequence[str]) -> dict[str, Any]:
    dif = np.abs(a - b)
    validas = mascara & np.isfinite(dif)
    if not validas.any():
        return {'fases_comparadas': 0, 'max_pu': None, 'media_pu': None, 'sesgo_pu': None, 'peor': None}
    i, f = np.unravel_index(int(np.argmax(np.where(validas, dif, -1.0))), dif.shape)
    return {'fases_comparadas': int(validas.sum()), 'max_pu': float(dif[validas].max()),
            'media_pu': float(dif[validas].mean()), 'sesgo_pu': float((a - b)[validas].mean()),
            'peor': {'barra': nombre_corto(str(ids[i])), 'fase': 'ABC'[f]}}


def comparar(grafo: Mapping[str, Any], *, lote: int = 8, repeticiones: int = 3,
             tensiones_fases: Mapping[str, Sequence[float]] | None = None) -> dict[str, Any]:
    """Los dos motores por fases sobre ``grafo`` (082:RF-104).

    ``tensiones_fases``: barra → la tensión de DIgSILENT de cada fase (p.u.), si la lectura la trae. Devuelve, por motor,
    si converge, los segundos de un flujo y de un lote de ``lote`` demandas, y las ramas por encima del 100 % que juzga la
    escalera; la diferencia entre los dos en las fases de las barras de media; y, con ``tensiones_fases``, la de cada uno
    con DIgSILENT.
    """
    m = muestra(grafo)
    if m.fases is None:
        return {'sin_fases': ff.aviso_sin_letras(grafo) or 'el grafo no trae las letras de fase de sus barras (082:RF-19): '
                'no hay flujo por fases que comparar'}
    sis = sistema_de(m)
    datos = m.fases
    s = _demanda(grafo, m.ids)
    s3 = datos.por_fase(s, s)
    factores = np.linspace(FACTOR_MIN, FACTOR_MAX, max(int(lote), 1))
    escenarios = [datos.por_fase(s * f, s * f) for f in factores]
    nodos = grafo.get('nodos') or {}
    media = np.array([float(nodos[n].get('kv') or 0.0) >= oo.KV_MEDIA_MIN and not nodos[n].get('fuente')
                      for n in m.ids])
    mascara = datos.presentes & (media & m.alimentado)[:, None]
    # La carga de las ramas como la juzga la escalera (``Oraculo.medir``), sin la corrección con lo medido (098:RF-30):
    # esa se calcula con el propio motor y borraría la diferencia que se quiere ver.
    sin_medida = {'nodos': {n: {k: v for k, v in d.items() if k != 'u_medida'} for n, d in nodos.items()},
                  'ramas': grafo.get('ramas') or []}
    motores: dict[str, Any] = {}
    soluciones: dict[str, Any] = {}
    for motor in MOTORES:
        funcion = ff.pgm_fases if motor == 'pgm' else ff.dss_fases
        en_lote = ff.pgm_fases_lote if motor == 'pgm' else ff.dss_fases_lote
        segundos, sol = _tiempo(lambda f=funcion: f(sis, s3, datos), repeticiones)
        segundos_lote, sols = _tiempo(lambda f=en_lote: f(sis, escenarios, datos), repeticiones)
        medida = oo.Oraculo(sin_medida, [], motor_fases=motor).medir([], 0)
        sobre = sorted(r for r, c in medida.carga.items() if c is not None and c > 100.0)
        soluciones[motor] = sol
        motores[motor] = {
            'converge': bool(sol.convergio), 'iteraciones': int(sol.iteraciones),
            'segundos_flujo': segundos, 'segundos_lote': segundos_lote, 'escenarios_lote': len(escenarios),
            'segundos_por_escenario': segundos_lote / len(escenarios),
            'convergen_lote': int(sum(x.convergio for x in sols)),
            'v_min_media_pu': float(np.min(np.where(mascara, sol.v_fases, np.inf))) if sol.convergio else None,
            'perdidas_kw': float(sol.perdidas_pu * S_BASE * 1000.0) if sol.convergio else None,
            'ramas_sobre_100': sobre, 'avisos': list(sol.avisos)}
    a, b = soluciones['pgm'], soluciones['dss']
    diferencia = (_desviacion(b.v_fases, a.v_fases, mascara, m.ids) if a.convergio and b.convergio
                  else {'fases_comparadas': 0, 'max_pu': None, 'media_pu': None, 'sesgo_pu': None, 'peor': None})
    diferencia['ramas_solo_pgm'] = sorted(set(motores['pgm']['ramas_sobre_100']) - set(motores['dss']['ramas_sobre_100']))
    diferencia['ramas_solo_dss'] = sorted(set(motores['dss']['ramas_sobre_100']) - set(motores['pgm']['ramas_sobre_100']))
    referencia = None
    if tensiones_fases:
        ref = np.full((len(m.ids), 3), np.nan)
        for i, n in enumerate(m.ids):
            fila = tensiones_fases.get(n)
            if fila is not None and len(fila) == 3:
                ref[i] = [np.nan if x is None else float(x) for x in fila]
        con_ref = mascara & np.isfinite(ref) & (ref > 0)
        referencia = {'fases_comparadas': int(con_ref.sum())}
        for motor, sol in soluciones.items():
            referencia[motor] = (_desviacion(sol.v_fases, ref, con_ref, m.ids) if sol.convergio
                                 else {'fases_comparadas': 0, 'max_pu': None, 'media_pu': None})
    ramas = grafo.get('ramas') or []
    red = {'barras': len(m.ids), 'barras_media': int(media.sum()), 'ramas': len(ramas),
           'ramas_de_una_fase': sum(1 for r in ramas if len(str(r.get('letras') or 'ABC')) == 1),
           'ramas_de_dos_fases': sum(1 for r in ramas if len(str(r.get('letras') or 'ABC')) == 2)}
    return {'red': red, 'motores': motores, 'diferencia': diferencia, 'referencia': referencia}


def leer(ruta: Path) -> tuple[dict[str, Any], dict[str, Any] | None, dict[str, Any]]:
    """El grafo, la tensión de DIgSILENT de cada fase (si la trae) y lo que identifica la lectura, de un ``grafo.json``
    o de una lectura del gemelo (``topologia.grafo`` y ``flujo.tensiones.fases``)."""
    datos = json.loads(Path(ruta).read_text(encoding='utf-8'))
    if 'topologia' in datos:
        fases = ((datos.get('flujo') or {}).get('tensiones') or {}).get('fases')
        origen = {'proyecto': datos.get('project'), 'alimentadores': len(datos.get('feeders') or []),
                  'caso': (datos.get('caso_nativo') or {}).get('nombre'), 'contexto': datos.get('contexto')}
        return datos['topologia']['grafo'], fases, origen
    return datos.get('grafo', datos), None, {}


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description='Compara power-grid-model y OpenDSS por fases sobre la misma red (082:RF-104).')
    ap.add_argument('grafo', type=Path, help='grafo.json del gemelo o una lectura gemelo_lectura_*.json')
    ap.add_argument('--lote', type=int, default=8, help='demandas del lote (de 0,6 a 1,2 veces la leída)')
    ap.add_argument('--repeticiones', type=int, default=3, help='veces que se mide cada tiempo; se da el menor')
    ap.add_argument('--salida', type=Path, help='donde dejar el informe JSON')
    args = ap.parse_args(argv)
    grafo, fases, origen = leer(args.grafo)
    informe = {'fichero': args.grafo.name, 'origen': origen,
               **comparar(grafo, lote=args.lote, repeticiones=args.repeticiones, tensiones_fases=fases)}
    texto = json.dumps(informe, ensure_ascii=False, indent=2)
    if args.salida:
        args.salida.parent.mkdir(parents=True, exist_ok=True)
        args.salida.write_text(texto, encoding='utf-8')
    if informe.get('sin_fases'):
        print(f"Sin flujo por fases: {informe['sin_fases']}")
        return 0
    for motor, d in informe['motores'].items():
        print(f"{motor}: converge {d['converge']}, {d['segundos_flujo']:.3f} s por flujo, {d['segundos_lote']:.3f} s el "
              f"lote de {d['escenarios_lote']}, {len(d['ramas_sobre_100'])} ramas sobre el 100 %")
    dif = informe['diferencia']
    if dif['max_pu'] is not None:
        print(f"OpenDSS − power-grid-model en {dif['fases_comparadas']} fases de media: máxima {dif['max_pu']:.5f} p.u., "
              f"media {dif['media_pu']:.5f} p.u.")
    ref = informe.get('referencia')
    if ref:
        for motor in MOTORES:
            r = ref[motor]
            if r.get('max_pu') is not None:
                print(f"{motor} − DIgSILENT en {r['fases_comparadas']} fases: máxima {r['max_pu']:.5f} p.u., media "
                      f"{r['media_pu']:.5f} p.u., sesgo {r['sesgo_pu']:+.5f} p.u.")
    return 0


if __name__ == '__main__':
    sys.exit(main())

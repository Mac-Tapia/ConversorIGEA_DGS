"""Lo ya medido en DIgSILENT, juzgado otra vez con el oráculo vigente, sin volver a medir (spec 082, RF-147).

Usuario (2026-12-29): «las obras que han sido aprobadas, esas se deben hacer en las pruebas de 200». Lo que midió DIgSILENT
no cambia cuando se corrige el oráculo; lo que cambia es el veredicto del oráculo. Cada orden de medida deja en el espacio
su plan (las variantes con sus obras, los sorteos y la huella de la red), lo medido y, si la leyó el oráculo, la red con esa
huella: con eso se repite el juicio en minutos, en vez de horas de DIgSILENT.

Los dos lados se juzgan con la regla de hoy. Lo que no se puede comparar con ella se cuenta aparte por su motivo, sin mirar
si el oráculo acierta (:func:`motivo_de_exclusion`).
"""
from __future__ import annotations

import hashlib
import json
import os
import re
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

from ..dominio.medicion_obras import MIDE_REGULADORES

#: Procesos del rejuicio: cada uno carga una red de unos 10 MB y su factorización.
PROCESOS = 4
_HUELLA = re.compile(rb'"huella_red":\s*"([0-9a-f]+)"')


def _leer(ruta: Path | str) -> dict[str, Any]:
    return json.loads(Path(ruta).read_text(encoding='utf-8'))


def _huella_de(ruta: Path) -> str | None:
    hallada = _HUELLA.search(ruta.read_bytes())
    return hallada.group(1).decode('ascii') if hallada else None


def ordenes_medidas(raiz: Path | str) -> list[dict[str, str]]:
    """Las órdenes de medida de todos los espacios de ``raiz`` que conservan su plan y la red con su misma huella."""
    raiz, redes = Path(raiz), {}
    for f in sorted(raiz.glob('*/runs/*/salida/oraculo_datos_*.json'), key=lambda x: x.stat().st_mtime):
        if (h := _huella_de(f)) is not None:
            redes[h] = str(f)
    out = []
    for f in sorted(raiz.glob('*/runs/*/salida/escalera_evaluar_*.json')):
        plan = f.parents[3] / 'planes' / f.name
        if plan.is_file() and (h := _huella_de(plan)) in redes:
            out.append({'medida': str(f), 'plan': str(plan), 'red': redes[h], 'huella': h})
    return out


def tipos_de_linea(raiz: Path | str) -> dict[str, dict[str, Any]]:
    """Por proyecto, los datos de cada tipo que leyeron sus bibliotecas: sin ellos una sección no se puede aplicar."""
    out: dict[str, dict[str, Any]] = {}
    for f in sorted(Path(raiz).glob('*/runs/*/salida/obras_bibliotecas_*.json')):
        d = _leer(f)
        out.setdefault(str(d.get('project')), {}).update(
            {str(t['nombre']): t['datos'] for t in d.get('tipos') or [] if t.get('datos')})
    return out


def motivo_de_exclusion(obras: Sequence[Mapping[str, Any]], medida: Mapping[str, Any], barras: Sequence[str],
                        mide_reguladores: bool) -> str | None:
    """Por qué una medida no se compara con la regla de hoy, o ``None``. Solo mira lo que se midió, nunca el veredicto."""
    if medida.get('no_aplicada') or medida.get('error'):
        return 'DIgSILENT no llegó a juzgar la obra'
    if any(o.get('clase') == 'regulador' for o in obras) and not mide_reguladores:
        return 'medida sin la carga del regulador'
    if medida.get('maxima'):
        if set(barras) - {b for b, u in (medida.get('u_cargas') or {}).items() if u is not None}:
            return 'medida sin todas las barras que hoy se juzgan'
        if medida.get('fraccion') is None:
            return 'cumplió con la máxima y no se sorteó'
    return None


def cumple_en_digsilent(obras: Sequence[Mapping[str, Any]], medida: Mapping[str, Any], cumplimiento: float) -> bool:
    """El veredicto de lo medido con la regla de hoy: la máxima, los sorteos y, solo con bancos, el valle (RF-138)."""
    con_bancos = any(o.get('clase') == 'condensador' for o in obras)
    return (bool(medida.get('maxima')) and float(medida.get('fraccion') or 0.0) >= cumplimiento
            and not (con_bancos and medida.get('valle') is False))


def rejuzgar_orden(orden: Mapping[str, str], tipos: Mapping[str, Any]) -> dict[str, Any]:
    """Las filas de una orden (la forma de 087:RF-17) y cuántas quedan fuera por cada motivo."""
    from . import optimizacion_oraculo as oo
    from ..aplicacion import escalera_optima as eo
    from ..dominio import modelo_obras as mo

    plan, informe, red = _leer(orden['plan']), _leer(orden['medida']), _leer(orden['red'])
    medidas = {str(x.get('nombre')): x for x in informe.get('variantes') or []}
    fuera: Counter[str] = Counter()
    filas: list[dict[str, Any]] = []
    if not medidas or plan.get('version_oraculo') == oo.VERSION_ORACULO:
        return {'filas': filas, 'fuera': fuera}                     # vacía, o ya contada al medirla (087:RF-17)
    # Los límites con los que midió DIgSILENT, no los del perfil de hoy: los dos lados, con los mismos.
    p = eo.parametros(dict(plan.get('parametros') or {}), plan.get('tipo_cambio'))
    alims, alimentador = red.get('alimentadores') or {}, str((plan.get('feeders') or [''])[0])
    nuevas = []
    for n in red.get('nuevas') or []:
        media = (alims.get(n.get('alimentador')) or {}).get('media') or {}
        nuevas.append({**n, 'barra': media.get(str(n.get('barra')), str(n.get('barra')))})
    mapa = {str(f): list(b) for f, b in (red.get('barras_media_sistema') or {}).items() if b}
    mapa.update({str(f): list(d['barras_media']) for f, d in alims.items() if (d or {}).get('barras_media')})
    entero = oo.Oraculo(red['grafo'], nuevas, tipos=dict(tipos), barras_alimentador=mapa)
    ora, k = oo.oraculo_de_alimentador(entero, alimentador), len(nuevas)
    barras = [b for b in entero.barras_de(k, alimentador) if b in entero.nodo_de]
    factores = [x['factores'] for x in plan.get('sorteos') or [] if x.get('factores')]
    for v in plan.get('variantes') or []:
        medida, obras = medidas.get(str(v.get('nombre'))), v.get('obras') or []
        if medida is None or not obras:
            continue
        motivo = motivo_de_exclusion(obras, medida, barras, bool(informe.get(MIDE_REGULADORES)))
        if motivo is not None:
            fuera[motivo] += 1
            continue
        e = ora.evaluar(obras, k, p, factores, alimentador, plan.get('valle'),
                        absoluto=bool(plan.get('objetivo_absoluto')), bayesiana=bool(plan.get('parada_bayesiana')))
        e['cumple'] = oo.cumple_en(e, p)
        cumple = cumple_en_digsilent(obras, medida, p.cumplimiento)
        fila = mo.fila_medida(str(plan.get('project')), f"{plan.get('project')}/{alimentador}", mo.rasgos_de(v, e), cumple,
                              motivo_oraculo=e.get('motivos') or (), motivo_digsilent=medida.get('motivos') or (),
                              medido=mo.medido_en_digsilent({**medida, MIDE_REGULADORES: informe.get(MIDE_REGULADORES)}),
                              version_oraculo=oo.VERSION_ORACULO,
                              oraculo={'dudosa': e.get('dudosa'), 'carga_max_pct': e.get('carga_max')})
        # La misma obra en su alimentador, medida otro día con la red algo cambiada, no es un caso más.
        fila['obra'] = hashlib.sha256(json.dumps([plan.get('project'), alimentador, obras], sort_keys=True)
                                      .encode('utf-8')).hexdigest()[:16]
        fila['rejuzgada'] = True
        filas.append(fila)
    return {'filas': filas, 'fuera': fuera}


def _una(pedido: tuple) -> dict[str, Any]:
    try:
        return rejuzgar_orden(*pedido)
    except (OSError, ValueError, KeyError, TypeError) as exc:  # justificado: una orden ilegible no para a las demás; se dice
        return {'filas': [], 'fuera': Counter(), 'error': f'{Path(pedido[0]["medida"]).name}: {exc!r}'}


def rejuzgar(raiz: Path | str, *, log: Callable[[str], None] = lambda _m: None,
             procesos: int | None = None, parar: Callable[[], None] = lambda: None) -> dict[str, Any]:
    """Todo lo medido en los espacios de ``raiz``, de cualquier sistema, con el oráculo vigente y sin repetir obras."""
    ordenes, tipos = ordenes_medidas(raiz), tipos_de_linea(raiz)
    pedidos = [(o, tipos.get(str(_leer(o['plan']).get('project')), {})) for o in ordenes]
    n = max(1, min(int(procesos or PROCESOS), os.cpu_count() or 1, len(pedidos)))
    resultados: list[dict[str, Any]] = []
    if n == 1:
        for x in pedidos:
            parar()
            resultados.append(_una(x))
    else:
        with ProcessPoolExecutor(max_workers=n) as grupo:
            for r in grupo.map(_una, pedidos):
                parar()
                resultados.append(r)
    fuera: Counter[str] = Counter()
    unicas: dict[str, dict[str, Any]] = {}
    for r in resultados:
        fuera.update(r['fuera'])
        if r.get('error'):
            log(f"Rejuicio del oráculo: {r['error']}: no se cuenta.")
        for f in r['filas']:
            unicas.setdefault(f['obra'], f)
    filas = [unicas[x] for x in sorted(unicas)]
    log(f"Rejuicio del oráculo: {len(filas)} obras ya medidas en DIgSILENT, de {len({f['grupo'] for f in filas})} "
        f'alimentadores, en {len(ordenes)} órdenes; fuera: '
        + ('; '.join(f'{n} {m}' for m, n in sorted(fuera.items())) or 'ninguna') + '.')
    return {'filas': filas, 'fuera': dict(sorted(fuera.items())), 'ordenes': len(ordenes)}

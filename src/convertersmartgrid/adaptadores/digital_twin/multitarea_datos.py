"""Las tareas del modelo de varias tareas, desde lo que la web ya guarda de cada calibración (118:RF-93, RF-94, RF-102).

Cada corrida deja el informe de calibración de cada alimentador (``ajuste_cabecera_aplicacion_*.json``) y las lecturas del
gemelo (``gemelo_lectura_*.json``, la red y su flujo leídos de DIgSILENT). Una tarea es la pareja de los dos: el informe dice
qué SED son medidas y la lectura qué dio DIgSILENT. Solo se emparejan si la lectura lleva las cargas que dejó esa
calibración: la del caso «Cargas nuevas», con su porcentaje, no es lo medido.
"""
from __future__ import annotations

import json
import re
from collections import Counter
from collections.abc import Callable, Iterable, Mapping
from pathlib import Path
from typing import Any

import numpy as np

from .muestra_radial import S_BASE
from .multitarea import Tarea, por_que_no_es_tarea, tarea_de
from .subred import muestras_por_alimentador

#: Parte de las SED que debe llevar en la lectura los kW que dejó la calibración, y con qué margen.
COINCIDENTES, MARGEN_KW, MARGEN = 0.95, 1.0, 0.01
LECTURA_MINIMA = 50_000      # bytes: por debajo, la lectura es un aviso sin red


def energia_de_txt(ruta: Path | str) -> dict[str, tuple[float, float]]:
    """SED → (kWh del mes, clientes) de la tabla de cargas de los TXT. Es un dato de entrada más: la calibración no lo usa."""
    from ..dataset import leer_tablas

    out: dict[str, tuple[float, float]] = {}
    for f in leer_tablas(ruta).get('CUSTOMER LOADS', []):
        sed = str(f.get('DeviceNumber') or '').rsplit('_', 1)[-1].upper()
        kwh, n = out.get(sed, (0.0, 0.0))
        out[sed] = (kwh + float(f.get('KWH') or 0.0), n + float(f.get('NumberOfCustomer') or 0.0))
    return out


def _json(ruta: Path) -> dict[str, Any]:
    try:
        d = json.loads(ruta.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    return d if isinstance(d, dict) else {}


def sistemas(alimentadores: Iterable[tuple[str, str]]) -> dict[str, str]:
    """El sistema eléctrico de cada proyecto, de sus pares (proyecto, alimentador): los que comparten alguno son el mismo.

    Por el nombre no basta: las copias de prueba de dos sistemas se llamaban de otro modo y el examen de «un sistema
    apartado» habría entrenado con su copia (2026-12-18). La clave es su primer alimentador, que no cambia al sumar
    proyectos con los mismos.
    """
    grupos: list[tuple[set[str], set[str]]] = []
    for proyecto, alimentador in alimentadores:
        tocan = [g for g in grupos if proyecto in g[0] or alimentador in g[1]]
        nuevo = ({proyecto}.union(*(g[0] for g in tocan)), {alimentador}.union(*(g[1] for g in tocan)))
        grupos = [g for g in grupos if g not in tocan] + [nuevo]
    return {p: min(alims) for proyectos, alims in grupos for p in proyectos}


def codigo_de(identidad: str) -> str:
    """El código del alimentador en la identidad de su interruptor de cabecera (``…\\CAB_F1.ElmCoup`` → ``F1``)."""
    return re.split(r'[\\/:]', str(identidad))[-1].rsplit('.Elm', 1)[0].removeprefix('CAB_')


def informe_util(d: Mapping[str, Any]) -> dict[str, Any]:
    """Lo que una tarea necesita de un informe de calibración válido; el resto son megas por informe."""
    util = {k: d.get(k) for k in ('feeder', 'project', 'cuadrado', 'cancelado', 'perdidas')}
    util['validacion_posterior_nativa'] = {'correcta': True}
    util['sed'] = [{'sed': s.get('sed'), 'origen': s.get('origen'), 'kva': s.get('kva'),
                    'kva_grupo': s.get('kva_grupo'), 'clientes': bool(s.get('clientes')),
                    'medida': any('demanda medida' in str(a) for a in s.get('avisos') or ()),
                    'kw': (s.get('despues') or {}).get('kw')} for s in d.get('sed') or []]
    return util


def informes_por_alimentador(raices: Iterable[Path], motivos: Counter) -> dict[tuple[str, str], list[tuple[float, dict]]]:
    """(proyecto, alimentador) → sus calibraciones válidas, de la más nueva a la más vieja (RF-94)."""
    out: dict[tuple[str, str], list[tuple[float, dict]]] = {}
    for raiz in raices:
        for ruta in raiz.glob('runs/*/salida/ajuste_cabecera_aplicacion_*.json'):
            d = _json(ruta)
            if not d.get('feeder') or not d.get('project'):
                continue
            if motivo := por_que_no_es_tarea(d):
                motivos[motivo.split(':')[0]] += 1
                continue
            out.setdefault((d['project'], d['feeder']), []).append((ruta.stat().st_mtime, informe_util(d)))
    for v in out.values():
        v.sort(key=lambda x: -x[0])
    return out


def lleva_la_calibracion(cargas_kw: Mapping[str, float], informe: Mapping[str, Any]) -> bool:
    """Si la lectura lleva en cada SED los kW que dejó la calibración."""
    pares = [(cargas_kw.get(str(s['sed']).upper(), 0.0), float(s['kw'])) for s in informe['sed']
             if s.get('sed') and s.get('kw') is not None]
    if not pares:
        return False
    a, b = np.array(pares).T
    return float(np.mean(np.abs(a - b) <= np.maximum(MARGEN_KW, MARGEN * np.abs(b)))) >= COINCIDENTES


def _cargas_kw(m: Any, nombres: Mapping[str, str]) -> dict[str, float]:
    """SED → kW que lleva en la lectura."""
    cargas: dict[str, float] = {}
    for i, n in enumerate(m.ids):
        if m.s_carga[i].real:
            sed = str(nombres.get(n) or '').upper().removesuffix('_BT')
            cargas[sed] = cargas.get(sed, 0.0) + float(m.s_carga[i].real) * S_BASE * 1000.0
    return cargas


def reunir(raices: Iterable[Path], *, sal: str, empresa: str = '', por_alimentador: int = 3,
           energia: Mapping[str, tuple[float, float]] | None = None,
           log: Callable[[str], None] = lambda _m: None) -> tuple[list[Tarea], dict[str, Any]]:
    """Las tareas de unos espacios de la web y por qué no entró lo demás; las más nuevas, hasta ``por_alimentador``."""
    raices, motivos = [Path(r) for r in raices], Counter()
    informes = informes_por_alimentador(raices, motivos)
    proyectos, sistema = {p for p, _a in informes}, sistemas(informes)
    lecturas = sorted((f for r in raices for f in r.glob('runs/*/salida/gemelo_lectura_*.json')
                       if f.stat().st_size >= LECTURA_MINIMA), key=lambda f: -f.stat().st_mtime)
    hechas: dict[tuple[str, str], list[Tarea]] = {}
    for k, ruta in enumerate(lecturas):
        if k % 50 == 0:
            log(f'{k} de {len(lecturas)} lecturas, {sum(map(len, hechas.values()))} tareas')
        with ruta.open(encoding='utf-8', errors='replace') as f:
            cabecera = f.read(4096)
        if '"project"' in cabecera and not any(json.dumps(p)[1:-1] in cabecera for p in proyectos):
            motivos['lectura de un proyecto sin calibración válida'] += 1
            continue
        d, cuando = _json(ruta), ruta.stat().st_mtime
        flujo, grafo = d.get('flujo') or {}, (d.get('topologia') or {}).get('grafo')
        if not d.get('flujo_converge') or not grafo:
            motivos['lectura que no converge o sin red'] += 1
            continue
        proyecto = d.get('project')
        faltan = {a for p, a in informes if p == proyecto and len(hechas.get((p, a), ())) < por_alimentador}
        if not faltan:
            motivos['lectura de alimentadores ya completos'] += 1
            continue
        nombres = {i: b.get('nombre', '') for i, b in ((d['topologia'].get('barras')) or {}).items()}
        muestras, fuera = muestras_por_alimentador(grafo, (flujo.get('tensiones') or {}).get('valores') or {},
                                                   proyecto=str(proyecto))
        motivos.update(f'subred: {m.split("(")[0].strip()}' for m in fuera.values())
        for m in muestras:
            codigo = codigo_de(m.alimentador)
            if codigo not in faltan:
                continue
            informe = next((i for t, i in informes[proyecto, codigo] if t <= cuando), None)
            if informe is None or not lleva_la_calibracion(_cargas_kw(m, nombres), informe):
                motivos['lectura con otras cargas que su calibración'] += 1
                continue
            t = tarea_de(m, informe, nombres, flujo, sistema=sistema[proyecto], sal=sal, empresa=empresa,
                         energia=energia)
            if t is None:
                motivos['sin SED con potencia instalada'] += 1
            elif t.huella not in {h.huella for h in hechas.get((proyecto, codigo), ())}:
                hechas.setdefault((proyecto, codigo), []).append(t)
    tareas = [t for v in hechas.values() for t in v]
    seds = sum(int((t.kva > 0).sum()) for t in tareas)
    return tareas, {'lecturas': len(lecturas), 'calibraciones': sum(map(len, informes.values())), 'tareas': len(tareas),
                    'alimentadores': len({t.id for t in tareas}), 'sistemas': len({t.sistema for t in tareas}),
                    'sed_medidas': int(sum(t.medida.sum() for t in tareas)), 'sed_con_energia_pct': round(100.0 * sum(int((t.kwh > 0).sum()) for t in tareas) / max(seds, 1), 1),
                    'fuera': dict(motivos)}


def conjunto_vigente() -> Path | None:
    """118:RF-102: el último conjunto de tareas reunido en ``<gemelo>/multitarea/<nombre>``; es el que sale a Colab."""
    from .buffer import raiz_buffer
    raiz = raiz_buffer() / 'multitarea'
    listos = [m for m in raiz.glob('*/manifiesto.json') if (m.parent / 'tareas.npz').is_file()]
    return max(listos, key=lambda m: m.stat().st_mtime).parent if listos else None


# ------------------------------------------------------------------------- la propuesta en la calibración (RF-96, RF-100)
def _versiones() -> Path:
    from .buffer import raiz_buffer
    return raiz_buffer() / 'multitarea_modelos'


def instalar_version(modelo: Path | str, decision: Mapping[str, Any]) -> Path:
    """118:RF-96: la versión traída de Colab y examinada aquí, para que la calibración la lea; nunca pisa otra.

    Se instala también la que no pasó el examen: solo acompaña en sombra. Lo que decide es la ``decision`` de este equipo,
    no la que trae su ``modelo.json`` (RF-106)."""
    import os
    import shutil

    from ...dominio.util import write_json_atomic

    origen = Path(modelo)
    sha = str(json.loads((origen / 'modelo.json').read_text(encoding='utf-8'))['sha256'])
    destino = _versiones() / sha[:16]
    if not destino.is_dir():
        provisional = destino.with_name(f'{destino.name}.{os.getpid()}.tmp')
        shutil.copytree(origen, provisional)
        os.replace(provisional, destino)
    write_json_atomic(destino / 'puerta.json', dict(decision))
    return destino


def version_instalada() -> tuple[Path, bool] | None:
    """La última versión instalada y si pasó su examen en este equipo (RF-99); ``None`` sin ninguna."""
    listas = [p for p in _versiones().glob('*/puerta.json') if (p.parent / 'pesos.pt').is_file()]
    if not listas:
        return None
    puerta = max(listas, key=lambda p: p.stat().st_mtime)
    return puerta.parent, bool(_json(puerta).get('se_usa'))


def proponer(lectura: Mapping[str, Any], informes: Iterable[Mapping[str, Any]], modelo: Any, *, aprobado: bool,
             energia: Mapping[str, tuple[float, float]] | None = None) -> dict[str, dict[str, Any]]:
    """118:RF-96, RF-100, RF-101: de cada alimentador recién calibrado, la demanda que el modelo propone para sus SED sin
    medición, con cuántas mediciones se adaptó y quién calculó (el modelo o la física).

    ``lectura`` es la del gemelo tras la calibración. Nada de esto se escribe en el proyecto: la propuesta lleva
    ``confirmar_en_digsilent`` y, si la versión no pasó su examen, ``en_sombra``."""
    from .multitarea import predecir

    grafo = (lectura.get('topologia') or {}).get('grafo')
    if not lectura.get('flujo_converge') or not grafo:
        return {}
    flujo = lectura.get('flujo') or {}
    nombres = {i: b.get('nombre', '') for i, b in ((lectura['topologia'].get('barras')) or {}).items()}
    muestras, fuera = muestras_por_alimentador(grafo, (flujo.get('tensiones') or {}).get('valores') or {},
                                               proyecto=str(lectura.get('project')))
    de = {codigo_de(m.alimentador): m for m in muestras}
    no_leidos = {codigo_de(k): v for k, v in fuera.items()}
    out: dict[str, dict[str, Any]] = {}
    for d in informes:
        f = str(d.get('feeder') or '')
        if motivo := por_que_no_es_tarea(d):
            out[f] = {'sin_propuesta': motivo}
            continue
        informe, m = informe_util(d), de.get(f)
        if m is None:
            out[f] = {'sin_propuesta': no_leidos.get(f) or 'la lectura no trae su red'}
            continue
        if not lleva_la_calibracion(_cargas_kw(m, nombres), informe):
            out[f] = {'sin_propuesta': 'la lectura lleva otras cargas que su calibración'}
            continue
        t = tarea_de(m, informe, nombres, flujo, sistema='', sal='', energia=energia)
        if t is None:
            out[f] = {'sin_propuesta': 'sin SED con potencia instalada'}
            continue
        p = predecir(modelo, t)
        calibrada = np.real(t.s_carga[p['nodos']]) * S_BASE * 1000.0
        seds = [str(nombres.get(m.ids[i]) or '').upper().removesuffix('_BT') for i in p['nodos']]
        out[f] = {'sed': [{'sed': s, 'kw_calibracion': round(float(a), 2), 'kw_propuesta': round(float(b), 2)}
                          for s, a, b in zip(seds, calibrada, p['demanda_kw'])],
                  'mediciones_usadas': int(p['mediciones_usadas']), 'calculo': p['calculo'], 'motivo': p['motivo'],
                  'perdidas_kw': round(float(p['perdidas_kw']), 2), 'en_sombra': not aprobado,
                  'confirmar_en_digsilent': True}
    return out


def frase_de_propuesta(feeder: str, p: Mapping[str, Any]) -> str:
    """La línea del registro de una propuesta."""
    if p.get('sin_propuesta'):
        return f"{feeder}: sin propuesta del modelo multitarea ({p['sin_propuesta']})."
    quien = (f"adaptado con {p['mediciones_usadas']} SED medidas" if p['calculo'] == 'modelo'
             else f"con el cálculo físico: {p['motivo']}")
    cambio = sum(abs(s['kw_propuesta'] - s['kw_calibracion']) for s in p['sed'])
    total = sum(s['kw_calibracion'] for s in p['sed'])
    return (f"{feeder}: demanda propuesta para {len(p['sed'])} SED sin medición, {quien}; mueve el "
            f"{100 * cambio / total if total else 0:.0f} % de su demanda. "
            + ('En sombra: no pasó su examen y no se usa.' if p['en_sombra'] else
               'Es una propuesta: no se escribe sin confirmarla en DIgSILENT.'))

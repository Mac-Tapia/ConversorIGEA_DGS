"""Las letras de fase de un grafo del gemelo leído sin ellas, desde el DGS de su conversión (082:RF-19, 114:RF-114).

El grafo de Pisco del 2026-11-28 (``CSG_RED_SISTEMA``) se leyó de DIgSILENT antes de que el lector guardara las letras
(082:RF-19, 2026-12-03): trae cuántas fases tiene cada rama (1 057 de una o dos), pero no en cuál. Con él, el motor por
fases de los agentes caía al equilibrado y un ramal monofásico cargado en su fase no se veía (114 T48). Volver a leerlo
pide DIgSILENT; pero el proyecto se importó del DGS que escribió el conversor, y ese DGS trae lo mismo que el lector
saca de DIgSILENT: ``ElmTerm.phtech`` de cada barra, ``StaCubic.it2p1..3`` de cada extremo (054:RF-3), las fases de cada
tipo (``TypLne.nlnph``, ``TypTr2.nt2ph``) y la conexión de la alta de cada transformador. Con ellos las letras se
deducen igual, con :func:`dominio.fases_grafo.letras_de_barras`.

Solo con el DGS de la misma conversión del mismo proyecto (una fuente por vez): cada barra y cada rama del grafo se
busca por su nombre en el DGS; lo que no está se cuenta y se dice, nunca se inventa.
"""
from __future__ import annotations

import copy
import hashlib
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from ...dominio.comprobacion_fases import FASES_POR_PHTECH
from ...dominio.fases_grafo import letras_de_barras, letras_de_carga, ordenar, potencia_por_fase
from ..validate import parse_dgs

#: Las clases de rama del grafo que el DGS del conversor escribe con sus cubículos.
CLASES_RAMA = ('ElmLne', 'ElmTr2', 'ElmCoup')


def nombre_del_id(identificador: str) -> str:
    """El ``loc_name`` de un objeto del grafo: el último tramo de su ruta en DIgSILENT, sin la clase."""
    return str(identificador).split('\\')[-1].split(':')[-1].rsplit('.', 1)[0]


def _entero(valor: Any, defecto: int) -> int:
    try:
        return int(float(valor))
    except (TypeError, ValueError):
        return defecto


def _real(valor: Any) -> float:
    try:
        return float(valor)
    except (TypeError, ValueError):
        return 0.0


def fases_del_dgs(ruta: Path | str) -> dict[str, Any]:
    """Lo que el DGS dice de las fases, por nombre: ``barras`` (nombre → fases), ``ramas`` ((clase, nombre) → sus fases,
    la conexión de la alta y los ``it2p`` de cada barra que toca), ``cargas`` (nombre de su barra → lista de
    ``(plini, qlini, por_fase, it2p)``) y la ``huella`` del fichero."""
    ruta = Path(ruta)
    t = parse_dgs(ruta)

    def filas(tabla: str) -> list[dict[str, str]]:
        return (t.get(tabla) or {}).get('rows_dict') or []

    terminales = {r['FID']: r for r in filas('ElmTerm')}
    barras = {r['loc_name']: FASES_POR_PHTECH.get(_entero(r.get('phtech'), 0), 3) for r in terminales.values()}
    tipos_lne = {r['FID']: _entero(r.get('nlnph'), 3) for r in filas('TypLne')}
    tipos_tr2 = {r['FID']: (_entero(r.get('nt2ph'), 3), str(r.get('tr2cn_h') or '')) for r in filas('TypTr2')}
    cubiculos: dict[str, list[dict[str, str]]] = {}
    for c in filas('StaCubic'):
        cubiculos.setdefault(c.get('obj_id') or '', []).append(c)

    def extremos(fid: str) -> list[tuple[str, int, list[int]]]:
        """(barra, obj_bus, it2p) de cada cubículo del objeto, en el orden de ``obj_bus``."""
        salida = []
        for c in cubiculos.get(fid, []):
            barra = terminales.get(c.get('fold_id') or '')
            if barra is None:
                continue
            it2p = [_entero(c.get(f'it2p{k}'), k - 1) for k in (1, 2, 3)]
            salida.append((barra['loc_name'], _entero(c.get('obj_bus'), 0), it2p))
        return sorted(salida, key=lambda x: x[1])

    ramas: dict[tuple[str, str], dict[str, Any]] = {}
    for clase in CLASES_RAMA:
        for r in filas(clase):
            n, conexion = 3, ''
            if clase == 'ElmLne':
                n = tipos_lne.get(r.get('typ_id') or '', 3)
            elif clase == 'ElmTr2':
                n, conexion = tipos_tr2.get(r.get('typ_id') or '', (3, ''))
            ramas[(clase, r['loc_name'])] = {'n': n, 'conexion_alta': conexion,
                                             'extremos': {b: it2p for b, _bus, it2p in extremos(r['FID'])}}
    cargas: dict[str, list[tuple[float, float, list[tuple[float, float]] | None, list[int]]]] = {}
    for c in filas('ElmLod'):
        if _entero(c.get('outserv'), 0):
            continue
        for barra, _bus, it2p in extremos(c['FID'])[:1]:
            por_fase = None
            if _entero(c.get('i_sym'), 0) == 1:
                por_fase = [(_real(c.get(f'plini{f}')), _real(c.get(f'qlini{f}'))) for f in 'rst']
                # Las tres iguales es la carga repartida por igual (054:RF-4), no una que va en la primera fase.
                if len({round(p, 12) for p, _q in por_fase}) == 1 and len({round(q, 12) for _p, q in por_fase}) == 1:
                    por_fase = None
            cargas.setdefault(barra, []).append((_real(c.get('plini')), _real(c.get('qlini')), por_fase, it2p))
    huella = hashlib.sha256(ruta.read_bytes()).hexdigest()
    return {'barras': barras, 'ramas': ramas, 'cargas': cargas, 'huella': huella, 'archivo': ruta.name}


def con_letras_del_dgs(grafo: Mapping[str, Any], ruta: Path | str) -> tuple[dict[str, Any], dict[str, Any]]:
    """082:RF-19: una copia del grafo con las letras de cada barra y rama y la carga de cada fase de cada barra, sacadas
    del DGS de su conversión; y su informe (cuántas barras y ramas se emparejaron, las que no, la huella del DGS).

    La carga de cada barra es la del grafo (la que leyó DIgSILENT, con su escala), repartida entre las fases de sus cargas
    del DGS en proporción a lo que cada una escribe. Un grafo que ya trae letras se devuelve igual: lo leído de
    DIgSILENT manda."""
    nuevo = copy.deepcopy(dict(grafo))
    nodos: dict[str, dict[str, Any]] = nuevo.get('nodos') or {}
    if any('letras' in d for d in nodos.values()):
        return nuevo, {'aplicado': False, 'motivo': 'el grafo ya trae sus letras de fase'}
    dgs = fases_del_dgs(ruta)
    id_de = {nombre_del_id(n): n for n in nodos}
    fases_barra = {n: dgs['barras'][nombre] for nombre, n in id_de.items() if nombre in dgs['barras']}
    sin_barra = sorted(n for n in nodos if n not in fases_barra)
    entrada, sin_rama = [], []
    for r in nuevo.get('ramas') or []:
        if not r.get('cerrada', True):
            continue
        clase = str(r.get('clase') or '')
        datos = dgs['ramas'].get((clase, nombre_del_id(r.get('id') or '')))
        if datos is None:
            sin_rama.append(str(r.get('id')))
        extremos = (datos or {}).get('extremos') or {}
        e = {'id': r['id'], 'clase': clase, 'desde': r.get('desde'), 'hasta': r.get('hasta'),
             'n': 3 if clase == 'ElmCoup' else int((datos or {}).get('n') or r.get('fases') or 3)}
        for lado in ('desde', 'hasta'):
            it2p = extremos.get(nombre_del_id(r.get(lado) or ''))
            if it2p is not None:
                e[f'it2p_{lado}'] = it2p
        if datos and datos.get('conexion_alta'):
            e['conexion_alta'] = datos['conexion_alta']
        entrada.append(e)
    letras, de_rama = letras_de_barras(fases_barra, entrada)
    for r in nuevo.get('ramas') or []:
        if str(r.get('id')) in de_rama:
            r['letras'] = de_rama[str(r['id'])]
    for n, d in nodos.items():
        d['letras'] = letras.get(n) or 'ABC'
        d['carga_fases_mw'], d['carga_fases_mvar'] = {}, {}
        cargas = dgs['cargas'].get(nombre_del_id(n)) or []
        p_total, q_total = float(d.get('carga_p_mw') or 0.0), float(d.get('carga_q_mvar') or 0.0)
        if not cargas or (p_total == 0.0 and q_total == 0.0):
            continue
        reparto_p: dict[str, float] = {}
        reparto_q: dict[str, float] = {}
        for p, q, por_fase, it2p in cargas:
            propias = letras_de_carga(d['letras'], int(fases_barra.get(n) or 3), it2p, len(d['letras']))
            for letra, (pf, qf) in potencia_por_fase(p, q, ordenar(propias), por_fase).items():
                reparto_p[letra] = reparto_p.get(letra, 0.0) + pf
                reparto_q[letra] = reparto_q.get(letra, 0.0) + qf
        # La escala del grafo (lo que DIgSILENT consumía): el DGS da el reparto, el grafo el total.
        for destino, reparto, total in ((d['carga_fases_mw'], reparto_p, p_total),
                                        (d['carga_fases_mvar'], reparto_q, q_total)):
            suma = sum(reparto.values())
            presentes = ordenar(''.join(reparto)) or d['letras']
            for letra in presentes:
                destino[letra] = total * reparto.get(letra, 0.0) / suma if abs(suma) > 1e-15 else total / len(presentes)
    sin_letras = sum(1 for n in nodos if n not in letras)
    alcance = nuevo.setdefault('alcance_fisico', {})
    alcance['barras_sin_letras'] = sin_letras
    alcance['fases_de'] = {'origen': 'dgs', 'archivo': dgs['archivo'], 'huella': dgs['huella']}
    informe = {'aplicado': True, 'archivo': dgs['archivo'], 'huella': dgs['huella'], 'barras': len(nodos),
               'barras_sin_pareja': len(sin_barra), 'ramas_sin_pareja': len(sin_rama),
               'barras_sin_letras': sin_letras,
               'ramas_de_menos_de_tres': sum(1 for x in de_rama.values() if len(x) < 3),
               'ejemplos_sin_pareja': (sin_barra + sin_rama)[:10]}
    return nuevo, informe

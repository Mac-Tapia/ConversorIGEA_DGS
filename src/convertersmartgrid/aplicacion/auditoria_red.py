"""Auditoría de la red de un proyecto de DIgSILENT contra el archivo de la red (022:RF-128).

Usuario, 2026-12-11: «audita todos los elementos y tipos de los proyectos de los sistemas eléctricos existentes en
DIgSILENT: que estén actualizados según el archivo TXT de octubre; todas las SED, tramos y fuentes de cada SET de cada
sistema; los códigos de SED en los mismos puntos, ninguno de sobra; los monofásicos y bifásicos con sus fases; las cargas
nuevas con su SED del catálogo y su tramo de red según el catálogo; las SED dibujadas para clientes en bloque como las del
sistema». Las copias «(1)» de Nasca y Pisco se convirtieron el 01-12 del archivo del 03-08, no del de octubre.

Puro: compara el inventario leído del proyecto (con la forma de ``adaptadores.validate.parse_dgs``, lo arma
``tools/auditar_red_pf.py``) con el DGS del archivo, de la misma fuente y cualquiera que sea (TXT, MDB o VNR-GIS), con la
misma comparación de la actualización de red (``actualizacion_red.diferencias``, 022:RF-98 a RF-104): por código, el
tipo de catálogo, el largo, los cables en paralelo, la barra y las fases de cada extremo. Añade lo que esa comparación no
dice: el mismo código en otro sitio (más de ``TOLERANCIA_GPS_M``), lo que no está dibujado en el unifilar y las SED
de las cargas nuevas frente a las del sistema.
"""
from __future__ import annotations

import math
from collections.abc import Iterable, Mapping
from typing import Any

from convertersmartgrid.aplicacion import actualizacion_red as ar

#: Clases que la auditoría cuenta, por cómo las nombra el operador.
CLASES_AUDITADAS: dict[str, str] = {
    'ElmTr2': 'SED', 'ElmLne': 'tramos', 'ElmXnet': 'fuentes', 'ElmCoup': 'seccionadores', 'ElmTerm': 'barras',
    'ElmShnt': 'bancos', 'ElmVoltreg': 'reguladores',
}
#: Lo que se espera dibujado en el unifilar: lo que el operador mira (barras, tramos, SED, fuentes y seccionadores).
CLASES_DIBUJADAS = ('ElmTerm', 'ElmLne', 'ElmTr2', 'ElmXnet', 'ElmCoup')
#: Atributo de ``diferencias`` → cómo se dice.
_QUE_CAMBIA = {'tipo': 'tipo', 'dline': 'largo', 'nlnum': 'cables en paralelo', 'ntnum': 'unidades',
               'on_off': 'estado', 'nphase': 'fases', 'phtech': 'fases'}


def _metros(a: tuple, b: tuple) -> float | None:
    if None in (a[0], a[1], b[0], b[1]):
        return None
    return math.hypot(a[0] - b[0], a[1] - b[1]) * ar.METROS_POR_GRADO


def _que_cambia(atributo: str) -> str:
    if atributo.startswith('barra'):
        return 'barra'
    if atributo.startswith('fases'):
        return 'fases'
    return _QUE_CAMBIA.get(atributo, atributo)


def _feeders(mapa: Mapping[tuple[str, str], set[str]], clase: str, nombre: str) -> list[str]:
    return sorted(mapa.get((clase, nombre)) or ())


def auditar(proyecto: Mapping[str, Any], archivo: Mapping[str, Any], *,
            dibujados: Iterable[str] | None = None,
            tolerancia_m: float = ar.TOLERANCIA_GPS_M) -> dict[str, Any]:
    """Lo que falta, sobra o no coincide en ``proyecto`` frente a ``archivo``.

    ``dibujados``: los FID del proyecto con un objeto gráfico en algún unifilar; ``None`` si no se leyó el dibujo.
    Devuelve ``{'clases': {clase: {'faltan', 'sobran', 'cambian': {nombre: {que: (proyecto, archivo)}}}},
    'movidas': [...], 'sin_dibujo': {...}, 'por_alimentador': {...}, 'conteo': {...}, 'al_dia': bool}``.
    """
    dif = ar.diferencias(proyecto, archivo)
    alim = ar.alimentadores_de(archivo)
    alim_p = ar.alimentadores_de(proyecto)
    out: dict[str, Any] = {'clases': {}, 'movidas': [], 'sin_dibujo': {}, 'por_alimentador': {},
                           'repetidos': dif.repetidos, 'ambiguos': dif.ambiguos, 'renombrados': dif.renombrados,
                           'barras_por_gps': dif.barras_por_gps}
    # El mismo código de barra en los dos, en otro sitio: la comparación lo da por quitado y nuevo; aquí, por movido.
    repetidos = {k: set(v) for k, v in dif.repetidos.items()}       # las mismas claves que la comparación (115:RF-3)
    barras_p, barras_a = ar.barras(ar.Claves(proyecto, repetidos)), ar.barras(ar.Claves(archivo, repetidos))
    movidas = sorted(set(dif.nuevos.get('ElmTerm') or ()) & set(dif.quitados.get('ElmTerm') or ()))
    for n in movidas:
        d = _metros(barras_p[n], barras_a[n]) if n in barras_p and n in barras_a else None
        out['movidas'].append({'barra': n, 'metros': None if d is None else round(d, 1),
                               'proyecto': barras_p.get(n, (None, None))[:2], 'archivo': barras_a.get(n, (None, None))[:2],
                               'alimentadores': _feeders(alim, 'ElmTerm', n)})
    for clase in CLASES_AUDITADAS:
        faltan = [n for n in dif.nuevos.get(clase) or () if not (clase == 'ElmTerm' and n in movidas)]
        sobran = [n for n in dif.quitados.get(clase) or () if not (clase == 'ElmTerm' and n in movidas)]
        cambian = {n: {_que_cambia(k): v for k, v in d.items()} for n, d in (dif.cambiados.get(clase) or {}).items()}
        out['clases'][clase] = {'faltan': faltan, 'sobran': sobran, 'cambian': cambian}
        for n in faltan:
            for f in _feeders(alim, clase, n) or ['(sin alimentador)']:
                out['por_alimentador'].setdefault(f, {}).setdefault('faltan', {}).setdefault(clase, []).append(n)
        for n in sobran:
            for f in _feeders(alim_p, clase, n) or ['(sin alimentador)']:
                out['por_alimentador'].setdefault(f, {}).setdefault('sobran', {}).setdefault(clase, []).append(n)
        for n in cambian:
            for f in _feeders(alim, clase, n) or ['(sin alimentador)']:
                out['por_alimentador'].setdefault(f, {}).setdefault('cambian', {}).setdefault(clase, []).append(n)
    if dibujados is not None:
        vistos = set(dibujados)
        for clase in CLASES_DIBUJADAS:
            sin = sorted(r.get('loc_name') or '' for r in ar.filas(proyecto, clase)
                         if r.get('FID') and r['FID'] not in vistos)
            if sin:
                out['sin_dibujo'][clase] = sin
    out['conteo'] = {clase: {k: len(v) for k, v in datos.items()} for clase, datos in out['clases'].items()}
    out['conteo']['movidas'] = len(out['movidas'])
    out['al_dia'] = not out['movidas'] and not any(
        v for datos in out['clases'].values() for v in datos.values())
    return out


def auditar_nuevas(sed_nuevas: Iterable[Mapping[str, Any]], *, tipos_tr: Iterable[str], tipos_lne: Iterable[str]
                   ) -> list[dict[str, Any]]:
    """Las SED de las cargas nuevas (variaciones ``Carga_``) frente a las del sistema (022:RF-128).

    Cada una como la arma ``tools/auditar_red_pf.py``: ``{'sed', 'carga', 'tipo_tr', 'tipos_lne', 'barras_mt',
    'barras_bt', 'dibujada'}``. Es como las del sistema si tiene su barra de media y de baja, su transformador con un tipo
    del catálogo, su acometida con un tipo del catálogo y está dibujada; lo que no, se dice."""
    tr, lne = set(tipos_tr), set(tipos_lne)
    out = []
    for s in sed_nuevas:
        faltas = []
        if not s.get('barras_mt'):
            faltas.append('sin barra de media')
        if not s.get('barras_bt'):
            faltas.append('sin barra de baja')
        if not s.get('tipo_tr'):
            faltas.append('transformador sin tipo')
        elif s['tipo_tr'] not in tr:
            faltas.append(f"transformador con un tipo fuera del catálogo ({s['tipo_tr']})")
        fuera = sorted(t for t in s.get('tipos_lne') or () if t and t not in lne)
        if fuera:
            faltas.append('tramo con un tipo fuera del catálogo (' + ', '.join(fuera) + ')')
        if s.get('dibujada') is False:
            faltas.append('no está dibujada')
        out.append({**s, 'faltas': faltas, 'como_el_sistema': not faltas})
    return out


def frase(informe: Mapping[str, Any]) -> str:
    """Una línea para el operador: «al día con el archivo» o lo que falta, sobra, cambia y se movió."""
    if informe.get('al_dia') and not informe.get('sin_dibujo'):
        return 'La red del proyecto está al día con el archivo: mismos códigos, sitios, tipos, largos y fases.'
    partes = []
    for clase, nombre in CLASES_AUDITADAS.items():
        c = informe['conteo'].get(clase) or {}
        trozos = [f'{c[k]} {k}' for k in ('faltan', 'sobran', 'cambian') if c.get(k)]
        if trozos:
            partes.append(f"{nombre}: {', '.join(trozos)}")
    if informe['conteo'].get('movidas'):
        partes.append(f"{informe['conteo']['movidas']} barras con el mismo código en otro sitio")
    sin = informe.get('sin_dibujo') or {}
    if sin:
        partes.append('sin dibujar: ' + ', '.join(f'{len(v)} {CLASES_AUDITADAS.get(k, k)}' for k, v in sin.items()))
    return 'La red del proyecto no coincide con el archivo. ' + '; '.join(partes) + '.'

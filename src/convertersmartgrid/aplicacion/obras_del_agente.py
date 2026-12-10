"""El agente de obras promovido, una alternativa más de la escalera (114:RF-138 a RF-140).

Hasta el 2026-12-09 la política MAPPO-GAT solo proponía en sombra: aunque pasara su puerta en redes no vistas, la
escalera nunca medía lo que proponía. Aquí su propuesta se convierte en una variante de la escalera: el oráculo la evalúa
como a las de la regla, compite por costo y valor presente, y DIgSILENT confirma la elegida. Lo que el oráculo o
DIgSILENT descartan vuelve, con su motivo, como episodio para el reentreno. Sin política promovida no se añade nada y la
escalera sigue como siempre.

Nada de aquí abre torch ni DIgSILENT: recibe lo que la política ya propuso (``agente_sombra``) y lo que midieron el
oráculo y la escalera.
"""
from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from typing import Any

from .escalera_optima import Variante

#: El escalón de la escalera de cada acción del agente (``madrl_obras.Accion.tipo``) y su obra de la web.
ESCALON_DE_ACCION = {'banco': 'bancos', 'seccion': 'seccion', 'terna': 'terna', 'regulador': 'regulador'}
#: Quién descarta una propuesta del agente.
ORACULO, DIGSILENT = 'oraculo', 'digsilent'


def nombre_de_variante(procedencia: Mapping[str, Any]) -> str:
    """El nombre con que la variante del agente sale en la tabla de la escalera y en el informe."""
    return f"propuesta del agente {procedencia.get('familia')} {procedencia.get('version')}"


def es_del_agente(v: Any) -> bool:
    return bool(getattr(v, 'procedencia', None))


def variantes_del_agente(alimentador: str, propuesta: Mapping[str, Any] | None,
                         clave: Callable[[Any], str] = lambda x: str(x).strip().upper()
                         ) -> tuple[list[Variante], list[dict[str, Any]]]:
    """114:RF-138: la propuesta del agente para ``alimentador`` como una variante de la escalera, y las obras que no
    pueden entrar, cada una con su motivo (114:RF-140).

    Todas las obras del agente en un alimentador van en una sola variante: la política decide el conjunto, no cada obra
    suelta. Las cantidades son las que costea ``escalera_optima.costo``: bancos por unidad, sección y terna por km y
    regulador por unidad. ``clave`` empareja el alimentador del agente (el nombre de su red) con el de la escalera."""
    if not propuesta or not propuesta.get('procedencia'):
        return [], []
    procedencia = dict(propuesta['procedencia'])
    obras: list[dict[str, Any]] = []
    cantidades: dict[str, float] = {}
    escalones: list[str] = []
    descartes: list[dict[str, Any]] = []
    for o in propuesta.get('obras') or []:
        obra = o.get('obra')
        de = (obra or {}).get('alimentador') or str(o.get('agente') or '')
        if clave(de) != clave(alimentador):
            continue
        escalon = ESCALON_DE_ACCION.get(str(o.get('tipo')))
        motivo = None
        if obra is None:
            motivo = 'su elemento no dice en qué red ni en qué barra va'
        elif escalon is None:
            motivo = f"la escalera no tiene el escalón de «{o.get('tipo')}»"
        elif escalon in ('seccion', 'terna') and not float(o.get('km') or 0.0):
            motivo = f'su {escalon} no trae los km del camino'
        elif escalon == 'seccion' and not obra.get('tipo'):
            motivo = 'su cambio de sección no dice a qué conductor'
        if motivo:
            descartes.append({'alimentador': alimentador, 'variante': nombre_de_variante(procedencia),
                              'quien': ORACULO, 'motivo': motivo, 'obras': [dict(o)], 'procedencia': procedencia})
            continue
        obras.append(dict(obra))
        cantidad = float(o.get('km') or 0.0) if escalon in ('seccion', 'terna') else 1.0
        cantidades[escalon] = cantidades.get(escalon, 0.0) + cantidad
        if escalon not in escalones:
            escalones.append(escalon)
    if not obras:
        return [], descartes
    orden = [e for e in ESCALON_DE_ACCION.values() if e in escalones]
    return [Variante(nombre_de_variante(procedencia), tuple(orden), obras, cantidades,
                     procedencia=procedencia)], descartes


def descartes_del_oraculo(alimentador: str, eleccion: Mapping[str, Any] | None,
                          variantes: Sequence[Any]) -> list[dict[str, Any]]:
    """114:RF-140: las variantes del agente que el oráculo midió y no cumplen, con lo que les faltó."""
    tabla = {t.get('nombre'): t for t in (eleccion or {}).get('tabla') or []}
    salida = []
    for v in variantes:
        if not es_del_agente(v):
            continue
        t = tabla.get(v.nombre)
        if t is None or t.get('cumple'):
            continue
        motivos = t.get('motivos') or ([t['motivo']] if t.get('motivo') else [])
        salida.append({'alimentador': alimentador, 'variante': v.nombre, 'quien': ORACULO,
                       'motivo': 'no cumple en el oráculo' + (': ' + '; '.join(str(m) for m in motivos)
                                                               if motivos else ''),
                       'obras': [dict(o) for o in v.obras], 'procedencia': dict(v.procedencia)})
    return salida


def tras_digsilent(alimentador: str, decision: Mapping[str, Any],
                   por_nombre: Mapping[str, Any]) -> dict[str, Any]:
    """114:RF-139, RF-140: tras medir en DIgSILENT, la procedencia de la elegida si es la del agente y las variantes del
    agente que DIgSILENT no confirmó, con su motivo. Una del agente que cumple pero sale más cara no se descarta: perdió
    por costo, como cualquier otra."""
    salida: dict[str, Any] = {'procedencia_elegida': None, 'descartes': []}
    elegida = por_nombre.get(decision.get('elegida')) if decision.get('elegida') else None
    if es_del_agente(elegida):
        salida['procedencia_elegida'] = dict(elegida.procedencia)
    for t in decision.get('tabla') or []:
        v = por_nombre.get(t.get('nombre'))
        if not es_del_agente(v) or v is elegida:
            continue
        if t.get('error') or t.get('maxima') is False or t.get('factible') is False:
            motivo = t.get('error') or t.get('motivo') or '; '.join(str(m) for m in t.get('motivos') or [])
            salida['descartes'].append({'alimentador': alimentador, 'variante': v.nombre, 'quien': DIGSILENT,
                                        'motivo': 'DIgSILENT no la confirma' + (f': {motivo}' if motivo else ''),
                                        'obras': [dict(o) for o in v.obras], 'procedencia': dict(v.procedencia)})
    return salida

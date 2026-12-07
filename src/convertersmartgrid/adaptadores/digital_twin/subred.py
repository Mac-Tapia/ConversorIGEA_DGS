"""Un alimentador como muestra del gemelo: su subred cortada en la barra de su SET, con una fuente equivalente
(spec 082, RF-56 a RF-64; investigación de la PINN del 2026-12-06, propuesta P8).

La PINN aprendía de sistemas enteros: Pisco, con 4 583 barras y 21 alimentadores, era una sola muestra por episodio, y el
dominio de nodos (entre la mitad del menor y el doble del mayor) dejaba fuera a las redes de otro tamaño. Cortado en la barra
de su SET, cada alimentador es una muestra de 2 a 836 barras, del mismo orden en cualquier distribuidora, y su propia
familia: con muchos alimentadores, las familias de calibración crecen sin horas nuevas de DIgSILENT.

La fuente equivalente es la tensión que DIgSILENT dio en la barra de la SET en ese episodio (un dato medido, nunca un valor
supuesto): con el alimentador colgado solo de esa barra, el flujo de la subred con esa tensión da en sus barras lo mismo que
el del sistema entero (RF-64). Si DIgSILENT no la dio, el alimentador no entra y se dice por qué (RF-58).

Los alimentadores se reconocen como en los agentes de obras (``madrl_obras.zonas_por_alimentador``, 074:RF-11, RF-21): lo
que cuelga del primer acoplador al bajar desde la fuente; nada de tablas de alimentadores de una empresa.
"""
from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from .muestra_radial import CLAVE_CORTES, muestra

#: Lo que la fuente equivalente no lleva de la barra de la SET: lo que inyecta o consume es de todo el sistema, no del
#: alimentador, y en la subred lo absorbe la fuente.
CAMPOS_DE_INYECCION = ('p_mw', 'q_mvar', 'carga_p_mw', 'carga_q_mvar', 'carga_p_efectiva_mw', 'carga_q_efectiva_mvar',
                       'gen_p_mw', 'gen_q_mvar', 'banco_q_mvar', 'banco_p_mw', 'ramas_a_tierra_mva', 'sed_trafos',
                       'p_fases_mw', 'q_fases_mvar')
#: Tensión mínima (p.u.) con la que una medida de DIgSILENT vale como fuente: una barra a 0 p.u. está sin servicio.
TENSION_MINIMA_FUENTE = 1e-3


@dataclass(frozen=True)
class Corte:
    """Un alimentador: su cabecera (o la fuente que lo alimenta), la barra de su SET y sus barras, sin la de la SET."""

    clave: str
    barra: str
    nodos: tuple[str, ...]

    def a_dict(self) -> dict[str, Any]:
        return {'clave': self.clave, 'barra': self.barra, 'nodos': list(self.nodos)}


def cortes(grafo: Mapping[str, Any]) -> list[Corte]:
    """Los alimentadores del grafo, en orden de su clave (RF-56).

    Un grafo rehecho de una muestra (``oraculo._grafo_de_muestra``) ya no trae la clase de sus ramas y no se le pueden
    buscar los acopladores: trae los cortes del grafo leído en ``CLAVE_CORTES``.
    """
    if grafo.get(CLAVE_CORTES) is not None:
        return [Corte(str(c['clave']), str(c['barra']), tuple(c['nodos'])) for c in grafo[CLAVE_CORTES]]
    from ..madrl_obras import zonas_por_alimentador      # aquí: arrastra la escalera de obras y pymoo

    nodos = grafo.get('nodos') or {}
    por_id = {str(r.get('id')): r for r in grafo.get('ramas') or []}
    out = []
    for clave, zona in sorted(zonas_por_alimentador(grafo).items()):
        dentro = set(zona)
        if clave in nodos:
            # Sin acopladores (o con carga antes de ellos), la fuente es la cabecera: se corta en ella misma.
            barra = clave
        else:
            r = por_id.get(clave) or {}
            barra = next((n for n in (r.get('desde'), r.get('hasta')) if n in nodos and n not in dentro), None)
            if barra is None:
                continue
        out.append(Corte(str(clave), str(barra), tuple(sorted(n for n in zona if n != barra))))
    return out


def subred(grafo: Mapping[str, Any], corte: Corte, v_pu: float) -> dict[str, Any]:
    """El grafo del alimentador con la barra de su SET como fuente equivalente a ``v_pu`` (RF-56, RF-57).

    Entran las ramas con los dos extremos dentro: el acoplador de la cabecera sí; las de los otros alimentadores y los
    enlaces abiertos con otro, no. Lo demás del grafo (versión, alcance físico, centrales) se conserva para que la
    subred quede bloqueada por lo mismo que el sistema (045:RF-4).
    """
    nodos = grafo.get('nodos') or {}
    dentro = set(corte.nodos) | {corte.barra}
    sub_nodos = {n: dict(nodos[n]) for n in sorted(dentro) if n in nodos}
    fuente = {k: v for k, v in sub_nodos[corte.barra].items() if k not in CAMPOS_DE_INYECCION}
    sub_nodos[corte.barra] = {**fuente, 'p_mw': 0.0, 'q_mvar': 0.0, 'fuente': True, 'v_pu': float(v_pu)}
    ramas = [dict(r) for r in grafo.get('ramas') or [] if r.get('desde') in dentro and r.get('hasta') in dentro]
    ids = {str(r.get('id')) for r in ramas}
    salida = {k: v for k, v in grafo.items() if k not in ('nodos', 'ramas', CLAVE_CORTES, 'reguladores')}
    salida.update(nodos=sub_nodos, ramas=ramas)
    reguladores = [x for x in grafo.get('reguladores') or [] if str(x.get('rama')) in ids]
    if reguladores:
        salida['reguladores'] = reguladores                    # como en ``madrl_obras.subred`` (114:RF-98)
    return salida


def familia_de_alimentador(familia_episodio: str, clave: str) -> str:
    """RF-59: la familia del alimentador, la de su episodio con su cabecera: cada alimentador es una familia, y sus
    variantes de demanda de una misma maniobra caen juntas como en ``escenarios.familia``."""
    return hashlib.sha256(json.dumps([familia_episodio or '', clave]).encode('utf-8')).hexdigest()[:16]


def tension_de_la_barra(tensiones: Mapping[str, Any] | None, barra: str) -> float | None:
    """La tensión que DIgSILENT dio en la barra de la SET; ``None`` si no la dio o la barra estaba sin servicio."""
    v = (tensiones or {}).get(barra)
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return v if v > TENSION_MINIMA_FUENTE else None


def muestras_por_alimentador(grafo: Mapping[str, Any], tensiones: Mapping[str, Any], familia_episodio: str = '', *,
                             proyecto: str = '', red: str = '') -> tuple[list, dict[str, str]]:
    """Las muestras de un episodio, una por alimentador, y por qué no entra cada uno de los que faltan (RF-56 a RF-59).

    ``red`` es la huella del sistema entero (``oraculo.red_de``): la subred sigue siendo de su sistema, para que el
    reparto «un sistema fuera» y el dominio de redes (071:RF-2) no la tomen por otra red. Sin ella se calcula del grafo.
    """
    nodos = grafo.get('nodos') or {}
    red = red or hashlib.sha256('\n'.join(sorted(nodos)).encode('utf-8')).hexdigest()
    muestras, fuera = [], {}
    for c in cortes(grafo):
        v = tension_de_la_barra(tensiones, c.barra)
        if v is None:
            fuera[c.clave] = f'sin la tensión de DIgSILENT en la barra de su SET ({c.barra})'
            continue
        sub = subred(grafo, c, v)
        m = muestra(sub, {n: t for n, t in (tensiones or {}).items() if n in sub['nodos']},
                    familia_de_alimentador(familia_episodio, c.clave))
        if m.mascara is None or not (m.mascara & ~m.fuente).any():
            fuera[c.clave] = 'sin tensiones de DIgSILENT en sus barras'
            continue
        m.proyecto, m.red, m.alimentador = proyecto, red, c.clave
        muestras.append(m)
    return muestras, fuera


def cortes_serializados(grafo: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Los cortes del grafo leído, para guardarlos con la muestra del sistema (``Muestra.cortes``)."""
    return [c.a_dict() for c in cortes(grafo)]

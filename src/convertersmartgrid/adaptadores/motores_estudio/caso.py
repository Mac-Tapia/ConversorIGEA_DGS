"""Los casos de estudio en el motor abierto: «Caso base», «Sin proyecto», «Cargas nuevas» y «Con proyecto» (117:RF-10,
RF-11, RF-25).

En DIgSILENT cada caso es un escenario y una variación del mismo proyecto; en el motor abierto es el mismo grafo del
modelo convertido con lo que cada caso le añade, en este orden:

- «Caso base»: el grafo tal como salió de la conversión, con la demanda leída (la medida, 032).
- «Sin proyecto»: la demanda calibrada de cada SED (la que dejó la calibración, 006/014) y, si se pide un año, la
  proyectada de ese año por alimentador (031), el factor de su proyección sobre la calibrada.
- «Cargas nuevas»: lo de «Sin proyecto» y cada carga nueva cuya entrada es de ese año o anterior, cada una con su
  variación propia (007, 093).
- «Con proyecto»: lo de «Cargas nuevas» y cada obra cuya entrada es de ese año o anterior (042, «obras vinculadas por
  año»).

Lo que entra en el caso se dice en su evidencia con la huella del modelo y la del caso, para que la corrida se
reproduzca (117:RF-25). Nada cambia en el grafo de entrada.
"""
from __future__ import annotations

import copy
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from ..digital_twin.muestra_radial import escalar_nodo
from .red import EstudioAbiertoError, alimentadores, huella

CASOS = ('Caso base', 'Sin proyecto', 'Cargas nuevas', 'Con proyecto')
#: Lo que cada caso suma al anterior.
_ORDEN = {c: i for i, c in enumerate(CASOS)}
TIPOS_DE_OBRA = ('rama', 'banco', 'maniobra', 'cambio_rama')


@dataclass(frozen=True)
class CargaNueva:
    """Una carga nueva del libro: su barra, su potencia, su año de entrada y su variación propia (007:RF-1)."""
    id: str
    nodo: str
    p_mw: float
    q_mvar: float
    anio: int
    variacion: str = ''


@dataclass(frozen=True)
class Obra:
    """Una obra con su año de entrada. ``tipo``: ``rama`` (``datos`` es la rama nueva y, si las trae, ``nodos``),
    ``banco`` (``nodo`` y ``q_mvar``), ``maniobra`` (``rama`` y ``cerrada``) o ``cambio_rama`` (``rama`` y los campos
    que cambian: ``r_ohm``, ``x_ohm``, ``inom_ka``…)."""
    id: str
    anio: int
    tipo: str
    datos: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.tipo not in TIPOS_DE_OBRA:
            raise EstudioAbiertoError(f'obra {self.id}: tipo desconocido «{self.tipo}»')


@dataclass
class CasoAbierto:
    caso: str
    anio: int | None
    grafo: dict[str, Any]
    evidencia: dict[str, Any]


def poner_demanda(d: Mapping[str, Any], p_mw: float, q_mvar: float) -> dict[str, Any]:
    """El nodo con su demanda en ``p_mw``/``q_mvar``: la bruta si el nodo la trae aparte (la central y el banco no
    cambian), si no la neta."""
    if 'carga_p_mw' in d:
        return {**d, 'carga_p_mw': p_mw, 'carga_q_mvar': q_mvar, 'p_mw': p_mw - float(d.get('gen_p_mw') or 0.0),
                'q_mvar': q_mvar - float(d.get('gen_q_mvar') or 0.0) - float(d.get('banco_q_mvar') or 0.0)}
    return {**d, 'p_mw': p_mw, 'q_mvar': q_mvar - float(d.get('banco_q_mvar') or 0.0)}


def demanda_de(d: Mapping[str, Any]) -> tuple[float, float]:
    """La demanda bruta del nodo (sin su central ni su banco)."""
    if 'carga_p_mw' in d:
        return float(d.get('carga_p_mw') or 0.0), float(d.get('carga_q_mvar') or 0.0)
    return float(d.get('p_mw') or 0.0), float(d.get('q_mvar') or 0.0) + float(d.get('banco_q_mvar') or 0.0)


def _sumar(d: Mapping[str, Any], p: float, q: float) -> dict[str, Any]:
    p0, q0 = demanda_de(d)
    return poner_demanda(d, p0 + p, q0 + q)


def _rama(g: Mapping[str, Any], ident: str) -> dict[str, Any]:
    r = next((r for r in g.get('ramas') or [] if str(r.get('id')) == str(ident)), None)
    if r is None:
        raise EstudioAbiertoError(f'la rama {ident} no está en la red')
    return r


def _aplicar_obra(g: dict[str, Any], o: Obra) -> None:
    nodos = g.setdefault('nodos', {})
    if o.tipo == 'rama':
        rama = dict(o.datos.get('rama') or o.datos)
        for n, d in (o.datos.get('nodos') or {}).items():
            nodos.setdefault(n, dict(d))
        rama.pop('nodos', None)
        if rama.get('desde') not in nodos or rama.get('hasta') not in nodos:
            raise EstudioAbiertoError(f'obra {o.id}: la rama nueva une barras que no están en la red')
        rama.setdefault('id', o.id)
        rama.setdefault('cerrada', True)
        rama['obra'] = o.id
        g.setdefault('ramas', []).append(rama)
    elif o.tipo == 'banco':
        n = str(o.datos['nodo'])
        if n not in nodos:
            raise EstudioAbiertoError(f'obra {o.id}: la barra {n} no está en la red')
        q = float(o.datos['q_mvar'])
        d = nodos[n]
        nodos[n] = {**d, 'banco_q_mvar': float(d.get('banco_q_mvar') or 0.0) + q,
                    'q_mvar': float(d.get('q_mvar') or 0.0) - q}
    elif o.tipo == 'maniobra':
        _rama(g, o.datos['rama'])['cerrada'] = bool(o.datos.get('cerrada', True))
    else:
        r = _rama(g, o.datos['rama'])
        r.update({k: v for k, v in o.datos.items() if k != 'rama'})


def caso_abierto(grafo: Mapping[str, Any], caso: str, *, anio: int | None = None,
                 demanda_calibrada: Mapping[str, tuple[float, float]] | None = None,
                 proyeccion: Mapping[str, Mapping[int, float]] | None = None,
                 cargas_nuevas: Iterable[CargaNueva] = (), obras: Iterable[Obra] = ()) -> CasoAbierto:
    """117:RF-10, RF-11: el grafo del caso ``caso`` (y del año ``anio``) sobre el modelo convertido ``grafo``.

    ``demanda_calibrada``: barra → (P, Q) brutas en MW y Mvar de la calibración. ``proyeccion``: alimentador → año →
    factor sobre la calibrada (031). Con un año, solo entran las cargas nuevas y las obras de ese año o anteriores; un
    alimentador sin el factor de ese año es un error, no un factor 1 callado."""
    if caso not in _ORDEN:
        raise EstudioAbiertoError(f'caso desconocido: «{caso}»; los casos son {", ".join(CASOS)}')
    nivel = _ORDEN[caso]
    g = copy.deepcopy(dict(grafo))
    nodos = g.setdefault('nodos', {})
    ev: dict[str, Any] = {'caso': caso, 'anio': anio, 'huella_modelo': huella(grafo), 'cargas_nuevas': [],
                          'obras': [], 'fuera_del_anio': [], 'demanda': 'leida'}
    if nivel >= 1:
        if demanda_calibrada is None:
            raise EstudioAbiertoError(f'«{caso}» pide la demanda calibrada de cada SED: calibre antes')
        faltan = sorted(set(demanda_calibrada) - set(nodos))
        if faltan:
            raise EstudioAbiertoError(f'la calibración trae barras que no están en la red: {", ".join(faltan[:5])}')
        for n, (p, q) in demanda_calibrada.items():
            nodos[n] = poner_demanda(nodos[n], float(p), float(q))
        ev['demanda'] = 'calibrada'
        if anio is not None and proyeccion is not None:
            sin, factores = [], {}
            for nombre, barras in alimentadores(g).items():
                f = (proyeccion.get(nombre) or {}).get(int(anio))
                if f is None:
                    sin.append(nombre)
                    continue
                factores[nombre] = float(f)
                for n in barras:
                    nodos[n] = escalar_nodo(nodos[n], float(f))
            if sin:
                raise EstudioAbiertoError(f'la proyección no trae el año {anio} de: {", ".join(sorted(sin))}')
            ev['demanda'] = 'proyectada'
            ev['factores'] = factores
    if nivel >= 2:
        for c in sorted(cargas_nuevas, key=lambda c: (c.anio, c.id)):
            if anio is not None and c.anio > anio:
                ev['fuera_del_anio'].append(c.id)
                continue
            if c.nodo not in nodos:
                raise EstudioAbiertoError(f'la carga nueva {c.id} cuelga de la barra {c.nodo}, que no está en la red')
            nodos[c.nodo] = _sumar(nodos[c.nodo], c.p_mw, c.q_mvar)
            ev['cargas_nuevas'].append({'id': c.id, 'nodo': c.nodo, 'anio': c.anio,
                                        'variacion': c.variacion or f'carga {c.id}', 'p_mw': c.p_mw})
    if nivel >= 3:
        for o in sorted(obras, key=lambda o: (o.anio, o.id)):
            if anio is not None and o.anio > anio:
                ev['fuera_del_anio'].append(o.id)
                continue
            _aplicar_obra(g, o)
            ev['obras'].append({'id': o.id, 'anio': o.anio, 'tipo': o.tipo})
    ev['huella_caso'] = huella(g)
    return CasoAbierto(caso, anio, g, ev)

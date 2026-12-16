"""Los sorteos del oráculo con el criterio de DIgSILENT (spec 118, RF-2).

Con la versión 2026-12-09.5 del oráculo, 64 de 295 variantes medidas fueron falsos factibles, y 39 de ellas DIgSILENT las
rechazó por sus sorteos: cumplían en la máxima (cargabilidad del 69 %, tensión mínima de 0,99 p.u.) y DIgSILENT las paraba
con el 0-20 % de sus sorteos buenos. El oráculo y la escalera de DIgSILENT no juzgaban los mismos sorteos:

- los instantes: DIgSILENT usa ``escalera_optima.sorteos`` (``p.sorteos`` instantes de la curva, con reemplazo, con la
  semilla del perfil), y el oráculo una cadena de Markov propia de ``min(p.sorteos, 50)`` instantes;
- la demanda de cada instante: DIgSILENT escala cada alimentador del plan por su propio factor y deja a los demás en su
  máxima (``obras_pf._Sorteo.escalar``); el oráculo escalaba toda la red por la media de los factores;
- la regla: DIgSILENT sortea por etapas (primero ``p.sorteos_etapa``, el resto solo si queda entre ``sorteos_decide_no``
  y ``sorteos_decide_si``) y, con la parada bayesiana del plan, se detiene en cuanto la posterior decide; el oráculo
  contaba todos sus sorteos y comparaba la fracción con ``p.cumplimiento``.

Aquí está la regla de DIgSILENT tal cual (``tools/obras_pf.py``: ``sortear`` y ``por_etapas``), para que el oráculo la
aplique a sus propias medidas, y la demanda de cada sorteo como la escribe DIgSILENT. Puro: no mide nada; quien llama
dice si cada sorteo cumple (``escalera_optima.cumple`` con la medida del oráculo).
"""
from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from .seleccion_bayesiana import Seguimiento

#: 042:RF-87: los de la primera etapa y las fracciones con que ya se decide, los de ``escalera_optima.Parametros``.
ETAPA = 50
DECIDE_SI = 0.98
DECIDE_NO = 0.90


@dataclass(frozen=True)
class CriterioSorteos:
    """118:RF-2: lo que decide en DIgSILENT si los sorteos de una variante cumplen.

    ``bayesiana``: la marca ``parada_bayesiana`` del plan (087:RF-8), que la web pone siempre en la escalera y en la
    confirmación conjunta (``services.py``); sin ella, la regla de antes (025:RF-72)."""

    cumplimiento: float
    etapa: int = ETAPA
    decide_si: float = DECIDE_SI
    decide_no: float = DECIDE_NO
    bayesiana: bool = True

    @classmethod
    def de_parametros(cls, p: Any, *, bayesiana: bool = True) -> CriterioSorteos:
        """El criterio de unos ``escalera_optima.Parametros`` (o lo que tenga sus mismos campos)."""
        return cls(cumplimiento=float(p.cumplimiento), etapa=int(getattr(p, 'sorteos_etapa', ETAPA)),
                   decide_si=float(getattr(p, 'sorteos_decide_si', DECIDE_SI)),
                   decide_no=float(getattr(p, 'sorteos_decide_no', DECIDE_NO)), bayesiana=bool(bayesiana))

    def hace_falta_seguir(self, fraccion: float, medidos: int, total: int) -> bool:
        """042:RF-87: la de ``escalera_optima.hace_falta_seguir``: solo si la primera etapa queda cerca del criterio."""
        return medidos < total and self.decide_no <= fraccion < self.decide_si


def demanda_del_sorteo(sorteo: Mapping[str, Any], alimentadores: Iterable[str]) -> dict[str, float]:
    """118:RF-2: el factor de cada alimentador del plan en ``sorteo``, como lo escribe DIgSILENT.

    ``obras_pf._Sorteo.escalar`` pone ``scale0 × factores.get(f, 1.0)`` en las cargas existentes de cada alimentador del
    plan (el evaluado y los vecinos de sus maniobras); los alimentadores que no están en el plan no se tocan y siguen en
    su máxima, y las cargas nuevas tampoco se escalan. El oráculo escalaba toda la red por la media de los factores de
    todos los alimentadores (``services.py``): un alimentador con su central en flujo inverso (factor negativo) quedaba
    diluido entre los demás y su sobretensión no se veía (NA205, 2026-12-09)."""
    factores = sorteo.get('factores') or {}
    return {str(f): float(factores.get(f, 1.0)) for f in alimentadores}


def factor_de_nodo(nodo: str, alimentador_de: Mapping[str, str], demanda: Mapping[str, float]) -> float:
    """El factor de las cargas existentes de ``nodo``: el de su alimentador si está en el plan; si no, 1 (su máxima)."""
    f = alimentador_de.get(nodo)
    return float(demanda.get(f, 1.0)) if f is not None else 1.0


def juzgar_sorteos(cumple_en: Callable[[int], bool] | Sequence[bool], total: int,
                   criterio: CriterioSorteos) -> dict[str, Any]:
    """118:RF-2: la fracción de sorteos y el veredicto de DIgSILENT, sorteo a sorteo y por etapas.

    Es ``sortear`` y ``por_etapas`` de ``tools/obras_pf.py``: la primera etapa son ``criterio.etapa`` sorteos (todos si
    son menos o si la etapa es 0); con la parada bayesiana se detiene en cuanto la posterior decide (087:RF-8) y la
    fracción es la de lo medido; sin ella, en cuanto los fallos pasan de los que admite ``cumplimiento`` sobre el total
    (025:RF-72). Solo si la primera etapa queda entre ``decide_no`` y ``decide_si`` se mide el resto (042:RF-87).

    ``cumple_en(i)`` dice si el sorteo ``i`` cumple; solo se pide para los sorteos que DIgSILENT mediría, en su orden,
    para que el oráculo también se ahorre los demás. Una lista vale igual. Devuelve ``fraccion``, ``cumple``
    (``fraccion >= cumplimiento``, como ``obras_pf``), ``sorteos_usados``, ``total``, ``parada`` (la de la posterior) y
    ``fallidos`` (los índices de los sorteos que fallaron)."""
    if not callable(cumple_en):
        lista = list(cumple_en)
        cumple_en = lista.__getitem__
    n = int(total)
    if n <= 0:
        # Sin sorteos, DIgSILENT juzga solo la máxima (``fraccion`` None, que no le quita el «cumple»).
        return {'fraccion': None, 'cumple': True, 'sorteos_usados': 0, 'total': 0, 'parada': '', 'fallidos': []}
    c = criterio.cumplimiento
    fallidos: list[int] = []
    ultimo: dict[str, Any] = {}

    def sortear(desde: int, hasta: int, fallos_antes: int = 0) -> float:
        seg = Seguimiento(n, c, bayesiana=criterio.bayesiana, cumplen=desde - fallos_antes, fallan=fallos_antes)
        admite = int((1 - c) * n + 1e-9)
        for i in range(desde, hasta):
            bien = bool(cumple_en(i))
            if not bien:
                fallidos.append(i)
            if seg.anota(bien):
                break
        ultimo.clear()
        ultimo.update(seg.resumen())
        if seg.bayesiana:
            return seg.fraccion()
        fallos = seg.fallan
        if fallos > admite:
            return (n - fallos) / n if hasta == n else seg.cumplen / seg.medidos
        return (hasta - fallos) / hasta

    en_primera = n if not 0 < int(criterio.etapa) < n else int(criterio.etapa)
    fraccion = sortear(0, en_primera)
    decidida = bool(ultimo.get('parada')) if criterio.bayesiana else False
    usados = ultimo.get('sorteos_usados') or en_primera
    if not decidida and criterio.hace_falta_seguir(fraccion, en_primera, n):
        fallos = round((1 - fraccion) * en_primera)
        fraccion = sortear(en_primera, n, fallos)
        usados = ultimo.get('sorteos_usados') or n
    return {'fraccion': fraccion, 'cumple': fraccion >= c, 'sorteos_usados': int(usados), 'total': n,
            'parada': str(ultimo.get('parada') or ''), 'fallidos': fallidos}

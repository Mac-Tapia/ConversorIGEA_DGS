"""Qué equipos compra el plan, de qué tamaño y en qué año, decidido de una vez (107:RF-306, art. 5.9.3).

``mejora_plan`` cambia el plan de uno en uno y solo hacia abajo. El 25-12, en un área real, el plan un 4 % más barato estaba a
cinco cambios a la vez: un transformador mayor, una línea y un banco adelantados, otro banco aplazado y otro que sobraba. Los
dos primeros, solos, encarecen el plan.

Un año solo depende de los equipos que ya están puestos. Con eso el calendario más barato entre todos los que aún no se sabe
que fallan sale por programación dinámica, sin flujos: la inversión y su COyM de cada equipo en cada año, y las pérdidas
estimadas sumando el efecto de cada equipo por separado. Ese calendario se comprueba en la red. El año que falla por falta
de equipos descarta todos los conjuntos contenidos en el mayor que sigue fallando; el que falla por tensión alta, todos los
que llevan los mismos bancos. Se busca otra vez y se acepta solo un plan con todos los años comprobados y menor valor presente
real. Las suposiciones (un equipo menos no arregla lo que falta, un banco más no baja una tensión alta, las pérdidas se suman)
solo pueden dejar sin ver un plan mejor, nunca aceptar uno que no cumple.
"""
from __future__ import annotations

import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np

from ...aplicacion.modulos_estandar import CatalogoObras, cambio_pit
from .mejora_plan import cambiar_de_anio, compras, es_fija, sin_comprar
from .unidad_unica import de_tamano, tamanos

__all__ = ['Consultas', 'mejor_calendario']

#: Conjuntos de equipos por año que caben en memoria: 8 bytes por conjunto y año, dos veces.
MAX_ESTADOS = 2_000_000
#: Los flujos con N-1 de una búsqueda; al llegar se queda con el mejor plan comprobado y lo dice.
MAX_COMPROBACIONES = 600
#: Por debajo de esta parte del valor presente, lo que aún se podría ganar no paga más flujos.
GANANCIA_MINIMA = 1e-3

Estado = tuple[int, ...]
Flujo = tuple['float | None', Sequence[Mapping[str, Any]]]


@dataclass
class Consultas:
    """Lo que la búsqueda pregunta. ``flujos``: pérdidas (MW) y problemas del caso base de varios ``(obras, año)``;
    ``problemas``: lo mismo de uno, con su N-1; ``pesos``: lo que vale en el plan un MW de pérdidas de cada año; ``siguen``: los
    años posteriores con la misma red y no menos demanda, donde lo que falta en un año también falta."""
    inversion: Callable[[Sequence[Any]], float | None]
    valor: Callable[[Sequence[Any]], float | None]
    flujos: Callable[[Sequence[tuple[Sequence[Any], int]]], Sequence[Flujo]]
    problemas: Callable[[Sequence[Any], int], Flujo]
    pesos: Mapping[int, float]
    siguen: Callable[[int], Sequence[int]] = lambda _a: ()


@dataclass
class _Equipo:
    """Un equipo del plan: ``modos[m]`` son sus cambios (con sus celdas) en el tamaño ``m + 1``; el estado 0 es no tenerlo."""
    eid: str
    nombre: str
    modos: list[list[dict[str, Any]]]
    textos: list[str]
    desde: int
    del_plan: bool
    banco: bool = False


def _id(c: Mapping[str, Any]) -> str:
    e = c['elemento']
    return str(e['id'] if isinstance(e, Mapping) else e)


def _equipos(obras: Sequence[Any], anios: Sequence[int], catalogo: CatalogoObras, sobrantes: Sequence[Mapping[str, Any]]
             ) -> list[_Equipo]:
    todos = [(o.anio_entrada, c) for o in obras for c in o.cambios]
    barras = {_id(c): a for a, c in todos if isinstance(c['elemento'], Mapping) and c['elemento'].get('tipo') == 'barra'}
    # Una maniobra sobre un equipo del plan (su toma) lo necesita puesto: ese equipo se queda como está.
    fijos = {_id(c) for _a, c in todos if c.get('accion') != 'alta'}
    out = []
    grupos = [([c, *(x for _b, x in todos if x.get('obra') == _id(c))], True) for _a, c in compras(obras)]
    for cambios, del_plan in [*grupos, *((g, False) for g in sin_comprar(obras, sobrantes))]:
        c = cambios[0]
        e = c['elemento']
        if _id(c) in fijos:
            continue
        nombre = str(e.get('nombre') or _id(c))
        modos, textos = [cambios], [nombre]
        if e['tipo'] in ('trafo2', 'trafo3') and (e.get('sn_hv_mva') or e.get('sn_mva')):
            for m in tamanos(catalogo, [(0, c), (0, c)]):
                modos.append([cambio_pit(catalogo, 'transformador', de_tamano(e, m), modulo=m), *cambios[1:]])
                textos.append(f'{nombre} de {m.sn_mva:g} MVA')
        desde = max([anios[0], *(barras[str(v)] for v in e.values() if isinstance(v, str) and v in barras)])
        out.append(_Equipo(_id(c), nombre, modos, textos, desde, del_plan, e['tipo'] == 'compensacion'))
    # Primero sobran los tamaños mayores y después lo que la escalera no compró.
    while math.prod(len(q.modos) + 1 for q in out) > MAX_ESTADOS:
        mayor = max(out, key=lambda q: len(q.modos))
        if len(mayor.modos) > 1:
            mayor.modos.pop()
            mayor.textos.pop()
        elif (i := next((i for i in range(len(out) - 1, -1, -1) if not out[i].del_plan), None)) is not None:
            out.pop(i)
        else:
            return []
    return out


def _alta(p: Mapping[str, Any]) -> bool:
    return (p.get('magnitud') == 'tension_pu' and p.get('valor') is not None and p.get('limite') is not None
            and p['valor'] > p['limite'])


def _por_falta(problemas: Sequence[Mapping[str, Any]]) -> bool:
    """Si algo falla por falta de equipos: todo menos una tensión alta, que otro equipo no arregla."""
    return any(not _alta(p) for p in problemas)


class _Busqueda:
    def __init__(self, obras: Sequence[Any], anios: Sequence[int], equipos: list[_Equipo], nueva: Callable[[int], Any],
                 q: Consultas) -> None:
        self.anios, self.equipos, self.nueva, self.q = list(anios), equipos, nueva, q
        self.forma = tuple(len(e.modos) + 1 for e in equipos)
        self.fijas = cambiar_de_anio(obras, {e.eid: None for e in equipos}, nueva)
        self.posible = [np.ones(self.forma, dtype=bool) for _ in anios]
        #: Los que fallan por falta de equipos, aparte: de ellos fallan también los menores; de los de tensión alta, no.
        self.falta = [np.zeros(self.forma, dtype=bool) for _ in anios]
        self.cumplen: list[set[Estado]] = [set() for _ in anios]
        self.vistos: dict[tuple[int, Estado], Flujo] = {}
        self.duro = list(range(len(anios)))

    def obras(self, cadena: Sequence[Estado]) -> list[Any]:
        """Las obras del calendario ``cadena`` (el estado de cada año)."""
        out = [o for o in cambiar_de_anio(self.fijas, {}, self.nueva)]
        antes = (0,) * len(self.equipos)
        for a, s in zip(self.anios, cadena):
            cambios = [c for e, x, y in zip(self.equipos, antes, s) if y and not x for c in e.modos[y - 1]]
            if cambios:
                o = next((o for o in out if o.anio_entrada == a and o.retirada is None and not es_fija(o)), None)
                if o is None:
                    out.append(o := self.nueva(a))
                o.cambios = [*o.cambios, *cambios]
            antes = s
        return sorted(out, key=lambda o: o.anio_entrada)

    def _de_un_anio(self, k: int, s: Estado) -> list[Any]:
        return self.obras([(0,) * len(s)] * k + [s] * (len(self.anios) - k))

    def preparar(self, actual: Sequence[Estado]) -> bool:
        """El costo de cada equipo en cada año y sus pérdidas alrededor del plan ``actual``."""
        ci = self.q.inversion(self.fijas)
        if ci is None:
            return False
        self.costo = [np.full((len(e.modos) + 1, len(self.anios)), np.inf) for e in self.equipos]
        for i, e in enumerate(self.equipos):
            self.costo[i][0] = 0.0
            for m in range(1, len(e.modos) + 1):
                s = tuple(m if j == i else 0 for j in range(len(self.equipos)))
                for k, a in enumerate(self.anios):
                    if a >= e.desde and (c := self.q.inversion(self._de_un_anio(k, s))) is not None:
                        self.costo[i][m, k] = c - ci
        vecinos = [(k, tuple(m if j == i else x for j, x in enumerate(s)), i, m) for k, s in enumerate(actual)
                   for i, e in enumerate(self.equipos) for m in range(len(e.modos) + 1)
                   if m != s[i] and (m == 0 or self.anios[k] >= e.desde)]
        pide = [(k, s) for k, s in enumerate(actual)] + [(k, s) for k, s, _i, _m in vecinos]
        hechos = list(self.q.flujos([(self._de_un_anio(k, s), self.anios[k]) for k, s in pide]))
        ref = [mw for mw, _p in hechos[:len(actual)]]
        if any(mw is None for mw in ref):
            return False
        suma = [[np.zeros(n) for n in self.forma] for _ in self.anios]
        for (k, s, i, m), (mw, problemas) in zip(vecinos, hechos[len(actual):]):
            if mw is not None:
                suma[k][i][m] = mw - ref[k]
            if problemas and _por_falta(problemas):
                self.descartar(k, s)
            elif problemas:
                self.posible[k][s] = False
        self.perdidas = []
        for k, a in enumerate(self.anios):
            t = np.full(self.forma, float(ref[k]))
            for i, v in enumerate(suma[k]):
                t += v.reshape([-1 if j == i else 1 for j in range(len(self.forma))])
            self.perdidas.append(t * float(self.q.pesos.get(a, 0.0)))
        return True

    def descartar(self, k: int, s: Estado) -> None:
        caja = tuple(slice(0, x + 1) for x in s)
        for j in [k, *(self.anios.index(a) for a in self.q.siguen(self.anios[k]) if a in self.anios)]:
            # Lo comprobado manda sobre la suposición: si uno menor cumple, solo se quita el que falló.
            if any(all(x <= y for x, y in zip(c, s)) for c in self.cumplen[j]):
                if j == k:
                    self.posible[k][s] = False
            else:
                self.posible[j][caja] = False
                self.falta[j][caja] = True

    def descartar_alta(self, k: int, s: Estado) -> None:
        """Descarta los que llevan los bancos de ``s`` que bastan para pasar del límite alto, sea lo que sea lo demás, si con
        todo lo demás puesto también pasan; y en los años anteriores de la misma red, que tienen menos demanda."""
        def pasa(t: Estado) -> bool:
            return any(_alta(p) for p in self.flujo(k, t)[1])
        self.posible[k][s] = False
        bancos = [i for i, x in enumerate(s) if x and self.equipos[i].banco]
        for i in bancos:
            t = tuple(0 if j == i else x for j, x in enumerate(s))
            if pasa(t):
                s = t
        lleno = tuple(x if e.banco else n - 1 if e.desde <= self.anios[k] else 0 for e, x, n in zip(self.equipos, s, self.forma))
        if not any(s[i] for i in bancos) or not pasa(lleno):
            return
        caja = tuple(slice(x, None) if e.banco else slice(None) for e, x in zip(self.equipos, s))
        for j in [k, *(j for j in range(k) if self.anios[k] in self.q.siguen(self.anios[j]))]:
            if not any(all(y >= x for e, x, y in zip(self.equipos, s, c) if e.banco) for c in self.cumplen[j]):
                self.posible[j][caja] = False

    def flujo(self, k: int, s: Estado) -> Flujo:
        if (k, s) not in self.vistos:
            self.vistos[(k, s)] = r = self.q.problemas(self._de_un_anio(k, s), self.anios[k])
            if not r[1]:
                self.cumplen[k].add(s)
            if r[0] is not None:
                self.perdidas[k][s] = r[0] * float(self.q.pesos.get(self.anios[k], 0.0))
        return self.vistos[(k, s)]

    def cumple(self, k: int, s: Estado) -> bool:
        problemas = self.flujo(k, s)[1]
        if not problemas:
            self.posible[k][s] = True
            return True
        if _por_falta(problemas):
            self.descartar(k, self._crecer(k, s))
        else:
            self.descartar_alta(k, s)
        self.posible[k][s] = False
        return False

    def _crecer(self, k: int, s: Estado) -> Estado:
        """El conjunto mayor que ``s`` que sigue fallando: cada flujo suyo ahorra comprobar todos los que contiene."""
        def falla(t: Estado) -> bool:
            if any(all(x <= y for x, y in zip(c, t)) for c in self.cumplen[k]) or len(self.vistos) >= MAX_COMPROBACIONES:
                return False
            if self.falta[k][t] or not self.posible[k][t]:
                return bool(self.falta[k][t])
            if (problemas := self.flujo(k, t)[1]) and not _por_falta(problemas):
                self.descartar_alta(k, t)
            return _por_falta(problemas)

        def subir(t: Estado, grupo: list[int]) -> Estado:
            if not grupo:
                return t
            mas = tuple(self.forma[i] - 1 if i in grupo else x for i, x in enumerate(t))
            if falla(mas):
                return mas
            if len(grupo) == 1:
                return t
            mitad = len(grupo) // 2
            return subir(subir(t, grupo[:mitad]), grupo[mitad:])
        suben = [i for i, x in enumerate(s) if x < self.forma[i] - 1 and self.equipos[i].desde <= self.anios[k]]
        necesarios = {i for i in suben for c in self.cumplen[k] if c[i] > s[i]}
        return subir(subir(s, [i for i in suben if i not in necesarios]), sorted(necesarios))

    def cuesta(self, cadena: Sequence[Estado]) -> float:
        total, antes = 0.0, (0,) * len(self.equipos)
        for k, s in enumerate(cadena):
            total += float(self.perdidas[k][s]) + sum(float(self.costo[i][y, k]) for i, (x, y) in enumerate(zip(antes, s))
                                                      if y and not x)
            antes = s
        return total

    def mejor(self) -> tuple[float, list[Estado]] | None:
        """El calendario más barato de los que aún no se sabe que fallan, y lo que cuesta."""
        n, ejes = len(self.anios), range(len(self.forma))
        futuro: list[np.ndarray] = [np.empty(0)] * n
        sigue = np.zeros(self.forma)
        for k in range(n - 1, -1, -1):
            futuro[k] = np.where(self.posible[k], self.perdidas[k] + sigue, np.inf)
            sigue = futuro[k].copy()
            for i in ejes:                                   # lo que no está puesto puede entrar en k, en cualquier tamaño
                v = np.moveaxis(sigue, i, 0)
                for m in range(1, v.shape[0]):
                    np.minimum(v[:1], v[m:m + 1] + self.costo[i][m, k], out=v[:1])
        cadena: list[Estado] = []
        s: Estado = (0,) * len(self.forma)
        total = float(sigue[s])
        if not math.isfinite(total):
            return None
        for k in range(n):
            t = futuro[k][tuple(slice(x, x + 1) if x else slice(None) for x in s)].copy()
            for i in ejes:
                if not s[i]:
                    t += self.costo[i][:, k].reshape([-1 if j == i else 1 for j in ejes])
            corte = np.unravel_index(int(np.argmin(t)), t.shape)
            s = tuple(x if x else int(y) for x, y in zip(s, corte))
            cadena.append(s)
        return total, cadena


def _calendario(obras: Sequence[Any], anios: Sequence[int], equipos: Sequence[_Equipo]) -> list[Estado]:
    entra = {_id(c): a for a, c in compras(obras)}
    return [tuple(int(entra.get(e.eid, a + 1) <= a) for e in equipos) for a in anios]


def _cambios(equipos: Sequence[_Equipo], anios: Sequence[int], antes: Sequence[Estado], despues: Sequence[Estado]) -> str:
    def entrada(cadena: Sequence[Estado], i: int) -> tuple[int, int] | None:
        return next(((anios[k], s[i]) for k, s in enumerate(cadena) if s[i]), None)
    out = []
    for i, e in enumerate(equipos):
        x, y = entrada(antes, i), entrada(despues, i)
        if x != y:
            era = f'{x[0]}' if x else 'ninguno'
            out.append(f'sin {e.nombre} ({era})' if y is None else f'{e.textos[y[1] - 1]} en {y[0]}' + (
                f' y no en {era}' if x and x[0] != y[0] else '' if x else ' (no estaba en el plan)'))
    return '; '.join(out)


def mejor_calendario(obras: Sequence[Any], anios: Sequence[int], catalogo: CatalogoObras, nueva: Callable[[int], Any],
                     q: Consultas, sobrantes: Sequence[Mapping[str, Any]] = ()) -> tuple[list[Any], list[str]]:
    """El plan de menor valor presente hallado, con todos los años comprobados, y lo que cambió; sin mejora, el de partida."""
    partida, anios = list(obras), sorted(anios)
    equipos = _equipos(partida, anios, catalogo, sobrantes)
    vp = q.valor(partida)
    if not equipos or vp is None:
        return partida, []
    b = _Busqueda(partida, anios, equipos, nueva, q)
    inicio = _calendario(partida, anios, equipos)
    if not b.preparar(inicio) or not all(b.cumple(k, s) for k, s in enumerate(inicio)):
        return partida, []
    resto, vp0 = vp - b.cuesta(inicio), vp
    mejor, cadena, probadas = partida, inicio, {tuple(inicio)}
    avisos: list[str] = []
    while (r := b.mejor()) is not None and resto + r[0] < vp * (1 - GANANCIA_MINIMA if vp > 0 else 1) and tuple(r[1]) not in probadas:
        if len(b.vistos) >= MAX_COMPROBACIONES:
            avisos.append(f'la búsqueda del calendario de obras paró en {MAX_COMPROBACIONES} comprobaciones: puede quedar un plan '
                          f'hasta {vp - resto - r[0]:,.0f} más barato')
            break
        # El año que descartó el último calendario es el que más descarta de los siguientes.
        if (mal := next((k for k in b.duro if not b.cumple(k, r[1][k])), None)) is not None:
            b.duro.remove(mal)
            b.duro.insert(0, mal)
            continue
        probadas.add(tuple(r[1]))
        otras = b.obras(r[1])
        if (v := q.valor(otras)) is not None and v < vp - 1.0:
            mejor, cadena, vp = otras, r[1], v
    if mejor is not partida:
        avisos.insert(0, f'calendario de obras: {_cambios(equipos, anios, inicio, cadena)}. Todos los años cumplen y el valor '
                         f'presente del plan baja de {vp0:,.0f} a {vp:,.0f}')
    return mejor, avisos

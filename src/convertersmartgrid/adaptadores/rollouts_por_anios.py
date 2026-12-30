"""Los episodios de entrenamiento por años, con las obras aprobadas que entran tarde (spec 114, RF-142 y RF-143).

Por qué. La 114 T64 (2026-12-08) dejó aprendida la distribución del retraso de las obras aprobadas (la supervisión del
PIT de todas las distribuidoras, RF-130, RF-131) y la guardaba con el candidato, pero los episodios con que MASAC y
MAPPO-GAT aprenden en la GPU seguían jugando la red de un solo año sin ninguna obra aprobada: el retraso solo lo veían
sus pruebas. Aquí está lo que les faltaba para jugarlo al entrenar:

- ``leer_anios_pide``: el ``--anios-pide`` del paquete (los años del episodio, el año base, el factor de demanda de cada
  alimentador por año y las obras aprobadas con su año), validado; un año sin factor o una aprobada sin su elemento se
  dicen, no se suponen.
- ``distribucion_de``: la distribución que dejó ``dataset_regulatorio.retraso_del_paquete``; sin dataset, ``None`` y
  las aprobadas entran en su año (RF-130).
- ``entorno_por_anios`` (MASAC, RF-142): el ``EntornoAnios`` de la red con sus aprobadas y el retraso sorteado con la
  semilla de cada episodio; tiene las dimensiones del entorno de un año, así que el mismo actor entrena en él.
- ``PlanosPorAnio`` (MAPPO-GAT, RF-143): MAPPO-GAT no tiene entorno por años (su ``EntornoObras`` es la red de un año);
  cada episodio juega un año del periodo elegido con la semilla, con la demanda de ese año y las aprobadas que, con el
  retraso sorteado, ya entraron; lo que entró se da por hecho y no se vuelve a ofrecer ni a cobrar.

Nada de esto escribe en DIgSILENT ni en la red de entrada: las redes de cada episodio son copias.
"""
from __future__ import annotations

import copy
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from itertools import pairwise
from pathlib import Path
from typing import Any

import numpy as np

from .coordinacion_agentes import grafo_del_anio
from .madrl_anios import EntornoAnios, FactoresPorAnio
from .madrl_obras import (
    Accion,
    EntornoObras,
    EntornoPlano,
    Lagrange,
    ParametrosObras,
    aplicar,
    con_automaticos,
)
from .masac_entorno import OBRAS_DE_ALIMENTADOR

#: La forma del ``anios_pide.json`` del paquete.
ESQUEMA = 'csg-anios-pide-v1'
#: La semilla propia del sorteo de MAPPO-GAT, separada de la de PPO (como 114130 en ``EntornoAnios``).
_SAL_SORTEO = 114143


class RolloutsError(ValueError):
    """Un ``--anios-pide`` o unas aprobadas con las que no se puede entrenar por años, con el porqué."""


@dataclass(frozen=True)
class AniosPide:
    """Lo que el entrenamiento por años necesita: años, año base, factores y aprobadas."""

    anios: tuple[int, ...]
    anio_base: int
    factores: dict[str, dict[int, float]]
    vinculantes: tuple[dict[str, Any], ...] = ()
    avisos: tuple[str, ...] = field(default=())


def leer_anios_pide(origen: Path | str | Mapping[str, Any]) -> AniosPide:
    """114:RF-142, RF-143: el ``--anios-pide`` (fichero o su contenido), comprobado.

    ``anios`` crecientes y sin repetir; ``anio_base`` (por defecto el primero) no posterior al primero; ``factores``
    alimentador → {año: factor}; ``vinculantes`` cada una con ``anio``, ``tipo`` y ``elemento`` (y ``agente`` si se sabe).
    Una aprobada que no es una obra de alimentador de la escalera es un error, como en ``EntornoAnios`` (RF-130)."""
    if isinstance(origen, Mapping):
        d = dict(origen)
    else:
        try:
            d = json.loads(Path(origen).read_text(encoding='utf-8'))
        except (OSError, json.JSONDecodeError) as exc:
            raise RolloutsError(f'no se puede leer el --anios-pide: {exc}') from exc
    if d.get('schema') not in (None, ESQUEMA):
        raise RolloutsError(f'el --anios-pide es de otro esquema ({d.get("schema")}); se espera {ESQUEMA}')
    try:
        anios = tuple(int(a) for a in d['anios'])
    except (KeyError, TypeError, ValueError) as exc:
        raise RolloutsError('el --anios-pide no trae «anios» como lista de años') from exc
    if not anios or any(b <= a for a, b in pairwise(anios)):
        raise RolloutsError(f'los años del episodio tienen que ser crecientes y sin repetir: {list(anios)}')
    base = int(d.get('anio_base') or anios[0])
    if base > anios[0]:
        raise RolloutsError(f'el año base {base} es posterior al primer año {anios[0]}')
    try:
        factores = {str(c): {int(a): float(f) for a, f in por.items()} for c, por in (d.get('factores') or {}).items()}
    except (AttributeError, TypeError, ValueError) as exc:
        raise RolloutsError('«factores» tiene que ser alimentador → {año: factor}') from exc
    vinculantes, avisos = [], []
    for i, v in enumerate(d.get('vinculantes') or ()):
        faltan = [k for k in ('anio', 'tipo', 'elemento') if v.get(k) in (None, '')]
        if faltan:
            raise RolloutsError(f'la obra aprobada {i + 1} no trae {", ".join(faltan)}')
        if str(v['tipo']) not in OBRAS_DE_ALIMENTADOR:
            raise RolloutsError(f'la obra aprobada {i + 1} es «{v["tipo"]}», que no es una obra de la escalera '
                                f'({", ".join(sorted(OBRAS_DE_ALIMENTADOR))})')
        if int(v['anio']) > anios[-1]:
            avisos.append(f'la obra aprobada {v["tipo"]} {v["elemento"]} entra en {v["anio"]}, después del último año '
                          f'del episodio ({anios[-1]}): no juega')
            continue
        vinculantes.append({k: v[k] for k in ('anio', 'agente', 'tipo', 'elemento', 'modulos') if k in v})
    sin_factor = [a for a in anios if a > base and not any(a in por for por in factores.values())]
    if sin_factor:
        avisos.append(f'ningún alimentador trae factor de demanda para {", ".join(map(str, sin_factor))}: esos años '
                      'juegan con la demanda del año base')
    return AniosPide(anios, base, factores, tuple(vinculantes), tuple(avisos))


def distribucion_de(retraso: Mapping[str, Any] | None):
    """La ``DistribucionRetraso`` de lo que dejó ``retraso_del_paquete`` (RF-131); ``None`` si el paquete no la trajo."""
    from ..dominio.retraso_obras import DistribucionRetraso

    if not retraso or not retraso.get('usado'):
        return None
    return DistribucionRetraso.de_dict(retraso['distribucion'])


def _con_agente(huecos: Mapping[str, Sequence[Any]], v: Mapping[str, Any]) -> dict[str, Any]:
    """La aprobada con el agente que tiene esa obra en su escalera, si no lo trae: el paquete nombra la obra por su
    elemento; el agente lo pone la red. Un elemento que ningún agente ofrece se deja así y ``EntornoAnios`` lo dice."""
    if v.get('agente'):
        return dict(v)
    for agente, lista in huecos.items():
        if any(x is not None and (x.tipo, x.elemento) == (v['tipo'], v['elemento']) for x in lista):
            return {**v, 'agente': agente}
    return {**v, 'agente': ''}


def entorno_por_anios(grafo: Mapping[str, Any], p: Any, datos: AniosPide, retraso: Any = None,
                      **opciones: Any) -> EntornoAnios:
    """114:RF-142: el entorno por años de MASAC, con las aprobadas que entran con el retraso sorteado por episodio."""
    sin = EntornoAnios(grafo, p, list(datos.anios), anio_base=datos.anio_base, factores=datos.factores, **opciones)
    vinculantes = [_con_agente(sin.entorno.huecos, v) for v in datos.vinculantes]
    if not vinculantes:
        sin.retraso = retraso
        return sin
    return EntornoAnios(grafo, p, list(datos.anios), anio_base=datos.anio_base, factores=datos.factores,
                        vinculantes=vinculantes, retraso=retraso, **opciones)


def resumen_masac(entorno: EntornoAnios, datos: AniosPide) -> dict[str, Any]:
    """Lo que el resultado y el manifiesto de MASAC dicen del entrenamiento por años (RF-142)."""
    return {'anios': list(datos.anios), 'anio_base': datos.anio_base, 'vinculantes': len(datos.vinculantes),
            'con_retraso_sorteado': entorno.retraso is not None, **dict(entorno.cuenta_retraso),
            'avisos': list(datos.avisos)}


class _ObrasConAprobadas(EntornoObras):
    """La red de un año con las aprobadas que ya entraron, dadas por hechas: no se ofrecen ni se cobran otra vez, y los
    módulos de banco cuentan para su tope (114:RF-100), como ``EntornoAnios._marcar_heredadas`` en MASAC."""

    def __init__(self, *args: Any, aprobadas: Sequence[tuple[str, Accion, int]] = (), **kw: Any) -> None:
        self._aprobadas = list(aprobadas)
        super().__init__(*args, **kw)

    def reiniciar(self) -> None:
        super().reiniciar()
        for agente, accion, modulos in getattr(self, '_aprobadas', ()):
            lista = self.acciones.get(agente) or []
            for i, x in enumerate(lista):
                if (x.tipo, x.elemento) != (accion.tipo, accion.elemento):
                    continue
                if x.tipo == 'banco':
                    self.modulos[agente][x.elemento] = self.modulos[agente].get(x.elemento, 0) + int(modulos)
                    if self.modulos[agente][x.elemento] >= self.p.max_bancos:
                        self.hechas[agente].add(i)
                else:
                    self.hechas[agente].add(i)


class PlanosPorAnio:
    """114:RF-143: la interfaz de ``EntornoPlano`` para MAPPO-GAT; cada ``reiniciar`` sortea con la semilla el año del
    episodio y el año de entrada de cada aprobada (su año más el retraso), y juega la red de ese año con las que ya
    entraron. Las redes de cada combinación se forman una vez y se guardan; todas comparten los multiplicadores de
    Lagrange (074:RF-27), como el entorno por años de MASAC."""

    def __init__(self, grafo: Mapping[str, Any], parametros: ParametrosObras, datos: AniosPide, retraso: Any = None,
                 *, semilla: int, zonas: Mapping[str, Sequence[str]], factor_valle: float | None = None,
                 por_fases: bool = False) -> None:
        grafo = con_automaticos(grafo)                                  # 114:RF-161: de la red leída, no de la del año
        self.original, self.p, self.datos, self.retraso = grafo, parametros, datos, retraso
        self.zonas = {a: list(n) for a, n in zonas.items()}
        self.factor_valle, self.por_fases = factor_valle, bool(por_fases)
        self.semilla = int(semilla)
        self.lagrange = Lagrange()
        self._demanda = FactoresPorAnio(datos.factores, datos.anio_base)
        base = EntornoObras(grafo, self.zonas, parametros, factor_valle=factor_valle, por_fases=self.por_fases)
        self.aprobadas: list[tuple[int, str, Accion, int]] = []
        faltan = []
        for v in datos.vinculantes:
            hallada = next(((a, x) for a, lista in base.acciones.items() for x in lista
                            if (x.tipo, x.elemento) == (v['tipo'], v['elemento'])), None)
            if hallada is None:
                faltan.append(f'{v["tipo"]} {v["elemento"]}')
                continue
            self.aprobadas.append((int(v['anio']), hallada[0], hallada[1], max(int(v.get('modulos') or 1), 1)))
        if faltan:
            # RF-130: una aprobada que el entorno no ofrece no se inventa ni se salta en silencio.
            raise RolloutsError('obras aprobadas que el entorno de MAPPO-GAT no ofrece: ' + '; '.join(faltan))
        self._planos: dict[tuple[int, frozenset[int]], EntornoPlano] = {}
        self._episodio = 0
        self.cuenta = {'episodios': 0, 'con_retraso': 0, 'obras_tarde': 0,
                       'por_anio': {str(a): 0 for a in datos.anios}}
        self.anio_actual = datos.anios[0]
        # Antes del primer ``reiniciar``, la red del primer año sin aprobadas (la de partida).
        self.actual = self._plano(datos.anios[0], frozenset())

    def _plano(self, anio: int, dentro: frozenset[int]) -> EntornoPlano:
        clave = (anio, dentro)
        if clave not in self._planos:
            g = grafo_del_anio(self.original, self._demanda, anio - self.datos.anio_base)
            hechas = []
            for i in sorted(dentro):
                _a, agente, accion, modulos = self.aprobadas[i]
                for _ in range(modulos if accion.tipo == 'banco' else 1):
                    aplicar(g, accion, self.p)
                if accion.tipo == 'banco':
                    # Como ``madrl_anios.heredar``: el banco aprobado es de la red; en valle no baja con la demanda.
                    nodo = g['nodos'][accion.elemento]
                    q = float(accion.q_mvar if accion.q_mvar is not None else self.p.banco_mvar) * modulos
                    nodo['banco_q_mvar'] = float(nodo.get('banco_q_mvar') or 0.0) + q
                hechas.append((agente, accion, modulos))
            e = _ObrasConAprobadas(g, self.zonas, self.p, lagrange=self.lagrange, factor_valle=self.factor_valle,
                                   por_fases=self.por_fases, aprobadas=hechas)
            self._planos[clave] = EntornoPlano(e)
        return self._planos[clave]

    def reiniciar(self):
        rng = np.random.default_rng([self.semilla, self._episodio, _SAL_SORTEO])
        self._episodio += 1
        anio = int(self.datos.anios[int(rng.integers(len(self.datos.anios)))])
        dentro, tarde = set(), 0
        for i, (a_plan, *_r) in enumerate(self.aprobadas):
            entrada = a_plan + (int(self.retraso.sortear(rng)) if self.retraso is not None else 0)
            if entrada <= anio:
                dentro.add(i)
            elif a_plan <= anio:
                tarde += 1                       # tocaba estar en servicio y el retraso la dejó fuera
        self.cuenta['episodios'] += 1
        self.cuenta['con_retraso'] += int(tarde > 0)
        self.cuenta['obras_tarde'] += tarde
        self.cuenta['por_anio'][str(anio)] += 1
        self.anio_actual = anio
        self.actual = self._plano(anio, frozenset(dentro))
        return self.actual.reiniciar()

    def resumen(self) -> dict[str, Any]:
        """Lo que el resultado y el manifiesto de MAPPO-GAT dicen del entrenamiento por años (RF-143)."""
        return {'anios': list(self.datos.anios), 'anio_base': self.datos.anio_base,
                'vinculantes': len(self.aprobadas), 'con_retraso_sorteado': self.retraso is not None,
                'redes_formadas': len(self._planos), **copy.deepcopy(self.cuenta), 'avisos': list(self.datos.avisos)}

    def __getattr__(self, nombre: str):
        if nombre in ('actual', '_planos', 'datos', 'aprobadas'):
            raise AttributeError(nombre)
        return getattr(self.actual, nombre)


__all__ = ('ESQUEMA', 'AniosPide', 'PlanosPorAnio', 'RolloutsError', 'distribucion_de', 'entorno_por_anios',
           'leer_anios_pide', 'resumen_masac')

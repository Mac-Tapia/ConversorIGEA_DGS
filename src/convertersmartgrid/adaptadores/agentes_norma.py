"""Los parámetros de los agentes de obras con la norma y el catálogo del entregable (114:RF-73, RF-74).

El 2026-12-03 el usuario pidió que los MADRL «conozcan su propia normativa y metodología». Hasta aquí MAPPO-GAT y MASAC
medían con los límites del perfil (``estudios``) y costeaban con un banco y un km de terna sueltos
(``presentacion/web/agente_sombra.costos_de_red``). Aquí los límites salen de ``limites_por_nivel`` (la NTCSE, el
factor de utilización en AT y MAT), las obras de los módulos estándar del catálogo vigente y su costo del mismo cálculo
del PIT, en valor presente con la tasa y el horizonte de la metodología. Lo que la norma no da (la cargabilidad de MT)
se queda del perfil y se avisa: nunca un valor del código.

Enganche para el integrador (``presentacion/web/agente_sombra.parametros_de_red``): construir ``base`` como hoy y pasarla
por :func:`parametros_obras_de_la_norma` cuando el espacio tiene registro y catálogo; sin ellos, sigue la de hoy.
"""
from __future__ import annotations

from dataclasses import replace
from typing import Any

from collections.abc import Mapping

from ..aplicacion.costos_fuentes import TablaCostos
from ..aplicacion.modulos_estandar import (CatalogoObras, ModuloFueraDeCatalogo, catalogo_desde_perfil,
                                           costo_en_valor_presente)
from ..dominio.metodologia_entregables import Metodologia, coym_pct_de, limites_por_nivel
from .madrl_obras import ParametrosObras

__all__ = ['parametros_obras_de_la_norma', 'parametros_obras_del_perfil']


def parametros_obras_de_la_norma(base: ParametrosObras, met: Metodologia, kv: float, catalogo: CatalogoObras,
                                 registro: Any, *, ser: bool = False, coym_pct: float | None = None,
                                 ubicacion: str = '', cantidad_banco: float = 1.0) -> tuple[ParametrosObras, list[str]]:
    """``base`` con los límites de la norma en ``kv``, los módulos del catálogo y su costo en valor presente.

    - El banco cuesta lo que su módulo (``cantidad_banco`` unidades) y la terna, su módulo por km: los dos con
      :func:`modulos_estandar.costo_en_valor_presente`, el mismo cálculo de la inversión del PIT. Una clase sin módulo
      no se ofrece (el entorno la rechaza: ``madrl_obras.aplicar``).
    - El COyM, si no se da, el de la metodología (``coym_pct_de``: un porcentaje, o el del cuadro por ``ubicacion`` y
      nivel de tensión); sin él, el costo es la inversión sin COyM y se avisa.
    - Los límites, de ``limites_por_nivel``; los que la norma no da se quedan los de ``base`` y se avisan.
    """
    avisos: list[str] = []
    cambios: dict[str, Any] = {}
    lim = limites_por_nivel(registro, kv, ser=ser, fecha=met.fecha)
    if coym_pct is None:
        coym_pct = coym_pct_de(met, ubicacion, lim.nivel or '')
        if coym_pct is None:
            avisos.append(f'coym: la metodología de {met.entregable} no da el porcentaje'
                          + (f' de {ubicacion} en {lim.nivel}' if ubicacion else '') + '; costo sin COyM')
    for campo in ('tension_min_pu', 'tension_max_pu', 'cargabilidad_max_pct'):
        v = getattr(lim, campo)
        if v is None:
            avisos.append(f'{campo}: la norma no lo da en {kv:g} kV; se queda el del perfil ({getattr(base, campo):g})')
        else:
            cambios[campo] = float(v)
    for tipo, campo, cantidad in (('banco', 'costo_banco', cantidad_banco), ('terna', 'costo_terna_km', 1.0)):
        try:
            c = costo_en_valor_presente(catalogo, tipo, cantidad, met, coym_pct)
        except ModuloFueraDeCatalogo as exc:
            avisos.append(f'{tipo}: {exc}')
            if campo == 'costo_terna_km':
                cambios[campo] = None
            continue
        cambios[campo] = float(c['valor_presente'] if c['valor_presente'] is not None else c['inversion'])
        if c['valor_presente'] is None:
            avisos.append(f'{tipo}: sin tasa u horizonte en la metodología de {met.entregable}: costo sin valor presente')
    citas = tuple(sorted(set(lim.fuentes()) | set(met.citas(('tasa_actualizacion', 'horizonte_alternativas_anios',
                                                              'coym', 'fuente_costos')))))
    return replace(base, modulos=catalogo.pares(), entregable=met.entregable, citas=citas, **cambios), avisos


def parametros_obras_del_perfil(base: ParametrosObras, met: Metodologia, kv: float, perfil: Mapping[str, Any],
                                tablas: Mapping[str, TablaCostos], registro: Any, **kw: Any
                                ) -> tuple[ParametrosObras, list[str]]:
    """Lo mismo con el catálogo que declara el perfil del espacio para el entregable de ``met`` (``pit.modulos_obra`` o
    ``escalera.modulos_obra``): la entrada del enganche de ``agente_sombra.parametros_de_red``. Las clases que el perfil
    declara y su tabla no trae se avisan, y el agente no las ofrece."""
    catalogo = catalogo_desde_perfil(perfil, tablas, met.entregable)
    p, avisos = parametros_obras_de_la_norma(base, met, kv, catalogo, registro, **kw)
    return p, list(catalogo.avisos) + avisos

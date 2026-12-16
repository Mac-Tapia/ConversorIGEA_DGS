"""Dónde deja cada módulo sus casos y escenarios en un proyecto existente de DIgSILENT (118:RF-25).

Por qué. El usuario (2026-12-15): «esos módulos (corto plazo, PIDE, largo plazo, PIT, VAD, VNR) trabajan en proyectos
existentes de DIgSILENT en su carpeta según el módulo y el tipo de estudio, y sus casos». Medido en la rev. 2e4334ad6:
el PIDE, el plan de largo plazo y el corto plazo por años escribían todos en «Study Cases/PIDE/Año NN», y cada corrida
borraba los casos del mismo nombre que había dejado otra: un largo plazo pisaba al PIDE, y un caso del operador que se
llamara igual se borraba sin preguntar.

La regla es una sola y sin DIgSILENT: (módulo, tipo, año, estudio) → la carpeta de los casos y la de los escenarios, y
la marca con que el conversor reconoce lo suyo. La usan ``tools/pide_pf.py`` y ``tools/pit_pf.py``; la web la usa al
armar sus planes.

Decisión del corto plazo por años. La cadena del PIDE es: corto plazo años 01–04, PIDE 05–08 sobre el 04 y, desde el 09,
largo plazo (traspaso del 10-12). Los años del corto plazo SON los primeros del horizonte del PIDE, y los proyectos
reales ya tienen «PIDE/Año 00» a «Año 04» hechos por el corto plazo; por eso el corto plazo por años se queda en
«PIDE/Año NN» con la misma marca que el PIDE: el PIDE reutiliza esos años (los encadena) en vez de borrarlos y
copiarlos otra vez. El largo plazo va aparte, en «Largo plazo/Año NN», porque es otro entregable (072:RF-29 a RF-37) y
no debe tocar los casos del PIDE.

Los casos del corto plazo de cada sistema («Caso base», «Sin proyecto», «Cargas nuevas», «Con proyecto») se quedan en
la raíz de «Study Cases», donde ya los tienen los proyectos reales: esta regla no los mueve.

Lo que no lleva la marca del conversor es del operador: no se borra ni se renombra; quien lo encuentra se para y lo
dice (``reutilizacion``).
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

__all__ = ['CarpetaEstudio', 'MODULOS', 'carpeta_estudio', 'carpeta_proyectos_pit', 'marca_del_caso',
           'reutilizacion', 'tipo_del_plan_pide']

#: Módulo → tipo → (raíz de la carpeta, prefijo de la marca). ``None`` como raíz: la raíz de «Study Cases».
#: VAD y VNR no crean casos hoy (calculan con el motor abierto y la línea del PIDE); su carpeta queda fijada aquí para
#: que el día que lo hagan no caigan en la del PIDE.
MODULOS: dict[str, dict[str, tuple[str | None, str]]] = {
    'corto_plazo': {'casos': (None, 'corto_plazo'), 'por_anios': ('PIDE', 'pide')},
    'pide': {'pide': ('PIDE', 'pide')},
    'largo_plazo': {'largo_plazo': ('Largo plazo', 'largo_plazo')},
    'pit': {'por_anios': ('PIT', 'pit')},
    'vad': {'por_anios': ('VAD', 'vad')},
    'vnr': {'por_anios': ('VNR', 'vnr')},
}


@dataclass(frozen=True)
class CarpetaEstudio:
    """Las carpetas de un año de un estudio: la de sus casos (bajo «Study Cases») y la de sus escenarios (bajo
    «Operation Scenarios»), como partes de una ruta; vacías, la raíz."""

    modulo: str
    tipo: str
    casos: tuple[str, ...]
    escenarios: tuple[str, ...]
    prefijo_marca: str

    @property
    def ruta_casos(self) -> str:
        return '/'.join(self.casos)

    @property
    def ruta_escenarios(self) -> str:
        return '/'.join(self.escenarios)


def _tipo(modulo: str, tipo: str | None) -> tuple[str, str | None, str]:
    if modulo not in MODULOS:
        raise ValueError(f'módulo de estudio desconocido {modulo!r}; los del conversor son {sorted(MODULOS)}')
    tipos = MODULOS[modulo]
    tipo = tipo or next(iter(tipos))
    if tipo not in tipos:
        raise ValueError(f'el módulo {modulo!r} no tiene el tipo de estudio {tipo!r}; tiene {sorted(tipos)}')
    raiz, prefijo = tipos[tipo]
    return tipo, raiz, prefijo


def carpeta_estudio(modulo: str, tipo: str | None = None, anio: int | None = None,
                    estudio_id: str | None = None) -> CarpetaEstudio:
    """118:RF-25: la carpeta de casos y la de escenarios de ``modulo``/``tipo`` en el año ``anio`` (relativo, «Año NN»).

    ``estudio_id`` (el PIDE anual, 072:RF-23) va entre la raíz y el año: cada estudio anual en la suya. Sin año, la
    carpeta del estudio entera (para comprobar si ya existe). Los casos y los escenarios llevan la misma ruta, así el
    operador encuentra el escenario de cada caso al lado."""
    tipo, raiz, prefijo = _tipo(modulo, tipo)
    if raiz is None:
        partes: tuple[str, ...] = ()
    else:
        partes = (raiz, *([str(estudio_id)] if estudio_id else []),
                  *([f'Año {int(anio):02d}'] if anio is not None else []))
    return CarpetaEstudio(modulo, tipo, partes, partes, prefijo)


def marca_del_caso(modulo: str, tipo: str | None, anio: int, rol: str) -> str:
    """El rol con que el conversor marca el caso (o el escenario) de ``rol`` en el año ``anio`` (``casos_pf._marcar``).

    El PIDE y el corto plazo por años comparten «pide_NN_rol» (la que ya llevan los proyectos reales, 030:RF-8): son
    la misma cadena de años. El largo plazo lleva la suya, así un caso suyo nunca pasa por uno del PIDE."""
    _t, _r, prefijo = _tipo(modulo, tipo)
    return f'{prefijo}_{int(anio):02d}_{rol}'


def tipo_del_plan_pide(plan: Mapping[str, Any]) -> tuple[str, str]:
    """(módulo, tipo) del plan de ``tools/pide_pf.py``: ``tipo_estudio`` (o ``plazo``) si lo trae; si no, con
    ``corto_plazo`` es el corto plazo por años (030:RF-16, 030:RF-26) y, sin nada, el PIDE, como hasta ahora."""
    tipo = str(plan.get('tipo_estudio') or plan.get('plazo') or '').strip()
    if tipo == 'largo_plazo':
        return 'largo_plazo', 'largo_plazo'
    if tipo == 'corto_plazo' or (not tipo and plan.get('corto_plazo')):
        return 'corto_plazo', 'por_anios'
    if tipo in ('', 'pide'):
        return 'pide', 'pide'
    raise ValueError(f'tipo de estudio desconocido en el plan del PIDE: {tipo!r} (pide, largo_plazo o corto_plazo)')


def reutilizacion(marca_encontrada: str | None, esperada: str, *, existe: bool) -> str:
    """Qué hacer con el caso o escenario del mismo nombre en la carpeta del estudio (118:RF-25).

    * ``'crear'``: no hay ninguno.
    * ``'reutilizar'``: lo dejó el conversor para este mismo estudio y año (su marca es ``esperada``): no se rehace
      ni se duplica.
    * ``'del_operador'``: sin la marca, o con la de otro papel (una copia que hizo el operador de un caso marcado): es
      suyo; no se borra ni se renombra, y quien llama se para y lo dice.

    Antes se borraba todo lo que se llamara igual (``Delete`` en ``pide_pf.py`` y ``pit_pf.py``): un «Sin proyecto»
    hecho a mano en «PIDE/Año 04» desaparecía sin aviso, y ``Delete`` no se deshace en una etapa."""
    if not existe:
        return 'crear'
    return 'reutilizar' if marca_encontrada == esperada else 'del_operador'


def carpeta_proyectos_pit(perfil: Mapping[str, Any] | None, area: str | None = None) -> str | None:
    """La carpeta de DIgSILENT de los proyectos del PIT según el perfil, o ``None`` si no la declara (118:RF-25).

    Había dos claves para lo mismo: ``pit.digsilent.carpeta`` (``pit/motores.py``, con su variante por área en
    ``pit.digsilent.areas.<área>.carpeta``) y ``pit.carpeta_digsilent`` (``pit/obras_pfd.py``). Manda la primera, que
    vive junto al proyecto y los casos del área; la segunda se lee como alias para no romper los perfiles que ya la
    tienen. Sin ninguna, ``None``: quien llama decide (la regla de la empresa o pedirla), aquí no se supone nombre."""
    pit = dict((perfil or {}).get('pit') or {})
    digsilent = dict(pit.get('digsilent') or {})
    por_area = ((digsilent.get('areas') or {}).get(area) or {}) if area else {}
    for valor in (por_area.get('carpeta'), digsilent.get('carpeta'), pit.get('carpeta_digsilent')):
        texto = str(valor or '').strip()
        if texto:
            return texto
    return None

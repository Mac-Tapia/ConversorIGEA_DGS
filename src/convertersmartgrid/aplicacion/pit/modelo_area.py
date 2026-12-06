"""El modelo oficial de DIgSILENT de cada Área de Demanda como base del PIT (114:RF-88 a RF-90).

Por qué. El 2026-12-03 el usuario pidió que el PIT revise «los PIT vigentes ya hechos que se tienen descargados» y
aclaró que lo que debe conocer son los modelos ``.pfd`` por Área de Demanda: «en esos modelos de DIgSILENT está modelado
el sistema de transmisión». El expediente del PIT 2025–2029 del AD08 trae la base de Osinergmin
(«BD PI 25-29 SEIN-GRT - AD08.pfd») y la modificación 2026 la suya («AD08_MPIT25-29_v2024.pfd»); en ellos cada barra de
MT de una SET tiene su carga concentrada (``ElmLod``) y cada año sus casos (``2026_D`` … ``2034_D`` y ``2026_P`` …
``2034_P``, más «RED INICIAL»).

Lo que hace este módulo, sin DIgSILENT:

- :func:`registrar_modelo`: guarda el ``.pfd`` en las fuentes de la empresa del espacio (``fuentes_empresa``, clase
  ``pfd``) con su huella y un periodo ``pit:<periodo>:<área>``: reemplazable por periodo, como el SICODI o el VAD; la
  nueva del mismo periodo y área pasa a vigente y la anterior se conserva;
- :func:`modelo_vigente`: el modelo oficial vigente de un área y un periodo;
- :func:`casos_por_anio`: de los nombres de los casos de estudio del proyecto, el de cada año y escenario;
- :func:`plan_de_cargas`: lo que la sonda de DIgSILENT (``tools/pit_modelo_area_pf.py``) escribe en cada caso: la P y
  la Q de cada carga concentrada desde el F-100 (``adaptadores/pit/demanda_f100``), con su traza a la celda.

La importación del ``.pfd`` la hace el arnés que ya existe (``pf_arnes``, 004:RF-81 y RF-118, una copia en la carpeta de
pruebas que se borra al terminar); la lectura real de sus barras, cargas, transformadores y casos queda como tarea
[DIgSILENT] de la 114.
"""
from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from .. import fuentes_empresa
from ...dominio.pit import PitError

__all__ = ['ESCENARIOS', 'casos_por_anio', 'modelo_vigente', 'periodo_del_modelo', 'plan_de_cargas', 'registrar_modelo']

#: Los escenarios de los casos por año del modelo oficial: ``D`` y ``P`` (en el AD08, «2026_D», «2026_P»).
ESCENARIOS = ('D', 'P')
_CASO = re.compile(r'^\s*(\d{4})\s*[_\- ]\s*([A-Za-z]+)\s*$')
_INICIAL = re.compile(r'red\s*inicial', re.I)


def periodo_del_modelo(periodo: str, area: str) -> str:
    """La clave de periodo con que se registra el modelo de un área: ``pit:<periodo>:<área>``."""
    periodo, area = str(periodo).strip(), str(area).strip()
    if not periodo or not area:
        raise PitError('el modelo del área se registra con su periodo y su Área de Demanda')
    return f'pit:{periodo}:{area}'


def registrar_modelo(raiz: Path | str, ruta_pfd: Path | str, *, periodo: str, area: str,
                     nombre: str = '') -> fuentes_empresa.Fuente:
    """Registra el ``.pfd`` oficial del área como fuente ``pfd`` del espacio, con su huella (114:RF-88)."""
    ruta_pfd = Path(ruta_pfd)
    if ruta_pfd.suffix.lower() != '.pfd':
        raise PitError(f'{ruta_pfd.name} no es un .pfd de DIgSILENT')
    return fuentes_empresa.registrar(raiz, 'pfd', ruta_pfd, nombre=nombre or ruta_pfd.name,
                                     periodo=periodo_del_modelo(periodo, area))


def modelo_vigente(raiz: Path | str, *, periodo: str, area: str) -> fuentes_empresa.Fuente | None:
    """El modelo oficial vigente del área y el periodo, o ``None`` si no se registró."""
    return fuentes_empresa.vigente(raiz, 'pfd', periodo_del_modelo(periodo, area))


def casos_por_anio(nombres: Iterable[str]) -> dict[str, Any]:
    """De los casos del proyecto: ``{'inicial': nombre|None, 'anios': {anio: {escenario: nombre}}, 'otros': [...]}``
    (114:RF-89). Un caso que no es de un año ni el inicial queda en ``otros``: no se adivina su año."""
    out: dict[str, Any] = {'inicial': None, 'anios': {}, 'otros': []}
    for n in nombres:
        n = str(n)
        m = _CASO.match(n)
        if m:
            out['anios'].setdefault(int(m.group(1)), {})[m.group(2).upper()] = n
        elif _INICIAL.search(n):
            out['inicial'] = n
        else:
            out['otros'].append(n)
    out['anios'] = dict(sorted(out['anios'].items()))
    return out


def plan_de_cargas(cargas: Any, casos: Mapping[str, Any], *, escenario: str, proyecto: str,
                   carga_de_barra: Mapping[str, str] | None = None) -> dict[str, Any]:
    """El plan de la sonda: por cada año con caso del ``escenario``, la P y la Q de cada carga concentrada desde el F-100
    (``demanda_f100.CargasF100``), con la traza de cada una (114:RF-90). ``carga_de_barra`` (barra → nombre de la
    ``ElmLod``) lo da la lectura del modelo; sin él, la sonda busca la carga conectada a la barra."""
    if escenario not in ESCENARIOS:
        raise PitError(f'escenario {escenario!r}: los del modelo son {", ".join(ESCENARIOS)}')
    anios_casos = casos.get('anios') or {}
    plan: dict[str, Any] = {'proyecto': proyecto, 'escenario': escenario, 'formato': cargas.codigo,
                            'libro': cargas.libro, 'sha256': cargas.sha256, 'casos': {}, 'sin_caso': []}
    for anio, por_barra in cargas.por_anio.items():
        caso = (anios_casos.get(int(anio)) or {}).get(escenario)
        if caso is None:
            plan['sin_caso'].append(int(anio))
            continue
        plan['casos'][int(anio)] = {
            'caso': caso,
            'cargas': [{'barra': b, 'carga': (carga_de_barra or {}).get(b), 'p_mw': p, 'q_mvar': q,
                        'traza': cargas.traza.get(b, {}).get(anio, [])} for b, (p, q) in por_barra.items()]}
    return plan

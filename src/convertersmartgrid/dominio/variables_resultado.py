"""Los resultados del flujo con la variable y la unidad del catálogo de DIgSILENT (115:RF-8).

La web, el plano y los informes nombraban cada resultado a su manera («V mín.», «Carga máx.», «Cargabilidad por tramo»)
y con su unidad escrita a mano; DIgSILENT los llama ``m:u``, ``c:loading`` o ``m:Psum`` (CommonResultVariables_LoadFlow
y el TechRef de cada clase). Aquí cada resultado que se muestra lleva su variable, tomada del catálogo
(``recursos/pf_catalogo.json``), y la unidad en que se enseña, con el factor desde la del catálogo: el catálogo da MW y
kA, y la web enseña kW y A. Si el catálogo deja de traer una variable o cambia su unidad, falla aquí y no en la pantalla.

``frontend/src/shared/variablesResultado.ts`` lleva lo mismo para la web; la prueba de la 115 comprueba que coinciden.
"""
from __future__ import annotations

import re
from functools import lru_cache
from typing import Any

from . import catalogo_pf

#: Clave de la web → (nombre, clase del catálogo cuyas variables de resultado la definen, variable, unidad en la web).
#: Las pérdidas son ``c:Ploss`` de cada rama; las de un alimentador, su suma.
VARIABLES = (
    ('tension', 'Tensión', 'ElmTerm', 'm:u', 'p.u.'),
    ('corriente', 'Corriente', 'ElmLne', 'm:I:bus1', 'A'),
    ('cargabilidad', 'Cargabilidad', 'ElmLne', 'c:loading', '%'),
    ('potencia_activa', 'Potencia activa', 'ElmLod', 'm:Psum:bus1', 'kW'),
    ('potencia_reactiva', 'Potencia reactiva', 'ElmLod', 'm:Qsum:bus1', 'kvar'),
    ('perdidas', 'Pérdidas', 'ElmLne', 'c:Ploss', 'kW'),
)
#: De la unidad del catálogo a la de la web.
FACTORES = {('p.u.', 'p.u.'): 1.0, ('%', '%'): 1.0, ('MW', 'kW'): 1000.0, ('Mvar', 'kvar'): 1000.0, ('kA', 'A'): 1000.0}


def unidad_en_el_catalogo(clase: str, variable: str) -> str:
    """La unidad que da el catálogo a ``variable`` de ``clase``: el primer término de su descripción.

    Una entrada puede agrupar varias variables («m:Psum:bus1 / m:Qsum:bus1» → «MW/Mvar …»): cada una toma la unidad de
    su posición. ``KeyError`` si el catálogo no la tiene.
    """
    for clave, texto in catalogo_pf.resultados(clase).items():
        partes = [p.strip() for p in clave.split(' / ')]
        if variable in partes:
            unidades = re.split(r'[\s,=]', texto.strip(), maxsplit=1)[0].split('/')
            return unidades[partes.index(variable)] if len(unidades) == len(partes) else unidades[0]
    raise KeyError(f'El catálogo de DIgSILENT no trae la variable {variable} de {clase}')


@lru_cache(maxsize=1)
def variables() -> dict[str, dict[str, Any]]:
    """Clave → nombre, variable, unidad en la web, unidad y clase del catálogo y factor entre las dos."""
    salida = {}
    for clave, nombre, clase, variable, unidad in VARIABLES:
        de_catalogo = unidad_en_el_catalogo(clase, variable)
        if (de_catalogo, unidad) not in FACTORES:
            raise ValueError(f'{variable}: el catálogo la da en {de_catalogo} y la web la enseña en {unidad}, '
                             'sin factor entre las dos')
        salida[clave] = {'nombre': nombre, 'variable': variable, 'unidad': unidad, 'clase': clase,
                         'unidad_catalogo': de_catalogo, 'factor': FACTORES[(de_catalogo, unidad)]}
    return salida


def etiqueta(clave: str, nombre: str | None = None) -> str:
    """«Tensión (p.u.)»: el nombre (o ``nombre``, para «Tensión mínima») con la unidad del catálogo."""
    v = variables()[clave]
    return f"{nombre or v['nombre']} ({v['unidad']})"

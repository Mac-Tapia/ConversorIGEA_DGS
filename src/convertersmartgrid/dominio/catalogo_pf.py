"""Las clases de DIgSILENT que usa el conversor, según su manual (115:RF-1).

Lee ``recursos/pf_catalogo.json``, que genera ``tools/catalogo_pf.py`` a partir de la documentación de PowerFactory
(DGS_Documentation, TechRef y UserManual). El 2026-12-03 la actualización de Pisco por diferencias tenía las clases que
recorre un alimentador y los atributos que cuentan como cambio escritos a mano en dos sitios que no coincidían; desde
aquí el conversor, el actualizador, la verificación, el motor abierto y la web toman la misma lista. No depende de
DIgSILENT.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

#: Lo que puede ser un atributo: dato de la red (cambia la topología o la impedancia), de operación (lo que cambia un
#: caso o un escenario, UserManual §15), de identidad, de geografía o del gráfico.
NATURALEZAS = ('red', 'operacion', 'identidad', 'geografia', 'grafico')
RECURSO = Path(__file__).resolve().parents[1] / 'recursos' / 'pf_catalogo.json'


@lru_cache(maxsize=1)
def catalogo() -> dict[str, Any]:
    """El catálogo entero, leído una vez."""
    return json.loads(RECURSO.read_text(encoding='utf-8'))


def clase(nombre: str) -> dict[str, Any]:
    """La ficha de una clase; ``KeyError`` con el nombre si el catálogo no la tiene."""
    try:
        return catalogo()['clases'][nombre]
    except KeyError:
        raise KeyError(f'La clase {nombre} no está en el catálogo de DIgSILENT del conversor') from None


def clases() -> tuple[str, ...]:
    return tuple(catalogo()['clases'])


def clases_del_alimentador() -> tuple[str, ...]:
    """Las clases por las que pasa un alimentador desde su cabecera, en su orden (022:RF-104), la barra al final."""
    cs = catalogo()['clases']
    return tuple(sorted((c for c, v in cs.items() if 'recorre_alimentador' in v),
                        key=lambda c: cs[c]['recorre_alimentador']))


def clases_conectadas() -> tuple[str, ...]:
    """Las del alimentador que se conectan a una barra (todas menos la barra)."""
    return tuple(c for c in clases_del_alimentador() if clase(c)['rol'] != 'barra')


def renombrables() -> tuple[str, ...]:
    """Las clases que cambian de nombre sin copiarse al actualizar por diferencias, en su orden (022:RF-121): la red,
    la subestación, su barra y la fuente de la barra."""
    cs = catalogo()['clases']
    return tuple(sorted((c for c, v in cs.items() if 'renombra' in v), key=lambda c: cs[c]['renombra']))


def por_nombre() -> dict[str, tuple[str, ...]]:
    """Clase → atributos de la red base que cuentan como cambio al actualizar por diferencias (022:RF-100)."""
    return {c: tuple(v['compara']) for c, v in catalogo()['clases'].items() if 'compara' in v}


def con_tipo() -> dict[str, str]:
    """Clase → clase de su tipo, para las que se compara el nombre del tipo."""
    return {c: v['tipo'] for c, v in catalogo()['clases'].items() if v.get('compara_tipo') and v.get('tipo')}


def atributos(nombre: str, naturaleza: str | None = None) -> tuple[str, ...]:
    """Los atributos que el DGS escribe de la clase, o solo los de una ``naturaleza``."""
    if naturaleza is not None and naturaleza not in NATURALEZAS:
        raise ValueError(f'naturaleza {naturaleza!r}: debe ser una de {NATURALEZAS}')
    return tuple(a for a, d in clase(nombre)['atributos'].items() if naturaleza is None or d['naturaleza'] == naturaleza)


def atributos_de_operacion(nombre: str) -> frozenset[str]:
    """Los atributos de operación de la clase (UserManual §15)."""
    return frozenset(atributos(nombre, 'operacion'))


def comparados_de_operacion(nombre: str) -> frozenset[str]:
    """De lo que se compara al actualizar, lo que es operación y no red: la P y la Q de una carga (022:RF-104)."""
    return frozenset(por_nombre().get(nombre, ())) & atributos_de_operacion(nombre)


def unidad(nombre: str, atributo: str) -> str | None:
    return clase(nombre)['atributos'][atributo]['unidad']


def resultados(nombre: str) -> dict[str, str]:
    """Las variables de resultado del flujo de la clase (TechRef), con su unidad y significado."""
    return dict(clase(nombre).get('resultados') or {})


def resultados_comunes() -> dict[str, str]:
    """Las variables comunes de resultado del flujo (CommonResultVariables_LoadFlow)."""
    return dict(catalogo()['resultados_comunes']['variables'])


def nombres_para_el_operador() -> dict[str, tuple[str, str, bool]]:
    """Clase → (singular, plural, femenino), en el orden en que se dicen al operador (022:RF-105)."""
    return {c: (v[0], v[1], bool(v[2])) for c, v in (catalogo().get('nombres_operador') or {}).items()}


def regla(clave: str) -> dict[str, Any]:
    """Una regla del modelo de datos del manual (``MD01_red_en_carpeta_network_data``…), con su referencia."""
    return catalogo()['reglas_modelo'][clave]

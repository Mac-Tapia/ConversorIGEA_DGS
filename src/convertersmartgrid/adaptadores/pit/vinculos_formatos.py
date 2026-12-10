"""Las celdas que salen de otro formato (art. 30.2 y Gráfico 2 de la RCD 217-2013-OS/CD), resueltas sobre lo llenado
(107:RF-128).

Por qué (revisión de la 107 T79, 2026-12-08): el 30.2 pide que los formatos estén «vinculados» según el Gráfico 2, y
``libros.vinculos_entre_libros`` ya escribía la fórmula de un vínculo, pero nadie se los pasaba: el armado llamaba con
una lista vacía y cada libro salía con valores sueltos. Las plantillas oficiales no traen ninguna fórmula entre hojas
(se leyeron con Excel en copias), así que el vínculo no se copia de la plantilla: lo declara el mapeador de cada formato
en la celda derivada (``origen``: el formato, la ``clave`` o los valores de la fila de origen, su campo y el factor de
unidades) y aquí se busca la celda de origen entre lo llenado.

Un vínculo solo se escribe si el origen dice lo mismo que la celda (con la tolerancia del redondeo del 29.2 y su
factor): una fórmula que cambiara el valor calculado sería otro número en el libro que en el expediente. Lo que no se
puede vincular (origen sin llenar, fila que no aparece, valores que no coinciden) se nombra con su causa en
``sin_vinculo`` y la celda conserva su valor.
"""
from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

from ...dominio.registro_normativo import RegistroNormativo
from .libros import libros_de_la_entrega

__all__ = ['vinculos_del_expediente']

_INDICE = re.compile(r'\[\d+\]$')


def _normal(v: Any) -> Any:
    """Un valor de clave comparable: «2027», 2027 y 2027.0 son el mismo año."""
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)) and float(v).is_integer():
        return int(v)
    texto = str(v).strip() if v is not None else None
    if texto and texto.lstrip('-').isdigit():
        return int(texto)
    return texto


def _hoja(celda: Mapping[str, Any]) -> str:
    return str(celda.get('celda') or '').rsplit('!', 1)[0]


def _celdas(entrega: Mapping[str, Any]) -> list[dict[str, Any]]:
    vistas: set[int] = set()
    salida = []
    for c in [*(entrega.get('celdas') or ()), *(c for r in (entrega.get('resultados') or {}).values()
                                              for c in r.get('celdas') or ())]:
        if id(c) not in vistas:
            vistas.add(id(c))
            salida.append(c)
    return salida


def _campo(c: Mapping[str, Any]) -> str:
    """El campo de la celda; el de una serie en columnas, con su año («potencia_mw[3]»), como en su ``id``."""
    m = _INDICE.search(str(c.get('id') or ''))
    return f'{c.get("campo")}{m.group(0)}' if m else str(c.get('campo'))


def _filas(celdas: list[dict[str, Any]]) -> dict[str, list[dict[str, dict[str, Any]]]]:
    """Por formato, sus renglones (hoja, bloque y fila) con sus celdas por campo."""
    por: dict[tuple[str, str, str, Any], dict[str, dict[str, Any]]] = {}
    for c in celdas:
        if c.get('fila') in (0, 'cabecera'):
            continue
        clave = (str(c.get('cuadro')), _hoja(c), str(c.get('bloque')), c.get('fila'))
        por.setdefault(clave, {})[_campo(c)] = c
    salida: dict[str, list[dict[str, dict[str, Any]]]] = {}
    for (cuadro, *_), fila in por.items():
        salida.setdefault(cuadro, []).append(fila)
    return salida


def _coincide(fila: Mapping[str, Mapping[str, Any]], origen: Mapping[str, Any]) -> bool:
    if 'clave' in origen:
        clave = next((c.get('clave') for c in fila.values() if c.get('clave')), None)
        if not clave or any(_normal(clave.get(k)) != _normal(v) for k, v in origen['clave'].items()):
            return False
    for campo, v in (origen.get('fila_con') or {}).items():
        if campo not in fila or _normal(fila[campo].get('valor')) != _normal(v):
            return False
    return True


def _numero(v: Any) -> float | None:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def vinculos_del_expediente(entrega: Mapping[str, Any], registro: RegistroNormativo, fecha: str | None = None
                            ) -> dict[str, list[dict[str, Any]]]:
    """Los vínculos del Gráfico 2 entre las celdas llenadas de la entrega (plan y Estudio de Tarifas): ``vinculos``
    (``celda`` ← ``origen``, con su ``factor`` si no es 1), listos para ``libros.escribir_libros``, y ``sin_vinculo``
    (la celda, su origen declarado y la causa). La traza de cada celda vinculada lo dice."""
    llenados = {f['codigo'] for l in libros_de_la_entrega(registro, entrega, fecha) for f in l['formatos']
                if f['estado'] == 'llenado'}
    celdas = _celdas(entrega)
    filas = _filas(celdas)
    vinculos: list[dict[str, Any]] = []
    sin: list[dict[str, Any]] = []
    for c in celdas:
        origen = c.get('origen')
        if not origen or c.get('valor') is None:
            continue
        formato = str(origen['formato'])
        campo = str(origen['campo'])
        factor = float(origen.get('factor') or 1)
        nota = {'celda': c['celda'], 'origen': {k: v for k, v in origen.items()}}
        if origen.get('opcional') and formato not in llenados:
            continue  # 107:RF-130: sin el formato de origen, la celda opcional no tiene de dónde salir
        if formato not in llenados or str(c.get('cuadro')) not in llenados:
            sin.append({**nota, 'causa': f'{formato if formato not in llenados else c.get("cuadro")} no está llenado'})
            continue
        candidatas = [f for f in filas.get(formato, ()) if campo in f and _coincide(f, origen)]
        suma = bool(origen.get('suma'))
        if not candidatas and origen.get('opcional'):
            # 107:RF-130: un elemento que el formato de origen no lista (una obra existente en el F-305 no está entre
            # las altas del F-206) no tiene de dónde salir: no es un vínculo roto.
            continue
        if not candidatas or (len(candidatas) != 1 and not suma):
            sin.append({**nota, 'causa': f'{formato}: {len(candidatas)} filas de origen para la clave declarada'})
            continue
        fuentes = [f[campo] for f in candidatas]
        a = _numero(c.get('valor'))
        valores = [_numero(f.get('valor')) for f in fuentes]
        if a is None or any(v is None for v in valores):
            sin.append({**nota, 'causa': f'{", ".join(f["celda"] for f in fuentes)} no tiene un número'})
            continue
        b = sum(valores)  # type: ignore[arg-type]
        nd = origen.get('redondeo')
        esperado = round(b * factor, int(nd)) if nd is not None else b * factor
        tolerancia = (1e-9 * max(1.0, abs(a)) if nd is not None
                      else 0.0051 * max(1.0, abs(factor)) * len(fuentes) + 1e-9 * max(abs(a), abs(esperado)))
        refs = [f['celda'] for f in fuentes]
        if abs(a - esperado) > tolerancia:
            sin.append({**nota, 'causa': f'{" + ".join(refs)} dice {b:g} (× {factor:g} = {esperado:g}) y la celda '
                                         f'{a:g}: no se vincula lo que no coincide'})
            continue
        v: dict[str, Any] = {'celda': c['celda'], 'origen': refs[0] if len(refs) == 1 and not suma else refs}
        if factor != 1:
            v['factor'] = factor
        if nd is not None:
            v['redondeo'] = int(nd)
        vinculos.append(v)
        # La celda vale lo que dará su fórmula: con un factor (doce meses, GWh a MWh) el redondeo del origen puede
        # mover el último decimal, y el expediente y el libro tienen que decir lo mismo.
        if factor != 1 or len(refs) > 1:
            c['valor'] = esperado if nd is not None else round(esperado, 6)
        c['traza'] = {**c.get('traza', {}), 'vinculo': ' + '.join(refs) + (f' × {factor:g}' if factor != 1 else '')
                      + (f', redondeado a {nd} decimales' if nd is not None else '') + ' (art. 30.2, Gráfico 2)'}
    return {'vinculos': vinculos, 'sin_vinculo': sin}

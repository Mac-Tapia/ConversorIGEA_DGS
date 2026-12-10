"""«Tasas» del F-100: la tasa de crecimiento de cada sistema y año desde la proyección de la 031 (spec 107, RF-237).

Por qué. En la modificación 2025 del área de referencia, «Tasas» lleva por sistema eléctrico y nivel de tensión el
factor de crecimiento de cada año: los primeros salen por fórmula del modelo elegido del F-107 y los demás se escriben
(1,0344 hasta 2030 y 1,0179 después). Copiarlos del periodo anterior presentaba una tasa que nadie decidió para el
periodo nuevo. Aquí salen de la proyección por sistema de la 031 (``tabla_n1.json``, 031:RF-39): la energía de cada año
sobre la del anterior. Esa proyección ya lleva la tasa manual que el operador fijó a un alimentador o a un cliente
(031:RF-31 a RF-42), así que «Tasas» la respeta sin repetir la regla. Lo que la proyección no trae (el nivel AT, un
sistema sin año medido completo, un año fuera del horizonte) queda vacío con su motivo.
"""
from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from ...dominio.pit import PitError
from . import formatos_plantilla as fp

#: El fichero de la 031 con la proyección por sistema (``proyeccion_anual.ARCHIVO_TABLA_N1``).
TABLA_N1 = 'tabla_n1.json'


def leer_por_sistema(ruta: Path | str) -> list[dict[str, Any]]:
    """La proyección por sistema de la 031: el ``tabla_n1.json`` o la carpeta de la proyección que lo contiene."""
    p = Path(ruta)
    if p.is_dir():
        p = p / TABLA_N1
    try:
        datos = json.loads(p.read_text(encoding='utf-8'))
    except (OSError, json.JSONDecodeError) as exc:
        raise PitError(f'{p.name}: no se lee la proyección por sistema de la 031 ({exc})') from exc
    por = datos.get('por_sistema') if isinstance(datos, Mapping) else None
    if not isinstance(por, list):
        raise PitError(f'{p.name}: no trae «por_sistema» (la proyección de la 031 por sistema)')
    return por


def tasas_por_sistema(por_sistema: list[Mapping[str, Any]]) -> dict[str, dict[int, float]]:
    """Por sistema (código y nombre normalizados), la tasa de cada año calendario: su energía sobre la del anterior."""
    salida: dict[str, dict[int, float]] = {}
    for s in por_sistema:
        energia = {int(v['anio_calendario']): float(v['mwh']) for v in (s.get('anios') or {}).values()
                   if v and v.get('mwh') is not None}
        tasas = {a: energia[a] / energia[a - 1] for a in sorted(energia) if a - 1 in energia and energia[a - 1] > 0}
        for clave in (s.get('codigo'), s.get('nombre')):
            if clave:
                salida[fp.normal(str(clave)).replace(' ', '')] = tasas
    return salida


def tasas(entorno: Mapping[str, Any] | None = None) -> fp.ProductorHoja:
    """107:RF-237: el productor de «Tasas». Solo escribe las celdas de entrada de la sección «tasas de crecimiento»."""
    entorno = entorno if entorno is not None else {}

    def producir(wb: Any, h: fp.Hoja, clas: fp.Clasificacion, delta: int
                 ) -> tuple[dict[tuple[int, int], Any], dict[str, str]]:
        from .recalculo import Libro
        libro = Libro.de_openpyxl(wb)
        alto, ancho = libro.dim.get(h.nombre, (0, 0))
        celdas: dict[tuple[int, int], Any] = {}
        def texto(r: int, c: int) -> str:
            v = libro.valor(h.nombre, r, c)
            return fp.normal(v) if isinstance(v, str) else ''
        def es_titulo(r: int) -> bool:
            """El título de una sección: texto en las primeras columnas y ningún número ni fórmula después."""
            rotulos = [texto(r, c) for c in range(1, 4) if texto(r, c)]
            resto = [libro.valor(h.nombre, r, c) for c in range(4, ancho + 1)]
            return bool(rotulos) and not any('sistema' in t for t in rotulos) and all(v in (None, '') for v in resto)
        # Las secciones de la hoja (tasas, pérdidas equivalentes, ventas…): de su título al título siguiente.
        titulos = [r for r in range(1, alto + 1) if es_titulo(r)]
        secciones = [(' '.join(texto(r, c) for c in range(1, 4) if texto(r, c)), r,
                      titulos[i + 1] if i + 1 < len(titulos) else alto + 1) for i, r in enumerate(titulos)]
        tasas_sec = next(((i, f) for t, i, f in secciones if 'tasas de crecimiento' in t), None)
        if tasas_sec is None:
            return {}, ['la hoja no tiene la sección «tasas de crecimiento»']
        inicio, fin = tasas_sec
        anio_de = {c: int(libro.valor(h.nombre, r, c)) for r in range(inicio, min(fin, inicio + 3))
                   for c in range(1, ancho + 1) if fp.es_anio(libro.valor(h.nombre, r, c))}
        sin: dict[int, set[str]] = {}

        def nivel_de(r: int) -> tuple[list[str], str]:
            etiquetas = [str(e) for e in h.etiquetas.get(r, ()) if isinstance(e, str) and e.strip()]
            return etiquetas, next((k for e in etiquetas if (k := fp.normal(e).replace(' ', '')) in
                                    ('at', 'mt+bt', 'mt', 'bt')), '')
        # Fuera de las tasas, lo que la norma fija: en AT no hay pérdidas (num. 8.1.3, 107:RF-84), así que su factor
        # de pérdidas equivalentes es 1. Lo demás de esas secciones (las ventas en AT) no lo da ninguna fuente.
        for titulo, i, f in secciones:
            if (i, f) == (inicio, fin):
                continue
            for c, filas_c in h.celdas.items():
                for r in filas_c:
                    if not i < r < f:
                        continue
                    etiquetas, nivel = nivel_de(r)
                    if 'perdidas' in titulo and nivel == 'at':
                        celdas[(r, c)] = 1.0
                    else:
                        sin.setdefault(c, set()).add(f'«{titulo}» {" ".join(etiquetas)} (ninguna fuente la da)')
        ruta = (entorno.get('fuentes') or {}).get('proyeccion')
        cols = sorted({c for c in h.celdas if any(inicio < r < fin for r in h.celdas[c])})
        por: dict[str, dict[int, float]] | None = None
        falta = None
        if not ruta:
            falta = (entorno.get('motivos') or {}).get('proyeccion') or 'falta la proyección de la 031 en el espacio'
        else:
            try:
                por = tasas_por_sistema(leer_por_sistema(ruta))
            except PitError as exc:
                falta = str(exc)
        for c in cols:
            for r in sorted(x for x in h.celdas[c] if inicio < x < fin):
                etiquetas, nivel = nivel_de(r)
                if por is None:
                    sin.setdefault(c, set()).add(str(falta))
                    continue
                sistema = next((por[k] for e in etiquetas if (k := fp.normal(e).replace(' ', '')) in por), None)
                anio = anio_de.get(c)
                if nivel == 'at':
                    sin.setdefault(c, set()).add('AT (la 031 proyecta lo que entra en media tensión)')
                elif sistema is None:
                    sin.setdefault(c, set()).add(f'{etiquetas[0] if etiquetas else f"fila {r}"} (sin proyección)')
                elif anio is not None and anio in sistema:
                    celdas[(r, c)] = round(sistema[anio], 6)
                else:
                    sin.setdefault(c, set()).add(f'{anio} fuera del horizonte de la proyección')
        motivos = {}
        for c, que in sin.items():
            lista = sorted(que)
            motivos[fp.letra(c)] = f'sin valor: {"; ".join(lista[:4])}{"…" if len(lista) > 4 else ""}'
        return celdas, motivos
    return producir

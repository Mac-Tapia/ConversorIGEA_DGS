"""Las variables explicativas del F-104 calculadas desde los libros del INEI (spec 107, RF-336 a RF-338).

El Área de Demanda no coincide con un departamento. El PBI, la población y el IPC del área son el promedio de los
departamentos que la forman, ponderado por la energía que el área vende en cada uno **ese mismo año**; la tarifa real es la
facturación entre las ventas, llevada a la base del IPC. Comprobado el 2026-12-27 con un F-100 publicado: 2023 y 2024
salen iguales en las tres variables.

- El PBI y la población se leen de los libros que publica el INEI, reconocidos por su contenido: el nombre del fichero
  cambia en cada actualización.
- Las ventas por departamento, la facturación y el IPC de cada ciudad los declara la empresa en un JSON con su fuente.
- Un año al que le falte un dato queda vacío con su motivo: nunca se usan los pesos de otro año.
"""
from __future__ import annotations

import json
import re
from collections.abc import Iterable, Mapping
from html import unescape
from pathlib import Path
from typing import Any
from urllib.parse import urljoin

from ...dominio.pit import PitError
from .formatos_plantilla import normal

ESQUEMA = 'pit_exogenas_area_v1'
#: Páginas del INEI donde están los libros, con lo que dice el título de cada enlace.
PAGINAS_INEI = {
    'pbi': ('https://m.inei.gob.pe/estadisticas/indice-tematico/producto-bruto-interno-por-departamentos-9089/',
            ('producto bruto interno', 'segun departamentos')),
    'poblacion': ('https://m.inei.gob.pe/estadisticas/indice-tematico/poblacion-y-vivienda/',
                  ('poblacion estimada', 'segun departamento')),
}
_ANIO = re.compile(r'^\s*((?:19|20)\d\d)\s*(?:\.0)?\s*([A-Za-z]/?)?\s*$')
_ENLACE = re.compile(r'<a\b[^>]*href="([^"]+\.xlsx?)"[^>]*>(.*?)</a>', re.IGNORECASE | re.DOTALL)


def enlace_del_libro(html: str, pagina: str, palabras: Iterable[str]) -> str:
    """La dirección del libro cuyo título lleva todas las ``palabras``."""
    for ruta, titulo in _ENLACE.findall(html):
        texto = normal(' '.join(unescape(re.sub(r'<[^>]+>', ' ', titulo)).split()))
        if all(p in texto for p in palabras):
            return urljoin(pagina, ruta)
    raise PitError(f'{pagina}: ningún libro lleva en su título «{" / ".join(palabras)}»')


def _hojas(ruta: Path | str) -> list[tuple[str, list[list[Any]]]]:
    from ...aplicacion.demanda_medida import abrir_libro, iterar_filas_de_hoja
    libro = abrir_libro(Path(ruta))
    return [(h, [list(f) for f in iterar_filas_de_hoja(libro, h)]) for h in libro.sheet_names]


def _anios(fila: list[Any]) -> dict[int, tuple[int, str]]:
    """Columna → (año, marca del INEI: «P/» preliminar, «E/» estimado)."""
    salida = {}
    for c, v in enumerate(fila):
        m = _ANIO.match(str(v)) if v not in (None, '') else None
        if m:
            salida[c] = (int(m.group(1)), (m.group(2) or '').upper())
    return salida


def _es_numero(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _tabla(filas: list[list[Any]], cabecera: int, col: int, salida: dict[str, dict[int, tuple[float, str]]]) -> None:
    columnas = _anios(filas[cabecera])
    for fila in filas[cabecera + 1:]:
        nombre = normal(fila[col]) if len(fila) > col and isinstance(fila[col], str) else ''
        for c, (anio, marca) in columnas.items():
            if nombre and c < len(fila) and _es_numero(fila[c]):
                salida.setdefault(nombre, {})[anio] = (float(fila[c]), marca)


def _cabecera(filas: list[list[Any]], rotulo: str) -> tuple[int, int] | None:
    return next(((r, c) for r, f in enumerate(filas[:20]) for c, v in enumerate(f)
                 if isinstance(v, str) and normal(v).startswith(rotulo) and _anios(f)), None)


def leer_pbi(ruta: Path | str) -> dict[str, dict[int, tuple[float, str]]]:
    """Departamento → año → (miles de soles constantes, marca). La hoja es la de valores constantes en miles de soles: el
    mismo libro trae la participación, la variación y los valores corrientes."""
    for _nombre, filas in _hojas(ruta):
        titulo = normal(' '.join(str(v) for f in filas[:6] for v in f if isinstance(v, str)))
        lugar = _cabecera(filas, 'departamento')
        if lugar and 'constantes' in titulo and 'miles de soles' in titulo:
            salida: dict[str, dict[int, tuple[float, str]]] = {}
            _tabla(filas, *lugar, salida)
            return salida
    raise PitError(f'{Path(ruta).name}: no trae el PBI por departamento en miles de soles constantes')


def leer_poblacion(ruta: Path | str) -> dict[str, dict[int, tuple[float, str]]]:
    """Departamento → año → (habitantes, marca). El año encabeza tres columnas y la primera es el total."""
    salida: dict[str, dict[int, tuple[float, str]]] = {}
    for _nombre, filas in _hojas(ruta):
        lugar = _cabecera(filas, 'departamento')
        if lugar:
            r = lugar[0]
            abajo = filas[r + 1] if r + 1 < len(filas) else []
            if any(normal(abajo[c] if c < len(abajo) else '') != 'total' for c in _anios(filas[r])):
                continue
            _tabla(filas, *lugar, salida)
    if not salida:
        raise PitError(f'{Path(ruta).name}: no trae la población total por departamento')
    return salida


def leer_declaracion(ruta: Path | str) -> dict[str, Any]:
    d = json.loads(Path(ruta).read_text(encoding='utf-8-sig'))
    if d.get('esquema') != ESQUEMA:
        raise PitError(f'{Path(ruta).name}: el esquema debe ser «{ESQUEMA}»')
    if not d.get('departamentos'):
        raise PitError(f'{Path(ruta).name}: faltan los departamentos del área')
    for que in ('ventas', *(('ipc', 'facturacion') if d.get('facturacion_miles') else ())):
        if not (d.get('fuentes') or {}).get(que):
            raise PitError(f'{Path(ruta).name}: falta decir la fuente de «{que}»')
    return d


def _del_anio(serie: Mapping[str, Any] | None, anio: int) -> float | None:
    v = (serie or {}).get(str(anio))
    return float(v) if _es_numero(v) else None


def calcular(pbi: Mapping[str, Mapping[int, tuple[float, str]]], poblacion: Mapping[str, Mapping[int, tuple[float, str]]],
             declaracion: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Una fila por año con ventas declaradas: ``pbi`` (millones de soles), ``poblacion``, ``ipc``, ``tarifa`` (céntimos por
    kWh de la base del IPC), los ``pesos``, lo ``preliminar`` y los ``motivos`` de lo que falta."""
    deps = declaracion['departamentos']
    for d in deps:
        for que, tabla in (('PBI', pbi), ('población', poblacion)):
            if normal(d) not in tabla:
                raise PitError(f'«{d}» no está en el libro de {que} del INEI')
    salida = []
    for anio in sorted({int(a) for d in deps.values() for a in d.get('ventas_mwh') or {}}):
        ventas = {d: _del_anio(x.get('ventas_mwh'), anio) for d, x in deps.items()}
        fila: dict[str, Any] = {'anio': anio, 'pesos': {}, 'preliminar': [], 'motivos': {}, 'pbi': None, 'poblacion': None,
                                'ipc': None, 'tarifa': None}
        salida.append(fila)
        sin = [d for d, v in ventas.items() if v is None or v < 0]
        total = sum(v for v in ventas.values() if v)
        if sin or not total:
            motivo = f'sin ventas de {anio} en {", ".join(sin) or "el área"}: no hay con qué ponderar'
            fila['motivos'] = dict.fromkeys(('pbi', 'poblacion', 'tarifa'), motivo)
            continue
        pesos = fila['pesos'] = {d: v / total for d, v in ventas.items()}
        for campo, tabla, escala in (('pbi', pbi, 1e3), ('poblacion', poblacion, 1.0)):
            faltan = [d for d in deps if anio not in tabla[normal(d)]]
            if faltan:
                fila['motivos'][campo] = f'el INEI no publica {anio} para {", ".join(faltan)}'
                continue
            fila[campo] = sum(p * tabla[normal(d)][anio][0] for d, p in pesos.items()) / escala
            if any(tabla[normal(d)][anio][1] for d in deps):
                fila['preliminar'].append(campo)
        ipc = {d: _del_anio(x.get('ipc'), anio) for d, x in deps.items()}
        facturado = _del_anio(declaracion.get('facturacion_miles'), anio)
        if facturado is None or any(not v for v in ipc.values()):
            fila['motivos']['tarifa'] = f'sin la facturación o el IPC de {anio}'
            continue
        fila['ipc'] = sum(p * ipc[d] for d, p in pesos.items())
        fila['tarifa'] = facturado / total * 100 / (fila['ipc'] / 100)
    return salida


def escribir_libro(ruta: Path | str, filas: list[dict[str, Any]], declaracion: Mapping[str, Any],
                   pbi: Mapping[str, Any], poblacion: Mapping[str, Any], fuentes: Iterable[Mapping[str, str]]) -> Path:
    """El libro de la fuente «exógenas» del F-100: la tabla que casa con el F-104, su cálculo y sus fuentes."""
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'F-104'
    ws.append(['AÑO', 'PBI (Millones S/)', 'POBLACIÓN HABITANTES', 'Tarifa Real'])
    for f in filas:
        ws.append([f['anio'], f['pbi'], f['poblacion'], f['tarifa']])
    # Las hojas de sustento llevan el año dentro de un texto: así ninguna se confunde con la tabla del F-104.
    det = wb.create_sheet('Cálculo')
    det.append(['Periodo', 'Departamento', 'Ventas (MWh)', 'Peso', 'PBI departamental (miles S/)', 'Habitantes', 'IPC'])
    for f in filas:
        for d, x in declaracion['departamentos'].items():
            a = f['anio']
            det.append([f'año {a}', d, _del_anio(x.get('ventas_mwh'), a), f['pesos'].get(d),
                        pbi[normal(d)].get(a, (None,))[0], poblacion[normal(d)].get(a, (None,))[0], _del_anio(x.get('ipc'), a)])
    notas = wb.create_sheet('Fuentes')
    notas.append(['Dato', 'Fuente', 'Huella'])
    for x in fuentes:
        notas.append([x['dato'], x['fuente'], x.get('huella', '')])
    for que, texto in (declaracion.get('fuentes') or {}).items():
        notas.append([que, texto, ''])
    for f in filas:
        for campo in f['preliminar']:
            notas.append([f'{campo}, año {f["anio"]}', 'cifra preliminar o estimada del INEI', ''])
        for campo, motivo in f['motivos'].items():
            notas.append([f'{campo}, año {f["anio"]}', f'vacío: {motivo}', ''])
    Path(ruta).parent.mkdir(parents=True, exist_ok=True)
    wb.save(ruta)
    return Path(ruta)

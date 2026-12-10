"""Lo que acompaña a las cifras del estudio del PIT al presentarlo: la memoria de cada sección, la propuesta del Plan,
los documentos en Word y las instalaciones en Google Earth (107:RF-113 a RF-115, RF-119, RF-120; num. 5.4, 5.6, 5.7.2
y 5.7.6 de la Norma Tarifas).

Por qué (usuario, 2026-12-08: «el PIT debe cumplir la Norma Tarifas al 100 %»):
- **5.4**: la memoria solo explicaba el diagnóstico, las alternativas, el programa y los cuadros. Ahora cada sección
  con formatos (demanda F-101 a F-124, información de la red F-001 a F-003, SER, inversión y COyM) lleva su memoria
  desde lo que de verdad se calculó: las reglas de sus celdas, los cálculos de su traza, sus fuentes con su huella y lo
  que quedó vacío. Y la metodología de las alternativas ya no dice «pérdidas valoradas» si se compararon en MW.
- **5.6**: la memoria, el resumen ejecutivo y la modificación salían solo en JSON; ahora también en Word (``.docx``).
  Las instalaciones del área salen en ``.kmz`` para Google Earth, cada una con sus datos (los del F-002 y el F-003),
  en las coordenadas UTM únicas de cada SET (art. 31) y con el CRS del perfil: sin CRS no se supone ninguno.
- **5.7.2 y 5.7.6**: ``propuesta_plan.json`` con cada Elemento, su plazo de puesta en operación comercial y su CMA
  preliminar, las bajas del siguiente Período Tarifario, las obras del plan aprobado que pasan a existentes o que hay que
  demostrar otra vez, y el sustento de los SCTPT.
"""
from __future__ import annotations

import io
import json
import re
import zipfile
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

from ...dominio.registro_normativo import RegistroNormativo
from ...dominio.pit import PitError
from ...dominio.pit.presentacion import (clasificar_obras_del_plan, comprobar_redemostradas, propuesta_del_plan,
                                         sustento_sctpt)
from ...dominio.pit.programa import Programa

__all__ = ['DOCUMENTOS_WORD', 'KMZ', 'PROPUESTA', 'comprobar_crs', 'escribir_kmz', 'escribir_propuesta', 'escribir_word',
           'metodologia_alternativas', 'secciones_de_memoria']

#: JSON del expediente → su versión en Word (num. 5.6).
DOCUMENTOS_WORD = {'memoria.json': 'memoria.docx', 'resumen_ejecutivo.json': 'resumen_ejecutivo.docx',
                   'modificacion.json': 'modificacion.docx'}
KMZ = 'instalaciones.kmz'
PROPUESTA = 'propuesta_plan.json'
#: Secciones del estudio por grupo de formatos (Título IV, art. 30.1).
_SECCIONES = (('informacion_general', 'F-0', 'Información de los sistemas de transmisión existentes (F-001 a F-003)'),
              ('demanda', 'F-1', 'Proyección de la demanda (F-101 a F-124)'),
              ('sistema_a_remunerar', 'F-2', 'Sistema Eléctrico a Remunerar (F-201 a F-212)'),
              ('inversion', 'F-3', 'Costos de inversión (F-301 a F-306)'),
              ('coym', 'F-4', 'Costo de operación y mantenimiento (F-401)'))
#: Fecha fija de los ficheros dentro de los zip (docx y kmz): sin hora de reloj, el mismo caso da los mismos bytes.
_FECHA_ZIP = (2000, 1, 1, 0, 0, 0)


def _calculo(traza: Mapping[str, Any]) -> str:
    c = traza.get('calculo')
    if isinstance(c, Mapping):
        return str(c.get('funcion') or json.dumps(c, ensure_ascii=False, sort_keys=True))
    return str(c or '')


def secciones_de_memoria(celdas: Sequence[Mapping[str, Any]]) -> dict[str, dict[str, Any]]:
    """La memoria (criterios, metodología, entradas y resultados) de cada sección con formatos en el expediente, desde
    sus celdas: nada que no se haya calculado entra en el texto (107:RF-115)."""
    salida: dict[str, dict[str, Any]] = {}
    for clave, prefijo, titulo in _SECCIONES:
        propias = [c for c in celdas if str(c.get('cuadro', '')).startswith(prefijo)]
        if not propias:
            continue
        reglas = {}
        for c in propias:
            r = c['traza'].get('regla') or {}
            if r.get('clave'):
                reglas[r['clave']] = {'norma': r.get('norma'), 'estado': r.get('estado')}
        fuentes = {str((c['traza'].get('fuente') or {}).get('nombre')): str((c['traza'].get('fuente') or {})
                                                                           .get('huella')) for c in propias}
        vacias = [c for c in propias if c.get('valor') in (None, '')]
        salida[clave] = {
            'titulo': titulo,
            'criterios': dict(sorted(reglas.items())),
            'metodologia': sorted({_calculo(c['traza']) for c in propias if _calculo(c['traza'])}),
            'entradas': {'fuentes': dict(sorted(fuentes.items())),
                         'motores': sorted({str(c['traza'].get('motor')) for c in propias})},
            'resultados': {'formatos': sorted({str(c['cuadro']) for c in propias}), 'celdas': len(propias),
                           'celdas_vacias': len(vacias),
                           'motivos_de_las_vacias': sorted({str(c['traza'].get('motivo') or '') for c in vacias}
                                                           - {''})}}
    return salida


def metodologia_alternativas(comparacion: Any) -> str:
    """El texto de la metodología con lo que de verdad hizo la comparación: pérdidas valoradas con el precio de la
    Barra de Referencia, o comparadas en MW porque faltó un dato (107:RF-71, RF-115)."""
    valoradas = any(getattr(a, 'perdidas_valor', None) for a in comparacion.alternativas)
    perdidas = ('las pérdidas valoradas con los precios de la Barra de Referencia de Generación del área'
                if valoradas else 'las pérdidas comparadas en MW (sin precio en barra, factor de carga o regla del '
                                  'factor de pérdidas no se valoran)')
    return (f'valor presente de la inversión, el COyM y {perdidas}, con la misma demanda y el mismo motor '
            f'({comparacion.motor}) para todas; la que tiene un dato que falta queda fuera de la comparación')


def escribir_propuesta(carpeta: Path, registro: RegistroNormativo, programa: Programa | None, comparacion: Any,
                       alternativa: str | None, presentacion: Mapping[str, Any],
                       sustento: Mapping[str, Mapping[str, Any]]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """``propuesta_plan.json`` (5.7.2 y 5.7.6) y sus huecos. ``presentacion``: ``anio_fijacion`` (año en que entra en
    vigencia la fijación), ``poc`` (elemento → AAAA-MM), ``obras_del_plan`` (las del plan aprobado, con
    ``poc_prevista`` y ``ejecutada``), ``tipos_sistema`` (elemento → SST, SCT, SCTPT…) y ``cambios_elegida`` (los
    cambios de la alternativa elegida)."""
    if programa is None or presentacion.get('anio_fijacion') is None:
        return {}, [{'campo': 'propuesta_plan', 'causa': 'sin programa o sin «anio_fijacion» no hay propuesta del Plan '
                                                         '(num. 5.7.6)'}]
    anio = int(presentacion['anio_fijacion'])
    comp = comparacion.como_dict() if comparacion is not None else None
    propuesta = propuesta_del_plan(programa, comp, alternativa, registro, anio_fijacion=anio,
                                   poc=presentacion.get('poc'))
    huecos = [{'campo': f'propuesta_plan.{h["elemento"]}', 'causa': h['causa']} for h in propuesta['huecos']]
    obras = clasificar_obras_del_plan(presentacion.get('obras_del_plan') or (), anio, registro)
    obras['huecos'] += comprobar_redemostradas(obras['a_redemostrar'], comp, alternativa,
                                               presentacion.get('cambios_elegida') or ())
    huecos += [{'campo': f'obras_del_plan.{h["elemento"]}', 'causa': h['causa']} for h in obras['huecos']]
    sctpt = sustento_sctpt(dict(presentacion.get('tipos_sistema') or {}), sustento, registro)
    huecos += [{'campo': f'sctpt.{h["elemento"]}.{h["documento"]}', 'causa': h['causa']} for h in sctpt]
    datos = {**propuesta, 'obras_del_plan_aprobado': obras, 'sctpt': {'huecos': sctpt}}
    return datos, huecos


def _parrafos(valor: Any, nivel: int = 0) -> list[tuple[int, str]]:
    """Un JSON como líneas con sangría: clave y valor, sin inventar nada que no esté en él."""
    if isinstance(valor, Mapping):
        out: list[tuple[int, str]] = []
        for k, v in valor.items():
            if isinstance(v, (Mapping, list)) and v:
                out.append((nivel, f'{k}:'))
                out += _parrafos(v, nivel + 1)
            else:
                out.append((nivel, f'{k}: {v if v not in (None, "", [], {}) else "—"}'))
        return out
    if isinstance(valor, list):
        out = []
        for i, v in enumerate(valor, start=1):
            if isinstance(v, (Mapping, list)):
                out.append((nivel, f'{i}.'))
                out += _parrafos(v, nivel + 1)
            else:
                out.append((nivel, f'{i}. {v}'))
        return out
    return [(nivel, str(valor))]


def _zip_fijo(datos: bytes) -> bytes:
    """El mismo contenido con la fecha fija en cada entrada: un docx o un kmz que no cambia con el reloj."""
    entrada, salida = zipfile.ZipFile(io.BytesIO(datos)), io.BytesIO()
    with zipfile.ZipFile(salida, 'w', zipfile.ZIP_DEFLATED) as z:
        for info in sorted(entrada.infolist(), key=lambda i: i.filename):
            nueva = zipfile.ZipInfo(info.filename, date_time=_FECHA_ZIP)
            nueva.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(nueva, entrada.read(info.filename))
    return salida.getvalue()


def escribir_word(carpeta: Path, nombre_json: str, titulo: str, fecha: str) -> Path:
    """La versión Word (``.docx``) de un documento JSON del expediente (num. 5.6, 107:RF-113): un título por sección y
    cada dato con su sangría. ``fecha`` (AAAA-MM-DD, la de apertura) fija las propiedades del documento."""
    import datetime as dt

    from docx import Document
    from docx.shared import Cm

    datos = json.loads((carpeta / nombre_json).read_text(encoding='utf-8'))
    doc = Document()
    doc.add_heading(titulo, level=0)
    secciones = datos.items() if isinstance(datos, Mapping) else [('', datos)]
    for nombre, contenido in secciones:
        if nombre:
            doc.add_heading(str(nombre).replace('_', ' ').capitalize(), level=1)
        for nivel, texto in _parrafos(contenido):
            p = doc.add_paragraph(texto)
            if nivel:
                p.paragraph_format.left_indent = Cm(0.6 * nivel)
    momento = dt.datetime.fromisoformat(f'{fecha}T00:00:00')
    props = doc.core_properties
    props.created = props.modified = props.last_printed = momento
    props.author = props.last_modified_by = 'ConverterSmartGrid'
    props.revision = 1
    destino = carpeta / DOCUMENTOS_WORD[nombre_json]
    memoria = io.BytesIO()
    doc.save(memoria)
    destino.write_bytes(_zip_fijo(memoria.getvalue()))
    return destino


_NUMEROS = re.compile(r'-?\d+(?:[.,]\d+)?')


def _este_norte(utm: Any) -> tuple[float, float] | None:
    """Este y norte de un texto UTM («456789 8456789», «18L 456789,5 8456789»): los dos últimos números de más de
    cuatro cifras. Otro texto no se interpreta."""
    numeros = [float(n.replace(',', '.')) for n in _NUMEROS.findall(str(utm or ''))]
    grandes = [n for n in numeros if abs(n) >= 1000]
    return (grandes[-2], grandes[-1]) if len(grandes) >= 2 else None


def _filas(celdas: Sequence[Mapping[str, Any]], cuadro: str) -> list[dict[str, Any]]:
    filas: dict[tuple[str, Any], dict[str, Any]] = {}
    for c in celdas:
        if c.get('cuadro') == cuadro and c.get('bloque') != 'cabecera' and c.get('fila') != 'total':
            filas.setdefault((str(c.get('bloque')), c.get('fila')), {'_bloque': c.get('bloque')})[c['campo']] = c['valor']
    return [f for _, f in sorted(filas.items(), key=lambda x: (x[0][0], str(x[0][1])))]


def _datos_kml(datos: Mapping[str, Any]) -> str:
    return ''.join(f'<Data name="{escape(str(k))}"><value>{escape(str(v))}</value></Data>'
                   for k, v in datos.items() if v not in (None, '') and not str(k).startswith('_'))


def escribir_kmz(carpeta: Path, celdas: Sequence[Mapping[str, Any]], crs: str | None) -> tuple[Path | None, list[dict[str, Any]]]:
    """Las instalaciones del área para Google Earth (num. 5.6, 107:RF-114): cada SET en su UTM único del F-003, con sus
    transformadores y compensadores, y cada línea del F-002 entre sus dos SET, con sus parámetros (``ExtendedData``).
    El CRS de las UTM lo da el perfil; sin él no hay KMZ y se dice."""
    huecos: list[dict[str, Any]] = []
    if not str(crs or '').strip():
        return None, [{'campo': KMZ, 'causa': 'el perfil no declara el CRS de las coordenadas UTM («crs»): sin él no '
                                              'se sitúan las instalaciones en Google Earth (num. 5.6)'}]
    from ..geography import make_transformer      # 001:RF-6: el único constructor de transformadores

    a_wgs84 = make_transformer(str(crs), 'EPSG:4326')
    equipos: dict[str, list[dict[str, Any]]] = {}
    puntos: dict[str, tuple[float, float]] = {}
    for f in _filas(celdas, 'F-003'):
        sede = str(f.get('set') or '').strip()
        if not sede:
            continue
        equipos.setdefault(sede, []).append(f)
        xy = _este_norte(f.get('utm'))
        if xy is not None:
            puntos.setdefault(sede, a_wgs84.transform(*xy))
    huecos += [{'campo': f'{KMZ}.{s}', 'causa': f'la SET {s} no tiene un UTM único legible en el F-003: no se sitúa'}
               for s in sorted(set(equipos) - set(puntos))]
    marcas = []
    for sede in sorted(puntos):
        lon, lat = puntos[sede]
        datos = {f'{e.get("_bloque")} {e.get("nombre") or e.get("codigo") or i}': ', '.join(
            f'{k}={v}' for k, v in sorted(e.items()) if v not in (None, '') and not k.startswith('_'))
            for i, e in enumerate(equipos[sede], start=1)}
        marcas.append(f'<Placemark><name>{escape(sede)}</name><ExtendedData>{_datos_kml(datos)}</ExtendedData>'
                      f'<Point><coordinates>{lon:.7f},{lat:.7f},0</coordinates></Point></Placemark>')
    nombres = sorted(puntos, key=len, reverse=True)
    for f in _filas(celdas, 'F-002'):
        tramo = str(f.get('nombre') or '')
        extremos = next(((a, tramo[len(a) + 1:]) for a in nombres
                         if tramo.startswith(f'{a}-') and tramo[len(a) + 1:] in puntos), None)
        if extremos is None:
            huecos.append({'campo': f'{KMZ}.{tramo}', 'causa': f'la línea {tramo} no une dos SET situadas: no se dibuja'})
            continue
        coords = ' '.join(f'{puntos[s][0]:.7f},{puntos[s][1]:.7f},0' for s in extremos)
        marcas.append(f'<Placemark><name>{escape(tramo)}</name><ExtendedData>{_datos_kml(f)}</ExtendedData>'
                      f'<LineString><coordinates>{coords}</coordinates></LineString></Placemark>')
    kml = ('<?xml version="1.0" encoding="UTF-8"?>\n<kml xmlns="http://www.opengis.net/kml/2.2"><Document>'
           f'<name>{escape(carpeta.parent.name)} {escape(carpeta.name)}</name>' + ''.join(marcas) +
           '</Document></kml>\n')
    if not marcas:
        return None, [*huecos, {'campo': KMZ, 'causa': 'ninguna instalación con coordenadas: no hay KMZ'}]
    memoria = io.BytesIO()
    with zipfile.ZipFile(memoria, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr(zipfile.ZipInfo('doc.kml', date_time=_FECHA_ZIP), kml.encode('utf-8'))
    destino = carpeta / KMZ
    destino.write_bytes(memoria.getvalue())
    return destino, huecos


def comprobar_crs(crs: str) -> None:
    """Un CRS que pyproj no conoce es un error que lo nombra antes de escribir nada."""
    from pyproj import CRS
    from pyproj.exceptions import CRSError
    try:
        CRS.from_user_input(crs)
    except CRSError as exc:
        raise PitError(f'presentacion.crs: {crs!r} no es un CRS conocido ({exc})') from exc

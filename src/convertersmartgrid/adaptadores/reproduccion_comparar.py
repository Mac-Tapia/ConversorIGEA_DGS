"""Reproducir un informe emitido con lo que guardó su corrida, sin DIgSILENT (086:RF-170 a RF-173, recorrido B).

Abre el sobre que dejó el generador (:mod:`reproduccion_informe`), regenera el Word y el libro con los mismos generadores
en otra carpeta y dice si coinciden, qué difiere y por qué, o qué falta. Va aparte del sobre porque los generadores
escriben el sobre y esto los llama a ellos: juntos, los módulos formaban un ciclo (002:RF-4).
"""
from __future__ import annotations

import contextvars
import dataclasses
import difflib
import json
import math
import os
import shutil
import tempfile
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Callable

from .reproduccion_informe import (CLAVE, CLAVE_LIBRO, GENERADORES, VERSION, DETALLE, SobreError, celdas_del_libro, version_del_programa,
                                   decodificar, huella_docx, huella_fichero, huella_json, huella_libro)


# --------------------------------------------------------------------------- reproducir
def _regenerar(generador: str, entradas: Mapping[str, Any], destino: Path) -> None:
    from . import informe_docx as w

    if generador == 'estudio':
        w.escribir_informe_estudio(entradas['config'], destino, entradas['datos'])
    elif generador == 'factibilidad':
        w.escribir_informe_factibilidad(entradas['config'], destino, entradas['datos'])
    elif generador == 'resumen_estudios':
        w.escribir_resumen_estudios(destino, entradas['resultado'], **entradas['opciones'])
    elif generador == 'resumen_caso':
        w.escribir_resumen_caso(destino, entradas['datos'], **entradas['opciones'])
    else:                                                    # lo filtra antes _faltas; aquí por si se llama aparte
        raise SobreError(f'generador desconocido: {generador}')


def _con_la_traza_de_la_emision(referencia: str | None, hacer: Callable[[], None]) -> None:
    """Regenera con la referencia de soporte de la emisión, y sin ninguna si no la tenía: la de quien reproduce
    (``CSG_TRAZA`` o la del contexto) no debe entrar en el JSON regenerado."""
    from ..dominio import traza

    previa = os.environ.pop(traza.VARIABLE, None)

    def correr() -> None:
        with traza.en_traza(referencia):
            hacer()
    try:
        contextvars.Context().run(correr)
    finally:
        if previa is not None:
            os.environ[traza.VARIABLE] = previa


def _textos(ruta: Path) -> list[str]:
    """El texto del Word en orden: cuerpo (párrafos y celdas), cabecera y pie."""
    import docx
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    d = docx.Document(str(ruta))
    lineas: list[str] = []
    for el in d.element.body.iterchildren():
        if el.tag.endswith('}p'):
            lineas.append(Paragraph(el, d).text)
        elif el.tag.endswith('}tbl'):
            lineas += [' | '.join(c.text for c in fila.cells) for fila in Table(el, d).rows]
    for s in d.sections:
        for parte in (s.header, s.footer):
            lineas += [p.text for p in parte.paragraphs]
    return lineas


def _diferencias_de_texto(antes: Path, despues: Path, rotulos: tuple[str, str]) -> list[str]:
    lineas = [x for x in difflib.unified_diff(_textos(antes), _textos(despues), *rotulos, n=0, lineterm='')
              if not x.startswith('@@')]
    return lineas[:DETALLE] or ['el texto es el mismo: cambian el formato, las imágenes o las propiedades']


def _diferencias_json(a: Any, b: Any, camino: str = '') -> list[str]:
    if isinstance(a, dict) and isinstance(b, dict):
        salida = []
        for k in sorted(set(a) | set(b), key=str):
            if k in (CLAVE, CLAVE_LIBRO) and not camino:
                continue
            salida += _diferencias_json(a.get(k, '«sin la clave»'), b.get(k, '«sin la clave»'), f'{camino}.{k}' if camino else k)
        return salida
    if isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        return [d for i, (x, y) in enumerate(zip(a, b)) for d in _diferencias_json(x, y, f'{camino}[{i}]')]
    return [] if a == b else [f'{camino}: emitido {json.dumps(a, ensure_ascii=False)[:120]}, '
                              f'regenerado {json.dumps(b, ensure_ascii=False)[:120]}']


def _diferencias_de_celdas(emitido: Mapping[str, Any], esperado: Mapping[str, Any]) -> list[str]:
    salida = []
    for celda in sorted(set(emitido) | set(esperado)):
        a, b = emitido.get(celda), esperado.get(celda)
        iguales = (a == b or (isinstance(a, (int, float)) and isinstance(b, (int, float))
                              and math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-12)))
        if not iguales:
            salida.append(f'{celda}: emitido {a!r}, esperado {b!r}')
    return salida[:DETALLE]


def _celda_del_plan(libro: Any, ref: str) -> Any:
    hoja, celda = ref.rsplit('!', 1)
    if hoja not in libro.sheetnames:
        return '«sin la hoja»'
    h = libro[hoja]
    for rango in h.merged_cells.ranges:                     # Excel escribe en la primera celda de la combinada
        if celda in rango:
            return h.cell(rango.min_row, rango.min_col).value
    return h[celda].value


def _casos(entradas: Mapping[str, Any]) -> list[str]:
    """Los casos de DIgSILENT de donde salen las cifras, como los guardó la corrida."""
    from .informes import Caso

    datos = entradas.get('datos')
    nombres: list[str] = []
    for nombre in ('actual', 'cargas', 'proyectado'):
        caso = getattr(datos, nombre, None)
        if isinstance(caso, Caso):
            nombres.append(caso.nombre)
    for etapa in getattr(datos, 'etapas', None) or ():
        if getattr(etapa, 'caso', None) is not None:
            nombres.append(etapa.caso.nombre)
    resultado = entradas.get('resultado')
    if isinstance(resultado, Mapping):
        nombres += [str(c) for c in resultado.get('casos_estudiados') or ()]
    if isinstance(datos, Mapping) and not dataclasses.is_dataclass(datos):
        nombres += [str(s.get('caso')) for s in datos.get('secciones') or () if s.get('caso')]
    return list(dict.fromkeys(nombres))


def _faltas(docx: Path, par: Mapping[str, Any] | None) -> list[str]:
    """Lo que impide reproducir el informe (RF-173)."""
    if par is None:
        return [f'el JSON par del informe ({docx.with_suffix(".json").name}): sin él no hay entradas que reconstruir']
    faltan: list[str] = []
    if not docx.is_file():
        faltan.append(f'el Word emitido ({docx.name})')
    s = par.get(CLAVE)
    if not isinstance(s, Mapping):
        tipo = par.get('tipo') or par.get('modulo') or 'sin tipo'
        return faltan + [f'el sobre de reproducción («{CLAVE}») en el JSON par: el informe «{tipo}» se emitió antes de '
                         f'que los informes guardaran su sobre o con un generador que no lo guarda '
                         f'(lo guardan {", ".join(GENERADORES)})']
    if s.get('falta'):
        return faltan + [f'las entradas del generador, que no se pudieron guardar al emitir: {s["falta"]}']
    if s.get('generador') not in GENERADORES:
        return faltan + [f'un generador conocido: el sobre dice «{s.get("generador")}»']
    if s.get('version') != VERSION:
        faltan.append(f'un sobre de la versión {VERSION}: este es de la {s.get("version")}')
    ficheros = dict(s.get('ficheros') or {})
    libro = par.get(CLAVE_LIBRO)
    xlsx = docx.with_suffix('.xlsx')
    if s.get('generador') in ('estudio', 'factibilidad') and xlsx.is_file():
        if not isinstance(libro, Mapping):
            faltan.append(f'el sobre del libro («{CLAVE_LIBRO}») en el JSON par: hay un {xlsx.name} sin él')
        elif libro.get('falta'):
            faltan.append(f'el plano del libro, que no se pudo guardar al emitir: {libro["falta"]}')
        else:
            ficheros.update(libro.get('ficheros') or {})
    if (s.get('huella_libro') or isinstance(libro, Mapping)) and not xlsx.is_file():
        faltan.append(f'el libro emitido ({xlsx.name})')
    faltan += [f'el fichero {r}, que el generador leyó al emitir' for r, h in ficheros.items()
               if h is not None and not Path(r).is_file()]
    return faltan


def _comprobar_libro_empresa(docx: Path, par: Mapping[str, Any], regenerado: Path,
                             par_regenerado: Mapping[str, Any]) -> list[dict[str, Any]]:
    """El libro de la empresa (066): el plan de hoy frente al de la emisión, y cada celda del libro emitido."""
    import openpyxl

    from .libro_informe import conclusiones_del_word, plan_del_libro

    sl = par[CLAVE_LIBRO]
    xlsx = docx.with_suffix('.xlsx')
    plan = plan_del_libro(decodificar(sl['config']), par_regenerado, destino=Path(sl['plan']['destino']),
                          conclusion=conclusiones_del_word(regenerado), imagenes=decodificar(sl['imagenes']))
    diferencias = []
    plan_emitido = json.loads(json.dumps(sl['plan'], ensure_ascii=False))
    detalle = _diferencias_json(plan_emitido, json.loads(json.dumps(plan, ensure_ascii=False)))
    if detalle:
        diferencias.append({'que': 'libro', 'detalle': detalle[:DETALLE],
                            'por_que': 'el plan de celdas de hoy no es el de la emisión: el generador o el Word '
                                       f'regenerado cambiaron (programa {sl.get("programa")} al emitir, '
                                       f'{version_del_programa()} hoy)'})
    libro = openpyxl.load_workbook(xlsx)
    esperado = {e['celda']: e['valor'] for e in plan['escribir']}
    # Un rango que se vacía entero («Hoja!B30:C31») no es una celda que leer: Excel lo limpia y nada lo escribe.
    esperado.update({ref: None for ref in plan['vaciar'] if ref not in esperado and ':' not in ref})
    emitido = {ref: _celda_del_plan(libro, ref) for ref in esperado}
    editado = huella_libro(xlsx) != sl.get('huella_libro')
    celdas = _diferencias_de_celdas(emitido, esperado)
    if editado or celdas:
        diferencias.append({'que': 'libro', 'detalle': celdas or ['las celdas del plan están bien: cambió otra'],
                            'por_que': (f'el libro {xlsx.name} se editó después de emitirse' if editado else
                                        f'el libro {xlsx.name} no dice lo que el plan de celdas')})
    return diferencias


def _comprobar_libro_propio(docx: Path, s: Mapping[str, Any], regenerado: Path) -> list[dict[str, Any]]:
    """El libro que escribe el propio resumen: celda a celda con el regenerado."""
    xlsx, nuevo = docx.with_suffix('.xlsx'), regenerado.with_suffix('.xlsx')
    if not nuevo.is_file():
        return [{'que': 'libro', 'detalle': [], 'por_que': 'el generador de hoy no escribe el libro de la emisión'}]
    detalle = _diferencias_de_celdas(celdas_del_libro(xlsx), celdas_del_libro(nuevo))
    editado = huella_libro(xlsx) != s.get('huella_libro')
    cambio = huella_libro(nuevo) != s.get('huella_libro')
    salida = []
    if editado:
        salida.append({'que': 'libro', 'detalle': detalle or ['mismos valores que el regenerado'],
                       'por_que': f'el libro {xlsx.name} se editó después de emitirse'})
    if cambio:
        salida.append({'que': 'libro', 'detalle': detalle,
                       'por_que': f'el generador de hoy no escribe el libro de la emisión (programa '
                                  f'{s.get("programa")} al emitir, {version_del_programa()} hoy)'})
    return salida


def reproducir(informe: str | Path, *, carpeta: str | Path | None = None) -> dict[str, Any]:
    """Reproduce un informe emitido (Word o su JSON par) y lo compara (RF-170 a RF-173).

    ``carpeta`` guarda lo regenerado para revisarlo; sin ella va a una temporal que se borra. Lo emitido no se toca.
    Devuelve ``estado`` («coincide», «difiere» o «falta»), ``faltan``, ``diferencias`` (``que``, ``por_que``,
    ``detalle``), ``comprobado`` por parte, los ``casos`` y la ``traza`` de la emisión.
    """
    ruta = Path(informe)
    docx = ruta.with_suffix('.docx') if ruta.suffix.lower() == '.json' else ruta
    par_ruta = docx.with_suffix('.json')
    par = None
    if par_ruta.is_file():
        try:
            par = json.loads(par_ruta.read_text(encoding='utf-8'))
        except (OSError, ValueError) as exc:
            return _resultado(docx, None, [f'un JSON par legible ({par_ruta.name}): {exc}'])
    faltan = _faltas(docx, par if isinstance(par, Mapping) else None)
    if faltan:
        return _resultado(docx, par, faltan)
    s = par[CLAVE]
    try:
        entradas = decodificar(s['entradas'])
    except (SobreError, TypeError, ValueError, KeyError) as exc:
        return _resultado(docx, par, [f'unas entradas que se puedan reconstruir: {exc}'])
    diferencias: list[dict[str, Any]] = []
    comprobado: dict[str, bool | None] = {'entradas': huella_json(s['entradas']) == s.get('huella_entradas')}
    if not comprobado['entradas']:
        diferencias.append({'que': 'entradas', 'detalle': [f'huella guardada {s.get("huella_entradas")}',
                                                           f'huella de hoy {huella_json(s["entradas"])}'],
                            'por_que': 'las entradas guardadas cambiaron después de la emisión'})
    ficheros = dict(s.get('ficheros') or {})
    if isinstance(par.get(CLAVE_LIBRO), Mapping):
        ficheros.update(par[CLAVE_LIBRO].get('ficheros') or {})
    cambiados = [r for r, h in ficheros.items() if huella_fichero(r) != h]
    comprobado['ficheros'] = not cambiados
    if cambiados:
        diferencias.append({'que': 'fichero', 'detalle': cambiados,
                            'por_que': 'cambió un fichero que el generador leyó al emitir: ' + ', '.join(cambiados)})

    temporal = None
    if carpeta is None:
        temporal = tempfile.mkdtemp(prefix='csg_reproducir_')
        destino_dir = Path(temporal)
    else:
        destino_dir = Path(carpeta)
        destino_dir.mkdir(parents=True, exist_ok=True)
    try:
        regenerado = destino_dir / docx.name
        try:
            _con_la_traza_de_la_emision(par.get('traza'), lambda: _regenerar(s['generador'], entradas, regenerado))
        except Exception as exc:  # noqa: BLE001 - borde de la herramienta: el fallo del generador es el resultado
            diferencias.append({'que': 'word', 'detalle': [repr(exc)[:300]],
                                'por_que': 'el generador de hoy no pudo rehacer el informe con las entradas guardadas'})
            return _resultado(docx, par, [], diferencias, comprobado, entradas)
        par_regenerado = json.loads(regenerado.with_suffix('.json').read_text(encoding='utf-8'))
        h_emision, h_emitido, h_hoy = s.get('huella_documento'), huella_docx(docx), huella_docx(regenerado)
        comprobado['word'] = h_emision == h_emitido == h_hoy
        if h_emitido != h_emision:
            diferencias.append({'que': 'word', 'por_que': f'el Word {docx.name} se editó después de emitirse',
                                'detalle': _diferencias_de_texto(regenerado, docx, ('regenerado', 'emitido'))})
        if h_hoy != h_emision:
            diferencias.append({'que': 'word', 'detalle': _diferencias_de_texto(docx, regenerado, ('emitido', 'regenerado')),
                                'por_que': f'el generador de hoy no escribe el Word de la emisión (programa '
                                           f'{s.get("programa")} al emitir, {version_del_programa()} hoy)'})
        detalle_json = _diferencias_json(par, par_regenerado)
        comprobado['json'] = not detalle_json
        if detalle_json:
            diferencias.append({'que': 'json', 'detalle': detalle_json[:DETALLE],
                                'por_que': 'el JSON par regenerado no dice lo mismo que el emitido'})
        comprobado['libro'] = None
        libro: list[dict[str, Any]] = []
        if isinstance(par.get(CLAVE_LIBRO), Mapping):
            libro = _comprobar_libro_empresa(docx, par, regenerado, par_regenerado)
            comprobado['libro'] = not libro
        elif s.get('huella_libro'):
            libro = _comprobar_libro_propio(docx, s, regenerado)
            comprobado['libro'] = not libro
        diferencias += libro
        return _resultado(docx, par, [], diferencias, comprobado, entradas)
    finally:
        if temporal is not None:
            shutil.rmtree(temporal, ignore_errors=True)


def _resultado(docx: Path, par: Mapping[str, Any] | None, faltan: list[str],
               diferencias: list[dict[str, Any]] | None = None, comprobado: Mapping[str, Any] | None = None,
               entradas: Mapping[str, Any] | None = None) -> dict[str, Any]:
    s = (par or {}).get(CLAVE) if isinstance(par, Mapping) else None
    s = s if isinstance(s, Mapping) else {}
    diferencias = diferencias or []
    estado = 'falta' if faltan else ('difiere' if diferencias else 'coincide')
    return {'estado': estado, 'informe': str(docx), 'generador': s.get('generador'),
            'traza': (par or {}).get('traza') if isinstance(par, Mapping) else None,
            'programa': {'emision': s.get('programa'), 'hoy': version_del_programa()},
            'casos': _casos(entradas) if entradas else [],
            'faltan': faltan, 'diferencias': diferencias, 'comprobado': dict(comprobado or {})}


def texto_del_resultado(r: Mapping[str, Any]) -> str:
    """El resultado para leerlo en la consola."""
    lineas = [f'Informe: {r["informe"]}', f'Estado: {r["estado"]}']
    if r.get('generador'):
        lineas.append(f'Generador: {r["generador"]} · programa {r["programa"]["emision"]} al emitir, '
                      f'{r["programa"]["hoy"]} hoy')
    if r.get('traza'):
        lineas.append(f'Referencia de soporte: {r["traza"]}')
    if r.get('casos'):
        lineas.append('Casos: ' + ', '.join(r['casos']))
    for f in r.get('faltan') or ():
        lineas.append(f'Falta {f}.')
    for d in r.get('diferencias') or ():
        lineas.append(f'Difiere ({d["que"]}): {d["por_que"]}.')
        lineas += [f'    {x}' for x in d.get('detalle') or ()]
    if r['estado'] == 'coincide':
        partes = [k for k, v in (r.get('comprobado') or {}).items() if v]
        lineas.append('Coincide: ' + ', '.join(partes) + '.')
    return '\n'.join(lineas)

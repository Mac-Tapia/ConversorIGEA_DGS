"""Los libros de formatos de la entrega del PIT, uno por libro oficial de la Norma Tarifas, con su enlace entre grupos
y los decimales de cada concepto (107:RF-110, RF-111, RF-118; arts. 29 y 30 de la RCD 217-2013-OS/CD).

Por qué (usuario, 2026-12-08: «el PIT debe cumplir la Norma Tarifas al 100 %»): solo el libro de Información General
(el «F-000») se escribía sobre su plantilla oficial; los de Demanda, SER, Inversión, COyM y Tarifas no salían, aunque el
art. 29.1 pide presentar todo «en los formatos publicados» y el 29.3 en hoja de cálculo y en forma impresa. Ahora:

- **Un libro por libro oficial** (el ``libro`` de cada ``pit.formato.*`` del registro, con su ``sha256_libro``): la
  plantilla oficial se comprueba antes y después y solo se escribe una copia, como el F-000. Cada formato que lista la
  norma va en su hoja: llenado, o como la hoja oficial con su causa nombrada (sin mapeo, sin datos de origen, fuera del
  estudio del plan…). ``libros.json`` lo dice formato a formato, con sus huecos.
- **La versión impresa** (29.3): el motor de hojas exporta cada libro a PDF junto a él (``pdf`` del plan); sin Excel ni
  WPS no hay libro ni PDF y se dice.
- **El enlace** (30.2, Gráfico 2, regla ``pit.enlace_formatos``): una celda que sale de otro formato se escribe como
  fórmula hacia su origen, también entre libros (``='[01-Demanda….xlsx]F-120'!D12``), y solo si el enlace de sus grupos
  está en el gráfico y el origen está llenado; otro vínculo es un error que lo nombra.
- **Decimales** (29.2, regla ``pit.decimales_formatos``): cada valor numérico de un concepto con decimales fijados
  (potencia, energía y montos en US$ con dos, tensión con uno) se redondea antes de escribirlo, y su traza lo dice.
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import tempfile
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path, PurePosixPath
from typing import Any

from ..libro_informe import rellenar_con_excel
from ...dominio.registro_normativo import RegistroError, RegistroNormativo
from ...dominio.pit import PitError
from .cuadros import codigos_de_grupos, formatos_aplicables, plan_de_formatos
from .plantillas import cargar_mapeo

__all__ = ['MANIFIESTO', 'aplicar_decimales', 'escribir_libros', 'libros_de_la_entrega', 'vinculos_entre_libros']

MANIFIESTO = 'libros.json'
_REFERENCIA = re.compile(r"'?([^'!]+)'?!(\$?[A-Z]{1,3}\$?\d+)")


def _regla(registro: RegistroNormativo, clave: str, fecha: str | None) -> Any:
    try:
        return registro.regla(clave, fecha).regla.valor
    except RegistroError as exc:
        raise PitError(f'falta la regla {clave} en el registro normativo: no se supone ({exc})') from exc


def _fuera_del_estudio(registro: RegistroNormativo, fecha: str | None) -> set[str]:
    try:
        valor = registro.regla('pit.plan.formatos_exigidos', fecha).regla.valor
    except RegistroError:
        return set()  # justificado: sin la regla, llenado.formatos_exigidos ya es el error que lo dice
    return set(codigos_de_grupos(valor.get('fuera_del_estudio') or ()))


def libros_de_la_entrega(registro: RegistroNormativo, llenado: Mapping[str, Any], fecha: str | None = None
                         ) -> list[dict[str, Any]]:
    """Por libro oficial, en el orden de la norma, cada formato con su estado: ``llenado`` o ``plantilla`` con su causa
    (la de ``llenado.llenar_formatos`` o, si el estudio no lo exige, por qué). Un formato no transcrito no tiene libro:
    va en un grupo aparte con su causa."""
    estados = {f['codigo']: f for f in llenado.get('formatos') or ()}
    fuera = _fuera_del_estudio(registro, fecha)
    libros: dict[str, dict[str, Any]] = {}
    for f in formatos_aplicables(registro, fecha)['formatos']:
        codigo = f['codigo']
        if not f['transcrito']:
            libros.setdefault('', {'libro': None, 'sha256': None, 'formatos': []})['formatos'].append(
                {'codigo': codigo, 'estado': 'plantilla', 'causa': 'formato no transcrito en el registro normativo',
                 'huecos': []})
            continue
        valor = _regla(registro, f'pit.formato.{codigo}', fecha)
        libro = libros.setdefault(str(f['libro']), {'libro': str(f['libro']),
                                                    'sha256': str(valor.get('sha256_libro') or ''), 'formatos': []})
        e = estados.get(codigo)
        if e is None:
            causa = ('lo presenta el titular con su propuesta de tarifas y compensaciones (art. 29.1); el estudio del '
                     'plan lo deja fuera (pit.plan.formatos_exigidos)' if codigo in fuera
                     else 'el estudio del plan no lo exige (pit.plan.formatos_exigidos)')
            libro['formatos'].append({'codigo': codigo, 'estado': 'plantilla', 'causa': causa, 'huecos': []})
        else:
            libro['formatos'].append({'codigo': codigo, 'estado': e['estado'], 'causa': e.get('causa', ''),
                                      'huecos': list(e.get('huecos') or ())})
    return [libros[k] for k in libros if k] + ([libros['']] if '' in libros else [])


def aplicar_decimales(llenado: Mapping[str, Any], registro: RegistroNormativo, fecha: str | None = None
                      ) -> list[dict[str, Any]]:
    """Art. 29.2: redondea en su sitio cada celda numérica de un concepto con decimales fijados y anota el redondeo en
    su traza. Devuelve las celdas que cambiaron (id, antes, después, concepto)."""
    regla = _regla(registro, 'pit.decimales_formatos', fecha)
    conceptos = {str(k): int(v) for k, v in regla['conceptos'].items()}
    exactos = dict(regla['campos'].get('exactos') or {})
    sufijos = sorted((regla['campos'].get('sufijos') or {}).items(), key=lambda kv: -len(kv[0]))
    cambios = []
    vistas: set[int] = set()
    celdas = [*(llenado.get('celdas') or ()), *(c for r in (llenado.get('resultados') or {}).values()
                                              for c in r.get('celdas') or ())]
    for c in celdas:
        if id(c) in vistas:
            continue
        vistas.add(id(c))
        v = c.get('valor')
        if isinstance(v, bool) or not isinstance(v, float):
            continue
        campo = str(c.get('campo') or '')
        concepto = exactos.get(campo) or next((con for suf, con in sufijos if campo.endswith(suf)), None)
        if concepto is None or concepto not in conceptos:
            continue
        nuevo = round(v, conceptos[concepto])
        if nuevo != v:
            cambios.append({'id': c.get('id'), 'antes': v, 'despues': nuevo, 'concepto': concepto})
            c['valor'] = nuevo
            c['traza'] = {**c.get('traza', {}), 'redondeo': f'{concepto}: {conceptos[concepto]} decimales (art. 29.2)'}
    return cambios


def _grupos_del_enlace(registro: RegistroNormativo, fecha: str | None) -> tuple[dict[str, str], set[tuple[str, str]]]:
    regla = _regla(registro, 'pit.enlace_formatos', fecha)
    grupo_de = {c: g for g, rango in regla['grupos'].items() for c in codigos_de_grupos([rango])}
    return grupo_de, {(str(a), str(b)) for a, b in regla['enlaces']}


_COPIA = re.compile(r' \(\d+\)$')


def vinculos_entre_libros(vinculos: Iterable[Mapping[str, Any]], libros: Sequence[Mapping[str, Any]],
                          nombres: Mapping[str, str], registro: RegistroNormativo, fecha: str | None = None,
                          carpeta: Path | str | None = None) -> dict[str, list[dict[str, str]]]:
    """Por libro oficial, las fórmulas de sus celdas derivadas (``celda`` ← ``origen``, «F-201!C10» ← «F-120!D12»),
    comprobadas contra el Gráfico 2 del art. 30.2: el grupo del origen tiene que enlazar con el de la celda (o ser el
    mismo) y el formato de origen tiene que estar llenado. ``nombres``: libro oficial → fichero de la entrega.

    Una hoja copiada de un formato («F-503 (2)», un año o un sistema más) es de ese formato (107:RF-128). ``factor``
    (unidades: GWh a MWh, un mes a un año) multiplica la referencia. Con ``carpeta``, la referencia a otro libro lleva
    su ruta: Excel resuelve un ``[libro.xlsx]`` sin ruta contra su carpeta de trabajo, no la de la entrega."""
    grupo_de, enlaces = _grupos_del_enlace(registro, fecha)
    libro_de = {f['codigo']: l['libro'] for l in libros for f in l['formatos'] if l['libro']}
    llenados = {f['codigo'] for l in libros for f in l['formatos'] if f['estado'] == 'llenado'}
    salida: dict[str, list[dict[str, str]]] = {}

    def lado(texto: Any, que: str) -> tuple[str, str, str]:
        m = _REFERENCIA.fullmatch(str(texto or ''))
        if not m or _COPIA.sub('', m.group(1)) not in libro_de:
            raise PitError(f'vínculo con {que} ilegible o de un formato sin libro: {texto!r}')
        return m.group(1), m.group(2), _COPIA.sub('', m.group(1))

    for v in vinculos:
        hoja_d, celda, destino = lado(v.get('celda'), 'celda')
        # 107:RF-130: el origen puede ser varias celdas que se suman (la demanda de una SET con varias barras).
        origenes = v.get('origen')
        refs = []
        for texto in (origenes if isinstance(origenes, (list, tuple)) else [origenes]):
            hoja_o, ref, origen = lado(texto, 'origen')
            par = (grupo_de.get(origen), grupo_de.get(destino))
            if par[0] != par[1] and par not in enlaces:
                raise PitError(f'vínculo {origen} → {destino}: el Gráfico 2 del art. 30.2 no enlaza {par[0]} con '
                               f'{par[1]}')
            if origen not in llenados:
                raise PitError(f'vínculo {hoja_d}!{celda} ← {hoja_o}!{ref}: {origen} no está llenado; la fórmula '
                               'daría una celda vacía')
            externo = ''
            if libro_de[origen] != libro_de[destino]:
                ruta = f'{Path(carpeta).resolve()}\\' if carpeta is not None else ''
                externo = f'{ruta}[{nombres[libro_de[origen]]}]'
            refs.append(f"'{externo}{hoja_o}'!{ref}")
        factor = float(v.get('factor') or 1)
        expresion = refs[0] if len(refs) == 1 else f'SUM({",".join(refs)})'
        expresion += '' if factor == 1 else f'*{factor:g}'
        if v.get('redondeo') is not None:
            expresion = f'ROUND({expresion},{int(v["redondeo"])})'
        salida.setdefault(libro_de[destino], []).append({'celda': f'{hoja_d}!{celda}', 'formula': f'={expresion}'})
    return salida


def _sha(ruta: Path) -> str:
    return hashlib.sha256(Path(ruta).read_bytes()).hexdigest()


def escribir_libros(carpeta: Path | str, registro: RegistroNormativo, llenado: Mapping[str, Any],
                    fuentes: Path | str | None, *, ejecutar: Any = None, mapeo: Mapping[str, Any] | None = None,
                    vinculos: Iterable[Mapping[str, str]] = (), fecha: str | None = None,
                    publicado: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """``publicado`` (107:RF-328): un libro ya hecho (``nombre`` y ``hojas``); el oficial cuyos formatos trae todos no se
    escribe vacío. Escribe cada libro de la entrega en la carpeta del expediente (``<libro>-<área>_<periodo>.xlsx`` y su PDF) y
    ``libros.json``. El de Información General lo escribe ``expediente.escribir_informacion_general`` (el «F-000»):
    aquí solo figura en el manifiesto. Devuelve el manifiesto y ``sustento`` (la descripción de cada fichero para la
    relación del num. 5.3)."""
    carpeta = Path(carpeta)
    ficha = json.loads((carpeta / 'expediente.json').read_text(encoding='utf-8'))
    mapeo = cargar_mapeo() if mapeo is None else mapeo
    alias = (mapeo.get('alias') or {}).get('F-000') or {}
    ya_escritos = set(alias.get('equivale_a') or ())
    relativa = str((alias.get('plantilla_oficial') or {}).get('ruta_relativa') or '')
    carpeta_oficial = str(PurePosixPath(relativa).parent) if relativa else ''
    area = re.sub(r'[^\w.-]+', '_', ficha['area'])
    periodo = re.sub(r'[^\w.-]+', '_', ficha['periodo'])
    libros = libros_de_la_entrega(registro, llenado, fecha)
    nombres = {l['libro']: f'{Path(l["libro"]).stem}-{area}_{periodo}.xlsx' for l in libros if l['libro']}
    formulas = vinculos_entre_libros(vinculos, libros, nombres, registro, fecha, carpeta=carpeta)
    resultados = llenado.get('resultados') or {}
    salida, sustento = [], {}
    for l in libros:
        fila = {**l, 'fichero': None, 'pdf': None, 'motivo': ''}
        codigos = {f['codigo'] for f in l['formatos']}
        if l['libro'] is None:
            fila['motivo'] = 'formatos sin libro oficial transcrito'
        elif codigos <= ya_escritos:
            fila['motivo'] = 'lo escribe el libro de Información General (F-000)'
        elif publicado is not None and codigos <= set(publicado['hojas']) and all(
                f['estado'] != 'llenado' for f in l['formatos']):
            fila['motivo'] = f'sus formatos van llenos en {publicado["nombre"]}, el libro de la demanda que usa el estudio'
            fila['formatos'] = [{'codigo': c, 'estado': 'llenado', 'causa': f'de {publicado["nombre"]}', 'huecos': []}
                                for c in (f['codigo'] for f in l['formatos'])]
            # El de una vuelta anterior, vacío, no se queda: sin declarar, detenía la emisión del rearmado (26-12).
            for sufijo in ('.xlsx', '.pdf'):
                (carpeta / nombres[l['libro']]).with_suffix(sufijo).unlink(missing_ok=True)
        elif fuentes is None:
            fila['motivo'] = ('falta la carpeta de fuentes normativas (CSG_FUENTES_NORMATIVAS): sin la plantilla '
                              'oficial no se escribe el libro')
        else:
            oficial = Path(fuentes) / carpeta_oficial / l['libro']
            fila['motivo'] = _escribir_uno(oficial, l, carpeta / nombres[l['libro']], resultados,
                                           formulas.get(l['libro'], []), ejecutar)
            if not fila['motivo']:
                fila['fichero'] = nombres[l['libro']]
                pdf = (carpeta / nombres[l['libro']]).with_suffix('.pdf')
                fila['pdf'] = pdf.name if pdf.is_file() else None
                rango = f'{min(codigos)} a {max(codigos)}'
                sustento[fila['fichero']] = {'descripcion': f'Libro oficial {l["libro"]} con los formatos {rango}',
                                             'uso': 'art. 29.1 y 29.3 de la Norma Tarifas (107:RF-110)'}
                if fila['pdf']:
                    sustento[fila['pdf']] = {'descripcion': f'Versión impresa del libro {l["libro"]}',
                                             'uso': 'art. 29.3 de la Norma Tarifas (107:RF-110)'}
        fila['vinculos'] = formulas.get(l['libro'], []) if l['libro'] else []
        salida.append(fila)
    manifiesto = {'libros': salida, 'pendientes': [
        {'libro': l['libro'], 'codigo': f['codigo'], 'causa': f['causa']} for l in salida for f in l['formatos']
        if f['estado'] != 'llenado']}
    # Por la escritura del expediente (``expediente._json``): la misma forma y la misma guarda que el resto (001:RF-5).
    from .expediente import escribir_json as _json
    _json(carpeta / MANIFIESTO, manifiesto)
    return {'manifiesto': manifiesto, 'sustento': sustento}


def _escribir_uno(oficial: Path, libro: Mapping[str, Any], destino: Path, resultados: Mapping[str, Any],
                  formulas: list[dict[str, str]], ejecutar: Any) -> str:
    """Un libro sobre la copia de su plantilla oficial; devuelve el motivo si no se pudo (vacío si salió)."""
    if not oficial.is_file():
        return f'falta la plantilla oficial {oficial}'
    esperado = str(libro['sha256']).lower()
    real = _sha(oficial)
    if real != esperado:
        raise PitError(f'FUENTE ALTERADA: {oficial} tiene sha256 {real} y el registrado es {esperado}. No se lee: '
                       'recupere el original (por ejemplo, del comprimido oficial) y repita.')
    llenados = [resultados[f['codigo']] for f in libro['formatos']
                if f['estado'] == 'llenado' and f['codigo'] in resultados]
    with tempfile.TemporaryDirectory() as temporal:
        copia = Path(temporal) / oficial.name
        shutil.copyfile(oficial, copia)
        try:
            plan = plan_de_formatos(llenados, modelo=copia, destino=destino)
        except PitError as exc:
            return str(exc)
        plan['formulas'] = list(formulas)
        plan['pdf'] = str(destino.with_suffix('.pdf').resolve())
        hecho, motivo = rellenar_con_excel(plan, ejecutar=ejecutar)
    if _sha(oficial) != esperado:
        raise PitError(f'FUENTE ALTERADA tras la corrida: {oficial} tenía sha256 {esperado}. Recupérelo del comprimido '
                       'oficial antes de repetir.')
    return '' if hecho is not None else (motivo or 'el motor de hojas no generó el libro')

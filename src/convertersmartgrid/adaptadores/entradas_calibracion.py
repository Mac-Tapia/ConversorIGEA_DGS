"""Libro Excel de las entradas de la calibración y la recalibración de un proyecto (006:RF-49).

Dos hojas:

- «Máximas de cabecera»: una fila por alimentador y tipo de ajuste. Cada fila lleva la máxima medida con que se calibró
  (medidor, fecha y hora, P, Q, S y fp) y la tensión medida en la barra de su SET en ese instante.
- «Clientes fijos»: cada cliente fijo con el alimentador al que se asignó, el que dice su libro y el de la red, y su P, Q
  y fp del instante.

Las filas salen de los informes ``ajuste_cabecera_aplicacion_<token>[_n].json`` que deja la calibración aplicada y de sus
planes ``planes/ajuste_cabecera_<token>[_n].json``. Se buscan en todos los espacios de la web, porque el proyecto de
DIgSILENT es uno solo (018). El 2026-12-03, Pisco (20261201-204727) se calibró el 01-12 en un espacio (17
alimentadores) y se recalibró el 03-12 en otro (7 alimentadores, con PO101). El usuario pidió «un libro Excel de las
máximas de demanda de cada alimentador con su P, Q, fecha y fp y la tensión en barra, y otra hoja que relacione su
alimentador con los clientes fijos; deben ser los datos de entrada de calibración y recalibración». Antes estos datos
solo estaban en esos JSON de varios MB.
"""
from __future__ import annotations

import json
import math
import re
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any

__all__ = ['HOJA_MAXIMAS', 'HOJA_FIJAS', 'ajustes_del_proyecto', 'datos_del_libro', 'escribir_libro',
           'fuera_de_servicio_anterior', 'libro_del_proyecto']

HOJA_MAXIMAS = 'Máximas de cabecera'
HOJA_FIJAS = 'Clientes fijos'

COLUMNAS_MAXIMAS = (
    'Alimentador', 'Ajuste', 'Vigente', 'Medidor', 'Fecha y hora de la máxima', 'P (kW)', 'Q (kvar)', 'S (kVA)', 'fp',
    'Carácter', 'Tensión en barra (kV)', 'Tensión en barra (p.u.)', 'Tensión nominal (kV)', 'Medida de tensión',
    'Criterio de fijas', 'Clientes fijos', 'P de fijas (kW)', 'Q de fijas (kvar)', 'Cuadra', 'Estado', 'Fecha del ajuste',
    'Proyecto')
COLUMNAS_FIJAS = (
    'Alimentador', 'Ajuste', 'Vigente', 'Suministro', 'Nombre', 'SED', 'Alimentador del libro',
    'Alimentador en la red', 'Fecha y hora del registro', 'P (kW)', 'Q (kvar)', 'fp', 'Método', 'Pot. máxima del mes (kW)',
    'EA del mes (kWh)', 'ERI del mes (kvarh)', 'A su máxima', 'Nota')

_PROYECTO = re.compile(r'"project"\s*:\s*"((?:[^"\\]|\\.)*)"')


def _proyecto_de(ruta: Path) -> str | None:
    """El proyecto del informe sin leer todo el JSON: cada informe pesa varios MB y hay cientos por espacio."""
    try:
        with ruta.open('r', encoding='utf-8') as f:
            cabeza = f.read(4096)
    except OSError:
        return None
    m = _PROYECTO.search(cabeza)
    return json.loads(f'"{m.group(1)}"') if m else None


def _plan_del_informe(informe: Path) -> Path:
    """``…/salida/ajuste_cabecera_aplicacion_<t>[_n].json`` → ``<espacio>/planes/ajuste_cabecera_<t>[_n].json``."""
    nombre = informe.name.replace('ajuste_cabecera_aplicacion_', 'ajuste_cabecera_', 1)
    espacio = informe.parent.parent
    if espacio.parent.name == 'runs':                       # runs/<id>/salida → el espacio está dos niveles más arriba
        espacio = espacio.parent.parent
    return espacio / 'planes' / nombre


def ajustes_del_proyecto(proyecto: str, espacios: Iterable[Path], *,
                         fuera_de_servicio: bool = False) -> list[dict[str, Any]]:
    """Los informes aplicados del proyecto en ``espacios``, con su plan y su fecha; los que fallaron, fuera.

    ``fuera_de_servicio``: también los que solo abrieron cabeceras, sin objetivo (022:RF-112).
    """
    vistos: dict[str, Path] = {}
    for espacio in espacios:
        espacio = Path(espacio)
        for ruta in (*espacio.glob('salida/ajuste_cabecera_aplicacion_*.json'),
                     *espacio.glob('runs/*/salida/ajuste_cabecera_aplicacion_*.json')):
            vistos.setdefault(str(ruta.resolve()).casefold(), ruta)
    ajustes = []
    for ruta in vistos.values():
        if _proyecto_de(ruta) != proyecto:
            continue
        try:
            informe = json.loads(ruta.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
        if informe.get('error') or informe.get('modo') not in (None, 'aplicar') or not (
                informe.get('objetivo') or (fuera_de_servicio and informe.get('fuera_de_servicio'))):
            continue
        plan_ruta = _plan_del_informe(ruta)
        try:
            plan = json.loads(plan_ruta.read_text(encoding='utf-8')) if plan_ruta.is_file() else {}
        except (OSError, ValueError):
            plan = {}
        ajustes.append({'informe': informe, 'plan': plan, 'fecha': ruta.stat().st_mtime, 'ruta': ruta})
    return ajustes


def fuera_de_servicio_anterior(proyecto: str, espacios: Iterable[Path] | None = None) -> dict[str, str]:
    """022:RF-112, RF-113: los alimentadores del proyecto que su última calibración aplicada dejó fuera de servicio, con
    su causa, en todos los espacios de la web (el proyecto de DIgSILENT es uno, 018); el calibrado después, no."""
    if espacios is None:
        from ..dominio.runtime_paths import raiz_datos_web

        raiz = raiz_datos_web()
        espacios = sorted(p for p in raiz.iterdir() if p.is_dir()) if raiz.is_dir() else []
    fuera: dict[str, str] = {}
    for ajuste in sorted(ajustes_del_proyecto(proyecto, espacios, fuera_de_servicio=True), key=lambda a: a['fecha']):
        if ajuste['informe'].get('objetivo'):
            fuera.pop(str(ajuste['informe'].get('feeder') or '').upper(), None)
        for f, d in (ajuste['informe'].get('fuera_de_servicio') or {}).items():
            fuera[str(f).upper()] = str((d or {}).get('causa') or 'sin medición de cabecera válida')
    return fuera


def _num(valor: Any) -> float | None:
    try:
        x = float(valor)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) else None


def _r(x: float | None, cifras: int) -> float | None:
    return None if x is None else round(x, cifras)


def _fp(p: float | None, q: float | None) -> float | None:
    if p is None or q is None or (p == 0 and q == 0):
        return None
    return round(abs(p) / math.hypot(p, q), 4)


def _tipo(informe: dict) -> tuple[str, str]:
    """(clave, texto) del ajuste: la calibración y cada recalibración tienen su propia fila (028:RF-47)."""
    tipo = (informe.get('tipo_ajuste') or {})
    clave = str(tipo.get('tipo') or 'CALIBRACION').upper()
    numero = tipo.get('numero')
    texto = 'Recalibración' if clave == 'RECALIBRACION' else 'Calibración'
    return clave, f'{texto} {numero}' if clave == 'RECALIBRACION' and numero else texto


def _fecha(segundos: float) -> str:
    from datetime import datetime
    return datetime.fromtimestamp(segundos).strftime('%Y-%m-%d %H:%M')


def _fijas_del_informe(informe: dict) -> dict[str, dict]:
    """Lo que la calibración escribió de cada cliente fijo (su derivación), por suministro."""
    por_cliente: dict[str, dict] = {}
    for sed in informe.get('sed') or []:
        if sed.get('origen') == 'escala':
            continue
        for d in sed.get('derivaciones') or []:
            if d.get('cliente') is not None:
                por_cliente[str(d['cliente'])] = {**d, 'sed': sed.get('sed')}
    return por_cliente


def datos_del_libro(ajustes: Sequence[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """Las filas de las dos hojas: el último ajuste de cada alimentador y tipo, y cuál es el vigente."""
    ultimo: dict[tuple[str, str], dict] = {}
    for a in sorted(ajustes, key=lambda a: a['fecha']):
        clave, _ = _tipo(a['informe'])
        ultimo[(str(a['informe'].get('feeder') or ''), clave)] = a
    vigente = {}
    for (feeder, _), a in ultimo.items():
        if feeder not in vigente or a['fecha'] > vigente[feeder]['fecha']:
            vigente[feeder] = a
    maximas, fijas = [], []
    for (feeder, _), a in sorted(ultimo.items(), key=lambda kv: (kv[0][0], kv[1]['fecha'])):
        informe, plan = a['informe'], a['plan']
        _, ajuste = _tipo(informe)
        es_vigente = 'sí' if vigente[feeder] is a else 'no'
        obj = informe.get('objetivo') or {}
        p, q = _num(obj.get('kw')), _num(obj.get('kvar'))
        tension = informe.get('tension_fuente') or plan.get('tension_fuente') or {}
        escritas = _fijas_del_informe(informe)
        clientes = [c for c in plan.get('clientes') or [] if c.get('codigo') is not None]
        codigos = [str(c['codigo']) for c in clientes] or list(escritas)
        p_fijas = sum(_num(escritas.get(c, {}).get('p_kw')) or 0.0 for c in codigos)
        q_fijas = sum(_num(escritas.get(c, {}).get('q_kvar')) or 0.0 for c in codigos)
        maximas.append({
            'Alimentador': feeder, 'Ajuste': ajuste, 'Vigente': es_vigente, 'Medidor': obj.get('medidor'),
            'Fecha y hora de la máxima': obj.get('fecha'), 'P (kW)': _r(p, 2), 'Q (kvar)': _r(q, 2),
            'S (kVA)': round(math.hypot(p, q), 2) if p is not None and q is not None else None,
            'fp': _fp(p, q), 'Carácter': None if q is None else ('capacitivo' if q < 0 else 'inductivo'),
            'Tensión en barra (kV)': _r(_num(tension.get('kv')), 3),
            'Tensión en barra (p.u.)': _r(_num(tension.get('pu')), 4),
            'Tensión nominal (kV)': _num(tension.get('nominal_kv')),
            'Medida de tensión': (f"{tension.get('medidor')}: {tension.get('columna')}"
                                  if tension.get('origen') == 'medida' else tension.get('origen')),
            'Criterio de fijas': informe.get('criterio_fijas') or plan.get('criterio_fijas'),
            'Clientes fijos': len(codigos), 'P de fijas (kW)': round(p_fijas, 2), 'Q de fijas (kvar)': round(q_fijas, 2),
            # El 01-12 la calibración de Pisco se aplicó y no quedó válida («no es válida por AL108, PA110»): el libro
            # lo dice con lo que devolvió la validación, sin darla por buena.
            'Cuadra': 'sí' if informe.get('cuadrado') else 'no',
            'Estado': informe.get('status') or ('OK' if informe.get('cuadrado') else informe.get('motivo')),
            'Fecha del ajuste': _fecha(a['fecha']),
            'Proyecto': informe.get('project')})
        datos_cliente = {str(c['codigo']): c for c in clientes}
        for codigo in codigos:
            c, d = datos_cliente.get(codigo, {}), escritas.get(codigo, {})
            pc = _num(d.get('p_kw')) if d else _num(c.get('p_registro_kw'))
            qc = _num(d.get('q_kvar')) if d else _num(c.get('q_registro_kvar'))
            fijas.append({
                'Alimentador': feeder, 'Ajuste': ajuste, 'Vigente': es_vigente, 'Suministro': codigo,
                'Nombre': c.get('nombre'), 'SED': c.get('sed') or d.get('sed'),
                'Alimentador del libro': c.get('radial_libro') or c.get('radial'),
                'Alimentador en la red': c.get('radial_fuente') or feeder,
                'Fecha y hora del registro': d.get('fecha') or c.get('fecha_registro'),
                'P (kW)': _r(pc, 2), 'Q (kvar)': _r(qc, 2), 'fp': _fp(pc, qc), 'Método': d.get('metodo'),
                'Pot. máxima del mes (kW)': _r(_num(c.get('pot')), 2),
                'EA del mes (kWh)': _r(_num(c.get('ea') or d.get('ea')), 1),
                'ERI del mes (kvarh)': _r(_num(c.get('eri') or d.get('eri')), 1),
                'A su máxima': 'sí' if c.get('a_su_maxima') else 'no',
                'Nota': '; '.join(x for x in (c.get('nota_asignacion'), c.get('motivo')) if x) or None})
    return {'maximas': maximas, 'fijas': fijas}


def escribir_libro(datos: dict[str, list[dict[str, Any]]], destino: Path | str) -> Path:
    """Las dos hojas, con la cabecera fija y el autofiltro; se escribe a un temporal y se reemplaza (001:RF-5)."""
    from openpyxl import Workbook
    from openpyxl.styles import Font
    from openpyxl.utils import get_column_letter

    destino = Path(destino)
    libro = Workbook()
    for n, (titulo, columnas, filas) in enumerate(((HOJA_MAXIMAS, COLUMNAS_MAXIMAS, datos['maximas']),
                                                   (HOJA_FIJAS, COLUMNAS_FIJAS, datos['fijas']))):
        hoja = libro.active if n == 0 else libro.create_sheet()
        hoja.title = titulo
        hoja.append(list(columnas))
        for celda in hoja[1]:
            celda.font = Font(bold=True)
        for fila in filas:
            hoja.append([fila.get(c) for c in columnas])
        for i, columna in enumerate(columnas, 1):
            ancho = max([len(str(columna))] + [len(str(f.get(columna) or '')) for f in filas])
            hoja.column_dimensions[get_column_letter(i)].width = min(max(ancho + 2, 8), 60)
        hoja.freeze_panes = 'B2'
        hoja.auto_filter.ref = hoja.dimensions
    destino.parent.mkdir(parents=True, exist_ok=True)
    temporal = destino.with_name(destino.name + '.tmp')
    libro.save(temporal)
    temporal.replace(destino)
    return destino


def libro_del_proyecto(proyecto: str, espacios: Iterable[Path], destino: Path | str) -> dict[str, Any]:
    """Reúne, escribe y resume: cuántos alimentadores y clientes fijos lleva el libro."""
    datos = datos_del_libro(ajustes_del_proyecto(proyecto, espacios))
    if not datos['maximas']:
        raise ValueError(f'El proyecto {proyecto} no tiene ninguna calibración aplicada.')
    ruta = escribir_libro(datos, destino)
    return {'libro': str(ruta), 'alimentadores': len({f['Alimentador'] for f in datos['maximas']}),
            'filas_maximas': len(datos['maximas']), 'clientes_fijos': len(datos['fijas'])}

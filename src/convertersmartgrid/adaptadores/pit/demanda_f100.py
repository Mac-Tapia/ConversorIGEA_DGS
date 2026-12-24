"""Las cargas concentradas del PIT, desde las máximas por barra y año del F-100 (114:RF-82 a RF-84).

Por qué. El 2026-12-03 el usuario aclaró: «el PIT solo trabaja con máximas demandas en las barras, y los alimentadores
están modelados en DIgSILENT como carga concentrada, y esto debe estar vinculado con el formato 100». El modelo oficial
del Área de Demanda (el .pfd del PIT, p. ej. el del AD08) es la red de AT y MAT con las barras de MT de cada SET; en cada
barra, una carga concentrada (``ElmLod``) con la máxima de ese año. La propuesta del AD08 (pág. 101, «3.2 Metodología»)
lo dice así: la cargabilidad de los transformadores con la potencia NO coincidente por SET (F-120) y factor de potencia
0,95 de la Norma Tarifas, y el flujo (líneas, tensiones, N-1) con la demanda COINCIDENTE del sistema (F-121).

Un solo origen. Lo que lee el diagnóstico, la escalera, el oráculo y la confirmación en DIgSILENT es esta demanda, y cada
carga lleva su traza a la celda del formato (libro, hoja, fila y columna del año): cambiar una celda del F-100 cambia la
carga y el diagnóstico (RF-83). Ninguna red de MT entra (RF-84): la fila del formato es la carga de la barra, no la suma
de unos alimentadores convertidos.

Enganche. ``diagnostico.diagnosticar`` (de la tarjeta de fases, en solo lectura) recibe filas por alimentador y las suma
por SET con ``agregar_demanda``. :func:`filas_y_area` da esas filas y un ``AreaPit`` en el que cada SET tiene un solo
«alimentador», la carga concentrada del F-100: el diagnóstico de hoy la toma sin cambios. Cuando la red del área trae
varias barras de carga por SET (el .pfd: una por tensión), el integrador debe dejar a ``diagnosticar`` recibir la
demanda ya armada (``demanda=`` en lugar de ``filas``) y pasarle :attr:`CargasF100.por_anio`; hasta entonces las barras de
una misma SET se suman en su barra de carga y la traza lo dice.
"""
from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from typing import Any

from ...aplicacion.pit.red_area import RedArea
from ...dominio.pit import PitError
from ...dominio.pit.norma import q_con_factor

__all__ = ['CargasF100', 'FORMATO_FLUJO', 'FORMATO_TRANSFORMADORES', 'cargas_del_f100', 'filas_y_area']

#: El formato de la demanda coincidente con el sistema, la del flujo (pág. 101 de la propuesta del AD08, paso 2 y 3).
FORMATO_FLUJO = 'F-121'
#: El de la no coincidente por barra, la de la cargabilidad de los transformadores (paso 1).
FORMATO_TRANSFORMADORES = 'F-120'
#: Prefijo de la clave de «alimentador» con que la carga concentrada entra en el diagnóstico de hoy.
PREFIJO = 'F100'


def _normal(v: Any) -> str:
    t = unicodedata.normalize('NFKD', str(v or '')).encode('ascii', 'ignore').decode().upper()
    t = re.sub(r'\b(S\.?\s*E\.?\s*T?\.?|SET|SUBESTACION)\b', ' ', t)
    return re.sub(r'[^A-Z0-9]+', ' ', t).strip()


@dataclass
class CargasF100:
    codigo: str
    libro: str
    sha256: str
    #: Año → barra de la red → (P MW, Q Mvar): la misma forma que ``diagnostico.agregar_demanda``.
    por_anio: dict[int, dict[str, tuple[float, float]]] = field(default_factory=dict)
    #: Barra de la red → las celdas del formato que forman su carga, por año: ``{anio: [{hoja, fila, columna, valor}]}``.
    traza: dict[str, dict[int, list[dict[str, Any]]]] = field(default_factory=dict)
    #: Filas del formato que no son de ninguna SET del área (de otra área o sin barra en la red).
    fuera: list[dict[str, Any]] = field(default_factory=list)
    #: SET del área sin ninguna fila en el formato.
    sin_fila: list[str] = field(default_factory=list)
    avisos: list[str] = field(default_factory=list)


def _barras_por_set(red: RedArea) -> dict[str, list[dict[str, Any]]]:
    out: dict[str, list[dict[str, Any]]] = {}
    for b in red.de_tipo('barra'):
        if b.get('rol') == 'carga' and b.get('set'):
            out.setdefault(_normal(b['set']), []).append(b)
    return out


def _sumar(out: CargasF100, formato: Mapping[str, Any], f: Mapping[str, Any], barra: Mapping[str, Any],
           anios: list[int], columnas: Mapping[int, Any], factor_potencia: float | None, parte: float) -> None:
    """La fila ``f`` del formato, o su ``parte``, en la carga de ``barra``, con la traza de cada celda."""
    for anio, valor in zip(anios, f.get('serie') or []):
        if valor is None:
            continue
        propio = float(valor) * parte
        p, q = out.por_anio.setdefault(anio, {}).get(barra['id'], (0.0, 0.0))
        q += q_con_factor(propio, factor_potencia) if factor_potencia is not None else 0.0
        out.por_anio[anio][barra['id']] = (p + propio, q)
        out.traza.setdefault(barra['id'], {}).setdefault(anio, []).append(
            {'libro': out.libro, 'hoja': formato.get('hoja'), 'fila': f.get('fila'), 'columna': columnas.get(anio),
             'set': f.get('set'), 'barra': f.get('barra'), 'tension_kv': f.get('tension_kv'), 'valor_mw': float(valor),
             **({'parte': parte} if parte != 1.0 else {})})


def cargas_del_f100(formato: Mapping[str, Any], red: RedArea, *, factor_potencia: float | None = None) -> CargasF100:
    """Las cargas concentradas de la red del área desde un formato por barra ya leído
    (``reproduccion.leer_formato_publicado``: el F-121 para el flujo, el F-120 para los transformadores).

    Cada fila del formato va a la barra de carga de su SET con la misma tensión; si la SET tiene una sola barra de carga,
    a esa (y si eran varias filas, sumadas, con la traza de cada una). 107:RF-243: si alguna barra de la red dice qué
    código del F-121 lleva (``barra_f121``), manda el código: dos barras de 10 kV de una misma SET no se distinguen por
    su tensión. La Q sale del factor de potencia de la norma
    (12.1.8.c, ``pit.factor_potencia_barras_mt``): el formato da MW. Sin factor, Q = 0 y se avisa.
    """
    if formato.get('forma') != 'por_barra':
        raise PitError(f'{formato.get("codigo")}: no es un formato por barra (SISTEMA, SET, BARRA y una serie por año)')
    out = CargasF100(str(formato.get('codigo')), str(formato.get('libro')), str(formato.get('sha256')))
    barras = _barras_por_set(red)
    anios = [int(a) for a in formato.get('anios') or []]
    columnas = {int(a): c for a, c in (formato.get('columnas') or {}).items()}
    if factor_potencia is None:
        out.avisos.append('sin el factor de potencia de las barras de MT de la norma (12.1.8.c): Q = 0')
    usadas: set[str] = set()
    por_codigo: dict[str, list[dict[str, Any]]] = {}
    for b in red.de_tipo('barra'):
        if b.get('barra_f121') and b.get('set'):
            por_codigo.setdefault(str(b['barra_f121']).strip(), []).append(b)
    for f in formato.get('filas') or []:
        propias = por_codigo.get(str(f.get('barra') or '').strip())
        candidatas = barras.get(_normal(f.get('set')))
        if propias:
            for b in propias:
                parte = float(b.get('parte_f121') or 1.0)
                usadas.add(_normal(b['set']))
                _sumar(out, formato, f, b, anios, columnas, factor_potencia, parte)
            continue
        if por_codigo:
            out.fuera.append({'set': f.get('set'), 'barra': f.get('barra'), 'fila': f.get('fila'),
                              'motivo': 'ninguna barra de la red lleva su código del F-121'})
            continue
        if not candidatas:
            out.fuera.append({'set': f.get('set'), 'barra': f.get('barra'), 'fila': f.get('fila'),
                              'motivo': 'su SET no tiene barra de carga en la red del área'})
            continue
        kv = f.get('tension_kv')
        misma = [b for b in candidatas if kv is not None and abs(float(b.get('kv') or 0) - float(kv)) < 0.5]
        if len(misma) == 1:
            barra = misma[0]
        elif len(candidatas) == 1:
            barra = candidatas[0]
            if kv is not None and not misma:
                out.avisos.append(f'{f.get("set")} {f.get("barra")} ({kv:g} kV): la red del área tiene una sola barra de '
                                  f'carga en su SET ({barra["id"]}, {float(barra.get("kv") or 0):g} kV); se suma en ella')
        else:
            out.fuera.append({'set': f.get('set'), 'barra': f.get('barra'), 'fila': f.get('fila'),
                              'motivo': f'varias barras de carga en su SET y ninguna de {kv} kV'})
            continue
        usadas.add(_normal(f.get('set')))
        _sumar(out, formato, f, barra, anios, columnas, factor_potencia, 1.0)
    out.sin_fila = sorted(b[0]['set'] for s, b in barras.items() if s not in usadas)
    if out.sin_fila:
        out.avisos.append(f'las SET {out.sin_fila} no tienen fila en el {out.codigo}: su barra queda sin carga')
    out.por_anio = {a: dict(sorted(v.items())) for a, v in sorted(out.por_anio.items())}
    return out


def filas_y_area(cargas: CargasF100, area: Any, red: RedArea) -> tuple[Any, list[dict[str, Any]]]:
    """Un ``AreaPit`` y unas filas con las que ``diagnostico.diagnosticar`` (y ``agregar_demanda``) arman exactamente
    las cargas del F-100: cada SET con un solo «alimentador», ``F100:<barra>``, que es su carga concentrada. Ninguna red
    de MT entra (114:RF-84)."""
    set_de_barra = {b['id']: str(b['set']) for b in red.de_tipo('barra') if b.get('set')}
    por_set: dict[str, list[str]] = {}
    filas = []
    for anio, por_barra in cargas.por_anio.items():
        for barra, (p, q) in por_barra.items():
            s = set_de_barra[barra]
            clave = f'{PREFIJO}:{barra}'
            if clave not in por_set.setdefault(s, []):
                por_set[s].append(clave)
            filas.append({'alimentador': clave, 'anio_calendario': int(anio), 'p_kw': p * 1000.0, 'q_kvar': q * 1000.0,
                          'origen': f'{cargas.codigo} {cargas.libro}'})
    nuevo = replace(area, set_alimentadores={s: tuple(v) for s, v in sorted(por_set.items())})
    return nuevo, filas

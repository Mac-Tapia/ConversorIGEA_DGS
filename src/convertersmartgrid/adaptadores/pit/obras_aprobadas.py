"""Las obras de un PIT aprobado, leídas de su F-300/F-400, como proyectos vinculantes y como antecedente (114:RF-85 a
RF-87).

Por qué. El 2026-12-03 el usuario pidió revisar «qué obras hay por módulos» en los PIT ya aprobados que se tienen
descargados, «y eso debería servir como antecedente; además estos deberían ser proyectos vinculantes». El libro
F-300_400 del expediente trae, por alternativa, el F-305 («Base de datos de los elementos»: año, titular, código e
instalación del elemento, su módulo estándar, tensión, nivel, longitud y costo) y la hoja «RESUMEN MODULOS …» con el
costo de cada módulo de la Base de Datos que usó (la propuesta del AD08 cita la actualizada por la RCD 041-2023, pág.
100). Lo que lee este módulo:

- :func:`leer_obras_del_plan`: las filas del F-305 de una alternativa, con su hoja y su fila;
- :func:`tabla_de_modulos_del_plan`: la tabla de costos de transmisión del «RESUMEN MODULOS», para costear con el mismo
  ``valorar_obra`` y comprobar que el costo por módulo coincide con el del F-305;
- :func:`vinculantes_del_plan`: las obras del plan agrupadas por año e instalación, con origen ``pit_aprobado``: la
  escalera del PIT (``escalera.escalera_pit``) no las vuelve a proponer y las da por hechas desde su año.

Los datos del expediente son de la distribuidora: no se escriben en git; las pruebas reales los leen por su variable.
"""
from __future__ import annotations

import hashlib
import re
import unicodedata
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from ...aplicacion.costos_fuentes import Costo, FuenteCostos, TablaCostos
from ...aplicacion.demanda_medida import abrir_libro, filas_de_hoja
from ...dominio.pit import PitError

__all__ = ['ESCALON_DEL_ELEMENTO', 'leer_obras_del_plan', 'tabla_de_modulos_del_plan', 'vinculantes_del_plan']

#: El escalón de la escalera del PIT de cada tipo de elemento del F-305 (lo demás, celdas o equipos, no es escalón).
ESCALON_DEL_ELEMENTO = {'TRANSFORMADOR': 'transformador', 'LINEA': 'terna', 'COMPENSACION': 'compensacion',
                        'BANCO': 'compensacion', 'CAPACITOR': 'compensacion'}
_CAMPOS = {'anio': ('ANO',), 'titular': ('TITULAR',), 'codigo': ('CODIGO',), 'nombre': ('NOMBRE',),
           'instalacion': ('INSTALACION',), 'elemento': ('ELEMENTO',), 'modulo': ('MODULO',), 'kv': ('KV',),
           'nivel': ('NIVEL',), 'longitud_km': ('LONGITUD',)}


def _n(v: Any) -> str:
    t = unicodedata.normalize('NFKD', str(v or '')).encode('ascii', 'ignore').decode().upper()
    return re.sub(r'\s+', ' ', re.sub(r'\(.*?\)', ' ', t)).strip()


def _num(v: Any) -> float | None:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def _hoja(libro: Any, prefijo: str, alternativa: str | None, nombre: str) -> str:
    hojas = [h for h in libro.sheet_names if _n(h).startswith(_n(prefijo))
             and (alternativa is None or _n(alternativa) in _n(h))]
    if not hojas:
        raise PitError(f'{nombre}: ninguna hoja {prefijo}' + (f' de la {alternativa}' if alternativa else ''))
    if len(hojas) > 1 and alternativa is None:
        raise PitError(f'{nombre}: varias hojas {prefijo} ({", ".join(hojas)}); diga la alternativa')
    return hojas[0]


def leer_obras_del_plan(ruta: Path | str, *, alternativa: str | None = None, prefijo: str = 'F-305') -> dict[str, Any]:
    """Las obras del F-305 de ``alternativa`` («Alt1», «Alt2»; sin ella, la única hoja F-305): cada una con ``anio``,
    ``titular``, ``codigo``, ``nombre``, ``instalacion``, ``elemento``, ``modulo``, ``kv``, ``nivel``, ``longitud_km``,
    ``total`` (el costo de inversión total del elemento) y su ``fila``; la cabecera se busca por su rótulo."""
    ruta = Path(ruta)
    libro = abrir_libro(ruta)
    hoja = _hoja(libro, prefijo, alternativa, ruta.name)
    filas = filas_de_hoja(libro, hoja)
    cab = next((i for i, f in enumerate(filas) if any(_n(c).startswith('ANO') for c in f)
                and any(_n(c) == 'TITULAR' for c in f)), None)
    if cab is None:
        raise PitError(f'{ruta.name}, {hoja}: sin la fila de cabecera (Año y Titular)')
    col: dict[str, int] = {}
    for i, c in enumerate(filas[cab]):
        r = _n(c)
        for campo, prefijos in _CAMPOS.items():
            if campo not in col and any(r.startswith(p) for p in prefijos):
                col[campo] = i
    arriba = filas[cab - 1] if cab else []
    total = next((i for i, c in enumerate(arriba) if _n(c) == 'TOTAL'), None)
    faltan = [c for c in ('anio', 'instalacion', 'elemento', 'modulo') if c not in col]
    if faltan:
        raise PitError(f'{ruta.name}, {hoja}: la cabecera no trae {", ".join(faltan)}')
    obras = []
    for k in range(cab + 1, len(filas)):
        f = filas[k]
        anio = _num(f[col['anio']]) if col['anio'] < len(f) else None
        modulo = str(f[col['modulo']]).strip() if col['modulo'] < len(f) and f[col['modulo']] else ''
        if anio is None or not modulo:
            continue
        o: dict[str, Any] = {c: (f[i] if i < len(f) else None) for c, i in col.items()}
        o.update(anio=int(anio), modulo=modulo, kv=_num(o.get('kv')), longitud_km=_num(o.get('longitud_km')),
                 total=_num(f[total]) if total is not None and total < len(f) else None, fila=k + 1, hoja=hoja)
        for c in ('titular', 'codigo', 'nombre', 'instalacion', 'elemento', 'nivel'):
            o[c] = str(o.get(c) or '').strip()
        o['escalon'] = next((v for p, v in ESCALON_DEL_ELEMENTO.items() if _n(o['elemento']).startswith(p)), None)
        obras.append(o)
    return {'libro': ruta.name, 'hoja': hoja, 'sha256': hashlib.sha256(ruta.read_bytes()).hexdigest(), 'obras': obras}


def tabla_de_modulos_del_plan(ruta: Path | str, *, resolucion: str, anio: int, url: str, fecha_descarga: str,
                              moneda: str = 'USD', prefijo: str = 'RESUMEN MODULOS') -> TablaCostos:
    """La tabla de costos de transmisión de la hoja «RESUMEN MODULOS» del libro F-300_400 (código y total de cada
    módulo). ``resolucion`` es la de la Base de Datos que cita el expediente (la RCD 041-2023-OS/CD en el AD08): se
    declara, no se deduce del libro, igual que la página de donde se descargó (`url`) y cuándo (072:RF-9)."""
    ruta = Path(ruta)
    libro = abrir_libro(ruta)
    hoja = _hoja(libro, prefijo, None, ruta.name)
    filas = filas_de_hoja(libro, hoja)
    cab = next((i for i, f in enumerate(filas) if any(_n(c) == 'CODIGO' for c in f)), None)
    if cab is None:
        raise PitError(f'{ruta.name}, {hoja}: sin la columna CODIGO')
    rot = [_n(c) for c in filas[cab]]
    i_cod = rot.index('CODIGO')
    i_tot = next((i for i, r in enumerate(rot) if r.startswith('TOTAL')), None)
    i_desc = next((i for i, r in enumerate(rot) if r.startswith('DESCRIPCION')), None)
    if i_tot is None:
        raise PitError(f'{ruta.name}, {hoja}: sin la columna TOTAL COSTO MODULO')
    fuente = FuenteCostos(f'{hoja} ({ruta.name})', 'transmision', resolucion, int(anio), moneda, url, fecha_descarga,
                          hashlib.sha256(ruta.read_bytes()).hexdigest())
    tabla: dict[tuple[str, str, str, str], Costo] = {}
    for k in range(cab + 1, len(filas)):
        f = filas[k]
        codigo = str(f[i_cod]).strip() if i_cod < len(f) and f[i_cod] else ''
        total = _num(f[i_tot]) if i_tot < len(f) else None
        if not codigo or total is None:
            continue
        nombre = str(f[i_desc]).strip() if i_desc is not None and i_desc < len(f) else codigo
        tabla[(codigo, '', '', '')] = Costo(codigo, '', '', '', nombre, {'total': total}, fuente)
    return TablaCostos(fuente, tabla)


def vinculantes_del_plan(plan: Mapping[str, Any], *, cambios_de: Mapping[str, Iterable[Mapping[str, Any]]] | None = None,
                         origen: str = 'pit_aprobado') -> list[dict[str, Any]]:
    """Las obras del plan como vinculantes de la escalera del PIT, una por año e instalación: ``{nombre, anio, origen,
    instalacion, obras, escalones, cambios}``. ``cambios_de`` (instalación → altas en la red del área) lo da quien
    tiene el modelo: en el .pfd oficial las obras aprobadas ya están en los casos de cada año; sin él, la vinculante no
    cambia la red del motor abierto, pero su instalación y su escalón no se vuelven a proponer."""
    grupos: dict[tuple[int, str], list[dict[str, Any]]] = {}
    for o in plan.get('obras') or []:
        grupos.setdefault((int(o['anio']), str(o['instalacion'])), []).append(o)
    out = []
    for (anio, inst), obras in sorted(grupos.items()):
        out.append({'nombre': f'{origen}:{anio}:{inst}', 'anio': anio, 'origen': origen, 'instalacion': inst,
                    'obras': [{k: o.get(k) for k in ('codigo', 'nombre', 'elemento', 'modulo', 'kv', 'total', 'fila')}
                              for o in obras],
                    'escalones': sorted({o['escalon'] for o in obras if o.get('escalon')}),
                    'cambios': list((cambios_de or {}).get(inst) or ()),
                    'fuente': {'libro': plan.get('libro'), 'hoja': plan.get('hoja'), 'sha256': plan.get('sha256')}})
    return out

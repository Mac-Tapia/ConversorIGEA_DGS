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

__all__ = ['ESCALON_DEL_ELEMENTO', 'analisis_de_minimo_costo', 'episodios_de_la_reproduccion', 'expediente_del_f100',
           'leer_alternativa', 'leer_f205', 'leer_lineas_del_plan', 'leer_obras_del_plan', 'plan_del_expediente',
           'reproducir_pit_aprobado',
           'tabla_de_modulos_del_plan', 'vinculantes_del_plan']

#: El escalón de la escalera del PIT de cada tipo de elemento del F-305 (lo demás, celdas o equipos, no es escalón).
ESCALON_DEL_ELEMENTO = {'TRANSFORMADOR': 'transformador', 'LINEA': 'terna', 'COMPENSACION': 'compensacion',
                        'BANCO': 'compensacion', 'CAPACITOR': 'compensacion',
                        # 114:RF-141: el F-305 de una alternativa del análisis de mínimo costo del AD08 escribe «TP» y
                        # «BC» donde el del plan escribe «Transformador» y «Banco»; sin ellas la SET nueva no tenía
                        # escalón y no competía con la ampliación.
                        'TP': 'transformador', 'BC': 'compensacion'}
_COMPONENTES = ('ME', 'MN', 'ALUMINIO', 'COBRE')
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
    # 114:RF-141: los cuatro componentes del «Costo de Inversión Total» (ME, MN, aluminio, cobre) justo antes del total,
    # rotulados en la fila bajo la cabecera; con ellos se explica por qué dos libros dan otro costo al mismo módulo.
    abajo = [_n(c) for c in filas[cab + 1]] if cab + 1 < len(filas) else []
    componentes = ({n: total - 4 + k for k, n in enumerate(_COMPONENTES)}
                   if total is not None and total >= 4 and abajo[total - 4:total] == list(_COMPONENTES) else {})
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
                 total=_num(f[total]) if total is not None and total < len(f) else None, fila=k + 1, hoja=hoja,
                 componentes={n: _num(f[i]) for n, i in componentes.items() if i < len(f)})
        for c in ('titular', 'codigo', 'nombre', 'instalacion', 'elemento', 'nivel'):
            o[c] = str(o.get(c) or '').strip()
        o['escalon'] = next((v for p, v in ESCALON_DEL_ELEMENTO.items() if _n(o['elemento']).startswith(p)), None)
        obras.append(o)
    return {'libro': ruta.name, 'hoja': hoja, 'sha256': hashlib.sha256(ruta.read_bytes()).hexdigest(), 'obras': obras}


def leer_lineas_del_plan(ruta: Path | str, *, alternativa: str | None = None) -> list[dict[str, Any]]:
    """107:RF-308: los tramos del F-301, que dice lo que el F-305 calla: las SET de sus extremos, sus ternas y el factor de
    costo del segundo circuito de una torre de doble terna (num. 16.5 de la Norma Tarifas)."""
    ruta = Path(ruta)
    libro = abrir_libro(ruta)
    hoja = _hoja(libro, 'F-301', alternativa, ruta.name)
    filas = filas_de_hoja(libro, hoja)
    pie = next((i for i, f in enumerate(filas) if any('LLEGADA' in _n(c) for c in f)), None)
    if pie is None:
        raise PitError(f'{ruta.name}, {hoja}: sin la cabecera de los extremos del tramo (S.E. Llegada)')
    # La cabecera ocupa tres filas y cada columna reparte su rótulo entre ellas.
    ancho = max(len(f) for f in filas[max(pie - 2, 0):pie + 1])
    rotulos = [' '.join(t for f in filas[max(pie - 2, 0):pie + 1] if i < len(f) and (t := _n(f[i]))) for i in range(ancho)]
    busca = {'anio': lambda r: r.startswith('ANO'), 'desde': lambda r: 'INICIO' in r, 'hasta': lambda r: 'LLEGADA' in r,
             'kv': lambda r: r.startswith('TENSION'), 'ternas': lambda r: 'TERNAS' in r,
             'longitud_km': lambda r: r.startswith('LONGITUD'), 'modulo': lambda r: r == 'MODULO',
             'factor': lambda r: r.startswith('FACTOR')}
    col = {k: next((i for i, r in enumerate(rotulos) if es(r)), None) for k, es in busca.items()}
    if faltan := [k for k, i in col.items() if i is None]:
        raise PitError(f'{ruta.name}, {hoja}: la cabecera no trae {", ".join(faltan)}')
    out = []
    for k, f in enumerate(filas[pie + 1:], pie + 2):
        d = {c: (f[i] if i < len(f) else None) for c, i in col.items()}
        if _num(d['anio']) is None or not d['modulo']:
            continue
        out.append({'anio': int(d['anio']), 'desde': str(d['desde'] or '').strip(), 'hasta': str(d['hasta'] or '').strip(),
                    'modulo': str(d['modulo']).strip(), 'kv': _num(d['kv']), 'longitud_km': _num(d['longitud_km']),
                    'ternas': int(_num(d['ternas']) or 1), 'factor': _num(d['factor']) or 1.0, 'fila': k, 'hoja': hoja})
    return out


def _modulos_del_libro(ruta: Path, prefijo: str = 'RESUMEN MODULOS') -> tuple[str, list[tuple[str, str, float]]]:
    """(hoja, [(código, descripción, total)]) de la hoja «RESUMEN MODULOS» de un libro F-300_400."""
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
    modulos = []
    for f in filas[cab + 1:]:
        codigo = str(f[i_cod]).strip() if i_cod < len(f) and f[i_cod] else ''
        total = _num(f[i_tot]) if i_tot < len(f) else None
        if not codigo or total is None:
            continue
        modulos.append((codigo, str(f[i_desc]).strip() if i_desc is not None and i_desc < len(f) else codigo, total))
    return hoja, modulos


def tabla_de_modulos_del_plan(ruta: Path | str, *, resolucion: str, anio: int, url: str, fecha_descarga: str,
                              moneda: str = 'USD', prefijo: str = 'RESUMEN MODULOS') -> TablaCostos:
    """La tabla de costos de transmisión de la hoja «RESUMEN MODULOS» del libro F-300_400 (código y total de cada
    módulo). ``resolucion`` es la de la Base de Datos que cita el expediente (la RCD 041-2023-OS/CD en el AD08): se
    declara, no se deduce del libro, igual que la página de donde se descargó (`url`) y cuándo (072:RF-9)."""
    ruta = Path(ruta)
    hoja, modulos = _modulos_del_libro(ruta, prefijo)
    fuente = FuenteCostos(f'{hoja} ({ruta.name})', 'transmision', resolucion, int(anio), moneda, url, fecha_descarga,
                          hashlib.sha256(ruta.read_bytes()).hexdigest())
    tabla: dict[tuple[str, str, str, str], Costo] = {
        (codigo, '', '', ''): Costo(codigo, '', '', '', nombre, {'total': total}, fuente)
        for codigo, nombre, total in modulos}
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


# ------------------------------------------------------------------ 114:RF-141 (T41): reproducción del PIT aprobado
#: Diferencia relativa que todavía es «igual» entre dos cifras del expediente (redondeos de sus libros).
TOLERANCIA_REL = 0.005
#: Diferencia de longitud que todavía es «igual» (km).
TOLERANCIA_KM = 0.01
_ALT = re.compile(r'\bALT(?:ERNATIVA)?\s*([0-9]+)\b')


def _alt(texto: Any) -> str | None:
    """«Alternativa 1», «F-305 Alt1», «F-300_400_SE_X_Alt2» → «Alt1» / «Alt2»."""
    m = _ALT.search(_n(texto).replace('_', ' '))
    return f'Alt{int(m.group(1))}' if m else None


def _sha(ruta: Path) -> str:
    return hashlib.sha256(ruta.read_bytes()).hexdigest()


def _anio_base(filas: list[list[Any]]) -> int | None:
    """El primer año de una fila con cinco o más años seguidos (la cabecera de las pérdidas del F-205)."""
    for f in filas:
        # Un año es un entero de cuatro cifras: sin un rango de años fijo en el código (107:RF-11).
        anios = [int(c) for c in f if _num(c) is not None and float(c).is_integer() and len(str(abs(int(c)))) == 4]
        for i in range(len(anios) - 4):
            if all(anios[i + k + 1] - anios[i + k] == 1 for k in range(4)):
                return anios[i]
    return None


def leer_f205(ruta: Path | str) -> dict[str, Any]:
    """El F-205 «Selección de alternativa óptima» de un análisis de mínimo costo: cada alternativa con su inversión,
    OyM, pérdidas y costo total (valor presente), la seleccionada, la tasa y el horizonte que declara, y el año base de
    su valor presente (el primero de la tabla de pérdidas de sus hojas)."""
    ruta = Path(ruta)
    libro = abrir_libro(ruta)
    hoja = _hoja(libro, 'F-205', None, ruta.name)
    alternativas: dict[str, dict[str, Any]] = {}
    seleccionada = None
    area = sistema = descripcion = ''
    horizonte = None
    for k, f in enumerate(filas_de_hoja(libro, hoja), 1):
        textos = [str(c).strip() for c in f if isinstance(c, str) and str(c).strip()]
        nums = [float(c) for c in f if _num(c) is not None]
        if not textos:
            continue
        primero = _n(textos[0])
        m = re.search(r'HORIZONTE DE (\d+) ANO', primero)
        if m:
            horizonte = int(m.group(1))
        if primero.startswith('AREA DE DEMANDA'):
            area = textos[0].split(':', 1)[1].strip() if ':' in textos[0] else ''
        elif primero.startswith('SISTEMA ELECTRICO'):
            sistema = textos[0].split(':', 1)[1].strip() if ':' in textos[0] else ''
        elif primero.startswith('ALTERNATIVA SEL'):
            seleccionada = _alt(textos[1]) if len(textos) > 1 else None
        elif re.fullmatch(r'ALTERNATIVA \d+', primero) and len(nums) >= 4:
            inversion, oym, perdidas, total = nums[-4:]
            alternativas[_alt(primero) or primero] = {'inversion': inversion, 'oym': oym, 'perdidas': perdidas,
                                                      'costo_total': total, 'fila': k}
        elif re.match(r'ALTERNATIVA \d+\s*:', primero):
            descripcion = textos[0]
    tasa = anio_base = None
    for h in libro.sheet_names:
        if h == hoja:
            continue
        filas = filas_de_hoja(libro, h)
        anio_base = anio_base or _anio_base(filas)
        for f in filas:
            for i, c in enumerate(f):
                if tasa is None and _n(c).startswith('TASA DE ACTUALIZACION'):
                    tasa = next((float(x) for x in f[i + 1:] if _num(x) is not None), None)
    if not alternativas:
        raise PitError(f'{ruta.name}, {hoja}: sin filas «Alternativa n» con su costo')
    return {'libro': ruta.name, 'hoja': hoja, 'sha256': _sha(ruta), 'area': area, 'sistema': sistema,
            'alternativas': alternativas, 'seleccionada': seleccionada, 'descripcion': descripcion, 'tasa': tasa,
            'horizonte_anios': horizonte, 'anio_base': anio_base}


def _con_costo(plan: Mapping[str, Any]) -> bool:
    return sum(o.get('total') or 0.0 for o in plan.get('obras') or ()) > 0


def leer_alternativa(ruta: Path | str, alternativa: str | None = None) -> dict[str, Any]:
    """Las obras del F-305 de un libro con costos. Las hojas F-305 sin ningún costo son plantillas de otro plan (el
    expediente real trae, tras la Alt1 de cada libro, una «F-305 Alt2» con las obras del PIT anterior y costo cero):
    no se toman y se avisa. Con ``alternativa``, la hoja de esa alternativa si tiene costos; si no, la única otra con
    costos (el libro de la Alt2 de una SET la rotula «F-305 Alt1»), y se avisa."""
    ruta = Path(ruta)
    libro = abrir_libro(ruta)
    hojas = [h for h in libro.sheet_names if _n(h).startswith('F-305')]
    if not hojas:
        raise PitError(f'{ruta.name}: ninguna hoja F-305')
    avisos: list[str] = []
    planes = {}
    for h in hojas:
        plan = leer_obras_del_plan(ruta, alternativa=_alt(h))
        if _con_costo(plan):
            planes[h] = plan
        else:
            avisos.append(f'{ruta.name}, {h}: sin costos (plantilla de otro plan): no se toma')
    if not planes:
        raise PitError(f'{ruta.name}: ninguna hoja F-305 con costos')
    propia = next((h for h in planes if alternativa and _alt(h) == alternativa), None)
    if propia is None:
        if len(planes) > 1:
            raise PitError(f'{ruta.name}: varias hojas F-305 con costos ({", ".join(planes)}); diga la alternativa')
        propia = next(iter(planes))
        if alternativa and _alt(propia) != alternativa:
            avisos.append(f'{ruta.name}: el libro es de la {alternativa} y su F-305 con costos está en «{propia}»')
    return {**planes[propia], 'alternativa': alternativa or _alt(propia), 'avisos': avisos}


def analisis_de_minimo_costo(carpeta: Path | str) -> list[dict[str, Any]]:
    """Cada análisis de mínimo costo de un expediente: una carpeta con su F-205 y los F-300_400 de sus alternativas
    (el nombre del libro dice la alternativa). Ordenados por carpeta."""
    out = []
    for f205 in sorted(Path(carpeta).rglob('*F-205*.xls*')):
        datos = leer_f205(f205)
        alternativas, avisos = {}, []
        for libro in sorted(f205.parent.glob('*F-300*.xls*')):
            alt = _alt(libro.stem)
            if alt is None:
                avisos.append(f'{libro.name}: el nombre no dice la alternativa; no se toma')
                continue
            plan = leer_alternativa(libro, alt)
            avisos += plan.pop('avisos')
            alternativas[alt] = {**plan, 'ruta': libro}
        out.append({'carpeta': f205.parent.name, 'f205': datos, 'alternativas': alternativas, 'avisos': avisos})
    return out


def plan_del_expediente(carpeta: Path | str) -> dict[str, Any]:
    """El F-305 del plan del expediente: el libro F-300_400 que no está en una carpeta de análisis de mínimo costo."""
    carpeta = Path(carpeta)
    de_analisis = {p.parent for p in carpeta.rglob('*F-205*.xls*')}
    libros = [p for p in sorted(carpeta.rglob('*F-300*.xls*')) if p.parent not in de_analisis]
    if len(libros) != 1:
        raise PitError(f'{carpeta.name}: {len(libros)} libros F-300 fuera de los análisis de mínimo costo; se espera uno')
    return {**leer_alternativa(libros[0]), 'ruta': libros[0]}


def expediente_del_f100(f100: Path | str) -> Path | None:
    """La carpeta del expediente de un F-100: la primera de sus carpetas superiores que trae un análisis de mínimo
    costo (un F-205) y un F-300; ``None`` si ninguna."""
    for p in list(Path(f100).parents)[:4]:
        if next(p.rglob('*F-205*.xls*'), None) is not None and next(p.rglob('*F-300*.xls*'), None) is not None:
            return p
    return None


def _inversion_vp(obras: Iterable[Mapping[str, Any]], tasa: float, anio_base: int) -> float:
    return sum((o.get('total') or 0.0) / (1 + tasa) ** (int(o['anio']) - anio_base) for o in obras)


def _rel(a: float | None, b: float | None) -> float | None:
    if a is None or b is None:
        return None
    return abs(a - b) / max(abs(a), abs(b), 1e-9)


def _es_linea(o: Mapping[str, Any]) -> bool:
    return o.get('escalon') == 'terna' or _n(o.get('modulo')).startswith('LT-')


def _instalacion(o: Mapping[str, Any]) -> str:
    from .escalera import set_normal
    return '' if _es_linea(o) else set_normal(o.get('instalacion'))


def _ref(o: Mapping[str, Any]) -> str:
    return f"{o['anio']} {o['codigo']} {o['instalacion']} ({o['modulo']})"


def _pareja(o: Mapping[str, Any], libres: list[dict[str, Any]]) -> dict[str, Any] | None:
    """La obra del plan que corresponde a ``o``: el mismo año, instalación y módulo; si no, el mismo año, instalación,
    tensión y tipo de elemento (una línea, la de longitud más cercana)."""
    mismas = [p for p in libres if int(p['anio']) == int(o['anio']) and _instalacion(p) == _instalacion(o)
              and _es_linea(p) == _es_linea(o)]
    exacta = [p for p in mismas if p['modulo'] == o['modulo']]
    parecida = [p for p in mismas if p.get('kv') == o.get('kv') and _n(p['elemento'])[:2] == _n(o['elemento'])[:2]]
    candidatas = exacta or parecida
    if not candidatas:
        return None
    return min(candidatas, key=lambda p: abs((p.get('longitud_km') or 0) - (o.get('longitud_km') or 0)))


def _por_componente(o: Mapping[str, Any], p: Mapping[str, Any]) -> str:
    """Dónde está la diferencia de costo entre dos obras del mismo módulo: el cambio de cada componente del costo de
    inversión (por km en las líneas); un mismo factor en todos, si lo hay. Vacío sin componentes en los dos libros.

    AD08 (2026-12-09): el plan y el análisis de la SET dan el mismo costo al módulo en su «RESUMEN MODULOS» y otro a la
    obra; la diferencia estaba en sus componentes (en las celdas, la MN y el cobre; en una línea, el mismo factor en
    todos)."""
    co, cp = o.get('componentes') or {}, p.get('componentes') or {}
    lo, lp = o.get('longitud_km') or 1.0, p.get('longitud_km') or 1.0
    cambios = {}
    for n in _COMPONENTES:
        a, b = co.get(n), cp.get(n)
        if a is None or b is None or (not a and not b):
            continue
        cambios[n] = (b / lp) / (a / lo) if a else None
    if not cambios:
        return ''
    factores = [f for f in cambios.values() if f is not None]
    nombres = {'ME': 'ME', 'MN': 'MN', 'ALUMINIO': 'aluminio', 'COBRE': 'cobre'}
    unidad = ' por km' if o.get('longitud_km') and p.get('longitud_km') else ''
    if factores and len(factores) == len(cambios) and max(factores) - min(factores) <= TOLERANCIA_REL:
        return (f'con el mismo costo del módulo en los dos libros, todos los componentes del costo de la obra{unidad} '
                f'llevan en el plan el mismo factor ({sum(factores) / len(factores):.4f})')
    partes = [f"{nombres[n]} {'nuevo' if f is None else f'{100 * (f - 1):+.1f} %'}" for n, f in cambios.items()
              if f is None or abs(f - 1) > TOLERANCIA_REL]
    return ('con el mismo costo del módulo en los dos libros, el plan da otro valor a los componentes del costo de la '
            f'obra{unidad}: ' + ', '.join(partes)) if partes else ''


def _diferencias_de_obra(o: Mapping[str, Any], p: Mapping[str, Any], costo_mod_alt: Mapping[str, float],
                         costo_mod_plan: Mapping[str, float]) -> list[dict[str, Any]]:
    """Las diferencias entre la obra de la alternativa ``o`` y la del plan ``p``, cada una con su causa o «sin causa»."""
    ref = _ref(o)
    out = []
    variante = (o['modulo'] != p['modulo'] and len(o['modulo']) == len(p['modulo'])
                and o['modulo'][:-3] == p['modulo'][:-3])
    if o['modulo'] != p['modulo']:
        out.append({'obra': ref, 'campo': 'modulo', 'alternativa': o['modulo'], 'plan': p['modulo'],
                    'estado': 'con_causa' if variante else 'sin_causa',
                    'causa': (f"otra variante del mismo módulo en la Base de Datos de Módulos ({o['modulo'][-3:]} en el "
                              f"análisis, {p['modulo'][-3:]} en el plan): misma función, tensión y capacidad"
                              if variante else 'sin causa en los libros del expediente')})
    lo, lp = o.get('longitud_km'), p.get('longitud_km')
    if lo is not None and lp is not None and abs(lo - lp) > TOLERANCIA_KM:
        out.append({'obra': ref, 'campo': 'longitud_km', 'alternativa': lo, 'plan': lp, 'estado': 'sin_causa',
                    'causa': 'sin causa en los libros del expediente: el trazo del plan no es el del análisis'})
    to, tp = o.get('total'), p.get('total')
    d = _rel(to, tp)
    if d is not None and d > TOLERANCIA_REL:
        cu_a, cu_p = costo_mod_alt.get(o['modulo']), costo_mod_plan.get(p['modulo'])
        unidad_o, unidad_p = (to / lo if lo else to), (tp / lp if lp else tp)
        distinto_cu = cu_a is not None and cu_p is not None and _rel(cu_a, cu_p) > TOLERANCIA_REL
        if distinto_cu:
            estado, causa = 'con_causa', (('el módulo cambia y su costo en «RESUMEN MODULOS» también'
                                           if o['modulo'] != p['modulo'] else
                                           'el «RESUMEN MODULOS» del libro del análisis y el del plan dan otro costo '
                                           'al módulo') + f' ({cu_a:,.0f} frente a {cu_p:,.0f})')
        elif lo and lp and abs(lo - lp) > TOLERANCIA_KM and _rel(unidad_o, unidad_p) <= TOLERANCIA_REL:
            estado, causa = 'con_causa', 'el costo sigue a la longitud: el mismo costo por km'
        elif _por_componente(o, p):
            estado, causa = 'con_causa', _por_componente(o, p)
        else:
            estado, causa = 'sin_causa', (f'sin causa en los libros del expediente: con el mismo costo del módulo en '
                                          f'los dos libros, la obra cuesta {unidad_o:,.0f} y {unidad_p:,.0f} por '
                                          f"{'km' if lo and lp else 'unidad'}")
        out.append({'obra': ref, 'campo': 'total', 'alternativa': to, 'plan': tp, 'estado': estado, 'causa': causa})
    return out


def _evaluada(nombre: str, obras: list[dict[str, Any]], f205: Mapping[str, Any], crf: float | None,
              horizonte: int) -> dict[str, Any]:
    c = (f205.get('alternativas') or {}).get(nombre)
    escalones = sorted({o['escalon'] for o in obras if o.get('escalon')})
    base = {'nombre': nombre, 'escalones': escalones, 'maxima': True, 'fraccion': 1.0, 'motivos': [],
            'modulos': [o['modulo'] for o in obras]}
    if c is None:
        return {**base, 'costo': {}, 'sin_costo': f'el F-205 no trae la {nombre}'}
    vp = c['costo_total']
    return {**base, 'costo': {'costo_anual': vp * crf if crf is not None else None, 'valor_presente': vp,
                              'inversion': c['inversion'], 'moneda': 'USD'},
            'horizonte': {'definitiva': True, 'aguanta_anios': horizonte, 'motivos': []},
            'sin_costo': '' if crf is not None else 'el F-205 no declara su tasa', 'valor_presente': vp}


def _reproducir_analisis(a: Mapping[str, Any], plan: Mapping[str, Any], usadas: set[int],
                         costo_mod_plan: Mapping[str, float]) -> dict[str, Any]:
    from ...aplicacion import escalera_optima
    from .escalera import SIN_LARGO_PLAZO, parametros_de_la_tasa

    f205 = a['f205']
    tasa, base, horizonte = f205.get('tasa'), f205.get('anio_base'), f205.get('horizonte_anios') or 10
    from ...dominio.util import frc
    crf = frc(tasa, horizonte) if tasa else None          # la única fórmula del FRC (107:RF-11, 108:RF-13)
    alts = dict(sorted(a['alternativas'].items()))
    evaluadas = [_evaluada(n, alt['obras'], f205, crf, horizonte) for n, alt in alts.items()]
    # Excluyentes y del mismo problema (nota del F-205): un solo grupo, manda el costo total (5.9.3).
    grupos = {e: 0 for t in evaluadas for e in t['escalones']}
    eleccion = escalera_optima.elegir(evaluadas, parametros_de_la_tasa(tasa or 0.0, horizonte), grupos=grupos,
                                      largo=SIN_LARGO_PLAZO)
    eleccion['ya_cumple'] = False
    elegida = eleccion.get('elegida')
    diferencias: list[dict[str, Any]] = []
    por_alternativa = {}
    for n, alt in alts.items():
        c205 = (f205['alternativas'] or {}).get(n) or {}
        vp = _inversion_vp(alt['obras'], tasa, base) if tasa and base else None
        d = _rel(vp, c205.get('inversion'))
        por_alternativa[n] = {'libro': alt['libro'], 'hoja': alt['hoja'], 'obras': len(alt['obras']),
                              'inversion_f305': sum(o.get('total') or 0 for o in alt['obras']),
                              'inversion_vp_f305': vp, 'inversion_f205': c205.get('inversion'),
                              'costo_total_f205': c205.get('costo_total'),
                              'coincide_inversion': d is not None and d <= TOLERANCIA_REL}
        if d is None or d > TOLERANCIA_REL:
            diferencias.append({'obra': n, 'campo': 'inversion_vp', 'alternativa': vp, 'plan': c205.get('inversion'),
                                'estado': 'sin_causa',
                                'causa': ('sin la tasa o el año base en el F-205' if d is None else
                                          'sin causa en los libros: el F-205 no es su F-305 llevado al año base')})
    if elegida != f205.get('seleccionada'):
        diferencias.append({'obra': 'seleccion', 'campo': 'alternativa', 'alternativa': elegida,
                            'plan': f205.get('seleccionada'), 'estado': 'sin_causa',
                            'causa': 'sin causa: la escalera y el F-205 eligen distinto con los mismos costos'})
    libres = [o for i, o in enumerate(plan['obras']) if i not in usadas]
    casan = {n: sum(1 for o in alt['obras'] if _pareja(o, libres)) for n, alt in alts.items()}
    del_plan = max(casan, key=lambda n: (casan[n], n == elegida)) if casan and max(casan.values()) else None
    if del_plan != elegida:
        diferencias.append({'obra': 'plan', 'campo': 'alternativa', 'alternativa': elegida, 'plan': del_plan,
                            'estado': 'sin_causa',
                            'causa': 'sin causa en los libros: el plan lleva las obras de otra alternativa'})
    comparadas = []
    if elegida in alts:
        alt = alts[elegida]
        costo_mod_alt = {c: t for c, _d, t in _modulos_del_libro(alt['ruta'])[1]}
        instalaciones = {_instalacion(o) for x in alts.values() for o in x['obras']} - {''}
        for o in alt['obras']:
            pareja = _pareja(o, [x for i, x in enumerate(plan['obras']) if i not in usadas])
            if pareja is None:
                diferencias.append({'obra': _ref(o), 'campo': 'obra', 'alternativa': o['modulo'], 'plan': None,
                                    'estado': 'sin_causa', 'causa': 'sin causa: la obra no está en el plan'})
                continue
            usadas.add(next(i for i, x in enumerate(plan['obras']) if x is pareja))
            difs = _diferencias_de_obra(o, pareja, costo_mod_alt, costo_mod_plan)
            diferencias += difs
            comparadas.append({'alternativa': _ref(o), 'plan': _ref(pareja), 'igual': not difs})
        anios_alt = {int(o['anio']) for o in alt['obras']}
        for i, x in enumerate(plan['obras']):
            if i not in usadas and _instalacion(x) in instalaciones and int(x['anio']) in anios_alt:
                usadas.add(i)
                diferencias.append({'obra': _ref(x), 'campo': 'obra', 'alternativa': None, 'plan': x['modulo'],
                                    'estado': 'sin_causa',
                                    'causa': 'sin causa: el plan la lleva y la alternativa elegida no'})
    anios = sorted({int(o['anio']) for alt in alts.values() for o in alt['obras']})
    return {'carpeta': a['carpeta'], 'sistema': f205.get('sistema'), 'area': f205.get('area'),
            'f205': {k: f205[k] for k in ('libro', 'sha256', 'seleccionada', 'tasa', 'horizonte_anios', 'anio_base')},
            'eleccion': eleccion, 'elegida': elegida, 'alternativa_del_plan': del_plan,
            'alternativas': por_alternativa, 'obras_comparadas': comparadas, 'diferencias': diferencias,
            'anio': anios[0] if anios else None}


def reproducir_pit_aprobado(carpeta: Path | str) -> dict[str, Any]:
    """114:RF-141: la reproducción del PIT aprobado de un expediente (``carpeta``: la del Área de Demanda, con el
    F-300_400 del plan y, por SET, su análisis de mínimo costo con el F-205 y los F-300_400 de sus alternativas).

    De cada análisis, la escalera elige entre sus alternativas con su misma elección (``escalera_optima.elegir``): las
    alternativas del F-205 son excluyentes y resuelven el mismo problema (nota del F-205), así que compiten en un solo
    grupo por su costo total en valor presente (5.9.3 de la RCD 217-2013), con la tasa y el horizonte que el propio F-205
    declara. Se comprueba que la inversión de cada alternativa (su F-305 llevado al año base con esa tasa) es la del
    F-205, y la elegida se compara obra a obra con el plan: cada diferencia con su causa o «sin causa». Lo que no hace:
    proponer obras propias. Sin la red del área en el motor abierto (el .pfd oficial, que lee la T39 con DIgSILENT), la
    escalera no diagnostica: elige entre las alternativas del expediente, y así lo dice ``limitaciones``. Las obras del
    plan sin análisis de mínimo costo se listan aparte: son vinculantes (RF-85)."""
    carpeta = Path(carpeta)
    plan = plan_del_expediente(carpeta)
    avisos = list(plan.get('avisos') or ())
    costo_mod_plan = {c: t for c, _d, t in _modulos_del_libro(plan['ruta'])[1]}
    usadas: set[int] = set()
    resultados = []
    for a in analisis_de_minimo_costo(carpeta):
        avisos += a['avisos']
        resultados.append(_reproducir_analisis(a, plan, usadas, costo_mod_plan))
    fuera = [{'anio': o['anio'], 'codigo': o['codigo'], 'instalacion': o['instalacion'], 'modulo': o['modulo'],
              'causa': 'sin análisis de mínimo costo en el expediente (obra sin alternativas excluyentes): es '
                       'vinculante del plan (114:RF-85) y no se compite'}
             for i, o in enumerate(plan['obras']) if i not in usadas]
    todas = [d for r in resultados for d in r['diferencias']]
    return {'plan': {k: plan[k] for k in ('libro', 'hoja', 'sha256')}, 'obras_del_plan': len(plan['obras']),
            'analisis': resultados, 'fuera_de_los_analisis': fuera, 'avisos': avisos,
            'resumen': {'analisis': len(resultados),
                        'coinciden_con_el_f205': sum(r['elegida'] == r['f205']['seleccionada'] for r in resultados),
                        'coinciden_con_el_plan': sum(r['elegida'] == r['alternativa_del_plan'] for r in resultados),
                        'diferencias': len(todas),
                        'con_causa': sum(d['estado'] == 'con_causa' for d in todas),
                        'sin_causa': sum(d['estado'] == 'sin_causa' for d in todas),
                        'fuera_de_los_analisis': len(fuera)},
            'limitaciones': ['sin la red del área en el motor abierto (el .pfd oficial lo lee la T39 en DIgSILENT), la '
                             'escalera no diagnostica ni propone obras propias: elige entre las alternativas del '
                             'expediente con su costo total del F-205']}


def episodios_de_la_reproduccion(rep: Mapping[str, Any], *, empresa: str,
                                 instante: str | None = None) -> list[dict[str, Any]]:
    """114:RF-141: un episodio ``obras_pit`` por análisis de la reproducción, con origen ``pit_aprobado`` (RF-81), la
    huella de su F-205 como fuente y la tasa y el horizonte que declara."""
    from ..coordinacion_agentes import episodio_de_obras_pit
    out = []
    for r in rep.get('analisis') or ():
        f = r['f205']
        sep = {'fuente': 'expediente_pit', 'empresa': empresa, 'huella_fuente': f['sha256']}
        norma = {'citas': [f"{f['libro']}#tasa={f.get('tasa')}", f"{f['libro']}#horizonte={f.get('horizonte_anios')}"]}
        out.append(episodio_de_obras_pit(r['eleccion'], area=str(r.get('area') or r['carpeta']), anio=r.get('anio'),
                                         separacion=sep, origen='pit_aprobado', norma=norma, instante=instante))
    return out

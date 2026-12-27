"""Las barras del F-100 que la estructura de la empresa nombra de otro modo o que el formato todavía no tiene (spec 107,
RF-343 a RF-345).

Por qué. Las demandas del F-100 se suman por el código de barra. En un área real, 9 de 113 cargas nuevas no llegaban al
F-121: unas estaban en una SET que el formato llama por el nombre de su sistema, y otras en barras que el formato no
tenía porque son nuevas (un devanado que entra en servicio, una SET nueva). El operador no tiene que escribir lo que ya
dicen la estructura, el libro de medidores y el propio formato: lo que está se reconoce, y lo que no está se añade.
"""
from __future__ import annotations

import re
from collections.abc import Collection, Iterable, Mapping, Sequence
from copy import copy
from dataclasses import dataclass
from typing import Any

from . import formatos_plantilla as fp

_VACIAS = {'de', 'del', 'la', 'las', 'el', 'los', 'y', 'set', 'se', 'sta', 'santa', 'san'}


@dataclass
class HojaBarras:
    """La hoja que enumera las barras del área, una por fila (el F-120 del formato vigente)."""
    nombre: str
    columna: int
    filas: dict[str, int]                                  # código → fila
    barras: dict[str, dict[str, Any]]                      # código → {codigo, sistema, set, tension}


def hoja_de_barras(wb: Any, codigos: Collection[str]) -> HojaBarras | None:
    """La hoja con más barras escritas (no por fórmula) en una columna donde haya códigos conocidos, cada uno una sola vez,
    con el sistema y la SET delante y la tensión detrás."""
    mejor: HojaBarras | None = None
    for ws in wb.worksheets:
        columnas: dict[int, dict[str, int]] = {}
        repetidas: set[int] = set()
        for fila in ws.iter_rows(max_row=min(ws.max_row, 1500), max_col=min(ws.max_column, 12)):
            for c in fila:
                if isinstance(c.value, str) and c.value.strip() in codigos:
                    if columnas.setdefault(c.column, {}).setdefault(c.value.strip(), c.row) != c.row:
                        repetidas.add(c.column)
        for col, filas in columnas.items():
            if col < 3 or col in repetidas:
                continue
            # Desde una fila conocida, todas las seguidas que tengan código: también las barras que nadie más nombra.
            todas: dict[str, int] = {}
            for paso, r in ((-1, min(filas.values())), (1, min(filas.values()) + 1)):
                while r > 0 and isinstance(v := ws.cell(r, col).value, str) and re.fullmatch(r'\S*\d\S*|[A-Z]+', v.strip()):
                    todas[v.strip()] = r
                    r += paso
            barras = {b: {'codigo': b, 'sistema': ws.cell(r, col - 2).value, 'set': ws.cell(r, col - 1).value,
                          'tension': _numero(ws.cell(r, col + 1).value)} for b, r in todas.items()}
            completa = all(isinstance(b['sistema'], str) and isinstance(b['set'], str) and b['tension'] for b in barras.values())
            if completa and (mejor is None or len(todas) > len(mejor.filas)):
                mejor = HojaBarras(ws.title, col, todas, barras)
    return mejor


def _numero(v: Any) -> float | None:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def _palabras(v: Any) -> set[str]:
    return set(re.findall(r'[a-z0-9]+', fp.normal(v))) - _VACIAS


def tension_de(alimentador: str, estructura: Any, kv: Mapping[str, float]) -> float | None:
    """La tensión del alimentador; sin ella en el libro de medidores, la de sus hermanos de SET con la misma serie (el
    primer dígito de su código), si todos tienen la misma."""
    if alimentador in kv:
        return kv[alimentador]
    a = estructura.alimentador(alimentador)
    serie = re.match(r'\D+\d', alimentador)
    if a is None or serie is None:
        return None
    suyas = {kv[x] for x, o in estructura.alimentadores.items()
             if x in kv and o.set_codigo == a.set_codigo and x.startswith(serie.group())}
    return next(iter(suyas)) if len(suyas) == 1 else None


def codigo_nuevo(nombre: str, kv: float, usados: Collection[str], hermana: str = '') -> str:
    """El código de una barra nueva con la forma del formato: cinco letras del nombre (la inicial de la primera palabra
    si son varias), o las de otra barra de su misma SET, y su tensión en tres cifras."""
    ps = [re.sub('[^A-Z]', '', p.upper()) for p in fp.normal(nombre).split()]
    ps = [p for p in ps if p] or ['BARRA']
    de_la_set = re.match(r'(\D+)\d', hermana)
    base = (de_la_set[1] if de_la_set else (ps[0] if len(ps) == 1 else ps[0][0] + ps[-1])[:5]) + f'{round(kv):03d}'
    codigo, n = base, 2
    while codigo in usados:
        codigo, n = f'{base}_{n}', n + 1
    return codigo


def resolver(alimentador: str, estructura: Any, kv: Mapping[str, float], barras: Mapping[str, Mapping[str, Any]]
             ) -> tuple[dict[str, Any] | None, bool, str]:
    """107:RF-343, RF-344: la barra del alimentador en el formato, si es nueva y por qué. En orden: la SET del formato con su
    mismo nombre; la que da nombre a su sistema; la única de su sistema si su SET no tiene nombre; y, si no está, una nueva."""
    a = estructura.alimentador(alimentador) if estructura is not None else None
    if a is None:
        return None, False, f'el alimentador {alimentador} no está en la estructura de la empresa'
    v = tension_de(alimentador, estructura, kv)
    st, sis = estructura.sets.get(a.set_codigo), estructura.sistemas.get(a.sistema)
    nombre, sistema = (st.nombre if st else '') or '', (sis.nombre if sis else '') or ''

    def a_su_tension(bs: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
        return [dict(b) for b in bs if v is None or (b['tension'] is not None and abs(b['tension'] - v) < 0.05)]
    misma_set = [b for b in barras.values() if nombre and _palabras(b['set']) == _palabras(nombre)]
    del_sistema = [b for b in barras.values() if sistema and fp.normal(sistema) in fp.normal(b['sistema'])]
    if misma_set:
        candidatas, porque = misma_set, f'la SET {nombre}'
    elif da_nombre := [b for b in del_sistema if _palabras(b['set']) and _palabras(b['set']) <= _palabras(sistema)]:
        candidatas, porque = da_nombre, f'la SET que da nombre a su sistema ({sistema})'
    elif not nombre and len(del_sistema) == 1:
        candidatas, porque = del_sistema, f'la única del sistema {sistema}'
    else:
        candidatas, porque = [], ''
    suyas = a_su_tension(candidatas)
    if len(suyas) == 1:
        return suyas[0], False, porque
    if len(suyas) > 1:
        return None, False, f'{alimentador}: {len(suyas)} barras posibles ({", ".join(sorted(b["codigo"] for b in suyas))})'
    if v is None:
        return None, False, f'{alimentador}: no está en el formato y no se conoce su tensión'
    if not (nombre or sistema):
        return None, False, f'{alimentador}: no está en el formato y ni su SET ni su sistema tienen nombre'
    # Una SET nueva sin nombre en la estructura toma el de la primera localidad de su sistema.
    como = nombre or re.split(r'\s+-\s+|,', sistema)[0].strip()
    modelo = candidatas[0] if candidatas else (del_sistema[0] if del_sistema else None)
    hermana = candidatas[0]['codigo'] if candidatas else ''
    return {'codigo': codigo_nuevo(como, v, barras, hermana), 'sistema': modelo['sistema'] if modelo else sistema or como,
            'set': modelo['set'] if candidatas else como.upper(), 'tension': v}, True, 'no está en el formato: es nueva'


# ---------------------------------------------------------------------------------------------------------------------
# Filas nuevas en las hojas por barra.

_REF = re.compile(r"(\$?[A-Z]{1,3}\$?)(\d+)")


def correr_filas(formula: str, propia: str, hojas: Collection[str], desde: int, n: int) -> str:
    """La fórmula de una celda de ``propia`` después de insertar ``n`` filas en ``desde`` en cada una de ``hojas``."""
    from openpyxl.formula import Tokenizer
    from openpyxl.formula.tokenizer import Token
    tok = Tokenizer(formula)
    cambia = False
    for t in tok.items:
        if t.type != Token.OPERAND or t.subtype != Token.RANGE:
            continue
        hoja, sep, ref = t.value.rpartition('!')
        if (hoja.strip("'").replace("''", "'") if sep else propia) not in hojas:
            continue
        nueva = _REF.sub(lambda m: m[1] + str(int(m[2]) + (n if int(m[2]) >= desde else 0)), ref)
        cambia |= nueva != ref
        t.value = hoja + sep + nueva
    return tok.render() if cambia else formula


def _correr_celda(c: Any, hojas: Collection[str], desde: int, n: int) -> bool:
    v = c.value
    if isinstance(v, str) and v.startswith('='):
        nueva = correr_filas(v, c.parent.title, hojas, desde, n)
        if nueva != v:
            c.value = nueva
            return True
    elif isinstance(texto := getattr(v, 'text', None), str) and hasattr(v, 'ref'):      # una fórmula matricial
        igual = '=' + texto.lstrip('=')
        nueva = correr_filas(igual, c.parent.title, hojas, desde, n)
        ref = c.coordinate if ':' not in str(v.ref) else correr_filas('=' + v.ref, c.parent.title, hojas, desde, n)[1:]
        if nueva != igual or ref != v.ref:
            v.text, v.ref = nueva, ref
            return True
    return False


def insertar(wb: Any, base: HojaBarras, nuevas: Sequence[Mapping[str, Any]]) -> dict[str, list[str]]:
    """107:RF-345: una fila por barra nueva tras la última de la hoja de barras y de las que la siguen fila a fila, con las
    fórmulas de esa última fila; todas las referencias del libro se corren. Devuelve, por hoja, las celdas cuya fórmula
    ya no es la de antes en esa posición."""
    from openpyxl.formula.translate import Translator
    if not nuevas:
        return {}
    n, ultima = len(nuevas), max(base.filas.values())
    desde = ultima + 1
    letra = fp.letra(base.columna)
    sigue = re.compile(rf"=\+?'?{re.escape(base.nombre)}'?!\$?{letra}\$?{ultima}")
    hojas = {base.nombre} | {ws.title for ws in wb.worksheets if isinstance(v := ws.cell(ultima, base.columna).value, str)
                             and sigue.fullmatch(v)}
    cambiadas: dict[str, set[str]] = {}
    for h in hojas:
        ws = wb[h]
        cambiadas[h] = {c.coordinate for fila in ws.iter_rows(min_row=desde) for c in fila if c.value is not None}
        altos = {r: d.height for r, d in ws.row_dimensions.items() if d.height is not None}
        unidas = [str(m) for m in ws.merged_cells.ranges if m.min_row >= desde]
        for m in unidas:
            ws.unmerge_cells(m)
        ws.insert_rows(desde, n)
        for m in unidas:
            ws.merge_cells(_REF.sub(lambda x: x[1] + str(int(x[2]) + n), m))
        for r, alto in sorted(altos.items(), reverse=True):
            if r >= desde:
                ws.row_dimensions[r + n].height = alto
        for k in range(n):
            ws.row_dimensions[desde + k].height = altos.get(ultima)
    for ws in wb.worksheets:
        for fila in ws.iter_rows():
            for c in fila:
                if c.data_type == 'f' and _correr_celda(c, hojas, desde, n):
                    cambiadas.setdefault(ws.title, set()).add(c.coordinate)
    for h in hojas:
        ws = wb[h]
        for k, b in enumerate(nuevas):
            r = desde + k
            for c in range(1, ws.max_column + 1):
                de, a = ws.cell(ultima, c), ws.cell(r, c)
                if de.has_style:
                    a._style = copy(de._style)
                if isinstance(de.value, str) and de.value.startswith('='):
                    a.value = Translator(de.value, origin=de.coordinate).translate_formula(a.coordinate)
            if h == base.nombre:
                for c, campo in zip(range(base.columna - 2, base.columna + 2), ('sistema', 'set', 'codigo', 'tension')):
                    ws.cell(r, c).value = b[campo]
        cambiadas[h] |= {c.coordinate for fila in ws.iter_rows(min_row=desde) for c in fila if c.value is not None}
    return {h: sorted(cs) for h, cs in cambiadas.items()}


def cargas_que_no_llegan(base: HojaBarras, hojas: Mapping[str, Mapping[str, Any]], incorporadas: Sequence[Mapping[str, Any]],
                         nuevas: Sequence[Mapping[str, Any]]) -> list[str]:
    """107:RF-346: las barras cuyo total calculado no alcanza la potencia coincidente de sus cargas nuevas ya en servicio, en la
    hoja calculada que suma la coincidencia con el sistema (la primera). El último año del cronograma es el que se mira."""
    valores = next(iter(hojas.values()), None)
    if not valores:
        return []
    fila = {**base.filas, **{b['codigo']: max(base.filas.values()) + 1 + k for k, b in enumerate(nuevas)}}
    fc = max((fp.numero(m[1]) for k in valores if (m := re.fullmatch(r'([A-Z]+)(\d+)', k)) and int(m[2]) == min(fila.values())
              and isinstance(valores[k], float) and valores[k] >= 1e-6), default=0)
    fuera = []
    for b in sorted({str(i['barra']) for i in incorporadas if i['barra'] in fila}):
        suyas = [i for i in incorporadas if i['barra'] == b and i['fphms'] is not None and i['fc'] is not None]
        espera = sum(i['kw'] * i['fphms'] for i in suyas) / 1000
        dado = max((v for c in range(5, fc + 1) if isinstance(v := valores.get(f'{fp.letra(c)}{fila[b]}'), float)), default=0.0)
        if espera - dado > max(0.001, 1e-6 * espera):
            fuera.append(f'{b}: sus cargas nuevas suman {espera:.3f} MW y el total de la barra es {dado:.3f} MW ('
                         + ', '.join(str(i['nombre']) for i in suyas) + ')')
    return fuera

"""Recálculo en Python de las hojas de un libro de formatos que el conversor necesita (spec 107, RF-216).

openpyxl escribe las celdas de entrada pero no recalcula: el libro queda marcado para recalcular al abrir
(``fullCalcOnLoad``), y Excel o LibreOffice lo hacen entonces. El conversor, en cambio, necesita los valores antes de
que nadie abra el libro: las cargas del F-121 van al .pfd. En el proyecto no hay motor de fórmulas (ni ``formulas`` ni
``pycel`` instalados, ni LibreOffice en el equipo, 2026-12-09) y el COM está vedado para los libros oficiales; por eso
este evaluador, que calcula solo las celdas pedidas y, bajo demanda, las de las que dependen.

Cubre las funciones que usa la cadena del F-100 vigente (IFERROR, SUMIF, SUMIFS, VLOOKUP, HLOOKUP, IF, SUM, OFFSET,
MATCH, COLUMN, MAX, RIGHT, CELL, UPPER) y algunas comunes más. Una función que no conoce da ``#NAME?`` en su celda, con
el nombre en ``desconocidas``: no se inventa un valor. Se valida contra los valores que Excel guardó en el libro
vigente (la prueba real compara todo el F-121).
"""
from __future__ import annotations

import math
import re
import sys
from collections.abc import Callable, Iterable, Mapping
from datetime import date, datetime, time, timedelta
from typing import Any

_EPOCA = datetime(1899, 12, 30)


class ErrorXL(str):
    """Un valor de error de Excel (#N/A, #DIV/0!…): se propaga como valor, no como excepción."""


NA, DIV0, VALOR, REF, NOMBRE, NUM = (ErrorXL(e) for e in ('#N/A', '#DIV/0!', '#VALUE!', '#REF!', '#NAME?', '#NUM!'))
_ERRORES = {e: ErrorXL(e) for e in ('#N/A', '#DIV/0!', '#VALUE!', '#REF!', '#NAME?', '#NUM!', '#NULL!')}


def serial(v: Any) -> Any:
    """Una fecha u hora como número de serie de Excel (los Registros comparan fechas con MAX y MATCH)."""
    if isinstance(v, datetime):
        d = v - _EPOCA
        return d.days + d.seconds / 86400 + d.microseconds / 86400e6
    if isinstance(v, date):
        return (v - _EPOCA.date()).days
    if isinstance(v, time):
        return (v.hour * 3600 + v.minute * 60 + v.second) / 86400
    if isinstance(v, timedelta):
        return v.total_seconds() / 86400
    return v


def _col(letras: str) -> int:
    n = 0
    for ch in letras.upper():
        n = n * 26 + ord(ch) - 64
    return n


_CELDA = re.compile(r'^\$?([A-Za-z]{1,3})\$?(\d+)$')
_COLS = re.compile(r'^\$?([A-Za-z]{1,3})$')
_FILAS = re.compile(r'^\$?(\d+)$')


class Rango:
    __slots__ = ('hoja', 'r1', 'c1', 'r2', 'c2')

    def __init__(self, hoja: str, r1: int, c1: int, r2: int, c2: int) -> None:
        self.hoja, self.r1, self.c1 = hoja, min(r1, r2), min(c1, c2)
        self.r2, self.c2 = max(r1, r2), max(c1, c2)

    @property
    def alto(self) -> int:
        return self.r2 - self.r1 + 1

    @property
    def ancho(self) -> int:
        return self.c2 - self.c1 + 1


class Libro:
    """Las celdas de un libro (valor o fórmula) y el evaluador que las calcula bajo demanda, con memoria."""

    def __init__(self, celdas: Mapping[str, Mapping[tuple[int, int], Any]], nombre: str = 'libro.xlsx',
                 dimensiones: Mapping[str, tuple[int, int]] | None = None) -> None:
        self.celdas = {h: dict(v) for h, v in celdas.items()}
        self.nombre = nombre
        self.dim = dict(dimensiones or {h: (max((r for r, _ in v), default=0), max((c for _, c in v), default=0))
                                         for h, v in self.celdas.items()})
        self._hojas = {h.upper(): h for h in self.celdas}
        self._memo: dict[tuple[str, int, int], Any] = {}
        self._compiladas: dict[str, Callable[[tuple[str, int, int]], Any]] = {}
        self.desconocidas: set[str] = set()

    @classmethod
    def de_openpyxl(cls, wb: Any, nombre: str = 'libro.xlsx') -> Libro:
        celdas: dict[str, dict[tuple[int, int], Any]] = {}
        dim = {}
        for ws in wb.worksheets:
            d: dict[tuple[int, int], Any] = {}
            for fila in ws.iter_rows():
                for c in fila:
                    v = c.value
                    if v is None:
                        continue
                    if not isinstance(v, (str, int, float, bool)) and hasattr(v, 'text'):
                        v = '=' + str(v.text).lstrip('=')
                    d[(c.row, c.column)] = serial(v)
            celdas[ws.title] = d
            dim[ws.title] = (ws.max_row, ws.max_column)
        return cls(celdas, nombre, dim)

    def hoja(self, nombre: str) -> str:
        h = self._hojas.get(nombre.upper())
        if h is None:
            raise KeyError(nombre)
        return h

    def valor(self, hoja: str, r: int, c: int) -> Any:
        clave = (hoja, r, c)
        if clave in self._memo:
            return self._memo[clave]
        v = self.celdas.get(hoja, {}).get((r, c))
        if isinstance(v, str) and v.startswith('=') and len(v) > 1:
            f = self._compiladas.get(v)
            if f is None:
                try:
                    f = _compilar(self, v[1:])
                except Exception:  # noqa: BLE001 - una fórmula que no se entiende es un #NAME? en su celda
                    self.desconocidas.add(v[:60])
                    f = (lambda _ctx: NOMBRE)
                self._compiladas[v] = f
            self._memo[clave] = None                       # una referencia circular da 0, como Excel sin iterar
            v = _escalar(self, f(clave))
            if v is None:                                   # una fórmula nunca da «vacío»: Excel da 0 (F-122, fila 53)
                v = 0.0
        self._memo[clave] = v
        return v

    def calcular_hoja(self, hoja: str) -> dict[tuple[int, int], Any]:
        """Todas las celdas con fórmula de una hoja, calculadas."""
        hoja = self.hoja(hoja)
        viejo = sys.getrecursionlimit()
        sys.setrecursionlimit(max(viejo, 200000))
        try:
            return {p: self.valor(hoja, *p) for p, v in self.celdas[hoja].items()
                    if isinstance(v, str) and v.startswith('=')}
        finally:
            sys.setrecursionlimit(viejo)

    def valores(self, rango: Rango) -> list[list[Any]]:
        return [[self.valor(rango.hoja, r, c) for c in range(rango.c1, rango.c2 + 1)]
                for r in range(rango.r1, rango.r2 + 1)]

    def plano(self, rango: Rango) -> list[Any]:
        # Un rango de columna entera (A:A) se corta en la última fila escrita de la hoja.
        r2 = min(rango.r2, self.dim.get(rango.hoja, (rango.r2, 0))[0])
        c2 = min(rango.c2, self.dim.get(rango.hoja, (0, rango.c2))[1])
        return [self.valor(rango.hoja, r, c) for r in range(rango.r1, r2 + 1) for c in range(rango.c1, c2 + 1)]


# --------------------------------------------------------------------------------------------------------------------
# Análisis de la fórmula: los símbolos de openpyxl y un análisis por precedencia.

_PRECEDENCIA = {'=': 1, '<>': 1, '<': 1, '>': 1, '<=': 1, '>=': 1, '&': 2, '+': 3, '-': 3, '*': 4, '/': 4, '^': 5}


def _simbolos(formula: str) -> list[Any]:
    from openpyxl.formula.tokenizer import Tokenizer
    return [t for t in Tokenizer('=' + formula).items if t.type != 'WHITE-SPACE']


def _compilar(libro: Libro, formula: str) -> Callable[[tuple[str, int, int]], Any]:
    simbolos = _simbolos(formula)
    pos = 0

    def mirar() -> Any:
        return simbolos[pos] if pos < len(simbolos) else None

    def tomar() -> Any:
        nonlocal pos
        t = simbolos[pos]
        pos += 1
        return t

    def primario() -> Callable:
        t = tomar()
        if t.type == 'OPERATOR-PREFIX':
            sub = expresion(6)
            return (lambda ctx: _neg(_escalar(libro, sub(ctx)))) if t.value == '-' else sub
        if t.type == 'PAREN' and t.subtype == 'OPEN':
            sub = expresion(0)
            tomar()
            return sub
        if t.type == 'FUNC' and t.subtype == 'OPEN':
            nombre = t.value[:-1].upper().replace('_XLFN.', '')
            args: list[Callable] = []
            if not (mirar() and mirar().type == 'FUNC' and mirar().subtype == 'CLOSE'):
                while True:
                    s = mirar()
                    if s is not None and (s.type == 'SEP' or (s.type == 'FUNC' and s.subtype == 'CLOSE')):
                        args.append(lambda ctx: None)       # argumento vacío: «SUMIF(A:A,,B:B)»
                    else:
                        args.append(expresion(0))
                    s = tomar()
                    if s.type == 'FUNC' and s.subtype == 'CLOSE':
                        break
            else:
                tomar()
            return _funcion(libro, nombre, args)
        if t.type == 'OPERAND':
            if t.subtype == 'NUMBER':
                n = float(t.value)
                return lambda ctx: n
            if t.subtype == 'TEXT':
                s = t.value[1:-1].replace('""', '"')
                return lambda ctx: s
            if t.subtype == 'LOGICAL':
                b = t.value.upper() == 'TRUE'
                return lambda ctx: b
            if t.subtype == 'ERROR':
                e = _ERRORES.get(t.value.upper(), VALOR)
                return lambda ctx: e
            return _referencia(libro, t.value)
        raise ValueError(f'símbolo inesperado {t.value!r}')

    def expresion(minimo: int) -> Callable:
        izq = primario()
        while True:
            t = mirar()
            if t is None:
                break
            if t.type == 'OPERATOR-POSTFIX':
                tomar()
                sub = izq
                izq = (lambda s: lambda ctx: _arit('/', s(ctx), 100.0))(sub)
                continue
            if t.type != 'OPERATOR-INFIX' or _PRECEDENCIA.get(t.value, 0) <= minimo:
                break
            op = tomar().value
            der = expresion(_PRECEDENCIA[op] - (1 if op == '^' else 0))
            izq = _binario(libro, op, izq, der)
        return izq

    f = expresion(0)
    if pos != len(simbolos):
        raise ValueError(f'fórmula sin terminar: {formula}')
    return f


def _referencia(libro: Libro, texto: str) -> Callable:
    hoja = None
    ref = texto
    if '!' in texto:
        hoja, ref = texto.rsplit('!', 1)
        hoja = hoja.strip("'").replace("''", "'")
    partes = ref.split(':')

    def punto(p: str) -> tuple[int, int]:
        m = _CELDA.match(p)
        if m:
            return int(m.group(2)), _col(m.group(1))
        m = _COLS.match(p)
        if m:
            return -1, _col(m.group(1))
        m = _FILAS.match(p)
        if m:
            return int(m.group(1)), -1
        raise ValueError(f'referencia no reconocida {texto!r} (los nombres definidos no se resuelven)')
    a = punto(partes[0])
    b = punto(partes[-1])
    r1, c1, r2, c2 = a[0], a[1], b[0], b[1]
    if r1 == -1:
        r1, r2 = 1, 1048576
    if c1 == -1:
        c1, c2 = 1, 16384

    def f(ctx: tuple[str, int, int]) -> Rango:
        nombre = ctx[0] if hoja is None else hoja
        try:
            nombre = libro.hoja(nombre)
        except KeyError:
            return REF
        return Rango(nombre, r1, c1, r2, c2)
    return f


# --------------------------------------------------------------------------------------------------------------------
# Valores.

def _escalar(libro: Libro, v: Any) -> Any:
    if isinstance(v, Rango):
        return libro.valor(v.hoja, v.r1, v.c1)
    return v


def _num(v: Any) -> Any:
    if isinstance(v, ErrorXL):
        return v
    if v is None or v == '':
        return 0.0
    if isinstance(v, bool):
        return float(v)
    if isinstance(v, (int, float)):
        return float(v)
    try:
        return float(str(v).replace(',', '.'))
    except ValueError:
        return VALOR


def _texto(v: Any) -> str:
    if v is None:
        return ''
    if isinstance(v, bool):
        return 'TRUE' if v else 'FALSE'
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


def _neg(v: Any) -> Any:
    n = _num(v)
    return n if isinstance(n, ErrorXL) else -n


def _arit(op: str, a: Any, b: Any) -> Any:
    a, b = _num(a), _num(b)
    if isinstance(a, ErrorXL):
        return a
    if isinstance(b, ErrorXL):
        return b
    if op == '+':
        return a + b
    if op == '-':
        return a - b
    if op == '*':
        return a * b
    if op == '/':
        return DIV0 if b == 0 else a / b
    try:
        return float(a ** b)
    except (OverflowError, ZeroDivisionError, ValueError):
        return NUM


def _comparable(v: Any) -> tuple[int, Any]:
    if v is None:
        return (0, 0.0)
    if isinstance(v, bool):
        return (2, v)
    if isinstance(v, (int, float)):
        return (0, float(v))
    return (1, str(v).upper())


def _comparar(op: str, a: Any, b: Any) -> Any:
    if isinstance(a, ErrorXL):
        return a
    if isinstance(b, ErrorXL):
        return b
    if a is None and isinstance(b, str):
        a = ''
    if b is None and isinstance(a, str):
        b = ''
    x, y = _comparable(a), _comparable(b)
    return {'=': x == y, '<>': x != y, '<': x < y, '>': x > y, '<=': x <= y, '>=': x >= y}[op]


def _binario(libro: Libro, op: str, izq: Callable, der: Callable) -> Callable:
    if op == '&':
        def concat(ctx):
            a, b = _escalar(libro, izq(ctx)), _escalar(libro, der(ctx))
            for v in (a, b):
                if isinstance(v, ErrorXL):
                    return v
            return _texto(a) + _texto(b)
        return concat
    if op in ('=', '<>', '<', '>', '<=', '>='):
        return lambda ctx: _comparar(op, _escalar(libro, izq(ctx)), _escalar(libro, der(ctx)))
    return lambda ctx: _arit(op, _escalar(libro, izq(ctx)), _escalar(libro, der(ctx)))


# --------------------------------------------------------------------------------------------------------------------
# Funciones.

def _criterio(c: Any) -> Callable[[Any], bool]:
    """El criterio de SUMIF/SUMIFS/COUNTIF: número, texto (sin distinguir mayúsculas, con comodines) u operador."""
    if isinstance(c, (int, float)) and not isinstance(c, bool):
        x = float(c)
        return lambda v: isinstance(v, (int, float)) and not isinstance(v, bool) and float(v) == x or (
            isinstance(v, str) and _num(v) == x)
    s = _texto(c)
    m = re.match(r'^(<=|>=|<>|<|>|=)?(.*)$', s, re.S)
    op, resto = m.group(1) or '=', m.group(2)
    n = _num(resto) if resto != '' else None
    if n is not None and not isinstance(n, ErrorXL) and op != '=' or (op == '=' and n is not None
                                                                      and not isinstance(n, ErrorXL)
                                                                      and resto.strip() != ''):
        def num(v: Any) -> bool:
            if isinstance(v, bool) or not isinstance(v, (int, float)):
                if op == '<>':
                    return True
                return False
            return _comparar(op, float(v), n) is True
        return num
    patron = re.compile('^' + re.escape(resto.upper()).replace(r'\*', '.*').replace(r'\?', '.') + '$', re.S)
    if op == '=':
        if resto == '':
            return lambda v: v is None or v == ''
        return lambda v: isinstance(v, str) and bool(patron.match(v.upper()))
    if op == '<>':
        return lambda v: not (isinstance(v, str) and bool(patron.match(v.upper()))) if resto else (
            v is not None and v != '')
    return lambda v: isinstance(v, str) and _comparar(op, v.upper(), resto.upper()) is True


def _sumar(vals: Iterable[Any]) -> Any:
    t = 0.0
    for v in vals:
        if isinstance(v, ErrorXL):
            return v
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            t += v
    return t


def _buscar_aprox(claves: list[Any], x: Any) -> int | None:
    """La última posición con clave ≤ x (búsqueda aproximada sobre claves ordenadas, como Excel)."""
    cx = _comparable(x)
    lo, hi, mejor = 0, len(claves) - 1, None
    while lo <= hi:
        mid = (lo + hi) // 2
        k = claves[mid]
        if k is None:
            hi = mid - 1
            continue
        if _comparable(k)[0] == cx[0] and _comparable(k) <= cx:
            mejor, lo = mid, mid + 1
        else:
            hi = mid - 1
    return mejor


def _exacta(claves: list[Any], x: Any) -> int | None:
    cx = _comparable(x)
    for i, k in enumerate(claves):
        if k is not None and _comparable(k) == cx:
            return i
    return None


def _funcion(libro: Libro, nombre: str, args: list[Callable]) -> Callable:
    esc = lambda v: _escalar(libro, v)  # noqa: E731

    def valores(ctx, fs) -> list[Any]:
        out = []
        for f in fs:
            v = f(ctx)
            if isinstance(v, Rango):
                out += [x for x in libro.plano(v) if isinstance(x, (int, float, ErrorXL)) and not isinstance(x, bool)]
            else:
                out.append(_num(v) if not isinstance(v, ErrorXL) else v)
        return out

    if nombre == 'IF':
        def si(ctx):
            c = esc(args[0](ctx))
            if isinstance(c, ErrorXL):
                return c
            cierto = c if isinstance(c, bool) else (_num(c) != 0 if not isinstance(_num(c), ErrorXL) else False)
            if cierto:
                return esc(args[1](ctx)) if len(args) > 1 else True
            return esc(args[2](ctx)) if len(args) > 2 else False
        return si
    if nombre == 'IFERROR':
        def sierror(ctx):
            v = esc(args[0](ctx))
            return esc(args[1](ctx)) if isinstance(v, ErrorXL) else v
        return sierror
    if nombre == 'SUM':
        return lambda ctx: _sumar(valores(ctx, args))
    if nombre in ('MAX', 'MIN'):
        def extremo(ctx):
            vs = valores(ctx, args)
            for v in vs:
                if isinstance(v, ErrorXL):
                    return v
            return (max if nombre == 'MAX' else min)(vs) if vs else 0.0
        return extremo
    if nombre == 'AVERAGE':
        def media(ctx):
            vs = valores(ctx, args)
            for v in vs:
                if isinstance(v, ErrorXL):
                    return v
            return sum(vs) / len(vs) if vs else DIV0
        return media
    if nombre in ('SUMIF', 'COUNTIF'):
        def sumasi(ctx):
            rango = args[0](ctx)
            if not isinstance(rango, Rango):
                return VALOR
            crit = _criterio(esc(args[1](ctx)))
            suma = args[2](ctx) if len(args) > 2 and nombre == 'SUMIF' else None
            if suma is None:
                suma = rango
            if not isinstance(suma, Rango):
                return VALOR
            r2 = min(rango.r2, libro.dim.get(rango.hoja, (rango.r2, 0))[0])
            total, n = 0.0, 0
            for i, r in enumerate(range(rango.r1, r2 + 1)):
                for j, c in enumerate(range(rango.c1, rango.c2 + 1)):
                    if crit(libro.valor(rango.hoja, r, c)):
                        n += 1
                        if nombre == 'SUMIF':
                            v = libro.valor(suma.hoja, suma.r1 + i, suma.c1 + j)
                            if isinstance(v, ErrorXL):
                                return v
                            if isinstance(v, (int, float)) and not isinstance(v, bool):
                                total += v
            return total if nombre == 'SUMIF' else float(n)
        return sumasi
    if nombre in ('SUMIFS', 'COUNTIFS'):
        def sumasis(ctx):
            pares = args[1:] if nombre == 'SUMIFS' else args
            suma = args[0](ctx) if nombre == 'SUMIFS' else None
            rangos = [pares[k](ctx) for k in range(0, len(pares), 2)]
            crits = [_criterio(esc(pares[k](ctx))) for k in range(1, len(pares), 2)]
            if any(not isinstance(x, Rango) for x in rangos) or (suma is not None and not isinstance(suma, Rango)):
                return VALOR
            base = suma or rangos[0]
            r2 = min(base.r2, libro.dim.get(base.hoja, (base.r2, 0))[0])
            total, n = 0.0, 0
            for i in range(r2 - base.r1 + 1):
                for j in range(base.ancho):
                    if all(cr(libro.valor(rg.hoja, rg.r1 + i, rg.c1 + j)) for rg, cr in zip(rangos, crits)):
                        n += 1
                        if suma is not None:
                            v = libro.valor(suma.hoja, suma.r1 + i, suma.c1 + j)
                            if isinstance(v, ErrorXL):
                                return v
                            if isinstance(v, (int, float)) and not isinstance(v, bool):
                                total += v
            return total if nombre == 'SUMIFS' else float(n)
        return sumasis
    if nombre in ('VLOOKUP', 'HLOOKUP'):
        def busca(ctx):
            x = esc(args[0](ctx))
            if isinstance(x, ErrorXL):
                return x
            tabla = args[1](ctx)
            if not isinstance(tabla, Rango):
                return VALOR
            k = _num(esc(args[2](ctx)))
            if isinstance(k, ErrorXL):
                return k
            k = int(k)
            aprox = True if len(args) < 4 else esc(args[3](ctx))
            aprox = bool(_num(aprox)) if not isinstance(aprox, bool) else aprox
            if nombre == 'VLOOKUP':
                r2 = min(tabla.r2, libro.dim.get(tabla.hoja, (tabla.r2, 0))[0])
                claves = [libro.valor(tabla.hoja, r, tabla.c1) for r in range(tabla.r1, r2 + 1)]
            else:
                c2 = min(tabla.c2, libro.dim.get(tabla.hoja, (0, tabla.c2))[1])
                claves = [libro.valor(tabla.hoja, tabla.r1, c) for c in range(tabla.c1, c2 + 1)]
            i = _buscar_aprox(claves, x) if aprox else _exacta(claves, x)
            if i is None:
                return NA
            if k < 1:
                return VALOR
            if nombre == 'VLOOKUP':
                return libro.valor(tabla.hoja, tabla.r1 + i, tabla.c1 + k - 1)
            return libro.valor(tabla.hoja, tabla.r1 + k - 1, tabla.c1 + i)
        return busca
    if nombre == 'XLOOKUP' and len(args) in (3, 4):
        # Solo la coincidencia exacta, que es la de por defecto; con modo de coincidencia o de búsqueda queda sin calcular.
        def buscax(ctx):
            x = esc(args[0](ctx))
            if isinstance(x, ErrorXL):
                return x
            claves, salida = args[1](ctx), args[2](ctx)
            if not isinstance(claves, Rango) or not isinstance(salida, Rango):
                return VALOR
            alto, ancho = libro.dim.get(claves.hoja, (claves.r2, claves.c2))
            r2, c2 = min(claves.r2, alto), min(claves.c2, ancho)
            if claves.c1 == claves.c2:
                i = _exacta([libro.valor(claves.hoja, r, claves.c1) for r in range(claves.r1, r2 + 1)], x)
                hallado = None if i is None else (salida.r1 + i, salida.c1)
            else:
                i = _exacta([libro.valor(claves.hoja, claves.r1, c) for c in range(claves.c1, c2 + 1)], x)
                hallado = None if i is None else (salida.r1, salida.c1 + i)
            if hallado is None:
                return esc(args[3](ctx)) if len(args) > 3 else NA
            return libro.valor(salida.hoja, *hallado)
        return buscax
    if nombre == 'MATCH':
        def coincide(ctx):
            x = esc(args[0](ctx))
            if isinstance(x, ErrorXL):
                return x
            rango = args[1](ctx)
            if not isinstance(rango, Rango):
                return NA
            tipo = _num(esc(args[2](ctx))) if len(args) > 2 else 1.0
            claves = libro.plano(rango)
            i = _exacta(claves, x) if tipo == 0 else _buscar_aprox(claves, x) if tipo > 0 else None
            return NA if i is None else float(i + 1)
        return coincide
    if nombre == 'INDEX':
        def indice(ctx):
            rango = args[0](ctx)
            if not isinstance(rango, Rango):
                return REF
            f = int(_num(esc(args[1](ctx)))) if len(args) > 1 else 1
            c = int(_num(esc(args[2](ctx)))) if len(args) > 2 else 1
            if rango.alto == 1 and len(args) == 2:
                f, c = 1, f
            return libro.valor(rango.hoja, rango.r1 + f - 1, rango.c1 + c - 1)
        return indice
    if nombre == 'OFFSET':
        def desplaza(ctx):
            base = args[0](ctx)
            if not isinstance(base, Rango):
                return REF
            df = int(_num(esc(args[1](ctx))))
            dc = int(_num(esc(args[2](ctx))))
            alto = int(_num(esc(args[3](ctx)))) if len(args) > 3 and args[3](ctx) is not None else base.alto
            ancho = int(_num(esc(args[4](ctx)))) if len(args) > 4 and args[4](ctx) is not None else base.ancho
            r1, c1 = base.r1 + df, base.c1 + dc
            if r1 < 1 or c1 < 1:
                return REF
            return Rango(base.hoja, r1, c1, r1 + alto - 1, c1 + ancho - 1)
        return desplaza
    if nombre in ('COLUMN', 'ROW'):
        def posicion(ctx):
            if not args:
                return float(ctx[2] if nombre == 'COLUMN' else ctx[1])
            rg = args[0](ctx)
            if not isinstance(rg, Rango):
                return VALOR
            return float(rg.c1 if nombre == 'COLUMN' else rg.r1)
        return posicion
    if nombre == 'CELL':
        def celda(ctx):
            tipo = _texto(esc(args[0](ctx))).lower()
            rg = args[1](ctx) if len(args) > 1 else None
            hoja = rg.hoja if isinstance(rg, Rango) else ctx[0]
            if tipo in ('filename', 'nombrearchivo'):          # el libro vigente lo trae en castellano
                return f'[{libro.nombre}]{hoja}'
            return VALOR
        return celda
    if nombre in ('RIGHT', 'LEFT'):
        def corta(ctx):
            s = esc(args[0](ctx))
            if isinstance(s, ErrorXL):
                return s
            n = int(_num(esc(args[1](ctx)))) if len(args) > 1 else 1
            t = _texto(s)
            return (t[-n:] if n else '') if nombre == 'RIGHT' else t[:n]
        return corta
    if nombre == 'MID':
        def medio(ctx):
            t = _texto(esc(args[0](ctx)))
            i, n = int(_num(esc(args[1](ctx)))), int(_num(esc(args[2](ctx))))
            return t[i - 1:i - 1 + n]
        return medio
    if nombre == 'LEN':
        return lambda ctx: float(len(_texto(esc(args[0](ctx)))))
    if nombre in ('UPPER', 'LOWER', 'TRIM'):
        def texto(ctx):
            s = esc(args[0](ctx))
            if isinstance(s, ErrorXL):
                return s
            t = _texto(s)
            return t.upper() if nombre == 'UPPER' else t.lower() if nombre == 'LOWER' else ' '.join(t.split())
        return texto
    if nombre in ('ROUND', 'ROUNDUP', 'ROUNDDOWN'):
        def redondea(ctx):
            x = _num(esc(args[0](ctx)))
            d = int(_num(esc(args[1](ctx)))) if len(args) > 1 else 0
            if isinstance(x, ErrorXL):
                return x
            f = 10.0 ** d
            if nombre == 'ROUND':
                return math.floor(abs(x) * f + 0.5) / f * (1 if x >= 0 else -1)
            g = math.ceil if nombre == 'ROUNDUP' else math.floor
            return g(abs(x) * f) / f * (1 if x >= 0 else -1)
        return redondea
    if nombre == 'ABS':
        return lambda ctx: (lambda x: x if isinstance(x, ErrorXL) else abs(x))(_num(esc(args[0](ctx))))
    if nombre in ('AND', 'OR'):
        def logico(ctx):
            vs = [esc(a(ctx)) for a in args]
            bs = [bool(v) if isinstance(v, bool) else _num(v) != 0 for v in vs]
            return all(bs) if nombre == 'AND' else any(bs)
        return logico
    if nombre == 'NOT':
        return lambda ctx: not bool(_num(esc(args[0](ctx))))
    if nombre in ('ISERROR', 'ISNA'):
        return lambda ctx: (lambda v: isinstance(v, ErrorXL) and (nombre == 'ISERROR' or v == NA))(esc(args[0](ctx)))
    if nombre == 'LN':
        return lambda ctx: (lambda x: x if isinstance(x, ErrorXL) else (math.log(x) if x > 0 else NUM))(
            _num(esc(args[0](ctx))))
    if nombre == 'EXP':
        return lambda ctx: (lambda x: x if isinstance(x, ErrorXL) else math.exp(x))(_num(esc(args[0](ctx))))
    if nombre == 'TRANSPOSE':
        # Fórmula matricial (Tasas!E4 del vigente): openpyxl solo da la celda ancla, y su valor es el primero.
        return lambda ctx: args[0](ctx)
    if nombre == 'YEAR':
        def anio(ctx):
            x = _num(esc(args[0](ctx)))
            return x if isinstance(x, ErrorXL) else float((_EPOCA + timedelta(days=x)).year)
        return anio

    def desconocida(_ctx):
        libro.desconocidas.add(nombre)
        return NOMBRE
    return desconocida


def calcular(wb: Any, hojas: Iterable[str], *, nombre: str = 'libro.xlsx') -> dict[str, Any]:
    """Las hojas pedidas calculadas desde el libro escrito en memoria (openpyxl). Devuelve, por hoja, sus celdas con
    fórmula y su valor (``{"F-121": {"E10": 1.23, …}}``), los errores que quedaron y las funciones desconocidas."""
    libro = Libro.de_openpyxl(wb, nombre)
    salida: dict[str, Any] = {'hojas': {}, 'errores': {}, 'desconocidas': []}
    from .formatos_plantilla import letra
    for h in hojas:
        try:
            hoja = libro.hoja(h)
        except KeyError:
            continue
        valores = libro.calcular_hoja(hoja)
        salida['hojas'][hoja] = {f'{letra(c)}{r}': (None if isinstance(v, Rango) else v)
                                 for (r, c), v in sorted(valores.items())}
        salida['errores'][hoja] = sum(1 for v in valores.values() if isinstance(v, ErrorXL))
    salida['desconocidas'] = sorted(libro.desconocidas)
    # Las fórmulas compiladas apuntan al libro y el libro a ellas: sin vaciarlo, su copia de todas las celdas seguía en
    # memoria al guardar, el paso que más pide (F-100 del área de referencia, 2026-12-27: cortado por falta de memoria).
    for d in (libro.celdas, libro._memo, libro._compiladas):
        d.clear()
    return salida


def anio_de_fila(libro: Libro, hoja: str, r: int, hasta: int) -> int | None:
    """107:RF-226: el año de una fila del F-100: el primer valor de año a la izquierda de sus entradas (escrito o
    fórmula «=A9+1»). Vive aquí, con el libro evaluable, porque lo usan los productores, el econométrico y las tasas:
    en ``f100_productores`` cerraba un ciclo con los dos (002:RF-5)."""
    from .formatos_plantilla import es_anio
    for c in range(1, hasta):
        v = libro.valor(hoja, r, c)
        if es_anio(v):
            return int(v)
    return None

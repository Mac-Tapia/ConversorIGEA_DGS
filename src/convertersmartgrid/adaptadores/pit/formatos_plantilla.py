"""Un libro de formatos del PIT (F-100, F-200, F-300…) como plantilla del periodo siguiente (spec 107, RF-210 a RF-216).

El F-100 vigente de un área (el «PI 2025-2029» que la empresa presentó) ya trae toda la cadena de cálculo: Registros →
F-102/F-103 → F-101 → F-109 … F-113 → F-114 … F-121. Para el periodo siguiente no se reescribe esa cadena: se copia el
libro, se desplazan los años y solo se reescriben las celdas con datos de entrada; las fórmulas recalculan el resto.

- ``clasificar_libro`` lee el libro (openpyxl en solo lectura, nunca COM) y dice de cada hoja qué celdas son de entrada
  (valor escrito) y cuáles de cálculo (fórmula), de qué hojas toma cada una, y el año base y los años de cabecera. No
  conoce ningún nombre de hoja: todo sale del propio libro, de cualquier empresa, área y periodo.
- ``construir_libro`` escribe la copia del periodo nuevo: años desplazados, cada celda de entrada con su fuente o
  vaciada como hueco con su motivo (nunca el valor del periodo anterior como nuevo), y comprueba que las fórmulas de
  todas las hojas son las mismas antes y después.
"""
from __future__ import annotations

import hashlib
import os
import re
import shutil
import unicodedata
import zipfile
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any

from ...dominio.pit import PitError
from ...dominio.util import sha256_file

#: Un año de cabecera: entero de cuatro cifras en este rango (el F-104 vigente va de 2002 al horizonte de 2052).
ANIO_MIN, ANIO_MAX = 1950, 2100
#: Una fórmula que encadena años («=E2+1»): marca a su origen como año de cabecera aunque esté solo.
_SIGUIENTE = re.compile(r'^=\s*\+?\s*\$?([A-Z]{1,3})\$?(\d+)\s*[+-]\s*1\s*$')
#: Referencias a otra hoja dentro de una fórmula: 'F-113'!A1 o Registros!A1.
_REF_HOJA = re.compile(r"'((?:[^']|'')+)'!|(?<![\w.'\]])([A-Za-z_][\w.\-]*)!")
_ANIO_TEXTO = re.compile(r'(?<!\d)((?:19|20)\d\d)(?!\d)')
#: Coincidencia mínima (Dice de las palabras) entre el rótulo de una columna de la plantilla y el de la fuente.
UMBRAL_ROTULO = 0.5


class FormatosError(PitError):
    """Un libro que no sirve como plantilla, o una construcción que alteraría sus fórmulas."""


def letra(n: int) -> str:
    s = ''
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def numero(letras: str) -> int:
    n = 0
    for ch in letras:
        n = n * 26 + ord(ch) - 64
    return n


def normal(v: Any) -> str:
    """Texto comparable: sin tildes, en minúsculas y con espacios simples (los rótulos llegan con «Tensión» o
    «TENSIÓN» y, en el F-100 vigente, con la codificación rota: «A�O»)."""
    t = unicodedata.normalize('NFKD', str(v if v is not None else '')).encode('ascii', 'ignore').decode('ascii')
    return re.sub(r'\s+', ' ', re.sub(r'[^0-9a-zA-Z.+]+', ' ', t)).strip().lower()


def fichas(v: Any) -> set[str]:
    """Las palabras de un rótulo que sirven para casarlo con el de otra tabla."""
    return {p for p in re.findall(r'[a-z]+|\d+(?:\.\d+)?', normal(v)) if len(p) > 1 or p.isdigit()}


def _dice(a: set[str], b: set[str]) -> float:
    return 2 * len(a & b) / (len(a) + len(b)) if a and b else 0.0


def _clase_valor(v: Any) -> str:
    if v is None or (isinstance(v, str) and not v.strip()):
        return ''
    if isinstance(v, str):
        return 'formula' if v.startswith('=') else 'texto'
    if isinstance(v, bool):
        return 'bool'
    if isinstance(v, (int, float)):
        return 'numero'
    if isinstance(v, (datetime, date, time, timedelta)):
        return 'fecha'
    if hasattr(v, 'text'):                                             # ArrayFormula / DataTableFormula
        return 'formula'
    return 'texto'


def _texto_formula(v: Any) -> str:
    return v if isinstance(v, str) else f'{{{getattr(v, "ref", "")}}}{getattr(v, "text", v)}'


def _json(v: Any) -> Any:
    return v.isoformat() if isinstance(v, (datetime, date, time)) else str(v) if isinstance(v, timedelta) else v


def es_anio(v: Any) -> bool:
    if isinstance(v, bool):
        return False
    if isinstance(v, int):
        return ANIO_MIN <= v <= ANIO_MAX
    return isinstance(v, float) and v.is_integer() and ANIO_MIN <= v <= ANIO_MAX


def hojas_de_formula(texto: str) -> set[str]:
    """Las hojas a las que apunta una fórmula (sin las de otro libro: el F-100 vigente no tiene ninguna)."""
    return {(citada.replace("''", "'") if citada else suelta) for citada, suelta in _REF_HOJA.findall(texto)
            if not (citada or suelta).startswith('[')}


@dataclass
class Columna:
    letra: str
    entradas: int = 0
    formulas: int = 0
    textos_en_datos: int = 0
    fila_min: int = 0
    fila_max: int = 0
    cabecera: str = ''


@dataclass
class Hoja:
    nombre: str
    tipo: str                          # entrada, calculo, mixta o vacia
    entradas: int
    formulas: int
    rotulos: int
    origenes: list[str]
    anios_cabecera: list[int]
    columnas_entrada: list[Columna]
    huella_formulas: str
    #: Para ``construir_libro``: las celdas de entrada por columna, los años de cabecera con su valor, la primera fila
    #: de datos de cada columna, los textos de su cabecera por celda y las etiquetas de cada fila.
    celdas: dict[int, list[int]] = field(default_factory=dict, repr=False)
    anios: dict[tuple[int, int], int] = field(default_factory=dict, repr=False)
    fila_datos: dict[int, int] = field(default_factory=dict, repr=False)
    textos_cabecera: dict[tuple[int, int], str] = field(default_factory=dict, repr=False)
    etiquetas: dict[int, tuple[Any, ...]] = field(default_factory=dict, repr=False)
    textos_datos: dict[tuple[int, int], str] = field(default_factory=dict, repr=False)
    parametros: dict[tuple[int, int], Any] = field(default_factory=dict, repr=False)

    def a_dict(self) -> dict[str, Any]:
        return {'hoja': self.nombre, 'tipo': self.tipo, 'entradas': self.entradas, 'formulas': self.formulas,
                'rotulos': self.rotulos,
                'parametros': {f'{letra(c)}{r}': _json(v) for (r, c), v in sorted(self.parametros.items())},
                'origenes': self.origenes, 'anios_cabecera': self.anios_cabecera,
                'columnas_entrada': [asdict(c) for c in self.columnas_entrada],
                'huella_formulas': self.huella_formulas}


@dataclass
class Clasificacion:
    ruta: str
    anio_base: int | None
    anios_cabecera: list[int]
    hojas: list[Hoja]

    def hoja(self, nombre: str) -> Hoja:
        for h in self.hojas:
            if h.nombre == nombre:
                return h
        raise KeyError(nombre)

    def orden_de_calculo(self) -> list[str]:
        """Las hojas en el orden de la cadena: cada una después de las hojas de las que toma (orden topológico estable;
        un ciclo, que Excel admite con cálculo iterativo, se corta en el orden del libro)."""
        nombres = [h.nombre for h in self.hojas]
        deps = {h.nombre: [o for o in h.origenes if o in nombres and o != h.nombre] for h in self.hojas}
        salida: list[str] = []
        visto: set[str] = set()

        def visitar(n: str, camino: frozenset[str]) -> None:
            if n in visto or n in camino:
                return
            for d in deps[n]:
                visitar(d, camino | {n})
            visto.add(n)
            salida.append(n)
        for n in nombres:
            visitar(n, frozenset())
        return salida

    def a_dict(self) -> dict[str, Any]:
        return {'ruta': self.ruta, 'anio_base': self.anio_base, 'anios_cabecera': self.anios_cabecera,
                'orden': self.orden_de_calculo(), 'hojas': [h.a_dict() for h in self.hojas]}


def _hoja_de_filas(nombre: str, filas: Iterable[tuple[int, Sequence[Any]]]) -> tuple[Hoja, Counter]:
    """Clasifica una hoja desde sus filas (número de fila, valores desde la columna A). Devuelve también los años de
    las fechas escritas (para el año base de la medición)."""
    constantes: dict[tuple[int, int], tuple[str, Any]] = {}
    formulas: dict[tuple[int, int], str] = {}
    anios_fecha: Counter = Counter()
    for r, valores in filas:
        for c0, v in enumerate(valores):
            k = _clase_valor(v)
            if not k:
                continue
            if k == 'formula':
                formulas[(r, c0 + 1)] = _texto_formula(v)
            else:
                constantes[(r, c0 + 1)] = (k, v)
                if k == 'fecha' and isinstance(v, (datetime, date)):
                    anios_fecha[v.year] += 1
    # Años de cabecera: un año con otro contiguo (±1) o citado por una fórmula «=X+1» (Tasas: 2022 escrito y los
    # siguientes como fórmula).
    citados = set()
    for f in formulas.values():
        m = _SIGUIENTE.match(f)
        if m:
            citados.add((int(m.group(2)), numero(m.group(1))))
    # Una serie de años con un vecino ±1 solo cuenta si en su fila (o columna) los años son mayoría: en Registros hay
    # lecturas de kWh entre 1950 y 2100 contiguas (y el índice 1950, 1951…) que no son años.
    num_f: Counter = Counter()
    num_c: Counter = Counter()
    anio_f: Counter = Counter()
    anio_c: Counter = Counter()
    for (r, c), (k, v) in constantes.items():
        if k == 'numero':
            num_f[r] += 1
            num_c[c] += 1
            if es_anio(v):
                anio_f[r] += 1
                anio_c[c] += 1
    anios: dict[tuple[int, int], int] = {}
    for (r, c), (k, v) in constantes.items():
        if k != 'numero' or not es_anio(v):
            continue
        y = int(v)

        def es_vecino(p: tuple[int, int]) -> bool:
            n = constantes.get(p)
            return bool(n) and n[0] == 'numero' and es_anio(n[1]) and abs(int(n[1]) - y) == 1
        fila = (es_vecino((r, c + 1)) or es_vecino((r, c - 1))) and 2 * anio_f[r] >= num_f[r]
        columna = (es_vecino((r + 1, c)) or es_vecino((r - 1, c))) and 2 * anio_c[c] >= num_c[c]
        if (r, c) in citados or fila or columna:
            anios[(r, c)] = y
    # Numeración (1, 2, 3…): una columna cuyas constantes van con su fila (valor − fila constante en el 90 %) es un
    # índice, no un dato (Registros, columna A: 1 en la fila 5 … 35 040 en la fila 35 044).
    por_col: dict[int, list[tuple[int, Any]]] = defaultdict(list)
    for (r, c), (k, v) in constantes.items():
        if k in ('numero', 'fecha', 'bool') and (r, c) not in anios:
            por_col[c].append((r, v))
    indices = set()
    for c, vals in por_col.items():
        vals.sort(key=lambda x: x[0])
        r0 = vals[0][0] if vals else 0
        en_su_sitio = sum(1 for r, v in vals if isinstance(v, int) and not isinstance(v, bool) and v == r - r0 + 1)
        if len(vals) >= 3 and en_su_sitio >= 0.9 * len(vals):
            indices.add(c)
    # Parámetros de la metodología, que no son datos del periodo y se conservan: lo escrito encima de la primera fila
    # de años de la hoja (las rampas de incorporación del F-113, encima de sus años en la fila 10) y la constante
    # suelta de una columna (el selector «1» de F-110 a F-112, el «8» del área en F-103).
    tope_anios = min((r for r, _ in anios), default=None)
    parametros: dict[tuple[int, int], Any] = {}
    for c, vals in list(por_col.items()):
        if c in indices:
            continue
        sueltos = [(r, v) for r, v in vals if tope_anios is not None and r < tope_anios] if len(vals) > 1 else vals
        for r, v in sueltos:
            parametros[(r, c)] = v
        por_col[c] = [(r, v) for r, v in vals if (r, c) not in parametros]
    celdas = {c: [r for r, _ in vals] for c, vals in por_col.items() if c not in indices and vals}
    primera = {c: rs[0] for c, rs in celdas.items()}
    # Textos dentro de los datos de una columna de entrada (los nombres de una lista: la columna A de «Factib.»).
    textos_datos: dict[tuple[int, int], str] = {}
    for (r, c), (k, v) in constantes.items():
        if k == 'texto' and c in primera and r > primera[c]:
            textos_datos[(r, c)] = str(v)
    # Cabeceras: los textos encima de la primera fila de datos; en las últimas filas de la cabecera, una celda vacía
    # toma el texto de la izquierda (el nombre de la empresa en Registros abarca sus kWh y kVARh sin estar combinado).
    textos = {p: str(v) for p, (k, v) in constantes.items() if k == 'texto'}
    textos_cabecera: dict[tuple[int, int], str] = {}
    columnas = []
    for c in sorted(primera):
        partes = []
        for r in range(1, primera[c]):
            v = textos.get((r, c))
            if v is not None:
                textos_cabecera[(r, c)] = v
            elif r >= primera[c] - 3:
                for cc in range(c - 1, 0, -1):
                    if (r, cc) in textos:
                        v = textos[(r, cc)]
                        break
                    if (r, cc) in constantes or (r, cc) in formulas:
                        break
            if v is not None and v.strip():
                partes.append(v.strip())
        filas_c = celdas[c]
        columnas.append(Columna(letra(c), len(filas_c), sum(1 for (_, cc) in formulas if cc == c),
                                sum(1 for (_, cc) in textos_datos if cc == c), filas_c[0], filas_c[-1],
                                ' | '.join(dict.fromkeys(partes))))
    # Etiquetas de cada fila: los textos, años e índices a la izquierda de su primera celda de entrada.
    primera_de_fila: dict[int, int] = {}
    for c, rs in celdas.items():
        for r in rs:
            primera_de_fila[r] = min(primera_de_fila.get(r, c), c)
    por_fila: dict[int, list[tuple[int, Any]]] = defaultdict(list)
    for (r, c), (k, v) in constantes.items():
        if r in primera_de_fila and c < primera_de_fila[r] and (k == 'texto' or (r, c) in anios):
            por_fila[r].append((c, v))
    etiquetas = {r: tuple(v for _, v in sorted(vs, key=lambda x: x[0])) for r, vs in por_fila.items()}
    origenes = sorted({o for f in formulas.values() for o in hojas_de_formula(f)} - {nombre})
    huella = hashlib.sha256('\n'.join(f'{r},{c}={f}' for (r, c), f in sorted(formulas.items())).encode('utf-8'))
    entradas = sum(len(rs) for rs in celdas.values())
    anios_cab = sorted(set(anios.values()) | {int(y) for (_, c), texto in textos_cabecera.items() if c in celdas
                                              for y in _ANIO_TEXTO.findall(texto)})
    tipo = (('parametros' if parametros else 'vacia') if not entradas and not formulas else 'calculo' if not entradas
            else 'entrada' if not formulas else 'mixta')
    hoja = Hoja(nombre, tipo, entradas, len(formulas), len(textos), origenes, anios_cab, columnas, huella.hexdigest(),
                celdas=celdas, anios=anios, fila_datos=primera, textos_cabecera=textos_cabecera, etiquetas=etiquetas,
                textos_datos=textos_datos, parametros=parametros)
    return hoja, anios_fecha


def _anio_base(hojas: Sequence[Hoja], anios_fecha: Counter) -> int | None:
    """El año base: el de la medición si el libro la trae (Registros, cada 15 minutos de un año; la última lectura cae
    a las 00:00 del 1 de enero siguiente y por eso vale la moda, no el máximo). Sin medición, el año que más series de
    años de cabecera abre: las proyecciones (F-106, F-107, Tasas) arrancan en el año base."""
    if anios_fecha:
        return anios_fecha.most_common(1)[0][0]
    inicios: Counter = Counter()
    for h in hojas:
        for (r, c), y in h.anios.items():
            if (r, c - 1) not in h.anios and (r - 1, c) not in h.anios:
                inicios[y] += 1
    return max(inicios, key=lambda y: (inicios[y], y)) if inicios else None


def _abrir(ruta: Path, **kw: Any) -> Any:
    import openpyxl
    try:
        return openpyxl.load_workbook(ruta, keep_links=False, **kw)
    except Exception as exc:  # noqa: BLE001 - openpyxl da errores de zip y de XML; se nombra el libro
        raise FormatosError(f'{ruta.name}: no se pudo leer como libro de Excel ({exc})') from exc


def clasificar_libro(ruta: Path | str) -> Clasificacion:
    """Clasifica cada hoja del libro: entradas, fórmulas, hojas de origen, años de cabecera y año base.

    Solo lectura con openpyxl (``read_only``): el libro oficial no se abre con COM ni se modifica."""
    ruta = Path(ruta)
    if not ruta.is_file():
        raise FormatosError(f'no existe el libro {ruta.name}')
    wb = _abrir(ruta, read_only=True, data_only=False)
    try:
        hojas, fechas = [], Counter()
        for ws in wb.worksheets:
            h, f = _hoja_de_filas(ws.title, enumerate(ws.iter_rows(values_only=True), start=1))
            hojas.append(h)
            fechas += f
    finally:
        wb.close()
    return Clasificacion(str(ruta), _anio_base(hojas, fechas), sorted({y for h in hojas for y in h.anios_cabecera}),
                         hojas)


def huellas_de_formulas(ruta: Path | str) -> dict[str, tuple[int, str]]:
    """Por hoja, el número de fórmulas y la huella de sus textos con su posición: lo que ``construir_libro`` compara
    antes y después."""
    wb = _abrir(Path(ruta), read_only=True, data_only=False)
    try:
        salida = {}
        for ws in wb.worksheets:
            partes = []
            for r, fila in enumerate(ws.iter_rows(values_only=True), start=1):
                for c0, v in enumerate(fila):
                    if _clase_valor(v) == 'formula':
                        partes.append(f'{r},{c0 + 1}={_texto_formula(v)}')
            salida[ws.title] = (len(partes), hashlib.sha256('\n'.join(partes).encode('utf-8')).hexdigest())
        return salida
    finally:
        wb.close()


def graficos_del_libro(ruta: Path | str) -> int:
    """Los gráficos y dibujos del libro (openpyxl no los conserva al guardar: se dice, no se calla)."""
    try:
        with zipfile.ZipFile(ruta) as z:
            return sum(1 for n in z.namelist() if n.startswith(('xl/charts/chart', 'xl/drawings/drawing')))
    except zipfile.BadZipFile:
        return 0


# ---------------------------------------------------------------------------------------------------------------------
# Fuentes: un libro del espacio leído como tablas con su rótulo por columna.


@dataclass
class TablaFuente:
    libro: str
    hoja: str
    columnas: list[str]
    filas: list[list[Any]]


def tablas_de_fuente(ruta: Path | str) -> list[TablaFuente]:
    """Cada hoja de un libro de fuente como tabla: la fila de rótulos (la que más textos tiene entre las primeras) y
    sus filas de datos. Lectura con el lector común (calamine), para .xlsx, .xlsm, .xls y .xlsb."""
    from ...aplicacion.demanda_medida import abrir_libro, iterar_filas_de_hoja
    ruta = Path(ruta)
    libro = abrir_libro(ruta)
    salida = []
    for hoja in libro.sheet_names:
        filas = [list(f) for f in iterar_filas_de_hoja(libro, hoja)]
        if not filas:
            continue
        cabeza = filas[:30]
        textos = [sum(1 for v in f if isinstance(v, str) and v.strip() and not _ANIO_SOLO.match(v.strip()))
                  for f in cabeza]
        if not textos or max(textos) < 1:
            continue
        h = textos.index(max(textos))
        ancho = max(len(f) for f in filas)
        nombres = []
        for c in range(ancho):
            partes = []
            for r in range(max(0, h - 2), h + 1):
                fila = cabeza[r]
                v = fila[c] if c < len(fila) else None
                if (v is None or v == '') and r < h:
                    for cc in range(c - 1, -1, -1):
                        if cc < len(fila) and fila[cc] not in (None, ''):
                            v = fila[cc]
                            break
                if v not in (None, ''):
                    partes.append(str(v).strip())
            nombres.append(' | '.join(dict.fromkeys(partes)))
        datos = [f + [None] * (ancho - len(f)) for f in filas[h + 1:] if any(v not in (None, '') for v in f)]
        salida.append(TablaFuente(ruta.name, hoja, nombres, datos))
    return salida


_ANIO_SOLO = re.compile(r'^(19|20)\d\d$')


def _clave(v: Any) -> str:
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return normal(v)


def _poner(ws: Any, r: int, c: int, v: Any) -> None:
    """Escribe una celda; la parte tapada de un rango combinado no se puede escribir y no se ve (el F-100 vigente
    guarda valores viejos debajo de algunas combinaciones): se deja como está."""
    celda = ws.cell(r, c)
    if type(celda).__name__ != 'MergedCell':
        celda.value = v


@dataclass
class Hueco:
    hoja: str
    columna: str
    cabecera: str
    celdas: int
    motivo: str


@dataclass
class ResultadoHoja:
    hoja: str
    tipo: str
    clases: list[str]
    escritas: int = 0
    vaciadas: int = 0
    huecos: list[Hueco] = field(default_factory=list)

    @property
    def estado(self) -> str:
        return 'actualizada' if self.escritas else 'sin_fuente'

    def a_dict(self) -> dict[str, Any]:
        return {'hoja': self.hoja, 'tipo': self.tipo, 'clases': self.clases, 'estado': self.estado,
                'escritas': self.escritas, 'vaciadas': self.vaciadas, 'huecos': [asdict(h) for h in self.huecos],
                'motivo': '; '.join(dict.fromkeys(h.motivo for h in self.huecos))}


def clase_de_columna(reglas: Sequence[Mapping[str, Any]], hoja: str, cabecera: str) -> str | None:
    """La clase de fuente que alimenta una columna de entrada: la primera regla cuyo patrón de hoja (y de rótulo, si
    lo da) coincide. Las reglas son datos (``config/pit_f100_fuentes.json``), no nombres fijos en el código."""
    for r in reglas:
        if not re.search(str(r['hojas']), hoja, re.IGNORECASE):
            continue
        if r.get('columnas') and not re.search(str(r['columnas']), normal(cabecera), re.IGNORECASE):
            continue
        return str(r['clase'])
    return None


def _desplazar_texto(t: str, base: int, delta: int) -> str:
    """Los años de un rótulo de columna («SICOM 2022», «MD [MW] (2022)») desplazados al periodo nuevo; solo los del
    entorno del año base, para no mover el año de una norma citada en el título."""
    def mover(m: re.Match) -> str:
        y = int(m.group(1))
        return str(y + delta) if base - 30 <= y <= base + 40 else m.group(1)
    return _ANIO_TEXTO.sub(mover, t)


def _elegir_tabla(tablas: Sequence[TablaFuente], claves: Mapping[int, str]) -> tuple[TablaFuente | None, dict[int, int]]:
    """La tabla de la fuente que más columnas de la plantilla casa por su rótulo, y el casamiento columna → columna."""
    # Lo que distingue a cada columna de las demás del grupo tiene que estar en el rótulo de la fuente: el título de la
    # hoja, que arrastra a todas, no decide nada, y una barra de otra SET no casa aunque diga «Barra 10kV | kWh» igual.
    todas = {c: fichas(cab) for c, cab in claves.items()}
    comun = set.intersection(*todas.values()) if len(todas) > 1 else set()
    distintas = {}
    for c, cab in claves.items():
        propias = todas[c] - comun
        if len(todas) == 1 or not propias:
            propias = fichas(cab.split('|')[-1]) or todas[c]
        distintas[c] = propias
    mejor: tuple[float, TablaFuente | None, dict[int, int]] = (0.0, None, {})
    for t in tablas:
        fichas_t = [fichas(n) for n in t.columnas]
        casadas: dict[int, int] = {}
        total = 0.0
        for c in claves:
            puntos = [(_dice(todas[c], ft), j) for j, ft in enumerate(fichas_t)
                      if j not in casadas.values() and distintas[c] and distintas[c] <= ft]
            if not puntos:
                continue
            p, j = max(puntos, key=lambda x: (x[0], -x[1]))
            casadas[c] = j
            total += 1 + p
        if total > mejor[0]:
            mejor = (total, t, casadas)
    return mejor[1], mejor[2]


def _llenar_grupo(ws: Any, h: Hoja, cols: list[int], clase: str, tablas: Sequence[TablaFuente], delta: int,
                  base: int, res: ResultadoHoja, fecha_fuente: str) -> None:
    """Escribe las columnas ``cols`` de una hoja desde las tablas de su fuente.

    Si cada fila tiene una etiqueta única (un año, un sistema, una barra), se casa por etiqueta («clave»); si no, las
    filas de la fuente se escriben en orden («lista»: Registros, Factib.). Lo que no casa queda vacío como hueco."""
    claves = {c: _desplazar_texto(next((col.cabecera for col in h.columnas_entrada if col.letra == letra(c)), ''),
                                  base, delta) for c in cols}
    tabla, casadas = _elegir_tabla(tablas, claves)
    for c in cols:
        filas = h.celdas[c]
        filas_texto = sorted(r for (r, cc) in h.textos_datos if cc == c)
        todas = sorted(set(filas) | set(filas_texto))
        j = casadas.get(c)
        if tabla is None or j is None:
            for r in todas:
                _poner(ws, r, c, None)
            res.vaciadas += len(todas)
            res.huecos.append(Hueco(h.nombre, letra(c), claves[c], len(todas),
                                    f'la fuente «{clase}» ({fecha_fuente}) no trae la columna «{claves[c] or letra(c)}»'))
            continue
        etiquetas = [tuple(v + delta if (isinstance(v, int) and es_anio(v)) else v for v in h.etiquetas.get(r, ()))
                     for r in filas]
        unicas = bool(filas) and all(etiquetas) and len(set(etiquetas)) == len(etiquetas) and not filas_texto
        escritas = faltan = 0
        if unicas:
            # Cada fila por su etiqueta: un elemento distintivo (el que no repite otra fila) en la fila de la fuente.
            cuenta = Counter(_clave(e) for et in etiquetas for e in et)
            indice: dict[str, list[list[Any]]] = defaultdict(list)
            for f in tabla.filas:
                for i, v in enumerate(f):
                    if i != j and v not in (None, ''):
                        indice[_clave(v)].append(f)
            for r, et in zip(filas, etiquetas):
                distintivas = [_clave(e) for e in et if cuenta[_clave(e)] == 1] or [_clave(e) for e in et]
                candidatas = [f for d in distintivas for f in indice.get(d, ())]
                fila = max(candidatas, key=lambda f: sum(_clave(v) in {_clave(e) for e in et} for v in f),
                           default=None)
                v = fila[j] if fila is not None else None
                _poner(ws, r, c, v if v != '' else None)
                if v in (None, ''):
                    faltan += 1
                else:
                    escritas += 1
        else:
            valores = [f[j] for f in tabla.filas]
            for i, r in enumerate(todas):
                v = valores[i] if i < len(valores) else None
                _poner(ws, r, c, v if v != '' else None)
                if v in (None, ''):
                    faltan += 1
                else:
                    escritas += 1
            if len(valores) > len(todas):
                res.huecos.append(Hueco(h.nombre, letra(c), claves[c], len(valores) - len(todas),
                                        f'la fuente trae {len(valores)} filas y la hoja tiene sitio para {len(todas)}: '
                                        'las demás no se escriben'))
        res.escritas += escritas
        res.vaciadas += faltan
        if faltan:
            res.huecos.append(Hueco(h.nombre, letra(c), claves[c], faltan,
                                    f'la fuente «{clase}» no trae el valor de {faltan} filas'))


#: Un productor de hoja: calcula las celdas de entrada de una hoja desde lo ya escrito en el libro (F-106 desde las
#: ventas del F-105). Recibe el libro abierto, la hoja clasificada, la clasificación y el desplazamiento de años;
#: devuelve las celdas (fila, columna) → valor y los motivos de lo que no pudo dar.
ProductorHoja = Callable[[Any, 'Hoja', 'Clasificacion', int], tuple[dict[tuple[int, int], Any], list[str]]]


def _producir_hoja(ws: Any, h: Hoja, productor: ProductorHoja, wb: Any, clas: Clasificacion,
                   delta: int) -> ResultadoHoja:
    """Escribe una hoja con su productor: lo que da se escribe; el resto de sus entradas queda vacío como hueco.

    Los motivos pueden ser una lista (valen para toda la hoja) o, por columna, ``{letra: motivo}`` (107:RF-231: en
    «Registros» cada barra tiene el suyo). Las celdas que da el productor fuera de las de entrada son rótulos de fila
    (el nombre del usuario libre del F-113, 107:RF-234): se escriben, y un ``None`` las vacía."""
    res = ResultadoHoja(h.nombre, h.tipo, ['conversor'])
    try:
        celdas, motivos = productor(wb, h, clas, delta)
    except PitError as exc:
        celdas, motivos = {}, [str(exc)]
    por_columna = dict(motivos) if isinstance(motivos, Mapping) else {}
    motivo = ('; '.join(motivos) if not isinstance(motivos, Mapping) else por_columna.pop('*', '')) \
        or 'el modelo del conversor no da esta celda'
    entrada = {(r, c) for c, filas in h.celdas.items() for r in filas}
    for (r, c), v in celdas.items():
        if (r, c) not in entrada:
            _poner(ws, r, c, v)
    for c, filas in h.celdas.items():
        faltan = 0
        for r in filas:
            v = celdas.get((r, c))
            _poner(ws, r, c, v)
            if v is None:
                faltan += 1
            else:
                res.escritas += 1
        if faltan:
            res.vaciadas += faltan
            res.huecos.append(Hueco(h.nombre, letra(c), next(x.cabecera for x in h.columnas_entrada
                                                              if x.letra == letra(c)), faltan,
                                    por_columna.get(letra(c)) or motivo))
    return res


def construir_libro(plantilla: Path | str, destino: Path | str, *, anio_base: int,
                    fuentes: Mapping[str, Any], reglas: Sequence[Mapping[str, Any]],
                    motivos: Mapping[str, str] | None = None, clasificacion: Clasificacion | None = None,
                    progreso: Callable[[str], None] | None = None,
                    tras_escribir: Callable[[Any, Clasificacion], dict[str, Any]] | None = None,
                    productores_hoja: Sequence[tuple[str, ProductorHoja]] = ()) -> dict[str, Any]:
    """El libro del periodo nuevo desde la plantilla vigente.

    ``fuentes``: por clase, la ruta del libro del espacio que la alimenta (``None`` si falta, con su motivo en
    ``motivos``). ``reglas``: qué clase alimenta cada hoja o columna. ``tras_escribir(wb, clasificacion)``: lo que se
    calcula sobre el libro escrito antes de guardarlo (los totales que necesita el conversor), devuelto en
    ``calculado``. La plantilla no se modifica (se comprueba su huella) y las fórmulas de todas las hojas son las mismas
    antes y después; si no, ``FormatosError`` y no queda libro."""
    plantilla, destino = Path(plantilla), Path(destino)
    avisar = progreso or (lambda _m: None)
    motivos = dict(motivos or {})
    sha_antes = sha256_file(plantilla)
    clas = clasificacion or clasificar_libro(plantilla)
    if clas.anio_base is None:
        raise FormatosError(f'{plantilla.name}: no se reconoce su año base (ni medición fechada ni series de años)')
    delta = int(anio_base) - clas.anio_base
    antes = huellas_de_formulas(plantilla)
    graficos = graficos_del_libro(plantilla)
    destino.parent.mkdir(parents=True, exist_ok=True)
    temporal = destino.with_name(f'.{destino.stem}.tmp{destino.suffix}')
    shutil.copyfile(plantilla, temporal)
    try:
        avisar('Abriendo la copia de la plantilla')
        wb = _abrir(temporal, keep_vba=temporal.suffix.lower() == '.xlsm')
        cache: dict[str, list[TablaFuente]] = {}

        def tablas(clase: str) -> list[TablaFuente]:
            if clase not in cache:
                ruta = fuentes.get(clase)
                # Una fuente es un libro del espacio (se lee como tablas) o las tablas que ya armó un productor del
                # conversor (Registros desde los medidores, F-106 y F-107 desde los modelos de pronóstico).
                cache[clase] = (list(ruta) if isinstance(ruta, (list, tuple)) else tablas_de_fuente(ruta) if ruta
                                else [])
            return cache[clase]
        resultados = []
        # Las hojas con productor van al final: calculan desde lo ya escrito (el F-106 desde el F-105 nuevo).
        con_productor = [n for n in clas.orden_de_calculo()
                         if any(re.search(p, n, re.IGNORECASE) for p, _ in productores_hoja)]
        for nombre in [n for n in clas.orden_de_calculo() if n not in con_productor] + con_productor:
            h = clas.hoja(nombre)
            if h.tipo not in ('entrada', 'mixta'):
                continue
            ws = wb[nombre]
            # Los años de cabecera, desplazados (también los de las etiquetas de fila: F-104, F-106…).
            if delta:
                for (r, c), y in h.anios.items():
                    _poner(ws, r, c, y + delta)
                cols_entrada = set(h.celdas)
                for (r, c), t in h.textos_cabecera.items():
                    if c in cols_entrada:
                        nuevo = _desplazar_texto(t, clas.anio_base, delta)
                        if nuevo != t:
                            _poner(ws, r, c, nuevo)
            productor = next((f for patron, f in productores_hoja if re.search(patron, nombre, re.IGNORECASE)), None)
            if productor is not None:
                avisar(f'{nombre}: modelos del conversor')
                resultados.append(_producir_hoja(ws, h, productor, wb, clas, delta))
                continue
            grupos: dict[str | None, list[int]] = defaultdict(list)
            for col in h.columnas_entrada:
                grupos[clase_de_columna(reglas, nombre, col.cabecera)].append(numero(col.letra))
            res = ResultadoHoja(nombre, h.tipo, sorted(k for k in grupos if k))
            for clase, cols in grupos.items():
                if clase is None or not fuentes.get(clase):
                    motivo = ('ninguna fuente del conversor alimenta estas columnas' if clase is None
                              else motivos.get(clase) or f'falta la fuente «{clase}» en el espacio')
                    for c in cols:
                        todas = sorted(set(h.celdas[c]) | {r for (r, cc) in h.textos_datos if cc == c})
                        for r in todas:
                            _poner(ws, r, c, None)
                        res.vaciadas += len(todas)
                        res.huecos.append(Hueco(nombre, letra(c),
                                                next(x.cabecera for x in h.columnas_entrada if x.letra == letra(c)),
                                                len(todas), motivo))
                    continue
                avisar(f'{nombre}: {clase}')
                origen = fuentes[clase]
                _llenar_grupo(ws, h, cols, clase, tablas(clase), delta, clas.anio_base, res,
                              origen[0].libro if isinstance(origen, (list, tuple)) and origen else Path(origen).name)
            resultados.append(res)
        calculado = tras_escribir(wb, clas) if tras_escribir else {}
        # openpyxl no recalcula: Excel o LibreOffice lo hacen al abrir el libro.
        wb.calculation.fullCalcOnLoad = True
        avisar('Guardando el libro')
        wb.save(temporal)
        wb.close()
        despues = huellas_de_formulas(temporal)
        distintas = sorted(n for n in antes if antes[n] != despues.get(n))
        if distintas:
            raise FormatosError(f'las fórmulas de {", ".join(distintas)} cambiaron al escribir el libro: no se publica')
        if sha256_file(plantilla) != sha_antes:
            raise FormatosError(f'FUENTE ALTERADA: {plantilla.name} cambió durante la construcción')
        os.replace(temporal, destino)
    finally:
        if temporal.exists():
            temporal.unlink()
    return {'plantilla': plantilla.name, 'sha256_plantilla': sha_antes, 'anio_base_plantilla': clas.anio_base,
            'anio_base': int(anio_base), 'desplazamiento': delta, 'libro': destino.name,
            'orden': clas.orden_de_calculo(), 'hojas': [r.a_dict() for r in resultados],
            'formulas': {n: {'antes': antes[n][0], 'despues': despues[n][0]} for n in antes},
            'formulas_iguales': True,
            'graficos': {'plantilla': graficos, 'libro': graficos_del_libro(destino)},
            'calculado': calculado}

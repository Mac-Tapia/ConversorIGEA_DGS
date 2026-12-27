"""Los productores del conversor para las hojas de entrada del F-100 que no se copian de un libro, sino que se calculan
(spec 107, RF-218 a RF-221).

Un productor de hoja corre dentro de la construcción, después de las hojas que se llenan desde las fuentes, y calcula
sus celdas de entrada desde lo ya escrito en el libro nuevo:

- ``tendencias`` (F-106): las seis curvas del F-100 vigente (lineal, exponencial, logarítmica, polinomio de grado 2 y
  3, potencial) ajustadas por mínimos cuadrados (``demanda_proyeccion.mco``, el mismo ajuste de la proyección de
  ventas del PIT) sobre las ventas totales del área del F-105, con ``T`` = año − primer año de la historia + 1, y su
  coeficiente de determinación. Comprobado con el F-100 de la modificación 2025: la historia 1996-2025 reproduce sus
  seis curvas (942 869 de la lineal en 2025).

Qué productor tiene cada hoja, y de qué hoja toma la historia, lo dice ``config/pit_f100_fuentes.json``
(«productores»): aquí no hay nombres de hojas.
"""
from __future__ import annotations

import math
import re
from collections.abc import Callable, Mapping
from typing import Any

from ...dominio.pit import PitError
from . import formatos_plantilla as fp

#: Las formas de tendencia: rótulo de su columna en la hoja → (transformación de T, potencias, ln de las ventas).
FORMAS = {
    'lineal': ('t', (1,), False),
    'exponencial': ('t', (1,), True),
    'logaritmica': ('ln', (1,), False),
    'polinomio 2': ('t', (1, 2), False),
    'polinomio 3': ('t', (1, 2, 3), False),
    'potencial': ('ln', (1,), True),
}


def _forma_de(cabecera: str) -> str | None:
    n = fp.normal(cabecera)
    for forma in sorted(FORMAS, key=len, reverse=True):
        if forma in n or forma.replace(' ', '') in n.replace(' ', ''):
            return forma
    return None


def _libro(wb: Any) -> Any:
    from .recalculo import Libro
    return Libro.de_openpyxl(wb)


def _anio_de_fila(libro: Any, hoja: str, r: int, hasta: int) -> int | None:
    from .recalculo import anio_de_fila
    return anio_de_fila(libro, hoja, r, hasta)


def historia_de_ventas(wb: Any, clas: fp.Clasificacion, patron: str) -> dict[int, float]:
    """Las ventas totales del área por año, de la hoja de historia (el F-105) ya escrita en el libro nuevo: su columna
    cuyo rótulo dice «total», evaluada con sus fórmulas."""
    hoja = next((h for h in clas.hojas if re.search(patron, h.nombre, re.IGNORECASE)), None)
    if hoja is None:
        raise PitError(f'no hay hoja de historia de ventas ({patron}) en la plantilla')
    libro = _libro(wb)
    total = None
    tope = min(hoja.fila_datos.values(), default=1)
    ancho = libro.dim.get(hoja.nombre, (0, 0))[1]
    for c in range(1, ancho + 1):
        if any('total' in fp.normal(libro.valor(hoja.nombre, r, c)) for r in range(1, tope)
               if isinstance(libro.valor(hoja.nombre, r, c), str)):
            total = c
            break
    if total is None:
        raise PitError(f'{hoja.nombre}: no se encuentra la columna «TOTAL» de las ventas')
    filas_anio = sorted({r for (r, c) in hoja.anios})
    if not filas_anio:
        raise PitError(f'{hoja.nombre}: sin años en sus filas')
    col_anio = min(c for (_, c) in hoja.anios)
    serie: dict[int, float] = {}
    r = filas_anio[0]
    while True:
        y = libro.valor(hoja.nombre, r, col_anio)
        if not fp.es_anio(y):
            break
        v = libro.valor(hoja.nombre, r, total)
        if isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0:
            serie[int(y)] = float(v)
        r += 1
    if len(serie) < 3:
        raise PitError(f'{hoja.nombre}: la historia de ventas trae {len(serie)} años; hacen falta al menos 3')
    return serie


def ajustar_forma(forma: str, serie: Mapping[int, float]) -> dict[str, Any]:
    """Una forma de tendencia ajustada sobre la serie: sus coeficientes, R² y la función que proyecta un año."""
    from .demanda_proyeccion import mco
    tipo, potencias, ln_y = FORMAS[forma]
    primero = min(serie)
    anios = sorted(serie)

    def regresores(anio: int) -> list[float]:
        t = anio - primero + 1
        x = math.log(t) if tipo == 'ln' else float(t)
        return [1.0, *(x ** p for p in potencias)]
    X = [regresores(a) for a in anios]
    y = [math.log(serie[a]) if ln_y else serie[a] for a in anios]
    r = mco(X, y)
    coef = r['coeficientes']

    def proyectar(anio: int) -> float:
        v = sum(b * x for b, x in zip(coef, regresores(anio)))
        return math.exp(v) if ln_y else v
    return {'forma': forma, 'coeficientes': coef, 'r2': r['r2'], 't': r['t'], 't_prob': r['t_prob'], 'f': r['f'],
            'f_prob': r['f_prob'], 'proyectar': proyectar}


def tendencias(historia: str, entorno: Mapping[str, Any] | None = None) -> fp.ProductorHoja:
    """El productor del F-106 con la historia de la hoja ``historia`` (patrón). No usa el entorno: todo sale del libro."""
    def producir(wb: Any, h: fp.Hoja, clas: fp.Clasificacion, delta: int
                 ) -> tuple[dict[tuple[int, int], Any], list[str]]:
        serie = historia_de_ventas(wb, clas, historia)
        libro = _libro(wb)
        celdas: dict[tuple[int, int], Any] = {}
        motivos: list[str] = []
        primera_col = min(h.celdas)
        for c, filas in h.celdas.items():
            cab = next((x.cabecera for x in h.columnas_entrada if x.letra == fp.letra(c)), '')
            forma = _forma_de(cab)
            if forma is None:
                motivos.append(f'columna «{cab}»: no es una forma de tendencia conocida')
                continue
            try:
                ajuste = ajustar_forma(forma, serie)
            except PitError as exc:
                motivos.append(f'{forma}: {exc}')
                continue
            for r in filas:
                anio = _anio_de_fila(libro, h.nombre, r, primera_col)
                etiqueta = fp.normal(' '.join(str(e) for e in h.etiquetas.get(r, ())))
                if anio is not None:
                    celdas[(r, c)] = ajuste['proyectar'](anio)
                elif 'r2' in etiqueta.replace(' ', '') or 'determinacion' in etiqueta:
                    celdas[(r, c)] = round(ajuste['r2'], 6)
        return celdas, motivos
    return producir


def _registros(entorno: Mapping[str, Any] | None = None) -> fp.ProductorHoja:
    from .f100_registros import registros
    return registros(entorno)


def barras_de_la_red(ruta: Any, cfg: Mapping[str, Any] | None = None) -> dict[str, float]:
    """La tensión nominal (kV) de cada barra del libro de la red del área (``red_area.leer_libro_red``, con las columnas
    que declare el perfil en ``pit.libro_red``), por su código normalizado."""
    from ...aplicacion.pit.red_area import leer_libro_red
    salida: dict[str, float] = {}
    for e in leer_libro_red(ruta, cfg or {}):
        if str(e.get('tipo') or '').strip().lower() == 'barra' and e.get('id') and e.get('kv') not in (None, ''):
            salida.setdefault(fp.normal(str(e['id'])).replace(' ', ''), float(e['kv']))
    return salida


def tensiones(entorno: Mapping[str, Any] | None = None) -> fp.ProductorHoja:
    """107:RF-235: la tensión (kV) de cada barra de las hojas por barra (F-102, F-120), de la red del área.

    Por qué. La columna «Tensión (kV)» del F-102 y del F-120 es la de la barra de la fila (su código, el de las
    simulaciones de flujo del área: «…010», «…023», «…010_2»); copiarla del periodo anterior arrastraba la de una barra
    que ya no existe, y deducirla del código adivina. Sale de la red del área (fuente «Red y tensiones»), barra por
    barra por su código; la barra que la red no trae queda vacía con su motivo."""
    entorno = entorno if entorno is not None else {}

    def producir(wb: Any, h: fp.Hoja, clas: fp.Clasificacion, delta: int
                 ) -> tuple[dict[tuple[int, int], Any], dict[str, str]]:
        ruta = (entorno.get('fuentes') or {}).get('red_area')
        # 107:RF-235: sin la barra en el libro de la red, la del modelo del PIT del espacio (.pfd de referencia), por la
        # carga con que el F-121 casa el código (``estructura_pfd.tensiones_por_codigo``).
        pfd = (entorno.get('contexto') or {}).get('tensiones_pfd') or {}
        del_pfd = {fp.normal(k).replace(' ', ''): float(v['kv']) for k, v in (pfd.get('codigos') or {}).items()}
        sin_pfd = {fp.normal(k).replace(' ', ''): m for k, m in (pfd.get('sin_tension') or {}).items()}
        motivos: dict[str, str] = {}
        cols = [fp.numero(c.letra) for c in h.columnas_entrada if 'tension' in fp.normal(c.cabecera)]
        otras = [c.letra for c in h.columnas_entrada if fp.numero(c.letra) not in cols]
        for letra in otras:
            motivos[letra] = 'la red del área solo da la tensión de cada barra'
        if not ruta and not del_pfd:
            falta = (entorno.get('motivos') or {}).get('red_area') or 'falta la red del área en el espacio'
            return {}, {**motivos, **{fp.letra(c): falta for c in cols}}
        barras: dict[str, float] = {}
        if ruta:
            try:
                barras = barras_de_la_red(ruta, (entorno.get('contexto') or {}).get('libro_red'))
            except PitError as exc:
                return {}, {**motivos, **{fp.letra(c): f'la red del área no se lee: {exc}' for c in cols}}
        celdas: dict[tuple[int, int], Any] = {}
        for c in cols:
            sin: list[str] = []
            for r in h.celdas.get(c, ()):
                etiquetas = [str(e) for e in h.etiquetas.get(r, ()) if isinstance(e, str) and e.strip()]
                claves = [fp.normal(e).replace(' ', '') for e in etiquetas]
                kv = next((barras[k] for k in claves if k in barras), None)
                if kv is None:
                    kv = next((del_pfd[k] for k in claves if k in del_pfd), None)
                if kv is not None:
                    celdas[(r, c)] = kv
                else:
                    motivo = next((sin_pfd[k] for k in claves if k in sin_pfd), None)
                    nombre = etiquetas[-1] if etiquetas else f'fila {r}'
                    sin.append(f'{nombre}: {motivo}' if motivo else nombre)
            if sin:
                donde = 'la red del área' + (' ni el modelo del PIT' if del_pfd else '')
                motivos[fp.letra(c)] = (f'{len(sin)} barras sin {donde} ({", ".join(sin[:6])}'
                                        f'{"…" if len(sin) > 6 else ""}): quedan vacías, no se deducen del código')
        return celdas, motivos
    return producir


#: Los productores de hoja por nombre (los cita la configuración). Cada fábrica recibe, además de sus argumentos de la
#: configuración, el ``entorno`` de la construcción: las fuentes del espacio por clase, el contexto de la empresa
#: (estructura, libro de medidores), los ajustes del operador y ``informes``, donde deja lo que comprueba.
def _econometrico(historia: str, entorno: Mapping[str, Any] | None = None) -> fp.ProductorHoja:
    from .f100_econometrico import econometrico
    return econometrico(historia, entorno)


def _tasas(entorno: Mapping[str, Any] | None = None) -> fp.ProductorHoja:
    from .f100_tasas import tasas as producir
    return producir(entorno)


def _usuarios(entorno: Mapping[str, Any] | None = None) -> fp.ProductorHoja:
    from .f100_usuarios import usuarios as producir
    return producir(entorno)


FABRICAS: dict[str, Callable[..., fp.ProductorHoja]] = {'tendencias': tendencias, 'registros': _registros,
                                                     'tensiones': tensiones, 'econometrico': _econometrico,
                                                     'tasas': _tasas, 'usuarios': _usuarios}

def _variables_por_columna(textos: Mapping[int, str]) -> dict[str, int]:
    """La primera columna que nombra cada explicativa (PBI, población, tarifa…), sin las de su tasa de crecimiento."""
    from .f100_econometrico import VARIABLES
    salida: dict[str, int] = {}
    for c, texto in sorted(textos.items()):
        if 'tasa' in texto or 'crecim' in texto:
            continue
        for var, palabras in VARIABLES.items():
            if var not in salida and any(p in texto for p in palabras):
                salida[var] = c
    return salida


def exogenas(*, ruta: Any, clasificacion: fp.Clasificacion, **_: Any) -> list[fp.TablaFuente]:
    """107:RF-338: las tablas del libro de exógenas. Una columna que nombra una explicativa lleva además el rótulo que esa
    variable tiene en la plantilla: «PBI (Millones S/)» es el «PBI (Millones. S/. de 2007)» del formato aunque no se
    escriban igual. Solo en tablas con una columna de años; las demás quedan como están."""
    tablas = fp.tablas_de_fuente(ruta)
    rotulos: dict[str, list[str]] = {}
    for h in clasificacion.hojas:
        textos: dict[int, str] = {}
        for (_r, c), t in sorted(h.textos_cabecera.items()):
            textos[c] = f'{textos.get(c, "")} {fp.normal(t)}'.strip()
        suyas = _variables_por_columna(textos) if h.anios else {}
        if 'PBI' not in suyas or len(suyas) < 2:
            continue
        cabeceras = {x.letra: x.cabecera for x in h.columnas_entrada}
        for var, c in suyas.items():
            rotulos.setdefault(var, []).append(cabeceras.get(fp.letra(c), ''))
    for t in tablas:
        if not t.filas or not any(all(fp.es_anio(f[c]) for f in t.filas) for c in range(len(t.columnas))):
            continue
        for var, c in _variables_por_columna({c: fp.normal(n) for c, n in enumerate(t.columnas)}).items():
            t.columnas[c] = ' | '.join(dict.fromkeys([t.columnas[c], *rotulos.get(var, ())]))
    return tablas


#: Productores de clase (arman las tablas de una fuente); las demás fuentes se leen tal cual.
PRODUCTORES: dict[str, Callable[..., Any]] = {'exogenas': exogenas}


def productores_de_hoja(config: Mapping[str, Any], entorno: Mapping[str, Any] | None = None
                        ) -> list[tuple[str, fp.ProductorHoja]]:
    salida = []
    for p in config.get('productores') or ():
        fabrica = FABRICAS.get(p['productor'])
        if fabrica is None:
            raise PitError(f'productor desconocido {p["productor"]!r} en la configuración del F-100')
        argumentos = {k: v for k, v in p.items() if k not in ('hojas', 'productor')}
        salida.append((p['hojas'], fabrica(**argumentos, entorno=entorno if entorno is not None else {})))
    return salida

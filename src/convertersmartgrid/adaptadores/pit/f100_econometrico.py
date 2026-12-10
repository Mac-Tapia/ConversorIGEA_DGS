"""El método econométrico del F-107: cada modelo de su cabecera estimado sobre la historia del F-104 (spec 107, RF-236).

Por qué. El F-107 compara hasta seis modelos econométricos de las ventas del área (su «ECUACIÓN» en la notación de
EViews: «LOG(VENTAS) C LOG(TARIFA(-1)) LOG(PBI) LOG(CLIENTES) AR(1)») con su R², su F y la t de cada coeficiente, y
proyecta con cada uno. Copiar esos números del periodo anterior los presentaba como estimados con una historia que ya
cambió; el conversor los estima de nuevo con la historia del libro nuevo.

Comprobado con el F-100 de la modificación 2025 del área de referencia (09-12), con su muestra 1997-2022:

- los modelos sin AR (mínimos cuadrados ordinarios, ``demanda_proyeccion.mco``) dan su R², su F y sus t; la variable
  «D2015» es un impulso, 1 solo en 2015 (con 1 desde 2015 el R² del modelo 6 da 0,9008 y no 0,9161);
- los modelos con AR(1) son una regresión con errores AR(1) por máxima verosimilitud exacta, con la covarianza del
  producto exterior del gradiente (OPG) y la varianza del error («SIGMASQ») como un coeficiente más, como EViews: el
  modelo 1 da t 3,2005, −2,7145, 2,5333, 1,7371, 9,0129 y 2,4493 frente a 3,2029, −2,7126, 2,5332, 1,7361, 9,0222 y
  2,4483 entregados (la historia del F-104 se revisó en algunos años), y el F cuenta SIGMASQ entre los coeficientes.

Las proyecciones necesitan las explicativas de los años futuros: si la historia no las trae, esas filas quedan vacías
con su motivo; nunca con las del periodo anterior.
"""
from __future__ import annotations

import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from ...dominio.pit import PitError
from . import formatos_plantilla as fp

#: Las explicativas del F-104 por la palabra de su rótulo (en minúsculas y sin tildes, ``fp.normal``).
VARIABLES = {'VENTAS': ('ventas',), 'PBI': ('pbi',), 'CLIENTES': ('clientes',), 'POBLACION': ('poblacion', 'habitantes'),
             'TARIFA': ('tarifa',)}
_TERMINO = re.compile(r'^(LOG\()?([A-ZÁÉÍÓÚÑ0-9_]+)(?:\((-?\d+)\))?\)?$')
_DUMMY = re.compile(r'^D(\d{4})$')


@dataclass(frozen=True)
class Termino:
    """Una explicativa: su variable, su rezago (años) y si entra en logaritmo; o un impulso de un año."""
    variable: str
    rezago: int = 0
    log: bool = False
    impulso: int | None = None


@dataclass
class Ecuacion:
    dependiente: Termino
    terminos: list[Termino] = field(default_factory=list)
    constante: bool = False
    ar1: bool = False


def _variable(nombre: str) -> str:
    n = fp.normal(nombre).upper().replace(' ', '')
    return 'POBLACION' if n.startswith('POBLAC') else n


def parsear(texto: str) -> Ecuacion:
    """«LOG(VENTAS) C LOG(TARIFA(-1)) LOG(PBI) AR(1)» → la ecuación. Un término desconocido es un error con su texto."""
    fichas = [f for f in re.split(r'\s+', str(texto or '').strip().upper()) if f]
    if not fichas:
        raise PitError('ecuación vacía')
    ec: Ecuacion | None = None
    for f in fichas:
        if f == 'C':
            if ec is None:
                raise PitError(f'«{texto}»: falta la variable explicada antes de la constante')
            ec.constante = True
            continue
        if f == 'AR(1)':
            if ec is None:
                raise PitError(f'«{texto}»: falta la variable explicada')
            ec.ar1 = True
            continue
        if re.fullmatch(r'(AR|MA)\(\d+\)', f):
            raise PitError(f'«{texto}»: {f} no se estima (solo AR(1))')
        if (d := _DUMMY.match(f)) and ec is not None:
            ec.terminos.append(Termino(f, impulso=int(d.group(1))))
            continue
        m = _TERMINO.match(f)
        if not m:
            raise PitError(f'«{texto}»: no se entiende «{f}»')
        var = _variable(m.group(2))
        if var not in VARIABLES:
            raise PitError(f'«{texto}»: la variable {m.group(2)} no está en la historia (F-104)')
        t = Termino(var, rezago=-int(m.group(3) or 0), log=bool(m.group(1)))
        if ec is None:
            ec = Ecuacion(t)
        else:
            ec.terminos.append(t)
    if ec is None:
        raise PitError(f'«{texto}»: sin variable explicada')
    return ec


def _valor(historia: Mapping[str, Mapping[int, float]], t: Termino, anio: int) -> float | None:
    if t.impulso is not None:
        return 1.0 if anio == t.impulso else 0.0
    v = historia.get(t.variable, {}).get(anio - t.rezago)
    if v is None or (t.log and v <= 0):
        return None
    return math.log(v) if t.log else float(v)


def _filas(ec: Ecuacion, historia, anios: Sequence[int]) -> tuple[list[int], list[float], list[list[float]]]:
    usados, y, X = [], [], []
    for a in anios:
        yv = _valor(historia, ec.dependiente, a)
        xs = [_valor(historia, t, a) for t in ec.terminos]
        if yv is None or any(x is None for x in xs):
            continue
        usados.append(a)
        y.append(yv)
        X.append(([1.0] if ec.constante else []) + xs)
    return usados, y, X


def _ar1(y: Sequence[float], X: Sequence[Sequence[float]]) -> dict[str, Any]:
    """Regresión con errores AR(1) por máxima verosimilitud exacta; covarianza OPG con SIGMASQ entre los coeficientes."""
    import numpy as np

    from .demanda_proyeccion import distribuciones
    stats = distribuciones()
    ya, Xa = np.asarray(y, float), np.asarray(X, float)
    n, k = Xa.shape

    def por_obs(p):
        b, rho, s2 = p[:k], p[k], p[k + 1]
        u = ya - Xa @ b
        out = np.empty(n)
        out[0] = -0.5 * np.log(2 * np.pi * s2 / (1 - rho ** 2)) - 0.5 * u[0] ** 2 * (1 - rho ** 2) / s2
        e = u[1:] - rho * u[:-1]
        out[1:] = -0.5 * np.log(2 * np.pi * s2) - 0.5 * e ** 2 / s2
        return out

    def concentrado(rho: float) -> tuple[float, np.ndarray, float]:
        """Para un ρ, los coeficientes y la varianza que maximizan la verosimilitud exacta (Prais-Winsten), cerrados.
        Optimizar todo junto no convergía en el modelo en niveles (ventas de 10⁶ MWh): la t de SIGMASQ salía 3·10⁷."""
        f = math.sqrt(1 - rho ** 2)
        ys = np.r_[f * ya[0], ya[1:] - rho * ya[:-1]]
        Xs = np.vstack([f * Xa[0], Xa[1:] - rho * Xa[:-1]])
        b, *_ = np.linalg.lstsq(Xs, ys, rcond=None)
        e = ys - Xs @ b
        s2 = float(e @ e) / n
        return -0.5 * n * (math.log(2 * math.pi * s2) + 1) + 0.5 * math.log(1 - rho ** 2), b, s2

    from scipy.optimize import minimize_scalar
    rejilla = np.linspace(-0.99, 0.99, 199)
    mejor = float(rejilla[int(np.argmax([concentrado(float(x))[0] for x in rejilla]))])
    r = minimize_scalar(lambda x: -concentrado(x)[0], bounds=(max(-0.9999, mejor - 0.01), min(0.9999, mejor + 0.01)),
                        method='bounded', options={'xatol': 1e-12})
    _l, b, s2 = concentrado(float(r.x))
    p = np.r_[b, float(r.x), s2]
    h = np.maximum(np.abs(p) * 1e-6, 1e-9)
    G = np.column_stack([(por_obs(p + np.eye(len(p))[i] * h[i]) - por_obs(p - np.eye(len(p))[i] * h[i])) / (2 * h[i])
                         for i in range(len(p))])
    # Columnas escaladas por su parámetro: la de SIGMASQ es ~10⁹ veces menor que la de ρ en el modelo en niveles, y
    # ``pinv`` sin escalar la cortaba (t de SIGMASQ 3,8·10⁷ en vez de 2,9952).
    escala = np.where(np.abs(p) > 0, np.abs(p), 1.0)
    Gs = G * escala
    cov = np.linalg.pinv(Gs.T @ Gs) * np.outer(escala, escala)
    se = np.sqrt(np.clip(np.diag(cov), 0, None))
    t = [float(v / s) if s > 0 else math.inf for v, s in zip(p, se)]
    m = len(p)                                        # EViews cuenta SIGMASQ entre los coeficientes del F
    gl = n - m
    if gl <= 0:
        raise PitError(f'{n} años para {m} coeficientes: sin grados de libertad no hay ajuste')
    u = ya - Xa @ p[:k]
    e = u[1:] - p[k] * u[:-1]
    sce = float(e @ e + u[0] ** 2 * (1 - p[k] ** 2))
    sct = float(((ya - ya.mean()) ** 2).sum())
    r2 = 1 - sce / sct if sct > 0 else 1.0
    f = (r2 / (m - 1)) / ((1 - r2) / gl) if r2 < 1 else math.inf
    return {'coeficientes': [float(x) for x in p[:k]], 'rho': float(p[k]), 'sigma2': float(p[k + 1]), 't': t,
            't_prob': [float(2 * stats.t.sf(abs(x), gl)) if math.isfinite(x) else 0.0 for x in t], 'r2': float(r2),
            'f': float(f), 'f_prob': float(stats.f.sf(f, m - 1, gl)) if math.isfinite(f) else 0.0, 'n': n,
            'residuo_final': float(u[-1])}


def estimar(ec: Ecuacion, historia: Mapping[str, Mapping[int, float]], desde: int | None = None,
            hasta: int | None = None) -> dict[str, Any]:
    """El modelo sobre la historia, en la muestra ``desde``-``hasta`` (por defecto, toda): coeficientes, R², F y la t de
    cada coeficiente en el orden de la ecuación (la constante primero; después AR(1) y SIGMASQ si lo lleva)."""
    from .demanda_proyeccion import mco
    todos = sorted({a for s in historia.values() for a in s})
    anios = [a for a in todos if (desde is None or a >= desde) and (hasta is None or a <= hasta)]
    usados, y, X = _filas(ec, historia, anios)
    if len(usados) < 3:
        raise PitError(f'la historia da {len(usados)} años completos para la ecuación; hacen falta al menos 3')
    r = _ar1(y, X) if ec.ar1 else mco(X, y)
    return {**r, 'muestra': (usados[0], usados[-1]), 'n': len(usados)}


def proyectar(ec: Ecuacion, ajuste: Mapping[str, Any], historia, anio: int) -> float | None:
    """La proyección del año (en las unidades de la variable explicada); ``None`` si falta una explicativa."""
    xs = [_valor(historia, t, anio) for t in ec.terminos]
    if any(x is None for x in xs):
        return None
    v = sum(b * x for b, x in zip(ajuste['coeficientes'], ([1.0] if ec.constante else []) + xs))
    if ec.ar1:
        v += ajuste['rho'] ** (anio - ajuste['muestra'][1]) * ajuste['residuo_final']
    return math.exp(v) if ec.dependiente.log else v


def historia_del_libro(wb: Any, clas: fp.Clasificacion, patron: str) -> dict[str, dict[int, float]]:
    """Las explicativas por año de la hoja de historia (el F-104) ya escrita en el libro nuevo: la primera columna cuyo
    rótulo nombra cada variable, evaluada con sus fórmulas."""
    from .recalculo import Libro
    hoja = next((h for h in clas.hojas if re.search(patron, h.nombre, re.IGNORECASE)), None)
    if hoja is None:
        raise PitError(f'no hay hoja de historia de las explicativas ({patron}) en la plantilla')
    libro = Libro.de_openpyxl(wb)
    tope = min(hoja.fila_datos.values(), default=1)
    ancho = libro.dim.get(hoja.nombre, (0, 0))[1]
    columnas: dict[str, int] = {}
    for c in range(1, ancho + 1):
        rotulo = ' '.join(fp.normal(libro.valor(hoja.nombre, r, c)) for r in range(1, tope)
                          if isinstance(libro.valor(hoja.nombre, r, c), str))
        if 'tasa' in rotulo or 'crecim' in rotulo:
            continue
        for var, palabras in VARIABLES.items():
            if var not in columnas and any(p in rotulo for p in palabras):
                columnas[var] = c
    if not hoja.anios:
        raise PitError(f'{hoja.nombre}: sin años en sus filas')
    col_anio = min(c for (_, c) in hoja.anios)
    salida: dict[str, dict[int, float]] = {v: {} for v in columnas}
    r = min(r for (r, _) in hoja.anios)
    while fp.es_anio(y := libro.valor(hoja.nombre, r, col_anio)):
        for var, c in columnas.items():
            v = libro.valor(hoja.nombre, r, c)
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                salida[var][int(y)] = float(v)
        r += 1
    return salida


def econometrico(historia: str, entorno: Mapping[str, Any] | None = None) -> fp.ProductorHoja:
    """107:RF-236: el productor del F-107. La muestra la declara el operador en los ajustes del F-100
    (``f107_muestra``: ``{'desde': año, 'hasta': año}``); sin declarar, toda la historia."""
    entorno = entorno if entorno is not None else {}

    def producir(wb: Any, h: fp.Hoja, clas: fp.Clasificacion, delta: int
                 ) -> tuple[dict[tuple[int, int], Any], dict[str, str]]:
        from .recalculo import Libro, anio_de_fila
        libro = Libro.de_openpyxl(wb)
        motivos: dict[str, str] = {}
        celdas: dict[tuple[int, int], Any] = {}
        hist = historia_del_libro(wb, clas, historia)
        muestra = ((entorno.get('ajustes') or {}).get('f107_muestra') or {})
        alto = libro.dim.get(h.nombre, (0, 0))[0]

        def rotulo(r: int) -> str:
            return fp.normal(' '.join(str(libro.valor(h.nombre, r, c)) for c in range(1, 3)
                                      if isinstance(libro.valor(h.nombre, r, c), str)))
        fila_ec = next((r for r in range(1, alto + 1) if 'ecuacion' in rotulo(r)), None)
        if fila_ec is None:
            return {}, {fp.letra(c): 'la hoja no trae la fila «ECUACIÓN»' for c in h.celdas}
        estadisticos = _filas_de_estadisticos(rotulo, fila_ec, alto)
        primera = min(h.celdas)
        for c, filas in sorted(h.celdas.items()):
            texto = libro.valor(h.nombre, fila_ec, c)
            if not isinstance(texto, str) or not texto.strip():
                motivos[fp.letra(c)] = 'la columna no trae ecuación'
                continue
            try:
                ec = parsear(texto)
                aj = estimar(ec, hist, muestra.get('desde'), muestra.get('hasta'))
            except PitError as exc:
                motivos[fp.letra(c)] = str(exc)
                continue
            faltan: list[int] = []
            for r in filas:
                anio = anio_de_fila(libro, h.nombre, r, primera)
                if anio is not None:
                    v = proyectar(ec, aj, hist, anio)
                    celdas[(r, c)] = v
                    if v is None:
                        faltan.append(anio)
                    continue
                que = estadisticos.get(r)
                if que is None:
                    continue
                celdas[(r, c)] = _estadistico(que, aj)
            if faltan:
                motivos[fp.letra(c)] = (f'sin las explicativas proyectadas de {faltan[0]}-{faltan[-1]} en la historia: '
                                        'esas filas quedan vacías')
        return celdas, motivos
    return producir


def _filas_de_estadisticos(rotulo, fila_ec: int, alto: int) -> dict[int, tuple[str, int | None]]:
    """Por fila de la hoja, qué estadístico lleva: ('r2', None), ('f', None), ('f_prob', None), ('t', i), ('t_prob', i)."""
    out: dict[int, tuple[str, int | None]] = {}
    seccion, variable = '', None
    for r in range(fila_ec + 1, alto + 1):
        t = rotulo(r)
        if 'determinacion' in t or 'r2' in t.replace(' ', ''):
            out[r] = ('r2', None)
        elif 'estadistico f' in t:
            seccion = 'f'
        elif 'estadistico t' in t:
            seccion = 't'
        elif seccion == 'f' and 'valor' in t:
            out[r] = ('f', None)
        elif seccion == 'f' and 'prob' in t:
            out[r] = ('f_prob', None)
        elif seccion == 't' and (m := re.search(r'variable\s*(\d+)', t)):
            variable = int(m.group(1)) - 1
            out[r] = ('t', variable)
        elif seccion == 't' and 'prob' in t and variable is not None:
            out[r] = ('t_prob', variable)
        elif t.startswith('notas'):
            break
    return out


def _estadistico(que: tuple[str, int | None], aj: Mapping[str, Any]) -> float | None:
    clave, i = que
    if i is None:
        v = aj.get(clave)
        return None if v is None else float(v)
    serie = aj.get(clave) or []
    return float(serie[i]) if i < len(serie) else None

"""Pronóstico de demanda de cabecera, clientes fijos y escaladas: un solo módulo (spec 089).

Lleva de los libros que haya en cada carpeta a un pronóstico elegido por backtest. Nada dice qué
meses o libros hay: cada mes llega un libro nuevo y entra solo. Los modelos neuronales y sus puertas
siguen en la 046 (``digital_twin``); un proyecto anterior de la empresa midió a 28 días un WAPE mediano
de 32,7 % con ML recursivo frente a 21,0 % de un perfil anclado y 17,0 % del semanal: por eso aquí
compiten los perfiles y se mide lejos, no a un paso.

Nunca cambia la curva de la calibración ni de las obras (089:RF-28): limpia una copia para entrenar.
"""
from __future__ import annotations

from bisect import bisect_left
import csv
import math
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from functools import cached_property
from pathlib import Path
from typing import Any

import numpy as np

from ..aplicacion.cabecera_ancha import libros_de
from ..aplicacion.demanda_medida import (
    ALIAS,
    Cabecera,
    DemandaError,
    abrir_libro,
    base_del_medidor,
    buscar_cabecera,
    catalogar_libros_clientes,
    clave_codigo,
    curva_de_demanda,
    curvas_de_clientes,
    descubrir_libro_suministros,
    filas_de_hoja,
    indexar_libro_cabecera,
    leer_suministros,
    maximas,
    normalizar,
    numero,
    partir_medidores,
    texto_de_celda,
)
from .digital_twin.pronostico import Objetivo
from ..aplicacion.libros_nuevos import mes_anterior, nombre_de_mes, repite_otro_mes
from ..dominio.correcciones_empresa import correcciones_de_la_empresa, huella_de_correcciones
from ..dominio.perfil_empresa import PerfilError, centrales_termicas, datos_perfil
from ..dominio.util import publicar_duradero, cuenta
# 113:RF-39: las medidas de 089:RF-120 viven en el dominio para que el estudio de Colab las use sin copiarlas.
from ..dominio.metricas_pronostico import error_de_maxima as _error_de_maxima, metricas_completas

Curva = Sequence[tuple[datetime, float, float | None]]

#: Hasta aquí es media tensión; por encima, una fila del libro no es un alimentador (089:RF-8, RF-9).
MEDIA_TENSION_MAX_KV = 35.0
#: Fracción de kW negativo desde la que el medidor está en sentido contrario, y por encima de la cual
#: la serie va en ambos sentidos (089:RF-18, RF-20). Por debajo, unos pocos negativos en una serie normal.
SENTIDO_INVERTIDO, SENTIDO_AMBOS = .95, .05
DIAS_DEL_SENTIDO = 60
#: 089:RF-116: cada cuántos días se vuelve a juzgar el sentido con sus ``DIAS_DEL_SENTIDO`` anteriores, para decir en la
#: evaluación en qué orígenes otro corte habría orientado la serie de otro modo.
PASO_HISTORIA_SENTIDO_DIAS = 7
CRITERIO_ORIENTACION = (f'el sentido de cada serie se decide con sus últimos {DIAS_DEL_SENTIDO} días hasta el último dato, '
                        'también al medir orígenes anteriores')
DIAS_BAJA_CLIENTE = 45
#: Días a cada lado del primer dato de un cliente para ver si la cabecera subió con él, y qué parte de su consumo debe subir para
#: darlo por nuevo. Si sube menos, la carga ya estaba y lo que empezó fue su libro (089:RF-82 y RF-83).
DIAS_ESCALON_CLIENTE = 14
FRACCION_ESCALON_CLIENTE = .5
#: Por debajo de esta parte de la cabecera, el escalón de un cliente no se distingue del ruido: un cliente pequeño recién aparecido no
#: puede borrar la historia de su alimentador (089:RF-84).
FRACCION_CLIENTE_PEQUENO = .2
#: 4 horas idénticas son un medidor congelado (089:RF-22), como midió el proyecto anterior.
TRAMO_CONGELADO = 16
#: Mediana móvil de 7 días y 6 desviaciones robustas (089:RF-24). Un atípico sostenido es otro nivel.
VENTANA_ATIPICOS, UMBRAL_ATIPICOS = 672, 6.0
MAX_FRACCION_NO_OPERATIVA = .5
MAX_DIFERENCIA_APOYO = .02
MEJORA_MINIMA_TEMPERATURA = .01
METODOS = ('semanal', 'perfil_calendario', 'perfil_anclado')
CON_TEMPERATURA = 'anclado_temperatura'
HORIZONTE_DIAS, ORIGENES, HISTORIA_MINIMA_DIAS, PASOS_DESFASE = 28, 3, 28, 4


class CurvaCompacta(Sequence):
    """Una curva en arreglos, que se recorre como la lista de tuplas de siempre (089:RF-70).

    Con cientos de series y años de 15 minutos, una tupla con su fecha por registro agotó la memoria al leer los libros de
    clientes de un año más: 16 GB no bastaban. Un NaN de la Q es un registro sin kVAR.
    """

    __slots__ = ('t', 'columnas')

    def __init__(self, t: np.ndarray, *columnas: np.ndarray):
        self.t = np.asarray(t, dtype='datetime64[ns]')
        self.columnas = tuple(np.asarray(x, dtype=float) for x in columnas)

    def __len__(self) -> int:
        return len(self.t)

    def __getitem__(self, i):
        if isinstance(i, slice):
            return CurvaCompacta(self.t[i], *(x[i] for x in self.columnas))
        valores = [float(x[i]) for x in self.columnas]
        return (self.t[i].astype('datetime64[us]').item(), valores[0], *(None if math.isnan(v) else v for v in valores[1:]))

    def __eq__(self, otra) -> bool:
        return len(self) == len(otra) and list(self) == list(otra)

    __hash__ = None

    @property
    def bytes_por_registro(self) -> int:
        return 8 + 8 * len(self.columnas)

    @classmethod
    def desde(cls, filas: Sequence) -> 'CurvaCompacta':
        """Desde tuplas ``(t, kW)`` o ``(t, kW, kVAR)``, con ``None`` como hueco de la Q."""
        if isinstance(filas, cls):
            return filas
        if not len(filas):
            return cls(np.zeros(0, dtype='datetime64[ns]'), np.zeros(0))
        t = np.array([f[0] for f in filas], dtype='datetime64[ns]')
        return cls(t, *(np.array([np.nan if f[k] is None else f[k] for f in filas], dtype=float) for k in range(1, len(filas[0]))))


@dataclass(frozen=True)
class Fuentes:
    """Dónde están los datos: carpetas que crecen cada mes y libros de referencia."""

    cabecera: Path | Sequence[Path]
    equivalencia: Path
    clientes: Path | None = None
    suministros: Path | None = None
    apoyo: Path | None = None
    apoyo_clientes: Path | None = None
    exogenas: Path | None = None
    patron_clientes: str | Sequence[str] | None = None
    #: Solo estos alimentadores (031:RF-13): los libros de una empresa pesan cientos de MB, y proyectar un sistema no
    #: exige leer los clientes de los demás.
    alimentadores: Sequence[str] | None = None
    #: 089:RF-108: los sinónimos de columnas de la empresa (``config/demanda_medida_alias.json``); None, los genéricos.
    alias: Mapping[str, Sequence[str]] | None = None
    #: 089:RF-110: las reglas de formato que confirmó el operador, por la huella de cada formato.
    formatos: Mapping[str, Mapping[str, int]] | None = None


@dataclass(frozen=True)
class Punto:
    """Una fila del libro alimentador–medidor."""

    codigo: str
    medidores: tuple[str, ...]
    kv: float
    set: str
    clase: str


@dataclass
class Exogenas:
    no_laborables: set[date] = field(default_factory=set)
    temperatura: Mapping[datetime, float] = field(default_factory=dict)
    sin_norma: list[date] = field(default_factory=list)
    #: 112:RF-11: el mes de calendario de cada día cuando el calendario viaja como columna (benchmark con las fechas
    #: desplazadas). Vacío en el 089: el mes sale de la fecha.
    meses: Mapping[date, int] = field(default_factory=dict)

    @cached_property
    def dias_no_laborables(self) -> np.ndarray:
        return np.array(sorted(self.no_laborables), dtype='datetime64[D]')

    @cached_property
    def dias_con_mes(self) -> tuple[np.ndarray, np.ndarray]:
        dias = sorted(self.meses)
        return np.array(dias, dtype='datetime64[D]'), np.array([self.meses[d] for d in dias], dtype=int)

    @cached_property
    def serie_temperatura(self):
        import pandas as pd

        return pd.Series(dict(self.temperatura), dtype=float).sort_index()


@dataclass
class Dataset:
    objetivos: list[Objetivo]
    apartados: list[dict]
    libros: list[dict]
    ultimo_dato: dict[str, str]
    exogenas: Exogenas | None = None
    huella: str = ''
    avisos: list[str] = field(default_factory=list)


# --------------------------------------------------------------------------- equivalencia
def equivalencias(ruta: Path | str, alias=ALIAS) -> tuple[list[Punto], list[dict]]:
    """Las filas del libro con su clase (089:RF-6 a RF-10), por el código y la tensión.

    No por la SET: «CL» (cliente en alta tensión) es de una empresa, y a más de 35 kV una fila ya no es
    un alimentador en ninguna.
    """
    libro = abrir_libro(ruta)
    for hoja in libro.sheet_names:
        filas = filas_de_hoja(libro, hoja)
        hallada = buscar_cabecera(filas, ('alimentador', 'medidor', 'nivel', 'siglas'), alias, ('alimentador', 'medidor'))
        if hallada is None:
            continue
        i, cols = hallada
        puntos, apartados = [], []
        for fila in filas[i + 1:]:
            codigo = texto_de_celda(fila, cols['alimentador'])
            medidor = texto_de_celda(fila, cols['medidor'])
            kv = numero(fila[cols['nivel']]) if 'nivel' in cols and cols['nivel'] < len(fila) else None
            if not codigo and not medidor:
                continue
            if not medidor or not codigo:
                apartados.append({'objetivo': f'equivalencia:{codigo or medidor}', 'motivo': 'la fila no dice su medidor o su código'})
            elif kv is None:
                apartados.append({'objetivo': f'equivalencia:{codigo}', 'motivo': 'la fila no dice su tensión'})
            else:
                es_barra = normalizar(codigo).startswith('barra')
                clase = 'barra' if es_barra else 'alimentador' if kv <= MEDIA_TENSION_MAX_KV else 'transmision'
                sigla = texto_de_celda(fila, cols['siglas']) if 'siglas' in cols else ''
                puntos.append(Punto(codigo, tuple(partir_medidores(medidor)), kv, sigla, clase))
        return puntos, apartados
    raise DemandaError(f'{Path(ruta).name}: ninguna hoja tiene columnas de alimentador y medidor.')


# --------------------------------------------------------------------------- lectura de cabecera
class _UnionDeLibros:
    """Las curvas de los medidores de un alimentador en todos los libros (089:RF-1, RF-2, RF-12).

    El mes nuevo llega en otro libro, y ``Cabecera.maxima`` se queda con un solo libro por medidor, que es lo
    que pide la máxima de un periodo. ``maximas`` junta los canales sin hoja (un «<medidor>_V19» sin hoja es otro
    canal de su medidor). A igual instante manda el libro modificado más tarde, el que trae la corrección: los libros se
    suman con ``sumar`` del modificado antes al modificado después.
    """

    def __init__(self, medidores: Sequence[str]) -> None:
        self.medidores = list(medidores)
        self.puntos: dict[str, dict[datetime, tuple[float, float | None]]] = {}
        self.avisos: list[str] = []
        self.nombres: list[str] = []
        self.errores: dict[str, str] = {}

    def sumar(self, resultados: Iterable) -> None:
        """Los resultados de ``maximas`` en un libro."""
        for r in resultados:
            if r.error or not r.curva:
                self.errores.setdefault(r.medidor, r.error or 'sin curva')
                # Que un libro no lo tenga no dice nada; que tenga la hoja vacía, sí: dice más que los demás.
                if 'no está en ningún libro' not in (r.error or ''):
                    self.errores[r.medidor] = r.error or 'sin curva'
                continue
            self.nombres.append(r.libro)
            self.avisos += r.avisos
            self.puntos.setdefault(r.canal_de or r.medidor, {}).update((t, (p, q)) for t, p, q in r.curva)

    def cerrar(self):
        """``(curvas, nombres, avisos, faltan)``; suelta los puntos ya unidos."""
        puntos, errores, medidores = self.puntos, self.errores, self.medidores
        self.puntos = {}
        leidos = {clave_codigo(k) for k in puntos}
        bases = {clave_codigo(base_del_medidor(k) or k) for k in puntos}
        faltan = [m for m in medidores if clave_codigo(m) not in leidos and clave_codigo(base_del_medidor(m) or m) not in bases | leidos]
        curvas = [[(t, *serie[t]) for t in sorted(serie)] for serie in _fundir_canales(puntos).values()]
        del puntos
        avisos = list(self.avisos)
        # Una hoja vacía o sin kW en un libro, con el medidor bien en otros, no se calla (089:RF-75).
        avisos += [f'{m}: {e}' for m, e in errores.items() if m not in faltan and 'no está en ningún libro' not in e]
        return curvas, list(self.nombres), avisos, [(m, errores.get(m, 'sin curva')) for m in faltan]


def _por_modificacion(rutas: Iterable[Path]) -> list[Path]:
    """Del libro modificado antes al modificado después: a igual instante gana el último (089:RF-12)."""
    return sorted(rutas, key=lambda p: p.stat().st_mtime_ns)


#: Los tres medidores de una central en serie en la troncal (spec 021), en el orden de ``curva_de_demanda``.
MEDIDORES_DE_CENTRAL = ('generacion', 'llegada', 'salida')


def _leer_por_libro(libros: Sequence[Path], por_alimentador: Mapping[str, list[str]], centrales: Mapping[str, Mapping]):
    """Cada libro una vez, con todos los alimentadores y sus centrales, y cerrado antes del siguiente (089:RF-114).

    Un .xls se lee entero al abrirlo (unas tres veces su tamaño): con una ``Cabecera`` abierta por libro, todos los de
    la carpeta quedaban en memoria a la vez. Cada alimentador recibe los libros en el mismo orden que antes, del
    modificado antes al modificado después, con las mismas llamadas a ``maximas``: sus curvas, avisos y faltas son
    las mismas. Las centrales se leen aunque luego su alimentador se aparte: solo cuesta tiempo.
    """
    uniones = {a: _UnionDeLibros(m) for a, m in por_alimentador.items()}
    de_central = {(a, k): _UnionDeLibros([centrales[a][k]]) for a in por_alimentador if centrales.get(a)
                  for k in MEDIDORES_DE_CENTRAL}
    cabeceras: list[Cabecera] = []
    # 039:RF-56: las correcciones de los medidores de la empresa, como en la calibración. Sin ellas, el pronóstico de
    # LL202, LL203 y LL204 (Nasca, 2026-12-08) aprendía de hojas diez veces más altas y con el signo cambiado.
    correcciones = correcciones_de_la_empresa('correcciones_cabecera')
    for ruta in _por_modificacion(libros):
        cabecera = Cabecera([ruta], ALIAS, correcciones)
        try:
            for alimentador, medidores in por_alimentador.items():
                uniones[alimentador].sumar(maximas([ruta], [(alimentador, m) for m in medidores], cabecera=cabecera))
                for k in MEDIDORES_DE_CENTRAL if centrales.get(alimentador) else ():
                    de_central[alimentador, k].sumar(
                        maximas([ruta], [(alimentador, centrales[alimentador][k])], cabecera=cabecera))
        finally:
            cabecera.cerrar()
        cabeceras.append(cabecera)
    return uniones, de_central, cabeceras


def _fundir_canales(puntos: dict[str, dict]) -> dict[str, dict]:
    """El mismo punto con otro nombre en otro libro («IN1_V18» e «IN1»): sin apenas instantes comunes se unen (089:RF-77)."""
    salida: dict[str, dict] = {}
    por_base: dict[str, str] = {}
    for clave, serie in puntos.items():
        base = clave_codigo(base_del_medidor(clave) or clave)
        previa = por_base.get(base)
        if previa is not None and len(set(salida[previa]) & set(serie)) < .01 * min(len(salida[previa]), len(serie)) + 1:
            salida[previa].update(serie)
            continue
        por_base.setdefault(base, clave)
        salida[clave] = dict(serie)
    return salida


def _sumar(curvas: Sequence[Curva]) -> list[tuple[datetime, float, float | None]]:
    """Varias curvas de un alimentador en sus instantes comunes (089:RF-12)."""
    if len(curvas) == 1:
        return list(curvas[0])
    por = [{t: (p, q) for t, p, q in c} for c in curvas]
    comunes = sorted(set.intersection(*(set(d) for d in por)))
    salida = []
    for t in comunes:
        qs = [d[t][1] for d in por]
        salida.append((t, sum(d[t][0] for d in por), None if any(q is None for q in qs) else sum(qs)))
    return salida


def curvas_de_cabecera(rutas: Iterable[Path | str], pares=None, *, centrales=None) -> tuple[dict[str, dict], list[dict]]:
    """``{alimentador: {curva, fuente}}``, con la central descontada si se declara (089:RF-13)."""
    libros = libros_de(rutas)
    if pares is None:
        pares = list(dict.fromkeys((h, h) for p in libros for h in indexar_libro_cabecera(p)['hojas']))
    centrales = dict(centrales or {})
    por_alimentador: dict[str, list[str]] = {}
    for alimentador, medidor in pares:
        por_alimentador.setdefault(alimentador, []).append(medidor)
    # 089:RF-114: libro a libro, y no un libro abierto por alimentador y todos a la vez.
    uniones, de_central, cabeceras = _leer_por_libro(libros, por_alimentador, centrales) if por_alimentador else ({}, {}, [])
    salida, apartados = {}, []
    for alimentador, medidores in por_alimentador.items():
        curvas, nombres, avisos, faltan = uniones.pop(alimentador).cerrar()
        if faltan or not curvas:
            m, motivo = faltan[0] if faltan else (medidores[0], 'sin curva')
            # Sin uno de sus medidores, la suma se quedaría corta y parecería menos demanda.
            apartados.append({'objetivo': f'cabecera:{alimentador}', 'motivo': f'{m}: {motivo}'})
            continue
        curva = _sumar(curvas)
        if not curva:
            apartados.append({'objetivo': f'cabecera:{alimentador}', 'motivo': 'sus medidores no tienen instantes comunes'})
            continue
        ultimo = max(c0[-1][0] for c0 in curvas)
        if curva[-1][0] < ultimo:
            avisos.append(f'cabecera:{alimentador}: la suma de sus medidores llega hasta {curva[-1][0]}, uno sigue hasta {ultimo}')
        central = centrales.get(alimentador)
        if central:
            otros = [de_central.pop((alimentador, k)).cerrar()[0] for k in MEDIDORES_DE_CENTRAL]
            if not all(otros):
                apartados.append({'objetivo': f'cabecera:{alimentador}',
                                  'motivo': 'falta la curva de un medidor de la central; no se pronostica sin descontarla'})
                continue
            curva, informe = curva_de_demanda(curva, otros[0][0], otros[1][0], otros[2][0])
            # 089:RF-78: con el balance roto, la calibración va sin la central; aquí no se entrena con otra serie sin decirlo.
            if not curva or 'balance' in (informe.error or ''):
                apartados.append({'objetivo': f'cabecera:{alimentador}', 'motivo': f'sin demanda con la central: {informe.error}'})
                continue
        salida[alimentador] = {'curva': curva, 'fuente': {
            'medidor': ' + '.join(medidores), 'libros': sorted(set(nombres)),
            'central_descontada': bool(central), 'avisos': avisos}}
    for cabecera in cabeceras:
        apartados += [{'objetivo': f'libro:{ruta.name}', 'motivo': motivo, 'libro_roto': True} for ruta, motivo in cabecera.rotos.items()]
    return salida, apartados


def _objetivos_kw_kvar(clase: str, ident: str, curva: Curva, fuente: dict) -> list[Objetivo]:
    """kW y kVAR de una misma curva ``(t, kW, kVAR)``; el kVAR solo si el libro lo trae."""
    c3 = CurvaCompacta.desde(curva)
    salida = [Objetivo(clase, ident, 'kW', 'kW', CurvaCompacta(c3.t, c3.columnas[0]), fuente)]
    hay_q = np.isfinite(c3.columnas[1]) if len(c3.columnas) > 1 else np.zeros(len(c3), dtype=bool)
    if hay_q.any():
        salida.append(Objetivo(clase, ident, 'kVAR', 'kVAR', CurvaCompacta(c3.t[hay_q], c3.columnas[1][hay_q]), fuente))
    return salida


# --------------------------------------------------------------------------- limpieza
def sentido_de_serie(kw: np.ndarray) -> str:
    """``invertido``, ``ambos`` o ``normal``, por la fracción negativa de lo distinto de cero (089:RF-18, RF-20).

    En los libros reales hay medidores con el kW negativo en más del 98 % de los registros, instalados en
    sentido contrario, y centrales y baterías que van en los dos sentidos. Un corte en cero no dice
    hacia dónde va la potencia.
    """
    valores = np.asarray(kw, dtype=float)
    distintos = valores[np.isfinite(valores) & (valores != 0)]
    if not len(distintos):
        return 'normal'
    negativa = float((distintos < 0).mean())
    return 'invertido' if negativa >= SENTIDO_INVERTIDO else 'ambos' if negativa > SENTIDO_AMBOS else 'normal'


def _orientar(curva: Curva) -> tuple[Curva, str, int]:
    """La curva en el sentido de la carga y los registros contrarios quitados (089:RF-18, RF-20, RF-54).

    Se juzga por lo reciente: un alimentador real iba al revés hasta julio y desde agosto no da un solo negativo, y
    juzgado por todo el año se apartaba como si generase. Lo antiguo contrario no es su demanda de hoy.
    """
    if not len(curva):
        return curva, 'normal', 0
    corte = curva[-1][0] - timedelta(days=DIAS_DEL_SENTIDO)
    sentido = sentido_de_serie(np.array([p for t, p, _q in curva if t >= corte], dtype=float))
    if sentido == 'ambos':
        return curva, sentido, 0
    if sentido == 'invertido':
        curva = [(t, -p, None if q is None else -q) for t, p, q in curva]
    limpia = [fila for fila in curva if fila[1] >= 0]
    return limpia, sentido, len(curva) - len(limpia)


MOTIVO_AMBOS = 'flujo en ambos sentidos: no es una serie de demanda; declare su central si la tiene'


def historia_del_sentido(curva: Curva, *, dias: int = DIAS_DEL_SENTIDO, paso_dias: int = PASO_HISTORIA_SENTIDO_DIAS) -> list[dict]:
    """El sentido juzgado con los ``dias`` anteriores a cada corte de ``paso_dias``, anotado solo donde cambia (089:RF-116).

    Se calcula con la curva cruda, antes de orientarla: después ya no quedan los registros contrarios. El último corte es el
    último dato, así que la última entrada es el sentido con que se orientó la serie.
    """
    if not len(curva):
        return []
    if isinstance(curva, CurvaCompacta):
        t, p = curva.t, curva.columnas[0]
    else:
        t = np.array([f[0] for f in curva], dtype='datetime64[ns]')
        p = np.array([f[1] for f in curva], dtype=float)
    orden = np.argsort(t, kind='stable')
    t, p = t[orden], p[orden]
    paso, ventana = np.timedelta64(paso_dias, 'D'), np.timedelta64(dias, 'D')
    cortes = [*np.arange(t[0] + paso, t[-1], paso), t[-1]]
    historia: list[dict] = []
    for corte in cortes:
        # La misma ventana que ``_orientar``: desde ``corte - dias`` incluido hasta el corte.
        a, b = np.searchsorted(t, corte - ventana, side='left'), np.searchsorted(t, corte, side='right')
        sentido = sentido_de_serie(p[a:b])
        if not historia or historia[-1]['sentido'] != sentido:
            historia.append({'desde': str(corte)[:19], 'sentido': sentido})
    return historia


def sentido_en(historia: Sequence[Mapping], instante: np.datetime64) -> str | None:
    """El sentido que daba la historia en ``instante``, o None si es anterior a su primer corte (089:RF-116)."""
    actual = None
    for entrada in historia:
        if np.datetime64(entrada['desde']) > np.datetime64(instante):
            break
        actual = entrada['sentido']
    return actual


def _sentido_en_fuente(curva: Curva, sentido: str) -> dict[str, Any]:
    """Lo que la fuente dice de la orientación: con qué se decidió y su historia (089:RF-116)."""
    return {'decidido': sentido, 'criterio': CRITERIO_ORIENTACION, 'dias': DIAS_DEL_SENTIDO,
            'paso_historia_dias': PASO_HISTORIA_SENTIDO_DIAS, 'historia': historia_del_sentido(curva)}


def orientacion_en_origenes(o: Objetivo, origenes: Iterable[np.datetime64]) -> dict[str, Any] | None:
    """En qué orígenes el sentido juzgado con lo anterior a cada uno no es el usado, que sale del último dato (089:RF-116)."""
    s = (o.fuente or {}).get('sentido')
    if not isinstance(s, Mapping):
        return None
    final = s.get('decidido')
    distintos = []
    for origen in origenes:
        antes = sentido_en(s.get('historia') or (), origen)
        if antes is not None and antes != final:
            distintos.append({'origen': str(origen)[:19], 'sentido': antes})
    return {'sentido': final, 'con_ultimo_dato': True, 'distinto_en_origenes': distintos}


def _resumen_de_orientacion(filas: Iterable[tuple[str, Mapping | None]]) -> dict[str, Any]:
    """El criterio de la orientación y las series en que otro origen la habría cambiado (089:RF-116)."""
    cambios = [{'objetivo': nombre, 'origenes': [d['origen'] for d in o['distinto_en_origenes']],
                'sentido_antes': sorted({d['sentido'] for d in o['distinto_en_origenes']}), 'sentido_usado': o['sentido']}
               for nombre, o in filas if o and o['distinto_en_origenes']]
    return {'criterio': CRITERIO_ORIENTACION, 'con_ultimo_dato': True,
            'series_con_otro_sentido': sorted(cambios, key=lambda c: c['objetivo'])}


def objetivos_de_cabecera(rutas, pares=None, *, centrales=None) -> tuple[list[Objetivo], list[dict]]:
    """kW y kVAR de cada ``(alimentador, medidor)``, en el sentido de la carga (046:RF-9, RF-10; 089:RF-18 a RF-21)."""
    curvas, apartados = curvas_de_cabecera(rutas, pares, centrales=centrales)
    objetivos = []
    for alimentador, d in curvas.items():
        curva, sentido, contrarios = _orientar(d['curva'])
        if sentido == 'ambos':
            apartados.append({'objetivo': f'cabecera:{alimentador}', 'motivo': MOTIVO_AMBOS})
            continue
        objetivos += _objetivos_kw_kvar('cabecera', alimentador, curva, {**d['fuente'], 'sentido_invertido': sentido == 'invertido',
                                                                         'registros_contrarios': contrarios,
                                                                         'sentido': _sentido_en_fuente(d['curva'], sentido)})
    return objetivos, apartados


def _marcar_atipicos(p: np.ndarray) -> np.ndarray:
    """Aislados frente a lo anterior a cada registro: lo posterior no cambia qué se marca (089:RF-24)."""
    import pandas as pd

    s = pd.Series(p)
    previa = s.shift(1)
    minimo = max(24, VENTANA_ATIPICOS // 7)
    mediana = previa.rolling(VENTANA_ATIPICOS, min_periods=minimo).median()
    escala = 1.4826 * (previa - mediana).abs().rolling(VENTANA_ATIPICOS, min_periods=minimo).median().replace(0, np.nan)
    candidato = ((s - mediana).abs() > UMBRAL_ATIPICOS * escala).fillna(False)
    # Más de 2 en 8 registros no son atípicos: es un cambio de nivel, y la mediana lo alcanzará.
    previos = candidato.shift(1, fill_value=False).astype(float).rolling(8, min_periods=1).sum()
    return (candidato & previos.lt(2)).to_numpy(dtype=bool)


def limpiar_curva(curva: Curva, clase: str) -> tuple[list, dict[str, int]]:
    """Una copia sin los registros que no son demanda, sin rellenarlos (089:RF-22 a RF-24, RF-26, RF-27).

    Un cliente parado sí consume cero; un alimentador en cero está cortado.
    """
    curva = list(curva)
    p = np.array([v for _t, v, _q in curva], dtype=float)
    informe = {'cero': 0, 'congelado': 0, 'atipico': 0}
    if not len(p):
        return curva, informe
    ceros = (p == 0) if clase == 'cabecera' else np.zeros(len(p), dtype=bool)
    cambios = np.flatnonzero(np.diff(p) != 0)
    inicios, fines = np.r_[0, cambios + 1], np.r_[cambios + 1, len(p)]
    congelado = np.zeros(len(p), dtype=bool)
    for a, b in zip(inicios, fines, strict=True):
        if b - a >= TRAMO_CONGELADO and p[a] != 0:
            congelado[a:b] = True
    valores = p.copy()
    valores[ceros | congelado] = np.nan
    atipico = _marcar_atipicos(valores) & ~(ceros | congelado)
    if clase != 'cabecera':
        # Un cliente arranca a tiros y sus puntas son reales: solo sale lo imposible frente a su máximo de los 28 días anteriores.
        import pandas as pd

        maximo = pd.Series(np.abs(valores)).shift(1).rolling(2688, min_periods=96).max().to_numpy()
        atipico &= np.abs(valores) > 3 * np.nan_to_num(maximo, nan=np.inf)
    informe.update(cero=int(ceros.sum()), congelado=int(congelado.sum()), atipico=int(atipico.sum()))
    quitar = ceros | congelado | atipico
    return [fila for fila, q in zip(curva, quitar, strict=True) if not q], informe


# --------------------------------------------------------------------------- clases
def _cliente_ya_estaba(cabecera: Curva, tiempos: Sequence[datetime], cliente: dict, inicio: datetime) -> bool:
    """La cabecera no subió con el primer dato del cliente: su carga ya estaba y lo nuevo es el libro (089:RF-82, RF-83)."""
    ancho = timedelta(days=DIAS_ESCALON_CLIENTE)
    a, b, c = bisect_left(tiempos, inicio - ancho), bisect_left(tiempos, inicio), bisect_left(tiempos, inicio + ancho)
    if a == b or b == c:
        return False                                     # sin cabecera a los dos lados no hay escalón que medir
    antes = sum(cabecera[i][1] for i in range(a, b)) / (b - a)
    despues = sum(cabecera[i][1] for i in range(b, c)) / (c - b)
    suyo = [v[0] for x, v in cliente.items() if inicio <= x < inicio + ancho]
    if not suyo:
        return False
    consumo = sum(suyo) / len(suyo)
    return consumo >= FRACCION_CLIENTE_PEQUENO * despues and despues - antes < FRACCION_ESCALON_CLIENTE * consumo


def escaladas_de(cabecera: Curva, clientes: Sequence[Curva], ultimo_clientes: datetime | None = None, primero_clientes: datetime | None = None) -> list:
    """Cabecera menos fijas, instante a instante (089:RF-30 a RF-32).

    Un instante sin dato de un cliente no se resta como cero: daría una punta falsa. Después de su último dato, su libro va atrasado
    y el instante queda sin dato, salvo que los demás clientes sigan más de 45 días: se dio de baja (089:RF-72). Antes del primero,
    medido en PA297 (cabecera desde 2023, libros desde 2025) y PE192 (cabecera plana y un cliente que aparece en 2026): lo que falta
    casi siempre es el libro, no el cliente, y dar toda la cabecera como escaladas enseña un nivel falso (089:RF-81, RF-82). Un resto
    negativo es ruido de medida de un alimentador casi dedicado, no una escalada que genere. La Q no se recorta: los bancos pueden
    dejarla negativa.
    """
    por = [{t: (p, q) for t, p, q in c} for c in clientes if c]
    rangos = [(min(d), max(d)) for d in por]
    if not por:
        return [(t, max(p, 0.0), q) for t, p, q in cabecera]
    desde = primero_clientes or min(a for a, _b in rangos)
    tiempos = [f[0] for f in cabecera]
    for d, (a, _b) in zip(por, rangos, strict=True):
        if a > desde and _cliente_ya_estaba(cabecera, tiempos, d, a):
            desde = a
    salida = []
    for t, p, q in cabecera[bisect_left(tiempos, desde):]:
        resto_p, resto_q, falta = p, q, False
        for d, (a, b) in zip(por, rangos, strict=True):
            if t in d:
                resto_p -= d[t][0]
                resto_q = None if resto_q is None or d[t][1] is None else resto_q - d[t][1]
            elif t >= a and (t <= b or ultimo_clientes is None or (ultimo_clientes - b) <= timedelta(days=DIAS_BAJA_CLIENTE)):
                falta = True
                break
        if not falta:
            salida.append((t, max(resto_p, 0.0), resto_q))
    return salida


def desfase_de_relojes(cabecera: Curva, fijas: Curva) -> int:
    """Pasos que las fijas van detrás de la cabecera, si se ve claro; si no, 0 (089:RF-34).

    Medido con el cambio de cada serie, no con su nivel: la forma diaria correlaciona con cualquier desfase.
    Se dice y no se corrige: no se sabe qué reloj está mal.
    """
    import pandas as pd

    if not len(cabecera) or not len(fijas):
        return 0
    h = pd.Series({t: p for t, p, _q in cabecera}).diff()
    f = pd.Series({t: p for t, p, _q in fijas}).diff()
    paso = timedelta(minutes=15)
    correlaciones = {}
    for k in range(-PASOS_DESFASE, PASOS_DESFASE + 1):
        par = pd.concat([h, f.shift(freq=-paso * k)], axis=1, join='inner').dropna()
        correlaciones[k] = float(par.iloc[:, 0].corr(par.iloc[:, 1])) if len(par) > 8 else float('nan')
    validas = {k: v for k, v in correlaciones.items() if math.isfinite(v)}
    if not validas:
        return 0
    mejor = max(validas, key=validas.get)
    if mejor and validas[mejor] >= .5 and validas[mejor] >= validas.get(0, -1.0) + .2:
        return mejor
    return 0


def apoyar(base: Curva, apoyo: Curva) -> tuple[list, dict]:
    """La base con el apoyo antes de su primer dato, si coinciden en lo común (089:RF-35, RF-36).

    2026 no llega a un año entero, y otro libro con el mismo nombre de medidor puede ser otro punto.
    """
    base = list(base)
    info: dict[str, Any] = {'usado': False, 'inicio_base': base[0][0] if base else None}
    if not base or not apoyo:
        return base, {**info, 'motivo': 'sin datos de apoyo'}
    propios = {t: p for t, p, _q in base}
    comunes = [(propios[t], p) for t, p, _q in apoyo if t in propios]
    if comunes:
        a = np.array(comunes, dtype=float)
        referencia = float(np.median(np.abs(a[:, 0]))) or 1.0
        diferencia = float(np.median(np.abs(a[:, 0] - a[:, 1]))) / referencia
        info['diferencia_mediana'] = diferencia
        if diferencia > MAX_DIFERENCIA_APOYO:
            return base, {**info, 'motivo': f'el apoyo difiere un {diferencia:.1%} de la base en lo común'}
    else:
        info['aviso'] = 'sin instantes comunes: no se pudo comprobar que sea el mismo medidor'
    anteriores = [fila for fila in apoyo if fila[0] < base[0][0]]
    return [*sorted(anteriores, key=lambda f: f[0]), *base], {**info, 'usado': bool(anteriores)}


def _mes_dominante(compactas: Mapping[str, CurvaCompacta]) -> str | None:
    """089:RF-112: el mes con más registros del libro; el último registro de un mes («día 1, 00:00») no lo cambia."""
    if not compactas:
        return None
    meses = np.concatenate([c.t.astype('datetime64[M]') for c in compactas.values() if len(c.t)] or [np.array([], 'datetime64[M]')])
    if not len(meses):
        return None
    valores, cuentas = np.unique(meses, return_counts=True)
    return str(valores[int(np.argmax(cuentas))])[:7]


def _curvas_por_cliente(libros: Iterable[tuple[Path, str | None]], codigos=None, canonico: Callable[[str], str] = lambda c: c,
                        avance: Callable[[int, int, str], None] | None = None, apartar_copias: bool = True,
                        alias=None, formatos: Mapping[str, Mapping[str, int]] | None = None):
    """Las curvas de cada cliente en todos los libros. Dos valores de un instante no se eligen (046:RF-12).

    ``avance(i, n, libro)`` antes de abrir cada libro: la evolución de los clientes fijos lo usa para su progreso y para
    cancelar entre libros (105:RF-17).

    `apartar_copias`: el dataset del pronóstico deja fuera el libro que repite el mes anterior (104:RF-26); la evolución de
    los clientes fijos lo necesita dentro para marcarlo «copia de» y sacarlo solo del crecimiento (105:RF-5).

    `alias` y `formatos`: los sinónimos de columnas de la empresa y las reglas de formato confirmadas (089:RF-108, RF-110).
    """
    alias = ALIAS if alias is None else alias
    trozos: dict[str, list[CurvaCompacta]] = {}
    de_libro: dict[str, list[str]] = {}
    contradictorios: dict[str, str] = {}
    avisos: dict[str, list[str]] = {}
    apartados: list[dict] = []
    previo: tuple[str, dict[str, CurvaCompacta]] | None = None
    libros = list(libros)
    for i, (libro, mes) in enumerate(libros):
        if avance is not None:
            avance(i, len(libros), libro.name)
        try:
            curvas, notas = curvas_de_clientes(libro, codigos, mes=mes, alias=alias, formatos=formatos)
        except DemandaError as exc:
            # 089:RF-139: el 21-12 un libro de abril copiado a medias (sin el cierre del zip) tumbó el paquete entero de
            # Colab; un libro que no abre se aparta con su motivo, como el de cabecera, y los demás meses siguen.
            apartados.append({'objetivo': f'libro:{libro.name}', 'motivo': str(exc), 'libro_roto': True})
            continue
        # 089:RF-113: un libro que no se usa se aparta con su motivo también cuando se piden unos códigos.
        if not curvas and (not codigos or any('no se usa' in n for n in notas)):
            # Un mes que no se puede leer no se calla: el objetivo tendría un hueco sin explicar.
            apartados.append({'objetivo': f'libro:{libro.name}', 'motivo': '; '.join(notas) or 'sin curvas de clientes'})
        compactas = {codigo: CurvaCompacta.desde(curva) for codigo, curva in curvas.items()}
        del curvas
        de_datos = _mes_dominante(compactas)
        if mes and de_datos and de_datos != mes:
            # 089:RF-112: las fechas son el dato medido; el nombre lo pone una persona. Manda la fecha y se dice.
            notas = [*notas, f'{libro.name}: el nombre dice {nombre_de_mes(mes)} y sus fechas son de '
                             f'{nombre_de_mes(de_datos)}: manda la fecha, que es lo medido (089:RF-112).']
            mes = de_datos
        if apartar_copias and mes and previo is not None and previo[0] == mes_anterior(mes) and compactas:
            # 104:RF-26: abril de 2026 repetía marzo registro a registro; entraba como dato bueno.
            if repite_otro_mes(compactas, previo[1])['repite']:
                apartados.append({'objetivo': f'libro:{libro.name}',
                                  'motivo': f'repite los valores de {nombre_de_mes(previo[0])}: no se usa'})
                continue
        if mes:
            previo = (mes, compactas)
        for codigo, curva in compactas.items():
            actual = canonico(codigo)
            de_libro.setdefault(actual, []).append(libro.name)
            trozos.setdefault(actual, []).append(curva)
        for nota in notas:
            avisos.setdefault(nota.split(':', 1)[0], []).append(nota)
    por = {}
    for actual, partes in trozos.items():
        por[actual], choque = _unir_trozos(partes)
        if choque is not None:
            contradictorios[actual] = f'{de_libro[actual][-1]} da otro valor en el mismo instante ({str(choque)[:19]})'
    return por, de_libro, contradictorios, avisos, apartados


def _unir_trozos(partes: Sequence[CurvaCompacta]) -> tuple[CurvaCompacta, np.datetime64 | None]:
    """Los meses de un cliente en orden; lo repetido igual se une, y dos valores de un instante se dicen (046:RF-12)."""
    t = np.concatenate([x.t for x in partes])
    p = np.concatenate([x.columnas[0] for x in partes])
    q = np.concatenate([x.columnas[1] if len(x.columnas) > 1 else np.full(len(x), np.nan) for x in partes])
    orden = np.argsort(t, kind='stable')
    t, p, q = t[orden], p[orden], q[orden]
    repetido = np.r_[False, t[1:] == t[:-1]]
    distinto = repetido & ~((p == np.r_[np.nan, p[:-1]]) & ((q == np.r_[np.nan, q[:-1]]) | (np.isnan(q) & np.isnan(np.r_[np.nan, q[:-1]]))))
    return CurvaCompacta(t[~repetido], p[~repetido], q[~repetido]), (t[distinto][0] if distinto.any() else None)


def objetivos_de_clientes(rutas, codigos=None) -> tuple[list[Objetivo], list[dict]]:
    """kW y kVAR de cada cliente libre desde sus hojas de 15 minutos (046:RF-11, RF-12)."""
    por, de_libro, contradictorios, avisos, apartados = _curvas_por_cliente([(p, None) for p in libros_de(rutas)], codigos)
    objetivos = []
    for codigo, serie in por.items():
        if codigo in contradictorios:
            apartados.append({'objetivo': f'cliente:{codigo}', 'motivo': contradictorios[codigo]})
            continue
        objetivos += _objetivos_kw_kvar('cliente', codigo, serie, {'libros': de_libro[codigo], 'avisos': avisos.get(codigo, [])})
    for codigo in codigos or ():
        if codigo not in por:
            apartados.append({'objetivo': f'cliente:{codigo}', 'motivo': 'no está en el maestro de ningún libro'})
    return objetivos, apartados


# --------------------------------------------------------------------------- dataset
def _ficha_de_libro(p: Path) -> dict:
    s = p.stat()
    return {'libro': p.name, 'bytes': s.st_size, 'modificado': datetime.fromtimestamp(s.st_mtime).isoformat(timespec='seconds')}


def _libros_con_mes(carpeta: Path, patron, asignaciones: dict[str, str] | None = None
                    ) -> tuple[list[tuple[Path, str | None]], list[str]]:
    """Los libros de clientes y su mes, sin lista fija; de los duplicados de un mes, el más reciente (013:RF-5).

    Lo que no se usa se dice (089:RF-75). ``asignaciones``: los meses que el operador dio a mano en la web (013:RF-4).
    """
    salida, sin_uso = [], []
    for x in catalogar_libros_clientes(carpeta, patron, asignaciones):
        # Un libro sin mes en el nombre sigue valiendo si sus hojas traen la fecha (disposición moderna).
        descartado = any('no se usa' in a for a in x.avisos) or any('duplicados' in a for a in x.avisos) and not x.activo
        if descartado:
            sin_uso.append(f'{Path(x.path).name}: ' + '; '.join(x.avisos))
        else:
            salida.append((Path(x.path), x.mes))
    return salida, sin_uso


#: 105:RF-4: la evolución de los clientes fijos lee los mismos libros y curvas que el pronóstico, sin otro lector.
libros_con_mes = _libros_con_mes
curvas_por_cliente = _curvas_por_cliente


def _renumeracion(ruta: Path | None) -> tuple[Callable[[str], str], dict[str, str]]:
    """El código actual de cada cliente y su alimentador (089:RF-16, RF-17)."""
    if ruta is None:
        return (lambda c: c), {}
    libro = descubrir_libro_suministros(ruta) if Path(ruta).is_dir() else Path(ruta)
    suministros, _avisos = leer_suministros(libro)
    actuales, radiales = {}, {}
    for s in suministros:
        actual = s.actual or s.anterior
        for codigo in (s.actual, s.anterior):
            if codigo:
                actuales.setdefault(clave_codigo(codigo), actual)
        radiales.setdefault(clave_codigo(actual), s.radial)
    return (lambda c: actuales.get(clave_codigo(c), c)), radiales


def _codigos_de(ruta: Path | None, pedidos: set[str]) -> list[str]:
    """Los códigos, actuales y anteriores, de los suministros de los alimentadores pedidos (031:RF-13)."""
    if ruta is None:
        return []
    libro = descubrir_libro_suministros(ruta) if Path(ruta).is_dir() else Path(ruta)
    return [c for s in leer_suministros(libro)[0] if clave_codigo(s.radial) in pedidos for c in (s.actual, s.anterior) if c]


def _fracciones_no_operativas(curva: Curva) -> float:
    p = np.array([v for _t, v, _q in curva], dtype=float)
    return float((p == 0).mean()) if len(p) else 1.0


def _centrales_del_perfil() -> dict:
    try:
        return centrales_termicas(datos_perfil())
    except PerfilError:
        return {}


def armar_dataset(fuentes: Fuentes) -> Dataset:
    """De las carpetas a los objetivos limpios de las tres clases (089:RF-1 a RF-37)."""
    puntos, apartados = equivalencias(fuentes.equivalencia)
    pedidos = None if fuentes.alimentadores is None else {clave_codigo(a) for a in fuentes.alimentadores}
    pares = [(p.codigo, m) for p in puntos if p.clase == 'alimentador' and (pedidos is None or clave_codigo(p.codigo) in pedidos)
             for m in p.medidores]
    libros_cabecera = libros_de([fuentes.cabecera] if isinstance(fuentes.cabecera, (str, Path)) else fuentes.cabecera)
    fichas = [_ficha_de_libro(p) for p in libros_cabecera]
    leidas, ap = curvas_de_cabecera(libros_cabecera, pares, centrales=_centrales_del_perfil())
    avisos = [f"{a['objetivo']}: {a['motivo']}" for a in ap if a.get('libro_roto')]
    avisos += [a for d0 in leidas.values() for a in d0['fuente']['avisos'] if 'hasta' in a]
    apartados += ap
    de_apoyo: dict[str, dict] = {}
    if fuentes.apoyo:
        libros_apoyo = libros_de([fuentes.apoyo])
        fichas += [_ficha_de_libro(p) for p in libros_apoyo]
        de_apoyo = curvas_de_cabecera(libros_apoyo, pares)[0]

    objetivos: list[Objetivo] = []
    limpias: dict[str, tuple[list, dict]] = {}
    for alimentador, d in leidas.items():
        if _fracciones_no_operativas(d['curva']) > MAX_FRACCION_NO_OPERATIVA:
            apartados.append({'objetivo': f'cabecera:{alimentador}', 'motivo': 'no operativo: más de la mitad de sus registros están en cero'})
            continue
        curva, sentido, contrarios = _orientar(d['curva'])
        if sentido == 'ambos':
            apartados.append({'objetivo': f'cabecera:{alimentador}', 'motivo': MOTIVO_AMBOS})
            continue
        if not curva:
            apartados.append({'objetivo': f'cabecera:{alimentador}', 'motivo': 'no operativo: ningún registro en su sentido'})
            continue
        fuente = {**d['fuente'], 'sentido_invertido': sentido == 'invertido', 'registros_contrarios': contrarios,
                  'inicio_base': curva[0][0].isoformat(), 'sentido': _sentido_en_fuente(d['curva'], sentido)}
        if alimentador in de_apoyo and not d['fuente']['central_descontada']:
            orientada, _s, _c = _orientar(de_apoyo[alimentador]['curva'])
            curva, info = apoyar(curva, orientada)
            fuente['apoyo'] = {k: (v.isoformat() if isinstance(v, datetime) else v) for k, v in info.items()}
        limpia, informe = limpiar_curva(curva, 'cabecera')
        limpia = CurvaCompacta.desde(limpia)
        fuente['limpieza'] = informe
        objetivos += _objetivos_kw_kvar('cabecera', alimentador, limpia, fuente)
        limpias[alimentador] = (limpia, fuente)

    por_alimentador: dict[str, list[list]] = {}
    if fuentes.clientes:
        libros, sin_uso = _libros_con_mes(fuentes.clientes, fuentes.patron_clientes)
        avisos += sin_uso
        fichas += [_ficha_de_libro(p) for p, _m in libros]
        canonico, radiales = _renumeracion(fuentes.suministros)
        codigos = None if pedidos is None else _codigos_de(fuentes.suministros, pedidos)
        por, de_libro, contradictorios, avisos_cli, ap = _curvas_por_cliente(
            libros, codigos, canonico=canonico, alias=fuentes.alias, formatos=fuentes.formatos)
        apartados += ap
        avisos += [f"{a['objetivo']}: {a['motivo']}" for a in ap if a.get('libro_roto')]
        # 089:RF-109: lo que se dice de un libro entero (su formato, su mes) no es de ningún cliente: va a los avisos.
        nombres_de_libros = {p.name for p, _m in libros}
        avisos += [n for clave, notas in avisos_cli.items() if clave in nombres_de_libros for n in notas]
        por_apoyo: dict[str, dict] = {}
        if fuentes.apoyo_clientes:
            libros_apoyo, sin_uso = _libros_con_mes(fuentes.apoyo_clientes, fuentes.patron_clientes)
            avisos += sin_uso
            fichas += [_ficha_de_libro(p) for p, _m in libros_apoyo]
            por_apoyo = _curvas_por_cliente(libros_apoyo, codigos, canonico=canonico, alias=fuentes.alias,
                                            formatos=fuentes.formatos)[0]
        for codigo, serie in por.items():
            if codigo in contradictorios:
                # 089:RF-74: fuera como objetivo, pero su carga sigue en el alimentador.
                apartados.append({'objetivo': f'cliente:{codigo}', 'motivo': contradictorios[codigo]})
                por_alimentador.setdefault(clave_codigo(radiales.get(clave_codigo(codigo), '')), []).append(serie)
                continue
            base = list(serie)
            inicio_base = base[0][0].isoformat() if base else None
            if codigo in por_apoyo:
                base, _info = apoyar(base, list(por_apoyo.pop(codigo)))
            limpia, informe = limpiar_curva(base, 'cliente')
            limpia = CurvaCompacta.desde(limpia)
            del base
            radial = radiales.get(clave_codigo(codigo), '')
            por[codigo] = None                       # lo ya limpio libera su copia
            por_alimentador.setdefault(clave_codigo(radial), []).append(limpia)
            objetivos += _objetivos_kw_kvar('cliente', codigo, limpia, {
                'libros': de_libro[codigo], 'avisos': avisos_cli.get(codigo, []), 'alimentador': radial, 'limpieza': informe,
                'inicio_base': inicio_base})
    # 089:RF-73: sin clientes o sin el libro que los asigna no se puede restar: unas escaladas iguales a la cabecera serían falsas.
    con_escaladas = bool(fuentes.clientes and fuentes.suministros)
    if fuentes.clientes and not fuentes.suministros:
        avisos.append('sin libro de suministros no se sabe de qué alimentador es cada cliente: no se dan escaladas')
    sin_alimentador = len(por_alimentador.get('', []))
    if sin_alimentador:
        avisos.append(f'{cuenta(sin_alimentador, "cliente", "clientes")} sin alimentador en el libro de suministros: sus escaladas quedan sin restarlos')
    ultimos = [c0.t[-1] for lista in por_alimentador.values() for c0 in lista if len(c0)]
    ultimo_clientes = max(ultimos).astype('datetime64[us]').item() if ultimos else None
    primeros = [c0.t[0] for lista in por_alimentador.values() for c0 in lista if len(c0)]
    primero_clientes = min(primeros).astype('datetime64[us]').item() if primeros else None
    for alimentador, (limpia, fuente) in (limpias.items() if con_escaladas else ()):
        limpia = list(limpia)
        if not fuentes.apoyo_clientes and fuente.get('inicio_base'):
            inicio = datetime.fromisoformat(fuente['inicio_base'])
            limpia = [f for f in limpia if f[0] >= inicio]    # sin clientes en el apoyo, ahí no se puede restar
        fijas = por_alimentador.get(clave_codigo(alimentador), [])
        extra = {'incluye_bancos': True, 'clientes_fijos': len(fijas)}
        if fijas:
            extra['desfase_de_relojes_pasos'] = desfase_de_relojes(limpia, _sumar_presentes(fijas))
        objetivos += _objetivos_kw_kvar('escaladas', alimentador, escaladas_de(limpia, fijas, ultimo_clientes, primero_clientes), {**fuente, **extra})
    ultimo: dict[str, str] = {}
    for o in objetivos:
        if o.curva:
            ultimo[o.clase] = max(ultimo.get(o.clase, ''), max(t for t, _v in o.curva).isoformat())
    exogenas = leer_exogenas(fuentes.exogenas) if fuentes.exogenas else None
    return Dataset(objetivos, apartados, fichas, ultimo, exogenas, avisos=avisos)


def _sumar_presentes(curvas: Sequence[list]) -> list:
    """La suma de fijas en cada instante con alguna medida, solo para comparar relojes."""
    total: dict[datetime, float] = {}
    for c in curvas:
        for t, p, _q in c:
            total[t] = total.get(t, 0.0) + p
    return [(t, total[t], None) for t in sorted(total)]


# --------------------------------------------------------------------------- exógenas
def _verdadero(texto: Any) -> bool:
    return str(texto).strip().casefold() in ('true', '1', 'si', 'sí', 'x', 'verdadero')


def leer_exogenas(carpeta: Path | str) -> Exogenas:
    """Calendario y temperatura de la carpeta, reconocidos por sus columnas: el fichero crece sin cambiar de nombre.

    Un fin de semana no se cuenta como no laborable: ya tiene su forma, y un sábado no es un domingo.
    """
    no_laborables: set[date] = set()
    temperatura: dict[datetime, float] = {}
    sin_norma: list[date] = []
    for ruta in sorted(Path(carpeta).rglob('*.csv')):
        with ruta.open(encoding='utf-8-sig', newline='') as f:
            lector = csv.DictReader(f)
            columnas = set(lector.fieldnames or ())
            if {'fecha', 'no_laborable'} <= columnas:
                for fila in lector:
                    if _verdadero(fila['no_laborable']) and not _verdadero(fila.get('fin_semana', '')):
                        dia = date.fromisoformat(fila['fecha'][:10])
                        no_laborables.add(dia)
                        if not (fila.get('norma') or '').strip():
                            sin_norma.append(dia)
            elif {'fecha_hora', 'temperatura_c'} <= columnas:
                for fila in lector:
                    valor = numero(fila['temperatura_c'])
                    if valor is not None:
                        temperatura[datetime.fromisoformat(fila['fecha_hora'])] = valor
    return Exogenas(no_laborables, temperatura, sorted(set(sin_norma)))


# --------------------------------------------------------------------------- métodos
def _mes_de(t: np.ndarray, exogenas: Exogenas | None = None) -> np.ndarray:
    """El mes de calendario de cada instante: el de ``exogenas.meses`` si el calendario viaja como columna (112:RF-11),
    y si no, el de la fecha."""
    import pandas as pd

    mes = np.asarray(pd.DatetimeIndex(t).month)
    if exogenas is None or not exogenas.meses:
        return mes
    dias, meses = exogenas.dias_con_mes
    d = np.asarray(t, dtype='datetime64[D]')
    i = np.minimum(np.searchsorted(dias, d), len(dias) - 1)
    return np.where(dias[i] == d, meses[i], mes)


def _claves(t: np.ndarray, exogenas: Exogenas | None) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Mes, día de la semana y bloque del día; un no laborable es un domingo (089:RF-44)."""
    import pandas as pd

    indice = pd.DatetimeIndex(t)
    dia = np.asarray(indice.dayofweek)
    if exogenas is not None and len(exogenas.dias_no_laborables):
        dia = np.where(np.isin(np.asarray(t, dtype='datetime64[D]'), exogenas.dias_no_laborables), 6, dia)
    return _mes_de(t, exogenas), dia, np.asarray(indice.hour * 4 + indice.minute // 15)


def _perfil(t_h: np.ndarray, y_h: np.ndarray, t_f: np.ndarray, exogenas: Exogenas | None, *, con_mes: bool) -> np.ndarray:
    """Mediana por mes, día y bloque, con reserva por día y bloque, y por la mediana de todo."""
    import pandas as pd

    mes_h, dia_h, bloque_h = _claves(t_h, exogenas)
    mes_f, dia_f, bloque_f = _claves(t_f, exogenas)
    h = pd.DataFrame({'mes': mes_h, 'dia': dia_h, 'bloque': bloque_h, 'y': y_h})
    reserva = h.groupby(['dia', 'bloque'])['y'].median()
    f = pd.DataFrame({'mes': mes_f, 'dia': dia_f, 'bloque': bloque_f})
    salida = f.join(reserva.rename('r'), on=['dia', 'bloque'])['r']
    if con_mes:
        fina = h.groupby(['mes', 'dia', 'bloque'])['y'].median()
        salida = f.join(fina.rename('m'), on=['mes', 'dia', 'bloque'])['m'].fillna(salida)
    return salida.fillna(float(np.median(y_h)) if len(y_h) else 0.0).to_numpy(dtype=float)


def _recientes(t: np.ndarray, dias: int) -> np.ndarray:
    return t >= t[-1] - np.timedelta64(dias, 'D')


def _anclado(t_h, y_h, t_f, exogenas) -> np.ndarray:
    """La forma del año por el nivel de los últimos 28 días: los árboles y la recursión pierden el nivel."""
    cerca = _recientes(t_h, HORIZONTE_DIAS)
    antes = _recientes(t_h, 730) & ~cerca
    if antes.sum() < 96:
        return _perfil(t_h[cerca], y_h[cerca], t_f, exogenas, con_mes=False)
    # 089:RF-71: la forma sin los últimos 28 días. Con ellos, sus celdas contienen casi solo esos mismos registros, el factor sale
    # cerca de 1 y un escalón de +40 % no se ve: lo halló la revisión del 2026-11-05. El mes solo cuenta con más de un año de
    # historia: si no, la referencia y el futuro caerían en celdas de distinto nivel.
    con_mes = t_h[-1] - t_h[0] >= np.timedelta64(365 + HORIZONTE_DIAS, 'D')
    forma = _perfil(t_h[antes], y_h[antes], t_f, exogenas, con_mes=con_mes)
    referencia = _perfil(t_h[antes], y_h[antes], t_h[cerca], exogenas, con_mes=con_mes)
    media_ref, media_real = float(np.mean(referencia)), float(np.mean(y_h[cerca]))
    factor = media_real / media_ref if media_ref else float('inf')
    if media_ref > 0 and .2 <= factor <= 5:
        return forma * factor
    return forma + (media_real - media_ref)            # la Q cruza el cero con los bancos: un cociente da cualquier cosa


def _clima_futura(t_f: np.ndarray, anterior, exogenas: Exogenas | None = None) -> np.ndarray:
    """La temperatura del futuro no se conoce al emitir: su climatología por mes y hora (046:RF-2, 089:RF-47)."""
    import pandas as pd

    mes_ant = _mes_de(np.asarray(anterior.index, dtype='datetime64[ns]'), exogenas)
    por_mes_hora = anterior.groupby([mes_ant, anterior.index.hour]).median()
    por_hora = anterior.groupby(anterior.index.hour).median()
    indice = pd.DatetimeIndex(t_f)
    salida = pd.Series(pd.MultiIndex.from_arrays([_mes_de(np.asarray(t_f, dtype='datetime64[ns]'), exogenas), indice.hour])
                       .map(por_mes_hora), dtype=float)
    salida = salida.fillna(pd.Series(indice.hour.map(por_hora), dtype=float))
    return salida.fillna(float(anterior.median())).to_numpy(dtype=float)


def _anclado_temperatura(t_h, y_h, t_f, exogenas) -> np.ndarray:
    """El perfil anclado más el residuo que explica la temperatura, ajustado antes del origen (089:RF-46, RF-47)."""
    import pandas as pd

    base = _anclado(t_h, y_h, t_f, exogenas)
    serie = exogenas.serie_temperatura if exogenas is not None else None
    if serie is None or not len(serie):
        return base
    anterior = serie[serie.index <= pd.Timestamp(t_h[-1])]
    if len(anterior) < 30 * 24:
        return base
    anio = _recientes(t_h, 365)
    temperatura = pd.Series(pd.DatetimeIndex(t_h[anio])).map(anterior).to_numpy(dtype=float)
    ajuste = _anclado(t_h, y_h, t_h[anio], exogenas)
    ok = np.isfinite(temperatura)
    if ok.sum() < 30 * 96:
        return base
    x = np.c_[np.ones(ok.sum()), temperatura[ok], temperatura[ok] ** 2]
    coef, *_ = np.linalg.lstsq(x, y_h[anio][ok] - ajuste[ok], rcond=None)
    futura = _clima_futura(t_f, anterior, exogenas)
    return base + np.c_[np.ones(len(futura)), futura, futura ** 2] @ coef


def predecir(metodo: str, t_h: np.ndarray, y_h: np.ndarray, t_f: np.ndarray, exogenas: Exogenas | None = None) -> np.ndarray:
    """La trayectoria de un método con lo observado antes del origen (089:RF-38, RF-39)."""
    t_h, y_h, t_f = np.asarray(t_h, dtype='datetime64[ns]'), np.asarray(y_h, dtype=float), np.asarray(t_f, dtype='datetime64[ns]')
    if metodo == 'semanal':
        cerca = _recientes(t_h, HORIZONTE_DIAS)
        return _perfil(t_h[cerca], y_h[cerca], t_f, exogenas, con_mes=False)
    if metodo == 'perfil_calendario':
        anio = _recientes(t_h, 365)
        return _perfil(t_h[anio], y_h[anio], t_f, exogenas, con_mes=True)
    if metodo == 'perfil_anclado':
        return _anclado(t_h, y_h, t_f, exogenas)
    if metodo == CON_TEMPERATURA:
        return _anclado_temperatura(t_h, y_h, t_f, exogenas)
    raise ValueError(f'método desconocido: {metodo}')


def ingenuo_estacional(t_h: np.ndarray, y_h: np.ndarray, t_f: np.ndarray, dias: int = 7) -> np.ndarray:
    """Lo de hace ``dias`` días, instante con instante, repitiendo la última semana observada (089:RF-123).

    Es la referencia de libro de cualquier pronóstico con estacionalidad semanal (Hyndman y Athanasopoulos, *Forecasting:
    Principles and Practice*, 3.ª ed., §5.2): un modelo que no le gana no aporta. Un instante sin su pareja observada
    queda vacío, no se rellena.
    """
    t_h, y_h, t_f = (np.asarray(t_h, dtype='datetime64[ns]'), np.asarray(y_h, dtype=float),
                     np.asarray(t_f, dtype='datetime64[ns]'))
    salida = np.full(len(t_f), np.nan)
    if not len(t_h) or not len(t_f):
        return salida
    periodo, ultimo = np.timedelta64(dias, 'D'), t_h[-1]
    vueltas = np.maximum(1, np.ceil((t_f - ultimo) / periodo).astype(int))
    fuente = t_f - vueltas * periodo
    i = np.minimum(np.searchsorted(t_h, fuente), len(t_h) - 1)
    ok = t_h[i] == fuente
    salida[ok] = y_h[i[ok]]
    return salida


#: 089:RF-123: el nombre del ingenuo estacional en la competición; informa y no entra en la elección ni en la puerta.
INGENUO = 'ingenuo_estacional'


def guardar_pares_prueba(pares: Mapping[str, Any], ruta: Path | str) -> str:
    """089:RF-122: lo ocurrido y lo pronosticado de cada método en el origen de prueba, serie a serie, en un ``.npz``.

    El estudio de Colab (113:RF-39, RF-40) los necesita para los intervalos por bootstrap y Diebold–Mariano, que no se
    pueden sacar de las medidas ya resumidas del informe. Sin pickle: nombres y matrices de ``float32``. Devuelve su huella.
    """
    import hashlib

    series = sorted(pares['reales'])
    largo = max((len(v) for v in pares['reales'].values()), default=0)

    def matriz(por_serie: Mapping[str, np.ndarray]) -> np.ndarray:
        m = np.full((len(series), largo), np.nan, dtype=np.float32)
        for k, s in enumerate(series):
            v = por_serie.get(s)
            if v is not None:
                m[k, :len(v)] = np.asarray(v, dtype=np.float32)
        return m

    datos = {'series': np.array(series, dtype=str), 'origen': np.array(str(pares['origen'])),
             'paso_min': np.array(15), 'reales': matriz(pares['reales'])}
    datos.update({f'm:{nombre}': matriz(v) for nombre, v in sorted(pares['modelos'].items())})
    ruta = Path(ruta)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    with ruta.open('wb') as f:
        np.savez_compressed(f, **datos)
    return hashlib.sha256(ruta.read_bytes()).hexdigest()


def escala_estacional(t: np.ndarray, y: np.ndarray, dias: int = 7) -> float | None:
    """Error medio de repetir lo de hace una semana, instante con instante; ``None`` si no hay con qué medirlo o da cero (089:RF-85, RF-86).

    Es el denominador del MASE. El WAPE divide por la energía, y una Q que cruza por cero con los bancos tiene una suma pequeña: sus
    cifras no se comparan entre alimentadores. Empareja por fecha, no por posición: un hueco no se compara con otro instante.
    """
    previo = t - np.timedelta64(dias, 'D')
    i = np.minimum(np.searchsorted(t, previo), len(t) - 1) if len(t) else np.zeros(0, dtype=int)
    ok = len(t) > 0 and t[i] == previo
    if not np.any(ok):
        return None
    d = np.abs(y[ok] - y[i[ok]])
    d = d[np.isfinite(d)]
    escala = float(d.mean()) if len(d) else 0.0
    return escala if escala > 1e-9 else None


def medir(y: np.ndarray, p: np.ndarray, escala: float | None = None) -> dict[str, float]:
    """WAPE, RMSE relativo al desvío real, sesgo y MASE, sobre lo observado (089:RF-40, RF-85)."""
    y, p = np.asarray(y, dtype=float), np.asarray(p, dtype=float)
    # 089:RF-123, 050:RF-61: el ingenuo estacional deja vacío el instante sin su pareja de hace una semana. Medido solo
    # sobre lo observado, ese hueco volvía NaN el WAPE; el registro lo leía como «falta la referencia ingenua» y los 28
    # pronósticos de cabecera de los 12 espacios quedaron rechazados el 06-12, y el reentreno se pedía sin cesar. Se mide
    # donde hay lo observado y lo pronosticado, y ``cobertura`` dice qué parte de lo observado se pudo medir.
    observado = np.isfinite(y)
    ok = observado & np.isfinite(p)
    if not ok.any():
        return {'wape': float('inf'), 'rmse_relativo': float('inf'), 'sesgo': float('nan'), 'n': 0, 'mase': None,
                'escala_mase': escala, 'cobertura': 0.0}
    e = p[ok] - y[ok]
    suma, desvio = float(np.abs(y[ok]).sum()), float(y[ok].std())
    rmse = float(np.sqrt(np.mean(e ** 2)))
    return {'wape': float(np.abs(e).sum()) / suma if suma else float('inf'),
            'rmse_relativo': rmse / desvio if desvio else float('inf'), 'sesgo': float(e.mean()), 'n': int(ok.sum()),
            'error_abs': float(np.abs(e).sum()), 'energia': suma, 'mase': float(np.abs(e).mean()) / escala if escala else None, 'escala_mase': escala,
            'cobertura': float(ok.sum()) / float(observado.sum())}


def arreglos(o: Objetivo) -> tuple[np.ndarray, np.ndarray]:
    if isinstance(o.curva, CurvaCompacta):
        return o.curva.t, o.curva.columnas[0]
    orden = sorted(o.curva, key=lambda f: f[0])
    return np.array([t for t, _v in orden], dtype='datetime64[ns]'), np.array([v for _t, v in orden], dtype=float)


def _malla(desde: np.datetime64, hasta: np.datetime64) -> np.ndarray:
    return np.arange(desde + np.timedelta64(15, 'm'), hasta + np.timedelta64(1, 'm'), np.timedelta64(15, 'm'))


def backtest_objetivo(o: Objetivo, *, horizonte_dias: int = HORIZONTE_DIAS, origenes: int = ORIGENES,
                      exogenas: Exogenas | None = None) -> dict:
    """Compite los métodos en orígenes sucesivos, elige sin el último y mide en él (089:RF-38 a RF-43, RF-48, RF-49)."""
    t, y = arreglos(o)
    base = {'objetivo': o.nombre, 'clase': o.clase, 'magnitud': o.magnitud, 'horizonte_dias': horizonte_dias}
    if len(t) < 2:
        return {**base, 'status': 'HISTORIA_INSUFICIENTE', 'motivo': 'sin registros'}
    inicio = np.datetime64(o.fuente.get('inicio_base')) if o.fuente.get('inicio_base') else t[0]
    h = np.timedelta64(horizonte_dias, 'D')
    candidatos = [t[-1] - h * k for k in range(1, origenes + 1)]
    fechas = sorted(c for c in candidatos if c >= inicio and c - t[0] >= np.timedelta64(HISTORIA_MINIMA_DIAS, 'D'))
    if len(fechas) < 2:
        return {**base, 'status': 'HISTORIA_INSUFICIENTE',
                'motivo': f'no llega a dos orígenes de {horizonte_dias} días con {HISTORIA_MINIMA_DIAS} días anteriores'}
    metodos = list(METODOS)
    hay_temperatura = exogenas is not None and bool(len(exogenas.temperatura))
    if hay_temperatura:
        metodos.append(CON_TEMPERATURA)
    por_origen: dict[str, list[dict]] = {m: [] for m in metodos}
    residuos: dict[str, list[np.ndarray]] = {m: [] for m in metodos}
    for origen in fechas:
        antes = t <= origen
        futuro = _malla(origen, origen + h)
        posicion = np.searchsorted(futuro, t[(t > origen) & (t <= origen + h)])
        real = np.full(len(futuro), np.nan)
        real[posicion] = y[(t > origen) & (t <= origen + h)]
        escala = escala_estacional(t[antes], y[antes])       # 089:RF-87: solo con lo anterior al origen
        for m in metodos:
            p = predecir(m, t[antes], y[antes], futuro, exogenas)
            por_origen[m].append(medir(real, p, escala))
            residuos[m].append((real - p)[np.isfinite(real)])
    # 089:RF-80: un origen sin dato no vuelve infinito a todos los métodos, que entonces se elegirían por su orden.
    utiles = [i for i in range(len(fechas) - 1) if all(math.isfinite(por_origen[m][i]['wape']) for m in metodos)]
    if not utiles:
        return {**base, 'status': 'HISTORIA_INSUFICIENTE', 'motivo': 'ningún origen de elección tiene datos con que medir'}
    seleccion = {m: float(np.mean([por_origen[m][i]['wape'] for i in utiles])) for m in metodos}
    temperatura: dict[str, Any] = {'usada': False}
    if hay_temperatura:
        anclado = seleccion['perfil_anclado']
        mejora = 1 - seleccion[CON_TEMPERATURA] / anclado if anclado and math.isfinite(anclado) else 0.0
        temperatura = {'usada': mejora >= MEJORA_MINIMA_TEMPERATURA, 'mejora_wape': mejora}
        if not temperatura['usada']:
            seleccion.pop(CON_TEMPERATURA)
    elegido = min(seleccion, key=seleccion.get)
    errores = np.concatenate(residuos[elegido][:-1])
    prueba = {m: por_origen[m][-1] for m in seleccion}
    return {**base, 'status': 'EVALUADO', 'metodo': elegido, 'seleccion': seleccion, 'prueba': prueba, 'error_prueba': prueba[elegido],
            'origenes_seleccion': [str(x)[:19] for x in fechas[:-1]], 'origen_prueba': str(fechas[-1])[:19],
            'temperatura': temperatura, **_con_orientacion(o, fechas),
            'residuos': {'q05': float(np.quantile(errores, .05)), 'q95': float(np.quantile(errores, .95))} if len(errores) else None}


def _con_orientacion(o: Objetivo, fechas: Iterable[np.datetime64]) -> dict[str, Any]:
    orientacion = orientacion_en_origenes(o, fechas)
    return {'orientacion': orientacion} if orientacion else {}


def _sin_infinitos(valor: Any) -> Any:
    """Un error sin definir queda en ``None`` en el informe: un origen sin energía da WAPE infinito, y JSON no lo admite."""
    if isinstance(valor, float):
        return valor if math.isfinite(valor) else None
    if isinstance(valor, dict):
        return {k: _sin_infinitos(v) for k, v in valor.items()}
    if isinstance(valor, list):
        return [_sin_infinitos(v) for v in valor]
    return valor


def backtest(dataset: Dataset, *, horizonte_dias: int = HORIZONTE_DIAS, origenes: int = ORIGENES,
             progreso: Callable[[int, int, str], None] = lambda *_a: None) -> dict:
    """El backtest de todos los objetivos, con el resumen por clase y método."""
    resultados = []
    for i, o in enumerate(dataset.objetivos, start=1):
        progreso(i, len(dataset.objetivos), o.nombre)
        resultados.append(backtest_objetivo(o, horizonte_dias=horizonte_dias, origenes=origenes, exogenas=dataset.exogenas))
    resumen: dict[str, dict] = {}
    for r in resultados:
        c = resumen.setdefault(f"{r['clase']}|{r['magnitud']}", {'objetivos': 0, 'insuficientes': 0, 'elegidos': {}, 'wape_prueba': {}, 'mase_prueba': {}, '_suma': {}})
        c['objetivos'] += 1
        if r['status'] != 'EVALUADO':
            c['insuficientes'] += 1
            continue
        c['elegidos'][r['metodo']] = c['elegidos'].get(r['metodo'], 0) + 1
        for m, x in (*r['prueba'].items(), ('elegido', r['error_prueba'])):
            if x['n'] and math.isfinite(x['wape']):
                c['wape_prueba'].setdefault(m, []).append(x['wape'])
                suma = c['_suma'].setdefault(m, [0.0, 0.0])
                suma[0] += x['error_abs']
                suma[1] += x['energia']
                if x.get('mase') is not None:
                    c['mase_prueba'].setdefault(m, []).append(x['mase'])
    for c in resumen.values():
        # La mediana da el mismo peso a un alimentador casi dedicado, con un resto de escaladas casi nulo y WAPE
        # cerca de 1, que a uno grande; el ponderado dice cuánta energía se yerra (089:RF-53).
        c['wape_prueba'] = {m: float(np.median(v)) for m, v in c['wape_prueba'].items()}
        c['wape_ponderado'] = {m: e / s for m, (e, s) in c.pop('_suma').items() if s}
        c['mase_prueba'] = {m: float(np.median(v)) for m, v in c['mase_prueba'].items()}
    apoyos = [o.fuente['apoyo'] for o in dataset.objetivos if o.clase == 'cabecera' and o.magnitud == 'kW' and 'apoyo' in o.fuente]
    return {'status': 'EVALUADO', 'horizonte_dias': horizonte_dias, 'resumen': resumen, 'resultados': _sin_infinitos(resultados),
            'apoyo': {'usado': sum(bool(a.get('usado')) for a in apoyos), 'rechazado': sum(not a.get('usado') for a in apoyos),
                      'motivos': sorted({str(a.get('motivo')) for a in apoyos if a.get('motivo')})[:10]},
            'apartados': dataset.apartados, 'avisos': dataset.avisos, 'libros': dataset.libros, 'ultimo_dato': dataset.ultimo_dato,
            'orientacion': _resumen_de_orientacion((r['objetivo'], r.get('orientacion')) for r in resultados),
            'huellas_exogenas': huellas_de_exogenas(dataset.exogenas),
            'exogenas_sin_norma': [d.isoformat() for d in dataset.exogenas.sin_norma] if dataset.exogenas else []}


def pronosticar(o: Objetivo, evaluado: Mapping, *, dias: int = HORIZONTE_DIAS, exogenas: Exogenas | None = None) -> list[dict]:
    """Las filas del pronóstico con el método elegido, con su marca (089:RF-50, RF-51; 046:RF-20)."""
    if evaluado.get('status') != 'EVALUADO':
        return []
    t, y = arreglos(o)
    futuro = _malla(t[-1], t[-1] + np.timedelta64(dias, 'D'))
    p = predecir(evaluado['metodo'], t, y, futuro, exogenas)
    r = evaluado.get('residuos') or {'q05': 0.0, 'q95': 0.0}
    emision = str(t[-1])[:19]
    return [{'target': o.nombre, 'clase': o.clase, 'magnitud': o.magnitud, 'unit': o.unidad, 'emission_time': emision,
             'forecast_time': str(f)[:19], 'horizon_steps': i, 'horizon_min': i * 15, 'q05': float(v + r['q05']), 'q50': float(v),
             'q95': float(v + r['q95']), 'method': evaluado['metodo'], 'marca': 'pronostico'}
            for i, (f, v) in enumerate(zip(futuro, p, strict=True), start=1)]


# --------------------------------------------------------------------------- modelos (F2 y F3)
REDES = ('nhits', 'nbeatsx', 'patchtst', 'tft', 'itransformer', 'timesnet', 'tide', 'tsmixerx', 'bitcn', 'gru')
CANDIDATOS = (*REDES, 'lightgbm')
COVARIABLES_ML = ('hora_sin', 'hora_cos', 'dia_sin', 'dia_cos', 'no_laborable', 'temperatura_clima')
#: Fijadas el 2026-11-05, antes de la primera medición (089:RF-63 a RF-65). Cambiarlas exige otra versión.
PUERTA = {'version': 1, 'mejora_wape': .02, 'cobertura': (.85, .95), 'maxima_no_peor': True}
#: 089:RF-129: tramos del horizonte, en días, en los que el conjunto con el perfil elige su peso: el primer día, la primera
#: semana y el resto. El 2026-11-30, en la cabecera en kVAR, el conjunto de las redes ganaba al perfil semanal a un día
#: (WAPE 0,145 frente a 0,213) y perdía a 28 (0,256 frente a 0,241): la Q cambia de nivel con los bancos y la operación, y
#: los modelos se apartan de él con el horizonte, mientras el perfil guarda la forma media de la semana.
TRAMOS_COMBINADO_DIAS = (1, 7)
#: 089:RF-129: pesos del conjunto que se prueban en cada tramo (el resto es del perfil); 0 deja solo el perfil.
PESOS_COMBINADO = tuple(round(0.1 * i, 1) for i in range(11))
ORIGENES_MODELOS = 6
#: Registros entre dos ventanas de entrenamiento de las redes: una por día (089:RF-91).
PASO_VENTANAS = 96
#: Tope del lote por red (089:RF-92): la atención de TFT sobre 28 + 28 días no cabe en 8 GB con más de una serie por lote.
LOTE_MAXIMO = {'tft': 1}
#: Redes que entrenan sin el escalado de la librería (089:RF-93): el resto ya va en la escala de su objetivo.
SIN_ESCALADO = ('itransformer',)


def _covariables(t: np.ndarray, exogenas: Exogenas | None, hasta: np.datetime64) -> np.ndarray:
    """Lo que se conoce al emitir: el reloj, el calendario y la climatología anterior a ``hasta`` (089:RF-58)."""
    import pandas as pd

    indice = pd.DatetimeIndex(t)
    _mes, dia, bloque = _claves(t, None)
    laborable = np.zeros(len(t))
    clima = np.zeros(len(t))
    if exogenas is not None:
        if len(exogenas.dias_no_laborables):
            laborable = np.isin(np.asarray(t, dtype='datetime64[D]'), exogenas.dias_no_laborables).astype(float)
        serie = exogenas.serie_temperatura
        anterior = serie[serie.index <= pd.Timestamp(hasta)] if len(serie) else serie
        if len(anterior):
            clima = (_clima_futura(np.asarray(indice, dtype='datetime64[ns]'), anterior) - 20.0) / 10.0
    angulo_h, angulo_d = 2 * np.pi * bloque / 96, 2 * np.pi * dia / 7
    return np.c_[np.sin(angulo_h), np.cos(angulo_h), np.sin(angulo_d), np.cos(angulo_d), laborable, clima]


#: 089:RF-128: la escala de una serie no baja de esta fracción del percentil 95 de su magnitud.
PISO_ESCALA_P95 = 0.25


def escala_de_serie(y: np.ndarray) -> float:
    """089:RF-128: la escala con que se normaliza el resto de una serie: la mediana de |y|, sin bajar de un cuarto de su
    percentil 95.

    Con solo la mediana, una Q que pasa casi todo el tiempo en cero por los bancos tenía escala casi nula: el 2026-11-29,
    en el dataset de Colab, unas escaladas en kVAR quedaron con escala 0,000 y un resto normalizado de 7,9e9, y un cliente
    en kVAR con 0,04 (su percentil 95 era 499) y un resto de 44 311. El modelo es uno para todas las series y esos
    objetivos lo envenenaban: LightGBM predijo 3,66 millones de kVAR en una serie de media 255. En las series de kW la
    mediana ya supera ese piso y la escala no cambia.
    """
    a = np.abs(np.asarray(y, dtype=float))
    a = a[np.isfinite(a)]
    if not len(a):
        return 1.0
    return max(float(np.median(a)), PISO_ESCALA_P95 * float(np.percentile(a, 95))) or float(a.max()) or 1.0


def _resto_normalizado(o: Objetivo, hasta: np.datetime64, exogenas: Exogenas | None):
    """Malla regular hasta ``hasta``: el resto sobre el perfil anclado, en su escala; lo que falta, enmascarado (089:RF-57).

    Sobre el perfil, porque predecir la demanda directa pierde el nivel; como resta y no como cociente, porque la Q cruza el
    cero con los bancos.
    """
    datos = _resto_y_perfil(o, hasta, exogenas)
    return None if datos is None else datos[:5]


def _resto_y_perfil(o: Objetivo, hasta: np.datetime64, exogenas: Exogenas | None):
    """Lo de ``_resto_normalizado`` y, además, el perfil anclado en cada punto de la malla (031:RF-28)."""
    t, y = arreglos(o)
    antes = t <= hasta
    t, y = t[antes], y[antes]
    if len(t) < 96:
        return None
    malla = np.arange(t[0], hasta + np.timedelta64(1, 'm'), np.timedelta64(15, 'm'))
    posicion = np.searchsorted(malla, t)
    valido = (posicion < len(malla)) & (malla[np.minimum(posicion, len(malla) - 1)] == t)
    perfil = _anclado(t, y, malla, exogenas)
    escala = escala_de_serie(y)
    resto = np.full(len(malla), np.nan)
    resto[posicion[valido]] = (y[valido] - perfil[posicion[valido]]) / escala
    return malla, resto, escala, t, y, perfil


def tabla_de_entrenamiento(objetivos: Sequence[Objetivo], hasta: np.datetime64, exogenas: Exogenas | None, *,
                            ultimos: int | None = None):
    """La tabla de las redes: un registro cada 15 minutos por objetivo, sin rellenar lo que falta (089:RF-57, RF-58).

    031:RF-26: en float32, que es como la guarda neuralforecast (su ``TimeSeriesDataset`` la pasa a float32): en float64 la
    tabla de 325 clientes pesaba el doble y la librería hacía otra copia al convertirla; el número que ve la red es el mismo.
    Con ``ultimos``, solo los últimos registros de cada objetivo: lo que necesita una predicción, que solo mira su contexto.
    """
    import pandas as pd

    partes = []
    # Ordenada por objetivo y hora, como la quiere neuralforecast: desordenada, la librería la copiaba entera para ordenarla.
    for o in sorted(objetivos, key=lambda x: x.nombre):
        datos = _resto_normalizado(o, hasta, exogenas)
        if datos is None:
            continue
        malla, resto, _escala, _t, _y = datos
        cov = _covariables(malla, exogenas, hasta)
        if ultimos is not None:
            malla, resto, cov = malla[-ultimos:], resto[-ultimos:], cov[-ultimos:]
        d = pd.DataFrame(cov.astype(np.float32), columns=list(COVARIABLES_ML))
        ok = np.isfinite(resto)
        d.insert(0, 'available_mask', ok.astype(np.float32))
        d.insert(0, 'y', np.where(ok, resto, 0.0).astype(np.float32))
        d.insert(0, 'ds', malla)
        d.insert(0, 'unique_id', o.nombre)
        partes.append(d)
    if not partes:
        raise ValueError('ningún objetivo con historia antes del origen')
    return pd.concat(partes, ignore_index=True)


# --------------------------------------------------------------------------- horizonte largo (031:RF-27 a RF-29)
#: 031:RF-27: hasta este horizonte las redes trabajan a 15 minutos (el pronóstico operativo de la 089 es de 28 días). Contado
#: el 2026-11-20 con sus parámetros en el dispositivo «meta»: a 31 días y 28 de contexto, TiDE pide 1,97 GiB entre la red y Adam
#: y PatchTST 1,91; con el horizonte de un año a 15 minutos, 22,69 y 24,37 GiB, que no caben en una tarjeta de 8 GiB.
HORIZONTE_CORTO_DIAS = 31
#: 031:RF-27: contexto de la serie diaria, un año de 52 semanas. A un año de horizonte diario (396 días) TiDE pide 0,26 GiB,
#: N-HiTS 0,10, PatchTST 0,04, TFT 0,02 y NBEATSx 0,14 (con 182 días de contexto, casi lo mismo). Se acorta a la historia más
#: larga del origen, nunca por debajo de ``HISTORIA_MINIMA_DIAS``.
CONTEXTO_DIARIO_DIAS = 364
#: Una ventana por día también en la serie diaria: las mismas ventanas por día de historia que a 15 minutos (089:RF-91).
PASO_VENTANAS_DIARIAS = 1
#: Lo conocido al emitir que tiene sentido por día: la hora del día se pierde al agregar.
COVARIABLES_DIARIAS = ('dia_sin', 'dia_cos', 'no_laborable', 'temperatura_clima')
#: Cobertura mínima de un día para que su media y su máxima entren a la red; si no, el día va enmascarado.
COBERTURA_DIA = .5
#: Sufijo de la serie de la máxima diaria de cada objetivo en la tabla diaria.
SUFIJO_MAXIMA = '|maxima_diaria'
RESOLUCIONES = ('auto', '15min', 'diaria')
FRECUENCIA = {'15min': '15min', 'diaria': 'D'}


def resolucion_de_horizonte(horizonte: int, pedida: str = 'auto') -> str:
    """La resolución con que una red entrena y predice ``horizonte`` registros de 15 minutos (031:RF-27).

    ``auto``: 15 minutos hasta ``HORIZONTE_CORTO_DIAS`` y la serie diaria por encima; ``15min`` o ``diaria`` la fijan."""
    if pedida not in RESOLUCIONES:
        raise ValueError(f'resolución desconocida: {pedida}; se admite {", ".join(RESOLUCIONES)}')
    if pedida != 'auto':
        return pedida
    return '15min' if int(horizonte) <= HORIZONTE_CORTO_DIAS * 96 else 'diaria'


def _dias_de(t: np.ndarray) -> np.ndarray:
    return np.asarray(t, dtype='datetime64[D]')


def _por_dia(dias: np.ndarray, valores: np.ndarray, funcion) -> tuple[np.ndarray, np.ndarray]:
    """Los días distintos de una malla ordenada y ``funcion`` de los valores de cada uno."""
    unicos, inicio = np.unique(dias, return_index=True)
    return unicos, funcion.reduceat(valores, inicio) if len(valores) else np.array([])


def dias_del_futuro(hasta: np.datetime64, horizonte: int) -> np.ndarray:
    """Los días que toca el horizonte tras ``hasta``, el primero aunque empiece a mitad de día (031:RF-27)."""
    return np.unique(_dias_de(_malla(hasta, hasta + np.timedelta64(int(horizonte) * 15, 'm'))))


def _covariables_diarias(malla: np.ndarray, exogenas: Exogenas | None, hasta: np.datetime64) -> np.ndarray:
    """La media de cada día de las covariables de 15 minutos que no son la hora (031:RF-27)."""
    cov = _covariables(malla, exogenas, hasta)[:, [COVARIABLES_ML.index(c) for c in COVARIABLES_DIARIAS]]
    _d, suma = _por_dia(_dias_de(malla), cov, np.add)
    _d, n = _por_dia(_dias_de(malla), np.ones(len(malla)), np.add)
    return suma / n[:, None]


def tabla_diaria(objetivos: Sequence[Objetivo], hasta: np.datetime64, exogenas: Exogenas | None, *, ultimos: int | None = None):
    """La tabla de las redes para el horizonte largo: dos series diarias por objetivo (031:RF-27, RF-28).

    ``<nombre>`` es la media del resto de cada día sobre el perfil anclado y ``<nombre>|maxima_diaria``, la máxima del día menos
    la del perfil, en la escala del objetivo: lo que el PIDE lee de cada mes es su energía y su máxima (``_agregar_curva``), y
    con las dos la red aprende las dos. Un día con menos de la mitad de sus registros va enmascarado, sin rellenar, y el día de
    ``hasta`` solo entra si está completo: el siguiente ya es futuro. En float32, como la de 15 minutos (031:RF-26).
    """
    import pandas as pd

    primero_futuro = _dias_de(hasta + np.timedelta64(15, 'm'))
    partes = []
    for o in objetivos:
        datos = _resto_y_perfil(o, hasta, exogenas)
        if datos is None:
            continue
        malla, resto, escala, _t, _y, perfil = datos
        dentro = _dias_de(malla) < primero_futuro
        malla, resto, perfil = malla[dentro], resto[dentro], perfil[dentro]
        if not len(malla):
            continue
        dias_m = _dias_de(malla)
        ok = np.isfinite(resto)
        dias, n_ok = _por_dia(dias_m, ok.astype(float), np.add)
        _d, suma = _por_dia(dias_m, np.where(ok, resto, 0.0), np.add)
        _d, maximo = _por_dia(dias_m, np.where(ok, resto + perfil / escala, -np.inf), np.maximum)
        _d, pico_perfil = _por_dia(dias_m, perfil / escala, np.maximum)
        valido = n_ok >= COBERTURA_DIA * 96
        media = np.where(valido, suma / np.maximum(n_ok, 1), 0.0)
        maxima = np.where(valido, maximo - pico_perfil, 0.0)
        cov = _covariables_diarias(malla, exogenas, hasta)
        if ultimos is not None:
            dias, valido, media, maxima, cov = dias[-ultimos:], valido[-ultimos:], media[-ultimos:], maxima[-ultimos:], cov[-ultimos:]
        for ident, y in ((o.nombre, media), (o.nombre + SUFIJO_MAXIMA, maxima)):
            d = pd.DataFrame(cov.astype(np.float32), columns=list(COVARIABLES_DIARIAS))
            d.insert(0, 'available_mask', valido.astype(np.float32))
            d.insert(0, 'y', y.astype(np.float32))
            d.insert(0, 'ds', dias.astype('datetime64[ns]'))
            d.insert(0, 'unique_id', ident)
            partes.append(d)
    if not partes:
        raise ValueError('ningún objetivo con un día completo antes del origen')
    return pd.concat(partes, ignore_index=True)


def reconstruir_15min(perfil: np.ndarray, futuro: np.ndarray, media_dia: np.ndarray, maxima_dia: np.ndarray, escala: float) -> np.ndarray:
    """La curva de 15 minutos del horizonte con la forma del perfil anclado del propio objetivo (031:RF-28).

    Cada día, el perfil se estira alrededor de su media para que la media y la máxima del día sean las que predijo la red
    (``media_dia`` y ``maxima_dia``, restos en la escala del objetivo): la energía y la máxima de cada mes salen de la red, y la
    forma dentro del día, de la historia del objetivo. Si la red da una máxima que no supera a la media, o el perfil es plano, el
    día solo se desplaza con la media. Con restos nulos devuelve el perfil tal cual.
    """
    dias_f = _dias_de(futuro)
    unicos, inicio = np.unique(dias_f, return_index=True)
    i = np.searchsorted(unicos, dias_f)
    n = np.add.reduceat(np.ones(len(futuro)), inicio)
    media_p = np.add.reduceat(perfil, inicio) / n
    pico_p = np.maximum.reduceat(perfil, inicio)
    media = media_p + np.asarray(media_dia, dtype=float)[:len(unicos)] * escala
    pico = pico_p + np.asarray(maxima_dia, dtype=float)[:len(unicos)] * escala
    rango_p = pico_p - media_p
    estirar = (rango_p > 1e-9 * max(1.0, abs(escala))) & (pico > media)
    factor = np.where(estirar, (pico - media) / np.where(estirar, rango_p, 1.0), 1.0)
    return media[i] + (perfil - media_p[i]) * factor[i]


#: 031:RF-24: parte de lo que queda libre en la GPU, descontada la red, que pueden ocupar las ventanas que neuralforecast
#: copia al entrenar; la otra mitad, para las activaciones. No es un tope fijo de lote: el lote sale de lo libre al ajustar.
FRACCION_VRAM_VENTANAS = 0.5
BYTES_FLOAT32 = 4
#: 031:RF-24: lo que ocupa cada parámetro al entrenar: el peso, su gradiente y los dos momentos de Adam, en float32. Con el
#: horizonte del PIDE N-HiTS tiene 293,5 M de parámetros (4,37 GiB al entrenar), TiDE 1 522,8 M (22,7 GiB) y PatchTST
#: 1 635,5 M (24,4 GiB), contados el 2026-11-20 en el dispositivo «meta», sin reservar memoria.
BYTES_POR_PARAMETRO_ENTRENANDO = 4 * BYTES_FLOAT32
#: Redes cuyo constructor no respeta el dispositivo «meta» y reserva sus pesos de verdad al contarlos: NBEATSx, con un
#: horizonte de un año, reservó unos 24 GiB de RAM (2026-11-20). Su memoria la dice el reintento de RF-25.
SIN_CUENTA_DE_PARAMETROS = ('nbeatsx',)
GIB = 1024 ** 3


class MemoriaGPUInsuficiente(RuntimeError):
    """Una red que no cabe en la GPU ni con una serie por lote (031:RF-25), con lo que pidió y lo que había.

    No es ``ValueError``: la competición toma un ``ValueError`` por un origen sin historia y seguiría en silencio."""

    def __init__(self, mensaje: str, detalle: Mapping[str, Any]):
        super().__init__(mensaje)
        self.detalle = dict(detalle)


def bytes_ventanas_entrenamiento(series_por_lote: int, largo_maximo: int, contexto: int, horizonte: int, canales: int,
                                 paso: int = PASO_VENTANAS) -> int:
    """Lo que neuralforecast 3.3 copia en la GPU al entrenar un lote de series (031:RF-24).

    ``_create_windows`` rellena cada serie con el horizonte a la derecha, la corta en ventanas de contexto + horizonte cada
    ``paso`` registros (``unfold``) y las aplana con ``permute`` + ``flatten``, que copia TODAS las ventanas de las series del
    lote antes de sortear las ``windows_batch_size`` del paso. Las series del lote van rellenas a la más larga. Con un
    horizonte de un año a 15 minutos cada ventana tiene unos 40 000 registros: por eso la petición crece con el horizonte y
    con la historia de cada origen, no con los pasos de entrenamiento. Medido el 2026-11-20 en la corrida del PIDE: 32 series
    × 245 ventanas × (2688 + 38016) × 8 canales × 4 B = 10 211 819 520 B, que el asignador redondea a 2 MiB y da los
    10 213 130 240 B («9,51 GiB») del registro; la emisión de las escaladas, 32 × 641 × (2688 + 35040) × 8 × 4, sus «23,06 GiB».
    """
    ventanas = max(0, (int(largo_maximo) - int(contexto)) // int(paso) + 1)
    return int(series_por_lote) * ventanas * (int(contexto) + int(horizonte)) * int(canales) * BYTES_FLOAT32


#: Hasta cuántas veces el paso de sus ventanas se espacian las de un multivariante que no cabe (089:RF-119): con el paso
#: de un día, una semana; más allá, cada origen vería demasiado pocas ventanas para aprender la forma de la semana.
VECES_PASO_MAXIMO = 7


def paso_de_ventanas_que_cabe(series: int, largo_maximo: int, contexto: int, horizonte: int, canales: int, paso: int,
                              disponible: int, tope: int) -> int | None:
    """El menor múltiplo de ``paso`` hasta ``tope`` con el que las ventanas de las ``series`` caben en ``disponible``
    bytes, o ``None`` si ni con ``tope`` caben (089:RF-119). Un multivariante no parte su lote de series."""
    k = 2
    while paso * k <= tope:
        if bytes_ventanas_entrenamiento(series, largo_maximo, contexto, horizonte, canales, paso * k) <= disponible:
            return paso * k
        k += 1
    return None


def memoria_gpu_libre() -> int | None:
    """Bytes libres en la GPU ahora mismo, medidos por CUDA; ``None`` sin CUDA (031:RF-24)."""
    import torch

    if not torch.cuda.is_available():
        return None
    libre, _total = torch.cuda.mem_get_info()
    return int(libre)


def series_por_lote_que_caben(pedidas: int, bytes_por_serie: int, libre: int | None,
                              fraccion: float = FRACCION_VRAM_VENTANAS) -> int:
    """Cuántas series por lote caben en la VRAM libre medida, sin pasar de las pedidas (031:RF-24).

    Sin medida, las pedidas. Si ni una serie cabe en todo lo libre, ni se intenta: se dice con la cuenta (031:RF-25)."""
    pedidas = max(1, int(pedidas))
    if libre is None:
        return pedidas
    if bytes_por_serie > libre:
        raise MemoriaGPUInsuficiente(
            f'no cabe en la GPU: las ventanas de una sola serie piden {bytes_por_serie / GIB:.2f} GiB y hay '
            f'{libre / GIB:.2f} GiB libres', {'bytes_por_serie': int(bytes_por_serie), 'vram_libre': int(libre)})
    return max(1, min(pedidas, int(fraccion * libre // max(1, bytes_por_serie))))


def bytes_red_entrenando(nombre: str, construir: Callable[[], Any]) -> int | None:
    """Lo que ocupa la red en la GPU al entrenar, con sus gradientes y Adam, contada sin reservar memoria (031:RF-24).

    La red se construye en el dispositivo «meta» de torch, que no guarda ningún peso; ``None`` si la red no se deja contar así.
    """
    if nombre in SIN_CUENTA_DE_PARAMETROS:
        return None
    import torch

    with torch.device('meta'):
        red = construir()
    parametros = getattr(red, 'parameters', None)
    if parametros is None:
        return None
    return int(sum(p.numel() for p in parametros())) * BYTES_POR_PARAMETRO_ENTRENANDO


def es_falta_de_memoria_gpu(exc: BaseException) -> bool:
    """``torch.cuda.OutOfMemoryError`` o el mismo fallo envuelto por Lightning, sin importar torch para saberlo."""
    return type(exc).__name__ == 'OutOfMemoryError' or 'out of memory' in str(exc).lower()


class ModeloRed:
    """Una red de neuralforecast, global para los objetivos de una clase y magnitud, solo en CUDA (089:RF-56, RF-62)."""

    requiere_gpu = True
    MULTIVARIANTES = ('itransformer', 'tsmixerx')

    def __init__(self, nombre: str, *, pasos: int = 1500, lote: int = 64, semilla: int = 0, contexto_dias: int = 28,
                 resolucion: str = 'auto', contexto_diario_dias: int = CONTEXTO_DIARIO_DIAS, **ajustes):
        from .digital_twin.oraculo import dispositivo

        dispositivo()                                   # sin CUDA, SinGPU antes de cargar nada (046:RF-15)
        resolucion_de_horizonte(0, resolucion)          # 031:RF-27: una resolución desconocida se dice al crearla, no al entrenar
        self.nombre, self.pasos, self.lote, self.semilla = nombre, pasos, min(lote, LOTE_MAXIMO.get(nombre, lote)), semilla
        self.contexto_dias, self.ajustes = contexto_dias, ajustes
        self.resolucion, self.contexto_diario_dias = resolucion, int(contexto_diario_dias)
        self.resolucion_usada = '15min'
        self.contexto_pasos = contexto_dias * 96
        self.nf = None
        self.memoria: dict[str, Any] = {}

    def ajustar(self, objetivos, hasta, horizonte, exogenas, semilla):
        from neuralforecast import NeuralForecast, models
        from neuralforecast.losses.pytorch import MAE

        from .digital_twin.adaptador_neuralforecast import CLASE, CON_CALENDARIO, argumentos_modelo

        # 031:RF-27: con el horizonte del PIDE las redes no caben a 15 minutos ni con una serie (TiDE 22,7 GiB, PatchTST 24,4,
        # N-HiTS 4,4 solo la red, 2026-11-20): por encima de HORIZONTE_CORTO_DIAS aprenden la serie diaria del objetivo y la forma
        # de 15 minutos se reconstruye con su perfil (RF-28). Hasta ahí, todo como en la 089.
        horizonte_15min = int(horizonte)
        self.resolucion_usada = resolucion = resolucion_de_horizonte(horizonte_15min, self.resolucion)
        if resolucion == 'diaria':
            tabla = tabla_diaria(objetivos, hasta, exogenas)
            dias_historia = int(tabla.groupby('unique_id', sort=False).size().max())
            if dias_historia < HISTORIA_MINIMA_DIAS:
                raise ValueError(f'la historia más larga tiene {dias_historia} días; la serie diaria pide {HISTORIA_MINIMA_DIAS}')
            horizonte = len(dias_del_futuro(hasta, horizonte_15min))
            # 031:RF-30: un año de contexto para todas las redes del PIDE, también con menos historia (relleno abajo).
            contexto = self.contexto_diario_dias
            covariables, paso = COVARIABLES_DIARIAS, PASO_VENTANAS_DIARIAS
        else:
            tabla = tabla_de_entrenamiento(objetivos, hasta, exogenas)
            contexto, covariables, paso = self.contexto_dias * 96, COVARIABLES_ML, PASO_VENTANAS
        unidad = 'días' if resolucion == 'diaria' else 'registros de 15 minutos'
        kw = argumentos_modelo(self.nombre, horizonte=horizonte, contexto_pasos=contexto, semilla=semilla, pasos=self.pasos,
                               lote=self.lote, covariables=covariables)
        if resolucion == 'diaria':
            # 031:RF-30: el PIDE pide que las redes vean el año entero (364 días). En la 031 T5 (2026-11-22) ninguna red
            # emitió: «requires at least 364 training timestamp(s) … the shortest series has only 100». Las series cortas
            # (clientes que entraron hace poco) se rellenan por el principio y la máscara de disponibles las deja fuera de
            # la pérdida, así que el contexto sigue siendo de un año para todas y ninguna queda fuera.
            kw['start_padding_enabled'] = True
        multivariante = self.nombre in self.MULTIVARIANTES
        if multivariante:
            kw['n_series'] = int(tabla['unique_id'].nunique())
        # 089:RF-91: la librería copia en la GPU todas las ventanas de cada serie del lote. Con una por registro, 28 días de
        # contexto y 28 de horizonte, N-HiTS pidió 285 GiB en la cabecera (2026-11-12); con una por día caben en 8 GB.
        kw['step_size'] = paso
        if self.nombre in SIN_ESCALADO:
            # 089:RF-93: iTransformer ve las 87 series a la vez y el escalado robusto de las que aún no empiezan, sin datos en la
            # ventana, dio «Loss is NaN» en la cabecera (2026-11-12). El resto ya está dividido por la escala de su objetivo.
            kw['scaler_type'] = 'identity'
        kw.update(self.ajustes)
        self.con_calendario = self.nombre in CON_CALENDARIO
        if not self.con_calendario:
            tabla = tabla[['unique_id', 'ds', 'y', 'available_mask']]
        self.columna = CLASE[self.nombre]
        self.contexto_pasos = int(kw['input_size'])
        # 031:RF-24: con el horizonte del PIDE (un año a 15 minutos) cada ventana tiene ~40 000 registros y 32 series por lote
        # pidieron 9,51 GiB en una tarjeta de 8 (2026-11-20). El lote de series sale de la VRAM libre medida; las ventanas que
        # ve cada paso de entrenamiento (``windows_batch_size``) y los pasos no cambian.
        largos = tabla.groupby('unique_id', sort=False).size()
        canales = len(tabla.columns) - 2
        # 031:RF-30: con el relleno inicial la librería antepone ``input_size`` registros a cada serie: cuentan en las ventanas.
        relleno = self.contexto_pasos if kw.get('start_padding_enabled') else 0
        largos = largos + relleno
        por_serie = bytes_ventanas_entrenamiento(1, int(largos.max()), self.contexto_pasos, horizonte, canales, int(kw['step_size']))
        _liberar_gpu()
        libre = memoria_gpu_libre()
        pedidas = len(largos) if multivariante else min(int(kw['batch_size']), len(largos))
        clase = getattr(models, CLASE[self.nombre])
        red = bytes_red_entrenando(self.nombre, lambda: clase(loss=MAE(), **kw))
        base = {'red': self.nombre, 'series': len(largos), 'series_por_lote_pedidas': pedidas, 'bytes_por_serie': por_serie,
                'bytes_red_entrenando': red, 'vram_libre': libre, 'contexto': self.contexto_pasos, 'horizonte': int(horizonte),
                'canales': canales, 'ventanas_por_paso': int(kw['windows_batch_size']), 'reintentos': 0,
                # 089:RF-132: el paso con que entrenó, también cuando no hizo falta espaciarlo (RF-119).
                'paso_ventanas': int(kw['step_size']),
                # 031:RF-29: la resolución, el contexto y el horizonte en su unidad y los parámetros de la red, para comparar
                # las redes en la evaluación.
                'resolucion': resolucion, 'unidad': unidad, 'horizonte_15min': horizonte_15min,
                'parametros': None if red is None else red // BYTES_POR_PARAMETRO_ENTRENANDO}
        try:
            if libre is not None and red is not None and red >= libre:
                # 031:RF-25: la red sola, con sus gradientes y Adam, no cabe: ni se intenta, ni se deja que el controlador
                # la pase a la memoria compartida del sistema (lenta, y la RAM del proceso subía a 7 GiB).
                raise MemoriaGPUInsuficiente(f'no cabe en la GPU: la red sola pide {red / GIB:.2f} GiB para entrenar '
                                             f'({red // BYTES_POR_PARAMETRO_ENTRENANDO / 1e6:.1f} M de parámetros con sus '
                                             f'gradientes y Adam) y hay {libre / GIB:.2f} GiB libres', base)
            para_ventanas = None if libre is None else libre - (red or 0)
            if multivariante:
                # Un multivariante ve todas las series a la vez: su lote no se parte (046:RF-26).
                lote = pedidas
                if para_ventanas is not None and por_serie * lote > para_ventanas:
                    # 089:RF-119: iTransformer, con las 84 series de la cabecera, pidió 6,69 GiB y quedaban 6,68 (089 T7,
                    # 2026-11-23): sus series no se pueden partir, así que se espacian las ventanas (el doble, el triple…
                    # del paso, hasta una semana) y se entrena con menos ventanas antes de dejar la red sin medir.
                    otro = paso_de_ventanas_que_cabe(lote, int(largos.max()), self.contexto_pasos, horizonte, canales,
                                                     int(kw['step_size']), para_ventanas,
                                                     tope=int(kw['step_size']) * VECES_PASO_MAXIMO)
                    if otro is not None:
                        base.update(paso_ventanas_original=int(kw['step_size']), paso_ventanas=otro)
                        kw['step_size'] = otro
                        por_serie = bytes_ventanas_entrenamiento(1, int(largos.max()), self.contexto_pasos, horizonte,
                                                                 canales, otro)
                        base['bytes_por_serie'] = por_serie
                if para_ventanas is not None and por_serie * lote > para_ventanas:
                    raise MemoriaGPUInsuficiente(f'no cabe en la GPU: las ventanas de las {lote} series juntas piden '
                                                 f'{por_serie * lote / GIB:.2f} GiB y quedan {para_ventanas / GIB:.2f} GiB '
                                                 'libres después de la red', base)
            else:
                lote = series_por_lote_que_caben(pedidas, por_serie, para_ventanas)
        except MemoriaGPUInsuficiente as exc:
            self.memoria = {**base, **exc.detalle, 'series_por_lote': 0}
            raise MemoriaGPUInsuficiente(f'{self.nombre}: {exc}; contexto {self.contexto_pasos} y horizonte {horizonte} '
                                         f'{unidad}', self.memoria) from None
        self.memoria = {**base, 'series_por_lote': lote}
        while True:
            if not multivariante:
                kw['batch_size'] = lote
            self.nf = NeuralForecast(models=[clase(loss=MAE(), **kw)], freq=FRECUENCIA[resolucion], local_scaler_type=None)
            fallo = None
            try:
                self.nf.fit(df=tabla)
            except Exception as exc:  # noqa: BLE001 - Lightning envuelve la falta de memoria de CUDA en errores propios
                if not es_falta_de_memoria_gpu(exc):
                    raise
                fallo = f'{type(exc).__name__}: {str(exc)[:160]}'
            if fallo is None:
                break
            # 031:RF-25: fuera del except, para que su traceback no retenga los tensores; se libera y se reintenta con la
            # mitad de series por lote. Con una sola y sin caber, se dice con la cuenta: nunca un «no disponible» mudo.
            self.nf = None
            _liberar_gpu()
            if multivariante or lote == 1:
                self.memoria.update(series_por_lote=0, fallo=fallo)
                cuantas = 'una serie' if lote == 1 else f'las {lote} series'
                raise MemoriaGPUInsuficiente(
                    f'{self.nombre}: no cabe en la GPU ni con {cuantas} por lote (las ventanas piden '
                    f'{por_serie * lote / GIB:.2f} GiB; había {(libre or 0) / GIB:.2f} GiB libres; contexto '
                    f'{self.contexto_pasos} y horizonte {horizonte} {unidad}): {fallo}', self.memoria)
            lote = max(1, lote // 2)
            self.memoria.update(series_por_lote=lote, reintentos=self.memoria['reintentos'] + 1, fallo=fallo)
        del tabla
        _liberar_gpu()

    def predecir_todos(self, objetivos, hasta, horizonte, exogenas):
        if self.resolucion_usada == 'diaria':
            return self._predecir_diaria(objetivos, hasta, horizonte, exogenas)
        import pandas as pd

        # 031:RF-26: la predicción solo mira el último contexto de cada serie (la ventana de ``input_size`` + horizonte):
        # rehacer la tabla entera con toda la historia doblaba la memoria del proceso (7,7 GiB en la corrida del 2026-11-20).
        tabla = tabla_de_entrenamiento(objetivos, hasta, exogenas, ultimos=self.contexto_pasos)
        futuro = _malla(hasta, hasta + np.timedelta64(horizonte * 15, 'm'))
        cov = _covariables(futuro, exogenas, hasta).astype(np.float32)
        partes = []
        for nombre in tabla['unique_id'].unique():
            d = pd.DataFrame(cov, columns=list(COVARIABLES_ML))
            d.insert(0, 'ds', futuro)
            d.insert(0, 'unique_id', nombre)
            partes.append(d)
        kw = {'futr_df': pd.concat(partes, ignore_index=True)} if self.con_calendario else {}
        del partes
        salida = self._predecir_red(tabla, kw, horizonte)
        return _deshacer_resto(objetivos, {n: g.sort_values('ds')[self.columna].to_numpy(dtype=float) for n, g in salida.groupby('unique_id')},
                               hasta, futuro, exogenas)

    def _predecir_red(self, tabla, kw, horizonte):
        if not self.con_calendario:
            tabla = tabla[['unique_id', 'ds', 'y', 'available_mask']]
        try:
            salida = self.nf.predict(df=tabla, **kw)
        except Exception as exc:  # noqa: BLE001 - igual que al ajustar
            if not es_falta_de_memoria_gpu(exc):
                raise
            raise MemoriaGPUInsuficiente(f'{self.nombre}: no cabe en la GPU al predecir {len(tabla["unique_id"].unique())} series '
                                         f'con horizonte {horizonte}: {type(exc).__name__}: {str(exc)[:160]}',
                                         {**self.memoria, 'fase': 'prediccion'}) from None
        return salida.reset_index() if 'unique_id' not in salida.columns else salida

    def _predecir_diaria(self, objetivos, hasta, horizonte, exogenas):
        """031:RF-27, RF-28: la red predice la media y la máxima de cada día del horizonte, y la curva de 15 minutos sale del
        perfil anclado de cada objetivo con esa media y esa máxima en cada día."""
        import pandas as pd

        tabla = tabla_diaria(objetivos, hasta, exogenas, ultimos=self.contexto_pasos)
        futuro = _malla(hasta, hasta + np.timedelta64(int(horizonte) * 15, 'm'))
        dias = dias_del_futuro(hasta, horizonte)
        cov = _covariables_diarias(futuro, exogenas, hasta).astype(np.float32)
        partes = []
        for nombre in tabla['unique_id'].unique():
            d = pd.DataFrame(cov, columns=list(COVARIABLES_DIARIAS))
            d.insert(0, 'ds', dias.astype('datetime64[ns]'))
            d.insert(0, 'unique_id', nombre)
            partes.append(d)
        kw = {'futr_df': pd.concat(partes, ignore_index=True)} if self.con_calendario else {}
        del partes
        salida = self._predecir_red(tabla, kw, len(dias))
        restos = {n: g.sort_values('ds')[self.columna].to_numpy(dtype=float) for n, g in salida.groupby('unique_id')}
        curvas = {}
        for o in objetivos:
            if o.nombre not in restos or o.nombre + SUFIJO_MAXIMA not in restos:
                continue
            datos = _resto_y_perfil(o, hasta, exogenas)
            if datos is None:
                continue
            _malla_o, _r, escala, t, y, _perfil = datos
            perfil = _anclado(t, y, futuro, exogenas)
            curvas[o.nombre] = reconstruir_15min(perfil, futuro, restos[o.nombre], restos[o.nombre + SUFIJO_MAXIMA], escala)
        return curvas

    def liberar(self) -> None:
        """031:RF-24: entre un origen y el siguiente, la red y su caché salen de la GPU antes de medir lo libre otra vez."""
        self.nf = None
        _liberar_gpu()


def _deshacer_resto(objetivos, restos: Mapping[str, np.ndarray], hasta, futuro, exogenas) -> dict[str, np.ndarray]:
    salida = {}
    for o in objetivos:
        if o.nombre not in restos:
            continue
        _malla_o, _r, escala, t, y = _resto_normalizado(o, hasta, exogenas)
        salida[o.nombre] = _anclado(t, y, futuro, exogenas) + restos[o.nombre] * escala
    return salida


def _lote_gru(datos, rng, contexto: int, horizonte: int, lote: int):
    """Un lote de la GRU: ``x`` (contexto con covariables, los huecos a cero), ``y`` (el resto del horizonte, los huecos
    a cero) y ``mascara`` (True donde el objetivo es un dato medido). Las mismas extracciones de ``rng`` que antes.

    089:RF-115 (C10 del diagnóstico del 18-11, H17): antes la serie entera pasaba por ``nan_to_num`` y un objetivo
    ausente entraba en la pérdida como un cero medido; con la máscara, no cuenta."""
    x, y, m = [], [], []
    for _i in range(lote):
        r, c = datos[int(rng.integers(len(datos)))]
        e = int(rng.integers(contexto, len(r) - horizonte))
        x.append(np.c_[np.nan_to_num(r[e - contexto:e]), c[e - contexto:e]])
        objetivo = np.asarray(r[e:e + horizonte], dtype=float)
        m.append(~np.isnan(objetivo))
        y.append(np.nan_to_num(objetivo))
    return np.array(x), np.array(y), np.array(m)


class ModeloGRU:
    """La GRU como referencia neuronal: un resto por paso del horizonte, en CUDA (089:RF-56, RF-62)."""

    requiere_gpu = True

    def __init__(self, nombre: str = 'gru', *, pasos: int = 1500, lote: int = 64, semilla: int = 0, contexto_dias: int = 7, **_a):
        import torch

        from .digital_twin.oraculo import dispositivo

        self.torch, self.disp = torch, dispositivo()
        self.pasos, self.lote, self.semilla, self.contexto = pasos, lote, semilla, contexto_dias * 96

    def _red(self, horizonte):
        torch = self.torch

        class Red(torch.nn.Module):
            def __init__(self):
                super().__init__()
                self.gru = torch.nn.GRU(1 + len(COVARIABLES_ML), 128, num_layers=2, batch_first=True)
                self.salida = torch.nn.Linear(128, horizonte)

            def forward(self, x):
                return self.salida(self.gru(x)[0][:, -1, :])

        return Red().to(self.disp)

    def ajustar(self, objetivos, hasta, horizonte, exogenas, semilla):
        torch = self.torch
        torch.manual_seed(semilla)
        rng = np.random.default_rng(semilla)
        # 089:RF-115 (C10 del diagnóstico del 18-11, H17): la serie se guarda con sus huecos; el lote los pone a cero
        # solo en la entrada y los enmascara en el objetivo, para que un hueco no entre en la pérdida como un dato.
        datos = [(np.asarray(d[1], dtype=float), _covariables(d[0], exogenas, hasta)) for o in objetivos
                 if (d := _resto_normalizado(o, hasta, exogenas)) is not None and len(d[0]) > self.contexto + horizonte]
        if not datos:
            raise ValueError('ninguna serie llega al contexto más el horizonte')
        self.red = self._red(horizonte)
        optim = torch.optim.Adam(self.red.parameters(), lr=1e-3)
        for _ in range(self.pasos):
            x, y, mascara = _lote_gru(datos, rng, self.contexto, horizonte, self.lote)
            if not mascara.any():
                continue                                   # un lote sin ningún objetivo medido no enseña nada
            optim.zero_grad()
            valida = torch.tensor(mascara, dtype=torch.float32, device=self.disp)
            error = self.red(torch.tensor(x, dtype=torch.float32, device=self.disp)) - torch.tensor(y, dtype=torch.float32, device=self.disp)
            ((error.abs() * valida).sum() / valida.sum()).backward()
            optim.step()

    def predecir_todos(self, objetivos, hasta, horizonte, exogenas):
        torch = self.torch
        futuro = _malla(hasta, hasta + np.timedelta64(horizonte * 15, 'm'))
        restos = {}
        self.red.eval()
        with torch.no_grad():
            for o in objetivos:
                d = _resto_normalizado(o, hasta, exogenas)
                if d is None or len(d[0]) < self.contexto:
                    continue
                x = np.c_[np.nan_to_num(d[1][-self.contexto:]), _covariables(d[0][-self.contexto:], exogenas, hasta)]
                restos[o.nombre] = self.red(torch.tensor(x[None], dtype=torch.float32, device=self.disp)).cpu().numpy()[0]
        return _deshacer_resto(objetivos, restos, hasta, futuro, exogenas)


class ModeloLGBM:
    """LightGBM directo: el resto de cada instante futuro con lo conocido al emitir, en CPU (089:RF-56, RF-57).

    Directo y no recursivo: un proyecto anterior midió que la recursión a 15 minutos pierde el nivel en pocos días.
    """

    requiere_gpu = False
    MAX_FILAS = 3_000_000

    def __init__(self, nombre: str = 'lightgbm', *, pasos: int = 1500, semilla: int = 0, hojas: int = 127, aprendizaje: float = .03,
                 gpu: bool = False, **_a):
        self.pasos, self.semilla, self.hojas, self.aprendizaje = pasos, semilla, hojas, aprendizaje
        # 089:RF-130: el 2026-11-30, en Colab, LightGBM tardaba 500 s por origen con los clientes en los 12 núcleos mientras la
        # A100 esperaba. La rueda de Linux de LightGBM 4.6 trae el aprendiz de GPU por OpenCL; sin él, vuelve a la CPU.
        self.gpu, self.dispositivo, self.motivo_cpu = bool(gpu), 'cpu', None

    @staticmethod
    def _filas(resto, cov, e, pasos, escala):
        """Una fila por horizonte: nivel reciente, el mismo instante de la última semana observada y lo conocido del futuro."""
        reciente = resto[e - 96:e]
        semana = resto[e - 672:e]
        media_dia = np.nanmean(reciente) if np.isfinite(reciente).any() else 0.0
        media_semana = np.nanmean(semana) if np.isfinite(semana).any() else 0.0
        anterior = e + pasos - 1 - 672 * np.ceil(pasos / 672).astype(int)
        vista = np.where(anterior >= 0, resto[np.maximum(anterior, 0)], np.nan)
        return np.c_[np.full(len(pasos), media_dia), np.full(len(pasos), media_semana), vista, np.log1p(pasos),
                     np.full(len(pasos), math.log1p(escala)), cov[e + pasos - 1]]

    def ajustar(self, objetivos, hasta, horizonte, exogenas, semilla):
        import lightgbm as lgb

        rng = np.random.default_rng(semilla)
        x, y = [], []
        filas = 0
        for o in objetivos:
            d = _resto_normalizado(o, hasta, exogenas)
            if d is None or len(d[0]) < 672 + 96 + 1:
                continue
            malla, resto, escala, _t, _y = d
            cov = _covariables(malla, exogenas, hasta)
            for e in range(672, len(malla) - 1, 96):
                maximo = min(horizonte, len(malla) - e)
                pasos = np.sort(rng.integers(1, maximo + 1, size=min(48, maximo)))
                objetivo = resto[e + pasos - 1]
                ok = np.isfinite(objetivo)
                if ok.any():
                    x.append(self._filas(resto, cov, e, pasos[ok], escala))
                    y.append(objetivo[ok])
                    filas += int(ok.sum())
        if not filas:
            raise ValueError('ninguna serie con historia para LightGBM')
        xa, ya = np.vstack(x), np.concatenate(y)
        if filas > self.MAX_FILAS:
            elegidas = rng.choice(filas, self.MAX_FILAS, replace=False)
            xa, ya = xa[elegidas], ya[elegidas]
        base = {'objective': 'l1', 'learning_rate': self.aprendizaje, 'num_leaves': self.hojas, 'seed': semilla,
                'feature_fraction': .9, 'bagging_fraction': .8, 'bagging_freq': 1, 'verbosity': -1, 'deterministic': True}
        if self.gpu:
            try:
                self.modelo = lgb.train({**base, 'device_type': 'gpu'}, lgb.Dataset(xa, ya), num_boost_round=self.pasos)
                self.dispositivo = 'gpu'
                return
            except lgb.basic.LightGBMError as exc:     # sin OpenCL o sin el aprendiz de GPU en esta rueda
                self.motivo_cpu = f'{exc}'[:300]
                print(f'lightgbm: sin GPU ({self.motivo_cpu}); entrena en la CPU', flush=True)
        self.modelo = lgb.train({**base, 'force_col_wise': True}, lgb.Dataset(xa, ya), num_boost_round=self.pasos)

    def predecir_todos(self, objetivos, hasta, horizonte, exogenas):
        futuro = _malla(hasta, hasta + np.timedelta64(horizonte * 15, 'm'))
        restos = {}
        for o in objetivos:
            d = _resto_normalizado(o, hasta, exogenas)
            if d is None or len(d[0]) < 672:
                continue
            malla, resto, escala, _t, _y = d
            todo = np.r_[malla, futuro]
            r = np.r_[resto, np.full(len(futuro), np.nan)]
            restos[o.nombre] = self.modelo.predict(self._filas(r, _covariables(todo, exogenas, hasta), len(malla), np.arange(1, horizonte + 1), escala))
        return _deshacer_resto(objetivos, restos, hasta, futuro, exogenas)


def pide_gpu(nombres: Iterable[str], *, lightgbm_gpu: bool = False) -> bool:
    """089:RF-134: si una competición usa la GPU: una red (RF-62) o LightGBM con ``--lightgbm-gpu`` (RF-130)."""
    nombres = set(nombres)
    return bool(nombres & set(REDES)) or (bool(lightgbm_gpu) and 'lightgbm' in nombres)


def fabrica_modelo(nombre: str, **ajustes):
    """El candidato por su nombre; PyTorch y LightGBM se cargan aquí, al pedirlo."""
    # 089:RF-130: la GPU de LightGBM solo va a LightGBM: a una red, una clave que no conoce le daría error.
    gpu_lgbm = bool(ajustes.pop('lightgbm_gpu', False)) if 'lightgbm_gpu' in ajustes else False
    if nombre == 'lightgbm':
        return ModeloLGBM(nombre, gpu=gpu_lgbm, **ajustes)
    if nombre == 'gru':
        return ModeloGRU(nombre, **ajustes)
    if nombre in REDES:
        return ModeloRed(nombre, **ajustes)
    raise ValueError(f'candidato desconocido: {nombre}')


def _resumir(medidas: Sequence[dict], etiqueta: str = 'wape') -> float:
    error, energia = sum(m['error_abs'] for m in medidas if m['n']), sum(m['energia'] for m in medidas if m['n'])
    return error / energia if energia else float('inf')


def combinar_con_perfil(modelo: Mapping, perfil: Mapping, reales: Mapping, eleccion: Sequence, tramos_dias: Sequence[int],
                        pesos: Sequence[float], paso: int = 96) -> tuple[dict, dict[str, float]] | None:
    """089:RF-129: ``peso·modelo + (1 − peso)·perfil``, con el peso de cada tramo del horizonte elegido en ``eleccion``.

    Los tramos son ``[0, d₁)``, ``[d₁, d₂)`` … y el resto, en días de ``paso`` registros. Cada peso es el de menor WAPE en
    los orígenes de elección; ante empate, el mayor, que deja más del modelo. Sin claves comunes, ``None``."""
    claves = [k for k in modelo if k in perfil]
    if not claves:
        return None
    largo = max(len(modelo[k]) for k in claves)
    cortes = [0, *[min(largo, int(d) * paso) for d in tramos_dias], largo]
    tramos = [(a, b) for a, b in zip(cortes, cortes[1:]) if b > a]
    de_eleccion = [k for k in claves if k[1] in eleccion and k in reales]
    elegidos: list[float] = []
    for a, b in tramos:
        def wape(w, a=a, b=b):
            return _resumir([medir(reales[k][a:b], w * modelo[k][a:b] + (1 - w) * perfil[k][a:b]) for k in de_eleccion])
        if not de_eleccion:
            elegidos.append(1.0)
            continue
        errores = {w: wape(w) for w in pesos}
        mejor = min(errores.values())
        # Empate (dentro del redondeo): el mayor peso, que deja más del modelo.
        elegidos.append(max(w for w, e in errores.items() if e <= mejor * (1 + 1e-9) + 1e-15))
    salida = {}
    for k in claves:
        m, p = np.asarray(modelo[k], dtype=float), np.asarray(perfil[k], dtype=float)
        mezcla = m.copy()
        for (a, b), w in zip(tramos, elegidos):
            mezcla[a:b] = w * m[a:b] + (1 - w) * p[a:b]
        salida[k] = mezcla
    nombres = [f'{a // paso}-{b // paso}d' for a, b in tramos]
    return salida, dict(zip(nombres, elegidos))


def backtest_modelos(objetivos: Sequence[Objetivo], nombres: Sequence[str], *, horizonte_dias: int = HORIZONTE_DIAS, origenes: int = ORIGENES_MODELOS,
                     exogenas: Exogenas | None = None, semilla: int = 0, fabrica: Callable = fabrica_modelo, ajustes: Mapping | None = None,
                     log: Callable[[str], None] = lambda _m: None, pares: dict | None = None) -> dict:
    """Compite los candidatos con los perfiles en los mismos orígenes y decide con la puerta fijada (089:RF-56 a RF-67, RF-69).

    Con ``pares``, lo llena con lo ocurrido y lo pronosticado en el origen de prueba (089:RF-122), para el estudio de Colab.
    """
    h = np.timedelta64(horizonte_dias, 'D')
    pasos = horizonte_dias * 96
    ultimo = max(arreglos(o)[0][-1] for o in objetivos if len(o.curva))
    fechas = sorted(ultimo - h * k for k in range(1, origenes + 1))
    def evaluables(fecha):
        salida = []
        for o in objetivos:
            t, _y = arreglos(o)
            inicio = np.datetime64(o.fuente['inicio_base']) if o.fuente.get('inicio_base') else (t[0] if len(t) else fecha)
            if len(t) and fecha >= inicio and fecha - t[0] >= np.timedelta64(HISTORIA_MINIMA_DIAS, 'D') and t[-1] > fecha:
                salida.append(o)
        return salida
    fechas = [f for f in fechas if evaluables(f)]
    if len(fechas) < 2:
        return {'status': 'HISTORIA_INSUFICIENTE', 'ganador': None, 'motivo': 'no hay dos orígenes con objetivos evaluables; queda el perfil',
                'modelos': {}, 'perfiles': {}, 'origenes': []}
    predicciones: dict[str, dict] = {}
    tiempos: dict[str, dict] = {}
    estados: dict[str, dict] = {n: {'status': 'EVALUADO'} for n in nombres}
    reales = {}
    for f in fechas:
        for o in evaluables(f):
            t, y = arreglos(o)
            futuro = _malla(f, f + h)
            ventana = (t > f) & (t <= f + h)
            r = np.full(len(futuro), np.nan)
            r[np.searchsorted(futuro, t[ventana])] = y[ventana]
            reales[(o.nombre, f)] = r
            antes = t <= f
            if f == fechas[-1]:                       # 089:RF-123: el ingenuo solo se mide en la prueba
                predicciones.setdefault(INGENUO, {})[(o.nombre, f)] = ingenuo_estacional(t[antes], y[antes], futuro)
            for m in METODOS:
                inicio_m = time.perf_counter()
                predicciones.setdefault(m, {})[(o.nombre, f)] = predecir(m, t[antes], y[antes], futuro, exogenas)
                tiempos.setdefault(m, {'ajuste_s': [], 'prediccion_s': [], 'objetivos': []})
                tiempos[m].setdefault('_acumulado', {}).setdefault(f, 0.0)
                tiempos[m]['_acumulado'][f] += time.perf_counter() - inicio_m
    for m in METODOS:
        for f, s in tiempos.get(m, {}).pop('_acumulado', {}).items():
            tiempos[m]['prediccion_s'].append(s)
            tiempos[m]['objetivos'].append(len(evaluables(f)))
    registro_ajuste: dict[str, list[dict]] = {}
    for nombre in nombres:
        tiempos[nombre] = {'ajuste_s': [], 'prediccion_s': [], 'objetivos': []}
        try:
            for f in fechas:
                objs = evaluables(f)
                modelo = fabrica(nombre, semilla=semilla, **dict(ajustes or {}))
                # 089:RF-121: cuánto tarda en aprender y cuánto en pronosticar ya entrenado, por origen.
                inicio_m = time.perf_counter()
                try:
                    modelo.ajustar(objs, f, pasos, exogenas, semilla)
                finally:
                    # 089:RF-132: lo que el ajuste devolvió para el registro (paso de ventanas, series por lote, VRAM),
                    # también si falló: la 089 T7 dejó a iTransformer sin medir y el informe no decía con qué paso.
                    anotado = getattr(modelo, 'memoria', None)
                    if anotado:
                        registro_ajuste.setdefault(nombre, []).append({'origen': str(f)[:19], **dict(anotado)})
                ajuste = time.perf_counter() - inicio_m
                inicio_m = time.perf_counter()
                salida_m = modelo.predecir_todos(objs, f, pasos, exogenas)
                prediccion = time.perf_counter() - inicio_m
                tiempos[nombre]['ajuste_s'].append(ajuste)
                tiempos[nombre]['prediccion_s'].append(prediccion)
                tiempos[nombre]['objetivos'].append(len(objs))
                for k, v in salida_m.items():
                    predicciones.setdefault(nombre, {})[(k, f)] = v
                del salida_m
                log(f'{nombre}: origen {str(f)[:10]} listo (aprende {ajuste:.0f} s, pronostica {prediccion:.1f} s)')
                del modelo
        except Exception as exc:  # noqa: BLE001 - la librería lanza Exception a secas, y un modelo roto no se lleva a los demás (089:RF-61)
            estados[nombre] = {'status': 'ERROR_ENTORNO', 'motivo': f'{type(exc).__name__}: {exc}'[:500]}
            predicciones.pop(nombre, None)
            log(f'{nombre}: {exc}')
        _liberar_gpu()
    eleccion, prueba = fechas[:-1], fechas[-1]
    def medidas(metodo, grupo):
        return [medir(reales[k], p) for k, p in predicciones[metodo].items() if k[1] in grupo and k in reales]
    def wape_seleccion(metodo):
        return _resumir(medidas(metodo, eleccion))
    disponibles = [n for n in nombres if n in predicciones]
    # 089:RF-69: el conjunto se arma con lo elegido en los orígenes de elección, y prueba como los demás.
    if len(disponibles) >= 2:
        mejores = sorted(disponibles, key=wape_seleccion)[:3]
        claves = set.intersection(*(set(predicciones[n]) for n in mejores))
        predicciones['conjunto'] = {k: np.mean([predicciones[n][k] for n in mejores], axis=0) for k in claves}
        estados['conjunto'] = {'status': 'EVALUADO', 'miembros': mejores}
    perfil = min(METODOS, key=wape_seleccion)
    # 089:RF-129: el conjunto (o el único modelo) con el perfil elegido, con el peso de cada tramo del horizonte que da el
    # menor WAPE en los orígenes de elección; compite y pasa la puerta como los demás.
    base = 'conjunto' if 'conjunto' in predicciones else (disponibles[0] if disponibles else None)
    if base is not None and perfil in predicciones:
        combinado = combinar_con_perfil(predicciones[base], predicciones[perfil], reales, eleccion,
                                        TRAMOS_COMBINADO_DIAS, PESOS_COMBINADO)
        if combinado is not None:
            predicciones['combinado'], pesos = combinado
            estados['combinado'] = {'status': 'EVALUADO', 'miembros': [base, perfil], 'pesos_por_tramo': pesos}
    wape_perfil = _resumir(medidas(perfil, [prueba]))
    def error_maximas(metodo):
        v = [_error_de_maxima(reales[k], p) for k, p in predicciones[metodo].items() if k[1] == prueba and k in reales]
        v = [x for x in v if math.isfinite(x)]
        return float(np.median(v)) if v else float('inf')
    maxima_perfil = error_maximas(perfil)
    def por_horizonte(metodo):
        salida = {}
        for dias in sorted({1, min(7, horizonte_dias), horizonte_dias}):
            corte = dias * 96
            salida[f'{dias}d'] = _resumir([medir(reales[k][:corte], p[:corte]) for k, p in predicciones[metodo].items() if k[1] == prueba and k in reales])
        return salida
    def metricas_de(metodo, q05=None, q95=None):
        # 089:RF-120: todas las medidas en la prueba y por horizonte, con la referencia (el perfil elegido) en los mismos
        # instantes, para que la mejora se mida sobre lo mismo.
        claves = [k for k in predicciones[metodo] if k[1] == prueba and k in reales and k in predicciones[perfil]]
        salida = {}
        for dias in sorted({1, min(7, horizonte_dias), horizonte_dias}):
            corte = dias * 96
            salida[f'{dias}d'] = metricas_completas(
                [(reales[k][:corte], predicciones[metodo][k][:corte]) for k in claves], q05=q05, q95=q95,
                referencia=[(reales[k][:corte], predicciones[perfil][k][:corte]) for k in claves])
        return salida
    def resumen_de_tiempos(metodo):
        # 089:RF-121: por origen y su mediana; el pronóstico también por objetivo, que es lo que escala con la red.
        t = tiempos.get(metodo) or {}
        ajuste, prediccion, cuantos = t.get('ajuste_s') or [], t.get('prediccion_s') or [], t.get('objetivos') or []
        return {'ajuste_s_por_origen': [round(x, 3) for x in ajuste], 'prediccion_s_por_origen': [round(x, 3) for x in prediccion],
                'ajuste_s_mediana': float(np.median(ajuste)) if ajuste else None,
                'prediccion_s_mediana': float(np.median(prediccion)) if prediccion else None,
                'prediccion_s_por_objetivo': (float(np.median([s / n for s, n in zip(prediccion, cuantos) if n]))
                                              if any(cuantos) else None),
                'objetivos_por_origen': list(cuantos)}
    for nombre, estado in estados.items():
        if estado['status'] != 'EVALUADO':
            if nombre in tiempos:
                estado['tiempos'] = resumen_de_tiempos(nombre)
            continue
        errores = np.concatenate([reales[k][np.isfinite(reales[k])] - p[np.isfinite(reales[k])] for k, p in predicciones[nombre].items()
                                  if k[1] in eleccion and k in reales] or [np.zeros(1)])
        q05, q95 = (float(np.quantile(errores, q)) for q in (.05, .95))
        dentro, total = 0, 0
        for k, p in predicciones[nombre].items():
            if k[1] == prueba and k in reales:
                ok = np.isfinite(reales[k])
                dentro += int(((reales[k][ok] >= p[ok] + q05) & (reales[k][ok] <= p[ok] + q95)).sum())
                total += int(ok.sum())
        wape = _resumir(medidas(nombre, [prueba]))
        cobertura = dentro / total if total else 0.0
        puerta = {'wape': wape <= wape_perfil * (1 - PUERTA['mejora_wape']), 'maxima': error_maximas(nombre) <= maxima_perfil,
                  'cobertura': PUERTA['cobertura'][0] <= cobertura <= PUERTA['cobertura'][1]}
        estado.update(wape_prueba=wape, wape_eleccion=wape_seleccion(nombre), error_maxima=error_maximas(nombre), cobertura=cobertura, puerta=puerta,
                      supera_puerta=all(puerta.values()), wape_por_horizonte=por_horizonte(nombre),
                      metricas=metricas_de(nombre, q05, q95), tiempos=resumen_de_tiempos(nombre))
    for nombre, filas in registro_ajuste.items():                                   # 089:RF-132
        estados[nombre]['ajuste_por_origen'] = filas
    pasan = [n for n, e in estados.items() if e.get('supera_puerta')]
    ganador = min(pasan, key=lambda n: estados[n]['wape_eleccion']) if pasan else None
    if pares is not None:                                                           # 089:RF-122
        pares.update(origen=str(prueba)[:19], reales={k[0]: v for k, v in reales.items() if k[1] == prueba},
                     modelos={m: {k[0]: v for k, v in pm.items() if k[1] == prueba} for m, pm in predicciones.items()})
    return _sin_infinitos({
        'status': 'EVALUADO', 'ganador': ganador, 'puerta_version': PUERTA['version'], 'horizonte_dias': horizonte_dias,
        'motivo': f'{ganador} supera al perfil {perfil}' if ganador else f'ningún modelo supera la puerta: queda el perfil {perfil}',
        'modelos': estados, 'origenes': [str(f)[:19] for f in fechas], 'objetivos': len(objetivos),
        'perfiles': {m: {'wape_prueba': _resumir(medidas(m, [prueba])), 'wape_eleccion': wape_seleccion(m), 'error_maxima': error_maximas(m),
                         'wape_por_horizonte': por_horizonte(m), 'metricas': metricas_de(m),
                         'tiempos': resumen_de_tiempos(m)} for m in METODOS},
        'mejor_perfil': perfil,
        # 089:RF-123: la referencia de libro, informada con las mismas medidas; no elige ni pasa puerta.
        'referencias': {INGENUO: {'wape_prueba': _resumir(medidas(INGENUO, [prueba])), 'error_maxima': error_maximas(INGENUO),
                                  'wape_por_horizonte': por_horizonte(INGENUO), 'metricas': metricas_de(INGENUO)}},
        'orientacion': _resumen_de_orientacion((o.nombre, orientacion_en_origenes(o, fechas)) for o in objetivos),
        'huellas_exogenas': huellas_de_exogenas(exogenas)})


#: 113:RF-116: los días que emite el ganador de Colab; la proyección toma la máxima del día siguiente al último dato,
#: como la emisión de un perfil (089:RF-135, ``proyeccion_anual.DIAS_DE_EMISION``).
DIAS_EMISION_GANADOR = 1


def emitir_ganador(objetivos: Sequence[Objetivo], resultado: Mapping[str, Any], *, exogenas: Exogenas | None = None,
                   semilla: int = 0, ajustes: Mapping | None = None, fabrica: Callable = fabrica_modelo,
                   dias: int = DIAS_EMISION_GANADOR) -> dict[str, Any] | None:
    """113:RF-116: la emisión del ganador de la competencia, con toda la historia, para que la proyección lo use en local.

    Un modelo de Colab vuelve sin pesos (089:RF-135) y aquí no se reentrena (113:RF-94): sin su emisión, el año base
    partía de lo medido aunque Colab hubiera aprobado una red. El ganador se ajusta con todo lo medido hasta el último
    dato y se pronostican ``dias`` días; ``conjunto`` es la media de sus miembros y ``combinado`` mezcla su base con el
    perfil con el peso de su primer tramo. Sin ganador, ``None``: queda el perfil, que la web emite en la CPU.
    """
    ganador = resultado.get('ganador')
    if not ganador:
        return None
    estados = resultado.get('modelos') or {}
    perfil = resultado.get('mejor_perfil')
    peso = 1.0
    if ganador == 'combinado':
        base, perfil = (estados.get('combinado') or {}).get('miembros') or (None, perfil)
        pesos = (estados.get('combinado') or {}).get('pesos_por_tramo') or {}
        peso = float(next(iter(pesos.values()), 1.0))
        miembros = list((estados.get('conjunto') or {}).get('miembros') or []) if base == 'conjunto' else [base]
    elif ganador == 'conjunto':
        miembros = list((estados.get('conjunto') or {}).get('miembros') or [])
    else:
        miembros = [ganador]
    if not miembros or any(not m for m in miembros):
        raise ValueError(f'el ganador {ganador} no dice sus miembros')
    vivos = [o for o in objetivos if len(o.curva)]
    if not vivos:
        return None
    hasta = max(arreglos(o)[0][-1] for o in vivos)
    pasos = int(dias) * 96
    futuro = _malla(hasta, hasta + np.timedelta64(pasos * 15, 'm'))
    caminos: dict[str, list[np.ndarray]] = {}
    for nombre in miembros:
        modelo = fabrica(nombre, semilla=semilla, **dict(ajustes or {}))
        modelo.ajustar(vivos, hasta, pasos, exogenas, semilla)
        for k, v in modelo.predecir_todos(vivos, hasta, pasos, exogenas).items():
            caminos.setdefault(k, []).append(np.asarray(v, dtype=float)[:pasos])
        del modelo
        _liberar_gpu()
    maximas: dict[str, dict[str, Any]] = {}
    for o in vivos:
        if o.nombre not in caminos:
            continue
        camino = np.mean(caminos[o.nombre], axis=0)
        if ganador == 'combinado' and perfil in METODOS:
            t, y = arreglos(o)
            camino = peso * camino + (1 - peso) * np.asarray(predecir(perfil, t, y, futuro[:len(camino)], exogenas), dtype=float)
        if np.isfinite(camino).any():
            i = int(np.nanargmax(camino))
            maximas[o.nombre] = {'valor': float(camino[i]), 'instante': str(futuro[i])[:19]}
    return {'metodo': ganador, 'miembros': miembros, 'desde': str(hasta)[:19], 'dias': int(dias), 'maximas': maximas}


#: 031:RF-3: la capa anual mide con las mismas funciones; se publican en vez de copiarlas (la guarda de capas veda lo privado).
error_de_maxima, malla, sin_infinitos = _error_de_maxima, _malla, _sin_infinitos   # arreglos ya es pública (auditoría D.2)


def _liberar_gpu() -> None:
    import gc
    import sys

    gc.collect()
    torch = sys.modules.get('torch')
    if torch is not None and torch.cuda.is_available():
        torch.cuda.empty_cache()


# --------------------------------------------------------------------------- dataset guardado
def _sha256_json(valor: Any) -> str:
    import hashlib
    import json

    return hashlib.sha256(json.dumps(valor, sort_keys=True, ensure_ascii=True, default=str).encode('utf-8')).hexdigest()


def huellas_de_exogenas(exogenas: Exogenas | None, anuales: Any = None) -> dict[str, str | None]:
    """La huella del calendario, del clima y de las series anuales con que se armó o midió el dataset (089:RF-117).

    Con la del dataset, firman lo medido: otro feriado, otra temperatura u otro registro de PBI y población dan otra
    firma. ``anuales`` es el registro de la 031 (``RegistroExogenas``, con su ``huella``); None, sin series anuales.
    """
    anual = getattr(anuales, 'huella', None) if anuales is not None else None
    if exogenas is None:
        return {'calendario': None, 'clima': None, 'anuales': anual}
    calendario = {'no_laborables': sorted(d.isoformat() for d in exogenas.no_laborables),
                  'meses': sorted((d.isoformat(), int(m)) for d, m in exogenas.meses.items()),
                  'sin_norma': sorted(d.isoformat() for d in exogenas.sin_norma)}
    clima = sorted((t.isoformat(), float(v)) for t, v in exogenas.temperatura.items())
    return {'calendario': _sha256_json(calendario), 'clima': _sha256_json(clima), 'anuales': anual}


def huella_de_objetivos(objetivos: Iterable[Objetivo]) -> str:
    """La huella de lo medido: la misma al guardar, al abrir y en la evaluación de la proyección anual (089:RF-68, 031:RF-9)."""
    import hashlib

    huella = hashlib.sha256()
    for o in sorted(objetivos, key=lambda x: x.nombre):
        t, v = arreglos(o)
        huella.update(o.nombre.encode())
        huella.update(t.astype('int64').tobytes())
        huella.update(v.tobytes())
    return huella.hexdigest()


def _perfil_de_serie(o: Objetivo) -> dict[str, Any]:
    t, v = arreglos(o)
    orden = np.argsort(t, kind='stable')
    t, v = t[orden], np.asarray(v, dtype=float)[orden]
    fila: dict[str, Any] = {'objetivo': o.nombre, 'clase': o.clase, 'magnitud': o.magnitud, 'registros': int(len(v))}
    if not len(v):
        return {**fila, 'esperados': 0, 'cobertura_pct': None}
    paso = np.timedelta64(15, 'm')
    esperados = int((t[-1] - t[0]) // paso) + 1
    difs = np.diff(t)
    huecos = difs[difs > paso]
    finitos = v[np.isfinite(v)]
    p95 = float(np.percentile(finitos, 95)) if finitos.size else None
    media = float(finitos.mean()) if finitos.size else None
    limpieza = (o.fuente or {}).get('limpieza') or {}
    return {**fila, 'inicio': str(t[0])[:19], 'fin': str(t[-1])[:19], 'dias': round(float((t[-1] - t[0]) / np.timedelta64(1, 'D')), 1),
            'esperados': esperados, 'cobertura_pct': 100.0 * len(v) / esperados,
            'nan_pct': 100.0 * float(np.mean(~np.isfinite(v))),
            'cero_pct': 100.0 * float(np.mean(finitos == 0)) if finitos.size else None,
            'negativos_pct': 100.0 * float(np.mean(finitos < 0)) if finitos.size else None,
            'huecos': int(len(huecos)), 'hueco_max_h': float(huecos.max() / np.timedelta64(1, 'h')) if len(huecos) else 0.0,
            'media': media, 'cv': float(finitos.std()) / abs(media) if media else None,
            'p95': p95, 'max': float(finitos.max()) if finitos.size else None,
            'max_sobre_p95': float(finitos.max()) / p95 if p95 else None,
            'limpieza': {k: limpieza.get(k) for k in ('cero', 'congelado', 'atipico') if k in limpieza}}


def _mediana(xs: Sequence[float | None]) -> float | None:
    xs = [x for x in xs if x is not None]
    return float(np.median(xs)) if xs else None


def perfil_del_dataset(dataset: Dataset) -> dict[str, Any]:
    """Calidad del dataset por serie y por clase: cobertura, huecos, ceros, negativos y picos (104:RF-24).

    Era un guion suelto de la revisión del 2026-11-12 (``perfil_dataset_089.py``); el dataset regenerado solo ha de
    decir lo mismo sin que nadie lo corra a mano.
    """
    series = [_perfil_de_serie(o) for o in sorted(dataset.objetivos, key=lambda x: x.nombre)]
    por_clase = []
    for (clase, magnitud) in sorted({(x['clase'], x['magnitud']) for x in series}):
        g = [x for x in series if x['clase'] == clase and x['magnitud'] == magnitud]
        por_clase.append({
            'clase': clase, 'magnitud': magnitud, 'series': len(g),
            'dias_mediana': _mediana([x.get('dias') for x in g]),
            'cobertura_mediana_pct': _mediana([x.get('cobertura_pct') for x in g]),
            'cobertura_min_pct': min((x['cobertura_pct'] for x in g if x.get('cobertura_pct') is not None), default=None),
            'series_cobertura_menor_90': sum(1 for x in g if (x.get('cobertura_pct') or 0) < 90),
            'cero_mediana_pct': _mediana([x.get('cero_pct') for x in g]),
            'series_cero_mayor_50': sum(1 for x in g if (x.get('cero_pct') or 0) > 50),
            'series_con_negativos': sum(1 for x in g if (x.get('negativos_pct') or 0) > 0),
            'huecos_mediana': _mediana([x.get('huecos') for x in g]),
            'hueco_max_h': max((x.get('hueco_max_h') or 0.0 for x in g), default=0.0),
            'series_pico_mayor_2xp95': sum(1 for x in g if (x.get('max_sobre_p95') or 0) > 2),
        })
    motivos: dict[str, int] = {}
    for a in dataset.apartados:
        motivos[str(a.get('motivo'))] = motivos.get(str(a.get('motivo')), 0) + 1
    return {'huella': dataset.huella, 'objetivos': len(series), 'registros': sum(x['registros'] for x in series),
            'libros': len(dataset.libros), 'ultimo_dato': dataset.ultimo_dato, 'avisos': list(dataset.avisos),
            'apartados': len(dataset.apartados), 'motivos_apartados': motivos, 'por_clase': por_clase, 'por_serie': series}


def guardar_dataset(dataset: Dataset, carpeta: Path | str, *, anuales: Any = None) -> str:
    """Los objetivos limpios en Parquet con su huella y las de sus exógenas: entrenar no vuelve a leer los libros (089:RF-68, RF-117)."""
    import json

    import pandas as pd

    carpeta = Path(carpeta)
    carpeta.mkdir(parents=True, exist_ok=True)
    tablas, indice = [], []
    for o in sorted(dataset.objetivos, key=lambda x: x.nombre):
        t, v = arreglos(o)
        tablas.append(pd.DataFrame({'objetivo': o.nombre, 't': t, 'v': v}))
        indice.append({'clase': o.clase, 'ident': o.ident, 'magnitud': o.magnitud, 'unidad': o.unidad, 'fuente': o.fuente})
    texto = huella_de_objetivos(dataset.objetivos)
    if tablas:
        pd.concat(tablas, ignore_index=True).to_parquet(carpeta / 'objetivos.parquet')
    dataset.huella = texto
    # 104:RF-24, RF-25: el perfil va con el dataset que describe, antes de su dataset.json.
    publicar_duradero(carpeta / 'perfil.json', json.dumps(perfil_del_dataset(dataset), ensure_ascii=False, indent=1,
                                                         default=str))                       # 001:RF-5
    # Lo último: sin este fichero, el dataset no existe.
    publicar_duradero(carpeta / 'dataset.json', json.dumps({'huella': texto, 'objetivos': indice, 'apartados': dataset.apartados,
                                                            'libros': dataset.libros, 'ultimo_dato': dataset.ultimo_dato,
                                                            'avisos': dataset.avisos,
                                                            'huellas_exogenas': huellas_de_exogenas(dataset.exogenas, anuales),
                                                            # 039:RF-56: con qué correcciones de medidor se leyó.
                                                            'huella_correcciones': huella_de_correcciones()},
                                                           ensure_ascii=False, default=str))
    return texto


def renombrar_objetivos(origen: Path | str, destino: Path | str, clase: str, renombrar, *, exogenas: Exogenas | None = None,
                        anuales: Any = None) -> dict[str, Any]:
    """113:RF-78: el dataset de ``origen`` en ``destino`` con el ``ident`` de cada objetivo de ``clase`` renombrado.

    Lo usa la preparación para Colab: el código de suministro de un cliente fijo lo identifica, y el modelo aprende de su
    curva, no de su código. La huella se recalcula con los objetivos nuevos, así ``abrir_dataset`` lo abre en Colab.
    """
    import json

    meta = json.loads((Path(origen) / 'dataset.json').read_text(encoding='utf-8'))
    dataset = abrir_dataset(origen, exogenas)
    vistos: dict[str, str] = {}
    nuevos = []
    for o in dataset.objetivos:
        ident = o.ident
        if o.clase == clase:
            ident = vistos.setdefault(o.ident, renombrar(o.ident))
        nuevos.append(Objetivo(o.clase, ident, o.magnitud, o.unidad, o.curva, o.fuente))
    if len(set(vistos.values())) != len(vistos):
        raise ValueError('dos objetivos quedaron con el mismo nombre al renombrarlos')
    dataset.objetivos = nuevos
    huella = guardar_dataset(dataset, destino, anuales=anuales)   # 089:RF-127: con las huellas de sus exógenas
    return {'huella': huella, 'renombrados': len(vistos), 'clase': clase, 'huella_origen': meta['huella']}


#: 089:RF-133: las clases cuyo ``ident`` es el código de un alimentador; el de un cliente lo lleva en su fuente.
CLASES_DE_ALIMENTADOR = ('cabecera', 'escaladas')


def seudonimos_para_colab(origen: Path | str, destino: Path | str, *, cliente: Callable[[str], str] | None = None,
                          alimentador: Callable[[str], str] | None = None, exogenas: Exogenas | None = None,
                          anuales: Any = None) -> dict[str, Any]:
    """089:RF-133, 113:RF-78: el dataset de ``origen`` en ``destino`` con un seudónimo por cliente y por alimentador.

    El alimentador es el mismo en su cabecera, en sus escaladas y en la fuente de cada cliente (``alimentador``), por su
    clave: el modelo aprende de las curvas y no de los códigos. Hasta el 2026-12-05 solo se renombraban los clientes y
    el paquete de Colab llevaba el código de cada alimentador de la distribuidora (MEJ7-NOMBRES). La huella se recalcula
    con los nombres nuevos, así ``abrir_dataset`` lo abre en Colab y la puerta local compara con este mismo dataset.
    """
    import json

    meta = json.loads((Path(origen) / 'dataset.json').read_text(encoding='utf-8'))
    dataset = abrir_dataset(origen, exogenas)
    de_cliente: dict[str, str] = {}
    de_alimentador: dict[str, str] = {}

    def seudo_alimentador(codigo: str) -> str:
        if alimentador is None or not codigo:
            return codigo
        return de_alimentador.setdefault(clave_codigo(codigo), alimentador(clave_codigo(codigo)))

    nuevos = []
    for o in dataset.objetivos:
        ident, fuente = o.ident, o.fuente
        if o.clase == 'cliente':
            if cliente is not None:
                ident = de_cliente.setdefault(o.ident, cliente(o.ident))
            if isinstance(fuente, dict) and fuente.get('alimentador'):
                fuente = {**fuente, 'alimentador': seudo_alimentador(str(fuente['alimentador']))}
        elif o.clase in CLASES_DE_ALIMENTADOR:
            ident = seudo_alimentador(o.ident)
        nuevos.append(Objetivo(o.clase, ident, o.magnitud, o.unidad, o.curva, fuente))
    for vistos in (de_cliente, de_alimentador):
        if len(set(vistos.values())) != len(vistos):
            raise ValueError('dos objetivos quedaron con el mismo seudónimo')
    dataset.objetivos = nuevos
    huella = guardar_dataset(dataset, destino, anuales=anuales)
    return {'huella': huella, 'renombrados': len(de_cliente), 'alimentadores': len(de_alimentador),
            'huella_origen': meta['huella']}


def regenerar_dataset(fuentes: Fuentes, carpeta: Path | str, *, anuales: Any = None) -> dict[str, Any]:
    """El dataset de las carpetas de siempre, guardado con su huella y su perfil, sin entrenar nada (104:RF-23).

    Lo llama la web cuando llega un mes nuevo; entrenar sigue siendo una orden del operador.
    """
    correcciones = huella_de_correcciones()                          # 039:RF-56: las de antes de leer
    dataset = armar_dataset(fuentes)
    huella = guardar_dataset(dataset, carpeta, anuales=anuales)      # 089:RF-127: la huella del registro anual también
    perfil = perfil_del_dataset(dataset)
    # 104:RF-47: cada libro apartado con su nombre y su motivo, y lo dicho de cada libro, para el aviso de la web;
    # antes solo quedaba la cuenta por motivo en «motivos_apartados», que nadie abría.
    libros_apartados = [{'libro': a['objetivo'].split(':', 1)[1], 'motivo': a['motivo']} for a in dataset.apartados
                        if str(a.get('objetivo', '')).startswith('libro:')]
    from ..aplicacion.libros_por_anio import EXTENSIONES

    avisos_de_libros = [a for a in dataset.avisos if Path(a.split(':', 1)[0]).suffix.lower() in EXTENSIONES]
    return {'huella': huella, 'objetivos': perfil['objetivos'], 'registros': perfil['registros'],
            'apartados': perfil['apartados'], 'motivos_apartados': perfil['motivos_apartados'],
            'ultimo_dato': dataset.ultimo_dato, 'por_clase': perfil['por_clase'], 'avisos': list(dataset.avisos)[:50],
            'libros_apartados': libros_apartados, 'avisos_de_libros': avisos_de_libros,
            'huella_correcciones': correcciones}


def _curvas_del_parquet(ruta: Path) -> dict[str, tuple[np.ndarray, np.ndarray]]:
    """Las curvas guardadas, por objetivo, como ``(t, v)`` en el orden en que se guardaron (031:RF-26).

    El nombre del objetivo se lee como diccionario: leído como texto, cada uno de sus decenas de millones de registros era
    un objeto de Python, y abrir el dataset de la T12 de la 089 ya ocupaba unos 5 GiB antes de entrenar (2026-11-20). Cada
    curva es un tramo de dos arreglos comunes, en vez de una copia por grupo.
    """
    import pandas as pd

    tabla = pd.read_parquet(ruta, columns=['objetivo', 't', 'v'], read_dictionary=['objetivo'])
    objetivo = tabla['objetivo'].astype('category')
    codigos, nombres = objetivo.cat.codes.to_numpy(), list(objetivo.cat.categories)
    t, v = tabla['t'].to_numpy(dtype='datetime64[ns]'), tabla['v'].to_numpy(dtype=float)
    del tabla, objetivo
    if len(codigos) > 1 and not bool(np.all(codigos[1:] >= codigos[:-1])):
        orden = np.argsort(codigos, kind='stable')     # estable: dentro de cada objetivo, el orden guardado
        codigos, t, v = codigos[orden], t[orden], v[orden]
    bordes = np.searchsorted(codigos, np.arange(len(nombres) + 1), side='left')
    return {str(nombres[k]): (t[bordes[k]:bordes[k + 1]], v[bordes[k]:bordes[k + 1]])
            for k in range(len(nombres)) if bordes[k + 1] > bordes[k]}


def abrir_dataset(carpeta: Path | str, exogenas: Exogenas | None = None) -> Dataset:
    """El dataset guardado, comprobando su huella (089:RF-68)."""
    import json

    carpeta = Path(carpeta)
    meta = json.loads((carpeta / 'dataset.json').read_text(encoding='utf-8'))
    por = _curvas_del_parquet(carpeta / 'objetivos.parquet') if (carpeta / 'objetivos.parquet').exists() else {}
    objetivos = []
    for x in meta['objetivos']:
        o = Objetivo(x['clase'], x['ident'], x['magnitud'], x['unidad'], [], x['fuente'])
        g = por.get(o.nombre)
        curva = CurvaCompacta(np.zeros(0, dtype='datetime64[ns]'), np.zeros(0)) if g is None else CurvaCompacta(*g)
        objetivos.append(Objetivo(x['clase'], x['ident'], x['magnitud'], x['unidad'], curva, x['fuente']))
    if huella_de_objetivos(objetivos) != meta['huella']:
        raise ValueError(f'{carpeta}: la huella del dataset no coincide; vuelva a armarlo')
    return Dataset(objetivos, meta['apartados'], meta['libros'], meta['ultimo_dato'], exogenas, meta['huella'], avisos=meta.get('avisos', []))

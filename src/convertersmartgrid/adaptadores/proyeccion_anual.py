"""Proyección de la demanda para todos los años del PIDE, con el mejor modelo por métricas (spec 031).

Una capa aparte de la 089: las curvas de 28 días no se extrapolan en silencio a años, y la tasa del perfil no sustituye a lo medido.
Cada candidato ve solo lo anterior a su origen y se mide contra lo ocurrido, mes a mes. Se mide por meses porque la cabecera real trae
22 meses, no años: con ellos, un año incompleto sumado contra uno entero parecía una caída de la demanda.

Solo emite ficheros; no escribe en la calibración, el «Caso base» ni DIgSILENT (RF-14).
"""
from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
import csv
from dataclasses import dataclass
from datetime import date, datetime
import hashlib
import io
import itertools
import json
import math
from pathlib import Path
import re
import statistics
from typing import Any

import numpy as np

from ..aplicacion.demanda_medida import abrir_libro, clave_codigo, filas_de_hoja, normalizar
from .digital_twin.pronostico import Objetivo
from ..aplicacion.pide import PideError, leer_json_con_huella, leer_proyeccion_anual
from .pronostico_demanda import (
    CON_TEMPERATURA,
    HISTORIA_MINIMA_DIAS,
    PUERTA,
    REDES,
    Dataset,
    Exogenas,
    Fuentes,
    MemoriaGPUInsuficiente,
    armar_dataset,
    arreglos,
    error_de_maxima,
    fabrica_modelo,
    guardar_dataset,
    huella_de_objetivos,
    huellas_de_exogenas,
    malla,
    medir,
    predecir,
    sin_infinitos,
)
from .pronostico_demanda import METODOS as METODOS_089
from .pronostico_demanda import huellas_de_exogenas, leer_exogenas
from ..aplicacion.proyeccion_mercado import METODOS as METODOS_ANUALES
from ..aplicacion.proyeccion_mercado import REFERENCIA, MercadoError, SerieMercado, comparar_metodos, leer_formato_01, perfiles_distintos
from ..aplicacion.libros_por_anio import EXTENSIONES, DemandaError
from ..dominio.runtime_paths import staging_publicacion

CLASES, MAGNITUDES = ('cliente', 'escaladas'), ('kW', 'kVAR')
#: Sin crecimiento: lo que queda de referencia si la historia no alcanza ni para comparar dos años.
REFERENCIA_SIN_DOS_ANIOS = 'sin_crecimiento'
#: Un mes con menos de la mitad de sus registros no es un mes medido: la limpieza de la 089 quita cortes y medidores congelados.
COBERTURA_MES = .5
#: Un horizonte con un solo origen es una anécdota: dos como mínimo para decir que se midió.
MIN_ORIGENES = 2
MIN_ERRORES_BANDA = 8
#: Una tasa de un alimentador real salió en 16,5 %/año (042:RF-86): por encima de este factor se avisa, no se recorta.
FACTOR_DE_AVISO = 3.0
#: Instantes más altos del alimentador en que se busca el dato de cada carga: unos diez días de máximas.
INSTANTES_DE_MAXIMA = 1000
#: 031:RF-27: las redes de neuralforecast compiten en el PIDE con la serie diaria en TODOS los orígenes y en la emisión, aunque
#: un origen tenga un solo mes de horizonte: así cada red se mide con una sola resolución y las cuatro con la misma. Lo que
#: el PIDE lee de cada mes (media y máxima, ``_agregar_curva``) sale de la curva de 15 minutos reconstruida (RF-28).
RESOLUCION_REDES = 'diaria'

#: 031:RF-4 — fijada antes de la primera medición y escrita en la evaluación antes de medir. Cambiarla exige otra versión.
REGLA = {'version': 1,
         'metrica': 'WAPE de la demanda media mensual, ponderado por energía, en los orígenes de elección',
         'mejora_minima': PUERTA['mejora_wape'], 'maxima_no_peor': True,
         'referencia': REFERENCIA, 'referencia_sin_dos_anios': REFERENCIA_SIN_DOS_ANIOS,
         'desempate': 'el menor WAPE; si ninguno pasa la puerta, gana la referencia',
         'prueba': 'el último tercio de los orígenes comunes no elige: solo informa',
         'validado': f'un año se da por validado con {MIN_ORIGENES} orígenes o más que midan sus 12 meses, en la mitad de las series',
         'cobertura_minima_mes': COBERTURA_MES, 'origenes_minimos': MIN_ORIGENES}


class ProyeccionError(ValueError):
    """Falta un dato que la proyección exige: se dice cuál, no se supone."""


# --------------------------------------------------------------------------- meses
def _mes(t) -> np.ndarray:
    return np.asarray(t, dtype='datetime64[M]').astype(int)


def _inicio(mes: int) -> np.datetime64:
    return np.datetime64(int(mes), 'M').astype('datetime64[ns]')


def _anio(mes: int) -> int:
    return 1970 + int(mes) // 12


def _calendario(mes: int) -> int:
    return int(mes) % 12 + 1


def _registros_del_mes(mes: int) -> int:
    return int((np.datetime64(int(mes) + 1, 'M') - np.datetime64(int(mes), 'M')).astype('timedelta64[D]').astype(int)) * 96


def _fin_de_mes(mes: int) -> date:
    """El último día de un mes: lo publicado hasta ese día es lo que sabía quien pronosticaba en ese origen (031:RF-20)."""
    return (np.datetime64(int(mes) + 1, 'M').astype('datetime64[D]') - np.timedelta64(1, 'D')).item()


# --------------------------------------------------------------------------- exógenas anuales: PBI y población (031:RF-19 a RF-23)
#: El método de elasticidad y su ablación. Son métodos anuales: el PBI y la población no tienen resolución de 15 minutos.
ELASTICIDAD = 'elasticidad_pbi_poblacion'
SOLO_POBLACION = 'crecimiento_poblacion'
METODOS_EXOGENOS = (ELASTICIDAD, SOLO_POBLACION)
#: Con menos cambios de año, una elasticidad sale de un solo punto: es una anécdota, no una medida.
MIN_CAMBIOS_ELASTICIDAD = 2
#: Variables que se reconocen y sus nombres habituales; el VAB departamental del INEI es el PBI de la región.
VARIABLES_EXOGENAS: dict[str, tuple[str, ...]] = {
    'pbi': ('pbi', 'producto bruto interno', 'producto interno bruto', 'pib', 'vab', 'valor agregado bruto'),
    'poblacion': ('poblacion', 'poblacion total', 'habitantes'),
}
COLUMNAS_EXOGENAS: dict[str, tuple[str, ...]] = {
    'variable': ('variable', 'indicador', 'serie'),
    'region': ('region', 'departamento', 'ambito', 'zona'),
    'anio': ('anio', 'ano', 'year'),
    'valor': ('valor', 'value', 'cifra'),
    'unidad': ('unidad', 'unidades', 'unidad de medida'),
    'fuente': ('fuente', 'source', 'institucion'),
    'publicado': ('publicado', 'fecha de publicacion', 'fecha publicacion', 'publicacion', 'as of', 'disponible desde'),
}
_ESCALAS = (('miles de millones', 1e9), ('millones', 1e6), ('miles', 1e3))
FILAS_CABECERA_EXOGENAS = 30
RESOLUCION_EXOGENAS = 'anual: el PBI y la población solo entran en los métodos anuales y nunca en la malla de 15 minutos'


@dataclass(frozen=True)
class CifraExogena:
    """Una cifra publicada: de qué, dónde, de qué año, cuánto, quién y cuándo (031:RF-19). ``valor`` ya va a escala 1."""

    variable: str
    region: str
    anio: int
    valor: float
    tipo: str                       # 'nivel' o 'variacion' (en %, respecto del año anterior)
    unidad: str
    fuente: str
    publicado: date
    lugar: str


@dataclass(frozen=True)
class RegistroExogenas:
    """Las cifras de un registro, identificado por la huella de su contenido y no por su nombre (031:RF-19)."""

    nombre: str
    huella: str
    cifras: tuple[CifraExogena, ...]
    avisos: tuple[str, ...] = ()

    def regiones(self) -> dict[str, str]:
        salida: dict[str, str] = {}
        for c in self.cifras:
            salida.setdefault(normalizar(c.region), c.region)
        return salida

    def resumen(self) -> dict[str, Any]:
        anios = [c.anio for c in self.cifras]
        return {'registro': self.nombre, 'sha256': self.huella, 'fuentes': sorted({c.fuente for c in self.cifras}),
                'periodo': [min(anios), max(anios)], 'variables': sorted({c.variable for c in self.cifras}),
                'regiones': sorted(self.regiones().values()), 'cifras': len(self.cifras), 'avisos': list(self.avisos)}


def _fecha(valor: Any, lugar: str = '') -> date:
    """Una fecha de publicación: fecha de libro, ISO o día/mes/año. Sin fecha no se sabe qué se conocía en cada origen."""
    if isinstance(valor, datetime):
        return valor.date()
    if isinstance(valor, date):
        return valor
    texto = str(valor or '').strip()
    iso = re.fullmatch(r'(\d{4})-(\d{1,2})-(\d{1,2})(?:[ T][0-9:.]*)?', texto)
    dma = re.fullmatch(r'(\d{1,2})/(\d{1,2})/(\d{4})', texto)
    partes = (int(iso[1]), int(iso[2]), int(iso[3])) if iso else (int(dma[3]), int(dma[2]), int(dma[1])) if dma else None
    if partes is not None:
        try:
            return date(*partes)
        except ValueError as exc:
            raise ProyeccionError(f'{lugar}: «{texto}» no es una fecha de publicación válida ({exc})') from exc
    raise ProyeccionError(f'{lugar}: «{texto}» no es una fecha de publicación (AAAA-MM-DD o DD/MM/AAAA); sin ella no se sabe qué se conocía en cada origen')


def _anio_exogeno(valor: Any, lugar: str) -> int:
    if isinstance(valor, bool):
        valor = None
    if isinstance(valor, (int, float)) and float(valor).is_integer():
        return int(valor)
    texto = str(valor or '').strip()
    if re.fullmatch(r'(19|20)[0-9]{2}(\.0)?', texto):
        return int(float(texto))
    raise ProyeccionError(f'{lugar}: «{texto}» no es un año: el PBI y la población son anuales y no se reparten en trimestres, meses ni 15 minutos')


def _numero(valor: Any, lugar: str) -> float:
    if isinstance(valor, (int, float)) and not isinstance(valor, bool):
        numero = float(valor)
    else:
        texto = str(valor or '').strip().replace(' ', '')
        try:
            numero = float(texto)
        except ValueError:
            try:
                numero = float(texto.replace('.', '').replace(',', '.')) if ',' in texto else float('nan')
            except ValueError:
                numero = float('nan')
    if not math.isfinite(numero):
        raise ProyeccionError(f'{lugar}: el valor «{valor}» no es un número')
    return numero


def _unidad(variable: str, texto: str, lugar: str) -> tuple[str, float, str]:
    """El tipo, la escala y la unidad comparable (sin la escala); lo nominal o desconocido no se lee (031:RF-22)."""
    u = normalizar(texto)
    if not u:
        raise ProyeccionError(f'{lugar}: falta la unidad de {variable}')
    if variable == 'pbi' and re.search(r'\b(nominal|nominales|corrientes?)\b', u):
        raise ProyeccionError(f'{lugar}: PBI nominal («{texto}»): la inflación no es crecimiento de la demanda; cargue el PBI a precios constantes')
    if 'variacion' in u or '%' in u or 'porcentaje' in u:
        return 'variacion', 1.0, '%'
    escala = next((f for prefijo, f in _ESCALAS if re.search(rf'\b{prefijo}\b', u)), 1.0)
    for prefijo, _f in _ESCALAS:
        u = re.sub(rf'\b{prefijo}( de)?\b', ' ', u)
    u = ' '.join(u.split())
    if variable == 'poblacion':
        if not re.search(r'\b(habitantes|personas)\b', u):
            raise ProyeccionError(f'{lugar}: unidad de población desconocida «{texto}» (habitantes, miles o millones de habitantes)')
        return 'nivel', escala, 'habitantes'
    if not re.search(r'\b(soles|dolares|us\$|s/|indice|moneda)', u):
        raise ProyeccionError(f'{lugar}: unidad de PBI desconocida «{texto}» (p. ej. «millones de soles de AAAA», con AAAA el año base de sus precios, o «variación % real»)')
    if not re.search(r'(19|20)[0-9]{2}', u):
        raise ProyeccionError(f'{lugar}: el PBI en niveles debe decir el año base de sus precios constantes (p. ej. «millones de soles de AAAA»): «{texto}»')
    return 'nivel', escala, u


def _variable(texto: Any, lugar: str) -> str:
    v = normalizar(texto)
    for nombre, alias in VARIABLES_EXOGENAS.items():
        if v in alias:
            return nombre
    raise ProyeccionError(f'{lugar}: variable «{texto}» desconocida; el registro admite PBI (o VAB) y población')


def _cabecera_exogenas(filas: Sequence[Sequence[Any]]) -> tuple[int, dict[str, int]] | None:
    for i, fila in enumerate(filas[:FILAS_CABECERA_EXOGENAS]):
        celdas = [normalizar(x) for x in fila]
        pos = {campo: next((j for j, c in enumerate(celdas) if c in alias), None) for campo, alias in COLUMNAS_EXOGENAS.items()}
        if sum(p is not None for p in pos.values()) >= 4:
            faltan = [c for c, p in pos.items() if p is None]
            if faltan:
                raise ProyeccionError(f'fila {i + 1}: a la cabecera del registro le faltan las columnas {", ".join(faltan)}; '
                                      f'se piden {", ".join(COLUMNAS_EXOGENAS)}')
            return i, {c: int(p) for c, p in pos.items() if p is not None}
    return None


def _hojas_exogenas(ruta: Path, contenido: bytes) -> list[tuple[str, list[list[Any]]]]:
    sufijo = ruta.suffix.lower()
    if sufijo == '.csv':
        try:
            texto = contenido.decode('utf-8-sig')
        except UnicodeDecodeError:
            texto = contenido.decode('latin-1')          # los CSV exportados por Excel en Windows no siempre van en UTF-8
        primera = next((x for x in texto.splitlines() if x.strip()), '')
        delimitador = max(',;\t', key=primera.count)     # el de la cabecera: ',' en el CSV común, ';' en el de Excel en español
        return [(ruta.name, [list(f) for f in csv.reader(io.StringIO(texto), delimiter=delimitador)])]
    if sufijo == '.json':
        try:
            datos = json.loads(contenido.decode('utf-8-sig'))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ProyeccionError(f'{ruta.name}: no es un JSON legible ({exc})') from exc
        lista = datos.get('cifras') if isinstance(datos, Mapping) else datos
        if not isinstance(lista, list) or not all(isinstance(x, Mapping) for x in lista):
            raise ProyeccionError(f'{ruta.name}: el JSON debe ser una lista de cifras o {{"cifras": [...]}}')
        claves = list(COLUMNAS_EXOGENAS)
        return [(ruta.name, [claves, *([x.get(k) for k in claves] for x in lista)])]
    if sufijo in EXTENSIONES:
        try:
            libro = abrir_libro(ruta)
        except DemandaError as exc:
            raise ProyeccionError(str(exc)) from exc
        return [(nombre, filas_de_hoja(libro, nombre)) for nombre in libro.sheet_names]
    raise ProyeccionError(f'{ruta.name}: extensión no soportada para el registro de PBI y población; use .csv, .json o {", ".join(EXTENSIONES)}')


def leer_exogenas_anuales(ruta: Path | str) -> RegistroExogenas:
    """El registro de PBI y población que carga el operador, con su huella (031:RF-19, RF-22).

    Recorre todas las hojas y reconoce la cabecera por su contenido. Nada se completa: una cifra sin fuente, sin fecha de
    publicación, nominal, sin año base o de una variable que no es PBI ni población detiene la lectura con su sitio.
    """
    ruta = Path(ruta)
    if not ruta.is_file():
        raise ProyeccionError(f'no se encuentra el registro de PBI y población: {ruta.name}')
    contenido = ruta.read_bytes()
    huella = hashlib.sha256(contenido).hexdigest()
    cifras: list[CifraExogena] = []
    avisos: list[str] = []
    reconocidas = 0
    for hoja, filas in _hojas_exogenas(ruta, contenido):
        cabecera = _cabecera_exogenas(filas)
        if cabecera is None:
            avisos.append(f'hoja «{hoja}»: sin la cabecera del registro ({", ".join(COLUMNAS_EXOGENAS)}); no se lee')
            continue
        reconocidas += 1
        i, pos = cabecera
        for n, fila in enumerate(filas[i + 1:], start=i + 2):
            celdas = {c: (fila[p] if p < len(fila) else None) for c, p in pos.items()}
            if all(str(v if v is not None else '').strip() == '' for v in celdas.values()):
                continue
            lugar = f'{hoja}, fila {n}'
            variable = _variable(celdas['variable'], lugar)
            region = str(celdas['region'] or '').strip()
            if not region:
                raise ProyeccionError(f'{lugar}: falta la región de la cifra')
            fuente = str(celdas['fuente'] or '').strip()
            if not fuente:
                raise ProyeccionError(f'{lugar}: falta la fuente de la cifra (INEI, BCRP u otra): sin ella no se puede citar')
            anio = _anio_exogeno(celdas['anio'], lugar)
            valor = _numero(celdas['valor'], lugar)
            tipo, escala, unidad = _unidad(variable, str(celdas['unidad'] or ''), lugar)
            if tipo == 'nivel' and valor <= 0:
                raise ProyeccionError(f'{lugar}: un nivel de {variable} debe ser positivo; vale {valor}')
            if tipo == 'variacion' and valor <= -100:
                raise ProyeccionError(f'{lugar}: una variación de {valor} % deja {variable} sin nivel positivo')
            cifras.append(CifraExogena(variable, region, anio, valor * escala, tipo, unidad, fuente, _fecha(celdas['publicado'], lugar), lugar))
    if not reconocidas:
        raise ProyeccionError(f'{ruta.name}: ninguna hoja trae la cabecera del registro ({", ".join(COLUMNAS_EXOGENAS)}). ' + ' '.join(avisos))
    if not cifras:
        raise ProyeccionError(f'{ruta.name}: el registro de PBI y población no trae cifras')
    _comprobar_registro(cifras)
    orden = sorted(cifras, key=lambda c: (c.variable, normalizar(c.region), c.anio, c.publicado, c.tipo, c.lugar))
    return RegistroExogenas(ruta.name, huella, tuple(orden), tuple(avisos))


def _comprobar_registro(cifras: Sequence[CifraExogena]) -> None:
    """Una sola unidad comparable por serie, y ninguna cifra contradictoria el mismo día (031:RF-22)."""
    unidades: dict[tuple[str, str], CifraExogena] = {}
    vistas: dict[tuple, CifraExogena] = {}
    for c in cifras:
        serie = (c.variable, normalizar(c.region))
        if c.tipo == 'nivel':
            primera = unidades.setdefault(serie, c)
            if primera.unidad != c.unidad:
                raise ProyeccionError(f'{c.lugar}: {c.variable} de {c.region} en «{c.unidad}» y en «{primera.unidad}» ({primera.lugar}): '
                                      'dos bases distintas no se empalman sin decir cómo')
        clave = (*serie, c.anio, c.tipo, c.publicado)
        previa = vistas.setdefault(clave, c)
        if previa is not c and not math.isclose(previa.valor, c.valor, rel_tol=1e-9):
            raise ProyeccionError(f'{c.lugar}: {c.variable} {c.anio} de {c.region} publicada el mismo día con dos valores '
                                  f'({previa.valor} en {previa.lugar} y {c.valor}): no se elige una al azar')


def exogenas_al_corte(registro: RegistroExogenas, region: str, corte: date | str) -> dict[str, Any]:
    """Lo que se sabía de una región el día del corte: de cada año, la última cifra publicada hasta entonces (031:RF-20).

    Lo publicado después se rechaza y se anota. Una variación se encadena al nivel ya resuelto del año anterior; sin él,
    el año falta y se dice (031:RF-22).
    """
    regiones = registro.regiones()
    clave = normalizar(region)
    if not clave or clave not in regiones:
        raise ProyeccionError(f'la región «{region}» no está en el registro {registro.nombre} (sha256 {registro.huella[:16]}); '
                              f'trae: {", ".join(sorted(regiones.values()))}. No se usa otra en su lugar')
    corte = _fecha(corte, 'corte')
    elegidas: dict[tuple[str, int], CifraExogena] = {}
    rechazadas: list[dict[str, Any]] = []
    for c in registro.cifras:
        if normalizar(c.region) != clave:
            continue
        if c.publicado > corte:
            rechazadas.append({'variable': c.variable, 'anio': c.anio, 'publicado': c.publicado.isoformat(), 'fuente': c.fuente})
            continue
        previa = elegidas.get((c.variable, c.anio))
        if previa is None or (c.publicado, c.tipo == 'nivel') > (previa.publicado, previa.tipo == 'nivel'):
            elegidas[(c.variable, c.anio)] = c
    niveles: dict[str, dict[int, float]] = {v: {} for v in VARIABLES_EXOGENAS}
    sin_ancla: list[dict[str, Any]] = []
    for (variable, anio), c in sorted(elegidas.items()):
        if c.tipo == 'nivel':
            niveles[variable][anio] = c.valor
        elif anio - 1 in niveles[variable]:
            niveles[variable][anio] = niveles[variable][anio - 1] * (1 + c.valor / 100)
        else:
            sin_ancla.append({'variable': variable, 'anio': anio, 'motivo': f'variación sin el nivel de {anio - 1} publicado hasta el corte'})
    return {'region': regiones[clave], 'corte': corte.isoformat(), 'niveles': niveles, 'rechazadas': rechazadas, 'sin_ancla': sin_ancla}


def _proyeccion_exogena(nombre: str, niveles: Mapping[str, Mapping[int, float]], hist: Mapping[int, float], corte: int,
                        anios: Iterable[int]) -> tuple[dict[int, float], list[str], float]:
    """Cada año pedido, en orden, mientras haya sus exógenas; lo que falta y la elasticidad medida (031:RF-21, RF-22).

    Δln(D/N) = ε·Δln(PBI/N), con ε por mínimos cuadrados sin término independiente; la ablación usa ε = 0. Nada se interpola.
    """
    s = sorted((a, v) for a, v in hist.items() if a <= corte)
    if not s:
        raise MercadoError('sin años hasta el corte')
    if any(v <= 0 for _a, v in s):
        raise MercadoError('un año sin demanda positiva no da elasticidad')
    usa = ('poblacion',) if nombre == SOLO_POBLACION else ('pbi', 'poblacion')
    pbi, pob = niveles.get('pbi') or {}, niveles.get('poblacion') or {}

    def falta(a: int) -> list[str]:
        return [v for v in usa if a not in (niveles.get(v) or {})]

    a0, d0 = s[-1]
    if falta(a0):
        raise MercadoError(f'faltan {" y ".join(falta(a0))} de {a0} publicados hasta el corte: no se inventan')
    e = 0.0
    if nombre == ELASTICIDAD:
        cambios = [(math.log((d1 / pob[a1]) / (dp / pob[ap])), math.log((pbi[a1] / pob[a1]) / (pbi[ap] / pob[ap])))
                   for (ap, dp), (a1, d1) in itertools.pairwise(s) if a1 == ap + 1 and not falta(ap) and not falta(a1)]
        if len(cambios) < MIN_CAMBIOS_ELASTICIDAD:
            raise MercadoError(f'la elasticidad necesita {MIN_CAMBIOS_ELASTICIDAD} cambios de año con PBI y población; hay {len(cambios)}')
        sxx = sum(x * x for _y, x in cambios)
        if sxx <= 1e-12:
            raise MercadoError('el PBI por habitante no cambia en la historia: no hay elasticidad que medir')
        e = sum(y * x for y, x in cambios) / sxx
    salida: dict[int, float] = {}
    faltan: list[str] = []
    for a in sorted(set(anios)):
        if falta(a):
            faltan.append(f'{" y ".join(falta(a))} de {a}')
            break
        crece = pob[a] / pob[a0]
        if nombre == ELASTICIDAD:
            crece *= ((pbi[a] / pob[a]) / (pbi[a0] / pob[a0])) ** e
        salida[a] = d0 * crece
    return salida, faltan, e


def metodo_exogeno(nombre: str, niveles: Mapping[str, Mapping[int, float]]) -> Callable[[Mapping[int, float], int, Iterable[int]], dict[int, float]]:
    """El método con la firma de los anuales de ``proyeccion_mercado``; ``MercadoError`` si le falta un año (031:RF-22)."""
    if nombre not in METODOS_EXOGENOS:
        raise ProyeccionError(f'{nombre} no es un método con exógenas ({", ".join(METODOS_EXOGENOS)})')

    def metodo(hist: Mapping[int, float], corte: int, anios: Iterable[int]) -> dict[int, float]:
        salida, faltan, _e = _proyeccion_exogena(nombre, niveles, hist, corte, anios)
        if faltan:
            raise MercadoError(f'{nombre}: faltan {faltan[0]} publicados hasta el corte; no se interpolan')
        return salida

    return metodo


@dataclass
class SerieMensual:
    """Los meses medidos de un objetivo: su demanda media, su máxima y la parte de sus registros."""

    media: dict[int, float]
    maxima: dict[int, float]
    cobertura: dict[int, float]


def serie_mensual(t: np.ndarray, y: np.ndarray) -> SerieMensual:
    """Solo los meses con registros suficientes (031:RF-3): sin rellenar, lo que falta no se compara."""
    salida = SerieMensual({}, {}, {})
    ok = np.isfinite(y)
    t, y = t[ok], y[ok]
    if not len(t):
        return salida
    meses = _mes(t)
    cambios = np.r_[0, np.flatnonzero(np.diff(meses)) + 1, len(t)]
    for a, b in zip(cambios[:-1], cambios[1:], strict=True):
        mes = int(meses[a])
        cobertura = (b - a) / _registros_del_mes(mes)
        if cobertura >= COBERTURA_MES:
            salida.media[mes], salida.maxima[mes], salida.cobertura[mes] = float(y[a:b].mean()), float(y[a:b].max()), float(cobertura)
    return salida


@dataclass
class _Serie:
    objetivo: Objetivo
    t: np.ndarray
    y: np.ndarray
    meses: SerieMensual

    @property
    def nombre(self) -> str:
        return self.objetivo.nombre


def _serie(o: Objetivo) -> _Serie:
    t, y = arreglos(o)
    return _Serie(o, t, y, serie_mensual(t, y))


def historia_del_grupo(series: Iterable[_Serie], origen: int | None = None) -> dict[str, dict[int, float]]:
    """La demanda de cada año de una clase, con las mismas series y los mismos meses en todos (031:RF-15).

    Diez meses de un año contra los doce del anterior parecían una caída del 17 %; un cliente nuevo, un salto. Y el crecimiento es
    del grupo, no de cada serie: medido en un sistema real, la tasa de un cliente con un escalón multiplicaba por más de cien mil su demanda a
    20 años, y la suma pasaba de 78 MW a cifras sin sentido. Solo la serie de cada carga da su nivel.
    """
    salida: dict[str, dict[int, float]] = {}
    for campo in ('media', 'maxima'):
        por_anio: dict[int, dict[tuple[str, int], float]] = {}
        for x in series:
            for m, v in getattr(x.meses, campo).items():
                if origen is None or m <= origen:
                    por_anio.setdefault(_anio(m), {})[(x.nombre, _calendario(m))] = v
        anios = sorted(por_anio)
        salida[campo] = {}
        while anios:
            comunes = set.intersection(*(set(por_anio[a]) for a in anios))
            if comunes:
                salida[campo] = {a: float(sum(por_anio[a][k] for k in comunes)) for a in anios}
                break
            anios = anios[1:]                                # el año más viejo no comparte nada con los demás
    return salida


# --------------------------------------------------------------------------- candidatos
def _razones_anuales(metodo: str, hist: Mapping[int, float], hasta: int, metodos: Mapping[str, Callable] = METODOS_ANUALES) -> dict[int, float]:
    """Lo que proyecta un método anual, para el factor sobre el año base. ``MercadoError`` si no le alcanza.

    ``metodos`` trae, además de los de ``proyeccion_mercado``, los exógenos con lo publicado hasta el corte (031:RF-20).
    """
    if not hist:
        raise MercadoError('sin años comparables')
    if any(v <= 0 for v in hist.values()):
        raise MercadoError('un año sin demanda positiva no da tasa')      # la Q cruza el cero con los bancos
    ultimo = max(hist)
    return dict(metodos[metodo](dict(hist), ultimo, range(ultimo, hasta + 1)))


def _predecir_anual(metodo: str, s: SerieMensual, origen: int, futuros: Sequence[int], historia: Mapping[str, Mapping[int, float]],
                    metodos: Mapping[str, Callable] = METODOS_ANUALES) -> dict[int, tuple[float, float]] | None:
    """El mismo mes de su último año por el crecimiento del grupo que da el método, en demanda media y en máxima.

    «Sin crecimiento» es repetir el último valor: con los dos años de la cabecera real, anclarlo al año en curso lo hacía idéntico a
    la tasa en todos los orígenes, y entonces la competición no distinguía nada.
    """
    salida: dict[int, list[float]] = {m: [] for m in futuros}
    for campo, valores in (('media', s.media), ('maxima', s.maxima)):
        visibles = {m: v for m, v in valores.items() if m <= origen}
        if not visibles:
            return None
        razones, hist = {}, historia[campo]
        if metodo != REFERENCIA_SIN_DOS_ANIOS:
            try:
                razones = _razones_anuales(metodo, hist, _anio(max(futuros)), metodos)
            except MercadoError:
                return None
        por_calendario: dict[int, int] = {}
        for m in sorted(visibles):
            por_calendario[_calendario(m)] = m
        nivel = statistics.fmean(visibles.values())
        for m in futuros:
            previo = por_calendario.get(_calendario(m))
            base = visibles[previo] if previo is not None else nivel
            if metodo == REFERENCIA_SIN_DOS_ANIOS:
                salida[m].append(base)
                continue
            de = _anio(previo) if previo is not None else max(hist)
            salida[m].append(base * razones[_anio(m)] / hist.get(de, hist[max(hist)]))
    return {m: (v[0], v[1]) for m, v in salida.items()}


def _agregar_curva(futuro: np.ndarray, p: np.ndarray, futuros: Sequence[int]) -> dict[int, tuple[float, float]]:
    meses = _mes(futuro)
    salida = {}
    for m in futuros:
        a, b = np.searchsorted(meses, [m, m + 1])
        if b > a:
            salida[m] = (float(np.mean(p[a:b])), float(np.max(p[a:b])))
    return salida


def _predecir_perfil(metodo: str, s: _Serie, origen: int, futuros: Sequence[int], exogenas: Exogenas | None) -> dict[int, tuple[float, float]] | None:
    """Los métodos de la 089 sobre la malla de 15 minutos del futuro, resumidos por mes."""
    corte = _inicio(origen + 1)
    antes = s.t < corte
    if not antes.any() or corte - s.t[antes][0] < np.timedelta64(HISTORIA_MINIMA_DIAS, 'D'):
        return None
    futuro = malla(corte - np.timedelta64(15, 'm'), _inicio(max(futuros) + 1) - np.timedelta64(15, 'm'))
    return _agregar_curva(futuro, predecir(metodo, s.t[antes], s.y[antes], futuro, exogenas), futuros)


def _familia(nombre: str) -> str:
    if nombre in METODOS_ANUALES or nombre in METODOS_EXOGENOS:
        return 'anual'
    return 'perfil' if nombre in (*METODOS_089, CON_TEMPERATURA) else 'modelo'


def _medir_grupo(pares: Sequence[tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]]) -> dict[str, Any]:
    """WAPE, RMSE relativo, sesgo y error de la máxima de unas predicciones (031:RF-3), con las medidas de la 089."""
    pares = [p for p in pares if len(p[0])]
    if not pares:
        return {'wape': float('inf'), 'rmse_relativo': float('inf'), 'sesgo': float('nan'), 'sesgo_relativo': float('nan'),
                'error_maxima': float('inf'), 'n': 0}
    medida = medir(np.concatenate([p[0] for p in pares]), np.concatenate([p[1] for p in pares]))
    maximas = [x for x in (error_de_maxima(p[2], p[3]) for p in pares) if math.isfinite(x)]
    return {'wape': medida['wape'], 'rmse_relativo': medida['rmse_relativo'], 'sesgo': medida['sesgo'],
            'sesgo_relativo': medida['sesgo'] * medida['n'] / medida['energia'] if medida.get('energia') else float('nan'),
            'error_maxima': float(np.median(maximas)) if maximas else float('inf'), 'n': medida['n']}


def _pares(pred: Mapping[tuple[str, int], Mapping[int, tuple[float, float]]], series: Mapping[str, _Serie], claves: Iterable[tuple[str, int]],
           dejar: Callable[[int, int], bool] = lambda _o, _m: True) -> list[tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]]:
    """Real y predicho de cada ``(objetivo, origen)``, con los meses que deja pasar ``dejar(origen, mes)``."""
    salida = []
    for nombre, origen in claves:
        p = pred.get((nombre, origen))
        if p is None:
            continue
        meses = [m for m in sorted(p) if dejar(origen, m)]
        s = series[nombre].meses
        salida.append((np.array([s.media[m] for m in meses]), np.array([p[m][0] for m in meses]),
                       np.array([s.maxima[m] for m in meses]), np.array([p[m][1] for m in meses])))
    return salida


def _por_horizonte(pred, series) -> tuple[dict[str, dict], dict[str, dict]]:
    """Cada métrica a cada horizonte que los datos permitan: por mes adelante y por año adelante (031:RF-3)."""
    horizontes = sorted({m - o for (_n, o), p in pred.items() for m in p})
    por_mes = {str(h): _medir_grupo(_pares(pred, series, pred, lambda o, m, h=h: m - o == h)) for h in horizontes}
    anios = sorted({(h - 1) // 12 + 1 for h in horizontes})
    por_anio = {str(k): _medir_grupo(_pares(pred, series, pred, lambda o, m, k=k: (m - o - 1) // 12 + 1 == k)) for k in anios}
    return por_mes, por_anio


def _validacion(pred, series) -> dict[str, Any]:
    """Años y meses medidos de verdad (031:RF-6): un año, solo si varios orígenes miden sus 12 meses en la mitad de las series."""
    por_origen: dict[int, list[tuple[str, Mapping]]] = {}
    for (nombre, origen), p in pred.items():
        por_origen.setdefault(origen, []).append((nombre, p))
    horizontes = sorted({m - o for (_n, o), p in pred.items() for m in p})
    meses = 0
    for h in horizontes:
        if sum(any(o + h in p for _n, p in filas) for o, filas in por_origen.items()) >= MIN_ORIGENES and h == meses + 1:
            meses = h
    anios, por_anio = 0, {}
    for k in range(1, (max(horizontes) - 1) // 12 + 2 if horizontes else 1):
        completos = 0
        for origen, filas in por_origen.items():
            bastan = sum(all(origen + 12 * (k - 1) + d in p for d in range(1, 13)) for _n, p in filas)
            completos += bastan >= max(1, len(filas) / 2)
        por_anio[str(k)] = completos
        if completos >= MIN_ORIGENES and anios == k - 1:
            anios = k
    return {'anios': anios, 'meses': meses, 'origenes_con_el_anio_entero': por_anio}


def _banda(pred, series) -> dict[str, dict]:
    """Cuantiles del error relativo de la máxima mensual, por año adelante (031:RF-5): la banda sale de lo medido, no de una fórmula."""
    errores: dict[int, list[float]] = {}
    for (nombre, origen), p in pred.items():
        reales = series[nombre].meses.maxima
        for m, (_media, maxima) in p.items():
            if abs(maxima) > 1e-9:
                errores.setdefault((m - origen - 1) // 12 + 1, []).append((reales[m] - maxima) / abs(maxima))
    return {str(k): {'q05': float(np.quantile(v, .05)), 'q95': float(np.quantile(v, .95)), 'n': len(v)} for k, v in sorted(errores.items())}


def _factor_primer_anio(media_max: Mapping[int, tuple[float, float]], s: SerieMensual) -> float:
    """Lo que el método da para los próximos 12 meses frente a los 12 últimos medidos, en la máxima."""
    ultimos = sorted(s.maxima)[-12:]
    base = max((s.maxima[m] for m in ultimos), default=0.0)
    previsto = max((x[1] for x in media_max.values()), default=0.0)
    return previsto / base if base > 0 and previsto > 0 else 1.0


def _competir_grupo(objetivos: Sequence[Objetivo], candidatos: Sequence[str], modelos: Sequence[str], *, paso_meses: int, semilla: int,
                    exogenas: Exogenas | None, ajustes: Mapping | None, fabrica: Callable, log: Callable,
                    metodos_de: Callable[[int], Mapping[str, Callable]] | None = None) -> dict[str, Any]:
    """Todos los candidatos en una clase y magnitud, sobre los mismos datos y orígenes (031:RF-2 a RF-4).

    ``metodos_de(origen)`` da los métodos exógenos con lo publicado hasta ese origen (031:RF-20, RF-21).
    """
    series = {s.nombre: s for s in (_serie(o) for o in objetivos) if s.meses.media}
    resultado: dict[str, Any] = {'objetivos': len(series), 'regla_version': REGLA['version'], 'candidatos': {}, 'historia_anual': historia_del_grupo(series.values())}
    if not series:
        return {**resultado, 'status': 'HISTORIA_INSUFICIENTE', 'ganador': REFERENCIA_SIN_DOS_ANIOS, 'motivo': 'ningún objetivo con meses medidos',
                'validacion': {'anios': 0, 'meses': 0, 'origenes_con_el_anio_entero': {}}, 'banda': {}, 'factor_primer_anio': {}}
    ultimo = max(max(s.meses.media) for s in series.values())
    primero = min(min(s.meses.media) for s in series.values())
    origenes = list(range(ultimo - 1, primero - 1, -max(1, paso_meses)))[::-1]
    pred: dict[str, dict] = {c: {} for c in (*candidatos, *modelos)}
    estados: dict[str, dict] = {c: {'status': 'EVALUADO', 'familia': _familia(c)} for c in pred}
    historias = {origen: historia_del_grupo(series.values(), origen) for origen in origenes}
    for nombre, s in series.items():
        observados = sorted(s.meses.media)
        for origen in origenes:
            futuros = [m for m in observados if m > origen]
            if not futuros or observados[0] > origen:
                continue
            for c in candidatos:
                if c in METODOS_EXOGENOS:
                    p = _predecir_anual(c, s.meses, origen, futuros, historias[origen], metodos_de(origen)) if metodos_de else None
                elif c in METODOS_ANUALES:
                    p = _predecir_anual(c, s.meses, origen, futuros, historias[origen])
                else:
                    p = _predecir_perfil(c, s, origen, futuros, exogenas)
                if p:
                    pred[c][(nombre, origen)] = {m: p[m] for m in futuros if m in p}
    log(f'{len(series)} objetivos y {len(origenes)} orígenes medidos')
    finales: dict[str, dict] = {}
    for c in modelos:
        memoria: list[dict] = []
        try:
            finales[c] = _competir_modelo(c, series, origenes, pred[c], semilla=semilla, exogenas=exogenas, ajustes=ajustes, fabrica=fabrica, log=log,
                                          memoria=memoria)
        except Exception as exc:  # noqa: BLE001 - la librería lanza Exception a secas; un modelo roto o sin GPU no se lleva a los demás (089:RF-61)
            pred[c] = {}
            estados[c] = {'status': 'NO_DISPONIBLE', 'familia': 'modelo', 'motivo': f'{type(exc).__name__}: {exc}'[:300]}
            if isinstance(exc, MemoriaGPUInsuficiente):
                # 031:RF-25: la evaluación dice que fue la memoria de la GPU, con lo que pidió y lo que había, no solo «no disponible».
                estados[c].update(causa='memoria_gpu', motivo=str(exc)[:600], memoria_gpu=[*memoria, exc.detalle])
            log(f'{c}: no disponible ({exc})')
            continue
        if memoria:
            estados[c]['memoria_gpu'] = memoria
    # Un candidato sin predicciones o con muy pocos orígenes no compite: no puede estrechar la comparación de los demás a casi nada.
    aplicables = [c for c in pred if len({o for _n, o in pred[c]}) > MIN_ORIGENES]
    for c in pred:
        if c not in aplicables and estados[c]['status'] == 'EVALUADO':
            # 031:RF-24: lo que entrenó en la GPU se sigue diciendo aunque no compita (el ensayo de la T5 con dos orígenes la perdía).
            estados[c] = {'status': 'NO_APLICA', 'familia': _familia(c), 'motivo': f'no alcanza {MIN_ORIGENES + 1} orígenes con esta historia',
                          **({'memoria_gpu': estados[c]['memoria_gpu']} if 'memoria_gpu' in estados[c] else {})}
    referencia = REFERENCIA if REFERENCIA in aplicables else REFERENCIA_SIN_DOS_ANIOS
    resultado.update(referencia=referencia)
    comunes = _claves_comunes(pred, aplicables, referencia)
    origenes_comunes = sorted({o for _n, o in comunes})
    for c in pred:
        if pred[c]:
            por_mes, por_anio = _por_horizonte(pred[c], series)
            estados[c].update(por_horizonte_meses=por_mes, por_anio=por_anio, origenes=len({o for _n, o in pred[c]}), validacion=_validacion(pred[c], series))
    resultado['candidatos'] = estados
    if len(origenes_comunes) < 2:
        return {**resultado, 'status': 'HISTORIA_INSUFICIENTE', 'ganador': referencia, 'motivo': 'no hay dos orígenes comunes: queda la referencia',
                'validacion': _validacion(pred.get(referencia) or {}, series), 'banda': _banda(pred.get(referencia) or {}, series),
                'factor_primer_anio': _factores_finales(referencia, series, ultimo, finales, exogenas)}
    i = max(1, (2 * len(origenes_comunes)) // 3)
    corte = origenes_comunes[i] if i < len(origenes_comunes) else origenes_comunes[-1]
    eleccion_origenes = [o for o in origenes_comunes if o < corte]
    claves_eleccion = [k for k in comunes if k[1] < corte]
    claves_prueba = [k for k in comunes if k[1] == corte]
    eleccion = {c: _medir_grupo(_pares(pred[c], series, claves_eleccion, lambda _o, m: m <= corte)) for c in aplicables}
    prueba = {c: _medir_grupo(_pares(pred[c], series, claves_prueba, lambda _o, m: m > corte)) for c in aplicables}
    ganador, motivo, puertas = elegir(eleccion, referencia)
    for c in aplicables:
        estados[c].update(eleccion=eleccion[c], prueba=prueba[c], puerta=puertas.get(c))
    return {**resultado, 'status': 'EVALUADO', 'ganador': ganador, 'motivo': motivo,
            'origenes_eleccion': [_rotulo(o) for o in eleccion_origenes], 'origen_prueba': _rotulo(corte), 'meses_de_prueba_hasta': _rotulo(ultimo),
            'validacion': _validacion(pred[ganador], series), 'banda': _banda(pred[ganador], series),
            'factor_primer_anio': _factores_finales(ganador, series, ultimo, finales, exogenas)}


def _rotulo(mes: int) -> str:
    return f'{_anio(mes)}-{_calendario(mes):02d}'


def _claves_comunes(pred: Mapping[str, dict], aplicables: list[str], referencia: str) -> set[tuple[str, int]]:
    """Las mismas series y orígenes para todos (RF-2); si no hay ninguna, sale el que menos cubre, nunca la referencia."""
    vivos = list(aplicables)
    while vivos:
        comunes = set.intersection(*(set(pred[c]) for c in vivos))
        if comunes:
            return comunes
        sobran = [c for c in vivos if c != referencia]
        if not sobran:
            break
        vivos.remove(min(sobran, key=lambda c: len(pred[c])))
    return set()


def elegir(eleccion: Mapping[str, Mapping[str, float]], referencia: str) -> tuple[str, str, dict[str, dict]]:
    """La regla de ``REGLA``, sobre los orígenes de elección (031:RF-4); sin mejora, la referencia."""
    base = eleccion.get(referencia)
    if base is None or not math.isfinite(base['wape']):
        return referencia, 'la referencia no se pudo medir: queda ella, sin más evidencia', {}
    puertas = {}
    for c, m in eleccion.items():
        if c != referencia:
            puertas[c] = {'wape': m['wape'] <= base['wape'] * (1 - REGLA['mejora_minima']), 'maxima': m['error_maxima'] <= base['error_maxima']}
    pasan = [c for c, p in puertas.items() if all(p.values())]
    if not pasan:
        return referencia, f'ningún candidato mejora a {referencia} según la regla: gana la referencia', puertas
    ganador = min(pasan, key=lambda c: (eleccion[c]['wape'], c))
    return ganador, f"{ganador} mejora a {referencia}: WAPE {eleccion[ganador]['wape']:.4f} frente a {base['wape']:.4f}", puertas


def ajustes_de_red(nombre: str, ajustes: Mapping | None) -> dict:
    """Los ajustes con que se crea cada candidato: las redes de neuralforecast, con la serie diaria (031:RF-27) salvo que el
    operador pida otra resolución; la GRU y LightGBM, tal cual."""
    salida = dict(ajustes or {})
    if nombre in REDES and nombre != 'gru':
        salida.setdefault('resolucion', RESOLUCION_REDES)
    return salida


def _competir_modelo(nombre: str, series, origenes, destino: dict, *, semilla: int, exogenas, ajustes, fabrica, log,
                     memoria: list | None = None) -> dict[str, dict]:
    """Un modelo global de la clase y magnitud, reentrenado en cada origen sin ver el futuro; devuelve lo que da tras el último dato.

    031:RF-24: cada origen suelta la red y la caché de la GPU antes del siguiente, y en ``memoria`` queda, por origen, el lote
    de series con que entrenó, lo que pedía cada serie y la VRAM libre medida.
    """
    meses_finales = 12
    objetos = [s.objetivo for s in series.values()]
    modelo_final: dict[str, dict] = {}
    for origen in (*origenes, None):
        hasta_mes = max(max(s.meses.media) for s in series.values()) if origen is None else origen
        hasta = _inicio(hasta_mes + 1) - np.timedelta64(15, 'm')
        vivos = [s for s in series.values() if s.t[0] <= hasta]
        if origen is None:
            futuros_de = {s.nombre: list(range(hasta_mes + 1, hasta_mes + 1 + meses_finales)) for s in vivos}
        else:
            futuros_de = {s.nombre: [m for m in sorted(s.meses.media) if m > origen] for s in vivos}
            vivos = [s for s in vivos if futuros_de[s.nombre]]
        if not vivos:
            continue
        fin = max(max(futuros_de[s.nombre]) for s in vivos)
        pasos = int((_inicio(fin + 1) - _inicio(hasta_mes + 1)) / np.timedelta64(15, 'm'))
        modelo = fabrica(nombre, semilla=semilla, **ajustes_de_red(nombre, ajustes))
        objs = [o for o in objetos if o.nombre in {s.nombre for s in vivos}]
        rotulo = 'emisión' if origen is None else 'origen ' + _rotulo(origen)
        try:
            try:
                modelo.ajustar(objs, hasta, pasos, exogenas, semilla)
            except ValueError as exc:                    # en los primeros orígenes ninguna serie llega a su historia mínima: ese origen no cuenta
                log(f'{nombre}: {rotulo} sin entrenar ({exc})')
                continue
            registro = getattr(modelo, 'memoria', None)
            if memoria is not None and registro:
                memoria.append({'origen': rotulo, **registro})
                if registro.get('reintentos'):
                    log(f'{nombre}: {rotulo} sin memoria en la GPU; entrena con {registro["series_por_lote"]} series por lote '
                        f'tras {registro["reintentos"]} reintentos')
            futuro = malla(hasta, hasta + np.timedelta64(pasos * 15, 'm'))
            for clave, p in modelo.predecir_todos(objs, hasta, pasos, exogenas).items():
                if origen is None:
                    modelo_final[clave] = _agregar_curva(futuro, np.asarray(p, dtype=float), futuros_de[clave])
                else:
                    destino[(clave, origen)] = _agregar_curva(futuro, np.asarray(p, dtype=float), futuros_de[clave])
        finally:
            liberar = getattr(modelo, 'liberar', None)
            if liberar is not None:
                liberar()
            del modelo
        log(f'{nombre}: {rotulo} listo')
    return modelo_final


def _factores_finales(ganador: str, series, ultimo: int, finales: Mapping[str, dict], exogenas) -> dict[str, float]:
    """031:RF-5: los perfiles y modelos dan el año que sigue; los métodos anuales traen su crecimiento y no pasan por aquí."""
    if _familia(ganador) == 'anual':
        return {}
    salida = {}
    for nombre, s in series.items():
        ultimo_s = max(s.meses.media)
        if _familia(ganador) == 'perfil':
            p = _predecir_perfil(ganador, s, ultimo_s, list(range(ultimo_s + 1, ultimo_s + 13)), exogenas)
        else:
            p = (finales.get(ganador) or {}).get(nombre)
        salida[nombre] = _factor_primer_anio(p, s.meses) if p else 1.0
    return salida


def formato_01_propio(series: Iterable[SerieMercado], *, empresa: str | None, sistemas: Iterable[str] | None = None) -> tuple[list[SerieMercado], list[str]]:
    """Solo el histórico de esta empresa y de estos sistemas (031:RF-8).

    El Formato 01 de otra distribuidora es del mismo aspecto: sin decirlo, sus años validarían una proyección ajena.
    """
    propias, notas = [], []
    pedidos = None if sistemas is None else {normalizar(x) for x in sistemas}
    for s in series:
        if not empresa or not s.empresa or normalizar(s.empresa) != normalizar(empresa):
            notas.append(f'{s.codigo or s.nombre}: el Formato 01 es de «{s.empresa or "sin empresa"}», no de la empresa del estudio; no se usa')
        elif pedidos is not None and not {normalizar(s.codigo), normalizar(s.nombre)} & pedidos:
            notas.append(f'{s.codigo or s.nombre}: no es un sistema del estudio; no se usa')
        else:
            propias.append(s)
    return propias, notas


def medir_formato_01(series: Sequence[SerieMercado], exogenas: Callable[[date], Mapping[str, Callable]] | None = None) -> dict[str, Any]:
    """Cada método anual a cada año adelante, cortando la historia completa de la empresa (031:RF-3, RF-8).

    Con ``exogenas(corte)``, la elasticidad y su ablación compiten también, con lo publicado hasta el 31 de diciembre del año
    de corte (031:RF-20, RF-21), y solo si dan todos los cortes que da la referencia: mismos datos para todos (RF-2).
    """
    nombres = [*METODOS_ANUALES, *(METODOS_EXOGENOS if exogenas else ())]
    errores: dict[str, dict[int, list[tuple[float, float]]]] = {m: {} for m in nombres}
    cortes: dict[str, dict[int, int]] = {m: {} for m in nombres}
    ape: dict[str, dict[int, list[float]]] = {m: {} for m in nombres}          # por perfil, como en comparar_metodos
    sin_dato: dict[str, list[str]] = {m: [] for m in nombres}
    for i, s in enumerate(perfiles_distintos(x for x in series if x.historico)):
        anios = sorted(s.historico)
        for corte in anios[2:-1]:
            visible = {a: v for a, v in s.historico.items() if a <= corte}
            futuros = [a for a in anios if a > corte]
            metodos = {**METODOS_ANUALES, **(exogenas(date(corte, 12, 31)) if exogenas else {})}
            for nombre in nombres:
                try:
                    pronostico = metodos[nombre](visible, corte, futuros)
                except MercadoError as exc:
                    if nombre not in METODOS_EXOGENOS:
                        raise
                    sin_dato[nombre].append(f'{s.codigo or s.nombre} {corte}: {exc}')
                    continue
                for a in futuros:
                    errores[nombre].setdefault(a - corte, []).append((abs(pronostico[a] - s.historico[a]), abs(s.historico[a])))
                    cortes[nombre][a - corte] = cortes[nombre].get(a - corte, 0) + 1
                    ape[nombre].setdefault(i, []).append(abs(pronostico[a] - s.historico[a]) / s.historico[a] * 100.0)
    por_anio = {m: {str(k): {'wape': sum(e for e, _r in v) / sum(r for _e, r in v), 'n': len(v)} for k, v in sorted(d.items())} for m, d in errores.items()}
    horizonte = max((k for d in cortes.values() for k in d), default=0)
    if not horizonte:
        return {'usado': False, 'motivo': 'el Formato 01 no tiene tres años completos para cortar', 'por_anio': por_anio, 'anios_validados': 0}
    comparacion = comparar_metodos(series, horizonte=horizonte)
    ganador = comparacion['ganador']
    exo: dict[str, dict[str, Any]] = {}
    for nombre in nombres:
        if nombre not in METODOS_EXOGENOS:
            continue
        if sin_dato[nombre] or set(ape[nombre]) != set(ape[REFERENCIA]):
            exo[nombre] = {'compite': False, 'motivo': (sin_dato[nombre] or ['no da los mismos perfiles que la referencia'])[0]}
            continue
        exo[nombre] = {'compite': True, 'mediana_error_pct': statistics.median(statistics.fmean(v) for v in ape[nombre].values())}
    mejor_exo = min((n for n, v in exo.items() if v['compite']), key=lambda n: exo[n]['mediana_error_pct'], default=None)
    if mejor_exo is not None and exo[mejor_exo]['mediana_error_pct'] < comparacion['mediana_error_pct'][ganador]:
        ganador = mejor_exo
    validados = 0
    for k in range(1, horizonte + 1):
        if cortes[ganador].get(k, 0) >= MIN_ORIGENES and validados == k - 1:
            validados = k
    salida = {'usado': True, 'ganador': ganador, 'por_anio': por_anio, 'anios_validados': validados, 'series': [s.codigo or s.nombre for s in series]}
    if exogenas:
        salida['exogenas'] = exo
    return salida


def competir(dataset: Dataset, *, candidatos: Sequence[str] | None = None, modelos: Sequence[str] = (), formato_01: Sequence[SerieMercado] = (),
             semilla: int = 0, paso_meses: int = 1, ajustes: Mapping | None = None, fabrica: Callable = fabrica_modelo,
             clases: Sequence[str] | None = None, log: Callable[[str], None] = lambda _m: None,
             exogenas_anuales: RegistroExogenas | None = None, region: str | None = None, corte_exogenas: date | str | None = None) -> dict[str, Any]:
    """Compite y elige por clase y magnitud, con la regla escrita antes de medir (031:RF-2 a RF-4, RF-8, RF-14).

    Sin GPU, un modelo neuronal queda ``NO_DISPONIBLE`` con su motivo y compiten los demás. Con un registro de PBI y
    población, la elasticidad y su ablación compiten igual que los demás métodos anuales, cada origen con lo publicado hasta
    él (031:RF-20, RF-21); la emisión usa lo publicado hasta ``corte_exogenas`` o, sin él, hasta el último mes medido.
    """
    nombres = list(candidatos) if candidatos is not None else [*METODOS_ANUALES, *METODOS_089]
    exogenas = dataset.exogenas
    if candidatos is None and exogenas is not None and len(exogenas.temperatura):
        nombres.append(CON_TEMPERATURA)
    pedidos_exo = [c for c in nombres if c in METODOS_EXOGENOS]
    metodos_de = None
    al_corte: dict[int, dict[str, Any]] = {}
    emision: dict[str, Any] | None = None
    if exogenas_anuales is None:
        if pedidos_exo:
            raise ProyeccionError(f'{", ".join(pedidos_exo)} necesitan el registro de PBI y población: no se compite con cifras supuestas')
        resumen_exo: dict[str, Any] = {'usado': False, 'motivo': 'sin registro de PBI y población: compiten los métodos sin exógenas'}
    else:
        if not str(region or '').strip():
            raise ProyeccionError('con el registro de PBI y población hace falta la región del estudio: no se elige una por defecto')
        finales = [int(_mes(t[np.isfinite(y)][-1:])[0]) for t, y in (arreglos(o) for o in dataset.objetivos if len(o.curva)) if np.isfinite(y).any()]
        if not finales:
            raise ProyeccionError('ningún objetivo con datos: no hay corte para el PBI y la población')
        corte_emision = _fecha(corte_exogenas, 'corte de las exógenas') if corte_exogenas is not None else _fin_de_mes(max(finales))
        emision = exogenas_al_corte(exogenas_anuales, str(region), corte_emision)
        if candidatos is None:
            nombres.extend(METODOS_EXOGENOS)

        def metodos_de(origen: int) -> dict[str, Callable]:
            if origen not in al_corte:
                al_corte[origen] = exogenas_al_corte(exogenas_anuales, str(region), min(_fin_de_mes(origen), corte_emision))
            return {n: metodo_exogeno(n, al_corte[origen]['niveles']) for n in METODOS_EXOGENOS}

        resumen_exo = {**exogenas_anuales.resumen(), 'usado': True, 'region': emision['region'], 'corte_emision': emision['corte'],
                       'rechazadas_emision': emision['rechazadas'], 'sin_ancla_emision': emision['sin_ancla'], 'resolucion': RESOLUCION_EXOGENAS,
                       'regla_asof': 'cada origen usa solo lo publicado hasta el último día de su mes, y de cada año la última cifra publicada'}

    def exogenas_formato(corte: date) -> dict[str, Callable]:
        niveles = exogenas_al_corte(exogenas_anuales, str(region), min(corte, _fecha(emision['corte'])))['niveles']
        return {n: metodo_exogeno(n, niveles) for n in METODOS_EXOGENOS}

    salida: dict[str, Any] = {'regla': dict(REGLA), 'semilla': semilla, 'paso_meses': paso_meses, 'candidatos': nombres, 'modelos': list(modelos), 'grupos': {}}
    salida['formato_01'] = (medir_formato_01(formato_01, exogenas_formato if emision is not None else None) if formato_01
                            else {'usado': False, 'motivo': 'la empresa no da Formato 01 con años completos', 'anios_validados': 0})
    if clases is None:
        # Sin libros de clientes no hay escaladas (089:RF-73): se proyecta el alimentador entero y sus cargas se reparten (RF-12).
        clases = CLASES if any(o.clase == 'escaladas' for o in dataset.objetivos) else (*CLASES, 'cabecera')
    por_grupo: dict[tuple[str, str], list[Objetivo]] = {}
    for o in dataset.objetivos:
        if o.clase in clases and o.magnitud in MAGNITUDES and len(o.curva):
            por_grupo.setdefault((o.clase, o.magnitud), []).append(o)
    for (clase, magnitud), objetivos in sorted(por_grupo.items()):
        log(f'Competición {clase}|{magnitud}: {len(objetivos)} objetivos')
        grupo = _competir_grupo(objetivos, nombres, modelos, paso_meses=paso_meses, semilla=semilla, exogenas=exogenas, ajustes=ajustes, fabrica=fabrica, log=log,
                                metodos_de=metodos_de)
        if emision is not None:
            grupo['elasticidad_pbi_emision'] = _elasticidad_de(grupo.get('historia_anual') or {}, emision['niveles'])
        salida['grupos'][f'{clase}|{magnitud}'] = {'clase': clase, 'magnitud': magnitud, **grupo}
    if emision is not None:
        resumen_exo['rechazadas_por_origen'] = {_rotulo(o): len(v['rechazadas']) for o, v in sorted(al_corte.items())}
    salida['exogenas_anuales'] = resumen_exo
    return sin_infinitos(salida)


def _elasticidad_de(historia: Mapping[str, Mapping[int, float]], niveles: Mapping[str, Mapping[int, float]]) -> dict[str, Any]:
    """La elasticidad que usará la emisión, medida con toda la historia del grupo y lo publicado hasta el corte (031:RF-23)."""
    hist = {int(a): float(v) for a, v in (historia.get('maxima') or {}).items()}
    if not hist:
        return {'elasticidad': None, 'motivo': 'el grupo no tiene años comparables'}
    try:
        _s, _f, e = _proyeccion_exogena(ELASTICIDAD, niveles, hist, max(hist), [max(hist)])
    except MercadoError as exc:
        return {'elasticidad': None, 'motivo': str(exc)}
    return {'elasticidad': e, 'anios': sorted(hist)}


# --------------------------------------------------------------------------- Formato 01 desde la cabecera
@dataclass(frozen=True)
class AnioFormato:
    """Un año de un sistema: sus meses medidos dicen si se puede leer como año entero (031:RF-15)."""

    anio: int
    meses: tuple[int, ...]
    completo: bool
    mwh_medidos: float
    mw: float | None
    alimentadores: tuple[str, ...]
    mwh_mismos_meses: float | None = None
    mismos_meses: tuple[int, ...] = ()
    tasa_mismos_meses: float | None = None
    alimentadores_del_sistema: int = 0
    comparados: int = 0


@dataclass(frozen=True)
class SistemaFormato:
    codigo: str
    nombre: str
    sector: str
    empresa: str
    anios: tuple[AnioFormato, ...]


def _energia_mensual(serie: _Serie) -> dict[int, float]:
    """La media medida por las horas del mes: un tramo limpiado no cuenta como cero, y el libro dice la cobertura."""
    return {m: v * _registros_del_mes(m) / 4 / 1000 for m, v in serie.meses.media.items()}


def _mw_coincidente(series: Sequence[_Serie], anio: int, medidos: Mapping[str, set[int]]) -> float | None:
    """La máxima de la suma, solo en instantes con todos los alimentadores medidos en ese mes: con uno de menos, la suma no es el sistema."""
    import pandas as pd

    maximo = None
    for cal in range(1, 13):
        mes = (anio - 1970) * 12 + cal - 1
        vivos = [s for s in series if mes in medidos[s.nombre]]
        if not vivos:
            continue
        partes = []
        for s in vivos:
            a, b = np.searchsorted(s.t, [_inicio(mes), _inicio(mes + 1)])
            partes.append(pd.Series(s.y[a:b], index=s.t[a:b]))
        suma = pd.concat(partes, axis=1, join='inner').sum(axis=1)
        if len(suma):
            maximo = max(maximo or 0.0, float(suma.max()))
    return None if maximo is None else maximo / 1000


#: 031:RF-38: RM N.° 428 del MEM (metodología del PIDE), art. 7.2: el histórico son los últimos 10 años, que terminan en el año base (año 00).
ANIOS_DE_HISTORICO = 10


def ventana_historica(anio_base: int) -> range:
    """031:RF-38 (art. 7.2): los años calendario del histórico del PIDE, del año base menos nueve al año base."""
    return range(int(anio_base) - ANIOS_DE_HISTORICO + 1, int(anio_base) + 1)


def formato_01_de_cabecera(objetivos: Iterable[Objetivo], *, sistema_de: Mapping[str, str], sistemas: Mapping[str, Mapping[str, str]] | None = None,
                           empresa: str = '', anio_base: int | None = None) -> list[SistemaFormato]:
    """La tabla del Formato 01 de cada sistema con la medición de cabecera, sin decir nunca más de lo medido (031:RF-15).

    La comparación entre años va por pares (alimentador, mes) comunes: en un sistema real, 3 de sus 18 alimentadores traían dos
    años y los demás solo el último, y sumar lo de cada año daba +334 %. Por eso tampoco es «año completo» el que tiene sus 12 meses
    con solo una parte de los alimentadores del sistema. Con ``anio_base``, solo los años de :func:`ventana_historica` (RF-38).
    """
    ventana = set(ventana_historica(anio_base)) if anio_base is not None else None
    por_sistema: dict[str, list[_Serie]] = {}
    for o in objetivos:
        if o.clase == 'cabecera' and o.magnitud == 'kW' and sistema_de.get(o.ident):
            s = _serie(o)
            if s.meses.media:
                por_sistema.setdefault(sistema_de[o.ident], []).append(s)
    salida = []
    for codigo in sorted(por_sistema):
        series = por_sistema[codigo]
        energia = {s.nombre: _energia_mensual(s) for s in series}
        medidos = {s.nombre: set(s.meses.media) for s in series}
        pares: dict[int, dict[tuple[str, int], float]] = {}
        for nombre, valores in energia.items():
            for m, v in valores.items():
                if ventana is None or _anio(m) in ventana:
                    pares.setdefault(_anio(m), {})[(nombre, _calendario(m))] = v
        anios_lista = sorted(pares)
        if not anios_lista:
            continue
        todos = set.intersection(*(set(pares[a]) for a in anios_lista))
        del_sistema = max(1, sum(1 for c in sistema_de.values() if c == codigo))
        filas = []
        for i, anio in enumerate(anios_lista):
            de_este = pares[anio]
            meses = tuple(sorted({c for _n, c in de_este}))
            alimentadores = tuple(sorted({n.split(':')[1] for n, _c in de_este}))
            completo = len(meses) == 12 and len(de_este) == 12 * del_sistema
            tasa = None
            if i:
                comunes = set(pares[anios_lista[i - 1]]) & set(de_este)
                previo = sum(pares[anios_lista[i - 1]][k] for k in comunes)
                if comunes and previo > 0:
                    tasa = (sum(de_este[k] for k in comunes) / previo) ** (1 / (anio - anios_lista[i - 1])) - 1
            filas.append(AnioFormato(anio, meses, completo, sum(de_este.values()), _mw_coincidente(series, anio, medidos), alimentadores,
                                     sum(de_este[k] for k in todos) if todos else None, tuple(sorted({c for _n, c in todos})), tasa,
                                     del_sistema, len({n for n, _c in todos})))
        datos = dict((sistemas or {}).get(codigo) or {})
        salida.append(SistemaFormato(codigo, str(datos.get('nombre') or codigo), str(datos.get('sector') or ''), empresa, tuple(filas)))
    return salida


COLUMNAS_FORMATO = ('Año', 'N.°', 'MW.h', 'Tasa (%)', 'MW', 'Base de los MW.h', 'Meses medidos', 'N.° de meses', 'Año completo', 'MW.h de los meses medidos',
                    'Meses comparados', 'MW.h de los meses comparados', 'Alimentadores medidos', 'Alimentadores del sistema')


def _lista_de_meses(meses: Iterable[int]) -> str:
    return ','.join(f'{m:02d}' for m in meses)


def escribir_formato_01(ruta: Path | str, sistemas: Sequence[SistemaFormato]) -> Path:
    """Una hoja por sistema, con los rótulos que lee ``leer_formato_01``.

    Si todos los años son enteros, «MW.h» es la energía de cada año. Si alguno no lo es, «MW.h» es la de los mismos meses y
    alimentadores en todos, y la columna de la base lo dice: es lo único que se puede comparar, y el lector no ve una caída ni un salto
    que no ocurrieron. Un único año incompleto, sin nada con que compararlo, va vacío. Lo medido de cada año sigue en su propia columna.
    """
    from openpyxl import Workbook

    if not sistemas:
        raise ProyeccionError('ningún sistema con medición de cabecera para el Formato 01')
    libro = Workbook()
    libro.remove(libro.active)
    for s in sistemas:
        hoja = libro.create_sheet(re.sub(r'[\\/*?:\[\]]', '_', s.codigo)[:31])
        for fila in (('Formato N.° 01 construido con la medición de cabecera (031:RF-15)',), ('Empresa',), ('Nombre:', s.empresa),
                     ('Sistema Eléctrico',), ('Código:', s.codigo), ('Nombre:', s.nombre), ('Sector:', s.sector),
                     ('Energía de cada mes: media medida por las horas del mes; un mes con menos de la mitad de sus registros no cuenta.',), COLUMNAS_FORMATO, ('Histórico',)):
            hoja.append(list(fila))
        enteros = all(a.completo for a in s.anios)
        for i, a in enumerate(s.anios, start=1):
            if enteros:
                mwh, base = a.mwh_medidos, 'año entero'
            elif len(s.anios) >= 2 and a.mwh_mismos_meses:
                mwh, base = a.mwh_mismos_meses, f'solo meses {_lista_de_meses(a.mismos_meses)}, de {a.comparados} de {a.alimentadores_del_sistema} alimentadores: no es el año entero'
            else:
                mwh, base = None, 'año incompleto sin otro con que compararlo'
            hoja.append([str(a.anio), i, mwh, None if a.tasa_mismos_meses is None else 100 * a.tasa_mismos_meses, a.mw if a.completo else None, base,
                         _lista_de_meses(a.meses), len(a.meses), 'sí' if a.completo else 'no', a.mwh_medidos, _lista_de_meses(a.mismos_meses), a.mwh_mismos_meses,
                         ','.join(a.alimentadores), a.alimentadores_del_sistema])
    ruta = Path(ruta)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    with staging_publicacion(ruta) as tmp:
        libro.save(tmp)
        tmp.replace(ruta)
    return ruta


#: 031:RF-39: RM N.° 428 del MEM (metodología del PIDE), art. 7.8 y Tabla N.° 1: los años del resumen de la proyección.
ANIOS_TABLA_N1 = (0, 4, 8, 12, 16, 20)


def proyeccion_por_sistema(datos: Mapping[str, Any], sistemas: Sequence[SistemaFormato], *, sistema_de: Mapping[str, str],
                           anio_00: int, anio_medido: int, anio_fin: int = 20) -> list[dict[str, Any]]:
    """031:RF-39 (art. 7.4, 7.7 y 7.8): energía (MW.h), demanda máxima (MW) y factor de carga de cada sistema, del año 00
    a ``anio_fin``, a nivel de lo que entra en media tensión.

    La máxima medida del sistema en ``anio_medido`` (coincidente, del Formato 01 de cabecera, solo si es año completo) se
    lleva a cada año con la suma de la demanda proyectada de sus cargas frente a la medida (``p_base_kw``). El factor de
    carga y el de coincidencia (art. 7.7) son los medidos en ese año y se mantienen: se dicen, no se inventan otros. Un
    sistema sin año completo medido no tiene fila: se dice por qué.
    """
    salida = []
    for sistema in sistemas:
        alimentadores = {a for a, s in sistema_de.items() if s == sistema.codigo}
        medido = next((a for a in sistema.anios if a.anio == int(anio_medido)), None)
        base_kw, por_anio = 0.0, {}
        for fila in (*datos.get('filas_corto_plazo', ()), *datos.get('filas', ())):
            if fila.get('alimentador') not in alimentadores:
                continue
            if fila.get('anio') == 1:
                base_kw += float(fila.get('p_base_kw') or 0.0)
            por_anio[int(fila['anio_calendario'])] = por_anio.get(int(fila['anio_calendario']), 0.0) + float(fila['p_kw'])
        fila_sistema = {'codigo': sistema.codigo, 'nombre': sistema.nombre, 'sector': sistema.sector, 'anio_00': int(anio_00),
                        'anio_medido': int(anio_medido), 'anios': {}, 'avisos': []}
        if medido is None or not medido.completo or not medido.mw or not medido.mwh_medidos:
            fila_sistema['avisos'].append(f'{sistema.codigo}: sin año {anio_medido} completo medido en cabecera; la Tabla N.° 1 '
                                          'no se encadena con lo medido')
            salida.append(fila_sistema)
            continue
        if base_kw <= 0:
            fila_sistema['avisos'].append(f'{sistema.codigo}: la proyección no trae sus cargas con la P medida de la que parten')
            salida.append(fila_sistema)
            continue
        factor_carga = medido.mwh_medidos / (8760.0 * medido.mw)
        fila_sistema.update(factor_carga=round(factor_carga, 4), factor_coincidencia=round(medido.mw / (base_kw / 1000), 4))
        for k in range(0, int(anio_fin) + 1):
            anio = int(anio_00) + k
            if anio == int(anio_medido):
                mw, origen = medido.mw, 'medido'
            elif anio in por_anio:
                mw, origen = medido.mw * por_anio[anio] / base_kw, 'proyectado'
            else:
                continue
            fila_sistema['anios'][k] = {'anio_calendario': anio, 'mw': round(mw, 4), 'mwh': round(mw * 8760.0 * factor_carga, 1),
                                        'factor_carga': round(factor_carga, 4), 'origen': origen}
        faltan = [k for k in range(0, int(anio_fin) + 1) if k not in fila_sistema['anios']]
        if faltan:
            fila_sistema['avisos'].append(f"{sistema.codigo}: sin demanda en los años {', '.join(f'{k:02d}' for k in faltan)}")
        salida.append(fila_sistema)
    return salida


def tabla_n1(por_sistema: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """031:RF-39 (art. 7.8): la Tabla N.° 1, resumen de la energía (MW.h) y la demanda máxima (MW) de cada sistema en los
    años 00, 04, 08, 12, 16 y 20, con su fila «Total». Un año que falta queda vacío, no en cero."""
    columnas = (['Código', 'Nombre', 'Sector'] + [f'Energía (MW.h) Año {k:02d}' for k in ANIOS_TABLA_N1]
                + [f'Demanda Máxima (MW) Año {k:02d}' for k in ANIOS_TABLA_N1])
    filas, totales = [], {('mwh', k): [] for k in ANIOS_TABLA_N1} | {('mw', k): [] for k in ANIOS_TABLA_N1}
    for s in por_sistema:
        anios = s.get('anios') or {}
        valores = {(c, k): (anios.get(k) or {}).get(c) for c in ('mwh', 'mw') for k in ANIOS_TABLA_N1}
        for clave, v in valores.items():
            totales[clave].append(v)
        filas.append([s['codigo'], s.get('nombre') or s['codigo'], s.get('sector') or '']
                     + [valores[('mwh', k)] for k in ANIOS_TABLA_N1] + [valores[('mw', k)] for k in ANIOS_TABLA_N1])
    total = ['Total', '', ''] + [None if not v or None in v else round(sum(v), 4)
                                 for v in [totales[('mwh', k)] for k in ANIOS_TABLA_N1] + [totales[('mw', k)] for k in ANIOS_TABLA_N1]]
    return {'columnas': columnas, 'filas': filas + [total],
            'nota': 'La información corresponde a lo ingresado a media tensión (RM N.° 428 del MEM (metodología del PIDE), Tabla N.° 1).'}


def leer_meses_formato_01(ruta: Path | str) -> dict[str, dict[int, dict[str, Any]]]:
    """Los meses y lo comparable de cada año de un libro construido: lo que ``SerieMercado`` no guarda."""
    from openpyxl import load_workbook

    libro = load_workbook(ruta, read_only=True, data_only=True)
    salida: dict[str, dict[int, dict[str, Any]]] = {}
    for nombre in libro.sheetnames:
        filas = list(libro[nombre].iter_rows(values_only=True))
        cab = next((f for f in filas if f and f[0] == 'Año' and 'Meses medidos' in f), None)
        if cab is None:
            continue
        pos = {c: i for i, c in enumerate(cab) if c}
        for f in filas:
            if f and re.fullmatch('(19|20)[0-9]{2}', str(f[0] or '')):
                salida.setdefault(nombre, {})[int(f[0])] = {
                    'meses': [int(x) for x in str(f[pos['Meses medidos']] or '').split(',') if x], 'completo': f[pos['Año completo']] == 'sí',
                    'mwh_medidos': f[pos['MW.h de los meses medidos']], 'meses_comparados': [int(x) for x in str(f[pos['Meses comparados']] or '').split(',') if x],
                    'mwh_comparados': f[pos['MW.h de los meses comparados']], 'tasa_pct': f[pos['Tasa (%)']], 'base': f[pos['Base de los MW.h']],
                    'alimentadores': str(f[pos['Alimentadores medidos']] or '').split(','), 'alimentadores_del_sistema': f[pos['Alimentadores del sistema']]}
    return salida


# --------------------------------------------------------------------------- emisión
@dataclass(frozen=True)
class Carga:
    """Una carga del estudio con su identidad completa; ``serie`` es su código de cliente, si lo tiene (031:RF-12)."""

    carga: str
    alimentador: str
    potencia_kva: float | None = None
    serie: str | None = None


def _instantes_de_maxima(cabecera: _Serie | None) -> np.ndarray:
    """Los instantes más altos del alimentador en sus 12 últimos meses, de mayor a menor."""
    if cabecera is None or not len(cabecera.t):
        return np.zeros(0, dtype='datetime64[ns]')
    desde = cabecera.t[-1] - np.timedelta64(365, 'D')
    t, y = cabecera.t[cabecera.t >= desde], cabecera.y[cabecera.t >= desde]
    orden = np.lexsort((t, -y))
    return t[orden][:INSTANTES_DE_MAXIMA]


def _resumen_del_ciclo(ciclo: Mapping[str, Any] | None, anclados: Sequence[str]) -> dict[str, Any]:
    """Lo que la evaluación anota del ciclo común (031:RF-10): la versión usada y los objetivos que parten de ella."""
    if ciclo is None:
        return {'usado': False, 'motivo': 'no se consultó el ciclo común'}
    resumen = {k: v for k, v in ciclo.items() if k != 'maximas'}
    if ciclo.get('usado'):
        resumen['objetivos_anclados'] = sorted(set(anclados))
        if not anclados:
            resumen.update(usado=False, motivo='el ganador publicado no trae ninguno de estos objetivos: el año base parte de lo medido')
    return resumen


def _base(serie: _Serie, instantes: np.ndarray) -> tuple[float, str, str] | None:
    """El valor medido en el primer instante de máxima del alimentador que la serie tiene; ninguno se rellena (031:RF-5)."""
    if not len(serie.t):
        return None
    pos = np.searchsorted(serie.t, instantes)
    pos = np.minimum(pos, len(serie.t) - 1)
    aciertos = np.flatnonzero(serie.t[pos] == instantes) if len(instantes) else np.zeros(0, dtype=int)
    if len(aciertos):
        i = pos[aciertos[0]]
        return float(serie.y[i]), str(serie.t[i])[:19], 'coincidente con la máxima del alimentador'
    desde = serie.t[-1] - np.timedelta64(365, 'D')
    ventana = np.flatnonzero(serie.t >= desde)
    i = ventana[int(np.argmax(np.abs(serie.y[ventana])))]
    return float(serie.y[i]), str(serie.t[i])[:19], 'máxima propia: no tiene dato en las máximas del alimentador'


def _razones_exogenas(ganador: str, hist: Mapping[int, float], hasta: int, exogenas: Mapping[str, Any] | None) -> tuple[dict[int, float], int, str]:
    """Lo que da un ganador exógeno con lo publicado hasta el corte de emisión, hasta el último año con cifras (031:RF-22).

    Sin el primer año no se emite con otro método en su nombre: se dice qué falta.
    """
    if exogenas is None:
        raise ProyeccionError(f'el ganador {ganador} necesita el registro de PBI y población con que compitió')
    ultimo = max(hist)
    try:
        razones, faltan, _e = _proyeccion_exogena(ganador, exogenas['niveles'], hist, ultimo, range(ultimo, hasta + 1))
    except MercadoError as exc:
        raise ProyeccionError(f"{ganador} (región {exogenas['region']}, publicado hasta {exogenas['corte']}): {exc}") from exc
    disponibles = max(razones) - ultimo
    if disponibles < 1:
        raise ProyeccionError(f"{ganador} ganó, pero faltan {faltan[0]} en {exogenas['region']} publicados hasta {exogenas['corte']}: "
                              'no se inventan; cargue la cifra publicada o compita sin exógenas')
    nota = '' if not faltan else (f"PBI y población publicados hasta {exogenas['corte']} llegan a {ultimo + disponibles} (faltan {faltan[0]}); "
                                  'después, la tasa de largo plazo')
    return razones, disponibles, nota


def _factores_de(nombre: str, grupo: Mapping[str, Any], formato: Mapping[str, Any] | None, serie_formato: SerieMercado | None,
                 hasta: int, exogenas: Mapping[str, Any] | None = None) -> tuple[dict[int, float], str, bool, int | None]:
    """El factor de cada año adelante: el crecimiento del grupo con el ganador o, sin él, el nivel del año que sigue y lo que diga el Formato 01.

    El cuarto valor es el último año adelante que el ganador exógeno puede dar con lo publicado (031:RF-22); ``None`` si no aplica.
    """
    ganador = grupo['ganador']
    usar_cola = bool(formato and formato.get('usado') and serie_formato is not None)
    nota = ''
    limite: int | None = None
    if ganador == REFERENCIA_SIN_DOS_ANIOS:
        factores = dict.fromkeys(range(1, hasta + 1), 1.0)
    elif ganador in METODOS_EXOGENOS:
        hist = {int(a): v for a, v in (grupo.get('historia_anual') or {}).get('maxima', {}).items()}
        if not hist:
            raise ProyeccionError(f'el grupo de {nombre} no tiene años comparables para {ganador}')
        ultimo = max(hist)
        razones, limite, nota = _razones_exogenas(ganador, hist, ultimo + hasta, exogenas)
        factores = {k: razones[ultimo + min(k, limite)] / hist[ultimo] for k in range(1, hasta + 1)}
    elif _familia(ganador) == 'anual':
        hist = {int(a): v for a, v in (grupo.get('historia_anual') or {}).get('maxima', {}).items()}
        try:
            ultimo = max(hist)
            razones = _razones_anuales(ganador, hist, ultimo + hasta)
            factores = {k: razones[ultimo + k] / hist[ultimo] for k in range(1, hasta + 1)}
        except (MercadoError, ValueError):
            factores = dict.fromkeys(range(1, hasta + 1), 1.0)
            nota = f'el grupo de {nombre} no da para {ganador}: su nivel se mantiene'
    else:
        primero = float((grupo.get('factor_primer_anio') or {}).get(nombre, 1.0))
        factores = dict.fromkeys(range(1, hasta + 1), primero)
        nota = f'{ganador} no trae tendencia: después del primer año su nivel se mantiene'
    if usar_cola:
        hist = dict(serie_formato.historico)
        ultimo = max(hist)
        if formato['ganador'] in METODOS_EXOGENOS:
            cola, alcance, nota_exo = _razones_exogenas(formato['ganador'], hist, ultimo + hasta, exogenas)
            limite = alcance                  # desde el segundo año manda la cola: el año 1 ya viene del grupo
        else:
            cola, nota_exo = METODOS_ANUALES[formato['ganador']](hist, ultimo, range(ultimo, ultimo + hasta + 1)), ''
            limite = None                     # la cola da todos los años: lo exógeno del grupo solo pone el primero
        for k in range(2, hasta + 1):
            factores[k] = factores[1] * cola[min(ultimo + k, max(cola))] / cola[ultimo + 1]
        nota = ' · '.join(x for x in (f"desde el segundo año, {formato['ganador']} del Formato 01 de la empresa", nota_exo) if x)
    return factores, nota, usar_cola, limite


def tasa_de_largo_plazo() -> float:
    """La tasa del perfil: la que el usuario eligió para el largo plazo (042:RF-86); sin ella, el error con la clave (086:RF-177)."""
    from ..dominio.perfil_empresa import datos_perfil, exigir_del_perfil

    return float(exigir_del_perfil(datos_perfil(), 'planificacion.crecimiento_demanda_anual'))


def _con_cola(factores: Mapping[int, float], validados: int, tasa: float) -> dict[int, float]:
    """031:RF-16: tras el último año validado, la tasa de largo plazo sobre lo pronosticado.

    Un sistema real: la tasa medida de un solo cruce entre años, seguida 20 años, daba 13 365 MW y multiplicaba por 261 la
    demanda. Las métricas eligen hasta donde hay con qué medir; más allá no hay nada que las respalde.
    """
    ancla = max(1, validados)
    return {k: f if k <= ancla else factores[ancla] * (1 + tasa) ** (k - ancla) for k, f in factores.items()}


def _banda_de(grupo: Mapping[str, Any], k: int) -> tuple[float, float, bool] | None:
    """Los cuantiles medidos a ese año o, sin ellos, los del último año medido abiertos con la raíz del tiempo, y lo dice."""
    banda = grupo.get('banda') or {}
    propia = banda.get(str(k))
    if propia and propia['n'] >= MIN_ERRORES_BANDA:
        return propia['q05'], propia['q95'], False
    medidos = [int(a) for a, v in banda.items() if v['n'] >= MIN_ERRORES_BANDA]
    if not medidos:
        return None
    ultimo = max(medidos)
    escala = math.sqrt(k / ultimo)
    return banda[str(ultimo)]['q05'] * escala, banda[str(ultimo)]['q95'] * escala, True


def _limites(valor: float, banda: tuple[float, float, bool] | None) -> tuple[float | None, float | None]:
    if banda is None:
        return None, None
    a, b = valor + abs(valor) * banda[0], valor + abs(valor) * banda[1]
    return min(a, b), max(a, b)


def aceptacion(validado: int, horizonte: int, orden: Mapping[str, Any] | None) -> tuple[str, dict[str, Any]]:
    """031:RF-7 — aceptada por orden expresa o por validar todo el horizonte, y dice cuál; una orden no oculta lo que falta."""
    if validado >= horizonte:
        return 'aceptado', {'via': 'validacion_completa', 'anios_sin_validar': 0}
    if orden:
        if not str(orden.get('operador') or '').strip():
            raise ProyeccionError('la orden de aceptar debe decir quién la da')
        return 'aceptado', {'via': 'orden_operador', 'operador': str(orden['operador']).strip(), 'motivo': str(orden.get('motivo') or ''),
                            'fecha': str(orden.get('fecha') or ''), 'anios_sin_validar': horizonte - validado}
    return 'sin_aceptar', {'via': None, 'anios_sin_validar': horizonte - validado,
                           'falta': f'validados {validado} de {horizonte} años: hace falta la orden expresa del operador'}


#: 031:RF-10: la etapa del ciclo común (050) en que compiten los modelos de pronóstico (GRU, N-HiTS, TFT y PatchTST).
FAMILIA_PRONOSTICO = 'gru'


#: 089:RF-135: las clases y magnitudes que la etapa de las familias vinculadas registra por espacio (050:RF-60).
GRUPOS_DEL_REGISTRO = tuple((clase, magnitud) for clase in ('cabecera', 'cliente', 'escaladas') for magnitud in MAGNITUDES)
#: 089:RF-135: la emisión de un método de perfil es la del día siguiente al último dato, como la del ganador del ciclo
#: común (046:RF-19: ``temporal_entrenamiento`` toma la máxima de los pasos de un día desde su última emisión).
DIAS_DE_EMISION = 1


def ganador_del_registro(espacio: str | None, *, registro: Any = None) -> dict[str, Any]:
    """089:RF-135, RF-136: sin conjunto del 050, el pronóstico activo del espacio en 043, por clase y magnitud.

    Auditoría del 06-12: con 113:RF-94 el ciclo 050 no entrena en el equipo y nunca publica conjunto, y lo aprobado del
    pronóstico quedaba en ``pronostico_<clase>_<mag>_<huella>`` sin que la proyección lo leyera. De cada registro activo
    se toma su emisión si la trae (``pronostico.json`` con ``maximas``, la de un modelo de Colab) o, si su método es un
    perfil de la 089, se emite en la CPU con :func:`completar_ciclo`: un perfil es una fórmula sobre lo medido y emitirlo
    no entrena nada (113:RF-94). Reentrenar aquí una red de Colab sí lo haría, y sin sus pesos no se reabre: ese grupo
    parte de lo medido y lo dice.
    """
    if not espacio:
        return {'usado': False, 'motivo': 'sin conjunto del ciclo común, y la proyección no está en un espacio de la web '
                                          'con registro de pronóstico: el año base parte de lo medido'}
    from ..aplicacion.aprendizaje_continuo import nombre_pronostico
    from ..aplicacion.conjuntos_aprendizaje import registro_comun

    reg = registro_comun(registro)
    grupos: dict[str, dict[str, Any]] = {}
    maximas: dict[str, float] = {}
    motivos: list[str] = []
    for clase, magnitud in GRUPOS_DEL_REGISTRO:
        nombre = nombre_pronostico(espacio, clase, magnitud)
        try:
            activo = reg.activo(nombre)
            if activo is None:
                continue
            detalle = reg.detalle(nombre, activo['candidate_id'])           # comprueba las huellas de sus artefactos
        except (OSError, ValueError, KeyError) as exc:
            motivos.append(f'{clase} {magnitud}: el registro {nombre} no se lee ({exc})')
            continue
        manifiesto = detalle.get('model_manifest') or {}
        metodo = str(manifiesto.get('metodo') or '')
        grupo = {'registro': nombre, 'candidate_id': activo['candidate_id'], 'metodo': metodo,
                 'tipo': manifiesto.get('tipo'), 'origen': manifiesto.get('origen')}
        emision = Path(detalle['path']) / 'artifacts' / 'pronostico.json'
        if emision.is_file():
            try:
                traidas = {str(n): float(m['valor'])
                           for n, m in (json.loads(emision.read_text(encoding='utf-8')).get('maximas') or {}).items()}
            except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
                motivos.append(f'{clase} {magnitud}: la emisión de {metodo} no se lee ({exc}): parte de lo medido')
                continue
            maximas.update({n: v for n, v in traidas.items() if math.isfinite(v)})
            grupo['emision'] = 'traida'
        elif metodo in METODOS_089 or metodo == CON_TEMPERATURA:
            grupo['emision'] = 'perfil_en_cpu'
        else:
            motivos.append(f'{clase} {magnitud}: el modelo {metodo or "sin método"} aprobado en {nombre} no trae su '
                           'emisión con las máximas ni pesos que reabrir aquí: ese grupo parte de lo medido')
            continue
        grupos[f'{clase}|{magnitud}'] = grupo
    if not grupos:
        return {'usado': False, 'motivos': motivos,
                'motivo': f'sin conjunto del ciclo común ni pronóstico activo usable en el registro del espacio {espacio}: '
                          'el año base parte de lo medido'}
    huella = hashlib.sha256(json.dumps({k: g['candidate_id'] for k, g in grupos.items()},
                                       sort_keys=True).encode('utf-8')).hexdigest()
    metodos = sorted({g['metodo'] for g in grupos.values()})
    return {'usado': True, 'origen': 'registro_pronostico', 'espacio': espacio, 'candidate_id': huella,
            'modelo_registro': 'pronostico_*', 'algorithm': metodos[0] if len(metodos) == 1 else 'por grupo',
            'grupos': grupos, 'motivos': motivos, 'maximas': maximas}


def completar_ciclo(ciclo: Mapping[str, Any] | None, dataset: Dataset) -> Mapping[str, Any] | None:
    """089:RF-135: las máximas de los grupos del registro con un método de perfil, emitidas en la CPU con lo medido.

    Cada objetivo de su clase y magnitud, con su curva entera hasta su último dato y la máxima de su día siguiente; un
    objetivo que su método no puede emitir (sin temperatura, sin historia) se queda con lo medido y se dice."""
    if not ciclo or not ciclo.get('usado') or ciclo.get('origen') != 'registro_pronostico':
        return ciclo
    por_emitir = {k: g for k, g in (ciclo.get('grupos') or {}).items() if g.get('emision') == 'perfil_en_cpu'}
    if not por_emitir:
        return ciclo
    maximas, motivos = dict(ciclo.get('maximas') or {}), list(ciclo.get('motivos') or [])
    paso = np.timedelta64(15, 'm')
    for o in dataset.objetivos:
        grupo = por_emitir.get(f'{o.clase}|{o.magnitud}')
        if grupo is None or not len(o.curva) or o.nombre in maximas:
            continue
        t, y = arreglos(o)
        futuro = np.arange(t[-1] + paso, t[-1] + np.timedelta64(DIAS_DE_EMISION, 'D') + np.timedelta64(1, 'm'), paso)
        try:
            camino = np.asarray(predecir(grupo['metodo'], t, y, futuro, dataset.exogenas), dtype=float)
        except (ValueError, KeyError, IndexError) as exc:
            motivos.append(f'{o.nombre}: {grupo["metodo"]} no se emite ({exc}): parte de lo medido')
            continue
        if camino.size and np.isfinite(camino).any():
            maximas[o.nombre] = float(np.nanmax(camino))
    return {**ciclo, 'maximas': maximas, 'motivos': motivos}


def ganador_del_ciclo(*, en_uso: Callable[[str], Mapping[str, Any] | None] | None = None, espacio: str | None = None,
                      registro: Any = None) -> dict[str, Any]:
    """El ganador de pronóstico que publicó el ciclo común: su versión y las máximas de su emisión (031:RF-10).

    Lo da el conjunto activo del 050 (``miembro_en_uso``), nunca el último candidato suelto. Si no se puede leer,
    devuelve ``usado: False`` con el motivo, y el año base parte de lo medido. Sin conjunto publicado, el pronóstico
    activo del ``espacio`` en el registro 043 (089:RF-135, :func:`ganador_del_registro`).
    """
    from ..aplicacion.conjuntos_aprendizaje import miembro_en_uso
    from ..dominio.contratos_aprendizaje import CicloBloqueado
    try:
        miembro = (en_uso or miembro_en_uso)(FAMILIA_PRONOSTICO)
    except (CicloBloqueado, OSError, ValueError) as exc:
        return {'usado': False, 'motivo': f'el conjunto del ciclo común no se lee ({exc}): el año base parte de lo medido'}
    if miembro is None:
        if espacio is None:
            return {'usado': False, 'motivo': 'el ciclo común no ha publicado un ganador de pronóstico: el año base parte de lo medido'}
        return ganador_del_registro(espacio, registro=registro)
    detalle = miembro['detalle']
    version = {'conjunto_id': miembro['conjunto_id'], 'candidate_id': miembro['candidate_id'],
               'modelo_registro': miembro['modelo_registro'],
               'algorithm': (detalle.get('model_manifest') or {}).get('algorithm')}
    try:
        emision = json.loads((Path(detalle['path']) / 'artifacts' / 'pronostico.json').read_text(encoding='utf-8'))
        maximas = {str(n): float(m['valor']) for n, m in (emision.get('maximas') or {}).items()}
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        return {'usado': False, **version,
                'motivo': f'el ganador publicado no trae su emisión legible ({exc}): el año base parte de lo medido'}
    maximas = {n: v for n, v in maximas.items() if math.isfinite(v)}
    return {'usado': True, **version, 'clase': emision.get('clase'), 'maximas': maximas}


def _anclar_al_ciclo(base_p: tuple[float, str, str], base_q: tuple[float, str, str], nombre_p: str, nombre_q: str,
                     ciclo: Mapping[str, Any] | None) -> tuple[tuple[float, str, str], tuple[float, str, str], bool]:
    """El año base parte de la emisión del ganador publicado si trae al objetivo; la Q, la suya o en la misma proporción
    que la P (031:RF-10). Sin él, lo medido sigue tal cual."""
    maximas = (ciclo.get('maximas') or {}) if ciclo and ciclo.get('usado') else {}
    if nombre_p not in maximas:
        return base_p, base_q, False
    rotulo = f"ganador publicado del ciclo común ({str(ciclo['candidate_id'])[:12]})"
    grupo = (ciclo.get('grupos') or {}).get(f"{nombre_p.split(':', 1)[0]}|{nombre_p.rsplit(':', 1)[-1]}")
    if ciclo.get('origen') == 'registro_pronostico' and grupo:
        # 089:RF-135: la fila dice de qué registro y método parte.
        rotulo = f"pronóstico activo del espacio ({grupo['metodo']}, {str(grupo['candidate_id'])[:12]})"
    nueva_p = maximas[nombre_p]
    if nombre_q in maximas:
        nueva_q = maximas[nombre_q]
    else:
        nueva_q = base_q[0] * nueva_p / base_p[0] if base_p[0] else base_q[0]
    return (nueva_p, base_p[1], rotulo), (nueva_q, base_q[1], rotulo), True


def proyectar(dataset: Dataset, competencia: Mapping[str, Any], *, proyecto: str, anio_base: int, anio_corto: int, anio_fin: int,
              cargas: Sequence[Carga] | None = None, sistema_de: Mapping[str, str] | None = None, formato_01: Sequence[SerieMercado] = (),
              orden: Mapping[str, Any] | None = None, extra: Mapping[str, Any] | None = None,
              tasa_cola: float | None = None, exogenas_anuales: RegistroExogenas | None = None,
              ciclo: Mapping[str, Any] | None = None) -> tuple[dict, dict]:
    """P y Q de cada carga en cada año, con su banda, y su evaluación (031:RF-5 a RF-7, RF-9, RF-12).

    ``filas`` son los años que continúan el corto plazo, los únicos que admite ``leer_proyeccion_anual``; los anteriores, en
    ``filas_corto_plazo``. ``horizonte_anios`` es lo pronosticado y ``horizonte_validado_anios`` lo medido contra lo ocurrido.
    """
    if not str(proyecto).strip():
        raise ProyeccionError('falta el proyecto de la proyección')
    if any(type(x) is not int for x in (anio_base, anio_corto, anio_fin)) or anio_base < 1 or anio_corto < 1 or anio_fin <= anio_corto:
        raise ProyeccionError('el año base y el horizonte deben ser enteros, y el último año mayor que el corto plazo')
    huella = dataset.huella or huella_de_objetivos(dataset.objetivos)
    ciclo = completar_ciclo(ciclo, dataset)                                         # 089:RF-135
    grupos = competencia['grupos']
    tasa_cola = tasa_de_largo_plazo() if tasa_cola is None else float(tasa_cola)
    # La Q de cabecera solo hace falta si no hay escaladas con que repartir.
    sin_escaladas = not any(o.clase == 'escaladas' for o in dataset.objetivos)
    series = {o.nombre: _serie(o) for o in dataset.objetivos if len(o.curva) and (o.clase != 'cabecera' or o.magnitud == 'kW' or sin_escaladas)}
    fin_datos = max((max(s.meses.media) for s in series.values() if s.meses.media), default=None)
    if fin_datos is None:
        raise ProyeccionError('ningún objetivo con meses medidos')
    anio_datos = _anio(fin_datos)
    adelante_fin = max(1, anio_base + anio_fin - anio_datos)
    formato = competencia.get('formato_01') or {}
    por_codigo_formato = {normalizar(s.codigo): s for s in formato_01}
    avisos: list[str] = []
    cargas_apartadas: list[dict] = []
    limites: list[int] = []
    anclados: list[str] = []
    exo = competencia.get('exogenas_anuales') or {'usado': False}
    exogenas = None
    ganadores_exo = sorted({g for g, v in grupos.items() if v['ganador'] in METODOS_EXOGENOS} | ({'formato_01'} if formato.get('ganador') in METODOS_EXOGENOS else set()))
    if exo.get('usado') and exogenas_anuales is not None:
        if exogenas_anuales.huella != exo['sha256']:
            raise ProyeccionError(f"el registro de PBI y población recibido (huella {exogenas_anuales.huella[:16]}) no es el de la competición "
                                  f"(huella {exo['sha256'][:16]}): no se mezclan cifras")
        exogenas = exogenas_al_corte(exogenas_anuales, exo['region'], exo['corte_emision'])
    elif ganadores_exo:
        raise ProyeccionError(f"{', '.join(ganadores_exo)}: el ganador usa PBI y población; hace falta el registro con que compitió"
                              f" (huella {str(exo.get('sha256') or '')[:16]})")

    def alimentador_de(o: Objetivo) -> str:
        return str(o.fuente.get('alimentador') or o.ident) if o.clase == 'cliente' else o.ident

    def demanda(clase: str, ident: str) -> dict[str, Any] | None:
        """Base, factores y banda de un objetivo en P y Q; ``None`` si le falta alguna magnitud."""
        salida: dict[str, Any] = {}
        p, q = series.get(f'{clase}:{ident}:kW'), series.get(f'{clase}:{ident}:kVAR')
        if p is None or q is None:
            return None
        alimentador = str(p.objetivo.fuente.get('alimentador') or ident) if clase == 'cliente' else ident
        instantes = _instantes_de_maxima(series.get(f'cabecera:{alimentador}:kW'))
        base_p = _base(p, instantes)
        if base_p is None:
            return None
        base_q = _base(q, np.r_[np.datetime64(base_p[1]).astype('datetime64[ns]'), instantes])
        if base_q is None:
            return None
        base_p, base_q, anclado = _anclar_al_ciclo(base_p, base_q, p.nombre, q.nombre, ciclo)
        if anclado:
            anclados.append(p.nombre)
        sistema = (sistema_de or {}).get(alimentador)
        serie_formato = por_codigo_formato.get(normalizar(sistema)) if sistema else None
        grupo_de = {m: grupos.get(f'{clase}|{m}') for m in MAGNITUDES}
        if grupo_de['kW'] is None or grupo_de['kVAR'] is None:
            return None
        fp, nota_p, cola, lim_p = _factores_de(p.nombre, grupo_de['kW'], formato, serie_formato, adelante_fin, exogenas)
        fq, nota_q, _c, lim_q = _factores_de(q.nombre, grupo_de['kVAR'], formato, serie_formato, adelante_fin, exogenas)
        validados = _validados(grupo_de['kW'], grupo_de['kVAR'], formato, cola)
        tope = [x for x in (lim_p, lim_q) if x is not None]
        if tope:
            # 031:RF-22: lo validado no pasa del último año con PBI y población publicados; desde ahí, la tasa de largo plazo.
            validados = min(validados, min(tope))
            limites.append(min(tope))
        salida.update(p=base_p, q=base_q, fp=_con_cola(fp, validados, tasa_cola), fq=_con_cola(fq, validados, tasa_cola),
                      nota=' · '.join(x for x in (nota_p, nota_q) if x), grupo_p=grupo_de['kW'], grupo_q=grupo_de['kVAR'],
                      validados=validados, objetivo=p.nombre)
        return salida

    # Cada carga con su serie propia o, sin ella, con la de su alimentador en proporción a su potencia instalada (RF-12).
    planes: list[tuple[str, str, str, dict, float, str]] = []
    if cargas is None:
        vistos = sorted({(o.clase, o.ident) for o in dataset.objetivos if (o.clase in CLASES or (sin_escaladas and o.clase == 'cabecera'))
                         and o.magnitud == 'kW' and len(o.curva)})
        for clase, ident in vistos:
            d = demanda(clase, ident)
            if d is None:
                cargas_apartadas.append({'carga': f'{clase}:{ident}', 'motivo': 'no tiene P y Q medidas: no se imputa'})
                continue
            planes.append((f'{clase}:{ident}', alimentador_de(series[d['objetivo']].objetivo), 'cliente' if clase == 'cliente' else 'escaladas', d, 1.0,
                           '' if clase != 'cabecera' else f'{ident} sin clientes medidos: su cabecera entera'))
    else:
        clientes = {clave_codigo(o.ident): o for o in dataset.objetivos if o.clase == 'cliente' and o.magnitud == 'kW' and len(o.curva)}
        sin_serie: dict[str, list[Carga]] = {}
        for c in cargas:
            o = clientes.get(clave_codigo(c.serie)) if c.serie else None
            d = demanda('cliente', o.ident) if o is not None else None
            if d is None:
                sin_serie.setdefault(c.alimentador, []).append(c)
            else:
                planes.append((c.carga, c.alimentador, 'cliente', d, 1.0, ''))
        for alimentador, lista in sorted(sin_serie.items()):
            d = demanda('escaladas', alimentador)
            origen = 'escaladas'
            if d is None:
                # Sin clientes no hay escaladas: el alimentador entero se reparte, y la fila lo dice.
                d = demanda('cabecera', alimentador)
                origen = 'cabecera'
            total = sum(float(c.potencia_kva or 0) for c in lista)
            for c in lista:
                if d is None:
                    cargas_apartadas.append({'carga': c.carga, 'motivo': f'{alimentador} no tiene serie de P y Q: no se imputa'})
                elif not c.potencia_kva or c.potencia_kva <= 0 or total <= 0:
                    cargas_apartadas.append({'carga': c.carga, 'motivo': 'sin potencia instalada no se reparte: no se imputa'})
                else:
                    planes.append((c.carga, c.alimentador, 'escaladas', d, float(c.potencia_kva) / total,
                                   f'repartida con la serie de {origen} de {alimentador} en proporción a su potencia instalada'))
    if not planes:
        raise ProyeccionError('ninguna carga con demanda medida: no hay proyección que emitir')
    filas, filas_corto = [], []
    for carga, alimentador, clase, d, parte, reparto in sorted(planes, key=lambda x: x[0]):
        for k in range(1, anio_fin + 1):
            delante = max(1, anio_base + k - anio_datos)
            p = max(0.0, d['p'][0] * d['fp'][delante] * parte)
            q = d['q'][0] * d['fq'][delante] * parte
            bp, bq = _banda_de(d['grupo_p'], delante), _banda_de(d['grupo_q'], delante)
            p05, p95 = _limites(p, bp)
            q05, q95 = _limites(q, bq)
            fila = {'anio': k, 'anio_calendario': anio_base + k, 'anios_adelante': delante, 'alimentador': alimentador, 'carga': carga, 'clase': clase,
                    'objetivo': d['objetivo'], 'p_kw': round(p, 3), 'q_kvar': round(q, 3),
                    'p_q05_kw': None if p05 is None else round(max(0.0, p05), 3), 'p_q95_kw': None if p95 is None else round(p95, 3),
                    'q_q05_kvar': None if q05 is None else round(q05, 3), 'q_q95_kvar': None if q95 is None else round(q95, 3),
                    'modelo_p': d['grupo_p']['ganador'], 'modelo_q': d['grupo_q']['ganador'], 'validado': delante <= d['validados'],
                    'origen_anio': 'modelo' if delante <= max(1, d['validados']) else 'tasa_de_largo_plazo',
                    'banda_extrapolada': bool((bp and bp[2]) or (bq and bq[2])), 'instante_base': d['p'][1], 'base': d['p'][2],
                    # 031:RF-39: la P medida de la que parte, para encadenar la Tabla N.° 1 con el año medido del sistema.
                    'p_base_kw': round(max(0.0, d['p'][0] * parte), 3)}
            if reparto:
                fila.update(reparto=reparto, parte=round(parte, 6))
            if d['nota']:
                fila['nota'] = d['nota']
            if d['fp'][delante] > FACTOR_DE_AVISO and k == anio_fin and delante > d['validados']:
                avisos.append(f"{clase}: {d['grupo_p']['ganador']} multiplica la demanda por {d['fp'][delante]:.1f} en el año {k}, sin validar")
            (filas if k > anio_corto else filas_corto).append(fila)
    modelo = 'proyeccion_anual_v{}[{}]'.format(REGLA['version'], ';'.join(f"{g}={v['ganador']}" for g, v in sorted(grupos.items())))
    validado = min((_validados(v, v, formato, bool(formato.get('usado') and formato_01)) for v in grupos.values()), default=0)
    if limites:
        validado = min(validado, min(limites))
    meses = min((int((v.get('validacion') or {}).get('meses') or 0) for v in grupos.values()), default=0)
    estado, via = aceptacion(validado, adelante_fin, orden)
    # 089:RF-117: con la del dataset, las huellas del calendario, del clima y del registro anual firman lo medido.
    evaluacion = {'estado': estado, 'aceptacion': via, 'uso': 'planeamiento_anual', 'modelo': modelo, 'dataset_sha256': huella,
                  'huellas_exogenas': huellas_de_exogenas(dataset.exogenas, exogenas_anuales),
                  'horizonte_anios': anio_fin, 'anios_a_validar': adelante_fin, 'horizonte_validado_anios': validado, 'horizonte_validado_meses': meses,
                  'anio_base': anio_base, 'anio_corto': anio_corto, 'anio_fin': anio_fin, 'anio_ultimo_dato': anio_datos, 'ultimo_mes_medido': _rotulo(fin_datos),
                  'tasa_de_largo_plazo': tasa_cola, 'exogenas_anuales': exo,
                  'ciclo_comun': _resumen_del_ciclo(ciclo, anclados),
                  'regla': competencia['regla'], 'semilla': competencia.get('semilla'), 'ganadores': {g: v['ganador'] for g, v in grupos.items()},
                  'competencia': competencia, 'cargas_apartadas': cargas_apartadas, 'avisos': sorted(set(avisos)) + list(dataset.avisos), 'apartados': dataset.apartados,
                  **dict(extra or {})}
    proyeccion = {'proyecto': str(proyecto), 'anio_base': anio_base, 'anio_corto': anio_corto, 'anio_fin': anio_fin, 'modelo': modelo, 'dataset_sha256': huella,
                  'filas': filas, 'filas_corto_plazo': filas_corto}
    return proyeccion, sin_infinitos(evaluacion)


def _validados(grupo_p: Mapping, grupo_q: Mapping, formato: Mapping, cola: bool) -> int:
    """Lo validado de P y Q: el nivel, y los años que el Formato 01 midió si la cola sale de él."""
    nivel = min(int((g.get('validacion') or {}).get('anios') or 0) for g in (grupo_p, grupo_q))
    if cola and nivel >= 1:
        return max(nivel, int(formato.get('anios_validados') or 0))
    return nivel


def _escribir_json(ruta: Path, valor: Any) -> dict[str, str]:
    contenido = (json.dumps(valor, ensure_ascii=False, indent=1, sort_keys=True, default=str) + '\n').encode('utf-8')
    with staging_publicacion(ruta) as tmp:
        tmp.write_bytes(contenido)
        tmp.replace(ruta)
    return {'ruta': str(ruta), 'sha256': hashlib.sha256(contenido).hexdigest()}


def escribir_proyeccion(carpeta: Path | str, proyeccion: Mapping[str, Any], evaluacion: Mapping[str, Any]) -> dict[str, str]:
    """Evaluación y proyección con sus huellas, como las lee ``leer_proyeccion_anual`` (031:RF-9); la referencia de la proyección."""
    carpeta = Path(carpeta).resolve()
    carpeta.mkdir(parents=True, exist_ok=True)
    referencia = _escribir_json(carpeta / 'evaluacion.json', evaluacion)
    return _escribir_json(carpeta / 'proyeccion.json', {**proyeccion, 'evaluacion': referencia})


# --------------------------------------------------------------------------- uso en el PIDE y las obras
def fijar_vigente(carpeta: Path | str, referencia: Mapping[str, str]) -> Path:
    """La proyección que usan el PIDE y las obras de un proyecto: una, con su huella."""
    ruta = Path(carpeta) / 'vigente.json'
    ruta.parent.mkdir(parents=True, exist_ok=True)
    _escribir_json(ruta, {'ruta': referencia['ruta'], 'sha256': referencia['sha256']})
    return ruta


def proyeccion_aceptada(carpeta: Path | str | None, proyecto: str) -> dict | None:
    """La vigente solo si el mismo lector del PIDE la admite (072:RF-24, 031:RF-11); si no, ``None``: nunca a medias."""
    if carpeta is None or not (Path(carpeta) / 'vigente.json').is_file():
        return None
    try:
        referencia = json.loads((Path(carpeta) / 'vigente.json').read_text(encoding='utf-8'))
        datos = leer_json_con_huella(referencia, 'proyección vigente')
        plan = {'project': proyecto, 'anio_fin': datos['anio_fin'], 'corto_plazo': {'anio': datos['anio_corto'], 'anio_base': datos['anio_base']},
                'proyeccion_anual': referencia, 'feeders': sorted({f['alimentador'] for f in datos['filas']})}
        leida = leer_proyeccion_anual(plan)
        return {**leida, 'evaluacion_leida': leer_json_con_huella(datos['evaluacion'], 'evaluación anual')}
    except (PideError, KeyError, OSError, TypeError, ValueError):
        return None


def tasas_de_la_proyeccion(datos: Mapping[str, Any]) -> dict[str, float]:
    """La tasa anual equivalente de cada alimentador entre el primer y el último año emitido, en su P."""
    por: dict[str, dict[int, float]] = {}
    for fila in (*datos.get('filas_corto_plazo', ()), *datos['filas']):
        d = por.setdefault(fila['alimentador'], {})
        d[fila['anio']] = d.get(fila['anio'], 0.0) + fila['p_kw']
    salida = {}
    for alimentador, valores in sorted(por.items()):
        a, b = min(valores), max(valores)
        if b > a and valores[a] > 0 and valores[b] > 0:
            salida[alimentador] = (valores[b] / valores[a]) ** (1 / (b - a)) - 1
    return salida


def _factores_de_filas(datos: Mapping[str, Any], periodo: int, cuenta: Callable[[Mapping[str, Any]], bool]) -> dict[int, float] | None:
    """La P sumada de las filas que ``cuenta`` acepta, en cada año 1 a ``periodo`` frente a la de su primer año emitido;
    ``None`` si no hay filas o le falta algún año del periodo."""
    valores: dict[int, float] = {}
    for fila in (*datos.get('filas_corto_plazo', ()), *datos['filas']):
        if cuenta(fila):
            valores[fila['anio']] = valores.get(fila['anio'], 0.0) + float(fila['p_kw'])
    if not valores:
        return None
    base = min(valores)
    if valores[base] <= 0 or any(base + k not in valores for k in range(1, int(periodo) + 1)):
        return None
    return {k: valores[base + k] / valores[base] for k in range(1, int(periodo) + 1)}


def factores_anuales_de_la_proyeccion(datos: Mapping[str, Any], alimentador: str, periodo: int) -> dict[int, float] | None:
    """042:RF-133: la demanda proyectada de un alimentador en cada año 1 a ``periodo`` frente a la de su primer año emitido
    (el año del análisis), en su P; ``None`` si la proyección no lo trae o le falta algún año del periodo."""
    return _factores_de_filas(datos, periodo, lambda fila: fila['alimentador'] == alimentador)


def proyeccion_emitida(carpeta: Path | str | None, proyecto: str) -> dict | None:
    """031:RF-33: la última proyección emitida del proyecto, aceptada o no, con su evaluación leída por su huella.

    La aceptada (``vigente.json``) es la única que vale para el PIDE y el largo plazo (RF-7); esta otra la lee el corto
    plazo para saber cuántos años tiene validados contra lo ocurrido. Una huella rota, otro proyecto o un modelo distinto
    del evaluado dan ``None``: nunca a medias.
    """
    if carpeta is None or not (Path(carpeta) / 'proyeccion.json').is_file():
        return None
    try:
        datos = json.loads((Path(carpeta) / 'proyeccion.json').read_text(encoding='utf-8'))
        evaluacion = leer_json_con_huella(datos['evaluacion'], 'evaluación anual')
        if (datos['proyecto'] != proyecto or evaluacion.get('uso') != 'planeamiento_anual'
                or evaluacion.get('modelo') != datos['modelo'] or evaluacion.get('dataset_sha256') != datos['dataset_sha256']
                or not isinstance(datos.get('filas'), list)):
            return None
        return {**datos, 'evaluacion_leida': evaluacion}
    except (PideError, KeyError, OSError, TypeError, ValueError):
        return None


#: 031:RF-40: límites de una tasa anual escrita a mano por el operador, en fracción (-20 % a +50 %): fuera de ellos es un
#: error de tecleo (3,5 en lugar de 0,035), no una decisión de planeamiento.
TASA_MANUAL_MINIMA, TASA_MANUAL_MAXIMA = -0.20, 0.50
ARCHIVO_TASAS_MANUALES = 'tasas_manuales.json'
#: 031:RF-39, RF-45: la Tabla N.° 1 por sistema que deja la proyección; la leen los formatos y el informe del PIDE.
ARCHIVO_TABLA_N1 = 'tabla_n1.json'


def validar_tasa_manual(valor: Any, quien: str) -> float:
    """031:RF-40: una tasa manual finita entre -20 % y +50 % al año; si no, dice cuál y por qué."""
    try:
        tasa = float(valor)
    except (TypeError, ValueError):
        raise ProyeccionError(f'{quien}: la tasa debe ser un número en fracción anual (0,035 es 3,5 %/año), no {valor!r}') from None
    if not math.isfinite(tasa) or not TASA_MANUAL_MINIMA <= tasa <= TASA_MANUAL_MAXIMA:
        raise ProyeccionError(f'{quien}: la tasa {valor!r} está fuera de {100 * TASA_MANUAL_MINIMA:.0f} % a '
                              f'+{100 * TASA_MANUAL_MAXIMA:.0f} % anual; se escribe en fracción (0,035 es 3,5 %/año)')
    return tasa


def leer_tasas_manuales(carpeta: Path | str | None) -> dict[str, Any]:
    """031:RF-40: las tasas que el operador escribió a mano en la web, por alimentador y por cliente fijo."""
    vacio = {'alimentadores': {}, 'clientes': {}, 'autor': '', 'fecha': ''}
    if carpeta is None:
        return vacio
    try:
        datos = json.loads((Path(carpeta) / ARCHIVO_TASAS_MANUALES).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return vacio
    if not isinstance(datos, dict):
        return vacio
    salida = dict(vacio)
    for grupo in ('alimentadores', 'clientes'):
        valores = datos.get(grupo) if isinstance(datos.get(grupo), dict) else {}
        # Un fichero tocado a mano con una tasa fuera de rango no entra: la web la rechazaría igual.
        salida[grupo] = {str(k): float(v) for k, v in valores.items()
                         if isinstance(v, (int, float)) and math.isfinite(v) and TASA_MANUAL_MINIMA <= v <= TASA_MANUAL_MAXIMA}
    salida['autor'], salida['fecha'] = str(datos.get('autor') or ''), str(datos.get('fecha') or '')
    return salida


def guardar_tasas_manuales(carpeta: Path | str, *, alimentadores: Mapping[str, Any] | None = None,
                           clientes: Mapping[str, Any] | None = None, autor: str = '', fecha: str = '') -> dict[str, Any]:
    """031:RF-40: guarda las tasas manuales del proyecto; un valor ``None`` borra esa tasa. Valida todas antes de escribir:
    una fuera de rango no deja las demás a medias. No recalibra nada (031:RF-41)."""
    actuales = leer_tasas_manuales(carpeta)
    nuevas = {'alimentadores': dict(actuales['alimentadores']), 'clientes': dict(actuales['clientes'])}
    for grupo, cambios in (('alimentadores', alimentadores), ('clientes', clientes)):
        for nombre, valor in dict(cambios or {}).items():
            nombre = str(nombre).strip()
            if not nombre:
                raise ProyeccionError(f'una tasa de {grupo} sin nombre')
            if valor is None:
                nuevas[grupo].pop(nombre, None)
            else:
                nuevas[grupo][nombre] = validar_tasa_manual(valor, nombre)
    Path(carpeta).mkdir(parents=True, exist_ok=True)
    _escribir_json(Path(carpeta) / ARCHIVO_TASAS_MANUALES, {**nuevas, 'autor': str(autor or ''), 'fecha': str(fecha or '')})
    return leer_tasas_manuales(carpeta)


def _tasa_manual(tasas: Mapping[str, float], nombre: str) -> float | None:
    """La tasa manual de un alimentador o cliente, por su nombre o, si no, por su código normalizado."""
    if nombre in tasas:
        return tasas[nombre]
    clave = clave_codigo(nombre)
    return next((v for k, v in sorted(tasas.items()) if clave_codigo(k) == clave), None)


def huella_de_las_tasas(carpeta: Path | str | None, alimentador: str, clientes: Iterable[str] = ()) -> str:
    """031:RF-41: la huella de las tasas manuales que tocan a un alimentador (la suya y las de sus clientes fijos).

    La recalibración por año la suma a su huella: cambiar la tasa de un alimentador obliga a recalibrar solo ese, y nada
    se recalibra por cambiarla."""
    tasas = leer_tasas_manuales(carpeta)
    propias = {'alimentador': _tasa_manual(tasas['alimentadores'], alimentador),
               'clientes': {c: _tasa_manual(tasas['clientes'], c) for c in sorted({str(c) for c in clientes})}}
    return hashlib.sha256(json.dumps(propias, sort_keys=True).encode('utf-8')).hexdigest()


def historico_del_alimentador(corto: Mapping[str, Any], factores: Mapping[int, float] | None,
                              alimentador: str, periodo: int) -> dict[str, Any]:
    """031:RF-42: si el histórico de un alimentador es sólido para su corto plazo, y por qué no, para que la web proponga
    la tasa manual: una proyección aceptada o validada en todo el corto plazo que lo trae; si no, pocos años medidos o la
    validación no llega al corto plazo."""
    if corto.get('origen') in ('proyeccion_aceptada', 'corto_plazo_validado') and factores:
        return {'historico_solido': True, 'motivo': corto['aviso']}
    if corto.get('origen') == 'sin_validar':
        motivo = (f"validada en {corto.get('validados', 0)} de {corto.get('horizonte', 0)} años, menos que los "
                  f'{int(periodo)} del corto plazo: pocos años medidos o la validación no pasa')
    elif corto.get('datos'):
        motivo = f'la proyección no trae a {alimentador} en todos los años del corto plazo'
    else:
        motivo = 'sin proyección para esta medición'
    return {'historico_solido': False, 'motivo': motivo}


def proyeccion_del_corto_plazo(carpeta: Path | str | None, proyecto: str, periodo: int) -> dict[str, Any]:
    """031:RF-32: la proyección que usan los años del corto plazo (escalera, casos por año, cargas nuevas).

    La aceptada (RF-7), tal cual; si no, la última emitida del modelo elegido, con su estado en ``origen``
    (``corto_plazo_validado`` o ``sin_validar``) y en ``aviso``: un sistema real (orden del usuario del 5 de diciembre)
    estaba calibrado y validado y su escalera seguía con la tasa del perfil porque su proyección no tenía validados sus
    20 años. Solo sin proyección emitida ``datos`` es ``None``.
    """
    aceptada = proyeccion_aceptada(carpeta, proyecto)
    if aceptada is not None:
        return {'datos': aceptada, 'origen': 'proyeccion_aceptada', 'modelo': aceptada['modelo'],
                'aviso': f"el corto plazo usa la demanda proyectada aceptada ({aceptada['modelo']}), año a año."}
    emitida = proyeccion_emitida(carpeta, proyecto)
    if emitida is None:
        return {'datos': None, 'origen': 'sin_proyeccion', 'aviso': ''}
    ev = emitida['evaluacion_leida']
    validados = int(ev.get('horizonte_validado_anios') or 0)
    horizonte = int(ev.get('anios_a_validar') or ev.get('horizonte_anios') or 0)
    if validados >= int(periodo):
        return {'datos': emitida, 'origen': 'corto_plazo_validado', 'modelo': emitida['modelo'], 'validados': validados,
                'horizonte': horizonte,
                'aviso': f"proyección {emitida['modelo']} validada en {validados} de {horizonte} años, usada solo en el corto "
                         f"plazo ({int(periodo)} años); el largo plazo y el PIDE esperan su aceptación."}
    # 031:RF-32 (usuario, 5 de diciembre: «su flujo es usar los pronósticos que hizo el modelo elegido»): el ganador de la
    # competición se usa igual; que no esté validado en todo el corto plazo se dice, no hace caer a la tasa del perfil.
    return {'datos': emitida, 'origen': 'sin_validar', 'modelo': emitida['modelo'], 'validados': validados,
            'horizonte': horizonte,
            'aviso': f"proyección {emitida['modelo']} del modelo elegido, validada en {validados} de {horizonte} años, "
                     f'menos que el corto plazo ({int(periodo)}): se usa igual, y la tasa manual queda como opción; el '
                     'largo plazo y el PIDE esperan su aceptación.'}


def alcance_anual(carpeta: Path | str | None, proyecto: str, alimentador: str, periodo: int,
                  tasa_perfil: float) -> dict[str, Any]:
    """042:RF-133: el factor de la demanda de cada año del periodo de corto plazo: el de la proyección del corto plazo
    (031:RF-32: la aceptada o la validada en esos años) o, sin ella, ``(1 + tasa)^año`` con la del perfil, y lo dice."""
    corto = proyeccion_del_corto_plazo(carpeta, proyecto, periodo)
    datos = corto['datos']
    factores = factores_anuales_de_la_proyeccion(datos, alimentador, periodo) if datos else None
    historico = historico_del_alimentador(corto, factores, alimentador, periodo)
    manual = _tasa_manual(leer_tasas_manuales(carpeta)['alimentadores'], alimentador)
    if manual is not None:
        # 031:RF-40: la tasa que el operador escribe en la web manda; es su decisión explícita cuando el histórico no
        # basta (usuario, 5 de diciembre: «debe haber la opción de ingresar en un campo de la web la tasa a mano»).
        aviso = f'{alimentador}: el corto plazo sigue con la tasa manual del operador, {100 * manual:.2f} %/año'
        if factores:
            equivalente = factores[max(factores)] ** (1 / max(factores)) - 1
            aviso += f"; la proyección ({datos['modelo']}) daba {100 * equivalente:.2f} %/año"
        return {'factores': {k: (1.0 + manual) ** k for k in range(1, int(periodo) + 1)}, 'origen': 'manual',
                'tasa': manual, 'aviso': aviso + '.', **historico}
    if factores:
        return {'factores': factores, 'origen': corto['origen'], 'modelo': datos['modelo'], 'aviso': corto['aviso'], **historico}
    tasa = float(tasa_perfil or 0.0)
    # 031:RF-32: la tasa solo cuando el modelo no pronosticó este alimentador (sin datos), y se dice.
    motivo = (f'la proyección {datos["modelo"]} no trae a {alimentador} en todos los años del corto plazo' if datos
              else f'sin pronóstico del modelo para {alimentador}')
    return {'factores': {k: (1.0 + tasa) ** k for k in range(1, int(periodo) + 1)}, 'origen': 'perfil', 'tasa': tasa,
            'aviso': f'{motivo}, el corto plazo sigue con la tasa del perfil, {100 * tasa:.2f} %/año.', **historico}


def tasas_del_corto_plazo(carpeta: Path | str | None, proyecto: str, alimentador: str, periodo: int, tasa_perfil: float,
                          tasa_alimentador: float | None = None) -> dict[str, Any]:
    """031:RF-37: la tasa anual de un alimentador en cada año 1 a ``periodo`` del corto plazo, con su origen.

    De la proyección aceptada o de la validada en el corto plazo (RF-32), año a año (``factor_k / factor_k-1 - 1``); sin
    ella, la del alimentador medida en su cabecera (029) si se da, y si no, la del perfil, y lo dice. Con ella crecen
    en los años siguientes las SED escaladas que el operador actualiza con el libro en bloque y las que reciben una
    medición nueva (calibradas en el año 0 con su valor coincidente en la máxima del alimentador): el usuario, el 5 de diciembre,
    «una tasa determinada en la proyección de su alimentador».
    """
    alcance = alcance_anual(carpeta, proyecto, alimentador, periodo, tasa_perfil)
    historico = {k: alcance[k] for k in ('historico_solido', 'motivo')}
    if alcance['origen'] != 'perfil':                  # la manual (RF-40), la aceptada o la validada en el corto plazo
        factores = {0: 1.0, **alcance['factores']}
        tasas = {k: factores[k] / factores[k - 1] - 1.0 for k in range(1, int(periodo) + 1)}
        return {'alimentador': alimentador, 'tasas': tasas, 'origen': alcance['origen'], 'modelo': alcance.get('modelo'),
                'aviso': alcance['aviso'], **historico}
    if tasa_alimentador is not None and math.isfinite(float(tasa_alimentador)):
        t = float(tasa_alimentador)
        motivo = alcance['aviso'].split(', el corto plazo sigue')[0]
        return {'alimentador': alimentador, 'tasas': {k: t for k in range(1, int(periodo) + 1)}, 'origen': 'alimentador',
                'aviso': f'{motivo}, el corto plazo de {alimentador} sigue con la tasa medida en su cabecera, '
                         f'{100 * t:.2f} %/año.', **historico}
    t = float(tasa_perfil or 0.0)
    return {'alimentador': alimentador, 'tasas': {k: t for k in range(1, int(periodo) + 1)}, 'origen': 'perfil',
            'aviso': alcance['aviso'], **historico}


def valor_por_anio(valor_base: float, tasas: Mapping[int, float]) -> dict[int, float]:
    """031:RF-37: un valor del año 0 (una SED actualizada o medida) en cada año, con las tasas de su alimentador:
    ``V × Π (1 + tasa_k)``, que con una tasa fija es ``V × (1 + tasa)^N``."""
    salida = {0: _base_positiva(valor_base, 'el valor del año 0')}
    for k in sorted(tasas):
        salida[k] = salida[k - 1] * (1.0 + float(tasas[k]))
    return salida


def _base_positiva(valor: Any, que: str) -> float:
    try:
        base = float(valor)
    except (TypeError, ValueError):
        base = float('nan')
    if not math.isfinite(base) or base < 0:
        raise ProyeccionError(f'{que}: hace falta un valor medido finito y no negativo, no {valor!r}')
    return base


def maximas_del_corto_plazo(carpeta: Path | str | None, proyecto: str, alimentador: str, periodo: int,
                            tasa_perfil: float, maxima_base_kw: float) -> dict[str, Any]:
    """031:RF-34: la máxima de un alimentador en cada año del corto plazo, en kW, para recalibrar cada «Año 0k».

    El año 0 es la máxima medida con que se calibró (el «Caso base» no cambia, 089:RF-28); cada año siguiente, esa máxima
    por el factor de :func:`alcance_anual` (la tasa manual del operador si la escribió, si no el modelo elegido; la del
    perfil solo sin pronóstico),
    así que ``maximas[k] / maximas[0]`` es el mismo factor que lee la escalera. Usuario (5 de diciembre): «el año base es con
    la máxima del mismo año base, pero los años siguientes se deben calibrar con las máximas de los pronósticos».
    """
    base = _base_positiva(maxima_base_kw, f'{alimentador}: la máxima del año base')
    alcance = alcance_anual(carpeta, proyecto, alimentador, periodo, tasa_perfil)
    maximas = {0: base, **{k: base * f for k, f in sorted(alcance['factores'].items())}}
    return {'alimentador': alimentador, 'maximas_kw': maximas, 'factores': alcance['factores'], 'origen': alcance['origen'],
            'modelo': alcance.get('modelo'), 'tasa': alcance.get('tasa'), 'aviso': alcance['aviso'],
            'historico_solido': alcance['historico_solido'], 'motivo': alcance['motivo']}


def fijas_del_corto_plazo(carpeta: Path | str | None, proyecto: str, alimentador: str, periodo: int, tasa_perfil: float,
                          fijas: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """031:RF-35: la P de cada cliente fijo de un alimentador en cada año del corto plazo, en kW.

    ``fijas``: ``{'cliente', 'p_kw'}`` (lo calibrado en el año 0) y, si se conoce, ``'potencia_kva'``. Con la proyección
    del corto plazo (RF-32), el cliente con serie propia crece con ella; sin serie, con la de su alimentador (escaladas o,
    sin clientes, su cabecera); y el que no trae P calibrada se reparte en proporción a su potencia instalada entre los
    que tampoco la traen, con la serie de su alimentador (RF-12). Sin proyección, la tasa del perfil, y se dice. La tasa
    manual de un cliente manda sobre todo; la de su alimentador, sobre todo menos su serie propia (RF-40). Usuario
    (5 de diciembre): «con las cargas en bloque de esos años y las fijas también en ese año».
    """
    corto = proyeccion_del_corto_plazo(carpeta, proyecto, periodo)
    datos = corto['datos']
    anios = range(1, int(periodo) + 1)
    tasa = float(tasa_perfil or 0.0)
    del_perfil = {k: (1.0 + tasa) ** k for k in anios}

    def serie(clase: str, ident: str) -> dict[int, float] | None:
        if not datos:
            return None
        return _factores_de_filas(datos, periodo, lambda fila: fila.get('clase') == ('cliente' if clase == 'cliente' else 'escaladas')
                                  and str(fila.get('carga') or '').split(':', 1)[0] == clase
                                  and clave_codigo(str(fila.get('carga') or '').split(':', 1)[-1]) == clave_codigo(ident))

    del_alimentador = (serie('escaladas', alimentador) or serie('cabecera', alimentador)
                       or (factores_anuales_de_la_proyeccion(datos, alimentador, periodo) if datos else None))
    sin_base = [f for f in fijas if f.get('p_kw') is None]
    kva_sin_base = sum(float(f.get('potencia_kva') or 0) for f in sin_base)
    escaladas_kw = None
    if sin_base and datos:
        valores: dict[int, float] = {}
        for fila in (*datos.get('filas_corto_plazo', ()), *datos['filas']):
            if fila.get('alimentador') == alimentador and fila.get('clase') == 'escaladas':
                valores[fila['anio']] = valores.get(fila['anio'], 0.0) + float(fila['p_kw'])
        if valores and all(min(valores) + k in valores for k in anios):
            escaladas_kw = {k: valores[min(valores) + k] for k in anios}
    salida: dict[str, dict[str, Any]] = {}
    avisos: list[str] = []
    manuales = leer_tasas_manuales(carpeta)
    manual_alimentador = _tasa_manual(manuales['alimentadores'], alimentador)
    for fija in sorted(fijas, key=lambda f: str(f.get('cliente'))):
        cliente = str(fija.get('cliente') or '').strip()
        if not cliente:
            raise ProyeccionError(f'{alimentador}: un cliente fijo sin código')
        if fija.get('p_kw') is None:
            kva = float(fija.get('potencia_kva') or 0)
            if escaladas_kw is None or kva <= 0 or kva_sin_base <= 0:
                avisos.append(f'{cliente}: sin P calibrada ni potencia instalada con que repartir: no se imputa')
                continue
            parte = kva / kva_sin_base
            salida[cliente] = {'p_kw': {k: escaladas_kw[k] * parte for k in anios}, 'origen': 'reparto_por_potencia',
                               'parte': round(parte, 6),
                               'nota': f'repartido con la serie de {alimentador} en proporción a su potencia instalada'}
            continue
        base = _base_positiva(fija['p_kw'], f'{cliente}: la P calibrada')
        propia = serie('cliente', cliente)
        manual_cliente = _tasa_manual(manuales['clientes'], cliente)
        if manual_cliente is not None:
            # 031:RF-40: la tasa que el operador escribió para este cliente manda sobre su serie y la de su alimentador.
            factores, origen = {k: (1.0 + manual_cliente) ** k for k in anios}, 'manual'
            antes = propia or del_alimentador
            if antes:
                avisos.append(f'{cliente}: tasa manual {100 * manual_cliente:.2f} %/año; el modelo daba '
                              f'{100 * (antes[max(antes)] ** (1 / max(antes)) - 1):.2f} %/año')
        elif propia:
            factores, origen = propia, 'serie_propia'
        elif manual_alimentador is not None:
            # Sin serie propia el cliente sigue a su alimentador, y la del alimentador es la que escribió el operador.
            factores, origen = {k: (1.0 + manual_alimentador) ** k for k in anios}, 'manual_del_alimentador'
        elif del_alimentador:
            factores, origen = del_alimentador, 'serie_del_alimentador'
        else:
            factores, origen = del_perfil, 'perfil'
        salida[cliente] = {'p_kw': {0: base, **{k: base * factores[k] for k in anios}}, 'origen': origen}
    aviso = corto['aviso'] if datos else (f'sin pronóstico del modelo para {alimentador}, sus fijas crecen con la tasa '
                                          f'del perfil, {100 * tasa:.2f} %/año, salvo las que tienen tasa manual.')
    return {'alimentador': alimentador, 'fijas': salida, 'origen': corto['origen'] if datos else 'perfil',
            'aviso': aviso, 'avisos': avisos}


def tasa_de_alcance(carpeta: Path | str | None, proyecto: str, alimentadores: Sequence[str], tasa_perfil: float) -> dict[str, Any]:
    """La tasa del alcance de las obras: la de la proyección aceptada o, sin ella, la del perfil, y lo dice (031:RF-11, 042:RF-86)."""
    datos = proyeccion_aceptada(carpeta, proyecto)
    tasas = tasas_de_la_proyeccion(datos) if datos else {}
    propias = [tasas[a] for a in alimentadores if a in tasas]
    if propias:
        return {'tasa': statistics.median(propias), 'origen': 'proyeccion_aceptada', 'modelo': datos['modelo'],
                'aviso': f"el alcance usa la proyección aceptada ({datos['modelo']}): {100 * statistics.median(propias):.2f} %/año equivalente."}
    return {'tasa': tasa_perfil, 'origen': 'perfil', 'aviso': f'sin proyección aceptada de estos alimentadores, el alcance sigue con la tasa del perfil, {100 * tasa_perfil:.2f} %/año.'}


def _firma_de_fuentes(fuentes: Fuentes, parametros: Mapping[str, Any]) -> str:
    """Si los libros y lo pedido no cambian, lo pronosticado sigue valiendo: leerlos otra vez cuesta horas."""
    return hashlib.sha256(json.dumps({'libros': _fichas_de_libros(fuentes), 'pedido': parametros}, sort_keys=True, default=str).encode('utf-8')).hexdigest()


def _fichas_de_libros(fuentes: Fuentes) -> list:
    from ..aplicacion.cabecera_ancha import libros_de

    rutas = [r for r in (*([fuentes.cabecera] if isinstance(fuentes.cabecera, (str, Path)) else fuentes.cabecera), fuentes.clientes) if r]
    return sorted((p.name, p.stat().st_size, p.stat().st_mtime_ns) for p in libros_de(rutas))


def huella_de_la_medicion(fuentes: Fuentes, proyecto: str, anios: Mapping[str, int],
                          alimentadores: Iterable[str] = ()) -> str:
    """031:RF-31: la medición de un proyecto (sus libros de cabecera y clientes, por nombre, tamaño y fecha), los años
    pedidos y sus alimentadores; solo mira el disco, para decidir al cargar la medición o antes de calibrar sin leer
    ningún libro. Un alimentador nuevo en el proyecto cambia la huella y la proyección se rehace con él."""
    return hashlib.sha256(json.dumps({'libros': _fichas_de_libros(fuentes), 'proyecto': proyecto, 'anios': dict(anios),
                                      'alimentadores': sorted({str(a) for a in alimentadores})},
                                     sort_keys=True, default=str).encode('utf-8')).hexdigest()


def medicion_al_dia(carpeta: Path | str, huella: str) -> bool:
    """031:RF-31: si ya hay una proyección emitida para esta misma medición."""
    try:
        anotada = json.loads((Path(carpeta) / 'medicion.json').read_text(encoding='utf-8'))
        return anotada.get('huella') == huella and (Path(carpeta) / 'proyeccion.json').is_file()
    except (OSError, ValueError, AttributeError):
        return False


def anotar_medicion(carpeta: Path | str, huella: str, referencia: Mapping[str, str]) -> None:
    """031:RF-31: la medición con que se emitió la proyección de ``referencia``."""
    Path(carpeta).mkdir(parents=True, exist_ok=True)
    _escribir_json(Path(carpeta) / 'medicion.json', {'huella': huella, 'proyeccion': dict(referencia)})


def pronostico_al_dia(carpeta: Path | str, firma: str) -> dict[str, str] | None:
    """La proyección ya emitida con estos mismos libros y parámetros, aunque aún esté sin aceptar."""
    try:
        ruta = Path(carpeta) / 'proyeccion.json'
        raw = ruta.read_bytes()
        datos = json.loads(raw)
        if leer_json_con_huella(datos['evaluacion'], 'evaluación').get('firma_fuentes') == firma:
            return {'ruta': str(ruta.resolve()), 'sha256': hashlib.sha256(raw).hexdigest()}
    except (KeyError, OSError, TypeError, ValueError):
        pass
    return None


def pronosticar_estudio(fuentes: Fuentes, *, carpeta: Path | str, proyecto: str, anio_base: int, anio_corto: int, anio_fin: int, empresa: str | None = None,
                        sistema_de: Mapping[str, str] | None = None, sistemas: Mapping[str, Mapping[str, str]] | None = None,
                        formato_01: Path | str | None = None, cargas: Sequence[Carga] | None = None, modelos: Sequence[str] = (), semilla: int = 0,
                        paso_meses: int = 1, ajustes: Mapping | None = None, orden: Mapping[str, Any] | None = None, dataset: Dataset | None = None,
                        log: Callable[[str], None] = lambda _m: None, exogenas_anuales: Path | str | None = None, region: str | None = None,
                        corte_exogenas: date | str | None = None, ciclo: Mapping[str, Any] | None = None,
                        progreso: Callable[..., None] | None = None, cancelado: Callable[[], bool] | None = None) -> dict[str, Any]:
    """De los libros a la proyección y su evaluación, de nivel superior para correr en el proceso del trabajo (031:RF-1, RF-13, RF-15).

    Sin Formato 01 de la empresa, lo construye con la cabecera; una proyección ya hecha con los mismos libros se devuelve tal cual.
    Con un registro de PBI y población, su huella entra en la firma: otro registro obliga a pronosticar de nuevo (031:RF-19).

    ``progreso`` y ``cancelado`` los pasa siempre el proceso del trabajo (027:RF-25); la cancelación la vigila ese proceso.
    Sin ellos, «Con proyecto» de un sistema real cayó el 05-12 en su primer paso, «unexpected keyword argument 'progreso'».
    """
    carpeta = Path(carpeta).resolve()
    registro = leer_exogenas_anuales(exogenas_anuales) if exogenas_anuales else None
    if ciclo is None:
        # 089:RF-135: sin conjunto del 050, el pronóstico activo del espacio en el que se proyecta.
        from ..aplicacion.aprendizaje_continuo import espacio_de_ruta
        ciclo = ganador_del_ciclo(espacio=espacio_de_ruta(carpeta))
    pedido = {'regla': REGLA['version'], 'proyecto': proyecto, 'anio_base': anio_base, 'anio_corto': anio_corto, 'anio_fin': anio_fin, 'modelos': list(modelos), 'semilla': semilla, 'paso_meses': paso_meses}
    # 031:RF-10: otro ganador publicado obliga a pronosticar de nuevo.
    pedido['ciclo'] = ciclo.get('candidate_id') if ciclo.get('usado') else None
    if registro is not None:
        pedido.update(exogenas=registro.huella, region=region, corte_exogenas=None if corte_exogenas is None else str(corte_exogenas))
    # 089:RF-127: el calendario y la temperatura del espacio también firman: con otros, la proyección se hace de nuevo,
    # como la de 15 minutos. Antes solo firmaban los libros y una proyección hecha sin calendario seguía valiendo.
    curva = dataset.exogenas if dataset is not None else (leer_exogenas(fuentes.exogenas) if fuentes is not None and fuentes.exogenas else None)
    if curva is not None:
        h = huellas_de_exogenas(curva)
        pedido.update(calendario=h['calendario'], clima=h['clima'])
    firma = _firma_de_fuentes(fuentes, pedido) if dataset is None else (dataset.huella + json.dumps(pedido, sort_keys=True))
    hecha = None if orden else pronostico_al_dia(carpeta, firma)
    if hecha is not None:
        return {'referencia': hecha, 'reutilizada': True}
    if dataset is None:
        log('Leyendo los libros de demanda…')
        dataset = armar_dataset(fuentes)
        dataset.huella = guardar_dataset(dataset, carpeta / 'dataset', anuales=registro)
    series: list[SerieMercado] = []
    notas: list[str] = []
    construido = None
    if formato_01:
        series, notas = formato_01_propio(leer_formato_01(formato_01), empresa=empresa, sistemas=None if not sistema_de else sorted(set(sistema_de.values())))
    else:
        tablas = formato_01_de_cabecera(dataset.objetivos, sistema_de=sistema_de or {}, sistemas=sistemas, empresa=empresa or '',
                                        anio_base=anio_base)                                       # 031:RF-38
        if tablas:
            construido = escribir_formato_01(carpeta / 'formato_01_construido.xlsx', tablas)
            try:
                series = formato_01_propio(leer_formato_01(construido), empresa=empresa)[0]
            except MercadoError as exc:
                notas.append(f'Formato 01 construido: {exc}')
    competencia = competir(dataset, modelos=modelos, formato_01=series, semilla=semilla, paso_meses=paso_meses, ajustes=ajustes, log=log,
                           exogenas_anuales=registro, region=region, corte_exogenas=corte_exogenas)
    extra = {'firma_fuentes': firma, 'notas_formato_01': notas, 'formato_01_construido': None if construido is None else construido.name}
    proyeccion, evaluacion = proyectar(dataset, competencia, proyecto=proyecto, anio_base=anio_base, anio_corto=anio_corto, anio_fin=anio_fin, cargas=cargas,
                                       sistema_de=sistema_de, formato_01=series, orden=orden, extra=extra, exogenas_anuales=registro,
                                       ciclo=ciclo)
    referencia = escribir_proyeccion(carpeta, proyeccion, evaluacion)
    if evaluacion['estado'] == 'aceptado':
        fijar_vigente(carpeta, referencia)
    if sistema_de:
        # 031:RF-39 (art. 7.4 y 7.8): energía, demanda máxima y factor de carga por sistema, y su Tabla N.° 1, con lo
        # medido en cabecera; en su propio fichero, para no tocar las huellas que lee el PIDE.
        anclas = formato_01_de_cabecera(dataset.objetivos, sistema_de=sistema_de, sistemas=sistemas, empresa=empresa or '')
        por_sistema = proyeccion_por_sistema(proyeccion, anclas, sistema_de=sistema_de, anio_00=anio_base,
                                             anio_medido=int(evaluacion['anio_ultimo_dato']), anio_fin=anio_fin)
        _escribir_json(carpeta / ARCHIVO_TABLA_N1, {'por_sistema': por_sistema, 'tabla_n1': tabla_n1(por_sistema),
                                                    'proyeccion': referencia})
    return {'referencia': referencia, 'reutilizada': False, 'evaluacion': resumen_de_la_evaluacion(evaluacion, carpeta)}


#: 031:RF-43: lo de la evaluación que vuelve al trabajo; lo demás (la competencia de cada grupo, sus series y avisos)
#: queda en ``evaluacion.json``.
RESUMEN_DE_LA_EVALUACION = ('estado', 'aceptacion', 'modelo', 'ganadores', 'horizonte_anios', 'horizonte_validado_anios',
                            'horizonte_validado_meses', 'anio_base', 'anio_corto', 'anio_fin', 'anio_ultimo_dato',
                            'ultimo_mes_medido', 'formato_01_construido', 'notas_formato_01', 'exogenas_anuales',
                            'huellas_exogenas')


def resumen_de_la_evaluacion(evaluacion: Mapping[str, Any], carpeta: Path) -> dict[str, Any]:
    """031:RF-43: la evaluación que devuelve ``pronosticar_estudio``: su resumen y la ruta de la entera.

    Corre en el proceso del trabajo y su resultado vuelve por una cola. El 05-12, la de un sistema real antes de «Con
    proyecto» llevaba la competencia entera de cada grupo (series, validaciones y avisos de todos sus alimentadores) y el
    trabajo cayó sin resultado. La entera ya está en disco, con su huella en ``proyeccion.json``.
    """
    return {**{k: evaluacion.get(k) for k in RESUMEN_DE_LA_EVALUACION if k in evaluacion},
            'ruta': str(Path(carpeta) / 'evaluacion.json')}

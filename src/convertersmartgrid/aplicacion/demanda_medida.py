"""Demanda medida: cabecera de alimentador y clientes importantes (spec 004, RF-22 a RF-39).

El operador preparaba las demandas cruzando a mano cuatro libros del área comercial y
de medición:

1. **Medidor por alimentador** (código de alimentador → código de medidor).
2. **Medición de cabecera**: una hoja por medidor, con un registro cada 15 min. Es la
   exportación de los medidores: columnas en cualquier orden y con nombres que cambian
   de un medidor a otro (``kW tot`` o ``kW tot mean``; ``PF sign tot us`` o ``PF lag
   mean``; a veces sin kVA). Algunos medidores salen partidos en una hoja por magnitud.
3. **Suministros**: código actual (``Suministro Act``), el anterior (``Suministro``),
   SED y radial.
4. **Clientes importantes del mes**, hoja resumen, en dos formatos: ``Nis/EA/ERI/Pot``
   (hasta abril) y ``SUMINISTRO/EA_TOTAL/ERI_TOTAL/POT_MAX`` (desde mayo).

Aquí solo se extrae y se cruza; no se reparte entre SED ni se aplica en DIgSILENT.

Un único lector, ``python-calamine``, abre ``.xls``, ``.xlsx`` y ``.xlsb``. Las columnas
se reconocen por su nombre normalizado (sin mayúsculas, tildes ni ``_-.``), con alias
genéricos y, delante, los que traiga la empresa en ``config/demanda_medida_alias.json``
(P13).
"""

from __future__ import annotations

import bisect
import calendar
import collections.abc
import copy
import hashlib
import itertools
import json
import math
import re
import unicodedata
from array import array
from dataclasses import asdict, dataclass, field, fields, replace
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any, Callable, Iterable, Iterator, Literal, Mapping, Sequence

from ..dominio.compat_pf import zip_estricto
from ..dominio.numeros_medidos import clave_codigo, numero
from ..dominio.estructura import Estructura, EstructuraError, construir
from .libros_por_anio import EXTENSIONES, DemandaError
from ..dominio.util import cuenta, plural

FILAS_CABECERA = 30          # dónde se busca la fila de cabecera de un libro
FILAS_DATOS_MINIMAS = 2      # una hoja de medición con menos no es un medidor

# Alias genéricos por campo, en orden de preferencia. Son nombres de los medidores y de
# los libros comerciales, no de una empresa: los de una empresa van en el JSON de config.
ALIAS: dict[str, tuple[str, ...]] = {
    'alimentador': ('codigo alimentador', 'cod alimentador', 'alimentador', 'feeder'),
    'medidor': ('medidor', 'codigo medidor', 'cod medidor', 'meter'),
    # «Local Time» antes que «Timestamp»: es la hora del lugar. En algunas hojas trae solo
    # la fecha, y entonces se usa la otra columna (ver ``_fecha_de``).
    'fecha': ('local time', 'fecha hora', 'fecha y hora', 'fecha', 'timestamp', 'hora'),
    'kw': ('kw tot', 'kw tot mean', 'kw total', 'kw', 'p kw', 'potencia activa'),
    'kvar': ('kvar tot', 'kvar tot mean', 'kvar total', 'kvar', 'q kvar', 'potencia reactiva'),
    'kva': ('kva tot', 'kva tot mean', 'kva total', 'kva', 'pot aparente', 'potencia aparente'),
    # «PF sign tot us» va el último: en los libros de una distribuidora real casi todos sus valores
    # pasan de ±100, con una codificación del medidor que no es un FP. Se usa solo si su
    # valor cabe en un FP (ver ``fp_decimal``); si no, el FP se calcula.
    'fp': ('pf lag mean', 'pf lead mean', 'fp', 'factor de potencia', 'pf', 'pf tot',
           'pf sign tot', 'pf sign tot us'),
    'suministro_act': (
        'suministro act', 'suministro actual', 'sum act', 'nis actual', 'nis act', 'nis [act]',
    ),
    'suministro': ('suministro', 'suministro anterior', 'nis anterior'),
    'sed': ('sed', 'subestacion', 'subestacion de distribucion'),
    'radial': ('radial', 'alimentador'),
    'nota_asignacion': ('nota asignacion', 'observacion', 'observaciones'),
    'cliente_codigo': ('nis', 'suministro', 'nro suministro', 'numero suministro'),
    'ea': ('ea', 'ea total', 'energia activa'),
    'eri': ('eri', 'eri total', 'energia reactiva inductiva'),
    'pot': ('pot max', 'pot', 'potencia maxima', 'potencia'),
    # 089:RF-108: las columnas de las hojas de 15 minutos de un cliente; las de cada empresa, en su JSON de alias.
    'dia': ('dia', 'day'),
    'hora': ('hora', 'hour', 'time'),
    # 022:RF-37: las filas de barra del libro de medidores, con su nivel y sus siglas.
    'nivel': ('nivel tension', 'nivel de tension', 'tension kv', 'kv'),
    # 022:RF-85: la columna «SET» del libro (siglas, código o nombre de la SET).
    'siglas': ('siglas', 'set', 'siglas set', 'sigla set', 'codigo set', 'cod set'),
    # 004:RF-56: el nombre del cliente; en los libros de julio de 2026, «CLIENTE». Los de
    # enero a abril no lo traen.
    'cliente_nombre': ('cliente', 'nombre cliente', 'nombre del cliente', 'razon social', 'nombre'),
    # 021:RF-71, RF-72: la tensión de línea del registro. Primero la media de las tres («Vll avg
    # mean» en las hojas de alimentador de Pisco); sin ella, cada una de línea («Vll ab», «Vll
    # bc» y «Vll ca» en las de barra, B-PA2T2), con «mean» o sin él.
    'tension': ('vll avg mean', 'vll avg', 'v ll avg mean', 'v ll avg', 'vll mean', 'u ll avg',
                'tension de linea', 'tension linea'),
    'tension_ab': ('vll ab mean', 'vll ab', 'v ll ab', 'vab', 'v ab', 'uab'),
    'tension_bc': ('vll bc mean', 'vll bc', 'v ll bc', 'vbc', 'v bc', 'ubc'),
    'tension_ca': ('vll ca mean', 'vll ca', 'v ll ca', 'vca', 'v ca', 'uca'),
}
MAGNITUDES = ('kw', 'kvar', 'kva', 'fp')
NOMBRE = {'kw': 'kW', 'kvar': 'kVAR', 'kva': 'kVA', 'fp': 'FP'}
#: 021:RF-71: las columnas de tensión. No son magnitudes de la hoja: una hoja con kW y tensión
#: sigue siendo la de una sola magnitud para unir un medidor partido en hojas (RF-25, RF-44).
TENSIONES = ('tension', 'tension_ab', 'tension_bc', 'tension_ca')
#: 021:RF-82: fuera de esta banda, la tensión medida no se aplica sola en la fuente.
BANDA_TENSION_FUENTE_PU = (0.90, 1.10)


#: 070:RF-57: lo que decidió el usuario para el análisis por alimentadores (028:RF-27); con más, por SET o por sistema.
#: No es el tamaño de la red: esta acepta cualquier número de alimentadores (P2).
MAX_ALIMENTADORES_ANALISIS = 3


# =========================================================================== normalizar
def normalizar(texto: Any) -> str:
    """Cabecera o nombre de hoja comparable: sin mayúsculas, tildes ni ``_-.``."""
    t = unicodedata.normalize('NFKD', '' if texto is None else str(texto))
    t = ''.join(c for c in t if not unicodedata.combining(c)).casefold()
    return ' '.join(re.sub(r'[_\-.]+', ' ', t).split())


# 002:RF-2/3: aquí y no en libros_nuevos, que importa este módulo: el aviso de los días de más del lector de
# clientes (089:RF-113) lo necesita, y desde allí formaba un ciclo.
MESES = ('enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto', 'septiembre', 'octubre',
         'noviembre', 'diciembre')


def nombre_de_mes(mes: str | None) -> str:
    """«2026-10» → «octubre 2026»."""
    if not mes or not re.fullmatch(r'\d{4}-\d{2}', mes):
        return 'mes sin reconocer'
    return f'{MESES[int(mes[5:]) - 1]} {mes[:4]}'


def fp_decimal(valor: float | None) -> float | None:
    """FP en tanto por uno y con su signo: ``98.5`` → ``0.985``, ``-97`` → ``-0.97``.

    ``PF lag mean`` y ``PF lead mean`` vienen en porcentaje. Un valor de más de ±100 no
    es un FP (``PF sign tot us`` lo codifica de otra forma): se descarta y el FP se
    calcula con kW y kVA.
    """
    if valor is None:
        return None
    if abs(valor) <= 1:
        return valor
    if abs(valor) <= 100:
        return valor / 100.0
    return None


def cargar_alias(path: Path | str | None) -> dict[str, tuple[str, ...]]:
    """Alias de la empresa (``{campo: [cabeceras]}``) delante de los genéricos."""
    alias = dict(ALIAS)
    if path is None or not Path(path).is_file():
        return alias
    try:
        extra = json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError, ValueError) as exc:
        raise DemandaError(f'{Path(path).name}: no es un JSON válido ({exc}).') from exc
    if not isinstance(extra, dict):
        raise DemandaError(f'{Path(path).name}: debe ser un objeto {{campo: [cabeceras]}}.')
    for campo, nombres in extra.items():
        if campo not in ALIAS:
            raise DemandaError(f'{Path(path).name}: campo desconocido {campo!r}. '
                               f'Válidos: {", ".join(ALIAS)}.')
        if isinstance(nombres, str):
            nombres = [nombres]
        alias[campo] = tuple(dict.fromkeys([normalizar(n) for n in nombres] + list(ALIAS[campo])))
    return alias


def columnas(cabecera: Sequence[Any], campos: Iterable[str],
             alias: dict[str, tuple[str, ...]] = ALIAS) -> dict[str, int]:
    """``{campo: índice}`` de los campos que estén, por alias y no por posición (RF-26).

    Un campo toma el primer alias de su lista que aparezca, y una columna no se asigna a
    dos campos (``Suministro`` no puede ser a la vez el actual y el anterior).
    """
    norm = [normalizar(c) for c in cabecera]
    usadas: set[int] = set()
    out: dict[str, int] = {}
    for campo in campos:
        for nombre in alias[campo]:
            hallado = next((i for i, c in enumerate(norm) if c == nombre and i not in usadas), None)
            if hallado is not None:
                out[campo] = hallado
                usadas.add(hallado)
                break
    return out


def abrir_libro(path: Path | str):
    try:
        from python_calamine import CalamineWorkbook
    except ImportError as exc:
        raise DemandaError('Leer .xls/.xlsx/.xlsb necesita python-calamine: '
                           'pip install -r requirements.txt') from exc
    src = Path(path)
    if not src.is_file():
        raise DemandaError(f'No se encuentra el fichero: {src}')
    if src.suffix.lower() not in EXTENSIONES:
        raise DemandaError(f'{src.name}: extensión no soportada; use ' + ', '.join(EXTENSIONES))
    try:
        return CalamineWorkbook.from_path(str(src))
    except Exception as exc:  # noqa: BLE001 - calamine da errores propios; se nombra el libro
        raise DemandaError(f'{src.name}: no se pudo abrir ({exc}).') from exc


def filas_de_hoja(libro, hoja: str) -> list[list[Any]]:
    return libro.get_sheet_by_name(hoja).to_python(skip_empty_area=False)


def iterar_filas_de_hoja(libro, hoja: str) -> Iterator[list[Any]]:
    """Las filas de ``filas_de_hoja`` una a una: una hoja de cientos de miles de filas no se vuelca entera (072:RF-40)."""
    datos = libro.get_sheet_by_name(hoja)
    # calamine entra en pánico (sheet.rs, un unwrap sobre None) al recorrer una hoja sin celdas: el 06-12 la
    # «|PRIVATE|RawData» de la medición y las hojas vacías de los libros de clientes tumbaron el «Con proyecto» de Nasca.
    if not datos.height or not datos.width:
        return iter(())
    return iter(datos.iter_rows())


def hojas_del_libro(path: Path | str, hoja: str | None = None) -> tuple[list[str], str | None, list[list[Any]]]:
    """Las hojas, la elegida o la primera, y sus filas; sin esa hoja, sin filas (077:RF-63)."""
    libro = abrir_libro(path)
    hojas = list(libro.sheet_names)
    elegida = hoja if hoja is not None else (hojas[0] if hojas else None)
    return hojas, elegida, filas_de_hoja(libro, elegida) if elegida in hojas else []


@dataclass(frozen=True)
class LibroClientesMes:
    """Un libro mensual indexado, incluida la evidencia de cómo se obtuvo su mes."""

    path: str
    #: Ruta relativa a la carpeta elegida («2025/0125 Pulso e.xlsx», 025:RF-3).
    nombre: str
    mes: str | None
    origen_mes: Literal['nombre', 'contenido', 'hojas', 'manual', 'sin_mes']
    mtime_ns: int
    size: int
    activo: bool
    avisos: tuple[str, ...] = ()
    #: Año de su carpeta, o None si está suelto (025:RF-1).
    anio: int | None = None


@dataclass(frozen=True)
class ClientPeriodEvidence:
    status: str
    period: str | None
    file: str | None
    sheet: str | None
    fingerprint: str | None
    period_origin: str | None
    warning: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


_MES_VALIDO = re.compile(r'^(?P<anio>\d{4})-(?P<mes>0[1-9]|1[0-2])$')


def periodo_de_fecha(value: Any) -> str | None:
    """Mes ``AAAA-MM`` de una fecha de medición, sin depender del formato fuente."""
    if isinstance(value, datetime):
        return f'{value.year:04d}-{value.month:02d}'
    if isinstance(value, date):
        return f'{value.year:04d}-{value.month:02d}'
    text = str(value or '').strip()
    if not text:
        return None
    iso = re.match(r'^(?P<anio>\d{4})-(?P<mes>0[1-9]|1[0-2])(?:-\d{2})?', text)
    if iso:
        return f"{iso.group('anio')}-{iso.group('mes')}"
    local = re.match(
        r'^\d{1,2}[/.-](?P<mes>0?[1-9]|1[0-2])[/.-](?P<anio>\d{4})(?:\s|$)', text,
    )
    if local:
        return f"{local.group('anio')}-{int(local.group('mes')):02d}"
    return None


def en_periodo(fecha: Any, periodo: str | None) -> bool:
    """La fecha está en el periodo: un mes ``AAAA-MM`` o un año ``AAAA`` (025:RF-7).

    Sin periodo, cualquier fecha. El año entero es para calibrar con la máxima de un año
    de medición (2025, junto a la de 2026) sin elegir un mes.
    """
    if not periodo:
        return True
    mes = periodo_de_fecha(fecha)
    if mes is None:
        return False
    return mes[:4] == periodo if len(periodo) == 4 else mes == periodo


def _mes_valido(valor: str) -> str:
    mes = str(valor).strip()
    if not _MES_VALIDO.fullmatch(mes):
        raise DemandaError(f'Mes no válido {valor!r}; use AAAA-MM.')
    return mes


def mes_de_nombre(nombre: str, patron: str | Sequence[str] | None) -> str | None:
    """Mes AAAA-MM extraído con los grupos mes y anio del perfil.

    El perfil puede dar varios patrones (025:RF-6b): la empresa que cambia la forma del
    nombre de un año a otro. Vale el primero que casa.
    """
    if not patron:
        return None
    for uno in ([patron] if isinstance(patron, str) else list(patron)):
        mes = _mes_de_un_patron(nombre, uno)
        if mes:
            return mes
    return None


def _mes_de_un_patron(nombre: str, patron: str) -> str | None:
    try:
        expresion = re.compile(patron)
    except re.error as exc:
        raise DemandaError(f'patron_libro_clientes no es válido: {exc}.') from exc
    if {'mes', 'anio'} - set(expresion.groupindex):
        raise DemandaError('patron_libro_clientes debe tener grupos «mes» y «anio».')
    hallado = expresion.fullmatch(Path(nombre).name)
    if hallado is None:
        return None
    mes, anio = hallado.group('mes'), hallado.group('anio')
    if not mes.isdigit() or not anio.isdigit() or not 1 <= int(mes) <= 12:
        return None
    if len(anio) == 2:
        anio = f'{2000 + int(anio):04d}'
    elif len(anio) != 4:
        return None
    return f'{int(anio):04d}-{int(mes):02d}'


#: Nombres de mes que se reconocen en un nombre de libro (025:RF-6): enteros y abreviados,
#: en español y en inglés; «set» es la abreviatura de septiembre en Perú.
_NOMBRES_MES: dict[str, int] = {}
for _n, (_es, _en) in enumerate(zip(
        ('enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto',
         'septiembre', 'octubre', 'noviembre', 'diciembre'),
        ('january', 'february', 'march', 'april', 'may', 'june', 'july', 'august',
         'september', 'october', 'november', 'december')), start=1):
    for _clave in (_es, _es[:3], _en, _en[:3]):
        _NOMBRES_MES[_clave] = _n
_NOMBRES_MES.update({'setiembre': 9, 'set': 9, 'sept': 9})


def mes_generico(nombre: str, anio: int) -> str | None:
    """Mes ``AAAA-MM`` del nombre de un libro de la carpeta de ``anio`` (025:RF-6).

    Sin patrón de la empresa: una distribuidora real pasó de «0126clientesImportantes» en 2026 a
    «0125 Pulso e» en 2025, y otra empresa nombrará de otra forma. Se aceptan ``MMAA``,
    ``AAMM``, ``AAAAMM``, ``MMAAAA``, ``AAAA-MM``, ``MM-AAAA`` y el nombre del mes, solo
    del año de la carpeta. Con ningún mes o con dos distintos no se supone nada: queda
    la fecha dentro del libro (013:RF-4).
    """
    base = Path(nombre).stem.casefold()
    corto = anio % 100
    meses: set[int] = set()

    def poner(mes: int) -> None:
        if 1 <= mes <= 12:
            meses.add(mes)

    for m in re.finditer(r'(?<!\d)(\d{4})[-_. ](\d{1,2})(?!\d)', base):          # AAAA-MM
        if int(m.group(1)) == anio:
            poner(int(m.group(2)))
    for m in re.finditer(r'(?<!\d)(\d{1,2})[-_. ](\d{4})(?!\d)', base):          # MM-AAAA
        if int(m.group(2)) == anio:
            poner(int(m.group(1)))
    for m in re.finditer(r'(?<!\d)(\d{6})(?!\d)', base):                         # AAAAMM, MMAAAA
        t = m.group(1)
        if int(t[:4]) == anio:
            poner(int(t[4:]))
        if int(t[2:]) == anio:
            poner(int(t[:2]))
    for m in re.finditer(r'(?<!\d)(\d{4})(?!\d)', base):                         # MMAA, AAMM
        t = m.group(1)
        if int(t[2:]) == corto:
            poner(int(t[:2]))
        if int(t[:2]) == corto:
            poner(int(t[2:]))
    for palabra in re.findall(r'[^\W\d_]+', base):
        if palabra in _NOMBRES_MES:
            poner(_NOMBRES_MES[palabra])
    if len(meses) != 1:
        return None
    return f'{anio:04d}-{next(iter(meses)):02d}'


def _mes_de_valor(valor: Any, *, columna_fecha: bool) -> str | None:
    if isinstance(valor, datetime):
        return f'{valor.year:04d}-{valor.month:02d}'
    if isinstance(valor, date):
        return f'{valor.year:04d}-{valor.month:02d}'
    if not columna_fecha or not isinstance(valor, str):
        return None
    texto = valor.strip()
    iso = re.fullmatch(r'(?P<anio>\d{4})-(?P<mes>0[1-9]|1[0-2])(?:-\d{2})?', texto)
    if iso:
        return f"{int(iso.group('anio')):04d}-{int(iso.group('mes')):02d}"
    periodo = re.fullmatch(r'(?P<mes>0[1-9]|1[0-2])[/.-](?P<anio>\d{4})', texto)
    if periodo:
        return f"{int(periodo.group('anio')):04d}-{int(periodo.group('mes')):02d}"
    # 104:RF-28: la FECHA de las hojas de 2026 es texto «01/06/2026» (día/mes/año, como periodo_de_fecha).
    local = re.fullmatch(r'\d{1,2}[/.-](?P<mes>0?[1-9]|1[0-2])[/.-](?P<anio>\d{4})(?:\s.*)?', texto)
    if local:
        return f"{int(local.group('anio')):04d}-{int(local.group('mes')):02d}"
    return None


def meses_de_contenido(path: Path | str, alias=ALIAS) -> set[str]:
    """Meses explícitos dentro del libro; no interpreta números ni texto ambiguo."""
    libro = abrir_libro(path)
    nombres_fecha = {normalizar(n) for n in alias.get('fecha', ())}
    nombres_fecha.update({'mes', 'periodo'})
    meses: set[str] = set()
    for hoja in libro.sheet_names:
        filas = filas_de_hoja(libro, hoja)
        # Una celda que el motor ya tipó como fecha es evidencia aun fuera de una tabla.
        for fila in filas:
            for valor in fila:
                mes = _mes_de_valor(valor, columna_fecha=False)
                if mes:
                    meses.add(mes)
        # Las cadenas solo se aceptan bajo una columna que diga fecha, mes o periodo.
        for i, fila in enumerate(filas[:FILAS_CABECERA]):
            indices = [j for j, valor in enumerate(fila) if normalizar(valor) in nombres_fecha]
            if not indices:
                continue
            for datos in filas[i + 1:]:
                for j in indices:
                    valor = datos[j] if j < len(datos) else None
                    mes = _mes_de_valor(valor, columna_fecha=True)
                    if mes:
                        meses.add(mes)
            break
    return meses


def catalogar_libros_clientes(carpeta: Path | str, patron: str | Sequence[str] | None,
                              asignaciones: dict[str, str] | None = None,
                              alias=ALIAS) -> list[LibroClientesMes]:
    """Indexa una carpeta o un libro y activa uno solo por mes (013:RF-1 a RF-5).

    Una carpeta se recorre con sus subcarpetas de año (025:RF-1): cada libro lleva su ruta
    relativa y su año, y su mes sale del patrón del perfil, de la regla general del nombre
    dentro de su año (025:RF-6) o de la fecha de dentro (013:RF-4).
    """
    from .libros_por_anio import arbol_de_libros

    fuente = Path(carpeta)
    if fuente.is_file():
        if fuente.suffix.lower() not in EXTENSIONES:
            raise DemandaError(f'{fuente.name}: extensión no soportada; use ' + ', '.join(EXTENSIONES))
        rutas = [(fuente, fuente.name, None)]
    elif fuente.is_dir():
        # 104:RF-27: elegida la carpeta de un año («…/2025»), sus libros son de ese año. Antes quedaban sin
        # año y sin el mes de su nombre: «0125 Pulso e» … «0625 Pulso» y «1025 Pulso» no daban mes, y sus
        # hojas «día, hora» se quedaban fuera del pronóstico (a 301 de 323 clientes les faltaba octubre).
        anio_raiz = int(fuente.name) if re.fullmatch(r'\d{4}', fuente.name) else None
        rutas = [(x.ruta, x.relativa, x.anio if x.anio is not None else anio_raiz)
                 for x in arbol_de_libros(fuente)]
    else:
        raise DemandaError(f'No se encuentra la fuente de clientes: {fuente}')

    manuales = asignaciones or {}
    catalogo: list[LibroClientesMes] = []
    for path, relativa, anio in rutas:
        manual = next((manuales[k] for k in (str(path), path.as_posix(), relativa, path.name)
                       if k in manuales), None)
        if manual is not None:
            mes, origen = _mes_valido(manual), 'manual'
        else:
            mes = mes_de_nombre(path.name, patron)
            if mes is None and anio is not None:
                mes = mes_generico(path.name, anio)
            origen = 'nombre' if mes else 'sin_mes'
        avisos: tuple[str, ...] = ()
        if mes is None and manual is None:
            # Sin mes en el nombre el libro se abre de todos modos: «0926 Clientes_spl.xlsx»
            # (el de suministros) tiene fechas de septiembre y se activaba como clientes de
            # ese mes. Sin hoja «resumen» no es de clientes (004:RF-65).
            hojas_del_libro = abrir_libro(path).sheet_names
            if not _hojas_resumen(hojas_del_libro):
                avisos = ('sin hoja «resumen»: no es un libro de clientes importantes '
                          '(¿es el de suministros?); no se usa.',)
            else:
                internos = meses_de_contenido(path, alias)
                if len(internos) == 1:
                    mes, origen = next(iter(internos)), 'contenido'
                else:
                    # 104:RF-28: sin carpeta de año, el mes del nombre con el año de sus fechas, si ese mes está
                    # entre ellas. «0526clientesImportantes» trae del 01-05 00:15 al 01-06 00:00: dos meses.
                    candidatos = {m for m in (mes_generico(path.name, int(a)) for a in {x[:4] for x in internos})
                                  if m in internos}
                    if len(candidatos) == 1:
                        mes, origen = candidatos.pop(), 'contenido'
                if mes is None and anio is not None:
                    # 089:RF-111: ni el fichero ni las filas lo dicen; el nombre de una hoja («resumen marzo») sí.
                    de_hojas = {m for m in (mes_generico(h, anio) for h in hojas_del_libro) if m}
                    if len(de_hojas) == 1:
                        mes, origen = de_hojas.pop(), 'hojas'
                if mes is None:
                    # 104:RF-29: no se calla. Sin mes, las hojas «día, hora» no se pueden fechar.
                    avisos = ('no se reconoce su mes ni por el nombre ni por sus fechas: sus hojas «día, hora» '
                              'no se pueden fechar y quedan fuera; asígnele el mes o déjelo en la carpeta de su año.',)
        activo = mes is not None
        if (mes is not None and anio is not None and origen != 'manual'
                and mes[:4] != f'{anio:04d}'):
            # 025:RF-5: un libro de 2026 dejado en la carpeta de 2025 mezclaría los años.
            activo = False
            avisos = (*avisos, f'su mes es {mes} y está en la carpeta {anio}: no se usa; '
                               'muévalo a la carpeta de su año o asígnele el mes.')
        stat = path.stat()
        catalogo.append(LibroClientesMes(
            path=str(path), nombre=relativa, mes=mes, origen_mes=origen,
            mtime_ns=stat.st_mtime_ns, size=stat.st_size, activo=activo, avisos=avisos,
            anio=anio,
        ))

    por_mes: dict[str, list[int]] = {}
    for i, libro in enumerate(catalogo):
        if libro.mes and libro.activo:
            por_mes.setdefault(libro.mes, []).append(i)
    for mes, indices in por_mes.items():
        if len(indices) < 2:
            continue
        ganador = max(indices, key=lambda i: (catalogo[i].mtime_ns, catalogo[i].nombre))
        nombres = ', '.join(catalogo[i].nombre for i in indices)
        aviso = (f'{mes}: hay libros duplicados ({nombres}); '
                 f'se usa {catalogo[ganador].nombre}, el más reciente.')
        for i in indices:
            catalogo[i] = replace(
                catalogo[i], activo=i == ganador, avisos=(*catalogo[i].avisos, aviso))
    return catalogo


def buscar_cabecera(filas: Sequence[Sequence[Any]], campos: Sequence[str], alias,
                     obligatorios: Sequence[str]) -> tuple[int, dict[str, int]] | None:
    for i, fila in enumerate(filas[:FILAS_CABECERA]):
        cols = columnas(fila, campos, alias)
        if all(c in cols for c in obligatorios):
            return i, cols
    return None


def texto_de_celda(fila: Sequence[Any], indice: int | None) -> str:
    if indice is None or indice >= len(fila) or fila[indice] is None:
        return ''
    v = fila[indice]
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return str(v).strip()


def _celda(fila: Sequence[Any], indice: int | None) -> Any:
    return fila[indice] if indice is not None and indice < len(fila) else None


# =========================================================================== medidores
@dataclass(frozen=True)
class Medidor:
    alimentador: str
    medidor: str
    fila: int


def leer_medidores(path: Path | str, alias=ALIAS) -> list[Medidor]:
    """Filas del libro medidor por alimentador, de su primera hoja con esas columnas."""
    libro = abrir_libro(path)
    for hoja in libro.sheet_names:
        filas = filas_de_hoja(libro, hoja)
        hallada = buscar_cabecera(filas, ('alimentador', 'medidor'), alias, ('alimentador', 'medidor'))
        if hallada is None:
            continue
        i, cols = hallada
        out = []
        for n, fila in enumerate(filas[i + 1:], start=i + 2):
            ali, med = texto_de_celda(fila, cols['alimentador']), texto_de_celda(fila, cols['medidor'])
            if ali and med:
                out.append(Medidor(ali, med, n))
        return out
    raise DemandaError(f'{Path(path).name}: ninguna hoja tiene columnas de alimentador y medidor.')


def partir_medidores(celda: str) -> list[str]:
    """Una celda puede traer dos medidores: «IN191_V18 Y IN191_V119» en el libro real."""
    return [m.strip() for m in re.split(r'\s+(?:y|e)\s+|\s*[,;/+]\s*', celda, flags=re.I) if m.strip()]


def alimentadores_de(medidores: Sequence[Medidor]) -> list[str]:
    """Alimentadores del libro, sin repetir y ordenados, para elegir de una lista (RF-42).

    El libro real repite el código con otra grafía («PA297» y «pa 297»): se queda la
    primera que aparece.
    """
    vistos: dict[str, str] = {}
    for m in medidores:
        vistos.setdefault(clave_codigo(m.alimentador), m.alimentador)
    return sorted(vistos.values(), key=clave_codigo)


def medidores_de(medidores: Sequence[Medidor], alimentador: str,
                 equivalentes: Iterable[str] = ()) -> list[str]:
    """Cada medidor que el libro asigna al alimentador, sin repetir y en su orden (RF-22).

    ``equivalentes``: otras grafías del mismo alimentador según la estructura (022:RF-81),
    CHN191 en el libro para el CN191 de la red.
    """
    claves = {clave_codigo(alimentador)} | {clave_codigo(e) for e in equivalentes}
    return list(dict.fromkeys(parte for m in medidores if clave_codigo(m.alimentador) in claves
                              for parte in partir_medidores(m.medidor)))


# =========================================================================== cabecera
def libros_de_cabecera(rutas: Iterable[Path | str]) -> list[Path]:
    """Ficheros de cabecera: cada ruta es un libro o una carpeta con libros (RF-39).

    Una carpeta se recorre entera, con sus subcarpetas de año (025:RF-1): elegir los del
    año de la máxima es de quien busca (``libros_por_anio.libros_del_periodo``).
    """
    from .libros_por_anio import arbol_de_libros

    out: list[Path] = []
    for ruta in rutas:
        p = Path(ruta)
        if p.is_dir():
            out += [x.ruta for x in arbol_de_libros(p)]
        elif p.is_file():
            out.append(p)
        else:
            raise DemandaError(f'No existe: {p}')
    if not out:
        raise DemandaError('No hay libros de medición de cabecera (.xls, .xlsx, .xlsb).')
    return list(dict.fromkeys(out))


def hojas_del_medidor(hojas: Sequence[str], medidor: str) -> tuple[list[str], list[str]]:
    """Hojas del medidor en un libro: la de su nombre y sus partes (RF-24, RF-25).

    La entera es la que se llama como el medidor. Las partes son ``<medidor>_<sufijo>``,
    una por magnitud: el sufijo va tras un separador, para que ``X1`` no encuentre
    ``X10``. En los libros de Ica hay medidores con las dos: una hoja con su nombre sin kW
    y el kW en una de sus partes.
    """
    clave = clave_codigo(medidor)
    enteras = [h for h in hojas if clave_codigo(h) == clave]
    patron = re.compile(r'^\s*' + r'[\s_\-.]*'.join(map(re.escape, medidor.strip()))
                        + r'[\s_\-.]+\S', re.I)
    partes = [h for h in hojas if patron.match(h) and h not in enteras]
    return enteras[:1], partes


def indexar_libro_cabecera(path: Path | str, alias=ALIAS) -> dict[str, Any]:
    """Hojas de medición de un libro y los meses con registro (025:RF-28, RF-29).

    Para el índice por año de la web: qué trae cada libro, sin buscar ninguna máxima. Un
    libro que no se abre o sin ninguna hoja con fecha y kW no se rechaza: queda con su
    motivo, y los demás siguen.
    """
    try:
        libro = abrir_libro(path)
        hojas, meses = [], set()
        for hoja in libro.sheet_names:
            registros, usadas = registros_de_hoja(filas_de_hoja(libro, hoja), alias)
            if 'kw' not in usadas or not registros:
                continue
            hojas.append(hoja)
            meses.update(m for m in (periodo_de_fecha(r.fecha) for r in registros) if m)
    except Exception as exc:  # noqa: BLE001 - calamine da errores propios; no se calla: es el motivo (RF-29)
        return {'hojas': [], 'meses': [], 'error': str(exc) or exc.__class__.__name__}
    error = None if hojas else 'ninguna hoja tiene columnas de fecha y kW: no es una medición de cabecera'
    return {'hojas': hojas, 'meses': sorted(meses), 'error': error}


def hojas_del_alimentador(hojas: Sequence[str], alimentador: str) -> list[str]:
    """Hojas que se llaman como el alimentador, solo o tras un prefijo separado (025:RF-12).

    «L-PA297», «ALIM PA297» o «PA297»; no «PA2970» ni «PA297_kW»: el código va al final y
    entero. Sin prefijos de una empresa: cualquiera separado por guion, espacio, punto o
    subrayado.
    """
    codigo = alimentador.strip()
    if not codigo:
        return []
    patron = re.compile(r'^(?:.*[\s_\-.])?' + re.escape(codigo) + r'\s*$', re.I)
    return [h for h in hojas if patron.match(h.strip())]


def base_del_medidor(medidor: str) -> str | None:
    """Medidor del que ``medidor`` es un canal: ``IN191_V18`` → ``IN191`` (RF-44).

    En Ica el libro de medidores nombra canales sueltos de un medidor (``IN191_V18``, el
    kW) y su kVAR está en la hoja hermana ``IN191_V19``. La base ha de tener un dígito:
    sin él, ``L-6613`` daría ``L`` y juntaría hojas de medidores distintos.
    """
    m = re.match(r'^(.+?)[\s_\-.]+[^\s_\-.]+$', medidor.strip())
    if m is None or not any(c.isdigit() for c in m.group(1)):
        return None
    return m.group(1)


@dataclass
class Registro:
    fecha: Any
    valores: dict[str, float | None] = field(default_factory=dict)
    # Columna de la que salió el FP de este registro: «lag» o «lead» según el registro.
    fuente_fp: str | None = None
    fila_origen: int | None = None
    # 021:RF-71: columna (o columnas) de la que salió la tensión de línea ``valores['v']``.
    fuente_tension: str | None = None


def _tension_de(fila: Sequence[Any], cols: Mapping[str, int],
                cabecera: Sequence[Any]) -> tuple[float | None, str | None]:
    """La tensión de línea del registro y de dónde sale (021:RF-71).

    La media de las tres si la hoja la trae; si no, el promedio de las de línea que tengan
    valor. Un cero o un vacío no es una tensión: un medidor sin tensión la deja en blanco.
    """
    media = numero(_celda(fila, cols.get('tension'))) if 'tension' in cols else None
    if media is not None and media > 0:
        return media, str(cabecera[cols['tension']]).strip()
    lineas = [(str(cabecera[cols[k]]).strip(), numero(_celda(fila, cols[k])))
              for k in ('tension_ab', 'tension_bc', 'tension_ca') if k in cols]
    lineas = [(n, v) for n, v in lineas if v is not None and v > 0]
    if not lineas:
        return None, None
    return sum(v for _n, v in lineas) / len(lineas), 'promedio de ' + ', '.join(n for n, _v in lineas)


#: 081:RF-92 (A5 del §10.7): los números de serie de Excel que se toman por fecha, del 1990-01-01 al 2100-01-01. Fuera
#: de ahí un número en la columna de fecha no es una fecha de medición: un año (2026) se leería como 1905-07-18.
SERIE_EXCEL_DESDE, SERIE_EXCEL_HASTA = 32874, 73051
#: El día 0 del sistema 1900 de Excel, ya corregido su 29 de febrero de 1900 inexistente.
_ORIGEN_EXCEL = datetime(1899, 12, 30)


def fecha_de_serie_excel(valor: Any) -> datetime | None:
    """081:RF-92: la fecha y hora de un número de serie de Excel, al segundo; ``None`` si no lo es.

    Una celda de fecha sin formato de fecha llega como número (45658,5 es el 2025-01-01 a las 12:00). Antes el registro
    guardaba el número, y la máxima y la curva lo descartaban sin decirlo: el medidor parecía no tener registros.
    """
    if isinstance(valor, bool) or not isinstance(valor, (int, float)) or not math.isfinite(valor):
        return None
    if not SERIE_EXCEL_DESDE <= valor < SERIE_EXCEL_HASTA:
        return None
    return _ORIGEN_EXCEL + timedelta(seconds=round(float(valor) * 86400))


def _fecha_de(fila: Sequence[Any], cols_fecha: Sequence[int]) -> Any:
    """La primera columna de fecha que trae hora; si ninguna, la de un número de serie de Excel, o la primera con algo."""
    valores = [_celda(fila, i) for i in cols_fecha]
    for v in valores:
        if isinstance(v, (datetime, date)):
            return v
    for v in valores:                                                       # 081:RF-92
        if (serie := fecha_de_serie_excel(v)) is not None:
            return serie
    return next((v for v in valores if v not in (None, '')), None)


def registros_de_hoja(filas: Sequence[Sequence[Any]], alias) -> tuple[list[Registro], dict[str, str]]:
    """Registros de una hoja de medición y qué cabecera se usó para cada magnitud."""
    hallada = None
    for i, fila in enumerate(filas[:FILAS_CABECERA]):
        cols = columnas(fila, MAGNITUDES, alias)
        if cols and any(normalizar(c) in alias['fecha'] for c in fila):
            hallada = (i, cols)
            break
    if hallada is None:
        return [], {}
    i, cols = hallada
    cabecera = filas[i]
    norm = [normalizar(c) for c in cabecera]
    cols_fecha = [norm.index(a) for a in alias['fecha'] if a in norm]
    # 060:RF-5: una celda date en Local Time es medianoche si esa columna sí
    # contiene horas. Elegir Timestamp solo en esa fila desplazaba 00:00 a 05:00.
    # Cuando toda Local Time es fecha sin hora, conserva preferencia Timestamp.
    con_hora = [c for c in cols_fecha if any(isinstance(_celda(f, c), datetime)
                and _celda(f, c).time() != datetime.min.time() for f in filas[i + 1:])]
    cols_fecha = con_hora + [c for c in cols_fecha if c not in con_hora]
    # Las dos de FP de los medidores: «lag» (inductivo) y «lead» (capacitivo); se toma
    # la que tenga valor en el registro.
    cols_fp = [norm.index(a) for a in alias['fp'] if a in norm]
    usadas = {k: str(cabecera[v]).strip() for k, v in cols.items()}
    # 021:RF-71: la tensión va aparte de ``usadas``; un alias de la empresa sin tensión no falla.
    cols_v = {k: v for k, v in columnas(cabecera, [t for t in TENSIONES if t in alias], alias).items()
              if v not in cols.values()}
    registros = []
    for fila_excel, fila in enumerate(filas[i + 1:], start=i + 2):
        fecha = _fecha_de(fila, cols_fecha)
        valores = {k: numero(_celda(fila, v)) for k, v in cols.items() if k != 'fp'}
        fp, fuente = None, None
        for c in cols_fp:
            fp = fp_decimal(numero(_celda(fila, c)))
            if fp is not None:
                fuente = str(cabecera[c]).strip()
                break
        if 'fp' in cols:
            valores['fp'] = fp
        if fecha is None and not any(v is not None for v in valores.values()):
            continue
        registro = Registro(fecha, valores, fuente, fila_excel)
        if cols_v:
            tension, registro.fuente_tension = _tension_de(fila, cols_v, cabecera)
            if tension is not None:
                valores['v'] = tension
        registros.append(registro)
    # python-calamine devuelve una fecha sin hora (``date``) para el registro de las 00:00
    # y con hora para los demás: la máxima a medianoche salía sin su hora y, en un medidor
    # partido en hojas, no casaba por fecha con la misma hora de otra hoja. En una hoja con
    # hora, esa fecha es la medianoche de ese día.
    if any(isinstance(r.fecha, datetime) for r in registros):
        for r in registros:
            if type(r.fecha) is date:
                r.fecha = datetime(r.fecha.year, r.fecha.month, r.fecha.day)
    return registros, usadas


def _unir_por_fecha(partes: Sequence[list[Registro]]) -> list[Registro]:
    """Un medidor partido en una hoja por magnitud: un registro por fecha y hora (RF-25)."""
    por_fecha: dict[Any, Registro] = {}
    for registros in partes:
        for r in registros:
            if r.fecha is None:
                continue
            destino = por_fecha.setdefault(r.fecha, Registro(r.fecha))
            for k, v in r.valores.items():
                if v is not None or k not in destino.valores:
                    destino.valores[k] = v
            destino.fuente_fp = destino.fuente_fp or r.fuente_fp
            destino.fuente_tension = destino.fuente_tension or r.fuente_tension
    return list(por_fecha.values())


def _antes(a: Any, b: Any) -> bool:
    """``a`` es anterior a ``b``; con fechas no comparables, conserva el orden de lectura."""
    try:
        return a is not None and b is not None and a < b
    except TypeError:
        return False


#: 004:RF-108: las fechas de una curva compacta son enteros de microsegundos desde esta fecha; ``datetime`` no guarda
#: nada más fino, así que la vuelta es exacta.
_EPOCA = datetime(1970, 1, 1)
_MICRO = timedelta(microseconds=1)


def _es_fecha_compactable(fecha: Any) -> bool:
    return type(fecha) is datetime and fecha.tzinfo is None


class CurvaMedida(collections.abc.Sequence):
    """La curva ``(fecha, kW, kVAR)`` de un medidor en tres arreglos; se recorre como la lista de tuplas (004:RF-108).

    Un año de registros de 15 minutos son unos 35 000 por medidor, y una tupla con su fecha y sus dos números ocupa unos
    170 bytes: con cientos de medidores, las curvas que guarda cada resultado pasaban de 2 GB. Aquí son 24 bytes por
    registro: la fecha en microsegundos, el kW y el kVAR, con NaN donde el registro no trae kVAR (``numero`` nunca da un
    NaN, así que no se confunde con un valor). Un corte devuelve una lista de tuplas.
    """

    __slots__ = ('_t', '_p', '_q')

    def __init__(self, t: array, p: array, q: array) -> None:
        self._t, self._p, self._q = t, p, q

    @classmethod
    def desde(cls, filas: Sequence[tuple[Any, Any, Any]]) -> 'CurvaMedida | list':
        """La curva compacta, o la lista tal cual si algo no cabe sin cambiar: fecha con zona u otro tipo, kW o kVAR
        que no sea un ``float`` finito. Nada se redondea ni cambia de tipo."""
        t, p, q = array('q'), array('d'), array('d')
        for fila in filas:
            fecha, kw, kvar = fila
            if (not _es_fecha_compactable(fecha) or type(kw) is not float or not math.isfinite(kw)
                    or not (kvar is None or (type(kvar) is float and math.isfinite(kvar)))):
                return list(filas)
            t.append((fecha - _EPOCA) // _MICRO)
            p.append(kw)
            q.append(math.nan if kvar is None else kvar)
        return cls(t, p, q)

    def __len__(self) -> int:
        return len(self._t)

    def __getitem__(self, i):
        if isinstance(i, slice):
            return [self[k] for k in range(*i.indices(len(self)))]
        q = self._q[i]
        return _EPOCA + self._t[i] * _MICRO, self._p[i], None if math.isnan(q) else q

    def __iter__(self):
        for t, p, q in zip(self._t, self._p, self._q):
            yield _EPOCA + t * _MICRO, p, None if math.isnan(q) else q

    def __eq__(self, otra: object) -> bool:
        if isinstance(otra, collections.abc.Sequence) and not isinstance(otra, (str, bytes)):
            return len(self) == len(otra) and all(a == b for a, b in zip(self, otra))
        return NotImplemented

    __hash__ = None  # type: ignore[assignment]

    def __repr__(self) -> str:
        return f'CurvaMedida({len(self)} registros)'


class TensionesMedidas(collections.abc.Mapping):
    """``{fecha: (tensión, columna)}`` de un medidor en arreglos ordenados por fecha (004:RF-108).

    Como la curva: un diccionario con una tupla por registro costaba otros ~150 bytes por registro y medidor. Las
    columnas, que son dos o tres por medidor, se guardan una vez. Se busca por fecha con bisección y se recorre en
    orden de fecha.
    """

    __slots__ = ('_t', '_v', '_c', '_columnas')

    def __init__(self, t: array, v: array, c: array, columnas: tuple[str, ...]) -> None:
        self._t, self._v, self._c, self._columnas = t, v, c, columnas

    @classmethod
    def desde(cls, tensiones: Mapping[Any, tuple[Any, Any]]) -> 'TensionesMedidas | dict':
        """Las tensiones compactas, o el diccionario tal cual si alguna fecha, tensión o columna no cabe sin cambiar."""
        if any(not _es_fecha_compactable(f) or type(v) is not float or not math.isfinite(v) or type(c) is not str
               for f, (v, c) in tensiones.items()):
            return dict(tensiones)
        columnas = tuple(dict.fromkeys(c for _v, c in tensiones.values()))
        indice = {c: k for k, c in enumerate(columnas)}
        orden = sorted(tensiones)
        return cls(array('q', ((f - _EPOCA) // _MICRO for f in orden)), array('d', (tensiones[f][0] for f in orden)),
                   array('I', (indice[tensiones[f][1]] for f in orden)), columnas)

    def _posicion(self, fecha: Any) -> int | None:
        if not isinstance(fecha, datetime) or fecha.tzinfo is not None:
            return None
        micros = (fecha - _EPOCA) // _MICRO
        k = bisect.bisect_left(self._t, micros)
        return k if k < len(self._t) and self._t[k] == micros else None

    def __getitem__(self, fecha: Any) -> tuple[float, str]:
        k = self._posicion(fecha)
        if k is None:
            raise KeyError(fecha)
        return self._v[k], self._columnas[self._c[k]]

    def __contains__(self, fecha: object) -> bool:
        return self._posicion(fecha) is not None

    def __len__(self) -> int:
        return len(self._t)

    def __iter__(self):
        for t in self._t:
            yield _EPOCA + t * _MICRO

    def __repr__(self) -> str:
        return f'TensionesMedidas({len(self)} registros)'


@dataclass
class MaximaCabecera:
    medidor: str
    alimentador: str = ''
    libro: str = ''
    hojas: list[str] = field(default_factory=list)
    fecha: str | None = None
    kw: float | None = None
    kvar: float | None = None
    kva: float | None = None
    fp: float | None = None
    kva_calculado: bool = False
    fp_calculado: bool = False
    registros: int = 0
    columnas: dict[str, str] = field(default_factory=dict)
    avisos: list[str] = field(default_factory=list)
    error: str | None = None
    # Medidor sin hoja que se leyó como el medidor del que es canal (RF-45).
    canal_de: str = ''
    # Spec 006, RF-31 y RF-37: registros que no entran en la curva (sin fecha o sin kW).
    fuera_de_curva: int = 0
    # 013:RF-14: con un mes elegido, la máxima de todo lo leído y su mes ``{fecha, kw, mes}``.
    maxima_periodo: dict[str, Any] | None = None
    # 086:RF-143: la máxima que daban sus registros de maniobra o transferencia ``{fecha, kw}``, solo como referencia.
    maxima_con_transferencias: dict[str, Any] | None = None
    # 021:RF-71 a RF-76: la tensión de línea del mismo registro, como viene en la hoja (V o kV)
    # y de qué columna; en kV y en pu cuando se conoce la nominal del alimentador (``poner_tension``).
    tension: float | None = None
    tension_columna: str | None = None
    tension_kv: float | None = None
    tension_pu: float | None = None
    tension_nominal_kv: float | None = None
    #: Por qué no hay tensión, o no hay pu, o de qué unidad se supuso (RF-73, RF-74, RF-76). Aparte de
    #: ``avisos``: un libro sin columnas de tensión no tiene nada mal en su kW.
    tension_aviso: str | None = None
    # 004:RF-112 a RF-114: el mayor registro (referencia), la máxima sostenida propia del periodo (con un instante, la
    # referencia), la hora de lo que se carga, el promedio sin ceros ni vacíos y el factor de carga.
    pico: dict[str, Any] | None = None
    sostenida: dict[str, Any] | None = None
    ventana: dict[str, Any] | None = None
    promedio_kw: float | None = None
    registros_promedio: int = 0
    factor_carga: float | None = None
    factor_carga_pico: float | None = None
    # Curva entera ``(fecha, kW, kVAR)`` en orden. Fuera de ``to_dict``: el resultado del
    # trabajo viaja al navegador por el WebSocket, y un año de lecturas cada 15 min son
    # unos 35 000 registros por medidor. La web la sirve aparte y reducida (RF-39). La que sale de un
    # libro es una ``CurvaMedida`` (004:RF-108): se recorre igual que la lista.
    curva: Sequence[tuple[datetime, float, float | None]] = field(default_factory=list, repr=False)
    # 021:RF-78: la tensión de cada registro, para la barra en el instante de su máxima. Fuera de
    # ``to_dict`` por lo mismo que la curva; ``TensionesMedidas`` si sale de un libro (004:RF-108).
    tensiones: Mapping[datetime, tuple[float, str]] = field(default_factory=dict, repr=False)
    #: 039:RF-27: la escala que se propone cuando el alimentador mide más que la barra de su SET (factor, valor
    #: absoluto, barra y su kW, desde qué mes); ``None`` si cuadra o no hay barra con que comparar.
    escala_propuesta: dict[str, Any] | None = None
    #: 039:RF-50: por qué su máxima no pasa el balance y no se pudo corregir (ya tenía una corrección que la cubre, o
    #: ninguna escala de hoja la deja creíble); el alimentador no entra a la calibración común hasta corregirla.
    balance_imposible: str | None = None
    #: 022:RF-116: desde cuándo se buscó su máxima propia porque antes medía más de lo que su red de hoy da a su placa
    #: (fecha del último registro por encima de ese tope); ``None`` si se buscó en todo el periodo.
    desde_tope: str | None = None
    #: 022:RF-118: hasta cuándo, si la ventana en que su red le basta no llega al final del periodo.
    hasta_tope: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {f.name: copy.deepcopy(getattr(self, f.name)) for f in fields(self)
                if f.name not in ('curva', 'tensiones')}


def _iso(fecha: Any) -> str | None:
    if isinstance(fecha, (datetime, date)):
        return fecha.isoformat(sep=' ') if isinstance(fecha, datetime) else fecha.isoformat()
    return None if fecha is None else str(fecha)


# =========================================================================== máxima sostenida
#: 004:RF-112: la máxima de diseño es la mayor media de una hora seguida de registros, no el mayor registro suelto.
VENTANA_SOSTENIDA_MIN = 60


def ventana_sostenida_min(datos: Mapping[str, Any] | None = None) -> int:
    """004:RF-159: los minutos de la máxima de diseño: ``calibracion.ventana_maxima_min`` del perfil o, sin él, una hora.

    Ica (2026-12-18): IC107 llegó a 9 585 kW en noviembre y la media de su hora (9 253) no pasaba la de enero; el usuario:
    «debe ser la máxima de 15 minutos». Cada empresa mide su máxima con el intervalo que le exige su norma.
    """
    from ..dominio.perfil_empresa import datos_perfil

    datos = datos_perfil() if datos is None else datos
    valor = (datos.get('calibracion') or {}).get('ventana_maxima_min')
    if valor is None:
        return VENTANA_SOSTENIDA_MIN
    if isinstance(valor, bool) or not isinstance(valor, (int, float)) or not 1 <= valor <= 1440:
        raise DemandaError(f'«calibracion.ventana_maxima_min» del perfil debe ser un número de minutos entre 1 y 1440, no {valor!r}')
    return int(valor)


def dias_sin_maxima(alimentador: str, datos: Mapping[str, Any] | None = None) -> list[tuple[date, date]]:
    """004:RF-160: los días de un alimentador que el operador declara atípicos (una falla, una maniobra, la carga de un
    vecino) en ``calibracion.dias_atipicos`` del perfil: ``{"IN113": ["2026-02-03", "2026-12-08..2026-12-10"]}``.

    Los rangos intercuartílicos (086:RF-143) no ven una transferencia de varios días: IN110 llevó a IN112 el 2026-12-10
    (2 857 → 5 130 kW en un registro) y daba 3 802 kW en vez de los suyos, 3 062.
    """
    from ..dominio.perfil_empresa import datos_perfil

    datos = datos_perfil() if datos is None else datos
    todos = (datos.get('calibracion') or {}).get('dias_atipicos') or {}
    out = []
    for texto in todos.get(str(alimentador or '').strip().upper()) or []:
        desde, _, hasta = str(texto).partition('..')
        try:
            par = date.fromisoformat(desde.strip()), date.fromisoformat((hasta or desde).strip())
        except ValueError as exc:
            raise DemandaError(f'«calibracion.dias_atipicos» del perfil, {alimentador}: {texto!r} no es una fecha '
                               'AAAA-MM-DD ni un rango AAAA-MM-DD..AAAA-MM-DD') from exc
        if par[1] < par[0]:
            raise DemandaError(f'«calibracion.dias_atipicos» del perfil, {alimentador}: {texto!r} acaba antes de empezar')
        out.append(par)
    return out


#: 022:RF-116: lo que debe quedar del periodo tras el último registro que su red no puede dar para buscar ahí su máxima.
DIAS_MINIMOS_TRAS_EL_TOPE = 30


def serie_tras_el_tope(serie: Mapping[datetime, float], periodo: str | None,
                       tope_kw: float) -> tuple[dict[datetime, float] | None, datetime | None, datetime | None]:
    """022:RF-116, RF-118: la serie de la ventana más reciente del periodo, de al menos
    :data:`DIAS_MINIMOS_TRAS_EL_TOPE` días, sin registros por encima de ``tope_kw``; con el registro por encima que la
    abre y el que la cierra (``None`` si llega al final del periodo).

    Chincha, 2026-12-04: PE104 medía 5 912 kW en febrero con una red en la fuente vigente de 3 561 kW a su placa (5 055
    con la carga cíclica); la SET CHN Chincha Nueva empezó a medir el 27 de julio con parte de su red, y desde agosto
    PE104 lleva unos 2 400 kW. Su máxima propia del año es la de la red que tiene hoy: la de después de su último registro
    por encima de lo que esa red da a su placa (con el límite cíclico quedaba en 4 956 kW, el 21 de julio, con la de
    antes).
    022:RF-118 (Chincha, 2026-12-04): TM103 tomó en septiembre parte de la carga de TM105 y en octubre aún medía 509 kW de
    mediana con una red en la fuente de 256 kW a su placa: tras su último registro por encima no quedaba un mes y no se
    calibraba. Su red de la fuente es la de antes de esa transferencia; la ventana más reciente de un mes en que cabe va
    del 18 de junio al 16 de agosto (242 kW). Para PE104 y PN106 la ventana más reciente es la que llega al final, como
    antes.
    ``(None, None, None)`` si ningún registro lo pasa; ``(None, último, None)`` si no hay ninguna ventana de un mes.
    """
    del_periodo = sorted(f for f in serie if en_periodo(f, periodo))
    encima = [f for f in del_periodo if serie[f] > tope_kw]
    if not encima or not del_periodo:
        return None, None, None
    minimo = timedelta(days=DIAS_MINIMOS_TRAS_EL_TOPE)
    # La que llega al final primero; si no, entre dos registros por encima, de la más reciente a la más antigua.
    if del_periodo[-1] - encima[-1] >= minimo:
        return {f: kw for f, kw in serie.items() if f > encima[-1] and en_periodo(f, periodo)}, encima[-1], None
    for antes, despues in zip(reversed(encima[:-1]), reversed(encima[1:])):
        if despues - antes >= minimo:
            return {f: kw for f, kw in serie.items() if antes < f < despues}, antes, despues
    return None, encima[-1], None


def intervalo_de_registro(fechas: Iterable[datetime]) -> timedelta | None:
    """El intervalo de la medición: el paso más frecuente entre registros seguidos (004:RF-112).

    Los libros de cabecera traen 15 minutos, pero uno puede traer 5, 30 o 60: la ventana de una hora se cuenta
    en registros de ese libro. ``None`` con menos de dos fechas.
    """
    orden = sorted({f for f in fechas if isinstance(f, datetime)})
    pasos = collections.Counter(b - a for a, b in zip(orden, orden[1:]) if b > a)
    if not pasos:
        return None
    # A igual frecuencia, el paso más corto: determinismo.
    return min(pasos, key=lambda d: (-pasos[d], d))


def registros_por_ventana(intervalo: timedelta | None, minutos: int | None = None) -> int:
    """Cuántos registros seguidos forman la ventana: 4 de 15 min en una hora; 1 si el libro es horario o más."""
    if intervalo is None or intervalo <= timedelta(0):
        return 1
    minutos = ventana_sostenida_min() if minutos is None else minutos
    return max(1, round(timedelta(minutes=minutos) / intervalo))


def ventana_que_termina(serie: Mapping[datetime, Any], fin: datetime, intervalo: timedelta | None,
                        n: int) -> list[datetime] | None:
    """Las ``n`` fechas seguidas que terminan en ``fin``, o ``None`` si falta alguna: un hueco no es una hora."""
    if n <= 1 or intervalo is None:
        return [fin] if fin in serie else None
    fechas = [fin - k * intervalo for k in range(n - 1, -1, -1)]
    return fechas if all(f in serie for f in fechas) else None


def medias_sostenidas(serie: Mapping[datetime, float], intervalo: timedelta | None = None,
                      minutos: int | None = None) -> dict[datetime, float]:
    """La media de cada hora seguida de registros, por la fecha de su último registro (004:RF-112).

    Es la demanda integrada en la ventana, la que se usa como máxima de diseño: un registro suelto por una
    maniobra o una transferencia sube su hora solo en una cuarta parte. Sin ninguna ventana completa, vacío.
    """
    intervalo = intervalo if intervalo is not None else intervalo_de_registro(serie)
    n = registros_por_ventana(intervalo, minutos)
    out: dict[datetime, float] = {}
    for fin in serie:
        fechas = ventana_que_termina(serie, fin, intervalo, n)
        if fechas is not None:
            out[fin] = sum(serie[f] for f in fechas) / len(fechas)
    return out


def mayor_sostenida(serie: Mapping[datetime, float], periodo: str | None = None,
                    intervalo: timedelta | None = None,
                    minutos: int | None = None) -> tuple[datetime, float, bool] | None:
    """La fecha y el valor de la mayor media de una hora en el periodo, y si lo es (``True``) o, sin ninguna hora
    completa, el mayor registro (``False``). A igual valor, la primera. ``None`` sin registros en el periodo.
    """
    # 039:RF-45: la hora entera en el periodo, no solo su último registro. LL204 (Nasca, 2026-12-03): su máxima de julio
    # era la hora que acaba el 01/07 a las 00:00, que es la última del 30 de junio; el libro de clientes de julio no tiene
    # ese registro, la calibración no se preparaba y LL204 seguía con la de su medidor sin corregir (5 395 kW, el 148 %
    # de sus kVA), que hundía su tensión a 0,66 p.u. y no dejaba converger el flujo de todo el sistema.
    # 051:RF-9: un registro de un día o más (la máxima mensual, el día 1 a las 00:00) nombra su periodo por su inicio y
    # no cierra ninguna hora: con la comprobación de arriba, la máxima de enero caía en diciembre y se perdía la del año
    # (semilla 131542352 de la puerta del 06-12: 7 530 kW de marzo en vez de los 8 320 kW de enero).
    intervalo = intervalo if intervalo is not None else intervalo_de_registro(serie)
    minutos = ventana_sostenida_min() if minutos is None else minutos                  # 004:RF-159
    inicio = (timedelta(0) if intervalo is not None and intervalo >= timedelta(days=1)
              else timedelta(minutes=minutos) - timedelta(minutes=1))
    medias = {f: v for f, v in medias_sostenidas(serie, intervalo, minutos).items()
              if en_periodo(f, periodo) and en_periodo(f - inicio, periodo)}
    sostenida = bool(medias)
    if not medias:
        medias = {f: v for f, v in serie.items() if en_periodo(f, periodo)}
    if not medias:
        return None
    f = max(medias, key=lambda x: (medias[x], -x.timestamp()))
    return f, medias[f], sostenida


#: 086:RF-143: lo mínimo que debe cubrir un registro para separar una transferencia de un pico propio: una semana. Con
#: menos, lo raro y lo propio no se distinguen y la máxima es la de siempre.
DIAS_PARA_ATIPICOS = 7


#: 004:RF-164: meses medidos que hacen falta para decir que un nivel se repite, y cuánto de él alcanza cada mes.
MESES_DE_UN_NIVEL_PROPIO = 6
PARTE_DEL_NIVEL_PROPIO = 0.9

#: 004:RF-165: lo que puede pasar un pico de la máxima que queda sin él y seguir siendo demanda propia. CO101 (Nasca,
#: 2026-12-18): tres registros seguidos de 1 007 a 1 019 kW salían como maniobra por un 2 % sobre los 999 que quedaban; una
#: transferencia o una falla mueven mucho más. Vale solo si ninguno lo pasa: con uno mayor, los demás son su subida.
EXCESO_PROPIO = 0.05


def nivel_que_se_repite(serie: Mapping[datetime, float]) -> float | None:
    """004:RF-164: la demanda que un alimentador alcanza (al menos el 90 %) en tres de cada cuatro de sus meses medidos.

    Pisco (2026-12-18): CHI201 pasa de 1 120 kW a las 19:30 en 98 días de nueve meses, y los rangos intercuartílicos de sus
    registros tomaban esos picos por maniobras: 1 120 kW en vez de 1 184. La carga de un vecino no se repite así: PI102
    lleva la de AL104 en seis de doce meses. ``None`` con menos de seis meses.
    """
    de_mes: dict[tuple[int, int], float] = {}
    for f, kw in serie.items():
        if isinstance(f, datetime) and kw > de_mes.get((f.year, f.month), 0.0):
            de_mes[(f.year, f.month)] = kw
    if len(de_mes) < MESES_DE_UN_NIVEL_PROPIO:
        return None
    return sorted(de_mes.values(), reverse=True)[-(-3 * len(de_mes) // 4) - 1] / PARTE_DEL_NIVEL_PROPIO


def atipicos_de_serie(serie: Mapping[datetime, float], declarados: Iterable[datetime] = ()) -> set[datetime]:
    """Los registros de maniobra o transferencia de un medidor (:func:`registros_de_maniobra`), si cubre una semana.

    ``declarados``: los que el operador declara atípicos. Van en el resultado y no cuentan para saber qué es lo normal
    (004:RF-163): PO101 recibió en noviembre de 2026 casi 4 MW para siempre y, con los meses de antes declarados, los
    cuartiles de todo el año daban por atípica su carga de hoy (3 269 kW en vez de 6 177).
    """
    fuera = set(declarados)
    propia = {f: kw for f, kw in serie.items() if f not in fuera} if fuera else serie
    fechas = [f for f in propia if isinstance(f, datetime)]
    if not fechas or max(fechas) - min(fechas) < timedelta(days=DIAS_PARA_ATIPICOS):
        return fuera
    atipicos = registros_de_maniobra([[(f, kw, None) for f, kw in propia.items()]])
    nivel = nivel_que_se_repite(propia) if atipicos else None
    if nivel is not None:
        normal = _mediana(list(propia.values()))
        atipicos = {f for f in atipicos if not normal < propia[f] <= nivel}
    resto = max((kw for f, kw in propia.items() if f not in atipicos), default=0.0)
    if atipicos and max(propia[f] for f in atipicos) <= resto * (1.0 + EXCESO_PROPIO):
        atipicos = set()
    return atipicos | fuera


def sostenida_de_curva(curva: Sequence[tuple[datetime, float, float | None]],
                       periodo: str | None = None) -> dict[str, Any] | None:
    """La máxima sostenida de una curva ``(fecha, kW, kVAR)``: ``{fecha, kw, sostenida}`` (004:RF-112, 028:RF-32)."""
    serie = {f: kw for f, kw, _q in curva or [] if isinstance(f, datetime) and kw is not None}
    # 086:RF-143: la misma máxima propia que la tabla, sin sus registros de maniobra o transferencia.
    atipicos = atipicos_de_serie(serie)
    hallada = mayor_sostenida({f: kw for f, kw in serie.items() if f not in atipicos}, periodo)
    if hallada is None:
        return None
    return {'fecha': hallada[0], 'kw': hallada[1], 'sostenida': hallada[2]}


def _media(xs: Sequence[float | None]) -> float | None:
    return None if not xs or any(x is None for x in xs) else sum(xs) / len(xs)  # type: ignore[arg-type,misc]


def maxima_de_registros(registros: Sequence[Registro], resultado: MaximaCabecera,
                        periodo: str | None = None,
                        instante: datetime | None = None, *, sostenida: bool = True,
                        tope_kw: float | None = None) -> MaximaCabecera:
    """La máxima sostenida con su fecha; kVAR, kVA, FP y tensión de la **misma** hora (RF-27, RF-28, RF-30, RF-112).

    La máxima de diseño es la mayor media de una hora seguida de registros (4 de 15 min), y su fecha y hora, la de
    su último registro (004:RF-112): un registro suelto por una maniobra no la fija. El mayor registro va aparte,
    en ``pico``, como referencia. Sin ninguna hora completa (huecos), el mayor registro, y se dice.

    Con ``periodo`` (``AAAA-MM``, o ``AAAA`` para el año entero, 025:RF-7), la máxima de
    ese mes o año (013:RF-11): NA295 da la suya en
    agosto de 2026 y la empresa solo tiene libros de clientes hasta julio; se calibra en el
    mes que tiene libro. La curva sigue siendo la del registro entero (006:RF-32).

    Con ``instante``, no la máxima sino la hora que termina en esa fecha y hora (021:RF-50, 004:RF-112): con
    varios alimentadores se calibra a la vez, en la máxima de uno de ellos (NA293 + NA295
    y su central, 2026-10-17). La máxima propia del periodo queda en ``sostenida``, solo como referencia.
    """
    corruptos = 0
    validos: dict[datetime, Registro] = {}
    sin_fecha: list[Registro] = []
    for r in registros:
        kw = r.valores.get('kw')
        if kw is None:
            continue                                    # RF-31: vacío o no numérico
        kva = r.valores.get('kva')
        if kva is not None and kva < 0:
            # Un kVA negativo no es físico: L-LL123 el 2026-10-18 dio 32 765 kW (el tope de
            # un contador de 16 bits) con −30 818 kVA y ganaba como máxima de LL293.
            corruptos += 1
            continue
        f = _como_datetime(r.fecha)
        if f is None:
            sin_fecha.append(r)
        elif f not in validos:
            validos[f] = r
    serie = {f: r.valores['kw'] for f, r in validos.items()}
    intervalo = intervalo_de_registro(serie)
    # Con ``sostenida=False`` (el valle, 073:RF-16) la ventana es un registro: la máxima y el instante, como antes.
    n = registros_por_ventana(intervalo) if sostenida else 1
    todos = [*validos.values(), *sin_fecha]

    def pico_en(per: str | None) -> Registro | None:
        mejor: Registro | None = None
        for r in todos:
            if not en_periodo(r.fecha, per):
                continue
            kw = r.valores['kw']
            if mejor is None or kw > mejor.valores['kw'] or (kw == mejor.valores['kw'] and _antes(r.fecha, mejor.fecha)):
                mejor = r
        return mejor

    pico = pico_en(periodo)
    minutos_ventana = ventana_sostenida_min() if sostenida else 0                       # 004:RF-159
    if instante is None:
        # 086:RF-143 (Pisco, 2026-12-04): la máxima propia es la de su propia carga, no la de una transferencia. Con la
        # máxima de todo 2026, PA110 (mediana 59 kW, p95 305) daba 3 731 kW a las 04:15 llevando la carga de otro, PI116
        # 5 034 kW (p95 808) y AL104 4 714 kW (p99 1 907); esa carga quedaba dos veces en la red y el flujo de Pisco no
        # convergía desde su segunda iteración. Fuera, como en el instante común (028:RF-39), lo que pasa de 3 rangos
        # intercuartílicos de su propio registro.
        declarados = dias_sin_maxima(resultado.alimentador) if sostenida else []                # 004:RF-160
        atipicos = atipicos_de_serie(serie, (f for f in serie if any(a <= f.date() <= b for a, b in declarados)))
        if declarados:
            resultado.avisos.append('No cuentan para su máxima propia los días que el operador declara atípicos: '
                                    + ', '.join(f'{a}' if a == b else f'{a} a {b}' for a, b in declarados) + '.')
        serie_propia = {f: kw for f, kw in serie.items() if f not in atipicos} if atipicos else serie
        con_atipicos = mayor_sostenida(serie, periodo, intervalo, minutos_ventana) if atipicos else None
    else:
        serie_propia, con_atipicos = serie, None
    if instante is None and tope_kw:
        # 022:RF-116: la máxima propia de la red de hoy, tras su último registro que esa red no puede dar.
        tras, ultimo, hasta = serie_tras_el_tope(serie_propia, periodo, tope_kw)
        if tras is not None and hasta is None:
            serie_propia, con_atipicos = tras, None
            resultado.desde_tope = _iso(ultimo)
            resultado.avisos.append(
                f'Hasta el {_iso(ultimo)} midió más de lo que su red de hoy da a su placa ({tope_kw:,.0f} kW): su máxima '
                'propia se busca desde entonces, con la red que tiene.')
        elif tras is not None:
            # 022:RF-118: la ventana más reciente de un mes en que su red de la fuente le basta.
            serie_propia, con_atipicos = tras, None
            resultado.desde_tope = _iso(ultimo)
            resultado.hasta_tope = _iso(hasta)
            resultado.avisos.append(
                f'Mide más de lo que su red de la fuente da a su placa ({tope_kw:,.0f} kW) desde el {_iso(hasta)} (carga '
                f'que su red de la fuente no tiene, de una transferencia o de una ampliación); su máxima propia se busca '
                f'entre el {_iso(ultimo)} y el {_iso(hasta)}, la ventana más reciente de un mes en que esa red le basta. '
                'Actualice la red con la de hoy para calibrarlo con lo que lleva ahora.')
        elif ultimo is not None:
            resultado.avisos.append(
                f'Midió más de lo que su red de hoy da a su placa ({tope_kw:,.0f} kW) hasta el {_iso(ultimo)} y no hay '
                f'una ventana de {DIAS_MINIMOS_TRAS_EL_TOPE} días medidos en que le baste: no hay una máxima propia de '
                'esa red.')
    propia = mayor_sostenida(serie_propia, periodo, intervalo, minutos_ventana)
    if con_atipicos is not None and propia is not None and con_atipicos[1] > propia[1]:
        resultado.maxima_con_transferencias = {'fecha': _iso(con_atipicos[0]), 'kw': con_atipicos[1]}
        resultado.avisos.append(
            f'{cuenta(len(atipicos), "registro", "registros")} de maniobra o transferencia de carga (más de '
            f'{RANGOS_IQR:g} rangos intercuartílicos sobre lo normal de su medidor, o en un día declarado atípico) no cuentan para su máxima propia: '
            f'sin ellos {propia[1]:,.1f} kW el {_iso(propia[0])}, con ellos {con_atipicos[1]:,.1f} kW el '
            f'{_iso(con_atipicos[0])}.')
    if periodo and len(periodo) == 7 and instante is None:
        # 013:RF-14: la del periodo entero, para ver si el mes elegido es el de la máxima; también sostenida.
        del_todo = mayor_sostenida(serie_propia, None, intervalo, minutos_ventana)
        if del_todo is not None:
            resultado.maxima_periodo = {'fecha': _iso(del_todo[0]), 'kw': del_todo[1],
                                        'mes': periodo_de_fecha(del_todo[0])}
    resultado.registros = len(registros)
    # 004:RF-108: la curva y las tensiones se guardan compactas; la lista y el diccionario de tuplas son de un medidor
    # y se sueltan aquí, así que lo que crece con los medidores es lo compacto.
    curva, resultado.fuera_de_curva = curva_de_registros(registros)
    resultado.curva = CurvaMedida.desde(curva)
    del curva
    resultado.tensiones = TensionesMedidas.desde({
        f: (r.valores['v'], r.fuente_tension or '') for r in registros
        if r.valores.get('v') is not None and (f := _como_datetime(r.fecha)) is not None})
    if corruptos:
        resultado.avisos.append(f'{cuenta(corruptos, "registro con kVA negativo descartado: no es", "registros con kVA negativo descartados: no son")} '
                                'físicos (desborde del contador del medidor).')
    # 004:RF-113: el promedio de los registros del periodo, sin ceros ni vacíos.
    del_periodo = [r.valores['kw'] for r in todos if en_periodo(r.fecha, periodo) and r.valores['kw'] != 0]
    resultado.promedio_kw = sum(del_periodo) / len(del_periodo) if del_periodo else None
    resultado.registros_promedio = len(del_periodo)
    minutos = int(intervalo.total_seconds() // 60) if intervalo is not None else None
    if pico is not None:
        resultado.pico = {'fecha': _iso(pico.fecha), 'kw': pico.valores['kw'], 'minutos': minutos}
    if propia is not None:
        resultado.sostenida = {'fecha': _iso(propia[0]), 'kw': propia[1], 'sostenida': propia[2],
                               'registros': n if propia[2] else 1, 'minutos': minutos}
    # 004:RF-114: el factor de carga, el promedio entre la máxima sostenida; con el pico, como referencia.
    if resultado.promedio_kw is not None and propia is not None and propia[1] > 0:
        resultado.factor_carga = resultado.promedio_kw / propia[1]
    if resultado.promedio_kw is not None and pico is not None and pico.valores['kw'] > 0:
        resultado.factor_carga_pico = resultado.promedio_kw / pico.valores['kw']
    if instante is not None:
        fin = instante if instante in validos else None
    else:
        fin = propia[0] if propia is not None else None
    if fin is not None:
        ventana = [validos[f] for f in (ventana_que_termina(serie_propia, fin, intervalo, n) or [fin])]
    elif instante is None and pico is not None:
        ventana = [pico]                    # registros sin fecha: no hay horas que contar; el mayor, como antes
    else:
        ventana = []
    if not ventana:
        resultado.error = (f'sin registro con kW numérico el {_iso(instante)}' if instante
                           else f'ningún registro con kW numérico en {periodo}' if periodo
                           else 'ningún registro con kW numérico')
        return resultado
    mejor = ventana[-1]
    v = mejor.valores
    resultado.fecha = _iso(mejor.fecha)
    resultado.ventana = {'inicio': _iso(ventana[0].fecha), 'fin': resultado.fecha, 'registros': len(ventana),
                         'minutos': minutos}
    if instante is None and n > 1 and propia is not None and not propia[2]:
        resultado.avisos.append(f'sin una hora seguida de registros en {periodo or "lo medido"}: la máxima es el '
                                'mayor registro, no la media de una hora.')
    if instante is None and len(ventana) == 1:
        # 091:RF-26: TM192 da 211 kW el 2026-02-04 y el 2026-08-16; cada fecha llevaría otro libro de clientes.
        iguales = [r for r in registros if r is not mejor and r.valores.get('kw') == v['kw'] and en_periodo(r.fecha, periodo)
                   and (r.valores.get('kva') is None or r.valores['kva'] >= 0)]
        if iguales:
            mas = f' y {cuenta(len(iguales) - 1, "registro", "registros")} más' if len(iguales) > 1 else ''
            resultado.avisos.append(f"El mismo máximo, {v['kw']:g} kW, también el {_iso(iguales[0].fecha)}{mas}: "
                                    f'se toma el más antiguo, el {resultado.fecha}.')
    resultado.columnas.pop('fp', None)
    if mejor.fuente_fp:
        resultado.columnas['fp'] = mejor.fuente_fp
    # 004:RF-112: lo que se carga es la media de esa hora; con un solo registro, ese registro (RF-28).
    resultado.kw = _media([r.valores['kw'] for r in ventana])
    resultado.kvar = _media([r.valores.get('kvar') for r in ventana])
    resultado.kva = _media([r.valores.get('kva') for r in ventana])
    resultado.fp = _media([r.valores.get('fp') for r in ventana])
    # 021:RF-71, RF-73: la tensión de esa misma hora; sin ella, se dice por qué.
    resultado.tension, resultado.tension_columna = _media([r.valores.get('v') for r in ventana]), mejor.fuente_tension
    if resultado.tension is None:
        resultado.tension_aviso = ('sin tensión de línea: la hoja no trae «Vll avg» ni «Vll ab», «Vll bc» y «Vll ca»'
                                   if not resultado.tensiones else
                                   'sin tensión de línea en el registro de la máxima: la columna está vacía')
    if resultado.kva is None and resultado.kvar is not None:
        resultado.kva = math.hypot(resultado.kw, resultado.kvar)
        resultado.kva_calculado = True
    if resultado.fp is None and resultado.kva:
        fp = abs(resultado.kw) / resultado.kva
        if fp > 1.0:
            # Un kVA menor que el kW no es físico: el medidor integra cada magnitud por su
            # lado (L-LL123, octubre de 2026: FP calculado 1,06). Vale 1 y se dice.
            resultado.avisos.append(f'kVA {resultado.kva:g} menor que |kW| {abs(resultado.kw):g} '
                                    'en el registro: FP calculado acotado a 1.')
            fp = 1.0
        # Con kVAR negativo (capacitivo) el FP lleva signo negativo, como en el medidor.
        resultado.fp = -fp if (resultado.kvar or 0) < 0 else fp
        resultado.fp_calculado = True
        resultado.columnas['fp'] = 'calculado con kW y kVA'
    return resultado


def _como_datetime(fecha: Any) -> datetime | None:
    if isinstance(fecha, datetime):
        return fecha
    if isinstance(fecha, date):
        return datetime(fecha.year, fecha.month, fecha.day)
    return None


# =========================================================================== tensión medida
def tension_en_kv(valor: float | None, nominal_kv: float | None) -> tuple[float | None, str | None]:
    """La tensión medida en kV y, si no se puede dar, por qué (021:RF-74).

    La unidad la dice la nominal: los medidores de Pisco dan voltios (23 536 en L-PA235 con 22,9
    kV nominales) y otro libro puede dar kV. Un valor que no casa con la nominal ni en V ni en kV
    no se toma: B-PA2T2 da 380, el secundario de su transformador de tensión. Sin nominal, 1 000
    o más es V (ninguna red pasa de 1 000 kV) y menos se toma como kV, y se dice.
    """
    if valor is None or not math.isfinite(valor) or valor <= 0:
        return None, None
    if nominal_kv:
        razon = valor / nominal_kv
        if 0.5 <= razon <= 1.5:
            return valor, None
        if 500.0 <= razon <= 1500.0:
            return valor / 1000.0, None
        return None, (f'la tensión medida, {valor:g}, no casa con los {nominal_kv:g} kV nominales ni en V ni en '
                      'kV (¿el secundario del transformador de tensión?): no se toma')
    if valor >= 1000.0:
        return valor / 1000.0, None
    return valor, f'tensión {valor:g} tomada como kV: sin la nominal no se confirma la unidad'


def poner_tension(res: MaximaCabecera, nominal_kv: float | None) -> MaximaCabecera:
    """La tensión del registro de la máxima en kV y en pu de la nominal del alimentador (021:RF-74 a RF-76)."""
    if res.tension is None:
        return res
    nominal = float(nominal_kv) if nominal_kv else None
    kv, aviso = tension_en_kv(res.tension, nominal)
    res.tension_nominal_kv = nominal
    res.tension_kv = kv
    res.tension_pu = kv / nominal if kv is not None and nominal else None
    res.tension_aviso = aviso or (f'{kv:.3f} kV medidos; sin la tensión nominal del alimentador no se da en pu '
                                  '(021:RF-76)' if kv is not None and nominal is None else None)
    return res


def tension_de_su_barra(res: Sequence[MaximaCabecera], barras: Sequence[Any],
                        maxima_de: Mapping[tuple[str, str], MaximaCabecera]) -> None:
    """021:RF-78 (26-11): a cada máxima sin tensión propia, la de la barra de su SET y su nivel en el mismo registro.

    LL202 (L-LL122) y LL203 salían con V (kV) y V (pu) en «—» en el ámbito de alimentadores: la hoja del alimentador no
    trae tensión. El operador: «se deben extraer las tensiones de barra de 10 kV o 22,9 kV según corresponde de su SET».
    ``barras`` son las de :func:`barras_de_calibracion` (clave, kv, medidores, alimentadores) y ``maxima_de`` las
    lecturas de sus medidores por ``(clave, medidor)``.

    021:RF-96 (2026-12-21): también la que trae su tensión toma la de su barra, si la barra la mide en ese registro: la
    fuente del modelo está en la barra. CA101 (Chincha) llevó a la fuente 10,527 kV de L-CA131, y la barra de 10 kV de la
    SET 21 daba 10,475 kV en el instante de su máxima. Sin lectura de la barra, se queda la del alimentador.
    """
    de_feeder = {str(f).upper(): b for b in barras for f in getattr(b, 'alimentadores', ())}
    for r in res:
        if r.error or not r.fecha:
            continue
        b = de_feeder.get(str(r.alimentador).upper())
        if b is None:
            continue
        try:
            fecha = datetime.fromisoformat(str(r.fecha))
        except ValueError:
            continue
        t = tension_de_barra([x for m in b.medidores if (x := maxima_de.get((b.clave, m))) is not None], fecha, b.kv)
        if t['tension_kv'] is None:
            if r.tension_kv is None:
                r.tension_aviso = (f'sin tensión en su hoja ni en la barra {b.clave} '
                                   f'({", ".join(b.medidores) or "sin medidor"}) el {r.fecha}')
            continue
        r.tension_kv, r.tension_pu, r.tension_nominal_kv = t['tension_kv'], t['tension_pu'], b.kv
        r.tension = t['tension_kv']
        r.tension_columna = f"barra {b.clave} ({', '.join(t['tension_medidores'])}" + (
            f", {t['tension_columna']})" if t['tension_columna'] else ')')
        r.tension_aviso = None


#: 039:RF-27: las escalas que se prueban, de la más cercana a la más lejana (décimas, centésimas, milésimas de kW).
ESCALAS_DE_HOJA = (0.1, 0.01, 0.001)
#: 039:RF-27: holgura frente a la barra: sus medidores y el del alimentador no promedian exactamente la misma hora.
HOLGURA_BARRA = 1.05


def _kw_de_barra_en(lecturas: Sequence[MaximaCabecera], fecha: Any) -> float | None:
    """039:RF-65: lo que sus medidores suman en el registro ``fecha``, o ``None`` si a alguno le falta."""
    if fecha is None:
        return None
    total = 0.0
    for x in lecturas:
        kw = next((kw for t, kw, *_q in x.curva or () if str(t)[:19] == str(fecha)[:19] and kw is not None), None)
        if kw is None:
            return None
        total += abs(float(kw))
    return total


def escala_frente_a_su_barra(res: Sequence[MaximaCabecera], barras: Sequence[Any],
                             maxima_de: Mapping[tuple[str, str], MaximaCabecera]) -> None:
    """039:RF-27: un alimentador no puede medir más que la barra de su SET que lo alimenta; si lo hace, su hoja está en
    otra unidad, y se propone la escala con la que cabe (la mayor de :data:`ESCALAS_DE_HOJA`).

    LL203 (L-LL123, 26-11) y LL202 (L-LL122, 27-11) daban 31 078 y 9 296 kW de máxima con la barra de 22,9 kV de Llipata
    (B-LL2T1) en 3 139 kW: las hojas de los alimentadores estaban en décimas de kW aunque su columna dice «kW tot». Con
    LL202 en 9,3 MW la calibración agrandó 81 transformadores, dio 0,70 p.u. en media tensión y propuso una terna de
    25 km. Se compara con la máxima de la barra en el periodo (la suma de sus medidores, ya con sus correcciones), que
    nunca es menor que lo que pasa por uno de sus alimentadores. Aquí solo se calcula la escala; la registra el flujo de
    la máxima (039:RF-48, desde el 2026-12-03). ``barras`` y ``maxima_de`` como en :func:`tension_de_su_barra`.
    """
    de_feeder = {str(f).upper(): b for b in barras for f in getattr(b, 'alimentadores', ())}
    for r in res:
        if r.error or r.kw is None:
            continue
        b = de_feeder.get(str(r.alimentador).upper())
        if b is None or r.medidor in (getattr(b, 'medidores', None) or ()):
            continue
        lecturas = [x for m in b.medidores if (x := maxima_de.get((b.clave, m))) is not None
                    and not x.error and x.kw is not None]
        barra_kw = sum(abs(x.kw) for x in lecturas)
        kw = abs(r.kw)
        if kw > HOLGURA_BARRA * barra_kw:
            # 039:RF-65: la máxima de la barra ya viene sin sus registros atípicos. Pisco (2026-12-18): AL209 recibió un
            # cliente en noviembre y midió 10 682 kW; su barra, 10 662 en ese registro y 9 115 de máxima filtrada: se dio
            # su hoja por décimas de kW y entraba con 1 068 kW. Se compara también en el mismo registro.
            barra_kw = max(barra_kw, _kw_de_barra_en(lecturas, r.fecha) or 0.0)
        if barra_kw <= 0 or kw <= HOLGURA_BARRA * barra_kw:
            continue
        factor = next((f for f in ESCALAS_DE_HOJA if kw * f <= HOLGURA_BARRA * barra_kw), None)
        # 039:RF-49: la unidad es de la hoja, no del mes de la máxima: la corrección vale para toda ella. Nasca, 04-12:
        # la de L-LL124 se registró «desde 2026-07» y la máxima de todo 2026 tomó el 19-06 sin corregir (5 348 kW).
        r.escala_propuesta = {'factor': factor, 'absoluto': True, 'barra': b.clave, 'barra_kw': round(barra_kw, 1),
                              'medidores_barra': [x.medidor for x in lecturas], 'desde': '',
                              'kw_corregido': round(kw * factor, 1) if factor else None}
        r.avisos.append(
            f'{r.medidor} mide {kw:,.0f} kW, más que la barra {b.clave} que lo alimenta '
            f'({barra_kw:,.0f} kW: {", ".join(x.medidor for x in lecturas)}): '
            + (f'su hoja parece estar en otra unidad; con factor {factor:g} serían {kw * factor:,.0f} kW. Corríjalo '
               '(factor y valor absoluto) y busque la máxima otra vez antes de calibrar.' if factor
               else 'revise el medidor antes de calibrar.'))


#: 039:RF-48: la media de un periodo entero no puede pasar la potencia instalada de las SED del alimentador; la máxima
#: puede, un rato, por la carga cíclica (022:RF-95), la media no. Hasta el doble puede ser la red que no da su medida (022:RF-55);
#: más, solo la unidad de la hoja (LL101: el 284 %).
UTILIZACION_MEDIA_IMPOSIBLE = 2.0
#: 039:RF-48: la utilización media hasta la que una escala deja la medida creíble (la de ``ajuste_cabecera_pf``, 015:RF-77).
UTILIZACION_MEDIA_PLAUSIBLE = 0.6
#: 039:RF-48: la única escala que el balance con los kVA, sin barra, puede probar.
ESCALA_POR_KVA = 0.1


def escala_por_balance(r: MaximaCabecera, kva_instalado: float | None) -> dict[str, Any] | None:
    """039:RF-48: la escala de la hoja de un medidor de cabecera que su balance prueba, o ``None`` si cuadra.

    Dos balances, en este orden: la barra de su SET (RF-27, ``r.escala_propuesta``), y, sin barra que lo pruebe, la
    potencia instalada de sus SED: una media del periodo por encima de ella es imposible. Nasca, 2026-12-03: L-LL121
    (LL101) llevaba de media 12 314 kW con 4 335 kVA de SED (284 %), sin barra con medidor que lo delatara; la calibración
    lo aceptó, LL101 quedó con 5,2 MW de pérdidas y 0,68 p.u., y la escalera de «Con proyecto» buscó obras para una
    carga que no existe. Con ``factor`` ``None``, ninguna escala lo deja creíble: hay que revisar el medidor.
    """
    if r.error or r.kw is None:
        return None
    if r.escala_propuesta:
        return {**r.escala_propuesta, 'balance': 'barra'}
    media = abs(r.promedio_kw) if r.promedio_kw is not None else None
    if not media or not kva_instalado or kva_instalado <= 0 or media <= UTILIZACION_MEDIA_IMPOSIBLE * kva_instalado:
        return None
    # Sin barra, los kVA solo prueban una hoja en décimas (LL101: 12 314 kW de media con 4 335 kVA, el 28 % con ×0,1).
    # Más lejos es la red la que falta, no la unidad (022:RF-55, RF-96: Chincha, 3 420 kW con 11 kVA en la fuente).
    factor = ESCALA_POR_KVA if media * ESCALA_POR_KVA <= UTILIZACION_MEDIA_PLAUSIBLE * kva_instalado else None
    if factor is None:
        return None
    return {'factor': factor, 'absoluto': True, 'desde': '', 'balance': 'kva', 'media_kw': round(media, 1),
            'kva_instalado': round(kva_instalado, 1), 'utilizacion': round(media / kva_instalado, 3),
            'kw_corregido': round(abs(r.kw) * factor, 1) if factor else None}


def tension_de_barra(maximas_de: Sequence[MaximaCabecera], fecha: datetime | None,
                     nominal_kv: float | None) -> dict[str, Any]:
    """La tensión de una barra en la fecha y hora de su máxima: la media de sus medidores (021:RF-78).

    Los dos transformadores de una barra miden la misma barra; un medidor sin tensión en ese
    registro o en otra unidad (el secundario, RF-74) no entra en la media y se dice.
    """
    vistos, avisos = [], []
    # 021:RF-97 (2026-12-21): un medidor sin carga en ese registro, si otro de la barra la lleva, mide un transformador
    # que no alimenta la barra y no entra. SET 21 (Chincha): T1 (B-CA1T1) va con 0 kW y 0 A todo 2026 y marca unos 52 V
    # más que T2 (CAB1T2), que lleva la barra; la media daba 10,475 kV y la barra estaba en 10,396.
    con_carga = {id(r) for r in maximas_de if (kw := _kw_de_barra_en([r], fecha)) is not None and kw > 1.0}
    if con_carga:
        for r in maximas_de:
            if id(r) not in con_carga:
                avisos.append(f'{r.medidor}: sin carga el {_iso(fecha)}; su transformador no alimenta la barra')
        maximas_de = [r for r in maximas_de if id(r) in con_carga]
    for r in maximas_de:
        valor = r.tensiones.get(fecha) if fecha is not None else None
        if valor is None:
            avisos.append(f'{r.medidor}: sin tensión de línea el {_iso(fecha)}')
            continue
        kv, aviso = tension_en_kv(valor[0], nominal_kv)
        if kv is None:
            avisos.append(f'{r.medidor}: {aviso or "tensión no válida"}')
            continue
        vistos.append((r.medidor, kv, valor[1]))
    kv = sum(v for _m, v, _c in vistos) / len(vistos) if vistos else None
    return {'tension_kv': kv, 'tension_pu': kv / nominal_kv if kv is not None and nominal_kv else None,
            'tension_medidores': [m for m, _v, _c in vistos],
            'tension_columna': '; '.join(dict.fromkeys(c for _m, _v, c in vistos if c)) or None,
            'tension_avisos': avisos}


def origen_de_la_tension(t: Mapping[str, Any] | None) -> str:
    """De dónde sale la consigna de la fuente, para el campo de 2.4 y el informe (021:RF-79, RF-83)."""
    if not t:
        return 'sin consigna: la fuente queda como está'
    if t.get('origen') != 'medida':
        return 'indicada por el operador'
    donde = t.get('barra') or t.get('medidor') or '—'
    kv = f", {t['kv']:.3f} kV" if t.get('kv') is not None else ''
    columna = f" ({t['columna']})" if t.get('columna') else ''
    return f"medida a las {t.get('fecha') or '—'} en {donde}{columna}{kv}"


def tension_medida_de_la_fuente(fila: Mapping[str, Any], barras: Sequence[Mapping[str, Any]] | None = None
                                ) -> dict[str, Any] | None:
    """La tensión medida que va a la fuente de un alimentador, del resultado de la máxima (021:RF-79, RF-85).

    En el análisis por SET o por sistema, la de la barra de media de su SET si su medidor la da: la
    red externa del modelo está en esa barra. Si no, la de su cabecera, del mismo registro que su kW.
    """
    alimentador = str(fila.get('alimentador') or '').strip().upper()
    barra = next((b for b in barras or [] if not b.get('alta') and b.get('tension_kv') is not None
                  and alimentador in [str(a).upper() for a in b.get('alimentadores') or []]), None)
    if barra is not None:
        return {'origen': 'medida', 'kv': barra['tension_kv'], 'pu': barra.get('tension_pu'),
                'nominal_kv': barra.get('kv'), 'fecha': barra.get('fecha'),
                'medidor': ', '.join(barra.get('tension_medidores') or []),
                'barra': f"la barra {barra.get('clave')} ({', '.join(barra.get('tension_medidores') or [])})",
                'columna': barra.get('tension_columna')}
    if fila.get('error') or fila.get('tension_kv') is None:
        return None
    return {'origen': 'medida', 'kv': fila['tension_kv'], 'pu': fila.get('tension_pu'),
            'nominal_kv': fila.get('tension_nominal_kv'), 'fecha': fila.get('fecha'),
            'medidor': fila.get('medidor'), 'columna': fila.get('tension_columna')}


def consigna_de_la_fuente(medida: Mapping[str, Any] | None, *, del_operador: bool,
                          pu_operador: float | None) -> tuple[dict[str, Any] | None, str | None]:
    """La consigna de la fuente de un alimentador y, si la medida no se aplica sola, el aviso (021:RF-79 a RF-82, RF-84).

    ``del_operador``: el operador dejó un valor en el campo (o lo borró, ``pu_operador`` ``None``), y
    manda. Si coincide con la medida, sigue siendo la medida, con su fecha y su medidor. Sin
    operador, la medida; fuera de la banda, no se aplica sola. Sin medida, lo de hoy (RF-61 a RF-63).
    """
    if del_operador:
        if pu_operador is None:
            return None, None
        if medida and medida.get('pu') is not None and abs(float(medida['pu']) - pu_operador) < 5e-4:
            return {**medida, 'pu': pu_operador}, None
        return {'origen': 'operador', 'pu': pu_operador}, None
    if medida is None:
        return None, None
    pu = medida.get('pu')
    bajo, alto = BANDA_TENSION_FUENTE_PU
    if pu is not None and not bajo <= pu <= alto:
        return None, (f'la tensión medida, {pu:.4f} pu ({origen_de_la_tension(medida)}), está fuera de '
                      f'{bajo:.2f} a {alto:.2f} pu: no se aplica sola; escríbala en «Tensión en la fuente» si '
                      'la confirma')
    return dict(medida), None


def curva_de_registros(registros: Sequence[Registro]) -> tuple[list[tuple[datetime, float, float | None]], int]:
    """Curva ``(fecha, kW, kVAR)`` en orden de fecha y cuántos registros quedan fuera (006:RF-31, RF-37).

    Un registro sin fecha o con el kW vacío o de texto («n/d») no se puede dibujar: se
    cuenta para decirlo, en vez de pintarlo como un cero que parecería un corte de servicio.
    """
    curva, fuera = [], 0
    for r in registros:
        fecha, kw = _como_datetime(r.fecha), r.valores.get('kw')
        if fecha is None or kw is None:
            fuera += 1
            continue
        curva.append((fecha, kw, r.valores.get('kvar')))
    curva.sort(key=lambda p: p[0])
    return curva, fuera


def reducir_curva(curva: Sequence[tuple[datetime, float, float | None]], desde: datetime | None = None,
                  hasta: datetime | None = None, max_puntos: int = 2000) -> list:
    """El tramo ``[desde, hasta]`` de una curva ordenada, con ``max_puntos`` como mucho (006:RF-39).

    Se parte el tramo en intervalos de tiempo iguales y de cada uno se conservan el
    registro de kW mínimo y el de kW máximo. Así la máxima de cabecera, que es el máximo
    de su intervalo, nunca desaparece de la vista general; con la media diaria se
    aplanaba el pico y el punto marcado quedaba fuera de la línea.
    """
    fechas = [p[0] for p in curva]
    i = 0 if desde is None else bisect.bisect_left(fechas, desde)
    j = len(curva) if hasta is None else bisect.bisect_right(fechas, hasta)
    tramo = list(curva[i:j])
    if len(tramo) <= max_puntos:
        return tramo
    intervalos = max(1, max_puntos // 2)
    t0 = tramo[0][0]
    ancho = (tramo[-1][0] - t0).total_seconds() / intervalos or 1.0
    extremos: dict[int, list[int]] = {}
    for k, (fecha, kw, _kvar) in enumerate(tramo):
        n = min(intervalos - 1, int((fecha - t0).total_seconds() / ancho))
        e = extremos.get(n)
        if e is None:
            extremos[n] = [k, k]
        else:
            if kw < tramo[e[0]][1]:
                e[0] = k
            if kw > tramo[e[1]][1]:
                e[1] = k
    return [tramo[k] for k in sorted({k for e in extremos.values() for k in e})]


def q_negativa_con_fp(registros: Sequence[Registro]) -> tuple[int, int]:
    """La Q de los registros con kVAR negativo, con su factor de potencia (088:RF-1 a RF-5).

    El usuario, el 2026-11-05: «el factor de potencia es inductivo y es positivo el Q y si el factor
    de potencia es capacitivo es negativo Q». El signo es en el sentido de la carga, respecto de P:
    un medidor en sentido contrario (kW y kVAR negativos con ``PF lag``) es inductivo con Q
    del signo de su P; forzarla positiva rompería el balance de las centrales (021:RF-29).

    Sin ``lag`` ni ``lead``, FP = |kW|/kVA: ``PF sign tot us`` no es un FP en esos libros (``fp_decimal``)
    y nada dice que cambie el signo. Devuelve cuántos se calcularon y cuántos conservan la columna.
    """
    calculados = conservados = 0
    for r in registros:
        kw, kvar = r.valores.get('kw'), r.valores.get('kvar')
        if kw is None or kvar is None or kvar >= 0:
            continue
        fp, kva = r.valores.get('fp'), r.valores.get('kva')
        palabras = normalizar(r.fuente_fp).split()
        if kw and fp and ('lead' in palabras or 'lag' in palabras):
            modulo = abs(kw) * math.tan(math.acos(abs(fp)))
            if kva and modulo > kva:
                # 088:RF-12: un FP medio bajo en un intervalo con maniobra da más Q que kVA, y eso no es físico (hasta 54 188 veces la columna).
                conservados += 1
                continue
            r.valores['kvar'] = math.copysign(modulo, kw if 'lag' in palabras else -kw)
        elif kw and kva and kva >= abs(kw):
            r.valores['kvar'] = -math.sqrt(kva * kva - kw * kw)
        else:
            conservados += 1
            continue
        calculados += 1
    return calculados, conservados


#: 004:RF-108: bytes de fichero de los libros de cabecera que pueden quedar abiertos a la vez. Un .xls se lee entero al
#: abrirlo, unas tres veces su tamaño en memoria: con todos los de la carpeta abiertos, la memoria crecía con cada libro
#: (cuatro .xls de 170 MB pasaban de 2 GB). El libro en uso queda abierto aunque pase de este tamaño; los .xlsx
#: pequeños, que se leen hoja a hoja, caben juntos y no se reabren.
LIBROS_ABIERTOS_MAX_BYTES = 128 * 2**20


def aplicar_correcciones_cabecera(registros: Sequence[Registro], medidor: str,
                                  correcciones: Iterable[Mapping[str, Any]] | None) -> str | None:
    """039:RF-26 — la corrección del operador del medidor de cabecera, en los registros leídos; el libro no se toca.

    Cada corrección es ``{'medidor', 'factor', 'absoluto', 'desde' (AAAA-MM o vacío), 'motivo'}``; de las de ese medidor
    manda la última registrada. Multiplica P, Q y S por su factor y, con ``absoluto``, toma su valor absoluto, en los
    registros desde su mes. El 26-11, LL203 (L-LL123) daba 31 078 kW de máxima en una cabecera de media tensión: el
    medidor registraba diez veces de más y con el signo cambiado. Devuelve el aviso, o ``None`` si no hay corrección.
    """
    clave = normalizar(medidor)
    propias = [c for c in correcciones or () if normalizar(c.get('medidor')) == clave]
    if not propias:
        return None
    c = propias[-1]
    factor = float(c.get('factor') or 1.0)
    absoluto = bool(c.get('absoluto'))
    desde = str(c.get('desde') or '').strip() or None
    if factor == 1.0 and not absoluto:
        return None
    n = 0
    for r in registros:
        mes = periodo_de_fecha(r.fecha)
        if desde and (mes is None or mes < desde):
            continue
        for k in ('kw', 'kvar', 'kva'):
            v = r.valores.get(k)
            if v is not None:
                v = v * factor
                r.valores[k] = abs(v) if absoluto else v
        n += 1
    partes = [f'factor {factor:g}'] + (['valor absoluto'] if absoluto else [])
    return (f'corrección del medidor {medidor} ({" y ".join(partes)} de P, Q y S'
            + (f' desde {desde}' if desde else '') + f') en {cuenta(n, "registro", "registros")}'
            + (f': {c["motivo"]}' if c.get('motivo') else '') + '; el libro no se cambia.')


class Cabecera:
    """Libros de cabecera de una búsqueda: abrir un .xls de 400 MB cuesta ~1 s.

    Los nombres de las hojas de cada libro se leen una vez y se guardan; el libro solo queda abierto mientras quepa en
    ``LIBROS_ABIERTOS_MAX_BYTES`` con los demás abiertos, y si no, se cierra el usado hace más tiempo (004:RF-108).
    """

    def __init__(self, rutas: Iterable[Path | str], alias=ALIAS,
                 correcciones: Iterable[Mapping[str, Any]] | None = None) -> None:
        self.libros = libros_de_cabecera(rutas)
        self.alias = alias
        #: 004:RF-112: la máxima y el valor en un instante, por la hora seguida; el valle (073) pide el registro.
        self.sostenida = True
        #: 039:RF-26: las correcciones del operador de los medidores de cabecera. 039:RF-56: sin ``correcciones`` (None),
        #: las del registro de la empresa: el pronóstico, el crecimiento y el valle leían las hojas de los LL de Nasca en
        #: crudo, diez veces más altas y con el signo cambiado, porque nadie se las pasaba. ``()`` es «ninguna» a propósito.
        if correcciones is None:
            from ..dominio.correcciones_empresa import correcciones_de_la_empresa

            correcciones = correcciones_de_la_empresa('correcciones_cabecera')
        self.correcciones = list(correcciones)
        #: 039:RF-57: las reglas del perfil por prefijo de alimentador (LL: factor 0,1 y valor absoluto); por defecto,
        #: ninguna (factor 1). Una corrección registrada del medidor manda sobre la regla.
        from ..dominio.correcciones_empresa import reglas_por_alimentador

        self.reglas = reglas_por_alimentador()
        #: 022:RF-116: medidor (por :func:`clave_codigo`) → lo que su red de hoy puede dar, en kW.
        self.topes: dict[str, float] = {}
        #: Libros abiertos, del usado hace más tiempo al último.
        self._abiertos: dict[Path, Any] = {}
        self._nombres: dict[Path, list[str]] = {}
        self._bytes: dict[Path, int] = {}
        #: Libros que no se pudieron abrir, con el motivo (025:RF-29): uno roto en la carpeta
        #: del año no impide buscar en los demás.
        self.rotos: dict[Path, str] = {}

    def _tamano(self, path: Path) -> int:
        if path not in self._bytes:
            self._bytes[path] = path.stat().st_size
        return self._bytes[path]

    def _cerrar(self, path: Path) -> None:
        libro = self._abiertos.pop(path)
        cerrar = getattr(libro, 'close', None)        # python-calamine reciente; en las viejas, al soltarlo
        if cerrar is not None:
            cerrar()

    def cerrar(self) -> None:
        """Cierra los libros que queden abiertos; los nombres de sus hojas se conservan."""
        for path in list(self._abiertos):
            self._cerrar(path)

    def _libro(self, path: Path):
        libro = self._abiertos.pop(path, None)
        if libro is None:
            tamano = self._tamano(path)
            while self._abiertos and tamano + sum(map(self._tamano, self._abiertos)) > LIBROS_ABIERTOS_MAX_BYTES:
                self._cerrar(next(iter(self._abiertos)))
            libro = abrir_libro(path)
            self._nombres.setdefault(path, list(libro.sheet_names))
        self._abiertos[path] = libro
        return libro

    def _hojas(self, path: Path) -> list[str]:
        """Las hojas del libro, o ninguna si no se abre (queda en ``rotos``)."""
        if path in self.rotos:
            return []
        if path not in self._nombres:
            try:
                self._libro(path)
            except DemandaError as exc:
                self.rotos[path] = str(exc)
                return []
        return list(self._nombres[path])

    def libro_de(self, medidor: str, alimentador: str = '') -> Path | None:
        """El libro del que ``maxima`` leerá el medidor, solo por los nombres de las hojas (004:RF-108).

        Sirve para leer los medidores agrupados por libro y no reabrir un .xls por medidor; si no acierta, solo cuesta
        tiempo: cada medidor se lee igual.
        """
        for nombre in (medidor, base_del_medidor(medidor)):
            if not nombre:
                continue
            hallados = []
            for path in self.libros:
                entera, partes = hojas_del_medidor(self._hojas(path), nombre)
                if entera or partes:
                    hallados.append((not entera, -path.stat().st_mtime_ns, len(hallados), path))
            if hallados:
                return min(hallados)[3]
        if alimentador:
            return next((p for p in self.libros if hojas_del_alimentador(self._hojas(p), alimentador)), None)
        return None

    def _completar(self, path: Path, medidor: str, registros: list[Registro],
                   res: MaximaCabecera) -> list[Registro]:
        """kVAR y kVA que le faltan a la hoja del kW, de hojas de una sola magnitud (RF-44).

        Se buscan entre las partes del medidor y las de su base: ``IN191_V18`` trae solo el
        kW y su kVAR está en ``IN191_V19``. Se unen por fecha y hora, así que el kVAR es el
        del mismo registro que el kW máximo (RF-28). Si dos hojas dan la misma magnitud no
        se elige ninguna: se avisa.
        """
        faltan = [m for m in ('kvar', 'kva') if m not in res.columnas]
        if not faltan:
            return registros
        hojas = self._hojas(path)
        candidatas = hojas_del_medidor(hojas, medidor)[1]
        base = base_del_medidor(medidor)
        if base:
            candidatas += sum(hojas_del_medidor(hojas, base), [])
        por_magnitud: dict[str, list[tuple[str, list[Registro], str]]] = {}
        for hoja in dict.fromkeys(candidatas):
            if hoja in res.hojas:
                continue
            regs, usadas = registros_de_hoja(filas_de_hoja(self._libro(path), hoja), self.alias)
            if len(usadas) == 1 and next(iter(usadas)) in faltan:
                m = next(iter(usadas))
                por_magnitud.setdefault(m, []).append((hoja, regs, usadas[m]))
        trozos, de_donde = [registros], []
        for m in faltan:
            opciones = por_magnitud.get(m, [])
            if len(opciones) > 1:
                res.avisos.append(f'{NOMBRE[m]} en varias hojas ('
                                  + ', '.join(h for h, _r, _c in opciones) + '); no se toma ninguna')
            elif opciones:
                hoja, regs, col = opciones[0]
                res.hojas.append(hoja)
                res.columnas[m] = col
                trozos.append(regs)
                de_donde.append(f'{NOMBRE[m]} de {hoja}')
        if not de_donde:
            return registros
        res.avisos.append(', '.join(de_donde) + ', del mismo registro que el kW máximo')
        return _unir_por_fecha(trozos)

    def _medir(self, registros: list[Registro], res: MaximaCabecera, periodo: str | None,
               instante: datetime | None) -> MaximaCabecera:
        """La máxima y la curva, con la Q negativa desde el FP (088:RF-9). Aquí y no en cada consumidor:
        calibración, valle, crecimiento y pronóstico leen por esta clase."""
        correcciones = self.correcciones
        if self.reglas and not any(normalizar(c.get('medidor')) == normalizar(res.medidor) for c in correcciones):
            # 039:RF-57: sin una registrada de este medidor, la regla del prefijo de su alimentador, antes de la máxima.
            from ..dominio.correcciones_empresa import correccion_por_regla

            regla = correccion_por_regla(res.alimentador, res.medidor, self.reglas)
            correcciones = [*correcciones, regla] if regla else correcciones
        aviso = aplicar_correcciones_cabecera(registros, res.medidor, correcciones)            # 039:RF-26
        if aviso:
            res.avisos.append(aviso)
        calculados, conservados = q_negativa_con_fp(registros)
        maxima_de_registros(registros, res, periodo, instante, sostenida=self.sostenida,
                            tope_kw=self.topes.get(clave_codigo(res.medidor)))                      # 022:RF-116
        if calculados:
            res.columnas['kvar'] = 'calculado con el FP de los registros con kVAR negativo'
        if conservados:
            res.avisos.append(f'{cuenta(conservados, "registro", "registros")} con kVAR negativo sin FP que lo calcule: conservan '
                              'el kVAR de su columna.')
        return res

    def _por_alimentador(self, res: MaximaCabecera, medidor: str, alimentador: str,
                         periodo: str | None, instante: datetime | None) -> MaximaCabecera:
        """La hoja con el código del alimentador, si la del medidor no está (025:RF-12).

        En la cabecera de 2025 de una distribuidora real, cuatro hojas se llaman como su alimentador
        («L-PA297») y no como el medidor que da el libro de medidores («L-PA235»).
        """
        if alimentador:
            casan = [(p, h) for p in self.libros
                     for h in hojas_del_alimentador(self._hojas(p), alimentador)]
            if len(casan) > 1:
                res.error = (f'sin hoja {medidor}; varias hojas con el código {alimentador} ('
                             + ', '.join(f'{p.name} › {h}' for p, h in casan)
                             + '): escriba como medidor el nombre de la que quiere (025:RF-12b)')
                return res
            if casan:
                path, hoja = casan[0]
                res.libro = path.name
                registros, usadas = registros_de_hoja(filas_de_hoja(self._libro(path), hoja), self.alias)
                res.hojas, res.columnas = [hoja], dict(usadas)
                res.avisos.append(f'no hay hoja {medidor}; se usa {hoja}, la del código del '
                                  f'alimentador {alimentador}')
                if 'kw' not in usadas:
                    res.error = f'{path.name} › {hoja}: sin columna de kW'
                    return res
                return self._medir(registros, res, periodo, instante)
        res.error = (f'el medidor {medidor} no está en ningún libro de cabecera'
                     + (f', ni una hoja con el código {alimentador}' if alimentador else ''))
        return res

    def maxima(self, medidor: str, alimentador: str = '', periodo: str | None = None,
               instante: datetime | None = None) -> MaximaCabecera:
        res = MaximaCabecera(medidor=medidor, alimentador=alimentador)
        hallados: list[tuple[Path, list[str], list[str]]] = []
        for path in self.libros:
            entera, partes = hojas_del_medidor(self._hojas(path), medidor)
            if entera or partes:
                hallados.append((path, entera, partes))
        if not hallados:
            # «IN191_V119» en el libro de medidores, sin hoja: es un canal de IN191, que sí
            # está (RF-45). Se lee IN191; ``maximas`` lo junta con IN191_V18 si también se pidió.
            base = base_del_medidor(medidor)
            if base and any(any(hojas_del_medidor(self._hojas(p), base))
                            for p in self.libros):
                res = self.maxima(base, alimentador, periodo, instante)
                res.medidor, res.canal_de = medidor, base
                res.avisos.insert(0, f'no hay hoja {medidor}; se usa {base}, el medidor del que es canal')
                return res
            return self._por_alimentador(res, medidor, alimentador, periodo, instante)
        # Mejor el libro con la hoja de su nombre; entre iguales, el modificado más tarde
        # (025:RF-30: un año con un libro corregido junto al primero) y luego por nombre.
        hallados.sort(key=lambda h: (not h[1], -h[0].stat().st_mtime_ns))
        path, entera, partes = hallados[0]
        if len(hallados) > 1:
            res.avisos.append('también está en ' + ', '.join(p.name for p, _e, _x in hallados[1:])
                              + f'; se usa {path.name}')
        res.libro = path.name
        if entera:
            registros, usadas = registros_de_hoja(filas_de_hoja(self._libro(path), entera[0]), self.alias)
            if 'kw' in usadas or not partes:
                res.hojas, res.columnas = list(entera), dict(usadas)
                if 'kw' not in usadas:
                    res.error = f'{path.name} › {entera[0]}: sin columna de kW'
                    return res
                return self._medir(self._completar(path, medidor, registros, res), res, periodo, instante)
            res.avisos.append(f'{entera[0]}: sin columna de kW; se usan sus hojas por magnitud')
        trozos, completas = [], []
        for hoja in partes:
            registros, usadas = registros_de_hoja(filas_de_hoja(self._libro(path), hoja), self.alias)
            if len(usadas) > 1:
                # «L-6613_PE» y «L-6613_TM» en Chincha: hojas completas, cada una un punto
                # de medida, no magnitudes sueltas del mismo medidor.
                if 'kw' in usadas:
                    completas.append((hoja, registros, usadas))
                continue
            if len(usadas) == 1:
                for k, c in usadas.items():
                    res.columnas.setdefault(k, c)
                res.hojas.append(hoja)
                trozos.append(registros)
        if 'kw' not in res.columnas and len(completas) == 1:
            hoja, registros, usadas = completas[0]
            res.hojas, res.columnas = [hoja], dict(usadas)
            res.avisos.append(f'sin hoja {medidor}: se usa {hoja}, la única con su código')
            return self._medir(registros, res, periodo, instante)
        if 'kw' not in res.columnas and completas:
            res.error = (f'{path.name}: {medidor} tiene varias hojas completas ('
                         + ', '.join(h for h, _r, _u in completas)
                         + '); escriba como medidor el nombre de la que quiere')
            return res
        if 'kw' not in res.columnas:
            res.error = f'{path.name} › {", ".join(entera + partes)}: sin columna de kW'
            return res
        return self._medir(_unir_por_fecha(trozos), res, periodo, instante)


def maximas(rutas: Iterable[Path | str], medidores: Sequence[tuple[str, str]], *, alias=ALIAS,
            periodo: str | None = None, instante: datetime | None = None,
            cancelado: Callable[[], bool] = lambda: False,
            progreso: Callable[[int, int, str], None] = lambda *_a: None,
            cabecera: Cabecera | None = None, sostenida: bool = True,
            correcciones: Iterable[Mapping[str, Any]] | None = None,
            topes: Mapping[str, float] | None = None) -> list[MaximaCabecera]:
    """Máxima de cada ``(alimentador, medidor)``, por separado, sin sumar (RF-29, RF-32).

    ``sostenida``: la máxima y el valor en un instante son la media de una hora seguida (004:RF-112); con
    ``False``, el registro, como pide el valle (073:RF-16), que elige su instante registro a registro.

    Se cancela entre medidores: un medidor se lee entero. ``cabecera``: la misma para cada
    instante de la máxima por barra (022:RF-84), con los nombres de las hojas ya leídos: con un
    hilo por instante, cada uno abría su copia de los .xls de ~400 MB y la web se quedó sin
    memoria (2026-10-27). Los medidores se leen agrupados por libro y sin más libros abiertos
    de los que caben en ``LIBROS_ABIERTOS_MAX_BYTES`` (004:RF-108).
    """
    cabecera = cabecera or Cabecera(rutas, alias, correcciones)
    if correcciones is not None:                                                         # 039:RF-26
        cabecera.correcciones = list(correcciones)
    antes, cabecera.sostenida = cabecera.sostenida, sostenida
    topes_antes, cabecera.topes = cabecera.topes, {clave_codigo(m): float(kw) for m, kw in (topes or {}).items() if kw}
    try:
        return _maximas_con(cabecera, medidores, periodo, instante, cancelado, progreso)
    finally:
        cabecera.sostenida, cabecera.topes = antes, topes_antes


def _maximas_con(cabecera: 'Cabecera', medidores: Sequence[tuple[str, str]], periodo: str | None,
                 instante: datetime | None, cancelado: Callable[[], bool],
                 progreso: Callable[[int, int, str], None]) -> list[MaximaCabecera]:
    """El cuerpo de :func:`maximas`, con la ``Cabecera`` ya puesta en su modo (004:RF-108, RF-112)."""
    # 004:RF-108: agrupados por libro, empezando por los que siguen abiertos, para que cada .xls se abra una vez y no
    # haya más de uno en memoria; el resultado sale en el orden pedido. Cancelar deja los ya leídos, en ese orden.
    orden = list(range(len(medidores)))
    if len(medidores) > 1 and len(cabecera.libros) > 1 and not cancelado():
        elegido = [cabecera.libro_de(m, a) for a, m in medidores]
        posicion = {p: (p not in cabecera._abiertos, k) for k, p in enumerate(cabecera.libros)}
        sin_libro = (True, len(cabecera.libros))
        clave = [posicion.get(p, sin_libro) for p in elegido]
        orden.sort(key=clave.__getitem__)
    hechos: dict[int, MaximaCabecera] = {}
    for n, k in enumerate(orden, start=1):
        if cancelado():
            break
        alimentador, medidor = medidores[k]
        progreso(n, len(medidores), medidor)
        try:
            hechos[k] = cabecera.maxima(medidor, alimentador, periodo, instante)
        except DemandaError as exc:
            hechos[k] = MaximaCabecera(medidor=medidor, alimentador=alimentador, error=str(exc))
    out = [hechos[k] for k in sorted(hechos)]
    if cabecera.rotos:
        # 025:RF-29: se busca en los demás, y cada resultado dice qué libros no se leyeron.
        aviso = 'no se pudo abrir ' + '; '.join(cabecera.rotos.values())
        for r in out:
            r.avisos.append(aviso)
    return _unir_canales(out)


def _unir_canales(resultados: list[MaximaCabecera]) -> list[MaximaCabecera]:
    """Un canal sin hoja cuyo medidor ya da otro resultado del alimentador no se repite (RF-45).

    «IN191_V18 Y IN191_V119»: V18 ya trae el kW y, por RF-44, el kVAR de IN191; V119
    leería el mismo medidor y daría una segunda fila igual.
    """
    def da(r: MaximaCabecera, base: str) -> bool:
        return (not r.canal_de and r.error is None
                and clave_codigo(base) in (clave_codigo(r.medidor),
                                           clave_codigo(base_del_medidor(r.medidor) or '')))

    out = []
    for r in resultados:
        otro = None
        if r.canal_de and r.error is None:
            otro = next((s for s in resultados if s is not r and s.libro == r.libro and da(s, r.canal_de)
                         and clave_codigo(s.alimentador) == clave_codigo(r.alimentador)), None)
            if otro is None:
                # 025: en el libro de 2025 de IN191 ningún canal tiene hoja; los dos se leen
                # como IN191, y el segundo es la misma fila que el primero.
                otro = next((s for s in out if s.canal_de and s.error is None
                             and clave_codigo(s.canal_de) == clave_codigo(r.canal_de)
                             and s.libro == r.libro
                             and clave_codigo(s.alimentador) == clave_codigo(r.alimentador)), None)
        if otro is not None:
            otro.avisos.append(f'{r.medidor}: no tiene hoja; es otro canal de {r.canal_de}, ya incluido aquí')
            continue
        # RF-45 (26-11): «IN111_V18 Y IN111_V19» en el libro de medidores; V19 es una hoja de solo kVAR que V18 ya toma
        # (RF-44). Sin esto salía como fila roja «sin columna de kW».
        if r.error and 'kw' not in r.columnas and r.hojas:
            otro = next((s for s in resultados if s is not r and s.error is None and s.libro == r.libro
                         and clave_codigo(s.alimentador) == clave_codigo(r.alimentador)
                         and set(r.hojas) <= set(s.hojas)), None)
            if otro is not None:
                magnitudes = ', '.join(NOMBRE.get(m, m) for m in r.columnas) or 'otra magnitud'
                otro.avisos.append(f'{r.medidor}: es la hoja del {magnitudes} de {otro.medidor}, ya incluida aquí')
                continue
        out.append(r)
    return out


# =========================================================================== central térmica
#: Desbalance de la barra de la central admitido, sobre su generación máxima (021:RF-30).
DESBALANCE_MAXIMO = 0.05
#: Rangos intercuartílicos fuera de los cuales un registro de aguas arriba no es demanda
#: sino una maniobra o una transferencia de carga (021:RF-32).
RANGOS_IQR = 3.0

Curva = Sequence[tuple[datetime, float, 'float | None']]


@dataclass
class MaximaConCentral:
    """La máxima de un alimentador con una central en serie en su troncal (spec 021).

    NA295 tiene en su troncal la central de Nasca: la cabecera solo ve lo que entra
    desde la SET, que con la central generando es casi nada (1 123 kW frente a una
    demanda de 10 753 kW el 2026-08-20 16:45). La demanda son dos zonas: aguas arriba
    de la central (cabecera + llegada) y aguas abajo (la salida).
    """

    fecha: str | None = None
    demanda_kw: float | None = None
    arriba_kw: float | None = None
    arriba_kvar: float | None = None
    abajo_kw: float | None = None
    abajo_kvar: float | None = None
    generacion_kw: float | None = None
    generacion_kvar: float | None = None
    cabecera_kw: float | None = None
    cabecera_kvar: float | None = None
    signo_llegada: int = 1
    signo_salida: int = 1
    desbalance_mediana_kw: float | None = None
    generacion_max_kw: float | None = None
    descartados: int = 0
    registros_comunes: int = 0
    registros_cabecera: int = 0
    maxima_cabecera: dict[str, Any] | None = None
    # 021:RF-50: el registro es el coincidente con los demás alimentadores, no la máxima.
    coincidente: bool = False
    periodo: str | None = None
    avisos: list[str] = field(default_factory=list)
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _por_fecha(curva: Curva) -> dict[datetime, tuple[float, float | None]]:
    return {f: (kw, kvar) for f, kw, kvar in curva}


def _mediana(xs: Sequence[float]) -> float:
    s = sorted(xs)
    n = len(s)
    return s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2


def _cuartiles(xs: Sequence[float]) -> tuple[float, float]:
    s = sorted(xs)
    n = len(s)
    return s[n // 4], s[(3 * n) // 4]


def _suma(*xs: float | None) -> float | None:
    return None if any(x is None for x in xs) else sum(xs)  # type: ignore[arg-type]


def _zona_arriba_valida(cab: Mapping, lle: Mapping, signo_llegada: int,
                        comunes: Sequence[datetime]) -> tuple[dict, list]:
    """021:RF-31, RF-32: la zona aguas arriba de cada registro y los que están dentro de lo normal."""
    arriba = {t: cab[t][0] + signo_llegada * lle[t][0] for t in comunes}
    q1, q3 = _cuartiles(list(arriba.values()))
    margen = RANGOS_IQR * (q3 - q1)
    return arriba, [t for t in comunes if q1 - margen <= arriba[t] <= q3 + margen]


def instante_coincidente(cabeceras: Mapping[str, Curva], centrales: Mapping[str, tuple[Curva, Curva, Curva]],
                         periodo: str | None = None) -> dict[str, Any]:
    """El único instante de un proyecto de varios alimentadores: su mayor demanda conjunta (028:RF-28).

    Cada alimentador con su máxima propia mezcla momentos que nunca ocurrieron juntos: en NA293 +
    NA295 (2026-11-02) eran el 29 y el 25 de septiembre, con NA293 un 23 % sobre lo que medía a la hora
    de NA295. Con central cuentan sus dos zonas y no los registros de maniobra: el mayor total crudo de
    ese mes (09-30 03:45, 23 220 kW) era un disparo de un solo registro. ``centrales``: por
    alimentador, las curvas de generación, llegada y salida.
    """
    demanda: dict[str, dict] = {}
    avisos: list[str] = []
    descartados = 0
    for alimentador, curva in cabeceras.items():
        cab = _por_fecha(curva)
        central = centrales.get(alimentador)
        res = demanda_con_central(curva, *central) if central else None
        if res is not None and res.signo_llegada is not None and not res.error:
            lle, sal = _por_fecha(central[1]), _por_fecha(central[2])
            comunes = sorted(set(cab) & set(_por_fecha(central[0])) & set(lle) & set(sal))
            arriba, validos = _zona_arriba_valida(cab, lle, res.signo_llegada, comunes)
            descartados += len(comunes) - len(validos)
            demanda[alimentador] = {t: arriba[t] + res.signo_salida * sal[t][0] for t in validos}
        else:
            if res is not None:
                avisos.append(f'{alimentador}: la central no se usa para el instante común ({res.error})')
            demanda[alimentador] = {t: v[0] for t, v in cab.items()}
    comunes = set.intersection(*(set(d) for d in demanda.values())) if demanda else set()
    # en_periodo y no «== periodo»: con «Todo 2026» ninguna fecha valía y la búsqueda fallaba.
    fechas = {t for t in comunes if en_periodo(t, periodo)}
    base = {'descartados': descartados, 'registros': len(fechas), 'avisos': avisos}
    if not fechas:
        return {**base, 'fecha': None, 'total_kw': None, 'por_alimentador': {},
                'avisos': [*avisos, 'ningún registro común a todos los alimentadores'
                           + (f' en {periodo}' if periodo else '')]}
    # 004:RF-112: el instante es el final de la mayor hora seguida de la demanda conjunta, no su mayor registro;
    # sin ninguna hora completa, el mayor registro. A igual demanda, el primero: determinismo.
    total = {x: sum(d[x] for d in demanda.values()) for x in comunes}
    intervalo = intervalo_de_registro(total)
    t, _kw, sostenida = mayor_sostenida(total, periodo, intervalo)  # type: ignore[misc]
    ventana = ventana_que_termina(total, t, intervalo, registros_por_ventana(intervalo) if sostenida else 1) or [t]
    por = {a: sum(d[x] for x in ventana) / len(ventana) for a, d in demanda.items()}
    return {**base, 'fecha': t, 'total_kw': sum(por.values()), 'por_alimentador': por,
            'ventana_registros': len(ventana)}


#: 021:RF-95: parte de su generación máxima desde la que la central se da por despachando; por debajo, arranca, para o
#: solo consume sus auxiliares.
CENTRAL_DESPACHA = 0.5


def demanda_con_central(cabecera: Curva, generacion: Curva, llegada: Curva,
                        salida: Curva, periodo: str | None = None,
                        instante: datetime | None = None, *,
                        de_cabecera: datetime | None = None) -> MaximaConCentral:
    """Máxima de demanda de un alimentador con una central en su troncal (021:RF-28 a RF-34).

    Las cuatro son curvas ``(fecha, kW, kVAR)``: la cabecera del alimentador, la
    generación de la central, la llegada (el tramo hacia la SET) y la salida (hacia la
    carga). Solo se usan los registros que están en las cuatro.

    El balance de la barra de la central es generación = salida + llegada, con los
    flujos que salen de ella positivos. Cada medidor exporta con su convención: en NA295
    CTNA_BH2 (llegada) es negativo cuando la central está parada y la SET la alimenta.
    Los signos son la combinación que deja la menor mediana de desbalance (RF-29); si ni
    esa queda bajo el 5 % de la generación máxima, la central no se usa (RF-30).

    RF-95: sin ``instante``, el objetivo es el registro de mayor demanda (las dos zonas) con la central despachando, los
    cuatro medidores en ese mismo instante. Con el de la máxima de la cabecera (RF-90), NA205 quedaba el 14-10 a las
    05:00 con la central parada (−0,02 MW) en todos los casos, cuando despacha unos 9 MW (usuario, 2026-12-16: «tiene que
    ser el registro del mismo instante de los libros … la central térmica despacha 9 MW»): es el 23-10 a las 09:00.
    Si la central no despachó en el periodo vale RF-90: ``de_cabecera`` (el que da su búsqueda, la hora seguida) o, sin
    él, el mayor registro de la cabecera común a los cuatro medidores.
    """
    res = MaximaConCentral(coincidente=instante is not None, periodo=periodo)
    cab, gen, lle, sal = (_por_fecha(c) for c in (cabecera, generacion, llegada, salida))
    res.registros_cabecera = len(cab)
    # La de cabecera con la que se compara, del mismo mes de análisis (013:RF-11).
    del_mes = {f: v for f, v in cab.items() if en_periodo(f, periodo)}
    if del_mes:
        f, kw = max(((f, v[0]) for f, v in del_mes.items()), key=lambda p: (p[1], -p[0].timestamp()))
        res.maxima_cabecera = {'fecha': _iso(f), 'kw': kw}
    comunes = sorted(set(cab) & set(gen) & set(lle) & set(sal))
    res.registros_comunes = len(comunes)
    if len(comunes) < FILAS_DATOS_MINIMAS:
        res.error = (f'solo {cuenta(len(comunes), "registro", "registros")} con fecha y hora en los cuatro medidores '
                     '(cabecera, generación, llegada y salida)')
        return res

    # RF-29: el orden fija el desempate (determinismo): primero los signos tal cual.
    mejor = None
    for sl, ss in ((1, 1), (-1, 1), (1, -1), (-1, -1)):
        d = _mediana([abs(gen[t][0] - ss * sal[t][0] - sl * lle[t][0]) for t in comunes])
        if mejor is None or d < mejor[0]:
            mejor = (d, sl, ss)
    desbalance, sl, ss = mejor  # type: ignore[misc]
    res.signo_llegada, res.signo_salida = sl, ss
    res.desbalance_mediana_kw = desbalance
    res.generacion_max_kw = max(gen[t][0] for t in comunes)
    if desbalance > DESBALANCE_MAXIMO * max(res.generacion_max_kw, 1.0):
        res.error = (f'el balance de la barra de la central no cuadra: generación − salida − '
                     f'llegada tiene una mediana de {desbalance:,.1f} kW, más del '
                     f'{DESBALANCE_MAXIMO:.0%} de la generación máxima '
                     f'({res.generacion_max_kw:,.1f} kW); se calibra sin la central')
        return res

    # RF-31: aguas arriba, lo que entra por la cabecera y por la llegada; aguas abajo, la salida.
    arriba, validos = _zona_arriba_valida(cab, lle, sl, comunes)
    res.descartados = len(comunes) - len(validos)
    if res.descartados:
        res.avisos.append(f'{cuenta(res.descartados, "registro", "registros")} con la zona aguas arriba a más de '
                          f'{RANGOS_IQR:g} rangos intercuartílicos de su mediana '
                          '(maniobras o transferencias de carga): no cuentan para la máxima')
    despachando: list[datetime] = []
    if instante is None:                                                          # RF-95
        minimo = CENTRAL_DESPACHA * res.generacion_max_kw
        despachando = [t for t in validos if en_periodo(t, periodo) and gen[t][0] >= minimo > 0]
        if despachando:
            # A igual demanda, el primero: determinismo.
            instante = max(despachando, key=lambda x: (arriba[x] + ss * sal[x][0], -x.timestamp()))
    en_cabecera = instante is None                                               # RF-90
    if en_cabecera and de_cabecera is None:
        # 013:RF-11: la máxima del mes elegido; el balance y el rango normal, de todo el registro. RF-32: una
        # transferencia no es la máxima de la cabecera.
        del_periodo = [t for t in validos if en_periodo(t, periodo)]
        if not del_periodo:
            res.error = ('ningún registro con la zona aguas arriba dentro de lo normal'
                         + (f' en {periodo}' if periodo else ''))
            return res
        de_cabecera = max(del_periodo, key=lambda x: (cab[x][0], -x.timestamp()))   # a igual kW, el primero
    t = de_cabecera if en_cabecera else instante
    # 021:RF-51: el registro coincidente con los demás alimentadores, aunque sea raro; RF-90: el de la máxima de cabecera.
    if t not in cab or t not in comunes:
        res.error = f'sin registro de los cuatro medidores el {_iso(t)}'
        return res
    if t not in set(validos):
        res.avisos.append(f'el registro del {_iso(t)} tiene la zona aguas arriba fuera '
                          'de lo normal (posible transferencia); se usa por ser '
                          + ('el de la máxima de su cabecera' if en_cabecera else 'el coincidente'))
    res.fecha = _iso(t)
    res.arriba_kw, res.abajo_kw = arriba[t], ss * sal[t][0]
    res.demanda_kw = res.arriba_kw + res.abajo_kw
    res.arriba_kvar = _suma(cab[t][1], None if lle[t][1] is None else sl * lle[t][1])
    res.abajo_kvar = None if sal[t][1] is None else ss * sal[t][1]
    res.generacion_kw, res.generacion_kvar = gen[t]
    res.cabecera_kw, res.cabecera_kvar = cab[t]
    return res


def curva_de_demanda(cabecera: Curva, generacion: Curva, llegada: Curva, salida: Curva,
                     periodo: str | None = None, instante: datetime | None = None, *,
                     sin_descartados: bool = False,
                     de_cabecera: datetime | None = None) -> tuple[list[tuple[datetime, float, float | None]], MaximaConCentral]:
    """La demanda del alimentador registro a registro (aguas arriba + aguas abajo), con
    los signos del balance (021:RF-47). Se calcula aquí, con todos los registros: las
    curvas que ve la web van reducidas y sus puntos no caen en las mismas fechas.

    Con ``sin_descartados``, solo los registros con la zona aguas arriba dentro de lo normal, los mismos con que se
    busca la máxima de la calibración (021:RF-32): los sorteos de la escalera (042:RF-160) no toman una transferencia
    por demanda. En NA205 (Nasca, 2026) son 651 de 28 704 y llegan a 16,6 MW con una máxima calibrada de 11,3 MW.
    """
    res = demanda_con_central(cabecera, generacion, llegada, salida, periodo, instante, de_cabecera=de_cabecera)
    if res.error and res.desbalance_mediana_kw is None:
        return [], res
    cab, lle, sal = (_por_fecha(c) for c in (cabecera, llegada, salida))
    gen = _por_fecha(generacion)
    sl, ss = res.signo_llegada, res.signo_salida
    comunes = sorted(set(cab) & set(gen) & set(lle) & set(sal))
    if sin_descartados:
        comunes = _zona_arriba_valida(cab, lle, sl, comunes)[1]
    puntos = []
    for t in comunes:
        q = _suma(cab[t][1], None if lle[t][1] is None else sl * lle[t][1],
                  None if sal[t][1] is None else ss * sal[t][1])
        puntos.append((t, cab[t][0] + sl * lle[t][0] + ss * sal[t][0], q))
    return puntos, res


# =========================================================================== clientes
@dataclass(frozen=True)
class Suministro:
    actual: str
    anterior: str
    sed: str
    radial: str
    fila: int
    nota_asignacion: str = ''
    #: 004:RF-71: el nombre del cliente del libro de suministros (`nombre_cliente`), para cuando el libro mensual no lo trae.
    nombre: str = ''


def leer_suministros(path: Path | str, alias=ALIAS) -> tuple[list[Suministro], list[str]]:
    """Código actual, anterior, SED y radial de cada suministro (RF-33)."""
    libro = abrir_libro(path)
    campos = ('suministro_act', 'suministro', 'sed', 'radial', 'nota_asignacion', 'cliente_nombre')
    for hoja in libro.sheet_names:
        filas = filas_de_hoja(libro, hoja)
        hallada = buscar_cabecera(filas, campos, alias, ('sed',))
        if hallada is None or not ({'suministro_act', 'suministro'} & set(hallada[1])):
            continue
        i, cols = hallada
        out, avisos = [], []
        if 'suministro_act' not in cols:
            avisos.append(f'{Path(path).name}: sin columna «Suministro Act»; se cruza solo por «Suministro».')
        for n, fila in enumerate(filas[i + 1:], start=i + 2):
            act, ant = texto_de_celda(fila, cols.get('suministro_act')), texto_de_celda(fila, cols.get('suministro'))
            if act or ant:
                out.append(Suministro(act, ant, texto_de_celda(fila, cols['sed']),
                                      texto_de_celda(fila, cols.get('radial')), n,
                                      texto_de_celda(fila, cols.get('nota_asignacion')),
                                      texto_de_celda(fila, cols.get('cliente_nombre'))))
        return out, avisos
    raise DemandaError(f'{Path(path).name}: ninguna hoja tiene «Suministro Act» o «Suministro» y «SED».')


def libros_de_suministros(carpeta: Path | str, alias=ALIAS) -> tuple[dict[Path, tuple], list[str]]:
    """Libros compatibles de una carpeta, por nombre, con su puntaje (004:RF-58/RF-59), y
    los de clientes importantes que había en ella (RF-62/RF-63).

    Los nombres no forman parte del contrato: el guion fijaba «ML_1225.xlsx» y dejaba de
    encontrar la entrega en cuanto cambiaba de mes. Puntaje: códigos actuales, registros
    y, a igual cobertura, el modificado más recientemente.
    """
    candidatos: dict[Path, tuple] = {}
    de_clientes: list[str] = []
    for libro in sorted(Path(carpeta).iterdir(), key=lambda p: (p.name.casefold(), p.name)):
        if (not libro.is_file() or libro.name.startswith('~$')
                or libro.suffix.lower() not in EXTENSIONES):
            continue
        try:
            suministros, _avisos = leer_suministros(libro, alias)
        except (DemandaError, OSError, ValueError):
            continue
        # Los de clientes de mayo a septiembre traen SUMINISTRO y SED en una hoja de
        # detalle: subidos aquí, uno ganaba como tabla de suministros (RF-62).
        if es_libro_clientes(libro, alias):
            de_clientes.append(libro.name)
            continue
        actuales = sum(bool(suministro.actual) for suministro in suministros)
        candidatos[libro] = (actuales, len(suministros), libro.stat().st_mtime_ns,
                             libro.name.casefold())
    return candidatos, de_clientes


def aviso_libros_de_clientes(nombres: Sequence[str]) -> str:
    """El aviso del hueco de suministros con libros de clientes (004:RF-63)."""
    return (f'{", ".join(nombres)}: {plural(len(nombres), "libro", "libros")} de clientes importantes (hoja «resumen»); '
            'no se usan como suministros: van en «Clientes importantes».')


def descubrir_libro_suministros(fuente: Path | str, alias=ALIAS) -> Path:
    """Elige por contenido el libro de suministros vigente (004:RF-58 a RF-64).

    Un archivo explícito se valida y se conserva (RF-60); en una carpeta gana el de
    mayor puntaje de ``libros_de_suministros``, sin bloquear con varios candidatos.
    """
    path = Path(fuente)
    if path.is_file():
        if es_libro_clientes(path, alias):
            raise DemandaError(f'{path.name} es un libro de clientes importantes (hoja «resumen»): '
                               'va en «Clientes importantes», no en «Suministros».')
        leer_suministros(path, alias)
        return path
    if not path.is_dir():
        raise DemandaError(f'No existe la fuente de suministros: {path}')
    candidatos, de_clientes = libros_de_suministros(path, alias)
    if not candidatos:
        detalle = f' {aviso_libros_de_clientes(de_clientes)}' if de_clientes else ''
        raise DemandaError(f'No hay un libro de suministros compatible en {path.name}.{detalle}')
    return max(candidatos, key=candidatos.__getitem__)


@dataclass
class ClienteImportante:
    codigo: str
    fila: int
    ea: float | None = None
    eri: float | None = None
    pot: float | None = None
    cruzado_por: str = ''           # 'actual' | 'anterior' | 'hoja' (091:RF-9) | ''
    suministro_actual: str = ''
    suministro_anterior: str = ''
    sed: str = ''
    radial: str = ''
    motivo: str = ''
    nombre: str = ''                # 004:RF-56; vacío si el libro no lo trae
    # 004:RF-66: el registro de 15 minutos de su hoja en que se dio su POT, y la reactiva de
    # ese mismo registro (kVAR = ERI × 4), en vez del cociente ERI/EA del mes.
    fecha_registro: str = ''
    q_registro_kvar: float | None = None
    p_registro_kw: float | None = None   # con el instante de su alimentador (004:RF-67)
    # 038:RF-2: el radial comercial se conserva aunque mande la pertenencia de la red.
    radial_libro: str = ''
    radial_fuente: str = ''
    radiales_fuente: list[str] = field(default_factory=list)
    nota_asignacion: str = ''
    # 038:RF-9: dónde está su SED en la red cargada: «propio», «misma_set», «otra_set» o «no_en_red».
    ubicacion_sed: str = ''

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _hojas_de_maestro(libro: Any, path: Path | str) -> tuple[list[tuple[str, str]], list[str]]:
    """``(suministro, hoja)`` de «maestro_lib», y el aviso si no se entiende (004:RF-66)."""
    maestro = next((h for h in libro.sheet_names if normalizar(h) == 'maestro lib'), None)
    if maestro is None:
        return [], []
    filas = filas_de_hoja(libro, maestro)
    cab = next((i for i, f in enumerate(filas[:FILAS_CABECERA])
                if {'numero suministro', 'nombre hoja exportacion'} <= {normalizar(c) for c in f}), None)
    if cab is None:
        return [], [f'{Path(path).name} › {maestro}: sin «numero_suministro» ni «nombre_hoja_exportacion».']
    norm = [normalizar(c) for c in filas[cab]]
    i_sum, i_hoja = norm.index('numero suministro'), norm.index('nombre hoja exportacion')
    return [(texto_de_celda(f, i_sum), texto_de_celda(f, i_hoja)) for f in filas[cab + 1:]
            if texto_de_celda(f, i_sum) and texto_de_celda(f, i_hoja)], []


#: 004:RF-111: los títulos de «maestro_lib» con el factor de multiplicación y el número del medidor, normalizados.
_TITULOS_FM = ('fm', 'factor multiplicacion', 'factor de multiplicacion')
_TITULOS_MEDIDOR = ('numero identificador', 'numero identificador medidor', 'numero medidor', 'medidor')
#: 004:RF-111: el salto de energía del primer día frente al último del mes anterior que se da por igual a la razón de
#: los FM (± 20 %).
TOLERANCIA_SALTO_FM = 0.2


def factores_de_medidor(path: Path | str) -> dict[str, dict[str, Any]]:
    """004:RF-111: cliente (``clave_codigo``) → ``{'codigo', 'fm', 'medidor'}`` de «maestro_lib»; vacío sin él."""
    libro = abrir_libro(path)
    maestro = next((h for h in libro.sheet_names if normalizar(h) == 'maestro lib'), None)
    if maestro is None:
        return {}
    filas = filas_de_hoja(libro, maestro)
    cab = next((i for i, f in enumerate(filas[:FILAS_CABECERA]) if 'numero suministro' in {normalizar(c) for c in f}),
               None)
    if cab is None:
        return {}
    norm = [normalizar(c) for c in filas[cab]]
    i_sum = norm.index('numero suministro')
    i_fm = next((i for i, n in enumerate(norm) if n in _TITULOS_FM), None)
    i_med = next((i for i, n in enumerate(norm) if n in _TITULOS_MEDIDOR), None)
    if i_fm is None and i_med is None:
        return {}
    out: dict[str, dict[str, Any]] = {}
    for f in filas[cab + 1:]:
        codigo = texto_de_celda(f, i_sum)
        if codigo:
            out[clave_codigo(codigo)] = {'codigo': codigo, 'fm': numero(_celda(f, i_fm)) if i_fm is not None else None,
                                         'medidor': texto_de_celda(f, i_med) if i_med is not None else ''}
    return out


#: 039:RF-24: un día está completo con al menos esta fracción de los registros del día más lleno de la curva.
FRACCION_DIA_COMPLETO = 0.9


def _energia_de_un_dia(curva: Sequence[tuple[datetime, float, float | None]], ultimo: bool,
                       mes: str | None = None) -> tuple[str, float] | None:
    """El día completo (primero o último) de una curva de 15 minutos, de su ``mes`` si se da, y su energía en kWh.

    039:RF-24: solo días completos del mes. El libro de un mes real trae el registro de las 00:00 del día siguiente (el
    fin del último intervalo): con él, el «último día» de septiembre era el 1 de octubre con un solo registro (48 kWh) y
    el salto de FM ×3,33 de un cliente real salía ×297 y no se detectaba.
    """
    por_dia: dict[Any, list[float]] = {}
    for t, p, _q in curva:
        if p is not None and (mes is None or t.strftime('%Y-%m') == mes):
            por_dia.setdefault(t.date(), []).append(p)
    lleno = max((len(v) for v in por_dia.values()), default=0)
    completos = [d for d, v in por_dia.items() if len(v) >= FRACCION_DIA_COMPLETO * lleno]
    if not completos:
        return None
    dia = (max if ultimo else min)(completos)
    return dia.isoformat(), sum(por_dia[dia]) / 4.0


def fm_cambiados(actual: Path | str, anterior: Path | str, mes: str | None, mes_anterior: str | None,
                 codigos: Iterable[str] | None = None, *, tolerancia: float = TOLERANCIA_SALTO_FM) -> list[dict[str, Any]]:
    """Los clientes cuyo FM cambia entre el libro del mes anterior y el del mes, con un salto de energía igual (004:RF-111).

    Se compara ``fm`` y el número del medidor de «maestro_lib» de los dos libros. Si el FM cambia y la energía del
    primer día del mes frente a la del último día del mes anterior salta en la razón de los FM (± ``tolerancia``), el
    cambio es de unidad, no de carga: se avisa ``FM_CAMBIADO`` con las dos cifras y el factor que devuelve el FM
    anterior (``factor_propuesto``). Aquí solo se avisa; la calibración la registra sola, con origen «automático», si
    el cliente mide más que su cabecera y con ese factor cabe (039:RF-24), y la del operador manda (039:RF-23). Un cliente
    real pasó de FM 545,4545 a 1818,1818 con el cambio de medidor y su fija subió ×3,33 sin que su cabecera subiera.
    """
    ahora, antes = factores_de_medidor(actual), factores_de_medidor(anterior)
    pedidos = None if codigos is None else {clave_codigo(c) for c in codigos}
    cambiados = {k: (antes[k], v) for k, v in ahora.items()
                 if k in antes and (pedidos is None or k in pedidos) and v.get('fm') and antes[k].get('fm')
                 and not math.isclose(v['fm'], antes[k]['fm'], rel_tol=1e-6)}
    if not cambiados:
        return []
    nombres = [v['codigo'] for _a, v in cambiados.values()]
    curvas_ahora = {clave_codigo(c): x for c, x in curvas_de_clientes(actual, nombres, mes=mes)[0].items()}
    curvas_antes = {clave_codigo(c): x for c, x in curvas_de_clientes(anterior, nombres, mes=mes_anterior)[0].items()}
    out = []
    for k, (a, v) in sorted(cambiados.items()):
        primero = _energia_de_un_dia(curvas_ahora.get(k) or [], ultimo=False, mes=mes)
        ultimo = _energia_de_un_dia(curvas_antes.get(k) or [], ultimo=True, mes=mes_anterior)
        if primero is None or ultimo is None or ultimo[1] <= 0:
            continue
        razon, salto = v['fm'] / a['fm'], primero[1] / ultimo[1]
        if abs(salto / razon - 1.0) > tolerancia:
            continue
        factor = a['fm'] / v['fm']
        out.append({'codigo': v['codigo'], 'aviso': 'FM_CAMBIADO', 'fm_anterior': a['fm'], 'fm_actual': v['fm'],
                    'medidor_anterior': a.get('medidor') or '', 'medidor_actual': v.get('medidor') or '',
                    'razon_fm': razon, 'salto_energia': salto, 'dia_anterior': ultimo[0], 'kwh_anterior': ultimo[1],
                    'dia': primero[0], 'kwh': primero[1], 'factor_propuesto': factor, 'mes': mes,
                    'texto': (f"FM_CAMBIADO: {v['codigo']}: FM {a['fm']:g} → {v['fm']:g} (×{razon:.2f}) y su energía "
                              f"×{salto:.2f} del {ultimo[0]} al {primero[0]}; con el FM anterior, ×{factor:.4f}.")})
    return out


def correccion_vigente(correcciones: Iterable[Mapping[str, Any]], codigo: str, mes: str | None) -> dict[str, Any] | None:
    """039:RF-23: la corrección fechada del factor del medidor de un cliente que vale para ``mes`` (``AAAA-MM``).

    Vale desde su mes (``desde``) y, si lo tiene, hasta ``hasta``; con varias, la última registrada. Sin mes, ninguna.
    """
    if not mes:
        return None
    clave = clave_codigo(codigo)
    validas = [c for c in correcciones or [] if clave_codigo(c.get('codigo')) == clave
               and str(c.get('desde') or '') <= mes and (not c.get('hasta') or mes <= str(c['hasta']))
               and numero(c.get('factor')) is not None]
    return dict(validas[-1]) if validas else None


def aplicar_correccion(cliente: ClienteImportante, correccion: Mapping[str, Any] | None) -> float | None:
    """039:RF-23: EA, ERI, POT y el registro del cliente por el factor de su corrección; el libro no se toca."""
    factor = numero((correccion or {}).get('factor'))
    if factor is None:
        return None
    for campo in ('ea', 'eri', 'pot', 'q_registro_kvar', 'p_registro_kw'):
        valor = getattr(cliente, campo)
        if valor is not None:
            setattr(cliente, campo, valor * factor)
    return factor


#: Hojas de un libro de clientes que no son de un cliente.
_HOJAS_NO_DE_CLIENTE = {'resumen', 'data', 'resultados', 'buscar', 'maestro lib', 'no exportados'}


#: 039:RF-48: claves de la cabecera de cada hoja, por libro (ruta, tamaño y fecha); se calculan una vez por libro.
_CLAVES_POR_LIBRO: dict[tuple[str, int, int], list[tuple[str, list[str]]]] = {}
_CLAVES_POR_LIBRO_MAX = 64


def _claves_de_las_hojas(libro: Any, path: Path | str | None) -> list[tuple[str, list[str]]]:
    """Cada hoja de cliente con las claves de sus primeras filas, en el orden del libro.

    039:RF-48: con la máxima propia cada alimentador busca sus fijas en su propio instante, y el plan leía todas las hojas
    de cada libro de clientes una vez por alimentador: Pisco, 22 alimentadores, pasó más de 5 minutos en esto el
    2026-12-04. Con la ruta se guardan por libro y se leen una sola vez mientras el fichero no cambie.
    """
    clave_libro = None
    if path is not None:
        try:
            st = Path(path).stat()
            clave_libro = (str(Path(path).resolve()), st.st_size, st.st_mtime_ns)
        except OSError:
            clave_libro = None
    if clave_libro is not None and clave_libro in _CLAVES_POR_LIBRO:
        return _CLAVES_POR_LIBRO[clave_libro]
    por_hoja: list[tuple[str, list[str]]] = []
    for hoja in libro.sheet_names:
        if normalizar(hoja) in _HOJAS_NO_DE_CLIENTE:
            continue
        claves = []
        for fila in itertools.islice(iterar_filas_de_hoja(libro, hoja), 6):
            for celda in fila:
                texto = str(celda).strip()
                if texto.endswith('.0'):
                    texto = texto[:-2]
                if texto:
                    claves.append(clave_codigo(texto))
        por_hoja.append((hoja, claves))
    if clave_libro is not None:
        if len(_CLAVES_POR_LIBRO) >= _CLAVES_POR_LIBRO_MAX:
            _CLAVES_POR_LIBRO.pop(next(iter(_CLAVES_POR_LIBRO)))
        _CLAVES_POR_LIBRO[clave_libro] = por_hoja
    return por_hoja


def _hojas_por_contenido(libro: Any, codigos: Iterable[str], path: Path | str | None = None) -> dict[str, str]:
    """Código de cliente → hoja, por lo que dice cada hoja en su cabecera (083:RF-14).

    Los libros sin «maestro_lib» llevan el código del cliente en sus primeras filas, y el nombre de la hoja no lo dice
    («Iqf_181546» es 181000546; «Admacon» es 281000289). Solo mira hasta la fila de títulos.
    """
    buscados = {clave_codigo(c) for c in codigos}
    hojas: dict[str, str] = {}
    for hoja, claves in _claves_de_las_hojas(libro, path):
        for clave in claves:
            if clave in buscados and hoja not in hojas.values():
                hojas.setdefault(clave, hoja)
    return hojas


#: 089:RF-108: los campos de una hoja de cliente que se reconocen por sus sinónimos.
CAMPOS_DE_HOJA = ('suministro', 'fecha', 'hora', 'dia', 'ea', 'eri', 'pot')


def _nombres_de_campos(alias=ALIAS) -> dict[str, set[str]]:
    """Por campo, sus nombres normalizados (los de la empresa delante, 089:RF-108). «hora» es de la hora: entre los
    alias de la fecha está para los medidores, cuya única columna de tiempo a veces se llama así."""
    nombres = {campo: {normalizar(x) for x in alias.get(campo, ALIAS.get(campo, ()))} for campo in CAMPOS_DE_HOJA}
    nombres['hora'] |= {'hora'}
    nombres['fecha'] -= nombres['hora']
    nombres['dia'] |= {'dia'}
    nombres['suministro'] |= {'suministro'}
    return nombres


def _campos_de_fila(fila: Sequence[Any], nombres: Mapping[str, set[str]]) -> dict[str, int]:
    """``{campo: columna}`` de una fila de títulos; un título repetido vale en su última columna, como antes."""
    campos: dict[str, int] = {}
    for j, celda in enumerate(fila):
        texto = normalizar(celda)
        if not texto:
            continue
        for campo, conocidos in nombres.items():
            if texto in conocidos:
                campos[campo] = j
                break
    return campos


def _columnas_de_hoja(datos: Sequence[Sequence[Any]], alias=ALIAS) -> dict[str, int] | None:
    """Las columnas del registro de un cliente, en sus dos disposiciones (083:RF-14), por sus sinónimos (089:RF-108).

    La moderna: «FECHA, HORA, EA, ERI, POT». La de los libros .xlsb: «día, hora», con los datos ya por su factor de
    medición en el último grupo «EA, ERI, ERC, Pot» de la fila de arriba; el primero aún no lo lleva.
    """
    nombres = _nombres_de_campos(alias)
    for i, fila in enumerate(datos[:FILAS_CABECERA]):
        campos = _campos_de_fila(fila, nombres)
        if {'fecha', 'hora', 'eri', 'pot'} <= set(campos):
            return campos
        if i and {'dia', 'hora'} <= set(campos):
            arriba = [normalizar(c) for c in datos[i - 1]]
            grupo = {n: max((j for j, x in enumerate(arriba) if x in nombres[n]), default=None)
                     for n in ('ea', 'eri', 'pot')}
            if None not in grupo.values():
                return {'dia': campos['dia'], 'hora': campos['hora'], **grupo}
    return None


# --------------------------------------------------------------------------- esquema por contenido (089:RF-107)
#: Registros por día que se aceptan al deducir el día de una hoja sin títulos: los que parten el día en minutos enteros.
_REGISTROS_POR_DIA = (24, 48, 96, 144, 288)
#: Parte de los registros con energía que debe cumplir Pot = (registros por hora) × EA para tomar ese par.
_RELACION_MINIMA = 0.95
_FILAS_CON_ENERGIA_MINIMAS = 10
_ETIQUETAS_CAMPO = {'dia': 'día', 'hora': 'hora', 'ea': 'EA', 'eri': 'ERI', 'pot': 'Pot'}


def _letra(j: int) -> str:
    letras = ''
    j += 1
    while j:
        j, r = divmod(j - 1, 26)
        letras = chr(65 + r) + letras
    return letras


def _es_numero(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _tramos_de_dia(datos: Sequence[Sequence[Any]], j: int) -> tuple[int, int] | None:
    """``(fila de inicio, registros por día)`` si la columna ``j`` es un día: enteros desde 1, sin bajar, de uno en uno,
    en tramos iguales que parten el día. Lo que sigue al último tramo (totales, filas vacías) no cuenta."""
    inicio = next((i for i, f in enumerate(datos) if _es_numero(_celda(f, j)) and _celda(f, j) == 1), None)
    if inicio is None:
        return None
    tramos: list[int] = []
    previo, n = 1, 0
    for f in datos[inicio:]:
        v = _celda(f, j)
        if not _es_numero(v) or not float(v).is_integer():
            break
        v = int(v)
        if v == previo:
            n += 1
        elif v == previo + 1 and v <= 31:
            tramos.append(n)
            previo, n = v, 1
        else:
            break
    tramos.append(n)
    completos = tramos[:-1] or tramos
    if len(completos) < 1 or len(set(completos)) != 1 or completos[0] not in _REGISTROS_POR_DIA:
        return None
    if tramos[-1] > completos[0]:
        return None
    return inicio, completos[0]


def _par_energia_potencia(filas: Sequence[Sequence[Any]], excluir: set[int], k: float) -> tuple[int, int] | None:
    """``(EA, Pot)``: Pot = k × EA en casi todos los registros con energía (k = registros por hora: la demanda media del
    intervalo). De varios pares, el de EA con más registros con energía: las columnas de punta y fuera de punta («0225
    Pulso e», P a Y) cumplen la misma relación con ceros en las horas del otro periodo. A igualdad, la primera Pot y, con
    ella, la EA más cercana a su izquierda: el grupo «EA, ERI, ERC, Pot» ya por su factor de medición (083:RF-14)."""
    ancho = max((len(f) for f in filas), default=0)
    columnas = [j for j in range(ancho) if j not in excluir
                and sum(_es_numero(_celda(f, j)) for f in filas) >= len(filas) * _RELACION_MINIMA]
    mejores = []
    for a in columnas:
        con_energia = [f for f in filas if _es_numero(_celda(f, a)) and _celda(f, a) != 0]
        if len(con_energia) < _FILAS_CON_ENERGIA_MINIMAS:
            continue
        for b in columnas:
            if b == a:
                continue
            cumplen = sum(1 for f in con_energia if _es_numero(_celda(f, b))
                          and abs(_celda(f, b) - k * _celda(f, a)) <= 1e-6 * max(1.0, abs(_celda(f, b))))
            if cumplen >= len(con_energia) * _RELACION_MINIMA:
                mejores.append(((len(con_energia), -b, a < b, -abs(b - a)), a, b))
    return max(mejores)[1:] if mejores else None


def _sin_energia(filas: Sequence[Sequence[Any]], excluir: set[int]) -> bool:
    """Ninguna columna con medidas: el cliente no tuvo medida ese mes (hojas en cero de «0225 Pulso e»). Las columnas
    de enteros (el periodo punta 1/2, el contador de filas) no son medidas."""
    ancho = max((len(f) for f in filas), default=0)

    def medida(j: int) -> bool:
        return sum(1 for f in filas if _es_numero(v := _celda(f, j)) and v != 0
                   and not float(v).is_integer()) >= _FILAS_CON_ENERGIA_MINIMAS
    return not any(medida(j) for j in range(ancho) if j not in excluir)


def _columna_de_horas(filas: Sequence[Sequence[Any]], excluir: set[int]) -> int | None:
    """Una columna con horas de verdad («00:15», una hora o una fracción del día que cambia); si no, ninguna."""
    ancho = max((len(f) for f in filas), default=0)
    for j in range(ancho):
        if j in excluir:
            continue
        valores = [_celda(f, j) for f in filas[:200]]
        horas = [v for v in valores if isinstance(v, (time, datetime))
                 or (isinstance(v, str) and re.fullmatch(r'\d{1,2}:\d{2}(:\d{2})?', v.strip()))]
        if len(horas) >= len(valores) * _RELACION_MINIMA and len(set(map(str, horas))) > 1:
            return j
    return None


def esquema_por_contenido(datos: Sequence[Sequence[Any]], formatos: Mapping[str, Mapping[str, int]] | None = None
                          ) -> dict[str, Any]:
    """Las columnas de una hoja de cliente sin títulos, por lo que traen sus celdas (089:RF-107, RF-110).

    «0225 Pulso e» y «0625 Pulso» perdieron todo su texto al guardarse: ni «día, hora» ni «EA, ERI, Pot», y la hora en
    cero. Lo que queda decide: el día es la columna de enteros en tramos iguales; EA y Pot, el par con Pot = k × EA; la
    hora, una columna con horas o, si no hay, la posición del registro en su día. ERI no se distingue por su contenido
    de ERC: la da una regla confirmada por el operador, guardada por la huella del formato.

    Devuelve ``columnas`` (``None`` si no se reconoce), ``reconocido``, ``falta``, ``huella`` y ``como``.
    """
    reconocido: list[str] = []
    columnas: dict[str, Any] = {}
    dia = next(((j, t) for j in range(min(12, max((len(f) for f in datos[:FILAS_CABECERA + 5]), default=0)))
                if (t := _tramos_de_dia(datos, j))), None)
    filas: list = []
    if dia is not None:
        j_dia, (inicio, por_dia) = dia[0], dia[1]
        columnas.update(dia=j_dia, _inicio=inicio, _por_dia=por_dia)
        reconocido.append(f'día (col {_letra(j_dia)}, {por_dia} registros por día = {1440 // por_dia} min)')
        filas = [f for f in datos[inicio:inicio + por_dia * 31] if _es_numero(_celda(f, j_dia))]
        par = _par_energia_potencia(filas, {j_dia}, por_dia / 24)
        if par is not None:
            columnas.update(ea=par[0], pot=par[1])
            reconocido.append(f'EA (col {_letra(par[0])}) y Pot = {por_dia / 24:g} × EA (col {_letra(par[1])})')
        if par is None and _sin_energia(filas, {j_dia}):
            columnas['_sin_energia'] = True
        hora = _columna_de_horas(filas, {j_dia, *(par or ())})
        if hora is not None:
            columnas['hora'] = hora
            reconocido.append(f'hora (col {_letra(hora)})')
        else:
            reconocido.append('hora por su posición en el día')
    else:
        filas = [f for f in datos[:400] if sum(_es_numero(c) for c in f) >= 2]
    ancho = max((len(f) for f in filas), default=0)
    numericas = ''.join('n' if sum(_es_numero(_celda(f, j)) for f in filas) >= len(filas) * 0.5 else '-'
                        for j in range(ancho)) if filas else ''
    clave = (f"dia={columnas.get('dia')};n={columnas.get('_por_dia')};ea={columnas.get('ea')};"
             f"pot={columnas.get('pot')};hora={columnas.get('hora')};num={numericas}")
    huella = hashlib.sha1(clave.encode('utf-8')).hexdigest()[:12]
    regla = (formatos or {}).get(huella)
    como = 'contenido'
    if regla:
        columnas.update({k: int(v) for k, v in regla.items() if k in CAMPOS_DE_HOJA and v is not None})
        como = 'regla'
    falta = [c for c in ('dia', 'ea', 'eri', 'pot') if c not in columnas]
    completas = {'dia', 'ea'} <= set(columnas)
    if columnas.get('_sin_energia') and not completas:
        como = 'sin_energia'
    return {'columnas': columnas if completas else None, 'reconocido': reconocido,
            'falta': [_ETIQUETAS_CAMPO[c] for c in falta], 'huella': huella, 'como': como}


#: 089:RF-109: el aviso lleva la huella con esta forma, para confirmarla en la web.
_PATRON_HUELLA = re.compile(r'huella ([0-9a-f]{12})')


def huella_de_aviso(texto: str) -> str | None:
    """La huella de formato que cita un aviso de 089:RF-109, o None."""
    hallada = _PATRON_HUELLA.search(texto or '')
    return hallada.group(1) if hallada else None


def _aviso_de_formato(libro: str, esquema: Mapping[str, Any], hojas: Sequence[str]) -> str:
    """089:RF-109: lo reconocido, lo que falta y la huella, una vez por formato y libro."""
    n = len(hojas)
    cuales = f'{cuenta(n, "hoja", "hojas")} de cliente ({", ".join(hojas[:3])}{"…" if n > 3 else ""})'
    reconocido = '; '.join(esquema['reconocido']) or 'nada'
    if esquema['como'] == 'sin_energia':
        return (f'{libro}: {cuales} sin títulos y sin energía en todo el mes (todas sus columnas en cero o vacías): no '
                f'dan curva (huella {esquema["huella"]}).')
    if esquema['columnas'] is None:
        return (f'{libro}: formato no reconocido en {cuales} (huella {esquema["huella"]}): reconoció {reconocido}; '
                f'le falta {", ".join(esquema["falta"])}. No se usan: confirme sus columnas en la web o añada sus '
                'nombres al fichero de alias de la empresa.')
    if esquema['como'] == 'regla':
        return (f'{libro}: {cuales} sin títulos, leídas con la regla confirmada de su formato (huella '
                f'{esquema["huella"]}): {reconocido}.')
    falta = (f'; le falta {", ".join(esquema["falta"])}: confírmela en la web para los libros con este formato'
             if esquema['falta'] else '')
    return (f'{libro}: {cuales} sin títulos, leídas por su contenido (huella {esquema["huella"]}): {reconocido}'
            f'{falta}.')


def _instante_de_hoja(fecha: Any, hora: Any) -> datetime | None:
    """FECHA y HORA de una hoja de cliente: en los libros reales vienen como texto
    («01/06/2026», «00:15»), y otras exportaciones las dan como fecha y hora."""
    dia = fecha.date() if isinstance(fecha, datetime) else fecha
    if isinstance(dia, str):
        try:
            dia = datetime.strptime(dia.strip()[:10], '%d/%m/%Y').date()
        except ValueError:
            return None
    if isinstance(hora, datetime):
        hora = hora.time()
    siguiente = isinstance(hora, str) and hora.strip()[:5] == '24:00'       # 089:RF-15: los libros de 2025
    if siguiente:
        hora = time(0, 0)
    if isinstance(hora, str):
        try:
            hora = datetime.strptime(hora.strip()[:5], '%H:%M').time()
        except ValueError:
            return None
    if not isinstance(dia, date) or not isinstance(hora, time):
        return None
    return datetime.combine(dia, hora) + timedelta(days=1 if siguiente else 0)


def _curva_por_dia(datos: Sequence[Sequence[Any]], cols: Mapping[str, int], mes: str) -> tuple[list, int]:
    """La curva de una hoja «día, hora», con el mes de su libro (089:RF-14, RF-15).

    El «00:00» o «24:00» con que acaba un día es la medianoche siguiente: si no, retrocedería 24 horas.
    El libro real acaba el mes con «día 1, 00:00», que es el día siguiente al anterior y no el 1 de ese mes:
    leído tal cual, 255 clientes se apartaban por un valor contradictorio que no existía.
    """
    anio, numero_mes = int(mes[:4]), int(mes[5:7])
    if 'hora' not in cols:
        return _curva_por_posicion(datos, cols, anio, numero_mes)
    curva, fuera, anterior = [], 0, None
    for f in datos:
        dia, hora = numero(_celda(f, cols['dia'])), _celda(f, cols['hora'])
        if dia is None or not isinstance(hora, (str, time, datetime)):
            continue
        try:
            fecha = date(anio, numero_mes, int(dia))
        except ValueError:
            fuera += 1
            continue
        t = _instante_de_hoja(fecha, hora)
        ea = numero(_celda(f, cols['ea']))
        if t is None or ea is None:
            fuera += 1
            continue
        if anterior is not None and t <= anterior:
            if t.time() != time(0, 0):             # 089:RF-79: una fila repetida; sumarle un día corría las fechas hasta otro año
                fuera += 1
                continue
            t = datetime.combine(anterior.date() + timedelta(days=1), t.time())
        anterior = t
        eri = numero(_celda(f, cols.get('eri')))
        curva.append((t, ea * 4.0, None if eri is None else eri * 4.0))
    return curva, fuera


def _curva_por_posicion(datos: Sequence[Sequence[Any]], cols: Mapping[str, int], anio: int, numero_mes: int
                        ) -> tuple[list, int]:
    """089:RF-107: sin hora, el k-ésimo registro del día es su final ``(k + 1) × intervalo``, como «00:15» el primero y
    «24:00» el último de los libros que sí la traen. kW = EA × (registros por hora), igual que con la hora."""
    por_dia = int(cols['_por_dia'])
    paso = timedelta(minutes=1440 // por_dia)
    k_hora = por_dia / 24
    curva, fuera, previo, k = [], 0, None, 0
    for f in datos[int(cols.get('_inicio', 0)):]:
        dia = numero(_celda(f, cols['dia']))
        if dia is None:
            break
        k = k + 1 if dia == previo else 0
        previo = dia
        try:
            fecha = datetime(anio, numero_mes, int(dia))
        except ValueError:
            fuera += 1
            continue
        ea = numero(_celda(f, cols['ea']))
        if ea is None:
            fuera += 1
            continue
        eri = numero(_celda(f, cols.get('eri')))
        curva.append((fecha + paso * (k + 1), ea * k_hora, None if eri is None else eri * k_hora))
    return curva, fuera


def dias_con_energia(datos: Sequence[Sequence[Any]], cols: Mapping[str, int]) -> int:
    """089:RF-113: el último día de una hoja «día, hora» con energía; la plantilla de 31 días trae ceros tras el mes."""
    ultimo = 0
    for f in datos[int(cols.get('_inicio', 0)):]:
        dia, ea = numero(_celda(f, cols['dia'])), numero(_celda(f, cols['ea']))
        if dia is not None and ea:
            ultimo = max(ultimo, int(dia))
    return ultimo


def curvas_de_clientes(path: Path | str, codigos: Iterable[str] | None = None, *, mes: str | None = None,
                       alias=ALIAS, formatos: Mapping[str, Mapping[str, int]] | None = None,
                       ) -> tuple[dict[str, list[tuple[datetime, float, float | None]]], list[str]]:
    """La curva ``(fecha, kW = EA × 4, kVAR = ERI × 4)`` de cada cliente libre (046:RF-11).

    Es la misma hoja de 15 minutos que da su POT en ``registros_de_maxima`` (004:RF-66). Un
    registro sin EA o sin fecha no entra en la curva, y se cuenta en el aviso: dibujarlo como
    cero parecería un corte de suministro. El libro de mayo de 2026 no trae «maestro_lib», pero
    cada hoja dice su SUMINISTRO: entonces el código sale de ella, y si tampoco, se dice.

    Con ``mes`` (``AAAA-MM``), también las hojas «día, hora» de los libros de enero a abril (089:RF-14): sin
    él, «día 3» no es una fecha y esas hojas se quedan fuera, como siempre.

    Las columnas se reconocen por sus sinónimos (``alias``, 089:RF-108) y, en las hojas de un cliente sin títulos, por
    su contenido, completado con las reglas confirmadas por la huella de su formato (``formatos``, 089:RF-107, RF-110).
    Cada formato leído así, o no reconocido, se dice una vez por libro (089:RF-109).
    """
    libro = abrir_libro(path)
    nombres = _nombres_de_campos(alias)
    por_formato: dict[str, tuple[dict, list[str]]] = {}
    dias_de_mas: list[tuple[str, int]] = []
    pares, avisos = _hojas_de_maestro(libro, path)
    con_maestro = bool(pares or avisos)
    pedidos = None if codigos is None else {clave_codigo(c) for c in codigos}
    out: dict[str, list[tuple[datetime, float, float | None]]] = {}
    por_contenido: dict[str, str] | None = None
    for codigo, hoja in pares or [('', h) for h in libro.sheet_names if not con_maestro]:
        if codigo and pedidos is not None and clave_codigo(codigo) not in pedidos:
            continue
        if hoja not in libro.sheet_names:
            avisos.append(f'{codigo}: la hoja «{hoja}» del maestro no está en {Path(path).name}.')
            continue
        datos = filas_de_hoja(libro, hoja)
        cab, cols = next(((i, campos) for i, f in enumerate(datos[:FILAS_CABECERA])
                          if {'fecha', 'hora', 'ea'} <= set(campos := _campos_de_fila(f, nombres))), (None, None))
        if cols is None:
            antigua = _columnas_de_hoja(datos, alias) if mes else None
            if mes and (antigua is None or 'dia' not in antigua) and normalizar(hoja) not in _HOJAS_NO_DE_CLIENTE:
                # 089:RF-107: sin títulos, solo en las hojas de un cliente del libro (por su código en la cabecera).
                if por_contenido is None and not con_maestro:
                    por_contenido = _hojas_de_clientes(libro, path, alias)
                propio = codigo or (por_contenido or {}).get(hoja, '')
                if propio:
                    esquema = esquema_por_contenido(datos, formatos)
                    por_formato.setdefault(esquema['huella'], (esquema, []))[1].append(hoja)
                    antigua = esquema['columnas']
            if antigua and 'dia' in antigua:
                if por_contenido is None and not con_maestro:
                    por_contenido = _hojas_de_clientes(libro, path, alias)
                propio = codigo or (por_contenido or {}).get(hoja, '')
                if not propio or (pedidos is not None and clave_codigo(propio) not in pedidos):
                    continue
                ultimo = dias_con_energia(datos, antigua)
                if ultimo > calendar.monthrange(int(mes[:4]), int(mes[5:7]))[1]:
                    dias_de_mas.append((propio, ultimo))
                curva, fuera = _curva_por_dia(datos, antigua, mes)
                if fuera:
                    avisos.append(f'{propio}: {cuenta(fuera, "registro", "registros")} de la hoja «{hoja}» sin fecha o sin EA.')
                curva.sort(key=lambda p: p[0])
                out[propio] = curva
                continue
            if codigo:
                avisos.append(f'{codigo}: la hoja «{hoja}» no tiene FECHA, HORA y EA.')
            continue
        if not codigo:
            propios = {texto_de_celda(f, cols['suministro']) for f in datos[cab + 1:]} - {''} if 'suministro' in cols else set()
            if len(propios) != 1:
                continue
            codigo = propios.pop()
            if pedidos is not None and clave_codigo(codigo) not in pedidos:
                continue
        curva, fuera = [], 0
        for f in datos[cab + 1:]:
            t = _instante_de_hoja(_celda(f, cols['fecha']), _celda(f, cols['hora']))
            ea = numero(_celda(f, cols['ea']))
            if t is None or ea is None:
                fuera += 1
                continue
            eri = numero(_celda(f, cols['eri'])) if 'eri' in cols else None
            curva.append((t, ea * 4.0, None if eri is None else eri * 4.0))
        if fuera:
            avisos.append(f'{codigo}: {cuenta(fuera, "registro", "registros")} de la hoja «{hoja}» sin fecha o sin EA.')
        curva.sort(key=lambda p: p[0])
        out[codigo] = curva
    nombre = Path(path).name
    for esquema, hojas in por_formato.values():
        avisos.append(_aviso_de_formato(nombre, esquema, hojas))
    if dias_de_mas and mes:
        dias = max(d for _c, d in dias_de_mas)
        largo = calendar.monthrange(int(mes[:4]), int(mes[5:7]))[1]
        # 089:RF-113: «0426clientesImportantes» traía los 31 días de marzo con el nombre de abril.
        return {}, [*avisos, f'{nombre}: trae {dias} días con energía y {nombre_de_mes(mes)} tiene {largo}: sus hojas '
                             '«día, hora» no son de ese mes; no se usa. Asígnele su mes en la web.']
    if not con_maestro and not out and pedidos is None and not por_formato:
        avisos.append(f'{nombre}: sin «maestro_lib» ni hojas con SUMINISTRO, FECHA, HORA y EA.')
    return out, avisos


def _hojas_de_clientes(libro: Any, path: Path | str, alias=ALIAS) -> dict[str, str]:
    """Hoja → código de cliente por la cabecera de cada hoja y los códigos de «resumen» (083:RF-14)."""
    resumen = leer_clientes(path, alias)[0] if _hojas_resumen(libro.sheet_names) else []
    claves = {clave_codigo(c.codigo): c.codigo for c in resumen}
    return {h: claves[k] for k, h in _hojas_por_contenido(libro, claves, path).items()}


def _es_registro(fila, cols: Mapping[str, int]) -> bool:
    """039:RF-54: una fila de 15 minutos lleva su día (o su fecha) y su hora con cifras.

    Pisco, 2026-12-07: en los libros .xlsb la fila de los títulos («día, hora») lleva bajo el último grupo «EA, ERI, ERC,
    Pot» los totales del mes y la POT máxima. La POT del cliente coincidía con la de esa fila y su ERI era el del mes:
    SE30045 escribió 498,7 kW con 502 452 kvar y PA217 no convergió."""
    cuando = texto_de_celda(fila, cols['fecha']) if 'fecha' in cols else (
        texto_de_celda(fila, cols['dia']) if 'dia' in cols else '1')
    hora = texto_de_celda(fila, cols['hora']) if 'hora' in cols else '1'
    return any(c.isdigit() for c in cuando) and any(c.isdigit() for c in hora)


def registros_de_maxima(path: Path | str, pot_de: Mapping[str, float | None],
                        instante: datetime | None = None, *, solo_instante: bool = False,
                        ) -> tuple[dict[str, tuple[str, float, float | None] | None], list[str]]:
    """El registro de 15 minutos en que cada cliente dio su POT, con su kVAR (004:RF-66).

    El libro de clientes trae, además del resumen, una hoja de 15 minutos por cliente libre
    («maestro_lib» dice cuál: ``numero_suministro`` → ``nombre_hoja_exportacion``) con
    FECHA, HORA, EA, ERI y POT (kW = EA × 4). El usuario, el 2026-10-28: «ubicar la hoja de
    ese cliente y buscar la fecha en que pasó esa EA, y de esa misma fecha sacar el ERI».
    Devuelve ``{código: (fecha y hora, kVAR = ERI × 4, kW = EA × 4 o None)}`` y los avisos;
    un cliente sin hoja o sin ese registro no está, y sigue con su ERI/EA del mes.

    Con ``instante`` (el de la barra de 60 kV de su alimentador, 022:RF-84), el registro de esa
    fecha y hora, con su kW y su kVAR: tomar la POT de cada cliente, cada una de un día, sumaba
    en NA293 9 261 kW de fijas frente a 7 876 medidos y 4 432 kVAR frente a 483, y Nasca dejó
    de cuadrar (2026-10-28). Sin ``instante``, el registro de su POT, sin kW.

    Con ``solo_instante`` (criterio «coincidente», 039:RF-4), un cliente con hoja pero sin el
    registro de ese instante va con ``None``: tomar el de su POT mezclaba los dos criterios sin
    decirlo. El que no tiene hoja no está, como siempre: con los dos criterios va con su EA/ERI.
    """
    libro = abrir_libro(path)
    pares, avisos = _hojas_de_maestro(libro, path)
    hoja_de = {clave_codigo(codigo): hoja for codigo, hoja in pares}
    # 083:RF-14: solo en los libros sin «maestro_lib»; con él, el que no está no tiene hoja. Buscarlo por
    # contenido le daba al cliente sin hoja la de otro que lleva su número en sus datos (suite, 2026-11-03).
    if not pares and (faltan := [c for c in pot_de if clave_codigo(c) not in hoja_de]):
        hoja_de.update(_hojas_por_contenido(libro, faltan, path))
    out: dict[str, tuple[str, float, float | None] | None] = {}
    for codigo, pot in pot_de.items():
        hoja = hoja_de.get(clave_codigo(codigo))
        if not hoja or pot is None or hoja not in libro.sheet_names:
            continue
        datos = filas_de_hoja(libro, hoja)
        cols = _columnas_de_hoja(datos)
        if cols is None:
            avisos.append(f'{codigo}: la hoja «{hoja}» no tiene FECHA, HORA, ERI y POT.')
            continue
        fila = None
        if instante is not None:
            buscado = (instante.strftime('%d/%m/%Y'), instante.strftime('%H:%M'))
            if 'fecha' in cols:
                fila = next((f for f in datos if (texto_de_celda(f, cols['fecha']), texto_de_celda(f, cols['hora'])[:5]) == buscado),
                            None)
            else:                                                     # 083:RF-14: el día del mes del libro
                fila = next((f for f in datos if numero(_celda(f, cols['dia'])) == instante.day
                             and texto_de_celda(f, cols['hora'])[:5] == buscado[1]), None)
            if fila is None and solo_instante:
                out[codigo] = None
                continue
            if fila is None:
                # 004:RF-67, «sin ese registro, RF-66»: el ERI de la fecha y hora de su EA
                # máxima, no el cociente del mes; antes saltaba directo al ERI/EA del mes.
                avisos.append(f'{codigo}: el registro del {instante} no está en la hoja «{hoja}»; '
                              'su kVAR con el ERI del registro de su POT.')
        en_el_instante = fila is not None
        if fila is None:
            tol = max(1e-6, 1e-4 * abs(pot))
            fila = next((f for f in datos if _es_registro(f, cols) and numero(_celda(f, cols['pot'])) is not None
                         and abs(numero(_celda(f, cols['pot'])) - pot) <= tol), None)
        eri = numero(_celda(fila, cols['eri'])) if fila is not None else None
        if fila is None or eri is None:
            avisos.append(f'{codigo}: su POT {pot:g} kW no está en la hoja «{hoja}»; '
                          'su kVAR con el ERI/EA del mes.')
            continue
        ea = numero(_celda(fila, cols['ea'])) if 'ea' in cols else None
        kw = ea * 4.0 if en_el_instante and ea is not None else None
        q = eri * 4.0
        if en_el_instante and kw is not None:
            # 039:RF-37: la misma ventana que la máxima de su cabecera (la hora que termina en el instante, 004:RF-112).
            # En Ica (julio de 2026) la cabecera daba 3 295 kW, la media de su hora, y la fija 3 019 kW, un solo
            # registro de 15 minutos, cuando la media del cliente en esa hora era 3 389 kW.
            ventana = _ventana_de_la_hoja(datos, cols, instante)
            if ventana is not None:
                kw, q = ventana
        cuando = texto_de_celda(fila, cols['fecha']) if 'fecha' in cols else (
            instante.strftime('%d/%m/%Y') if en_el_instante else f"día {texto_de_celda(fila, cols['dia'])}")
        out[codigo] = (f"{cuando} {texto_de_celda(fila, cols['hora'])}".strip(), q, kw)
    return out, avisos


#: 039:RF-37: el registro de las hojas de 15 minutos de los clientes (kW = EA × 4).
INTERVALO_HOJA_CLIENTE = timedelta(minutes=15)


def _ventana_de_la_hoja(datos: Sequence[Sequence[Any]], cols: Mapping[str, int],
                        instante: datetime) -> tuple[float, float] | None:
    """La P y la Q medias (kW, kVAR) de la hora que termina en ``instante`` en la hoja de un cliente, o ``None`` si
    falta algún registro de la ventana (039:RF-37): un hueco no es una hora, como en la cabecera (004:RF-112)."""
    n = registros_por_ventana(INTERVALO_HOJA_CLIENTE)
    fechas = [instante - k * INTERVALO_HOJA_CLIENTE for k in range(n - 1, -1, -1)]

    def clave(t: datetime) -> tuple:
        if 'fecha' in cols:
            return (t.strftime('%d/%m/%Y'), t.strftime('%H:%M'))
        return (t.day, t.strftime('%H:%M'))

    indice: dict[tuple, Sequence[Any]] = {}
    for f in datos:
        hora = texto_de_celda(f, cols['hora'])[:5]
        k = ((texto_de_celda(f, cols['fecha']), hora) if 'fecha' in cols
             else (int(numero(_celda(f, cols['dia'])) or 0), hora))
        indice.setdefault(k, f)
    filas = [indice.get(clave(t)) for t in fechas]
    if any(f is None for f in filas):
        return None
    eas = [numero(_celda(f, cols['ea'])) for f in filas]
    eris = [numero(_celda(f, cols['eri'])) for f in filas]
    if any(x is None for x in eas + eris):
        return None
    return 4.0 * sum(eas) / n, 4.0 * sum(eris) / n


def _hojas_resumen(nombres: Sequence[str]) -> list[str]:
    """Hojas «resumen» de un libro de clientes: la exacta primero (RF-34)."""
    hojas = [h for h in nombres if normalizar(h) == 'resumen']
    return hojas + [h for h in nombres if 'resumen' in normalizar(h) and h not in hojas]


def es_libro_clientes(path: Path | str, alias=ALIAS) -> bool:
    """Hoja «resumen» con el código del cliente: es de clientes importantes (004:RF-62)."""
    try:
        libro = abrir_libro(path)
        hojas = _hojas_resumen(libro.sheet_names)
        return bool(hojas) and buscar_cabecera(
            filas_de_hoja(libro, hojas[0]), ('cliente_codigo',), alias, ('cliente_codigo',)) is not None
    except (DemandaError, OSError, ValueError):
        return False


#: Los cuatro libros de la demanda medida y cómo se nombran en un aviso (025:RF-25b).
TIPOS_DEMANDA = {'medidores': 'libro de medidores por alimentador',
                 'cabecera': 'medición de cabecera', 'clientes': 'clientes importantes',
                 'suministros': 'libro de suministros'}
_HOJAS_A_MIRAR = 3          # hojas de un libro que se miran para saber de qué es


def tipo_de_libro(path: Path | str, alias=ALIAS) -> str | None:
    """De qué es un libro por su contenido: medidores, cabecera, clientes o suministros.

    Solo la cabecera de sus primeras hojas (``nrows``): un libro de cabecera de 400 MB no
    se lee entero para saber qué es. ``None`` si no se abre o no es de ninguno.
    """
    try:
        libro = abrir_libro(path)
    except DemandaError:
        return None
    if _hojas_resumen(libro.sheet_names):
        return 'clientes'
    for hoja in libro.sheet_names[:_HOJAS_A_MIRAR]:
        try:
            filas = libro.get_sheet_by_name(hoja).to_python(
                skip_empty_area=False, nrows=FILAS_CABECERA + FILAS_DATOS_MINIMAS)
        except Exception:  # noqa: BLE001 - una hoja ilegible no dice de qué es el libro
            continue
        if buscar_cabecera(filas, ('alimentador', 'medidor'), alias, ('alimentador', 'medidor')):
            return 'medidores'
        hallada = buscar_cabecera(filas, ('suministro_act', 'suministro', 'sed'), alias, ('sed',))
        if hallada and {'suministro_act', 'suministro'} & set(hallada[1]):
            return 'suministros'
        for fila in filas[:FILAS_CABECERA]:
            if 'kw' in columnas(fila, MAGNITUDES, alias) and any(
                    normalizar(c) in alias['fecha'] for c in fila):
                return 'cabecera'
    return None


def clasificar_carpeta_demanda(carpeta: Path | str, alias=ALIAS) -> tuple[dict[str, Path], list[str]]:
    """Qué es cada carpeta (o libro suelto) de la carpeta de demanda, por su contenido
    (025:RF-25b, RF-25c).

    Cada empresa, y el mismo usuario, organiza las carpetas a su manera: en una distribuidora real
    son «1.-medidoralimentador», «2.-medicioncabecera»…, y nada en el código puede contar
    con esos nombres. De cada carpeta se mira un libro de cada año (o el primero). El de
    medidores es un libro; los demás, su carpeta, con sus años. Un tipo en dos sitios, o en
    ninguno, no se elige: se dice.
    """
    from .libros_por_anio import arbol_de_libros, es_libro

    raiz = Path(carpeta)
    if not raiz.is_dir():
        raise DemandaError(f'No existe la carpeta de demanda: {raiz}')
    halladas: dict[str, list[Path]] = {}
    for hijo in sorted(raiz.iterdir(), key=lambda p: (p.name.casefold(), p.name)):
        if hijo.is_dir():
            libros = arbol_de_libros(hijo)
            muestra = list({x.anio: x for x in reversed(libros)}.values()) or libros[:1]
            tipos = {t for t in (tipo_de_libro(x.ruta, alias) for x in muestra) if t}
            if len(tipos) != 1:
                continue
            tipo = tipos.pop()
            destino = hijo
            if tipo == 'medidores':
                # El de medidores es uno: el más reciente si la carpeta trae varios.
                destino = max((x.ruta for x in libros), key=lambda p: p.stat().st_mtime_ns)
        elif es_libro(hijo):
            tipo, destino = tipo_de_libro(hijo, alias), hijo
            if tipo is None:
                continue
        else:
            continue
        halladas.setdefault(tipo, []).append(destino)
    out, avisos = {}, []
    for tipo, nombre in TIPOS_DEMANDA.items():
        sitios = halladas.get(tipo, [])
        if len(sitios) == 1:
            out[tipo] = sitios[0]
        elif sitios:
            avisos.append(f'{nombre} ({tipo}) en varias carpetas: '
                          + ', '.join(p.relative_to(raiz).parts[0] for p in sitios)
                          + '; indique cuál por opción.')
        else:
            avisos.append(f'Ninguna carpeta trae {nombre} ({tipo}).')
    return out, avisos


def leer_clientes(path: Path | str, alias=ALIAS) -> tuple[list[ClienteImportante], list[str]]:
    """Hoja resumen de clientes importantes, en cualquiera de sus dos formatos (RF-34)."""
    libro = abrir_libro(path)
    hojas = _hojas_resumen(libro.sheet_names)
    if not hojas:
        raise DemandaError(f'{Path(path).name}: no tiene hoja «resumen».')
    filas = filas_de_hoja(libro, hojas[0])
    hallada = buscar_cabecera(filas, ('cliente_codigo', 'ea', 'eri', 'pot', 'cliente_nombre'), alias,
                               ('cliente_codigo',))
    if hallada is None:
        raise DemandaError(f'{Path(path).name} › {hojas[0]}: sin columna «Nis» ni «Suministro».')
    i, cols = hallada
    faltan = [c.upper() for c in ('ea', 'eri', 'pot') if c not in cols]
    avisos = [f'{Path(path).name} › {hojas[0]}: sin columna de {", ".join(faltan)}.'] if faltan else []
    vistos: dict[str, int] = {}
    out: list[ClienteImportante] = []
    for n, fila in enumerate(filas[i + 1:], start=i + 2):
        codigo = texto_de_celda(fila, cols['cliente_codigo'])
        if not codigo:
            continue
        clave = clave_codigo(codigo)
        if clave in vistos:
            avisos.append(f'{codigo}: repetido en la fila {n} (se usa la fila {vistos[clave]}).')
            continue
        vistos[clave] = n
        out.append(ClienteImportante(
            codigo=codigo, fila=n, ea=numero(_celda(fila, cols.get('ea'))),
            eri=numero(_celda(fila, cols.get('eri'))), pot=numero(_celda(fila, cols.get('pot'))),
            nombre=texto_de_celda(fila, cols.get('cliente_nombre')) if 'cliente_nombre' in cols else '',
        ))
    return out, avisos


MOTIVO_SIN_SUMINISTRO = 'no está en el libro de suministros (ni como actual ni como anterior)'
#: Hojas leídas: de cada libro, las celdas de su cabecera. Un plan cruza por alimentador (091:RF-13). La clave es
#: la del libro de 042:RF-96 (ruta, tamaño y fecha): un libro cambiado se vuelve a leer.
_INDICES_DE_HOJAS: dict[tuple[str, int, int], tuple[dict[str, tuple[str, ...]], dict[str, str]]] = {}
_FILAS_DE_CABECERA = 6
_LIBROS_EN_MEMORIA = 8


def _celda_de_cabecera(celda: Any) -> str:
    texto = str(celda).strip()
    return texto[:-2] if texto.endswith('.0') else texto


def _indice_de_hojas(path: Path | str) -> tuple[dict[str, tuple[str, ...]], dict[str, str]]:
    """Las celdas de la cabecera de cada hoja de cliente y, si lo hay, el índice de «maestro_lib»."""
    p = Path(path)
    dato = p.stat()
    clave = (str(p.resolve()), dato.st_size, dato.st_mtime_ns)
    if clave not in _INDICES_DE_HOJAS:
        libro = abrir_libro(p)
        hojas = {}
        for hoja in libro.sheet_names:
            if normalizar(hoja) in _HOJAS_NO_DE_CLIENTE:
                continue
            filas = libro.get_sheet_by_name(hoja).to_python(nrows=_FILAS_DE_CABECERA, skip_empty_area=False)
            hojas[hoja] = tuple(t for f in filas for t in map(_celda_de_cabecera, f) if t)
        pares, _ = _hojas_de_maestro(libro, p)
        if len(_INDICES_DE_HOJAS) >= _LIBROS_EN_MEMORIA:
            _INDICES_DE_HOJAS.clear()
        _INDICES_DE_HOJAS[clave] = (hojas, {clave_codigo(c): h for c, h in pares})
    return _INDICES_DE_HOJAS[clave]


def cabeceras_de_hojas(path: Path | str) -> dict[str, tuple[str, ...]]:
    """091:RF-13: la cabecera de cada hoja de cliente, leída una vez mientras el libro no cambie."""
    return _indice_de_hojas(path)[0]


def completar_desde_hojas(aparte: Sequence[ClienteImportante], path: Path | str,
                          seds: Mapping[str, Iterable[str]],
                          ) -> tuple[list[ClienteImportante], list[ClienteImportante]]:
    """091:RF-9 a RF-12: la SED de quien no está en el libro de suministros, por lo que dice su hoja.

    El libro de suministros es de una fecha y el de clientes, de otra: 65 clientes de febrero de 2026 no estaban en el
    de septiembre y su SED se escalaba. Cada hoja nombra su SED; se reconoce por igualdad con las de la red cargada,
    sin posición ni patrón, para que valga en cualquier empresa (P13). Sin red no hay con qué comparar.
    """
    candidatos = [c for c in aparte if c.motivo == MOTIVO_SIN_SUMINISTRO]
    if not seds or not candidatos:
        return [], list(aparte)
    hojas, maestro = _indice_de_hojas(path)
    conocidas = {str(s).strip().casefold(): s for s in seds}
    hoja_de: dict[str, str] = dict(maestro)
    if not maestro:                     # 083:RF-14: con «maestro_lib», el que no está no tiene hoja
        for hoja, celdas in hojas.items():
            for celda in celdas:
                hoja_de.setdefault(clave_codigo(celda), hoja)
    cruzados, resto = [], [c for c in aparte if c.motivo != MOTIVO_SIN_SUMINISTRO]
    for c in candidatos:
        hoja = hoja_de.get(clave_codigo(c.codigo))
        if hoja is None:
            c.motivo = f'{MOTIVO_SIN_SUMINISTRO}, y no tiene hoja en el libro de clientes'
            resto.append(c)
            continue
        nombradas = sorted({conocidas[t.casefold()] for t in hojas.get(hoja, ()) if t.casefold() in conocidas})
        if len(nombradas) != 1:
            c.motivo = (f'{MOTIVO_SIN_SUMINISTRO}, y su hoja «{hoja}» ' + (
                f'nombra varias SED de la red ({", ".join(nombradas)}): no se elige una'
                if nombradas else 'no nombra ninguna SED de la red cargada'))
            resto.append(c)
            continue
        c.sed = nombradas[0]
        duenos = sorted(seds[c.sed])
        c.radial = duenos[0] if len(duenos) == 1 else ''
        c.cruzado_por, c.motivo = 'hoja', ''
        c.nota_asignacion = (f'{c.sed}: de la hoja «{hoja}» del libro de clientes; '
                             'el cliente no está en el libro de suministros.')
        cruzados.append(c)
    return cruzados, resto


def cruzar(clientes: Sequence[ClienteImportante], suministros: Sequence[Suministro],
           ) -> tuple[list[ClienteImportante], list[ClienteImportante]]:
    """Cada cliente con su suministro: por el código actual y, si no, por el anterior (RF-35).

    En los libros de enero a abril el ``Nis`` casa con ``Suministro`` y no con
    ``Suministro Act``; en los de mayo a julio, al revés: el libro de suministros es la
    tabla de renumeración. Se dice por cuál cruzó cada uno.
    """
    por_actual: dict[str, Suministro] = {}
    por_anterior: dict[str, Suministro] = {}
    for s in suministros:
        if s.actual:
            por_actual.setdefault(clave_codigo(s.actual), s)
        if s.anterior:
            por_anterior.setdefault(clave_codigo(s.anterior), s)
    cruzados, aparte = [], []
    for c in clientes:
        clave = clave_codigo(c.codigo)
        s, via = por_actual.get(clave), 'actual'
        if s is None:
            s, via = por_anterior.get(clave), 'anterior'
        if s is None:
            c.motivo = MOTIVO_SIN_SUMINISTRO
            aparte.append(c)
            continue
        c.cruzado_por, c.suministro_actual, c.suministro_anterior = via, s.actual, s.anterior
        c.sed, c.radial = s.sed, s.radial
        c.radial_libro = s.radial
        c.nota_asignacion = s.nota_asignacion
        # 004:RF-71: la tabla cruzada de PA297 salía con «—» en «Cliente» (2026-11-12): los libros mensuales casi nunca
        # traen el nombre y el de suministros sí («nombre_cliente»). El del libro mensual, si lo trae, manda.
        if not c.nombre and s.nombre:
            c.nombre = s.nombre
        if not s.sed:
            c.motivo = f'cruza por el código {via} pero el suministro no tiene SED'
            aparte.append(c)
        else:
            cruzados.append(c)
    return cruzados, aparte


def reconciliar_radiales(clientes: Sequence[ClienteImportante],
                         propietarios: Mapping[str, Iterable[str]] | None,
                         set_de: Callable[[str], str | None] | None = None,
                         ) -> tuple[list[ClienteImportante], list[ClienteImportante]]:
    """038:RF-1 a RF-4: pertenencia exacta antes del filtro, sin agrupar sufijos.

    Un radial comercial desactualizado hacía desaparecer fijas del plan correcto.
    No se elige entre dos propietarios ni se inventa uno cuando falta la SED.

    038:RF-9 (usuario, 2026-12-03): la SED de cada fija se busca en su alimentador, en los de su SET y en todo el sistema
    («puede que haya pasado esa SED a otro alimentador»); si está en otro, se calibra allí y se dice dónde; si no está en
    ninguno de la red cargada, se avisa para actualizar los alimentadores o dar las coordenadas de la SED e insertarla.
    Nada se bloquea. ``set_de`` da la SET de un alimentador (de la estructura de la empresa).
    """
    indice: dict[str, set[str]] = {}
    for sed, owners in (propietarios or {}).items():
        indice.setdefault(str(sed).strip().casefold(), set()).update(owners)
    buenos, ambiguos = [], []
    for original in clientes:
        c = replace(original, radial_libro=original.radial_libro or original.radial)
        owners = sorted(indice.get(c.sed.strip().casefold(), set()))
        c.radiales_fuente = owners
        if len(owners) > 1:
            c.motivo = (f'ASIGNACION_SED_AMBIGUA: {c.sed} pertenece a '
                        f'{", ".join(owners)} en la fuente cargada; revise la pertenencia.')
            ambiguos.append(c)
            continue
        if owners:
            c.radial_fuente = owners[0]
            c.ubicacion_sed = 'propio'
            if clave_codigo(c.radial) != clave_codigo(c.radial_fuente):
                set_libro = set_de(c.radial) if set_de and c.radial else None
                set_red = set_de(c.radial_fuente) if set_de else None
                c.ubicacion_sed = 'misma_set' if set_libro and set_libro == set_red else 'otra_set'
                donde = (f' (otro alimentador de su SET {set_red})' if c.ubicacion_sed == 'misma_set' else
                         f' (de la SET {set_red})' if set_red else '')
                nota = (f'{c.sed}: el libro indica {c.radial or "sin radial"}; '
                        f'se usa {c.radial_fuente}{donde} según la fuente de red cargada.')
                c.nota_asignacion = ' '.join(filter(None, (c.nota_asignacion, nota)))
            c.radial = c.radial_fuente
        elif c.sed.strip() and propietarios:
            c.ubicacion_sed = 'no_en_red'
            nota = (f'{c.sed}: no está en {c.radial or "su alimentador"}, ni en los demás de su SET, ni en ningún '
                    'alimentador de la red cargada; actualice los alimentadores o dé las coordenadas UTM de la SED para '
                    'insertarla en su alimentador. Hasta entonces su fija no entra en la calibración.')
            c.nota_asignacion = ' '.join(filter(None, (c.nota_asignacion, nota)))
        buenos.append(c)
    return buenos, ambiguos


def del_alimentador(cruzados: Sequence[ClienteImportante], aparte: Sequence[ClienteImportante],
                    alimentadores: Iterable[str], *, corto: Callable[[str], str],
                    ) -> tuple[list[ClienteImportante], list[ClienteImportante], int]:
    """Solo los clientes cuyo suministro cuelga de esos alimentadores, por su radial (RF-43).

    El operador cruza los clientes para repartir la máxima de un alimentador: los 257
    cruzados de toda la empresa le sobran. De los no cruzados quedan los que cruzan sin
    SED pero con ese radial, y los que no están en el libro de suministros, porque de
    esos no se sabe el alimentador y podrían ser suyos. Devuelve también cuántos
    cruzados quedaron fuera por ser de otro alimentador.
    """
    claves = {clave_codigo(a) for a in alimentadores if str(a).strip()}
    # ``corto`` lo da quien llama: la medición no depende de los nombres de la red (002:RF-4).
    suyo = [c for c in cruzados if clave_codigo(c.radial) in claves]
    otros = [c for c in aparte if not c.cruzado_por or clave_codigo(c.radial) in claves
             or any(clave_codigo(corto(f)) in claves for f in c.radiales_fuente)]
    return suyo, otros, len(cruzados) - len(suyo)


# =========================================================================== salida
CABECERA_COLUMNAS = (
    ('alimentador', 'Alimentador'), ('medidor', 'Medidor'), ('libro', 'Libro'), ('hojas', 'Hojas'),
    ('fecha', 'Fecha y hora del kW máximo'), ('kw', 'kW máximo'), ('kvar', 'kVAR'), ('kva', 'kVA'),
    ('fp', 'FP'), ('kva_calculado', 'kVA calculado'), ('fp_calculado', 'FP calculado'),
    ('error', 'Error'), ('avisos', 'Avisos'),
    # 021:RF-77, al final: las de siempre no cambian de letra.
    ('tension_kv', 'V (kV)'), ('tension_pu', 'V (pu)'), ('tension_nominal_kv', 'V nominal (kV)'),
    ('tension_columna', 'Columna de la tensión'), ('tension_aviso', 'Aviso de la tensión'),
)
CLIENTE_COLUMNAS = (
    ('codigo', 'Nis / Suministro'), ('nombre', 'Cliente'), ('cruzado_por', 'Cruzado por'),
    ('suministro_actual', 'Suministro Act'), ('suministro_anterior', 'Suministro'),
    ('sed', 'SED'), ('radial', 'Radial'), ('ea', 'EA'), ('eri', 'ERI'), ('pot', 'Pot'),
    ('motivo', 'Motivo'),
    # 004:RF-66, al final: las columnas de siempre no cambian de letra en el Excel.
    ('fecha_registro', 'Registro de su Pot'), ('q_registro_kvar', 'kVAR en él'),
    ('radial_libro', 'Radial del libro'), ('radial_fuente', 'Radial de la fuente'),
    ('nota_asignacion', 'Nota de asignación'),
)


def escribir_excel(destino: Path | str, *, cabecera: Sequence[dict] = (),
                   clientes: Sequence[dict] = (), no_cruzados: Sequence[dict] = ()) -> Path:
    """Libro con la máxima de cabecera, los clientes cruzados y los no cruzados (RF-38)."""
    from openpyxl import Workbook

    def valor(v: Any) -> Any:
        if isinstance(v, (list, tuple)):
            return '; '.join(map(str, v))
        if isinstance(v, bool):
            return 'sí' if v else ''
        return v

    wb = Workbook()
    wb.remove(wb.active)
    for titulo, filas, cols in (('Cabecera', cabecera, CABECERA_COLUMNAS),
                                ('Clientes', clientes, CLIENTE_COLUMNAS),
                                ('No cruzados', no_cruzados, CLIENTE_COLUMNAS)):
        hoja = wb.create_sheet(titulo)
        hoja.append([t for _k, t in cols])
        for fila in filas:
            hoja.append([valor(fila.get(k)) for k, _t in cols])
    destino = Path(destino)
    destino.parent.mkdir(parents=True, exist_ok=True)
    wb.save(destino)
    return destino


# =========================================================================== barras de SET
@dataclass(frozen=True)
class MedidorBarra:
    """Una fila «Barra» del libro de medidores por alimentador (022:RF-37).

    En una distribuidora real: «Barra», B-PA2T1, 22,9, PA es la barra de 22,9 kV del transformador 1
    de la SET Paracas; «Barra CT», CT_PEDREG, 10, PE, la central en la barra de 10 kV de
    Pedregal (RF-44).
    """

    medidor: str
    kv: float | None
    siglas: str
    central: bool
    fila: int
    alimentador: str = ''           # «Barra/CHI291»: la barra suelta de ese alimentador
    rotulo: str = ''                # lo que dice la columna: «Barra60KV_T1», «Barra CT10KV»


def _es_central(tipo: str) -> bool:
    """«Barra CT10KV», «CT_Barra10KV», «Barra CT», «CTBarra»: la barra de una central (RF-44).
    Antes solo valía «ct» como palabra suelta o al principio, y CT_PEDREG del libro real
    («Barra CT10KV») se sumaba como un transformador más de Pedregal (2026-10-27)."""
    return re.search(r'(?:^|\s)ct', tipo) is not None


def _partir_medidores_de_barra(celda: str) -> list[str]:
    """Una celda con varios medidores de barra: los de siempre (``partir_medidores``) y los
    pegados con «Y» entre un número y el siguiente: B1T1_V18YB1T1_V19YB1T1_V8, la barra
    de 10 kV del T1 de Ica Norte, son tres medidores (libro real, 2026-10-27)."""
    return [p for parte in partir_medidores(celda) for p in re.split(r'(?<=\d)Y(?=[A-Z])', parte) if p]


def leer_medidores_de_barra(path: Path | str, alias=ALIAS) -> list[MedidorBarra]:
    """Las filas de barra del libro: las que en «código alimentador» dicen «Barra»."""
    libro = abrir_libro(path)
    for hoja in libro.sheet_names:
        filas = filas_de_hoja(libro, hoja)
        hallada = buscar_cabecera(filas, ('alimentador', 'medidor', 'nivel', 'siglas'), alias,
                                   ('alimentador', 'medidor'))
        if hallada is None:
            continue
        i, cols = hallada
        out = []
        for n, fila in enumerate(filas[i + 1:], start=i + 2):
            crudo = texto_de_celda(fila, cols['alimentador'])
            tipo = normalizar(crudo.split('/')[0])
            med = ' '.join(texto_de_celda(fila, cols['medidor']).split())
            if 'barra' not in tipo or not med:
                continue
            for parte in _partir_medidores_de_barra(med):
                # 022:RF-44: un medidor que empieza por CT es de una central térmica
                # (CT_PEDREG, CT_LUREN, CT_BH4 NA), diga lo que diga su rótulo.
                out.append(MedidorBarra(parte, numero(_celda(fila, cols.get('nivel'))),
                                        ' '.join(texto_de_celda(fila, cols.get('siglas')).split()).upper(),
                                        _es_central(tipo) or parte.upper().startswith('CT'), n,
                                        crudo.split('/', 1)[1].strip().upper() if '/' in crudo else '',
                                        crudo))
        return out
    return []


@dataclass(frozen=True)
class MedidorLinea:
    """Una línea LT de 60 kV del libro de medidores: llegada a las barras o salida (028:RF-33)."""

    medidor: str
    kv: float | None
    set_texto: str
    sentido: str                    # «L» llegada, «S» salida


_SENTIDO_LT = re.compile(r'[_\-\s]([LS])$')


def leer_medidores_de_linea(path: Path | str, alias=ALIAS) -> list[MedidorLinea]:
    """Las filas de LT del libro: de subtransmisión, que no son barra ni central, con su sentido (028:RF-33).

    Las de barra las lee :func:`leer_medidores_de_barra`, que descartaba estas: en Pisco (2026-11-03) la SET Independencia no
    tiene medidor de barra de 60 kV, sino L-6605 y L-6606, y no contaba en el instante del sistema.
    """
    libro = abrir_libro(path)
    for hoja in libro.sheet_names:
        filas = filas_de_hoja(libro, hoja)
        hallada = buscar_cabecera(filas, ('alimentador', 'medidor', 'nivel', 'siglas'), alias,
                                   ('alimentador', 'medidor'))
        if hallada is None:
            continue
        i, cols = hallada
        out: list[MedidorLinea] = []
        for fila in filas[i + 1:]:
            codigo = ' '.join(texto_de_celda(fila, cols['alimentador']).split()).upper()
            med = ' '.join(texto_de_celda(fila, cols['medidor']).split())
            kv = numero(_celda(fila, cols.get('nivel')))
            if not med or 'BARRA' in codigo or med.upper().startswith('CT') or kv is None:
                continue
            if not KV_MAX_MEDIA < kv <= KV_MAX_SUBTRANSMISION:
                continue
            texto = ' '.join(texto_de_celda(fila, cols.get('siglas')).split()).upper()
            m = _SENTIDO_LT.search(codigo) or _SENTIDO_LT.search(texto)
            if m:
                out.append(MedidorLinea(med, kv, _SENTIDO_LT.sub('', texto), m.group(1)))
        return out
    return []


def transformador_de(medidor: str, rotulo: str = '') -> str:
    """El transformador de la SET que mide un medidor de barra (022:RF-87): «T1», «T2» o
    «T3». Lo dice el rótulo («Barra60KV_T2») o el nombre del medidor (B-PA6T2, CAB1T2,
    TA6TR2: la última «T» o «TR» con su número). Vacío si no se sabe."""
    for texto in (rotulo, medidor):
        m = re.search(r'T(?:R)?\s*(\d)\s*$', ' '.join(str(texto or '').split()).upper())
        if m:
            return f'T{m.group(1)}'
    return ''


def _kv_del_rotulo(rotulo: str) -> float | None:
    """La tensión que dice el rótulo de la fila: «Barra22,9KV_T2» → 22,9; sin ella, ``None``."""
    m = re.search(r'(\d+(?:[.,]\d+)?)\s*kv', rotulo, re.I)
    return float(m.group(1).replace(',', '.')) if m else None


def maxima_de_barra(curvas: Sequence[Sequence[tuple[datetime, float, float | None]]],
                    periodo: str | None = None) -> dict[str, Any] | None:
    """La máxima de la suma, registro a registro, de los medidores de una barra (022:RF-39).

    Solo cuentan las fechas que tienen todos (los dos transformadores de Pueblo Nuevo
    suman a la vez); con ``periodo``, las de ese mes (013:RF-11).
    """
    por_fecha: list[dict[datetime, tuple[float, float | None]]] = [
        {f: (kw, kvar) for f, kw, kvar in c if f is not None and kw is not None} for c in curvas]
    if not por_fecha:
        return None
    comunes = set(por_fecha[0]).intersection(*por_fecha[1:])
    if periodo:
        comunes = {f for f in comunes if en_periodo(f, periodo)}
    if not comunes:
        return None
    todas = set(por_fecha[0]).intersection(*por_fecha[1:])
    suma = {f: (sum(d[f][0] for d in por_fecha),
                sum((d[f][1] or 0.0) for d in por_fecha)) for f in todas}
    # 004:RF-112: la mayor hora seguida de la barra, con su media; sin ninguna completa, el mayor registro.
    kw_de = {f: v[0] for f, v in suma.items()}
    intervalo = intervalo_de_registro(kw_de)
    fecha, kw, sostenida = mayor_sostenida(kw_de, periodo, intervalo)  # type: ignore[misc]
    ventana = (ventana_que_termina(kw_de, fecha, intervalo, registros_por_ventana(intervalo) if sostenida else 1)
               or [fecha])
    return {'fecha': fecha, 'kw': kw, 'kvar': sum(suma[f][1] for f in ventana) / len(ventana),
            'registros': len(comunes)}


#: Por encima de esta tensión un medidor de barra es de alta (60 kV, 220 kV) (022:RF-43).
KV_MAX_MEDIA = 35.0
#: Hasta esta tensión, la alta es la barra de 60 kV de la SET, que fija el instante de todos
#: sus alimentadores (022:RF-84); por encima (220 kV) no se usa: es la red de transmisión.
KV_MAX_SUBTRANSMISION = 72.5


@dataclass
class BarraMedida:
    """Una barra de SET (o suelta) con sus medidores y sus alimentadores (022:RF-38)."""

    clave: str                      # «SET 72 22,9 kV», «Suelta CHN 10 kV»…
    set_codigo: str
    kv: float
    medidores: list[str] = field(default_factory=list)
    centrales: list[str] = field(default_factory=list)
    alimentadores: list[str] = field(default_factory=list)
    suelta: bool = False
    alta: bool = False              # 022:RF-84: la barra de 60 kV de la SET
    de_alta: str = ''
    """La barra de 60 kV que da el instante a esta de media (022:RF-84): su valor y sus
    alimentadores, en la fecha y hora de la máxima de la de 60 kV, no en la suya."""
    transformadores: dict[str, str] = field(default_factory=dict)
    """El transformador de la SET de cada medidor (022:RF-87): una SET tiene 1, 2 o 3, y la
    barra suma los de todos, registro a registro."""


def centrales_en_su_set(estructura, medidores: Sequence[MedidorBarra], alimentadores: Sequence[str],
                        centrales_set: Mapping[str, str] | None = None,
                        centrales_en_tramo: Mapping[str, str] | None = None,
                        ) -> tuple[list[MedidorBarra], list[str]]:
    """086:RF-122 (amplía 022:RF-88): cada central (CT…) en la SET que dice el operador y solo las que entran.

    ``centrales_set`` es {medidor: código de SET} de la estructura; una SET que no está en ella no cambia nada. Una
    central cuya SET (la elegida o la del libro) no tiene ninguno de los alimentadores analizados no entra en la
    máxima por barra, y se dice por qué; la que está en el tramo de un alimentador se mide con él (RF-88) y no se toca.
    """
    from dataclasses import replace

    elegida = {clave_codigo(k): v for k, v in (centrales_set or {}).items() if v}
    en_tramo = {clave_codigo(k) for k, v in (centrales_en_tramo or {}).items() if v}
    pedidas = {st.codigo for f in alimentadores if (st := estructura.set_de(f)) is not None}
    salida: list[MedidorBarra] = []
    avisos: list[str] = []
    for m in medidores:
        if not m.central or clave_codigo(m.medidor) in en_tramo:
            salida.append(m)
            continue
        st = estructura.sets.get(elegida.get(clave_codigo(m.medidor), ''))
        if st is not None:
            m = replace(m, siglas=st.codigo)
        else:
            st = (estructura.set_de_texto(m.siglas) if m.siglas else None) or estructura.set_de_medidor(m.medidor)
        if st is None or (pedidas and st.codigo not in pedidas):
            donde = st.rotulo if st is not None else 'sin SET en la estructura'
            avisos.append(f'{m.medidor}: su SET ({donde}) no tiene ninguno de los alimentadores analizados; no entra.')
            continue
        salida.append(m)
    return salida, avisos


def barras_de_calibracion(estructura, medidores: Sequence[MedidorBarra],
                          alimentadores: Sequence[str],
                          kv_de: dict[str, float],
                          centrales_en_tramo: Mapping[str, str] | None = None,
                          ) -> tuple[list[BarraMedida], list[str]]:
    """Las barras con medidor y los alimentadores marcados de cada una (022:RF-38, RF-42 a RF-46).

    Un medidor de barra va a la barra de su SET (por sus siglas, código o nombre, RF-85) y
    de su nivel; uno de 220 kV no se usa (RF-43). Unas siglas sin SET en media son una barra
    suelta propia, de los alimentadores con ese prefijo, y «Barra/CHI291», la de ese
    alimentador (RF-45). Cada alimentador marcado va a la barra de su SET y su tensión; si
    su tensión no se sabe y su SET tiene una sola barra con medidor, a esa.

    Con barra de 60 kV en la SET (RF-84), sus barras de 22,9 y 10 kV llevan ``de_alta``: se
    leen y calibran en el instante de la máxima de la de 60 kV; los alimentadores de la SET
    sin barra de media con medidor van a la de 60 kV, con el mismo instante. Sin ninguna
    barra con medidor, se calibran con su propia máxima (RF-42).
    """
    barras: dict[str, BarraMedida] = {}
    avisos: list[str] = []
    set_de_medidor: dict[str, str] = {}
    en_tramo = {clave_codigo(k): v for k, v in (centrales_en_tramo or {}).items() if v}
    pedidas = {st.codigo for f in alimentadores if (st := estructura.set_de(f)) is not None}
    del_libro: list[tuple[str, set[str]]] = []

    def avisar(texto: str, *sets: str) -> None:
        del_libro.append((texto, {s for s in sets if s}))
    for m in medidores:
        if m.central and clave_codigo(m.medidor) in en_tramo:
            # RF-88: la central conectada en un tramo de media de su alimentador (CT_BH4 NA
            # en la troncal de 22,9 kV de NA295) no va a la barra de la SET: se mide con su
            # alimentador, en su mismo instante (021:RF-28).
            avisos.append(f'{m.medidor}: central en el tramo de {en_tramo[clave_codigo(m.medidor)]}'
                          f' ({m.kv:g} kV), no en la barra; se mide con su alimentador.'
                          if m.kv is not None else
                          f'{m.medidor}: central en el tramo de {en_tramo[clave_codigo(m.medidor)]}.')
            continue
        if m.kv is None or m.kv > KV_MAX_SUBTRANSMISION:
            continue
        st = estructura.set_de_texto(m.siglas) if m.siglas else None
        if st is None and not m.alimentador:
            # RF-85: sin SET en su columna (TMB6T2, B-PU6T1), la del nombre del medidor.
            st = estructura.set_de_medidor(m.medidor)
            if st is not None:
                avisar(f'{m.medidor}: su columna SET '
                       + (f'«{m.siglas}» no es de la estructura' if m.siglas else 'está vacía')
                       + f'; por su nombre, {st.rotulo}.', st.codigo)
        kv_rotulo = _kv_del_rotulo(m.rotulo)
        if kv_rotulo is not None and abs(kv_rotulo - m.kv) > 0.05 * m.kv:
            avisar(f'{m.medidor}: «{m.rotulo}» dice {kv_rotulo:g} kV y su nivel {m.kv:g} kV; '
                   'vale el nivel.', st.codigo if st else '')
        if st is not None:
            antes = set_de_medidor.setdefault(m.medidor, st.codigo)
            if antes != st.codigo:
                avisar(f'{m.medidor}: en dos SET del libro, {antes} y {st.codigo}; '
                       'revise el libro.', antes, st.codigo)
        if m.kv > KV_MAX_MEDIA:
            # RF-84: la barra de 60 kV de la SET; sin SET no se usa, ni suelta (RF-86).
            if st is None or m.central:
                avisos.append(f'{m.medidor}: medidor de {m.kv:g} kV '
                              + ('de una central' if st is not None else
                                 f'cuya SET «{m.siglas or "(vacía)"}» no está en la estructura')
                              + '; no se usa.')
                continue
            clave = f'{st.codigo} {m.kv:g} kV'
            b = barras.setdefault(clave, BarraMedida(clave, st.codigo, float(m.kv), alta=True))
            b.medidores.append(m.medidor)
            b.transformadores[m.medidor] = transformador_de(m.medidor, m.rotulo)
            continue
        if m.alimentador:
            clave, codigo, suelta = f'Suelta {m.alimentador} {m.kv:g} kV', m.alimentador, True
        elif st is not None:
            clave, codigo, suelta = f'{st.codigo} {m.kv:g} kV', st.codigo, False
        else:
            clave, codigo, suelta = f'Suelta {m.siglas} {m.kv:g} kV', m.siglas, True
            avisos.append(f'{m.medidor}: las siglas {m.siglas or "(vacías)"} no son de ninguna SET '
                          'de la estructura; barra suelta propia.')
        b = barras.setdefault(clave, BarraMedida(clave, codigo, float(m.kv), suelta=suelta))
        (b.centrales if m.central else b.medidores).append(m.medidor)
        if not m.central:
            b.transformadores[m.medidor] = transformador_de(m.medidor, m.rotulo)
    alta_de = {b.set_codigo: b for b in barras.values() if b.alta}
    for alta in alta_de.values():
        # RF-87: los transformadores medidos en 60 kV y en media deberían ser los mismos;
        # si no, la suma de una barra deja fuera lo que pasa por el que falta.
        arriba = {t for t in alta.transformadores.values() if t}
        abajo = {t for b in barras.values() if not b.alta and not b.suelta
                 and b.set_codigo == alta.set_codigo for t in b.transformadores.values() if t}
        if arriba and abajo and arriba != abajo:
            avisar(f'{alta.set_codigo}: transformadores medidos en 60 kV '
                   f'{", ".join(sorted(arriba))} y en media {", ".join(sorted(abajo))}.',
                   alta.set_codigo)
    # Los avisos del libro, solo de las SET de los alimentadores pedidos: al calibrar Nasca
    # salían los de Tambo de Mora o Ica (2026-10-27); los que no son de ninguna SET, siempre.
    avisos[:0] = [t for t, sets in del_libro if not sets or not pedidas or sets & pedidas]
    for b in barras.values():
        if not b.alta and not b.suelta and b.set_codigo in alta_de:
            b.de_alta = alta_de[b.set_codigo].clave                         # RF-84
    for f in alimentadores:
        st = estructura.set_de(f)
        alta = alta_de.get(st.codigo) if st is not None else None
        candidatas = []
        if st is not None:
            # Con la de 60 kV, también la de media con solo su central: la central se mide
            # en el instante de la de 60 kV y se pone en su barra (RF-44).
            candidatas = [b for b in barras.values() if not b.suelta and not b.alta
                          and b.set_codigo == st.codigo and (b.medidores or (alta and b.centrales))]
        if not candidatas and alta is None:
            candidatas = [b for b in barras.values() if b.suelta and b.medidores and (
                b.set_codigo == f.upper() or (len(b.set_codigo) < len(f) and f.upper().startswith(b.set_codigo)))]
        kv = kv_de.get(f)
        if kv is not None:
            candidatas = [b for b in candidatas if abs(b.kv - kv) <= 0.05 * kv]
        elif len(candidatas) > 1:
            if alta is None:
                avisos.append(f'{f}: no se sabe su tensión y su SET tiene varias barras con medidor; '
                              'se calibra con su propia máxima.')
                continue
            candidatas = []                                  # RF-84: a la de 60 kV, mismo instante
        if candidatas:
            candidatas[0].alimentadores.append(f)
        elif alta is not None:
            alta.alimentadores.append(f)
    usadas = {b.de_alta for b in barras.values() if b.alimentadores and b.de_alta}
    return [b for b in barras.values() if b.alimentadores or b.clave in usadas], avisos


@dataclass
class BalanceLinea:
    """Una SET sin barra de 60 kV que aporta por el balance de sus LT (028:RF-34)."""

    set_codigo: str
    kv: float
    llegadas: list[str]
    salidas: list[str]
    clientes: list[str]
    alimentadores: list[str]


def balances_de_linea(estructura, lineas: Sequence[MedidorLinea], barras: Sequence[BarraMedida],
                      alimentadores: Sequence[str]) -> tuple[list[BalanceLinea], list[str]]:
    """Las SET de los alimentadores pedidos sin barra de 60 kV y con LT de llegada (028:RF-33, RF-34, RF-35)."""
    con_alta = {b.set_codigo for b in barras if b.alta}
    por_set: dict[str, list[MedidorLinea]] = {}
    for ln in lineas:
        t = re.sub(r'^LT\s*', '', ln.set_texto)
        st = (estructura.set_de_texto(t) or estructura.set_de_texto(re.sub(r'^SET\s*', '', t))) if t else None
        if st is not None:
            por_set.setdefault(st.codigo, []).append(ln)
    de_set: dict[str, list[str]] = {}
    for f in alimentadores:
        st = estructura.set_de(f)
        if st is not None and st.codigo not in con_alta and st.codigo in por_set:
            de_set.setdefault(st.codigo, []).append(f)
    salen: list[BalanceLinea] = []
    for codigo, feeders in sorted(de_set.items()):
        llegadas = list(dict.fromkeys(x.medidor for x in por_set[codigo] if x.sentido == 'L'))
        if llegadas:
            # La misma línea puede venir dos veces, por sus dos extremos: no es una salida de esta SET.
            salidas = list(dict.fromkeys(x.medidor for x in por_set[codigo]
                                         if x.sentido == 'S' and x.medidor not in llegadas))
            salen.append(BalanceLinea(codigo, float(por_set[codigo][0].kv or 0.0), llegadas, salidas,
                                      list(estructura.sets[codigo].clientes_alta), feeders))
    sin_salidas = [b for b in salen if not b.salidas]
    if len(sin_salidas) > 1:
        return ([b for b in salen if b.salidas],
                [f'{", ".join(b.set_codigo for b in sin_salidas)}: sin barra de 60 kV y sin salidas propias; '
                 'el balance de sus LT no se puede repartir y no fijan el instante.'])
    return salen, []


def curva_de_balance(llegadas: Sequence[Curva], restar: Sequence[Curva]) -> list[tuple[datetime, float, None]]:
    """Llegadas menos lo demás, registro a registro; solo en las fechas que tienen todos (028:RF-34).

    Con un hueco de lo que se resta, el balance saldría inflado y podría fijar él el instante.
    """
    a_kw = [{f: kw for f, kw, _q in c if f is not None and kw is not None} for c in llegadas]
    b_kw = [{f: kw for f, kw, _q in c if f is not None and kw is not None} for c in restar]
    if not a_kw:
        return []
    comunes = set(a_kw[0]).intersection(*a_kw[1:], *b_kw)
    return [(f, sum(d[f] for d in a_kw) - sum(d[f] for d in b_kw), None) for f in sorted(comunes)]


def valor_de_barra_en(curvas: Sequence[Sequence[tuple[datetime, float, float | None]]],
                      fecha: datetime) -> dict[str, Any] | None:
    """La suma de los medidores de una barra en una fecha y hora dada (022:RF-84): la de 22,9
    o 10 kV en el instante de la máxima de su barra de 60 kV. ``None`` si alguno no tiene
    ese registro: la barra no se suma a medias."""
    puntos = [next(((kw, kvar) for f, kw, kvar in c if f == fecha and kw is not None), None)
              for c in curvas]
    if not puntos or any(p is None for p in puntos):
        return None
    # 004:RF-112: la media de la hora que termina en esa fecha, si todos la tienen entera; si no, el registro.
    series = [{f: (kw, kvar) for f, kw, kvar in c if f is not None and kw is not None} for c in curvas]
    comunes = set(series[0]).intersection(*series[1:])
    intervalo = intervalo_de_registro(comunes)
    ventana = ventana_que_termina(dict.fromkeys(comunes), fecha, intervalo, registros_por_ventana(intervalo))
    if ventana and len(ventana) > 1:
        return {'fecha': fecha, 'kw': sum(s[f][0] for s in series for f in ventana) / len(ventana),
                'kvar': sum((s[f][1] or 0.0) for s in series for f in ventana) / len(ventana),
                'registros': len(ventana)}
    return {'fecha': fecha, 'kw': sum(p[0] for p in puntos),
            'kvar': sum((p[1] or 0.0) for p in puntos), 'registros': 1}


def registros_de_maniobra(curvas: Sequence[Curva]) -> set[datetime]:
    """Los registros con algún medidor fuera de lo normal: 3 rangos intercuartílicos, el criterio de 021:RF-32 (028:RF-39).

    Un medidor plano (rango cero, como el de un alimentador sin carga) no dice nada: cualquier valor saldría raro.
    """
    malos: set[datetime] = set()
    for curva in curvas:
        puntos = {f: kw for f, kw, _q in curva if f is not None and kw is not None}
        if len(puntos) < FILAS_DATOS_MINIMAS:
            continue
        q1, q3 = _cuartiles(list(puntos.values()))
        margen = RANGOS_IQR * (q3 - q1)
        if margen > 0:
            malos.update(f for f, kw in puntos.items() if not q1 - margen <= kw <= q3 + margen)
    return malos


def instante_de_barras_de_alta(curvas_por_barra: Mapping[str, Sequence[Curva]], periodo: str | None = None,
                               centrales: Sequence[Curva] = (), maniobras: frozenset | set = frozenset()
                               ) -> dict[str, Any] | None:
    """El único instante de un sistema eléctrico: la mayor suma coincidente de sus barras de 60 kV (028:RF-31).

    Cada barra suma sus transformadores y no se suma a medias (022:RF-84). Entre barras, cada
    una cuenta donde tiene registro: exigirlo a todas dejaba el instante en manos del medidor
    con más huecos (Chincha, julio de 2026: SET QHN, de 8 kW y 801 de 2 976 registros, cambiaba
    los 48 925 kW del día 15 por 40 215 kW del 25). Un hueco solo puede bajar la suma, nunca
    inflarla. A igual suma, la primera: determinismo. ``None`` si no hay ningún registro.
    """
    total: dict[datetime, float] = {}
    for curvas in curvas_por_barra.values():
        fechas = [{f: kw for f, kw, _q in c if f is not None and kw is not None} for c in curvas if c]
        if not fechas:
            continue
        for f in set(fechas[0]).intersection(*fechas[1:]):
            if not periodo or en_periodo(f, periodo):
                total[f] = total.get(f, 0.0) + sum(d[f] for d in fechas)
    if not total:
        return None
    # 028:RF-36: la barra mide lo neto. Una central suma lo que genera a esa hora, y su hueco no descarta la fecha.
    for curva in centrales:
        for f, kw, _q in curva:
            if f in total and kw is not None and kw > 0:
                total[f] += kw
    # 028:RF-39: una transferencia de carga no fija el instante; si no quedara ninguno, no se filtra.
    normales = {f: v for f, v in total.items() if f not in maniobras} or total
    # 004:RF-112: el final de la mayor hora seguida de la suma; una hora con una maniobra no cuenta entera.
    t, kw, _sostenida = mayor_sostenida(normales, None, intervalo_de_registro(total))  # type: ignore[misc]
    return {'fecha': t, 'total_kw': kw, 'descartados': len(total) - len(normales)}


def completar_sin_medida(res: Sequence[MaximaCabecera], fecha: datetime, periodo: str | None,
                         buscar: Callable[[list[tuple[str, str]], str | None], list[MaximaCabecera]]
                         ) -> tuple[list[MaximaCabecera], list[str]]:
    """El alimentador sin medida positiva en el instante del sistema: su máxima del mes de ese instante y, si no, la del
    periodo (028:RF-38). Solo a esos; el resto sigue en el instante.

    Sin esto PI191 (Pisco, 2026-11-03) se quedaba con la demanda del archivo, donde muchas SED traen 0 kW: sin carga.
    """
    def falta(r: MaximaCabecera) -> bool:
        return not r.alimentador.lower().startswith('central ') and (bool(r.error) or not (r.kw and r.kw > 0))

    salen = list(res)
    avisos: list[str] = []
    mes = f'{fecha:%Y-%m}'
    for donde in dict.fromkeys((mes, periodo)):
        faltan = [i for i, r in enumerate(salen) if falta(r)]
        if not faltan:
            break
        hallados = buscar([(salen[i].alimentador, salen[i].medidor) for i in faltan], donde)
        for i, nuevo in zip_estricto(faltan, hallados):
            if not falta(nuevo):
                avisos.append(f'{nuevo.alimentador}: sin medida el {fecha}; se toma su máxima de '
                              f'{donde or "todo lo medido"}: {nuevo.kw:,.1f} kW el {nuevo.fecha}.')
                salen[i] = nuevo
    avisos += [f'{r.alimentador}: sin medida positiva en {periodo or "lo medido"}; queda con la demanda del archivo '
               '(028:RF-38).' for r in salen if falta(r)]
    return salen, avisos


def maximas_por_barra(libros, alias, barras, pares, periodo, avisos, *, progreso=lambda *_a: None,
                      log=lambda _t: None, cancelado=lambda: False, comun_60kv: bool = False,
                      balances: Sequence[BalanceLinea] = (),
                      correcciones: Sequence[Mapping[str, Any]] | None = None):                     # 039:RF-56
    """La máxima de cada barra de SET y sus alimentadores en ese instante (022:RF-37 a RF-46,
    RF-84 a RF-91), sin nada de la web: corre en el proceso de su trabajo (027:RF-25). Devuelve
    ``(resultados, barras_informe, avisos, maximas_de_barra, instantes)``."""
    from collections import defaultdict

    def duenio(a: str) -> str:
        return a[len('Central '):].strip() if a.lower().startswith('central ') else a

    avisos = list(avisos)
    # Una sola Cabecera para la barra y todos sus instantes (022:RF-84): los nombres de las hojas se leen una vez y
    # de los .xls queda abierto el último que cabe (004:RF-108).
    cabecera = Cabecera(libros, alias, correcciones)                                 # 039:RF-26
    de_barra = maximas(libros, [(b.clave, m) for b in barras for m in b.medidores + b.centrales]
                       + [(f'LT {x.set_codigo}', m) for x in balances for m in x.llegadas + x.salidas + x.clientes],
                       alias=alias, cancelado=cancelado, cabecera=cabecera)
    # Las curvas de los alimentadores de las SET con barra de 60 kV, con la misma Cabecera:
    # su instante tiene que tener registro en todos (022:RF-91).
    con_alta = {f for b in barras if b.alta or b.de_alta for f in b.alimentadores}
    if comun_60kv:                                                      # 028:RF-39: todos, para ver sus maniobras
        con_alta |= {duenio(a).upper() for a, _m in pares}
    de_alimentador = maximas(libros, [(a, m) for a, m in pares if duenio(a).upper() in con_alta],
                             alias=alias, periodo=periodo, cancelado=cancelado,
                             cabecera=cabecera) if con_alta else []
    curva_de = {(r.alimentador, r.medidor): r.curva for r in de_barra if r.curva}
    maxima_de = {(r.alimentador, r.medidor): r for r in de_barra}          # 021:RF-78
    fechas_de: dict[str, list[set]] = defaultdict(list)
    for r in de_alimentador:
        if r.curva:
            fechas_de[duenio(r.alimentador).upper()].append({f for f, kw, _q in r.curva if kw is not None})

    def comunes_de_la_set(alta_clave: str) -> set | None:
        """Los registros que tienen todos los medidores de los alimentadores de la SET de
        esa barra de 60 kV (022:RF-91), o ``None`` si ninguno tiene curva."""
        feeders = {f for b in barras if b.clave == alta_clave or b.de_alta == alta_clave
                   for f in b.alimentadores}
        conjuntos = [s for f in feeders for s in fechas_de.get(f, [])]
        return set.intersection(*conjuntos) if conjuntos else None
    instantes: dict[str, datetime] = {}
    info = []
    maxima_alta: dict[str, dict] = {}
    comun = None
    if comun_60kv:                                                      # 028:RF-31
        altas = {b.clave: [curva_de.get((b.clave, m)) or [] for m in b.medidores] for b in barras if b.alta}
        # 028:RF-34: una SET sin barra, por el balance de sus LT.
        otras = [c for cs in altas.values() for c in cs if c]
        curva_balance = {}
        for x in balances:
            clave_lt = f'LT {x.set_codigo}'
            sin_curva = [m for m in x.llegadas + x.salidas + x.clientes if not curva_de.get((clave_lt, m))]
            if sin_curva:
                avisos.append(f'{x.set_codigo}: {", ".join(sin_curva)} sin registros: fuera de su balance.')
            llegan = [curva_de[(clave_lt, m)] for m in x.llegadas if m not in sin_curva]
            restan = [curva_de[(clave_lt, m)] for m in x.salidas + x.clientes if m not in sin_curva]
            curva_balance[x.set_codigo] = curva_de_balance(llegan, restan + ([] if x.salidas else otras))
            altas[f'{x.set_codigo} {x.kv:g} kV'] = [curva_balance[x.set_codigo]]
        # 028:RF-36: las centrales de barra y las de tramo, cada una con su generación a esa hora.
        generacion = [c for b in barras for m in b.centrales if (c := curva_de.get((b.clave, m)))]
        generacion += [r.curva for r in de_alimentador if r.curva and r.alimentador.lower().startswith('central ')]
        maniobras = registros_de_maniobra([r.curva for r in de_alimentador if r.curva
                                           and not r.alimentador.lower().startswith('central ')])
        comun = instante_de_barras_de_alta(altas, periodo, generacion, maniobras)
        if comun and comun.get('descartados'):
            avisos.append(f"{cuenta(comun['descartados'], 'registro', 'registros')} con algún alimentador en maniobra o transferencia de carga "
                          'no cuentan para el instante del sistema.')
        if comun is None:
            raise DemandaError('El análisis de sistema eléctrico necesita barras de 60 kV con registros comunes'
                               + (f' en {periodo}' if periodo else '') + ': ninguna los tiene.')
        # Una SET sin ningún medidor de barra no aparece en ``barras``: se nombran sus alimentadores.
        con_balance = {x.set_codigo for x in balances}
        con_barra = {f for b in barras for f in b.alimentadores} | {f for x in balances for f in x.alimentadores}
        sin_alta = (sorted({b.set_codigo for b in barras if not b.alta and not b.de_alta} - con_balance)
                    + sorted({duenio(a).upper() for a, _m in pares} - con_barra))
        if sin_alta:
            avisos.append(f'{", ".join(sin_alta)}: sin medidor de 60 kV; no fijan el instante, se calibran en él.')
    # 022:RF-84: primero la máxima de cada barra de 60 kV; sus barras de 22,9 y 10 kV se
    # leen después, en esa misma fecha y hora, y no en la suya.
    for b in sorted(barras, key=lambda x: not x.alta):
        # Un transformador sin registros en el periodo (B-PA6T1 en julio de 2026) no entra
        # en la suma: con él, ninguna fecha era común y la barra se quedaba sin instante.
        sin_curva = [m for m in b.medidores if not curva_de.get((b.clave, m))]
        if sin_curva and len(sin_curva) < len(b.medidores):
            avisos.append(f'{b.clave}: {", ".join(sin_curva)} sin registros'
                          + (f' en {periodo}' if periodo else '')
                          + '; la barra se suma con los demás.')
        curvas = [curva_de[(b.clave, m)] for m in b.medidores if curva_de.get((b.clave, m))]
        alta = maxima_alta.get(b.de_alta) if b.de_alta else None
        if comun is not None:
            mx = valor_de_barra_en(curvas, comun['fecha']) if curvas else None
            if mx is None and b.medidores:
                avisos.append(f'{b.clave}: sin el registro de {", ".join(b.medidores)} el {comun["fecha"]}, '
                              'el instante del sistema: no suma en él.')
            mx = mx or {'fecha': comun['fecha'], 'kw': None, 'kvar': None, 'registros': 0}
        elif alta is not None:
            mx = valor_de_barra_en(curvas, alta['fecha']) if curvas else None
            if mx is None and b.medidores:
                avisos.append(f'{b.clave}: sin el registro de {", ".join(b.medidores)} el '
                              f'{alta["fecha"]}, el de la máxima de {b.de_alta}; sus alimentadores '
                              'se calibran igual en esa fecha y hora.')
            mx = mx or {'fecha': alta['fecha'], 'kw': None, 'kvar': None, 'registros': 0}
        else:
            mx = maxima_de_barra(curvas, periodo) if curvas else None
            comunes = comunes_de_la_set(b.clave) if b.alta and mx is not None else None
            if comunes is not None and mx['fecha'] not in comunes:
                # 022:RF-91: CHNB6T1 dio su máxima el 2026-07-24 11:45 y CHN191, CHN192 y
                # CHN291 no tienen ese registro: se quedaban sin calibrar. La máxima de la
                # barra, entre los registros que tienen también todos sus alimentadores.
                filtradas = [[x for x in c if x[0] in comunes] for c in curvas]
                otra = maxima_de_barra(filtradas, periodo) if all(filtradas) else None
                if otra is not None:
                    avisos.append(f"{b.clave}: su máxima del {mx['fecha']} no tiene registro en todos "
                                  f"sus alimentadores; se toma la del {otra['fecha']}, la mayor con "
                                  'registro en todos.')
                    mx = otra
                else:
                    avisos.append(f'{b.clave}: ningún registro común con sus alimentadores'
                                  + (f' en {periodo}' if periodo else '')
                                  + '; los que no tengan su registro, con su propia máxima.')
            if mx is None:
                avisos.append(f'{b.clave}: sin registros comunes de {", ".join(b.medidores)}'
                              + (f' en {periodo}' if periodo else '')
                              + ('; sus barras de media, con su propia máxima.' if b.alta else
                                 '; sus alimentadores, con su propia máxima.'))
                continue
        if b.alta:
            maxima_alta[b.clave] = mx
        centrales = []
        for m in b.centrales:
            punto = next((x for x in curva_de.get((b.clave, m)) or [] if x[0] == mx['fecha']), None)
            centrales.append({'medidor': m, 'kw': punto[1] if punto else None,
                              'kvar': punto[2] if punto else None})
        for f in b.alimentadores:
            instantes[f] = mx['fecha']
        # 021:RF-78: la tensión de la barra en ese mismo instante, de los medidores que la miden.
        tension = tension_de_barra([x for m in b.medidores if (x := maxima_de.get((b.clave, m))) is not None],
                                   mx['fecha'], b.kv)
        info.append({**tension, 'clave': b.clave, 'set': b.set_codigo, 'kv': b.kv, 'suelta': b.suelta,
                     'alta': b.alta, 'de_alta': b.de_alta if alta is not None else '',  # RF-84
                     'transformadores': b.transformadores,                         # RF-87
                     'medidores': b.medidores, 'centrales': centrales,
                     'alimentadores': b.alimentadores, 'fecha': mx['fecha'].isoformat(sep=' '),
                     'kw': mx['kw'], 'kvar': mx['kvar'], 'registros': mx['registros']})
        valor = f'{mx["kw"]:,.1f} kW' if mx['kw'] is not None else 'sin registro'
        suma = ' + '.join(f'{m} ({b.transformadores[m]})' if b.transformadores.get(m) else m
                          for m in b.medidores)
        log(f'  {b.clave}: {valor} el {mx["fecha"]} ({suma})'
                + (f', instante de {b.de_alta}' if alta is not None else '')
                + (f'; {", ".join(b.alimentadores)} en esa fecha y hora' if b.alimentadores else ''))
    for x in balances if comun is not None else ():
        punto = next((c for c in curva_balance[x.set_codigo] if c[0] == comun['fecha']), None)
        kw = punto[1] if punto else None
        info.append({'clave': f'{x.set_codigo} {x.kv:g} kV', 'set': x.set_codigo, 'kv': x.kv, 'suelta': False,
                     'alta': True, 'de_alta': '', 'transformadores': {}, 'medidores': x.llegadas, 'centrales': [],
                     'alimentadores': [], 'fecha': comun['fecha'].isoformat(sep=' '), 'kw': kw, 'kvar': None,
                     'registros': 1 if punto else 0, 'balance': {'llegadas': x.llegadas, 'salidas': x.salidas,
                                                                 'clientes': x.clientes}})
        avisos.append(f'{x.set_codigo}: sin barra de 60 kV; por el balance de {", ".join(x.llegadas)}: '
                      + (f'{kw:,.1f} kW' if kw is not None else 'sin registro') + ' en el instante del sistema.')
        if kw is not None and kw < 0:
            avisos.append(f'{x.set_codigo}: su balance sale negativo en el instante del sistema; revise sus LT o '
                          'los clientes de alta de la estructura.')
    # 022:RF-89: la barra de 60 kV tiene que dar al menos lo que dan sus barras de media en
    # su instante, menos la generación de sus centrales. CHNB6T1 (Chincha Nueva) marcó 8,3
    # frente a ~3 300 kW de media (2026-10-28): otra unidad (MW) o un medidor mal
    # configurado. El instante se usa igual (la máxima no cambia con la unidad), y se avisa.
    for alta in (x for x in info if x['alta'] and x['kw'] is not None):
        media = [x for x in info if x.get('de_alta') == alta['clave'] and x['kw'] is not None]
        neto = (sum(x['kw'] for x in media)
                - sum(c['kw'] or 0.0 for x in media for c in x['centrales']))
        if media and neto > 0 and alta['kw'] < 0.5 * neto:
            avisos.append(f"{alta['clave']}: {alta['kw']:,.1f} kW frente a {neto:,.1f} kW de sus barras de "
                          f"media en ese instante; revise la unidad (¿MW?) o el medidor "
                          f"{', '.join(alta['medidores'])}. El instante se usa igual.")
    grupos: dict[Any, list[tuple[str, str]]] = defaultdict(list)
    for a, m in pares:
        # 028:RF-31: en un sistema, también el alimentador sin barra con medidor va en el instante común.
        if comun:
            instantes.setdefault(duenio(a).upper(), comun['fecha'])
        grupos[comun['fecha'] if comun else instantes.get(duenio(a).upper())].append((a, m))
    # Cada instante (uno por SET con barra de 60 kV) con la misma Cabecera, en serie: un
    # hilo por instante abría cada uno su copia de los .xls de ~400 MB y la web se quedó sin
    # memoria (2026-10-27). Cada llamada empieza por el libro que siga abierto (004:RF-108).
    res = []
    for inst, ps in grupos.items():
        # Con un instante el periodo no elige el registro: da la máxima propia, el pico y el promedio de referencia
        # (004:RF-112 a RF-115) del mismo periodo analizado.
        res += maximas(libros, ps, alias=alias, periodo=periodo,
                       instante=inst, cancelado=cancelado, cabecera=cabecera)
    orden = {m: i for i, (_a, m) in enumerate(pares)}
    res.sort(key=lambda r: orden.get(r.medidor, len(orden)))
    if comun:
        res, de_mes = completar_sin_medida(
            res, comun['fecha'], periodo,
            lambda ps, donde: maximas(libros, ps, alias=alias, periodo=donde, cancelado=cancelado, cabecera=cabecera))
        avisos += de_mes
        # Las fijas de ese alimentador van en la fecha que se le tomó.
        for r in res:
            if r.fecha and not r.error and r.fecha != comun['fecha'].isoformat(sep=' '):
                instantes[duenio(r.alimentador).upper()] = datetime.fromisoformat(r.fecha)
    return res, info, avisos, de_barra, instantes


#: 022:RF-113, RF-120: cómo empieza el aviso de la fila de un alimentador que se calibra con la potencia de su barra.
SIN_POTENCIA_PROPIA = 'sin potencia propia'


def avisos_de_su_barra(fila: Mapping[str, Any]) -> list[str]:
    """022:RF-120: los avisos de una fila de la máxima (``MaximaCabecera.to_dict``) que dicen que su potencia es la de su
    barra (022:RF-113), para el plan y el informe de su calibración.

    El 05-12, en un sistema real, ese aviso solo quedaba en el Registro del trabajo que buscó la máxima: el informe de la
    calibración no decía que la medida del alimentador era la de su barra repartida, y no había con qué evidenciarlo.
    """
    return [str(a) for a in fila.get('avisos') or [] if str(a).startswith(SIN_POTENCIA_PROPIA)]


def repartir_barra_sin_medida(res: Sequence[MaximaCabecera], info: Sequence[Mapping[str, Any]],
                              kva_de: Callable[[str], float | None]) -> list[str]:
    """022:RF-113: los alimentadores de una barra de media sin ninguna potencia propia toman la de su barra, repartida
    por sus kVA instalados.

    Nasca, 2026-12-04: las hojas PU2 y PU3 de PU202 y PU203 solo traen la tensión (``Vll bc``, ``Vll ca``), y quedaban
    fuera de servicio; el medidor de su barra, B-PU2T1 (SET 53, 22,9 kV), sí mide kW y kVAR, y son los dos únicos
    alimentadores de esa barra: su suma es la de la barra. Solo cuando ninguno de la barra tiene medida propia, para no
    restar a ciegas. Sin kVA de alguno, a partes iguales. Cambia ``res`` en su sitio y devuelve los avisos.
    """
    avisos: list[str] = []
    for barra in info:
        kw, kvar, alims = barra.get('kw'), barra.get('kvar'), [str(a).upper() for a in barra.get('alimentadores') or []]
        if barra.get('alta') or not alims or kw is None or kw <= 0 or kvar is None:
            continue
        filas = [r for r in res if r.alimentador.upper() in alims]
        if {r.alimentador.upper() for r in filas} != set(alims) or not all(r.error for r in filas):
            continue
        kvas = {r.alimentador: kva_de(r.alimentador) for r in filas}
        total = sum(v for v in kvas.values() if v)
        iguales = not total or any(not v for v in kvas.values())
        for r in filas:
            parte = 1 / len(filas) if iguales else kvas[r.alimentador] / total
            causa = r.error
            r.kw, r.kvar, r.fecha, r.error = kw * parte, kvar * parte, barra['fecha'], None
            r.kva = math.hypot(r.kw, r.kvar)
            r.fp = r.kw / r.kva if r.kva else None
            r.registros = max(r.registros, 1)
            r.columnas = {**r.columnas, 'kw': f"barra {barra['clave']}", 'kvar': f"barra {barra['clave']}"}
            r.avisos = [*r.avisos, f'{SIN_POTENCIA_PROPIA} ({causa}); se calibra con su barra {barra["clave"]} '
                                   f"({', '.join(barra.get('medidores') or [])}: {kw:,.1f} kW, {kvar:,.1f} kvar el "
                                   f"{barra['fecha']}), {parte:.1%} de ella (022:RF-113)"]
        avisos.append(f"{', '.join(r.alimentador for r in filas)}: sin potencia propia; se calibran con su barra "
                      f"{barra['clave']} ({', '.join(barra.get('medidores') or [])}: {kw:,.1f} kW, {kvar:,.1f} kvar el "
                      f"{barra['fecha']}), repartida " + ('a partes iguales' if iguales else 'por sus kVA instalados')
                      + '.')
    return avisos


# =========================================================================== estructura en Excel
# La tabla de la estructura (zonal → SET → alimentadores) que publica la empresa en Excel
# (spec 022). Se lee aquí, con los mismos lectores de libros que la medición, y no en
# ``estructura``: la estructura es dominio y no importa lectores de ficheros (002:RF-1, RF-2).
#: Columnas de la tabla en Excel (022:RF-4), por su nombre normalizado y con alias.
ALIAS_TABLA = {
    'zonal': ('zonal', 'zona'),
    'set': ('codigo set', 'set', 'cod set'),
    'set_nombre': ('nombre set', 'set nombre'),
    'siglas': ('siglas',),
    'sistema': ('codigo sist elect', 'codigo sistema electrico', 'codigo sistema', 'sistema'),
    'sistema_nombre': ('nombre sist elect', 'nombre sistema electrico', 'nombre sistema'),
    'sector': ('aplicacion final 2023 2026', 'sector tipico', 'sector'),
    'norma': ('norma',),
    'alimentador': ('codigo vnr alimentador', 'alimentador', 'codigo alimentador'),
}


def leer_tabla_excel(ruta: Path | str) -> Estructura:
    """La tabla de la estructura en Excel, como la publica la empresa (022:RF-4, RF-5).

    Una fila por alimentador; la SET puede venir con su nombre («SET 61 EL CARMEN») o en
    columnas aparte, y el zonal en todas sus filas.
    """
    alias = {**ALIAS, **{k: tuple(normalizar(x) for x in v) for k, v in ALIAS_TABLA.items()}}
    libro = abrir_libro(ruta)
    for hoja in libro.sheet_names:
        filas = filas_de_hoja(libro, hoja)
        hallada = buscar_cabecera(filas, tuple(ALIAS_TABLA), alias, ('zonal', 'set', 'alimentador'))
        if hallada is None:
            continue
        i, cols = hallada
        datos = []
        for n, fila in enumerate(filas[i + 1:], start=i + 2):
            f = {k: texto_de_celda(fila, cols.get(k)) for k in ALIAS_TABLA}
            if not any(f.values()):
                continue
            set_, nombre = _partir_set(f['set'], f['set_nombre'])
            datos.append({**f, 'fila': n, 'set': set_, 'set_nombre': nombre,
                          'siglas': [s for s in f['siglas'].replace(';', ',').split(',')]})
        return construir(datos, {}, f'{Path(ruta).name} › {hoja}')
    raise EstructuraError(f'{Path(ruta).name}: ninguna hoja tiene «Zonal», «Código SET» y '
                          '«Alimentador».')


def _partir_set(codigo: str, nombre: str) -> tuple[str, str]:
    """«SET 61 EL CARMEN» → («SET 61», «EL CARMEN»); con el nombre aparte, tal cual."""
    partes = codigo.split()
    if not nombre and len(partes) > 2 and partes[0].upper() == 'SET':
        return ' '.join(partes[:2]), ' '.join(partes[2:])
    return codigo, nombre


def _numero_positivo(x: Any) -> float:
    try:
        v = float(x)
    except (TypeError, ValueError):
        return 0.0
    return v if v > 0 else 0.0


def otro_nis_de_la_fija(cero: Mapping[str, Any], todos: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """039:RF-59: el mismo cliente (por su nombre) con otro NIS que sí consume en el mes, con su SED y su alimentador.

    Usuario (Nasca, 2026-12-12): «si las fijas tienen 0 así deben quedar […] o puede que tenga otro NIS: debe validar los
    valores cero de las fijas, o cambio de alimentador o SED». La fija en 0 se queda en 0 en su SED; si su cliente consume
    con otro NIS, ese consumo ya está donde está el otro NIS, y se dice."""
    nombre = normalizar(cero.get('nombre'))
    codigo = str(cero.get('codigo') or '').strip()
    if not nombre:
        return []
    out = []
    for t in todos:
        otro = str(t.get('codigo') or '').strip()
        if otro and otro != codigo and normalizar(t.get('nombre')) == nombre:
            pot, ea = _numero_positivo(t.get('pot')), _numero_positivo(t.get('ea'))
            if pot or ea:
                out.append({'codigo': otro, 'sed': str(t.get('sed') or ''), 'alimentador': str(t.get('radial') or ''),
                            'pot_kw': pot, 'ea_kwh': ea})
    return sorted(out, key=lambda o: o['codigo'])


def texto_de_la_fija_en_cero(cero: Mapping[str, Any], otros: list[Mapping[str, Any]]) -> str:
    """039:RF-59: lo que se dice de una fija en 0, con lo hallado por :func:`otro_nis_de_la_fija`."""
    cab = (f"fija {cero.get('codigo')} ({cero.get('nombre') or 'sin nombre'}) en 0 kW en su SED {cero.get('sed') or '?'}"
           ': queda en 0')
    if not otros:
        return cab + '; ningún otro NIS suyo consume en el mes: cortado o fuera de operación.'
    donde = '; '.join(f"NIS {o['codigo']} en la SED {o['sed'] or '?'} del alimentador {o['alimentador'] or '?'} "
                      f"({o['pot_kw']:,.1f} kW, {o['ea_kwh']:,.0f} kWh en el mes)" for o in otros)
    return cab + f'; su cliente consume con otro NIS: {donde}.'


def maximo_siguiente(codigo: str, meses: Iterable[tuple[str, Iterable[Mapping[str, Any]]]]) -> dict[str, Any] | None:
    """039:RF-60: la fila del primer mes posterior en que el NIS de una fija en 0 vuelve a consumir (su POT > 0).

    Usuario (Nasca, 2026-12-12): «si después del registro de valor cero ha consumido, puede que en ese momento se hubiera
    cortado, pero en meses posteriores sigue consumiendo: entonces debemos considerar el máximo siguiente». ``meses`` va
    en orden, del mes siguiente al de la máxima en adelante. ``None``: no volvió a consumir y la fija queda en 0."""
    codigo = str(codigo or '').strip()
    for mes, filas in meses:
        for f in filas:
            if str(f.get('codigo') or '').strip() == codigo and _numero_positivo(f.get('pot')):
                return {**dict(f), 'mes': mes}
    return None


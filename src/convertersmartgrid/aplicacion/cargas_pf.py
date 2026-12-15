"""Cargas en un proyecto existente de DIgSILENT: lectura de los libros y plan (spec 004).

Este módulo es aparte de la conversión. Antes, el plan se armaba con el modelo del TXT
o la MDB cargado en la web: sin esas entradas no se podía actualizar ni una demanda, y
la SED «no existía» si el proyecto venía de otra conversión. Ahora la web solo valida
el Excel; qué SED coincide y a qué barra se conecta una carga nueva lo decide el guion
``tools/cargas_pf.py`` mirando el propio proyecto de DIgSILENT (spec 004, RF-1).

Una fila con error no detiene las demás: se informa y el resto sigue. Una SED que no
coincide en el proyecto se omite allí, no aquí (RF-7).
"""

from __future__ import annotations

import csv
import math
import re
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

from ..dominio.cargas_plantilla import (
    LoadTemplateError, SUPPORTED_SUFFIXES, normalise_header, parse_number, power_conflict,
    resolve_power, canonical_columns, read_sheet,
)

SCHEMA = 'convertersmartgrid-cargas-pf-v1'

DEMANDA_COLUMNS = ('SED', 'Kw', 'Kvar', '(kVA)', 'FP', 'accion', 'observaciones')
NUEVA_COLUMNS = (
    'SED', 'alimentador', 'barra', 'Lat', 'Lon', 'CoordX', 'CoordY', 'kVA_instalado',
    'Kw', 'Kvar', '(kVA)', 'FP', 'tipo_linea', 'tension_bt_kv', 'observaciones', 'anio_ingreso',
)

# Columnas propias de la carga nueva, con sus variantes de grafía (cabecera normalizada).
NUEVA_ALIASES = {
    'alimentador': 'alimentador', 'feeder': 'alimentador',
    'barra': 'barra', 'nodo': 'barra', 'nodoconexion': 'barra', 'nodeid': 'barra',
    'terminal': 'barra',
    'lat': 'Lat', 'latitud': 'Lat', 'latitude': 'Lat', 'gpslat': 'Lat',
    'lon': 'Lon', 'long': 'Lon', 'longitud': 'Lon', 'longitude': 'Lon', 'gpslon': 'Lon',
    'coordx': 'CoordX', 'x': 'CoordX', 'este': 'CoordX', 'easting': 'CoordX',
    'coordy': 'CoordY', 'y': 'CoordY', 'norte': 'CoordY', 'northing': 'CoordY',
    'kvainstalado': 'kVA_instalado', 'kvainst': 'kVA_instalado', 'trafo': 'kVA_instalado',
    'tipolinea': 'tipo_linea', 'conductor': 'tipo_linea', 'cable': 'tipo_linea',
    'tensionbtkv': 'tension_bt_kv', 'tensionbt': 'tension_bt_kv', 'btkv': 'tension_bt_kv',
    'kvbt': 'tension_bt_kv',
    'observaciones': 'observaciones', 'obs': 'observaciones',
    # Libro de planificación (SI293, 2026-10-12): la carga no tiene SED aún y se nombra
    # por su descripción; el alimentador va como «TRONCAL».
    'descripcion': 'nombre', 'nombre': 'nombre', 'proyecto': 'nombre', 'cliente': 'nombre',
    'troncal': 'alimentador',
    # 093:RF-1: la sigla con que la distribuidora identifica la carga (PI_15) la nombra; con la
    # descripción, AL299 (2026-11-06) confundía dos clientes de cemento.
    'siglasdecarga': 'sigla', 'siglas': 'sigla', 'sigla': 'sigla', 'siglasdelacarga': 'sigla',
    # 099:RF-9: el expediente de la solicitud; dos expedientes son dos cargas aunque el cliente se repita.
    'exp': 'expediente', 'expediente': 'expediente', 'nexpediente': 'expediente', 'nroexpediente': 'expediente',
    'numeroexpediente': 'expediente', 'expedientes': 'expediente',
    # 099:RF-14: el tipo de la solicitud («Factibilidad y Pto. de diseño», «Incremento de potencia»), como lo trae la
    # base de solicitudes de demanda en «DOCUMENTO» (libro v2_1, hoja «BASE SOL. DE DEMANDA», 2026-12-07).
    'documento': 'tipo_solicitud', 'tiposolicitud': 'tipo_solicitud', 'tipodesolicitud': 'tipo_solicitud',
    'tipodedocumento': 'tipo_solicitud',
    # 030:RF-10: año de ingreso, calendario (2030) o del PIDE (4); con o sin ñ.
    'añodeingreso': 'anio_ingreso', 'añoingreso': 'anio_ingreso', 'anodeingreso': 'anio_ingreso',
    'anoingreso': 'anio_ingreso', 'aniodeingreso': 'anio_ingreso', 'anioingreso': 'anio_ingreso',
    'ingreso': 'anio_ingreso', 'añoentrada': 'anio_ingreso', 'anoentrada': 'anio_ingreso',
    # 030:RF-13: el total de una carga fraccionada es su demanda.
    'total': 'Kw', 'totalkw': 'Kw', 'kwtotal': 'Kw', 'demandatotal': 'Kw', 'potenciatotal': 'Kw',
}

#: 030:RF-13: una cabecera que es un año (calendario o del PIDE), con o sin «año» delante.
_ANIO_DE_ETAPA = re.compile(r'^(?:año|ano|anio)?(\d{1,4})$')

# Potencias normalizadas de transformador (IEC 60076-1, serie R10) para deducir el kVA
# instalado de una carga que solo trae su demanda (RF-52). Se repite ×10 hasta cubrirla.
SERIE_R10_KVA = (10, 12.5, 16, 20, 25, 31.5, 40, 50, 63, 80)

#: El largo de ``loc_name`` en DIgSILENT: el guion de las cargas recorta ahí el nombre de la SED (099:RF-9).
LARGO_NOMBRE_PF = 40


def _columna_por_patron(clave: str) -> str:
    """Nombre canónico de una cabecera que no es un alias exacto (RF-51).

    «DEM PROY (KW)» o «COORDENADAS UTM (X)» no se pueden listar todas: se reconoce la
    unidad o el eje al final. El kVA no, porque puede ser la demanda o el instalado.
    """
    # La llamada de nota pegada a la unidad no es parte de ella: «DEM PROY (KW)2» del libro de cargas nuevas del
    # 2026-11-25 dejaba sus 104 cargas «sin demanda».
    unidad = re.sub(r'\d+$', '', clave)
    if unidad.endswith('kvar'):
        return 'Kvar'
    if unidad.endswith('kw'):
        return 'Kw'
    if 'utm' in clave or clave.startswith('coord'):
        if clave.endswith(('x', 'este')):
            return 'CoordX'
        if clave.endswith(('y', 'norte')):
            return 'CoordY'
    return ''


def kva_normalizado(kva: float) -> float:
    """La menor potencia de la serie R10 que cubre ``kva`` (RF-52)."""
    escala = 1.0
    while True:
        for valor in SERIE_R10_KVA:
            if valor * escala >= kva - 1e-9:
                return valor * escala
        escala *= 10


@dataclass(frozen=True)
class Demanda:
    """Demanda pedida para una SED. ``hoja`` orienta si la SED está en dos alimentadores."""

    sed: str
    hoja: str
    kw: float
    kvar: float
    fp: float

    def para_pf(self) -> dict[str, Any]:
        return {
            'sed': self.sed, 'hoja': self.hoja, 'kw': self.kw, 'kvar': self.kvar,
            'fp': self.fp, 'plini_mw': self.kw / 1000.0, 'qlini_mvar': self.kvar / 1000.0,
        }


@dataclass(frozen=True)
class CargaNueva:
    """Carga nueva: su demanda y lo necesario para conectarla en el proyecto."""

    sed: str
    hoja: str
    alimentador: str
    barra: str
    lat: float | None
    lon: float | None
    kva_instalado: float
    kw: float
    kvar: float
    fp: float
    tipo_linea: str = ''
    tension_bt_kv: float | None = None
    anio_ingreso: int | None = None
    """030:RF-10: año calendario (≥ 1900) o año del PIDE en que entra; ``None``, el año 00."""
    etapas: tuple[tuple[int, float], ...] = ()
    """030:RF-13: (año, kW que entra ese año) de una carga fraccionada; suman ``kw``."""
    descripcion: str = ''
    """093:RF-3: el cliente según el libro, cuando la carga se nombra por su sigla."""
    kva_deducido: bool = False
    """004:RF-68: el libro no da kVA_instalado; con fichas en el perfil, el guion elige el
    transformador por la regla de 020:RF-6 y RF-7, no por la serie R10 al 100 %."""
    coord_x: float | None = None
    coord_y: float | None = None
    """004:RF-74: CoordX/CoordY tal como se escribieron. La propuesta de un dígito de menos se hace sobre ellos: SE0001
    (PA297, 2026-11-12) llegó con Y = 476 517 y su GPS, ya convertido, solo decía «cerca del Polo Sur»."""
    expediente: str = ''
    """099:RF-9: el expediente de la solicitud en el libro; vacío si el libro no lo trae."""
    tipo_solicitud: str = ''
    """099:RF-14: «Incremento de potencia», «Factibilidad…»; vacío si el libro no lo trae (manda la descripción)."""
    origen_nombre: str = ''
    """030:RF-29: de dónde sale ``sed``: «SED» (una SED existente, no se renombra), «sigla», «nombre» o «fila»."""
    grupo_partes: str = ''
    """030:RF-30: la fila del libro de la que sale la carga (``hoja:fila``); vacío en una de antes. Las partes anuales
    de una fila comparten su grupo y son dos cargas, nunca duplicadas una de otra (:func:`partes_de_la_misma_fila`)."""
    parte: int = 0
    """030:RF-30: el número de la parte (1, 2…), por año de entrada; 0 si la carga entra de una vez."""

    def para_pf(self) -> dict[str, Any]:
        datos = asdict(self)
        datos.update(plini_mw=self.kw / 1000.0, qlini_mvar=self.kvar / 1000.0)
        return datos


@dataclass
class Lectura:
    filas: list = field(default_factory=list)
    errores: list[str] = field(default_factory=list)
    avisos: list[str] = field(default_factory=list)        # valores deducidos (RF-52, RF-53)
    omitidas: list[str] = field(default_factory=list)      # accion = omitir
    sin_datos: list[str] = field(default_factory=list)     # ni kW ni kVA/FP
    # 099:RF-13: cada fila del libro de cargas nuevas (alimentador, nombre, expediente); vacío sin libro (el formulario).
    del_libro: list[dict] = field(default_factory=list)


# --------------------------------------------------------------------------- libros
def _vacia(fila: Sequence[Any] | None) -> bool:
    return not fila or not any(c is not None and str(c).strip() for c in fila)


def _hojas(path: Path | str) -> dict[str, tuple[list[Any], list[list[Any]], int]]:
    """``{hoja: (cabecera, filas, fila_cabecera)}`` de un .xlsx (una por hoja) o un .csv (una).

    La cabecera es la primera fila con algo, no la fila 1: el libro de planificación de
    una distribuidora real (NuevosclientesMayoresv1, 2026-10-14) la trae en la fila 3 tras dos
    vacías, y tomando la fila 1 no se reconocía ninguna columna y sus 58 cargas se
    descartaban sin un solo aviso. ``fila_cabecera`` es su número en Excel, para que los
    mensajes citen la fila que el operador ve.
    """
    src = Path(path)
    if not src.is_file():
        raise LoadTemplateError(f'No se encuentra el fichero: {src}')
    suffix = src.suffix.lower()
    if suffix == '.csv':
        with src.open('r', encoding='utf-8-sig', newline='') as fh:
            sample = fh.read(4096)
            fh.seek(0)
            try:
                dialect = csv.Sniffer().sniff(sample, delimiters=';,\t')
            except csv.Error:
                dialect = csv.excel
                dialect.delimiter = ';'
            reader = csv.reader(fh, dialect=dialect)
            fila_cabecera = 0
            header: list[Any] | None = None
            for header in reader:
                fila_cabecera += 1
                if not _vacia(header):
                    break
            if header is None or _vacia(header):
                raise LoadTemplateError(f'{src.name}: fichero vacío.')
            body = [row for row in reader if not _vacia(row)]
        return {src.stem: (header, body, fila_cabecera)}
    if suffix != '.xlsx':
        raise LoadTemplateError(
            f'Extensión no soportada: {src.suffix!r}. Use ' + ' o '.join(SUPPORTED_SUFFIXES))
    try:
        from openpyxl import load_workbook
    except ImportError as exc:
        raise LoadTemplateError(
            'Leer .xlsx necesita openpyxl. Instale con: pip install -r requirements.txt') from exc
    wb = load_workbook(src, data_only=True, read_only=True)
    out: dict[str, tuple[list[Any], list[list[Any]], int]] = {}
    try:
        for name in wb.sheetnames:
            it = wb[name].iter_rows(values_only=True)
            fila_cabecera = 0
            header = None
            for fila in it:
                fila_cabecera += 1
                if not _vacia(fila):
                    header = list(fila)
                    break
            if header is None:
                continue
            body = [list(v) for v in it if not _vacia(v)]
            if body:
                out[name] = (header, body, fila_cabecera)
    finally:
        wb.close()
    if not out:
        raise LoadTemplateError(f'{src.name}: ninguna hoja con datos.')
    return out


def leer_demandas(path: Path | str) -> Lectura:
    """Demandas por SED de todas las hojas. Sin modelo: valida cada fila por sí misma."""
    lectura = Lectura()
    vistas: dict[str, str] = {}
    for hoja, (header, body, _fila_cabecera) in _hojas(path).items():
        try:
            read = read_sheet(header, body, hoja)
        except LoadTemplateError as exc:
            lectura.errores.append(str(exc))
            continue
        lectura.errores += read.errors
        lectura.omitidas += read.skipped
        lectura.sin_datos += read.no_data
        for row in read.rows:
            if row.no_data:
                continue
            clave = f'{hoja}\x00{row.sed_code}'
            if clave in vistas:
                continue
            vistas[clave] = hoja
            lectura.filas.append(Demanda(row.sed_code, hoja, row.kw, row.kvar, row.fp))
    return lectura


def leer_nuevas(path: Path | str, *, source_crs: str = '', fp_por_defecto: float | None = None,
                por_parte_anual: bool = False) -> Lectura:
    """Cargas nuevas de todas las hojas, con su posición ya en WGS84.

    La posición puede venir como ``Lat``/``Lon`` o como ``CoordX``/``CoordY`` en el CRS
    del perfil de empresa (``source_crs``): DIgSILENT compara con el GPS de sus barras,
    así que el guion la recibe siempre en grados.

    Con ``por_parte_anual`` (lo que va a DIgSILENT, 030:RF-29 a RF-31), cada carga fraccionada pasa a una carga por año
    con su nombre corto (:func:`cargas_por_parte_anual`).
    """
    lectura = Lectura()
    for hoja, (header, body, fila_cabecera) in _hojas(path).items():
        filas, errores = leer_hoja_nuevas(header, body, hoja, source_crs=source_crs,
                                          avisos=lectura.avisos, fila_cabecera=fila_cabecera,
                                          fp_por_defecto=fp_por_defecto, registro=lectura.del_libro)
        lectura.filas += filas
        lectura.errores += errores
    if por_parte_anual:
        lectura.filas = cargas_por_parte_anual(lectura.filas, lectura.avisos)
        # 099:RF-13: cada parte también la reclama el libro por su nombre, por si la fila no trae expediente.
        lectura.del_libro += [{'alimentador': f.alimentador, 'sed': f.sed, 'expediente': f.expediente}
                              for f in lectura.filas if f.parte]
    return lectura


#: 030:RF-29: letras de las iniciales de un cliente, como mucho.
MAX_INICIALES = 4


def iniciales_del_cliente(nombre: str) -> str:
    """030:RF-29: las iniciales de lo que distingue al cliente en su nombre: sin tildes, sin la potencia, sin las
    palabras de :data:`PALABRAS_GENERICAS` (razón social, «SU», conectores) y del primer tramo del nombre que las
    tenga («…, El Paracas – Pisco – Ica» es el lugar, no el cliente). Una palabra escrita junta se parte por sus
    mayúsculas («PlantaItalicaMinera» es PIM). Sin ninguna, «C» (carga)."""
    import unicodedata

    plano = unicodedata.normalize('NFKD', nombre or '').encode('ascii', 'ignore').decode()
    plano = re.sub(r'\d+(?:[.,]\d+)?\s*(?:kw|kva|mw|mva|kv)\b', ' ', plano, flags=re.IGNORECASE)
    # Las siglas con puntos («S.A.C.») son una palabra, no tres letras sueltas.
    plano = re.sub(r'\b(?:[A-Za-z]\.){2,}', lambda m: m.group(0).replace('.', ''), plano)
    for tramo in re.split(r'\s*[,;\-–—(]\s*', plano):
        palabras = []
        for p in re.split(r'[^A-Za-z0-9]+', tramo):
            if not p or p.isdigit() or p.lower() in PALABRAS_GENERICAS or len(p) < 2:
                continue
            partes = re.findall(r'[A-Z][a-z0-9]+|[A-Z]+(?![a-z])|[a-z0-9]+', p) if not p.isupper() else [p]
            palabras += [x for x in partes if x.lower() not in PALABRAS_GENERICAS]
        if palabras:
            return ''.join(p[0].upper() for p in palabras)[:MAX_INICIALES]
    return 'C'


def _anio_corto(anio: int) -> str:
    """030:RF-29: «27» de 2027; un año del PIDE (0 a 99) con dos cifras («04»)."""
    return f'{int(anio) % 100:02d}'


def cargas_por_parte_anual(filas: Sequence[CargaNueva], avisos: list[str] | None = None) -> list[CargaNueva]:
    """030:RF-29 a RF-31: las cargas del libro como van a DIgSILENT: una por cada año en que entra una parte, con su
    potencia, y cada una con su nombre corto ``<iniciales>_<alimentador>_<aa>`` y, si la fila tiene varias partes,
    ``_<n>`` (1, 2… por año de entrada). Usuario (2026-12-10): «las cargas deberán llevar su nombre y los últimos
    dígitos del año que va conectar; si son varias partes poner 1, 2 así sucesivamente» y «los nombres de cargas
    deben ser cortos, deben ir sus iniciales, alimentador».

    La sigla del libro (093:RF-1) va en lugar de las iniciales; una fila con su SED (una ampliación de una SED que ya
    existe, 040:RF-3) se queda como está. Dos clientes distintos con el mismo nombre corto se distinguen con un número
    tras las iniciales (``SPB2_PA217_27``). Cada parte conserva la descripción, el expediente y el punto de su fila."""
    avisos = [] if avisos is None else avisos
    salida: list[CargaNueva] = []
    usados: dict[str, str] = {}

    def unico(base: str, resto: str, grupo: str) -> str:
        nombre, n = f'{base}{resto}', 2
        while usados.get(nombre, grupo) != grupo:
            nombre, n = f'{base}{n}{resto}', n + 1
        usados[nombre] = grupo
        return nombre[:LARGO_NOMBRE_PF]

    for fila in filas:
        if fila.origen_nombre == 'SED':
            salida.append(fila)
            continue
        alim = re.sub(r'[^A-Za-z0-9]+', '', fila.alimentador).upper()
        base = (re.sub(r'[^A-Za-z0-9_]+', '_', fila.sed).strip('_') if fila.origen_nombre == 'sigla'
                else iniciales_del_cliente(fila.descripcion or fila.sed))
        grupo = fila.grupo_partes or f'{fila.hoja}:{fila.sed}'
        partes = [(a, kw) for a, kw in sorted(fila.etapas) if kw > 0]
        if len(partes) <= 1:
            anio = partes[0][0] if partes else fila.anio_ingreso
            resto = f'_{alim}' + (f'_{_anio_corto(anio)}' if anio is not None else '')
            nombre = unico(base, resto, grupo)
            salida.append(replace(fila, sed=nombre, anio_ingreso=anio if anio is not None else fila.anio_ingreso,
                                  grupo_partes=grupo, descripcion=fila.descripcion or fila.sed))
            continue
        nombres = []
        for n, (anio, kw) in enumerate(partes, 1):
            fraccion = kw / fila.kw if fila.kw else 0.0
            kvar = fila.kvar * fraccion
            kva = (kva_normalizado(math.hypot(kw, kvar)) if fila.kva_deducido
                   else fila.kva_instalado * fraccion)
            nombre = unico(base, f'_{alim}_{_anio_corto(anio)}_{n}', grupo)
            nombres.append(f'{nombre} ({numero_es(kw, 2)} kW)')
            salida.append(replace(fila, sed=nombre, kw=kw, kvar=kvar, kva_instalado=float(kva), anio_ingreso=anio,
                                  etapas=((anio, kw),), grupo_partes=grupo, parte=n,
                                  descripcion=fila.descripcion or fila.sed))
        avisos.append(f'{fila.descripcion or fila.sed} ({fila.alimentador}): {len(partes)} partes por año, '
                      f'{", ".join(nombres)}')                                   # 030:RF-30
    return salida


def partes_de_la_misma_fila(a: Mapping[str, Any], b: Mapping[str, Any]) -> bool:
    """030:RF-31: dos partes anuales de la misma fila del libro (mismo grupo, otro nombre) son dos cargas: ni el mismo
    punto (040:RF-1, 099:RF-14) ni el mismo cliente (099:RF-1) las hacen duplicadas, ni una es ampliación de la otra."""
    ga, gb = str(a.get('grupo_partes') or ''), str(b.get('grupo_partes') or '')
    return bool(ga) and ga == gb and bool(a.get('parte') or b.get('parte')) and a.get('sed') != b.get('sed')


def leer_hoja_nuevas(
    header: Sequence[Any], body: Sequence[Sequence[Any]], hoja: str, *, source_crs: str = '',
    avisos: list[str] | None = None, fila_cabecera: int = 1, fp_por_defecto: float | None = None,
    registro: list[dict] | None = None,
) -> tuple[list[CargaNueva], list[str]]:
    """Filas de una hoja de cargas nuevas. Lo deducido se anota en ``avisos`` (RF-52, RF-53).

    ``registro`` recibe el alimentador, el nombre y el expediente de cada fila leída, válida o con error (099:RF-13)."""
    avisos = [] if avisos is None else avisos
    mapping = dict(canonical_columns(header))
    for index, raw in enumerate(header):
        clave = normalise_header(raw)
        if clave in NUEVA_ALIASES:
            mapping[index] = NUEVA_ALIASES[clave]
    for index, raw in enumerate(header):
        nombre = '' if index in mapping else _columna_por_patron(normalise_header(raw))
        if nombre and nombre not in mapping.values():
            mapping[index] = nombre
    # 030:RF-13: las columnas de año de una carga fraccionada.
    etapas_de: dict[int, int] = {}
    for index, raw in enumerate(header):
        m = _ANIO_DE_ETAPA.match(normalise_header(raw)) if index not in mapping else None
        if m:
            etapas_de[index] = int(m.group(1))
    # Sin columna de nombre ni de demanda, cada fila se saltaría como «resto de la hoja»
    # y el libro entero daría cero cargas sin decir por qué.
    if body and not {'SED', 'nombre', 'Kw', '(kVA)'} & set(mapping.values()):
        cabecera = ', '.join(str(c).strip() for c in header if c is not None and str(c).strip())
        return [], [f'hoja {hoja}, fila {fila_cabecera}: no se reconoce la cabecera '
                    f'({cabecera or "vacía"}); hace falta SED o descripción, y Kw o (kVA).']
    # Con nombre y sin ninguna columna de demanda, cada carga daría «sin demanda» por su cuenta (104 líneas el
    # 2026-11-25): la causa es la cabecera y se dice una vez, con lo que se leyó.
    if body and not etapas_de and not {'Kw', '(kVA)'} & set(mapping.values()):
        cabecera = ', '.join(str(c).strip().replace('\n', ' ') for c in header if c is not None and str(c).strip())
        return [], [f'hoja {hoja}, fila {fila_cabecera}: ninguna columna se reconoce como la demanda ({cabecera}); '
                    'nómbrela con su unidad, por ejemplo «Kw», «DEM PROY (KW)» o «(kVA)» con «FP».']
    filas: list[CargaNueva] = []
    errores: list[str] = []
    vistas: dict[str, int] = {}
    pendientes_xy: list[tuple[int, float, float]] = []
    # 099:RF-12: las filas con su punto, por si otra del mismo cliente y alimentador llega sin él.
    con_punto: list[tuple[int, str, str, dict[str, Any]]] = []
    for offset, values in enumerate(body):
        cell = {name: values[i] if i < len(values) else None for i, name in mapping.items()}
        punto = {k: parse_number(cell.get(k)) for k in ('Lat', 'Lon', 'CoordX', 'CoordY')}
        if ((punto['Lat'] is not None and punto['Lon'] is not None)
                or (punto['CoordX'] is not None and punto['CoordY'] is not None)):
            nombre = str(cell.get('SED') or cell.get('sigla') or cell.get('nombre') or '').strip()
            con_punto.append((offset + fila_cabecera + 1, nombre, str(cell.get('alimentador') or '').strip(), punto))
    for offset, values in enumerate(body):
        fila = offset + fila_cabecera + 1
        cell = {name: values[i] if i < len(values) else None for i, name in mapping.items()}
        texto = {k: ('' if v is None else str(v)).strip() for k, v in cell.items()}
        # RF-53: sin SED, la carga se nombra por su descripción y, sin ella, por su fila;
        # una fila sin nombre ni demanda es un resto de la hoja y se salta.
        sed = texto.get('SED') or texto.get('sigla') or texto.get('nombre', '')        # 093:RF-1, RF-2
        if not sed:
            if not any(texto.get(c) for c in ('Kw', 'Kvar', '(kVA)')):
                continue
            if not texto.get('alimentador') and not texto.get('barra') and not texto.get('expediente'):
                # 099:RF-10: la fila de totales al pie del libro de solicitudes (V4, 2026-12-03: solo sumas, sin cliente,
                # troncal ni expediente) no es una carga y salía como error «sin barra ni coordenadas».
                avisos.append(f'hoja {hoja}, fila {fila}: sin cliente, alimentador ni expediente; es una fila de '
                              'totales y se salta')
                continue
            sed = f'{hoja}_F{fila}'
            avisos.append(f'hoja {hoja}, fila {fila}: sin SED ni descripción; se nombra {sed}')
        expediente = texto.get('expediente', '')
        # 099:RF-9 (usuario, 2026-12-03: «no existen duplicados»): en el libro de solicitudes, SUREXPORT (PA217) va dos
        # veces con dos expedientes y dos potencias, y la segunda se rechazaba por repetir el nombre. Con expediente,
        # la clave es el expediente; la segunda del mismo cliente se nombra con él para que DIgSILENT las distinga.
        clave = f'{sed}\x00{expediente}' if expediente else sed
        if expediente and clave not in vistas and any(f.sed == sed for f in filas):
            # Recortado para que el expediente quepa en los 40 caracteres del nombre de DIgSILENT: Pisco (2026-12-07),
            # «EMPRESA SUREXPORT PERÚ BERRIES SAC EXP-2026-000149» se recortaba al nombre de la primera y no se creaba.
            sed = f'{sed[:max(LARGO_NOMBRE_PF - len(expediente) - 1, 1)].rstrip()} {expediente}'
        donde = f'hoja {hoja}, fila {fila}: {sed}'
        if clave in vistas:
            errores.append(f'{donde} repetida (fila {vistas[clave]})')
            continue
        vistas[clave] = fila
        vistas.setdefault(sed, fila)
        if registro is not None:
            # 099:RF-13: toda fila del libro, también la que sale con error, para no retirar de DIgSILENT su carga.
            registro.append({'alimentador': texto.get('alimentador', ''), 'sed': sed, 'expediente': expediente})
        numeros: dict[str, float | None] = {}
        malo = ''
        for nombre in ('Lat', 'Lon', 'CoordX', 'CoordY', 'kVA_instalado', 'Kw', 'Kvar',
                       '(kVA)', 'FP', 'tension_bt_kv', 'anio_ingreso'):
            valor = parse_number(cell.get(nombre))
            if valor is not None and math.isnan(valor):
                malo = f'{nombre}={cell.get(nombre)!r} no es un número'
                break
            if valor is not None and valor < 0 and nombre not in ('Lat', 'Lon', 'CoordX', 'CoordY'):
                malo = f'{nombre}={valor} negativo'
                break
            numeros[nombre] = valor
        ingreso = numeros.get('anio_ingreso')
        if not malo and ingreso is not None and ingreso != int(ingreso):
            malo = f'año de ingreso {ingreso} no es un año entero'
        etapas = []
        for index, anio_etapa in sorted(etapas_de.items(), key=lambda x: x[1]):
            v = parse_number(values[index]) if index < len(values) else None
            if v is not None and not math.isnan(v) and v > 0:
                etapas.append((anio_etapa, float(v)))
        if not malo and numeros.get('FP') is not None and not 0 <= numeros['FP'] <= 1:
            malo = f'FP={numeros["FP"]} fuera de [0, 1]'
        lat, lon = numeros.get('Lat'), numeros.get('Lon')
        if not malo and (lat is None) != (lon is None):
            malo = 'Lat y Lon van juntas'
        if not malo and lat is not None and not (-90 <= lat <= 90 and -180 <= lon <= 180):
            malo = f'Lat/Lon fuera de rango ({lat}, {lon})'
        if not malo and not texto.get('barra') and lat is None and (numeros.get('CoordX') is None
                                                                    or numeros.get('CoordY') is None):
            # 099:RF-12 (usuario, 2026-12-06: «Pisco debe terminar al 100 %, sin omisiones»): SUREXPORT (PA217) va dos
            # veces con dos expedientes, y la segunda solicitud no repetía sus coordenadas; se omitía con 1 900 kW. El
            # mismo cliente en el mismo alimentador está en el mismo predio: toma el punto de su otra fila.
            alim = texto.get('alimentador', '')
            nombre_fila = texto.get('SED') or texto.get('sigla') or texto.get('nombre', '')
            donante = next((c for c in con_punto if c[0] != fila and alim and c[2] == alim
                            and mismo_cliente(nombre_fila, c[1])), None)
            if donante is not None:
                numeros.update(donante[3])
                lat, lon = numeros.get('Lat'), numeros.get('Lon')
                avisos.append(f'{donde}: sin coordenadas; toma las de la fila {donante[0]}, el mismo cliente en {alim}')
        x, y = numeros.get('CoordX'), numeros.get('CoordY')
        tiene_xy = x is not None and y is not None
        if not malo and lat is None and tiene_xy and not source_crs:
            malo = 'CoordX/CoordY sin CRS del perfil: use Lat/Lon o configure el CRS'
        if not malo and not texto.get('barra') and lat is None and not tiene_xy:
            malo = 'sin barra ni coordenadas: indique la barra o Lat/Lon (o CoordX/CoordY)'
        if not malo and not texto.get('alimentador'):
            # 025:RF-45 (usuario, 2026-10-23): una carga sin los datos necesarios se rechaza
            # y se dice, en vez de deducir de qué alimentador es por su barra.
            malo = 'sin alimentador (TRONCAL): indique a qué alimentador pertenece'
        if malo:
            errores.append(f'{donde}: {malo}')
            continue
        fp_fila = numeros.get('FP')
        if numeros.get('Kw') is not None and numeros.get('Kvar') is None and fp_fila is None:
            # 004:RF-70: con Q = 0 la tensión de una carga nueva salía optimista; el FP sale del perfil de la empresa.
            if fp_por_defecto is not None and 0 < fp_por_defecto <= 1:
                fp_fila = float(fp_por_defecto)
                q = numeros['Kw'] * math.sqrt(max(1.0 - fp_fila ** 2, 0.0)) / fp_fila
                avisos.append(f'{donde}: sin kVAR ni FP; se toma el FP {fp_fila:.2f} del perfil de la empresa '
                              f'({q:.1f} kvar)'.replace('.', ','))
            else:
                avisos.append(f'{donde}: sin kVAR ni FP y sin FP en el perfil de la empresa: la carga entra con Q = 0')
        kw, kvar, _kva, fp, _derivada, sin_datos = resolve_power(
            numeros.get('Kw'), numeros.get('Kvar'), numeros.get('(kVA)'), fp_fila)
        conflicto = power_conflict(numeros.get('(kVA)'), numeros.get('FP'), kw, kvar)
        if conflicto:
            errores.append(f'{donde}: {conflicto}. Deje un solo par: Kw y Kvar, Kw y FP, o (kVA) y FP.')
            continue
        if sin_datos and etapas:
            # 030:RF-13: sin total, el total es la suma de sus partes.
            kw, kvar, _kva, fp, _derivada, sin_datos = resolve_power(
                sum(x for _a, x in etapas), numeros.get('Kvar'), None, numeros.get('FP'))
        if sin_datos:
            errores.append(f'{donde}: sin demanda (Kw, o (kVA) y FP)')
            continue
        if etapas and not math.isclose(sum(x for _a, x in etapas), kw, rel_tol=0.01):
            errores.append(f'{donde}: las partes por año suman {sum(x for _a, x in etapas):g} kW y el '
                           f'total es {kw:g} kW (030:RF-14)')
            continue
        kva_instalado = numeros.get('kVA_instalado')
        kva_deducido = not kva_instalado
        if kva_deducido:
            # RF-52: un libro de planificación da la demanda, no el transformador; se toma
            # el normalizado que la cubre y se anota, en vez de rechazar la carga.
            kva_instalado = kva_normalizado(math.hypot(kw, kvar))
            avisos.append(f'{donde}: sin kVA_instalado; se toma {kva_instalado:g} kVA, el '
                          f'normalizado que cubre {math.hypot(kw, kvar):.1f} kVA de demanda; '
                          'con fichas en el perfil, el transformador sale de ellas al crear la '
                          'carga')
        if lat is None and tiene_xy:
            pendientes_xy.append((len(filas), x, y))
        filas.append(CargaNueva(
            sed=sed, hoja=hoja, alimentador=texto.get('alimentador', ''),
            barra=texto.get('barra', ''), lat=lat, lon=lon,
            kva_instalado=float(kva_instalado), kva_deducido=kva_deducido, kw=kw, kvar=kvar, fp=fp,
            tipo_linea=texto.get('tipo_linea', ''), tension_bt_kv=numeros.get('tension_bt_kv'),
            anio_ingreso=int(ingreso) if ingreso is not None else None, etapas=tuple(etapas),
            descripcion=texto.get('nombre', ''),                                     # 093:RF-3
            coord_x=x if tiene_xy else None, coord_y=y if tiene_xy else None,       # 004:RF-74
            expediente=expediente,                                                   # 099:RF-9
            tipo_solicitud=texto.get('tipo_solicitud', ''),                          # 099:RF-14
            origen_nombre=('SED' if texto.get('SED') else 'sigla' if texto.get('sigla')       # 030:RF-29
                           else 'nombre' if texto.get('nombre') else 'fila'),
            grupo_partes=f'{hoja}:{fila}',                                           # 030:RF-30
        ))
    if pendientes_xy:
        # 004:RF-155: sin la vuelta, la fila con la coma corrida llega a la zona de su alimentador, que la corrige o la
        # rechaza con sus propuestas; descartarla aquí dejaba la carga fuera sin decir qué número estaba mal.
        gps = a_wgs84([(x, y) for _i, x, y in pendientes_xy], source_crs, exacto=False)
        for (index, _x, _y), punto in zip(pendientes_xy, gps):
            fila = filas[index]
            if punto is None:
                if not fila.barra:
                    errores.append(f'hoja {hoja}: {fila.sed}: CoordX/CoordY no se pudieron '
                                   f'pasar a GPS con {source_crs}')
                    filas[index] = None  # type: ignore[call-overload]
                continue
            filas[index] = CargaNueva(**{**asdict(fila), 'lat': punto[0], 'lon': punto[1]})
    return [f for f in filas if f is not None], errores


#: 099:RF-2: palabras que no distinguen a un cliente: el tipo de solicitud, la razón social y los conectores.
#: Son del castellano de cualquier libro de solicitudes, no de una empresa.
PALABRAS_GENERICAS = frozenset({
    'su', 'suministro', 'sac', 'saa', 'sa', 'srl', 'scrl', 'eirl', 'sociedad', 'anonima', 'cerrada', 'empresa', 'cliente',
    'de', 'del', 'el', 'la', 'los', 'las', 'y', 'e', 'en', 'a', 'al', 'para', 'con', 'por',
    'distrito', 'provincia', 'departamento', 'region', 'sector', 'nuevo', 'nueva', 'ampliacion', 'carga'})


def palabras_del_cliente(nombre: str) -> frozenset[str]:
    """099:RF-2: lo que distingue a un cliente en su nombre: sin tildes ni signos, sin la potencia
    («1770KW», «1,39 MW») ni números, y sin :data:`PALABRAS_GENERICAS`."""
    import unicodedata

    plano = unicodedata.normalize('NFKD', nombre or '').encode('ascii', 'ignore').decode().lower()
    plano = re.sub(r'\d+(?:[.,]\d+)?\s*(?:kw|kva|mw|mva|kv)\b', ' ', plano)
    palabras = [p for p in re.split(r'[^a-z0-9]+', plano) if p and not p.isdigit()]
    return frozenset(p for p in palabras if p not in PALABRAS_GENERICAS and len(p) > 1)


def _con_compuestas(nombre: str) -> frozenset[str]:
    """Las palabras y las parejas seguidas escritas juntas: «Tierra Larga» también es «tierralarga»."""
    import unicodedata

    plano = unicodedata.normalize('NFKD', nombre or '').encode('ascii', 'ignore').decode().lower()
    plano = re.sub(r'\d+(?:[.,]\d+)?\s*(?:kw|kva|mw|mva|kv)\b', ' ', plano)
    seguidas = [p for p in re.split(r'[^a-z0-9]+', plano) if p and not p.isdigit()]
    return frozenset(seguidas) | frozenset(a + b for a, b in zip(seguidas, seguidas[1:]))


def mismo_cliente(a: str, b: str) -> bool:
    """099:RF-1, RF-2: dos nombres del libro son el mismo cliente si todo lo que distingue al más corto
    está en el otro, contando las palabras que uno escribe juntas y el otro separadas.

    Chincha (2026-11-07): «SU-1770KW-Tierra Larga - Distrito el Camen- Provincia de chincha» (CH_20) y
    «SU-1390KW-TierraLarga-Chincha» (CH_23) son la misma solicitud con otra potencia; a 2,6 km una de
    otra, 040:RF-1 (1 m) no las unía y se creaban las dos.
    """
    pa, pb = palabras_del_cliente(a), palabras_del_cliente(b)
    if not pa or not pb:
        return False
    if pa == pb:
        return True
    corto, largo, nombre_largo = (pa, pb, b) if len(pa) <= len(pb) else (pb, pa, a)
    # 099:RF-2: una sola palabra distintiva no basta. Usuario (2026-11-07): «PREDIO SUBLOTE N°01-FUNDO YANACA»
    # y «YANACA» (NA295) son clientes distintos: un sublote es otra solicitud.
    if len(corto) < 2:
        return False
    return corto <= (largo | _con_compuestas(nombre_largo))


def _mismo_punto(a: dict, b: dict, radio_m: float) -> bool:
    if a.get('lat') is None or b.get('lat') is None or a.get('lon') is None or b.get('lon') is None:
        return False
    la1, lo1, la2, lo2 = map(math.radians, (float(a['lat']), float(a['lon']), float(b['lat']), float(b['lon'])))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 2 * 6371000.0 * math.asin(math.sqrt(h)) <= radio_m


def _expedientes_distintos(a: dict, b: dict) -> bool:
    """099:RF-9: dos filas con expedientes distintos son dos solicitudes, aunque repitan cliente o punto."""
    ea, eb = str(a.get('expediente') or '').strip(), str(b.get('expediente') or '').strip()
    return bool(ea and eb and ea != eb)


#: 099:RF-14 (usuario, 2026-12-07: «la comparación para inserción puede ser en radio de 100 metros: si está una carga
#: nueva, entonces es duplicado», y luego «ponle 25 metros»): dos cargas nuevas del mismo alimentador a esta distancia o menos son la misma. La
#: conexión, en cambio, va precisa en su coordenada (004:RF-76, a 1 m).
RADIO_DUPLICADA_M = 25.0

#: 099:RF-14: el incremento de potencia de un cliente lo dice su descripción, no una columna: «AMPC …», «AMP …»,
#: «AMP. CARGA 75 KW A 297 KW», «AMPLIACION DE CARGA …», «Ampliacion de potencia de 200 a 800 KW», «Incrementar
#: Carga …» (libro v2_1, 2026-12-07), y «SU-<a> a <b> kW-…» (040:RF-14). También en el nombre de DIgSILENT («AMPC_…»).
_INCREMENTO = re.compile(r'^[\s_]*(?:AMPC?|AMPLIACI[OÓ_]N|INCREMENT[A-ZÁÉÍÓÚ]*)(?![A-ZÁÉÍÓÚÑ])', re.IGNORECASE)


#: 099:RF-14: el tipo de solicitud que es un incremento: «Incremento de potencia», «Ampliación de carga/potencia».
_TIPO_INCREMENTO = re.compile(r'INCREMENT|AMPLIACI[OÓ]N\s+DE\s+(?:LA\s+)?(?:CARGA|POTENCIA|DEMANDA)', re.IGNORECASE)


def es_incremento(fila: dict | str) -> bool:
    """099:RF-14: la fila (o el nombre) es un incremento de potencia de un cliente: va junto a su carga, nunca es su
    duplicada."""
    if isinstance(fila, str):
        textos = [fila]
    else:
        if fila.get('ampliacion') or fila.get('incremento'):
            return True
        # El tipo de la solicitud manda cuando el libro lo trae: «MACHU PICCHU FOODS SAC» (AL209) es un incremento de
        # potencia y su descripción no lo dice.
        tipo = str(fila.get('tipo_solicitud') or '').strip()
        if tipo:
            # «Ampliación vigencia de proyecto» es una prórroga del trámite, no más potencia.
            return bool(_TIPO_INCREMENTO.search(tipo))
        textos = [fila.get('descripcion') or '', fila.get('sed') or '']
    # En el nombre de DIgSILENT el punto decimal y los espacios son «_»: «SU-443_12_a_1500_kW-…».
    return any(_INCREMENTO.match(t or '')
               or ampliacion_por_nombre(re.sub(r'(\d)_(\d)', r'\1.\2', t or '').replace('_', ' ')) for t in textos)


def duplicadas_por_cliente(filas: Sequence[dict], radio_m: float = RADIO_DUPLICADA_M) -> dict[str, str]:
    """099:RF-1, RF-3, RF-4: de cada fila que repite el cliente de otra posterior del mismo alimentador del libro,
    por el nombre (:func:`mismo_cliente`) o por el mismo punto (040:RF-1, a ``radio_m`` o menos), la fila que
    queda. Cuenta la última del libro: es la versión vigente de la solicitud (usuario, 2026-11-07: «considera
    uno solo de Tierra Larga, la CH_23; la otra es duplicado», y «la última del libro» también para el mismo
    punto, que cambia 040:RF-1). Una pasada por alimentador, con las filas de ese alimentador nada más."""
    por_alimentador: dict[str, list[dict]] = {}
    for fila in filas:
        por_alimentador.setdefault(str(fila.get('alimentador') or '').strip().upper(), []).append(fila)
    queda: dict[str, str] = {}
    for grupo in por_alimentador.values():
        for i, fila in enumerate(grupo):
            nombre = fila.get('descripcion') or fila.get('sed') or ''
            for posterior in reversed(grupo[i + 1:]):
                if posterior['sed'] == fila['sed'] or _ampliacion_de_la_otra(fila, posterior):
                    continue                                                         # 040:RF-16
                if partes_de_la_misma_fila(fila, posterior):
                    continue                                                         # 030:RF-31
                if es_incremento(fila) or es_incremento(posterior):
                    continue                                                         # 099:RF-14: van las dos
                # 099:RF-14: a ``radio_m`` o menos es la misma carga, aunque cambie el expediente; por el nombre del
                # cliente, solo si no son dos solicitudes (099:RF-9).
                if _mismo_punto(fila, posterior, radio_m) or (not _expedientes_distintos(fila, posterior) and mismo_cliente(
                        nombre, posterior.get('descripcion') or posterior.get('sed') or '')):
                    queda[fila['sed']] = posterior['sed']
                    break
    # La que queda es la última de su cadena (CH_a → CH_b → CH_c: todas van a CH_c).
    for sed in list(queda):
        destino, vistos = queda[sed], {sed}
        while destino in queda and destino not in vistos:
            vistos.add(destino)
            destino = queda[destino]
        queda[sed] = destino
    return queda


def repetidas_del_libro(filas: Sequence[dict], feeders: Sequence[str] = (),
                        radio_m: float = RADIO_DUPLICADA_M) -> list[dict]:
    """099:RF-7: lo que la web enseña al cargar el libro, antes de aplicar: cada fila repetida de los alimentadores
    que se trabajan (todos, sin ``feeders``), la fila que cuenta y por qué (el mismo cliente o el mismo punto).

    Usuario (2026-11-07): «en la web se debe informar al momento de cargar cuáles se repiten de ese alimentador o
    sistema que está trabajando»; hasta entonces solo lo decía el informe de DIgSILENT, después de aplicar."""
    marcados = {str(f).strip().upper() for f in feeders if str(f).strip()}
    por_sed = {f['sed']: f for f in filas}
    out = []
    for sed, vigente in duplicadas_por_cliente(filas, radio_m).items():
        fila, cuenta = por_sed[sed], por_sed[vigente]
        alimentador = str(fila.get('alimentador') or '').strip()
        if marcados and alimentador.upper() not in marcados:
            continue
        out.append({'sed': sed, 'descripcion': fila.get('descripcion') or '', 'kw': fila.get('kw'),
                    'alimentador': alimentador, 'cuenta': vigente, 'cuenta_descripcion': cuenta.get('descripcion') or '',
                    'cuenta_kw': cuenta.get('kw'),
                    'motivo': 'mismo punto' if _mismo_punto(fila, cuenta, radio_m) else 'mismo cliente'})
    return out


def a_wgs84(puntos: Sequence[tuple[float, float]], source_crs: str, *,
            exacto: bool = True) -> list[tuple[float, float] | None]:
    """(x, y) en ``source_crs`` → (lat, lon). ``None`` si un punto no se puede pasar o, con ``exacto``, si no existe en
    ese CRS (no vuelve a sí mismo)."""
    from .registro_modulos import adaptador  # 002 T7 (a): la geografía por su puerto, no por su módulo

    try:
        transformer = adaptador('geografia').make_transformer(source_crs, 'EPSG:4326')
        vuelta = adaptador('geografia').make_transformer('EPSG:4326', source_crs) if exacto else None
    except ImportError:
        return [None] * len(puntos)
    out: list[tuple[float, float] | None] = []
    for x, y in puntos:
        try:
            lon, lat = transformer.transform(x, y)
            x2, y2 = vuelta.transform(lon, lat) if vuelta is not None else (x, y)
        except Exception:  # noqa: BLE001 - un punto malo no tumba el libro
            out.append(None)
            continue
        ok = math.isfinite(lat) and math.isfinite(lon) and -90 <= lat <= 90 and -180 <= lon <= 180
        # 004:RF-155: el punto que no vuelve a sí mismo no existe en ese CRS. Con la coma corrida, Y = 88 874 930 en
        # EPSG:32718 salía a 4 km del alimentador (la proyección lo envuelve) y se aceptaba, o «corregía» a otro valor
        # imposible; la vuelta da 8 891 210, 80 000 km de error. Vale para cualquier CRS proyectado, sin un tope en metros.
        ok = ok and math.isfinite(x2) and math.isfinite(y2) and abs(x2 - x) + abs(y2 - y) <= 1.0
        out.append((lat, lon) if ok else None)
    return out


# --------------------------------------------------------------------------- ubicación (004:RF-72 a RF-79)
#: 004:RF-79: la línea de conexión más larga que esta fracción del radio del alimentador se avisa. Relativa a cada
#: alimentador, como el tope de RF-73: una distancia en metros sería la de una empresa (P13).
FRACCION_LINEA_LARGA = 0.5
#: 004:RF-73: el margen de la zona, en radios del propio alimentador: el tope es su radio más otro tanto (su
#: diámetro). Un dígito de más o de menos, o X/Y o Lat/Lon al revés, mueven el punto cientos o miles de km (SE0001:
#: 7 990 km de PA297, de radio 8,7 km); un cliente legítimo a uno o dos km de un alimentador corto no se rechaza.
MARGEN_ZONA = 1.0

#: 004:RF-153: hasta dónde un punto fuera de la zona de su alimentador es real y se conecta con un tramo nuevo; un dígito
#: de más o de menos en una coordenada lo mueve mucho más lejos. 004:RF-155 (usuario, 2026-12-13: «debe poner a 5 km de
#: radio»): el radio de acción de un alimentador es de 5 km, también para la coma corregida; el perfil puede fijar otro.
ALCANCE_CONEXION_M = 5_000.0
_RADIO_TIERRA_M = 6_371_000.0


def distancia_gps_m(a: tuple[float, float], b: tuple[float, float]) -> float:
    """Distancia de círculo máximo entre dos (lat, lon), en metros."""
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 2 * _RADIO_TIERRA_M * math.asin(min(1.0, math.sqrt(h)))


def numero_es(valor: float, decimales: int = 1) -> str:
    """«8 476 517», «374 207,8»: como los escribe el operador, con espacio de miles y coma decimal."""
    if abs(valor - round(valor)) < 1e-9:
        texto = f'{round(valor):,}'
    else:
        texto = f'{valor:,.{decimales}f}'
    return texto.replace(',', ' ').replace('.', ',')


def distancia_es(metros: float) -> str:
    """«312 m», «2,4 km», «7 960 km»."""
    if metros >= 10_000:
        return f'{numero_es(round(metros / 1000))} km'
    if metros >= 1_000:
        return f'{numero_es(round(metros / 1000, 1))} km'
    return f'{numero_es(round(metros))} m'


@dataclass(frozen=True)
class ZonaAlimentador:
    """Los nodos de media de un alimentador con GPS, su centro y su radio (004:RF-72, RF-73).

    El radio es la mayor distancia de un nodo al centro: la extensión del propio alimentador. Un punto más lejos de su
    nodo más cercano que el radio más :data:`MARGEN_ZONA` radios está fuera de la zona; el tope del perfil, si lo hay,
    manda.
    """

    alimentador: str
    nodos: tuple[tuple[str, float, float], ...]
    centro: tuple[float, float]
    radio_m: float
    tope_m: float | None
    tope_del_perfil: bool = False
    fuente: str = ''

    def cercano(self, punto: tuple[float, float]) -> tuple[str, float]:
        return min(((n, distancia_gps_m((la, lo), punto)) for n, la, lo in self.nodos), key=lambda x: (x[1], x[0]))

    def dentro(self, distancia_m: float) -> bool:
        return self.tope_m is None or distancia_m <= self.tope_m


def zona_del_alimentador(alimentador: str, nodos: Sequence[tuple[str, Any, Any]],
                         tope_perfil_m: float | None = None, fuente: str = '') -> ZonaAlimentador | None:
    """La zona de RF-73; ``None`` sin ningún nodo con GPS válido. Un alimentador de un solo punto no tiene radio: sin
    tope del perfil no se rechaza por él, solo se mide."""
    buenos = []
    for n, la, lo in nodos:
        try:
            la, lo = float(la), float(lo)
        except (TypeError, ValueError):
            continue
        if math.isfinite(la) and math.isfinite(lo) and -90 <= la <= 90 and -180 <= lo <= 180:
            buenos.append((str(n), la, lo))
    if not buenos:
        return None
    centro = (sum(x[1] for x in buenos) / len(buenos), sum(x[2] for x in buenos) / len(buenos))
    radio = max(distancia_gps_m(centro, (la, lo)) for _n, la, lo in buenos)
    del_perfil = isinstance(tope_perfil_m, (int, float)) and not isinstance(tope_perfil_m, bool) and tope_perfil_m > 0
    tope = (float(tope_perfil_m) if del_perfil  # type: ignore[arg-type]
            else (radio * (1.0 + MARGEN_ZONA) if radio > 0 else None))
    return ZonaAlimentador(alimentador, tuple(buenos), centro, radio, tope, del_perfil, fuente)


def nodos_de_la_geografia(ruta: Path | str) -> list[tuple[str, Any, Any]]:
    """(nombre, lat, lon) de los nodos de un ``<alimentador>_geography.json`` de la conversión: los nodos de la red de
    media, con el nombre que tienen sus barras en el DGS."""
    import json

    return _nodos_de(json.loads(Path(ruta).read_text(encoding='utf-8')))


def _nodos_de(datos: dict) -> list[tuple[str, Any, Any]]:
    return [(str(n), p.get('lat'), p.get('lon')) for n, p in sorted((datos.get('nodes') or {}).items())
            if isinstance(p, dict)]


def pertenencia_del_dgs(lineas: Iterable[str]) -> dict[str, list[str]]:
    """Barra → alimentadores del DGS de una red unida, desde la cabecera de cada uno (004:RF-120).

    La cabecera es la barra del cubículo de su ``ElmFeeder`` o, si ese cubículo está en la barra de la SET (la red unida
    por SET, 022:RF-14), el otro extremo de su interruptor de cabecera. Desde ella se recorren los tramos, acopladores y
    transformadores cerrados (098:RF-16), sin entrar en una barra con red externa, en la barra de SET de otro
    alimentador ni en otra cabecera: los enlaces entre alimentadores van abiertos (combine) y no se cruzan. Para las
    geografías unidas de antes de RF-120, que no dicen la pertenencia: Nasca (2026-12-03) no se reconvierte para esto.
    """
    from collections import deque

    from ..dominio.transferencia_operador import red_del_dgs

    lineas = list(lineas)
    red = red_del_dgs(lineas)
    terminales: dict[str, str] = {}
    cubiculos: dict[str, tuple[str, str]] = {}
    clases: dict[str, tuple[str, str]] = {}
    feeders: list[tuple[str, str]] = []
    xnets: set[str] = set()
    tabla, campos = None, []
    for linea in lineas:
        if linea.startswith('$$'):
            partes = linea.strip()[2:].split(';')
            tabla, campos = partes[0], [x.split('(')[0].replace(':MATRIX', '') for x in partes[1:]]
            continue
        texto = linea.strip()
        if tabla is None or not texto or texto.startswith('*'):
            continue
        fila = dict(zip(campos, texto.split(';')))
        fid = fila.get('FID') or ''
        if not fid:
            continue
        clases[fid] = (tabla, fila.get('loc_name') or '')
        if tabla == 'ElmTerm':
            terminales[fid] = fila.get('loc_name') or ''
        elif tabla == 'StaCubic':
            cubiculos[fid] = (fila.get('fold_id') or '', fila.get('obj_id') or '')
        elif tabla == 'ElmFeeder':
            feeders.append((fila.get('loc_name') or '', fila.get('obj_id') or ''))
        elif tabla == 'ElmXnet':
            xnets.add(fid)
    con_red = {terminales[b] for b, obj in cubiculos.values() if obj in xnets and b in terminales}
    vecinos: dict[str, set[str]] = {}
    for (clase, nombre), (a, b) in red.ramas.items():
        if nombre in red.abiertos.get(clase, ()):
            continue
        vecinos.setdefault(a, set()).add(b)
        vecinos.setdefault(b, set()).add(a)
    cabeceras: dict[str, str] = {}
    barras_de_feeder: set[str] = set()
    for nombre, cub in feeders:
        barra_fid, obj = cubiculos.get(cub, ('', ''))
        barra = terminales.get(barra_fid)
        if not nombre or barra is None:
            continue
        clase, nombre_obj = clases.get(obj, ('', ''))
        extremos = red.ramas.get((clase, nombre_obj)) if clase == 'ElmCoup' else None
        if barra in con_red and extremos is not None:
            barras_de_feeder.add(barra)
            barra = extremos[1] if extremos[0] == barra else extremos[0]
        cabeceras[nombre] = barra
    frontera = con_red | barras_de_feeder | set(cabeceras.values())
    out: dict[str, set[str]] = {}
    for nombre, cabecera in sorted(cabeceras.items()):
        vistos, cola = {cabecera}, deque([cabecera])
        while cola:
            for m in sorted(vecinos.get(cola.popleft(), ())):
                if m not in vistos and (m not in frontera or m == cabecera):
                    vistos.add(m)
                    cola.append(m)
        for n in vistos:
            out.setdefault(n, set()).add(nombre)
    return {n: sorted(fs) for n, fs in sorted(out.items())}


def nodos_del_alimentador(ruta: Path | str, alimentador: str) -> list[tuple[str, Any, Any]] | None:
    """Los nodos de ``alimentador`` en la geografía ``ruta`` (004:RF-119, RF-120); ``None`` si no se sabe cuáles son.

    La geografía propia del alimentador da todos sus nodos. La de una red unida da solo los suyos: por la pertenencia
    que escribe la conversión o, en una de antes, por la que se deduce del DGS de la misma conversión
    (:func:`pertenencia_del_dgs`). Sin ninguna de las dos, ``None``: la zona no se arma con el sistema entero (Nasca,
    2026-12-03, radio de 172 km); la mide el guion con las barras del alimentador en DIgSILENT (RF-75)."""
    import json

    ruta = Path(ruta)
    datos = json.loads(ruta.read_text(encoding='utf-8'))
    nodos = _nodos_de(datos)
    clave = str(alimentador).strip().upper()
    propio = str(datos.get('feeder') or '').strip().upper()
    # La geografía de un solo alimentador: la suya por su nombre, o una sin «feeder» (la de antes, siempre de uno).
    if (propio == clave or not propio
            or ruta.name.upper() == f'{clave}_GEOGRAPHY.JSON') and not datos.get('alimentadores_de_nodo'):
        return nodos
    de = datos.get('alimentadores_de_nodo')
    if not isinstance(de, dict):
        dgs = ruta.with_name(ruta.name.removesuffix('_geography.json') + '.dgs')
        if not dgs.is_file():
            return None
        # El DGS va en la página de códigos de DIgSILENT (022:RF-9) y sus nombres, recortados a 40 caracteres.
        de = pertenencia_del_dgs(dgs.read_text(encoding='cp1252', errors='replace').splitlines())
    propios = [(n, la, lo) for n, la, lo in nodos
               if clave in {str(f).strip().upper() for f in (de.get(n) or de.get(n[:40]) or ())}]
    return propios or None


#: 040:RF-14: «SU-<a> a <b> kW-<cliente>-<lugar>», como lo escribe un libro de solicitudes: con o sin «SU-», con punto
#: o coma decimal, con «kW» tras <a> o no. «SU-480KWa1000KW-…» también.
_AMPLIACION = re.compile(r'^\s*(?:SU\s*[-–]\s*)?(?P<a>\d+(?:[.,]\d+)?)\s*(?:kw)?\s*a\s*(?P<b>\d+(?:[.,]\d+)?)\s*kw'
                         r'\s*[-–]\s*(?P<resto>.+?)\s*$', re.IGNORECASE)


def ampliacion_por_nombre(nombre: str) -> dict | None:
    """040:RF-14: la ampliación que dice el nombre de una fila: su cliente, la potencia de antes, la de después y el
    incremento; ``None`` si el nombre no es de una ampliación o <b> no pasa de <a>.

    Nasca (2026-12-03): «SU-1790.15 a 3077.54 kW-<cliente> SRL-<lugar>-<ciudad>» trae 1 287,39 kW, el incremento, y
    se creó como carga nueva aparte, con una SED y 55 km de línea, aunque su cliente tenía otra fila en el alimentador."""
    m = _AMPLIACION.match(nombre or '')
    if m is None:
        return None
    antes, despues = (float(m.group(k).replace(',', '.')) for k in ('a', 'b'))
    partes = [p.strip() for p in re.split(r'\s*[-–]\s*', m.group('resto')) if p.strip()]
    if despues <= antes or not partes:
        return None
    return {'cliente': partes[0], 'lugar': partes[1:], 'kw_antes': antes, 'kw_despues': despues,
            'incremento_kw': round(despues - antes, 6)}


def ampliaciones_por_nombre(filas: list[dict]) -> tuple[list[dict], list[str]]:
    """040:RF-15, RF-16: cada ampliación por su nombre (RF-14), en el punto de la fila de su cliente en su alimentador.

    El cliente se compara con :func:`mismo_cliente` (099:RF-2), sin otro normalizador. Con esa fila, la ampliación
    toma su punto (Lat/Lon y CoordX/CoordY) y lo dice; sin ella, sigue con sus coordenadas y la zona decide (RF-17). En
    las dos queda ``ampliacion`` en la fila, con ``de`` (la fila de su cliente o ``None``). Devuelve ``(filas, avisos)``
    sin cambiar las demás filas."""
    de_cada = {i: a for i, f in enumerate(filas)
               if (a := ampliacion_por_nombre(f.get('sed') or '') or ampliacion_por_nombre(f.get('descripcion') or ''))}
    salida: list[dict] = []
    avisos: list[str] = []
    for i, fila in enumerate(filas):
        a = de_cada.get(i)
        if a is None:
            salida.append(fila)
            continue
        suyo = str(fila.get('alimentador') or '').strip().upper()
        ref = next((g for j, g in enumerate(filas)
                    if j != i and j not in de_cada and str(g.get('alimentador') or '').strip().upper() == suyo
                    and g.get('lat') is not None and g.get('lon') is not None
                    and mismo_cliente(a['cliente'], g.get('descripcion') or g.get('sed') or '')), None)
        cifras = (f"de {numero_es(a['kw_antes'], 2)} a {numero_es(a['kw_despues'], 2)} kW "
                  f"({numero_es(a['incremento_kw'], 2)} kW más)")
        if ref is None:
            salida.append({**fila, 'ampliacion': {**a, 'de': None}})
            avisos.append(f"{fila['sed']}: ampliación de {a['cliente']} {cifras}, sin otra fila suya en "
                          f"{fila.get('alimentador') or 'su alimentador'}: se ubica por sus coordenadas.")
            continue
        libro = {k: fila.get(k) for k in ('lat', 'lon', 'coord_x', 'coord_y')}
        lejos = (f", a {distancia_es(distancia_gps_m((float(fila['lat']), float(fila['lon'])), (float(ref['lat']), float(ref['lon']))))} del que traía el libro"
                 if fila.get('lat') is not None and fila.get('lon') is not None else '')
        salida.append({**fila, 'lat': ref['lat'], 'lon': ref['lon'], 'coord_x': ref.get('coord_x'),
                       'coord_y': ref.get('coord_y'), 'ampliacion': {**a, 'de': ref['sed'], 'punto_del_libro': libro}})
        avisos.append(f"{fila['sed']}: ampliación de {a['cliente']} {cifras}: va en el punto de {ref['sed']} "
                      f"({fila.get('alimentador')}){lejos}; no se crea una SED en las coordenadas del libro.")
    return salida, avisos


def _ampliacion_de_la_otra(a: dict, b: dict) -> bool:
    """040:RF-16: una ampliación por su nombre y la fila de su cliente, en el mismo punto, no son repetidas."""
    return any((x.get('ampliacion') or {}).get('de') == y.get('sed') for x, y in ((a, b), (b, a)))


def _variantes_de_un_digito(valor: float) -> list[float]:
    """Cada número con un dígito de más o de menos en su parte entera (004:RF-74): «476517» → «8476517», «47651»…"""
    signo = -1.0 if valor < 0 else 1.0
    texto = f'{abs(valor):.6f}'.rstrip('0').rstrip('.')
    entero, _, dec = texto.partition('.')
    enteros: set[str] = set()
    for i in range(len(entero) + 1):
        for d in '0123456789':
            enteros.add(entero[:i] + d + entero[i:])
    for i in range(len(entero)):
        enteros.add(entero[:i] + entero[i + 1:])
    enteros = {e for e in enteros if e and e != entero and not (len(e) > 1 and e[0] == '0')}
    return sorted(signo * float(e + ('.' + dec if dec else '')) for e in enteros)


def propuestas_de_ubicacion(fila: dict, zona: ZonaAlimentador, a_gps=None) -> list[dict]:
    """Las correcciones probables que dejan el punto dentro de la zona, de la más cercana a un nodo a la más lejana.

    Con CoordX/CoordY (y ``a_gps``, que pasa una lista de (x, y) a (lat, lon) con el CRS del perfil): un dígito de más
    o de menos en X o en Y, y X e Y intercambiadas. Con Lat/Lon: Lat y Lon intercambiadas. Nunca se aplican (RF-74)."""
    candidatos: list[tuple[dict, tuple[float, float] | None]] = []
    x, y = fila.get('coord_x'), fila.get('coord_y')
    if x is not None and y is not None and a_gps is not None:
        x, y = float(x), float(y)
        xy: list[tuple[dict, tuple[float, float]]] = []
        for v in _variantes_de_un_digito(y):
            xy.append(({'campo': 'CoordY', 'texto': f'Y = {numero_es(v)}', 'cambios': {'CoordY': v}}, (x, v)))
        for v in _variantes_de_un_digito(x):
            xy.append(({'campo': 'CoordX', 'texto': f'X = {numero_es(v)}', 'cambios': {'CoordX': v}}, (v, y)))
        xy.append(({'campo': 'CoordX/CoordY',
                    'texto': f'X e Y intercambiadas (X {numero_es(y)}; Y {numero_es(x)})',
                    'cambios': {'CoordX': y, 'CoordY': x}}, (y, x)))
        gps = a_gps([p for _c, p in xy])
        candidatos += [(c, g) for (c, _p), g in zip(xy, gps)]
    elif fila.get('lat') is not None and fila.get('lon') is not None:
        la, lo = float(fila['lat']), float(fila['lon'])
        if -90 <= lo <= 90:
            candidatos.append(({'campo': 'Lat/Lon',
                                'texto': f'Lat y Lon intercambiadas (Lat {numero_es(lo, 6)}; Lon {numero_es(la, 6)})',
                                'cambios': {'Lat': lo, 'Lon': la}}, (lo, la)))
    alcance = zona.radio_m + (zona.tope_m or 0.0)
    out = []
    for c, g in candidatos:
        # Primero contra el centro, que es barato: con miles de nodos y ~150 candidatos no hace falta medir cada uno
        # contra todos para descartar los que caen a cientos de km.
        if g is None or distancia_gps_m(zona.centro, g) > alcance:
            continue
        nodo, d = zona.cercano(g)
        if zona.dentro(d):
            out.append({**c, 'lat': g[0], 'lon': g[1], 'nodo': nodo, 'distancia_m': round(d, 1)})
    return sorted(out, key=lambda c: (c['distancia_m'], c['texto']))


#: 004:RF-155: las escalas de una coordenada con la coma perdida o de más (un número entero sin sus decimales, o un
#: decimal de más); más allá ya no es un error de escritura sino otro número.
ESCALAS_DE_LA_COMA = (0.1, 0.01, 0.001, 10.0)


def _coma_desplazada(fila: dict, zona: ZonaAlimentador, a_gps=None) -> dict | None:
    """004:RF-155: la única corrección de la coma de X, de Y o de las dos que deja el punto dentro de la zona de su
    alimentador; ``None`` si no hay ninguna o hay más de una (entonces la dicen las propuestas, RF-74)."""
    x, y = fila.get('coord_x'), fila.get('coord_y')
    if x is None or y is None or a_gps is None:
        return None
    x, y = float(x), float(y)
    candidatos = [(x * e, y) for e in ESCALAS_DE_LA_COMA] + [(x, y * e) for e in ESCALAS_DE_LA_COMA] + \
                 [(x * e, y * f) for e in ESCALAS_DE_LA_COMA for f in ESCALAS_DE_LA_COMA]
    # Con RF-153, un punto real a pocos km se conecta con un tramo nuevo: la coma corregida vale igual dentro de ese
    # alcance. Dos escalas distintas caen a cientos de km una de otra, así que la corrección sigue sin ser ambigua.
    alcance = zona.radio_m + (zona.tope_m or 0.0) if zona.tope_del_perfil else max(zona.radio_m, ALCANCE_CONEXION_M)
    dentro = []
    for (cx, cy), g in zip(candidatos, a_gps(candidatos)):
        if g is None or distancia_gps_m(zona.centro, g) > alcance + zona.radio_m:
            continue
        _nodo, d = zona.cercano(g)
        if zona.dentro(d) or (not zona.tope_del_perfil and d <= ALCANCE_CONEXION_M):
            dentro.append((cx, cy, g))
    if len(dentro) != 1:
        return None
    cx, cy, g = dentro[0]
    partes = ([f'X = {numero_es(cx)}'] if cx != x else []) + ([f'Y = {numero_es(cy)}'] if cy != y else [])
    return {'antes': _punto_escrito(fila), 'texto': ' e '.join(partes),
            'cambios_fila': {'coord_x': cx, 'coord_y': cy, 'lat': float(g[0]), 'lon': float(g[1])}}


def _punto_escrito(fila: dict) -> str:
    if fila.get('coord_x') is not None and fila.get('coord_y') is not None:
        return f"(X {numero_es(float(fila['coord_x']))}; Y {numero_es(float(fila['coord_y']))})"
    return f"(Lat {numero_es(float(fila['lat']), 6)}; Lon {numero_es(float(fila['lon']), 6)})"


def verificar_ubicacion(fila: dict, zona: ZonaAlimentador, a_gps=None) -> dict:
    """La ubicación de una carga nueva frente a la zona de su alimentador (004:RF-72 a RF-74).

    Devuelve el nodo más cercano, su distancia, el radio y, si queda fuera, ``fuera``, las ``propuestas`` y el
    ``mensaje`` del error, con la mejor propuesta y lo que quedaría."""
    punto = (float(fila['lat']), float(fila['lon']))
    nodo, d = zona.cercano(punto)
    # 004:RF-155: el punto escrito que no existe en el CRS (la proyección lo envuelve: Y = 88 874 930 caía a 4 km de su
    # alimentador) no está en ninguna parte: queda fuera, y la coma se corrige o se propone.
    existe = not (a_gps is not None and fila.get('coord_x') is not None and fila.get('coord_y') is not None
                  and a_gps([(float(fila['coord_x']), float(fila['coord_y']))])[0] is None)
    out: dict[str, Any] = {
        'alimentador': zona.alimentador, 'nodo': nodo, 'distancia_m': round(d, 1) if existe else None,
        'radio_m': round(zona.radio_m, 1), 'tope_m': round(zona.tope_m, 1) if zona.tope_m is not None else None,
        'tope_del_perfil': zona.tope_del_perfil, 'fuente': zona.fuente, 'fuera': not (existe and zona.dentro(d))}
    if not existe:
        corregida = _coma_desplazada(fila, zona, a_gps)
        if corregida is not None:
            fila.update(corregida['cambios_fila'])
            nuevo = verificar_ubicacion(fila, zona, None)
            nuevo['corregida'] = corregida['texto']
            nuevo['mensaje'] = (f'{fila["sed"]}: el punto {corregida["antes"]} no existe en el sistema de coordenadas '
                                f'de la empresa; con la coma en su sitio ({corregida["texto"]}) se toma ese punto. '
                                + str(nuevo.get('mensaje') or ''))
            return nuevo
        propuestas = propuestas_de_ubicacion(fila, zona, a_gps)
        out['propuestas'] = propuestas[:3]
        texto = f'{fila["sed"]}: el punto {_punto_escrito(fila)} no existe en el sistema de coordenadas de la empresa'
        if propuestas:
            p = propuestas[0]
            texto += (f'; ¿quiso decir {p["texto"]}? Quedaría a {distancia_es(p["distancia_m"])} del nodo {p["nodo"]}. '
                      'Corríjalo y vuelva a revisar: no se cambia solo.')
        else:
            texto += ': revise las coordenadas.'
        out['mensaje'] = texto
        return out
    if not out['fuera']:
        out['mensaje'] = f'{fila["sed"]}: a {distancia_es(d)} del nodo {nodo} de {zona.alimentador}.'
        return out
    corregida = _coma_desplazada(fila, zona, a_gps)
    if corregida is not None:
        # 004:RF-155 (usuario, 2026-12-13: «debe estar en las coordenadas del radio de acción de su alimentador; corrige
        # esa coordenada»). CABLES BRANDE S.A.C. (PE106, Chincha) traía Y = 851 269 934, a 2 945 km: la coma de
        # 8 512 699,34 se perdió al escribirla. Mover la coma no inventa un punto: si una sola potencia de diez lo deja
        # dentro de la zona de su alimentador, es ese; con varias posibles, solo se propone.
        fila.update(corregida['cambios_fila'])
        nuevo = verificar_ubicacion(fila, zona, None)
        nuevo['corregida'] = corregida['texto']
        nuevo['mensaje'] = (f'{fila["sed"]}: el punto {corregida["antes"]} quedaba a {distancia_es(d)} de '
                            f'{zona.alimentador}; con la coma en su sitio ({corregida["texto"]}) se toma ese punto. '
                            + str(nuevo.get('mensaje') or ''))
        return nuevo
    if not zona.tope_del_perfil and d <= ALCANCE_CONEXION_M:
        # 004:RF-153: un dígito de más o de menos mueve el punto decenas de km o más; uno a pocos km de su alimentador
        # es un punto real, y la carga entra con todas las demás. Fundo los Brujos (SL201, Ica, 2026-12-12), 4,3 MW a
        # 4,8 km de un alimentador pequeño, quedaba fuera con la propuesta Y = 48 435 084, que no es ninguna coordenada.
        out.update(fuera=False, lejos=True, mensaje=(
            f'{fila["sed"]}: a {distancia_es(d)} del nodo {nodo} de {zona.alimentador}, más lejos que el propio '
            f'alimentador: se conecta con un tramo nuevo desde ese nodo.'))
        return out
    propuestas = propuestas_de_ubicacion(fila, zona, a_gps)
    out['propuestas'] = propuestas[:3]
    texto = f'{fila["sed"]}: el punto {_punto_escrito(fila)} queda a {distancia_es(d)} de {zona.alimentador}'
    if propuestas:
        p = propuestas[0]
        texto += (f'; ¿quiso decir {p["texto"]}? Quedaría a {distancia_es(p["distancia_m"])} del nodo {p["nodo"]}. '
                  'Corríjalo y vuelva a revisar: no se cambia solo.')
    else:
        limite = (f'el tope del perfil, {distancia_es(zona.tope_m or 0.0)}' if zona.tope_del_perfil
                  else f'el tamaño del propio alimentador (radio de {distancia_es(zona.radio_m)})')
        texto += f', más que {limite}: revise las coordenadas.'
    out['mensaje'] = texto
    return out


def verificar_ubicaciones(filas: list[dict], zonas: dict[str, ZonaAlimentador | None],
                          a_gps=None) -> tuple[list[dict], list[dict]]:
    """Las filas del plan con coordenadas, medidas contra la zona de su alimentador antes de ir a DIgSILENT (RF-72).

    Devuelve ``(filas que siguen, cada una con su ubicacion; rechazadas)``. Una fila sin coordenadas, o de un
    alimentador sin geografía, sigue sin ``ubicacion``: la mide el guion con las barras de DIgSILENT (RF-75)."""
    por_nombre = {str(f).strip().upper(): z for f, z in zonas.items() if z is not None}
    siguen, rechazadas = [], []
    for fila in filas:
        zona = por_nombre.get(str(fila.get('alimentador') or '').strip().upper())
        if zona is None or fila.get('lat') is None or fila.get('lon') is None:
            siguen.append(fila)
            continue
        u = verificar_ubicacion(fila, zona, a_gps)
        amp = fila.get('ampliacion') or {}
        if u['fuera'] and amp and not amp.get('de'):
            # 040:RF-17: una ampliación sin otra fila de su cliente en el alimentador no se crea como carga nueva
            # aparte con el punto lejos (Nasca, 2026-12-03: 55 km de línea); el operador corrige el punto o el libro.
            u = {**u, 'mensaje': (f"{fila['sed']}: ampliación de {amp['cliente']} sin otra carga suya en "
                                  f"{fila.get('alimentador')}. {u['mensaje']}")}
        if u['fuera']:
            rechazadas.append({'sed': fila['sed'], 'hoja': fila.get('hoja'), **u})
        else:
            siguen.append({**fila, 'ubicacion': u})
    return siguen, rechazadas


# --------------------------------------------------------------------------- plan
def armar_plan(
    *,
    project: str,
    feeders: Sequence[str],
    demandas: Lectura | None,
    nuevas: Lectura | None,
    costos: dict | None = None,
    tec: dict | None = None,
    ahora: datetime | None = None,
    carpeta: str | None = None,
    base: dict | None = None,
    minima_m: float | None = None,
) -> dict[str, Any]:
    """El plan que recibe ``tools/cargas_pf.py``. Igual para uno que para varios (RF-5).

    ``project`` es la ruta del proyecto dentro de ``carpeta``, la de importación de
    DIgSILENT (spec 005, RF-16): dos proyectos con el mismo nombre en subcarpetas
    distintas son dos proyectos.

    ``base`` es el ajuste a la máxima sobre el que se integra (spec 007, RF-1): sus
    variaciones, una por alimentador ajustado, forman con las demandas del envío el
    estado sin proyecto. La lee la web del trabajo del ajuste (``services.base_del_ajuste``).

    ``minima_m`` es la distancia mínima de la spec 016 (RF-20, RF-73): una carga cuyo punto
    de la troncal queda más cerca de una barra se engancha en ella sin partir el tramo.
    """
    if minima_m is not None and (not isinstance(minima_m, (int, float)) or minima_m < 0):
        raise LoadTemplateError(f'La distancia mínima tiene que ser un número de metros, 0 o más: '
                                f'{minima_m!r}.')
    elegidos = list(dict.fromkeys(f.strip() for f in feeders if f and f.strip()))
    if not project.strip():
        raise LoadTemplateError('Elija el proyecto de DIgSILENT.')
    if not elegidos:
        raise LoadTemplateError('Elija al menos un alimentador.')
    if demandas is None and nuevas is None:
        raise LoadTemplateError('Suba el libro de demandas, el de cargas nuevas o los dos.')
    stamp = (ahora or datetime.now()).strftime('%Y%m%d_%H%M%S')
    errores = list((demandas.errores if demandas else []) + (nuevas.errores if nuevas else []))
    plan = {
        'schema': SCHEMA,
        'project': project.strip(),
        'folder': carpeta,
        'feeders': elegidos,
        'stamp': stamp,
        # El guion añade un sufijo si ya existe (spec 004, RF-4). Las demandas van en su
        # propia variación y cada carga nueva en la suya, que el guion nombra con su SED y
        # su alimentador cuando sabe a cuál se conecta (spec 007, RF-9, RF-10, RF-19).
        'variacion': f'Demandas_{stamp}',
        'variacion_demandas': f'Demandas_{stamp}',
        'demandas': [d.para_pf() for d in (demandas.filas if demandas else [])],
        'nuevas': [n.para_pf() for n in (nuevas.filas if nuevas else [])],
        # 099:RF-13: el bloque de cargas nuevas de cada alimentador marcado es el del libro.
        'filas_del_libro': list(getattr(nuevas, 'del_libro', None) or []),
        'omitidas_por_el_operador': list(demandas.omitidas) if demandas else [],
        'sin_datos': list(demandas.sin_datos) if demandas else [],
        'row_errors': errores,
        'costos': costos,
        'tec': tec,
        'minima_m': minima_m,
    }
    plan['aplicable'] = bool(plan['demandas'] or plan['nuevas'])
    plan['base'] = base or None
    plan['avisos'] = _avisos_de_la_base(base) + list(nuevas.avisos if nuevas else [])
    plan['calibradas_cambiadas'] = _calibradas_cambiadas(base, plan['demandas'])
    return plan


def _avisos_de_la_base(base: dict | None) -> list[str]:
    """Lo que el operador debe saber de la base antes de aplicar (spec 007, RF-5, RF-34, RF-37)."""
    if not base:
        return ['Sin base del ajuste: se aplica sobre las variaciones que estén activas en el '
                'proyecto.']
    avisos = []
    for a in base.get('ajustes') or []:
        if a.get('cuadrado'):
            continue
        # 007:RF-37: el aviso dice lo que pasó, con el estado y el motivo del informe. Con solo «no cuadró», SI114 de
        # PI(1) (SOLO_RED: una línea sin SED) y LL203 de NA(1) (cuadró en kW, falló por las escaladas casi en cero) se
        # leían como un error en la cabecera (11-12).
        estado, motivo = a.get('status'), (a.get('motivo') or '').strip()
        if len(motivo) > 300:                                # el de LL203 lista 127 SED: el informe lo trae entero
            motivo = motivo[:300].rsplit(' ', 1)[0] + '… (vea el informe de la calibración).'
        desvio = (a.get('desvio') or {}).get('kw')
        if estado == 'SOLO_RED':
            avisos.append(f"{a['feeder']} no tiene SED que calibrar (solo red): se usa como está.")
        elif estado == 'FUERA_DE_SERVICIO':
            avisos.append(f"{a['feeder']} está sin medición de cabecera válida: se usa con su demanda, sin calibrar.")
        elif motivo:
            avisos.append(f"El ajuste de {a['feeder']} no se validó: {motivo} Se usa igual como base.")
        else:
            error = f' (error en la cabecera {desvio:+.2%})' if isinstance(desvio, (int, float)) else ''
            avisos.append(f"El ajuste de {a['feeder']} no cuadró{error}: se usa igual como base.")
    for x in base.get('excluidos') or []:
        avisos.append(f"{x['feeder']} queda fuera de la base: {x['motivo']}.")
    return avisos


def _calibradas_cambiadas(base: dict | None, demandas: list[dict]) -> list[dict]:
    """SED que el ajuste calibró y que el libro de demandas cambia (spec 007, RF-20, RF-21)."""
    calibradas = (base or {}).get('sed') or {}
    out = []
    for d in demandas:
        c = calibradas.get(d['sed'])
        if c is not None:
            out.append({'sed': d['sed'], 'feeder': c.get('feeder'),
                        'calibrada': {'kw': c.get('kw'), 'kvar': c.get('kvar')},
                        'libro': {'kw': d['kw'], 'kvar': d['kvar']}})
    return out


# --------------------------------------------------------------------------- plantillas
def escribir_plantilla(tipo: str, destino: Path) -> Path:
    """Plantilla vacía de demandas (``tipo='demandas'``) o de cargas nuevas (``'nuevas'``)."""
    columnas = {'demandas': DEMANDA_COLUMNS, 'nuevas': NUEVA_COLUMNS}[tipo]
    destino = Path(destino)
    destino.parent.mkdir(parents=True, exist_ok=True)
    if destino.suffix.lower() == '.csv':
        with destino.open('w', encoding='utf-8-sig', newline='') as fh:
            csv.writer(fh, delimiter=';').writerow(columnas)
        return destino
    from openpyxl import Workbook

    wb = Workbook()
    hoja = wb.active
    hoja.title = 'cargas'
    hoja.append(list(columnas))
    wb.save(destino)
    return destino

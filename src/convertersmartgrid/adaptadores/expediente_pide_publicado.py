"""El expediente publicado de un PIDE vigente, leído como antecedente del nuevo (116:RF-25, RF-26).

Por qué (usuario, 2026-12-09): el PIDE nuevo parte del aprobado (spec 116), y del aprobado se registraba solo el libro de
la cartera (072:RF-77, RF-80). El expediente que publica el regulador trae además los formatos F01 a F15 de la Norma
Criterios y Metodología de Planificación para la Elaboración del Plan de Inversión en Distribución Eléctrica
(prepublicada), Anexo, capítulo 4, y los modelos de DIgSILENT del estudio. Este lector dice qué trae cada uno, sin
suponer lo que falta.

Reutiliza, sin copiar su lógica: el lector común de libros (``demanda_medida.abrir_libro``, python-calamine, solo
lectura) para .xlsx, .xlsm, .xls y .xlsb; un libro dentro de un ZIP se lee desde el ZIP, en memoria, sin extraerlo a
disco; y la lectura de la cartera del PIDE aprobado (``antecedentes.leer_cartera``). Los modelos de DIgSILENT (.pfd,
.dgs) entran como referencia: su huella, sin abrirlos ni arrancar DIgSILENT.

Las fuentes oficiales solo se leen: nada de COM ni de escritura en su carpeta. Lo que un formato no trae (el expediente
no lo publica con su nombre, el libro no se abre, todas sus hojas están vacías) queda como hueco con su motivo, nunca
supuesto ni como cero. Ningún nombre de empresa ni ruta de datos en el código: todo llega por argumentos.
"""
from __future__ import annotations

import hashlib
import io
import re
import unicodedata
import zipfile
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

from ..aplicacion.antecedentes import AntecedenteError, leer_cartera
from ..aplicacion.demanda_medida import DemandaError, abrir_libro
from ..dominio.util import cuenta, sha256_file

ESQUEMA = 'csg-expediente-pide-publicado-v1'
FORMATOS = tuple(range(1, 16))
LIBROS = ('.xlsx', '.xlsm', '.xls', '.xlsb')
MODELOS = ('.pfd', '.dgs')
#: Celdas de la cabecera que se guardan por hoja: bastan para reconocer el formato sin volcar el libro.
CELDAS_CABECERA = 30
#: Un formato por el nombre de su fichero («FORMATO 10 …», «Formato N° 7», «F-03»), nunca por el de su carpeta
#: («Formatos N° 08 al N° 15» no es el formato 8). Los del PIT (F-100, F-205, F-300) no casan: llevan tres cifras.
_FORMATO = re.compile(r'(^|[^a-z0-9])(formato|f)\s*-?\s*(n\s*)?0?(1[0-5]|[1-9])(?!\d)')
#: La cartera de obras del expediente, por su nombre (los anexos de inversiones, de evaluación económica o de plan).
_CARTERA = re.compile(r'inversion|evaluacion economica|cartera|plan de obras')


class ExpedienteError(ValueError):
    """El expediente no se puede leer; el texto dice por qué."""


def _plano(texto: str) -> str:
    t = unicodedata.normalize('NFKD', texto).encode('ascii', 'ignore').decode().lower()
    return re.sub(r'\s+', ' ', t.replace('\\', '/').replace('_', ' ')).strip()


def formato_de(ruta: str) -> int | None:
    """El número del formato F01 a F15 de un libro por el nombre de su fichero; ``None`` si no lo es."""
    plano = _plano(ruta)
    if not plano.endswith(LIBROS):
        return None
    m = _FORMATO.search(plano.rsplit('/', 1)[-1])
    return int(m.group(4)) if m else None


def _miembros(rutas: Iterable[Path | str]) -> tuple[list[dict[str, Any]], list[str]]:
    """Los ficheros de las rutas (carpetas, ZIP o ficheros), con su ruta relativa; un ZIP, por su directorio central."""
    miembros, ausentes = [], []
    for r in (Path(str(x)) for x in rutas):
        if not r.exists():
            ausentes.append(r.name)
            continue
        raiz = r if r.is_dir() else r.parent
        ficheros = sorted(p for p in r.rglob('*') if p.is_file()) if r.is_dir() else [r]
        for f in ficheros:
            rel = f.relative_to(raiz).as_posix()
            if f.suffix.lower() == '.zip':
                try:
                    with zipfile.ZipFile(f) as z:
                        infos = [i for i in z.infolist() if not i.is_dir()]
                except zipfile.BadZipFile:
                    continue
                # El CRC32 y el tamaño del directorio central identifican el contenido sin extraerlo.
                miembros += [{'ruta': f'{rel}::{i.filename}', 'bytes': i.file_size, 'origen': f,
                              'miembro_zip': i.filename, 'huella': f'crc32:{i.CRC:08x}:{i.file_size}'} for i in infos]
            else:
                miembros.append({'ruta': rel, 'bytes': f.stat().st_size, 'origen': f, 'miembro_zip': None,
                                 'huella': ''})
    return miembros, ausentes


def _huella(m: dict[str, Any]) -> str:
    if not m['huella']:
        m['huella'] = sha256_file(m['origen'])
    return m['huella']


def _celda(v: Any) -> str:
    # calamine da 8.0 donde la celda dice 8: el rótulo sigue siendo «8».
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return str(v).strip()


def _abrir(m: Mapping[str, Any]):
    """El libro de un miembro: el fichero, o el miembro de su ZIP en memoria (nada se extrae a disco)."""
    if m.get('miembro_zip') is None:
        return abrir_libro(m['origen'])
    from python_calamine import CalamineWorkbook

    with zipfile.ZipFile(m['origen']) as z:
        datos = z.read(m['miembro_zip'])
    try:
        return CalamineWorkbook.from_filelike(io.BytesIO(datos))
    except Exception as exc:  # noqa: BLE001 - calamine da errores propios; se nombra el miembro
        raise DemandaError(f'{m["ruta"]}: no se pudo abrir ({exc}).') from exc


def _hojas(libro) -> list[dict[str, Any]]:
    """Cada hoja con su tamaño y su primera fila con datos; una hoja vacía se marca, no se rellena."""
    salida = []
    for nombre in libro.sheet_names:
        hoja = libro.get_sheet_by_name(nombre)
        filas, columnas = hoja.height, hoja.width
        encabezado: list[str] = []
        if filas and columnas:  # calamine entra en pánico al recorrer una hoja sin celdas (demanda_medida)
            for fila in hoja.iter_rows():
                celdas = [_celda(c) for c in fila if _celda(c)]
                if celdas:
                    encabezado = celdas[:CELDAS_CABECERA]
                    break
        salida.append({'hoja': nombre, 'filas': filas, 'columnas': columnas, 'encabezado': encabezado,
                       'vacia': not encabezado})
    return salida


def _leer_libro(m: dict[str, Any]) -> dict[str, Any]:
    base = {'ruta': m['ruta'], 'huella': _huella(m), 'bytes': m['bytes']}
    try:
        libro = _abrir(m)
        try:
            return {**base, 'hojas': _hojas(libro)}
        finally:
            cerrar = getattr(libro, 'close', None)
            if cerrar:
                cerrar()
    except (DemandaError, OSError, zipfile.BadZipFile) as exc:
        return {**base, 'error': str(exc)}
    except Exception as exc:  # noqa: BLE001 - calamine da errores propios al recorrer: es el motivo del hueco
        return {**base, 'error': f'no se pudo leer ({exc})'}


def _formatos(miembros: Sequence[dict[str, Any]]) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]]]:
    formatos: dict[str, dict[str, Any]] = {}
    huecos: list[dict[str, Any]] = []
    for n in FORMATOS:
        clave = f'F{n:02d}'
        propios = [m for m in miembros if formato_de(m['ruta'].split('::')[-1]) == n]
        if not propios:
            motivo = f'el expediente no trae ningún libro con el nombre del formato {n} (por el nombre del fichero)'
            formatos[clave] = {'estado': 'hueco', 'motivo': motivo, 'libros': []}
            huecos.append({'formato': clave, 'motivo': motivo})
            continue
        libros = [_leer_libro(m) for m in propios]
        # Una hoja vacía de un libro con datos queda marcada en su libro («vacia»); el hueco es del formato entero.
        if any('hojas' in lib and not all(h['vacia'] for h in lib['hojas']) for lib in libros):
            formatos[clave] = {'estado': 'leido', 'libros': libros}
        else:
            motivo = f'ningún libro del formato {n} se pudo abrir o tiene datos: ' + '; '.join(
                lib.get('error') or 'todas sus hojas vacías' for lib in libros)
            formatos[clave] = {'estado': 'hueco', 'motivo': motivo, 'libros': libros}
            huecos.append({'formato': clave, 'motivo': motivo})
    return formatos, huecos


def _modelos(miembros: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """Los modelos de DIgSILENT, como referencia: su huella, sin abrirlos (DIgSILENT no se arranca para leer)."""
    return [{'ruta': m['ruta'], 'bytes': m['bytes'], 'formato': Path(m['ruta']).suffix.lower().lstrip('.'),
             'huella': _huella(m), 'uso': 'referencia'}
            for m in miembros if Path(m['ruta'].split('::')[-1]).suffix.lower() in MODELOS]


def _cartera(miembros: Sequence[dict[str, Any]]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Las obras de la cartera (los anexos de inversiones y el F10, la propuesta de la empresa), con el lector de la
    cartera del PIDE aprobado. Un libro que no es una cartera queda en ``libros`` con su motivo; el hueco es de la
    cartera entera, solo si ningún libro da obras."""
    candidatos = [m for m in miembros if _plano(m['ruta']).endswith(LIBROS)
                  and (_CARTERA.search(_plano(m['ruta'])) or formato_de(m['ruta'].split('::')[-1]) == 10)]
    obras, libros = [], []
    for m in candidatos:
        base = {'ruta': m['ruta'], 'huella': _huella(m)}
        if m.get('miembro_zip') is not None:
            libros.append({**base, 'error': 'libro de cartera dentro de un ZIP: extráigalo para leer sus obras'})
            continue
        try:
            r = leer_cartera(m['origen'])
        except (AntecedenteError, DemandaError) as exc:
            libros.append({**base, 'error': str(exc)})
            continue
        except Exception as exc:  # noqa: BLE001 - calamine da errores propios: es el motivo
            libros.append({**base, 'error': f'no se pudo leer ({exc})'})
            continue
        libros.append({**base, 'hojas': r['hojas'], 'obras': len(r['obras']), 'total': r['total'],
                       'avisos': r['avisos']})
        obras += [{**o.como_dict(), 'libro': m['ruta']} for o in r['obras']]
    huecos = []
    if not candidatos:
        huecos.append({'que': 'cartera', 'motivo': 'el expediente no trae un libro de cartera de obras ni el F10'})
    elif not obras:
        huecos.append({'que': 'cartera', 'motivo': 'ningún libro de cartera ni el F10 trae obras con alimentador, año '
                       'y costo total: ' + '; '.join(f"{lib['ruta']}: {lib.get('error', 'sin obras')}"
                                                       for lib in libros)})
    return {'libros': libros, 'obras': obras}, huecos


def huella_del_material(lectura: Mapping[str, Any]) -> str:
    """116:RF-25: la huella de lo leído (cada formato, modelo y libro de cartera con la suya), para citar el material
    exacto del que parte un estudio nuevo; cambia si cambia cualquiera de esos ficheros."""
    filas = {f"{lib['ruta']}|{lib['huella']}" for f in lectura['formatos'].values() for lib in f['libros']}
    filas |= {f"{m['ruta']}|{m['huella']}" for m in lectura['modelos']}
    filas |= {f"{lib['ruta']}|{lib['huella']}" for lib in lectura['cartera']['libros']}
    return hashlib.sha256('\n'.join(sorted(filas)).encode('utf-8')).hexdigest()


def leer_expediente(rutas: Sequence[Path | str], *, periodo: str | None = None) -> dict[str, Any]:
    """116:RF-25, RF-26: los formatos F01 a F15, los modelos de DIgSILENT y la cartera de un expediente publicado de un
    PIDE, con la huella del material leído.

    ``rutas``: las carpetas, ZIP o ficheros del expediente (un .rar se extrae antes a una carpeta que se añade aquí).
    Devuelve ``formatos`` (cada uno ``leido`` con sus libros y hojas, o ``hueco`` con su motivo), ``modelos``,
    ``cartera``, ``huecos`` y ``huella``. Las rutas de los miembros son relativas a su ruta del expediente."""
    if not rutas:
        raise ExpedienteError('el expediente no declara rutas')
    miembros, ausentes = _miembros(rutas)
    if not miembros:
        raise ExpedienteError(f'el expediente no tiene ficheros ({cuenta(len(ausentes), 'ruta', 'rutas')} fuera del disco)')
    formatos, huecos = _formatos(miembros)
    cartera, huecos_cartera = _cartera(miembros)
    lectura = {'esquema': ESQUEMA, 'periodo': periodo, 'miembros': len(miembros), 'ausentes': ausentes,
               'formatos': formatos, 'modelos': _modelos(miembros), 'cartera': cartera,
               'huecos': huecos + huecos_cartera}
    lectura['huella'] = huella_del_material(lectura)
    return lectura

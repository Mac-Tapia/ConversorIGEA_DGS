"""El lector del corpus regulatorio: cada fichero, y cada fichero de cada comprimido, con su registro (116:RF-31 a
RF-33, RF-35, RF-36, RF-38).

Usuario, 2026-12-17: «el lector debe leer archivo por archivo sin omitir ninguno, porque esos mismos archivos va a tener
que hacer el MADRL y las familias, y el RAG, para el siguiente PIT, PIDE, VAD, VNR». El corpus tenía 3 731 ficheros en
disco y 640 en su índice; 306 eran comprimidos (85,7 GB) que nadie abría.

Qué hace, fichero por fichero:

- el inventario junta las entradas del índice (con su URL, empresa, periodo, proceso y clase) y los ficheros sueltos de
  la carpeta del corpus (su empresa, por su carpeta ``empresas/<empresa>/``); una entrada del índice sin su fichero en
  disco también se registra, como no leída;
- un comprimido (.zip con ``zipfile``; .rar y .7z con 7-Zip si está y, si no, con el ``tar`` de Windows, que es
  libarchive) se abre en una carpeta temporal fuera de la nube, cada miembro se lee igual que un fichero, también los
  comprimidos dentro de comprimidos, y la carpeta se borra al terminarlo: el disco no se llena;
- cada fichero pasa por el lector que ya tiene el conversor: los libros por ``demanda_medida.abrir_libro`` (calamine,
  todas sus hojas), el F-305 del PIT por ``pit.obras_aprobadas.leer_obras_del_plan``, la cartera de un PIDE por
  ``antecedentes.leer_cartera``, el formato F01 a F15 por ``expediente_pide_publicado.formato_de``; los PDF por
  ``pypdf`` (y el OCR de ``documentos_solicitud`` si se pide); Word, PowerPoint y los de texto, por su texto; los
  modelos de DIgSILENT, las capas GIS y las bases VNR-GIS quedan de referencia con su huella (no se arranca DIgSILENT ni
  se restaura una base: eso es de las specs 023 y 080);
- lo que no se puede leer queda con su causa concreta: contraseña, dañado, escaneado sin OCR, formato sin lector.

Cada lectura se guarda en la carpeta de trabajo con la huella del fichero: lo ya leído con la misma huella no se abre
otra vez (RF-36), y una corrida cortada sigue donde quedó. Nada se escribe en la carpeta del corpus salvo la marca de
extraído del índice (RF-35), y nunca se borra un fichero de ella.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import zipfile
import zlib
from collections.abc import Callable, Iterable, Mapping
from pathlib import Path, PurePosixPath
from typing import Any

from ..aplicacion import corpus_regulatorio as cr
from ..aplicacion import expedientes_corpus as ec
from ..dominio.util import publicar_duradero

#: Sube cuando cambia lo que se extrae: las lecturas de otra versión se rehacen.
VERSION_LECTOR = 1
COMPRIMIDOS = ('.zip', '.rar', '.7z')
LIBROS = ('.xlsx', '.xlsm', '.xls', '.xlsb', '.ods')
TEXTOS = ('.csv', '.tsv', '.txt', '.json', '.log', '.xml', '.md', '.html', '.htm', '.eml', '.ipynb', '.sql', '.dat')
#: De referencia: se registran con su huella; su lectura es de otra vía del conversor.
REFERENCIAS = {
    **dict.fromkeys(('.pfd', '.dgs', '.pfs'), 'modelo de DIgSILENT: se registra con su huella, sin arrancar DIgSILENT'),
    **dict.fromkeys(('.shp', '.shx', '.dbf', '.prj', '.cpg', '.sbn', '.sbx', '.qix', '.kmz', '.kml', '.gpkg', '.qgz',
                     '.qgs', '.geojson'), 'capa GIS: se registra con su huella; su geometría es de la vía VNR-GIS'),
    **dict.fromkeys(('.bak', '.mdb', '.accdb', '.sqlite', '.db'),
                    'base de datos (VNR-GIS o Access): se registra con su huella; se lee restaurándola por la vía de '
                    'las specs 023 y 080'),
}
#: Sin lector en el conversor: la causa concreta de cada formato.
SIN_LECTOR = {
    '.mpp': 'cronograma de MS Project (.mpp): el conversor no tiene lector de este formato',
    '.doc': 'Word 97-2003 (.doc): el conversor solo lee .docx',
    '.ppt': 'PowerPoint 97-2003 (.ppt): el conversor solo lee .pptx',
    '.msg': 'correo de Outlook (.msg): el conversor no tiene lector de este formato',
    '.dwg': 'plano DWG: el conversor lee y escribe DXF, no DWG',
    '.wf1': 'libro de EViews (.wf1): el conversor no tiene lector de este formato',
    '.part': 'descarga incompleta (.part): el fichero no terminó de bajar',
    **dict.fromkeys(('.jpg', '.jpeg', '.png', '.tif', '.tiff', '.bmp', '.gif'),
                    'imagen: su texto pide OCR y el conversor no hace OCR de imágenes sueltas'),
}
#: Una corrida de 7-Zip o tar sobre un comprimido de varios GB no puede colgar la extracción entera.
ESPERA_COMPRIMIDO = 3 * 3600
#: Comprimidos dentro de comprimidos: más allá de esta profundidad es una bomba, no un expediente.
PROFUNDIDAD_MAXIMA = 8


class LectorCorpusError(ValueError):
    """El corpus no se puede leer; el texto dice por qué."""


# ----------------------------------------------------------------------------------------------- dónde (RF-37)
def trabajo_por_defecto(environ: Mapping[str, str] | None = None) -> Path:
    """La carpeta de las lecturas, en los datos del conversor (``datasets/expedientes_corpus``): local, fuera de la
    nube y fuera de git; las lecturas llevan los nombres reales y no salen del equipo."""
    from ..dominio.runtime_paths import ruta_datos
    return ruta_datos('datasets', 'expedientes_corpus', environ=environ)


def temporal_por_defecto(environ: Mapping[str, str] | None = None) -> Path:
    from ..dominio.runtime_paths import ruta_datos
    return ruta_datos('tmp', 'expedientes_corpus', environ=environ)


def hay_lecturas(trabajo: Path | str) -> bool:
    return (Path(trabajo) / INVENTARIO).is_file()


INVENTARIO = 'inventario.json'
HUELLAS = 'huellas.json'
#: 116:RF-59: las huellas se guardan cada tantas nuevas. Corpus real, 2026-12-18: se guardaban solo al acabar; dos
#: corridas cortadas (un aborto nativo y una parada) obligaron a bajar otra vez de la nube los 125 GB para calcularlas.
GUARDAR_HUELLAS_CADA = 25


def _dentro(a: Path, b: Path) -> bool:
    try:
        a.resolve().relative_to(b.resolve())
        return True
    except ValueError:
        return False


# ---------------------------------------------------------------------------------------- inventario (RF-31, RF-38)
def inventario(carpeta: Path | str, *, siglas: Iterable[str] = ()) -> list[dict[str, Any]]:
    """Cada fichero del corpus: los del índice con sus datos y los sueltos con los de su ruta; una entrada del índice sin
    fichero va con ``ausente``. El índice mismo no es un expediente y no entra."""
    carpeta = Path(carpeta)
    indice = cr.leer_indice(carpeta)
    siglas = tuple(siglas)
    por_fichero: dict[str, tuple[str, Mapping[str, Any]]] = {}
    for url, e in sorted((indice.get('ficheros') or {}).items()):
        por_fichero.setdefault(str(e['fichero']), (url, e))
    fuentes: dict[str, dict[str, Any]] = {}
    for ruta in sorted(p for p in carpeta.rglob('*') if p.is_file()):
        rel = ruta.relative_to(carpeta).as_posix()
        if rel == cr.INDICE or rel.startswith(f'{cr.INDICE}.'):
            continue
        fuentes[rel] = _fuente(rel, *por_fichero.get(rel, ('', None)), siglas=siglas, tamano=ruta.stat().st_size)
    for rel, (url, e) in por_fichero.items():
        if rel not in fuentes:
            fuentes[rel] = {**_fuente(rel, url, e, siglas=siglas, tamano=int(e.get('tamano') or 0)), 'ausente': True}
    return [fuentes[k] for k in sorted(fuentes)]


def _fuente(rel: str, url: str, e: Mapping[str, Any] | None, *, siglas: tuple[str, ...], tamano: int) -> dict[str, Any]:
    partes = PurePosixPath(rel).parts
    if e is not None:
        empresa, periodo = str(e.get('empresa') or ''), str(e.get('periodo') or '')
        proceso, clase = str(e.get('proceso') or ''), str(e.get('clase') or '')
    else:
        empresa = partes[1] if len(partes) > 2 and partes[0] == 'empresas' else ec.GENERAL
        periodo, proceso = ec.periodo_de(rel), ''
        clase = 'pit_supervision' if partes and partes[0] == 'supervision_pit' else ''
    if empresa.casefold() == ec.GENERAL:
        # Lo común de un proceso trae a veces su empresa en el nombre («CálculosXYZ.zip»): con las siglas, es suyo.
        empresa = ec.empresa_en_nombre(PurePosixPath(rel).name, siglas) or ec.GENERAL
    return {'ruta': rel, 'url': url, 'empresa': empresa, 'periodo': periodo, 'proceso': proceso, 'clase': clase,
            'entregable': ec.entregable_de(clase, proceso, rel), 'etapa': ec.etapa_de(proceso, rel),
            'sha256_indice': str((e or {}).get('sha256') or ''), 'tamano': tamano}


def _sha(ruta: Path) -> str:
    h = hashlib.sha256()
    with ruta.open('rb') as f:
        for trozo in iter(lambda: f.read(1 << 20), b''):
            h.update(trozo)
    return h.hexdigest()


def huella(ruta: Path, rel: str, cache: dict[str, Any]) -> str:
    """El sha256 del fichero, calculado una vez: se recalcula solo si cambian su tamaño o su fecha (RF-36)."""
    st = ruta.stat()
    previo = cache.get(rel)
    if previo and previo.get('tamano') == st.st_size and previo.get('mtime_ns') == st.st_mtime_ns:
        return str(previo['sha256'])
    sha = _sha(ruta)
    cache[rel] = {'tamano': st.st_size, 'mtime_ns': st.st_mtime_ns, 'sha256': sha}
    return sha


# ------------------------------------------------------------------------------------------- comprimidos (RF-31, RF-33)
def herramienta_7z(environ: Mapping[str, str] | None = None) -> str | None:
    env = os.environ if environ is None else environ
    for c in (env.get('CSG_7Z'), shutil.which('7z'), shutil.which('7za'), r'C:\Program Files\7-Zip\7z.exe',
              r'C:\Program Files (x86)\7-Zip\7z.exe'):
        if c and Path(c).is_file():
            return str(c)
    return None


def _causa_de_salida(texto: str) -> str:
    t = texto.lower()
    if re.search(r'password|contrase|encrypt|cifrad', t):
        return 'con contraseña'
    ultima = next((l.strip() for l in reversed(texto.splitlines()) if l.strip()), '')
    return f'dañado o ilegible ({ultima[:200]})' if ultima else 'dañado o ilegible'


def _nombre_zip(info: zipfile.ZipInfo) -> str:
    """El nombre del miembro: sin la marca UTF-8, el ZIP de Windows lo guarda en la página de códigos del equipo que lo
    hizo (cp850 en los del regulador: «C�lculos» con cp437)."""
    if info.flag_bits & 0x800:
        return info.filename
    try:
        return info.filename.encode('cp437').decode('cp850')
    except (UnicodeEncodeError, UnicodeDecodeError):
        return info.filename


def abrir_zip(ruta: Path, destino: Path) -> tuple[list[tuple[str, Path | None, str]], str]:
    """(miembros, causa): cada miembro (nombre, fichero extraído o ``None``, causa) y la causa del comprimido entero
    (``''`` si se abrió). Un miembro cifrado o dañado queda con su causa; los demás se leen."""
    try:
        z = zipfile.ZipFile(ruta)
    except (zipfile.BadZipFile, OSError, ValueError) as exc:
        return [], f'dañado: {exc}'
    miembros: list[tuple[str, Path | None, str]] = []
    with z:
        infos = [i for i in z.infolist() if not i.is_dir()]
        if infos and all(i.flag_bits & 0x1 for i in infos):
            return [(_nombre_zip(i), None, 'con contraseña') for i in infos], 'con contraseña'
        destino.mkdir(parents=True, exist_ok=True)
        for k, i in enumerate(infos):
            nombre = _nombre_zip(i)
            if i.flag_bits & 0x1:
                miembros.append((nombre, None, 'con contraseña'))
                continue
            # Nombre corto y plano: las rutas del regulador pasan de 260 caracteres dentro de la carpeta temporal.
            sufijo = PurePosixPath(nombre).suffix.lower()[:12]
            salida = destino / f'{k:06d}{sufijo}'
            try:
                with z.open(i) as src, salida.open('wb') as dst:
                    shutil.copyfileobj(src, dst, 1 << 20)
            except (zipfile.BadZipFile, zlib.error, EOFError, OSError, RuntimeError, NotImplementedError) as exc:
                salida.unlink(missing_ok=True)
                miembros.append((nombre, None, f'dañado: {exc}'))
                continue
            miembros.append((nombre, salida, ''))
    return miembros, ''


def abrir_con_herramienta(ruta: Path, destino: Path, *, environ: Mapping[str, str] | None = None,
                          ejecutar: Callable[..., Any] = subprocess.run) -> tuple[list[tuple[str, Path | None, str]], str]:
    """(miembros, causa) de un .rar o .7z: con 7-Zip si está (``-p-``: nunca pide contraseña) y, si no, con el ``tar``
    de Windows (libarchive lee RAR y 7z). Lo que llegó a extraerse se lee aunque la herramienta falle a medias."""
    destino.mkdir(parents=True, exist_ok=True)
    siete = herramienta_7z(environ)
    if siete:
        orden = [siete, 'x', '-y', '-p-', f'-o{destino}', str(ruta)]
    else:
        tar = shutil.which('tar')
        if not tar:
            return [], 'sin herramienta para abrir .rar o .7z (instale 7-Zip o fije CSG_7Z)'
        orden = [tar, '-xf', str(ruta), '-C', str(destino)]
    try:
        r = ejecutar(orden, capture_output=True, text=True, errors='replace', timeout=ESPERA_COMPRIMIDO)
    except subprocess.TimeoutExpired:
        return _extraidos(destino, ''), f'la extracción pasó de {ESPERA_COMPRIMIDO // 3600} h'
    extraidos = _extraidos(destino, '')
    if r.returncode != 0:
        causa = _causa_de_salida(f'{r.stdout}\n{r.stderr}')
        return extraidos, causa
    return extraidos, ''


def _extraidos(destino: Path, causa: str) -> list[tuple[str, Path | None, str]]:
    return [(p.relative_to(destino).as_posix(), p, causa) for p in sorted(destino.rglob('*')) if p.is_file()]


def abrir_comprimido(ruta: Path, destino: Path, **kw) -> tuple[list[tuple[str, Path | None, str]], str]:
    if ruta.suffix.lower() == '.zip' or zipfile.is_zipfile(ruta):
        miembros, causa = abrir_zip(ruta, destino)
        if causa.startswith('dañado') and ruta.suffix.lower() != '.zip':
            return abrir_con_herramienta(ruta, destino, **kw)
        return miembros, causa
    return abrir_con_herramienta(ruta, destino, **kw)


# -------------------------------------------------------------------------------------------- lectores (RF-32)
def _celda(v: Any) -> str:
    if v is None:
        return ''
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return str(v).strip()


def leer_libro(ruta: Path) -> list[dict[str, Any]]:
    """Cada hoja con su texto, fila a fila (celdas separadas por tabulador), con el lector común de libros."""
    from ..aplicacion.demanda_medida import abrir_libro, iterar_filas_de_hoja
    libro = abrir_libro(ruta)
    partes = []
    try:
        for hoja in libro.sheet_names:
            h = libro.get_sheet_by_name(hoja)
            lineas = []
            # calamine entra en pánico al recorrer una hoja sin celdas (``expediente_pide_publicado``).
            if h.height and h.width:
                for fila in iterar_filas_de_hoja(libro, hoja):
                    linea = '\t'.join(_celda(c) for c in fila).strip('\t')
                    if linea.strip():
                        lineas.append(linea)
            partes.append({'hoja': hoja, 'texto': '\n'.join(lineas)})
    finally:
        cerrar = getattr(libro, 'close', None)
        if cerrar:
            cerrar()
    return partes


def obras_del_pit(ruta: Path, hojas: Iterable[str]) -> tuple[list[dict[str, Any]], list[str]]:
    """116:RF-32: las obras de cada hoja F-305 del libro, con ``leer_obras_del_plan`` (su año, elemento, módulo,
    tensión, longitud y costo de inversión total en USD de la Base de Datos de módulos)."""
    from .pit.obras_aprobadas import leer_obras_del_plan
    obras, avisos = [], []
    for hoja in hojas:
        if not ec.formato_de(hoja, 'pit') == 'F-305':
            continue
        try:
            r = leer_obras_del_plan(ruta, alternativa=hoja, prefijo='F-305')
        except Exception as exc:  # noqa: BLE001 - PitError o calamine: el aviso dice la hoja y por qué
            avisos.append(f'{hoja}: {exc}')
            continue
        for o in r['obras']:
            linea = o.get('longitud_km') is not None
            codigo = o.get('codigo') or '|'.join(str(o.get(c) or '') for c in ('instalacion', 'elemento', 'modulo',
                                                                                'anio'))
            obras.append({'entregable': 'pit', 'codigo': codigo, 'tipo': o.get('elemento'), 'nombre': o.get('nombre'),
                          'modulo': o.get('modulo'), 'kv': o.get('kv'),
                          'metrado': o.get('longitud_km') if linea else 1, 'unidad': 'km' if linea else 'u',
                          'costo': o.get('total'), 'moneda': 'USD' if o.get('total') is not None else None,
                          'anio': o.get('anio'), 'estado': None, 'hoja': r['hoja'], 'fila': o.get('fila')})
    return obras, avisos


def obras_de_cartera(ruta: Path) -> tuple[list[dict[str, Any]], list[str]]:
    """116:RF-32: las obras de la cartera de un PIDE con ``antecedentes.leer_cartera`` (alimentador, año, costo total);
    un libro sin cabecera de cartera no da obras y no es un error. El costo de la cartera de la Norma del PIDE va en
    dólares (sus formatos piden US$)."""
    from ..aplicacion.antecedentes import AntecedenteError, leer_cartera
    try:
        r = leer_cartera(ruta)
    except AntecedenteError:
        return [], []
    except Exception as exc:  # noqa: BLE001 - calamine da errores propios: es el aviso
        return [], [f'cartera: {exc}']
    return [{'entregable': 'pide', 'codigo': o.codigo, 'tipo': o.familia, 'nombre': o.nombre, 'modulo': None,
             'kv': None, 'metrado': 1, 'unidad': 'u', 'costo': o.costo, 'moneda': 'USD' if o.costo is not None else None,
             'anio': o.anio, 'estado': None, 'hoja': o.cita.get('hoja'), 'fila': o.cita.get('fila')}
            for o in r['obras']], list(r['avisos'])


def leer_pdf(ruta: Path, ocr: Callable[[Path], list[str]] | None = None) -> tuple[list[dict[str, Any]], str]:
    """(páginas, causa). Un PDF escaneado sin capa de texto se lee con ``ocr`` si se da; si no, la causa lo dice."""
    from pypdf import PdfReader
    try:
        lector = PdfReader(str(ruta))
        if lector.is_encrypted and not lector.decrypt(''):
            return [], 'PDF con contraseña'
        paginas = [{'pagina': k, 'texto': (p.extract_text() or '')} for k, p in enumerate(lector.pages, 1)]
    except Exception as exc:  # noqa: BLE001 - pypdf da errores propios de un PDF roto
        return [], f'PDF dañado: {exc}'
    if any(p['texto'].strip() for p in paginas):
        return paginas, ''
    if ocr is not None:
        textos = ocr(ruta)
        if any(t.strip() for t in textos):
            return [{'pagina': k, 'texto': t} for k, t in enumerate(textos, 1)], ''
        return paginas, 'PDF escaneado: el OCR no dio texto'
    return paginas, 'PDF escaneado sin capa de texto: se lee con --ocr'


def _texto_xml(datos: bytes) -> str:
    t = re.sub(rb'</(?:w:p|a:p)>', b'\n', datos)
    t = re.sub(rb'<[^>]+>', b'', t).decode('utf-8', errors='replace')
    import html
    return html.unescape(t)


def leer_docx(ruta: Path) -> list[dict[str, Any]]:
    try:
        import docx
        d = docx.Document(str(ruta))
        lineas = [p.text for p in d.paragraphs]
        for tabla in d.tables:
            for fila in tabla.rows:
                lineas.append('\t'.join(c.text.strip() for c in fila.cells))
        return [{'pagina': 1, 'texto': '\n'.join(lineas)}]
    except ImportError:
        with zipfile.ZipFile(ruta) as z:
            return [{'pagina': 1, 'texto': _texto_xml(z.read('word/document.xml'))}]


def leer_pptx(ruta: Path) -> list[dict[str, Any]]:
    with zipfile.ZipFile(ruta) as z:
        diapos = sorted((n for n in z.namelist() if re.fullmatch(r'ppt/slides/slide\d+\.xml', n)),
                        key=lambda n: int(re.search(r'\d+', n.rsplit('/', 1)[1]).group()))
        return [{'pagina': k, 'texto': _texto_xml(z.read(n))} for k, n in enumerate(diapos, 1)]


def leer_texto(ruta: Path) -> list[dict[str, Any]]:
    datos = ruta.read_bytes()
    for codificacion in ('utf-8-sig', 'cp1252', 'latin-1'):
        try:
            return [{'pagina': 1, 'texto': datos.decode(codificacion)}]
        except UnicodeDecodeError:
            continue
    return [{'pagina': 1, 'texto': datos.decode('latin-1', errors='replace')}]


def leer_libro_y_obras(ruta: Path | str, entregable: str) -> dict[str, Any]:
    """Las hojas de un libro y sus obras (F-305 del PIT, cartera del PIDE): todo lo que abre calamine."""
    ruta = Path(ruta)
    r: dict[str, Any] = {'lector': 'demanda_medida.abrir_libro', 'partes': leer_libro(ruta), 'obras': [],
                         'avisos': []}
    hojas = [p['hoja'] for p in r['partes']]
    if entregable in ('pit', ec.GENERAL) and any(ec.formato_de(h, 'pit') == 'F-305' for h in hojas):
        obras, avisos = obras_del_pit(ruta, hojas)
        r['lector'] += ' + pit.obras_aprobadas.leer_obras_del_plan'
        r['obras'] += obras
        r['avisos'] += avisos
    if entregable in ('pide', ec.GENERAL):
        obras, avisos = obras_de_cartera(ruta)
        if obras:
            r['lector'] += ' + antecedentes.leer_cartera'
        r['obras'] += obras
        r['avisos'] += avisos
    return r


# ------------------------------------------------------------------- el lector de libros en un proceso aparte (RF-57)
# Corpus real, 2026-12-18: un libro dentro de «Propuesta completa.rar» de una distribuidora hizo que calamine (Rust)
# pidiera 18 431 344 640 bytes; la asignación falló, Rust abortó el proceso entero (salida -1073740791) y la lectura
# del corpus murió sin registrar ese fichero ni los que faltaban. Un aborto nativo no llega a Python como excepción: el
# único modo de seguir es que el libro se abra en otro proceso y que su caída sea la causa de ese fichero.
#: Segundos como mucho por libro: un libro que no termina no detiene el corpus.
PLAZO_LIBRO_S = 900
_AISLADO: Any = None


class LectorCaido(RuntimeError):
    """El proceso que abría el fichero terminó sin respuesta (un aborto del lector nativo) o no acabó en su plazo."""


def _proceso_aislado() -> Any:
    global _AISLADO
    if _AISLADO is None:
        from concurrent.futures import ProcessPoolExecutor
        _AISLADO = ProcessPoolExecutor(max_workers=1)
    return _AISLADO


def cerrar_aislamiento() -> None:
    """Termina el proceso de los libros: al acabar una corrida no queda ninguno vivo."""
    global _AISLADO
    pool, _AISLADO = _AISLADO, None
    if pool is not None:
        for p in list(getattr(pool, '_processes', {}).values()):
            if p.is_alive():
                p.kill()
        pool.shutdown(wait=False, cancel_futures=True)


def en_proceso_aparte(funcion: Callable[..., Any], *args: Any, plazo_s: float = PLAZO_LIBRO_S) -> Any:
    """``funcion(*args)`` en el proceso de los libros. Si ese proceso muere o no termina en ``plazo_s``, se descarta,
    el siguiente libro abre uno nuevo y se lanza ``LectorCaido`` con la causa."""
    from concurrent.futures import TimeoutError as Plazo
    from concurrent.futures.process import BrokenProcessPool
    try:
        return _proceso_aislado().submit(funcion, *args).result(timeout=plazo_s)
    except BrokenProcessPool as exc:
        cerrar_aislamiento()
        raise LectorCaido('el lector nativo terminó el proceso al abrirlo (libro dañado o que pide más memoria de '
                          'la que hay)') from exc
    except Plazo as exc:
        cerrar_aislamiento()
        raise LectorCaido(f'el lector no terminó en {plazo_s:.0f} s') from exc


def leer_fichero(ruta: Path, nombre: str, *, entregable: str,
                 ocr: Callable[[Path], list[str]] | None = None) -> dict[str, Any]:
    """El registro de un fichero que no es un comprimido: ``estado``, ``lector``, ``causa``, ``partes`` (su texto por
    página u hoja), ``obras`` y ``avisos``."""
    ext = PurePosixPath(nombre).suffix.lower()
    r: dict[str, Any] = {'estado': 'leido', 'lector': '', 'causa': '', 'partes': [], 'obras': [], 'avisos': []}
    try:
        if ext in LIBROS:
            r.update(en_proceso_aparte(leer_libro_y_obras, str(ruta), entregable))                     # RF-57
            if not any(p['texto'].strip() for p in r['partes']):
                r.update(estado='no_leido', causa='libro sin datos: todas sus hojas vacías')
        elif ext == '.pdf':
            r['lector'] = 'pypdf' + (' + OCR' if ocr else '')
            r['partes'], causa = leer_pdf(ruta, ocr)
            if causa:
                r.update(estado='no_leido', causa=causa)
        elif ext == '.docx':
            r['lector'], r['partes'] = 'python-docx', leer_docx(ruta)
        elif ext == '.pptx':
            r['lector'], r['partes'] = 'pptx (texto de cada diapositiva)', leer_pptx(ruta)
        elif ext in TEXTOS:
            r['lector'], r['partes'] = 'texto', leer_texto(ruta)
        elif ext in REFERENCIAS:
            r.update(estado='referencia', lector='huella', causa=REFERENCIAS[ext], sha256=_sha(ruta))
        else:
            r.update(estado='no_leido', causa=SIN_LECTOR.get(ext, f'extensión {ext or "(sin extensión)"} sin lector '
                                                                   'en el conversor'))
    except Exception as exc:  # noqa: BLE001 - un fichero roto se registra con su causa y se sigue
        r.update(estado='no_leido', causa=f'no se pudo leer: {type(exc).__name__}: {str(exc)[:300]}', partes=[],
                 obras=[])
    if r['estado'] == 'leido' and ext not in LIBROS and not any(str(p.get('texto') or '').strip() for p in r['partes']):
        r.update(estado='no_leido', causa=r['causa'] or 'sin texto: el fichero está vacío')
    return r


# ------------------------------------------------------------------------------------- una fuente entera (RF-38)
def leer_fuente(ruta: Path, fuente: Mapping[str, Any], temporal: Path, *,
                ocr: Callable[[Path], list[str]] | None = None, environ: Mapping[str, str] | None = None
                ) -> dict[str, Any]:
    """La lectura de un fichero del corpus: un registro por él y por cada fichero que contiene (recursivo), sus obras,
    la lista de todo lo que se encontró (``miembros``) y los problemas de RF-33 con su dirección de origen."""
    registros: list[dict[str, Any]] = []
    obras: list[dict[str, Any]] = []
    miembros: list[str] = []
    problemas: list[dict[str, str]] = []
    contador = [0]

    def registrar(rel: str, base: dict[str, Any]) -> None:
        miembros.append(rel)
        registros.append({'ruta': rel, **base})

    def visitar(fichero: Path | None, rel: str, nombre: str, profundidad: int, causa_previa: str = '') -> None:
        entregable = fuente['entregable']
        if entregable == ec.GENERAL:
            entregable = ec.entregable_de('', fuente.get('proceso', ''), rel)
        base = {'entregable': entregable, 'etapa': ec.etapa_de(fuente.get('proceso', ''), rel),
                'tipo_documento': ec.tipo_documento(nombre, entregable)}
        if fichero is None:
            registrar(rel, {**base, 'estado': 'no_leido', 'lector': 'comprimido', 'causa': causa_previa})
            return
        base['bytes'] = fichero.stat().st_size
        ext = PurePosixPath(nombre).suffix.lower()
        if ext in COMPRIMIDOS:
            if profundidad >= PROFUNDIDAD_MAXIMA:
                registrar(rel, {**base, 'estado': 'no_leido', 'lector': 'comprimido',
                                'causa': f'comprimido a más de {PROFUNDIDAD_MAXIMA} niveles'})
                return
            contador[0] += 1
            destino = temporal / f'c{contador[0]:05d}'
            try:
                dentro, causa = abrir_comprimido(fichero, destino, environ=environ)
                leidos = [d for d in dentro if d[1] is not None]
                estado = 'no_leido' if (causa and not leidos) or not dentro else 'leido'
                registrar(rel, {**base, 'estado': estado, 'lector': 'comprimido', 'contiene': len(dentro),
                                'causa': causa or ('' if dentro else 'comprimido vacío')})
                legibles_antes = sum(1 for r in registros if r['estado'] == 'leido')
                for nombre_m, ruta_m, causa_m in dentro:
                    visitar(ruta_m, f'{rel}::{nombre_m}', nombre_m, profundidad + 1, causa_m)
                if causa or not dentro:
                    problemas.append({'url': fuente.get('url') or '', 'ruta': rel,
                                      'causa': causa or 'comprimido vacío'})
                elif sum(1 for r in registros if r['estado'] == 'leido') == legibles_antes:
                    problemas.append({'url': fuente.get('url') or '', 'ruta': rel,
                                      'causa': 'sin ningún formato legible dentro'})
            finally:
                shutil.rmtree(destino, ignore_errors=True)
            return
        r = leer_fichero(fichero, nombre, entregable=entregable, ocr=ocr)
        for o in r.pop('obras'):
            obras.append({**o, 'etapa': base['etapa'], 'documento': rel})
        registrar(rel, {**base, **r})

    if fuente.get('ausente'):
        registrar(fuente['ruta'], {'entregable': fuente['entregable'], 'etapa': fuente['etapa'],
                                   'tipo_documento': ec.tipo_documento(fuente['ruta']), 'estado': 'no_leido',
                                   'lector': '', 'causa': 'en el índice del corpus y no en disco'})
    elif PurePosixPath(fuente['ruta']).parts[:1] == ('_catalogo_regulador',):
        registrar(fuente['ruta'], {'entregable': ec.GENERAL, 'etapa': 'sin_etapa', 'tipo_documento': 'catalogo',
                                   'estado': 'referencia', 'lector': 'huella',
                                   'causa': 'catálogo y siglas del propio corpus: metadatos de la descarga'})
    else:
        visitar(ruta, fuente['ruta'], PurePosixPath(fuente['ruta']).name, 0)
    return {'version': VERSION_LECTOR, 'fuente': dict(fuente), 'registros': registros, 'obras': obras,
            'miembros': miembros, 'problemas': problemas}


# ---------------------------------------------------------------------------------------- el corpus entero
#: La causa que deja ``leer_pdf`` en un PDF escaneado leído sin OCR.
CAUSA_SIN_OCR = 'se lee con --ocr'


def pide_ocr(lectura: Mapping[str, Any]) -> bool:
    """116:RF-58: la lectura tiene algún PDF escaneado que se leyó sin OCR (Corpus real, 2026-12-18: el OCR de cada
    página llevaba la corrida a semanas; se lee primero sin él y se vuelve solo sobre estos)."""
    return any(CAUSA_SIN_OCR in str(r.get('causa') or '') for r in lectura.get('registros') or ())


def _ruta_lectura(trabajo: Path, rel: str, sha: str) -> Path:
    clave = hashlib.sha256(f'{rel}|{sha}|{VERSION_LECTOR}'.encode('utf-8')).hexdigest()
    return trabajo / 'lecturas' / clave[:2] / f'{clave}.json'


def _cargar_json(ruta: Path, defecto: Any) -> Any:
    try:
        return json.loads(ruta.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return defecto


def sin_sustitutos(texto: str) -> str:
    """116:RF-61: el texto sin sustitutos sueltos, que UTF-8 no puede escribir. El 18-12 un PDF del corpus dejó un
    «\\ude2f» en su texto extraído y la corrida entera cayó al guardar su lectura; cada uno pasa a «?»."""
    return texto.encode('utf-8', 'replace').decode('utf-8')


def extraer(carpeta: Path | str, trabajo: Path | str | None = None, *, temporal: Path | str | None = None,
            siglas: Iterable[str] = (), ocr: Callable[[Path], list[str]] | None = None,
            cancelado: Callable[[], bool] | None = None, progreso: Callable[[str], None] | None = None,
            limite: int | None = None, environ: Mapping[str, str] | None = None) -> dict[str, Any]:
    """116:RF-31, RF-36, RF-38: lee cada fichero del corpus que aún no tiene su lectura con su huella de hoy, y deja el
    inventario (la lista de lo que el dataset tiene que cubrir) en la carpeta de trabajo.

    ``trabajo`` y ``temporal`` tienen que estar fuera de la carpeta del corpus (la nube): ahí se extraen comprimidos de
    varios GB. ``limite`` lee como mucho esos ficheros nuevos en esta corrida (las demás siguen en la próxima)."""
    carpeta = Path(carpeta)
    trabajo = Path(trabajo) if trabajo else trabajo_por_defecto(environ)
    temporal = Path(temporal) if temporal else temporal_por_defecto(environ)
    for c, que in ((trabajo, 'de trabajo'), (temporal, 'temporal')):
        if _dentro(c, carpeta):
            raise LectorCorpusError(f'la carpeta {que} ({c}) está dentro del corpus: tiene que ir fuera de la nube')
    trabajo.mkdir(parents=True, exist_ok=True)
    temporal.mkdir(parents=True, exist_ok=True)
    indice = cr.leer_indice(carpeta)
    fuentes = inventario(carpeta, siglas=siglas)
    huellas = _cargar_json(trabajo / HUELLAS, {})
    out: dict[str, Any] = {'ficheros': len(fuentes), 'leidos': [], 'ya_leidos': [], 'reabiertos': [],
                           'pendientes': [], 'problemas': []}
    esperados = []
    nuevos = 0
    calculadas = len(huellas)
    try:
        for f in fuentes:
            sha = '' if f.get('ausente') else huella(carpeta / f['ruta'], f['ruta'], huellas)
            if len(huellas) - calculadas >= GUARDAR_HUELLAS_CADA:                       # RF-59
                publicar_duradero(trabajo / HUELLAS, sin_sustitutos(json.dumps(huellas, ensure_ascii=False)))
                calculadas = len(huellas)
            esperados.append({'ruta': f['ruta'], 'sha256': sha})
            destino = _ruta_lectura(trabajo, f['ruta'], sha)
            if destino.is_file() and not (ocr is not None and pide_ocr(_cargar_json(destino, {}))):  # RF-36, RF-58
                out['ya_leidos'].append(f['ruta'])
                continue
            if (cancelado is not None and cancelado()) or (limite is not None and nuevos >= limite):
                out['pendientes'].append(f['ruta'])
                continue
            if sha and cr.extraido_vigente(indice, f['ruta'], sha, f['url']):
                # Marcado en el índice y sin su lectura en esta carpeta (otro equipo, una carpeta de trabajo borrada):
                # sin abrirlo, sus filas no estarían en el dataset nuevo.
                out['reabiertos'].append(f['ruta'])
            if progreso:
                progreso(f"leyendo {f['ruta']}")
            caja = Path(tempfile.mkdtemp(prefix='exp_', dir=temporal))
            try:
                lectura = leer_fuente(carpeta / f['ruta'], {**f, 'sha256': sha}, caja, ocr=ocr, environ=environ)
            finally:
                shutil.rmtree(caja, ignore_errors=True)                                 # el disco no se llena
            destino.parent.mkdir(parents=True, exist_ok=True)
            publicar_duradero(destino, sin_sustitutos(json.dumps(lectura, ensure_ascii=False, default=str)))
            out['leidos'].append(f['ruta'])
            out['problemas'] += lectura['problemas']
            nuevos += 1
    finally:
        cerrar_aislamiento()
        publicar_duradero(trabajo / HUELLAS, sin_sustitutos(json.dumps(huellas, ensure_ascii=False)))
    publicar_duradero(trabajo / INVENTARIO, sin_sustitutos(json.dumps({'version': VERSION_LECTOR, 'corpus': str(carpeta),
                                                        'esperados': esperados}, ensure_ascii=False, indent=1)))
    return out


def cargar_lecturas(trabajo: Path | str) -> tuple[list[dict[str, Any]], list[str]]:
    """(lecturas, rutas esperadas) del último inventario: solo la lectura de la huella de hoy de cada fichero. Un fichero
    del inventario sin lectura queda fuera de las lecturas y en las esperadas, para que la cobertura lo diga (RF-38)."""
    trabajo = Path(trabajo)
    inv = _cargar_json(trabajo / INVENTARIO, None)
    if not inv:
        raise LectorCorpusError(f'{trabajo}: sin inventario del corpus; corra antes tools/expedientes_corpus.py')
    lecturas = []
    for e in inv['esperados']:
        ruta = _ruta_lectura(trabajo, e['ruta'], e['sha256'])
        if ruta.is_file():
            lecturas.append(json.loads(ruta.read_text(encoding='utf-8')))
    return lecturas, [e['ruta'] for e in inv['esperados']]


def marcar(carpeta: Path | str, lecturas: Iterable[Mapping[str, Any]], huella_dataset: str) -> int:
    """116:RF-35: marca en el índice del corpus cada fichero leído con la huella del dataset verificado."""
    return cr.marcar_extraidos(carpeta, [{'url': l['fuente'].get('url') or '', 'ruta': l['fuente']['ruta'],
                                          'sha256': l['fuente'].get('sha256') or ''}
                                         for l in lecturas if l['fuente'].get('sha256')], huella_dataset)

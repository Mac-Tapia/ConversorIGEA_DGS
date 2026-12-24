"""El almacén del dataset regulatorio: una base SQLite viva, única e incremental, y sus exportaciones por versión
(116:RF-43 a RF-48).

Usuario, 2026-12-17: «¿en qué archivo se guarda el dataset?», «no se debería guardar en Excel, CSV, SQL» y «esa base de
datos debe ser incrementable: cada vez que se creen nuevos módulos para periodos futuros se debe actualizar o
incrementar ese dataset para volver a entrenarlo y mejorar la eficiencia de las familias». El dataset de los expedientes
lleva cientos de miles de páginas y obras: en JSONL sueltos no se consulta, en Excel no cabe (1 048 576 filas por hoja),
y rehecho entero en cada corrida no dice qué es nuevo para reentrenar. Por eso:

- la fuente maestra es UNA base SQLite (``dataset_regulatorio.sqlite``) en la carpeta fija del dataset: una tabla por
  entregable y tipo, columnas con su tipo, la partición y el origen («regulador» o «conversor») como columnas, ``id``
  como clave primaria, la clave natural única e índices por empresa, periodo, entregable, etapa, partición y origen;
- cada construcción la actualiza en UNA transacción (:func:`actualizar`): inserta lo nuevo, actualiza lo que cambió
  (por la huella de la fila) y marca de baja lo que ya no está, sin borrarlo; si se corta, la base queda en la versión
  anterior, íntegra. Cada actualización es una versión con su fecha, lo que entró, cambió y salió, y su huella;
- de la base salen, por versión, el Parquet de cada tabla y partición (lo que lleva el paquete de Colab), el CSV de cada
  tabla y los JSONL que aún leen ``dataset_regulatorio.leer`` y los guiones de Colab (:func:`exportar`);
- el Excel solo lleva el informe de calidad y los resúmenes, nunca todas las filas (:func:`escribir_calidad`);
- :func:`filas_nuevas_desde` dice cuántas filas trae una versión respecto de la del último modelo entrenado, para la
  regla de reentreno (113:RF-95: con el mismo dataset, de nada sirve reentrenar).
"""
from __future__ import annotations

import csv
import hashlib
import json
import sqlite3
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

from ..dominio.util import publicar_duradero

BASE ='dataset_regulatorio.sqlite'
CARPETA_PARQUET = 'parquet'
CARPETA_CSV = 'csv'
CALIDAD_XLSX = 'calidad.xlsx'
VERSIONES = 'versiones'
#: Excel no admite más filas por hoja (Microsoft, «Especificaciones y límites de Excel»).
FILAS_EXCEL = 1_048_576
ORIGENES = ('regulador', 'conversor')

#: Los tipos de cada columna; lo que no está aquí es texto.
ENTEROS = frozenset({'anio_previsto', 'anio_real', 'anio', 'anio_entrada', 'previstos', 'en_servicio', 'pendientes',
                     'concluido_sin_acta', 'meses_vencido', 'retraso_meses', 'orden', 'parte', 'partes', 'paso',
                     'pasos', 'hecho', 'opciones', 'elegida'})
REALES = frozenset({'cumplimiento', 'sancion_uit', 'multa_uit', 'costo', 'costo_primera_etapa', 'metrado',
                    'nivel_tension_kv', 'recompensa', 'costo_total'})
#: 116:RF-62: las listas de magnitudes; las demás son de texto.
LISTAS_NUMERO = frozenset({'kv', 'mva', 'km', 'anios'})
LISTAS = frozenset({'etapas', 'faltantes', 'tipos', 'kv', 'mva', 'km', 'anios', 'temas'})
#: Las columnas de control de cada fila: no son datos y no salen en las exportaciones.
CONTROL = ('huella', 'vigente', 'version_alta', 'version_cambio', 'version_baja')
#: Las columnas por las que se consulta: cada una que tenga la tabla lleva su índice.
INDICES = ('empresa', 'periodo', 'entregable', 'etapa', 'particion', 'origen', 'vigente')
#: La clave natural de cada tabla, única en la base; sin ella, la huella de la fila (la fila idéntica es la misma).
CLAVES = {'obras_pit': ('obra',), 'obras_vad': ('obra',), 'obras_pide': ('obra',), 'elementos_vnr': ('obra',),
          'documentos': ('documento', 'parte'), 'estructuras': ('expediente', 'orden'), 'registros': ('documento',),
          'cumplimiento': ('empresa', 'periodo', 'corte', 'anio_previsto'), 'frenaje': ('empresa', 'corte', 'factor'),
          'elementos': ('empresa', 'periodo', 'elemento', 'corte'),
          'episodios': ('episodio',), 'pasos': ('episodio', 'paso'),
          'alternativas': ('opcion',), 'observaciones': ('observacion_id',)}


class AlmacenError(ValueError):
    """El almacén no se pudo escribir o no está íntegro; el texto dice por qué."""


def sha_fichero(ruta: Path) -> str:
    h = hashlib.sha256()
    with Path(ruta).open('rb') as f:
        for trozo in iter(lambda: f.read(1 << 20), b''):
            h.update(trozo)
    return h.hexdigest()


def tipo_sql(columna: str) -> str:
    return 'INTEGER' if columna in ENTEROS else 'REAL' if columna in REALES else 'TEXT'


def _a_sql(columna: str, v: Any) -> Any:
    if v is None:
        return None
    if columna in LISTAS:
        return json.dumps(list(v), ensure_ascii=False)
    if columna in ENTEROS:
        return int(v)
    if columna in REALES:
        return float(v)
    return v if isinstance(v, str) else json.dumps(v, ensure_ascii=False) if isinstance(v, (list, dict)) else str(v)


def _de_sql(columna: str, v: Any) -> Any:
    return json.loads(v) if columna in LISTAS and v is not None else v


def huella_fila(fila: Mapping[str, Any], columnas: Sequence[str]) -> str:
    """La huella del contenido de una fila: cambia si cambia cualquiera de sus datos (116:RF-46)."""
    return hashlib.sha256(json.dumps([fila.get(c) for c in columnas], ensure_ascii=False, default=str,
                                     sort_keys=True).encode('utf-8')).hexdigest()


def _q(nombre: str) -> str:
    return '"' + nombre.replace('"', '""') + '"'


def _conectar(ruta: Path, *, solo_lectura: bool = False) -> sqlite3.Connection:
    if solo_lectura:
        return sqlite3.connect(f'file:{ruta.as_posix()}?mode=ro', uri=True)
    cn = sqlite3.connect(ruta, isolation_level=None, timeout=60)
    cn.execute('PRAGMA journal_mode=WAL')
    return cn


def _columnas_de(cn: sqlite3.Connection, tabla: str) -> list[str]:
    return [r[1] for r in cn.execute(f'PRAGMA table_info({_q(tabla)})')]


def _asegurar_tabla(cn: sqlite3.Connection, tabla: str, campos: Sequence[str]) -> list[str]:
    """La tabla con sus columnas (las de datos, ``particion``, ``origen`` y las de control); una columna nueva de una
    versión posterior se añade, nunca se quita una."""
    datos = [*sorted(campos), 'particion', 'origen']
    existentes = _columnas_de(cn, tabla)
    if not existentes:
        definicion = ', '.join(f'{_q(c)} {tipo_sql(c)}' for c in datos)
        cn.execute(f'CREATE TABLE {_q(tabla)} (id INTEGER PRIMARY KEY, {definicion}, huella TEXT NOT NULL, '
                   'vigente INTEGER NOT NULL, version_alta INTEGER NOT NULL, version_cambio INTEGER, '
                   'version_baja INTEGER)')
        clave = list(CLAVES.get(tabla, ())) if set(CLAVES.get(tabla, ())) <= set(datos) else []
        cols = ', '.join(_q(c) for c in [*clave, 'origen']) if clave else 'huella, origen'
        cn.execute(f'CREATE UNIQUE INDEX {_q("u_" + tabla)} ON {_q(tabla)} ({cols})')
        for c in INDICES:
            if c in datos or c == 'vigente':
                cn.execute(f'CREATE INDEX {_q(f"i_{tabla}_{c}")} ON {_q(tabla)} ({_q(c)})')
    else:
        for c in datos:
            if c not in existentes:
                cn.execute(f'ALTER TABLE {_q(tabla)} ADD COLUMN {_q(c)} {tipo_sql(c)}')
    return datos


def _clave(tabla: str, columnas: Sequence[str]) -> list[str]:
    clave = list(CLAVES.get(tabla, ()))
    return [*clave, 'origen'] if clave and set(clave) <= set(columnas) else ['huella', 'origen']


def version_actual(base: Path | str) -> int:
    ruta = Path(base)
    if not ruta.is_file():
        return 0
    cn = _conectar(ruta, solo_lectura=True)
    try:
        if not _columnas_de(cn, VERSIONES):
            return 0
        return int(cn.execute(f'SELECT COALESCE(MAX(version), 0) FROM {VERSIONES}').fetchone()[0])
    finally:
        cn.close()


def actualizar(base: Path | str, tablas: Mapping[str, tuple[Sequence[str], Sequence[Mapping[str, Any]]]], *,
               suministradas: Iterable[tuple[str, str]], fecha: str, descripcion: str = '') -> dict[str, Any]:
    """116:RF-43, RF-46 a RF-48: aplica una construcción a la base viva en una sola transacción y devuelve su versión.

    ``tablas``: ``{tabla: (campos, filas)}``; cada fila con su ``particion`` y su ``origen`` (``regulador`` si no lo
    trae). Por la clave natural y el origen: una fila nueva entra con ``version_alta``; una cuya huella cambió se
    actualiza con ``version_cambio``; una de baja que vuelve se reactiva. ``suministradas`` son los pares (tabla,
    origen) que esta construcción trae enteros: lo que de ellos ya no está queda ``vigente = 0`` con ``version_baja``,
    nunca se borra. Una tabla que la construcción no trae (un dataset solo con los informes no trae los expedientes) no
    se toca. Si algo falla a mitad, la transacción se deshace y la base queda en su versión anterior."""
    ruta = Path(base)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    suministradas = {(str(t), str(o)) for t, o in suministradas}
    cn = _conectar(ruta)
    try:
        cn.execute(f'CREATE TABLE IF NOT EXISTS {VERSIONES} (version INTEGER PRIMARY KEY, fecha TEXT NOT NULL, '
                   'descripcion TEXT, nuevas INTEGER, cambiadas INTEGER, bajas INTEGER, reactivadas INTEGER, '
                   'detalle TEXT, conteos TEXT, huella TEXT NOT NULL)')
        cn.execute('BEGIN IMMEDIATE')
        version = int(cn.execute(f'SELECT COALESCE(MAX(version), 0) FROM {VERSIONES}').fetchone()[0]) + 1
        detalle: dict[str, dict[str, int]] = {}
        for tabla, (campos, filas) in tablas.items():
            datos = _asegurar_tabla(cn, tabla, campos)
            clave = _clave(tabla, datos)
            previas = {tuple(r[:-3]): (r[-3], r[-2], r[-1]) for r in cn.execute(
                f'SELECT {", ".join(_q(c) for c in clave)}, id, huella, vigente FROM {_q(tabla)}')}
            vistas: set[tuple] = set()
            cuenta = {'nuevas': 0, 'cambiadas': 0, 'reactivadas': 0, 'bajas': 0, 'iguales': 0}
            for f in filas:
                fila = {**f, 'origen': f.get('origen') or 'regulador'}
                if fila['origen'] not in ORIGENES:
                    raise AlmacenError(f'{tabla}: origen {fila["origen"]!r} no es uno de {ORIGENES}')
                valores = {c: _a_sql(c, fila.get(c)) for c in datos}
                h = huella_fila(valores, datos)
                k = tuple(h if c == 'huella' else valores[c] for c in clave)
                if k in vistas:
                    continue                                    # la misma fila dos veces en una construcción: una
                vistas.add(k)
                previa = previas.get(k)
                if previa is None:
                    cn.execute(f'INSERT INTO {_q(tabla)} ({", ".join(_q(c) for c in datos)}, huella, vigente, '
                               f'version_alta) VALUES ({", ".join("?" * len(datos))}, ?, 1, ?)',
                               [valores[c] for c in datos] + [h, version])
                    cuenta['nuevas'] += 1
                elif previa[1] != h or not previa[2]:
                    cn.execute(f'UPDATE {_q(tabla)} SET {", ".join(f"{_q(c)} = ?" for c in datos)}, huella = ?, '
                               'vigente = 1, version_cambio = ?, version_baja = NULL WHERE id = ?',
                               [valores[c] for c in datos] + [h, version, previa[0]])
                    cuenta['cambiadas' if previa[1] != h else 'reactivadas'] += 1
                else:
                    cuenta['iguales'] += 1
            for (t, origen) in suministradas:
                if t != tabla:
                    continue
                for k, (ident, _h, vigente) in previas.items():
                    if vigente and k[-1] == origen and k not in vistas:
                        cn.execute(f'UPDATE {_q(tabla)} SET vigente = 0, version_baja = ? WHERE id = ?',
                                   (version, ident))
                        cuenta['bajas'] += 1
            detalle[tabla] = cuenta
        conteos, huella = _conteos_y_huella(cn)
        cn.execute(f'INSERT INTO {VERSIONES} VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
                   (version, fecha, descripcion, sum(c['nuevas'] for c in detalle.values()),
                    sum(c['cambiadas'] for c in detalle.values()), sum(c['bajas'] for c in detalle.values()),
                    sum(c['reactivadas'] for c in detalle.values()), json.dumps(detalle, sort_keys=True),
                    json.dumps(conteos, sort_keys=True), huella))
        cn.execute('COMMIT')
    except BaseException:
        if cn.in_transaction:
            cn.execute('ROLLBACK')
        raise
    finally:
        cn.close()
    return {'version': version, 'fecha': fecha, 'detalle': detalle, 'conteos': conteos, 'huella': huella,
            'nuevas': sum(c['nuevas'] for c in detalle.values()),
            'cambiadas': sum(c['cambiadas'] for c in detalle.values()),
            'bajas': sum(c['bajas'] for c in detalle.values())}


def _tablas_de_datos(cn: sqlite3.Connection) -> list[str]:
    return [r[0] for r in cn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name != ? ORDER BY name",
                                     (VERSIONES,))]


def _conteos_y_huella(cn: sqlite3.Connection) -> tuple[dict[str, int], str]:
    """Las filas vigentes de cada tabla y la huella de todas (su tabla, su clave y su huella de contenido)."""
    h = hashlib.sha256()
    conteos = {}
    for tabla in _tablas_de_datos(cn):
        n = 0
        for (huella,) in cn.execute(f'SELECT huella FROM {_q(tabla)} WHERE vigente = 1 ORDER BY huella'):
            h.update(f'{tabla}|{huella}\n'.encode())
            n += 1
        conteos[tabla] = n
    return conteos, h.hexdigest()


def versiones(base: Path | str) -> list[dict[str, Any]]:
    """La tabla de versiones de la base, de la primera a la última."""
    ruta = Path(base)
    if not ruta.is_file():
        return []
    cn = _conectar(ruta, solo_lectura=True)
    try:
        cur = cn.execute(f'SELECT * FROM {VERSIONES} ORDER BY version')
        nombres = [d[0] for d in cur.description]
        return [{c: (json.loads(v) if c in ('detalle', 'conteos') and v else v) for c, v in zip(nombres, r)}
                for r in cur]
    finally:
        cn.close()


def filas(base: Path | str, tabla: str, particion: str | None = None, *, todas: bool = False) -> list[dict[str, Any]]:
    """Las filas vigentes de ``tabla`` (de una partición o de todas; con ``todas``, también las de baja), sin las
    columnas de control."""
    cn = _conectar(Path(base), solo_lectura=True)
    try:
        condiciones = ([] if todas else ['vigente = 1']) + (['particion = ?'] if particion else [])
        cur = cn.execute(f'SELECT * FROM {_q(tabla)}' + (' WHERE ' + ' AND '.join(condiciones) if condiciones else '')
                         + ' ORDER BY id', (particion,) if particion else ())
        nombres = [d[0] for d in cur.description]
        return [{c: _de_sql(c, v) for c, v in zip(nombres, fila) if c != 'id' and (todas or c not in CONTROL)}
                for fila in cur]
    finally:
        cn.close()


def filas_nuevas_desde(base: Path | str, version: int) -> dict[str, Any]:
    """116:RF-48: cuántas filas vigentes entraron o cambiaron después de ``version`` (la del último modelo entrenado),
    por tabla, y cuántas había vigentes en esa versión (para la fracción de 113:RF-95)."""
    ruta = Path(base)
    if not ruta.is_file():
        return {'nuevas': 0, 'por_tabla': {}, 'al_entrenar': 0, 'version': 0}
    cn = _conectar(ruta, solo_lectura=True)
    try:
        por_tabla, al_entrenar = {}, 0
        for tabla in _tablas_de_datos(cn):
            por_tabla[tabla] = int(cn.execute(
                f'SELECT COUNT(*) FROM {_q(tabla)} WHERE vigente = 1 AND (version_alta > ? OR '
                'COALESCE(version_cambio, 0) > ?)', (version, version)).fetchone()[0])
            al_entrenar += int(cn.execute(
                f'SELECT COUNT(*) FROM {_q(tabla)} WHERE version_alta <= ? AND '
                '(version_baja IS NULL OR version_baja > ?)', (version, version)).fetchone()[0])
        actual = int(cn.execute(f'SELECT COALESCE(MAX(version), 0) FROM {VERSIONES}').fetchone()[0])
    finally:
        cn.close()
    return {'nuevas': sum(por_tabla.values()), 'por_tabla': por_tabla, 'al_entrenar': al_entrenar,
            'version': actual}


# ------------------------------------------------------------------------------------------- exportaciones (RF-44)
def esquema_arrow(columnas: Sequence[str]):
    import pyarrow as pa
    tipos = {c: (pa.int64() if c in ENTEROS else pa.float64() if c in REALES else pa.list_(pa.float64() if c in LISTAS_NUMERO else pa.string()) if c in LISTAS
                 else pa.string()) for c in columnas}
    return pa.schema([(c, tipos[c]) for c in columnas])


def escribir_parquet(ruta: Path, columnas: Sequence[str], datos: Sequence[Mapping[str, Any]]) -> None:
    """Un Parquet con su esquema tipado (las listas, como lista de texto)."""
    try:
        import pyarrow as pa
        import pyarrow.parquet as pq
    except ImportError as exc:
        raise AlmacenError('el Parquet del dataset necesita pyarrow: pip install pyarrow') from exc
    ruta.parent.mkdir(parents=True, exist_ok=True)
    tabla = pa.Table.from_pylist([{c: f.get(c) for c in columnas} for f in datos], schema=esquema_arrow(columnas))
    pq.write_table(tabla, ruta, compression='zstd')


def leer_parquet(ruta: Path) -> list[dict[str, Any]]:
    import pyarrow.parquet as pq
    return pq.read_table(ruta).to_pylist()


def exportar(base: Path | str, carpeta: Path | str, campos: Mapping[str, Iterable[str]], particiones: Sequence[str]
             ) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    """116:RF-44: desde la base (sus filas vigentes), por tabla de ``campos``: el JSONL de cada partición (lo leen
    ``dataset_regulatorio.leer`` y los guiones de Colab), el Parquet de cada partición y el CSV de la tabla con su
    partición como columna. Solo salen las columnas de ``campos``: la lista que revisa lo que sale (113:RF-23).
    Devuelve (JSONL, demás exportaciones), cada una ``{ruta relativa: {filas, sha256}}``."""
    base, carpeta = Path(base), Path(carpeta)
    jsonl: dict[str, dict[str, Any]] = {}
    otras: dict[str, dict[str, Any]] = {}
    cn = _conectar(base, solo_lectura=True)
    try:
        existentes = set(_tablas_de_datos(cn))
    finally:
        cn.close()
    for tabla, cols in campos.items():
        columnas = sorted(cols)
        todas = filas(base, tabla) if tabla in existentes else []
        for p in particiones:
            de_p = [{c: f.get(c) for c in columnas} for f in todas if f['particion'] == p]
            ruta = carpeta / f'{tabla}_{p}.jsonl'
            publicar_duradero(ruta, ''.join(json.dumps(f, ensure_ascii=False) + '\n' for f in de_p))   # 001:RF-5
            jsonl[ruta.name] = {'filas': len(de_p), 'sha256': sha_fichero(ruta)}
            ruta = carpeta / CARPETA_PARQUET / f'{tabla}_{p}.parquet'
            escribir_parquet(ruta, columnas, de_p)
            otras[ruta.relative_to(carpeta).as_posix()] = {'filas': len(de_p), 'sha256': sha_fichero(ruta)}
        ruta = carpeta / CARPETA_CSV / f'{tabla}.csv'
        ruta.parent.mkdir(parents=True, exist_ok=True)
        with ruta.open('w', encoding='utf-8-sig', newline='') as f:
            w = csv.writer(f)
            w.writerow([*columnas, 'particion'])
            for fila in todas:
                w.writerow([json.dumps(fila.get(c), ensure_ascii=False) if isinstance(fila.get(c), list)
                            else fila.get(c) for c in [*columnas, 'particion']])
        otras[ruta.relative_to(carpeta).as_posix()] = {'filas': len(todas), 'sha256': sha_fichero(ruta)}
    return jsonl, otras


def escribir_calidad(ruta: Path | str, hojas: Mapping[str, tuple[Sequence[str], Sequence[Sequence[Any]]]]) -> None:
    """116:RF-45: el Excel del informe de calidad y de los resúmenes; una hoja que pase del límite de Excel es un error
    (sería un volcado de filas, no un resumen)."""
    from openpyxl import Workbook
    wb = Workbook(write_only=True)
    for nombre, (cabecera, datos) in hojas.items():
        if len(datos) + 1 > FILAS_EXCEL:
            raise AlmacenError(f'la hoja {nombre} tendría {len(datos)} filas: Excel admite {FILAS_EXCEL - 1}')
        ws = wb.create_sheet(nombre[:31])
        ws.append(list(cabecera))
        for fila in datos:
            ws.append([json.dumps(v, ensure_ascii=False) if isinstance(v, (list, dict)) else v for v in fila])
    wb.save(ruta)

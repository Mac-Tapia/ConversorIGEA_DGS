"""Los perfiles de medición por SED: de los archivos de 15 minutos a un P y Q por SED en la máxima de su cabecera.

Spec 118, RF-78 a RF-83. El 2026-12-17 se hizo a mano con un sistema: un TXT de 8 GB (kW sin reactiva) y un libro con
una hoja por SED (kW y kvar) que no cubrían las mismas SED ni los mismos meses. Los de los demás sistemas llegarán
después, con otras fechas, y por eso la regla vive aquí: se indexan una vez por proyecto y cada calibración toma el valor
en el instante de la máxima de su alimentador, que cambia con el periodo.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import shutil
from collections.abc import Callable, Iterable, Mapping
from datetime import datetime
from pathlib import Path
from typing import Any

from ..dominio.numeros_medidos import clave_codigo
from ..dominio.util import publicar_duradero

#: Registros de 15 minutos de la hora de la máxima: la cabecera se calibra con la media de esa hora (004:RF-112).
REGISTRO_MIN = 15
#: Un mes cuenta con al menos un día de registros; con menos, su máximo es el de unas horas sueltas.
REGISTROS_DE_UN_DIA = 96
#: Por encima de estas veces los kVA de la SED, la medida es del factor del medidor o del kVA, no de la demanda.
VECES_KVA_IMPOSIBLE = 3.0
#: Dos archivos que difieren en más del doble para la misma SED no se pueden promediar ni elegir a ciegas.
RAZON_ENTRE_ARCHIVOS = 2.0
#: Menos que esto es el cero del medidor.
KW_CERO = 0.05

_COLUMNAS = {
    'sed': ('codsed', 'sed', 'subestacion'),
    'fecha': ('fechahora', 'fecha hora', 'fecha'),
    'corregida': ('kwsedcorregido', 'kwcorregido'),
    'kw': ('kwsed', 'pkw', 'kw'),
    'kvar': ('qkvar', 'kvarsed', 'kvar'),
    'lectura': ('totalizador', 'kwhtotalizador', 'kwh'),
    'factor': ('factor', 'fm'),
}


class PerfilesError(ValueError):
    """Los archivos de perfiles no se pueden usar; el texto es para el operador."""


def _nombre(texto: Any) -> str:
    import unicodedata

    plano = unicodedata.normalize('NFKD', str(texto or '')).encode('ascii', 'ignore').decode().lower()
    return re.sub(r'[^a-z0-9]', '', plano)


def _columnas(cabecera: Iterable[Any]) -> dict[str, int]:
    nombres = [_nombre(c) for c in cabecera]
    out: dict[str, int] = {}
    for campo, alias in _COLUMNAS.items():
        for a in alias:
            if a.replace(' ', '') in nombres:
                out[campo] = nombres.index(a.replace(' ', ''))
                break
    return out


def _cabecera_texto(ruta: Path) -> tuple[str, list[str]] | None:
    with ruta.open(encoding='utf-8-sig', errors='replace') as fh:
        linea = fh.readline().rstrip('\r\n')
    sep = max('\t;,', key=linea.count)
    campos = linea.split(sep)
    c = _columnas(campos)
    return (sep, campos) if {'sed', 'fecha'} <= set(c) and ({'kw', 'corregida'} & set(c)) else None


def _hojas_de_perfil(ruta: Path):
    """Las hojas de un libro que son el perfil de una SED: ``(hoja, filas, columnas)``; el resto se pasa por alto."""
    from python_calamine import CalamineWorkbook

    with CalamineWorkbook.from_path(str(ruta)) as libro:
        for hoja in libro.sheet_names:
            cabecera = None
            filas = libro.get_sheet_by_name(hoja).to_python()
            for i, fila in enumerate(filas[:15]):
                c = _columnas(fila)
                if 'fecha' in c and 'kw' in c and 'sed' not in c:
                    cabecera = (i, c)
                    break
            if cabecera:
                yield hoja, filas[cabecera[0] + 1:], cabecera[1]


def archivos_de_perfiles(ruta: Path | str) -> list[Path]:
    """Los archivos con perfiles de una ruta, sea el archivo o su carpeta; vacío si es la plantilla de 3.1."""
    ruta = Path(ruta)
    posibles = sorted(p for p in ruta.iterdir() if p.is_file()) if ruta.is_dir() else [ruta]
    out = []
    for p in posibles:
        if p.name.startswith('~$'):
            continue
        sufijo = p.suffix.lower()
        if sufijo in ('.txt', '.csv', '.tsv') and _cabecera_texto(p):
            out.append(p)
        elif sufijo in ('.xlsx', '.xlsm', '.xls', '.xlsb') and next(_hojas_de_perfil(p), None) is not None:
            out.append(p)
    return out


def _numeros(serie):
    import pandas as pd

    if serie.dtype == object and serie.str.contains(',', na=False).any():
        serie = serie.str.replace(',', '.', regex=False)
    return pd.to_numeric(serie, errors='coerce')


def _minutos(fechas):
    """Minutos desde 1970 y cuáles son válidas; el día primero solo si en ISO no se entiende ninguna."""
    import pandas as pd

    t = pd.to_datetime(fechas, errors='coerce', format='ISO8601')
    if len(t) and t.isna().all() and fechas.notna().any():
        t = pd.to_datetime(fechas, errors='coerce', dayfirst=True, format='mixed')
    return t.to_numpy('datetime64[m]').astype('int64'), t.notna().to_numpy()


def _leer_texto(ruta: Path, cancelado: Callable[[], bool], trozo: int):
    """``clave → (nombre, t, p, q)`` de un texto con una fila por registro. 118:RF-79: por trozos, sin cargarlo entero.

    El mes sin factor (el último, 1,4 millones de registros del caso real) trae solo la lectura del medidor: sus kW son
    la lectura por el último factor de la SED y por las veces que cabe su intervalo en la hora.
    """
    import numpy as np
    import pandas as pd

    sep, campos = _cabecera_texto(ruta)                                                       # type: ignore[misc]
    c = _columnas(campos)
    partes: dict[str, list[Any]] = {}
    nombres: dict[str, str] = {}
    lector = pd.read_csv(ruta, sep=sep, header=0, usecols=sorted(set(c.values())), dtype=str, quoting=3,
                         encoding='utf-8-sig', encoding_errors='replace', on_bad_lines='skip', chunksize=trozo)
    campo = {k: campos[i] for k, i in c.items()}
    for df in lector:
        if cancelado():
            raise PerfilesError('Lectura de los perfiles cancelada.')
        df.columns = [str(x).lstrip('\ufeff') for x in df.columns]
        t, vale = _minutos(df[campo['fecha']])
        def col(k, df=df):
            return (_numeros(df[campo[k]]).to_numpy('float32') if k in campo
                    else np.full(len(df), np.nan, 'float32'))
        kw, kwc, q, lec, fac = (col(k) for k in ('kw', 'corregida', 'kvar', 'lectura', 'factor'))
        # Con columna corregida, la que se quitó por anómala (kW sin su corregida) no vuelve por la cruda.
        p = np.where(np.isnan(kwc) & ~np.isnan(kw), np.nan, kwc) if 'corregida' in campo else kw
        sirve = vale & (~np.isnan(p) | (~np.isnan(lec) & np.isnan(kw)))
        datos = np.column_stack([p, q, lec, fac, kw])
        for sed, idx in df[sirve].groupby(df[campo['sed']][sirve].str.strip(), sort=False).indices.items():
            clave = clave_codigo(sed)
            nombres.setdefault(clave, sed)
            filas = np.flatnonzero(sirve)[idx]
            partes.setdefault(clave, []).append((t[filas].astype('int32'), datos[filas]))
    for clave in list(partes):
        trozos = partes.pop(clave)
        t = np.concatenate([a for a, _ in trozos])
        d = np.concatenate([b for _, b in trozos])
        orden = np.argsort(t, kind='stable')
        t, d = t[orden], d[orden]
        p, q, lec, fac, kw = d.T
        con = np.flatnonzero((lec > 0) & (fac > 0) & (kw > 0))
        falta = np.isnan(p)
        if falta.any():
            if con.size:
                k = con[-1]
                p = np.where(falta, lec * fac[k] * round(float(kw[k] / (lec[k] * fac[k]))), p)
            t, p, q = t[~np.isnan(p)], p[~np.isnan(p)], q[~np.isnan(p)]
        if t.size:
            yield clave, nombres[clave], t, p.astype('float32'), q


def _leer_libro(ruta: Path, cancelado: Callable[[], bool]):
    import numpy as np
    import pandas as pd

    for hoja, filas, c in _hojas_de_perfil(ruta):
        if cancelado():
            raise PerfilesError('Lectura de los perfiles cancelada.')
        df = pd.DataFrame(filas)
        t, vale = _minutos(df[c['fecha']].map(lambda v: v if isinstance(v, datetime) else (str(v) if v else None)))
        p = pd.to_numeric(df[c['kw']], errors='coerce').to_numpy('float32')
        q = (pd.to_numeric(df[c['kvar']], errors='coerce').to_numpy('float32') if 'kvar' in c
             else np.full(len(df), np.nan, 'float32'))
        sirve = vale & ~np.isnan(p) & (p >= 0)
        if sirve.any():
            orden = np.argsort(t[sirve], kind='stable')
            yield clave_codigo(hoja), hoja.strip(), t[sirve][orden].astype('int32'), p[sirve][orden], q[sirve][orden]


def indexar(ruta: Path | str, destino: Path, *, cancelado: Callable[[], bool] = lambda: False,
            log: Callable[[str], None] = lambda _t: None, trozo: int = 1_000_000) -> dict[str, Any]:
    """118:RF-78: guarda en ``destino`` los perfiles de los archivos, una pieza por SED y archivo.

    Se escribe aparte y se cambia al final: un archivo que no se puede leer deja el índice anterior como estaba.
    """
    import numpy as np

    archivos = archivos_de_perfiles(ruta)
    if not archivos:
        raise PerfilesError(f'{Path(ruta).name} no trae perfiles de medición por SED: hace falta un texto con SED, '
                            'fecha y kW, o un libro con una hoja por SED con su fecha y su P.')
    nuevo = destino.with_name(destino.name + '.nuevo')
    shutil.rmtree(nuevo, ignore_errors=True)
    nuevo.mkdir(parents=True)
    seds: dict[str, dict[str, Any]] = {}
    fuentes = []
    for n, archivo in enumerate(archivos):
        leer = _leer_texto(archivo, cancelado, trozo) if archivo.suffix.lower() in ('.txt', '.csv', '.tsv') else (
            _leer_libro(archivo, cancelado))
        cuantas = 0
        for clave, nombre, t, p, q in leer:
            pieza = f"{hashlib.sha1(clave.encode()).hexdigest()[:16]}_{n}.npz"
            np.savez(nuevo / pieza, t=t, p=p, q=q)
            seds.setdefault(clave, {'sed': nombre, 'piezas': []})['piezas'].append([n, pieza])
            cuantas += 1
        est = archivo.stat()
        fuentes.append({'archivo': archivo.name, 'size': est.st_size, 'mtime_ns': est.st_mtime_ns, 'sed': cuantas})
        log(f'Perfiles por SED: {archivo.name}, {cuantas} SED con registros.')
    if not seds:
        shutil.rmtree(nuevo, ignore_errors=True)
        raise PerfilesError('Los archivos de perfiles no traen ningún registro con fecha y kW.')
    version = hashlib.sha256(json.dumps(fuentes, sort_keys=True).encode()).hexdigest()[:20]
    publicar_duradero(nuevo / 'indice.json', json.dumps({'version': version, 'fuentes': fuentes, 'seds': seds},
                                                        ensure_ascii=False))                     # 001:RF-5
    shutil.rmtree(destino, ignore_errors=True)
    nuevo.rename(destino)
    return {'version': version, 'fuentes': fuentes, 'sed': len(seds)}


def leer_indice(destino: Path) -> dict[str, Any] | None:
    try:
        return json.loads((destino / 'indice.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None


def _mes(t):
    return t.astype('datetime64[m]').astype('datetime64[M]').astype('int64')


def _sostenido(p) -> float:
    """El valor que la medición alcanza más de una hora: el percentil 99,9 o, con pocos registros, el quinto mayor."""
    import numpy as np

    return float(np.quantile(p, max(0.0, min(0.999, 1.0 - 4.0 / len(p))), method='lower'))


def valor_de_sed(series: Iterable[tuple[str, Any, Any, Any]], instante: datetime, kva: float | None,
                 *, fp: float) -> dict[str, Any]:
    """118:RF-80 a RF-82: P y Q de una SED en la máxima de su cabecera, o por qué no se puede decir.

    ``series``: ``(archivo, t, p, q)`` por archivo. En la hora de la máxima, la media de sus registros; sin ellos o en
    cero, el máximo del mes de la máxima, y si ese mes no se midió, el del último mes medido (usuario, 2026-12-17: «si
    ha habido registro debes ponerle el máximo del mes»). Gana el archivo que mide la reactiva; sin ella, ``fp``.
    """
    import numpy as np

    from ..aplicacion.demanda_medida import ventana_sostenida_min

    t0 = int(np.datetime64(instante, 'm').astype('int64'))
    resto = max(0, ventana_sostenida_min() - REGISTRO_MIN)                                     # 004:RF-159
    series = sorted(series, key=lambda s: not bool(np.isfinite(s[3]).any()))
    tope = VECES_KVA_IMPOSIBLE * kva if kva else math.inf

    def sale(p: float, q: float, origen: str, fecha: int, archivo: str) -> dict[str, Any]:
        # La reactiva va en valor absoluto: una SED es una carga, y 39 medidores la traían con el signo cambiado.
        q = abs(q) if math.isfinite(q) else p * math.tan(math.acos(fp))
        s = math.hypot(p, q)
        out = {'kw': round(p, 3), 'kvar': round(q, 3), 'origen': origen, 'archivo': archivo,
               'fecha': str(np.datetime64(fecha, 'm')).replace('T', ' '),
               'carga_pct': round(100.0 * s / kva, 1) if kva else None}
        if s > tope:
            return {**out, 'motivo': f'pide {100.0 * s / kva:,.0f} % de su potencia instalada: revise el factor del '
                                     'medidor o los kVA'}                                     # type: ignore[operator]
        return out

    for archivo, t, p, q in series:
        hora = (t >= t0) & (t <= t0 + resto)
        if not hora.any() or float(p[hora].mean()) < KW_CERO:
            continue
        for otro, t2, p2, _q2 in series:
            if otro == archivo:
                continue
            _c, i, j = np.intersect1d(t, t2, return_indices=True)
            vivos = (p[i] > KW_CERO) & (p2[j] > KW_CERO)
            if vivos.sum() >= REGISTROS_DE_UN_DIA:
                razon = float(p[i][vivos].sum() / p2[j][vivos].sum())
                if not 1 / RAZON_ENTRE_ARCHIVOS <= razon <= RAZON_ENTRE_ARCHIVOS:
                    return {**sale(float(p[hora].mean()), float(q[hora].mean()), 'máxima', t0, archivo),
                            'motivo': f'{archivo} mide {razon:.2f} veces lo de {otro}'}
        return sale(float(p[hora].mean()), float(q[hora].mean()), 'máxima', t0, archivo)

    mes = int(_mes(np.array([t0]))[0])
    mejor = None
    for n, (archivo, t, p, q) in enumerate(series):
        # Un salto del medidor (26 357 400 kW en una SED de 100 kVA) no es su máximo: pasa de sus kVA y de su historia.
        vale = p >= KW_CERO
        if kva:
            vale &= ~((p > 2 * kva) & (p > 3 * _sostenido(p)))
        meses = _mes(t)
        for m in np.unique(meses[vale]):
            del_mes = meses == m
            k = np.flatnonzero(del_mes & vale)
            i = k[int(np.argmax(p[k]))]
            orden = (del_mes.sum() < REGISTROS_DE_UN_DIA, m != mes, m > mes, abs(int(m) - mes), n)
            if mejor is None or orden < mejor[0]:
                mejor = (orden, float(p[i]), float(q[i]), int(t[i]), archivo, _sostenido(p[del_mes]),
                         int((del_mes & vale).sum()), int(del_mes.sum()))
    if mejor is None:
        return {'motivo': 'su medición marca cero'}
    _o, p, q, t, archivo, sostenido, vivos, del_mes_n = mejor
    out = sale(p, q, 'máximo del mes', t, archivo)
    # Ocho registros con valor en un mes entero en cero no son demanda, aunque pasen de una hora (Ica, octubre de 2026).
    suelto = vivos < REGISTROS_DE_UN_DIA and vivos < 0.1 * del_mes_n
    if 'motivo' not in out and (suelto or sostenido < 0.3 * p):
        out['motivo'] = 'su máximo del mes es un pico suelto sobre una medición en cero'
    return out


def demandas_en_la_maxima(destino: Path, seds: Iterable[str], instante: datetime, kva: Mapping[str, float | None], *,
                          fp: float) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """118:RF-80: las SED medidas de un alimentador con su P y Q en su máxima, y aparte las que hay que revisar.

    Las que no están en los archivos no salen en ninguna de las dos: siguen escaladas, como hasta ahora.
    """
    import numpy as np

    indice = leer_indice(destino)
    if not indice:
        return [], []
    potencia = {clave_codigo(str(s)): v for s, v in kva.items()}
    nombres = [f['archivo'] for f in indice['fuentes']]
    buenas, revisar = [], []
    for sed in sorted({str(s) for s in seds}):
        ficha = indice['seds'].get(clave_codigo(sed))
        if not ficha:
            continue
        series = []
        for n, pieza in ficha['piezas']:
            with np.load(destino / pieza) as z:
                series.append((nombres[n], z['t'], z['p'], z['q']))
        k = potencia.get(clave_codigo(sed))
        v = {'sed': sed, 'kva': k, **valor_de_sed(series, instante, k, fp=fp)}
        (revisar if v.get('motivo') else buenas).append(v)
    return buenas, revisar


def escribir_resultado(valores: Mapping[str, Mapping[str, Any]], ruta: Path) -> Path:
    """118:RF-83: el libro con lo que se puso en cada SED: su alimentador, de qué hora y archivo salió, y lo que falta.

    La hoja «cargas» es la plantilla de 3.1, así que el operador puede corregir un valor y subirla.
    """
    from openpyxl import Workbook

    from ..aplicacion.cargas_pf import DEMANDA_COLUMNS

    libro = Workbook()
    hoja = libro.active
    hoja.title = 'cargas'
    hoja.append(list(DEMANDA_COLUMNS))
    aparte = [['Alimentador', 'SED', 'Máxima de la cabecera', 'Motivo', 'kW', 'kvar', 'kVA instalados']]
    for al in sorted(valores):
        v = valores[al]
        for x in v.get('demandas') or []:
            carga = f", {x['carga_pct']:g} % de {x['kva']:g} kVA" if x.get('kva') else ''
            hoja.append([x['sed'], x['kw'], x['kvar'], None, None, None,
                         f"{al}, máxima {v['instante']}: {x['origen']} ({x['fecha']}, {x['archivo']}){carga}"])
        for x in v.get('revisar') or []:
            aparte.append([al, x['sed'], v['instante'], x['motivo'], x.get('kw'), x.get('kvar'), x.get('kva')])
    ruta.parent.mkdir(parents=True, exist_ok=True)
    libro.save(ruta)
    if len(aparte) > 1:
        # En otro libro: el lector de 3.1 recorre todas las hojas y tomaría estas por demandas.
        libro = Workbook()
        libro.active.title = 'por revisar'
        for fila in aparte:
            libro.active.append(fila)
        libro.save(ruta.with_name(ruta.stem + '_por_revisar.xlsx'))
    return ruta

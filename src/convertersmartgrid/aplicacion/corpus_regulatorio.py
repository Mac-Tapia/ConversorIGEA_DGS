"""Corpus regulatorio público de todas las distribuidoras: índice con huella y descarga reanudable (116:RF-18, T7).

Usuario, 2026-12-08: «descarga las resoluciones de sanción con sus multas y los cálculos de las multas; de todas las
empresas del PIT, VNR y VAD, para hacer un dataset sólido con datos históricos». El dataset tabular (``dataset_regulatorio``)
lee lo que hay en disco; aquí se decide qué se baja y qué ya está, sin bajar nada dos veces:

- el catálogo es la lista de lo publicado (URL, empresa, periodo y clase), que arma quien recorre el sitio del regulador;
- cada fichero se baja uno a la vez, a un ``.part`` que se reanuda desde su último byte si la descarga se corta;
- el índice guarda de cada URL su fichero, tamaño, fecha y sha256; una URL ya bajada cuyo fichero conserva su huella no se
  pide otra vez, y un contenido con la misma huella que otro ya guardado no se guarda dos veces;
- no se envía nada del usuario: solo la URL y, al reanudar, el byte desde el que se sigue.

El transporte se inyecta (``obtener``): la prueba usa un sitio simulado y ``tools/corpus_regulatorio.py``, ``urllib``.
"""
from __future__ import annotations

import hashlib
import json
import os
from collections import Counter
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping

from ..dominio.util import nombre_seguro, publicar_duradero

#: Las clases del corpus (116:RF-18): procesos, supervisión y liquidaciones del PIT, VAD, VNR y sanciones.
CLASES = ('pit_proceso', 'pit_supervision', 'pit_liquidacion', 'vad', 'vnr', 'sancion')
INDICE = 'indice_corpus.json'
ESQUEMA = 'corpus_regulatorio_v1'
_BLOQUE = 1 << 20

#: ``obtener(url, desde)`` → (código HTTP, trozos del cuerpo). ``desde`` > 0 pide el resto (206); un 200 es el entero.
Obtener = Callable[[str, int], tuple[int, Iterable[bytes]]]


class CorpusError(ValueError):
    pass


@dataclass(frozen=True)
class Publicado:
    """Un fichero publicado por el regulador: dónde está y de qué empresa, periodo y clase es."""

    url: str
    empresa: str
    periodo: str
    clase: str
    nombre: str
    #: El proceso del regulador al que pertenece («PIT_2025_2029_MODIFICACION»), si el catálogo lo dice (T7b).
    proceso: str = ''

    def ruta_relativa(self) -> str:
        partes = [self.clase, nombre_seguro(self.empresa) or 'sin_empresa', nombre_seguro(self.periodo) or 'sin_periodo']
        base, punto, ext = self.nombre.rpartition('.')
        nombre = (nombre_seguro(base) + punto + nombre_seguro(ext)) if punto else nombre_seguro(self.nombre)
        return '/'.join([*partes, nombre or 'fichero'])


def leer_catalogo(datos: Any) -> list[Publicado]:
    """El catálogo de lo publicado (``{"publicados": [{url, empresa, periodo, clase, nombre}]}``), validado campo a
    campo; una URL repetida es un error, porque se bajaría dos veces."""
    lista = datos.get('publicados') if isinstance(datos, Mapping) else None
    if not isinstance(lista, list):
        raise CorpusError('el catálogo no trae la lista «publicados»')
    vistos, out = set(), []
    for i, p in enumerate(lista):
        if not isinstance(p, Mapping):
            raise CorpusError(f'publicados[{i}]: tiene que ser un objeto')
        faltan = [c for c in ('url', 'empresa', 'periodo', 'clase') if not str(p.get(c) or '').strip()]
        if faltan:
            raise CorpusError(f'publicados[{i}]: falta {", ".join(faltan)}')
        if p['clase'] not in CLASES:
            raise CorpusError(f'publicados[{i}].clase: tiene que ser una de {list(CLASES)}, no {p["clase"]!r}')
        if p['url'] in vistos:
            raise CorpusError(f'publicados[{i}].url: {p["url"]} está repetida')
        vistos.add(p['url'])
        nombre = str(p.get('nombre') or p['url'].rstrip('/').rsplit('/', 1)[-1])
        out.append(Publicado(str(p['url']), str(p['empresa']), str(p['periodo']), str(p['clase']), nombre,
                             str(p.get('proceso') or '')))
    return out


def _sha(ruta: Path) -> str:
    h = hashlib.sha256()
    with ruta.open('rb') as f:
        for trozo in iter(lambda: f.read(_BLOQUE), b''):
            h.update(trozo)
    return h.hexdigest()


def leer_indice(carpeta: Path | str) -> dict[str, Any]:
    ruta = Path(carpeta) / INDICE
    if not ruta.is_file():
        return {'esquema': ESQUEMA, 'ficheros': {}}
    datos = json.loads(ruta.read_text(encoding='utf-8'))
    if datos.get('esquema') != ESQUEMA:
        raise CorpusError(f'{ruta.name}: no es un índice {ESQUEMA}')
    return datos


def _guardar(carpeta: Path, indice: Mapping[str, Any]) -> None:
    publicar_duradero(carpeta / INDICE, json.dumps(indice, ensure_ascii=False, indent=1, sort_keys=True) + '\n')


def _vigente(carpeta: Path, entrada: Mapping[str, Any] | None) -> bool:
    """Lo ya bajado sigue valiendo si su fichero está y conserva la huella del índice."""
    if not entrada:
        return False
    ruta = carpeta / entrada['fichero']
    if not (ruta.is_file() and ruta.stat().st_size == entrada['tamano']):
        return False
    try:
        return _sha(ruta) == entrada['sha256']
    except OSError:
        # 116:RF-18: en una carpeta de la nube (Google Drive en streaming, 21-12) un fichero que solo está en la nube
        # puede no dejarse leer («Invalid argument») aunque esté entero: la descarga de 1 712 ficheros se cortó en él
        # tras dos horas. Con su tamaño intacto cuenta como bajado, no se pide otra vez y no corta lo demás.
        return True


def descargar(publicados: Iterable[Publicado], carpeta: Path | str, *, obtener: Obtener,
              ahora: Callable[[], str] = lambda: datetime.now(timezone.utc).isoformat(timespec='seconds'),
              cancelado: Callable[[], bool] | None = None,
              ruta: Callable[[Publicado], str] | None = None) -> dict[str, Any]:
    """116:RF-18: baja uno a uno lo publicado que falta, reanudando lo cortado, y deja el índice al día tras cada
    fichero. Devuelve qué se bajó, qué ya estaba, qué se repetía por huella y qué falló (con su motivo).

    ``ruta`` da la ruta relativa de cada fichero (por defecto, clase/empresa/periodo/nombre). Un fichero que ya está en
    su ruta sin estar en el índice (lo bajó antes otro descargador) no se pisa: se adopta con su huella (T7b)."""
    carpeta = Path(carpeta)
    carpeta.mkdir(parents=True, exist_ok=True)
    indice = leer_indice(carpeta)
    ficheros = indice['ficheros']
    por_huella = {e['sha256']: e['fichero'] for e in ficheros.values()}
    ruta = ruta or Publicado.ruta_relativa
    out: dict[str, list[Any]] = {'bajados': [], 'ya_estaban': [], 'adoptados': [], 'repetidos': [], 'fallidos': []}
    for p in publicados:
        if cancelado is not None and cancelado():
            out['fallidos'].append({'url': p.url, 'motivo': 'cancelado antes de empezar'})
            continue
        if _vigente(carpeta, ficheros.get(p.url)):
            out['ya_estaban'].append(p.url)
            continue
        relativa = ruta(p)
        destino = carpeta / relativa
        if p.url not in ficheros and destino.is_file():
            try:
                sha = _sha(destino)
            except OSError as exc:
                # 21-12: Google Drive en streaming da «Invalid argument» al leer un fichero que aún no bajó a disco; la
                # descarga cayó tras horas. Se anota y sigue; la siguiente pasada lo adopta.
                out['fallidos'].append({'url': p.url, 'motivo': f'no se pudo leer el fichero ya presente: {exc}'})
                continue
            ficheros[p.url] = {**asdict(p), 'fichero': relativa, 'sha256': sha, 'tamano': destino.stat().st_size,
                               'fecha': ahora()}
            por_huella.setdefault(sha, relativa)
            out['adoptados'].append(p.url)
            _guardar(carpeta, indice)
            continue
        parte = destino.with_name(destino.name + '.part')
        destino.parent.mkdir(parents=True, exist_ok=True)
        desde = parte.stat().st_size if parte.is_file() else 0
        try:
            codigo, cuerpo = obtener(p.url, desde)
            if codigo not in (200, 206):
                raise CorpusError(f'el sitio respondió {codigo}')
            # Pidió seguir y el sitio mandó el fichero entero: se empieza de nuevo, no se pega detrás.
            modo = 'ab' if desde and codigo == 206 else 'wb'
            with parte.open(modo) as f:
                for trozo in cuerpo:
                    f.write(trozo)
                f.flush()
                os.fsync(f.fileno())
        except Exception as exc:  # noqa: BLE001 - el corte de una descarga se anota y la siguiente sigue
            out['fallidos'].append({'url': p.url, 'motivo': str(exc) or type(exc).__name__,
                                    'parcial': parte.stat().st_size if parte.is_file() else 0})
            continue
        try:
            sha = _sha(parte)
        except OSError as exc:                                                # el mismo caso de la nube
            out['fallidos'].append({'url': p.url, 'motivo': f'no se pudo leer lo bajado: {exc}',
                                    'parcial': parte.stat().st_size if parte.is_file() else 0})
            continue
        # Solo se reutiliza un fichero que sigue intacto: si el de esa huella se dañó (es el mismo que se baja para
        # repararlo), se reemplaza en vez de apuntar a la copia dañada.
        previo = carpeta / por_huella[sha] if sha in por_huella else None
        if previo is not None and previo.is_file() and _sha(previo) == sha:
            parte.unlink()
            fichero = por_huella[sha]
            out['repetidos'].append(p.url)
        else:
            os.replace(parte, destino)
            fichero = relativa
            por_huella[sha] = fichero
            out['bajados'].append(p.url)
        ficheros[p.url] = {**asdict(p), 'fichero': fichero, 'sha256': sha,
                           'tamano': (carpeta / fichero).stat().st_size, 'fecha': ahora()}
        _guardar(carpeta, indice)
    return out


def _por_clase(filas: Iterable[Mapping[str, Any]]) -> dict[str, dict[str, list[str]]]:
    clases: dict[str, dict[str, set[str]]] = {}
    for e in filas:
        clases.setdefault(e['clase'], {}).setdefault(e['empresa'], set()).add(e['periodo'])
    return {c: {k: sorted(v) for k, v in sorted(emp.items())} for c, emp in sorted(clases.items())}


def resumen(indice: Mapping[str, Any]) -> dict[str, Any]:
    """Qué empresas y periodos tiene el corpus, en total y por clase (``clases``): lo que el dataset puede usar."""
    ficheros = list((indice.get('ficheros') or {}).values())
    periodos: dict[str, set[str]] = {}
    for e in ficheros:
        periodos.setdefault(e['empresa'], set()).add(e['periodo'])
    return {'ficheros': len(ficheros), 'empresas': sorted(periodos),
            'periodos': {k: sorted(v) for k, v in sorted(periodos.items())},
            'por_clase': dict(sorted(Counter(e['clase'] for e in ficheros).items())),
            'clases': _por_clase(ficheros)}


#: 116:RF-35: dónde marca el índice lo extraído de los ficheros sueltos (los que están en disco sin URL en el índice).
SUELTOS_EXTRAIDOS = 'sueltos_extraidos'


def marca_de(indice: Mapping[str, Any], ruta: str, url: str = '') -> Mapping[str, Any] | None:
    """116:RF-36: la marca de extraído de un fichero (por su URL si está en el índice; si no, por su ruta)."""
    if url and url in (indice.get('ficheros') or {}):
        return (indice['ficheros'][url] or {}).get('extraido')
    return (indice.get(SUELTOS_EXTRAIDOS) or {}).get(ruta)


def extraido_vigente(indice: Mapping[str, Any], ruta: str, sha256: str, url: str = '') -> bool:
    """116:RF-36: si el fichero está marcado como extraído con la misma huella que tiene hoy."""
    marca = marca_de(indice, ruta, url)
    return bool(marca) and marca.get('sha256') == sha256


def marcar_extraidos(carpeta: Path | str, extraidos: Iterable[Mapping[str, str]], huella_dataset: str, *,
                     ahora: Callable[[], str] = lambda: datetime.now(timezone.utc).isoformat(timespec='seconds')
                     ) -> int:
    """116:RF-35: marca en el índice cada fichero cuyas filas están en el dataset verificado ``huella_dataset``: su URL
    (o su ruta, si es un fichero suelto), la huella del fichero leído y la del dataset. Nunca borra un fichero ni una
    entrada; una URL cuya huella del índice ya no es la leída no se marca (el fichero cambió después). Devuelve cuántas
    marcó."""
    if not huella_dataset:
        raise CorpusError('sin la huella del dataset no se marca nada')
    carpeta = Path(carpeta)
    indice = leer_indice(carpeta)
    ficheros = indice.setdefault('ficheros', {})
    sueltos = indice.setdefault(SUELTOS_EXTRAIDOS, {})
    n = 0
    for e in extraidos:
        marca = {'sha256': e['sha256'], 'dataset': huella_dataset, 'fecha': ahora()}
        url = str(e.get('url') or '')
        if url and url in ficheros:
            if ficheros[url].get('sha256') != e['sha256']:
                continue
            ficheros[url]['extraido'] = marca
        else:
            sueltos[str(e['ruta'])] = marca
        n += 1
    _guardar(carpeta, indice)
    return n


def faltan(publicados: Iterable[Publicado], indice: Mapping[str, Any]) -> dict[str, dict[str, list[str]]]:
    """116:RF-18 (T7b): por clase, las empresas y periodos del catálogo de los que el índice no tiene ningún fichero."""
    hay = {(e['clase'], e['empresa'], e['periodo']) for e in (indice.get('ficheros') or {}).values()}
    return _por_clase(asdict(p) for p in publicados if (p.clase, p.empresa, p.periodo) not in hay)

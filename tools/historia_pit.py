#!/usr/bin/env python
"""Une lo que dejaron todos los PIT y sus modificatorias: observaciones, clientes y alternativas (107:RF-252 a RF-265).

    python tools/historia_pit.py --carpeta CARPETA [--carpeta OTRA] --salida CARPETA [--siglas SIGLAS.json]
                                 [--catalogo CATALOGO.json] [--paginas CACHE] [--solo observaciones,clientes,alternativas]
                                 [--principal SIGLA] [--area N] [--tarea pit|vad]
                                 [--workers 4]

Recorre las carpetas de documentos ya bajados (``tools/corpus_regulatorio.py``) y deja en ``--salida``:

- ``observaciones_pit.xlsx``: lo que el regulador observó a cada propuesta, qué temas se repiten y qué empresas reinciden;
- ``clientes_f100.xlsx``: los clientes libres e importantes de todos los F-100, uno por fila y un año por columna, con la
  potencia que entra cada año;
- ``alternativas_pit.xlsx`` y ``.jsonl``: las alternativas que se compararon, su costo y la elegida.

Con ``--tarea vad`` lee los informes de absolución de los estudios de costos del VAD, con su propio lector (116:RF-67), y deja
``observaciones_vad`` y ``alternativas_vad``.

El periodo, el área y la empresa salen de la ruta (``…/AREA_08/2021-2025/…``, ``…/<SIGLA>/PIT_2021_2025_MODIFICACION/…``).
Entre los F-100 de un mismo plan y etapa manda el de ``--principal`` y, después, el guardado más
tarde, según la fecha que lleva el propio libro.
``--catalogo`` los corrige o completa por fichero: ``{"documentos": [{"ruta" o "nombre", "plan", "etapa", "area", "empresa",
"orden", "resultado"}]}``; una entrada con ``resultado`` y sin fichero es un documento que no se halló y así sale en las
fuentes. ``--siglas``: ``{"siglas": [{"alias": "A|B", "sigla": "X"}]}``. Los libros llevan nombres de clientes: la salida va
fuera de git. No conecta con nada.

Códigos de salida: 0 hecho; 1 error de uso; 2 algún documento no se pudo leer (las fuentes dicen cuál).
"""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import re
import sys
import zipfile
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from pathlib import Path
from typing import Any

_REPO = Path(__file__).resolve().parents[1]
if str(_REPO / 'src') not in sys.path:
    sys.path.insert(0, str(_REPO / 'src'))

_CLASES = ('observaciones', 'clientes', 'alternativas')


def fuente_de(ruta: Path) -> dict[str, Any]:
    """Periodo, etapa, área y empresa de un documento, leídos de su ruta."""
    p = ruta.as_posix()
    regla = r'(20\d\d)[-_](20\d\d)(_MOD\w*)?'
    plan = re.findall(regla, ruta.parent.as_posix()) or re.findall(regla, ruta.name) or [('', '', '')]
    ini, fin, mod = plan[-1]
    area = re.search(r'AREA_(\d\d)', p)
    empresa = re.search(r'/([A-ZÑ]{3,})/PIT_20', p) or re.match(r'([A-ZÑ]+)__PIT', ruta.name)
    return {'plan': f'{ini}-{fin}' if ini else '', 'etapa': 'modificatoria' if mod else 'fijación',
            'area': area[1] if area else '', 'empresa': empresa[1] if empresa else '', 'documento': ruta.name,
            'orden': int(ini or 0) * 100 + (50 if mod else 0)}


def fecha_interna(ruta: Path) -> int:
    """AAAAMMDD de la última vez que se guardó el libro, según él mismo; 0 si no lo dice. La del disco es la de la descarga."""
    with contextlib.suppress(zipfile.BadZipFile, KeyError, OSError), zipfile.ZipFile(ruta) as z:
        if m := re.search(rb'<dcterms:modified[^>]*>(\d{4})-(\d\d)-(\d\d)', z.read('docProps/core.xml')):
            return int(b''.join(m.groups()))
    return 0


def _docx(ruta: Path) -> list[dict[str, Any]]:
    """El texto en el orden del documento. El lector del corpus deja las tablas al final, y aquí el cuadro de costos es de la
    alternativa que lo precede: fuera de su sitio daba a un sistema los costos de otro."""
    import docx
    from docx.table import Table

    out: list[str] = []
    for x in docx.Document(str(ruta)).iter_inner_content():
        if not isinstance(x, Table):
            out.append(x.text)
            continue
        for fila in x.rows:
            t = [' '.join(y.text.split()) for y in fila.cells]
            c = [k for i, k in enumerate(t) if k and (not i or k != t[i - 1])]     # una celda combinada sale repetida
            parte = c and re.match(r'alternativa\s+\S+$', c[0], re.I) and len(c) > 1 and re.search(r'[a-z]{4}', c[1])
            out.append(('\n' if parte else '  ').join(c))
    return [{'pagina': 1, 'texto': '\n'.join(out)}]


def _paginas(ruta: Path, cache: Path | None) -> tuple[list[dict[str, Any]], str]:
    from convertersmartgrid.adaptadores.lector_corpus import leer_pdf

    def lee() -> tuple[list[dict[str, Any]], str]:
        return leer_pdf(ruta) if ruta.suffix.lower() == '.pdf' else (_docx(ruta), '')

    if cache is None:
        return lee()
    e = ruta.stat()
    g = cache / f'{hashlib.sha256(f"{ruta.resolve()}|{e.st_size}|{e.st_mtime_ns}{'|orden' if ruta.suffix.lower() == '.docx' else ''}".encode()).hexdigest()[:24]}.json'
    if g.is_file():
        d = json.loads(g.read_text(encoding='utf-8'))
        return d['paginas'], d['causa']
    paginas, causa = lee()
    cache.mkdir(parents=True, exist_ok=True)
    g.write_text(json.dumps({'paginas': paginas, 'causa': causa}, ensure_ascii=False), encoding='utf-8')
    return paginas, causa


def leer(tarea: tuple[Path, dict[str, Any], tuple[str, ...], Path | None]) -> dict[str, Any]:
    """Lo que da un documento; un documento que revienta no para a los demás y queda con su causa."""
    ruta, fuente, clases, cache = tarea
    vad = fuente.get('tarea') == 'vad'
    from convertersmartgrid.adaptadores.pit import alternativas_historicas as alt
    from convertersmartgrid.adaptadores.pit import clientes_f100 as cli
    from convertersmartgrid.adaptadores.pit import observaciones_historicas as obs

    out: dict[str, Any] = {'fuente': fuente, 'observaciones': [], 'clientes': [], 'alternativas': [], 'error': ''}
    try:
        if ruta.suffix.lower() not in ('.pdf', '.docx'):
            if 'clientes' in clases:
                out['clientes'] = cli.leer_f100(ruta, fuente)
                ajenas = {c['area'] for c in out['clientes'] if c['area'] and fuente.get('pide_area') and c['area'] != fuente['pide_area']}
                if ajenas:
                    out['clientes'], out['descartado'] = [], f"es del área {', '.join(sorted(ajenas))}: no se une"
            return out
        paginas, causa = _paginas(ruta, cache)
        out['paginas'] = len(paginas)
        if not paginas:
            out['error'] = causa or 'sin texto'
            return out
        if 'observaciones' in clases:
            if vad:
                from convertersmartgrid.adaptadores.vad import observaciones_historicas as obs_vad
                # El proceso del VAD nombra dos periodos en la ruta, uno por grupo de empresas: manda el que dice el informe.
                fuente['plan'] = fuente.get('plan_dado') or obs_vad.periodo_de(paginas) or fuente['plan']
                clase, extraer = 'informe', obs_vad.extraer
            else:
                clase, extraer = 'informe' if len(paginas) > 25 else 'oficio', obs.extraer
            out['clase'] = clase
            out['observaciones'] = [{**o, 'clase': clase} for o in extraer(
                paginas, {**fuente, 'periodo': fuente['plan'], 'clase': clase})]
            out['conclusiones'] = obs.conclusiones_en(paginas) if clase == 'informe' else None
        if 'alternativas' in clases:
            out['alternativas'] = alt.extraer_alternativas(paginas, fuente)
    except Exception as exc:  # noqa: BLE001 - es el borde: se anota y se sigue con los demás documentos
        out['error'] = f'{type(exc).__name__}: {exc}'
    return out


def _sin_huella(f: Path) -> tuple[str, str]:
    return str(f.parent), re.sub(r'^[0-9a-f]{10}_', '', f.stem).lower()


def _tareas(a: argparse.Namespace, catalogo: list[dict[str, Any]], clases: tuple[str, ...]) -> list[tuple]:
    por_ruta = {str(Path(c['ruta'])).lower(): c for c in catalogo if c.get('ruta')}
    por_nombre = {c['nombre'].lower(): c for c in catalogo if c.get('nombre')}
    vistos: set[str] = set()
    pdf = {_sin_huella(f) for c in a.carpeta for f in c.rglob('*') if f.suffix.lower() == '.pdf'}
    out = []
    for f in sorted({f for c in a.carpeta for f in c.rglob('*') if f.suffix.lower() in ('.pdf', '.docx', '.xlsx', '.xlsm', '.xls', '.xlsb')}):
        if clases == ('clientes',) and f.suffix.lower() in ('.pdf', '.docx') or 'clientes' not in clases and f.suffix.lower().startswith('.xls'):
            continue                                # lo que nadie va a leer no se abre
        if f.name.startswith('~$') or (f.suffix.lower() == '.docx' and _sin_huella(f) in pdf):
            continue                                # la memoria en Word que ya está en PDF es la misma
        with f.open('rb') as g:                     # el mismo fichero en dos expedientes se lee una vez
            h = hashlib.file_digest(g, 'sha256').hexdigest()
        if h in vistos:
            continue
        vistos.add(h)
        dado = por_ruta.get(str(f).lower()) or por_nombre.get(f.name.lower()) or {}
        propia = {**fuente_de(f), 'tarea': a.tarea, 'plan_dado': dado.get('plan', ''), 'pide_area': f'{a.area:02d}' if a.area else ''}
        if f.suffix.lower() in ('.xlsx', '.xlsm', '.xlsb'):
            # Dentro de un plan y su etapa manda el libro guardado más tarde: el nombre no lo dice («F-100_AD08.xlsx» siete veces).
            propia['fecha'] = fecha_interna(f)
            # Antes que la fecha va la del titular principal: los demás copian su libro y lo guardan días después.
            propia['orden'] = (propia['orden'] * 10 + (propia['empresa'] in a.principal)) * 10 ** 8 + propia['fecha']
        out.append((f, {**propia, **{k: v for k, v in dado.items() if k not in ('ruta', 'nombre')}}, clases, a.paginas))
    return out


def leer_todos(tareas: list[tuple], workers: int, funcion: Callable[[tuple], dict[str, Any]] = leer) -> list[dict[str, Any]]:
    """En el orden de las tareas. Si un documento tumba su proceso, los pendientes se repiten de uno en uno, cada uno en el
    suyo: el que lo tumba queda con su causa y los demás se leen."""
    if workers <= 1 or len(tareas) <= 1:
        return [funcion(t) for t in tareas]
    out: list[dict[str, Any] | None] = [None] * len(tareas)
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for i, f in enumerate([pool.submit(funcion, t) for t in tareas]):
            with contextlib.suppress(BrokenProcessPool):
                out[i] = f.result()
    for i, t in enumerate(tareas):
        if out[i] is None:
            try:
                with ProcessPoolExecutor(max_workers=1) as pool:
                    out[i] = pool.submit(funcion, t).result()
            except BrokenProcessPool:
                out[i] = {'fuente': t[1], 'observaciones': [], 'clientes': [], 'alternativas': [],
                          'error': 'el proceso que lo leía se cerró: memoria agotada o documento dañado'}
    return out  # type: ignore[return-value]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description='Une las observaciones, los clientes y las alternativas de todos los PIT.')
    ap.add_argument('--carpeta', type=Path, action='append', required=True, help='documentos ya bajados; se repite')
    ap.add_argument('--salida', type=Path, required=True, help='dónde dejar los libros, fuera de git')
    ap.add_argument('--siglas', type=Path, action='append', default=[], help='alias de cada empresa; se repite')
    ap.add_argument('--principal', action='append', default=[], help='sigla del titular cuyo F-100 manda en su etapa; se repite')
    ap.add_argument('--area', type=int, help='área de demanda: un F-100 que declara otra no se une')
    ap.add_argument('--catalogo', type=Path, help='corrige periodo, área o empresa por fichero')
    ap.add_argument('--paginas', type=Path, help='carpeta donde guardar el texto de los PDF ya leídos')
    ap.add_argument('--solo', default=','.join(_CLASES), help='observaciones, clientes o alternativas, con comas')
    ap.add_argument('--tarea', choices=('pit', 'vad'), default='pit', help='de qué proceso son los documentos')
    ap.add_argument('--workers', type=int, default=4, help='documentos a la vez')
    a = ap.parse_args(argv)
    clases = tuple(x.strip() for x in a.solo.split(',') if x.strip())
    if not clases or set(clases) - set(_CLASES) or any(not c.is_dir() for c in a.carpeta):
        print('error: --solo admite observaciones, clientes y alternativas, y cada --carpeta debe existir', file=sys.stderr)
        return 1
    from convertersmartgrid.adaptadores.pit import alternativas_historicas as alt
    from convertersmartgrid.adaptadores.pit import clientes_f100 as cli
    from convertersmartgrid.adaptadores.pit import observaciones_historicas as obs
    from convertersmartgrid.adaptadores.vad.observaciones_historicas import TEMAS as TEMAS_VAD

    if a.tarea == 'vad':
        clases = tuple(c for c in clases if c != 'clientes')      # el F-100 es del PIT
    catalogo = json.loads(a.catalogo.read_text(encoding='utf-8'))['documentos'] if a.catalogo else []
    siglas = [s for f in a.siglas for s in json.loads(f.read_text(encoding='utf-8'))['siglas']]
    tareas = _tareas(a, catalogo, clases)
    leidos = leer_todos(tareas, a.workers)
    for d in leidos:
        for x in [*d['observaciones'], *d['clientes'], *d['alternativas'], d['fuente']]:
            x['empresa'] = obs.empresa_unica(x.get('empresa') or '', siglas)
    no_hallados = [{**c, 'periodo': c.get('plan', ''), 'documento': c.get('nombre', '')} for c in catalogo
                   if c.get('resultado') and not c.get('ruta')]
    a.salida.mkdir(parents=True, exist_ok=True)
    pdf = [d for d in leidos if not d['fuente']['documento'].lower().endswith(('.xlsx', '.xlsm', '.xls', '.xlsb'))]
    if 'observaciones' in clases:
        fuentes = [{**d['fuente'], 'periodo': d['fuente']['plan'], 'paginas': d.get('paginas', 0),
                    'observaciones': len(d['observaciones']), 'conclusiones': d.get('conclusiones'),
                    'extraidas': sum(bool(o['texto_conclusion']) for o in d['observaciones']),
                    'resultado': d['error'] or ('' if d['observaciones'] else 'no trae observaciones a una propuesta')}
                   for d in pdf]
        r = obs.escribir_libro(a.salida / f'observaciones_{a.tarea}.xlsx', [o for d in leidos for o in d['observaciones']],
                               fuentes + no_hallados, TEMAS_VAD if a.tarea == 'vad' else obs.TEMAS)
        print(f"observaciones: {r['observaciones']} de {len(r['periodos'])} periodos: {r['libro']}")
    if 'clientes' in clases:
        libros = [d for d in leidos if d not in pdf]
        r = cli.escribir_libro_clientes(a.salida / 'clientes_f100.xlsx', [c for d in libros for c in d['clientes']], [
            {**d['fuente'], 'f116': sum(c['tipo'] == 'F-116' for c in d['clientes']),
             'solicitudes': sum(c['tipo'] != 'F-116' for c in d['clientes']),
             'resultado': d['error'] or d.get('descartado') or ('' if d['clientes'] else 'sin hoja F-116 ni de solicitudes con años')} for d in libros])
        print(f"clientes: {r['clientes']} de {len(libros)} libros: {r['libro']}")
    if 'alternativas' in clases:
        r = alt.escribir_alternativas(a.salida / f'alternativas_{a.tarea}.xlsx', [g for d in pdf for g in d['alternativas']], [
            {**d['fuente'], 'grupos': len(d['alternativas']),
             'resultado': d['error'] or ('' if d['alternativas'] else 'no trae grupos de alternativas')} for d in pdf])
        print(f"alternativas: {r['alternativas']} en {r['grupos']} grupos ({r['con_obra']} con obra), {r['con_elegida']} con elegida: {r['libro']}")
    malos = [d for d in leidos if d['error']]
    for d in malos:
        print(f"no se leyó {d['fuente']['documento']}: {d['error']}", file=sys.stderr)
    return 2 if malos else 0


if __name__ == '__main__':
    sys.exit(main())

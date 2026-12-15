"""Conversión de uno, varios o todos los alimentadores, en serie o en paralelo.

Cada alimentador se convierte y se publica de forma atómica e independiente; el
manifiesto ``batch_manifest.json`` se escribe siempre, también al cancelar
(constitución P6). El resultado es idéntico con ``workers=1`` y ``workers>1`` (P1).
"""

from __future__ import annotations

import json
import os
import shutil
import threading
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from dataclasses import asdict, dataclass
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from typing import Any
from pathlib import Path

from ..dominio.dataset import DatasetRed
from ..dominio.model import ModelBuildError, build_feeder_model
from ..dominio.naming import feeder_short_name, sort_key_feeder
from ..dominio.perfil_empresa import SIN_PERFIL, PerfilEmpresa
from .registro_modulos import Resolucion, adaptador, instalar_en_proceso, resolver
from .reglas import REGLAS_PROYECTO, Reglas, aplicar_reglas, auditar_completitud, preparar_dataset, project_root
from ..dominio.runtime_paths import raiz_local
from ..dominio.util import nombre_seguro, write_json_atomic, cuenta
from ..dominio.runtime_paths import staging_publicacion

ProgressCallback = Callable[[str, int, int], None]


def _del_adaptador(puerto: str, nombre: str) -> Callable[..., Any]:
    """002 T7 (a), RF-9: ``nombre`` del adaptador de ``puerto``, resuelto al llamarlo (registro_modulos.adaptador). El
    caso de uso no importa el adaptador; el nombre del módulo sigue aquí para quien lo llama o lo sustituye en pruebas."""
    def llamar(*args: Any, **kwargs: Any) -> Any:
        return getattr(adaptador(puerto), nombre)(*args, **kwargs)
    llamar.__name__ = llamar.__qualname__ = nombre
    llamar.__doc__ = f'{nombre} del adaptador «{puerto}», resuelto al usarse (002:RF-9).'
    return llamar


write_dgs = _del_adaptador('salida-dgs', 'write_dgs')
write_dgs_tsv = _del_adaptador('tablas-dgs', 'write_dgs_tsv')
write_dgs_xlsx = _del_adaptador('tablas-dgs', 'write_dgs_xlsx')
assert_metre_source_crs = _del_adaptador('geografia', 'assert_metre_source_crs')
exigir_crs_origen = _del_adaptador('geografia', 'exigir_crs_origen')
build_geography = _del_adaptador('geografia', 'build_geography')
validate_geography = _del_adaptador('geografia', 'validate_geography')
write_geography_manifest = _del_adaptador('geografia', 'write_geography_manifest')
write_geography_validation = _del_adaptador('geografia', 'write_geography_validation')
write_preview_geojson = _del_adaptador('vista-previa', 'write_preview_geojson')
write_preview_html = _del_adaptador('vista-previa', 'write_preview_html')
parse_dgs = _del_adaptador('validacion-dgs', 'parse_dgs')
validate_dgs = _del_adaptador('validacion-dgs', 'validate_dgs')
write_validation_reports = _del_adaptador('validacion-dgs', 'write_validation_reports')
assignments_from_model = _del_adaptador('metadatos-alimentador', 'assignments_from_model')
write_feeder_metadata = _del_adaptador('metadatos-alimentador', 'write_feeder_metadata')

STAGE_PREFIX = '.csg-stage-'


def _clear_stage(stage: Path) -> None:
    shutil.rmtree(stage, ignore_errors=True)


def _publish(stage: Path, out_dir: Path, *, only: set[str] | None = None) -> list[Path]:
    """Mueve los artefactos ya completos del área de preparación a su sitio final.

    La conversión escribe en ``stage`` y solo al final, con todo verificado, cada
    artefacto se mueve con ``os.replace`` (atómico dentro del mismo volumen). Así un
    corte de luz, un cierre de ventana o una cancelación no pueden dejar un ``.dgs``
    truncado indistinguible de uno válido, y el resultado bueno anterior sigue en pie
    hasta el instante del reemplazo.
    """
    published: list[Path] = []
    for item in sorted(stage.iterdir()):
        if only is not None and item.name not in only:
            continue
        final = out_dir / item.name
        if item.is_dir():
            # os.replace no sustituye un directorio existente: hay que vaciarlo antes.
            shutil.rmtree(final, ignore_errors=True)
        os.replace(item, final)
        published.append(final)
    return published


def load_aliases(path: Path | str | None) -> dict[str, str]:
    if path is None:
        return {}
    alias_path = Path(path)
    if not alias_path.is_file():
        raise FileNotFoundError(f'Alias file not found: {alias_path}')
    data = json.loads(alias_path.read_text(encoding='utf-8'))
    if not isinstance(data, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in data.items()):
        raise ValueError('Alias file must be a JSON object of string -> string mappings')
    return {
        k.strip(): v.strip()
        for k, v in data.items()
        if k.strip() and v.strip() and not k.strip().startswith('_')
    }


def _selection(dataset: DatasetRed, selectors: Sequence[str] | None, all_feeders: bool) -> list[str]:
    if all_feeders:
        networks = sorted(dataset.feeder_ids(), key=sort_key_feeder)
    elif not selectors:
        raise ValueError('At least one feeder selector is required unless all_feeders=True')
    else:
        networks = []
        seen: set[str] = set()
        for selector in selectors:
            network = dataset.resolve_feeder(selector)
            if network not in seen:
                seen.add(network)
                networks.append(network)

    return networks


def output_names(networks: Sequence[str], todas: Sequence[str] | None = None) -> dict[str, str]:
    """NetworkID → nombre de fichero, único dentro de la selección.

    Dos ``NetworkID`` distintos pueden compartir nombre corto (lotes multiempresa:
    ``NET_2030_150_NA999`` y ``NET_9000_77_NA999`` → ``NA999``). Antes esa colisión
    lanzaba un error **antes** del bucle y tumbaba el lote entero: no se convertía
    ni un alimentador, en contra de la regla de independencia por alimentador.

    Ahora solo los nombres que colisionan llevan un sufijo determinista derivado del
    ``NetworkID`` completo, de modo que los demás conservan su nombre habitual y el
    resultado sigue siendo reproducible entre ejecuciones.
    """
    from ..dominio.naming import nombres_unicos

    # 080:RF-64: la unicidad se mide en ``todas`` (la red cargada entera) si se da: convertir solo uno de dos
    # alimentadores con el mismo nombre corto ya no lo deja con el nombre del otro ni pisa su DGS.
    unicos = nombres_unicos([*(todas or ()), *networks])
    return {network_id: unicos[network_id] for network_id in networks}



@dataclass(frozen=True)
class _FeederOptions:
    """Lo que necesita un alimentador para convertirse, igual para todo el lote."""

    aliases: Mapping[str, str]
    strict: bool
    schema_profile: str
    include_geography: bool
    source_crs: str | None
    target_crs: str
    export_xlsx: bool
    export_tsv: bool
    write_preview: bool
    preview_backend: str
    catalog_corrections: Mapping[str, Any] | None
    reglas: Reglas = REGLAS_PROYECTO
    trafos: Mapping[float, Mapping[str, float]] | None = None
    perfil_empresa: Mapping[str, Any] | None = None


def _convert_feeder(
    dataset: DatasetRed, network_id: str, feeder: str, out_dir: Path, opts: _FeederOptions,
) -> tuple[dict, list[str]]:
    """Convierte un alimentador y devuelve (entrada del manifiesto, cambios de catálogo).

    Solo lee el dataset y escribe en su propia área de preparación, así que se puede
    ejecutar en serie o en un proceso aparte sin que un alimentador vea a otro.
    """
    changes: list[str] = []
    # Todo se escribe primero aquí; solo se publica cuando el alimentador está
    # completo y validado (ver _publish).
    stage_manager = staging_publicacion(out_dir / f'{STAGE_PREFIX}{feeder}')
    stage = stage_manager.__enter__()
    stage.mkdir(parents=True, exist_ok=True)
    dgs_path = stage / f'{feeder}.dgs'
    metadata_path = stage / f'{feeder}_feeder_metadata.json'
    json_path = stage / f'{feeder}_validation.json'
    txt_path = stage / f'{feeder}_validation.txt'
    geo_path = stage / f'{feeder}_geography.json'
    geo_validation_path = stage / f'{feeder}_geography_validation.txt'
    xlsx_path = stage / f'{feeder}.xlsx'
    tsv_dir = stage / f'{feeder}_dgs_tables'
    preview_html_path = stage / f'{feeder}_preview.html'
    preview_geojson_path = stage / f'{feeder}_preview.geojson'
    # Un FEEDER=/SOURCE sin filas SECTION ya no se omite: se convierte dibujando
    # la barra de cabecera, que es lo único que el export contiene. El manifiesto
    # lo marca como 'source_only' para que no se confunda con un alimentador
    # modelado (ver model.build_feeder_model).
    source_only = not dataset.feeders.get(network_id)
    try:
        model = build_feeder_model(
            dataset, network_id, aliases=opts.aliases, strict=opts.strict,
            include_geography=opts.include_geography,
        )
        # Reglas del proyecto (convertersmartgrid.aplicacion.reglas): puentes, trafomix y diagrama a escala real;
        # las fichas y las SED sobrecargadas, solo si se piden (spec 032). El mismo camino
        # en serie y en paralelo.
        informe_reglas = aplicar_reglas(model, opts.reglas, correcciones=opts.catalog_corrections)
        changes = list(informe_reglas.get('catalogo', []))
        geography = None
        geography_report = None
        if opts.include_geography:
            geography = build_geography(dataset, model, source_crs=opts.source_crs, target_crs=opts.target_crs)
            geography_report = validate_geography(model, geography)
            if geography_report['errors_total']:
                raise ModelBuildError(f'{network_id}: geographic validation failed: {geography_report["errors"]}')
            write_geography_manifest(geography, geo_path, model=model)
            write_geography_validation(geography_report, geo_validation_path)

        if opts.write_preview:
            assert geography is not None
            write_preview_html(
                model, geography, preview_html_path, backend=opts.preview_backend,
            )
            write_preview_geojson(model, geography, preview_geojson_path)

        manifiesto_dgs = write_dgs(model, dgs_path, schema_profile=opts.schema_profile,
                                   geography=geography, trafos=opts.trafos)
        write_feeder_metadata(
            assignments_from_model(model, manifiesto_dgs), dgs_path, metadata_path,
            capacitor_banks=manifiesto_dgs.capacitor_banks,
            capacitor_issues=manifiesto_dgs.capacitor_issues,
        )
        from .preflight_contract import write_contract

        write_contract(dgs_path, model, context={
            'aliases': dict(opts.aliases), 'reglas': asdict(opts.reglas),
            'schema_profile': opts.schema_profile,
            'perfil_empresa': dict(opts.perfil_empresa or {}),
        })

        if opts.export_xlsx:
            write_dgs_xlsx(dgs_path, xlsx_path)
        if opts.export_tsv:
            write_dgs_tsv(dgs_path, tsv_dir)

        report = validate_dgs(model, dgs_path, schema_profile=opts.schema_profile, geography=geography)
        write_validation_reports(report, json_path, txt_path)
        # Completitud contra la entrada: un alimentador que pierde un tramo, una carga
        # o una maniobra no es «ok», aunque el DGS sea válido.
        completitud = auditar_completitud(
            dataset, [network_id], model, parse_dgs(dgs_path), [informe_reglas])
        ok = report['errors_total'] == 0 and not completitud['fallos']
        # Publicación atómica. Si la validación falló, solo se publican los
        # informes (el diagnóstico); el .dgs se descarta y el último resultado
        # bueno que hubiera en la carpeta permanece intacto.
        if ok:
            _publish(stage, out_dir)
        else:
            _publish(stage, out_dir, only={json_path.name, txt_path.name})
        _clear_stage(stage)
        dgs_path = out_dir / dgs_path.name
        metadata_path = out_dir / metadata_path.name
        json_path = out_dir / json_path.name
        txt_path = out_dir / txt_path.name
        geo_path = out_dir / geo_path.name
        geo_validation_path = out_dir / geo_validation_path.name
        xlsx_path = out_dir / xlsx_path.name
        tsv_dir = out_dir / tsv_dir.name
        preview_html_path = out_dir / preview_html_path.name
        preview_geojson_path = out_dir / preview_geojson_path.name

        item = {
            'feeder': feeder,
            'short_name': feeder_short_name(network_id),
            'network_id': network_id,
            'status': 'ok' if ok else 'failed',
            'dgs': str(dgs_path) if ok else None,
            'dgs_published': ok,
            'feeder_metadata': str(metadata_path) if ok else None,
            'validation_json': str(json_path),
            'validation_txt': str(txt_path),
            'errors_total': report['errors_total'],
            'aliases': dict(model.line_type_aliases),
            'unresolved_line_types': sorted(model.unresolved_line_types),
            'counts': report['counts'],
            'topology': 'source_only' if source_only else 'full',
            'islands': model.islands or {},
            'warnings': list(model.warnings),
            'capacitor_banks': list(manifiesto_dgs.capacitor_banks),
            'capacitor_issues': list(manifiesto_dgs.capacitor_issues),
            'source_crs': opts.source_crs if opts.include_geography else None,
            'target_crs': opts.target_crs if opts.include_geography else None,
            'reglas': informe_reglas,
            'completitud': completitud,
        }
        hoja = manifiesto_dgs.diagram_sheet
        if hoja is not None and hoja.formato:
            item['hoja'] = {'formato': hoja.formato, 'orientacion': hoja.orientacion,
                            'escala_1_a': round(1000.0 / hoja.scale),
                            'cuadricula_mm': manifiesto_dgs.diagram_grid_mm}
        if opts.include_geography:
            item['geography'] = str(geo_path)
            item['geography_validation'] = str(geo_validation_path)
            item['geography_coverage'] = {
                'nodes_pct': geography_report['node_coverage_pct'],
                'lines_pct': geography_report['line_coverage_pct'],
                'intermediate_points': geography_report['intermediate_points'],
            }
        if opts.write_preview:
            item['preview_html'] = str(preview_html_path)
            item['preview_geojson'] = str(preview_geojson_path)
        if opts.export_xlsx:
            item['xlsx'] = str(xlsx_path)
        if opts.export_tsv:
            item['tsv_dir'] = str(tsv_dir)
        if not ok:
            item['error'] = '; '.join(
                report['schema_errors'] + report['structural_errors'] + report['connection_errors'] +
                report.get('geographic_errors', []) + report.get('graphic_errors', [])
                + [f'completitud: {f}' for f in completitud['fallos']]
            )
    except (ModelBuildError, KeyError, ValueError, OSError, ImportError) as exc:
        # Nada se publicó: basta con descartar el área de preparación. Los
        # artefactos buenos de una ejecución anterior siguen intactos.
        _clear_stage(stage)
        item = {
            'feeder': feeder,
            'short_name': feeder_short_name(network_id),
            'network_id': network_id,
            'status': 'failed',
            'error': str(exc),
            'islands': getattr(exc, 'islands', {}),
            'dgs_published': False,
            'topology': 'source_only' if source_only else 'full',
            'aliases': {},
            'unresolved_line_types': sorted(getattr(exc, 'types', [])),
        }
    finally:
        _clear_stage(stage)
        stage_manager.__exit__(None, None, None)
    return item, changes


# El dataset se envía una vez a cada proceso, no una vez por alimentador: en una red
# real ocupa cientos de MB y serializarlo 200 veces costaría más que convertir.
_WORKER_STATE: tuple[DatasetRed, _FeederOptions] | None = None


def _init_worker(dataset: DatasetRed, opts: _FeederOptions, modulos: Resolucion | None = None) -> None:
    global _WORKER_STATE
    _WORKER_STATE = (dataset, opts)
    instalar_en_proceso(modulos)      # 002:RF-29: lo que resolvió el principal, sin releer nada


def _convert_in_worker(network_id: str, feeder: str, out_dir: Path) -> tuple[dict, list[str]]:
    assert _WORKER_STATE is not None, 'proceso sin inicializar'
    dataset, opts = _WORKER_STATE
    return _convert_feeder(dataset, network_id, feeder, out_dir, opts)


#: Tope del modo automático. Medido con el export de referencia (96 alimentadores,
#: 32 núcleos): 1 proceso 13,7 s, 4 procesos 4,8 s, 8 procesos 8,0 s, 16 procesos
#: 11,1 s. Pasado este punto cuesta más arrancar procesos y copiarles el dataset, y
#: pelean por el disco, que lo que se gana convirtiendo a la vez.
AUTO_WORKERS_MAX = 4


def resolve_workers(workers: int | None, total: int) -> int:
    """``None``/``1`` → en serie; ``N`` → hasta N; ``0`` o negativo → automático.

    Nunca más procesos que alimentadores: sobrarían.
    """
    if workers is None:
        return 1
    if workers <= 0:
        workers = min(AUTO_WORKERS_MAX, os.cpu_count() or 1)
    return max(1, min(workers, total))



#: Bibliotecas numéricas que reservan memoria por cada hilo al cargarse.
_HILOS_DE_CALCULO = ('OPENBLAS_NUM_THREADS', 'OMP_NUM_THREADS', 'MKL_NUM_THREADS')


@contextmanager
def _un_hilo_de_calculo() -> Iterator[None]:
    """Cada proceso con un hilo de cálculo, mientras vive el reparto (065:RF-25).

    El paralelismo lo dan los procesos. OpenBLAS reserva memoria por hilo al cargarse: cuatro procesos con todos
    los hilos del equipo agotaron la memoria virtual («Memory allocation still failed», 2026-11-02) y la conversión
    caía con BrokenProcessPool. Lo que haya fijado el operador se respeta.
    """
    previos = {v: os.environ.get(v) for v in _HILOS_DE_CALCULO}
    for v in _HILOS_DE_CALCULO:
        os.environ.setdefault(v, '1')
    try:
        yield
    finally:
        for v, valor in previos.items():
            if valor is None:
                os.environ.pop(v, None)
            else:
                os.environ[v] = valor


def _convert_parallel(
    dataset: DatasetRed,
    networks: Sequence[str],
    names: Mapping[str, str],
    out_dir: Path,
    opts: _FeederOptions,
    n_workers: int,
    results: dict[str, tuple[dict, list[str]]],
    *,
    on_progress: ProgressCallback | None,
    cancel: threading.Event | None,
) -> bool:
    """Reparte los alimentadores entre procesos. Devuelve ``True`` si se canceló.

    Al cancelar no se empieza ningún alimentador más; los que ya están en marcha
    terminan y se publican enteros, igual que en serie termina el que está en curso.
    Nada queda a medias: cada uno publica de forma atómica desde su propia área.
    """
    total = len(networks)
    done = 0
    with _un_hilo_de_calculo(), ProcessPoolExecutor(
        max_workers=n_workers, initializer=_init_worker, initargs=(dataset, opts, resolver(raiz_local(project_root()))),
    ) as pool:
        pending = {
            pool.submit(_convert_in_worker, network_id, names[network_id], out_dir): network_id
            for network_id in networks
        }
        cancelled = False
        while pending:
            finished, _ = wait(pending, timeout=0.2, return_when=FIRST_COMPLETED)
            for future in finished:
                network_id = pending.pop(future)
                if future.cancelled():
                    continue
                results[network_id] = future.result()
                done += 1
                if on_progress is not None:
                    on_progress(network_id, done, total)
            if not cancelled and cancel is not None and cancel.is_set():
                cancelled = True
                for future in pending:
                    future.cancel()
        return cancelled

def convert_selection(
    dataset: DatasetRed,
    selectors: Sequence[str] | None,
    out_dir: Path | str,
    *,
    all_feeders: bool = False,
    aliases: Mapping[str, str] | None = None,
    strict: bool = True,
    schema_profile: str = 'pf21_dgs_1_8_4',
    include_geography: bool = True,
    source_crs: str | None = None,
    target_crs: str = 'EPSG:4326',
    export_xlsx: bool = False,
    export_tsv: bool = False,
    write_preview: bool = False,
    preview_backend: str = 'auto',
    on_progress: ProgressCallback | None = None,
    cancel: threading.Event | None = None,
    catalog_corrections: Mapping[str, Any] | None = None,
    workers: int | None = None,
    reglas: Reglas = REGLAS_PROYECTO,
    catalogo: Path | str | None = None,
    perfil: PerfilEmpresa | None = None,
) -> dict:
    """Convierte la selección y devuelve el manifiesto del lote.

    ``reglas`` son las del proyecto (:mod:`convertersmartgrid.aplicacion.reglas`) salvo que se pida otra
    cosa. ``catalogo`` es el Excel de parámetros: completa los códigos de conductor que
    falten, da los transformadores de SED y, si no se pasan ``catalog_corrections``,
    sus filas de ficha corrigen los conductores. Las entradas (web, CLI, GUI) pasan el
    del proyecto.

    ``cancel`` se comprueba **entre** alimentadores: no se empieza ninguno más, el que
    está en marcha termina y se publica entero (en paralelo, todos los que estén en
    marcha), y el manifiesto se escribe igualmente con ``status='cancelled'``. Nada
    queda a medias: cada alimentador se publica de forma atómica o no se publica.

    ``catalog_corrections`` son los valores de ficha de :mod:`convertersmartgrid.aplicacion.catalog`. Se
    aplican **entre** construir el modelo y escribir el DGS, que es el único punto
    donde tienen sentido: el TXT ya dijo qué elemento es cada tramo y el DGS todavía
    no se ha escrito. Van aquí, y no en un guion aparte, para que la corrección
    ocurra en el mismo camino que la conversión normal —con su georreferenciación,
    su validación y su publicación atómica— en lugar de en una copia paralela que
    tarde o temprano se desviaría.

    ``workers`` convierte varios alimentadores a la vez, cada uno en su proceso:
    ``None`` o ``1`` en serie (lo de siempre), ``N`` hasta N procesos, ``0`` automático
    (ver :data:`AUTO_WORKERS_MAX`). Los alimentadores son independientes por diseño, así que el resultado es
    el mismo byte a byte; solo cambia cuándo llega ``on_progress``: en serie antes de
    empezar cada alimentador, en paralelo al terminar cada uno. Cada proceso guarda
    una copia del dataset en memoria.
    """
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    aliases = dict(aliases or {})
    if write_preview and not include_geography:
        raise ValueError('write_preview=True requiere include_geography=True')
    if include_geography:
        # Fail before writing anything: a non-metre source CRS scales every line
        # length silently and the validator cannot detect it (C-01). Sin CRS no se
        # supone ninguno (spec 002, RF-32).
        source_crs = exigir_crs_origen(source_crs)
        assert_metre_source_crs(source_crs)
    # Avisos de ingestión: un CARGA vacío convertía sin una sola carga y el lote
    # salía «ok». Ahora queda registrado en el manifiesto y visible para la GUI.
    input_warnings: list[str] = []
    # Qué características cambió el catálogo, por alimentador. Va al manifiesto: un
    # DGS con impedancias distintas a las del TXT debe decir de dónde salieron.
    catalog_changes: dict[str, list[str]] = {}
    if not dataset.customer_loads:
        input_warnings.append(
            f'{Path(dataset.loads_path).name}: 0 filas en [CUSTOMER LOADS]. Los DGS '
            'saldrán sin cargas ni SED, y el flujo de potencia convergerá trivialmente. '
            'Verifique que es el CARGA correcto y que está completo.'
        )
    elif not dataset.load_placements:
        input_warnings.append(
            f'{Path(dataset.loads_path).name}: hay CUSTOMER LOADS pero 0 filas en '
            '[LOADS]. Sin ubicación no se puede conectar ninguna carga.'
        )
    if not dataset.switch_settings and not dataset.sectionalizer_settings:
        input_warnings.append(
            f'{Path(dataset.red_path).name}: 0 maniobras (SWITCH/SECTIONALIZER). '
            'Los DGS no tendrán StaSwitch.'
        )

    # Reglas de entrada, una vez para todo el lote y antes de repartir el dataset entre
    # procesos: coordenadas por el grafo y catálogo del proyecto.
    informe_entrada = preparar_dataset(dataset, catalogo=catalogo)
    trafos = None
    if catalogo:
        from .catalog import leer_catalogo, leer_trafos

        trafos = leer_trafos(catalogo)
        if catalog_corrections is None:
            catalog_corrections = leer_catalogo(catalogo)

    networks = _selection(dataset, selectors, all_feeders)
    names = output_names(networks, dataset.feeder_ids())
    # La forma de los nombres es del perfil (spec 002, RF-31): solo avisa. Un nombre
    # fuera de forma suele ser una red de prueba o un export de otra empresa.
    fuera_de_forma = (perfil or SIN_PERFIL).nombre_fuera_de_forma(
        [feeder_short_name(n) for n in networks])
    if fuera_de_forma:
        input_warnings.append(
            f'{cuenta(len(fuera_de_forma), "alimentador no cumple", "alimentadores no cumplen")} la forma del perfil de '
            f'empresa ({(perfil or SIN_PERFIL).forma_alimentador}): '
            f'{", ".join(fuera_de_forma[:10])}.')
    disambiguated = {
        network_id: name for network_id, name in names.items()
        if name != feeder_short_name(network_id)
    }

    total = len(networks)
    opts = _FeederOptions(
        aliases=aliases, strict=strict, schema_profile=schema_profile,
        include_geography=include_geography, source_crs=source_crs, target_crs=target_crs,
        export_xlsx=export_xlsx, export_tsv=export_tsv, write_preview=write_preview,
        preview_backend=preview_backend,
        catalog_corrections=dict(catalog_corrections) if catalog_corrections else None,
        reglas=reglas, trafos=trafos, perfil_empresa=(perfil or SIN_PERFIL).valores(),
    )
    n_workers = resolve_workers(workers, total)
    results: dict[str, tuple[dict, list[str]]] = {}

    cancelled = False
    try:
        if n_workers == 1:
            for index, network_id in enumerate(networks, start=1):
                if cancel is not None and cancel.is_set():
                    cancelled = True
                    break
                if on_progress is not None:
                    on_progress(network_id, index, total)
                results[network_id] = _convert_feeder(
                    dataset, network_id, names[network_id], out_dir, opts)
        else:
            cancelled = _convert_parallel(
                dataset, networks, names, out_dir, opts, n_workers, results,
                on_progress=on_progress, cancel=cancel,
            )

    finally:
        # El manifiesto se escribe pase lo que pase: un lote sin manifiesto
        # es un lote sin traza. Incluye lo procesado hasta el momento.
        # Siempre en el orden de la selección, acaben los procesos en el orden que
        # acaben: el manifiesto también es salida y debe ser determinista.
        items = [results[n][0] for n in networks if n in results]
        for network_id in networks:
            if network_id in results and results[network_id][1]:
                catalog_changes[names[network_id]] = results[network_id][1]
        ok_count = sum(item['status'] == 'ok' for item in items)
        skipped_count = sum(item['status'] == 'skipped' for item in items)
        failed_count = sum(item['status'] == 'failed' for item in items)
        manifest = {
            'schema_profile': schema_profile,
            'strict': strict,
            'include_geography': include_geography,
            'export_xlsx': export_xlsx,
            'export_tsv': export_tsv,
            'write_preview': write_preview,
            'source_crs': source_crs if include_geography else None,
            'target_crs': target_crs if include_geography else None,
            # Con qué convenciones de empresa se convirtió (spec 002, RF-37).
            'perfil_empresa': (perfil or SIN_PERFIL).valores(),
            'runtime_reference_dependency': False,
            'disambiguated_output_names': disambiguated,
            # Un DGS con impedancias distintas a las del TXT tiene que decir de dónde
            # salieron, o dentro de seis meses nadie sabrá por qué el resultado del
            # estudio cambió.
            # 032:RF-2: las fichas solo se aplican si las reglas lo piden; las del
            # proyecto no: van a «Sin proyecto».
            'catalog_applied': bool(catalog_corrections) and reglas.aplicar_fichas,
            'catalog_changes': catalog_changes,
            # Resumen de lo leído: hace visible de un vistazo un CARGA vacío o un
            # export sin maniobras, que antes producían un lote «ok» sin esos
            # elementos y sin ningún aviso.
            'inputs': {
                'red': str(dataset.red_path),
                'loads': str(dataset.loads_path),
                'equipment': str(dataset.equipment_path),
                'feeders_read': len(dataset.feeders),
                'nodes_read': len(dataset.nodes),
                'sections_read': len(dataset.sections),
                'customer_loads_read': len(dataset.customer_loads),
                'load_placements_read': len(dataset.load_placements),
                'switches_read': len(dataset.switch_settings),
                'sectionalizers_read': len(dataset.sectionalizer_settings),
                'intermediate_nodes_read': len(dataset.intermediate_nodes),
            },
            'input_warnings': input_warnings,
            'reglas': reglas.__dict__,
            'entrada': informe_entrada.texto(),
            'conductores_deducidos': informe_entrada.conductores_deducidos,
            'catalogo': str(catalogo) if catalogo else None,
            'workers': n_workers,
            'summary': {
                'status': 'cancelled' if cancelled else 'completed',
                'selected': total,
                'requested': len(items),
                'ok': ok_count,
                'skipped': skipped_count,
                'failed': failed_count,
                'not_processed': total - len(items),
            },
            'feeders': items,
        }
        # 001:RF-5 (H14): la publicación atómica única; un corte a mitad deja el manifiesto anterior.
        write_json_atomic(out_dir / 'batch_manifest.json', manifest)
    return manifest


# ---------------------------------------------------------------------------
# Varios alimentadores en UN solo DGS
# ---------------------------------------------------------------------------

def convert_group(
    dataset: DatasetRed,
    selectors: Sequence[str],
    out_dir: Path | str,
    *,
    name: str,
    aliases: Mapping[str, str] | None = None,
    strict: bool = True,
    schema_profile: str = 'pf21_dgs_1_8_4',
    source_crs: str | None = None,
    target_crs: str = 'EPSG:4326',
    catalog_corrections: Mapping[str, Any] | None = None,
    reglas: Reglas = REGLAS_PROYECTO,
    catalogo: Path | str | None = None,
    on_progress: ProgressCallback | None = None,
    cancel: threading.Event | None = None,
    include_geography: bool = True,
    export_xlsx: bool = False,
    export_tsv: bool = False,
    write_preview: bool = False,
    preview_backend: str = 'auto',
    perfil: PerfilEmpresa | None = None,
    estructura=None,
    reconstruir: Mapping[str, Any] | None = None,
) -> dict:
    """Une los alimentadores elegidos en una sola red y escribe **un** DGS.

    ``reconstruir`` (spec 022, RF-57 a RF-61), solo con ``estructura``:
    ``{'pedidos': {alimentador: kW}, 'medidas_kw': {alimentador: kW}}``; cada pedido se une
    por el tramo que falta a la red de otro alimentador y se le pasa la parte de su medida.

    Con ``estructura`` (spec 022), la red unida se cuelga de sus SET, se abren sus
    caminos cerrados y el oráculo calcula la red entera; el manifiesto trae el informe
    por zonal y SET (RF-25, RF-34). Un oráculo que no converge se dice y no bloquea.

    ``include_geography=False`` escribe la red sin GPS, como ``convert_selection``: un
    modelo VNR-GIS sin CRS conocido no se puede reproyectar, y negarse a exportarlo
    dejaba al usuario sin red (spec 001, RF-20).

    ``export_xlsx``, ``export_tsv`` y ``write_preview`` dejan junto al DGS unido lo mismo
    que junto al de un alimentador suelto. Antes la red unida los ignoraba: la web los
    mostraba activados y la salida no traía ni el Excel, ni las tablas, ni el mapa.

    Cada alimentador conserva su tensión y su fuente; los nodos que comparten quedan
    unidos por un interruptor normalmente abierto (:mod:`convertersmartgrid.aplicacion.combine`). Se aplican
    las mismas reglas que a un alimentador suelto, se valida, se audita la completitud
    del grupo contra la entrada y se publica de forma atómica. Escribe
    ``<name>_manifest.json`` pase lo que pase.
    """
    from .combine import combine_models

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    if write_preview and not include_geography:
        raise ValueError('write_preview=True requiere include_geography=True')
    if include_geography:
        source_crs = exigir_crs_origen(source_crs)
        assert_metre_source_crs(source_crs)
    informe_entrada = preparar_dataset(dataset, catalogo=catalogo)
    trafos = None
    if catalogo:
        from .catalog import leer_catalogo, leer_trafos

        trafos = leer_trafos(catalogo)
        if catalog_corrections is None:
            catalog_corrections = leer_catalogo(catalogo)

    nombre = nombre_seguro(name.strip())
    stage_manager = staging_publicacion(out_dir / f'{STAGE_PREFIX}{nombre}')
    stage = stage_manager.__enter__()
    manifest: dict[str, Any] = {
        'name': nombre, 'feeders': list(selectors), 'network_ids': [],
        'reglas': reglas.__dict__, 'entrada': informe_entrada.texto(), 'status': 'failed',
        'conductores_deducidos': informe_entrada.conductores_deducidos,
        'perfil_empresa': (perfil or SIN_PERFIL).valores(),
    }
    try:
        # Dentro del try: un nombre que no existe también deja manifiesto.
        # Solo los alimentadores pedidos. Añadir los que comparten un nodo a la misma
        # tensión arrastraba en cadena la zona entera por sus enlaces: IN191 + TA295
        # (2026-10-14) dio un DGS de 15 alimentadores y 1515 cargas. Cada alimentador ya
        # se convierte completo por sí solo; un nodo compartido con uno no elegido queda
        # como extremo, igual que en su DGS individual.
        networks = _selection(dataset, selectors, False)
        manifest['feeders'] = [feeder_short_name(n) for n in networks]
        manifest['network_ids'] = networks
        modelos, informes, miembros_efectivos = [], {}, []
        from .preflight_contract import snapshot_model, write_contract
        for index, net in enumerate(networks, start=1):
            if cancel is not None and cancel.is_set():
                manifest['status'] = 'cancelled'
                return manifest
            if on_progress is not None:
                on_progress(net, index, len(networks))
            m = build_feeder_model(dataset, net, aliases=dict(aliases or {}), strict=strict,
                                   include_geography=include_geography)
            informes[m.name] = aplicar_reglas(m, reglas, correcciones=catalog_corrections)
            # La unión y la estructura pueden cambiar conexiones y repartir cargas;
            # conservar además cada miembro tal como pasó sus propias reglas (065:RF-5).
            miembros_efectivos.append(snapshot_model(m))
            modelos.append(m)
        combinado, informe_union = combine_models(modelos, name=nombre)
        if estructura is not None:
            # 022:RF-129: los del TXT que solo traen su fuente (sin tramos ni cargas), una pasada por la entrega.
            solo_fuente = {feeder_short_name(n) for n, secciones in dataset.feeders.items() if not secciones}
            manifest['estructura'] = _por_set(combinado, estructura, [m.name for m in modelos],
                                              reconstruir, solo_fuente=solo_fuente)
        geography = (build_geography(dataset, combinado, source_crs=source_crs, target_crs=target_crs)
                     if include_geography else None)
        _clear_stage(stage)
        stage.mkdir(parents=True, exist_ok=True)
        dgs_path = stage / f'{nombre}.dgs'
        metadata_path = stage / f'{nombre}_feeder_metadata.json'
        man = write_dgs(combinado, dgs_path, schema_profile=schema_profile,
                        geography=geography, trafos=trafos)
        write_feeder_metadata(
            assignments_from_model(combinado, man), dgs_path, metadata_path,
            capacitor_banks=man.capacitor_banks,
            capacitor_issues=man.capacitor_issues,
        )
        write_contract(dgs_path, combinado, members=miembros_efectivos, context={
            'aliases': dict(aliases or {}), 'reglas': asdict(reglas),
            'perfil_empresa': (perfil or SIN_PERFIL).valores(),
            'schema_profile': schema_profile,
        })
        report = validate_dgs(combinado, dgs_path, schema_profile=schema_profile, geography=geography)
        write_validation_reports(report, stage / f'{nombre}_validation.json',
                                 stage / f'{nombre}_validation.txt')
        if geography is not None:
            write_geography_manifest(geography, stage / f'{nombre}_geography.json', model=combinado)
        if write_preview:
            write_preview_html(combinado, geography, stage / f'{nombre}_preview.html',
                               backend=preview_backend)
            write_preview_geojson(combinado, geography, stage / f'{nombre}_preview.geojson')
        if export_xlsx:
            write_dgs_xlsx(dgs_path, stage / f'{nombre}.xlsx')
        if export_tsv:
            write_dgs_tsv(dgs_path, stage / f'{nombre}_dgs_tables')
        completitud = auditar_completitud(dataset, networks, combinado, parse_dgs(dgs_path),
                                          informes.values())
        ok = report['errors_total'] == 0 and not completitud['fallos']
        if ok:
            _publish(stage, out_dir)
        else:
            _publish(stage, out_dir, only={f'{nombre}_validation.json', f'{nombre}_validation.txt'})
        hoja = man.diagram_sheet
        manifest.update({
            'status': 'ok' if ok else 'failed',
            'dgs': str(out_dir / f'{nombre}.dgs') if ok else None,
            'feeder_metadata': (str(out_dir / metadata_path.name) if ok else None),
            'errors_total': report['errors_total'],
            'counts': report['counts'],
            'union': informe_union.text(),
            'ties': len(getattr(combinado.combined, 'ties', ()) or ()),
            'de_energised_nodes': sorted(getattr(combinado.combined, 'de_energised', ()) or ()),
            'reglas_por_alimentador': informes,
            'completitud': completitud,
            'hoja': ({'formato': hoja.formato, 'orientacion': hoja.orientacion,
                      'escala_1_a': round(1000.0 / hoja.scale),
                      'cuadricula_mm': man.diagram_grid_mm} if hoja is not None and hoja.formato else None),
            'warnings': list(combinado.warnings),
            'capacitor_banks': list(man.capacitor_banks),
            'capacitor_issues': list(man.capacitor_issues),
        })
        if ok and write_preview:
            manifest['preview_html'] = str(out_dir / f'{nombre}_preview.html')
            manifest['preview_geojson'] = str(out_dir / f'{nombre}_preview.geojson')
        if ok and export_xlsx:
            manifest['xlsx'] = str(out_dir / f'{nombre}.xlsx')
        if ok and export_tsv:
            manifest['tsv_dir'] = str(out_dir / f'{nombre}_dgs_tables')
        if not ok:
            manifest['error'] = '; '.join(
                report['schema_errors'] + report['structural_errors'] + report['connection_errors']
                + report.get('geographic_errors', []) + report.get('graphic_errors', [])
                + [f'completitud: {f}' for f in completitud['fallos']])
    except (ModelBuildError, KeyError, ValueError, OSError, ImportError) as exc:
        manifest['error'] = str(exc)
        manifest['islands'] = getattr(exc, 'islands', {})
    finally:
        _clear_stage(stage)
        stage_manager.__exit__(None, None, None)
        write_json_atomic(out_dir / f'{nombre}_manifest.json', manifest)       # 001:RF-5 (H14)
    return manifest


def _por_set(combinado, estructura, alimentadores, reconstruir=None, *,
             solo_fuente: set[str] | frozenset[str] = frozenset()) -> dict[str, Any]:
    """La red unida por zonal y SET y su informe (spec 022, RF-7 a RF-34, RF-57 a RF-60)."""
    from .combine import estructurar
    from .enlaces import abrir_caminos_cerrados, enlaces, reconstruir_por_medida
    from ..dominio.estructura import asignar
    oraculo = adaptador('oraculo')
    disponible, validar_unida = oraculo.disponible, oraculo.validar_unida

    asignacion = asignar(estructura, alimentadores)
    avisos = estructurar(combinado, estructura, asignacion)
    # 022:RF-129 (Chincha, 2026-12-11): PN208 y CHN103 están en la estructura de sus SET, pero el TXT solo trae su
    # fuente, sin un tramo ni una carga; quedaban mezclados en «faltan» con los de otros sistemas, sin decir por qué.
    # No se dibujan vacíos (usuario: «nada debe faltar o estar vacío»): se dicen aparte, con su causa.
    vacios = sorted(f for f in asignacion.faltan if f in solo_fuente)
    if vacios:
        avisos.append(f"{', '.join(vacios)}: el archivo solo trae su fuente, sin tramos ni cargas; no se dibujan "
                      'hasta que la fuente traiga su red.')                    # 022:RF-129
    reconstrucciones = []
    if reconstruir and reconstruir.get('pedidos'):
        reconstrucciones, av = reconstruir_por_medida(
            combinado, dict(reconstruir['pedidos']), dict(reconstruir.get('medidas_kw') or {}),
            donantes=dict(reconstruir.get('donantes') or {}))                    # 022:RF-141
        avisos += av + [r.texto() for r in reconstrucciones]
    aperturas = abrir_caminos_cerrados(combinado)
    combinado.warnings.extend(avisos + [a.texto() for a in aperturas])
    info = combinado.combined
    zonales: dict[str, dict[str, Any]] = {}
    for b in info.barras_set:
        z = zonales.setdefault(b.zonal, {})
        st = z.setdefault(b.rotulo, {'barras': [], 'alimentadores': []})
        st['barras'].append(f'{b.nominal_kv:g} kV')
        st['alimentadores'] += list(b.feeders)
    oraculo = validar_unida(combinado).as_dict() if disponible() else None
    if oraculo is not None and not oraculo['general']['convergio']:
        combinado.warnings.append('El oráculo de la red unida no converge: '
                                  + '; '.join(h['texto'] for h in oraculo['general']['hallazgos']
                                              if h['gravedad'] == 'error') + ' (022:RF-33).')
    return {
        'zonales': zonales,                                           # RF-25
        'sin_set': list(info.sin_set),                                # RF-19
        'faltan': list(asignacion.faltan),                            # RF-20
        'solo_fuente': vacios,                                        # RF-129
        'omitidos': asignacion.omitidos,                              # RF-25b
        'enlaces': [{**e, 'alimentadores': list(e['alimentadores']), 'sets': list(e['sets'])}
                    for e in enlaces(combinado)],                     # RF-26, RF-27
        'aperturas': [{'elemento': a.elemento, 'clase': a.clase, 'motivo': a.motivo,
                       'alimentadores': list(a.alimentadores), 'sets': list(a.sets),
                       'texto': a.texto()} for a in aperturas],       # RF-34
        'oraculo': oraculo,                                           # RF-28, RF-32, RF-33
        'reconstrucciones': [{**asdict(r), 'texto': r.texto()}
                             for r in reconstrucciones],              # RF-57 a RF-60
        'avisos': avisos,
    }

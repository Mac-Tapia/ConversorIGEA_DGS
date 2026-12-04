"""Pruebas del módulo adicional `vnr_etl`.

Cubren las capas que no dependen de red ni de drivers opcionales: modelo
canónico, descubrimiento de esquema, huella, catálogo/frescura, seguridad de
archivos, snapping determinista, topología, reconciliación, enriquecimiento,
configuración, doctor, exportadores y CLI. Las dependencias ``shapely``,
``requests`` y ``geopandas`` no se importan en colección (todo es perezoso), así
que estas pruebas no rompen la suite existente.

Spec 034: 034:RF-4.
"""

from __future__ import annotations

import json
import os
import time
import zipfile
from pathlib import Path

import pytest

from convertersmartgrid.adaptadores.entrada.vnr import __version__
from convertersmartgrid.adaptadores.entrada.vnr.application import VnrApplicationService
from convertersmartgrid.adaptadores.entrada.vnr.config import Settings, deep_get
from convertersmartgrid.adaptadores.entrada.vnr.connectors.arcgis import ArcGISLayer, ArcGISRestAdapter
from convertersmartgrid.adaptadores.entrada.vnr.discovery.catalog import Publication, PublicationCatalog
from convertersmartgrid.adaptadores.entrada.vnr.discovery.download import (
    DownloadError,
    DownloadManager,
    inventory_zip,
    safe_extract_zip,
)
from convertersmartgrid.dominio.util import sha256_file as sha256_of
from convertersmartgrid.adaptadores.entrada.vnr.discovery.fingerprint import compute_schema_fingerprint
from convertersmartgrid.adaptadores.entrada.vnr.discovery.freshness import resolve_freshness
from convertersmartgrid.adaptadores.entrada.vnr.discovery.official import (
    default_discovery_pages,
    parse_official_publications,
    refresh_official_catalog,
)
from convertersmartgrid.adaptadores.entrada.vnr.discovery.schema import SchemaResolver, resolve_alias
from convertersmartgrid.adaptadores.entrada.vnr.doctor import doctor
from convertersmartgrid.adaptadores.entrada.vnr.electrical.enrich import apparent_power, enrich_electrical, power_factor
from convertersmartgrid.adaptadores.entrada.vnr.exporters.base import ExportBlocked, TargetProfile
from convertersmartgrid.adaptadores.entrada.vnr.exporters.cymdist import CymdistExporter
from convertersmartgrid.adaptadores.entrada.vnr.exporters.dgs import DgsExporter
from convertersmartgrid.adaptadores.entrada.vnr.gis.snapping import deterministic_node_id, snap_endpoints
from convertersmartgrid.adaptadores.entrada.vnr.models import CanonicalModel, Load, Node, Section, Source
from convertersmartgrid.adaptadores.entrada.vnr.models.canonical import ConductorType
from convertersmartgrid.adaptadores.entrada.vnr.pipeline import (
    canonicalize_sections,
    list_companies,
    list_periods,
    select_source_scope,
)
from convertersmartgrid.adaptadores.entrada.vnr.reconciliation.diff import diff_records
from convertersmartgrid.adaptadores.entrada.vnr.topology.graph import validate_topology
from convertersmartgrid.adaptadores.entrada.vnr.validation import run_gates


def _sqlite_de_probe(path):
    import sqlite3

    conn = sqlite3.connect(path)
    try:
        conn.executescript('''
            CREATE TABLE tramos (id INTEGER PRIMARY KEY AUTOINCREMENT, nombre TEXT);
            INSERT INTO tramos(nombre) VALUES ('T1');
            CREATE TABLE fuentes (id TEXT);
            CREATE TABLE sqlitex_lecturas (id TEXT);
            CREATE VIEW vista_red AS SELECT nombre FROM tramos;
        ''')
        conn.commit()
    finally:
        conn.close()


def test_probe_reporte_anterior_sobrevive_fallo_de_escritura(tmp_path, monkeypatch):
    """034:RF-5; 086:RF-1: un error de disco no trunca el informe anterior ni la fuente."""
    from convertersmartgrid.adaptadores.entrada.vnr.cli import main

    source = tmp_path/'red.sqlite'
    _sqlite_de_probe(source)
    output = tmp_path/'probe.json'
    previous = b'{"anterior": true}\n'
    output.write_bytes(previous)
    source_before = sha256_of(source)
    write_text = Path.write_text

    def disco_falla(path, data, *args, **kwargs):
        if isinstance(data, str) and '"DATABASE_SQLITE"' in data:
            write_text(path, '{"family":', encoding='utf-8')
            raise OSError('fallo de disco durante el informe')
        return write_text(path, data, *args, **kwargs)

    monkeypatch.setattr(Path, 'write_text', disco_falla)
    with pytest.raises(SystemExit, match='fallo de disco'):
        main(['probe', str(source), '--output', str(output)])
    assert output.read_bytes() == previous
    assert sha256_of(source) == source_before


@pytest.mark.parametrize('extension', ['.sqlite', '.db'])
def test_sqlite_probe_real_inventaria_y_conserva_bytes_y_mtime(tmp_path, extension):
    """034:RF-4, 034:RF-5: inspección del esquema real sin escribir en la fuente."""
    from convertersmartgrid.adaptadores.entrada.vnr.pipeline import probe_source

    path = tmp_path / ('red # medición%' + extension)
    _sqlite_de_probe(path)
    antes = (sha256_of(path), path.stat().st_mtime_ns)
    report = probe_source(str(path))
    assert report == {'family': 'DATABASE_SQLITE', 'ok': True, 'reason': '',
                      'layers': ['fuentes', 'sqlitex_lecturas', 'tramos', 'vista_red']}
    assert (sha256_of(path), path.stat().st_mtime_ns) == antes
    # En Windows un handle SQLite aún abierto impediría retirar la fuente de prueba.
    path.rename(path.with_name('cerrada' + extension))


@pytest.mark.parametrize('extension', ['.sqlite', '.db'])
@pytest.mark.parametrize('modo', ['ausente', 'carpeta', 'corrupta', 'vacia'])
def test_sqlite_probe_rechazo_estructurado_sin_crear_ni_modificar(tmp_path, extension, modo):
    """034:RF-5: no hay éxito ficticio ni creación de la base que se inspecciona."""
    import sqlite3
    from convertersmartgrid.adaptadores.entrada.vnr.pipeline import probe_source

    path = tmp_path / (modo + extension)
    if modo == 'carpeta':
        path.mkdir()
    elif modo == 'corrupta':
        path.write_bytes(b'no es una base SQLite')
    elif modo == 'vacia':
        sqlite3.connect(path).close()
    antes = (sha256_of(path), path.stat().st_mtime_ns) if path.is_file() else None
    existia = path.exists()
    report = probe_source(str(path))
    assert report['family'] == 'DATABASE_SQLITE'
    assert report['ok'] is False and report['reason'] and report['layers'] == []
    assert str(path) in report['reason']
    assert path.exists() == existia
    if antes:
        assert (sha256_of(path), path.stat().st_mtime_ns) == antes


def test_sqlite_probe_abre_solo_lectura_aunque_el_adaptador_permita_escribir(tmp_path, monkeypatch):
    """034:RF-5: se comprueba la restricción con un intento de escritura real."""
    import sqlite3
    from convertersmartgrid.adaptadores.entrada.vnr.connectors.databases import SQLiteAdapter

    path = tmp_path / 'red.sqlite'
    _sqlite_de_probe(path)
    antes = (sha256_of(path), path.stat().st_mtime_ns)
    conectar = sqlite3.connect
    intentos = []

    def conexion_comprobada(*args, **kwargs):
        conn = conectar(*args, **kwargs)
        try:
            with pytest.raises(sqlite3.OperationalError, match='readonly'):
                conn.execute('CREATE TABLE no_debe_crearse (id INTEGER)')
        except BaseException:
            conn.close()
            raise
        intentos.append(True)
        return conn

    monkeypatch.setattr(sqlite3, 'connect', conexion_comprobada)
    report = SQLiteAdapter(path=str(path), read_only=False).probe(str(path))
    assert report.ok is True and intentos == [True]
    assert (sha256_of(path), path.stat().st_mtime_ns) == antes


@pytest.mark.parametrize('modulo', ['vnr_etl', 'convertersmartgrid.adaptadores.entrada.vnr'])
@pytest.mark.parametrize('modo', ['valida', 'ausente', 'corrupta', 'vacia'])
def test_sqlite_probe_cli_real_codigo_y_json(tmp_path, modulo, modo):
    """002:RF-22; 034:RF-5: CLI positivo/negativo real conserva fuente y reporte."""
    import subprocess
    import sys

    path = tmp_path / 'red.sqlite'
    valida = modo == 'valida'
    if valida:
        _sqlite_de_probe(path)
    elif modo == 'corrupta':
        path.write_bytes(b'no es SQLite')
    elif modo == 'vacia':
        import sqlite3
        sqlite3.connect(path).close()
    antes = (sha256_of(path), path.stat().st_mtime_ns) if path.exists() else None
    destino = tmp_path / 'probe.json'
    env = {**os.environ, 'PYTHONPATH': str(Path(__file__).resolve().parents[1] / 'src'),
           'PYTHONIOENCODING': 'utf-8'}
    r = subprocess.run([sys.executable, '-B', '-m', modulo, 'probe', str(path), '--output', str(destino)],
                       cwd=tmp_path, env=env, capture_output=True, text=True, encoding='utf-8', timeout=30)
    assert r.returncode == (0 if valida else 1), r.stdout + r.stderr
    report = json.loads(r.stdout)
    assert report['ok'] is valida and json.loads(destino.read_text(encoding='utf-8')) == report
    assert r.stderr == ''
    if valida:
        assert report['layers'] == ['fuentes', 'sqlitex_lecturas', 'tramos', 'vista_red']
    else:
        assert report['reason'] and report['layers'] == []
    if antes:
        assert (sha256_of(path), path.stat().st_mtime_ns) == antes
    else:
        assert not path.exists()


@pytest.mark.parametrize('modo', ['existente', 'ausente', 'hardlink'])
def test_sqlite_probe_cli_no_sobrescribe_fuente_con_su_informe(tmp_path, modo):
    """034:RF-5: --output tampoco puede destruir o crear la propia fuente."""
    from convertersmartgrid.adaptadores.entrada.vnr.cli import main

    path = tmp_path / 'red.sqlite'
    if modo != 'ausente':
        _sqlite_de_probe(path)
    destino = tmp_path / 'alias.json' if modo == 'hardlink' else path
    if modo == 'hardlink':
        os.link(path, destino)
    antes = (sha256_of(path), path.stat().st_mtime_ns) if path.exists() else None
    with pytest.raises(SystemExit, match='fuente'):
        main(['probe', str(path), '--output', str(destino)])
    if antes:
        assert (sha256_of(path), path.stat().st_mtime_ns) == antes
    else:
        assert not path.exists()


@pytest.mark.parametrize('extension', ['.csv', '.geojson'])
def test_cli_probe_respeta_rechazo_de_otro_adaptador(tmp_path, capsys, extension):
    """034:RF-5: un SourceProbe(ok=False) jamás es éxito del comando."""
    from convertersmartgrid.adaptadores.entrada.vnr.cli import main

    path = tmp_path / ('ausente' + extension)
    assert main(['probe', str(path)]) == 1
    assert json.loads(capsys.readouterr().out)['ok'] is False
    assert not path.exists()


def test_sqlite_probe_informe_no_escribible_dice_error_y_conserva_fuente(tmp_path, capsys):
    """034:RF-5: fallar al guardar el informe tampoco se anuncia como éxito."""
    from convertersmartgrid.adaptadores.entrada.vnr.cli import main

    path = tmp_path / 'red.sqlite'
    _sqlite_de_probe(path)
    antes = (sha256_of(path), path.stat().st_mtime_ns)
    with pytest.raises(SystemExit, match='Probe:'):
        main(['probe', str(path), '--output', str(tmp_path)])
    assert capsys.readouterr().out == ''
    assert (sha256_of(path), path.stat().st_mtime_ns) == antes


def _inventario_sqlite_probe(carpeta):
    return {'mtime_directorio': carpeta.stat().st_mtime_ns,
            'archivos': {p.name: (sha256_of(p), p.stat().st_mtime_ns, p.stat().st_size)
                         for p in carpeta.iterdir() if p.is_file()}}


@pytest.mark.parametrize('pendiente', [False, True])
def test_sqlite_probe_wal_conserva_base_auxiliares_y_directorio(tmp_path, monkeypatch, pendiente):
    """034:RF-5: WAL checkpointed y commits aún en WAL no se inspeccionan perdiendo datos."""
    import sqlite3
    from convertersmartgrid.adaptadores.entrada.vnr.connectors.databases import SQLiteAdapter

    path = tmp_path / 'red.sqlite'
    conn = sqlite3.connect(path)
    try:
        assert conn.execute('PRAGMA journal_mode=WAL').fetchone() == ('wal',)
        conn.execute('CREATE TABLE tramos (id TEXT)')
        conn.commit()
        if pendiente:
            conn.execute('CREATE TABLE solo_en_wal (id TEXT)')
            conn.commit()
            assert Path(str(path) + '-wal').stat().st_size > 0
        else:
            conn.close()
            assert not Path(str(path) + '-wal').exists()
        antes = _inventario_sqlite_probe(tmp_path)
        monkeypatch.setattr(sqlite3, 'connect', lambda *a, **k: pytest.fail('WAL se rechaza antes de conectar'))
        report = SQLiteAdapter(path=str(path)).probe(str(path))
        assert _inventario_sqlite_probe(tmp_path) == antes
        assert report.ok is False and report.layers == []
        assert 'snapshot' in report.reason.lower() and str(path) in report.reason
    finally:
        conn.close()


@pytest.mark.parametrize('sufijo', ['-wal', '-shm', '-journal'])
def test_sqlite_probe_auxiliar_presente_rechaza_antes_de_conectar(tmp_path, monkeypatch, sufijo):
    """034:RF-5: un diario ajeno tampoco se recupera ni se borra para poder leer."""
    import sqlite3
    from convertersmartgrid.adaptadores.entrada.vnr.connectors.databases import SQLiteAdapter

    path = tmp_path / 'red.sqlite'
    _sqlite_de_probe(path)
    Path(str(path) + sufijo).write_bytes(b'auxiliar propio que debe conservarse')
    antes = _inventario_sqlite_probe(tmp_path)

    def no_conectar(*args, **kwargs):
        pytest.fail('no se debe llamar a SQLite con auxiliares presentes')

    monkeypatch.setattr(sqlite3, 'connect', no_conectar)
    report = SQLiteAdapter(path=str(path)).probe(str(path))
    assert report.ok is False and 'snapshot' in report.reason.lower()
    assert _inventario_sqlite_probe(tmp_path) == antes


def test_sqlite_probe_impide_escritor_y_reemplazo_hijos_y_libera_guardia(tmp_path, monkeypatch):
    """034:RF-5: exclusión efectiva Windows con hijos propios, no un mutex del conversor."""
    import sqlite3
    import subprocess
    import sys
    from convertersmartgrid.adaptadores.entrada.vnr.connectors.databases import SQLiteAdapter

    entrada = tmp_path / 'entrada'
    entrada.mkdir()
    path = entrada / 'red.sqlite'
    _sqlite_de_probe(path)
    reemplazo = tmp_path / 'reemplazo.sqlite'
    reemplazo.write_bytes(b'reemplazo sintetico propio')
    codigo = '''
import json, os, sqlite3, sys
salida = {}
try:
    conn = sqlite3.connect(sys.argv[1], timeout=0)
    try:
        conn.execute('CREATE TABLE escritor_hijo (id INTEGER)')
        conn.commit()
    finally:
        conn.close()
    salida['escritura_bloqueada'] = False
except (OSError, sqlite3.Error):
    salida['escritura_bloqueada'] = True
try:
    os.replace(sys.argv[2], sys.argv[1])
    salida['reemplazo_bloqueado'] = False
except OSError:
    salida['reemplazo_bloqueado'] = True
print(json.dumps(salida))
'''
    conectar = sqlite3.connect
    observaciones = []

    def comprobar_guardia(*args, **kwargs):
        conn = conectar(*args, **kwargs)
        try:
            r = subprocess.run([sys.executable, '-B', '-c', codigo, str(path), str(reemplazo)],
                               capture_output=True, text=True, timeout=20)
            assert r.returncode == 0, r.stderr
            observaciones.append(json.loads(r.stdout))
            assert observaciones[-1] == {'escritura_bloqueada': True, 'reemplazo_bloqueado': True}
        except BaseException:
            conn.close()
            raise
        return conn

    monkeypatch.setattr(sqlite3, 'connect', comprobar_guardia)
    antes = _inventario_sqlite_probe(entrada)
    report = SQLiteAdapter(path=str(path)).probe(str(path))
    assert report.ok and observaciones
    assert _inventario_sqlite_probe(entrada) == antes
    # Control positivo tras retornar: la exclusión ya no queda huérfana.
    r = subprocess.run([sys.executable, '-B', '-c', codigo, str(path), str(reemplazo)],
                       capture_output=True, text=True, timeout=20)
    assert r.returncode == 0 and json.loads(r.stdout) == {
        'escritura_bloqueada': False, 'reemplazo_bloqueado': False}


def test_sqlite_probe_escritor_previo_se_rechaza_antes_de_conectar(tmp_path, monkeypatch):
    """034:RF-5: no abrir ni estabilizar una base que otro proceso ya puede escribir."""
    import sqlite3
    import subprocess
    import sys
    from convertersmartgrid.adaptadores.entrada.vnr.connectors.databases import SQLiteAdapter

    path = tmp_path / 'red.sqlite'
    _sqlite_de_probe(path)
    codigo = ('import sqlite3,sys; c=sqlite3.connect(sys.argv[1]); '
              "print('listo',flush=True); sys.stdin.readline(); c.close()")
    hijo = subprocess.Popen([sys.executable, '-B', '-c', codigo, str(path)],
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        assert hijo.stdout.readline().strip() == 'listo'
        antes = _inventario_sqlite_probe(tmp_path)
        monkeypatch.setattr(sqlite3, 'connect', lambda *a, **k: pytest.fail('no debe conectar con escritor previo'))
        report = SQLiteAdapter(path=str(path)).probe(str(path))
        assert report.ok is False and 'snapshot' in report.reason.lower()
        assert _inventario_sqlite_probe(tmp_path) == antes
    finally:
        hijo.communicate(input='\n', timeout=20)
    assert hijo.returncode == 0


def test_sqlite_probe_plataforma_sin_guardia_rechaza_antes_de_conectar(tmp_path, monkeypatch):
    """034:RF-5: otra plataforma no recibe una garantía de exclusión no verificada."""
    import sqlite3
    import sys
    from convertersmartgrid.adaptadores.entrada.vnr.connectors.databases import SQLiteAdapter

    path = tmp_path / 'red.sqlite'
    _sqlite_de_probe(path)
    antes = _inventario_sqlite_probe(tmp_path)
    monkeypatch.setattr(sys, 'platform', 'plataforma_sin_guardia')
    monkeypatch.setattr(sqlite3, 'connect', lambda *a, **k: pytest.fail('no debe conectar sin guarda'))
    report = SQLiteAdapter(path=str(path)).probe(str(path))
    assert not report.ok and 'plataforma' in report.reason and 'snapshot' in report.reason
    assert _inventario_sqlite_probe(tmp_path) == antes


# --------------------------------------------------------------------------- modelo
def _model_base() -> CanonicalModel:
    model = CanonicalModel()
    model.metadata = {'schema_fingerprint': 'abc'}
    model.nodes = [Node(node_id='A', x=0.0, y=0.0), Node(node_id='B', x=10.0, y=0.0),
                   Node(node_id='C', x=20.0, y=0.0)]
    model.sections = [Section(section_id='S1', from_node='A', to_node='B')]
    model.sources = [Source(source_id='G', node_id='A')]
    return model


def test_canonical_roundtrip():
    model = _model_base()
    model.loads = [Load(load_id='L1', connection_node='B', kw=100.0, kvar=40.0)]
    data = model.to_dict()
    restored = CanonicalModel.from_dict(data)
    assert restored.counts() == model.counts()
    assert restored.loads[0].load_id == 'L1'


# --------------------------------------------------------------------------- esquema
def test_resolve_alias_exact_and_normalized():
    assert resolve_alias('feeder_id', ['CODSALIDAMT', 'x']) == ('CODSALIDAMT', 'alias')
    assert resolve_alias('period', ['AÑO']) == ('AÑO', 'alias')
    assert resolve_alias('period', ['ANO']) == ('ANO', 'normalized_alias')
    assert resolve_alias('sed_id', ['foo']) == (None, 'missing')


def test_schema_resolver_confidence():
    resolver = SchemaResolver()
    result = resolver.resolve_fields(['CODTRAMOMT', 'LONGITUD'], layer='tramos')
    assert result['section_id'].resolution_method == 'alias'
    assert result['section_id'].confidence == 1.0
    assert result['sed_id'].resolution_method == 'missing'
    assert resolver.missing_required(result, ['section_id', 'sed_id']) == ['sed_id']


# --------------------------------------------------------------------------- contrato GeoJSON
def _arcgis_feature(section_id, start, end, *, feeder='F1', conductor='AA120'):
    return {
        'type': 'Feature',
        'properties': {
            'CODTRAMOMT': section_id,
            'CODSALIDAMT': feeder,
            'CODNORMA': conductor,
            'LONGITUD': '100.0',
        },
        'geometry': {'type': 'LineString', 'coordinates': [start, end]},
    }


def test_canonicalize_arcgis_geojson_preserves_attributes_ids_and_lineage():
    rows = [
        _arcgis_feature('T1', [-75.0, -14.0], [-74.999, -14.0]),
        _arcgis_feature('T2', [-74.999, -14.0], [-74.998, -14.0]),
    ]

    result = canonicalize_sections(rows, source_layer='osinergmin_mt')

    assert [section.section_id for section in result.model.sections] == ['T1', 'T2']
    assert [section.feeder_id for section in result.model.sections] == ['F1', 'F1']
    assert [section.conductor_code for section in result.model.sections] == ['AA120', 'AA120']
    assert len(result.model.sections_by_id()) == 2
    assert result.model.sections[0].lineage.source_layer == 'osinergmin_mt'
    assert result.model.sections[0].lineage.source_id == 'T1'


def test_canonicalize_records_effective_projected_crs_and_snap_report():
    result = canonicalize_sections([
        _arcgis_feature('T1', [-75.0, -14.0], [-74.999, -14.0]),
    ])

    assert result.model.metadata['source_crs'] == 'EPSG:4326'
    assert result.model.metadata['working_crs'] == 'EPSG:32718'
    assert result.model.metadata['working_crs_is_projected'] is True
    assert result.snap_report['count'] == 2
    assert result.model.nodes[0].x > 100_000


@pytest.mark.parametrize('rows,match', [
    ([_arcgis_feature('', [-75.0, -14.0], [-74.999, -14.0])], 'identificador'),
    ([_arcgis_feature('T1', [-75.0, -14.0], [-74.999, -14.0]),
      _arcgis_feature('T1', [-74.999, -14.0], [-74.998, -14.0])], 'duplicado'),
])
def test_canonicalize_fails_closed_on_missing_or_duplicate_section_ids(rows, match):
    with pytest.raises(ValueError, match=match):
        canonicalize_sections(rows)


def test_source_scope_selects_company_and_latest_period_without_mixing():
    rows = [
        {'CODEMP': 'EMPA', 'ANIO': 2024, 'CODTRAMOMT': 'A'},
        {'CODEMP': 'EMPA', 'ANIO': 2025, 'CODTRAMOMT': 'B'},
        {'CODEMP': 'EMPB', 'ANIO': 2025, 'CODTRAMOMT': 'C'},
    ]
    selected, scope = select_source_scope(rows, company='EMPA', period='latest_available')
    assert [row['CODTRAMOMT'] for row in selected] == ['B']
    assert scope == {'company': 'EMPA', 'period': '2025'}

    with pytest.raises(ValueError, match='múltiples empresas'):
        select_source_scope(rows, period='latest_available')


# --------------------------------------------------------------------------- huella
def test_schema_fingerprint_deterministic():
    layers = [{'name': 'Tramos', 'fields': [{'name': 'A', 'type': 'int'}], 'geometry_type': 'Polyline'}]
    assert compute_schema_fingerprint(layers) == compute_schema_fingerprint(layers)
    changed = [{'name': 'Tramos', 'fields': [{'name': 'B', 'type': 'int'}], 'geometry_type': 'Polyline'}]
    assert compute_schema_fingerprint(changed) != compute_schema_fingerprint(layers)


# --------------------------------------------------------------------------- catálogo/frescura
def _pub(pid, published, period='2025'):
    return Publication(publication_id=pid, company='EMPA', company_code='EMPA',
                       publication_type='REGULATORY_VNRGIS_PACKAGE',
                       published_at=published, reference_date=published,
                       period_label=period)


def test_catalog_immutable_history():
    catalog = PublicationCatalog()
    pub = _pub('p1', '2025-01-01')
    assert catalog.upsert_publication(pub) is True
    assert catalog.upsert_publication(pub) is False  # idéntico no se reescribe
    newer = _pub('p1', '2025-01-02')
    assert catalog.upsert_publication(newer) is True  # cambio → registro nuevo
    publications = catalog.publications()
    assert len(publications) == 2
    assert catalog.get('p1') == pub
    assert any(item.published_at == '2025-01-02' for item in publications)


def test_freshness_latest_by_date_not_lexical():
    pubs = [_pub('older', '2024-09-01'), _pub('newer', '2025-03-01')]
    result = resolve_freshness(pubs, company='EMPA')
    assert result.selected_publication == 'newer'
    assert result.confidence == 'HIGH'


def test_local_source_discovers_company_and_period_values(tmp_path):
    source = tmp_path / 'vnr.csv'
    source.write_text(
        'CODEMP,ANIO,CODTRAMOMT\nEMPA,2024,T1\nEMPA,2025,T2\nEMPB,2025,T3\n',
        encoding='utf-8',
    )

    assert list_companies(str(source)) == ['EMPA', 'EMPB']
    assert list_periods(str(source), company='EMPA') == ['2024', '2025']


def test_sqlite_adapter_releases_database_file(tmp_path):
    import sqlite3

    from convertersmartgrid.adaptadores.entrada.vnr.connectors.databases import SQLiteAdapter

    path = tmp_path / 'source.sqlite'
    connection = sqlite3.connect(path)
    connection.execute('CREATE TABLE tramos (id TEXT, value INTEGER)')
    connection.execute("INSERT INTO tramos VALUES ('T1', 1)")
    connection.commit()
    connection.close()

    adapter = SQLiteAdapter(path=str(path))
    assert adapter.list_layers()[0].name == 'tramos'
    assert adapter.read_layer('tramos') == [{'id': 'T1', 'value': 1}]
    assert adapter.read_layer('tramos', {'equals': {'id': 'T1'}}) == [
        {'id': 'T1', 'value': 1}
    ]
    with pytest.raises(ValueError, match='WHERE libre'):
        adapter.read_layer('tramos', {'where': '1=1; DROP TABLE tramos'})
    path.unlink()
    assert not path.exists()


def test_safe_extract_zip_rejects_symbolic_link(tmp_path):
    archive = tmp_path / 'symlink.zip'
    info = zipfile.ZipInfo('link')
    info.create_system = 3
    info.external_attr = 0o120777 << 16
    with zipfile.ZipFile(archive, 'w') as zf:
        zf.writestr(info, '../outside')

    with pytest.raises(DownloadError, match='simbólico'):
        safe_extract_zip(archive, tmp_path / 'extract')


def _dns_publico(monkeypatch):
    """086:RF-22: el conector resuelve el nombre y mira la IP; las pruebas no consultan un DNS real."""
    import socket

    monkeypatch.setattr(socket, 'getaddrinfo',
                        lambda host, port, *_a, **_k: [(socket.AF_INET, socket.SOCK_STREAM, 6, '',
                                                        ('93.184.216.34', port or 0))])


def test_arcgis_company_period_discovery_uses_distinct_queries(monkeypatch):
    _dns_publico(monkeypatch)
    adapter = ArcGISRestAdapter('https://official.example/MapServer')
    monkeypatch.setattr(adapter, 'metadata_of', lambda: {
        'layers': [{'id': 22, 'name': 'Tramo Red MT Existente'}],
    })
    monkeypatch.setattr(ArcGISLayer, 'metadata', lambda self: {
        'fields': [{'name': 'CODEMP'}, {'name': 'ANIO'}],
        'objectIdField': 'OBJECTID',
        'maxRecordCount': 2000,
    })
    calls = []

    def distinct(self, field, where='1=1'):
        calls.append((field, where))
        if field == 'CODEMP':
            return ['EMPB', 'EMPA', 'EMPA']
        return [2025, 2024]

    monkeypatch.setattr(ArcGISLayer, 'distinct_values', distinct, raising=False)

    assert adapter.available_companies() == ['EMPA', 'EMPB']
    assert adapter.available_periods('EMPA') == ['2024', '2025']
    assert ('ANIO', "CODEMP = 'EMPA'") in calls


def test_arcgis_layer_inventory_reports_actual_count(monkeypatch):
    _dns_publico(monkeypatch)
    adapter = ArcGISRestAdapter('https://official.example/MapServer')
    monkeypatch.setattr(adapter, 'metadata_of', lambda: {
        'layers': [{'id': 22, 'name': 'Tramo Media Tensión'}],
    })
    monkeypatch.setattr(ArcGISLayer, 'metadata', lambda self: {
        'fields': [{'name': 'OBJECTID'}],
        'geometryType': 'esriGeometryPolyline',
        'maxRecordCount': 2000,
    })
    monkeypatch.setattr(ArcGISLayer, 'count', lambda self, where='1=1': 17)

    assert adapter.list_layers()[0].record_count == 17


def test_arcgis_pagination_can_take_a_bounded_audit_sample(monkeypatch):
    _dns_publico(monkeypatch)
    offsets = []

    class Response:
        status_code = 200

        def __init__(self, payload):
            self.payload = payload

        def raise_for_status(self):
            return None

        def json(self):
            return self.payload

    redirecciones = []

    def get(url, *, params, timeout, devolver_redireccion=False):
        # 086:RF-22: cada consulta pasa por la salida con la IP fijada (H8H5); esa función se prueba contra la red
        # simulada en test_seguridad_web.py. Aquí, la paginación, y que la capa no deja a la biblioteca seguir un 3xx:
        # lo devuelve a get_sin_redireccion_ajena, que decide (SSRF-ARCGIS v4).
        redirecciones.append(devolver_redireccion)
        if not url.endswith('/query'):
            return Response({'objectIdField': 'OBJECTID', 'maxRecordCount': 2})
        offsets.append(params['resultOffset'])
        start = params['resultOffset']
        size = params['resultRecordCount']
        return Response({'features': [
            {'type': 'Feature', 'properties': {'OBJECTID': value}, 'geometry': None}
            for value in range(start + 1, start + size + 1)
        ]})

    monkeypatch.setattr('convertersmartgrid.adaptadores.entrada.vnr.connectors.arcgis.pedir_a_destino_fijado', get)
    features, crs = ArcGISLayer('https://official.example/MapServer/22').query_geojson(
        page_size=2,
        max_features=5,
    )

    assert len(features) == 5
    assert offsets == [0, 2, 4]
    assert crs == 4326
    assert redirecciones and all(r is True for r in redirecciones), (
        f'la capa ArcGIS debe pedir cada GET sin seguir redirecciones (086:RF-22): {redirecciones}')


def test_official_discovery_keeps_only_official_vnr_links(tmp_path):
    page = 'https://www.osinergmin.gob.pe/Resoluciones/Resoluciones-GRT-2026.aspx'
    html = '''
      <tr><td><a href="/docs/Resolucion-154-2026-OS-CD.pdf">Resolución 154-2026-OS/CD</a>
      <br>Proyecto de fijación del Valor Nuevo de Reemplazo (VNR) al 31 de diciembre de 2025</td></tr>
      <a href="https://www2.osinergmin.gob.pe/GRT/VNR/EMPA_2025.rar">VNRGIS Empresa Uno 2025</a>
      <a href="https://example.com/falso-vnr.zip">VNR externo</a>
      <a href="/docs/otro.pdf">Documento no relacionado</a>
    '''

    publications = parse_official_publications(page, html)

    assert len(publications) == 2
    assert {p.publication_type for p in publications} == {
        'REGULATORY_VNR_PUBLICATION', 'REGULATORY_VNRGIS_PACKAGE',
    }
    assert all('osinergmin.gob.pe' in p.download_url for p in publications)
    assert {p.period_label for p in publications} == {'2025'}


def test_official_catalog_refresh_is_additive_and_runtime_year_based(tmp_path):
    pages = default_discovery_pages()
    assert str(__import__('datetime').datetime.now().year) in pages[0]
    html = '<a href="/VNR/VNRGIS_2025.zip">VNRGIS 2025</a>'
    fetcher = lambda _url: html

    catalog, first = refresh_official_catalog(tmp_path, pages=[pages[0]], fetcher=fetcher)
    _, second = refresh_official_catalog(tmp_path, pages=[pages[0]], fetcher=fetcher)

    assert first['added'] == 1
    assert second['added'] == 0
    assert len(catalog.publications()) == 1


def test_official_fetch_retries_transient_failures(monkeypatch):
    import sys
    import types

    from convertersmartgrid.adaptadores.entrada.vnr.discovery import official

    calls = []
    redirecciones = []

    class Response:
        url = 'https://www.osinergmin.gob.pe/Resoluciones/Resoluciones-GRT-2026.aspx'
        apparent_encoding = 'utf-8'
        encoding = 'utf-8'
        text = '<html>ok</html>'

        def raise_for_status(self):
            return None

    def get(url, timeout, allow_redirects=True):
        # 086:RF-22 (SSRF-ARCGIS v4): se apunta si la descarga dejó seguir redirecciones; se comprueba al final.
        calls.append((url, timeout))
        redirecciones.append(allow_redirects)
        if len(calls) == 1:
            raise RuntimeError('timeout transitorio')
        return Response()

    monkeypatch.setitem(sys.modules, 'requests', types.SimpleNamespace(get=get))
    monkeypatch.setattr('time.sleep', lambda _seconds: None)

    assert official._fetch_html(Response.url) == '<html>ok</html>'
    assert len(calls) == 2
    assert redirecciones == [False, False], f'la descarga oficial debe pedir sin seguir redirecciones (086:RF-22): {redirecciones}'


# --------------------------------------------------------------------------- archivos
def test_sha256_and_archive_safety(tmp_path):
    f = tmp_path / 'x.txt'
    f.write_text('contenido', encoding='utf-8')
    d1 = sha256_of(f)
    f.write_text('otro', encoding='utf-8')
    assert sha256_of(f) != d1

    archive = tmp_path / 'bad.zip'
    with zipfile.ZipFile(archive, 'w') as zf:
        zf.writestr('../evil.txt', 'data')  # recorrido hacia arriba
    with pytest.raises(DownloadError):
        inventory_zip(archive)

    out = tmp_path / 'out'
    good = tmp_path / 'good.zip'
    with zipfile.ZipFile(good, 'w') as zf:
        zf.writestr('a/b.txt', 'x')
    names = inventory_zip(good)
    assert names == ['a/b.txt']
    extracted = safe_extract_zip(good, out)
    assert len(extracted) == 1


def test_download_finalize_rejects_corrupt_archive_before_publish(tmp_path):
    manager = DownloadManager(tmp_path / 'cache')
    destination = tmp_path / 'cache' / 'bad.zip'
    part = destination.with_suffix('.zip.part')
    part.write_bytes(b'not-a-zip')

    with pytest.raises(DownloadError, match='archivo'):
        manager._finalize(part, destination, 'https://www.osinergmin.gob.pe/bad.zip', '', '', '')

    assert not destination.exists()


def test_download_manager_rejects_non_official_hosts(tmp_path):
    manager = DownloadManager(
        tmp_path / 'cache',
        allowed_hosts=['osinergmin.gob.pe'],
    )

    with pytest.raises(DownloadError, match='no permitido'):
        manager.download('https://example.com/file.zip', tmp_path / 'cache' / 'file.zip')


# --------------------------------------------------------------------------- snapping
def test_snapping_deterministic_and_tolerance():
    anchors = [('s1:a', 0.0, 0.0), ('s1:b', 0.1, 0.0), ('s2:a', 0.2, 0.0),
               ('s3:a', 100.0, 100.0)]
    result = snap_endpoints(anchors, 0.5)
    # Los tres primeros caen en el mismo clúster; el último es otro nodo.
    assert len(result.node_coords) == 2
    ids1 = result.node_ids[(0.0, 0.0)]
    ids2 = result.node_ids[(100.0, 100.0)]
    assert ids1 != ids2
    assert deterministic_node_id([(0.0, 0.0)]) == deterministic_node_id([(0.0, 0.0)])


# --------------------------------------------------------------------------- topología
def test_topology_island_and_self_loop():
    model = _model_base()
    model.sections.append(Section(section_id='S2', from_node='B', to_node='G'))
    result = validate_topology(model)
    assert result.island_count == 1
    assert not result.ok()

    model2 = _model_base()
    model2.sections = [Section(section_id='S1', from_node='A', to_node='A')]
    result2 = validate_topology(model2, allow_self_loops=True)
    assert result2.self_loop_count == 1


def test_topology_missing_source():
    model = _model_base()
    model.sources = []
    result = validate_topology(model)
    assert any(i.code == 'missing_source' for i in result.issues)


# --------------------------------------------------------------------------- reconciliación
def test_diff_records():
    prev = {'a': {'geometry': 'g1', 'kw': 1}, 'c': {'geometry': 'g3', 'kw': 3}}
    curr = {'a': {'geometry': 'g9', 'kw': 1}, 'b': {'geometry': 'g2', 'kw': 2},
            'c': {'geometry': 'g3', 'kw': 4}}
    result = diff_records(prev, curr, attribute_keys=('kw',))
    assert result.classified['ADDED'] == ['b']
    assert result.classified['MODIFIED_GEOMETRY'] == ['a']
    assert result.classified['MODIFIED_ATTRIBUTES'] == ['c']


# --------------------------------------------------------------------------- eléctrico
def test_apparent_and_power_factor():
    assert apparent_power(3.0, 4.0) == pytest.approx(5.0)
    assert power_factor(3.0, 4.0) == pytest.approx(0.6)


def test_enrichment_blocks_without_catalog():
    model = _model_base()
    model.sections[0].conductor_code = 'AA120'
    report = enrich_electrical(model)
    assert 'AA120' in report.missing['conductors']
    assert not report.ready


# --------------------------------------------------------------------------- config/doctor
def test_settings_defaults_and_load(tmp_path):
    s = Settings()
    assert s.strict is True
    assert deep_get(s.as_dict(), 'gis.snap_tolerance_m') == 0.5
    cfg = tmp_path / 's.yaml'
    cfg.write_text('gis:\n  snap_tolerance_m: 2.0\n', encoding='utf-8')
    loaded = Settings.load(cfg)
    assert loaded.gis['snap_tolerance_m'] == 2.0
    assert loaded.gis['equipment_snap_tolerance_m'] == 1.00  # no se pierde lo no tocado


def test_doctor_report():
    report = doctor().report()
    assert 'Python:' in report
    assert 'Web UI' in report


# --------------------------------------------------------------------------- exportadores
def test_cymdist_blocked_without_verified_profile():
    model = _model_base()
    model.loads = [Load(load_id='L1', connection_node='B', kw=1, kvar=0)]
    exporter = CymdistExporter()
    assert exporter.validate_mapping(model) == []
    with pytest.raises(Exception) as info:
        exporter.export(model, Path('output'))
    assert 'bloqueado' in str(info.value).lower() or 'contract' in str(info.value).lower()


def _verified_dgs_profile(tmp_path):
    sample = tmp_path / 'verified-sample.dgs'
    sample.write_text('known-good-template', encoding='utf-8')
    return TargetProfile(
        simulator='PowerFactory',
        version='2024',
        workflow='DGS import',
        sample_path=str(sample),
        sample_hash=sha256_of(sample),
        object_mapping={'schema_profile': 'pf21_dgs_1_8_4'},
    )


def _production_ready_model() -> CanonicalModel:
    model = _model_base()
    model.metadata.update({
        'schema_fingerprint': 'schema',
        'source_fingerprint': 'source',
        'source_publication_id': 'PUB-1',
        'source_company': 'EMPA',
        'source_period': '2025',
        'source_url': 'https://www.osinergmin.gob.pe/source',
        'source_sha256': 'abc123',
        'retrieved_at': '2026-10-05T00:00:00Z',
        'canonical_model_version': '1.0',
        'working_crs': 'EPSG:32718',
        'working_crs_is_projected': True,
    })
    # Una red que el motor convertersmartgrid acepta en modo estricto (spec 001, RF-10): cada
    # elemento con su alimentador y el tramo con un conductor de parámetros completos.
    for node in model.nodes:
        node.nominal_kv = 10.0
    model.nodes = model.nodes[:2]
    model.nodes[0].x, model.nodes[0].y = 500000.0, 8450000.0
    model.nodes[1].x, model.nodes[1].y = 500100.0, 8450000.0
    section = model.sections[0]
    section.phases = 'ABC'
    section.feeder_id = 'F1'
    section.conductor_code = 'AA70'
    section.length_m = 100.0
    model.sources[0].feeder_id = 'F1'
    model.sources[0].nominal_kv = 10.0
    model.loads = [Load(load_id='L1', connection_node='B', kw=100.0, kvar=40.0, feeder_id='F1')]
    model.conductor_types = [ConductorType(
        conductor_code='AA70', r1_ohm_km=0.5, x1_ohm_km=0.4, r0_ohm_km=0.7, x0_ohm_km=1.2,
        ampacity_a=200.0,
    )]
    return model


def test_dgs_export_writes_file_with_verified_profile(tmp_path):
    """001:RF-10 — `vnr-etl export` escribe el DGS con el motor, validado y con procedencia."""
    model = _production_ready_model()
    exporter = DgsExporter(profile=_verified_dgs_profile(tmp_path))
    paths = exporter.export(model, tmp_path)
    assert len(paths) == 2 and all(path.is_file() for path in paths)
    dgs_path = next(path for path in paths if path.suffix == '.dgs')
    manifest_path = next(path for path in paths if path.name.endswith('.manifest.json'))
    text = dgs_path.read_text(encoding='utf-8')
    assert 'ElmTerm' in text and 'ElmLne' in text and 'ElmXnet' in text
    manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    assert manifest['source_publication_id'] == 'PUB-1'
    assert manifest['target_profile_hash'] == exporter.profile.sample_hash
    assert manifest['artifact_sha256'] == sha256_of(dgs_path)
    assert manifest['engine'] == 'convertersmartgrid.aplicacion.batch.convert_group'
    assert manifest['feeders'] == ['F1']
    # La validación del motor queda junto al DGS, sin errores.
    stem = dgs_path.stem
    validation = json.loads((dgs_path.parent / f'{stem}_validation.json').read_text(encoding='utf-8'))
    assert validation['errors_total'] == 0
    engine = json.loads((dgs_path.parent / f'{stem}_manifest.json').read_text(encoding='utf-8'))
    assert engine['status'] == 'ok'
    assert not (tmp_path / '.staging').exists()


def test_dgs_export_es_el_mismo_dgs_que_el_motor(tmp_path):
    """001:RF-10 — mismo modelo, mismo DGS byte a byte que el motor por la vía de la web."""
    from convertersmartgrid.aplicacion.batch import convert_group
    from convertersmartgrid.adaptadores.entrada.vnr.application.cymdist_bridge import canonical_to_cymdist

    model = _production_ready_model()
    exporter = DgsExporter(profile=_verified_dgs_profile(tmp_path))
    dgs_path = next(p for p in exporter.export(model, tmp_path / 'vnr') if p.suffix == '.dgs')
    bridge = canonical_to_cymdist(model, source_path=Path('x.vnr'))
    convert_group(bridge.dataset, ['F1'], tmp_path / 'motor', name=dgs_path.stem,
                  source_crs='EPSG:32718')
    assert dgs_path.read_bytes() == (tmp_path / 'motor' / dgs_path.name).read_bytes()


def _exporta(tmp_path, model):
    """Exporta y devuelve las tablas del DGS y el informe de reconstrucción."""
    from convertersmartgrid.adaptadores.validate import parse_dgs

    exporter = DgsExporter(profile=_verified_dgs_profile(tmp_path))
    paths = exporter.export(model, tmp_path / 'out')
    dgs_path = next(path for path in paths if path.suffix == '.dgs')
    carpeta, stem = dgs_path.parent, dgs_path.stem
    validacion = json.loads((carpeta / f'{stem}_validation.json').read_text(encoding='utf-8'))
    informe = json.loads((carpeta / f'{stem}_reconstruccion.json').read_text(encoding='utf-8'))
    assert validacion['errors_total'] == 0
    return parse_dgs(dgs_path), informe


def _reglas(informe):
    return {(d['entity_type'], d['entity_id'], d['field']): d for d in informe['decisiones']}


def test_dgs_export_reconstruye_el_alimentador_de_un_tramo(tmp_path):
    """001:RF-17 — un tramo sin alimentador toma el de su red en vez de bloquear el export."""
    model = _production_ready_model()
    model.nodes.append(Node(node_id='C', x=500200.0, y=8450000.0, nominal_kv=10.0))
    model.sections.append(Section(section_id='S2', from_node='B', to_node='C',
                                  conductor_code='AA70', phases='ABC', length_m=100.0))
    tablas, informe = _exporta(tmp_path, model)
    assert len(tablas['ElmLne']['rows']) == 2
    decision = _reglas(informe)[('section', 'S2', 'feeder_id')]
    assert decision['applied_value'] == 'F1' and decision['rule'] == 'FEEDER_BY_CONNECTIVITY'
    assert decision['level'] == 'engineering_assumption' and decision['original_value'] == ''


def test_dgs_export_sin_alimentador_ni_fuente_crea_ambos(tmp_path):
    """001:RF-17 — sin alimentadores ni fuente: la red sale con uno y su fuente en la raíz."""
    model = _production_ready_model()
    model.sections[0].feeder_id = ''
    model.loads[0].feeder_id = ''
    model.sources = []
    tablas, informe = _exporta(tmp_path, model)
    assert len(tablas['ElmXnet']['rows']) == 1 and len(tablas['ElmLod']['rows']) == 1
    reglas = {d['rule'] for d in informe['decisiones']}
    assert {'FEEDER_FOR_ISLAND', 'RECOVER_SOURCE_AT_ROOT'} <= reglas


def test_dgs_export_conductor_sin_parametros_se_completa_con_el_catalogo(tmp_path):
    """001:RF-18 — un conductor sin parámetros se completa con el catálogo antes que con supuestos."""
    from unittest import mock

    from convertersmartgrid.dominio.catalog_resolution import CatalogSource

    model = _production_ready_model()
    for campo in ('r0_ohm_km', 'x0_ohm_km', 'ampacity_a'):
        setattr(model.conductor_types[0], campo, None)
    catalogo = CatalogSource(
        name='catalogo', kind='global', version='1', manufacturer='', locator='memoria',
        sha256='b' * 64, rows=({'ID': 'AA70', 'R1': 0.9, 'R0': 0.71, 'X1': 0.4, 'X0': 1.25,
                               'B1': 0, 'B0': 0, 'Amps': 230, 'EquipmentClass': 'LINE',
                               'Overhead': True},),
    )
    with mock.patch('convertersmartgrid.aplicacion.reconstruction_pipeline.catalogos_del_fichero',
                    return_value=(catalogo,)):
        _tablas, informe = _exporta(tmp_path, model)
    assert informe['equipos_resueltos']['AA70']['nivel'] == 'catalog_match'
    fila = _reglas(informe)[('equipment', 'AA70', '__row__')]['applied_value']
    assert float(fila['R1']) == pytest.approx(0.5)    # lo que trae se conserva (RF-19)
    assert float(fila['R0']) == pytest.approx(0.71)   # lo que falta sale del catálogo
    assert float(fila['Amps']) == pytest.approx(230)


def test_dgs_export_sin_codigo_ni_catalogo_usa_el_perfil_provisional(tmp_path):
    """001:RF-18 — sin código ni catálogo, el perfil provisional es el último recurso."""
    from unittest import mock

    model = _production_ready_model()
    model.sections[0].conductor_code = ''
    model.conductor_types = []
    with mock.patch('convertersmartgrid.aplicacion.reconstruction_pipeline.catalogos_del_fichero', return_value=()):
        tablas, informe = _exporta(tmp_path, model)
    assert len(tablas['ElmLne']['rows']) == 1
    [equipo] = informe['equipos_resueltos'].values()
    assert equipo['regla'] == 'PROVISIONAL_PROFILE'
    assert equipo['nivel'] == 'engineering_assumption'


def test_dgs_export_sin_crs_exporta_sin_georreferenciacion(tmp_path):
    """001:RF-20 — sin CRS que deducir, se exporta sin GPS y con las longitudes del modelo."""
    model = _production_ready_model()
    del model.metadata['working_crs']
    model.metadata['working_crs_is_projected'] = False
    model.sections[0].length_m = 250.0
    tablas, informe = _exporta(tmp_path, model)
    assert informe['resumen']['georreferenciado'] is False
    lne = tablas['ElmLne']
    assert float(lne['rows'][0][lne['fields'].index('dline')]) == pytest.approx(0.25)


def test_dgs_export_en_grados_reproyecta_a_su_zona_utm(tmp_path):
    """001:RF-20 — coordenadas en grados se reproyectan a su zona UTM y salen georreferenciadas."""
    pytest.importorskip('pyproj')
    model = _production_ready_model()
    model.metadata['working_crs'] = 'EPSG:4326'
    model.metadata['working_crs_is_projected'] = False
    model.nodes[0].x, model.nodes[0].y = -75.7311, -14.0678
    model.nodes[1].x, model.nodes[1].y = -75.7302, -14.0678
    model.sections[0].length_m = None
    tablas, informe = _exporta(tmp_path, model)
    assert informe['resumen']['working_crs'] == 'EPSG:32718'
    longitud = _reglas(informe)[('section', 'S1', 'length_m')]['applied_value']
    assert 90 < longitud < 105    # unos 97 m a esa latitud
    term = tablas['ElmTerm']
    lat = term['fields'].index('GPSlat')
    assert all(float(row[lat]) == pytest.approx(-14.0678, abs=1e-4) for row in term['rows'])


def test_dgs_export_completa_fases_tension_y_ubica_cargas(tmp_path):
    """001:RF-17 — fases, tensión de la fuente y una carga fuera de la red se reconstruyen."""
    model = _production_ready_model()
    model.sections[0].phases = ''
    model.sources[0].nominal_kv = None
    model.nodes.append(Node(node_id='SUELTO', x=500101.0, y=8450001.0))
    model.loads.append(Load(load_id='L2', connection_node='SUELTO', kw=20.0, kvar=5.0))
    tablas, informe = _exporta(tmp_path, model)
    reglas = _reglas(informe)
    assert reglas[('section', 'S1', 'phases')]['applied_value'] == 'ABC'
    assert reglas[('source', 'G', 'nominal_kv')]['rule'] == 'VOLTAGE_FROM_NETWORK'
    assert reglas[('load', 'L2', 'connection_node')]['applied_value'] == 'B'
    assert len(tablas['ElmLod']['rows']) == 2


def test_dgs_export_informa_cada_valor_reconstruido(tmp_path):
    """001:RF-21 — el informe da origen, confianza y valor original de cada cambio."""
    model = _production_ready_model()
    model.sections[0].feeder_id = ''
    _tablas, informe = _exporta(tmp_path, model)
    assert informe['resumen']['cambios'] == len(informe['decisiones']) > 0
    for decision in informe['decisiones']:
        assert {'original_value', 'applied_value', 'level', 'rule', 'confidence'} <= set(decision)
        assert decision['level'] in ('catalog_match', 'engineering_assumption')
    manifiesto = next((tmp_path / 'out' / 'dgs').glob('*.manifest.json'))
    datos = json.loads(manifiesto.read_text(encoding='utf-8'))
    assert datos['reconstruccion']['cambios'] == informe['resumen']['cambios']


def test_servicio_exporta_con_datos_reconstruidos(tmp_path):
    """001:RF-17 — las puertas B, C y D se informan sin impedir el export."""
    settings = Settings()
    profile = _verified_dgs_profile(tmp_path)
    profile_path = tmp_path / 'profile.json'
    profile_path.write_text(json.dumps({
        'simulator': profile.simulator, 'version': profile.version, 'workflow': profile.workflow,
        'sample_path': profile.sample_path, 'sample_hash': profile.sample_hash,
        'object_mapping': profile.object_mapping,
    }), encoding='utf-8')
    settings.templates['dgs'] = str(profile_path)
    model = _production_ready_model()
    del model.metadata['working_crs']
    model.metadata['working_crs_is_projected'] = False
    model.sections[0].feeder_id = ''

    result = VnrApplicationService(settings).export(model, 'dgs', tmp_path / 'out')

    passed = {r.gate: r.passed for r in result.verdict.results}
    assert passed['B'] is False and passed['A'] and passed['E'] and passed['F']
    assert result.readiness == 'EXPORT_RECONSTRUCTED'
    assert any(path.suffix == '.dgs' for path in result.paths)


def test_dgs_export_projects_node_coordinates_to_gps(tmp_path):
    from convertersmartgrid.adaptadores.validate import parse_dgs

    model = _production_ready_model()
    model.nodes[0].x, model.nodes[0].y = 500000.0, 8450000.0
    model.nodes[1].x, model.nodes[1].y = 500100.0, 8450000.0
    exporter = DgsExporter(profile=_verified_dgs_profile(tmp_path))
    dgs_path = next(path for path in exporter.export(model, tmp_path) if path.suffix == '.dgs')
    table = parse_dgs(dgs_path)['ElmTerm']
    lat_index = table['fields'].index('GPSlat')
    lon_index = table['fields'].index('GPSlon')
    assert all(row[lat_index] and row[lon_index] for row in table['rows'])
    assert all(-90 <= float(row[lat_index]) <= 90 for row in table['rows'])
    assert all(-180 <= float(row[lon_index]) <= 180 for row in table['rows'])


def test_target_profile_loads_relative_sample_and_validates_hash(tmp_path):
    sample = tmp_path / 'reference.dgs'
    sample.write_text('known-good', encoding='utf-8')
    profile_path = tmp_path / 'profile.json'
    profile_path.write_text(json.dumps({
        'simulator': 'PowerFactory',
        'version': '2024',
        'workflow': 'DGS import',
        'sample_path': 'reference.dgs',
        'sample_hash': sha256_of(sample),
        'object_mapping': {'schema_profile': 'pf21_dgs_1_8_4'},
    }), encoding='utf-8')

    profile = TargetProfile.load(profile_path)

    assert Path(profile.sample_path) == sample.resolve()
    assert profile.verified


def test_repository_dgs_profile_matches_reference_sample(monkeypatch):
    """086:RF-32 — la ruta de la muestra ya no va en el contrato: con los datos reales se busca por su huella;
    sin ellos, el perfil queda sin verificar, que no bloquea. Sin omitir: la suite no acepta omitidas."""
    ruta = Path('config/vnr_dgs_profile.json')
    monkeypatch.delenv('CSG_VNR_MUESTRA_DGS', raising=False)
    profile = TargetProfile.load(ruta)
    assert not profile.sample_path and not profile.verified
    assert profile.object_mapping['schema_profile'] == 'pf21_dgs_1_8_4'
    carpeta = os.environ.get('CSG_DEMANDA_DIR')
    if carpeta:
        muestra = next(p for p in Path(carpeta).glob('*.dgs') if sha256_of(p) == profile.sample_hash)
        monkeypatch.setenv('CSG_VNR_MUESTRA_DGS', str(muestra))
        assert TargetProfile.load(ruta).verified


def test_target_profile_detects_tampered_sample(tmp_path):
    profile = _verified_dgs_profile(tmp_path)
    assert profile.verified
    Path(profile.sample_path).write_text('tampered', encoding='utf-8')
    assert not profile.verified


def test_validation_gates_fail_closed_without_explicit_evidence():
    verdict = run_gates(_model_base())
    states = {result.gate: result.passed for result in verdict.results}
    assert states == {gate: False for gate in 'ABCDEFGH'}
    assert verdict.blocked


def test_validation_gates_require_and_accept_complete_simulator_evidence(tmp_path):
    model = _model_base()
    model.metadata.update({'schema_fingerprint': 'schema', 'source_fingerprint': 'source'})
    verdict = run_gates(
        model,
        crs_report={'ok': True, 'projected': True, 'working_crs': 'EPSG:32718'},
        topology_report={'ok': True, 'issues': []},
        enrichment={'ready': True},
        exporter_errors=[],
        export_profile_verified=_verified_dgs_profile(tmp_path).verified,
        roundtrip_ok=True,
        simulator_import_ok=True,
        load_flow_ok=True,
        require_simulator=True,
    )
    assert verdict.all_passed()
    assert not verdict.blocked


def test_application_service_exports_only_after_a_to_f_evidence(tmp_path):
    settings = Settings()
    profile_path = tmp_path / 'profile.json'
    profile = _verified_dgs_profile(tmp_path)
    profile_path.write_text(json.dumps({
        'simulator': profile.simulator,
        'version': profile.version,
        'workflow': profile.workflow,
        'sample_path': profile.sample_path,
        'sample_hash': profile.sample_hash,
        'object_mapping': profile.object_mapping,
    }), encoding='utf-8')
    settings.templates['dgs'] = str(profile_path)

    result = VnrApplicationService(settings).export(
        _production_ready_model(), 'dgs', tmp_path / 'out'
    )

    assert all(result.verdict.results[index].passed for index in range(6))
    assert result.readiness == 'EXPORT_READY'
    assert len(result.paths) == 2


def test_application_service_requires_simulator_evidence_before_production_write(tmp_path):
    settings = Settings()
    profile_path = tmp_path / 'profile.json'
    profile = _verified_dgs_profile(tmp_path)
    profile_path.write_text(json.dumps({
        'simulator': profile.simulator,
        'version': profile.version,
        'workflow': profile.workflow,
        'sample_path': profile.sample_path,
        'sample_hash': profile.sample_hash,
        'object_mapping': profile.object_mapping,
    }), encoding='utf-8')
    settings.templates['dgs'] = str(profile_path)

    with pytest.raises(ExportBlocked, match='G/H'):
        VnrApplicationService(settings).export(
            _production_ready_model(), 'dgs', tmp_path / 'out', require_simulator=True
        )
    assert not (tmp_path / 'out').exists()


def _main_app(tmp_path, monkeypatch, settings=None):
    """La API web única (spec 001, RF-11), con las rutas de VNR montadas."""
    from convertersmartgrid.presentacion.web.app import create_app

    monkeypatch.setenv('CSG_WEB_FRONTEND', str(tmp_path / 'no-frontend'))
    return create_app(tmp_path / 'web', vnr_settings=settings)


def test_web_uses_same_gates_and_protects_artifacts(tmp_path, monkeypatch):
    """001:RF-11 — exportar desde VNR es un trabajo de la cola común de la API principal."""
    from fastapi.testclient import TestClient

    from apoyo import esperar_trabajo

    settings = Settings()
    profile_path = tmp_path / 'profile.json'
    profile = _verified_dgs_profile(tmp_path)
    profile_path.write_text(json.dumps({
        'simulator': profile.simulator,
        'version': profile.version,
        'workflow': profile.workflow,
        'sample_path': profile.sample_path,
        'sample_hash': profile.sample_hash,
        'object_mapping': profile.object_mapping,
    }), encoding='utf-8')
    settings.templates['dgs'] = str(profile_path)

    with TestClient(_main_app(tmp_path, monkeypatch, settings)) as client:
        assert client.get('/api/vnr/doctor').status_code == 200
        validation = client.post('/api/vnr/validate', json={'canonical': _model_base().to_dict()})
        assert validation.status_code == 200
        assert validation.json()['gates']['blocked'] is True

        submitted = client.post(
            '/api/vnr/export/dgs', json={'canonical': _production_ready_model().to_dict()},
        )
        assert submitted.status_code == 202
        assert not submitted.json()['usa_digsilent']
        job = esperar_trabajo(client, submitted.json())
        assert job['status'] == 'done', job
        assert job['result']['readiness'] == 'EXPORT_READY'
        assert client.app.state.jobs.get(job['id']) is not None
        artifact = client.get(f"/api/vnr/artifacts/{job['id']}/0")
        assert artifact.status_code == 200
        assert client.get(f"/api/vnr/artifacts/{job['id']}/9").status_code == 404


def test_una_sola_api_web_sin_lanzador_de_vnr():
    """001:RF-11 — no queda una segunda app FastAPI ni el script `vnr-etl-web`."""
    import importlib.util

    import convertersmartgrid.adaptadores.entrada.vnr.web.app as rutas

    assert not hasattr(rutas, 'create_app')
    assert importlib.util.find_spec('convertersmartgrid.adaptadores.entrada.vnr.web.__main__') is None
    pyproject = (Path(__file__).resolve().parents[1] / 'pyproject.toml').read_text(encoding='utf-8')
    assert 'vnr-etl-web' not in pyproject


def test_las_rutas_de_vnr_no_pisan_las_de_la_api_principal(tmp_path, monkeypatch):
    """001:RF-11 — cada ruta existe una vez; las de VNR van bajo /api/vnr."""
    from collections import Counter

    from fastapi.routing import APIRoute

    from convertersmartgrid.adaptadores.entrada.vnr.web.app import create_router

    app = _main_app(tmp_path, monkeypatch)
    rutas = Counter(
        (route.path, method) for route in app.routes if isinstance(route, APIRoute)
        for method in route.methods
    )
    assert [r for r, n in rutas.items() if n > 1] == []
    vnr = create_router(tmp_path / 'r', app.state.jobs)
    assert all(route.path.startswith('/api/vnr/') for route in vnr.routes)


def test_web_upload_rejects_unsafe_archive_and_does_not_execute_sql(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    app = _main_app(tmp_path, monkeypatch)
    unsafe = tmp_path / 'unsafe.zip'
    with zipfile.ZipFile(unsafe, 'w') as zf:
        zf.writestr('../escape.txt', 'no')
    with TestClient(app) as client:
        with unsafe.open('rb') as stream:
            response = client.post(
                '/api/vnr/sources/upload', files={'file': ('unsafe.zip', stream, 'application/zip')}
            )
        assert response.status_code == 400
        assert not (tmp_path / 'escape.txt').exists()

        response = client.post(
            '/api/vnr/sources/upload',
            files={'file': ('backup.sql', b'CREATE TABLE danger (id INTEGER);', 'text/plain')},
        )
        assert response.status_code == 200
        assert response.json()['sql_inspection']['non_executed'] is True

        valid = tmp_path / 'valid.zip'
        with zipfile.ZipFile(valid, 'w') as zf:
            zf.writestr('network/sections.csv', 'CODTRAMOMT\nT1\n')
        with valid.open('rb') as stream:
            response = client.post(
                '/api/vnr/sources/upload', files={'file': ('valid.zip', stream, 'application/zip')}
            )
        assert response.status_code == 200
        payload = response.json()
        assert payload['archive_safety'] == 'PASS'
        assert payload['extracted_sources'][0]['member'] == 'network\\sections.csv' or (
            payload['extracted_sources'][0]['member'] == 'network/sections.csv'
        )


def test_web_discovers_uploaded_sqlite_read_only(tmp_path, monkeypatch):
    import sqlite3

    from fastapi.testclient import TestClient

    database = tmp_path / 'network.sqlite'
    connection = sqlite3.connect(database)
    connection.execute('CREATE TABLE sections (id TEXT)')
    connection.commit()
    connection.close()
    app = _main_app(tmp_path, monkeypatch)

    with TestClient(app) as client, database.open('rb') as stream:
        uploaded = client.post(
            '/api/vnr/sources/upload',
            files={'file': ('network.sqlite', stream, 'application/octet-stream')},
        ).json()
        source_id = uploaded['source_id']
        tested = client.post('/api/vnr/database/test', json={'source_id': source_id})
        discovered = client.post('/api/vnr/database/discover', json={'source_id': source_id})
    assert tested.json() == {'ok': True, 'engine': 'sqlite', 'read_only': True, 'tables': 1}
    assert discovered.json()['layers'][0]['name'] == 'sections'

    with TestClient(app) as client:
        spoofed = client.post(
            '/api/vnr/sources/upload',
            files={'file': ('fake.sqlite', b'not a database', 'application/octet-stream')},
        )
    assert spoofed.status_code == 400


# --------------------------------------------------------------------------- CLI
def test_cli_doctor(capsys):
    from convertersmartgrid.adaptadores.entrada.vnr.cli import main

    assert main(['doctor']) == 0
    assert 'Python:' in capsys.readouterr().out


def test_cli_version(capsys):
    from convertersmartgrid.adaptadores.entrada.vnr.cli import main

    assert main(['ver']) == 0
    assert __version__ in capsys.readouterr().out


def test_cli_companies_and_periods_report_source_values(tmp_path, capsys):
    from convertersmartgrid.adaptadores.entrada.vnr.cli import main

    source = tmp_path / 'vnr.csv'
    source.write_text(
        'CODEMP,ANIO,CODTRAMOMT\nEMPA,2024,T1\nEMPA,2025,T2\nEMPB,2025,T3\n',
        encoding='utf-8',
    )

    assert main(['companies', str(source)]) == 0
    company_output = capsys.readouterr().out
    assert 'EMPA' in company_output and 'EMPB' in company_output

    assert main(['periods', str(source), '--company', 'EMPA']) == 0
    period_output = capsys.readouterr().out
    assert '2024' in period_output and '2025' in period_output


def test_cli_inspects_sql_without_execution_and_reconciles(tmp_path, capsys):
    from convertersmartgrid.adaptadores.entrada.vnr.cli import main

    sql = tmp_path / 'backup.sql'
    sql.write_text('CREATE TABLE sections (id INTEGER PRIMARY KEY);', encoding='utf-8')
    assert main(['inspect-sql', str(sql)]) == 0
    inspection = json.loads(capsys.readouterr().out)
    assert inspection['non_executed'] is True
    assert inspection['tables'] == ['sections']

    previous = tmp_path / 'previous.json'
    current = tmp_path / 'current.json'
    previous.write_text(json.dumps({'A': {'value': 1}}), encoding='utf-8')
    current.write_text(json.dumps({'A': {'value': 2}, 'B': {'value': 1}}), encoding='utf-8')
    assert main([
        'reconcile', str(previous), str(current), '--attribute', 'value'
    ]) == 0
    reconciliation = json.loads(capsys.readouterr().out)
    assert reconciliation['summary']['ADDED'] == 1
    assert reconciliation['summary']['MODIFIED_ATTRIBUTES'] == 1


def test_cli_convert_scopes_records_and_writes_provenance(tmp_path):
    from convertersmartgrid.adaptadores.entrada.vnr.cli import main

    source = tmp_path / 'sections.geojson'
    source.write_text(json.dumps({
        'type': 'FeatureCollection',
        'features': [
            _arcgis_feature('OLD', [-75.0, -14.0], [-74.999, -14.0], feeder='F1'),
            _arcgis_feature('NEW', [-75.0, -14.0], [-74.998, -14.0], feeder='F1'),
        ],
    }), encoding='utf-8')
    payload = json.loads(source.read_text(encoding='utf-8'))
    payload['features'][0]['properties'].update({'CODEMP': 'EMPA', 'ANIO': 2024})
    payload['features'][1]['properties'].update({'CODEMP': 'EMPA', 'ANIO': 2025})
    source.write_text(json.dumps(payload), encoding='utf-8')
    output = tmp_path / 'out'

    assert main([
        'convert', str(source), '--company', 'EMPA', '--period', 'latest_available',
        '--source-crs', 'EPSG:4326', '--output', str(output),
    ]) == 0
    canonical = json.loads((output / 'canonical.json').read_text(encoding='utf-8'))
    assert [item['section_id'] for item in canonical['sections']] == ['NEW']
    assert canonical['metadata']['source_company'] == 'EMPA'
    assert canonical['metadata']['source_period'] == '2025'
    assert len(canonical['metadata']['source_sha256']) == 64


def test_cli_search_vnr_refreshes_official_catalog(tmp_path, capsys, monkeypatch):
    from convertersmartgrid.adaptadores.entrada.vnr.cli import main
    from convertersmartgrid.adaptadores.entrada.vnr.discovery import official

    monkeypatch.setattr(
        official,
        '_fetch_html',
        lambda _url: '<a href="/VNR/VNRGIS_2025.zip">VNRGIS 2025</a>',
    )
    page = 'https://www.osinergmin.gob.pe/Resoluciones/Resoluciones-GRT-2026.aspx'

    assert main([
        'search-vnr', '--source', page,
        '--catalog-dir', str(tmp_path / 'catalog'),
    ]) == 0
    output = capsys.readouterr().out
    assert 'REGULATORY_VNRGIS_PACKAGE' in output
    assert '"added": 1' in output


def test_cli_audit(tmp_path):
    from convertersmartgrid.adaptadores.entrada.vnr.cli import main

    assert main(['audit', '--project', str(tmp_path)]) == 0
    assert (tmp_path / 'AUDIT' / 'integration_plan.md').is_file()


def test_dgs_export_reconstruido_es_determinista(tmp_path):
    """001:RF-17 — el mismo modelo incompleto da el mismo DGS y el mismo informe."""
    def modelo():
        model = _production_ready_model()
        model.sections[0].feeder_id = ''
        model.sections[0].phases = ''
        model.sources[0].nominal_kv = None
        del model.metadata['working_crs']
        model.metadata['working_crs_is_projected'] = False
        return model

    salidas = []
    for intento in ('a', 'b'):
        (tmp_path / intento).mkdir()
        exporter = DgsExporter(profile=_verified_dgs_profile(tmp_path / intento))
        paths = exporter.export(modelo(), tmp_path / intento / 'out')
        dgs_path = next(path for path in paths if path.suffix == '.dgs')
        informe = dgs_path.with_name(f'{dgs_path.stem}_reconstruccion.json')
        salidas.append((dgs_path.read_bytes(), informe.read_bytes()))
    assert salidas[0] == salidas[1]


def test_dgs_export_sin_perfil_verificado_exporta_y_lo_dice(tmp_path):
    """001:RF-23 — sin perfil verificado se exporta con el esquema del motor y se indica."""
    exporter = DgsExporter()
    paths = exporter.export(_production_ready_model(), tmp_path / 'out')
    dgs_path = next(path for path in paths if path.suffix == '.dgs')
    manifiesto = json.loads(next(p for p in paths if p.name.endswith('.manifest.json')).read_text(
        encoding='utf-8'))
    assert dgs_path.is_file()
    assert manifiesto['perfil_verificado'] is False
    assert manifiesto['target_profile_hash'] is None
    assert any('Perfil de destino no verificado' in aviso for aviso in manifiesto['avisos'])


def test_dgs_export_sin_procedencia_la_deriva_y_la_marca(tmp_path):
    """001:RF-22 — la procedencia que falta se deriva del modelo o queda como DESCONOCIDO."""
    model = _production_ready_model()
    for campo in ('source_publication_id', 'source_url', 'source_sha256', 'retrieved_at'):
        del model.metadata[campo]
    _tablas, informe = _exporta(tmp_path, model)
    reglas = _reglas(informe)
    publicacion = reglas[('model', 'metadata', 'source_publication_id')]
    assert publicacion['rule'] == 'DERIVED_PROVENANCE'
    assert publicacion['applied_value'].startswith('DIRECT-')
    assert reglas[('model', 'metadata', 'source_url')]['applied_value'] == 'DESCONOCIDO'
    manifiesto = json.loads(next((tmp_path / 'out' / 'dgs').glob('*.manifest.json')).read_text(
        encoding='utf-8'))
    assert manifiesto['procedencia_reconstruida'] == [
        'retrieved_at', 'source_publication_id', 'source_sha256', 'source_url']
    assert manifiesto['source_url'] == 'DESCONOCIDO'


def test_dgs_export_relectura_con_errores_se_registra_y_publica(tmp_path):
    """001:RF-24 — un error de relectura queda en el manifiesto y el DGS se publica."""
    from unittest import mock

    with mock.patch.object(DgsExporter, 'roundtrip_errors', return_value=['Falta tabla X.']):
        paths = DgsExporter(profile=_verified_dgs_profile(tmp_path)).export(
            _production_ready_model(), tmp_path / 'out')
    manifiesto = json.loads(next(p for p in paths if p.name.endswith('.manifest.json')).read_text(
        encoding='utf-8'))
    assert any(path.suffix == '.dgs' and path.is_file() for path in paths)
    assert manifiesto['roundtrip'] == 'BLOQUEADO_PERSISTENCIA'
    assert manifiesto['roundtrip_errors'] == ['Falta tabla X.']


def test_servicio_exporta_un_modelo_a_medias_sin_perfil_ni_procedencia(tmp_path):
    """001:RF-22 — el servicio ya no se detiene por ninguna puerta A–F."""
    model = _model_base()
    model.loads = [Load(load_id='L1', connection_node='B', kw=50.0, kvar=10.0)]

    result = VnrApplicationService(Settings()).export(model, 'dgs', tmp_path / 'out')

    passed = {r.gate: r.passed for r in result.verdict.results}
    assert passed['A'] is False and passed['E'] is False
    assert result.readiness == 'EXPORT_RECONSTRUCTED'
    assert result.as_dict()['readiness'] == 'EXPORT_RECONSTRUCTED'
    assert any(path.suffix == '.dgs' for path in result.paths)


def test_servicio_sigue_exigiendo_simulador_si_se_pide(tmp_path):
    """001:RF-22 — `require_simulator` es una exigencia explícita de quien llama y se respeta."""
    with pytest.raises(ExportBlocked, match='G/H'):
        VnrApplicationService(Settings()).export(
            _model_base(), 'dgs', tmp_path / 'out', require_simulator=True)


def test_deducir_crs_en_grados_y_en_unidades_desconocidas():
    """001:RF-25 — sin CRS declarado: grados → EPSG:4326; si no, sin reproyectar."""
    from convertersmartgrid.adaptadores.entrada.vnr.gis.crs import deducir_crs

    assert deducir_crs([(-75.73, -14.06), (-75.72, -14.07)])[0] == 'EPSG:4326'
    crs, motivo = deducir_crs([(500000.0, 8450000.0), (500100.0, 8450000.0)])
    assert crs is None and 'sin reproyectar' in motivo
    assert deducir_crs([(0.0, 0.0), (10.0, 0.0)])[0] is None
    assert deducir_crs([])[0] is None


def _capa_sin_crs(tmp_path, puntos_a, puntos_b, monkeypatch):
    from convertersmartgrid.adaptadores.entrada.vnr import pipeline

    source = tmp_path / 'sections.geojson'
    source.write_text(json.dumps({
        'type': 'FeatureCollection',
        'features': [_arcgis_feature('T1', puntos_a, puntos_b, feeder='F1')],
    }), encoding='utf-8')
    original = pipeline.discover_layers

    def sin_crs(fuente):
        return [{**layer, 'crs': None} for layer in original(fuente)]

    monkeypatch.setattr(pipeline, 'discover_layers', sin_crs)
    return source


def test_cli_convert_deduce_el_crs_de_una_capa_en_grados(tmp_path, monkeypatch):
    """001:RF-25 — una capa en grados sin CRS declarado convierte, en su zona UTM."""
    from convertersmartgrid.adaptadores.entrada.vnr.cli import main

    source = _capa_sin_crs(tmp_path, [-75.0, -14.0], [-74.999, -14.0], monkeypatch)
    assert main(['convert', str(source), '--output', str(tmp_path / 'out')]) == 0
    canonical = json.loads((tmp_path / 'out' / 'canonical.json').read_text(encoding='utf-8'))
    assert canonical['metadata']['working_crs'] == 'EPSG:32718'
    assert 'grados' in canonical['metadata']['crs_deducido']
    assert 100 < canonical['sections'][0]['length_m'] < 115


def test_cli_convert_lee_sin_reproyectar_si_no_puede_deducir_el_crs(tmp_path, monkeypatch):
    """001:RF-25 — sin CRS deducible, la capa se lee sin reproyectar en vez de rechazarse."""
    from convertersmartgrid.adaptadores.entrada.vnr.cli import main

    source = _capa_sin_crs(tmp_path, [500000.0, 8450000.0], [500250.0, 8450000.0], monkeypatch)
    assert main(['convert', str(source), '--output', str(tmp_path / 'out')]) == 0
    canonical = json.loads((tmp_path / 'out' / 'canonical.json').read_text(encoding='utf-8'))
    assert canonical['metadata']['working_crs'] is None
    assert canonical['sections'][0]['length_m'] == pytest.approx(250.0)
    assert 'sin reproyectar' in canonical['metadata']['crs_deducido']


def test_web_topologia_acepta_una_capa_sin_crs(tmp_path, monkeypatch):
    """001:RF-25 — /api/vnr/topology/build deduce el CRS en vez de responder 400."""
    from fastapi.testclient import TestClient

    source = _capa_sin_crs(tmp_path, [-75.0, -14.0], [-74.999, -14.0], monkeypatch)
    with TestClient(_main_app(tmp_path, monkeypatch)) as client:
        with source.open('rb') as stream:
            subida = client.post('/api/vnr/sources/upload', files={
                'file': ('tramos.geojson', stream, 'application/geo+json')}).json()
        respuesta = client.post('/api/vnr/topology/build', json={'source_id': subida['source_id']})
    assert respuesta.status_code == 200, respuesta.text
    datos = respuesta.json()
    assert datos['source_crs'] == 'EPSG:4326'
    assert any('grados' in aviso for aviso in datos['warnings'])


# --------------------------------------------------------------------------- 086:RF-22, SSRF-ARCGIS (BP-29, P0)
class _RedFalsa:
    """Un «requests» de mentira: cada URL tiene su respuesta; una redirección se sigue SOLO si allow_redirects no es
    False (como requests), y cada URL pedida queda anotada. Así se ve si el conector llegó a pedir la máquina interna."""

    def __init__(self, rutas):
        self.rutas, self.pedidas = rutas, []

    def get(self, url, params=None, allow_redirects=True, **kw):
        base = url.split('?', 1)[0]
        self.pedidas.append(base)
        estado, cabeceras, cuerpo = self.rutas.get(base, (404, {}, {}))
        if 300 <= estado < 400 and allow_redirects is not False:
            from urllib.parse import urljoin
            return self.get(urljoin(base, cabeceras['Location']), params=params, **kw)
        return _RespuestaFalsa(base, estado, cabeceras, cuerpo)


class _RespuestaFalsa:
    def __init__(self, url, estado, cabeceras, cuerpo):
        self.url, self.status_code, self.headers, self._cuerpo = url, estado, cabeceras, cuerpo
        self.content = json.dumps(cuerpo).encode('utf-8') if isinstance(cuerpo, dict) else cuerpo
        self.encoding = self.apparent_encoding = 'utf-8'

    def json(self):
        return self._cuerpo

    @property
    def text(self):
        return self.content.decode('utf-8')

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f'HTTP {self.status_code}')

    def iter_content(self, chunk_size=1):
        yield self.content

    def close(self):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


_SERVIDOR = 'https://vnr.example/arcgis/rest/services/R/MapServer/0'
_INTERNAS = ['http://127.0.0.1:8080/admin', 'http://169.254.169.254/latest/meta-data', 'https://otra.example/capa']


def _arcgis_con_red(monkeypatch, red):
    import convertersmartgrid.adaptadores.entrada.vnr.connectors.arcgis as A
    _dns_publico(monkeypatch)  # H8H5: la capa valida su servidor al crearse; sin salir a la red
    monkeypatch.setattr(A, '_require_requests', lambda: red)
    monkeypatch.setattr(A.time, 'sleep', lambda s: None)
    return A


@pytest.mark.parametrize('destino', _INTERNAS)
@pytest.mark.parametrize('llamada', ['metadata', 'count', 'distinct_values', 'query_geojson'])
def test_086_rf22_arcgis_no_sigue_una_redireccion_a_otra_maquina(monkeypatch, llamada, destino):
    """086:RF-22 (SSRF-ARCGIS, BP-29) — una respuesta 302 del servidor ArcGIS hacia 127.0.0.1, el servicio de metadatos
    de la nube u otro host se rechaza ANTES de pedirlo: el conector no sigue redirecciones a otra máquina, y una
    redirección rechazada no se reintenta."""
    meta = {'fields': [{'name': 'OBJECTID'}], 'objectIdField': 'OBJECTID', 'maxRecordCount': 10}
    rutas = {destino: (200, {}, {'count': 7, 'features': [], 'fields': [], 'objectIdField': 'OBJECTID'})}
    if llamada == 'metadata':
        rutas[_SERVIDOR] = (302, {'Location': destino}, {})
    else:
        rutas[_SERVIDOR] = (200, {}, meta)
        rutas[_SERVIDOR + '/query'] = (302, {'Location': destino}, {})
    red = _RedFalsa(rutas)
    A = _arcgis_con_red(monkeypatch, red)
    capa = A.ArcGISLayer(_SERVIDOR, retries=2)
    argumentos = ('CODEMP',) if llamada == 'distinct_values' else ()
    with pytest.raises(A.ArcGISError, match='[Rr]edirección rechazada'):
        getattr(capa, llamada)(*argumentos)
    assert destino not in red.pedidas, red.pedidas
    redirige = _SERVIDOR if llamada == 'metadata' else _SERVIDOR + '/query'
    assert red.pedidas.count(redirige) == 1, red.pedidas


def test_086_rf22_arcgis_sigue_una_redireccion_al_mismo_servidor(monkeypatch):
    """086:RF-22 — una redirección dentro del mismo servidor (otra ruta, mismo host y esquema) sí se sigue."""
    nueva = 'https://vnr.example/arcgis/rest/services/R2/MapServer/0'
    red = _RedFalsa({_SERVIDOR: (301, {'Location': nueva}, {}), nueva: (200, {}, {'objectIdField': 'FID'})})
    A = _arcgis_con_red(monkeypatch, red)
    assert A.ArcGISLayer(_SERVIDOR).object_id_field() == 'FID'
    assert red.pedidas == [_SERVIDOR, nueva]


def test_086_rf22_arcgis_no_baja_de_https_a_http(monkeypatch):
    """086:RF-22 — tampoco se acepta pasar del https del servidor a http, aunque sea el mismo host."""
    red = _RedFalsa({_SERVIDOR: (302, {'Location': 'http://vnr.example/arcgis/x'}, {}),
                     'http://vnr.example/arcgis/x': (200, {}, {'objectIdField': 'X'})})
    A = _arcgis_con_red(monkeypatch, red)
    with pytest.raises(A.ArcGISError, match='[Rr]edirección rechazada'):
        A.ArcGISLayer(_SERVIDOR).metadata()
    assert red.pedidas == [_SERVIDOR]


@pytest.mark.parametrize('destino', _INTERNAS)
def test_086_rf22_el_descubrimiento_oficial_no_pide_la_maquina_de_la_redireccion(monkeypatch, destino):
    """086:RF-22 — el portal oficial que redirige a otra máquina: antes se pedía y DESPUÉS se miraba la URL final."""
    import sys
    import convertersmartgrid.adaptadores.entrada.vnr.discovery.official as O
    portal = 'https://www.osinergmin.gob.pe/vnr'
    red = _RedFalsa({portal: (302, {'Location': destino}, {}), destino: (200, {}, b'<html>interna</html>')})
    monkeypatch.setitem(sys.modules, 'requests', red)
    monkeypatch.setattr(O, 'salida_permitida', lambda nombre: True)
    monkeypatch.setattr(O.time, 'sleep', lambda s: None)
    with pytest.raises(O.OfficialDiscoveryError, match='[Rr]edirección'):
        O._fetch_html(portal)
    assert destino not in red.pedidas, red.pedidas


@pytest.mark.parametrize('permitidos', [(), ('osinergmin.gob.pe',)], ids=['sin_lista', 'con_lista'])
def test_086_rf22_la_descarga_no_pide_la_maquina_de_la_redireccion(tmp_path, permitidos):
    """086:RF-22 — la descarga de un paquete que redirige a 127.0.0.1: antes se pedía y después se validaba la URL."""
    from convertersmartgrid.adaptadores.entrada.vnr.discovery.download import DownloadError, DownloadManager
    origen, interna = 'https://www.osinergmin.gob.pe/vnr/paquete.zip', 'http://127.0.0.1:8080/secreto.zip'
    red = _RedFalsa({origen: (302, {'Location': interna}, {}),
                     interna: (200, {'Content-Type': 'application/zip'}, b'PK')})
    gestor = DownloadManager(tmp_path / 'cache', allowed_hosts=permitidos)
    with pytest.raises(DownloadError, match='[Rr]edirección'):
        gestor._stream(red, origen, tmp_path / 'p.part', on_progress=None)
    assert interna not in red.pedidas, red.pedidas

"""065:RF-27 a RF-33: una sola raíz de datos por tipos, fuera del código, con herencia y migración sin pérdidas.

Caso real (2026-12-06): 21,6 GiB en ``output/web`` del checkout y otros tantos en ``<runtime>/data/web``, con los
modelos, los índices del RAG, las bases y los registros mezclados dentro de ``_asistente`` y ``_digital_twin``. Todo se
prueba sobre ``tmp_path``: ninguna prueba lee ni mueve los datos reales.
"""
from __future__ import annotations

import importlib
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys

import pytest

REPO = Path(__file__).resolve().parents[1]
HERRAMIENTA = REPO / 'tools' / 'migrar_datos_por_tipo.py'
TIPOS = ('datasets', 'bases_de_datos', 'pronosticos', 'rag', 'modelos', 'espacios', 'registros', 'tmp')
#: Las variables que fijan una carpeta propia por componente; sin ellas, cada pieza va a su tipo.
VARIABLES_PROPIAS = ('CSG_ASISTENTE_DATA', 'CSG_TWIN_DATA', 'CSG_AGENTE_DATA', 'CSG_EMPRESA_DATA', 'CSG_WEB_DATA',
                     'CSG_TEMP_HOME')


def _rp():
    return importlib.import_module('convertersmartgrid.dominio.runtime_paths')


def _exige(modulo, nombre: str):
    """El rojo es por aserción: sin la función, la prueba dice qué falta."""
    funcion = getattr(modulo, nombre, None)
    assert funcion is not None, f'falta {modulo.__name__}.{nombre}'
    return funcion


@pytest.fixture
def raiz_limpia(tmp_path, monkeypatch):
    """Una raíz de datos ``tmp/datos`` y un runtime ``tmp/rt``, sin carpetas propias de componente."""
    for variable in VARIABLES_PROPIAS:
        monkeypatch.delenv(variable, raising=False)
    monkeypatch.setenv('CSG_RUNTIME_HOME', str(tmp_path / 'rt'))
    monkeypatch.setenv('CSG_DATOS', str(tmp_path / 'datos'))
    return tmp_path / 'datos'


def test_una_raiz_con_una_carpeta_por_tipo(raiz_limpia):
    """065:RF-27 — cada tipo es una carpeta de la raíz fijada por CSG_DATOS; un tipo desconocido es un error."""
    rp = _rp()
    ruta_datos = _exige(rp, 'ruta_datos')
    assert tuple(getattr(rp, 'TIPOS_DE_DATOS', ())) == TIPOS
    for tipo in TIPOS:
        assert ruta_datos(tipo, 'x') == raiz_limpia / tipo / 'x'
    with pytest.raises(ValueError):
        ruta_datos('otros')


def test_por_defecto_la_carpeta_de_datos_de_la_ejecucion(tmp_path, monkeypatch):
    """065:RF-27, 065:RF-34 — sin CSG_DATOS, en desarrollo la raíz es la carpeta ``datos`` del repositorio y los
    temporales siguen en ``<runtime>/data/tmp``, fuera del código."""
    for variable in (*VARIABLES_PROPIAS, 'CSG_DATOS'):
        monkeypatch.delenv(variable, raising=False)
    monkeypatch.setenv('CSG_RUNTIME_HOME', str(tmp_path / 'rt'))
    rp = _rp()
    assert _exige(rp, 'raiz_datos')() == rp._primario(rp.raiz_programa().resolve()) / 'datos'
    assert rp.rutas_runtime().temporales == (tmp_path / 'rt' / 'data' / 'tmp').resolve()
    # CSG_WEB_DATA sigue fijando los espacios, y con ella sola los tipos van dentro, como antes _asistente.
    monkeypatch.setenv('CSG_WEB_DATA', str(tmp_path / 'web'))
    assert rp.raiz_datos_web() == tmp_path / 'web'
    assert rp.ruta_componente('_asistente', 'model_registry') == tmp_path / 'web' / 'modelos' / 'model_registry'


def test_cada_pieza_sale_de_runtime_paths(raiz_limpia):
    """065:RF-28 — la ruta de cada pieza de los datos la resuelve runtime_paths, y los módulos la usan."""
    rp = _rp()
    _exige(rp, 'ruta_componente')
    from convertersmartgrid.adaptadores.digital_twin import buffer
    from convertersmartgrid.aplicacion import conjuntos_aprendizaje
    from convertersmartgrid.aplicacion.asistente import almacen
    from convertersmartgrid.aplicacion.model_registry import RegistroModelo
    from convertersmartgrid.presentacion.web import workspace

    d = raiz_limpia
    esperado = {
        almacen.raiz(): d / 'registros' / 'asistente',
        _exige(almacen, 'ruta')('model_registry'): d / 'modelos' / 'model_registry',
        almacen.ruta('modelos', 'ordenes'): d / 'modelos' / 'asistente' / 'ordenes',
        almacen.ruta('colab', 'traidos'): d / 'modelos' / 'colab' / 'traidos',
        almacen.ruta('aprendizaje'): d / 'datasets' / 'aprendizaje',
        almacen.ruta('dataset'): d / 'datasets' / 'asistente',
        almacen.ruta('maestro_real'): d / 'datasets' / 'maestro_real',
        almacen.ruta('indice'): d / 'rag' / 'indice',
        almacen.ruta('normativa'): d / 'rag' / 'normativa',
        almacen.ruta('redaccion'): d / 'rag' / 'redaccion',
        almacen.ruta('ejemplos.jsonl'): d / 'registros' / 'asistente' / 'ejemplos.jsonl',
        buffer.raiz_buffer(): d / 'bases_de_datos' / 'gemelo',
        _exige(buffer, 'ruta_gemelo')('modelos'): d / 'modelos' / 'gemelo',
        rp.raiz_agente_obras(): d / 'modelos' / 'agente_masac',
        rp.raiz_datos_web(): d / 'espacios',
        _exige(workspace, 'registro_vinculos')(workspace.data_root()): d / 'bases_de_datos' / 'vinculos_pf.json',
        _exige(rp, 'junto_a_espacios')(d / 'espacios', '_trabajos'): d / 'registros' / 'trabajos',
        rp.junto_a_espacios(d / 'espacios', '_vnr_catalog'): d / 'bases_de_datos' / 'vnr_catalogo',
        rp.ruta_componente('corpus_llm'): d / 'rag' / 'corpus_llm',
        rp.ruta_componente('pide_dataset'): d / 'datasets' / 'pide_dataset',
        _exige(conjuntos_aprendizaje, 'carpeta_aprendizaje')(RegistroModelo(almacen.ruta('model_registry'))):
            d / 'datasets' / 'aprendizaje',
    }
    for obtenida, debida in esperado.items():
        assert obtenida == debida


#: 065:RF-28: las composiciones que tenían los módulos y que ahora solo hace runtime_paths.
COMPOSICIONES_PROHIBIDAS = (
    r"raiz\(\)\s*/\s*'(model_registry|aprendizaje|colab|indice|normativa|redaccion|maestro_real|modelos|conocimiento)'",
    r"/\s*'_(trabajos|vnr_catalog|vnr_uploads|vnr_output|mantenimiento|aceptacion|agente_masac|digital_twin|asistente)'",
    r"\.parent\s*/\s*'(aprendizaje|_digital_twin)'",
    r"almacen\.raiz\(\)\.parent",
    r"/\s*REGISTRO_VINCULOS_FILE",
)


def test_nadie_mas_compone_las_rutas_de_los_datos():
    """065:RF-28 — fuera de runtime_paths, ningún módulo ni guion compone las rutas de las piezas de los datos."""
    halladas = []
    for carpeta in (REPO / 'src', REPO / 'tools'):
        for fichero in carpeta.rglob('*.py'):
            if fichero.name == 'runtime_paths.py':
                continue
            for n, linea in enumerate(fichero.read_text(encoding='utf-8').splitlines(), 1):
                codigo = linea.split('#', 1)[0]
                if any(re.search(p, codigo) for p in COMPOSICIONES_PROHIBIDAS):
                    halladas.append(f'{fichero.relative_to(REPO)}:{n}: {linea.strip()}')
    assert not halladas, '\n'.join(halladas)


def test_se_lee_la_disposicion_antigua_mientras_no_haya_nueva(raiz_limpia, tmp_path):
    """065:RF-29 — si existe la disposición de antes y no la nueva, se lee la de antes; al existir la nueva, la nueva."""
    rp = _rp()
    _exige(rp, 'ruta_componente')
    web = tmp_path / 'rt' / 'data' / 'web'
    (web / '_asistente' / 'model_registry').mkdir(parents=True)
    (web / '0123456789abcdef').mkdir()
    (web / '_trabajos').mkdir()
    assert rp.ruta_componente('_asistente', 'model_registry', 'x') == web / '_asistente' / 'model_registry' / 'x'
    assert rp.ruta_componente('_asistente') == web / '_asistente'
    assert rp.raiz_datos_web() == web
    assert rp.junto_a_espacios(rp.raiz_datos_web(), '_trabajos') == web / '_trabajos'
    # Una pieza que no existía nace ya en su tipo.
    assert rp.ruta_componente('_asistente', 'normativa') == raiz_limpia / 'rag' / 'normativa'
    (raiz_limpia / 'modelos' / 'model_registry').mkdir(parents=True)
    (raiz_limpia / 'espacios').mkdir(parents=True)
    assert rp.ruta_componente('_asistente', 'model_registry') == raiz_limpia / 'modelos' / 'model_registry'
    assert rp.raiz_datos_web() == raiz_limpia / 'espacios'


def test_una_raiz_fijada_a_mano_conserva_su_disposicion(raiz_limpia, tmp_path, monkeypatch):
    """065:RF-29 — con la variable del componente o una carpeta dada a mano, todo sigue dentro de ella como antes."""
    from convertersmartgrid.aplicacion.asistente import almacen

    propia = tmp_path / 'otra' / '_asistente'
    monkeypatch.setenv('CSG_ASISTENTE_DATA', str(propia))
    assert _exige(almacen, 'ruta')('model_registry') == propia / 'model_registry'
    monkeypatch.delenv('CSG_ASISTENTE_DATA')
    monkeypatch.setattr(almacen, 'raiz', lambda: propia)
    assert almacen.ruta('aprendizaje', 'plan.json') == propia / 'aprendizaje' / 'plan.json'
    vecina = _exige(_rp(), 'ruta_vecina')
    assert vecina(propia, ('_asistente',), ('_digital_twin',)) == propia.parent / '_digital_twin'
    assert vecina(propia, ('_asistente',), ('espacios',)) == propia.parent
    assert vecina(propia / 'model_registry', ('_asistente', 'model_registry'),
                  ('_asistente', 'aprendizaje')) == propia / 'aprendizaje'


def _arbol_heredado(tmp_path: Path) -> dict[str, Path]:
    """Un checkout simulado con ``output/web`` y una carpeta de datos de la ejecución con su ``data/web``."""
    prog, rt = tmp_path / 'prog', tmp_path / 'rt'
    ficheros = {
        'registro': prog / 'output/web/_asistente/model_registry/transformer/latest.json',
        'traido': prog / 'output/web/_asistente/colab/traidos/c1/modelo.bin',
        'ejemplos': prog / 'output/web/_asistente/ejemplos.jsonl',
        'indice': prog / 'output/web/_asistente/indice/vectores.npy',
        'episodios': prog / 'output/web/_digital_twin/episodios.sqlite3',
        'objeto': prog / 'output/web/_digital_twin/objetos/ab/abcd.json',
        'pinn': prog / 'output/web/_digital_twin/modelos/promovido.json',
        'vinculos_viejos': prog / 'output/web/vinculos_pf.json',
        'pide': prog / 'output/pide_dataset/PIDE1/ejemplos_agente.json',
        'espacio': rt / 'data/web/0123456789abcdef/workspace.json',
        'trabajo': rt / 'data/web/_trabajos/j1.json',
        'vinculos': rt / 'data/web/vinculos_pf.json',
        'masac': rt / 'data/web/_agente_masac/modelo/modelo.json',
        'corpus': rt / 'data/corpus_llm/v7/dataset_manifest.json',
    }
    for nombre, ruta in ficheros.items():
        ruta.parent.mkdir(parents=True, exist_ok=True)
        ruta.write_text(nombre, encoding='utf-8')
    return ficheros


def _entorno_sin_componentes(tmp_path: Path) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if k not in VARIABLES_PROPIAS}
    env.update(CSG_DATOS=str(tmp_path / 'datos'), CSG_RUNTIME_HOME=str(tmp_path / 'rt'),
               PYTHONPATH=str(REPO / 'src'), PYTHONIOENCODING='utf-8')
    return env


def _puerto_libre() -> int:
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


def _herramienta(tmp_path: Path, *args: str) -> subprocess.CompletedProcess:
    assert HERRAMIENTA.is_file(), 'falta tools/migrar_datos_por_tipo.py'
    return subprocess.run([sys.executable, '-B', str(HERRAMIENTA), '--programa', str(tmp_path / 'prog'),
                           '--puerto', str(_puerto_libre()), *args], capture_output=True, text=True,
                          encoding='utf-8', env=_entorno_sin_componentes(tmp_path), timeout=120)


def test_la_herramienta_responde_a_ayuda():
    """065:RF-30 — la herramienta se explica sola, con sus dos modos."""
    assert HERRAMIENTA.is_file(), 'falta tools/migrar_datos_por_tipo.py'
    ayuda = subprocess.run([sys.executable, '-B', str(HERRAMIENTA), '--help'], capture_output=True, text=True,
                           encoding='utf-8', env={**os.environ, 'PYTHONIOENCODING': 'utf-8'})
    assert ayuda.returncode == 0 and '--simular' in ayuda.stdout and '--aplicar' in ayuda.stdout


def test_migracion_simula_mueve_sin_borrar_y_es_idempotente(tmp_path):
    """065:RF-30 — simular no toca nada; aplicar renombra cada pieza a su tipo, conserva colab/traidos, no sobrescribe,
    deja el informe y repetirla no mueve nada más."""
    f = _arbol_heredado(tmp_path)
    d = tmp_path / 'datos'
    simulada = _herramienta(tmp_path, '--simular')
    assert simulada.returncode == 2, simulada.stderr
    informe = json.loads(simulada.stdout)
    # Catorce piezas: trece se moverían y el registro de vínculos de output/web chocaría con el de data/web.
    assert informe['simulacion'] and informe['resumen'] == {'se_moveria': 13, 'conflicto': 1}
    assert all(r.is_file() for r in f.values()) and not d.exists()

    aplicada = _herramienta(tmp_path, '--aplicar')
    # El registro de vínculos de output/web choca con el vigente de data/web: se queda (018:RF-24 lo sigue leyendo).
    assert aplicada.returncode == 2, aplicada.stdout + aplicada.stderr
    informe = json.loads(aplicada.stdout)
    assert informe['colab_traidos'] == {'antes': 1, 'despues': 1}
    destinos = {
        'registro': d / 'modelos/model_registry/transformer/latest.json',
        'traido': d / 'modelos/colab/traidos/c1/modelo.bin',
        'ejemplos': d / 'registros/asistente/ejemplos.jsonl',
        'indice': d / 'rag/indice/vectores.npy',
        'episodios': d / 'bases_de_datos/gemelo/episodios.sqlite3',
        'objeto': d / 'bases_de_datos/gemelo/objetos/ab/abcd.json',
        'pinn': d / 'modelos/gemelo/promovido.json',
        'pide': d / 'datasets/pide_dataset/PIDE1/ejemplos_agente.json',
        'espacio': d / 'espacios/0123456789abcdef/workspace.json',
        'trabajo': d / 'registros/trabajos/j1.json',
        'vinculos': d / 'bases_de_datos/vinculos_pf.json',
        'masac': d / 'modelos/agente_masac/modelo/modelo.json',
        'corpus': d / 'rag/corpus_llm/v7/dataset_manifest.json',
    }
    for nombre, destino in destinos.items():
        assert destino.read_text(encoding='utf-8') == nombre, nombre
        assert not f[nombre].exists(), nombre
    assert f['vinculos_viejos'].read_text(encoding='utf-8') == 'vinculos_viejos'
    assert (d / 'bases_de_datos/vinculos_pf.json').read_text(encoding='utf-8') == 'vinculos'
    conflictos = [m for m in informe['movimientos'] if m['estado'] == 'conflicto']
    assert [Path(m['origen']) for m in conflictos] == [f['vinculos_viejos']]
    assert len(list((d / 'registros' / 'migracion_datos').glob('migracion_*.json'))) == 1

    otra = _herramienta(tmp_path, '--aplicar')
    informe = json.loads(otra.stdout)
    assert 'movido' not in informe['resumen'] and informe['resumen'].get('conflicto') == 1
    # Un resto que reaparece con su destino ocupado no lo pisa.
    f['trabajo'].parent.mkdir(parents=True, exist_ok=True)
    f['trabajo'].write_text('nuevo', encoding='utf-8')
    tercera = _herramienta(tmp_path, '--aplicar')
    assert tercera.returncode == 2
    assert destinos['trabajo'].read_text(encoding='utf-8') == 'trabajo'
    assert f['trabajo'].read_text(encoding='utf-8') == 'nuevo'


def test_al_aplicar_la_raiz_queda_comprimida(tmp_path):
    """065:RF-35 — al aplicar, la raíz de datos queda con la compresión de NTFS (también lo que se escriba después);
    al simular no se toca; fuera de Windows lo dice sin fallar."""
    _arbol_heredado(tmp_path)
    d = tmp_path / 'datos'
    simulada = json.loads(_herramienta(tmp_path, '--simular').stdout)
    assert simulada.get('compresion') is None
    informe = json.loads(_herramienta(tmp_path, '--aplicar').stdout)
    compresion = informe.get('compresion')
    assert isinstance(compresion, dict), 'el informe no dice si comprimió la raíz'
    if os.name != 'nt':
        assert compresion['aplicada'] is False and 'NTFS' in compresion['motivo']
        return
    comprimido = 0x800
    assert compresion['aplicada'] is True, compresion
    assert os.stat(d).st_file_attributes & comprimido
    assert os.stat(d / 'registros/asistente/ejemplos.jsonl').st_file_attributes & comprimido
    nuevo = d / 'espacios' / 'nuevo.json'
    nuevo.write_text('{}' * 4096, encoding='utf-8')
    assert os.stat(nuevo).st_file_attributes & comprimido, 'lo escrito después también se comprime'


def test_la_migracion_reubica_las_rutas_de_los_registros_con_estado(tmp_path):
    """065:RF-36 — lo preparado para Colab y los libros vigilados que apuntaban a una pieza movida pasan a su sitio
    nuevo, siguiendo los informes anteriores; lo que no apunta a nada movido y los manifiestos no se tocan."""
    f = _arbol_heredado(tmp_path)
    d = tmp_path / 'datos'
    viejo = f['espacio'].parent                                     # la carpeta del espacio antes de migrar
    _herramienta(tmp_path, '--aplicar')
    nuevo = d / 'espacios' / viejo.name
    ajena = str(tmp_path / 'otra' / 'carpeta')
    preparados = d / 'modelos' / 'colab' / 'preparados.json'
    preparados.parent.mkdir(parents=True, exist_ok=True)
    preparados.write_text(json.dumps({'interprete_ordenes': {
        'origen': str(viejo / 'runs' / 'r1' / 'para_colab'), 'ejemplos': 3, 'huella': 'abc',
        'historial': {'abc': {'origen': str(viejo / 'runs' / 'r1' / 'para_colab')}, 'def': {'origen': ajena}}}}),
        encoding='utf-8')
    libros = nuevo / 'demanda' / 'libros_nuevos.json'
    libros.parent.mkdir(parents=True, exist_ok=True)
    libros.write_text(json.dumps({'carpeta': str(viejo / 'runs' / 'r1' / 'dataset'), 'nombre': 'mayo'}), encoding='utf-8')
    manifiesto = d / 'modelos' / 'model_registry' / 't' / 'candidates' / 'x' / 'dataset_manifest.json'
    manifiesto.parent.mkdir(parents=True, exist_ok=True)
    manifiesto.write_text(json.dumps({'origen_local': str(viejo / 'runs' / 'r1')}), encoding='utf-8')
    sellado = manifiesto.read_bytes()

    informe = json.loads(_herramienta(tmp_path, '--aplicar').stdout)
    assert sorted(informe['punteros_reubicados']) == sorted([str(preparados), str(libros)])
    p = json.loads(preparados.read_text(encoding='utf-8'))['interprete_ordenes']
    assert Path(p['origen']) == nuevo / 'runs' / 'r1' / 'para_colab'
    assert Path(p['historial']['abc']['origen']) == nuevo / 'runs' / 'r1' / 'para_colab'
    assert p['historial']['def']['origen'] == ajena and p['ejemplos'] == 3
    lib = json.loads(libros.read_text(encoding='utf-8'))
    assert Path(lib['carpeta']) == nuevo / 'runs' / 'r1' / 'dataset' and lib['nombre'] == 'mayo'
    assert manifiesto.read_bytes() == sellado, 'un manifiesto con huella no se reescribe'
    assert json.loads(_herramienta(tmp_path, '--aplicar').stdout)['punteros_reubicados'] == []


def test_con_la_web_en_marcha_no_aplica(tmp_path):
    """065:RF-30 — con algo escuchando en el puerto de la web, aplicar no mueve nada."""
    f = _arbol_heredado(tmp_path)
    assert HERRAMIENTA.is_file(), 'falta tools/migrar_datos_por_tipo.py'
    with socket.socket() as servidor:
        servidor.bind(('127.0.0.1', 0))
        servidor.listen()
        puerto = servidor.getsockname()[1]
        r = subprocess.run([sys.executable, '-B', str(HERRAMIENTA), '--programa', str(tmp_path / 'prog'), '--aplicar',
                            '--puerto', str(puerto)], capture_output=True, text=True, encoding='utf-8',
                           env=_entorno_sin_componentes(tmp_path), timeout=120)
    assert r.returncode == 1 and 'párela' in r.stderr
    assert all(ruta.is_file() for ruta in f.values())


def test_durante_la_suite_la_raiz_de_datos_es_de_la_sesion():
    """065:RF-31 y 106:RF-17 — en la suite, CSG_DATOS es de la sesión aunque el entorno trajera la del usuario."""
    sesion = Path(os.environ['CSG_SUITE_DATOS']).resolve()
    assert Path(os.environ.get('CSG_DATOS') or '/').resolve().is_relative_to(sesion)
    rp = _rp()
    assert _exige(rp, 'raiz_datos')().resolve().is_relative_to(sesion)
    # El dataset del PIDE de output/ del checkout real no se lee: su heredado es la carpeta vacía de la sesión.
    for heredada in _exige(rp, 'raices_heredadas')('pide_dataset', REPO):
        assert heredada.resolve().is_relative_to(sesion)


def test_la_raiz_de_datos_nunca_dentro_del_codigo(monkeypatch):
    """065:RF-32, 065:RF-34 — CSG_DATOS dentro del repositorio se rechaza, salvo su carpeta ``datos``, ignorada por git."""
    rp = _rp()
    for dentro in (REPO / 'src' / 'datos', REPO / 'output' / 'datos', REPO / 'datos' / 'otra'):
        monkeypatch.setenv('CSG_DATOS', str(dentro))
        with pytest.raises(ValueError):
            _exige(rp, 'raiz_datos')(REPO)
    primario = rp._primario(REPO.resolve())
    monkeypatch.setenv('CSG_DATOS', str(primario / 'datos'))
    assert _exige(rp, 'raiz_datos')(REPO) == (primario / 'datos').resolve()


def test_en_desarrollo_la_raiz_es_la_carpeta_datos_del_repositorio(tmp_path, monkeypatch):
    """065:RF-34 — 2026-12-06: la raíz quedaba en ``.convertersmartgrid-runtime/2b84792fb03419aa/data``, fuera de la
    vista del usuario y con el identificador de la instalación en la ruta. En un árbol de desarrollo sin CSG_DATOS es
    ``<repositorio principal>/datos``, la misma desde cualquier worktree, ignorada por git; los temporales siguen fuera."""
    for variable in (*VARIABLES_PROPIAS, 'CSG_DATOS'):
        monkeypatch.delenv(variable, raising=False)
    monkeypatch.setenv('CSG_RUNTIME_HOME', str(tmp_path / 'rt'))
    rp = _rp()
    primario = rp._primario(REPO.resolve())
    raiz = _exige(rp, 'raiz_datos')(REPO)
    assert raiz == primario / 'datos'
    assert _exige(rp, 'ruta_datos')('modelos', 'x', programa=REPO) == primario / 'datos' / 'modelos' / 'x'
    assert not rp.rutas_runtime(REPO).temporales.is_relative_to(primario)
    r = subprocess.run(['git', 'check-ignore', '-q', '--no-index', 'datos/espacios/x/workspace.json'], cwd=REPO)
    assert r.returncode == 0, 'la carpeta datos del repositorio debe estar ignorada por git'


def test_la_migracion_lleva_la_raiz_anterior_a_la_carpeta_datos(tmp_path, monkeypatch):
    """065:RF-34, 065:RF-30 — lo ya migrado a ``<runtime>/data/<tipo>`` pasa a ``<repositorio>/datos/<tipo>`` hijo a hijo;
    de ``tmp`` solo las subidas del VNR, porque el resto son los temporales de la ejecución, que siguen fuera."""
    for variable in (*VARIABLES_PROPIAS, 'CSG_DATOS'):
        monkeypatch.delenv(variable, raising=False)
    monkeypatch.setenv('CSG_RUNTIME_HOME', str(tmp_path / 'rt'))
    checkout = tmp_path / 'repo'
    checkout.mkdir()
    anterior = tmp_path / 'rt' / 'data'
    for relativa in ('modelos/model_registry/latest.json', 'espacios/0123abcd/workspace.json',
                     'tmp/vnr_subidas/a.zip', 'tmp/csg-temporal-1/x.tmp'):
        (anterior / relativa).parent.mkdir(parents=True, exist_ok=True)
        (anterior / relativa).write_text('{}', encoding='utf-8')
    rp = _rp()
    plan = {(m['origen'], m['destino']) for m in rp.plan_de_migracion(checkout) if m['componente'] == 'raiz_anterior'}
    assert plan == {(anterior / 'modelos' / 'model_registry', checkout / 'datos' / 'modelos' / 'model_registry'),
                    (anterior / 'espacios' / '0123abcd', checkout / 'datos' / 'espacios' / '0123abcd'),
                    (anterior / 'tmp' / 'vnr_subidas', checkout / 'datos' / 'tmp' / 'vnr_subidas')}
    # La raíz anterior trae lo vigente: va antes que los restos heredados de ``output/web``, que la primera migración
    # dejó en conflicto (el registro de vínculos viejo), para que estos no le quiten el destino.
    (checkout / 'output' / 'web').mkdir(parents=True)
    (checkout / 'output' / 'web' / 'vinculos_pf.json').write_text('{}', encoding='utf-8')
    (anterior / 'bases_de_datos').mkdir(parents=True, exist_ok=True)
    (anterior / 'bases_de_datos' / 'vinculos_pf.json').write_text('{}', encoding='utf-8')
    orden = [m['componente'] for m in rp.plan_de_migracion(checkout)]
    assert 'raiz_anterior' in orden and len(set(orden)) > 1
    assert orden.index('raiz_anterior') < min(i for i, c in enumerate(orden) if c != 'raiz_anterior')
    assert max(i for i, c in enumerate(orden) if c == 'raiz_anterior') < min(
        i for i, c in enumerate(orden) if c != 'raiz_anterior')


def test_instalado_usa_la_carpeta_de_datos_del_usuario(tmp_path):
    """065:RF-32 — instalado, la raíz de datos cuelga de la carpeta de datos del usuario, nunca de la del programa."""
    programa = tmp_path / 'Programa' / 'convertersmartgrid' / '_programa'
    programa.mkdir(parents=True)
    entorno = {'LOCALAPPDATA': str(tmp_path / 'usuario')}
    raiz = _exige(_rp(), 'raiz_datos')(programa, entorno)
    assert raiz.is_relative_to(tmp_path / 'usuario') and not raiz.is_relative_to(programa.parent)


#: 065:RF-33: los restos locales que nunca entran en git.
RESTOS_LOCALES = ('output/web/x.json', 'data/web/x.json', 'datos/modelos/x.bin', 'models/x.pt', 'modelos/x.pt',
                  'datasets/x.jsonl', 'espacios/0123/workspace.json', 'rag/indice/x.npy', 'registros/x.jsonl',
                  'bases_de_datos/x.json', 'pronosticos/x.json', 'tmp/x', 'episodios.sqlite3', 'algo/base.db')


def test_gitignore_cubre_los_restos_sin_ocultar_versionados():
    """065:RF-33 — .gitignore ignora los datos locales y ninguno de sus patrones de datos tapa un fichero versionado."""
    texto = (REPO / '.gitignore').read_text(encoding='utf-8')
    assert '065:RF-33' in texto, 'falta el bloque de datos locales en .gitignore'
    for resto in RESTOS_LOCALES:
        r = subprocess.run(['git', 'check-ignore', '-q', '--no-index', resto], cwd=REPO)
        assert r.returncode == 0, f'{resto} no está ignorado'
    bloque = texto.split('065:RF-33', 1)[1].split('\n\n', 1)[0]
    patrones = [l.strip() for l in bloque.splitlines()[1:] if l.strip() and not l.startswith('#')]
    for patron in patrones:
        tapados = subprocess.run(['git', 'ls-files', '-ci', '-x', patron], cwd=REPO, capture_output=True, text=True)
        assert not tapados.stdout.strip(), f'{patron} tapa ficheros versionados: {tapados.stdout[:300]}'


def test_la_salida_de_una_ejecucion_se_busca_en_los_espacios_hermanos(tmp_path):
    """065:RF-27, 017:RF-154 — con los vínculos en ``bases_de_datos``, la ejecución convertida en otro espacio se sigue
    encontrando entre los espacios, no junto al registro.

    Auditoría del 2026-12-06 tras la mudanza: la búsqueda recorría el padre del registro compartido, que ya no es la
    carpeta de los espacios, y el plan y el mapa de un proyecto convertido en otro espacio volvían a quedarse sin geografía."""
    from types import SimpleNamespace

    from convertersmartgrid.presentacion.web.services import _salidas_de_la_ejecucion

    espacios = tmp_path / 'datos' / 'espacios'
    run = '20261206T090000-000000000001'
    salida = espacios / 'aaaaaaaaaaaaaaaa' / 'runs' / run / 'salida'
    salida.mkdir(parents=True)
    propio = espacios / 'bbbbbbbbbbbbbbbb'
    propio.mkdir()
    registro = tmp_path / 'datos' / 'bases_de_datos' / 'vinculos_pf.json'
    registro.parent.mkdir(parents=True)
    (registro.parent / 'gemelo').mkdir()
    ws = SimpleNamespace(root=propio, vinculos_compartidos=registro)
    assert _salidas_de_la_ejecucion(ws, {'source_run_id': run}) == [salida]
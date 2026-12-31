"""Spec 102: la puerta de calidad. El 2026-11-08 dos commits entraron en ``main`` con tres pruebas en rojo."""
from __future__ import annotations

import importlib.util
import re
import subprocess
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]


def herramienta():
    spec = importlib.util.spec_from_file_location('puerta_calidad', RAIZ / 'tools' / 'puerta_calidad.py')
    modulo = importlib.util.module_from_spec(spec)
    sys.modules['puerta_calidad'] = modulo
    spec.loader.exec_module(modulo)
    return modulo


PC = herramienta()


def _repo(tmp_path: Path) -> Path:
    (tmp_path / 'tests').mkdir()
    for g in PC.GOBIERNO:
        (tmp_path / g).write_text('def test_x():\n    pass\n', encoding='utf-8')
    (tmp_path / 'tests' / 'test_motor.py').write_text('from convertersmartgrid import motor_red\n', encoding='utf-8')
    (tmp_path / 'tests' / 'test_otro.py').write_text('import json\n# motor_redes no es motor_red\n', encoding='utf-8')
    (tmp_path / 'tests' / 'test_guion.py').write_text("GUION = 'tools/ajuste_cabecera_pf.py'\n", encoding='utf-8')
    return tmp_path


def test_commit_corre_gobierno_y_las_pruebas_de_lo_que_cambia(tmp_path):
    """102:RF-1, 102:RF-2 — las de gobierno, las del commit y las que nombran el módulo o la herramienta."""
    raiz = _repo(tmp_path)
    elegidas = PC.pruebas_del_commit(['src/convertersmartgrid/motor_red.py', 'tools/ajuste_cabecera_pf.py',
                                      'tests/test_otro.py'], raiz)
    assert elegidas[:len(PC.GOBIERNO)] == list(PC.GOBIERNO)
    assert set(elegidas[len(PC.GOBIERNO):]) == {'tests/test_otro.py', 'tests/test_motor.py', 'tests/test_guion.py'}
    assert len(elegidas) == len(set(elegidas))


def test_commit_sin_codigo_corre_solo_gobierno(tmp_path):
    """102:RF-4 — un documento o un fichero del frontend no arrastra pruebas de módulos."""
    raiz = _repo(tmp_path)
    assert PC.pruebas_del_commit(['docs/NOTA.md', 'src/convertersmartgrid/__init__.py'], raiz) == list(PC.GOBIERNO)


def test_las_variables_vienen_del_fichero_local_y_del_entorno(tmp_path):
    """102:RF-6, 102:RF-7 — el entorno vale sobre el fichero; una que falta o sin ruta, se nombra."""
    (tmp_path / 'config').mkdir()
    datos = tmp_path / 'datos'
    datos.mkdir()
    variables = {k: str(datos) for k in PC.VARIABLES}
    (tmp_path / PC.FICHERO_VARIABLES).write_text(
        __import__('json').dumps({'variables': {k: v for k, v in variables.items() if k != 'CSG_RED'}}), encoding='utf-8')
    with pytest.raises(PC.PuertaError, match='CSG_RED'):
        PC.variables_de_la_suite(tmp_path, {})
    assert PC.variables_de_la_suite(tmp_path, {'CSG_RED': str(datos)})['CSG_RED'] == str(datos)
    with pytest.raises(PC.PuertaError, match='CSG_RED=.*no_existe'):
        PC.variables_de_la_suite(tmp_path, {'CSG_RED': str(tmp_path / 'no_existe')})


def test_el_veredicto_nombra_fallidas_y_omitidas_con_su_motivo(tmp_path):
    """102:RF-8, 102:RF-9 — del XML de JUnit, no del texto de pytest."""
    junit = tmp_path / 'junit.xml'
    junit.write_text(
        '<testsuites><testsuite>'
        '<testcase classname="tests.test_a" name="test_bien"/>'
        '<testcase classname="tests.test_a" name="test_mal"><failure message="assert 1 == 2">tb</failure></testcase>'
        '<testcase classname="tests.test_b" name="test_err"><error message="ImportError: x"/></testcase>'
        '<testcase classname="tests.test_c" name="test_sin_datos">'
        '<skipped message="falta CSG_VNR_BAK" type="pytest.skip"/></testcase>'
        '</testsuite></testsuites>', encoding='utf-8')
    juicio = PC.veredicto(junit)
    assert juicio['total'] == 4
    assert [f['prueba'] for f in juicio['fallidas']] == ['tests.test_a::test_mal', 'tests.test_b::test_err']
    assert juicio['omitidas'] == [{'prueba': 'tests.test_c::test_sin_datos', 'motivo': 'falta CSG_VNR_BAK'}]
    with pytest.raises(PC.PuertaError):
        PC.veredicto(tmp_path / 'no_hay.xml')


def _git_repo(tmp_path: Path) -> Path:
    for args in (['init', '-q'], ['config', 'user.email', 'puerta@ejemplo'], ['config', 'user.name', 'puerta']):
        subprocess.run(['git', *args], cwd=tmp_path, check=True)
    (tmp_path / 'a.txt').write_text('a', encoding='utf-8')
    subprocess.run(['git', 'add', 'a.txt'], cwd=tmp_path, check=True)
    subprocess.run(['git', 'commit', '-q', '-m', 'a'], cwd=tmp_path, check=True)
    return tmp_path


def test_el_resultado_se_guarda_por_revision_y_no_se_repite(tmp_path, monkeypatch):
    """102:RF-10, 102:RF-11 — aprobada con el árbol limpio, la misma revisión no vuelve a correr la suite."""
    raiz = _git_repo(tmp_path)
    cabeza = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=raiz, capture_output=True, text=True).stdout.strip()
    corridas = []
    monkeypatch.setattr(PC, '_pytest', lambda *a, **k: corridas.append(a) or {'total': 1, 'fallidas': [], 'omitidas': []})
    monkeypatch.setattr(PC, 'variables_de_la_suite', lambda *_a, **_k: {})
    assert PC.puerta_push([cabeza], raiz) == 0 and len(corridas) == 1
    assert PC.resultado_guardado(cabeza, raiz)['aprobada']
    assert PC.puerta_push([cabeza], raiz) == 0 and len(corridas) == 1
    (raiz / 'a.txt').write_text('cambio', encoding='utf-8')
    assert not PC.arbol_limpio(raiz) and PC.puerta_push([cabeza], raiz) == 1


def test_una_omitida_detiene_la_subida(tmp_path, monkeypatch, capsys):
    """102:RF-5, 102:RF-9 — la regla de la suite: sin ninguna omitida; y no queda como aprobada."""
    raiz = _git_repo(tmp_path)
    cabeza = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=raiz, capture_output=True, text=True).stdout.strip()
    monkeypatch.setattr(PC, '_pytest', lambda *a, **k: {'total': 2, 'fallidas': [],
                                                         'omitidas': [{'prueba': 't::x', 'motivo': 'sin SQL Server'}]})
    monkeypatch.setattr(PC, 'variables_de_la_suite', lambda *_a, **_k: {})
    assert PC.puerta_push([cabeza], raiz) == 1
    assert 'OMITIDA t::x: sin SQL Server' in capsys.readouterr().out
    assert PC.resultado_guardado(cabeza, raiz) is None


def test_sin_variables_la_subida_se_detiene(tmp_path, monkeypatch, capsys):
    """102:RF-7 — sin los datos reales no se sube."""
    raiz = _git_repo(tmp_path)
    cabeza = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=raiz, capture_output=True, text=True).stdout.strip()
    # La suite completa corre con las variables en el entorno (la propia puerta las pone): aquí no deben estar.
    for variable in PC.VARIABLES:
        monkeypatch.delenv(variable, raising=False)
    monkeypatch.setattr(PC, '_pytest', lambda *a, **k: pytest.fail('no debe correr'))
    assert PC.puerta_push([cabeza], raiz) == 1
    assert 'Faltan variables de datos reales' in capsys.readouterr().out


def test_un_fallo_detiene_el_commit(tmp_path, monkeypatch, capsys):
    """102:RF-3 — el commit se detiene y nombra la prueba."""
    raiz = _git_repo(tmp_path)
    (raiz / 'tests').mkdir()
    (raiz / PC.GOBIERNO[0]).write_text('def test_x():\n    pass\n', encoding='utf-8')
    monkeypatch.setattr(PC, '_pytest', lambda *a, **k: {'total': 1, 'omitidas': [],
                                                         'fallidas': [{'prueba': 't::y', 'motivo': 'assert'}]})
    assert PC.puerta_commit(raiz) == 1
    assert 'FALLA t::y' in capsys.readouterr().out


def test_los_ganchos_llaman_a_la_puerta():
    """102:RF-16 — los ganchos de .githooks, que activa --instalar-ganchos (090:RF-11)."""
    commit = (RAIZ / '.githooks' / 'pre-commit').read_text(encoding='utf-8')
    push = (RAIZ / '.githooks' / 'pre-push').read_text(encoding='utf-8')
    assert 'regenerar.sh' in commit and commit.index('regenerar.sh') < commit.index('puerta_calidad.py" --commit')
    assert 'puerta_calidad.py" --push' in push
    assert "'core.hooksPath', '.githooks'" in (RAIZ / 'tools' / 'generar_arquitectura.py').read_text(encoding='utf-8')


def test_github_corre_la_suite_sintetica_y_el_frontend():
    """102:RF-12, 102:RF-13, 102:RF-14 — en Windows con Python 3.12; un paso que falla deja el flujo en rojo."""
    flujo = (RAIZ / '.github' / 'workflows' / 'ci.yml').read_text(encoding='utf-8')
    assert 'windows-latest' in flujo and "python-version: '3.12'" in flujo
    assert 'python tools/puerta_calidad.py --ci' in flujo and 'continue-on-error' not in flujo
    assert 'npm run build' in flujo and 'npm test' in flujo


def test_github_tiene_el_entorno_de_desarrollo_y_solo_omite_la_falta_de_gpu(monkeypatch):
    """102:RF-17 — .venv, extra ml y frontend en el flujo; la omisión es solo SinGPU, y fuera de GitHub nunca."""
    import yaml
    import conftest
    from convertersmartgrid.aplicacion.training_coordinator import SinGPU

    flujo = (RAIZ / '.github' / 'workflows' / 'ci.yml').read_text(encoding='utf-8')
    # El trabajo de la suite, no el de los recorridos: con «dev», donde pyproject declara lo que solo usan las pruebas
    # (el 23-12, sin reportlab, 19 pruebas fallaban solo en GitHub).
    pasos = yaml.safe_load(flujo)['jobs'].values()
    suite = next(j for j in pasos if any('puerta_calidad.py --ci' in str(s.get('run')) for s in j['steps']))
    instala = ' '.join(str(s.get('run')) for s in suite['steps'])
    assert 'python -m venv .venv' in instala and '-e ".[ml,dev]"' in instala and 'npm ci' in instala
    assert '1fd1de97d3e8e48c298f6ccf5ac91cbfc417b42c61262c08d193fd14117e9098' in flujo     # Ipopt de la 048
    assert f"{conftest.VARIABLE_CI_SIN_GPU}: '1'" in flujo
    try:
        raise SinGPU('No hay GPU CUDA')
    except SinGPU as causa:
        try:
            raise RuntimeError('el modelo no entrena') from causa
        except RuntimeError as encadenada:
            assert conftest._por_falta_de_gpu(encadenada)
    assert not conftest._por_falta_de_gpu(RuntimeError('otro fallo'))
    assert not conftest._por_falta_de_gpu(AssertionError('GPU'))
    monkeypatch.delenv(conftest.VARIABLE_CI_SIN_GPU, raising=False)
    assert not conftest._ci_sin_cuda()


def test_los_datos_reales_no_van_a_github():
    """102:RF-15 — el fichero de variables está fuera de git y el flujo no nombra ninguna variable de datos reales."""
    flujo = (RAIZ / '.github' / 'workflows' / 'ci.yml').read_text(encoding='utf-8')
    assert not any(v in flujo for v in PC.VARIABLES)
    salida = subprocess.run(['git', 'check-ignore', str(PC.FICHERO_VARIABLES)], cwd=RAIZ, capture_output=True, text=True)
    assert salida.returncode == 0


def test_una_rama_de_trabajo_sube_sin_suite_y_main_la_exige(monkeypatch, capsys):
    """102:RF-5, 102:RF-18 — la suite completa, solo para lo que llega a main; un borrado de rama no sube nada."""
    sha_a, sha_b, cero = 'a' * 40, 'b' * 40, '0' * 40
    lineas = [f'refs/heads/trabajo/x {sha_a} refs/heads/trabajo/x {cero}',
              f'refs/heads/main {sha_b} refs/heads/main {cero}',
              f'(delete) {cero} refs/heads/vieja {sha_a}']
    assert PC.revisiones_por_destino(lineas) == ([sha_b], ['trabajo/x'])
    corridas = []
    monkeypatch.setattr(PC, 'puerta_push', lambda revs, *a, **k: corridas.append(list(revs)) or 0)
    monkeypatch.setattr(PC.sys, 'stdin', __import__('io').StringIO(lineas[0] + '\n'))
    assert PC.main(['--push']) == 0 and corridas == []
    assert 'rama de trabajo' in capsys.readouterr().out
    monkeypatch.setattr(PC.sys, 'stdin', __import__('io').StringIO('\n'.join(lineas[:2]) + '\n'))
    assert PC.main(['--push']) == 0 and corridas == [[sha_b]]
    flujo = (RAIZ / '.github' / 'workflows' / 'ci.yml').read_text(encoding='utf-8')
    assert "branches: ['**']" in flujo


def test_102_rf19_las_pruebas_no_heredan_las_variables_del_gancho(tmp_path, monkeypatch):
    """102:RF-19 — GIT_INDEX_FILE y las demás GIT_* del gancho no llegan a pytest; el resto del entorno sí."""
    vistos = {}
    monkeypatch.setenv('GIT_INDEX_FILE', str(tmp_path / 'index.lock'))
    monkeypatch.setenv('GIT_DIR', str(tmp_path))

    class Corrida:
        returncode = 0

    def correr(cmd, cwd, env):
        vistos.update(env)
        (tmp_path / 'junit.xml').write_text('<testsuites><testsuite/></testsuites>', encoding='utf-8')
        junit = next(a.split('=', 1)[1] for a in cmd if a.startswith('--junitxml='))
        __import__('shutil').copy(tmp_path / 'junit.xml', junit)
        return Corrida()

    monkeypatch.setattr(PC.subprocess, 'run', correr)
    PC._pytest([], {'CSG_X': '1'}, tmp_path)
    assert not any(k.startswith('GIT_') for k in vistos) and vistos['CSG_X'] == '1' and 'PATH' in vistos


def test_102_rf20_el_entorno_vuelve_como_estaba():
    """102:RF-20 — lo que escribe el lanzador de la web en el entorno no queda para la prueba siguiente."""
    import os

    from conftest import entorno_restituido

    previo = os.environ.get('CSG_WEB_HOST')
    with entorno_restituido():
        os.environ['CSG_WEB_HOST'] = '0.0.0.0'
        os.environ['CSG_PRUEBA_102_RF20'] = '1'
    assert os.environ.get('CSG_WEB_HOST') == previo and 'CSG_PRUEBA_102_RF20' not in os.environ


def test_102_rf20_el_cierre_registrado_no_pasa_a_otra_prueba():
    """102:RF-20 — el lanzador registra el cierre de la web; la prueba siguiente empieza sin él (paso 1 de 2)."""
    from convertersmartgrid.presentacion.web import app as app_mod

    app_mod.al_pedir_cierre(lambda: None)
    assert app_mod._cierre


def test_102_rf20_el_cierre_registrado_no_pasa_a_otra_prueba_2():
    """102:RF-20 — paso 2 de 2: sin el cierre de la prueba anterior."""
    from convertersmartgrid.presentacion.web import app as app_mod

    assert app_mod._cierre == []


def test_102_rf21_la_puerta_corre_los_procedimientos():
    """102:RF-21 — las citas de línea de los procedimientos se comprueban en cada commit."""
    assert 'tests/test_procedimientos.py' in PC.GOBIERNO


def test_102_rf35_las_pruebas_del_arbol_entero_corren_en_cada_commit():
    """102:RF-35 — el 2026-11-25 la CI falló en seis pruebas que ningún commit elige por sus ficheros, porque miran el
    árbol entero: los textos de src/ y tools/ sin citas, el C4 al día con las specs, las fuentes de lo sellado y las
    fugas hacia los conjuntos sellados. Corren siempre, como las de gobierno."""
    for prueba in ('tests/test_textos_sin_requisitos.py', 'tests/test_arquitectura_c4_al_dia.py',
                   'tests/test_preguntas_entregables.py', 'tests/test_asistente_corpus_ampliado.py',
                   'tests/test_training_coordinator.py'):       # 2026-12-31: el turno de GPU de un guion nuevo
        assert prueba in PC.GOBIERNO, prueba


def test_102_rf22_cada_prueba_con_su_guardia_de_gpu(tmp_path):
    """102:RF-22 — la guardia de la prueba no es la de la máquina: un entrenamiento real no tumba la puerta."""
    from convertersmartgrid.aplicacion.training_coordinator import ruta_guardia_gpu

    guardia = ruta_guardia_gpu()
    assert guardia == tmp_path / 'gpu.lock'
    assert guardia != ruta_guardia_gpu({'LOCALAPPDATA': 'C:/Users/x/AppData/Local'})


def test_102_rf23_la_puerta_pasa_todas_las_variables_que_las_pruebas_piden():
    """102:RF-23 — una variable que una prueba nombra al omitirse, o que trae el ejemplo, la pasa la puerta."""
    import json
    import re

    nombradas = set()
    for prueba in (RAIZ / 'tests').rglob('*.py'):
        texto = prueba.read_text(encoding='utf-8')
        # Una omisión puede nombrar la variable por su constante (``f'Defina {VARIABLE_TERMINOS} ...'`` de apoyo.py): la
        # puerta del 23-11 omitió 42 pruebas porque CSG_TERMINOS_PROHIBIDOS no estaba en VARIABLES y esta prueba no la vio.
        constantes = dict(re.findall(r"^([A-Z_][A-Z0-9_]*) *= *'(CSG_[A-Z0-9_]+)'", texto, re.M))
        for linea in texto.splitlines():
            if 'skip' in linea:
                nombradas.update(re.findall(r'\bCSG_[A-Z0-9_]+', linea))
                nombradas.update(constantes[n] for n in re.findall(r'\{([A-Z_][A-Z0-9_]*)\}', linea) if n in constantes)
    assert 'CSG_TERMINOS_PROHIBIDOS' in nombradas   # la que se nombra por su constante
    ejemplo = json.loads((RAIZ / 'config' / 'suite_completa.example.json').read_text(encoding='utf-8'))
    del_ejemplo = set(ejemplo['variables'])
    assert 'CSG_PF_PYTHON_39' in nombradas      # el caso que la motivó
    assert nombradas - set(PC.VARIABLES) == set()
    assert del_ejemplo == set(PC.VARIABLES)


def test_lo_comun_a_todas_las_pruebas_corre_la_suite_entera(tmp_path, monkeypatch):
    """106:RF-13 — un cambio en el conftest o en pyproject.toml corre todas las pruebas; un ayudante, las que lo nombran."""
    from apoyo import cargar_herramienta

    puerta = cargar_herramienta('puerta_calidad.py', 'puerta_comun', tools_en_path=True)
    raiz = Path(__file__).resolve().parents[1]
    # PUERTA-CAPAS: el caso «solo capas» se prueba aparte, en un repositorio propio; aquí no depende del índice vivo
    # (en la puerta, un commit solo de capas está en el índice).
    monkeypatch.setattr(puerta, 'pyproject_cambia_solo_capas', lambda raiz=None: False, raising=False)
    assert puerta.pruebas_del_commit(['tests/conftest.py'], raiz) == ['tests']
    assert puerta.pruebas_del_commit(['pyproject.toml', 'src/convertersmartgrid/dominio/naming.py'], raiz) == ['tests']
    con_fake = puerta.pruebas_del_commit(['tests/fake_pf.py'], raiz)
    propias = [p for p in con_fake if p not in puerta.GOBIERNO]
    assert con_fake != ['tests'] and propias
    assert all('fake_pf' in (raiz / p).read_text(encoding='utf-8') for p in propias)
    # Un repositorio sin tests/ (el de las pruebas de los ganchos de la 090) no pide la suite: 102:RF-16.
    assert puerta.pruebas_del_commit(['pyproject.toml'], tmp_path) == []


def test_el_resultado_guarda_las_mas_lentas_y_avisa_de_las_del_umbral(tmp_path, capsys):
    """106:RF-15 — el junit da los tiempos; el resultado guarda las 30 más lentas y avisa, sin fallar, de las que pasan
    del umbral de faulthandler_timeout, que es el mismo de pyproject.toml."""
    import tomllib

    casos = ''.join(f'<testcase classname="tests.test_t" name="p{i}" time="{i}"/>' for i in range(40))
    casos += '<testcase classname="tests.test_t" name="colgada" time="2000.5"/>'
    junit = tmp_path / 'junit.xml'
    junit.write_text(f'<testsuites><testsuite>{casos}</testsuite></testsuites>', encoding='utf-8')
    juicio = PC.veredicto(junit)
    assert len(juicio['lentas']) == PC.LENTAS_GUARDADAS == 30
    assert juicio['lentas'][0] == {'prueba': 'tests.test_t::colgada', 'segundos': 2000.5}
    assert juicio['lentas'][1]['prueba'] == 'tests.test_t::p39'
    assert juicio['mas_de_umbral'] == [juicio['lentas'][0]]
    assert PC._informar(juicio, omitidas_cuentan=True) is True
    assert 'LENTA tests.test_t::colgada' in capsys.readouterr().out
    ini = tomllib.loads((Path(__file__).resolve().parents[1] / 'pyproject.toml').read_text(encoding='utf-8'))
    assert ini['tool']['pytest']['ini_options']['faulthandler_timeout'] == PC.UMBRAL_PRUEBA_LENTA_S



def test_106_rf13_un_fichero_que_no_es_codigo_elige_las_pruebas_que_lo_nombran(tmp_path):
    """106:RF-13 — un cambio en un fichero que no es un módulo de Python (el .iss del instalador, un .json de
    configuración…) elige las pruebas que lo nombran. 2026-11-13: un commit cambió el .iss del instalador y su puerta no
    eligió test_instalador_qa, que lo lee; la regresión entró y la rama quedó en rojo."""
    raiz = _repo(tmp_path)
    (raiz / 'instalador').mkdir()
    (raiz / 'instalador' / 'Programa.iss').write_text('#define X "1"\n', encoding='utf-8')
    (raiz / 'tests' / 'test_instalador.py').write_text("ISS = RAIZ / 'instalador' / 'Programa.iss'\n", encoding='utf-8')
    elegidas = PC.pruebas_del_commit(['instalador/Programa.iss'], raiz)
    assert 'tests/test_instalador.py' in elegidas
    assert 'tests/test_otro.py' not in elegidas


def test_106_rf16_un_codigo_de_error_sin_pruebas_fallidas_no_aprueba(tmp_path, monkeypatch):
    """106:RF-16 — pytest con el código 1 y un junit sin ninguna fallida (la sesión falló por algo que no es una prueba,
    como una línea de pruebas en un registro real de la web) no se da por bueno: antes la puerta solo miraba los códigos
    distintos de 0 y 1, y con 1 decía «0 fallidas» y aprobaba."""

    class Corrida:
        returncode = 1

    def correr(cmd, cwd, env):
        junit = next(a.split('=', 1)[1] for a in cmd if a.startswith('--junitxml='))
        Path(junit).write_text('<testsuites><testsuite tests="3" failures="0" errors="0" skipped="0">'
                               '<testcase classname="t" name="a"/><testcase classname="t" name="b"/>'
                               '<testcase classname="t" name="c"/></testsuite></testsuites>', encoding='utf-8')
        return Corrida()

    monkeypatch.setattr(PC.subprocess, 'run', correr)
    juicio = PC._pytest([], {}, tmp_path)
    assert juicio['fallidas'], juicio
    assert 'código 1' in juicio['fallidas'][0]['motivo'] and 'una prueba que escribió en un registro real' in juicio['fallidas'][0]['motivo']


_PYPROJECT = """[project]
name = "x"
dependencies = ["a>=1"]

[tool.pytest.ini_options]
filterwarnings = ["error"]

[tool.convertersmartgrid.capas]
reglas = "r"

[tool.convertersmartgrid.capas.modulos]
"x.uno" = "dominio"
"""


def _repo_git_capas(tmp_path: Path, cambio: str | None) -> Path:
    """Un repositorio con pyproject.toml en HEAD y, en el índice, el pyproject cambiado con ``cambio`` (texto añadido o
    sustitución «viejo=>nuevo»), más las pruebas de gobierno y las estructurales de capas como ficheros vacíos."""
    raiz = _repo(tmp_path)
    for e in getattr(PC, 'ESTRUCTURALES_DE_CAPAS', ()):  # en el rojo aún no existe: falla la aserción, no un AttributeError
        (raiz / e).write_text('def test_x():\n    pass\n', encoding='utf-8')
    (raiz / 'pyproject.toml').write_text(_PYPROJECT, encoding='utf-8', newline='\n')
    git = ['git', '-c', 'user.name=prueba', '-c', 'user.email=prueba@ejemplo.invalid', '-c', 'commit.gpgsign=false']
    subprocess.run(['git', 'init', '-q'], cwd=raiz, check=True)
    subprocess.run(git + ['add', '-A'], cwd=raiz, check=True)
    subprocess.run(git + ['commit', '-q', '-m', 'base'], cwd=raiz, check=True)
    if cambio is not None:
        texto = _PYPROJECT
        for parte in cambio.split('||'):
            viejo, _, nuevo = parte.partition('=>')
            texto = texto.replace(viejo, nuevo) if nuevo else texto + viejo
        (raiz / 'pyproject.toml').write_text(texto, encoding='utf-8', newline='\n')
        subprocess.run(git + ['add', 'pyproject.toml'], cwd=raiz, check=True)
    return raiz


def test_puerta_capas_solo_capas_no_corre_la_suite_entera(tmp_path):
    """102:RF-1 (PUERTA-CAPAS) — registrar un módulo en [tool.convertersmartgrid.capas.modulos] y nada más en pyproject
    no corre la suite entera: corre las de gobierno y las estructurales de la pre-puerta."""
    raiz = _repo_git_capas(tmp_path, '"x.dos" = "aplicacion"\n')
    elegidas = PC.pruebas_del_commit(['pyproject.toml'], raiz)
    assert elegidas != ['tests'], elegidas
    assert set(PC.GOBIERNO) <= set(elegidas) and set(PC.ESTRUCTURALES_DE_CAPAS) <= set(elegidas), elegidas
    assert 'tests/test_capas.py' in elegidas and 'tests/test_interactive_architecture.py' in elegidas


@pytest.mark.parametrize('cambio', [
    'filterwarnings = ["error"]=>filterwarnings = ["error", "ignore::DeprecationWarning"]',
    'dependencies = ["a>=1"]=>dependencies = ["a>=1", "b>=2"]',
    'dependencies = ["a>=1"]=>dependencies = ["a>=2"]||"x.uno" = "dominio"=>"x.uno" = "aplicacion"',
], ids=['filterwarnings', 'dependencias', 'mixto'])
def test_puerta_capas_otro_cambio_de_pyproject_corre_la_suite_entera(tmp_path, cambio):
    """102:RF-1, 106:RF-13 (PUERTA-CAPAS) — un cambio de pyproject fuera de las capas (los avisos, las dependencias) o
    mixto (capas y otra cosa) sigue corriendo la suite entera."""
    raiz = _repo_git_capas(tmp_path, cambio)
    assert PC.pruebas_del_commit(['pyproject.toml'], raiz) == ['tests']


def test_puerta_capas_con_el_conftest_o_sin_cambio_corre_la_suite_entera(tmp_path):
    """106:RF-13 (PUERTA-CAPAS) — con el conftest en el commit, aunque pyproject solo cambie las capas, la suite entera;
    y un pyproject sin cambios reales en el índice (o ilegible) no se toma por «solo capas»."""
    raiz = _repo_git_capas(tmp_path, '"x.dos" = "aplicacion"\n')
    assert PC.pruebas_del_commit(['tests/conftest.py', 'pyproject.toml'], raiz) == ['tests']
    (tmp_path / 'b').mkdir()
    sin_cambio = _repo_git_capas(tmp_path / 'b', None)
    assert PC.pruebas_del_commit(['pyproject.toml'], sin_cambio) == ['tests']


def test_102_rf24_github_corre_el_lint_del_frontend():
    """102:RF-24 — GitHub Actions pasa también las fronteras del frontend (``npm run lint``), no solo el build y las
    pruebas (H13, auditoría del 2026-11-14: 102:RF-13 solo pedía esos dos)."""
    flujo = (RAIZ / '.github' / 'workflows' / 'ci.yml').read_text(encoding='utf-8')
    assert 'npm run lint' in flujo


@pytest.mark.parametrize('ficheros,toca', [(['frontend/src/app/App.tsx'], True), (['frontend/package.json'], True),
                                           (['src/convertersmartgrid/dominio/model.py', 'tests/test_x.py'], False), ([], False)])
def test_102_rf24_el_commit_que_toca_el_frontend_pasa_sus_fronteras(ficheros, toca):
    """102:RF-24 — la puerta del commit ejecuta el lint de fronteras solo si el commit cambia algo de ``frontend/``."""
    assert PC.toca_el_frontend(ficheros) is toca


def test_102_rf24_lint_que_falla_detiene_el_commit(tmp_path, monkeypatch):
    """102:RF-24 — un lint de fronteras en rojo, o sin node, detiene el commit con su motivo; en verde, sigue."""
    (tmp_path / 'frontend' / 'scripts').mkdir(parents=True)
    llamadas = []

    def falso(argumentos, **kw):
        llamadas.append((argumentos, kw.get('cwd')))
        return subprocess.CompletedProcess(argumentos, codigo, stdout='', stderr='frontera rota: features/a → features/b')

    monkeypatch.setattr(PC.subprocess, 'run', falso)
    codigo = 1
    ok, motivo = PC.lint_del_frontend(tmp_path)
    assert not ok and 'frontera rota' in motivo
    assert llamadas[-1][0][-1].endswith('fronteras.mjs') and str(llamadas[-1][1]).endswith('frontend')
    codigo = 0
    assert PC.lint_del_frontend(tmp_path) == (True, '')

    def sin_node(argumentos, **kw):
        raise FileNotFoundError('node')

    monkeypatch.setattr(PC.subprocess, 'run', sin_node)
    ok, motivo = PC.lint_del_frontend(tmp_path)
    assert not ok and 'node' in motivo


def test_102_rf24_sin_dependencias_del_frontend_lo_dice(tmp_path, monkeypatch):
    """102:RF-24 — en un worktree sin ``node_modules`` el lint no se da por bueno y dice que falta ``npm ci``."""
    (tmp_path / 'frontend').mkdir()

    def sin_paquetes(argumentos, **kw):
        return subprocess.CompletedProcess(argumentos, 1, stdout='', stderr="Error [ERR_MODULE_NOT_FOUND]: Cannot find package 'typescript'")

    monkeypatch.setattr(PC.subprocess, 'run', sin_paquetes)
    ok, motivo = PC.lint_del_frontend(tmp_path)
    assert not ok and 'npm ci' in motivo


# Ampliación de CI de H13 (hallazgos H-CI1 a H-CI5 del auditor 3e y del integrador 50, 2026-11-14).
def _flujo_ci() -> dict:
    import yaml

    return yaml.safe_load((RAIZ / '.github' / 'workflows' / 'ci.yml').read_text(encoding='utf-8'))


def _pasos_que_usan(flujo: dict, accion: str) -> list[tuple[str, dict]]:
    return [(trabajo, paso) for trabajo, cuerpo in flujo['jobs'].items() for paso in cuerpo['steps']
            if str(paso.get('uses', '')).split('@')[0] == accion]


def test_102_rf25_cada_accion_va_fijada_por_su_sha_con_la_etiqueta_al_lado():
    """102:RF-25 — cada ``uses:`` lleva el SHA completo del commit (40 hex) y la etiqueta en un comentario; ninguna
    acción queda en una etiqueta movible como ``@v4``."""
    import re

    texto = (RAIZ / '.github' / 'workflows' / 'ci.yml').read_text(encoding='utf-8')
    usos = [linea.strip() for linea in texto.splitlines() if re.match(r'\s*-?\s*uses:', linea)]
    assert usos, 'el flujo no usa ninguna acción'
    fijada = re.compile(r'^-?\s*uses: [\w.-]+/[\w.-]+@[0-9a-f]{40} # v\d+\.\d+\.\d+$')
    sueltas = [u for u in usos if not fijada.match(u)]
    assert not sueltas, f'102:RF-25: acciones sin fijar por SHA con su etiqueta: {sueltas}'
    flujo = _flujo_ci()
    # 102:RF-31: el trabajo «e2e» trae su checkout, su Python y su Node, como el del backend.
    assert len(_pasos_que_usan(flujo, 'actions/checkout')) == 3
    assert len(_pasos_que_usan(flujo, 'actions/setup-python')) == 2
    assert len(_pasos_que_usan(flujo, 'actions/setup-node')) == 3
    assert len(_pasos_que_usan(flujo, 'actions/upload-artifact')) == 2   # 102:RF-32


def test_102_rf26_el_flujo_solo_lee_el_repositorio():
    """102:RF-26 — el flujo declara en lo más alto ``permissions: contents: read`` y ningún trabajo pide más."""
    flujo = _flujo_ci()
    assert flujo.get('permissions') == {'contents': 'read'}
    assert all('permissions' not in cuerpo for cuerpo in flujo['jobs'].values())


def test_102_rf27_los_checkout_no_guardan_credenciales():
    """102:RF-27 — los dos ``actions/checkout`` llevan ``persist-credentials: false``; el del backend conserva
    ``fetch-depth: 0`` (la puerta compara con la historia)."""
    pasos = dict(_pasos_que_usan(_flujo_ci(), 'actions/checkout'))
    assert set(pasos) == {'backend', 'frontend', 'e2e'}
    assert all(paso.get('with', {}).get('persist-credentials') is False for paso in pasos.values())
    assert pasos['backend']['with'].get('fetch-depth') == 0


def test_102_rf28_el_backend_pasa_ruff_con_los_errores_de_sintaxis_y_nombres():
    """102:RF-28 — el trabajo del backend corre ``ruff check --select E9,F63,F7,F82 .`` con el ``.venv`` del flujo,
    después de instalar las dependencias y antes de la suite; ruff viene de ``requirements.txt``."""
    pasos = _flujo_ci()['jobs']['backend']['steps']
    ordenes = [str(paso.get('run', '')) for paso in pasos]
    con_ruff = [i for i, orden in enumerate(ordenes) if 'ruff check --select E9,F63,F7,F82 .' in orden]
    assert len(con_ruff) == 1, ordenes
    assert r'.venv\Scripts\python -m ruff check' in ordenes[con_ruff[0]]
    dependencias = next(i for i, orden in enumerate(ordenes) if 'pip install -r requirements.txt' in orden)
    suite = next(i for i, orden in enumerate(ordenes) if 'puerta_calidad.py --ci' in orden)
    assert dependencias < con_ruff[0] < suite
    assert 'continue-on-error' not in pasos[con_ruff[0]]
    assert any(linea.strip().lower().startswith('ruff')
               for linea in (RAIZ / 'requirements.txt').read_text(encoding='utf-8').splitlines())
    assert 'frontend' not in ordenes[con_ruff[0]]       # solo el backend: el frontend no tiene Python


def test_102_rf29_una_peticion_de_fusion_no_corre_dos_veces():
    """102:RF-29 — la subida a la rama y la petición de fusión de esa rama comparten grupo de concurrencia
    (``head_ref`` en el PR, ``ref_name`` en la subida), y la corrida nueva cancela la que sigue en marcha."""
    flujo = _flujo_ci()
    disparadores = flujo.get('on', flujo.get(True))       # YAML 1.1 lee «on» como True
    assert disparadores['push']['branches'] == ['**']
    assert disparadores['pull_request']['branches'] == ['main']
    concurrencia = flujo['concurrency']
    assert concurrencia['group'] == 'ci-${{ github.head_ref || github.ref_name }}'
    # Aclaración de 102:RF-29 (auditor 3e): en main no se cancela; cada commit de main conserva su corrida entera
    # como evidencia de la etiqueta.
    assert concurrencia['cancel-in-progress'] == "${{ github.ref != 'refs/heads/main' }}"


def _junit_mcp(tmp_path: Path, casos: dict[str, str]) -> Path:
    """Un JUnit con las pruebas del servidor MCP real en el estado de cada una: «bien», «omitida» o «falla»."""
    cuerpo = {'bien': '', 'omitida': '<skipped message="sin CSG_MCP_PYTHON" type="pytest.skip"/>',
              'falla': '<failure message="assert">tb</failure>'}
    filas = ''.join(f'<testcase classname="tests.test_mcp_conversor" name="{n}">{cuerpo[e]}</testcase>'
                    for n, e in casos.items())
    junit = tmp_path / 'junit.xml'
    junit.write_text(f'<testsuites><testsuite>{filas}</testsuite></testsuites>', encoding='utf-8')
    return junit


@pytest.mark.parametrize('casos, sin_correr', [
    ({'test_servidor_real_por_stdio': 'omitida', 'test_servidor_real_y_sus_datos_locales[opciones0-False]': 'bien',
      'test_servidor_real_y_sus_datos_locales[opciones1-True]': 'bien'}, ['test_servidor_real_por_stdio']),
    ({'test_ayuda_sin_el_paquete': 'bien'}, ['test_servidor_real_por_stdio', 'test_servidor_real_y_sus_datos_locales']),
    ({'test_servidor_real_por_stdio': 'bien', 'test_servidor_real_y_sus_datos_locales[opciones0-False]': 'bien',
      'test_servidor_real_y_sus_datos_locales[opciones1-True]': 'falla'}, ['test_servidor_real_y_sus_datos_locales']),
    ({'test_servidor_real_por_stdio': 'bien', 'test_servidor_real_y_sus_datos_locales[opciones0-False]': 'bien',
      'test_servidor_real_y_sus_datos_locales[opciones1-True]': 'bien'}, []),
])
def test_077_rf76_la_puerta_no_aprueba_sin_el_servidor_mcp_real(tmp_path, capsys, casos, sin_correr):
    """077:RF-76 — omitida, sin elegir o fallida, la prueba del servidor MCP real queda «sin correr», y eso detiene la
    puerta aunque no cuenten las omitidas: la suite de main, que precede a la etiqueta, no se da por buena sin ella."""
    juicio = PC.veredicto(_junit_mcp(tmp_path, casos), PC.MCP_REAL)
    assert juicio['exigidas_sin_correr'] == [f'tests.test_mcp_conversor::{n}' for n in sin_correr]
    assert PC._informar(juicio, omitidas_cuentan=False) is not sin_correr
    if sin_correr:
        assert 'la puerta la exige corrida y aprobada' in capsys.readouterr().out
    assert PC.veredicto(_junit_mcp(tmp_path, casos))['exigidas_sin_correr'] == []


def test_077_rf76_la_subida_a_main_exige_el_servidor_mcp_real(tmp_path, monkeypatch):
    """077:RF-76 — la suite completa pide las pruebas del servidor real y, sin ellas, ni aprueba ni queda guardada."""
    raiz = _git_repo(tmp_path)
    cabeza = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=raiz, capture_output=True, text=True).stdout.strip()
    pedidas = []
    monkeypatch.setattr(PC, '_pytest', lambda *a, **k: pedidas.append(k.get('exigidas')) or {
        'total': 5, 'fallidas': [], 'omitidas': [], 'exigidas_sin_correr': [PC.MCP_REAL[0]]})
    monkeypatch.setattr(PC, 'variables_de_la_suite', lambda *_a, **_k: {})
    assert PC.puerta_push([cabeza], raiz) == 1
    assert pedidas == [PC.MCP_REAL] and PC.resultado_guardado(cabeza, raiz) is None


def test_077_rf76_un_commit_del_mcp_corre_su_prueba_real_con_su_interprete(tmp_path):
    """077:RF-76 — un commit que cambia el servidor MCP pasa su intérprete a pytest y exige la prueba real; sin
    intérprete, se detiene y dice cuál poner. Un commit que no lo toca sigue como antes."""
    assert PC.exigencias_mcp(['src/convertersmartgrid/motor_red.py'], tmp_path, {}) == ({}, ())
    for fichero in PC.DEL_MCP:
        with pytest.raises(PC.PuertaError, match='falta su intérprete: ponga CSG_MCP_PYTHON'):
            PC.exigencias_mcp([fichero], tmp_path, {})
    python = tmp_path / 'python_mcp.exe'
    python.write_bytes(b'')
    esperado = ({'CSG_MCP_PYTHON': str(python)}, PC.MCP_REAL)
    assert PC.exigencias_mcp(['tools/mcp_conversor.py'], tmp_path, {'CSG_MCP_PYTHON': str(python)}) == esperado
    with pytest.raises(PC.PuertaError, match='no existe'):
        PC.exigencias_mcp(['tools/mcp_conversor.py'], tmp_path, {'CSG_MCP_PYTHON': str(tmp_path / 'no_hay.exe')})
    (tmp_path / 'config').mkdir()
    (tmp_path / PC.FICHERO_VARIABLES).write_text(
        '{"variables": {"CSG_MCP_PYTHON": "%s"}}' % python.as_posix(), encoding='utf-8')
    assert PC.exigencias_mcp(['requirements-mcp.txt'], tmp_path, {}) == ({'CSG_MCP_PYTHON': python.as_posix()}, PC.MCP_REAL)
    (tmp_path / PC.FICHERO_VARIABLES).unlink()
    propio = tmp_path / '.venv_mcp' / 'Scripts' / 'python.exe'
    propio.parent.mkdir(parents=True)
    propio.write_bytes(b'')
    assert PC.exigencias_mcp(['tests/test_mcp_conversor.py'], tmp_path, {}) == ({'CSG_MCP_PYTHON': str(propio)}, PC.MCP_REAL)



# ----------------------------------------------------------------- PUERTA-ESPECULATIVA (102:RF-11, aclaración del 15-11)

_RUN_REAL = subprocess.run
_CASOS_VERDES = ''.join(f'<testcase classname="tests.test_a" name="test_{i}" time="0.1"/>' for i in range(3))
#: La subida exige además las pruebas reales del MCP (077:RF-76, H10H13): una suite real las trae aprobadas.
_CASOS_SUBIDA = _CASOS_VERDES + ''.join(
    f'<testcase classname="{c}" name="{n}" time="0.1"/>' for c, n in (x.split('::') for x in PC.MCP_REAL))


def _pytest_falso(monkeypatch, corridas: list, casos: str = _CASOS_VERDES, durante=None):
    """Sustituye SOLO el pytest que lanza la puerta: deja un junit con ``casos`` y sale con 0; git sigue siendo real."""
    def correr(cmd, *args, **kwargs):
        if len(cmd) > 2 and list(cmd[1:3]) == ['-m', 'pytest']:
            corridas.append(list(cmd))
            junit = next(a.split('=', 1)[1] for a in cmd if a.startswith('--junitxml='))
            Path(junit).write_text(f'<testsuites><testsuite>{casos}</testsuite></testsuites>', encoding='utf-8')
            if durante is not None:
                durante()
            return subprocess.CompletedProcess(cmd, 0)
        return _RUN_REAL(cmd, *args, **kwargs)

    monkeypatch.setattr(PC.subprocess, 'run', correr)


def _git_t(raiz: Path, *args: str) -> str:
    return _RUN_REAL(['git', *args], cwd=raiz, capture_output=True, text=True, check=True).stdout.strip()


def _arbol_para_la_puerta(tmp_path: Path, monkeypatch) -> Path:
    """Un repositorio con las pruebas de gobierno, el lock de dependencias y un cambio del conftest preparado (la puerta
    del commit corre entonces la suite entera, 106:RF-13), con las variables de datos reales en el entorno, como las
    exportan los guiones del integrador."""
    raiz = tmp_path / 'repo'
    raiz.mkdir()
    _git_repo(raiz)
    (raiz / 'tests').mkdir()
    for g in PC.GOBIERNO:
        (raiz / g).write_text('def test_x():\n    pass\n', encoding='utf-8')
    (raiz / 'tests' / 'conftest.py').write_text('\n', encoding='utf-8')
    (raiz / 'requirements-nucleo.lock').write_text('paquete==1.0\n', encoding='utf-8')
    _git_t(raiz, 'add', '-A')
    _git_t(raiz, 'commit', '-q', '-m', 'base')
    # 102:RF-11 v2: el veredicto de árbol solo se reutiliza en la rama de trabajo.
    _git_t(raiz, 'branch', '-M', 'trabajo/puerta-por-ramas')
    (raiz / 'tests' / 'conftest.py').write_text('# cambio común a toda la suite\n', encoding='utf-8')
    _git_t(raiz, 'add', 'tests/conftest.py')
    datos = tmp_path / 'datos'
    datos.mkdir()
    variables = {k: str(datos) for k in PC.VARIABLES}
    for k, v in variables.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setattr(PC, 'variables_de_la_suite', lambda *_a, **_k: dict(variables))
    # PUERTA-XDIST (la tarjeta siguiente): aquí, una sola sesión de pytest, la de hoy.
    monkeypatch.setattr(PC, 'procesos_de_la_suite', lambda *_a, **_k: (1, 'una sola sesión (prueba)'), raising=False)
    return raiz


#: Lo que traen PUERTA-ESPECULATIVA y PUERTA-XDIST. Sus pruebas lo exigen primero: sin ello caen por aserción, no por
#: AttributeError (rojo VALIDO, lección B1 del 2026-11-16).
LO_NUEVO_DE_LA_PUERTA = ('veredicto_de_arbol', 'puerta_arbol', 'arbol_del_indice', 'ruta_veredicto_de_arbol',
                         'indice_igual_al_disco', 'procesos_de_la_suite', 'PROCESOS_MAXIMOS', 'VARIABLE_PROCESOS',
                         'GIB_POR_PROCESO', 'MEDIDA_T20', 'RESERVA_GIB', 'SELECCION_A_SOLAS', 'RAMAS_CON_VEREDICTO_DE_ARBOL',
                         'HORAS_VEREDICTO_ARBOL')


def _exige_lo_nuevo() -> None:
    faltan = [n for n in LO_NUEVO_DE_LA_PUERTA if not hasattr(PC, n)]
    assert not faltan, f'falta en tools/puerta_calidad.py: {faltan}'


def test_102_rf11_un_commit_con_el_arbol_ya_aprobado_no_repite_la_suite(tmp_path, monkeypatch, capsys):
    """102:RF-11 (aclaración, PUERTA-ESPECULATIVA) — la suite entera ya pasada fuera de wt_integra sobre el MISMO árbol
    (write-tree), con las mismas variables y la misma puerta, sin fallidas ni omitidas, deja su veredicto; el gancho del
    commit con ese índice no la repite, lo cita y da la línea de siempre. Hasta el 15-11 la repetía: ~80 min por puerta."""
    _exige_lo_nuevo()
    raiz = _arbol_para_la_puerta(tmp_path, monkeypatch)
    corridas: list = []
    _pytest_falso(monkeypatch, corridas)
    getattr(PC, 'puerta_arbol', lambda _raiz: None)(raiz)
    antes = len(corridas)
    capsys.readouterr()
    assert PC.puerta_commit(raiz) == 0
    salida = capsys.readouterr().out
    assert len(corridas) == antes, f'el gancho repitió la suite sobre el mismo árbol ({len(corridas) - antes} corrida)'
    arbol = _git_t(raiz, 'write-tree')
    assert f'arbol_{arbol}.json' in salida and 'no se repite' in salida, salida
    assert re.search(r'^Puerta de calidad: 3 pruebas, 0 fallidas, 0 omitidas\.$', salida, re.M), salida


@pytest.mark.parametrize('rama', ['main', 'otra/rama', 'sin_rama'], ids=['main', 'otra_rama', 'sin_rama'])
def test_102_rf11_fuera_de_la_rama_de_trabajo_el_gancho_no_reutiliza_el_veredicto(tmp_path, monkeypatch, capsys, rama):
    """102:RF-11 v2 (PUERTA-ESPECULATIVA, condición de 0d) — «main exige la completa»: el veredicto de árbol vale solo en
    la rama de trabajo (y en la del integrador que se funde en ella); en main, en otra rama o sin rama, el gancho corre
    la suite aunque el veredicto sea válido. Hasta la v2 lo reutilizaba en cualquier rama."""
    _exige_lo_nuevo()
    raiz = _arbol_para_la_puerta(tmp_path, monkeypatch)
    corridas: list = []
    _pytest_falso(monkeypatch, corridas)
    getattr(PC, 'puerta_arbol', lambda _raiz: None)(raiz)
    antes = len(corridas)
    if rama == 'sin_rama':
        _git_t(raiz, 'update-ref', '--no-deref', 'HEAD', _git_t(raiz, 'rev-parse', 'HEAD'))   # HEAD separado, sin checkout
    else:
        _git_t(raiz, 'branch', '-M', rama)
    capsys.readouterr()
    assert PC.puerta_commit(raiz) == 0
    assert len(corridas) == antes + 1, f'en «{rama}» el gancho reutilizó el veredicto del árbol y no corrió la suite'
    assert corridas[-1][-1] == 'tests', corridas[-1]


def test_102_rf11_el_pre_push_a_main_corre_siempre_la_suite_fresca(tmp_path, monkeypatch, capsys):
    """102:RF-5, 102:RF-11 v2 (PUERTA-ESPECULATIVA) — con un veredicto de árbol válido del mismo árbol que HEAD, la subida
    a main corre la suite entera de nuevo: allí nunca se reutiliza un veredicto de árbol."""
    _exige_lo_nuevo()
    raiz = _arbol_para_la_puerta(tmp_path, monkeypatch)
    corridas: list = []
    _pytest_falso(monkeypatch, corridas, _CASOS_SUBIDA)
    _git_t(raiz, 'commit', '-q', '-m', 'el conftest')
    assert PC.puerta_arbol(raiz) == 0 and len(corridas) == 1
    cabeza = _git_t(raiz, 'rev-parse', 'HEAD')
    assert PC.veredicto_de_arbol(_git_t(raiz, 'rev-parse', 'HEAD^{tree}'), raiz, dict(PC.os.environ))[0]
    linea = f'refs/heads/main {cabeza} refs/heads/main {"0" * 40}'
    assert PC.revisiones_por_destino([linea]) == ([cabeza], [])
    assert PC.puerta_push([cabeza], raiz) == 0
    assert len(corridas) == 2, 'el pre-push a main no corrió la suite fresca'
    assert 'main exige la suite completa' in capsys.readouterr().out


def _alterar(raiz: Path, campo: str, monkeypatch) -> None:
    """Cambia UNA cosa del veredicto o de lo que el gancho compara con él."""
    import json
    from datetime import datetime, timedelta

    carpeta = PC._carpeta_resultados(raiz)
    ruta = carpeta / f"arbol_{_git_t(raiz, 'write-tree')}.json"
    datos = json.loads(ruta.read_text(encoding='utf-8'))
    if campo == 'arbol':
        (raiz / 'tests' / 'conftest.py').write_text('# otro cambio\n', encoding='utf-8')
        _git_t(raiz, 'add', 'tests/conftest.py')
        return
    if campo == 'variables':
        otra = raiz.parent / 'otros_datos'
        otra.mkdir()
        monkeypatch.setenv('CSG_RED', str(otra))
        return
    if campo == 'junit':
        junit = carpeta / datos['junits'][0]['fichero']
        junit.write_text(junit.read_text(encoding='utf-8') + ' ', encoding='utf-8')
        return
    ahora = datetime.now().astimezone()
    cambios = {
        'formato': lambda d: d.update(formato=99),
        'puerta': lambda d: d.update(puerta='0' * 64),
        'lock': lambda d: d['entorno'].update(lock='0' * 64),
        'python': lambda d: d['entorno'].update(python='CPython 3.0.0'),
        'paquetes': lambda d: d['entorno'].update(paquetes='0' * 64),
        'sha_del_junit': lambda d: d['junits'][0].update(sha256='0' * 64),
        'fallidas': lambda d: d.update(fallidas=[{'prueba': 't::x', 'motivo': 'assert'}]),
        'omitidas': lambda d: d.update(omitidas=[{'prueba': 't::y', 'motivo': 'sin datos'}]),
        'aprobada': lambda d: d.update(aprobada=False),
        'total': lambda d: d.update(total=d['total'] + 1),
        'viejo': lambda d: d.update(fecha=(ahora - timedelta(hours=PC.HORAS_VEREDICTO_ARBOL + 1)).isoformat()),
        'futuro': lambda d: d.update(fecha=(ahora + timedelta(hours=1)).isoformat()),
        'sin_fecha': lambda d: d.pop('fecha'),
    }
    cambios[campo](datos)
    ruta.write_text(json.dumps(datos), encoding='utf-8')


@pytest.mark.parametrize('campo', ['arbol', 'formato', 'puerta', 'variables', 'lock', 'python', 'paquetes', 'junit',
                                   'sha_del_junit', 'fallidas', 'omitidas', 'aprobada', 'total', 'viejo', 'futuro',
                                   'sin_fecha'])
def test_102_rf11_ante_cualquier_duda_el_gancho_corre_la_suite_entera(tmp_path, monkeypatch, capsys, campo):
    """102:RF-11 (aclaración, PUERTA-ESPECULATIVA) — otro árbol, otra versión de la puerta, otras variables, otro lock,
    otro Python u otros paquetes, un junit que no cuadra con su sha, un veredicto con F u omitidas, o viejo, o del futuro:
    cada campo alterado, uno por uno, fuerza la suite entera."""
    _exige_lo_nuevo()
    raiz = _arbol_para_la_puerta(tmp_path, monkeypatch)
    corridas: list = []
    _pytest_falso(monkeypatch, corridas)
    assert PC.puerta_arbol(raiz) == 0 and len(corridas) == 1
    datos, motivo = PC.veredicto_de_arbol(_git_t(raiz, 'write-tree'), raiz, dict(PC.os.environ))
    assert datos and not motivo, motivo
    _alterar(raiz, campo, monkeypatch)
    capsys.readouterr()
    assert PC.puerta_commit(raiz) == 0
    assert len(corridas) == 2, f'«{campo}» alterado y el gancho no corrió la suite'
    assert corridas[-1][-1] == 'tests', corridas[-1]


@pytest.mark.parametrize('casos', [
    '<testcase classname="t" name="a"/><testcase classname="t" name="b"><failure message="assert 1 == 2"/></testcase>',
    '<testcase classname="t" name="a"/><testcase classname="t" name="b"><skipped message="sin SQL Server"/></testcase>',
], ids=['con_F', 'con_omitidas'])
def test_102_rf11_una_suite_con_fallidas_u_omitidas_no_aprueba_el_arbol(tmp_path, monkeypatch, casos):
    """102:RF-9, 102:RF-11 (PUERTA-ESPECULATIVA) — el veredicto de una suite con F u omitidas queda guardado, pero no
    aprueba el árbol: el gancho corre la suite."""
    _exige_lo_nuevo()
    raiz = _arbol_para_la_puerta(tmp_path, monkeypatch)
    corridas: list = []
    _pytest_falso(monkeypatch, corridas, casos=casos)
    assert PC.puerta_arbol(raiz) == 1
    datos, motivo = PC.veredicto_de_arbol(_git_t(raiz, 'write-tree'), raiz, dict(PC.os.environ))
    assert datos is None and motivo, motivo
    _pytest_falso(monkeypatch, corridas)
    assert PC.puerta_commit(raiz) == 0 and len(corridas) == 2


def test_102_rf11_el_veredicto_del_arbol_se_publica_con_la_escritura_atomica(tmp_path, monkeypatch):
    """001:RF-5, 102:RF-11 (PUERTA-ESPECULATIVA) — el json del veredicto va por la escritura atómica única del proyecto
    (un corte no deja un veredicto truncado), y se publica después de su junit."""
    _exige_lo_nuevo()
    from convertersmartgrid.dominio import util

    raiz = _arbol_para_la_puerta(tmp_path, monkeypatch)
    _pytest_falso(monkeypatch, [])
    publicados = []
    real = util.write_json_atomic
    monkeypatch.setattr(util, 'write_json_atomic',
                        lambda ruta, datos, **k: publicados.append((Path(ruta), datos)) or real(ruta, datos, **k))
    assert PC.puerta_arbol(raiz) == 0
    arbol = _git_t(raiz, 'write-tree')
    assert [r.name for r, _ in publicados] == [f'arbol_{arbol}.json']
    datos = publicados[0][1]
    junit = PC._carpeta_resultados(raiz) / datos['junits'][0]['fichero']
    assert junit.is_file() and datos['arbol'] == arbol and datos['aprobada'] is True
    assert {'puerta', 'variables', 'entorno', 'fecha', 'total'} <= set(datos)
    assert {'python', 'lock', 'paquetes'} <= set(datos['entorno'])
    assert set(PC.VARIABLES) <= set(datos['variables'])


def test_102_rf11_el_arbol_solo_se_juzga_con_el_disco_igual_al_indice(tmp_path, monkeypatch):
    """102:RF-11 (PUERTA-ESPECULATIVA) — un cambio sin preparar o un fichero nuevo de código haría probar otra cosa que el
    árbol T: no se corre ni se deja veredicto; y si el árbol cambia durante la suite, tampoco se aprueba."""
    _exige_lo_nuevo()
    import json

    raiz = _arbol_para_la_puerta(tmp_path, monkeypatch)
    corridas: list = []
    _pytest_falso(monkeypatch, corridas)
    (raiz / 'tests' / 'conftest.py').write_text('# sin preparar\n', encoding='utf-8')
    assert PC.puerta_arbol(raiz) == 1 and corridas == []
    _git_t(raiz, 'add', 'tests/conftest.py')
    (raiz / 'tests' / 'test_nuevo.py').write_text('def test_n():\n    pass\n', encoding='utf-8')
    assert PC.puerta_arbol(raiz) == 1 and corridas == []
    (raiz / 'tests' / 'test_nuevo.py').unlink()

    def cambia_el_arbol():
        (raiz / PC.GOBIERNO[0]).write_text('def test_y():\n    pass\n', encoding='utf-8')
        _git_t(raiz, 'add', PC.GOBIERNO[0])

    _pytest_falso(monkeypatch, corridas, durante=cambia_el_arbol)
    arbol = _git_t(raiz, 'write-tree')
    assert PC.puerta_arbol(raiz) == 1 and len(corridas) == 1
    ruta = PC._carpeta_resultados(raiz) / f'arbol_{arbol}.json'
    assert not ruta.exists() or json.loads(ruta.read_text(encoding='utf-8')).get('aprobada') is not True



# ----------------------------------------------------------------- PUERTA-XDIST (102:RF-5, aclaración del 15-11)

_POPEN_REAL = subprocess.Popen


def _sesiones_falsas(monkeypatch, lanzadas: list, rc_de=None):
    """Sustituye SOLO el pytest de la puerta, por ``subprocess.run`` y por ``subprocess.Popen``: cada sesión deja su junit
    con dos casos propios y sale con 0, o con lo que diga ``rc_de(cmd) -> (rc, casos)``; git sigue siendo real."""
    def lanzar(cmd) -> int:
        rc, n = rc_de(cmd) if rc_de else (0, 2)
        junit = next(a.split('=', 1)[1] for a in cmd if a.startswith('--junitxml='))
        indice = len(lanzadas)
        Path(junit).write_text('<testsuites><testsuite>' + ''.join(
            f'<testcase classname="tests.test_s{indice}" name="t{i}"/>' for i in range(n)) + '</testsuite></testsuites>',
            encoding='utf-8')
        lanzadas.append(list(cmd))
        return rc

    def correr(cmd, *args, **kwargs):
        if len(cmd) > 2 and list(cmd[1:3]) == ['-m', 'pytest']:
            return subprocess.CompletedProcess(cmd, lanzar(cmd))
        return _RUN_REAL(cmd, *args, **kwargs)

    class Proceso:
        def __init__(self, rc):
            self.returncode = rc

        def wait(self, timeout=None):
            return self.returncode

        def poll(self):
            return self.returncode

    def abrir(cmd, *args, **kwargs):
        # subprocess.run de git usa Popen por dentro: solo el pytest de la puerta es falso.
        if len(cmd) > 2 and list(cmd[1:3]) == ['-m', 'pytest']:
            return Proceso(lanzar(cmd))
        return _POPEN_REAL(cmd, *args, **kwargs)

    monkeypatch.setattr(PC.subprocess, 'run', correr)
    monkeypatch.setattr(PC.subprocess, 'Popen', abrir)


def _memoria(monkeypatch, gib: float, *, xdist: bool = True, cpus: int = 8) -> None:
    """La memoria libre que mide la puerta al arrancar (psutil), simulada; y si pytest-xdist está instalado."""
    import types

    import psutil

    monkeypatch.setattr(psutil, 'virtual_memory', lambda: types.SimpleNamespace(available=int(gib * 2**30),
                                                                                total=64 * 2**30))
    monkeypatch.setattr(PC, '_hay_xdist', lambda: xdist, raising=False)
    monkeypatch.setattr(PC.os, 'cpu_count', lambda: cpus)
    for variable in ('CSG_PUERTA_PROCESOS', 'CSG_PUERTA_GIB_POR_PROCESO'):
        monkeypatch.delenv(variable, raising=False)


def _con(cmd: list, opcion: str) -> str | None:
    """El valor de una opción de la orden, después de «python -m pytest»."""
    resto = cmd[3:]
    return resto[resto.index(opcion) + 1] if opcion in resto else None


def test_102_rf5_la_suite_entera_se_reparte_con_memoria_y_no_con_poca(tmp_path, monkeypatch, capsys):
    """102:RF-5 (aclaración, PUERTA-XDIST) — con memoria para varios procesos y pytest-xdist, la suite entera de la puerta
    se reparte: lo que no admite paralelo en una sesión «serie», el resto a la vez con -n y --dist loadfile, y lo que mide
    tiempos o el árbol entero a solas al final; el juicio suma los junit. Con poca memoria, una sola sesión: la de hoy."""
    _exige_lo_nuevo()
    lanzadas: list = []
    _sesiones_falsas(monkeypatch, lanzadas)
    _memoria(monkeypatch, 64.0)
    monkeypatch.setenv(PC.VARIABLE_PROCESOS, '3')   # FIX-XDIST-UNO: el reparto se pide hasta que la T20 mida
    assert PC.puerta_ci(tmp_path) == 0
    con_n = [c for c in lanzadas if '-n' in c]
    assert len(con_n) == 1, f'con 64 GiB libres y xdist la suite no se repartió: {lanzadas}'
    reparto = con_n[0]
    assert _con(reparto, '--dist') == 'loadfile' and int(_con(reparto, '-n') or 0) >= 2, reparto
    selecciones = sorted(_con(c, '-m') or '' for c in lanzadas)
    assert selecciones == sorted([PC.SELECCION_SERIE, PC.SELECCION_REPARTO, PC.SELECCION_A_SOLAS]), selecciones
    assert len({_con(c, '-p') for c in lanzadas}) == 1 and all('-rs' in c for c in lanzadas)
    assert len({a for c in lanzadas for a in c if a.startswith('--junitxml=')}) == 3, 'cada sesión con su junit'
    salida = capsys.readouterr().out
    assert re.search(r'^Puerta de calidad: 6 pruebas, 0 fallidas, 0 omitidas\.$', salida, re.MULTILINE), salida

    lanzadas.clear()
    _memoria(monkeypatch, 3.0)
    assert PC.puerta_ci(tmp_path) == 0
    assert len(lanzadas) == 1, lanzadas
    junit = next(a for a in lanzadas[0] if a.startswith('--junitxml='))
    assert lanzadas[0] == [PC.sys.executable, '-m', 'pytest', '-q', '-rs', '-p', 'no:cacheprovider', junit], (
        'con poca memoria, la orden de hoy, sin -n ni -m')


@pytest.mark.parametrize('sobra, xdist, cpus, tope, esperado', [
    (5, True, 8, '3', 3), (2, True, 8, '3', 2), (1, True, 8, '3', 1), (0, True, 8, '3', 1), (-1, True, 8, '3', 1),
    (5, False, 8, '3', 1), (5, True, 2, '3', 2), (5, True, 8, '2', 2), (5, True, 8, '1', 1),
], ids=['mucha', 'dos', 'uno', 'justa', 'menos_que_la_reserva', 'sin_xdist', 'dos_cpu', 'tope_2', 'tope_1'])
def test_102_rf5_la_memoria_libre_decide_cuantos_procesos(monkeypatch, sobra, xdist, cpus, tope, esperado):
    """102:RF-5 (PUERTA-XDIST) — N sale de la memoria libre al arrancar, menos la reserva, entre la memoria de un proceso,
    con el tope de procesos y de CPU; sin pytest-xdist, N=1 y lo dice."""
    _exige_lo_nuevo()
    libre = PC.RESERVA_GIB + sobra * PC.GIB_POR_PROCESO + 0.1
    _memoria(monkeypatch, libre, xdist=xdist, cpus=cpus)
    if tope:
        monkeypatch.setenv(PC.VARIABLE_PROCESOS, tope)
    n, motivo = PC.procesos_de_la_suite()
    assert n == esperado, (n, motivo)
    if not xdist:
        assert 'pytest-xdist' in motivo and 'N=1' in motivo, motivo
    else:
        assert f'N={n}' in motivo and 'GiB' in motivo, motivo


def test_102_rf5_sin_la_variable_la_suite_va_en_una_sola_sesion(monkeypatch):
    """102:RF-5 (FIX-XDIST-UNO) — hasta que la T20 mida, sin CSG_PUERTA_PROCESOS la puerta usa UN proceso aunque sobren
    memoria, CPU y xdist (con la medida de la T20, el N medido); con la variable, se puede ensayar el reparto."""
    _exige_lo_nuevo()
    _memoria(monkeypatch, PC.RESERVA_GIB + 5 * PC.GIB_POR_PROCESO + 0.1, xdist=True, cpus=8)
    monkeypatch.delenv(PC.VARIABLE_PROCESOS, raising=False)
    esperado = 1 if PC.MEDIDA_T20 is None else min(PC.MEDIDA_T20['procesos'], 5, 8)
    n, motivo = PC.procesos_de_la_suite()
    assert n == esperado and f'N={esperado}' in motivo, motivo
    monkeypatch.setenv(PC.VARIABLE_PROCESOS, '3')
    assert PC.procesos_de_la_suite()[0] == 3


def test_102_t20_el_tope_de_procesos_es_el_de_su_medida():
    """102:RF-5 (T20, lección A7) — ningún tope de procesos sin su medida: sin MEDIDA_T20, PROCESOS_MAXIMOS es 1; con
    ella, el tope y la memoria por proceso son los medidos, sobre «iguales» con N = 1 y otra N, y con la libre mínima."""
    _exige_lo_nuevo()
    if PC.MEDIDA_T20 is None:
        assert PC.PROCESOS_MAXIMOS == 1, 'PROCESOS_MAXIMOS > 1 sin la medida de la T20 (comparar_suite_repartida --fijar)'
        return
    m = PC.MEDIDA_T20
    assert m['procesos'] == PC.PROCESOS_MAXIMOS and m['gib_por_proceso'] == PC.GIB_POR_PROCESO, m
    assert 1 in m['ns'] and m['procesos'] in m['ns'] and len(m['ns']) >= 2, m
    assert m['libre_min_gib'] >= 1.5 and re.fullmatch(r'[0-9a-f]{40}', m['arbol']), m


def test_102_rf5_lo_que_no_admite_paralelo_va_en_serie():
    """102:RF-5 (PUERTA-XDIST) — la tabla del conftest: cada fichero existe y dice su recurso y su motivo; la marca
    ``serie`` (y ``a_solas``) se pone sola; la GPU va en serie por su marca ``gpu`` (106:RF-6); y todo fichero que
    restaura la copia real de VNR-GIS en SQL Server está en la tabla."""
    _exige_lo_nuevo()
    import conftest

    assert conftest.EN_SERIE
    for fichero, (recurso, motivo) in conftest.EN_SERIE.items():
        assert (RAIZ / 'tests' / fichero).is_file(), fichero
        assert recurso in conftest.RECURSOS_EN_SERIE and len(motivo) > 20, (fichero, recurso, motivo)

    class Item:
        def __init__(self, nombre):
            self.path, self.marcas = RAIZ / 'tests' / nombre, []

        def add_marker(self, marca):
            self.marcas.append(marca.name)

    items = [Item('test_vnr_sqlserver.py'), Item('test_flexibility_and_scale.py'), Item('test_util.py')]
    conftest.marcar_en_serie(items)
    assert [i.marcas for i in items] == [['serie'], ['serie', 'a_solas'], []]
    assert 'gpu or serie' in PC.SELECCION_SERIE and 'not gpu' in PC.SELECCION_REPARTO
    senal = 'cargar_' + 'copia('
    for prueba in sorted((RAIZ / 'tests').glob('test_*.py')):
        texto = prueba.read_text(encoding='utf-8', errors='replace')
        if senal in texto and 'CSG_VNR_BAK' in texto:
            assert conftest.EN_SERIE.get(prueba.name, ('',))[0] == 'sqlserver', prueba.name


def test_102_rf5_cada_sesion_repartida_se_juzga_por_su_cuenta(tmp_path, monkeypatch, capsys):
    """102:RF-5, 106:RF-8, 106:RF-16 (PUERTA-XDIST) — sin el turno de GPU la serie no da veredicto y es un fallo con su
    dueño; una sesión sin pruebas que elegir (código 5, junit vacío) no es un fallo; otro código sin fallidas, sí."""
    _exige_lo_nuevo()
    from convertersmartgrid.aplicacion.trabajadores_ml import SALIDA_SIN_TURNO_GPU

    _memoria(monkeypatch, 64.0)
    monkeypatch.setenv(PC.VARIABLE_PROCESOS, '3')   # FIX-XDIST-UNO: el reparto se pide hasta que la T20 mida

    def rc_de(cmd):
        return {PC.SELECCION_A_SOLAS: (5, 0), PC.SELECCION_REPARTO: (0, 2)}.get(_con(cmd, '-m'), (0, 2))

    lanzadas: list = []
    _sesiones_falsas(monkeypatch, lanzadas, rc_de)
    assert PC.puerta_ci(tmp_path) == 0 and len(lanzadas) == 3
    assert 'Puerta de calidad: 4 pruebas, 0 fallidas, 0 omitidas.' in capsys.readouterr().out

    lanzadas.clear()
    _sesiones_falsas(monkeypatch, lanzadas, lambda c: (1, 2) if _con(c, '-m') == PC.SELECCION_REPARTO else (0, 2))
    juicio = PC._pytest([], {}, tmp_path, procesos=3)
    assert [f['prueba'] for f in juicio['fallidas']] == ['pytest'] and 'reparto' in juicio['fallidas'][0]['motivo']

    lanzadas.clear()
    _sesiones_falsas(monkeypatch, lanzadas,
                     lambda c: (SALIDA_SIN_TURNO_GPU, 0) if _con(c, '-m') == PC.SELECCION_SERIE else (0, 2))
    juicio = PC._pytest([], {}, tmp_path, procesos=3)
    assert juicio['fallidas'] and 'sin el turno de GPU' in juicio['fallidas'][0]['motivo'], juicio


def test_102_rf5_rf11_una_suite_repartida_deja_un_veredicto_que_el_gancho_reutiliza(tmp_path, monkeypatch):
    """102:RF-5, 102:RF-11 (PUERTA-XDIST sobre PUERTA-ESPECULATIVA) — repartida, el veredicto del árbol lleva un junit
    por sesión, cada uno con su sha256, y el gancho del commit con ese árbol no repite la suite."""
    _exige_lo_nuevo()
    raiz = _arbol_para_la_puerta(tmp_path, monkeypatch)
    monkeypatch.setattr(PC, 'procesos_de_la_suite', lambda *_a, **_k: (3, 'tres procesos (prueba)'))
    lanzadas: list = []
    _sesiones_falsas(monkeypatch, lanzadas)
    assert PC.puerta_arbol(raiz) == 0 and len(lanzadas) == 3
    arbol = _git_t(raiz, 'write-tree')
    datos, motivo = PC.veredicto_de_arbol(arbol, raiz, dict(PC.os.environ))
    assert datos and not motivo, motivo
    assert [j['fichero'] for j in datos['junits']] == [f'arbol_{arbol}.{f}.junit.xml'
                                                       for f in ('serie', 'reparto', 'a_solas')]
    assert datos['total'] == 6
    assert PC.puerta_commit(raiz) == 0 and len(lanzadas) == 3


#: 102:RF-30: lo que tardó la suite sintética en el runner en sus últimas corridas completas (17-11: de 76 a 80 min).
DURACION_MEDIDA_MIN = 80


def test_102_rf30_la_suite_sintetica_tiene_margen_sobre_lo_que_tarda():
    """102:RF-30 — el tope del trabajo de la suite sintética es al menos 1,5 veces su duración medida: con 90 min, la
    corrida de main se cortó sin ningún fallo."""
    import re

    flujo = (RAIZ / '.github' / 'workflows' / 'ci.yml').read_text(encoding='utf-8')
    assert 'name: Suite sintética' in flujo
    tope = re.search(r'timeout-minutes:\s*(\d+)', flujo.split('name: Suite sintética', 1)[1])
    assert tope, 'el trabajo de la suite sintética no tiene timeout-minutes'
    assert int(tope.group(1)) >= 1.5 * DURACION_MEDIDA_MIN, (tope.group(1), DURACION_MEDIDA_MIN)


# 102:RF-5, T20 (MEJ15): la comparación de la suite entera con N = 1, 2 y 3 (tools/comparar_suite_repartida.py).
def _comparador():
    spec = importlib.util.spec_from_file_location('comparar_suite_repartida',
                                                  RAIZ / 'tools' / 'comparar_suite_repartida.py')
    modulo = importlib.util.module_from_spec(spec)
    sys.modules['comparar_suite_repartida'] = modulo
    spec.loader.exec_module(modulo)
    return modulo


def _junit_t20(ruta: Path, casos: dict[str, str], tiempo: float = 1.0) -> Path:
    cuerpo = {'passed': '', 'failed': '<failure message="x"/>', 'error': '<error message="x"/>',
              'skipped': '<skipped message="falta"/>'}
    filas = ''.join(f'<testcase classname="tests.test_a" name="{n}">{cuerpo[e]}</testcase>' for n, e in casos.items())
    ruta.write_text(f'<testsuites><testsuite time="{tiempo}">{filas}</testsuite></testsuites>', encoding='utf-8')
    return ruta


def _corrida_t20(n: int, veredictos: dict[str, str], **extra) -> dict:
    return {'n': n, 'corrida': True, 'veredictos': veredictos, 'libre_min_gib': 4.0, 'arbol_cambiado': False,
            'disco_cambiado': [], 'pico_por_sesion_gib': {'suite': 4.4} if n == 1 else {'serie': 3.1, 'reparto': 2.2},
            **extra}


def test_102_t20_iguales_solo_con_los_mismos_veredictos_prueba_a_prueba(tmp_path):
    """102:RF-5 (T20) — «iguales» compara el veredicto de cada prueba, no solo el recuento: con N = 2 una prueba que pasa
    a fallar, otra que falta o una omitida lo impiden; y GIB_POR_PROCESO sale del mayor proceso con N ≥ 2."""
    import math

    CS = _comparador()
    uno = CS.veredictos_de([_junit_t20(tmp_path / 'n1.suite.junit.xml', {'a': 'passed', 'b': 'passed'})])
    assert uno == {'tests.test_a::a': 'passed', 'tests.test_a::b': 'passed'}
    problemas, propuesta = CS.comparar({1: _corrida_t20(1, uno), 2: _corrida_t20(2, dict(uno))})
    assert problemas == [] and propuesta == math.ceil(3.1 * CS.MARGEN_POR_PROCESO * 4) / 4
    problemas, _ = CS.comparar({1: _corrida_t20(1, uno), 2: _corrida_t20(2, {'tests.test_a::a': 'failed'})})
    assert any('1 fallidas' in p for p in problemas)
    assert any('1 faltan' in p and '1 con otro veredicto' in p for p in problemas)
    problemas, _ = CS.comparar({1: _corrida_t20(1, uno),
                                2: _corrida_t20(2, dict(uno), libre_min_gib=1.2, disco_cambiado=['+ output/x'])})
    assert any('libre mínima' in p for p in problemas) and any('output/x' in p for p in problemas)
    problemas, _ = CS.comparar({1: _corrida_t20(1, uno), 2: {'n': 2, 'corrida': False, 'motivo': 'sin memoria'}})
    assert 'sin memoria' in problemas and any('no hay con qué comparar' in p for p in problemas)
    assert CS.segundos_por_sesion([_junit_t20(tmp_path / 'n2.serie.junit.xml', {'a': 'passed'}, 7.5)]) == {'serie': 7.5}


def test_102_t20_cada_proceso_con_su_sesion_y_cada_fichero_con_su_memoria(tmp_path):
    """102:RF-5 (T20) — el medidor nombra cada proceso por su sesión (el junit de su orden; el trabajador de xdist y el
    hijo de una prueba, por su padre), y el complemento deja lo que cada fichero añadió a su proceso."""
    import json

    CS = _comparador()
    assert CS.etiqueta_de(['python', '-m', 'pytest', '--junitxml=C:/t/junit.serie.xml'], None) == 'serie'
    assert CS.etiqueta_de(['python', '-m', 'pytest', '--junitxml=C:/t/junit.xml'], None) == 'suite'
    assert CS.etiqueta_de(['python', '-c', 'import sys;exec(eval(sys.stdin.readline()))'], 'reparto') == \
        'reparto/trabajador'
    assert CS.etiqueta_de(['python', '-c', 'import sys;exec(eval(sys.stdin.readline()))'], 'reparto/trabajador') ==         'reparto/trabajador', 'el intérprete que abre el lanzador del .venv es el mismo trabajador'
    assert CS.etiqueta_de(['tesseract', 'x.png'], 'serie') == 'serie/hijo'
    assert CS.etiqueta_de(['tesseract', 'x.png'], 'serie/hijo') == 'serie/hijo'
    assert not CS.es_de_pytest('serie/hijo') and CS.es_de_pytest('reparto/trabajador')
    filas = [{'t': 1.0, 'pid': 9, 'fichero': 'tests/test_a.py', 'privada_mib': 900, 'hilos': 3},
             {'t': 2.0, 'pid': 9, 'fichero': 'tests/test_b.py', 'privada_mib': 1500, 'hilos': 9}]
    (tmp_path / 'memoria_9.jsonl').write_text('\n'.join(json.dumps(f) for f in filas), encoding='utf-8')
    deltas = {f['fichero']: (f['delta_privada_mib'], f['delta_hilos']) for f in CS.memoria_por_fichero(tmp_path)}
    assert deltas == {'tests/test_a.py': (0, 0), 'tests/test_b.py': (600, 6)}
    compile(CS.COMPLEMENTO, CS.NOMBRE_COMPLEMENTO, 'exec')


def _comparacion_t20(iguales: bool = True, ns=(1, 2, 3)) -> dict:
    resumen = {str(n): {'n': n, 'corrida': True, 'total': 11447, 'fallidas': 0, 'omitidas': 0, 'segundos': 600,
                        'segundos_por_sesion': {}, 'pico_arbol_gib': 4.0 + n, 'pico_por_sesion_gib': {},
                        'libre_min_gib': 3.0 - 0.5 * n} for n in ns}
    return {'arbol': 'a' * 40, 'ns': list(ns), 'iguales': iguales, 'problemas': [] if iguales else ['N=2: 1 fallidas'],
            'gib_por_proceso_propuesto': 2.75, 'resumen': resumen}


def _puerta_de_copia(tmp_path: Path) -> Path:
    destino = tmp_path / 'wt' / 'tools' / 'puerta_calidad.py'
    destino.parent.mkdir(parents=True)
    destino.write_bytes((RAIZ / 'tools' / 'puerta_calidad.py').read_bytes())
    return destino


def _constantes(ruta: Path) -> dict:
    import ast

    salida = {}
    for nodo in ast.parse(ruta.read_bytes().decode('utf-8')).body:
        if isinstance(nodo, ast.Assign) and isinstance(nodo.targets[0], ast.Name) and nodo.targets[0].id in (
                'PROCESOS_MAXIMOS', 'GIB_POR_PROCESO', 'MEDIDA_T20'):
            salida[nodo.targets[0].id] = ast.literal_eval(nodo.value)
    return salida


def test_102_t20_fijar_escribe_el_tope_medido_y_su_medida_solo_con_iguales(tmp_path):
    """102:RF-5 (T20) — «--fijar» lleva a la puerta el N mayor de una comparación «iguales», su GIB_POR_PROCESO y la
    medida (árbol, N, picos, libre mínima, informe); solo cambia esas tres asignaciones, conserva los finales de línea
    y se puede repetir. Sin «iguales», sin N = 1 o con una asignación repetida, no toca nada."""
    CS = _comparador()
    assert hasattr(CS, 'medida_de') and hasattr(CS, 'fijar_constantes'), 'falta --fijar en comparar_suite_repartida'
    puerta = _puerta_de_copia(tmp_path)
    antes = puerta.read_bytes()
    with pytest.raises(CS.SinMedida, match='iguales'):
        CS.medida_de(_comparacion_t20(iguales=False), tmp_path / 'comparacion.json')
    with pytest.raises(CS.SinMedida, match='N = 1'):
        CS.medida_de(_comparacion_t20(ns=(2, 3)), tmp_path / 'comparacion.json')
    medida = CS.medida_de(_comparacion_t20(), tmp_path / 'comparacion.json')
    assert medida['procesos'] == 3 and medida['ns'] == [1, 2, 3] and medida['libre_min_gib'] == 1.5, medida
    assert medida['pico_arbol_gib'] == {1: 5.0, 2: 6.0, 3: 7.0} and medida['pruebas'] == 11447, medida
    CS.fijar_constantes(puerta, medida)
    assert _constantes(puerta) == {'GIB_POR_PROCESO': 2.75, 'PROCESOS_MAXIMOS': 3, 'MEDIDA_T20': medida}
    despues = puerta.read_bytes()
    assert (b'\r\n' in antes) == (b'\r\n' in despues) and despues.count(b'\n') > antes.count(b'\n')
    viejas, nuevas = antes.decode('utf-8').splitlines(), despues.decode('utf-8').splitlines()
    assert [x for x in viejas if x not in nuevas] == ['GIB_POR_PROCESO = 3.0', 'PROCESOS_MAXIMOS = 1',
                                                     'MEDIDA_T20 = None'], 'solo cambian las tres asignaciones'
    otra = dict(medida, procesos=2)
    CS.fijar_constantes(puerta, otra)
    assert _constantes(puerta)['PROCESOS_MAXIMOS'] == 2 and _constantes(puerta)['MEDIDA_T20'] == otra
    doble = puerta.read_bytes() + b'PROCESOS_MAXIMOS = 9\r\n'
    puerta.write_bytes(doble)
    with pytest.raises(CS.SinMedida, match='PROCESOS_MAXIMOS aparece 2 veces'):
        CS.fijar_constantes(puerta, medida)
    assert puerta.read_bytes() == doble, 'una puerta que no se reconoce no se cambia'


def test_102_t20_fijar_por_la_orden_y_nada_si_son_distintas(tmp_path, capsys):
    """102:RF-5 (T20) — «--solo-comparar --fijar» sobre una salida «iguales» fija la puerta del worktree y sale con 0;
    sobre una «DISTINTAS» la deja como estaba y sale con 1."""
    import json

    CS = _comparador()
    assert hasattr(CS, 'fijar_desde'), 'falta --fijar en comparar_suite_repartida'
    puerta = _puerta_de_copia(tmp_path)
    antes = puerta.read_bytes()
    salida = tmp_path / 'salida'
    salida.mkdir()
    datos = _comparacion_t20(ns=(1, 2))
    (salida / 'comparacion.json').write_text(json.dumps(datos), encoding='utf-8')
    veredictos = {'tests.test_a::a': 'passed'}
    for n in (1, 2):
        (salida / f'n{n}.json').write_text(json.dumps({**datos['resumen'][str(n)], 'veredictos': veredictos,
                                                        'arbol_cambiado': False, 'disco_cambiado': [],
                                                        'pico_por_sesion_gib': {'serie': 2.3}}), encoding='utf-8')
    argumentos = ['--salida', str(salida), '--worktree', str(tmp_path / 'wt'), '--solo-comparar', '--fijar']
    assert CS.main(argumentos) == 0
    assert 'FIJADO' in capsys.readouterr().out
    fijadas = _constantes(puerta)
    assert fijadas['PROCESOS_MAXIMOS'] == 2 and fijadas['GIB_POR_PROCESO'] == 2.75, fijadas
    assert fijadas['MEDIDA_T20']['informe'].endswith('salida/comparacion.json'), fijadas
    puerta.write_bytes(antes)
    malos = dict(veredictos, **{'tests.test_a::b': 'failed'})
    (salida / 'n2.json').write_text(json.dumps({**datos['resumen']['2'], 'veredictos': malos, 'arbol_cambiado': False,
                                                'disco_cambiado': [], 'pico_por_sesion_gib': {'serie': 2.3}}),
                                    encoding='utf-8')
    assert CS.main(argumentos) == 1
    assert 'DISTINTAS' in capsys.readouterr().out and puerta.read_bytes() == antes


def test_102_t20_lo_que_una_prueba_deja_en_el_disco_se_ve(tmp_path):
    """102:RF-5 (T20) — un fichero nuevo, uno cambiado o uno borrado en el worktree (también en output/, que git ignora)
    sale en la comparación: dos sesiones a la vez comparten el disco; lo que compila Python y la salida, no."""
    CS = _comparador()
    (tmp_path / 'docs').mkdir()
    (tmp_path / 'docs' / 'a.md').write_text('a', encoding='utf-8')
    (tmp_path / 'docs' / 'b.md').write_text('b', encoding='utf-8')
    (tmp_path / 'salida').mkdir()
    antes = CS.estado_del_arbol(tmp_path, tmp_path / 'salida')
    (tmp_path / 'output').mkdir()
    (tmp_path / 'output' / 'x.json').write_text('{}', encoding='utf-8')
    (tmp_path / 'docs' / 'a.md').write_text('otro', encoding='utf-8')
    (tmp_path / 'docs' / 'b.md').unlink()
    (tmp_path / 'salida' / 'n1.json').write_text('{}', encoding='utf-8')
    (tmp_path / '__pycache__').mkdir()
    (tmp_path / '__pycache__' / 'm.pyc').write_bytes(b'x')
    despues = CS.estado_del_arbol(tmp_path, tmp_path / 'salida')
    assert CS.cambios_del_disco(antes, despues) == ['+ output/x.json', '- docs/b.md', '~ docs/a.md']


def test_102_rf8_el_veredicto_se_escribe_en_una_consola_cp1252(tmp_path):
    """102:RF-8 — un motivo con «→» en la consola cp1252 de Git: se nombra la prueba y la puerta no muere.

    El 2026-11-24 el gancho del commit murió con UnicodeEncodeError al escribir un motivo y no dijo qué prueba fallaba."""
    import os
    guion = tmp_path / 'informar.py'
    guion.write_text('\n'.join([
        'import importlib.util, sys',
        f'spec = importlib.util.spec_from_file_location("pc", r"{RAIZ / "tools" / "puerta_calidad.py"}")',
        'm = importlib.util.module_from_spec(spec); sys.modules["pc"] = m; spec.loader.exec_module(m)',
        'getattr(m, "_salida_segura", lambda: None)()',
        'm._informar({"total": 1, "fallidas": [{"prueba": "test_x", "motivo": "a \\u2192 b"}], "omitidas": []},'
        ' omitidas_cuentan=False)',
    ]), encoding='utf-8')
    r = subprocess.run([sys.executable, str(guion)], capture_output=True,
                       env={**os.environ, 'PYTHONIOENCODING': 'cp1252', 'PYTHONUTF8': '0'})
    assert r.returncode == 0, r.stderr.decode('cp1252', 'replace')[-400:]
    assert b'FALLA test_x' in r.stdout


# ----------------------------------------------------------------- PUERTA-GPU-APARTE (102:RF-44 a RF-48, 05-12)

#: Un conftest mínimo con las dos tablas que la puerta lee de tests/conftest.py (SEÑALES_GPU de 106:RF-6 y EN_SERIE).
_CONFTEST_MINIMO = '''SEÑALES_GPU = ('torch', 'cuda', 'gpu')
EN_SERIE: dict[str, tuple[str, str]] = {
    'test_sql.py': ('sqlserver', 'restaura la copia real en SQL Server: dos a la vez se pisan'),
    'test_reloj.py': ('a_solas', 'mide segundos con la CPU: otra sesión a la vez cambia lo que mide'),
}
'''


def _repo_con_marcas(tmp_path: Path) -> Path:
    """Un repositorio con las de gobierno y un commit preparado con una prueba de GPU, una de SQL Server (serie), una a
    solas y una sin nada; el conftest con las tablas de marcas."""
    raiz = _git_repo(tmp_path)
    (raiz / 'tests').mkdir()
    for g in PC.GOBIERNO:
        (raiz / g).write_text('def test_x():\n    pass\n', encoding='utf-8')
    (raiz / 'tests' / 'conftest.py').write_text(_CONFTEST_MINIMO, encoding='utf-8')
    _git_t(raiz, 'add', '-A')
    _git_t(raiz, 'commit', '-q', '-m', 'base')
    for nombre, texto in (('test_red_gpu.py', 'import torch\n'), ('test_sql.py', 'import json\n'),
                          ('test_reloj.py', 'import time\n'), ('test_simple.py', 'import json\n')):
        (raiz / 'tests' / nombre).write_text(texto + 'def test_y():\n    pass\n', encoding='utf-8')
    _git_t(raiz, 'add', '-A')
    return raiz


def _sesiones_del_commit_falsas(monkeypatch, sucesos: list, comportamiento=None):
    """Sustituye SOLO el pytest de la puerta (``subprocess.run`` y ``subprocess.Popen``). ``comportamiento(sesión,
    intento) -> (rc, casos)``; con ``casos`` None la sesión muere sin junit, como las caídas nativas del 05-12. Cada
    lanzamiento y cada espera quedan en ``sucesos``, con la orden y los argumentos de Popen."""
    intentos: dict = {}

    def lanzar(cmd, kwargs) -> tuple[str, int]:
        junit = next(a.split('=', 1)[1] for a in cmd if a.startswith('--junitxml='))
        partes = Path(junit).name.split('.')
        sesion = partes[1] if len(partes) > 2 else 'suite'
        intentos[sesion] = intentos.get(sesion, 0) + 1
        rc, casos = comportamiento(sesion, intentos[sesion]) if comportamiento else (0, _CASOS_VERDES)
        if casos is not None:
            Path(junit).write_text(f'<testsuites><testsuite>{casos}</testsuite></testsuites>', encoding='utf-8')
        sucesos.append(('lanza', sesion, list(cmd), dict(kwargs)))
        return sesion, rc

    class Proceso:
        def __init__(self, sesion, rc):
            self.sesion, self.returncode = sesion, rc

        def wait(self, timeout=None):
            sucesos.append(('espera', self.sesion))
            return self.returncode

    def abrir(cmd, *args, **kwargs):
        if len(cmd) > 2 and list(cmd[1:3]) == ['-m', 'pytest']:
            return Proceso(*lanzar(cmd, kwargs))
        return _POPEN_REAL(cmd, *args, **kwargs)

    def correr(cmd, *args, **kwargs):
        if len(cmd) > 2 and list(cmd[1:3]) == ['-m', 'pytest']:
            return subprocess.CompletedProcess(cmd, lanzar(cmd, kwargs)[1])
        return _RUN_REAL(cmd, *args, **kwargs)

    monkeypatch.setattr(PC.subprocess, 'run', correr)
    monkeypatch.setattr(PC.subprocess, 'Popen', abrir)


def _ficheros(cmd: list) -> list[str]:
    junit = next(a for a in cmd if a.startswith('--junitxml='))
    return cmd[cmd.index(junit) + 1:]


def _lanzadas(sucesos: list) -> dict[str, list]:
    return {s: [x for x in sucesos if x[0] == 'lanza' and x[1] == s] for s in {x[1] for x in sucesos}}


def test_102_rf44_rf45_el_commit_corre_la_gpu_en_su_sesion_y_solo_ella_pide_el_turno(tmp_path, monkeypatch, capsys):
    """102:RF-44, 102:RF-45, 102:RF-48 — los ficheros del commit sin la marca gpu corren en «sin_gpu» a la vez que los de
    GPU en «gpu» (con los de «serie» delante, que no corren a la vez que otro de su recurso); los de «a_solas», después
    y sin nada más. Solo «gpu» lleva un fichero que el conftest marca ``gpu``: es la única que pide el turno. Cada
    sesión hereda la consola (106:RF-3: quien espera el turno dice quién lo tiene) y PYTHONFAULTHANDLER.
    Hasta el 05-12 los 116 ficheros de un commit iban en una sesión que tuvo el turno desde las 06:52."""
    raiz = _repo_con_marcas(tmp_path)
    monkeypatch.setenv('GIT_INDEX_FILE', str(tmp_path / 'index.ajeno'))
    sucesos: list = []
    _sesiones_del_commit_falsas(monkeypatch, sucesos)
    monkeypatch.delenv('GIT_INDEX_FILE')
    assert PC.puerta_commit(raiz) == 0
    salida = capsys.readouterr().out
    lanzadas = _lanzadas(sucesos)
    assert sorted(lanzadas) == ['a_solas', 'gpu', 'sin_gpu'], sucesos
    ficheros = {s: _ficheros(v[0][2]) for s, v in lanzadas.items()}
    assert ficheros['gpu'] == ['tests/test_sql.py', 'tests/test_red_gpu.py'], ficheros
    assert ficheros['a_solas'] == ['tests/test_reloj.py'], ficheros
    assert 'tests/test_simple.py' in ficheros['sin_gpu'] and set(PC.GOBIERNO) <= set(ficheros['sin_gpu'])
    senales = PC.marcas_del_conftest(raiz)[0]
    piden = sorted(s for s, fs in ficheros.items()
                   if any(any(x in (raiz / f).read_text(encoding='utf-8').lower() for x in senales) for f in fs))
    assert piden == ['gpu'], f'piden el turno: {piden}'
    orden = [(x[0], x[1]) for x in sucesos]
    assert orden.index(('lanza', 'gpu')) < orden.index(('espera', 'sin_gpu')), 'sin_gpu y gpu no corren a la vez'
    assert orden.index(('lanza', 'a_solas')) > max(orden.index(('espera', 'sin_gpu')), orden.index(('espera', 'gpu')))
    for s, v in lanzadas.items():
        kwargs = v[0][3]
        assert 'stdout' not in kwargs and 'stderr' not in kwargs, (s, kwargs)
        assert kwargs['env'].get('PYTHONFAULTHANDLER') == '1', s
    assert '«gpu» 2 (la única que pide el turno de GPU)' in salida, salida
    assert re.search(r'^Puerta de calidad: 9 pruebas, 0 fallidas, 0 omitidas\.$', salida, re.M), salida


def test_102_rf46_el_veredicto_junta_todas_las_sesiones(tmp_path, monkeypatch, capsys):
    """102:RF-46 — una F en una sesión tumba la puerta aunque las otras pasen, y una omitida de otra sesión se cuenta en
    la del pre-push; una exigida (077:RF-76) que corrió aprobada en una sesión no falta por no estar en las otras."""
    raiz = _repo_con_marcas(tmp_path)
    falla = '<testcase classname="tests.test_red_gpu" name="test_y"><failure message="assert 1 == 2"/></testcase>'
    omite = '<testcase classname="tests.test_reloj" name="test_y"><skipped message="sin datos"/></testcase>'
    casos = {'sin_gpu': _CASOS_VERDES, 'gpu': falla, 'a_solas': omite}
    sucesos: list = []
    _sesiones_del_commit_falsas(monkeypatch, sucesos, lambda s, _i: (1 if s == 'gpu' else 0, casos[s]))
    assert PC.puerta_commit(raiz) == 1
    salida = capsys.readouterr().out
    assert 'FALLA tests.test_red_gpu::test_y: assert 1 == 2' in salida, salida
    assert 'Puerta de calidad: 5 pruebas, 1 fallidas, 1 omitidas.' in salida, salida

    sesiones = [[('sin_gpu', ['tests/a.py']), ('gpu', ['tests/b.py'])], [('a_solas', ['tests/c.py'])]]
    exigida = '<testcase classname="tests.test_mcp" name="test_real"/>'
    casos = {'sin_gpu': _CASOS_VERDES, 'gpu': exigida, 'a_solas': omite}
    _sesiones_del_commit_falsas(monkeypatch, [], lambda s, _i: (0, casos[s]))
    juicio = PC._pytest([], {}, raiz, exigidas=('tests.test_mcp::test_real',), sesiones=sesiones)
    assert juicio['total'] == 5 and not juicio['fallidas'] and len(juicio['omitidas']) == 1, juicio
    assert juicio['exigidas_sin_correr'] == [], juicio
    assert PC._informar(juicio, omitidas_cuentan=True) is False


@pytest.mark.parametrize('rc', [0xC00000FD, 0xC0000005, 0xC0000409], ids=['C00000FD', 'C0000005', 'C0000409'])
def test_102_rf47_una_sesion_muerta_sin_junit_se_reintenta_una_vez(tmp_path, monkeypatch, capsys, rc):
    """102:RF-47 — las tres caídas nativas vistas el 05-12: la sesión que muere sin junit se reintenta una vez, sola y con
    sus mismos ficheros, y la salida lo dice; si el reintento pasa, la puerta pasa; si vuelve a morir, la puerta cae
    con una fallida que nombra la sesión y su código. Antes, PuertaError y ningún veredicto de las otras sesiones."""
    raiz = _repo_con_marcas(tmp_path)
    sucesos: list = []
    _sesiones_del_commit_falsas(monkeypatch, sucesos,
                                lambda s, i: (rc, None) if s == 'gpu' and i == 1 else (0, _CASOS_VERDES))
    assert PC.puerta_commit(raiz) == 0
    salida = capsys.readouterr().out
    gpu = _lanzadas(sucesos)['gpu']
    assert len(gpu) == 2 and _ficheros(gpu[0][2]) == _ficheros(gpu[1][2]), gpu
    assert f'«gpu» murió sin junit (código 0x{rc:08X}' in salida and 'se reintenta una vez' in salida, salida
    assert len(_lanzadas(sucesos)['sin_gpu']) == 1

    sucesos.clear()
    _sesiones_del_commit_falsas(monkeypatch, sucesos, lambda s, _i: (rc, None) if s == 'gpu' else (0, _CASOS_VERDES))
    assert PC.puerta_commit(raiz) == 1
    salida = capsys.readouterr().out
    assert len(_lanzadas(sucesos)['gpu']) == 2, 'se reintenta una sola vez'
    falla = next(linea for linea in salida.splitlines() if linea.startswith('FALLA pytest (gpu)'))
    assert f'0x{rc:08X}' in falla and '«gpu»' in falla, falla
    assert re.search(r'^Puerta de calidad: 6 pruebas, 1 fallidas', salida, re.M), salida

    # 102:RF-47: lo mismo vale para la suite entera de una sola sesión (el pre-push), con su reparto de siempre.
    sucesos.clear()
    _sesiones_del_commit_falsas(monkeypatch, sucesos, lambda s, i: (rc, None) if i == 1 else (0, _CASOS_VERDES))
    juicio = PC._pytest([], {}, raiz)
    assert [x[1] for x in sucesos] == ['suite', 'suite'] and juicio['total'] == 3 and not juicio['fallidas'], juicio


def test_102_rf47_una_f_real_no_se_reintenta(tmp_path, monkeypatch, capsys):
    """102:RF-47 — una sesión con su junit y una prueba fallida (código 1) es una F real: no se reintenta."""
    raiz = _repo_con_marcas(tmp_path)
    falla = '<testcase classname="tests.test_red_gpu" name="test_y"><failure message="assert False"/></testcase>'
    sucesos: list = []
    _sesiones_del_commit_falsas(monkeypatch, sucesos, lambda s, _i: (1, falla) if s == 'gpu' else (0, _CASOS_VERDES))
    assert PC.puerta_commit(raiz) == 1
    salida = capsys.readouterr().out
    assert len(_lanzadas(sucesos)['gpu']) == 1 and 'se reintenta' not in salida, salida
    assert 'FALLA tests.test_red_gpu::test_y: assert False' in salida


def test_102_rf45_la_puerta_reparte_como_marca_el_conftest(tmp_path):
    """102:RF-45 — la puerta lee las marcas del propio tests/conftest.py (sin importarlo), y cada fichero de tests/ va a
    la sesión «gpu» si y solo si el conftest lo marca ``gpu`` (106:RF-6), salvo los «a_solas»: ninguna prueba sin la
    marca corre en la sesión de la GPU y ninguna con la marca fuera de ella. Lo que una prueba sin la marca reserve de
    CUDA lo sigue atrapando 106:RF-9. Sin conftest legible, una sola sesión, como antes."""
    import conftest

    senales, en_serie = PC.marcas_del_conftest(RAIZ)
    assert senales == tuple(s.lower() for s in conftest.SEÑALES_GPU)
    assert en_serie == {f: r for f, (r, _m) in conftest.EN_SERIE.items()}
    pruebas = [p.relative_to(RAIZ).as_posix() for p in sorted((RAIZ / 'tests').glob('test_*.py'))]
    sesion_de = {f: s for t in PC.sesiones_del_commit(pruebas, RAIZ) for s, fs in t for f in fs}
    assert set(sesion_de) == set(pruebas)
    for prueba in pruebas:
        if en_serie.get(Path(prueba).name) == 'a_solas':
            assert sesion_de[prueba] == PC.SESION_A_SOLAS, prueba
        elif conftest.usa_gpu(RAIZ / prueba):
            assert sesion_de[prueba] == PC.SESION_GPU, prueba
        elif sesion_de[prueba] == PC.SESION_GPU:
            assert prueba.rsplit('/', 1)[-1] in en_serie, f'{prueba} no lleva la marca gpu y va en la sesión de la GPU'
    assert PC.marcas_del_conftest(tmp_path) is None and PC.sesiones_del_commit(['tests/test_x.py'], tmp_path) is None



# ------------------------------------------------- 102:RF-49 a RF-55: la puerta por diferencia tras una suite que cayó

_FALLA_A = '<testcase classname="tests.test_a" name="test_1" time="0.1"><failure message="roto"/></testcase>'
_PYPROJECT_BASE = ('[project]\nname = "x"\ndependencies = ["a==1"]\n\n[tool.pytest.ini_options]\naddopts = ""\n\n'
                   '[tool.convertersmartgrid.capas.modulos]\nmodulo_x = "dominio"\n')


def _repo_diferencia(tmp_path: Path, monkeypatch, rama: str = 'integracion/lote') -> Path:
    """El repositorio de PUERTA-ESPECULATIVA con un módulo, sus pruebas y un pyproject; el commit preparado cambia el
    conftest, así que su puerta corre la suite entera (106:RF-13)."""
    raiz = _arbol_para_la_puerta(tmp_path, monkeypatch)
    _git_t(raiz, 'reset', '-q')
    (raiz / 'src' / 'convertersmartgrid').mkdir(parents=True)
    (raiz / 'src' / 'convertersmartgrid' / 'modulo_x.py').write_text('X = 1\n', encoding='utf-8')
    (raiz / 'tests' / 'test_a.py').write_text('def test_1():\n    pass\n', encoding='utf-8')
    (raiz / 'tests' / 'test_b.py').write_text('from convertersmartgrid import modulo_x\n', encoding='utf-8')
    (raiz / 'tests' / 'test_c.py').write_text('import json\n', encoding='utf-8')
    (raiz / 'pyproject.toml').write_text(_PYPROJECT_BASE, encoding='utf-8')
    _git_t(raiz, 'add', 'src', 'tests/test_a.py', 'tests/test_b.py', 'tests/test_c.py', 'pyproject.toml')
    _git_t(raiz, 'commit', '-q', '-m', 'modulo')
    _git_t(raiz, 'add', 'tests/conftest.py')
    _git_t(raiz, 'branch', '-M', rama)
    return raiz


def _pytest_por_corrida(monkeypatch, corridas: list, estado: dict):
    """El pytest de la puerta: con ``estado['falla']``, tests.test_a::test_1 cae (código 1); ``estado['caida']`` da un
    código nativo sin junit. Cada orden queda en ``corridas``."""
    def correr(cmd, *args, **kwargs):
        if len(cmd) > 2 and list(cmd[1:3]) == ['-m', 'pytest']:
            corridas.append(list(cmd))
            if estado.get('caida'):
                return subprocess.CompletedProcess(cmd, 0xC0000005)
            junit = next(a.split('=', 1)[1] for a in cmd if a.startswith('--junitxml='))
            casos = _CASOS_VERDES + (_FALLA_A if estado.get('falla') else '')
            Path(junit).write_text(f'<testsuites><testsuite>{casos}</testsuite></testsuites>', encoding='utf-8')
            return subprocess.CompletedProcess(cmd, 1 if estado.get('falla') else 0)
        return _RUN_REAL(cmd, *args, **kwargs)

    monkeypatch.setattr(PC.subprocess, 'run', correr)


def _arreglo(raiz: Path, texto: str = 'X = 2\n') -> None:
    (raiz / 'src' / 'convertersmartgrid' / 'modulo_x.py').write_text(texto, encoding='utf-8')
    _git_t(raiz, 'add', 'src/convertersmartgrid/modulo_x.py')


def _suite_que_cae(tmp_path, monkeypatch, rama: str = 'integracion/lote'):
    raiz = _repo_diferencia(tmp_path, monkeypatch, rama)
    corridas: list = []
    estado = {'falla': True}
    _pytest_por_corrida(monkeypatch, corridas, estado)
    assert PC.puerta_commit(raiz) == 1
    assert _ficheros(corridas[-1]) == ['tests'], corridas[-1]
    return raiz, corridas, estado, _git_t(raiz, 'write-tree')


def test_102_rf49_la_suite_entera_que_cae_deja_su_veredicto_con_fallidas(tmp_path, monkeypatch, capsys):
    """102:RF-49 — la puerta del commit corre la suite entera del árbol A y cae: guarda el veredicto de A con fallidas,
    con su lista exacta (nodeids), las omitidas, la rama, la cabeza, la firma de la puerta y de las variables, la fecha
    y el número de pruebas. Hasta el 05-12 no guardaba nada y el arreglo de una prueba repetía los ~100 min."""
    raiz, _corridas, _estado, arbol = _suite_que_cae(tmp_path, monkeypatch)
    ruta = getattr(PC, 'ruta_veredicto_con_fallidas', lambda a, r: r / 'no_existe')(arbol, raiz)
    assert ruta.is_file(), 'la suite entera cayó y no dejó su veredicto con fallidas'
    import json

    datos = json.loads(ruta.read_text(encoding='utf-8'))
    assert datos['arbol'] == arbol and datos['aprobada'] is False and datos['encadenadas'] == 0
    assert datos['fallidas'] == ['tests/test_a.py::test_1'] and datos['omitidas'] == []
    assert datos['rama'] == 'integracion/lote' and datos['cabeza'] == _git_t(raiz, 'rev-parse', 'HEAD')
    assert datos['puerta'] == PC.firma_de_la_puerta() and datos['total'] == 4
    assert datos['variables'] == PC.variables_de_la_firma(raiz, PC._entorno_de_pytest({}))
    assert datos['fecha'] and datos['fecha_suite'] == datos['fecha'] and datos['origen'] == arbol
    assert 'veredicto con fallidas' in capsys.readouterr().out


def test_102_rf49_una_seleccion_con_todos_los_ficheros_es_la_suite_entera(tmp_path, monkeypatch, capsys):
    """102:RF-49 — un commit que toca tantos módulos que su selección nombra cada ``tests/test_*.py`` corre la suite
    entera, aunque repartida en sesiones: si cae, también deja su veredicto con fallidas. El 05-12 el lote 2 eligió así
    sus 638 ficheros, cayó en una prueba de tiempo y no guardó nada, porque solo se reconocía ``['tests']``."""
    raiz = _repo_diferencia(tmp_path, monkeypatch)
    _git_t(raiz, 'reset', '-q', 'tests/conftest.py')       # sin el conftest: la selección es la lista de ficheros
    todas = sorted(f.relative_to(raiz).as_posix() for f in (raiz / 'tests').glob('test_*.py'))
    assert PC.cubre_la_suite_entera(todas, raiz) and PC.cubre_la_suite_entera(['tests'], raiz)
    assert not PC.cubre_la_suite_entera(todas[:-1], raiz)
    monkeypatch.setattr(PC, 'pruebas_del_commit', lambda _f, _r=None: list(todas))
    monkeypatch.setattr(PC, 'sesiones_del_commit', lambda _p, _r=None: None)
    _arreglo(raiz)
    corridas: list = []
    _pytest_por_corrida(monkeypatch, corridas, {'falla': True})
    assert PC.puerta_commit(raiz) == 1
    arbol = _git_t(raiz, 'write-tree')
    assert sorted(_ficheros(corridas[-1])) == todas, corridas[-1]
    assert PC.ruta_veredicto_con_fallidas(arbol, raiz).is_file(), 'la suite entera por ficheros cayó sin veredicto'
    assert 'veredicto con fallidas' in capsys.readouterr().out


def test_102_rf50_rf52_el_arreglo_corre_solo_fallidas_seleccion_del_diff_y_gobierno(tmp_path, monkeypatch, capsys):
    """102:RF-50, 102:RF-52 — el commit siguiente de la misma rama, con el árbol B = A + el arreglo, corre exactamente
    las fallidas de A, la selección normal de los ficheros del diff A→B y las de gobierno; aprueba y dice qué
    veredicto reutilizó, cuántas fallidas tenía y cuántas pruebas corrió."""
    raiz, corridas, estado, arbol = _suite_que_cae(tmp_path, monkeypatch)
    _arreglo(raiz)
    estado['falla'] = False
    capsys.readouterr()
    assert PC.puerta_commit(raiz) == 0
    salida = capsys.readouterr().out
    corrida = _ficheros(corridas[-1])
    esperadas = PC.pruebas_del_commit(['src/convertersmartgrid/modulo_x.py'], raiz) + ['tests/test_a.py::test_1']
    assert 'tests/test_b.py' in esperadas and 'tests/test_c.py' not in esperadas
    assert sorted(corrida) == sorted(esperadas) and len(corrida) == len(set(corrida)), corrida
    assert f'fallidas_{arbol}.json' in salida and '1 fallidas' in salida and 'corrió 3 pruebas' in salida, salida


def test_102_rf58_una_seleccion_que_cae_no_se_repite_entera(tmp_path, monkeypatch):
    """102:RF-58 — el 19-12 un commit de 572 ficheros de prueba cayó en una y su arreglo repitió las 2 h: corre las
    fallidas, la selección del diff y lo que el commit nuevo pide y aquella corrida no probó; nada más."""
    import json

    raiz = _repo_diferencia(tmp_path, monkeypatch)
    _git_t(raiz, 'reset', '-q', 'tests/conftest.py')
    _arreglo(raiz)
    corridas: list = []
    estado = {'falla': True}
    _pytest_por_corrida(monkeypatch, corridas, estado)
    monkeypatch.setattr(PC, 'sesiones_del_commit', lambda _p, _r=None: None)
    normal = PC.pruebas_del_commit
    pedidas = ['tests/test_a.py', 'tests/test_b.py']
    monkeypatch.setattr(PC, 'pruebas_del_commit', lambda f, r=None: (
        list(pedidas) if 'src/convertersmartgrid/modulo_x.py' in list(f) else normal(f, raiz)))
    assert PC.puerta_commit(raiz) == 1
    datos = json.loads(PC.ruta_veredicto_con_fallidas(_git_t(raiz, 'write-tree'), raiz).read_text(encoding='utf-8'))
    assert datos['seleccion'] == sorted(pedidas) and datos['fallidas'] == ['tests/test_a.py::test_1']
    (raiz / 'nota.txt').write_text('arreglo', encoding='utf-8')          # el diff A→B no toca el módulo
    _git_t(raiz, 'add', 'nota.txt')
    pedidas.append('tests/test_c.py')                                    # lo que el commit nuevo pide y A no probó
    estado['falla'] = False
    assert PC.puerta_commit(raiz) == 0
    corrida = _ficheros(corridas[-1])
    assert 'tests/test_a.py::test_1' in corrida and 'tests/test_c.py' in corrida, corrida
    assert 'tests/test_b.py' not in corrida and 'tests/test_a.py' not in corrida, corrida


def test_102_rf50_las_fallidas_cuyo_fichero_ya_corre_no_se_repiten(tmp_path, monkeypatch):
    """102:RF-50 — si el diff toca el fichero de una fallida, ese fichero corre entero y su nodeid no se repite."""
    raiz, corridas, estado, _arbol = _suite_que_cae(tmp_path, monkeypatch)
    (raiz / 'tests' / 'test_a.py').write_text('def test_1():\n    assert True\n', encoding='utf-8')
    _git_t(raiz, 'add', 'tests/test_a.py')
    estado['falla'] = False
    assert PC.puerta_commit(raiz) == 0
    corrida = _ficheros(corridas[-1])
    assert 'tests/test_a.py' in corrida and 'tests/test_a.py::test_1' not in corrida, corrida


def _cambiar(caso: str, raiz: Path, monkeypatch, arbol: str) -> None:
    import json
    from datetime import datetime, timedelta

    if caso == 'otra_rama':
        _git_t(raiz, 'branch', '-M', 'otra/rama')
    elif caso == 'main':
        _git_t(raiz, 'branch', '-M', 'main')
    elif caso == 'otra_cabeza':
        nueva = _git_t(raiz, 'commit-tree', 'HEAD^{tree}', '-p', 'HEAD', '-m', 'otro')
        _git_t(raiz, 'update-ref', 'HEAD', nueva)
    elif caso == 'otra_firma':
        monkeypatch.setattr(PC, 'firma_de_la_puerta', lambda: '0' * 64)
    elif caso == 'otras_variables':
        monkeypatch.setenv('CSG_RED', str(raiz))
    elif caso == 'fuera_de_plazo':
        ruta = PC.ruta_veredicto_con_fallidas(arbol, raiz)
        datos = json.loads(ruta.read_text(encoding='utf-8'))
        viejo = (datetime.now().astimezone() - timedelta(hours=PC.HORAS_VEREDICTO_ARBOL + 1)).isoformat()
        datos['fecha'] = datos['fecha_suite'] = viejo
        ruta.write_text(json.dumps(datos), encoding='utf-8')
    elif caso == 'conftest_en_el_diff':
        (raiz / 'tests' / 'conftest.py').write_text('# otro cambio común\n', encoding='utf-8')
        _git_t(raiz, 'add', 'tests/conftest.py')
    elif caso == 'dependencias':
        (raiz / 'pyproject.toml').write_text(_PYPROJECT_BASE.replace('a==1', 'a==2'), encoding='utf-8')
        _git_t(raiz, 'add', 'pyproject.toml')
    elif caso == 'config_de_pytest':
        (raiz / 'pyproject.toml').write_text(_PYPROJECT_BASE.replace('addopts = ""', 'addopts = "-x"'), encoding='utf-8')
        _git_t(raiz, 'add', 'pyproject.toml')
    elif caso == 'requirements':
        (raiz / 'requirements.txt').write_text('a==2\n', encoding='utf-8')
        _git_t(raiz, 'add', 'requirements.txt')


@pytest.mark.parametrize('caso', ['otra_rama', 'main', 'otra_cabeza', 'otra_firma', 'otras_variables', 'fuera_de_plazo',
                                  'conftest_en_el_diff', 'dependencias', 'config_de_pytest', 'requirements'])
def test_102_rf50_rf51_rf54_ante_cualquier_duda_corre_la_suite_entera(tmp_path, monkeypatch, capsys, caso):
    """102:RF-50, 102:RF-51, 102:RF-54 — no hay diferencia en otra rama (ni en main), con otra cabeza, otra firma de la
    puerta, otras variables o fuera de plazo; ni cuando el diff A→B cambia el conftest, las dependencias o la
    configuración de pytest del pyproject, o un requirements: la suite entera otra vez."""
    raiz, corridas, estado, arbol = _suite_que_cae(tmp_path, monkeypatch)
    _arreglo(raiz)
    _cambiar(caso, raiz, monkeypatch, arbol)
    estado['falla'] = False
    capsys.readouterr()
    assert PC.puerta_commit(raiz) == 0
    assert _ficheros(corridas[-1]) == ['tests'], f'{caso}: {_ficheros(corridas[-1])}'


def test_102_rf51_la_tabla_de_capas_no_obliga_a_la_suite_entera(tmp_path, monkeypatch):
    """102:RF-51 — un pyproject que en el diff A→B solo cambia la tabla de capas no obliga a la suite entera: corre la
    diferencia, con las estructurales de las capas."""
    raiz, corridas, estado, _arbol = _suite_que_cae(tmp_path, monkeypatch)
    (raiz / 'pyproject.toml').write_text(_PYPROJECT_BASE + 'modulo_y = "dominio"\n', encoding='utf-8')
    _git_t(raiz, 'add', 'pyproject.toml')
    estado['falla'] = False
    assert PC.puerta_commit(raiz) == 0
    corrida = _ficheros(corridas[-1])
    assert corrida != ['tests'] and 'tests/test_a.py::test_1' in corrida and 'tests/test_capas.py' in corrida, corrida


def test_102_rf53_la_diferencia_se_encadena_como_mucho_n_veces(tmp_path, monkeypatch):
    """102:RF-53 — una diferencia que vuelve a caer deja el veredicto de su árbol, encadenado; tras
    MAX_DIFERENCIAS_ENCADENADAS diferencias desde la suite entera, la siguiente es otra suite entera."""
    import json

    raiz, corridas, _estado, _arbol = _suite_que_cae(tmp_path, monkeypatch)
    maximo = getattr(PC, 'MAX_DIFERENCIAS_ENCADENADAS', 0)
    assert maximo == 3
    for vez in range(1, maximo + 1):
        _arreglo(raiz, f'X = {vez + 10}\n')
        assert PC.puerta_commit(raiz) == 1
        corrida = _ficheros(corridas[-1])
        assert corrida != ['tests'] and 'tests/test_a.py::test_1' in corrida, (vez, corrida)
        datos = json.loads(PC.ruta_veredicto_con_fallidas(_git_t(raiz, 'write-tree'), raiz).read_text(encoding='utf-8'))
        assert datos['encadenadas'] == vez and datos['fallidas'] == ['tests/test_a.py::test_1'], datos
    _arreglo(raiz, 'X = 99\n')
    assert PC.puerta_commit(raiz) == 1
    assert _ficheros(corridas[-1]) == ['tests'], corridas[-1]


def test_102_rf54_un_veredicto_con_fallidas_nunca_aprueba(tmp_path, monkeypatch):
    """102:RF-54 — el veredicto con fallidas no vale como aprobado: ni para el veredicto de árbol (RF-11) ni para el
    mismo árbol sin cambios, que corre otra vez sus fallidas y cae si siguen fallando."""
    raiz, corridas, _estado, arbol = _suite_que_cae(tmp_path, monkeypatch)
    datos, motivo = PC.veredicto_de_arbol(arbol, raiz, PC._entorno_de_pytest({}))
    assert datos is None and motivo, motivo
    assert PC.puerta_commit(raiz) == 1
    corrida = _ficheros(corridas[-1])
    assert corrida != ['tests'] and 'tests/test_a.py::test_1' in corrida, corrida


def test_102_rf54_la_subida_a_main_no_usa_la_diferencia(tmp_path, monkeypatch):
    """102:RF-54 — la subida a main corre la suite completa aunque haya un veredicto con fallidas de la rama."""
    raiz, corridas, estado, _arbol = _suite_que_cae(tmp_path, monkeypatch)
    _git_t(raiz, 'commit', '-q', '-m', 'conftest')

    def prohibida(*_a, **_k):
        raise AssertionError('la subida consultó la diferencia')

    monkeypatch.setattr(PC, 'veredicto_con_fallidas', prohibida, raising=False)
    estado['falla'] = False
    PC.puerta_push([_git_t(raiz, 'rev-parse', 'HEAD')], raiz)
    assert _ficheros(corridas[-1]) == [], corridas[-1]


def test_102_rf55_sin_junit_o_con_la_sesion_caida_no_hay_veredicto_con_fallidas(tmp_path, monkeypatch):
    """102:RF-55 — una suite entera que muere sin junit (dos veces, 102:RF-47) no deja veredicto con fallidas: no hay
    lista exacta de fallidas que volver a correr."""
    raiz = _repo_diferencia(tmp_path, monkeypatch)
    corridas: list = []
    _pytest_por_corrida(monkeypatch, corridas, {'caida': True})
    assert PC.puerta_commit(raiz) == 1
    assert len(corridas) == 2, corridas
    carpeta = PC._carpeta_resultados(raiz)
    assert not list(carpeta.glob('fallidas_*.json')) if carpeta.is_dir() else True


def _repo_con_gobierno(tmp_path: Path) -> Path:
    raiz = tmp_path / 'principal'
    raiz.mkdir()
    _git_repo(raiz)
    (raiz / 'tests').mkdir()
    (raiz / PC.GOBIERNO[0]).write_text('def test_x():\n    pass\n', encoding='utf-8')
    return raiz


def _omitida(vistos):
    def falso(pruebas, entorno, *a, **k):
        vistos.update(entorno)
        return {'total': 2, 'fallidas': [], 'omitidas': [{'prueba': 't::z', 'motivo': 'CSG_RED_SISTEMA'}]}
    return falso


def test_102_rf56_con_el_fichero_de_variables_el_commit_corre_con_ellas_y_una_omitida_lo_detiene(
        tmp_path, monkeypatch, capsys):
    """102:RF-56 — el 2026-12-06 la puerta de un commit omitió dos pruebas con los datos reales en el equipo."""
    import json
    raiz = _repo_con_gobierno(tmp_path)
    (raiz / 'config').mkdir()
    (raiz / PC.FICHERO_VARIABLES).write_text(json.dumps({'variables': {'CSG_RED_SISTEMA': str(tmp_path)}}),
                                             encoding='utf-8')
    monkeypatch.delenv('CSG_RED_SISTEMA', raising=False)
    vistos: dict = {}
    monkeypatch.setattr(PC, '_pytest', _omitida(vistos))
    assert PC.puerta_commit(raiz) == 1
    assert vistos.get('CSG_RED_SISTEMA') == str(tmp_path)
    assert 'OMITIDA t::z' in capsys.readouterr().out


def test_102_rf56_sin_fichero_de_variables_el_commit_tolera_la_omitida(tmp_path, monkeypatch):
    """102:RF-56 — sin datos reales en la máquina (la CI, otro clon), la puerta del commit queda como estaba."""
    raiz = _repo_con_gobierno(tmp_path)
    monkeypatch.setattr(PC, '_pytest', _omitida({}))
    assert PC.puerta_commit(raiz) == 0


def test_102_rf56_un_worktree_sin_fichero_usa_el_del_arbol_principal(tmp_path):
    """102:RF-56 — el fichero, fuera de git, solo está en el árbol principal; el worktree lo encuentra."""
    raiz = _repo_con_gobierno(tmp_path)
    (raiz / 'config').mkdir()
    (raiz / PC.FICHERO_VARIABLES).write_text('{"variables": {}}', encoding='utf-8')
    otro = tmp_path / 'wt'
    subprocess.run(['git', 'worktree', 'add', '-q', str(otro)], cwd=raiz, check=True)
    assert PC.fichero_de_variables(otro).resolve() == (raiz / PC.FICHERO_VARIABLES).resolve()
    assert PC.fichero_de_variables(raiz) == raiz / PC.FICHERO_VARIABLES

def test_102_rf57_la_omitida_con_excepcion_no_detiene_el_commit_y_las_demas_si(capsys):
    """102:RF-57 — usuario, 2026-12-06: «Sí, commit ya». La concordancia de la 082:RF-18, sin variantes suficientes, no
    detiene el commit y se dice con su excepción; cualquier otra omitida con los datos reales lo sigue deteniendo."""
    concordancia = 'tests.test_concordancia_oraculo::test_082_rf18_concordancia_con_la_evidencia_real'
    assert concordancia in PC.OMITIDAS_CON_EXCEPCION
    solo_ella = {'total': 3, 'fallidas': [], 'omitidas': [{'prueba': concordancia, 'motivo': 'CSG_CONCORDANCIA_OBRAS'}]}
    assert PC._informar(solo_ella, omitidas_cuentan=True, excepciones=PC.OMITIDAS_CON_EXCEPCION) is True
    assert 'OMITIDA CON EXCEPCIÓN ' + concordancia in capsys.readouterr().out
    con_otra = {**solo_ella, 'omitidas': [*solo_ella['omitidas'], {'prueba': 't::z', 'motivo': 'CSG_RED_SISTEMA'}]}
    assert PC._informar(con_otra, omitidas_cuentan=True, excepciones=PC.OMITIDAS_CON_EXCEPCION) is False
    # La subida a main no pasa excepciones: allí la misma omitida la detiene (RF-18).
    assert PC._informar(solo_ella, omitidas_cuentan=True) is False

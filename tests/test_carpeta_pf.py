"""Carpeta de DIgSILENT donde quedan los proyectos importados desde DGS (spec 005)."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

from convertersmartgrid.adaptadores.carpeta_pf import (
    CLAVE_PERFIL,
    NOMBRE_POR_DEFECTO,
    CarpetaError,
    nombre_de_perfil,
    validar_nombre,
)

RAIZ = Path(__file__).resolve().parents[1]


def _perfil(tmp_path: Path, datos) -> Path:
    ruta = tmp_path / 'perfil_empresa.json'
    ruta.write_text(datos if isinstance(datos, str) else json.dumps(datos), encoding='utf-8')
    return ruta


# --------------------------------------------------------------------------- nombre
def test_nombre_del_perfil(tmp_path):
    """005:RF-2 — el nombre de la carpeta sale del perfil de empresa."""
    ruta = _perfil(tmp_path, {CLAVE_PERFIL: 'Red de la empresa'})
    assert nombre_de_perfil(ruta) == 'Red de la empresa'


def test_nombre_del_perfil_sin_espacios_sobrantes(tmp_path):
    """005:RF-2 — los espacios de los extremos no forman parte del nombre."""
    ruta = _perfil(tmp_path, {CLAVE_PERFIL: '  Red  '})
    assert nombre_de_perfil(ruta) == 'Red'


@pytest.mark.parametrize('datos', [None, {}, {CLAVE_PERFIL: None}, {'otra_clave': 'x'}])
def test_nombre_por_defecto(tmp_path, datos):
    """005:RF-3 — sin perfil o sin la clave, la carpeta es «ConverterSmartGrid»."""
    ruta = tmp_path / 'no_existe.json' if datos is None else _perfil(tmp_path, datos)
    assert nombre_de_perfil(ruta) == NOMBRE_POR_DEFECTO == 'ConverterSmartGrid'


@pytest.mark.parametrize('malo', ['', '   ', 'x' * 41, 'a/b', 'a\\b', 'a.b', 'a:b', 'a*b',
                                  'a?b', 'a"b', 'a<b', 'a>b', 'a|b', 'a\nb'])
def test_nombre_invalido(malo):
    """005:RF-4 — un nombre vacío, largo o con caracteres no admitidos se rechaza y se nombra."""
    with pytest.raises(CarpetaError) as exc:
        validar_nombre(malo)
    assert repr(malo) in str(exc.value)


def test_nombre_de_40_caracteres_es_valido():
    """005:RF-4 — 40 caracteres es el máximo que admite DIgSILENT, y vale."""
    assert validar_nombre('x' * 40) == 'x' * 40


@pytest.mark.parametrize('malo', [{CLAVE_PERFIL: ''}, {CLAVE_PERFIL: 'a/b'}, {CLAVE_PERFIL: 7}])
def test_perfil_con_nombre_invalido(tmp_path, malo):
    """005:RF-4 — el perfil con un nombre inválido se rechaza al leerlo, sin abrir DIgSILENT."""
    with pytest.raises(CarpetaError):
        nombre_de_perfil(_perfil(tmp_path, malo))


@pytest.mark.parametrize('roto', ['{no es json', '["lista"]'])
def test_perfil_ilegible(tmp_path, roto):
    """005:RF-4 — un perfil que no es un objeto JSON se rechaza con un error que nombra el fichero."""
    ruta = _perfil(tmp_path, roto)
    with pytest.raises(CarpetaError) as exc:
        nombre_de_perfil(ruta)
    assert ruta.name in str(exc.value)


def test_ejemplo_del_perfil_es_valido():
    """005:RF-2 — el ejemplo versionado se lee y no lleva el nombre de ninguna empresa."""
    ejemplo = RAIZ / 'config' / 'perfil_empresa.example.json'
    assert nombre_de_perfil(ejemplo) == NOMBRE_POR_DEFECTO


# --------------------------------------------------------------------------- universal
def test_codigo_sin_carpeta_de_una_empresa():
    """005:RF-3 — ni el núcleo ni los guiones fijan la carpeta de una empresa (constitución P13)."""
    hallados = [
        str(f.relative_to(RAIZ))
        for carpeta in ('src', 'tools', 'frontend/src')
        for f in (RAIZ / carpeta).rglob('*')
        if f.suffix in {'.py', '.ts', '.tsx'}
        and 'sistemaeletricoeld' in f.read_text(encoding='utf-8', errors='ignore').lower()
    ]
    assert hallados == []


@pytest.mark.skipif(shutil.which('git') is None, reason='sin git')
def test_perfil_de_la_empresa_fuera_de_git():
    """005:RF-2 — el perfil local de la empresa no se versiona; el ejemplo sí."""
    def ignorado(rel: str) -> bool:
        return subprocess.run(['git', 'check-ignore', '-q', rel], cwd=RAIZ).returncode == 0

    assert ignorado('config/perfil_empresa.json')
    assert not ignorado('config/perfil_empresa.example.json')


# --------------------------------------------------------------------------- doble
# El doble de tests/fake_pf.py es lo único que ven estas pruebas de DIgSILENT: si imita
# mal la API, todo lo demás pasa sin probar nada. Estas fijan lo que se le pide.
def _importar(app, nombre):
    com = app.usuario.CreateObject('ComImport', 'imp')
    app.DefineTransferAttributes('ComImport', 'iopt_prj,targname,dgsFormat,fFile')
    com.SetAttributes([0, nombre, 'DGS File', 'x.dgs'])
    return com.Execute()


def test_doble_importa_en_la_raiz_del_usuario():
    from fake_pf import App

    app = App()
    assert _importar(app, 'SI293') == 0
    assert [p.loc_name for p in app.usuario.GetContents('*.IntPrj')] == ['SI293']
    assert _importar(app, 'SI293') == 1          # no crea dos con el mismo nombre


def test_doble_mueve_borra_y_activa():
    from fake_pf import App

    app = App()
    _importar(app, 'SI293')
    prj = app.importados[0]
    carpeta = app.usuario.CreateObject('IntFolder', 'Carpeta')
    assert carpeta.Move(prj) == 0
    assert prj.GetParent() is carpeta and app.usuario.GetContents('*.IntPrj') == []
    assert app.ActivateProject('SI293') == 1     # por nombre solo mira la raíz
    assert prj.Activate() == 0 and app.GetActiveProject() is prj
    app.fallar_mover = True
    assert app.usuario.Move(prj) == 1 and prj.GetParent() is carpeta
    assert prj.Delete() == 0 and carpeta.GetContents() == [] and app.GetActiveProject() is None


# --------------------------------------------------------------------------- árbol
import os
import random

from convertersmartgrid.adaptadores.carpeta_pf import (
    asegurar_carpeta,
    buscar_carpeta,
    nombre_libre,
    proyecto_por_ruta,
    proyectos_de,
)

SEMILLA = int(os.environ.get('CSG_SCALE_SEED') or random.SystemRandom().randrange(10**6))


def _app():
    from fake_pf import App

    return App()


def _proyecto(app, padre, nombre, **kw):
    from fake_pf import nuevo_proyecto

    return nuevo_proyecto(app, padre, nombre, **kw)


def _intocable(prj):
    """Hace que leer el contenido del proyecto falle: RF-13 no lo puede abrir."""
    def prohibido(*_a, **_k):
        raise AssertionError(f'se abrió el proyecto {prj.loc_name}')
    object.__setattr__(prj, 'GetContents', prohibido)
    return prj


def test_buscar_carpeta_solo_carpetas_de_la_raiz():
    """005:RF-1 — la carpeta es una IntFolder de la raíz del usuario, no otro objeto con su nombre."""
    app = _app()
    _proyecto(app, app.usuario, 'Red')                 # un proyecto que se llama igual
    assert buscar_carpeta(app.usuario, 'Red') is None
    otra = app.usuario.CreateObject('IntFolder', 'Otra')
    otra.CreateObject('IntFolder', 'Red')              # una subcarpeta tampoco vale
    assert buscar_carpeta(app.usuario, 'Red') is None
    carpeta = app.usuario.CreateObject('IntFolder', 'Red')
    assert buscar_carpeta(app.usuario, 'Red') is carpeta


def test_asegurar_carpeta_la_crea_una_vez():
    """005:RF-5 — si no existe, se crea en la raíz del usuario; si existe, se reutiliza."""
    app = _app()
    carpeta = asegurar_carpeta(app.usuario, 'Red')
    assert carpeta.GetClassName() == 'IntFolder' and carpeta.GetParent() is app.usuario
    assert asegurar_carpeta(app.usuario, 'Red') is carpeta
    assert len(app.usuario.GetContents('*.IntFolder')) == 1


def test_asegurar_carpeta_que_no_se_puede_crear():
    """005:RF-9 — si DIgSILENT no crea la carpeta, el error la nombra."""
    from convertersmartgrid.adaptadores.carpeta_pf import CarpetaError

    app = _app()
    object.__setattr__(app.usuario, 'CreateObject', lambda *_a: None)
    with pytest.raises(CarpetaError, match='Red'):
        asegurar_carpeta(app.usuario, 'Red')


def test_nombre_libre_con_sufijos():
    """005:RF-7 — si el nombre está ocupado en la carpeta, el primero libre de _2, _3…"""
    app = _app()
    carpeta = app.usuario.CreateObject('IntFolder', 'Red')
    assert nombre_libre(carpeta, 'SI293') == 'SI293'
    _proyecto(app, carpeta, 'SI293')
    assert nombre_libre(carpeta, 'SI293') == 'SI293_2'
    _proyecto(app, carpeta, 'si293_2')                 # DIgSILENT no distingue mayúsculas
    assert nombre_libre(carpeta, 'SI293') == 'SI293_3'
    _proyecto(app, app.usuario, 'OTRO')                # la raíz no cuenta (RF-20)
    assert nombre_libre(carpeta, 'OTRO') == 'OTRO'


def test_nombre_libre_no_pasa_de_40():
    """005:RF-7 — con el sufijo, el nombre sigue cabiendo en 40 caracteres."""
    app = _app()
    carpeta = app.usuario.CreateObject('IntFolder', 'Red')
    largo = 'x' * 40
    _proyecto(app, carpeta, largo)
    libre = nombre_libre(carpeta, largo)
    assert libre == 'x' * 38 + '_2' and len(libre) == 40



def test_107_rf240_un_nombre_libre_de_mas_de_40_tambien_se_corta():
    """107:RF-240 — libre o no, el nombre cabe en los 40 caracteres de DIgSILENT; libre y largo se devolvía entero."""
    app = _app()
    carpeta = app.usuario.CreateObject('IntFolder', 'Red')
    largo = 'BD PI 25-29 SEIN-GRT - AD0_b941f1045a_csg'
    assert nombre_libre(carpeta, largo) == largo[:40]
    _proyecto(app, carpeta, largo[:40])
    libre = nombre_libre(carpeta, largo)
    assert libre == largo[:38] + '_2' and len(libre) == 40

def test_proyectos_de_con_subcarpetas_sorteadas():
    """005:RF-12 — cada proyecto con su ruta relativa, en subcarpetas sorteadas a varios niveles."""
    rng = random.Random(SEMILLA)
    app = _app()
    raiz = app.usuario.CreateObject('IntFolder', 'Red')
    esperado = []

    def poblar(carpeta, prefijo, nivel):
        for i in range(rng.randint(0, 4)):
            nombre = f'P{nivel}_{i}'
            _intocable(_proyecto(app, carpeta, nombre))
            esperado.append('/'.join([*prefijo, nombre]))
        if nivel < 3:
            for j in range(rng.randint(0, 3)):
                sub = carpeta.CreateObject('IntFolder', f'S{nivel}_{j}')
                poblar(sub, [*prefijo, sub.loc_name], nivel + 1)

    poblar(raiz, [], 0)
    rutas = [ruta for ruta, _prj in proyectos_de(raiz)]
    assert rutas == sorted(esperado, key=str.lower), f'semilla {SEMILLA}'


def test_proyectos_de_no_abre_ningun_proyecto():
    """005:RF-13 — busca proyectos en las subcarpetas sin entrar en ningún proyecto."""
    app = _app()
    raiz = app.usuario.CreateObject('IntFolder', 'Red')
    sub = raiz.CreateObject('IntFolder', '2026-10')
    _intocable(_proyecto(app, raiz, 'A'))
    _intocable(_proyecto(app, sub, 'B'))
    assert [r for r, _ in proyectos_de(raiz)] == ['2026-10/B', 'A']


def test_mismo_nombre_en_dos_subcarpetas():
    """005:RF-16 — dos proyectos con el mismo nombre en subcarpetas distintas son dos rutas."""
    app = _app()
    raiz = app.usuario.CreateObject('IntFolder', 'Red')
    a = _proyecto(app, raiz.CreateObject('IntFolder', 'Junio'), 'SI293')
    b = _proyecto(app, raiz.CreateObject('IntFolder', 'Julio'), 'SI293')
    assert [r for r, _ in proyectos_de(raiz)] == ['Julio/SI293', 'Junio/SI293']
    assert proyecto_por_ruta(raiz, 'Junio/SI293') is a
    assert proyecto_por_ruta(raiz, 'Julio/SI293') is b
    assert proyecto_por_ruta(raiz, 'SI293') is None
    assert proyecto_por_ruta(raiz, 'Agosto/SI293') is None


# --------------------------------------------------------------------------- alimentadores
from convertersmartgrid.adaptadores.carpeta_pf import alimentadores_de


def _carpeta_de(prj, tipo):
    return next(h for h in prj.GetContents('*.IntPrjfolder', 1) if getattr(h, 'iopt_typ', '') == tipo)


def _busqueda_completa(prj):
    """La búsqueda de antes de la spec 005 (``alimentadores_de`` de ``tools/pf_proyectos.py``):
    todo el árbol del proyecto, y sus ``ElmNet`` si no tiene ningún ``ElmFeeder``."""
    nombres = {f.loc_name for f in prj.GetContents('*.ElmFeeder', 1)}
    if not nombres:
        nombres = {n.loc_name for n in prj.GetContents('*.ElmNet', 1)
                   if 'summary' not in n.loc_name.lower()}
    return sorted(nombres)


def test_alimentadores_solo_en_los_datos_de_red():
    """005:RF-17 — no abre casos de estudio ni bibliotecas para buscar alimentadores."""
    app = _app()
    prj = _proyecto(app, app.usuario, 'P', alimentadores=('F2', 'F1'))
    for carpeta in [_carpeta_de(prj, 'study'), _carpeta_de(prj, 'lib')]:
        _intocable(carpeta)
    assert alimentadores_de(prj) == (['F1', 'F2'], None)


def test_alimentadores_sin_datos_de_red():
    """005:RF-18 — un proyecto sin datos de red se busca entero, y se anota."""
    app = _app()
    prj = _proyecto(app, app.usuario, 'Manual', alimentadores=('F1',), con_datos_de_red=False)
    feeders, nota = alimentadores_de(prj)
    assert feeders == ['F1']
    assert nota and 'Manual' in nota and 'datos de red' in nota


def test_alimentadores_misma_lista_que_la_busqueda_completa():
    """005:RF-19 — con datos de red, la misma lista que buscando en todo el proyecto."""
    rng = random.Random(SEMILLA)
    app = _app()
    for k in range(rng.randint(1, 6)):
        nombres = tuple(f'F{rng.randrange(1000)}' for _ in range(rng.randint(0, 30)))
        prj = _proyecto(app, app.usuario, f'P{k}', alimentadores=nombres)
        assert alimentadores_de(prj) == (_busqueda_completa(prj), None), f'semilla {SEMILLA}'


def test_alimentadores_de_un_proyecto_sin_elmfeeder():
    """005:RF-17 — sin ElmFeeder, se muestran sus redes (regla de la spec 004), sin la de resumen."""
    app = _app()
    prj = _proyecto(app, app.usuario, 'P', alimentadores=())
    datos = _carpeta_de(prj, 'netdat')
    datos.CreateObject('ElmNet', 'Summary Grid')
    datos.CreateObject('ElmNet', 'Norte')
    assert alimentadores_de(prj) == (['Norte', 'Red'], None)


# --------------------------------------------------------------------------- importación
def _mod_aceptacion():
    import importlib.util

    ruta = RAIZ / 'tools' / 'powerfactory_acceptance.py'
    spec = importlib.util.spec_from_file_location('powerfactory_acceptance', ruta)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def dgs(tmp_path):
    ruta = tmp_path / 'SI293.dgs'
    ruta.write_text('DGS', encoding='ascii')
    return ruta


def _proyectos_en(objeto):
    return sorted(p.loc_name for p in objeto.GetContents('*.IntPrj'))


def test_importa_dentro_de_la_carpeta(dgs):
    """005:RF-6 — el proyecto importado queda en la carpeta, no en la raíz, y activo."""
    app = _app()
    info = _mod_aceptacion().import_dgs_file(app, dgs, project_name='SI293', carpeta='Red')
    carpeta = buscar_carpeta(app.usuario, 'Red')
    assert info['ok'] and info['errors'] == []
    assert _proyectos_en(carpeta) == ['SI293'] and _proyectos_en(app.usuario) == []
    assert app.GetActiveProject() is proyecto_por_ruta(carpeta, 'SI293')
    assert (info['project_name'], info['project_folder'], info['project_path']) == ('SI293', 'Red', 'SI293')


def test_crea_la_carpeta_antes_de_importar(dgs):
    """005:RF-5 — sin carpeta, se crea en la raíz del usuario antes de ComImport."""
    app = _app()
    app.fallar_importacion = True
    info = _mod_aceptacion().import_dgs_file(app, dgs, carpeta='Red')
    assert not info['ok']
    assert buscar_carpeta(app.usuario, 'Red') is not None


def test_nombre_ocupado_en_la_carpeta(dgs):
    """005:RF-7 — con el nombre ocupado se importa con el primero libre y se avisa."""
    app = _app()
    carpeta = app.usuario.CreateObject('IntFolder', 'Red')
    _proyecto(app, carpeta, 'SI293')
    mod = _mod_aceptacion()
    info = mod.import_dgs_file(app, dgs, project_name='SI293', carpeta='Red')
    assert info['ok'] and info['project_name'] == 'SI293_2'
    assert any('SI293_2' in aviso for aviso in info['warnings'])
    info = mod.import_dgs_file(app, dgs, project_name='SI293', carpeta='Red')
    assert info['project_name'] == 'SI293_3'
    assert _proyectos_en(carpeta) == ['SI293', 'SI293_2', 'SI293_3']


def test_no_toca_los_proyectos_existentes(dgs):
    """005:RF-8 — importar no borra, sobrescribe ni mueve un proyecto que ya existía."""
    app = _app()
    carpeta = app.usuario.CreateObject('IntFolder', 'Red')
    previos = [_proyecto(app, carpeta, 'SI293'), _proyecto(app, app.usuario, 'SI293')]
    padres = [p.GetParent() for p in previos]
    _mod_aceptacion().import_dgs_file(app, dgs, project_name='SI293', carpeta='Red')
    assert [p.GetParent() for p in previos] == padres
    assert not any(p in app.borrados for p in previos)
    assert all(obj not in previos for obj, _destino in app.movidos)


def test_los_anteriores_se_quedan_en_la_raiz(dgs):
    """005:RF-20 — los proyectos de la raíz, importados antes, siguen en la raíz."""
    app = _app()
    _proyecto(app, app.usuario, 'Antiguo')
    _mod_aceptacion().import_dgs_file(app, dgs, project_name='SI293', carpeta='Red')
    assert _proyectos_en(app.usuario) == ['Antiguo']


def test_si_no_se_puede_mover_no_queda_en_la_raiz(dgs):
    """005:RF-9 — si no se puede mover a la carpeta, falla nombrándola y no deja el proyecto."""
    app = _app()
    _proyecto(app, app.usuario, 'Antiguo')
    app.fallar_mover = True
    info = _mod_aceptacion().import_dgs_file(app, dgs, project_name='SI293', carpeta='Red')
    assert not info['ok'] and any("'Red'" in e for e in info['errors'])
    assert _proyectos_en(app.usuario) == ['Antiguo']
    assert _proyectos_en(buscar_carpeta(app.usuario, 'Red')) == []


def test_carpeta_del_perfil_por_defecto(dgs, tmp_path, monkeypatch):
    """005:RF-2 — sin carpeta explícita, la importación usa la del perfil de empresa."""
    import convertersmartgrid.adaptadores.carpeta_pf as cpf

    monkeypatch.setattr(cpf, 'ruta_perfil', lambda: _perfil(tmp_path, {CLAVE_PERFIL: 'Empresa'}))
    app = _app()
    info = _mod_aceptacion().import_dgs_file(app, dgs, project_name='SI293')
    assert info['ok'] and info['project_folder'] == 'Empresa'
    assert _proyectos_en(buscar_carpeta(app.usuario, 'Empresa')) == ['SI293']


def test_carpeta_invalida_no_abre_nada(dgs):
    """005:RF-4 — un nombre de carpeta inválido falla sin crear nada en DIgSILENT."""
    app = _app()
    info = _mod_aceptacion().import_dgs_file(app, dgs, carpeta='a/b')
    assert not info['ok'] and "'a/b'" in info['errors'][0]
    assert app.creados == [] and app.importados == []


# --------------------------------------------------------------------------- guiones
import ast
import sys

from convertersmartgrid.adaptadores.carpeta_pf import activar_proyecto

GUIONES_QUE_IMPORTAN = ('powerfactory_acceptance.py', 'build_system_grid.py',
                        'convertir_grupos_mdb.py', 'prueba_representacion.py',
                        'run_one_study.py')


def _llamadas(fichero: Path, funcion: str) -> list[ast.Call]:
    arbol = ast.parse(fichero.read_text(encoding='utf-8'))
    return [n for n in ast.walk(arbol) if isinstance(n, ast.Call)
            and getattr(n.func, 'id', getattr(n.func, 'attr', None)) == funcion]


@pytest.mark.parametrize('guion', GUIONES_QUE_IMPORTAN)
def test_cada_guion_importa_en_la_carpeta(guion):
    """005:RF-10 — toda importación de los guiones pasa la carpeta y la ofrece en --pf-carpeta."""
    ruta = RAIZ / 'tools' / guion
    llamadas = _llamadas(ruta, 'import_dgs_file')
    assert llamadas, f'{guion} ya no importa: actualice la lista'
    assert all(any(k.arg == 'carpeta' for k in c.keywords) for c in llamadas), guion
    assert "'--pf-carpeta'" in ruta.read_text(encoding='utf-8')


@pytest.mark.parametrize('guion', [*GUIONES_QUE_IMPORTAN, 'base_scenario.py',
                                   'check_pf_license.py', 'show_pf_diagram.py', 'pf_proyectos.py'])
def test_ningun_guion_activa_por_nombre(guion):
    """005:RF-16 — ActivateProject(nombre) solo mira la raíz: ningún guion lo usa."""
    assert _llamadas(RAIZ / 'tools' / guion, 'ActivateProject') == []


@pytest.mark.parametrize('guion', [*GUIONES_QUE_IMPORTAN, 'base_scenario.py'])
def test_ayuda_de_los_guiones(guion):
    """005:RF-10 — la opción nueva no rompe la línea de órdenes."""
    salida = subprocess.run([sys.executable, str(RAIZ / 'tools' / guion), '--help'],
                            capture_output=True, text=True, cwd=RAIZ,
                            env={**os.environ, 'PYTHONPATH': str(RAIZ / 'src')})
    assert salida.returncode == 0, salida.stderr
    assert '--pf-carpeta' in salida.stdout


def test_activar_proyecto_de_la_carpeta():
    """005:RF-16 — se activa el proyecto de la ruta, aunque en la raíz haya otro con su nombre."""
    app = _app()
    carpeta = app.usuario.CreateObject('IntFolder', 'Red')
    _proyecto(app, app.usuario, 'SI293')
    nuevo = _proyecto(app, carpeta.CreateObject('IntFolder', 'Oct'), 'SI293')
    assert activar_proyecto(app, 'Oct/SI293', 'Red') is nuevo
    assert app.GetActiveProject() is nuevo


def test_activar_proyecto_anterior_de_la_raiz():
    """005:RF-20 — un proyecto anterior, que sigue en la raíz, se puede seguir usando."""
    app = _app()
    antiguo = _proyecto(app, app.usuario, 'PIDE_A0')
    assert activar_proyecto(app, 'PIDE_A0', 'Red') is antiguo     # la carpeta ni existe
    assert activar_proyecto(app, 'No/Existe', 'Red') is None


# --------------------------------------------------------------------------- lectura
def _mod_proyectos():
    import importlib.util

    ruta = RAIZ / 'tools' / 'pf_proyectos.py'
    spec = importlib.util.spec_from_file_location('pf_proyectos', ruta)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _sin_cambios(app):
    return not (app.creados or app.escrituras or app.movidos or app.borrados)


def test_leer_solo_la_carpeta():
    """005:RF-11 — se listan los proyectos de la carpeta y subcarpetas, con sus alimentadores."""
    app = _app()
    carpeta = app.usuario.CreateObject('IntFolder', 'Red')
    _proyecto(app, carpeta, 'SI293', alimentadores=('SI293',))
    _proyecto(app, carpeta.CreateObject('IntFolder', '2026-10'), 'PE194', alimentadores=('B', 'A'))
    _intocable(_proyecto(app, app.usuario, 'Ajeno'))           # la raíz ni se abre
    _intocable(app.usuario.CreateObject('IntFolder', 'Otra'))
    datos = _mod_proyectos().leer(app, 'Red')
    assert datos['folder'] == 'Red' and datos['exists'] is True and datos['aviso'] is None
    assert [(p['name'], p['path'], p['feeders']) for p in datos['projects']] == [
        ('PE194', '2026-10/PE194', ['A', 'B']),
        ('SI293', 'SI293', ['SI293']),
    ]
    assert all(p['native_inventory_sha256'] for p in datos['projects'])
    assert all(p['native_reread_at'] for p in datos['projects'])


@pytest.mark.parametrize('semilla', (1, 13, 57))
def test_leer_trae_los_casos_de_estudio_de_cada_proyecto(semilla):
    """011:RF-134 — cada proyecto sale con los nombres de sus casos de estudio (también los de subcarpetas), para
    que 4.2 estudie cualquiera; se leen sin crear ni cambiar nada y sin abrir las bibliotecas."""
    import random

    rng = random.Random(semilla)
    app = _app()
    carpeta = app.usuario.CreateObject('IntFolder', 'Red')
    esperados = {}
    for i in range(rng.randint(1, 4)):
        prj = _proyecto(app, carpeta, f'P{rng.randint(100, 999)}_{i}', alimentadores=(f'F{i}',))
        estudio = _carpeta_de(prj, 'study')
        sub = estudio.CreateObject('IntFolder', 'Otros')
        nombres = {'Caso'} | {f'Caso {rng.randint(1, 99)}-{k}' for k in range(rng.randint(0, 5))}
        for k, n in enumerate(sorted(nombres - {'Caso'})):
            (sub if k % 2 else estudio).CreateObject('IntCase', n)
        _intocable(_carpeta_de(prj, 'lib'))
        esperados[prj.loc_name] = sorted(nombres)
    for lista in (app.creados, app.escrituras):
        lista.clear()
    datos = _mod_proyectos().leer(app, 'Red')
    assert {p['name']: p['cases'] for p in datos['projects']} == esperados
    assert _sin_cambios(app)


def test_leer_sin_carpeta():
    """005:RF-14 — sin carpeta, lista vacía con un aviso que la nombra y dice cuándo se crea."""
    app = _app()
    _proyecto(app, app.usuario, 'Ajeno')
    datos = _mod_proyectos().leer(app, 'Red')
    assert datos['projects'] == [] and datos['exists'] is False
    assert "'Red'" in datos['aviso'] and 'primer DGS' in datos['aviso']


def test_leer_proyecto_activo_con_otro_wrapper(monkeypatch):
    """005:RF-23 — la identidad nativa no es la identidad del wrapper Python."""
    app = _app()
    carpeta = app.usuario.CreateObject('IntFolder', 'Red')
    prj = _proyecto(app, carpeta, 'SI293')
    prj.Activate()

    class Wrapper:
        def __getattr__(self, nombre):
            return getattr(prj, nombre)

    monkeypatch.setattr(app, 'GetActiveProject', lambda: Wrapper())
    activaciones = []
    monkeypatch.setattr(prj, 'Activate', lambda: activaciones.append(True) or 1)
    datos = _mod_proyectos().leer(app, 'Red')
    assert datos['projects'][0]['native_warning'] is None
    assert datos['projects'][0]['native_inventory_sha256']
    assert activaciones == []


@pytest.mark.parametrize('retorno', [None, 0, 1])
def test_leer_exige_relectura_de_proyecto_activado(monkeypatch, retorno):
    """005:RF-23 — ni el cero sustituye comprobar la ruta activa."""
    app = _app()
    carpeta = app.usuario.CreateObject('IntFolder', 'Red')
    prj = _proyecto(app, carpeta, 'SI293')
    monkeypatch.setattr(prj, 'Activate', lambda: retorno)
    mod = _mod_proyectos()
    inventarios = []
    monkeypatch.setattr(mod, 'native_inventory_evidence', lambda *_: inventarios.append(True) or ('hash', []))
    datos = mod.leer(app, 'Red')
    assert datos['projects'][0]['native_inventory_sha256'] is None
    assert datos['projects'][0]['native_warning']
    assert inventarios == []


def test_leer_retorno_uno_con_identidad_confirmada(monkeypatch):
    """005:RF-23 — retorno 1 solo se acepta con identidad activa confirmada."""
    app = _app()
    carpeta = app.usuario.CreateObject('IntFolder', 'Red')
    prj = _proyecto(app, carpeta, 'SI293')

    def activar():
        app.activo = prj
        return 1

    monkeypatch.setattr(prj, 'Activate', activar)
    datos = _mod_proyectos().leer(app, 'Red')
    assert datos['projects'][0]['native_warning'] is None
    assert datos['projects'][0]['native_inventory_sha256']
    assert app.GetActiveProject() is None


def test_leer_no_oculta_restitucion_fallida(monkeypatch):
    """005:RF-23 — la lectura falla si no puede restituir el proyecto previo."""
    app = _app()
    carpeta = app.usuario.CreateObject('IntFolder', 'Red')
    _proyecto(app, carpeta, 'SI293')
    previo = _proyecto(app, app.usuario, 'Anterior')
    previo.Activate()
    monkeypatch.setattr(previo, 'Activate', lambda: 0)
    with pytest.raises(RuntimeError, match='restituir'):
        _mod_proyectos().leer(app, 'Red')


def test_leer_carpeta_vacia_sin_aviso():
    """005:RF-14 — una carpeta que existe y está vacía no es «carpeta inexistente»."""
    app = _app()
    app.usuario.CreateObject('IntFolder', 'Red')
    datos = _mod_proyectos().leer(app, 'Red')
    assert datos == {'folder': 'Red', 'exists': True, 'aviso': None, 'projects': []}


def test_leer_no_cambia_nada():
    """005:RF-15 — leer no crea ni modifica nada en DIgSILENT, exista o no la carpeta."""
    mod = _mod_proyectos()
    app = _app()
    mod.leer(app, 'Red')
    assert _sin_cambios(app) and buscar_carpeta(app.usuario, 'Red') is None
    carpeta = app.usuario.CreateObject('IntFolder', 'Red')
    _proyecto(app, carpeta, 'SI293')
    _proyecto(app, carpeta, 'Manual', con_datos_de_red=False)
    for lista in (app.creados, app.escrituras):
        lista.clear()
    mod.leer(app, 'Red')
    assert _sin_cambios(app) and app.GetActiveProject() is None


def test_leer_proyecto_danado():
    """005:RF-11 — un proyecto que no se puede leer sale sin alimentadores y no tumba la lista."""
    app = _app()
    carpeta = app.usuario.CreateObject('IntFolder', 'Red')
    _intocable(_proyecto(app, carpeta, 'Roto'))
    _proyecto(app, carpeta, 'Sano')
    datos = _mod_proyectos().leer(app, 'Red')
    assert [(p['path'], p['feeders']) for p in datos['projects']] == [('Roto', []), ('Sano', ['F1'])]


def test_leer_por_linea_de_ordenes_valida_la_carpeta(tmp_path):
    """005:RF-4 — con un nombre inválido el guion sale con 2 antes de buscar PowerFactory."""
    salida = subprocess.run(
        [sys.executable, str(RAIZ / 'tools' / 'pf_proyectos.py'), '--carpeta', 'a/b',
         '--output-json', str(tmp_path / 'p.json')],
        capture_output=True, text=True, cwd=RAIZ, env={**os.environ, 'PYTHONPATH': str(RAIZ / 'src')})
    assert salida.returncode == 2 and "'a/b'" in salida.stdout
    assert not (tmp_path / 'p.json').exists()


# --------------------------------------------------------------------------- web
from types import SimpleNamespace


@pytest.fixture
def web(tmp_path, monkeypatch):
    """Servicios de la web con DIgSILENT simulado: ``run`` anota cada orden lanzada."""
    from convertersmartgrid.presentacion.web import services
    from convertersmartgrid.presentacion.web.workspace import Workspace

    (tmp_path / 'config').mkdir()
    monkeypatch.setattr(services, 'project_root', lambda: tmp_path)
    monkeypatch.setattr(services, '_script', lambda nombre: tmp_path / nombre)
    monkeypatch.setattr(services, '_require_pf', lambda: (tmp_path, tmp_path / 'python.exe'))
    monkeypatch.setattr(services, 'pf_subprocess_env', lambda _d: {})
    monkeypatch.setattr(services, 'powerfactory_status', lambda: {'interpreter_reason': 'prueba'})
    ws = Workspace(id='w', root=tmp_path / 'ws')
    ws.out_dir.mkdir(parents=True)
    ordenes: list[list[str]] = []

    def run_process(orden, **_kw):
        ordenes.append(orden)
        if '--output-json' in orden and orden[1].endswith('pf_proyectos.py'):
            Path(orden[orden.index('--output-json') + 1]).write_text(json.dumps(
                {'folder': 'x', 'exists': True, 'aviso': None,
                 'projects': [{'name': 'SI293', 'path': 'Oct/SI293', 'feeders': ['SI293']}]}),
                encoding='utf-8')
        return 0

    logs: list[str] = []
    ctx = SimpleNamespace(log=logs.append, progress=lambda *_a: None,
                          check_cancel=lambda: None, run_process=run_process)
    return SimpleNamespace(services=services, ws=ws, ctx=ctx, ordenes=ordenes, logs=logs,
                           perfil=tmp_path / 'config' / 'perfil_empresa.json')


def _valor(orden, opcion):
    return orden[orden.index(opcion) + 1]


def test_web_lee_la_carpeta_del_perfil(web):
    """005:RF-2 — «Leer proyectos» de la web pasa al guion la carpeta del perfil de empresa."""
    web.perfil.write_text(json.dumps({CLAVE_PERFIL: 'Empresa'}), encoding='utf-8')
    datos = web.services.pf_projects(web.ws, web.ctx)
    assert _valor(web.ordenes[0], '--carpeta') == 'Empresa'
    assert datos['projects'][0]['path'] == 'Oct/SI293'


def test_web_sin_perfil_usa_el_nombre_por_defecto(web):
    """005:RF-3 — sin perfil, la web usa «ConverterSmartGrid»."""
    web.services.pf_projects(web.ws, web.ctx)
    assert _valor(web.ordenes[0], '--carpeta') == NOMBRE_POR_DEFECTO


def test_web_carpeta_invalida_usa_la_neutra_y_lo_avisa(web):
    """081:RF-61 — cambia 005:RF-4 en la web: antes fallaba sin lanzar nada; ahora, nombre neutro y su aviso."""
    web.perfil.write_text(json.dumps({CLAVE_PERFIL: 'a/b'}), encoding='utf-8')
    destino = web.services.destino_carpeta(web.ws)
    assert destino.carpeta == NOMBRE_POR_DEFECTO and destino.supuesto and "'a/b'" in destino.aviso
    assert web.services.carpeta_de(web.ws) == NOMBRE_POR_DEFECTO
    dgs = web.ws.out_dir / 'RED.dgs'
    dgs.write_text('DGS', encoding='ascii')
    dgs.with_name('RED_feeder_metadata.json').write_text('{}', encoding='utf-8')
    try:
        web.services.check_powerfactory_flow(web.ws, ['RED'])
    except web.services.UserError as exc:
        assert "'a/b'" not in str(exc), 'la carpeta ya no para nada'


def test_web_importa_en_la_carpeta_y_guarda_la_ruta(web, monkeypatch):
    """005:RF-10 — la importación de la web pasa la carpeta; 005:RF-16 — guarda la ruta del proyecto."""
    web.perfil.write_text(json.dumps({CLAVE_PERFIL: 'Empresa'}), encoding='utf-8')
    dgs = web.ws.out_dir / 'RED.dgs'
    dgs.write_text('DGS', encoding='ascii')
    dgs.with_name('RED_feeder_metadata.json').write_text('{}', encoding='utf-8')
    monkeypatch.setattr(web.services, 'dgs_jobs', lambda _ws, _f: ([('RED', dgs, None)], []))
    monkeypatch.setattr(web.services, 'pandapower_preflight',
                        lambda *_a: {'disponible': True, 'avisos': [], 'feeders': [],
                                     'no_convergen': {}})
    (web.ws.out_dir / 'RED_powerfactory_acceptance.json').write_text(json.dumps(
        {'import': {'project_name': 'RED_2', 'project_path': 'RED_2',
                    'project_folder': 'Empresa'}}), encoding='utf-8')
    anotar = web.ctx.run_process
    def importar(orden, **kwargs):
        rc = anotar(orden, **kwargs)
        Path(_valor(orden, '--output-json')).write_text(json.dumps({
            'feeder': 'RED', 'powerfactory_runtime_pass': True,
            'import': {'ok': True, 'dgs': _valor(orden, '--import-dgs'),
                       'project_path': 'RED_2', 'project_folder': 'Empresa'},
            'source_verification': {'status': 'NOT_REQUESTED'},
        }), encoding='utf-8')
        return rc
    web.ctx.run_process = importar
    web.services.powerfactory_flow(web.ws, web.ctx, ['RED'])
    assert _valor(web.ordenes[0], '--pf-carpeta') == 'Empresa'
    assert web.ws.pf_projects['RED'] == 'RED_2'


def test_web_avisa_si_no_existe_la_carpeta(web, monkeypatch):
    """005:RF-14 — el aviso de carpeta inexistente llega al registro del trabajo."""
    def sin_carpeta(orden, **_kw):
        Path(_valor(orden, '--output-json')).write_text(json.dumps(
            {'folder': 'x', 'exists': False, 'projects': [],
             'aviso': "No existe la carpeta 'x' en DIgSILENT; se crea al importar el primer DGS."}),
            encoding='utf-8')
        return 0
    web.ctx.run_process = sin_carpeta
    datos = web.services.pf_projects(web.ws, web.ctx)
    assert datos['projects'] == [] and any('primer DGS' in linea for linea in web.logs)


def test_web_red_unida_en_la_carpeta(web, tmp_path):
    """005:RF-10 — la red unida («Sistema completo») también se importa en la carpeta."""
    web.perfil.write_text(json.dumps({CLAVE_PERFIL: 'Empresa'}), encoding='utf-8')
    web.ws.options['input_mode'] = 'mdb'
    web.ws.options['source_crs'] = 'EPSG:32719'
    web.ws.inputs = {'mdb': {'path': str(tmp_path / 'base.mdb')}}
    orden = web.services.system_command(web.ws, 'grid')
    assert _valor(orden, '--pf-carpeta') == 'Empresa'


# --------------------------------------------------------------------------- front
def test_front_elige_el_proyecto_por_su_ruta():
    """005:RF-16 — el desplegable usa la ruta como valor; 005:RF-12 — la muestra con « / »;
    005:RF-14 — enseña el aviso de carpeta inexistente."""
    tab = (RAIZ / 'frontend' / 'src' / 'features' / 'powerfactory' / 'CargasTab.tsx').read_text(encoding='utf-8')
    assert 'value={ruta(p)}' in tab and 'value={p.name}' not in tab
    assert ".split('/').join(' / ')" in tab
    assert 'inventario?.aviso' in tab
    assert 'path?: string' in (RAIZ / 'frontend' / 'src' / 'api' / 'types.ts').read_text(encoding='utf-8')


# ---------------------------------------------------------------------------
# PowerFactory que no responde al leer los proyectos (RF-21)
# ---------------------------------------------------------------------------


def _contexto_real():
    """``JobContext`` de verdad, con el Registro en una lista."""
    from convertersmartgrid.presentacion.web.jobs import Job, JobContext

    registro: list[str] = []
    job = Job(kind='pf_projects', title='prueba', workspace_id='w', lane='digsilent',
              fn=lambda _ctx: None)
    ctx = JobContext(job, lambda _w, tipo, datos: registro.append(datos.get('text', ''))
                     if tipo == 'log' else None)
    return ctx, registro


def test_guion_mudo_se_termina_al_pasar_el_arranque():
    """005:RF-21 — un guion que no escribe nada en el tiempo de arranque se termina."""
    from convertersmartgrid.presentacion.web.jobs import TIEMPO_AGOTADO

    ctx, registro = _contexto_real()
    inicio = time.monotonic()
    rc = ctx.run_process([sys.executable, '-c', 'import time; time.sleep(60)'],
                         limite_arranque_s=1)
    assert rc == TIEMPO_AGOTADO
    assert time.monotonic() - inicio < 30
    assert any('no escribió nada' in linea for linea in registro)


def test_guion_que_ya_escribio_no_se_corta_por_el_arranque():
    """005:RF-21 — el límite de arranque no corta un guion que ya respondió y sigue leyendo."""
    ctx, _registro = _contexto_real()
    rc = ctx.run_process(
        [sys.executable, '-c', 'import time; print("conectado", flush=True); time.sleep(2)'],
        limite_arranque_s=1)
    assert rc == 0


def test_guion_no_espera_la_consola():
    """005:RF-21 — el guion no hereda la consola: una pregunta recibe EOF en vez de colgarse."""
    ctx, registro = _contexto_real()
    rc = ctx.run_process([sys.executable, '-c', 'input("¿continuar? ")'], limite_s=30)
    assert rc != 0
    assert any('EOFError' in linea for linea in registro)


def test_web_avisa_si_powerfactory_no_responde(web):
    """005:RF-21 — la web pide el límite de arranque y, si se agota, avisa sin colgarse."""
    from convertersmartgrid.presentacion.web.jobs import TIEMPO_AGOTADO

    opciones: list[dict] = []

    def colgado(orden, **kw):
        opciones.append(kw)
        return TIEMPO_AGOTADO

    web.ctx.run_process = colgado
    with pytest.raises(web.services.UserError, match='PowerFactory no responde'):
        web.services.pf_projects(web.ws, web.ctx)
    assert opciones[0]['limite_arranque_s'] == web.services.LIMITE_ARRANQUE_PF_S
    assert len(opciones) == 2, '019:RF-18: un reintento antes de avisar'


def test_leer_proyectos_reintenta_si_digsilent_no_conecta_a_la_primera(web):
    """019:RF-18 — tras importar, el primer servidor no conectó en 180 s y el segundo sí:
    la lectura se reintenta una vez y lista los proyectos."""
    from convertersmartgrid.presentacion.web.jobs import TIEMPO_AGOTADO

    leer = web.ctx.run_process
    intentos: list[int] = []

    def primero_colgado(orden, **kw):
        intentos.append(1)
        return TIEMPO_AGOTADO if len(intentos) == 1 else leer(orden, **kw)

    web.ctx.run_process = primero_colgado
    datos = web.services.pf_projects(web.ws, web.ctx)
    assert len(intentos) == 2 and datos['projects'][0]['path'] == 'Oct/SI293'
    assert any('Se reintenta una vez' in linea for linea in web.logs)


def test_guion_de_pf_huerfano_se_reconoce_y_el_de_consola_no():
    """005:RF-21 — solo se cierra el guion de ``tools/`` cuyo padre ya no existe."""
    from convertersmartgrid.adaptadores.powerfactory_env import guiones_pf_huerfanos

    lista = [
        {'pid': 10, 'ppid': 1, 'name': 'cmd.exe', 'cmd': 'cmd'},
        {'pid': 1, 'ppid': 0, 'name': 'System', 'cmd': ''},
        # De una web ya cerrada: el padre 999 no existe.
        {'pid': 20, 'ppid': 999, 'name': 'python.exe',
         'cmd': r'python.exe D:\c\tools\pf_proyectos.py --output-json x'},
        # Lanzado desde una consola viva: se respeta.
        {'pid': 30, 'ppid': 10, 'name': 'python.exe', 'cmd': 'python tools/cargas_pf.py'},
        # Huérfano, pero no es un guion del conversor.
        {'pid': 40, 'ppid': 998, 'name': 'python.exe', 'cmd': 'python otro.py'},
    ]
    huerfanos = guiones_pf_huerfanos(lista, {'pf_proyectos.py', 'cargas_pf.py'}, propio=50)
    assert [p['pid'] for p in huerfanos] == [20]


def test_113_rf103_el_cierre_de_huerfanos_respeta_la_suite_y_las_cadenas():
    """113:RF-103 — la suite nocturna, la cadena de ``sistema_web.py`` y los entrenamientos viven sin su padre a
    propósito: el cierre de huérfanos de DIgSILENT no los toca; un guion de DIgSILENT huérfano sí se cierra."""
    from convertersmartgrid.adaptadores.pf_arnes import guiones_de_digsilent
    from convertersmartgrid.adaptadores.powerfactory_env import guiones_pf_huerfanos

    guiones = guiones_de_digsilent()
    lista = [{'pid': 1, 'ppid': 0, 'name': 'System', 'cmd': ''}] + [
        {'pid': 100 + i, 'ppid': 999, 'name': 'python.exe', 'cmd': f'python.exe D:/c/tools/{g}'}
        for i, g in enumerate(['suite_por_tandas.py --correr', 'sistema_web.py --espacio x',
                               'entrenamiento_remoto.py traer', 'aprendizaje_continuo.py ciclo',
                               'obras_pf.py --output-json x', 'pf_cliente.py obras_pf.py'])]
    huerfanos = guiones_pf_huerfanos(lista, guiones, propio=50)
    assert sorted(p['pid'] for p in huerfanos) == [104, 105]
    assert not {'suite_por_tandas.py', 'sistema_web.py', 'entrenamiento_remoto.py'} & guiones


def _exigir_pids_finalizados(pids):
    """005:RF-21 — cada PID propio debe estar ausente; una consulta fallida no lo confirma."""
    import psutil

    vivos = [pid for pid in pids if psutil.pid_exists(pid)]
    assert not vivos, f'Siguen vivos PID propios: {vivos}'


def _leer_pids_propios(pids, pid_hijo):
    propios = tuple(int(x) for x in pids.read_text().split())
    assert len(propios) == len(set(propios)) == 2 and all(pid > 0 for pid in propios)
    handshake = pid_hijo.read_text().split()
    assert len(handshake) == 1, 'Falta el PID del intérprete hijo real'
    hoja = int(handshake[0])
    assert hoja > 0 and hoja != propios[0], 'PID del hijo real no válido'
    return (*propios, hoja)


def test_cortar_un_guion_termina_tambien_sus_hijos(tmp_path, monkeypatch):
    """005:RF-21 — al agotar el arranque se termina el árbol, no solo el lanzador.

    Con ``.venv\\Scripts\\python.exe`` el Python real es hijo del lanzador y seguía vivo,
    con PowerFactory, tras ``terminate``.
    """
    from convertersmartgrid.adaptadores import powerfactory_env as pf_env
    from convertersmartgrid.presentacion.web.jobs import TIEMPO_AGOTADO

    ctx, _registro = _contexto_real()
    pids = tmp_path / 'pids.txt'
    pid_hijo = tmp_path / 'pid_hijo_real.txt'
    programa_hijo = ('import os,time; '
                     f'open({str(pid_hijo)!r}, "w").write(str(os.getpid())); '
                     'time.sleep(120)')
    padre = ('import os, subprocess, sys, time; '
             f'h = subprocess.Popen([sys.executable, "-c", {programa_hijo!r}]); '
             f'open({str(pids)!r}, "w").write(f"{{os.getpid()}} {{h.pid}}"); '
             'time.sleep(120)')
    rc = ctx.run_process([sys.executable, '-c', padre], limite_arranque_s=3)
    assert rc == TIEMPO_AGOTADO
    propios = _leer_pids_propios(pids, pid_hijo)
    # Solo después del cierre real: no reemplazar la enumeración usada para terminar el árbol.
    monkeypatch.setattr(pf_env, 'procesos', lambda: [])
    assert pf_env.procesos() == []
    _exigir_pids_finalizados(propios)


def test_comprobar_pids_rechaza_un_hijo_propio_vivo_sin_cim(monkeypatch):
    """005:RF-21 — un CIM vacío no puede aprobar como muerto al hijo propio aún vivo."""
    import psutil
    from convertersmartgrid.adaptadores import powerfactory_env as pf_env

    # Python base evita terminar solo el lanzador del venv y dejar un hijo huérfano.
    hijo = subprocess.Popen([sys._base_executable, '-I', '-c', 'import time; time.sleep(120)'])
    try:
        assert psutil.pid_exists(hijo.pid)
        monkeypatch.setattr(pf_env, 'procesos', lambda: [])
        try:
            with pytest.raises(AssertionError, match=str(hijo.pid)):
                _exigir_pids_finalizados([hijo.pid])
        except pytest.skip.Exception:
            pytest.fail('CIM vacío omitió comprobar el PID propio vivo')
    finally:
        hijo.terminate()
        hijo.wait(timeout=10)


def test_comprobar_pids_no_trata_access_denied_como_muerto(monkeypatch):
    """005:RF-21 — una consulta por PID inaccesible falla, nunca confirma muerte."""
    import os
    import psutil
    from convertersmartgrid.adaptadores import powerfactory_env as pf_env

    def inaccesible(pid):
        raise psutil.AccessDenied(pid=pid)

    monkeypatch.setattr(pf_env, 'procesos', lambda: [])
    monkeypatch.setattr(psutil, 'pid_exists', inaccesible)
    try:
        with pytest.raises(psutil.AccessDenied):
            _exigir_pids_finalizados([os.getpid()])
    except pytest.skip.Exception:
        pytest.fail('CIM vacío omitió comprobar el PID inaccesible')


@pytest.mark.parametrize('contenido', [None, '', 'no-pid', '0', '7'])
def test_pid_hijo_real_ausente_o_invalido_no_confirma_cierre(tmp_path, contenido):
    """005:RF-21 — sin handshake válido del hijo real no se acredita el cierre del árbol."""
    pids, hijo = tmp_path / 'pids.txt', tmp_path / 'hijo.txt'
    pids.write_text('7 11', encoding='utf-8')  # Solo esquema sintético, no consulta de esos PID.
    if contenido is not None:
        hijo.write_text(contenido, encoding='utf-8')
    with pytest.raises((OSError, ValueError, AssertionError)):
        _leer_pids_propios(pids, hijo)


def test_pid_hijo_real_puede_coincidir_con_popen_sin_redirector(tmp_path):
    """005:RF-21 — en POSIX la hoja puede ser el Popen, conservando ambos PID originales."""
    pids, hijo = tmp_path / 'pids.txt', tmp_path / 'hijo.txt'
    pids.write_text('7 11', encoding='utf-8')
    hijo.write_text('11', encoding='utf-8')
    assert _leer_pids_propios(pids, hijo) == (7, 11, 11)


def test_redirector_muerto_no_oculta_hoja_propia_viva(tmp_path):
    """005:RF-21 — el padre y envoltorio muertos no sustituyen la consulta del intérprete hoja."""
    import psutil

    pids, hijo = tmp_path / 'pids.txt', tmp_path / 'hijo.txt'
    python = sys._base_executable
    hoja = ("import os,time\n"
            f"with open({str(hijo)!r}, 'w') as f: f.write(str(os.getpid()))\n"
            "time.sleep(120)\n")
    envoltorio = ("import subprocess,time\n"
                  f"h = subprocess.Popen([{python!r}, '-I', '-c', {hoja!r}])\n"
                  "time.sleep(120)\n")
    programa = ("import os,subprocess\n"
                f"h = subprocess.Popen([{python!r}, '-I', '-c', {envoltorio!r}])\n"
                f"with open({str(pids)!r}, 'w') as f: f.write(f'{{os.getpid()}} {{h.pid}}')\n"
                "h.wait()\n")
    padre = subprocess.Popen([python, '-I', '-c', programa])
    identidades = []
    try:
        raiz = psutil.Process(padre.pid)
        fin = time.monotonic() + 10
        while not (pids.is_file() and hijo.is_file() and hijo.read_text().strip()):
            assert padre.poll() is None and time.monotonic() < fin, 'No llegó el handshake propio'
            time.sleep(0.01)
        originales = tuple(int(x) for x in pids.read_text().split())
        pid_hoja = int(hijo.read_text())
        procesos = {p.pid: p for p in raiz.children(recursive=True)}
        assert originales[1] in procesos and pid_hoja in procesos
        identidades = list(procesos.values())
        # Todos son descendientes propios, con creación capturada antes de terminar el envoltorio.
        procesos[originales[1]].terminate()
        padre.wait(timeout=10)  # El padre espera/recolecta al envoltorio y sale.
        assert not psutil.pid_exists(originales[0]) and not psutil.pid_exists(originales[1])
        assert procesos[pid_hoja].is_running()
        with pytest.raises(AssertionError, match=str(pid_hoja)):
            _exigir_pids_finalizados(_leer_pids_propios(pids, hijo))
    finally:
        # Conservar las identidades de creación: nunca actuar sobre un PID reutilizado.
        if padre.poll() is None:
            if not identidades:
                identidades = psutil.Process(padre.pid).children(recursive=True)
            padre.terminate()
            padre.wait(timeout=10)
        for proceso in reversed(identidades):
            if proceso.is_running():
                proceso.terminate()
                proceso.wait(timeout=10)


def _contexto_pf(monkeypatch, limite_s: float):
    """``JobContext`` real con un entorno «de PowerFactory» y sin tocar procesos ajenos."""
    import os

    import convertersmartgrid.adaptadores.powerfactory_env as pf_env
    import convertersmartgrid.presentacion.web.jobs as jobs

    monkeypatch.setattr(jobs, 'LIMITE_ARRANQUE_PF_S', limite_s)
    monkeypatch.setattr(pf_env, 'cerrar_guiones_pf_huerfanos', lambda guiones: [])
    monkeypatch.setattr(pf_env, 'powerfactory_abierto', lambda lista=None: [])
    ctx, registro = _contexto_real()
    return ctx, registro, {**os.environ, 'PF_PYTHON': 'x'}


def test_todo_guion_de_pf_lleva_el_limite_de_arranque(monkeypatch):
    """005:RF-21 — el flujo, las cargas o el ajuste colgados al conectar no ocupan el carril.

    Solo «Leer proyectos» pedía el límite; los demás guiones de PowerFactory, colgados en
    la conexión, dejaban todos los botones de DIgSILENT ocupados sin aviso.
    """
    from convertersmartgrid.presentacion.web.jobs import PowerFactorySinRespuesta

    ctx, registro, env = _contexto_pf(monkeypatch, 1)
    inicio = time.monotonic()
    with pytest.raises(PowerFactorySinRespuesta, match='no respondió'):
        ctx.run_process([sys.executable, '-c', 'import time; time.sleep(60)'], env=env)
    assert time.monotonic() - inicio < 30
    # Sin conectar no ha escrito nada: se reintenta una vez antes de dar el error.
    assert sum('no escribió nada' in linea for linea in registro) == 2
    assert any('Se reintenta una vez' in linea for linea in registro)


def test_cancelar_un_guion_que_no_ha_conectado_lo_termina(monkeypatch, tmp_path):
    """005:RF-21 — con fichero de cancelación, un guion aún mudo se termina al cancelar.

    Esperar a que acabe «el alimentador en curso» no sirve si aún no ha conectado:
    colgado en la conexión, el botón Cancelar no hacía nada.
    """
    import threading

    from convertersmartgrid.presentacion.web.jobs import JobCancelled

    ctx, _registro, env = _contexto_pf(monkeypatch, 120)
    threading.Timer(1.0, ctx.cancel.set).start()
    inicio = time.monotonic()
    with pytest.raises(JobCancelled):
        ctx.run_process([sys.executable, '-c', 'import time; time.sleep(60)'], env=env,
                        cancel_file=tmp_path / 'cancelar.flag')
    assert time.monotonic() - inicio < 30


def test_los_guiones_de_pf_avisan_al_conectar():
    """005:RF-21 — cada guion escribe su primera línea en cuanto DIgSILENT da el usuario."""
    for guion in sorted((RAIZ / 'tools').glob('*.py')):
        texto = guion.read_text(encoding='utf-8')
        if 'GetApplicationExt()' in texto or 'connect_powerfactory(\n' in texto:
            assert 'Conectado a DIgSILENT como' in texto, guion.name


def test_guion_que_el_vigia_termino_se_reintenta_una_vez(monkeypatch, tmp_path):
    """019:RF-25 — un guion terminado por el vigía (DIgSILENT no respondió al conectar) se
    repite una vez; si vuelve a pasar, el error lo dice."""
    from convertersmartgrid.adaptadores.pf_arnes import SIN_RESPUESTA
    from convertersmartgrid.presentacion.web.jobs import PowerFactorySinRespuesta

    ctx, registro, env = _contexto_pf(monkeypatch, 60)
    with pytest.raises(PowerFactorySinRespuesta, match='no respondió al conectar'):
        ctx.run_process([sys.executable, '-c', f'import sys; print("x"); sys.exit({SIN_RESPUESTA})'],
                        env=env)
    assert sum('Se reintenta una vez' in linea for linea in registro) == 1
    veces = tmp_path / 'veces'
    a_la_segunda = (f'import pathlib, sys; p = pathlib.Path({str(veces)!r}); n = int(p.read_text()) if p.exists() else 0; '
                    f'p.write_text(str(n + 1)); print("x"); sys.exit({SIN_RESPUESTA} if n == 0 else 0)')
    assert ctx.run_process([sys.executable, '-c', a_la_segunda], env=env) == 0
    assert veces.read_text() == '2'


def test_al_importar_se_eliminan_las_versiones_anteriores():
    """005:RF-22 — Pisco: cinco «…_CSG_SISTEMA_PISCO» en la carpeta; queda solo el nuevo.
    Los de otro nombre, sin sello, de sello posterior o activos no se tocan."""
    from convertersmartgrid.adaptadores.carpeta_pf import eliminar_versiones_anteriores, versiones_anteriores

    app = _app()
    carpeta = asegurar_carpeta(app.usuario, 'Red')
    nuevo = '20261103-013907_CSG_SISTEMA_PISCO'
    viejos = ['20261102-234719_CSG_SISTEMA_PISCO', '20261103-000709_CSG_SISTEMA_PISCO']
    quedan = ['20261103-142640_CSG_TXT_NA191', 'RESPALDO_SM298', '20261104-000000_CSG_SISTEMA_PISCO']
    for n in (nuevo, *viejos, *quedan):
        _proyecto(app, carpeta, n)
    assert versiones_anteriores([nuevo, *viejos, *quedan], nuevo) == viejos
    assert versiones_anteriores(viejos, 'Hecho a mano') == []
    avisos = eliminar_versiones_anteriores(app, carpeta, nuevo)
    nombres = sorted(h.loc_name for h in carpeta.GetContents('*.IntPrj'))
    assert nombres == sorted([nuevo, *quedan]) and len(avisos) == 2 and all('versión anterior' in a for a in avisos)

    otro = _proyecto(app, carpeta, '20261101-000000_CSG_SISTEMA_PISCO')
    otro.Activate()
    assert 'activo' in eliminar_versiones_anteriores(app, carpeta, nuevo)[0]
    assert otro in carpeta.GetContents('*.IntPrj')


def test_100_rf16_la_retirada_de_versiones_conserva_las_que_tienen_trabajos_pendientes(dgs):
    """100:RF-16 — 25-11: la importación de otra versión del mismo alimentador borró (005:RF-22) el proyecto que la
    web aún tenía en cola para calibrar, y la calibración falló. Los nombres salen de los títulos de los trabajos
    pendientes; la retirada se salta esos con un aviso y sigue borrando los demás, también al importar."""
    from convertersmartgrid.adaptadores import carpeta_pf

    assert hasattr(carpeta_pf, 'proyectos_nombrados'), 'la retirada no sabe qué proyectos tienen trabajos (100 T9)'
    eliminar_versiones_anteriores, proyectos_nombrados = carpeta_pf.eliminar_versiones_anteriores, carpeta_pf.proyectos_nombrados

    ocupado, libre = '20411125-232931_CSG_TXT_ZZ901', '20411125-232635_CSG_TXT_ZZ901'
    assert proyectos_nombrados([f'Ajustar ZZ901 a la máxima · {ocupado}', 'Leer proyectos de DIgSILENT',
                                f'Verificar el Caso base · {ocupado}', None]) == {ocupado}
    app = _app()
    carpeta = asegurar_carpeta(app.usuario, 'Red')
    nuevo = '20411125-233228_CSG_TXT_ZZ901'
    for n in (nuevo, ocupado, libre):
        _proyecto(app, carpeta, n)
    avisos = eliminar_versiones_anteriores(app, carpeta, nuevo, conservar={ocupado})
    assert _proyectos_en(carpeta) == sorted([nuevo, ocupado])
    assert any(ocupado in a and 'trabajos pendientes' in a for a in avisos), avisos

    app = _app()
    carpeta = asegurar_carpeta(app.usuario, 'Red')
    viejo, en_cola = '20411125-000000_CSG_SI293', '20411125-000001_CSG_SI293'
    for n in (viejo, en_cola):
        _proyecto(app, carpeta, n)
    info = _mod_aceptacion().import_dgs_file(app, dgs, project_name='20411126-000000_CSG_SI293', carpeta='Red',
                                             conservar=[en_cola])
    assert info['ok'] and _proyectos_en(carpeta) == sorted(['20411126-000000_CSG_SI293', en_cola])
    assert any(en_cola in a for a in info['warnings'])

def test_100_rf16_la_web_pasa_a_la_importacion_los_proyectos_de_sus_trabajos_pendientes():
    """100:RF-16 — cada trabajo ve los demás sin terminar de la web (de cualquier espacio y carril), y la importación
    toma de ellos los proyectos que no puede borrar: por el título y por la petición con que se relanza."""
    import threading

    from convertersmartgrid.presentacion.web import services
    from convertersmartgrid.presentacion.web.jobs import JobManager

    jobs = JobManager(lambda *_a: None)
    retener, visto = threading.Event(), []
    try:
        jobs.submit('A', 'ajuste', 'Ajustar ZZ901 a la máxima · 20411125-232931_CSG_TXT_ZZ901',
                    lambda _ctx: retener.wait(5), lane='conversion')
        b = jobs.submit('B', 'pf', 'Importar ZZ901', lambda ctx: visto.extend(services.proyectos_con_trabajos_pendientes(ctx)),
                        lane='digsilent')
        for _ in range(100):
            if b.status in ('done', 'failed'):
                break
            time.sleep(0.05)
        assert b.status == 'done', b.error
        assert visto == ['20411125-232931_CSG_TXT_ZZ901']
    finally:
        retener.set()
        jobs.shutdown(timeout_s=2)

    class Ctx:
        def pendientes(self):
            class J:
                title, reanudar = 'Recalibrar', {'tipo': 'recalibrar', 'datos': {'project': '20411125-000000_CSG_X1'}}
            return [J()]
    assert services.proyectos_con_trabajos_pendientes(Ctx()) == ['20411125-000000_CSG_X1']
    assert services.proyectos_con_trabajos_pendientes(object()) == []

def test_086_rf191_la_web_de_prueba_importa_en_la_carpeta_de_su_perfil(web, monkeypatch, tmp_path):
    """086:RF-191 — con ``CSG_PERFIL_EMPRESA`` apuntando a un perfil que existe, la carpeta es la suya, no la del checkout.

    2026-12-21: una web de prueba con su perfil (carpeta propia) importó en la carpeta del operador, y la retirada de
    versiones anteriores (005:RF-22) actúa en esa carpeta.
    """
    from convertersmartgrid.dominio.perfil_empresa import VARIABLE_RUTA

    web.perfil.write_text(json.dumps({CLAVE_PERFIL: 'Operador'}), encoding='utf-8')
    propio = tmp_path / 'perfil_de_prueba.json'
    propio.write_text(json.dumps({CLAVE_PERFIL: 'Pruebas'}), encoding='utf-8')
    monkeypatch.setenv(VARIABLE_RUTA, str(propio))
    assert web.services.carpeta_pf() == 'Pruebas'
    # La variable que apunta a un fichero que no existe (la de las pruebas) deja el perfil del checkout.
    monkeypatch.setenv(VARIABLE_RUTA, str(tmp_path / 'no_existe.json'))
    assert web.services.carpeta_pf() == 'Operador'

"""El contrato de cada módulo, declarado en un registro y comparado con el código (spec 002, RF-53 a RF-64).

La auditoría del Plan Maestro del 2026-12-05 halló que la matriz de vínculos solo describía seis módulos y que la matriz,
la tabla de carriles y el código se contradecían (la proyección en ``planes/proyeccion_anual/`` y la matriz dándola por
cargada en ``fuentes/``). Cada comprobación lleva su sembrado: un registro que no detectara el fallo que vigila pasaría
en verde sin probar nada. Los mensajes nombran lo que falta, porque la lista se cierra al integrar las ramas en curso
(002 T22) y quien integra la completa en la misma fusión.
"""
from __future__ import annotations

import dataclasses
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / 'tools'))
import generar_contratos_modulos as GC

from convertersmartgrid.dominio import contratos_modulos as CM


@pytest.fixture(scope='module')
def fuente():
    return GC.GA.Fuente(RAIZ)


@pytest.fixture(scope='module')
def ctx(fuente):
    return GC.cargar(fuente)


def _con_modulo(ctx, nombre, **cambios):
    """El contexto con el módulo ``nombre`` cambiado: así se siembra un fallo sin tocar el registro."""
    return dataclasses.replace(ctx, modulos=tuple(dataclasses.replace(m, **cambios) if m.nombre == nombre else m
                                                  for m in ctx.modulos))


# ---------------------------------------------------------------------------------------------------------- RF-53
def test_002_rf53_cada_modulo_declara_entradas_salidas_tipos_y_recursos(ctx):
    """002:RF-53 — un registro: cada módulo con sus entradas, sus salidas, sus tipos y recursos conocidos."""
    nombres = [m.nombre for m in CM.MODULOS]
    assert len(nombres) == len(set(nombres)), 'un módulo repetido en el registro'
    assert repr(ctx.modulos) == repr(CM.MODULOS), 'la herramienta lee el mismo registro que importa el producto'
    for m in CM.MODULOS:
        assert m.titulo and m.salidas, m.nombre
        assert m.tipos or m.lanzado_por, f'«{m.nombre}» sin ningún trabajo que lo ejecute'
        assert set(m.recursos) <= set(CM.RECURSOS), m.nombre
        for e in m.entradas:
            assert e.ruta and not e.ruta.startswith('/') and e.origen.partition(':')[0] in CM.ORIGENES, (m.nombre, e)
        for s in m.salidas:
            assert s.ruta and s.formato, (m.nombre, s)
    entregables = {m.nombre for m in CM.MODULOS if any(s.entregable for s in m.salidas)}
    assert {'conversion', 'informes', 'pide', 'pit', 'vad', 'vnr'} <= entregables
    assert CM.modulo('conversion').nombre == 'conversion'
    with pytest.raises(KeyError, match='sembrado'):
        CM.modulo('sembrado')


def test_002_rf53_la_regla_de_rutas():
    """002:RF-53 — ``*`` dentro de un nombre, ``/`` final para una carpeta y ``<salida>/`` en sus dos raíces."""
    assert CM.ruta_cubierta('planes/ajuste_cabecera_abc_2.json', 'planes/ajuste_cabecera_*.json')
    assert not CM.ruta_cubierta('planes/otra/ajuste_cabecera_abc.json', 'planes/ajuste_cabecera_*.json')
    assert CM.ruta_cubierta('runs/r1/salida/A.dgs', CM.SALIDA + '*.dgs')
    assert CM.ruta_cubierta('salida/A.dgs', CM.SALIDA + '*.dgs')
    assert CM.ruta_cubierta('vad/estudio-1/estudio.json', 'vad/')
    assert not CM.ruta_cubierta('planes/proyeccion_anual', 'planes/proyeccion_anual/*/')
    assert CM.ruta_cubierta('planes/proyeccion_anual', 'planes/proyeccion_anual/*/', como_carpeta=True)
    assert CM.ruta_cubierta('a/b/c.json', 'a/**/c.json') and CM.ruta_cubierta('a/c.json', 'a/**/c.json')
    # La carpeta de los planes no da por declarado lo que hay dentro: cada plan es de su módulo.
    assert CM.modulos_de_ruta('planes') == ['espacio']
    assert CM.modulos_de_ruta('planes/plan_sembrado_1.json') == []
    # Una entrada que viene de otro módulo no declara la ruta: la declara aquel en sus salidas.
    assert CM.modulos_de_ruta('runs/r1/salida/A.dgs') == ['conversion']


# ---------------------------------------------------------------------------------------------------------- RF-54
def test_002_rf54_cada_tipo_de_trabajo_en_un_solo_modulo(ctx):
    """002:RF-54 — la tabla de carriles y el registro cuadran; un tipo sin módulo o en dos se nombra."""
    assert GC.errores_tipos(ctx) == []
    sembrado = dataclasses.replace(ctx, carril_de_tipo={**ctx.carril_de_tipo, 'tipo_sembrado': 'obras'})
    assert any('«tipo_sembrado» (carril obras) no pertenece a ningún módulo' in e for e in GC.errores_tipos(sembrado))
    doble = _con_modulo(ctx, 'datos', tipos=(*CM.modulo('datos').tipos, 'convert'))
    assert any('«convert» está en más de un módulo: conversion, datos' in e for e in GC.errores_tipos(doble))
    inventado = _con_modulo(ctx, 'datos', tipos=(*CM.modulo('datos').tipos, 'tipo_inventado'))
    assert any('«tipo_inventado», que no está en jobs.CARRIL_DE_TIPO' in e for e in GC.errores_tipos(inventado))
    prefijo = dataclasses.replace(ctx, prefijos={**ctx.prefijos, 'sembrado:': 'datos'})
    assert any('«sembrado:»' in e for e in GC.errores_tipos(prefijo))


# ---------------------------------------------------------------------------------------------------------- RF-55
def test_002_rf55_los_mismos_modulos_que_la_matriz_de_vinculos(ctx):
    """002:RF-55 — cada módulo de ``config/modulos/vinculos.json`` está en el registro, y al revés."""
    assert GC.errores_vinculos(ctx) == []
    matriz = json.loads(json.dumps(ctx.vinculos))
    matriz['modulos']['modulo_sembrado'] = {'compartidas': [], 'propias': [], 'entregables': [], 'consume_de': []}
    del matriz['modulos']['plano']
    errores = GC.errores_vinculos(dataclasses.replace(ctx, vinculos=matriz))
    assert any('«modulo_sembrado» de config/modulos/vinculos.json no está en el registro' in e for e in errores)
    assert any('«plano» del registro no está en config/modulos/vinculos.json' in e for e in errores)


# ---------------------------------------------------------------------------------------------------------- RF-56
def test_002_rf56_cada_ruta_que_escribe_el_codigo_esta_declarada(ctx, fuente):
    """002:RF-56 — lo que la web y la aplicación escriben en el espacio lo declara un módulo, leído con ``ast``."""
    escritas = GC.rutas_escritas(GC.textos_del_codigo(fuente))
    rutas = {r for _, _, r, _ in escritas}
    # No es ciega: encuentra las rutas conocidas, también las f-strings y los planes de los guiones.
    assert {'planes/proyeccion_anual', 'planes/exogenas', 'planes/cargas_pf_x.json', 'planes/escaneo_x.json',
            '<salida>/escaneo_x.json', 'workspace.json', 'pfd'} <= rutas, sorted(rutas)
    assert GC.errores_rutas(ctx, escritas) == []


def test_002_rf56_una_ruta_nueva_sin_declarar_nombra_fichero_linea_y_ruta(ctx):
    """002:RF-56 — el sembrado: un plan, una carpeta del espacio y un guion nuevos fallan con su sitio."""
    codigo = ("CARPETA_SEMBRADA = 'carpeta_sembrada'\n"
              "def f(ws, ctx, token):\n"
              "    a = ws.plans_dir / f'plan_sembrado_{token}.json'\n"
              "    b = ws.root / CARPETA_SEMBRADA / 'x'\n"
              "    c = ws.plans_dir / 'carpeta_de_planes_sembrada'\n"
              "    guion_pf(ws, ctx, 'g.py', {}, nombre='sembrado_por_guion')\n"
              "    d = ws.plans_dir / f'{token}.json'\n")
    errores = GC.errores_rutas(ctx, GC.rutas_escritas({'src/sembrado.py': codigo}))
    assert any(e.startswith('src/sembrado.py:3 escribe planes/plan_sembrado_x.json') for e in errores), errores
    assert any(e.startswith('src/sembrado.py:4 escribe carpeta_sembrada') for e in errores), errores
    assert any(e.startswith('src/sembrado.py:5 escribe planes/carpeta_de_planes_sembrada') for e in errores), errores
    # Lo que va bajo entradas/ lo sube el operador: la carpeta entera es entrada de la conversión, y no falla.
    assert not GC.errores_rutas(ctx, GC.rutas_escritas({'src/sembrado.py': "x = ws.inputs_dir / 'subida'\n"}))
    assert any('planes/sembrado_por_guion_x.json' in e for e in errores) and any('<salida>/sembrado_por_guion_x.json' in e
                                                                            for e in errores), errores
    assert len(errores) == 5, 'un nombre compuesto entero en ejecución no se adivina (caso límite de la spec)'


# ---------------------------------------------------------------------------------------------------------- RF-57
def test_002_rf57_cada_clase_de_fuente_es_entrada_de_un_modulo(ctx):
    """002:RF-57 — ``fuentes_empresa.CLASES`` y las clases del registro son las mismas."""
    from convertersmartgrid.aplicacion.fuentes_empresa import CLASES
    assert ctx.clases == CLASES
    assert GC.errores_clases(ctx) == []
    errores = GC.errores_clases(dataclasses.replace(ctx, clases=(*ctx.clases, 'clase_sembrada')))
    assert errores == ['la clase de fuente «clase_sembrada» de fuentes_empresa.CLASES no es entrada de ningún módulo']
    inventada = _con_modulo(ctx, 'datos', entradas=(*CM.modulo('datos').entradas, CM._f('inventada', 'sembrado')))
    assert any('declara la clase de fuente «inventada»' in e for e in GC.errores_clases(inventada))


# ---------------------------------------------------------------------------------------------------------- RF-58
@pytest.fixture()
def web(tmp_path, monkeypatch):
    pytest.importorskip('fastapi')
    pytest.importorskip('httpx2')
    from fastapi.testclient import TestClient

    from convertersmartgrid.presentacion.web.app import create_app
    monkeypatch.setenv('CSG_WEB_FRONTEND', str(tmp_path / 'sin_front'))
    with TestClient(create_app(tmp_path / 'web')) as cliente:
        yield cliente, tmp_path / 'web'


def test_002_rf58_el_flujo_web_no_deja_nada_sin_declarar(web, ctx, tmp_path):
    """002:RF-58 — subir, cargar, convertir y descargar por la web: cada fichero del espacio y de la carpeta común
    está en el registro; y un fichero sembrado se nombra."""
    from apoyo import esperar_trabajo
    from synthetic_export import CRS_SINTETICO, ExportSpec, write_export
    cliente, raiz = web
    wid = cliente.post('/api/workspaces').json()['id']
    for casilla, ruta in zip(('red', 'loads', 'equipment'), write_export(ExportSpec(feeders=2), tmp_path / 'export')):
        with ruta.open('rb') as fh:
            assert cliente.post(f'/api/workspaces/{wid}/inputs/{casilla}', files={'file': (ruta.name, fh)}).status_code == 200
    cliente.put(f'/api/workspaces/{wid}/options', json={'include_geography': True, 'source_crs': CRS_SINTETICO})
    assert esperar_trabajo(cliente, cliente.post(f'/api/workspaces/{wid}/load').json())['status'] == 'done'
    assert esperar_trabajo(cliente, cliente.post(f'/api/workspaces/{wid}/convert', json={'all': True}).json())['status'] == 'done'
    feeders = [f['feeder'] for f in cliente.get(f'/api/workspaces/{wid}/feeders').json()['feeders']]
    zipeo = cliente.post(f'/api/workspaces/{wid}/outputs/archive', json={'feeders': feeders})
    assert esperar_trabajo(cliente, zipeo.json())['status'] == 'done'
    escritos = [p for p in raiz.rglob('*') if p.is_file()]
    assert any(p.suffix == '.dgs' for p in escritos), 'el flujo convirtió de verdad'
    assert GC.ficheros_sin_declarar(ctx, raiz, comun=True) == []

    (raiz / wid / 'planes').mkdir(exist_ok=True)
    (raiz / wid / 'planes' / 'plan_sembrado_1.json').write_text('{}', encoding='utf-8')
    (raiz / '_sembrado').mkdir()
    (raiz / '_sembrado' / 'x.json').write_text('{}', encoding='utf-8')
    # El identificador del espacio es al azar: ordena antes o después de «<web>».
    assert sorted(GC.ficheros_sin_declarar(ctx, raiz, comun=True)) == sorted([f'{wid}/planes/plan_sembrado_1.json',
                                                                       '<web>/_sembrado/x.json'])


# ---------------------------------------------------------------------------------------------------- RF-59, RF-60
def test_002_rf59_el_documento_sale_del_registro_y_esta_al_dia(fuente, ctx):
    """002:RF-59 y RF-60 — el documento generado nombra cada módulo, sus tipos y sus rutas, y está al día."""
    texto = GC.documento(fuente, ctx)
    assert texto == GC.documento(fuente, ctx), 'determinista'
    for m in CM.MODULOS:
        assert f'## {m.nombre}' in texto and all(f'`{t}`' in texto for t in m.tipos)
    assert '`planes/proyeccion_anual/*/`' in texto and '`recalibrar` (recalibracion)' in texto
    assert (RAIZ / GC.SALIDA).read_bytes().decode('utf-8').replace('\r\n', '\n') == texto, \
        'docs/CONTRATOS_MODULOS.md no está al día: python tools/generar_contratos_modulos.py --escribir'


def test_002_rf60_comprobar_falla_con_la_orden_si_no_esta_al_dia(tmp_path, monkeypatch, capsys):
    """002:RF-60 — un documento viejo hace fallar la comprobación y dice cómo regenerarlo."""
    for rel in (GC.REGISTRO, GC.JOBS, GC.FUENTES_EMPRESA, GC.VINCULOS, GC.SALIDA):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(RAIZ / rel, tmp_path / rel)
    (tmp_path / GC.SALIDA).write_text('# viejo\n', encoding='utf-8')

    class FuenteCopia(GC.GA.Fuente):
        def ficheros(self):
            return []
    monkeypatch.setattr(GC.GA, 'Fuente', FuenteCopia)
    assert GC.main(['--comprobar', '--raiz', str(tmp_path)]) == 1
    assert 'python tools/generar_contratos_modulos.py --escribir' in capsys.readouterr().out
    assert GC.main(['--escribir', '--raiz', str(tmp_path)]) == 0
    assert GC.main(['--comprobar', '--raiz', str(tmp_path)]) == 0


def test_002_rf59_el_gancho_regenera_el_documento_con_el_catalogo():
    """002:RF-59 — ``regenerar.sh`` lo regenera desde el índice; ``post-commit`` y ``post-merge`` lo tratan como el
    catálogo (090:RF-12, RF-13)."""
    regenerar = (RAIZ / '.githooks' / 'regenerar.sh').read_text(encoding='utf-8')
    assert 'generar_contratos_modulos.py' in regenerar and '--desde-indice --anadir' in regenerar
    assert regenerar.index('generar_arquitectura.py') < regenerar.index('generar_contratos_modulos.py')
    for gancho in ('post-commit', 'post-merge'):
        assert GC.SALIDA in (RAIZ / '.githooks' / gancho).read_text(encoding='utf-8'), gancho


def test_002_rf59_el_gancho_de_commit_mete_el_documento_en_el_commit(tmp_path):
    """002:RF-59 — de punta a punta en un repositorio de prueba: un cambio del registro sale en el documento del
    mismo commit, leído del índice, y el índice queda limpio."""
    r = tmp_path / 'repo'
    for rel in (*GC.GA.FUENTES, GC.REGISTRO, GC.FUENTES_EMPRESA, GC.VINCULOS, 'tools/generar_arquitectura.py',
                'tools/generar_contratos_modulos.py', 'tools/puerta_calidad.py', '.gitattributes'):
        (r / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(RAIZ / rel, r / rel)
    shutil.copytree(RAIZ / '.githooks', r / '.githooks')
    env = {k: v for k, v in os.environ.items() if not k.startswith('GIT_')}
    env['CSG_PYTHON'] = Path(sys.executable).as_posix()

    def git(*args):
        hecho = subprocess.run(['git', '-C', str(r), *args], capture_output=True, text=True, encoding='utf-8', env=env,
                               check=False)
        assert hecho.returncode == 0, f'git {args}: {hecho.stdout}\n{hecho.stderr}'
        return hecho.stdout

    subprocess.run(['git', 'init', '-q', '-b', 'main', str(r)], check=True, env=env)
    for k, v in (('user.email', 'prueba@ejemplo.invalid'), ('user.name', 'Prueba'), ('core.hooksPath', '.githooks'),
                 ('core.autocrlf', 'false')):
        git('config', k, v)
    git('add', '-A')
    git('commit', '-qm', 'base')
    assert '## conversion' in git('show', f'HEAD:{GC.SALIDA}')
    registro = r / GC.REGISTRO
    registro.write_text(registro.read_text(encoding='utf-8').replace("'Copias y descargas'", "'Copias y descargas sembradas'"),
                        encoding='utf-8')
    git('add', GC.REGISTRO)
    git('commit', '-qm', 'registro')
    assert '**Copias y descargas sembradas.**' in git('show', f'HEAD:{GC.SALIDA}')
    assert git('status', '--porcelain') == ''


# ---------------------------------------------------------------------------------------------------------- RF-61
def test_002_rf61_el_recurso_digsilent_como_lo_dice_la_tabla_de_carriles(ctx):
    """002:RF-61 — un módulo con un tipo que usa DIgSILENT lo declara, y uno sin ninguno no lo declara."""
    assert GC.errores_digsilent(ctx) == []
    sin = _con_modulo(ctx, 'calibracion', recursos=())
    assert any('«calibracion» no declara el recurso digsilent' in e and 'ajuste_aplicar' in e
               for e in GC.errores_digsilent(sin))
    de_mas = _con_modulo(ctx, 'demanda', recursos=('digsilent',))
    assert any('«demanda» declara el recurso digsilent y ninguno de sus tipos lo usa' in e
               for e in GC.errores_digsilent(de_mas))
    raro = _con_modulo(ctx, 'demanda', recursos=('licencia_sembrada',))
    assert any('«licencia_sembrada»' in e for e in GC.errores_digsilent(raro))


# ---------------------------------------------------------------------------------------------------------- RF-62
def test_002_rf62_lo_que_la_matriz_da_a_un_modulo_esta_en_su_contrato(ctx):
    """002:RF-62 — una fuente compartida o propia de la matriz que el contrato no declara se nombra."""
    pide = CM.modulo('pide')
    sin_interrupciones = _con_modulo(ctx, 'pide', entradas=tuple(e for e in pide.entradas if e.clase != 'interrupciones'))
    assert any('al módulo «pide» la fuente «interrupciones»' in e for e in GC.errores_vinculos(sin_interrupciones))
    pit = CM.modulo('pit')
    sin_propia = _con_modulo(ctx, 'pit', entradas=tuple(e for e in pit.entradas if e.clase != 'red_area'))
    assert any('al módulo «pit» la fuente «red_area»' in e for e in GC.errores_vinculos(sin_propia))


# ---------------------------------------------------------------------------------------------------------- RF-63
def test_002_rf63_una_entrada_de_otro_modulo_nombra_uno_que_la_da(ctx):
    """002:RF-63 — el módulo de origen existe y declara la ruta entre sus salidas."""
    assert GC.errores_origenes(ctx) == []
    datos = CM.modulo('datos')
    fantasma = _con_modulo(ctx, 'datos', entradas=(*datos.entradas, CM._m('x/', 'fantasma', 'sembrado')))
    assert any('del módulo «fantasma», que no está en el registro' in e for e in GC.errores_origenes(fantasma))
    no_la_da = _con_modulo(ctx, 'datos', entradas=(*datos.entradas, CM._m('planes/sembrado_*.json', 'obras', 'sembrado')))
    assert any('«obras» no la declara entre sus salidas' in e for e in GC.errores_origenes(no_la_da))
    origen = _con_modulo(ctx, 'datos', entradas=(*datos.entradas, CM.Entrada('x', 'telepatia')))
    assert any('origen desconocido «telepatia»' in e for e in GC.errores_origenes(origen))


# ---------------------------------------------------------------------------------------------------------- RF-64
def test_002_rf64_la_herramienta_revisa_un_espacio_sin_escribir_en_el(tmp_path, capsys):
    """002:RF-64 — ``--espacio`` lista lo no declarado y no cambia nada en la carpeta."""
    espacio = tmp_path / 'espacio'
    for rel in ('workspace.json', 'runs/r1/salida/A.dgs', 'planes/cargas_pf_abc.json', 'planes/plan_sembrado.json'):
        (espacio / rel).parent.mkdir(parents=True, exist_ok=True)
        (espacio / rel).write_text('x', encoding='utf-8')
    antes = sorted((p.relative_to(espacio).as_posix(), p.stat().st_mtime_ns) for p in espacio.rglob('*'))
    assert GC.main(['--espacio', str(espacio)]) == 1
    salida = capsys.readouterr().out
    assert 'sin declarar: planes/plan_sembrado.json' in salida and 'A.dgs' not in salida and 'cargas_pf' not in salida
    assert sorted((p.relative_to(espacio).as_posix(), p.stat().st_mtime_ns) for p in espacio.rglob('*')) == antes
    (espacio / 'planes' / 'plan_sembrado.json').unlink()
    assert GC.main(['--espacio', str(espacio)]) == 0
    assert 'todo declarado' in capsys.readouterr().out


def test_118_rf22_rf24_cada_capacidad_tiene_una_sola_entrada_y_los_modulos_la_usan():
    """118:RF-22, 118:RF-24 — cada capacidad, una entrada que existe; el fichero que dice llamarla la nombra; y los seis
    módulos de planeamiento están en ella: directo, por otro módulo que la usa, o con el motivo de no usarla."""
    import importlib

    nombres, entradas = [c.nombre for c in CM.CAPACIDADES], [c.entrada for c in CM.CAPACIDADES]
    assert len(set(nombres)) == len(nombres) and len(set(entradas)) == len(entradas)
    assert {'oraculo', 'diagnostico', 'busqueda_global', 'sorteos', 'crecimiento', 'tiempo_por_etapa', 'calibracion_abierta',
            'pronostico', 'optimizador_evolutivo'} <= set(nombres)
    conocidos = {m.nombre for m in CM.MODULOS}
    for c in CM.CAPACIDADES:
        ruta, _, nombre = c.entrada.partition(':')
        assert callable(getattr(importlib.import_module(ruta), nombre)), c.entrada
        directo, por, no = dict(c.directo), dict(c.por), dict(c.no_aplica)
        todos = {*directo, *por, *no}
        assert todos <= conocidos, (c.nombre, todos - conocidos)
        assert len(directo) + len(por) + len(no) == len(todos), f'{c.nombre}: un módulo dos veces'
        assert set(CM.PLANEAMIENTO) <= todos, (c.nombre, set(CM.PLANEAMIENTO) - todos)
        for m, fichero in c.directo:
            assert nombre in (RAIZ / 'src/convertersmartgrid' / fichero).read_text(encoding='utf-8'), (c.nombre, m, fichero)
        for m, via in c.por:
            visto = {m}
            while via not in directo:                          # la cadena acaba en un módulo que sí la llama
                assert via in por and via not in visto, (c.nombre, m, via)
                visto.add(via)
                via = por[via]
        assert all(len(x) > 20 for x in no.values()), f'{c.nombre}: no usarla se explica'


def test_118_rf22_ninguna_capacidad_tiene_una_copia_en_otro_modulo():
    """118:RF-22 — el nombre propio de cada cálculo se define una vez en ``src``: una segunda definición es una copia."""
    import re

    propios = ('sorteos_como_digsilent', 'crecimiento_del_existente', 'Cronometro', 'nsga2', 'pronosticar_estudio',
               'cargas_que_no_caben', 'refuerzo_hasta_cumplir')
    textos = {p: p.read_text(encoding='utf-8') for p in (RAIZ / 'src/convertersmartgrid').rglob('*.py')}
    for nombre in propios:
        donde = [p.name for p, t in textos.items() if re.search(rf'^(?:def|class) {nombre}\b', t, re.M)]
        assert len(donde) == 1, (nombre, donde)

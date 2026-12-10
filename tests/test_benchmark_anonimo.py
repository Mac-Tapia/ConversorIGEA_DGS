"""Spec 112: la herramienta local del benchmark anonimizado (112:RF-1; 009).

Se invoca sin DIgSILENT y sin red; ``--help`` funciona sin datos, y un fichero que falta es un error de uso (código 1),
no una traza.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
HERRAMIENTA = RAIZ / 'tools' / 'benchmark_anonimo.py'


def _correr(*args, cwd):
    env = {k: v for k, v in os.environ.items() if not k.startswith('CSG_')}
    env['PYTHONPATH'] = os.pathsep.join([str(RAIZ / 'src'), str(RAIZ / 'tools')])
    env['PYTHONIOENCODING'] = 'utf-8'
    return subprocess.run([sys.executable, str(HERRAMIENTA), *args], cwd=cwd, env=env, capture_output=True,
                          text=True, encoding='utf-8', timeout=120)


def test_help_sin_digsilent(tmp_path):
    """112:RF-1 — ``--help`` sale con 0 y dice que todo corre en local."""
    assert HERRAMIENTA.is_file(), 'falta tools/benchmark_anonimo.py'
    r = _correr('--help', cwd=tmp_path)
    assert r.returncode == 0 and 'usage' in r.stdout.lower()
    assert 'local' in r.stdout


def test_un_fichero_que_falta_es_un_error_de_uso(tmp_path):
    """112:RF-1 — sin el trío no se genera nada: código 1 y un mensaje claro, sin traza ni carpeta de destino."""
    assert HERRAMIENTA.is_file(), 'falta tools/benchmark_anonimo.py'
    r = _correr('--red', 'no.txt', '--carga', 'no.txt', '--equipo', 'no.txt', '--destino', 'b', cwd=tmp_path)
    assert r.returncode == 1 and 'No existe' in r.stderr and 'Traceback' not in r.stderr
    assert not (tmp_path / 'b').exists()


def test_emite_un_benchmark_de_una_red_sintetica(tmp_path):
    """112:RF-1, RF-5 — con un trío sintético y un perfil neutro, emite el benchmark en local (código 0) con su
    manifiesto de uso local; repetirlo sobre el mismo destino no lo pisa (código 1)."""
    import json

    import pytest
    pytest.importorskip('pandapower')
    from synthetic_export import ExportSpec, write_export
    assert HERRAMIENTA.is_file(), 'falta tools/benchmark_anonimo.py'
    red, carga, equipo = write_export(ExportSpec(feeders=2, seed=11, layout='reducido', origin_x=300000.0,
                                                 origin_y=8200000.0), tmp_path / 'origen')
    perfil = tmp_path / 'perfil.json'
    perfil.write_text(json.dumps({'nombre': 'prueba'}), encoding='utf-8')
    args = ('--red', str(red), '--carga', str(carga), '--equipo', str(equipo), '--destino', str(tmp_path / 'b'),
            '--perfil', str(perfil), '--carpeta-semilla', str(tmp_path / 'local'))
    r = _correr(*args, cwd=tmp_path)
    assert r.returncode == 0, r.stdout + r.stderr
    manifiesto = json.loads((tmp_path / 'b' / 'manifiesto.json').read_text(encoding='utf-8'))
    assert manifiesto['uso_local'] is True and 'uso local' in r.stdout
    assert str(tmp_path) not in (tmp_path / 'b' / 'manifiesto.json').read_text(encoding='utf-8')
    assert list((tmp_path / 'local' / 'benchmarks').glob('*/semilla')), 'la semilla secreta no quedó en la carpeta local'
    otra = _correr(*args, cwd=tmp_path)
    assert otra.returncode == 1 and 'ya existe' in otra.stderr and 'Traceback' not in otra.stderr


def _dataset_089(destino: Path, identificadores: tuple[str, ...]) -> None:
    """Un dataset del 089 sintético, una cabecera por identificador, guardado como lo emite el 089."""
    from test_benchmarks_series import INICIO, _serie

    from convertersmartgrid.adaptadores.digital_twin.pronostico import Objetivo
    from convertersmartgrid.adaptadores.pronostico_demanda import CurvaCompacta, Dataset, guardar_dataset
    objetivos = []
    for k, ident in enumerate(identificadores):
        t, v = _serie(40 + k, 900.0 + 350.0 * k)
        objetivos.append(Objetivo('cabecera', ident, 'kW', 'kW', CurvaCompacta(t, v),
                                  {'inicio_base': str(INICIO.date())}))
    guardar_dataset(Dataset(objetivos, [], [], {}, None, 'huella-sintetica'), destino)


def _trio_y_perfil(tmp_path: Path):
    import json

    from synthetic_export import ExportSpec, write_export
    trio = write_export(ExportSpec(feeders=2, seed=11, layout='reducido', origin_x=300000.0, origin_y=8200000.0),
                        tmp_path / 'origen')
    perfil = tmp_path / 'perfil.json'
    # Un nombre que no aparezca en el manifiesto: el control busca los términos del perfil, y «prueba» está en la clave
    # de la prueba sellada.
    perfil.write_text(json.dumps({'nombre': 'Zafirocorp'}), encoding='utf-8')
    return trio, perfil


def test_con_series_sella_la_prueba_antes_de_elegir_y_publica_el_informe(tmp_path):
    """112:RF-7, RF-8, RF-9 — con las series del 089, la herramienta sella la prueba de cada cohorte antes del backtest
    (su huella va al manifiesto y abrirla la comprueba) y deja el informe con todos los métodos, la base incluida, y el
    aviso de que con una sola empresa la generalización no está demostrada. Nada del origen en la prueba sellada."""
    import json

    import pytest
    pytest.importorskip('pandapower')
    pytest.importorskip('pyarrow')
    from convertersmartgrid.adaptadores.benchmarks.evaluacion import NOMBRE_INFORME, NOMBRE_PRUEBA, abrir_prueba
    from convertersmartgrid.adaptadores.evaluacion_harness.publicacion import leer_informe
    from convertersmartgrid.adaptadores.pronostico_demanda import METODOS
    from convertersmartgrid.aplicacion.benchmarks.cohortes import FRASE_UNA_EMPRESA
    idents = ('ZX301', 'ZX302', 'ZX303', 'ZX304', 'ZX305')
    _dataset_089(tmp_path / '089', idents)
    (red, carga, equipo), perfil = _trio_y_perfil(tmp_path)
    r = _correr('--red', str(red), '--carga', str(carga), '--equipo', str(equipo), '--destino', str(tmp_path / 'b'),
                '--perfil', str(perfil), '--carpeta-semilla', str(tmp_path / 'local'),
                '--dataset-089', str(tmp_path / '089'), cwd=tmp_path)
    assert r.returncode == 0, r.stdout + r.stderr
    evaluacion = tmp_path / 'b_evaluacion'
    manifiesto = json.loads((tmp_path / 'b' / 'manifiesto.json').read_text(encoding='utf-8'))
    sellada = manifiesto['evaluacion']['prueba_sellada']
    prueba = abrir_prueba(evaluacion, sellada)
    assert [c['nombre'] for c in prueba['cohortes']] == ['tiempo'] and prueba['cohortes'][0]['prueba']
    texto = (evaluacion / NOMBRE_PRUEBA).read_text(encoding='utf-8')
    assert not any(i in texto for i in idents), 'la prueba sellada lleva un identificador del origen'
    informe = leer_informe(evaluacion / NOMBRE_INFORME)
    candidatos = {f['candidato'] for f in informe['resultados']}
    assert set(METODOS) <= candidatos
    assert [f['candidato'] for f in informe['resultados'] if f['es_base']] == [METODOS[0]]
    assert FRASE_UNA_EMPRESA in informe['avisos'] and 'Prueba sellada' in r.stdout
    assert not (tmp_path / 'b' / NOMBRE_PRUEBA).exists(), 'la prueba sellada no viaja dentro del benchmark'


def test_con_series_que_no_dan_para_una_prueba_avisa_y_emite(tmp_path):
    """112:RF-7 — con menos objetivos de los que piden las particiones no se sella nada: el manifiesto dice por qué y el
    benchmark se emite igual, sin carpeta de evaluación."""
    import json

    import pytest
    pytest.importorskip('pandapower')
    pytest.importorskip('pyarrow')
    _dataset_089(tmp_path / '089', ('ZX401', 'ZX402'))
    (red, carga, equipo), perfil = _trio_y_perfil(tmp_path)
    r = _correr('--red', str(red), '--carga', str(carga), '--equipo', str(equipo), '--destino', str(tmp_path / 'b'),
                '--perfil', str(perfil), '--carpeta-semilla', str(tmp_path / 'local'),
                '--dataset-089', str(tmp_path / '089'), cwd=tmp_path)
    assert r.returncode == 0, r.stdout + r.stderr
    manifiesto = json.loads((tmp_path / 'b' / 'manifiesto.json').read_text(encoding='utf-8'))
    assert manifiesto['evaluacion']['prueba_sellada'] is None and manifiesto['evaluacion']['motivo']
    assert 'sin evaluación' in r.stdout and not (tmp_path / 'b_evaluacion').exists()


def test_publicable_solo_con_los_agregados_de_la_entrega(tmp_path):
    """112:RF-13, RF-14 — ``--publicable`` emite la red sintética de los agregados (``generar_publicable``), apta para
    publicar y sin un tramo del origen; una entrega que no junta los mínimos no se emite (código 2)."""
    import json

    from test_benchmarks_reidentificacion import _red_grande
    pequenas = [_red_grande(tmp_path, s, feeders=2, secciones=200) for s in (3501, 3502, 3503)]
    red, carga, equipo = pequenas[0]
    solo = _correr('--publicable', '--red', str(red), '--carga', str(carga), '--equipo', str(equipo),
                   '--destino', str(tmp_path / 'solo'), '--carpeta-semilla', str(tmp_path / 'local'), cwd=tmp_path)
    assert solo.returncode == 2 and 'No se emite' in solo.stderr and 'Traceback' not in solo.stderr
    assert not (tmp_path / 'solo').exists()
    agrupar = [x for t in pequenas[1:] for x in ('--agrupar', *map(str, t))]
    r = _correr('--publicable', '--red', str(red), '--carga', str(carga), '--equipo', str(equipo),
                '--destino', str(tmp_path / 'pub'), '--carpeta-semilla', str(tmp_path / 'local'), *agrupar,
                cwd=tmp_path)
    assert r.returncode == 0, r.stdout + r.stderr
    manifiesto = json.loads((tmp_path / 'pub' / 'manifiesto.json').read_text(encoding='utf-8'))
    assert manifiesto['uso_local'] is False and manifiesto['estadisticas']['redes_agrupadas'] == 3
    assert manifiesto['geometria']['identificados'] == 0
    assert str(tmp_path) not in (tmp_path / 'pub' / 'manifiesto.json').read_text(encoding='utf-8')

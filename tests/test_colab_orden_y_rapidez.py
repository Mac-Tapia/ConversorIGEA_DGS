"""Spec 113 (2026-12-09): el orden de ejecución de Colab en el cuaderno y el panel de la web que responde en segundos.

El usuario, viendo el panel «Entrenar en Colab Pro» con una fila por familia: «cuál es el orden de ejecución; todo esto
debería estar en el cuaderno y en la web solo debería estar el botón Open in Colab». Ese día, con un espacio real,
``GET /api/workspaces/{id}/entrenamiento/colab`` tardó más de 60 s.
"""
from __future__ import annotations

import ast
import json
import os
import time
from pathlib import Path

import pytest

from convertersmartgrid.aplicacion import entrenamiento_remoto as er
from convertersmartgrid.dominio.util import MemoPorFichero

CUADERNO = Path(__file__).resolve().parents[1] / 'notebooks' / 'ConverterSmartGrid.ipynb'
HACE_UNA_HORA = time.time() - 3600


def _celdas() -> list[str]:
    return [''.join(c['source']) for c in json.loads(CUADERNO.read_text(encoding='utf-8'))['cells']]


def _cola() -> str:
    return next(c for c in _celdas() if 'for PAQUETE_EN_CURSO in COLA:' in c)


def _envejecer(*rutas: Path) -> None:
    """Lo recién escrito no se recuerda (``MemoPorFichero.RECIENTE_NS``): las pruebas fechan sus ficheros una hora atrás."""
    for r in rutas:
        os.utime(r, (HACE_UNA_HORA, HACE_UNA_HORA))


# ---------------------------------------------------------------- 113:RF-169 a RF-171: el orden, en el código y el cuaderno
def test_113_rf169_el_orden_de_dependencias_esta_en_el_codigo_con_su_porque(tmp_path):
    """113:RF-169 — cada familia una vez, con su porqué, en el orden de lo que consume: el pronóstico y los oráculos antes
    que los agentes de obras que los usan, MAPPO-GAT antes que MASAC, y las de lenguaje detrás."""
    aj = er.ajustes_colab()
    orden = aj['orden']
    assert sorted(orden) == sorted(er.FAMILIAS) and len(orden) == len(set(orden)), 'cada familia, una vez'
    assert set(aj['porque']) == set(orden) and all(aj['porque'].values())
    pos = {f: i for i, f in enumerate(orden)}
    for antes, despues in [('pronostico_demanda', 'madrl_obras'), ('pinn_gemelo', 'madrl_obras'),
                           ('pinn_fases', 'madrl_obras'), ('madrl_obras', 'masac_obras'),
                           ('pinn_gemelo', 'masac_obras'), ('pronostico_demanda', 'masac_obras')]:
        assert pos[antes] < pos[despues], f'{antes} va antes que {despues}'
    lenguaje = {f for f, g in er.GRUPOS.items() if g == 'lenguaje'}
    assert min(pos[f] for f in lenguaje) > max(pos[f] for f in set(orden) - lenguaje), 'el lenguaje va detrás'
    assert orden[-1] == 'asistente_conocimiento'
    # Lo que lee el código: los agentes miden con el PINN en uso y ven la proyección del ganador del pronóstico.
    fuente = (Path(er.__file__).resolve().parents[1] / 'adaptadores' / 'coordinacion_agentes.py').read_text(
        encoding='utf-8')
    assert 'def pinn_en_uso(' in fuente and 'ganador_del_ciclo' in fuente
    escrito = json.loads(er.escribir_ajustes(tmp_path).read_text(encoding='utf-8'))
    assert escrito['orden'] == orden and escrito['porque'] == aj['porque'], 'los ajustes de Drive llevan el orden'


def test_113_rf171_el_cuaderno_escribe_el_orden_y_su_porque_sin_nombrar_familias():
    """113:RF-171, RF-58 — la introducción dice el orden con el porqué del código, en el mismo orden; el código del
    cuaderno no nombra ninguna familia."""
    intro = _celdas()[0]
    assert '## Orden de ejecución' in intro
    posiciones = [intro.index(porque) for _f, porque in er.ORDEN_COLAB]
    assert posiciones == sorted(posiciones), 'el texto no sigue el orden del código'
    assert '«Abrir en Colab»' in intro and 'Preparar y subir a Drive' not in intro
    codigo = [''.join(c['source']) for c in json.loads(CUADERNO.read_text(encoding='utf-8'))['cells']
              if c['cell_type'] == 'code']
    for familia in er.FAMILIAS:
        assert all(familia not in c for c in codigo), familia


def _funciones(nombres: set[str]):
    arbol = ast.parse(_cola())
    return ast.Module(body=[n for n in arbol.body if isinstance(n, ast.FunctionDef) and n.name in nombres],
                      type_ignores=[])


def _drive(tmp_path: Path, paquetes: dict[str, str], ajustes: dict | None) -> Path:
    base = tmp_path / 'drive'
    for nombre, familia in paquetes.items():
        (base / 'paquetes' / nombre).mkdir(parents=True)
        (base / 'paquetes' / nombre / 'manifiesto.json').write_text(json.dumps({'familia': familia}), encoding='utf-8')
    if ajustes is not None:
        (base / 'ajustes_colab.json').write_text(json.dumps(ajustes), encoding='utf-8')
    return base


def test_113_rf170_ejecutar_todo_entrena_en_orden_y_salta_la_familia_sin_paquete(tmp_path, capsys):
    """113:RF-170 — la celda 4.0 entrena familia a familia en el orden de los ajustes; la que no tiene paquete en Drive o
    ya tiene sus candidatos se salta diciendo por qué; lo que el orden no nombra va al final."""
    celdas = _celdas()
    i = next(k for k, c in enumerate(celdas) if 'for PAQUETE_EN_CURSO in COLA:' in c)
    assert celdas[i + 1].startswith('#@title 4.0. Ejecutar todo, en el orden de dependencias')
    assert celdas[i + 1].strip().splitlines()[-1] == 'entrenar_en_orden()'
    # Los paquetes llegan a Drive en otro orden; dos son de la misma familia; uno ya tiene sus candidatos.
    base = _drive(tmp_path, {'p_obras': 'obras', 'p_prono': 'prono', 'p_prono2': 'prono', 'p_hecho': 'oraculo',
                             'p_nueva': 'nueva'},
                  {'orden': ['prono', 'oraculo', 'lenguaje', 'obras'], 'porque': {'prono': 'va primero'}})
    entrenados = []
    espacio = {'BASE': base, 'json': json, 'HECHOS': set(), 'COLA': ['p_obras', 'p_nueva', 'p_prono', 'p_prono2'],
               'disponibles': ['p_obras', 'p_prono', 'p_prono2', 'p_hecho', 'p_nueva'],
               'entrenar_cola': lambda cola: entrenados.append(list(cola)),
               'codigo_de': lambda m: pytest.fail('con el orden en Drive no hace falta el código del paquete')}
    exec(compile(_funciones({'familia_de', 'orden_de_colab', 'entrenar_en_orden'}), 'celda4', 'exec'), espacio)
    espacio['entrenar_en_orden']()
    assert entrenados == [['p_prono', 'p_prono2'], ['p_obras'], ['p_nueva']]
    salida = capsys.readouterr().out
    assert '1. prono: 2 paquete(s). va primero.' in salida
    assert '2. oraculo: ya tiene sus candidatos en Drive; se salta.' in salida
    assert '3. lenguaje: sin paquete en Drive; se salta' in salida
    assert '5. nueva: 1 paquete(s). fuera del orden del código.' in salida
    assert espacio['HECHOS'] == {'p_prono', 'p_prono2', 'p_obras', 'p_nueva'}, 'el anexo no los repite'


def test_113_rf170_sin_orden_en_drive_lo_lee_del_codigo_del_ultimo_paquete(tmp_path, capsys):
    """113:RF-170, RF-75 — con unos ajustes de Drive anteriores (sin orden), el orden sale del código de la revisión del
    último paquete; sin ninguno, la cola se entrena en su orden y se dice."""
    base = _drive(tmp_path, {'p1': 'b', 'p2': 'a'}, {'grupos': {}})

    class Codigo:
        @staticmethod
        def ajustes_colab():
            return {'orden': ['a', 'b'], 'porque': {}}
    entrenados = []
    espacio = {'BASE': base, 'json': json, 'HECHOS': set(), 'COLA': ['p1', 'p2'], 'disponibles': ['p1', 'p2'],
               'entrenar_cola': lambda cola: entrenados.append(list(cola)), 'codigo_de': lambda m: Codigo}
    exec(compile(_funciones({'familia_de', 'orden_de_colab', 'entrenar_en_orden'}), 'celda4', 'exec'), espacio)
    espacio['entrenar_en_orden']()
    assert entrenados == [['p2'], ['p1']]
    espacio.update(codigo_de=lambda m: object())
    entrenados.clear()
    espacio['entrenar_en_orden']()
    assert entrenados == [['p1'], ['p2']] and 'se entrena la cola tal cual' in capsys.readouterr().out


def test_113_rf170_el_anexo_no_repite_lo_que_ya_entreno_la_celda_del_orden():
    """113:RF-170 — un paquete que terminó bien no se repite en las celdas por grupo ni por tarea; uno interrumpido o
    fallido sigue como antes (se puede relanzar, o se salta por fallido)."""
    cola = _cola()
    assert 'COMPLETOS = set()' in cola
    assert cola.index('if PAQUETE_EN_CURSO in COMPLETOS:') < cola.index('if PAQUETE_EN_CURSO in FALLIDOS:')
    assert cola.index("raise RuntimeError(f'{len(errores)} de") < cola.index('COMPLETOS.add(PAQUETE_EN_CURSO)')
    grupos = [c for c in _celdas() if c.strip().splitlines()[-1].startswith('entrenar_grupo(')]
    assert grupos and all('anexo de la 4.0' in c.splitlines()[0] for c in grupos)


# ---------------------------------------------------------------- 113:RF-172: el panel no relee lo que no cambió
def test_113_rf172_lo_que_no_cambio_no_se_vuelve_a_leer(tmp_path, monkeypatch):
    """113:RF-172 — un fichero con la misma ruta, tamaño y fecha da lo de la vez anterior sin leerse; uno cambiado o
    recién escrito se lee; con la caché del programa, lo recordado sobrevive a otra instancia (un reinicio de la web)."""
    monkeypatch.setenv('CSG_CACHE_HOME', str(tmp_path / 'cache'))
    f = tmp_path / 'a.json'
    f.write_text('{"x": 1}', encoding='utf-8')
    lecturas = []

    def leer(p: Path) -> dict:
        lecturas.append(p.name)
        return json.loads(p.read_text(encoding='utf-8'))
    memo = MemoPorFichero('prueba')
    assert memo(f, leer) == {'x': 1} and memo(f, leer) == {'x': 1}
    assert lecturas == ['a.json', 'a.json'], 'lo recién escrito se lee siempre'
    _envejecer(f)
    lecturas.clear()
    assert memo(f, leer) == {'x': 1} and memo(f, leer) == {'x': 1}
    assert lecturas == ['a.json'], 'el mismo fichero se leyó dos veces'
    memo.guardar()
    otra = MemoPorFichero('prueba')
    assert otra(f, leer) == {'x': 1} and lecturas == ['a.json'], 'tras reiniciar se volvió a leer'
    f.write_text('{"x": 22}', encoding='utf-8')
    _envejecer(f)
    assert otra(f, leer) == {'x': 22}, 'un fichero cambiado da lo viejo'
    (tmp_path / 'cache' / 'memo' / 'prueba.json').write_text('no es json', encoding='utf-8')
    assert MemoPorFichero('prueba')(f, leer) == {'x': 22}, 'una caché rota se recalcula'
    monkeypatch.delenv('CSG_CACHE_HOME')
    sin = MemoPorFichero('prueba')
    sin(f, leer)
    sin.guardar()                                  # sin caché del programa, solo en memoria: no escribe nada
    assert sin(tmp_path / 'no_existe.json', lambda p: 'calculado') == 'calculado'


def test_113_rf172_los_episodios_del_gemelo_se_leen_una_vez(tmp_path, monkeypatch):
    """113:RF-172, RF-26 — el 09-12 cada vista del panel releía y verificaba los 140 episodios del gemelo (8 s): un
    episodio no cambia, así que la segunda vista, y la de tras un reinicio, no lee ninguno."""
    from test_entrenamiento_remoto import _grafo_con_nombres, _guardar_red

    from convertersmartgrid.adaptadores.digital_twin import buffer as bf
    monkeypatch.setenv('CSG_TWIN_DATA', str(tmp_path / 'gemelo'))
    monkeypatch.setenv('CSG_CACHE_HOME', str(tmp_path / 'cache'))
    monkeypatch.setattr(bf, '_CON_RED', MemoPorFichero('episodios_con_red'))
    _guardar_red('CON_RED', _grafo_con_nombres())
    _guardar_red('SIN_RED', None)
    _envejecer(*(tmp_path / 'gemelo' / 'objetos').glob('*/*.json'))
    leidos = []
    original = bf.BuferEpisodios.leer
    monkeypatch.setattr(bf.BuferEpisodios, 'leer', lambda self, i: leidos.append(i) or original(self, i))
    assert bf.BuferEpisodios().proyectos_con_red() == ['CON_RED'] and len(leidos) == 2
    leidos.clear()
    assert bf.BuferEpisodios().proyectos_con_red() == ['CON_RED'] and leidos == []
    monkeypatch.setattr(bf, '_CON_RED', MemoPorFichero('episodios_con_red'))     # otro proceso: lee la caché
    assert bf.BuferEpisodios().proyectos_con_red() == ['CON_RED'] and leidos == []


def test_113_rf172_el_conocimiento_y_las_cabeceras_no_releen_los_espacios(tmp_path, monkeypatch):
    """113:RF-172, 072:RF-93, 050:RF-56 — los JSON de resultados y los ``workspace.json`` (285 MB en 60 espacios el
    09-12) se leen una vez; la segunda vista del panel da lo mismo sin leer ninguno."""
    from convertersmartgrid.adaptadores import estudios_elaborados as ee
    from convertersmartgrid.aplicacion import aprendizaje_continuo as ac
    monkeypatch.delenv('CSG_CACHE_HOME', raising=False)
    monkeypatch.setattr(ee, '_CON_CAPEX', MemoPorFichero())
    monkeypatch.setattr(ac, '_DEMANDA_DE_ESPACIO', MemoPorFichero())
    raiz = tmp_path / 'espacios'
    cabecera = tmp_path / 'cabecera.xlsx'
    cabecera.write_bytes(b'x')
    for nombre, capex in (('e1', False), ('e2', True)):
        (raiz / nombre / 'salida').mkdir(parents=True)
        (raiz / nombre / 'workspace.json').write_text(json.dumps(
            {'demanda': {'cabecera': {'path': str(cabecera)}}} | ({'procedencia_capex': {}} if capex else {})),
            encoding='utf-8')
        (raiz / nombre / 'salida' / 'r.json').write_text('{"otra": 1}', encoding='utf-8')
    _envejecer(*raiz.glob('*/workspace.json'), *raiz.glob('*/salida/*.json'))
    primera = (ee.fuentes_presentes(raiz), ac.cabeceras_de_espacios(raiz))
    assert 'capex' in primera[0] and set(primera[1]) == {'e1', 'e2'}
    real = Path.read_text

    def vigilada(self, *a, **k):
        assert self.suffix != '.json', f'se volvió a leer {self.name}'
        return real(self, *a, **k)
    monkeypatch.setattr(Path, 'read_text', vigilada)
    assert (ee.fuentes_presentes(raiz), ac.cabeceras_de_espacios(raiz)) == primera


def test_113_rf178_la_lista_del_gemelo_no_vuelve_a_cargar_las_redes(tmp_path, monkeypatch):
    """113:RF-178 — el 19-12 la lista del gemelo cargaba los 1224 episodios con su red en cada visita (4,7 GB): la
    segunda no lee ninguno, da lo mismo, y los de un proyecto que no se ve no se leen nunca."""
    from test_entrenamiento_remoto import _grafo_con_nombres, _guardar_red

    from convertersmartgrid.adaptadores.digital_twin import buffer as bf
    monkeypatch.setenv('CSG_TWIN_DATA', str(tmp_path / 'gemelo'))
    monkeypatch.setenv('CSG_CACHE_HOME', str(tmp_path / 'cache'))
    monkeypatch.setattr(bf, '_RESUMEN', MemoPorFichero('episodios_resumen'))
    _guardar_red('VISIBLE', _grafo_con_nombres())
    _guardar_red('AJENO', _grafo_con_nombres())
    _envejecer(*(tmp_path / 'gemelo' / 'objetos').glob('*/*.json'))
    esperado = bf.BuferEpisodios().consultar(bf.Consulta(proyecto='VISIBLE'))
    leidos = []
    original = bf.BuferEpisodios.leer
    monkeypatch.setattr(bf.BuferEpisodios, 'leer', lambda self, i: leidos.append(i) or original(self, i))
    primera = bf.BuferEpisodios().resumenes(bf.Consulta(), lambda p: p == 'VISIBLE')
    assert [f['episode_id'] for f in primera] == [e.episode_id for e in esperado] == leidos
    assert {f['project'] for f in primera} == {'VISIBLE'}
    leidos.clear()
    assert bf.BuferEpisodios().resumenes(bf.Consulta(), lambda p: p == 'VISIBLE') == primera and leidos == []


def test_113_rf178_solo_se_abre_el_flujo_que_se_busca(tmp_path, monkeypatch):
    """113:RF-178 — el 19-12 cada vista abría los 151 flujos del espacio (197 MB) por alimentador: indexados, se abre
    solo el del alimentador y el proyecto pedidos, y sigue ganando el más reciente."""
    import json
    import os
    import time
    from types import SimpleNamespace

    from convertersmartgrid.presentacion.web import services
    monkeypatch.setenv('CSG_CACHE_HOME', str(tmp_path / 'cache'))
    monkeypatch.setattr(services, '_INDICE_FLUJOS', MemoPorFichero('flujos_de_estudio'))
    antes = time.time() - 1000
    for i, (project, feeder) in enumerate([('P', 'A1'), ('P', 'A2'), ('Q', 'A1'), ('P', 'A1')]):
        f = tmp_path / f'estudio_sin_flujo_{i}.json'
        f.write_text(json.dumps({'project': project, 'medidas': {feeder: {'cabecera_kw': i}}}), encoding='utf-8')
        os.utime(f, (antes + i, antes + i))
    (tmp_path / 'estudio_sin_flujo_9.json').write_text('{a medias', encoding='utf-8')
    os.utime(tmp_path / 'estudio_sin_flujo_9.json', (antes + 9, antes + 9))
    ws = SimpleNamespace(out_dir=tmp_path)
    assert services.ultimo_estudio(ws, 'sin', 'P', 'A1')['_fichero'] == 'estudio_sin_flujo_3.json'
    abiertos = []
    original = json.loads
    monkeypatch.setattr(services.json, 'loads', lambda t, *a, **k: abiertos.append(t) or original(t, *a, **k))
    assert services.ultimo_estudio(ws, 'sin', 'P', 'A1')['medidas'] == {'A1': {'cabecera_kw': 3, 'vm_min_fases': None}}
    assert len(abiertos) == 1
    assert services.ultimo_estudio(ws, 'sin', 'Q', 'A2') is None


def test_113_rf178_la_red_del_proyecto_sale_de_un_solo_episodio(tmp_path, monkeypatch):
    """113:RF-178 — la red del gemelo es la misma que con todos los episodios cargados, y la segunda vez se lee solo
    el que la trae; sin ninguna red, no hay episodio."""
    from test_entrenamiento_remoto import _grafo_con_nombres, _guardar_red

    from convertersmartgrid.adaptadores.digital_twin import buffer as bf
    from convertersmartgrid.adaptadores.digital_twin.evolutivo import red_del_gemelo
    monkeypatch.setenv('CSG_TWIN_DATA', str(tmp_path / 'gemelo'))
    monkeypatch.setenv('CSG_CACHE_HOME', str(tmp_path / 'cache'))
    monkeypatch.setattr(bf, '_RED_DE', MemoPorFichero('episodios_red'))
    _guardar_red('P', _grafo_con_nombres())
    _guardar_red('P', None)
    _guardar_red('SIN_RED', None)
    _envejecer(*(tmp_path / 'gemelo' / 'objetos').glob('*/*.json'))
    consulta = bf.Consulta(proyecto='P', caso='sin_proyecto')
    esperada = red_del_gemelo(bf.BuferEpisodios().consultar(consulta))
    assert esperada and red_del_gemelo(bf.BuferEpisodios().con_la_red(consulta)) == esperada
    leidos = []
    original = bf.BuferEpisodios.leer
    monkeypatch.setattr(bf.BuferEpisodios, 'leer', lambda self, i: leidos.append(i) or original(self, i))
    assert red_del_gemelo(bf.BuferEpisodios().con_la_red(consulta)) == esperada and len(leidos) == 1
    assert bf.BuferEpisodios().con_la_red(bf.Consulta(proyecto='SIN_RED', caso='sin_proyecto')) == []

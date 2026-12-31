"""El cuaderno de Colab no se desfasa del código: 113:RF-89 a 113:RF-93 (2026-12-05).

El cuaderno cambió por última vez el 01-12 y desde entonces entraron la MAPPO-GAT con su imitación (114), los agentes de
obras en el ciclo (050:RF-56 a RF-66), la traída automática (RF-88 de su rama) y el pronóstico con iTransformer (089). Al
revisarlo el 2026-12-05 se encontró que sellaba ``candidato.json`` antes de pisar el ``metricas.csv`` que MADRL y MASAC
escriben (su huella ya no cuadraba y «traer» lo habría rechazado), que la web lo traería a medio escribir, y que el
paquete de MAPPO-GAT no llevaba los episodios que la 114 T27 imita. Estas pruebas leen el ``.ipynb`` como JSON y hacen
introspección del código: corren en la CPU, sin GPU, sin Drive y sin red. Con nombres sintéticos.
"""
from __future__ import annotations

import ast
import importlib
import importlib.util
import inspect
import json
import re
import shlex
import sys
from datetime import datetime
from pathlib import Path

import pytest

from convertersmartgrid.aplicacion import entrenamiento_remoto as er

RAIZ = Path(__file__).resolve().parents[1]
CUADERNO = RAIZ / er.CUADERNO
REV = 'c' * 40

#: Las tareas de entrenamiento abiertas el 2026-12-05 que se cierran en Colab (orden del usuario: «deja lo final, si
#: existe, para GPU; todo debe estar listo para el entrenamiento y lo lanzaré yo»).
TAREAS_ABIERTAS = {'089 T18', '114 T7', '114 T21', '114 T27', '070 T28', '113 T7', '113 T26', '113 T28', '113 T29',
                   '113 T30', '050 T4b', '072 T9b', '072 T37', '082 T18',
                   # 113:RF-140 a RF-150: las familias que faltaban en Colab (alumno de órdenes, informes, PINN por fases)
                   '047 T7', '043 T13', '082 T12', '118 T82', '114 T84'}
#: Lo que el cuaderno importa fuera del proyecto y de la biblioteca estándar: lo trae Colab.
DE_COLAB = {'google', 'IPython', 'torch'}


def _celdas():
    return json.loads(CUADERNO.read_text(encoding='utf-8'))['cells']


def _codigo():
    return [''.join(c['source']) for c in _celdas() if c['cell_type'] == 'code']


def _arboles():
    return [ast.parse(c) for c in _codigo()]


def _cola():
    return next(c for c in _codigo() if 'for PAQUETE_EN_CURSO in COLA:' in c)


# ---------------------------------------------------------------- 113:RF-92: imports, funciones y argumentos
def test_113_rf92_cada_import_del_cuaderno_existe():
    """113:RF-92 — cada módulo del proyecto que el cuaderno importa existe en ``src/``; lo demás es de la biblioteca
    estándar o de Colab."""
    del_proyecto, ajenos = set(), set()
    for arbol in _arboles():
        for n in ast.walk(arbol):
            if isinstance(n, ast.Import):
                ajenos |= {a.name.split('.')[0] for a in n.names}
            elif isinstance(n, ast.ImportFrom) and n.module:
                ajenos.add(n.module.split('.')[0])
            elif (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == 'import_module'
                  and n.args and isinstance(n.args[0], ast.Constant)):
                del_proyecto.add(n.args[0].value)
    assert del_proyecto, 'el cuaderno no importa el código del proyecto'
    for modulo in sorted(del_proyecto):
        assert modulo.startswith('convertersmartgrid.'), modulo
        assert importlib.util.find_spec(modulo) is not None, f'el cuaderno importa {modulo}, que no está en src/'
    raros = sorted(m for m in ajenos if m not in sys.stdlib_module_names and m not in DE_COLAB)
    assert not raros, f'el cuaderno importa lo que Colab no trae ni instala: {raros}'


def _llamadas(alias: str):
    for arbol in _arboles():
        for n in ast.walk(arbol):
            if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id == alias:
                yield n, None
            if (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and isinstance(n.func.value, ast.Name)
                    and n.func.value.id == alias):
                yield n.func, n


@pytest.mark.parametrize('alias, modulo', [('er', 'convertersmartgrid.aplicacion.entrenamiento_remoto'),
                                           ('ic', 'convertersmartgrid.aplicacion.informe_colab')])
def test_113_rf92_cada_funcion_que_llama_el_cuaderno_existe_con_sus_argumentos(alias, modulo):
    """113:RF-92 — cada ``er.…`` e ``ic.…`` del cuaderno existe en su módulo y cada llamada casa con su firma (los
    nombres de sus argumentos y los obligatorios); el 2026-11-28 un nombre cambiado solo se vio en Colab."""
    m = importlib.import_module(modulo)
    vistos = 0
    for atributo, llamada in _llamadas(alias):
        assert hasattr(m, atributo.attr), f'el cuaderno usa {alias}.{atributo.attr}, que {modulo} no tiene'
        vistos += 1
        if llamada is None or any(isinstance(a, ast.Starred) for a in llamada.args) or \
                any(k.arg is None for k in llamada.keywords):
            continue
        funcion = getattr(m, atributo.attr)
        try:
            inspect.signature(funcion).bind(*[None] * len(llamada.args), **{k.arg: None for k in llamada.keywords})
        except TypeError as exc:
            pytest.fail(f'{alias}.{atributo.attr}(…) del cuaderno no casa con su firma: {exc}')
    assert vistos


def _opciones_del_guion(guion: str) -> set[str]:
    """Las opciones de un guion de ``tools/``: las escritas y las que arma desde su ``HIPERPARAMETROS``."""
    texto = (RAIZ / guion).read_text(encoding='utf-8')
    opciones = set(re.findall(r"""['"](--[a-z0-9][a-z0-9-]*)['"]""", texto))
    for n in ast.parse(texto).body:
        if (isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == 'HIPERPARAMETROS' for t in n.targets)
                and isinstance(n.value, ast.Dict)):
            opciones |= {'--' + k.value.replace('_', '-') for k in n.value.keys if isinstance(k, ast.Constant)}
    return opciones


@pytest.mark.parametrize('familia', sorted(er.FAMILIAS))
def test_113_rf92_cada_opcion_que_recibe_una_orden_existe_en_su_guion(familia):
    """113:RF-92 — la orden de cada familia, su reanudación, su experimento, sus variantes y los ajustes de la GPU grande
    solo usan opciones que su guion de ``tools/`` acepta: una que falte se vería en Colab como «unrecognized
    arguments», con la sesión ya pagada."""
    f = er.FAMILIAS[familia]
    orden = er.orden_de_entrenamiento(familia, datos='D', salida='S', semilla=11, epocas=1)
    guion = shlex.split(orden)[0]
    assert (RAIZ / guion).is_file(), guion
    partes = [orden, f.get('reanudar', ''), f.get('autorizar', ''), er.AJUSTES_GPU_GRANDE.get(familia, ''),
              *(f.get('variantes') or {}).values()]
    usadas = {t for p in partes for t in shlex.split(p.replace('{', '').replace('}', '')) if t.startswith('--')}
    faltan = sorted(usadas - _opciones_del_guion(guion))
    assert not faltan, f'{familia}: {guion} no acepta {faltan}'


def test_113_rf92_el_cuaderno_instala_lo_que_el_proyecto_declara():
    """113:RF-92, RF-67 — el cuaderno instala ``requirements.txt`` sin sus restricciones de Windows y el proyecto con su
    extra ``ml``: el extra existe y lo que ``requirements.txt`` incluye está en el repositorio."""
    import tomllib
    cola = next(c for c in _codigo() if "'requirements.txt'" in c)
    assert "f'{REPO}[ml]'" in cola
    extras = tomllib.loads((RAIZ / 'pyproject.toml').read_text(encoding='utf-8'))['project']['optional-dependencies']
    assert 'ml' in extras, 'el cuaderno instala el extra ml, que pyproject.toml no tiene'
    for linea in (RAIZ / 'requirements.txt').read_text(encoding='utf-8').splitlines():
        partes = linea.split('#')[0].split()
        if partes and partes[0] in ('-r', '-c', '--constraint', '--requirement'):
            assert (RAIZ / partes[1]).is_file(), f'requirements.txt incluye {partes[1]}, que no está'


# ---------------------------------------------------------------- 113:RF-58, RF-80, RF-91: cada familia y cada tarea
def test_113_rf91_cada_familia_tiene_su_celda():
    """113:RF-91, RF-80 — cada familia que entrena la 113 cae en un grupo con su celda del cuaderno."""
    codigo = _codigo()
    for familia in er.FAMILIAS:
        assert f"entrenar_grupo('{er.GRUPOS[familia]}')" in [c.strip().splitlines()[-1] for c in codigo], familia


def test_113_rf91_cada_tarea_abierta_tiene_su_celda_con_lo_que_entrena_su_gpu_y_su_tiempo():
    """113:RF-91 — cada tarea de entrenamiento abierta tiene su celda, precedida de lo que entrena, sus datos, su GPU, su
    tiempo, lo que deja en Drive y, arriba, lo que hace falta antes; todo sale del código, que es lo que lee la celda."""
    assert set(er.TAREAS_COLAB) == TAREAS_ABIERTAS
    assert er.ajustes_colab()['tareas'] == er.TAREAS_COLAB
    celdas = _celdas()
    textos = [''.join(c['source']) for c in celdas]
    for clave, t in er.TAREAS_COLAB.items():
        spec, tarea = clave.split()
        tareas_md = next((RAIZ / 'specs').glob(f'{spec}-*/tasks.md')).read_text(encoding='utf-8')
        assert re.search(rf'^- \[[ x]\] {tarea}[ .]', tareas_md, re.M), f'{clave} no está en las tareas de su spec'
        assert set(t['familias']) <= set(er.FAMILIAS), clave
        for v in t.get('variantes') or ():
            assert any(v in (er.FAMILIAS[f].get('variantes') or {}) for f in t['familias']), (clave, v)
        assert t['gpu'] == 'H100' and t['tiempo'] and t['que'] and t['datos'] and t['deja'], clave
        assert t['familias'] or t.get('evidencia'), f'{clave}: sin familias ni evidencia que enseñar'
        i = next((k for k, c in enumerate(celdas) if c['cell_type'] == 'code'
                  and textos[k].strip().splitlines()[-1] == f'entrenar_tarea({clave!r})'), None)
        assert i is not None, f'{clave}: sin su celda en el cuaderno'
        md = textos[i - 1]
        assert celdas[i - 1]['cell_type'] == 'markdown' and md.startswith(f'### {clave}'), clave
        for parte in (t['que'], t['gpu'], t['tiempo'], t['deja']):
            assert parte in md, f'{clave}: la celda no dice «{parte}»'
        if t.get('pendiente'):
            assert md.index('**Pendiente de integrar: no lanzar.**') < md.index('- Entrena:'), clave
        if t.get('previo'):
            assert md.index('**Antes:**') < md.index('- Entrena:') and t['previo'] in md, f'{clave}: lo previo, arriba'
    assert '072:RF-48' in er.TAREAS_COLAB['072 T9b']['previo']                 # el maestro revisa (usuario, 06-12)
    assert 'episodios' in er.TAREAS_COLAB['114 T27']['previo']
    assert set(er.TAREAS_COLAB['050 T4b']['familias']) == set(er.FAMILIAS)
    cola = _cola()
    assert cola.index("if t.get('pendiente'):") < cola.index('entrenar_cola(suyos'), 'una tarea sin integrar entrenaría'


def test_113_rf91_la_celda_de_una_tarea_entrena_solo_sus_paquetes_y_sus_variantes():
    """113:RF-91 — la celda de una tarea lee la tarea del código (Drive o el último paquete), no nombra familias (RF-58)
    y entrena solo sus paquetes pendientes y sus variantes; las celdas de los grupos siguen detrás de la cola y el
    estudio sigue el último."""
    cola = _cola()
    assert 'def entrenar_tarea(clave):' in cola and "entrenar_cola(suyos, solo_variantes=t.get('variantes'))" in cola
    assert 'variantes = [v for v in variantes if v in solo_variantes]' in cola
    assert "get('tareas')" in cola
    codigo = '\n'.join(_codigo())
    for familia in er.FAMILIAS:
        assert familia not in codigo, familia
    assert 'informe_colab' in _codigo()[-1], 'el estudio no va el último'


# ---------------------------------------------------------------- 113:RF-93: candidato.json, el formato de la traída
def test_113_rf93_el_candidato_lo_sella_el_codigo_y_es_lo_ultimo_que_se_escribe():
    """113:RF-93, RF-9 — el cuaderno no arma ``candidato.json``: lo da ``er.manifiesto_candidato``, con las huellas de
    todo lo que hay en la carpeta, y se escribe de un paso al final, porque la web trae la carpeta en cuanto lo ve. El
    CSV plano de las métricas va antes y no pisa el ``metricas.csv`` de MADRL o MASAC."""
    cola = _cola()
    assert "(SALIDA / 'candidato.json').write_text" not in cola, 'candidato.json a medio escribir se traería'
    i_csv, i_man = cola.index('with csv_plano.open('), cola.index('m = er.manifiesto_candidato(')
    i_sello = cola.index("os.replace(sellando, SALIDA / 'candidato.json')")
    assert i_csv < i_man < i_sello
    assert "'metricas_colab.csv'" in cola and "(SALIDA / 'metricas.csv').exists()" in cola
    assert "'schema'" not in cola, 'el formato del candidato es el del código'


def test_113_rf93_el_candidato_del_cuaderno_lo_acepta_traer(tmp_path):
    """113:RF-93, RF-10 — lo que deja el cuaderno, con un ``metricas.csv`` propio de la familia y el plano aparte,
    pasa ``verificar_candidato`` y ``traer_candidatos`` lo copia sin activar nada."""
    datos = tmp_path / 'ds'
    datos.mkdir()
    (datos / 'grafo.json').write_text('{"nodos": {}}', encoding='utf-8')
    m = er.preparar_paquete(datos, familia='pinn_gemelo', revision=REV, repositorio='dueno/proyecto',
                            destino=tmp_path / 'drive' / 'paquetes', ahora=lambda: datetime(2026, 12, 5))
    salida = tmp_path / 'drive' / 'candidatos' / f"pinn_gemelo_{REV[:8]}_{m['huella'][:8]}_e3_s11"
    (salida / 'modelo').mkdir(parents=True)
    (salida / 'modelo' / 'modelo.json').write_text('{}', encoding='utf-8')
    (salida / 'metricas.csv').write_text('iteracion,retorno\n1,0.5\n', encoding='utf-8')     # el de la familia
    (salida / 'metricas_colab.csv').write_text('metrica,valor\n', encoding='utf-8')          # el plano del cuaderno
    cand = er.manifiesto_candidato(familia='pinn_gemelo', revision=REV, paquete=m['huella'], semilla=11,
                                   entorno={'gpu': 'A100'}, hiperparametros={'epocas': 3}, metricas={}, carpeta=salida)
    (salida / 'candidato.json').write_text(json.dumps(cand), encoding='utf-8')
    rutas = {a['ruta'] for a in cand['artefactos']}
    assert {'metricas.csv', 'metricas_colab.csv', 'modelo/modelo.json'} <= rutas
    paquetes = er.paquetes_de(tmp_path / 'drive' / 'paquetes')
    assert er.verificar_candidato(salida, revision=REV, paquetes=paquetes)['schema'] == er.SCHEMA_CANDIDATO
    traidos = er.traer_candidatos(tmp_path / 'drive' / 'candidatos', tmp_path / 'traidos', revision=REV,
                                  paquetes=paquetes)
    assert [t['aceptado'] for t in traidos] == [True] and traidos[0]['activado'] is False


def test_113_rf92_las_rutas_de_drive_del_cuaderno_son_las_del_equipo():
    """113:RF-92 — el cuaderno lee los paquetes y deja los candidatos en las mismas carpetas de Drive donde la web los
    escribe y los trae, con el mismo fichero de ajustes."""
    codigo = '\n'.join(_codigo())
    relativa = er.DRIVE_ESCRITORIO.relative_to(er.DRIVE_ESCRITORIO.parents[1]).as_posix()      # ConverterSmartGrid/colab
    assert f"BASE = Path('/content/drive/MyDrive/{relativa}')" in codigo
    assert "BASE / 'paquetes'" in codigo and "BASE / 'candidatos'" in codigo
    assert f"BASE / '{er.ARCHIVO_AJUSTES}'" in codigo
    for fichero in ('src/convertersmartgrid/presentacion/web/services.py', 'tools/entrenamiento_remoto.py'):
        texto = (RAIZ / fichero).read_text(encoding='utf-8')
        assert "drive / 'paquetes'" in texto and "drive / 'candidatos'" in texto, fichero


# ---------------------------------------------------------------- 113:RF-89: los episodios de MAPPO-GAT en su paquete
_BARRA = 'ElmTerm:Red\\Sistema Inventado\\Barra Uno.ElmTerm'
_TRAMO = 'ElmLne:Red\\Sistema Inventado\\Tramo Dos.ElmLne'


def _episodio(proyecto, obras, *, resultado='con_obra', etiqueta='motor_nativo'):
    return {'schema': 'convertersmartgrid-agent-episode-v1', 'tipo': 'obras', 'proyecto': proyecto,
            'alimentador': 'ALIM INVENTADO', 'resultado': resultado, 'procedencia': {'etiqueta': etiqueta},
            'separacion': {'fuente': 'txt', 'empresa': 'Empresa Inventada SA'},
            'elegida': {'obras': obras, 'cliente': 'Cliente Inventado'}}


def test_113_rf89_el_paquete_de_mappo_lleva_los_episodios_con_los_seudonimos_de_su_red(tmp_path, monkeypatch):
    """113:RF-89, 114:RF-56 — el paquete de MAPPO-GAT lleva los episodios con obra medidos en DIgSILENT de su proyecto,
    con cada obra en la identidad de su red (exacta o por su nombre corto) y el mismo seudónimo que el grafo; ni el
    proyecto, ni el alimentador, ni la distribuidora, ni el cliente, ni una obra que no está en la red salen."""
    from convertersmartgrid.adaptadores.coordinacion_agentes import AlmacenEpisodios, episodios_obras_para_colab
    from convertersmartgrid.adaptadores.madrl_politica import demostraciones_de
    grafo = {'nodos': {_BARRA: {'v': 1.0}}, 'ramas': [{'id': _TRAMO, 'km': 1.2}]}
    episodios = [
        _episodio('Proyecto Inventado', [{'clase': 'condensador', 'barra': 'Barra Uno'},      # por su nombre corto
                                         {'clase': 'terna', 'tramo': _TRAMO},                 # exacta
                                         {'clase': 'condensador', 'barra': 'Barra Fantasma'},  # no está en la red
                                         {'clase': 'regulador', 'barra': 'Barra Uno'}]),       # no la imita
        _episodio('Otro Proyecto', [{'clase': 'condensador', 'barra': 'Barra Uno'}]),
        _episodio('Proyecto Inventado', [{'clase': 'condensador', 'barra': 'Barra Uno'}], etiqueta='motor_abierto'),
        _episodio('Proyecto Inventado', [], resultado='sin_obra')]
    salen, cuenta = episodios_obras_para_colab(episodios, grafo, proyecto='Proyecto Inventado')
    assert cuenta == {'episodios': 1, 'obras': 2, 'obras_fuera': 2, 'otros': 3}
    assert salen[0]['elegida']['obras'] == [{'clase': 'condensador', 'barra': _BARRA},
                                            {'clase': 'terna', 'tramo': _TRAMO}]
    datos = tmp_path / 'red'
    (datos / 'episodios' / 'colab').mkdir(parents=True)
    (datos / 'grafo.json').write_text(json.dumps(grafo), encoding='utf-8')
    (datos / 'parametros.json').write_text('{"obras": {}}', encoding='utf-8')
    (datos / 'episodios' / 'colab' / 'obras.jsonl').write_text(
        ''.join(json.dumps(e) + '\n' for e in salen), encoding='utf-8')
    monkeypatch.setattr(er, '_sal_colab', lambda: b'sal-de-prueba')
    m = er.preparar_paquete(datos, familia='madrl_obras', revision=REV, repositorio='dueno/proyecto',
                            destino=tmp_path / 'paquetes', factibilidad=lambda c, f: {'factible': True})
    paquete = tmp_path / 'paquetes' / f"madrl_obras_{REV[:8]}_{m['huella'][:8]}" / 'datos'
    contenido = '\n'.join(p.read_text(encoding='utf-8') for p in paquete.rglob('*') if p.is_file())
    for nombre in ('Inventad', 'Barra Uno', 'Tramo Dos', 'Sistema', 'Cliente', 'Fantasma'):
        assert nombre not in contenido, f'{nombre} sale a Colab'
    red = json.loads((paquete / 'grafo.json').read_text(encoding='utf-8'))
    demos, _ = demostraciones_de(AlmacenEpisodios(paquete / 'episodios').episodios(tipo='obras'))
    assert demos == [[('banco', next(iter(red['nodos']))), ('terna', red['ramas'][0]['id'])]], \
        'la obra no nombra el mismo seudónimo que su red'
    orden = er.orden_de_entrenamiento('madrl_obras', datos='D', salida='S', semilla=11)
    assert ' --episodios D/episodios ' in orden


def test_114_rf148_terna_seccion_y_regulador_llegan_a_la_imitacion_por_sus_tramos():
    """114:RF-148 — la escalera nombra el camino de la terna y la sección en ``tramos``; el paquete los lleva con las
    identidades de su red, el regulador va por su tramo, y una clase sin acción en el entorno se cuenta aparte. En la
    imitación, la obra casa con la acción del entorno que comparte un tramo de su camino. Caso real (2026-12-15): de
    131 obras de los cuatro sistemas solo pasaban las de condensador; las 35 ternas se perdían por leer ``tramo``."""
    from convertersmartgrid.adaptadores.coordinacion_agentes import episodios_obras_para_colab
    from convertersmartgrid.adaptadores.madrl_politica import demostraciones_de, obra_casa_con
    tramo_tres = 'ElmLne:Red\\Sistema Inventado\\Tramo Tres.ElmLne'
    grafo = {'nodos': {_BARRA: {'v': 1.0}}, 'ramas': [{'id': _TRAMO}, {'id': tramo_tres}]}
    episodios = [_episodio('Proyecto Inventado', [
        {'clase': 'terna', 'tramos': ['Tramo Dos', 'Tramo Tres']},
        {'clase': 'seccion', 'tramos': ['Tramo Tres']},
        {'clase': 'regulador', 'tramo': 'Tramo Dos'},
        {'clase': 'terna', 'tramos': ['Tramo Dos', 'Tramo Fantasma']},          # un tramo que no está: no sale
        {'clase': 'transformador', 'sed': 'SED INVENTADA'}])]                    # sin acción en el entorno
    salen, cuenta = episodios_obras_para_colab(episodios, grafo, proyecto='Proyecto Inventado')
    assert cuenta == {'episodios': 1, 'obras': 3, 'obras_fuera': 1, 'otros': 0, 'obras_sin_accion': 1}
    assert salen[0]['elegida']['obras'] == [{'clase': 'terna', 'tramos': [_TRAMO, tramo_tres]},
                                            {'clase': 'seccion', 'tramos': [tramo_tres]},
                                            {'clase': 'regulador', 'tramo': _TRAMO}]
    demos, _ = demostraciones_de(salen)
    assert demos == [[('terna', tramo_tres, (_TRAMO, tramo_tres)), ('seccion', tramo_tres), ('regulador', _TRAMO)]]
    terna = demos[0][0]
    assert obra_casa_con(terna, 'terna', 'otro', ramas=('x', _TRAMO))       # comparte un tramo del camino
    assert not obra_casa_con(terna, 'seccion', tramo_tres, ramas=(tramo_tres,))
    assert not obra_casa_con(terna, 'terna', 'otro', ramas=('x',))
    assert obra_casa_con(('banco', 'B'), 'banco', 'B') and not obra_casa_con(('banco', 'B'), 'banco', 'C')


def test_113_rf90_sin_episodios_mappo_entrena_solo_con_ppo():
    """113:RF-90 — la orden lleva siempre la carpeta de episodios del paquete; sin ella, o sin ningún episodio con obra
    medida, la política entrena solo con PPO y lo dice, como antes, en vez de fallar."""
    fuente = (RAIZ / 'tools' / 'madrl_entrenar.py').read_text(encoding='utf-8')
    # 114:RF-132: la carpeta de episodios de cada red del paquete; una sin ella, o ninguna con obra medida, no falla.
    assert 'if not carpeta.is_dir():' in fuente and 'if not demos:' in fuente and 'solo PPO' in fuente
    web = (RAIZ / 'src/convertersmartgrid/presentacion/web/entrenar_colab.py').read_text(encoding='utf-8')
    assert 'con_episodios=True' in web and "'episodios' / 'colab' / 'obras.jsonl'" in web

def test_114_rf110_los_episodios_que_el_conversor_no_da_por_buenos_no_van_a_colab():
    """114:RF-110, 050:RF-68 — 'episodio_que_cuadra' y 'episodio_con_diagnostico': un episodio cuya cabecera no cuadra,
    un «Con proyecto» sin diagnóstico o una obra en una recalibración no se empaquetan, y se cuentan aparte."""
    from convertersmartgrid.adaptadores.coordinacion_agentes import episodios_obras_para_colab
    grafo = {'nodos': {_BARRA: {'v': 1.0}}, 'ramas': []}
    obra = [{'clase': 'condensador', 'barra': 'Barra Uno'}]
    bueno = _episodio('Proyecto Inventado', obra)
    episodios = [bueno,
                 {**bueno, 'cuadre': {'estado': 'no cuadra'}},
                 {**bueno, 'caso': 'Con proyecto'},
                 {**bueno, 'modo': 'recalibracion'},
                 {**bueno, 'caso': 'Con proyecto', 'diagnostico': 'en norma', 'cuadre': {'estado': 'cuadra'}}]
    salen, cuenta = episodios_obras_para_colab(episodios, grafo, proyecto='Proyecto Inventado')
    assert cuenta == {'episodios': 2, 'obras': 2, 'obras_fuera': 0, 'otros': 0, 'descartados_por_reglas': 3}
    assert len(salen) == 2

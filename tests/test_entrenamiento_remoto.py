"""Entrenamiento en Colab como opción del local: paquete, vuelta del candidato y aviso de datos nuevos.

Spec 113: 113:RF-4, 113:RF-17, 113:RF-5, 113:RF-6, 113:RF-9, 113:RF-10, 113:RF-11, 113:RF-13, 113:RF-16 y, desde la
web sin rutas y el cuaderno en cola (2026-11-28), 113:RF-23 a 113:RF-34, el estudio de la corrida, 113:RF-49,
y el sellado sin rutas del equipo, 113:RF-51 a 113:RF-52, y un solo entrenamiento completo, 113:RF-58,
113:RF-62 y 113:RF-63, y la corrida oficial del 2026-11-29, 113:RF-76 a 113:RF-80.
Con nombres sintéticos: ningún dato de la distribuidora entra en el repositorio.
"""
from __future__ import annotations

import json
import os
import re
from datetime import datetime
from pathlib import Path

import pytest

from convertersmartgrid.aplicacion import entrenamiento_remoto as er

REV = 'a' * 40
OTRA_REV = 'b' * 40
REPO = 'dueno/proyecto'


def _factible(_carpeta, _familia):
    """114:RF-34: las pruebas de anonimización no miden la red; la de RF-34 usa la red real."""
    return {'factible': True, 'motivo': '', 'escalera': None, 'nsga2': None}


def _ahora():
    return datetime(2026, 11, 26, 23, 0, 0)


def _dataset(raiz: Path) -> Path:
    d = raiz / 'corpus'
    d.mkdir()
    (d / 'entrenamiento.jsonl').write_text(
        json.dumps({'texto': 'La SET Valle Verde alimenta a Hidro Andina S.A.A.', 'n': 3}, ensure_ascii=False) + '\n',
        encoding='utf-8')
    (d / 'seleccion.jsonl').write_text(json.dumps({'texto': 'sección de bancos'}) + '\n', encoding='utf-8')
    (d / 'dataset_manifest.json').write_text('{"schema": "x"}', encoding='utf-8')
    return d


@pytest.fixture
def familia_texto(monkeypatch):
    """Una familia de prueba que anonimiza al empaquetar (las reales se comprueban una a una, 113 T8)."""
    monkeypatch.setitem(er.FAMILIAS, 'prueba_texto', {'anonimizacion': 'texto', 'entrenar': 'tools/x.py {datos}',
                                                     'puerta': 'tools/x.py evaluar'})
    return 'prueba_texto'


def test_el_paquete_lleva_su_manifiesto_con_huellas_y_se_verifica(tmp_path):
    """113:RF-4, RF-9: cada fichero con su huella; el paquete releído cuadra."""
    m = er.preparar_paquete(_dataset(tmp_path), familia='asistente_redaccion', revision=REV, repositorio=REPO,
                            destino=tmp_path / 'drive', ahora=_ahora)
    carpeta = tmp_path / 'drive' / f'asistente_redaccion_{REV[:8]}_{m["huella"][:8]}'
    assert carpeta.is_dir() and not list((tmp_path / 'drive').glob('.preparando_*'))
    assert m['revision'] == REV and m['familia'] == 'asistente_redaccion'
    assert {f['ruta'] for f in m['ficheros']} == {'entrenamiento.jsonl', 'seleccion.jsonl', 'dataset_manifest.json'}
    assert er.verificar_paquete(carpeta)['huella'] == m['huella']
    (carpeta / 'datos' / 'seleccion.jsonl').write_text('alterado', encoding='utf-8')
    with pytest.raises(ValueError, match='no coincide'):
        er.verificar_paquete(carpeta)


def test_anonimizado_en_origen_se_copia_byte_a_byte(tmp_path):
    """113:RF-5: el corpus de redacción ya viene anonimizado; sus huellas propias deben seguir valiendo."""
    origen = _dataset(tmp_path)
    m = er.preparar_paquete(origen, familia='asistente_redaccion', revision=REV, repositorio=REPO, destino=tmp_path / 'd', ahora=_ahora)
    assert m['anonimizacion']['modo'] == 'en_origen'
    assert all(f['sha256'] == f['sha256_origen'] for f in m['ficheros'])


def test_la_familia_de_texto_oculta_los_nombres(tmp_path, familia_texto):
    """113:RF-5: en los JSONL de texto se ocultan instalación y razón social; las cifras siguen."""
    m = er.preparar_paquete(_dataset(tmp_path), familia=familia_texto, revision=REV, repositorio=REPO, destino=tmp_path / 'd',
                            ahora=_ahora)
    carpeta = next((tmp_path / 'd').iterdir())
    fila = json.loads((carpeta / 'datos' / 'entrenamiento.jsonl').read_text(encoding='utf-8'))
    assert 'Valle Verde' not in fila['texto'] and 'Hidro Andina' not in fila['texto']
    assert fila['n'] == 3 and m['anonimizacion']['modo'] == 'texto'


@pytest.mark.parametrize('nombre', ['red_sintetica.txt', 'base.mdb', 'paquete.bak', 'medidores.xlsx', 'red.dgs'])
def test_los_datos_crudos_nunca_salen(tmp_path, nombre):
    """113:RF-6: TXT, MDB, .bak, libros y DGS de la distribuidora se rechazan y no se escribe nada."""
    d = _dataset(tmp_path)
    (d / nombre).write_bytes(b'x')
    with pytest.raises(er.PaqueteProhibido, match='dato crudo'):
        er.preparar_paquete(d, familia='asistente_redaccion', revision=REV, repositorio=REPO, destino=tmp_path / 'd', ahora=_ahora)
    assert not (tmp_path / 'd').exists()


@pytest.mark.parametrize('ruta', ['prueba.jsonl', 'sellado/x.jsonl', 'test_holdout.jsonl'])
def test_los_conjuntos_sellados_nunca_salen(tmp_path, ruta):
    """113:RF-6: la partición de prueba y lo sellado se quedan en el equipo."""
    d = _dataset(tmp_path)
    (d / ruta).parent.mkdir(parents=True, exist_ok=True)
    (d / ruta).write_text('{}', encoding='utf-8')
    with pytest.raises(er.PaqueteProhibido, match='sellado'):
        er.preparar_paquete(d, familia='asistente_redaccion', revision=REV, repositorio=REPO, destino=tmp_path / 'd', ahora=_ahora)


def test_cambios_sin_commit_se_avisan():
    """113:RF-4: Colab clona la revisión; lo que no está en un commit no lo vería."""
    assert er.cambios_sin_commit(' M src/a.py\n?? tools/b.py\n') == ['src/a.py', 'tools/b.py']
    assert er.cambios_sin_commit('') == []


def _candidato(raiz: Path, paquete: dict, *, revision=REV, nombre='c1') -> Path:
    c = raiz / 'candidatos' / nombre
    c.mkdir(parents=True)
    (c / 'adaptador.safetensors').write_bytes(b'pesos')
    m = er.manifiesto_candidato(familia=paquete['familia'], revision=revision, paquete=paquete['huella'], semilla=11,
                                entorno={'gpu': 'A100', 'torch': '2.5'}, hiperparametros={'lr': 2e-4},
                                metricas={'perdida': 0.9}, carpeta=c, pruebas=[{'lr': 1e-4, 'perdida': 1.1}],
                                ahora=_ahora)
    (c / 'candidato.json').write_text(json.dumps(m), encoding='utf-8')
    return c


def _paquete(tmp_path):
    m = er.preparar_paquete(_dataset(tmp_path), familia='asistente_redaccion', revision=REV, repositorio=REPO,
                            destino=tmp_path / 'drive', ahora=_ahora)
    return m, er.paquetes_de(tmp_path / 'drive')


def test_el_candidato_trae_entorno_hiperparametros_y_todas_las_pruebas(tmp_path):
    """113:RF-8, RF-9: el manifiesto del candidato registra todas las pruebas de la búsqueda, no solo la ganadora."""
    m, paquetes = _paquete(tmp_path)
    c = _candidato(tmp_path, m)
    dato = er.verificar_candidato(c, revision=REV, paquetes=paquetes)
    assert dato['pruebas'] == [{'lr': 1e-4, 'perdida': 1.1}] and dato['entorno']['gpu'] == 'A100'
    assert dato['semilla'] == 11 and dato['hiperparametros'] == {'lr': 2e-4}


def test_se_rechaza_el_candidato_de_otra_revision(tmp_path):
    """113:RF-10: entrenado con otro código: se rechaza con su motivo."""
    m, paquetes = _paquete(tmp_path)
    c = _candidato(tmp_path, m, revision=OTRA_REV)
    with pytest.raises(er.CandidatoRechazado, match='revisión'):
        er.verificar_candidato(c, revision=REV, paquetes=paquetes)


def test_se_rechaza_el_candidato_de_un_paquete_ajeno_o_alterado(tmp_path):
    """113:RF-10: un paquete que no salió de aquí, o un artefacto cambiado, no entran."""
    m, paquetes = _paquete(tmp_path)
    ajeno = dict(m, huella='f' * 64)
    with pytest.raises(er.CandidatoRechazado, match='no salió de este equipo'):
        er.verificar_candidato(_candidato(tmp_path, ajeno, nombre='c2'), revision=REV, paquetes=paquetes)
    c = _candidato(tmp_path, m, nombre='c3')
    (c / 'adaptador.safetensors').write_bytes(b'otros pesos')
    with pytest.raises(er.CandidatoRechazado, match='huella'):
        er.verificar_candidato(c, revision=REV, paquetes=paquetes)


def test_traer_copia_los_validos_sin_activarlos_y_dice_por_que_rechaza(tmp_path):
    """113:RF-10, RF-11: los válidos quedan en local con la orden de su puerta; nada se activa."""
    m, paquetes = _paquete(tmp_path)
    _candidato(tmp_path, m, nombre='bueno')
    _candidato(tmp_path, m, revision=OTRA_REV, nombre='viejo')
    r = {x['candidato']: x for x in er.traer_candidatos(tmp_path / 'candidatos', tmp_path / 'local', revision=REV,
                                                         paquetes=paquetes)}
    assert r['bueno']['aceptado'] and r['bueno']['activado'] is False
    assert r['bueno']['puerta'] == 'tools/asistente_qlora.py evaluar'
    assert (tmp_path / 'local' / 'asistente_redaccion' / 'bueno' / 'candidato.json').is_file()
    assert not r['viejo']['aceptado'] and 'revisión' in r['viejo']['motivo']
    assert not (tmp_path / 'local' / 'asistente_redaccion' / 'viejo').exists()


def test_datos_nuevos_proponen_reentrenar():
    """113:RF-13: crecer lo bastante propone reentrenar; poco no."""
    assert er.hay_datos_nuevos(1300, 1000)
    assert not er.hay_datos_nuevos(1030, 1000)
    assert er.hay_datos_nuevos(60, 0)


def test_el_registro_avisa_cuando_el_dataset_crecio(tmp_path):
    """113:RF-13: se anota con cuántos ejemplos se preparó; al crecer lo bastante, se propone reentrenar."""
    d = _dataset(tmp_path)
    sellada = d / 'prueba_sellada'
    sellada.mkdir()
    (sellada / 'prueba.jsonl').write_text('{"a": 1}\n' * 500, encoding='utf-8')
    assert er.ejemplos_de(d) == 2, 'lo sellado no cuenta'
    registro = tmp_path / 'asistente' / 'colab' / er.REGISTRO_PREPARADOS
    assert er.avisos_de_reentreno(registro) == [], 'sin registro, sin avisos ni errores'
    er.registrar_preparado(registro, familia='asistente_redaccion', origen=d, ejemplos=er.ejemplos_de(d), huella='h',
                           ahora=_ahora)
    assert er.avisos_de_reentreno(registro) == []
    with (d / 'entrenamiento.jsonl').open('a', encoding='utf-8') as f:
        f.write('{"texto": "nuevo"}\n' * 60)
    aviso, = er.avisos_de_reentreno(registro)
    assert (aviso['familia'], aviso['ejemplos_al_preparar'], aviso['ejemplos'], aviso['nuevos']) == (
        'asistente_redaccion', 2, 62, 60)
    registro.write_text('{roto', encoding='utf-8')
    assert er.avisos_de_reentreno(registro) == [], 'un registro ilegible nunca bloquea'


def test_lo_local_no_depende_de_colab(tmp_path):
    """113:RF-16: sin Drive, entrenar en este equipo sigue disponible y la orden es la misma que en Colab."""
    sin_drive = er.opciones_de_entrenamiento(None)
    # 113:RF-99, RF-100: sin Drive, este equipo es la opción por defecto, con su presupuesto.
    assert sin_drive[0] == {'donde': 'local', 'disponible': True, 'texto': 'En este equipo', 'por_defecto': True,
                            'presupuesto': er.texto_presupuesto('local')}
    assert sin_drive[1]['disponible'] is False
    assert er.opciones_de_entrenamiento(tmp_path)[1]['disponible'] is True
    assert er.carpeta_drive({er.VARIABLE_DRIVE: str(tmp_path)}) == tmp_path
    local = er.orden_de_entrenamiento('asistente_redaccion', datos='D:/corpus', salida='D:/sal')
    # 113:RF-85: la misma orden lleva --descargar-base: en el equipo la base ya está y no se baja nada.
    assert local == ('tools/asistente_qlora.py entrenar --dataset D:/corpus --salida D:/sal --epocas 1 --semilla 11 '
                     '--descargar-base')


#: 113 T8: las familias que entran en Colab, cada una con su orden ensayada (D:/csg/PM_IMPL/T8_113, fuera del repo).
_FAMILIAS_T8 = {
    'asistente_redaccion': 'en_origen',
    'pronostico_demanda': 'tal_cual',
    'madrl_obras': 'grafo',
    'madrl_obras': 'grafo',              # 113:RF-23: con seudónimos estables desde el 2026-11-28
    'interprete_ordenes': 'en_origen',
    'interprete_ordenes_cruzada': 'en_origen',
    'masac_obras': 'grafo',              # 113:RF-58, RF-63 (114:RF-24): la red del gemelo con seudónimos
    'pinn_gemelo': 'en_origen',          # 113:RF-58, RF-59: los episodios ya salen con seudónimos
    'asistente_conocimiento': 'en_origen',  # 072:RF-101: con los seudónimos ya puestos al construir el corpus
    # 113:RF-140 a RF-149: sin nombres al exportar (los informes), seudonimizado al sellar (el v7) o desde el búfer (PINN).
    'asistente_ordenes_llm': 'en_origen',
    'clasificador_informes': 'en_origen',
    'pinn_fases': 'en_origen',
    'multitarea_red': 'en_origen',                                                   # 118:RF-106
    'masac_operacion': 'en_origen',                                                  # 113:RF-187
}
_RAIZ = Path(__file__).resolve().parents[1]


def test_entran_en_colab_las_familias_ensayadas():
    """113:RF-16 / 113:RF-18 / 113:RF-21: Colab ofrece cada familia ensayada, el intérprete de órdenes con y sin
    validación cruzada incluido (113 T8)."""
    assert sorted(set(_FAMILIAS_T8) - set(er.FAMILIAS)) == []


@pytest.mark.parametrize('familia', sorted(_FAMILIAS_T8))
def test_cada_familia_entrena_con_una_orden_de_tools_y_su_puerta_local(familia):
    """113:RF-5, RF-11, RF-16: cada familia de Colab con su guion de ``tools/``, su puerta local y su anonimización."""
    f = er.FAMILIAS[familia]
    assert f['anonimizacion'] == _FAMILIAS_T8[familia]
    assert f['anonimizacion'] in er._DETALLE_ANONIMIZACION
    for clave in ('entrenar', 'puerta'):
        guion = f[clave].split()[0]
        assert guion.startswith('tools/') and (_RAIZ / guion).is_file(), f'{familia}: {clave} sin guion ({guion})'


@pytest.mark.parametrize('familia', sorted(_FAMILIAS_T8))
def test_la_orden_de_cada_familia_lleva_sus_datos_su_salida_y_su_semilla(familia):
    """113:RF-9, RF-14, RF-16: la orden se arma entera con ``{datos}``, ``{salida}``, ``{epocas}`` y ``{semilla}``; la
    semilla es la del candidato y lo que escribe queda en su carpeta de salida (lo que el cuaderno sella como candidato)."""
    orden = er.orden_de_entrenamiento(familia, datos='/d/paq/datos', salida='/d/cand/s13', semilla=13, epocas=2)
    assert '{' not in orden and '}' not in orden
    assert '/d/paq/datos' in orden and '/d/cand/s13' in orden
    assert re.search(r'--semillas? 13(\s|$)', orden), orden      # el intérprete la llama --semillas


def test_las_ordenes_son_las_ensayadas():
    """113:RF-16: la orden que ejecuta Colab es la misma que se ensayó en el equipo, opción por opción (113 T8)."""
    assert er.orden_de_entrenamiento('pronostico_demanda', datos='D', salida='S', semilla=11, epocas=1) == (
        'tools/pronostico_demanda.py --dataset D --exogenas D/exogenas '
        '--modelos nhits,nbeatsx,patchtst,tft,timesnet,tide,bitcn,gru,lightgbm '               # 089:RF-138
        '--semilla 11 --output-json S/competicion.json')
    assert er.orden_de_entrenamiento('madrl_obras', datos='D', salida='S', semilla=12, epocas=1) == (
        'tools/madrl_entrenar.py --grafo D/grafo.json --parametros D/parametros.json '
        '--politica gatv2 --iteraciones 40 --semilla 12 --dispositivo cuda '
        '--salida S/resultado.json --modelo-salida S/modelo --metricas S/metricas.csv '        # 074:RF-33
        '--episodios D/episodios '                                                    # 113:RF-89
        '--sistemas D/sistemas.json --demostraciones D/coordinador '                   # 114:RF-123, RF-124
        '--regulatorio D/regulatorio '                                                # 114:RF-131
        '--pide D/pide --por-fases')                                                              # 113:RF-125, RF-126, 114:RF-167
    assert er.FAMILIAS['pronostico_demanda']['puerta'] == 'tools/pronostico_demanda.py --dataset'
    assert er.FAMILIAS['madrl_obras']['puerta'] == 'tools/madrl_puerta.py aplicar'
    # 113:RF-18 a RF-20: el intérprete entrena en Colab con la parte del corpus que sale, y su puerta es la local.
    assert er.orden_de_entrenamiento('interprete_ordenes', datos='D', salida='S', semilla=13, epocas=3) == (
        'tools/asistente_entrenar.py --solo-entrenar D --afinar --semillas 13 --descargar-codificador '
        '--output-json S/resumen.json')
    assert er.FAMILIAS['interprete_ordenes']['puerta'] == 'tools/asistente_entrenar.py --examinar-colab'
    # 113:RF-21: la validación cruzada de la 070 en Colab, con la misma orden y la misma puerta local.
    assert er.orden_de_entrenamiento('interprete_ordenes_cruzada', datos='D', salida='S', semilla=13) == (
        'tools/asistente_entrenar.py --solo-entrenar D --afinar --validacion-cruzada --semillas 13 '
        '--descargar-codificador --output-json S/resumen.json')
    assert er.FAMILIAS['interprete_ordenes_cruzada']['puerta'] == er.FAMILIAS['interprete_ordenes']['puerta']
    # 113:RF-58 (114:RF-24, RF-25): MASAC entrena en CUDA desde la red y los parámetros del paquete.
    assert er.orden_de_entrenamiento('masac_obras', datos='D', salida='S', semilla=11) == (
        'tools/masac_agente.py entrenar --grafo D/grafo.json --parametros D/parametros.json --episodios 200 '
        '--semilla 11 --dispositivo cuda --salida S/resultado.json --modelo-salida S/modelo '
        '--metricas S/metricas.csv '                                                         # 114:RF-66
        '--sistemas D/sistemas.json --demostraciones D/coordinador '                         # 114:RF-123, RF-124
        '--transiciones D/episodios '                                                        # 114:RF-56
        '--regulatorio D/regulatorio '                                                       # 114:RF-131
        '--pide D/pide --por-fases --por-subred')                                                                     # 113:RF-125, RF-126, 114:RF-167
    assert er.FAMILIAS['masac_obras']['puerta'] == 'tools/masac_agente.py examinar'
    # 113:RF-59 a RF-61: la PINN ajusta en Colab con su carpeta de modelos aparte; la puerta es la del equipo.
    assert er.orden_de_entrenamiento('pinn_gemelo', datos='D', salida='S', semilla=12) == (
        'tools/digital_twin_entrenar.py --solo-entrenar D --salida S/modelo --semilla 12 --output-json S/resumen.json')
    assert er.FAMILIAS['pinn_gemelo']['puerta'] == 'tools/digital_twin_entrenar.py --examinar-colab'


def test_un_solo_entrenamiento_completo_cubre_todas_las_familias():
    """113:RF-58 — «el entrenamiento tiene que ser uno solo completo»: Colab ofrece cada familia que aprende el conversor
    (la GRU temporal fuera, con su motivo escrito), y el cuaderno las entrena en cola sin nombrar ninguna, así que una
    familia nueva entra sola en la misma ejecución."""
    assert set(er.FAMILIAS) == {'asistente_redaccion', 'asistente_conocimiento', 'interprete_ordenes',
                                'interprete_ordenes_cruzada',
                                'pronostico_demanda', 'madrl_obras', 'masac_obras', 'pinn_gemelo',
                                # 113:RF-140 a RF-149 (08-12): las que faltaban
                                'asistente_ordenes_llm', 'clasificador_informes', 'pinn_fases', 'multitarea_red',
                                'masac_operacion'}                                   # 113:RF-187 (30-12)
    fuente = (_RAIZ / 'src/convertersmartgrid/aplicacion/entrenamiento_remoto.py').read_text(encoding='utf-8')
    assert 'digital_twin_temporal_entrenar.py' in fuente and 'libros' in fuente, 'la GRU temporal, fuera con su motivo'
    cuaderno = json.loads((_RAIZ / er.CUADERNO).read_text(encoding='utf-8'))
    codigo = '\n'.join(''.join(c['source']) for c in cuaderno['cells'] if c['cell_type'] == 'code')
    for familia in er.FAMILIAS:
        assert familia not in codigo, f'el cuaderno no nombra familias: {familia}'
    assert 'er.orden_de_entrenamiento(FAMILIA' in codigo and 'for PAQUETE_EN_CURSO in COLA' in codigo


def test_solo_el_qlora_pide_su_experimento_autorizado():
    """113:RF-16: ``--experimento-autorizado`` es del QLoRA; el cuaderno lo añade solo a la familia que lo declara, y
    las demás reciben su orden sin opciones que su guion rechazaría."""
    con = {f for f, d in er.FAMILIAS.items() if 'autorizar' in d}
    assert con == {'asistente_redaccion'}
    assert er.FAMILIAS['asistente_redaccion']['autorizar'].format(experimento='072-T9b') == (
        '--experimento-autorizado 072-T9b')
    fuente = '\n'.join(''.join(c['source']) for c in json.loads(CUADERNO.read_text(encoding='utf-8'))['cells'])
    assert "['--experimento-autorizado', EXPERIMENTO]" not in fuente
    assert ".get('autorizar', '').format(experimento=EXPERIMENTO)" in fuente


def test_la_url_de_colab_fija_la_revision():
    """113:RF-2: el cuaderno se abre en el commit exacto de GitHub."""
    assert er.url_colab(REV, repositorio=REPO) == (f'https://colab.research.google.com/github/{REPO}/blob/{REV}/'
                                                   'notebooks/ConverterSmartGrid.ipynb')
    with pytest.raises(ValueError):
        er.url_colab('main', repositorio=REPO)
    with pytest.raises(ValueError):
        er.url_colab(REV, repositorio='sin barra')


@pytest.mark.parametrize('remoto', ('https://github.com/dueno/proyecto.git\n', 'https://github.com/dueno/proyecto',
                                    'git@github.com:dueno/proyecto.git', 'https://x-access-token:t@github.com/dueno/proyecto.git'))
def test_el_repositorio_sale_del_remoto_del_clon(remoto):
    """113:RF-2: el nombre del repositorio no se fija en el código: sale del remoto ``origin``."""
    assert er.repositorio_de(remoto) == REPO


def test_un_remoto_que_no_es_de_github_se_rechaza():
    """113:RF-2: sin un remoto de GitHub, Colab no podría clonar; se dice en vez de abrir otro repositorio."""
    for remoto in ('', 'D:/repos/proyecto', 'https://gitlab.com/dueno/proyecto.git'):
        with pytest.raises(ValueError, match='GitHub'):
            er.repositorio_de(remoto)


CUADERNO = Path(__file__).resolve().parents[1] / 'notebooks' / 'ConverterSmartGrid.ipynb'


def test_el_cuaderno_no_lleva_salidas_datos_ni_credenciales():
    """113:RF-1: el cuaderno del repositorio público va sin ejecutar y sin secretos."""
    nb = json.loads(CUADERNO.read_text(encoding='utf-8'))
    codigo = [c for c in nb['cells'] if c['cell_type'] == 'code']
    assert codigo and all(c['outputs'] == [] and c['execution_count'] is None for c in codigo)
    texto = CUADERNO.read_text(encoding='utf-8')
    for prohibido in ('ghp_', 'github_pat_', 'AIza', 'ya29.', 'BEGIN PRIVATE KEY', 'password', 'D:/', 'D:\\'):
        assert prohibido not in texto, prohibido


def test_el_cuaderno_tiene_su_enlace_directo_a_colab():
    """113:RF-17: la primera celda abre el cuaderno en Colab con un clic, desde GitHub.

    En Markdown y no en HTML: el 2026-12-01 el usuario no veía el botón en el visor de cuadernos de VS Code, que no
    dibujaba el enlace HTML con su imagen; el de Markdown se ve en VS Code, GitHub y Colab, y si la imagen no carga
    queda su texto «Abrir en Colab» como enlace."""
    primera = ''.join(json.loads(CUADERNO.read_text(encoding='utf-8'))['cells'][0]['source'])
    assert ('[![Abrir en Colab](https://colab.research.google.com/assets/colab-badge.svg)]'
            '(https://colab.research.google.com/github/') in primera
    assert '/blob/main/notebooks/ConverterSmartGrid.ipynb)' in primera
    assert '<a href=' not in primera, 'el botón en HTML no se ve en VS Code'


def test_el_cuaderno_clona_la_revision_del_paquete_y_usa_las_ordenes_locales():
    """113:RF-2, RF-3, RF-7, RF-14, RF-16: la revisión sale del manifiesto y se comprueba; entrena con la orden de
    tools/ que da el módulo (la misma que en el equipo) y retoma desde su punto de control."""
    fuente = '\n'.join(''.join(c['source']) for c in json.loads(CUADERNO.read_text(encoding='utf-8'))['cells'])
    assert "REVISION, FAMILIA = MANIFIESTO['revision'], MANIFIESTO['familia']" in fuente
    assert "MANIFIESTO['repositorio']" in fuente, 'el repositorio sale del paquete, no del cuaderno'
    assert "'checkout', '--quiet', '--detach', REVISION" in fuente and 'assert cabeza == REVISION' in fuente
    assert "userdata.get('GITHUB_TOKEN')" in fuente
    assert 'requirements.txt' in fuente and 'er.verificar_paquete(CARPETA)' in fuente
    assert 'er.orden_de_entrenamiento(' in fuente and "rglob('progreso_*')" in fuente
    assert 'er.manifiesto_candidato(' in fuente and 'er.perfil_colab(' in fuente


def test_la_previa_dice_que_sube_y_que_lo_impide(tmp_path):
    """113:RF-4: antes de confirmar, el operador ve cuántos ficheros, cuánto pesan y lo que no puede salir."""
    d = _dataset(tmp_path)
    p = er.previa_paquete(d, familia='asistente_redaccion')
    assert p['ficheros'] == 3 and p['bytes'] > 0 and p['prohibidos'] == []
    (d / 'base.mdb').write_bytes(b'x')
    assert er.previa_paquete(d, familia='asistente_redaccion')['prohibidos'] == ['base.mdb: dato crudo de la '
                                                                               'distribuidora (.mdb)']


def test_colab_pro_entrena_mas_que_el_equipo_segun_su_gpu():
    """113:RF-8, RF-16: A100 y L4 entrenan más épocas y semillas que el equipo; sin GPU no se entrena en Colab."""
    a100 = er.perfil_colab('NVIDIA A100-SXM4-40GB', 39.6)
    assert a100['epocas'] == 3 and a100['semillas'] == [11, 12, 13]
    assert er.perfil_colab('NVIDIA L4', 22.5)['semillas'] == [11, 12]
    t4 = er.perfil_colab('Tesla T4', 15.0)
    assert t4['epocas'] == 1 and 'H100' in t4['nota']
    with pytest.raises(er.SinGpu):
        er.perfil_colab(None, None)


def _web(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from convertersmartgrid.presentacion.web.app import create_app

    monkeypatch.setenv('CSG_ASISTENTE_DATA', str(tmp_path / 'asistente'))
    monkeypatch.setenv('CSG_WEB_FRONTEND', str(tmp_path / 'sin_front'))
    monkeypatch.delenv(er.VARIABLE_DRIVE, raising=False)
    monkeypatch.setattr(er, 'DRIVE_ESCRITORIO', tmp_path / 'sin_unidad' / 'ConverterSmartGrid' / 'colab')
    return TestClient(create_app(tmp_path / 'web'))


def test_la_web_sin_drive_solo_ofrece_este_equipo(tmp_path, monkeypatch):
    """113:RF-16: sin Drive, la web ofrece entrenar en este equipo y no da ningún error."""
    with _web(tmp_path, monkeypatch) as c:
        r = c.get('/api/entrenamiento/colab')
        assert r.status_code == 200, r.text
        opciones = {o['donde']: o for o in r.json()['opciones']}
        assert opciones['local']['disponible'] is True and opciones['colab']['disponible'] is False
        assert r.json()['drive'] is None


def test_la_web_prepara_solo_con_la_confirmacion_del_operador(tmp_path, monkeypatch):
    """113:RF-4, RF-6: previa con confirmación de un solo uso; un programa no saca datos; lo crudo no tiene confirmación."""
    d = _dataset(tmp_path)
    with _web(tmp_path, monkeypatch) as c:
        monkeypatch.setenv(er.VARIABLE_DRIVE, str(tmp_path / 'drive'))
        cuerpo = {'familia': 'asistente_redaccion', 'dataset': str(d)}
        programa = c.post('/api/entrenamiento/colab/preparar', json=cuerpo, headers={'Authorization': 'Bearer x'})
        assert programa.status_code == 403
        previa = c.post('/api/entrenamiento/colab/preparar', json=cuerpo).json()
        assert previa['ficheros'] == 3 and previa['confirmacion'] and len(previa['revision']) == 40
        assert not (tmp_path / 'drive' / 'paquetes').exists(), 'la previa no sube nada'
        hecho = c.post('/api/entrenamiento/colab/preparar', json={**cuerpo, 'confirmacion': previa['confirmacion']})
        assert hecho.status_code == 200, hecho.text
        assert hecho.json()['colab'].startswith('https://colab.research.google.com/github/')
        assert (tmp_path / 'drive' / 'paquetes' / hecho.json()['paquete'] / 'manifiesto.json').is_file()
        otra = c.post('/api/entrenamiento/colab/preparar', json={**cuerpo, 'confirmacion': previa['confirmacion']})
        assert otra.status_code == 409, 'la confirmación vale una sola vez'
        assert c.get('/api/entrenamiento/colab').json()['reentrenar'] == []
        with (d / 'entrenamiento.jsonl').open('a', encoding='utf-8') as f:
            f.write('{"texto": "nuevo"}\n' * 60)
        aviso, = c.get('/api/entrenamiento/colab').json()['reentrenar']
        assert aviso['familia'] == 'asistente_redaccion' and aviso['nuevos'] == 60, 'RF-13: la web lo avisa'
        (d / 'base.mdb').write_bytes(b'x')
        cruda = c.post('/api/entrenamiento/colab/preparar', json=cuerpo).json()
        assert cruda['confirmacion'] is None and cruda['prohibidos']


def test_el_dataset_json_sale_sin_los_libros_de_la_distribuidora(tmp_path):
    """113:RF-6 — 113 T8 (27-11): el ``dataset.json`` del pronóstico lleva ``libros`` y ``avisos`` con los nombres de los
    libros de la distribuidora; el paquete los quita y conserva lo demás, también en el modo «tal cual»."""
    import json

    from convertersmartgrid.aplicacion import entrenamiento_remoto as er

    origen = tmp_path / 'ds'
    origen.mkdir()
    (origen / 'dataset.json').write_text(json.dumps({'huella': 'abc', 'libros': ['Empresa X 2026.xlsx'],
                                                     'avisos': ['falta Empresa X'], 'series': 84}), encoding='utf-8')
    (origen / 'curvas.parquet').write_bytes(b'PAR1')
    m = er.preparar_paquete(origen, familia='pronostico_demanda', revision='a' * 40, destino=tmp_path / 'out',
                            repositorio=er.REPOSITORIO if hasattr(er, 'REPOSITORIO') else 'org/repo')
    paquete = next((tmp_path / 'out').iterdir())
    datos = json.loads((paquete / 'datos' / 'dataset.json').read_text(encoding='utf-8'))
    assert datos == {'huella': 'abc', 'series': 84, 'libros': [], 'avisos': []}, datos   # vacíos: Colab los lee
    assert 'Empresa X' not in (paquete / 'datos' / 'dataset.json').read_text(encoding='utf-8')
    assert {f['ruta'] for f in m['ficheros']} == {'dataset.json', 'curvas.parquet'}


def test_113_rf23_el_grafo_sale_sin_nombres_y_con_la_misma_red(tmp_path, monkeypatch):
    """113:RF-23 — el grafo de LL203 para MADRL llevaba la estructura del proyecto, los códigos de SED y el nombre de un
    cliente en una barra; sale con cada objeto de DIgSILENT cambiado por un seudónimo estable de su clase y la red igual
    de conectada."""
    import json

    from convertersmartgrid.aplicacion import entrenamiento_remoto as er

    assert hasattr(er, 'grafo_sin_nombres'), 'falta 113:RF-23'
    a = 'ElmTerm:Network Model.IntPrjfolder/Net.ElmNet/NODE_1_CLIENTEX.ElmTerm'
    b = 'ElmTerm:Network Model.IntPrjfolder/Net.ElmNet/9131.ElmTerm'
    g = {'nodos': {a: {'kv': 22.9}, b: {'kv': 22.9}},
         'ramas': [{'id': 'ElmLne:Network Model.IntPrjfolder/Net.ElmNet/SEC_1.ElmLne', 'desde': a, 'hasta': b,
                    'r_ohm': 0.02}]}
    s = er.grafo_sin_nombres(g, b'sal')
    texto = json.dumps(s)
    assert 'CLIENTEX' not in texto and 'Network Model' not in texto and 'SEC_1' not in texto
    assert set(s['nodos']) == {s['ramas'][0]['desde'], s['ramas'][0]['hasta']}, 'la misma red'
    assert all(k.startswith('ElmTerm:') for k in s['nodos']) and s['ramas'][0]['r_ohm'] == 0.02
    assert er.grafo_sin_nombres(g, b'sal') == s, 'estable'
    origen = tmp_path / 'ds'
    origen.mkdir()
    (origen / 'grafo.json').write_text(json.dumps(g), encoding='utf-8')
    monkeypatch.setattr(er, '_sal_colab', lambda: b'sal')
    er.preparar_paquete(origen, familia='madrl_obras', revision='a' * 40, destino=tmp_path / 'out', repositorio='org/repo',
                        factibilidad=_factible)
    paquete = next((tmp_path / 'out').iterdir())
    assert 'CLIENTEX' not in (paquete / 'datos' / 'grafo.json').read_text(encoding='utf-8')


# ---------------------------------------------------------------- 113:RF-23 y aclaración de RF-6 (2026-11-28)

def _grafo_con_nombres() -> dict:
    """La red de juguete de la 114 con los nombres que da DIgSILENT: rutas de objeto con la red, la SED y un cliente."""
    from convertersmartgrid.adaptadores.masac_entorno import red_sintetica

    base = red_sintetica(7, sistemas=1, sets=1, alimentadores=1, barras=4, carga_mw=1.6)  # 114:RF-164: con 0,4 ya cumplía
    nombre = {n: f'ElmTerm:Red\\ALIM_PRUEBA.ElmNet\\{n}_CLIENTEFALSO.ElmTerm' for n in base['nodos']}
    return {'nodos': {nombre[n]: d for n, d in base['nodos'].items()},
            'ramas': [{**r, 'id': f"{r['clase']}:Red\\ALIM_PRUEBA.ElmNet\\SEDFALSA_{r['id']}.{r['clase']}",
                       'desde': nombre[r['desde']], 'hasta': nombre[r['hasta']]} for r in base['ramas']]}


def test_el_grafo_de_madrl_sale_con_seudonimos_estables(tmp_path, monkeypatch):
    """113:RF-23 — el grafo de un alimentador real llevaba la estructura del proyecto, códigos de SED y el nombre de un
    cliente en una barra; sale con cada ruta de objeto cambiada por un seudónimo de su clase, la misma ruta siempre con
    el mismo, y la topología y los valores eléctricos tal cual."""
    monkeypatch.setenv('CSG_ASISTENTE_DATA', str(tmp_path / 'asistente'))
    origen = tmp_path / 'red'
    origen.mkdir()
    grafo = _grafo_con_nombres()
    (origen / 'grafo.json').write_text(json.dumps(grafo), encoding='utf-8')
    m = er.preparar_paquete(origen, familia='madrl_obras', revision=REV, destino=tmp_path / 'drive',
                            repositorio=REPO, factibilidad=_factible)
    assert m['anonimizacion']['modo'] == 'grafo'
    paquete = next((tmp_path / 'drive').iterdir())
    texto = (paquete / 'datos' / 'grafo.json').read_text(encoding='utf-8')
    for nombre in ('CLIENTEFALSO', 'SEDFALSA', 'ALIM_PRUEBA', 'ElmNet'):
        assert nombre not in texto, nombre
    salida = json.loads(texto)
    assert all(k.startswith('ElmTerm:') for k in salida['nodos'])
    assert sorted(salida['nodos'].values(), key=json.dumps) == sorted(grafo['nodos'].values(), key=json.dumps)
    for antes, despues in zip(grafo['ramas'], salida['ramas'], strict=True):
        assert despues['id'].startswith(antes['clase'] + ':')
        assert despues['desde'] in salida['nodos'] and despues['hasta'] in salida['nodos'], 'la red sigue conectada'
        assert {k: v for k, v in despues.items() if k not in ('id', 'desde', 'hasta')} == \
            {k: v for k, v in antes.items() if k not in ('id', 'desde', 'hasta')}
    otra = tmp_path / 'otra'
    otra.mkdir()
    (otra / 'grafo.json').write_text(json.dumps(grafo), encoding='utf-8')
    er.preparar_paquete(otra, familia='madrl_obras', revision=REV, destino=tmp_path / 'drive2', repositorio=REPO, factibilidad=_factible)
    assert (next((tmp_path / 'drive2').iterdir()) / 'datos' / 'grafo.json').read_text(encoding='utf-8') == texto, \
        'la misma red da los mismos seudónimos'
    assert not any('sal_seudonimos' in f['ruta'] for f in m['ficheros']), 'la sal no sale'


def test_el_dataset_del_pronostico_sale_sin_libros_y_se_abre_con_su_huella(tmp_path):
    """113:RF-6 (aclaración del 2026-11-28) — cada serie del dataset llevaba en su fuente los libros y el medidor de la
    distribuidora, y lo apartado y los avisos los nombraban; salen vacíos y el dataset se sigue abriendo en Colab con su
    huella (antes se quitaba ``libros`` y ``abrir_dataset`` la pedía)."""
    import numpy as np

    from convertersmartgrid.adaptadores import pronostico_demanda as pdm

    t = np.arange('2026-01-01T00:00', '2026-01-03T00:00', dtype='datetime64[h]').astype('datetime64[ns]')
    fuente = {'medidor': 'MEDIDOR_SECRETO', 'libros': ['Libro Secreto 2026.xlsx'], 'avisos': ['Libro Secreto: hueco'],
              'central_descontada': False}
    objetivos = [pdm.Objetivo('cabecera', 'AL001', 'kW', 'kW', pdm.CurvaCompacta(t, np.linspace(100, 200, len(t))),
                              fuente)]
    dataset = pdm.Dataset(objetivos, [{'objetivo': 'libro:Libro Secreto 2026.xlsx', 'motivo': 'Libro Secreto roto'}],
                          [{'nombre': 'Libro Secreto 2026.xlsx'}], {'cabecera': '2026-01-02'},
                          avisos=['Libro Secreto 2026.xlsx: hasta enero'])
    origen = tmp_path / 'dataset'
    huella = pdm.guardar_dataset(dataset, origen)
    er.preparar_paquete(origen, familia='pronostico_demanda', revision=REV, destino=tmp_path / 'drive',
                        repositorio=REPO)
    datos = next((tmp_path / 'drive').iterdir()) / 'datos'
    for f in sorted(datos.glob('*.json')):
        texto = f.read_text(encoding='utf-8')
        assert 'Secreto' not in texto and 'SECRETO' not in texto, f.name
    abierto = pdm.abrir_dataset(datos)
    assert abierto.huella == huella and [o.ident for o in abierto.objetivos] == ['AL001']


# ---------------------------------------------------------------- 113:RF-24 a RF-32: desde la web, sin rutas

def _guardar_red(proyecto: str, grafo: dict | None) -> None:
    from test_digital_twin_episode import _payload

    from convertersmartgrid.adaptadores.digital_twin.buffer import BuferEpisodios
    from convertersmartgrid.dominio.digital_twin import episode as ep

    p = _payload()
    p['nativo'].update(project=proyecto, feeders=['S0T0F0'])
    if grafo is not None:
        p['topologia'] = {'frontera': ['SEC_1'], 'grafo': grafo}
    BuferEpisodios().guardar(ep.leer_episodio(p))


def test_el_bufer_da_los_proyectos_con_red(tmp_path, monkeypatch):
    """113:RF-26 — la lista que elige el operador: solo los proyectos con una red capturada en el gemelo."""
    from convertersmartgrid.adaptadores.digital_twin.buffer import BuferEpisodios

    monkeypatch.setenv('CSG_TWIN_DATA', str(tmp_path / 'gemelo'))
    _guardar_red('CON_RED', _grafo_con_nombres())
    _guardar_red('SIN_RED', None)
    assert BuferEpisodios().proyectos_con_red() == ['CON_RED']


@pytest.fixture
def web_colab(tmp_path, monkeypatch):
    """La web con Drive, almacén y gemelo en temporales; nada sale a la red."""
    from convertersmartgrid.aplicacion import dataset_regulatorio as dr

    monkeypatch.setenv('CSG_TWIN_DATA', str(tmp_path / 'gemelo'))
    # 113:RF-133: el paquete de obras lleva el dataset regulatorio vigente del equipo, que se busca en
    # CSG_DATASET_REGULATORIO o en CSG_FUENTES_NORMATIVAS. Con la suite completa (puerta del 09-12) el de este equipo
    # entraba y el paquete pasaba de 2 a 7 ficheros; aquí se prueba sin él, y con él en test_dataset_regulatorio_colab.
    monkeypatch.delenv(dr.VARIABLE, raising=False)
    monkeypatch.delenv(dr.VARIABLE_FUENTES, raising=False)
    # 118:RF-49: la base de obras de la sesión la llenan otras pruebas (la escalera guarda su elegida); con obras, el
    # paquete lleva su carpeta y pasaba de 2 a 6 ficheros según el orden. Aquí, vacía; con obras, en su prueba.
    from convertersmartgrid.aplicacion import catalogo_obras
    monkeypatch.setattr(catalogo_obras, 'ruta_catalogo', lambda: tmp_path / 'base_obras_vacia.sqlite')
    with _web(tmp_path, monkeypatch) as c:
        monkeypatch.setenv(er.VARIABLE_DRIVE, str(tmp_path / 'drive'))
        wid = c.post('/api/workspaces', json={'name': 'colab'}).json()['id']
        yield c, wid


def test_el_panel_da_cada_familia_con_su_dataset_o_lo_que_falta(web_colab, tmp_path, monkeypatch):
    """113:RF-24, RF-28, RF-32 — una fila por familia, sin ninguna ruta que escribir; la que no tiene de dónde sacar su
    dataset dice qué falta y no está lista; el cuaderno se abre en una revisión de GitHub o dice por qué no."""
    # 072:RF-102: los antecedentes de la 116 son del equipo, no del espacio. Con los reales de la suite completa el
    # conocimiento ya tiene sus fuentes (puerta del 2026-12-06): aquí se mira primero el equipo sin ellos.
    antecedentes = os.environ.get('CSG_ANTECEDENTES', '').strip()
    monkeypatch.delenv('CSG_ANTECEDENTES', raising=False)
    c, wid = web_colab
    r = c.get(f'/api/workspaces/{wid}/entrenamiento/colab')
    assert r.status_code == 200, r.text
    panel = r.json()
    filas = {f['familia']: f for f in panel['filas']}
    assert set(filas) == set(er.FAMILIAS)
    for f in filas.values():
        assert f['listo'] is False and f['falta'], f
        assert '/' not in f['falta'] and '\\' not in f['falta'], 'sin rutas en lo que ve el operador'
    assert filas['madrl_obras']['proyectos'] == []
    assert panel['cuaderno']['url'] is None or panel['cuaderno']['url'].startswith(
        'https://colab.research.google.com/github/')
    assert panel['cuaderno']['url'] or panel['cuaderno']['motivo']
    _guardar_red('PRUEBA_COLAB', _grafo_con_nombres())
    from convertersmartgrid.aplicacion.asistente import almacen
    almacen.anotar('ejemplos', {'texto': 'convierte AL001', 'tarea': 'convertir', 'datos': []})
    filas = {f['familia']: f for f in c.get(f'/api/workspaces/{wid}/entrenamiento/colab').json()['filas']}
    assert filas['madrl_obras']['listo'] and filas['madrl_obras']['proyectos'] == ['PRUEBA_COLAB']
    assert filas['interprete_ordenes']['listo'] and filas['interprete_ordenes']['dataset'] == '1 orden del asistente (1 confirmada)'
    assert filas['pronostico_demanda']['listo'] is False, 'sin cabecera en el espacio'
    if antecedentes:
        # Con los antecedentes reales (PIDE, obras, CAPEX, SICODI) y el PIT y los módulos de la biblioteca, el
        # conocimiento tiene todas sus fuentes aunque el espacio esté vacío: preparar construye su corpus.
        monkeypatch.setenv('CSG_ANTECEDENTES', antecedentes)
        filas = {f['familia']: f for f in c.get(f'/api/workspaces/{wid}/entrenamiento/colab').json()['filas']}
        assert filas['asistente_conocimiento']['listo'], filas['asistente_conocimiento']
    # Una ruta no se admite: la petición solo dice la familia y, en MADRL, el proyecto.
    otra = c.post(f'/api/workspaces/{wid}/entrenamiento/colab/previa',
                  json={'familia': 'madrl_obras', 'dataset': str(tmp_path)})
    assert otra.status_code == 422


def test_el_boton_prepara_y_sube_madrl_con_su_confirmacion(web_colab, tmp_path, monkeypatch):
    """113:RF-26, RF-29, RF-30, RF-31, RF-23, 074:RF-15 — la previa dice qué sale sin subir nada; el clic gasta su
    confirmación de un solo uso y un trabajo deja en Drive el paquete con la red del proyecto, con seudónimos, y los
    límites del perfil en su ``parametros.json`` (antes iban escritos en la orden)."""
    from apoyo import esperar_trabajo

    from convertersmartgrid.dominio import perfil_empresa

    monkeypatch.setattr(perfil_empresa, 'bancos_kvar_por_tension', lambda _d: {10.0: 300.0})
    c, wid = web_colab
    _guardar_red('PRUEBA_COLAB', _grafo_con_nombres())
    cuerpo = {'familia': 'madrl_obras', 'proyecto': 'PRUEBA_COLAB'}
    ruta = f'/api/workspaces/{wid}/entrenamiento/colab'
    assert c.post(ruta + '/previa', json=cuerpo, headers={'Authorization': 'Bearer x'}).status_code == 403
    assert c.post(ruta + '/previa', json={**cuerpo, 'proyecto': 'OTRO'}).status_code == 409
    previa = c.post(ruta + '/previa', json=cuerpo)
    assert previa.status_code == 200, previa.text
    p = previa.json()
    assert p['sale'] and p['no_sale'] and p['confirmacion'] and len(p['revision']) == 40
    assert not (tmp_path / 'drive' / 'paquetes').exists(), 'la previa no sube nada'
    assert c.post(ruta + '/preparar', json=cuerpo).status_code == 409, 'sin confirmación no se prepara'
    r = c.post(ruta + '/preparar', json={**cuerpo, 'confirmacion': p['confirmacion']})
    assert r.status_code == 202, r.text
    job = esperar_trabajo(c, r.json())
    assert job['status'] == 'done', job
    hecho = job['result']
    assert hecho['paquete'].startswith('madrl_obras_') and hecho['ficheros'] == 2
    assert 'seudónimo' in hecho['anonimizacion']
    grafo = (tmp_path / 'drive' / 'paquetes' / hecho['paquete'] / 'datos' / 'grafo.json').read_text(encoding='utf-8')
    assert 'CLIENTEFALSO' not in grafo and 'PRUEBA_COLAB' not in grafo
    otra = c.post(ruta + '/preparar', json={**cuerpo, 'confirmacion': p['confirmacion']})
    assert otra.status_code == 409, 'la confirmación vale una sola vez'


def test_113_rf173_rf175_el_panel_marca_lo_que_sube_abrir_en_colab(web_colab, monkeypatch):
    """113:RF-173, RF-175 — cada fila dice si «Abrir en Colab» la sube: solo la que el criterio de reentreno recomienda
    (la cruzada, con la decisión del intérprete); de las demás, el motivo del criterio, sin rutas."""
    from convertersmartgrid.aplicacion.asistente import almacen
    from convertersmartgrid.presentacion.web import services

    decisiones = [{'familia': 'interprete_ordenes', 'recomendar': False,
                   'motivo': '1 órdenes confirmadas o corregidas nuevos: faltan para el mínimo de 50'},
                  {'familia': 'pinn_gemelo', 'recomendar': True, 'motivo': '12 episodios del gemelo nuevos y no hay '
                   'modelo en uso: conviene reentrenarla en Colab (H100)'}]
    monkeypatch.setattr(services, 'recomendaciones_de_reentreno', lambda ahora=None: decisiones)
    c, wid = web_colab
    almacen.anotar('ejemplos', {'texto': 'convierte AL001', 'tarea': 'convertir', 'datos': []})
    ruta = f'/api/workspaces/{wid}/entrenamiento/colab'

    def filas():
        r = c.get(ruta)
        assert r.status_code == 200, r.text
        return {f['familia']: f for f in r.json()['filas']}

    f = filas()
    assert f['interprete_ordenes']['listo'] and not f['interprete_ordenes']['recomendada']
    assert f['interprete_ordenes']['por_que'].startswith('1 órdenes') and '/' not in f['interprete_ordenes']['por_que']
    assert f['interprete_ordenes_cruzada']['recomendada'] is False, 'la cruzada sigue la decisión del intérprete'
    assert f['pinn_gemelo']['recomendada'] is True
    assert f['pronostico_demanda']['recomendada'] is False, 'sin decisión del criterio no se sube'
    assert 'no se sube' in f['pronostico_demanda']['por_que']
    decisiones[0]['recomendar'] = True
    f = filas()
    assert f['interprete_ordenes']['recomendada'] and f['interprete_ordenes_cruzada']['recomendada']


def test_113_rf174_el_manual_deja_el_entrenamiento_en_un_solo_paso():
    """113:RF-174 — usuario, 2026-12-09: «debo entrenar todo de una vez, nada por partes». El manual del operador da un
    único paso: «Abrir en Colab» sube todas las recomendadas, un solo «Ejecutar todo» y «Traer los candidatos» de todas."""
    texto = (Path(__file__).resolve().parents[1] / 'docs' / 'MANUAL_OPERADOR.md').read_text(encoding='utf-8')
    seccion = texto.split('### Entrenar los modelos', 1)[1].split('\n## ', 1)[0]
    assert 'un solo paso' in seccion and 'Ejecutar todo' in seccion and 'Traer los candidatos' in seccion
    assert 'por separado' not in seccion, 'nada por partes'


def test_rf130_entrenar_todo_sube_la_ultima_red_de_cada_sistema_de_una_sola_fuente():
    """113:RF-130 — el búfer del 08-12 tenía ~100 proyectos con red (pruebas, alimentadores sueltos, la misma red desde
    TXT, Access y VNR-GIS): «Entrenar todo» sube la red unida de cada sistema, la última, de la fuente de la importación
    más reciente, y la más reciente primero."""
    from convertersmartgrid.presentacion.web.entrenar_colab import redes_de_sistema

    proyectos = ['20261101-000000_CSG_TXT_SISTEMA_A', '20261102-000000_CSG_TXT_SISTEMA_A',
                 '20261103-000000_CSG_MDB_SISTEMA_A', '20261104-000000_CSG_TXT_SISTEMA_B',
                 '20261105-000000_CSG_TXT_AL001', 'PRUEBA_SUELTA', '20261028-000000_OTRO_SISTEMA_C',
                 '20261101-000000_CSG_VNR_SISTEMA_C']
    assert redes_de_sistema(proyectos) == ['20261104-000000_CSG_TXT_SISTEMA_B', '20261102-000000_CSG_TXT_SISTEMA_A']
    assert redes_de_sistema(['20261105-000000_CSG_TXT_AL001', 'PRUEBA_SUELTA']) == []


def test_rf129_rf130_rf131_rf132_un_solo_boton_sube_madrl_con_la_red_de_todos_los_proyectos(web_colab, tmp_path, monkeypatch):
    """113:RF-129, RF-130, RF-131, RF-132 — usuario, 2026-12-08: «un solo botón entrenar en Colab… con los dataset completo».
    La previa y el paquete de una familia de obras admiten los demás proyectos calibrados, cuya red va en el mismo
    paquete; uno sin red, o una familia que no entrena con varias, se rechaza sin subir nada; y la confirmación de una
    lista de proyectos no vale para otra."""
    import json

    from apoyo import esperar_trabajo

    from convertersmartgrid.dominio import perfil_empresa

    monkeypatch.setattr(perfil_empresa, 'bancos_kvar_por_tension', lambda _d: {10.0: 300.0})
    c, wid = web_colab
    _guardar_red('PRUEBA_COLAB', _grafo_con_nombres())
    _guardar_red('PRUEBA_DOS', _grafo_con_nombres())
    ruta = f'/api/workspaces/{wid}/entrenamiento/colab'
    cuerpo = {'familia': 'madrl_obras', 'proyecto': 'PRUEBA_COLAB', 'otros': ['PRUEBA_DOS']}
    sin_red = c.post(ruta + '/previa', json={**cuerpo, 'otros': ['NINGUNO']})
    assert sin_red.status_code == 409 and 'NINGUNO' in sin_red.json()['detail'], sin_red.text
    assert c.post(ruta + '/previa', json={'familia': 'pinn_gemelo', 'otros': ['PRUEBA_DOS']}).status_code == 409
    previa = c.post(ruta + '/previa', json=cuerpo)
    assert previa.status_code == 200, previa.text
    confirmacion = previa.json()['confirmacion']
    assert not (tmp_path / 'drive' / 'paquetes').exists(), 'la previa no sube nada'
    solo = c.post(ruta + '/preparar', json={**cuerpo, 'otros': [], 'confirmacion': confirmacion})
    assert solo.status_code == 409, 'la confirmación es de esa lista de proyectos'
    # El intento con otra lista la gasta, como cualquier confirmación de un solo uso: el operador revisa de nuevo.
    assert c.post(ruta + '/preparar', json={**cuerpo, 'confirmacion': confirmacion}).status_code == 409
    confirmacion = c.post(ruta + '/previa', json=cuerpo).json()['confirmacion']
    r = c.post(ruta + '/preparar', json={**cuerpo, 'confirmacion': confirmacion})
    assert r.status_code == 202, r.text
    job = esperar_trabajo(c, r.json())
    assert job['status'] == 'done', job
    paquete = tmp_path / 'drive' / 'paquetes' / job['result']['paquete']
    sistemas = json.loads(next(paquete.rglob('sistemas.json')).read_text(encoding='utf-8'))
    assert len(sistemas['sistemas']) + len(sistemas['fuera']) == 2, sistemas
    texto = ''.join(f.read_text(encoding='utf-8', errors='ignore') for f in paquete.rglob('*.json'))
    assert 'PRUEBA_DOS' not in texto and 'PRUEBA_COLAB' not in texto, 'los proyectos salen con seudónimo'
    assert 'colab' in job['result'], 'el clic termina en el cuaderno de Colab, o dice por qué no'
    # RF-132: junto al paquete, el cuaderno de su misma revisión, entero y con sus tildes.
    cuaderno = tmp_path / 'drive' / 'ConverterSmartGrid.ipynb'
    if not any('cuaderno de Drive' in a for a in job['result']['avisos']):
        assert json.loads(cuaderno.read_text(encoding='utf-8'))['cells'], 'el cuaderno de Drive es el del paquete'


def test_masac_y_la_pinn_tienen_su_fila_con_su_dataset(web_colab):
    """113:RF-62, RF-63, RF-24, RF-28 — MASAC elige su proyecto entre los que tienen red en el gemelo, como MADRL; la
    PINN no pide proyecto: usa el búfer entero y, si no tiene ninguna red, dice qué falta."""
    c, wid = web_colab
    ruta = f'/api/workspaces/{wid}/entrenamiento/colab'
    filas = {f['familia']: f for f in c.get(ruta).json()['filas']}
    assert filas['masac_obras']['listo'] is False and filas['masac_obras']['proyectos'] == []
    assert filas['pinn_gemelo']['listo'] is False and filas['pinn_gemelo']['proyectos'] is None
    assert 'gemelo' in filas['pinn_gemelo']['falta']
    _guardar_red('PRUEBA_COLAB', _grafo_con_nombres())
    filas = {f['familia']: f for f in c.get(ruta).json()['filas']}
    assert filas['masac_obras']['listo'] and filas['masac_obras']['proyectos'] == ['PRUEBA_COLAB']
    assert filas['pinn_gemelo']['listo'] and filas['pinn_gemelo']['proyectos'] is None
    previa = c.post(ruta + '/previa', json={'familia': 'masac_obras', 'proyecto': 'PRUEBA_COLAB'}).json()
    assert 'modo sombra' in previa['sale'] and 'sal' in previa['no_sale']
    assert c.post(ruta + '/previa', json={'familia': 'masac_obras', 'proyecto': 'OTRO'}).status_code == 409


def test_el_boton_prepara_masac_con_la_red_y_los_limites_del_modo_sombra(web_colab, tmp_path, monkeypatch):
    """113:RF-63, RF-23, RF-29 — el paquete de MASAC lleva la red del gemelo con seudónimos y los límites y costos con
    que la usa el modo sombra de la web, los mismos que relee su puerta local; ningún nombre sale."""
    from apoyo import esperar_trabajo

    from convertersmartgrid.adaptadores.masac_entorno import parametros_de
    from convertersmartgrid.dominio import perfil_empresa
    from convertersmartgrid.presentacion.web import agente_sombra

    monkeypatch.setattr(perfil_empresa, 'bancos_kvar_por_tension', lambda _d: {10.0: 300.0})
    c, wid = web_colab
    grafo = _grafo_con_nombres()
    _guardar_red('PRUEBA_COLAB', grafo)
    cuerpo = {'familia': 'masac_obras', 'proyecto': 'PRUEBA_COLAB'}
    ruta = f'/api/workspaces/{wid}/entrenamiento/colab'
    p = c.post(ruta + '/previa', json=cuerpo).json()
    job = esperar_trabajo(c, c.post(ruta + '/preparar', json={**cuerpo, 'confirmacion': p['confirmacion']}).json())
    assert job['status'] == 'done', job
    hecho = job['result']
    assert hecho['paquete'].startswith('masac_obras_') and hecho['ficheros'] == 2
    datos = tmp_path / 'drive' / 'paquetes' / hecho['paquete'] / 'datos'
    texto = (datos / 'grafo.json').read_text(encoding='utf-8')
    assert 'CLIENTEFALSO' not in texto and 'PRUEBA_COLAB' not in texto
    parametros = parametros_de(json.loads((datos / 'parametros.json').read_text(encoding='utf-8')))
    # 114:RF-99: con el espacio, la sección y la terna llevan el costo de la cadena de la escalera (CAPEX, SICODI, perfil
    # o la referencia por confirmar de la 042:RF-54); sin espacio no se costean. Lo demás es lo mismo que usa la web.
    from dataclasses import replace

    assert parametros.obras.costo_terna_km and parametros.obras.costo_seccion_km
    sin_costos = replace(parametros, obras=replace(parametros.obras, costo_terna_km=None, costo_seccion_km=None))
    assert sin_costos == agente_sombra.parametros_de_red(grafo, None)
    assert parametros.obras.banco_mvar == pytest.approx(0.3)


@pytest.mark.parametrize('familia', ['asistente_ordenes_llm', 'clasificador_informes', 'pinn_fases', 'multitarea_red',
                                     'masac_operacion'])
def test_118_rf108_el_boton_prepara_cada_familia_nueva(web_colab, tmp_path, monkeypatch, familia):
    """118:RF-108 — el panel ofrecía estas familias y su botón acababa en «aún no se prepara desde la web»: la función
    que da su dataset no la llamaba nadie. Aquí, por la web entera hasta el paquete en Drive."""
    from apoyo import esperar_trabajo

    from convertersmartgrid.presentacion.web import entrenar_colab as ec

    assert set(ec.FAMILIAS_NUEVAS) == {'asistente_ordenes_llm', 'clasificador_informes', 'pinn_fases', 'multitarea_red',
                                       'masac_operacion'}
    conjunto = tmp_path / 'gemelo' / 'multitarea' / 'c1'
    conjunto.mkdir(parents=True)
    (conjunto / 'manifiesto.json').write_text(json.dumps({'tareas': []}), encoding='utf-8')
    (conjunto / 'tareas.npz').write_bytes(b'tareas')
    if familia != 'multitarea_red':        # sus corpus tienen sus pruebas; aquí, que el botón llega a pedirlos
        monkeypatch.setattr(ec, '_fila_nueva', lambda _f, fila: fila.update(dataset='uno', falta=None))
        monkeypatch.setattr(ec, '_dataset_ordenes_llm', lambda _c, _d: (conjunto, {}))
        monkeypatch.setattr(ec, '_dataset_informes', lambda _c, _d: (conjunto, {}))
        monkeypatch.setattr(ec, '_dataset_pinn', lambda _c, _d, _a=None: (conjunto, {}))
        monkeypatch.setattr(ec, '_dataset_operacion', lambda _d: (conjunto, {}))
    c, wid = web_colab
    ruta = f'/api/workspaces/{wid}/entrenamiento/colab'
    p = c.post(ruta + '/previa', json={'familia': familia})
    assert p.status_code == 200, p.text
    r = c.post(ruta + '/preparar', json={'familia': familia, 'confirmacion': p.json()['confirmacion']})
    job = esperar_trabajo(c, r.json())
    assert job['status'] == 'done', job
    assert job['result']['paquete'].startswith(f'{familia}_')
    assert (tmp_path / 'drive' / 'paquetes' / job['result']['paquete'] / 'datos' / 'tareas.npz').is_file()


_PREPARAR_PINN_FALSO = '''
import json, sys
from pathlib import Path
args = sys.argv[1:]
Path(sys.argv[0]).with_name('argv.json').write_text(json.dumps(args), encoding='utf-8')
destino = Path(args[args.index('--preparar-colab') + 1])
destino.mkdir(parents=True)
for parte in ('entrenamiento', 'validacion', 'calibracion'):
    (destino / f'{parte}.jsonl').write_text('{"id": "e"}\\n', encoding='utf-8')
(destino / 'cfg.json').write_text('{}', encoding='utf-8')
Path(args[args.index('--output-json') + 1]).write_text(json.dumps({
    'preparado': True, 'filas': {'entrenamiento': 1, 'validacion': 1, 'calibracion': 1},
    'prueba_en_el_equipo': 4}), encoding='utf-8')
'''


def test_el_boton_prepara_la_pinn_desde_el_bufer_con_la_orden_de_tools(web_colab, tmp_path, monkeypatch):
    """113:RF-62, RF-59, RF-29, RF-30 — la PINN se prepara desde el búfer del gemelo con la orden de siempre
    (``--preparar-colab``), en un trabajo, y su paquete va a Drive sin la prueba."""
    from apoyo import esperar_trabajo

    from convertersmartgrid.presentacion.web import services

    c, wid = web_colab
    falso = tmp_path / 'falso' / 'digital_twin_entrenar.py'
    falso.parent.mkdir()
    falso.write_text(_PREPARAR_PINN_FALSO, encoding='utf-8')
    monkeypatch.setattr(services, 'tools_dir', lambda: falso.parent)
    _guardar_red('PRUEBA_COLAB', _grafo_con_nombres())
    ruta = f'/api/workspaces/{wid}/entrenamiento/colab'
    p = c.post(ruta + '/previa', json={'familia': 'pinn_gemelo'}).json()
    job = esperar_trabajo(c, c.post(ruta + '/preparar', json={'familia': 'pinn_gemelo', 'confirmacion': p['confirmacion']})
                          .json())
    assert job['status'] == 'done', job
    args = json.loads((falso.parent / 'argv.json').read_text(encoding='utf-8'))
    assert args[0] == '--preparar-colab' and '--output-json' in args
    hecho = job['result']
    assert hecho['paquete'].startswith('pinn_gemelo_') and hecho['ficheros'] == 4
    assert hecho['detalle']['filas'] == {'entrenamiento': 1, 'validacion': 1, 'calibracion': 1}
    nombres = {f.name for f in (tmp_path / 'drive' / 'paquetes' / hecho['paquete'] / 'datos').iterdir()}
    assert not any(n.startswith('prueba') for n in nombres)


_PREPARAR_FALSO = '''
import json, sys
from pathlib import Path
args = sys.argv[1:]
Path(args[args.index('--output-json') + 1]).parent.mkdir(parents=True, exist_ok=True)
Path(sys.argv[0]).with_name('argv.json').write_text(json.dumps(args), encoding='utf-8')
destino = Path(args[args.index('--preparar-colab') + 1])
destino.mkdir(parents=True)
(destino / 'corpus.json').write_text('[]', encoding='utf-8')
(destino / 'dataset_manifest.json').write_text('{"schema": "x"}', encoding='utf-8')
cruzada = '--validacion-cruzada' in args
Path(args[args.index('--output-json') + 1]).write_text(json.dumps({
    'preparado': True, 'corpus_completo': 'C', 'filas': {'entrenamiento': 3, 'seleccion': 1},
    'confirmadas': {'ordenes': 2} if cruzada else None}), encoding='utf-8')
'''


@pytest.mark.parametrize('familia', ['interprete_ordenes', 'interprete_ordenes_cruzada'])
def test_el_interprete_se_prepara_desde_el_almacen_con_la_orden_de_tools(web_colab, tmp_path, monkeypatch, familia):
    """113:RF-25, RF-29, RF-30 — el corpus del intérprete sale del almacén del asistente con la orden de siempre
    (``--preparar-colab``, y ``--validacion-cruzada`` en su familia), en un trabajo, y su paquete va a Drive."""
    from apoyo import esperar_trabajo

    from convertersmartgrid.aplicacion.asistente import almacen
    from convertersmartgrid.presentacion.web import services

    c, wid = web_colab
    falso = tmp_path / 'falso' / 'asistente_entrenar.py'
    falso.parent.mkdir()
    falso.write_text(_PREPARAR_FALSO, encoding='utf-8')
    monkeypatch.setattr(services, 'tools_dir', lambda: falso.parent)
    almacen.anotar('ejemplos', {'texto': 'convierte AL001', 'tarea': 'convertir', 'datos': []})
    ruta = f'/api/workspaces/{wid}/entrenamiento/colab'
    p = c.post(ruta + '/previa', json={'familia': familia}).json()
    job = esperar_trabajo(c, c.post(ruta + '/preparar', json={'familia': familia, 'confirmacion': p['confirmacion']})
                          .json())
    assert job['status'] == 'done', job
    args = json.loads((falso.parent / 'argv.json').read_text(encoding='utf-8'))
    assert '--preparar-colab' in args and '--vocabulario' in args
    assert ('--validacion-cruzada' in args) is (familia == 'interprete_ordenes_cruzada')
    assert job['result']['paquete'].startswith(familia + '_') and job['result']['ficheros'] == 2


def test_el_pronostico_se_arma_con_la_cabecera_los_clientes_y_las_exogenas_del_espacio(tmp_path, monkeypatch):
    """113:RF-27, 089:RF-124 — el dataset del pronóstico sale de la cabecera, los medidores y, si el espacio los tiene,
    los clientes, con las exógenas del espacio; el 2026-11-29 sin clientes la corrida de Colab no tuvo escaladas."""
    from types import SimpleNamespace

    from convertersmartgrid.presentacion.web import entrenar_colab, services

    for nombre in ('cabecera', 'medidores', 'clientes'):
        (tmp_path / nombre).mkdir()
    ws = SimpleNamespace(demanda={t: {'path': str(tmp_path / t)} for t in ('cabecera', 'medidores', 'clientes')},
                         out_dir=tmp_path / 'out')
    assert entrenar_colab._fila(ws, 'pronostico_demanda', None)['listo'] is True
    assert entrenar_colab._fila(SimpleNamespace(demanda={}), 'pronostico_demanda', None)['falta']
    monkeypatch.setattr(services, 'demanda_alias', lambda: None)
    monkeypatch.setattr(services, 'hay_suministros', lambda _ws: False)
    monkeypatch.setattr(services, 'demanda_ruta', lambda _ws, tipo: tmp_path / tipo)
    monkeypatch.setattr(services, 'perfil_de', lambda _ws: SimpleNamespace(patron_libro_clientes='CLI*'))
    exogenas = tmp_path / 'exo'
    exogenas.mkdir()
    (exogenas / 'feriados.csv').write_text('fecha,no_laborable\n', encoding='utf-8')
    monkeypatch.setattr(services, 'exogenas_del_espacio', lambda _ws, _ctx: {
        'carpeta': exogenas, 'calendario': True, 'temperatura': False, 'anual': None, 'region': None})
    vistas = []

    def en_proceso(fn, fuentes, armado, datos, sal, anual):
        vistas.append((fn, fuentes, anual))
        datos.mkdir(parents=True)
        (datos / 'dataset.json').write_text('{}', encoding='utf-8')
        return {'objetivos': 4, 'renombrados': 1,      # por_clase como lo da perfil_del_dataset
                'por_clase': [{'clase': 'cabecera', 'magnitud': 'kW', 'series': 2},
                              {'clase': 'cliente', 'magnitud': 'kW', 'series': 2}]}

    ctx = SimpleNamespace(en_proceso=en_proceso, log=lambda *_: None)
    datos, detalle = entrenar_colab._dataset_pronostico(ws, ctx, tmp_path / 'prep')
    (fn, fuentes, anual), = vistas
    assert fn is entrenar_colab.dataset_para_colab and anual is None
    assert fuentes.cabecera == tmp_path / 'cabecera' and fuentes.equivalencia == tmp_path / 'medidores'
    assert fuentes.clientes == tmp_path / 'clientes' and fuentes.suministros is None and fuentes.exogenas == exogenas
    assert fuentes.patron_clientes == 'CLI*'
    assert (datos / 'dataset.json').is_file() and (datos / 'exogenas' / 'feriados.csv').is_file()
    assert detalle['series'] == 4 and detalle['clientes_con_seudonimo'] == 1 and detalle['calendario'] is True
    assert detalle['por_clase'] == {'cabecera kW': 2, 'cliente kW': 2}


def test_la_redaccion_solo_con_su_corpus_sellado(tmp_path, monkeypatch):
    """113:RF-24, RF-28 — el asistente de redacción usa su corpus sellado del almacén; sin él, la fila dice qué falta."""
    from types import SimpleNamespace

    from convertersmartgrid.aplicacion.asistente.corpus_redaccion import TIPO_CORPUS
    from convertersmartgrid.presentacion.web import entrenar_colab

    monkeypatch.setenv('CSG_ASISTENTE_DATA', str(tmp_path / 'asistente'))
    ws = SimpleNamespace(demanda={})
    assert entrenar_colab._fila(ws, 'asistente_redaccion', None)['falta'] == 'Falta el corpus de redacción revisado y sellado.'
    corpus = tmp_path / 'asistente' / 'redaccion' / 'sellado_1'
    corpus.mkdir(parents=True)
    (corpus / 'dataset_manifest.json').write_text(json.dumps({'tipo_corpus': TIPO_CORPUS}), encoding='utf-8')
    assert entrenar_colab._fila(ws, 'asistente_redaccion', None)['listo'] is True
    assert entrenar_colab.corpus_redaccion() == corpus


# ---------------------------------------------------------------- 113:RF-33, RF-34: el cuaderno, listo para «Ejecutar todo»

def test_el_cuaderno_pide_la_h100_al_abrirse():
    """113:RF-33 (usuario, 2026-12-06: «todos deberían lanzarse en H100») — Colab lee el tipo de GPU y la RAM alta de los metadatos del cuaderno al abrirlo."""
    meta = json.loads(CUADERNO.read_text(encoding='utf-8'))['metadata']
    assert meta['accelerator'] == 'GPU'
    assert meta['colab'].get('gpuType') == 'H100' and meta['colab'].get('machine_shape') == 'hm'


def test_sin_paquete_el_cuaderno_entrena_en_cola_los_pendientes():
    """113:RF-34 — con ``PAQUETE`` vacío entrena uno tras otro los paquetes con alguna semilla sin candidato, cada uno
    con el código de la revisión de su paquete (se vuelve a importar desde ella); con ``PAQUETE`` escrito, solo ese."""
    celdas = [''.join(c['source']) for c in json.loads(CUADERNO.read_text(encoding='utf-8'))['cells']]
    fuente = '\n'.join(celdas)
    assert "PAQUETE = ''" in celdas[1]
    assert 'COLA = [PAQUETE] if PAQUETE else [n for n in disponibles if pendiente(n)]' in fuente
    assert 'def pendiente(nombre)' in fuente and "glob(f'{nombre}_e*_s*')" in fuente
    assert 'for PAQUETE_EN_CURSO in COLA:' in fuente
    bucle = fuente[fuente.index('for PAQUETE_EN_CURSO in COLA:'):]
    assert bucle.index('er = codigo_de(MANIFIESTO)') < bucle.index('er.verificar_paquete(CARPETA)') \
        < bucle.index('hilos.submit(entrenar_semilla')
    assert 'er.orden_de_entrenamiento(' in fuente[fuente.index('def entrenar_semilla('):]
    codigo = fuente[fuente.index('def codigo_de('):]
    assert "k == 'convertersmartgrid' or k.startswith('convertersmartgrid.')" in codigo, \
        'cada paquete importa el módulo de su revisión, no el del anterior'
    assert codigo.index("'checkout', '--quiet', '--detach', REVISION") < codigo.index('importlib.import_module(')


# ---------------------------------------------------------------- 113:RF-49: el estudio de la corrida en el cuaderno

def test_la_celda_final_del_cuaderno_calcula_y_muestra_el_estudio():
    """113:RF-35, RF-36, RF-49 — la última celda llama al módulo del proyecto con los paquetes de la cola, deja el
    informe junto a los candidatos y lo muestra; no calcula nada por su cuenta."""
    celdas = [c for c in json.loads(CUADERNO.read_text(encoding='utf-8'))['cells'] if c['cell_type'] == 'code']
    ultima = ''.join(celdas[-1]['source'])
    assert "importlib.import_module('convertersmartgrid.aplicacion.informe_colab')" in ultima, \
        'la última celda no calcula el estudio de la corrida (113:RF-49)'
    assert "ic.informe_de_carpeta(BASE / 'candidatos', BASE / 'paquetes', BASE / 'candidatos', solo_paquetes=COLA" \
        in ultima
    assert "display(HTML(rutas['html'].read_text(encoding='utf-8')))" in ultima
    assert 'def ' not in ultima and 'np.' not in ultima, 'el estudio vive en el módulo, no en el cuaderno'
    assert celdas[-1]['outputs'] == [] and celdas[-1]['execution_count'] is None


# --- 113:RF-51, RF-52: el corpus sellado sale sin rutas del equipo ---------------------------------------------------

ORIGEN_FICTICIO = 'EMPRESA_FICTICIA_ORIGEN'


def _corpus_redaccion_sellado(raiz: Path) -> tuple[Path, Path]:
    """Un corpus de redacción sintético sellado; su carpeta de origen hace de nombre de empresa (072:RF-20)."""
    from convertersmartgrid.aplicacion.asistente import corpus_redaccion as cr
    origen = raiz / ORIGEN_FICTICIO
    origen.mkdir()
    textos = ['La caída de tensión de la SET Laguna Azul se evalúa en máxima demanda.',
              'El estudio considera las alternativas de refuerzo del alimentador.',
              'Párrafo que aprueba el revisor independiente.']
    frags = [{'record_id': f'r{i}', 'empresa': 'Empresa de prueba', 'relative_path': f'PIDE X/{i}.docx',
              'location': 'document', 'periodo': '2026', 'entregable': '4.2', 'text': t} for i, t in enumerate(textos)]
    (origen / 'fragments.jsonl').write_text(''.join(json.dumps(f, ensure_ascii=False) + '\n' for f in frags),
                                            encoding='utf-8')
    for f in frags:
        cr.registrar_revision(origen / 'revision_redaccion.jsonl', f, revisor='ing. revisor', origen='humano',
                              aprobado=True, uso='redaccion', fecha='2026-11-28')
    sellado = raiz / 'sellado'
    cr.sellar_corpus_redaccion(origen, sellado, catalogo={'instalacion': ['Laguna Azul']})
    return origen, sellado


def _lo_que_puede_salir(sellado: Path, raiz: Path) -> Path:
    """El sellado sin su partición de prueba, que nunca sale (113:RF-6): así se empaqueta lo demás, tal cual."""
    import shutil
    d = raiz / 'para_colab'
    shutil.copytree(sellado, d, ignore=shutil.ignore_patterns('prueba.jsonl'))
    return d


def _formas(ruta: Path) -> list[str]:
    texto = str(ruta.resolve())
    return [texto, texto.replace(os.sep, '/'), json.dumps(texto, ensure_ascii=False)[1:-1]]


def test_113_rf35_la_procedencia_local_nunca_sale_y_nada_lleva_rutas_del_equipo(tmp_path):
    """113:RF-51 — el paquete del corpus sellado deja fuera ``.procedencia_local.json`` y lo dice en su manifiesto;
    ningún fichero del paquete lleva la ruta del equipo ni el nombre de la carpeta de origen."""
    _origen, sellado = _corpus_redaccion_sellado(tmp_path)
    d = _lo_que_puede_salir(sellado, tmp_path)
    assert (d / '.procedencia_local.json').is_file(), 'el sellado no deja aparte su procedencia local'
    m = er.preparar_paquete(d, familia='asistente_redaccion', revision=REV, repositorio=REPO,
                            destino=tmp_path / 'drive', ahora=_ahora)
    carpeta = tmp_path / 'drive' / f'asistente_redaccion_{REV[:8]}_{m["huella"][:8]}'
    assert '.procedencia_local.json' not in {f['ruta'] for f in m['ficheros']}
    assert not (carpeta / 'datos' / '.procedencia_local.json').exists()
    assert m['locales_fuera'] == ['.procedencia_local.json'], 'el manifiesto no dice lo que se quedó en el equipo'
    for f in sorted(p for p in carpeta.rglob('*') if p.is_file()):
        texto = f.read_text(encoding='utf-8')
        for prohibido in (*_formas(tmp_path), ORIGEN_FICTICIO):
            assert prohibido not in texto, f'{f.relative_to(carpeta)} lleva {prohibido}'
    assert er.verificar_paquete(carpeta)['huella'] == m['huella']


def test_113_rf36_un_sellado_con_rutas_del_equipo_no_se_empaqueta(tmp_path):
    """113:RF-52 — un corpus de redacción sellado antes de 072:RF-69 (la ruta en cada fuente) se rechaza con su motivo
    y sin escribir nada: limpiarlo cambiaría la huella de cada ejemplo."""
    d = tmp_path / 'antiguo'
    d.mkdir()
    ruta = str((tmp_path / ORIGEN_FICTICIO / 'fragments.jsonl').absolute())
    fuente = {'ruta': ruta, 'sha256': '0' * 64, 'bytes': 1, 'localizador': 'fragments.jsonl'}
    (d / 'dataset_manifest.json').write_text(json.dumps({'tipo_corpus': 'redaccion_pide', 'schema_version': 2,
                                                         'fuente_fragmentos': fuente}), encoding='utf-8')
    (d / 'entrenamiento.jsonl').write_text(json.dumps({'respuesta': 'texto', 'fuentes': [
        {**fuente, 'localizador': 'fragments.jsonl/record_id=r0'}]}) + '\n', encoding='utf-8')
    with pytest.raises(er.PaqueteProhibido, match='vuelve a sellar'):
        er.preparar_paquete(d, familia='asistente_redaccion', revision=REV, repositorio=REPO,
                            destino=tmp_path / 'drive', ahora=_ahora)
    assert not (tmp_path / 'drive').exists()
    previa = er.previa_paquete(d, familia='asistente_redaccion')
    assert any('vuelve a sellar' in p for p in previa['prohibidos']), 'la previa no lo dice antes de subir'


def test_113_rf41_el_panel_empaqueta_la_exportacion_y_no_el_sellado(tmp_path, monkeypatch):
    """113:RF-57, RF-53 — el botón de la redacción exporta el último sellado para Colab y empaqueta eso: sin prueba,
    sin procedencia local y sin rutas; el sellado entero no sale."""
    from convertersmartgrid.presentacion.web import entrenar_colab
    monkeypatch.setenv('CSG_ASISTENTE_DATA', str(tmp_path / 'asistente'))
    _origen, sellado = _corpus_redaccion_sellado(tmp_path)
    almacen = tmp_path / 'asistente' / 'redaccion'
    almacen.mkdir(parents=True)
    sellado = sellado.rename(almacen / 'vigente')
    mensajes = []
    ctx = type('Ctx', (), {'log': staticmethod(mensajes.append)})()
    carpeta = tmp_path / 'colab' / 'asistente_redaccion' / 'uno'
    carpeta.mkdir(parents=True)
    datos, detalle = entrenar_colab._dataset_redaccion(ctx, carpeta)
    assert datos == carpeta / 'para_colab'
    manifiesto = json.loads((datos / 'dataset_manifest.json').read_text(encoding='utf-8'))
    assert manifiesto['tipo_corpus'] == 'redaccion_pide_colab' and detalle['por_particion']['entrenamiento'] == 3
    m = er.preparar_paquete(datos, familia='asistente_redaccion', revision=REV, repositorio=REPO,
                            destino=tmp_path / 'drive', ahora=_ahora)
    assert {f['ruta'] for f in m['ficheros']} == {'dataset_manifest.json', 'entrenamiento.jsonl', 'seleccion.jsonl'}
    paquete = tmp_path / 'drive' / f'asistente_redaccion_{REV[:8]}_{m["huella"][:8]}'
    for f in sorted(p for p in paquete.rglob('*') if p.is_file()):
        texto = f.read_text(encoding='utf-8')
        for prohibido in (*_formas(tmp_path), ORIGEN_FICTICIO):
            assert prohibido not in texto, f'{f.relative_to(paquete)} lleva {prohibido}'
    with pytest.raises(er.PaqueteProhibido, match='sellado'):
        er.preparar_paquete(sellado, familia='asistente_redaccion', revision=REV, repositorio=REPO,
                            destino=tmp_path / 'drive2', ahora=_ahora)


def test_113_rf67_el_cuaderno_instala_sin_las_ataduras_del_equipo():
    """113:RF-67 — el 2026-11-28 Colab (Python 3.13, Linux) no instalaba requirements.txt, que exige Python 3.12 y las
    restricciones de Windows por la API de DIgSILENT: el cuaderno instala lo mismo sin ellas y sigue listando lo
    distinto."""
    celdas = [''.join(c['source']) for c in json.loads(CUADERNO.read_text(encoding='utf-8'))['cells']]
    codigo = next(c for c in celdas if 'def codigo_de(' in c)
    assert "startswith(('-c ', '--constraint'))" in codigo, 'el cuaderno instala con las restricciones de Windows'
    assert codigo.count("'--ignore-requires-python'") == 2, 'el cuaderno exige el Python del equipo'
    assert "'-r', str(REPO / 'requirements.txt')" not in codigo
    assert "Distintas o ausentes" in codigo


def test_113_rf68_un_paquete_que_falla_no_para_la_cola():
    """113:RF-68 — el 2026-11-28 el primer paquete no se instalaba y la cola entera se paró: cada paquete va en su
    propio intento, su traza queda en Drive y la cola sigue; al final se dicen los que fallaron."""
    celdas = [''.join(c['source']) for c in json.loads(CUADERNO.read_text(encoding='utf-8'))['cells']]
    cola = next(c for c in celdas if 'for PAQUETE_EN_CURSO in COLA:' in c)
    bucle = cola[cola.index('for PAQUETE_EN_CURSO in COLA:'):]
    assert '  try:' in bucle and '  except Exception' in bucle, 'un fallo de un paquete para la cola entera'
    assert bucle.index('  try:') < bucle.index('er = codigo_de(MANIFIESTO)') < bucle.index('  except Exception'), \
        'un fallo de un paquete para la cola entera'
    assert "_error.txt').write_text(traceback.format_exc()" in bucle
    assert bucle.index('if FALLIDOS:') > bucle.index('  except Exception')


def test_113_rf69_la_salida_de_cada_orden_se_ve_y_queda_en_drive():
    """113:RF-69 — el 2026-11-28 MASAC falló en Colab con solo «returned non-zero exit status 1»: cada orden se ve en
    vivo, queda entera en Drive junto a su candidato y, si falla, su error trae el final de esa salida."""
    celdas = [''.join(c['source']) for c in json.loads(CUADERNO.read_text(encoding='utf-8'))['cells']]
    cola = next(c for c in celdas if 'for PAQUETE_EN_CURSO in COLA:' in c)
    assert 'def correr(' in cola, 'la salida de la orden no se ve ni se guarda'
    # RF-76: el registro va junto a la carpeta de la orden, no dentro.
    assert "correr([sys.executable, *args], REGISTRO, espejo=SALIDA / 'registro.txt'" in cola
    assert 'stderr=subprocess.STDOUT' in cola and 'su final' in cola
    assert 'subprocess.run([sys.executable, *args], cwd=REPO, check=True)' not in cola


def test_113_rf70_cada_orden_escribe_en_el_disco_de_colab_y_se_copia_a_drive():
    """113:RF-70 — el 2026-11-28 MASAC murió al escribir su manifiesto en Drive: el programa prepara cada fichero en su
    carpeta de trabajo y lo mueve de un paso, y en Colab Drive es otro disco. La orden escribe en el disco de Colab y lo
    hecho, también lo de un fallo, se copia a Drive; lo que ya estaba en Drive se trae para retomar."""
    celdas = [''.join(c['source']) for c in json.loads(CUADERNO.read_text(encoding='utf-8'))['cells']]
    cola = next(c for c in celdas if 'for PAQUETE_EN_CURSO in COLA:' in c)
    assert "TRABAJO = Path('/content/trabajo')" in cola, 'la orden escribe directamente en Drive'
    assert 'salida=str(LOCAL)' in cola and 'salida=str(SALIDA)' not in cola
    assert cola.index('shutil.copytree(SALIDA, LOCAL, dirs_exist_ok=True') < cola.index('correr([sys.executable')
    assert cola.index('shutil.rmtree(LOCAL, ignore_errors=True)') < cola.index('shutil.copytree(SALIDA, LOCAL'), \
        'lo que quedó en el disco de Colab de otra corrida se mezcla con la nueva'
    assert cola.index('finally:') < cola.index('shutil.copytree(LOCAL, SALIDA, dirs_exist_ok=True,')


def test_113_rf71_cada_semilla_deja_sus_tiempos_y_csv_para_el_analisis():
    """113:RF-71 — el 2026-11-28 el usuario pidió que la salida de cada entrenamiento guarde tiempos y CSV para analizar
    los resultados: cada semilla deja tiempos.json y metricas.csv, y la corrida, una fila por semilla en un CSV."""
    celdas = [''.join(c['source']) for c in json.loads(CUADERNO.read_text(encoding='utf-8'))['cells']]
    cola = next(c for c in celdas if 'for PAQUETE_EN_CURSO in COLA:' in c)
    assert "'tiempos.json'" in cola, 'la semilla no deja sus tiempos'
    assert "'metricas.csv'" in cola and "'resumen_corrida.csv'" in cola
    assert cola.index("(LOCAL / 'tiempos.json')") < cola.index('shutil.copytree(LOCAL, SALIDA')
    assert 'def _plano(' in cola and 'def anotar_corrida(' in cola


def test_113_rf72_el_avance_se_sigue_desde_drive_mientras_entrena():
    """113:RF-72 — el 2026-11-29 la sesión de Colab se cortó a mitad del pronóstico y en Drive no había nada: el registro
    va a Drive mientras entrena, en_curso.json dice qué entrena y lo hecho se copia a Drive cada cierto tiempo."""
    celdas = [''.join(c['source']) for c in json.loads(CUADERNO.read_text(encoding='utf-8'))['cells']]
    cola = next(c for c in celdas if 'for PAQUETE_EN_CURSO in COLA:' in c)
    assert "espejo=SALIDA / 'registro.txt'" in cola, 'el registro no se ve en Drive hasta el final'
    assert "'en_curso.json'" in cola and 'cada_s=600' in cola
    assert "(BASE / 'candidatos' / 'en_curso.json').unlink(missing_ok=True)" in cola


def test_113_rf73_las_semillas_de_un_paquete_entrenan_a_la_vez():
    """113:RF-73 — el 2026-11-29 el pronóstico ocupaba una fracción de los 95 GiB con sus semillas una tras otra: cada
    paquete entrena sus semillas pendientes a la vez, cada una en su proceso, con un cerrojo para lo compartido."""
    celdas = [''.join(c['source']) for c in json.loads(CUADERNO.read_text(encoding='utf-8'))['cells']]
    cola = next(c for c in celdas if 'for PAQUETE_EN_CURSO in COLA:' in c)
    assert 'ThreadPoolExecutor(max_workers=a_la_vez)' in cola, 'las semillas van una tras otra'
    assert 'def entrenar_semilla(' in cola and 'CERROJO = threading.Lock()' in cola
    assert cola.count('with CERROJO:') >= 4
    # Cada semilla con su turno de GPU: con uno solo, la 12 y la 13 caían con «GPU ocupada» (Colab, 2026-11-29); con
    # variantes (RF-77), uno por unidad.
    assert "'CSG_ML_GPU_LOCK': str(TRABAJO / f'turno_gpu_{SALIDA.name}.lock')" in cola
    assert 'env=entorno' in cola


def test_113_rf74_una_gpu_grande_entrena_con_sus_ajustes_y_tf32():
    """113:RF-74 — el 2026-11-29 el intérprete y el pronóstico entrenaban en una GPU de 95 GiB con los lotes de la de 8
    GiB del equipo y sin los Tensor Cores: con 38 GiB o más se amplían sus lotes y las órdenes usan TF32. Los ajustes
    los da el código, y el cuaderno no nombra familias (RF-58)."""
    aj = er.ajustes_colab()
    assert aj['gpu_grande_gib'] == 38
    assert '--afinar-lote 128' in aj['gpu_grande']['interprete_ordenes'] and aj['gpu_grande']['pronostico_demanda'] == '--lote 256'
    celdas = [''.join(c['source']) for c in json.loads(CUADERNO.read_text(encoding='utf-8'))['cells']]
    cola = next(c for c in celdas if 'for PAQUETE_EN_CURSO in COLA:' in c)
    assert "if hasattr(er, 'ajustes_colab')" in cola and "'ajustes_colab.json'" in cola, 'el cuaderno no lee los ajustes'
    assert "if (vram or 0) >= AJUSTES.get('gpu_grande_gib', 38) else ''" in cola
    assert "os.environ['TORCH_ALLOW_TF32_CUBLAS_OVERRIDE'] = '1'" in cola


def test_113_rf75_el_entrenamiento_oficial_llega_a_converger_y_respeta_los_topes(tmp_path):
    """113:RF-75 — el 2026-11-29 el usuario pidió el entrenamiento oficial completo, hasta converger: con GPU grande el
    intérprete y la PINN paran por su paciencia y no por su tope, MADRL y MASAC tienen el presupuesto medido en la red de
    Pisco, y el asistente de redacción no pasa de las dos épocas que admite su experimento autorizado; los ajustes se
    dejan en Drive para los paquetes de una revisión que aún no los trae."""
    aj = er.ajustes_colab()
    assert '--afinar-epocas 30' in aj['gpu_grande']['interprete_ordenes'], 'el intérprete para por su tope de 8 épocas'
    # 082:RF-38: tras las 1000 épocas, los minilotes, el objetivo normalizado, el peso adaptativo y csg2.
    assert aj['gpu_grande']['pinn_gemelo'].startswith('--epocas 1000 ')
    # 074:RF-17, 114:RF-32: el techo con su parada temprana; los demás valores los prueban test_madrl_ajustes y
    # test_masac_ajustes.
    assert aj['gpu_grande']['madrl_obras'].startswith('--iteraciones 400 ') and '--paciencia' in aj['gpu_grande']['madrl_obras']
    assert aj['gpu_grande']['masac_obras'].startswith('--episodios 1000 ') and '--paciencia' in aj['gpu_grande']['masac_obras']
    assert aj['epocas_maximas'] == {'asistente_redaccion': 2, 'asistente_conocimiento': 3,
                                    'asistente_ordenes_llm': 2}, (            # 113:RF-148: el experimento 047-T7
        'la redacción recibiría tres épocas y se negaría; la de conocimiento admite tres (072:RF-101)')
    assert set(aj['gpu_grande']) | set(aj['epocas_maximas']) <= set(er.FAMILIAS)
    ruta = er.escribir_ajustes(tmp_path)
    assert json.loads(ruta.read_text(encoding='utf-8')) == aj
    celdas = [''.join(c['source']) for c in json.loads(CUADERNO.read_text(encoding='utf-8'))['cells']]
    cola = next(c for c in celdas if 'for PAQUETE_EN_CURSO in COLA:' in c)
    assert "epocas = min(EPOCAS or PERFIL['epocas'], AJUSTES['epocas_maximas'].get(FAMILIA, 10**6))" in cola


def _cola_del_cuaderno():
    celdas = [''.join(c['source']) for c in json.loads(CUADERNO.read_text(encoding='utf-8'))['cells']]
    return celdas, next(c for c in celdas if 'for PAQUETE_EN_CURSO in COLA:' in c)


def test_113_rf76_la_carpeta_de_la_orden_solo_la_crea_el_cuaderno_si_no_la_recibe():
    """113:RF-76 — el 2026-11-29 el asistente de redacción no entrenó ninguna semilla («salida existente conservada»): su
    orden recibe la carpeta entera y el cuaderno la creaba vacía. Solo un punto de control de Drive se trae para
    retomar, la carpeta se crea si la orden no la recibe y el registro va junto a ella, no dentro."""
    _, cola = _cola_del_cuaderno()
    assert "if any(SALIDA.rglob('progreso_*')):" in cola, 'se copia a la carpeta de trabajo aunque no haya qué retomar'
    assert 'if not LOCAL.exists() and not any(Path(a) == LOCAL for a in args):' in cola
    assert "REGISTRO = TRABAJO / f'{SALIDA.name}.registro.txt'" in cola
    assert "correr([sys.executable, *args], LOCAL / 'registro.txt'" not in cola


def test_113_rf77_cada_variante_de_una_familia_es_una_unidad_como_las_semillas():
    """113:RF-77 — el pronóstico compite cada clase y magnitud por su cuenta: cada variante con cada semilla es una
    unidad con su carpeta, su turno de GPU y su fila del resumen, y van a la vez hasta el tope del código."""
    variantes = er.FAMILIAS['pronostico_demanda']['variantes']
    assert set(variantes) == {f'{c}_{m}' for c in ('cabecera', 'cliente', 'escaladas') for m in ('kW', 'kVAR')}
    assert variantes['escaladas_kVAR'] == '--clase escaladas --magnitud kVAR'
    assert '--clase' not in er.FAMILIAS['pronostico_demanda']['entrenar'], 'la orden fija una sola clase'
    assert er.ajustes_colab()['paralelo_max'] == er.PARALELO_MAX >= 1
    _, cola = _cola_del_cuaderno()
    assert "return f'{paquete}_e{epocas}_s{semilla}' + (f'_{variante}' if variante else '')" in cola
    assert "args += shlex.split((er.FAMILIAS[FAMILIA].get('variantes') or {}).get(variante, ''))" in cola
    assert "int(AJUSTES.get('paralelo_max') or len(pendientes) or 1)" in cola
    assert "clave = (fila['paquete'], str(fila['semilla']), str(fila.get('variante') or ''))" in cola, \
        'la fila de una variante pisa la de otra en el resumen'


def test_113_rf79_la_puerta_de_la_pinn_abre_la_carpeta_que_da_traer(tmp_path):
    """113:RF-79 — el 2026-11-29 la puerta de la PINN traída de Colab, con la carpeta del candidato, solo dijo
    «FileNotFoundError»: abre su subcarpeta ``modelo`` y, si no hay modelo, lo dice con su ruta."""
    pytest.importorskip('torch')
    from convertersmartgrid.adaptadores.digital_twin import oraculo
    (tmp_path / 'candidato.json').write_text('{}', encoding='utf-8')
    with pytest.raises(FileNotFoundError, match='modelo.json de la PINN'):
        oraculo.examinar_colab(None, tmp_path)


def test_113_rf80_una_celda_por_grupo_de_familias_y_una_para_lo_demas():
    """113:RF-80 — el 2026-11-29 el usuario pidió el pronóstico en su propia celda y las demás familias en otras, para
    no volver a entrenar todo si una falla: cada familia tiene su grupo en el código, hay una celda por grupo y una
    última para lo que ninguna tomó; las celdas no nombran familias (RF-58)."""
    grupos = er.ajustes_colab()['grupos']
    assert set(grupos) == set(er.FAMILIAS), 'una familia sin grupo solo entrena en la última celda'
    celdas, cola = _cola_del_cuaderno()
    assert 'def entrenar_grupo(grupo=None):' in cola and 'def entrenar_cola(COLA' in cola
    assert "(BASE / 'candidatos' / 'en_curso.json').unlink(missing_ok=True)" in cola
    por_grupo = [c for c in celdas if c.strip().splitlines()[-1].startswith('entrenar_grupo(')]
    esperadas = {f"entrenar_grupo('{g}')" for g in set(grupos.values())} | {'entrenar_grupo()'}
    assert {c.strip().splitlines()[-1] for c in por_grupo} == esperadas
    assert por_grupo[-1].strip().endswith('entrenar_grupo()'), 'la celda de lo demás no va la última'
    i = celdas.index(cola)
    # 113:RF-170: entre la cola y los grupos va la celda que entrena todo en el orden de dependencias; los grupos quedan
    # como anexo, detrás.
    assert celdas[i + 1].strip().splitlines()[-1] == 'entrenar_en_orden()'
    assert celdas[i + 2:i + 2 + len(por_grupo)] == por_grupo, 'las celdas de los grupos no siguen a la del orden'


def test_113_rf81_las_unidades_a_la_vez_se_reparten_los_nucleos_de_la_cpu(tmp_path):
    """113:RF-81 — el 2026-11-30 nueve unidades del pronóstico, cada una con todos los núcleos de Colab, dejaron N-HiTS
    en 2645 s por origen frente a 107 s con tres en la misma A100: a la vez van las que dejan a cada una sus núcleos
    mínimos, cada orden lleva su parte de la CPU, y un ajuste que la revisión del paquete aún no trae lo da Drive."""
    import ast
    assert (er.ajustes_colab().get('hilos_por_unidad') or 0) == getattr(er, 'HILOS_POR_UNIDAD', -1) >= 1, \
        'los ajustes no dicen los núcleos mínimos de cada unidad'
    _, cola = _cola_del_cuaderno()
    assert 'nucleos // minimo))' in cola and "minimo = max(1, int(AJUSTES.get('hilos_por_unidad') or 1))" in cola
    assert "HILOS['por_unidad'] = max(1, nucleos // a_la_vez)" in cola
    assert "turno.update({v: str(HILOS['por_unidad']) for v in VARIABLES_DE_HILOS})" in cola
    assert "'OMP_NUM_THREADS'" in cola
    # El paquete de una revisión anterior trae ajustes_colab sin hilos_por_unidad: lo completa el fichero de Drive, y
    # lo que el código sí trae no lo pisa Drive.
    funcion = next(n for n in ast.parse(cola).body if isinstance(n, ast.FunctionDef) and n.name == 'ajustes_de')
    espacio = {'BASE': tmp_path, 'json': json, 'AJUSTES': {}}
    exec(compile(ast.Module(body=[funcion], type_ignores=[]), 'cuaderno', 'exec'), espacio)
    (tmp_path / 'ajustes_colab.json').write_text(json.dumps({'paralelo_max': 3, 'hilos_por_unidad': 2}), encoding='utf-8')

    class Anterior:
        @staticmethod
        def ajustes_colab():
            return {'paralelo_max': 9}
    assert espacio['ajustes_de'](Anterior) == {'paralelo_max': 9, 'hilos_por_unidad': 2}
    assert espacio['ajustes_de'](object()) == {'paralelo_max': 3, 'hilos_por_unidad': 2}


def test_113_rf82_interrumpir_la_celda_cancela_las_pendientes_y_cierra_las_ordenes(tmp_path, monkeypatch):
    """113:RF-82 — el 2026-11-30 se interrumpió la celda del pronóstico y los hilos de la cola siguieron lanzando las
    unidades pendientes junto a la corrida relanzada (la A100 quedó con 0,6 GB libres): interrumpir cancela las
    pendientes y cierra las órdenes en marcha. Seis unidades de 4 s, dos a la vez, interrumpidas al segundo y medio."""
    import _thread
    import threading
    import sys
    import time
    import types
    pytest.importorskip('torch')
    _, cola = _cola_del_cuaderno()
    base = tmp_path / 'drive'
    (base / 'candidatos').mkdir(parents=True)
    paquete = base / 'paquetes' / 'ficticio_x'
    (paquete / 'datos').mkdir(parents=True)
    (paquete / 'manifiesto.json').write_text(json.dumps({'revision': 'a' * 40, 'familia': 'ficticia', 'ficheros': [],
                                                         'huella': 'h'}), encoding='utf-8')
    (base / 'ajustes_colab.json').write_text(json.dumps({'grupos': {'ficticia': 'pronostico'}, 'paralelo_max': 2,
                                                         'hilos_por_unidad': 1, 'gpu_grande_gib': 38, 'gpu_grande': {},
                                                         'epocas_maximas': {}}), encoding='utf-8')
    orden = '-c "import time,sys;print(\'empieza\',flush=True);time.sleep(4);print(\'fin\',flush=True)"'
    falso = types.SimpleNamespace(
        FAMILIAS={'ficticia': {'variantes': {'a': '--v a', 'b': '--v b'}}}, verificar_paquete=lambda c: None,
        perfil_colab=lambda g, v: {'gpu': 'GPU', 'vram_gib': 95, 'nota': 'GPU grande', 'epocas': 3,
                                   'semillas': [11, 12, 13]},
        orden_de_entrenamiento=lambda fam, datos, salida, semilla, epocas: f'{orden} --salida {Path(salida).as_posix()}',
        manifiesto_candidato=lambda **k: {'artefactos': []})
    espacio = {'BASE': base, 'COLA': ['ficticio_x'], 'EPOCAS': 0, 'SEMILLAS': '', 'EXPERIMENTO': 'x',
               'REPO': tmp_path, 'codigo_de': lambda m: falso, 'json': json, 'sys': sys, 'Path': Path, 'os': os,
               'subprocess': __import__('subprocess')}
    monkeypatch.chdir(tmp_path)
    fuente = cola.replace('#@title', '#').replace("Path('/content/trabajo')", f"Path({str(tmp_path / 'trabajo')!r})")
    exec(compile(fuente, 'celda4', 'exec'), espacio)
    threading.Timer(1.5, _thread.interrupt_main).start()
    with pytest.raises(KeyboardInterrupt):
        espacio['entrenar_grupo']('pronostico')
    time.sleep(6)                                    # lo que siguiera vivo arrancaría y terminaría aquí
    registros = [p.read_text(encoding='utf-8') for p in (tmp_path / 'trabajo').glob('*.registro.txt')]
    assert len(registros) == 2, f'tras interrumpir arrancaron {len(registros)} unidades'
    assert not any('fin' in r for r in registros), 'las órdenes en marcha no se cerraron'
    assert not list((base / 'candidatos').glob('*/candidato.json'))
    assert "PARAR.set()" in cola and "proc.kill()" in cola and 'cancel_futures=True' in cola


def test_113_rf83_un_paquete_puede_llevar_solo_algunas_variantes(tmp_path, monkeypatch):
    """113:RF-83 — el 2026-11-30 la cabecera en kVAR pedía otra competición (089:RF-129) y la de kW ya estaba entrenada:
    el paquete lleva solo las variantes pedidas, su huella las cuenta, una variante que la familia no tiene se rechaza y
    el cuaderno entrena las del manifiesto."""
    monkeypatch.setitem(er.FAMILIAS, 'prueba_var', {'anonimizacion': 'texto', 'entrenar': 'tools/x.py {datos}',
                                                    'puerta': 'tools/x.py evaluar',
                                                    'variantes': {'a_kW': '--v a', 'a_kVAR': '--v b'}})
    import inspect
    assert 'variantes' in inspect.signature(er.preparar_paquete).parameters, 'el paquete no admite variantes'
    datos = _dataset(tmp_path)
    todas = er.preparar_paquete(datos, familia='prueba_var', revision=REV, repositorio=REPO, destino=tmp_path / 'd',
                                ahora=_ahora)
    solo = er.preparar_paquete(datos, familia='prueba_var', revision=REV, repositorio=REPO, destino=tmp_path / 'd',
                               ahora=_ahora, variantes=['a_kVAR'])
    assert 'variantes' not in todas and solo.get('variantes') == ['a_kVAR'], 'el paquete no lleva sus variantes'
    assert solo['huella'] != todas['huella'], 'con otras variantes sería el mismo paquete'
    assert er.verificar_paquete(tmp_path / 'd' / f"prueba_var_{REV[:8]}_{solo['huella'][:8]}")['variantes'] == ['a_kVAR']
    with pytest.raises(ValueError, match='no tiene las variantes'):
        er.preparar_paquete(datos, familia='prueba_var', revision=REV, repositorio=REPO, destino=tmp_path / 'd',
                            ahora=_ahora, variantes=['b_kW'])
    _, cola = _cola_del_cuaderno()
    assert "variantes = list(MANIFIESTO.get('variantes') or er.FAMILIAS[FAMILIA].get('variantes')" in cola


def test_113_rf84_el_cuaderno_anota_el_uso_de_la_gpu_y_la_cpu():
    """113:RF-84 — el 2026-11-30 el usuario preguntó si se aprovechaba la GPU de Colab: con LightGBM, en la CPU, la A100
    esperaba. Mientras entrena, el cuaderno deja cada minuto en Drive el uso de la GPU y de la CPU."""
    _, cola = _cola_del_cuaderno()
    assert "USO_RECURSOS = BASE / 'candidatos' / 'uso_recursos.csv'" in cola, 'no se anota el uso de los recursos'
    assert "'--query-gpu=utilization.gpu,memory.used'" in cola and 'os.getloadavg()' in cola
    assert cola.index('vigilar_recursos()  ') > cola.index('PARAR.clear()'), 'la vigilancia no arranca con la cola'


def test_113_rf85_el_asistente_de_redaccion_baja_su_base_en_colab(monkeypatch):
    """113:RF-85 — el 2026-11-30 las tres semillas del asistente de redacción fallaron en Colab en 9 s: «couldn't
    connect to 'https://huggingface.co' … couldn't find them in the cached files». La orden de Colab baja antes la base
    NF4 fijada, con su revisión y solo si falta; después se entrena sin red, como en el equipo."""
    assert '--descargar-base' in er.FAMILIAS['asistente_redaccion']['entrenar'], 'Colab no baja la base del asistente'
    from convertersmartgrid.aplicacion.asistente import codificador_ordenes, llm_destilacion
    assert hasattr(llm_destilacion, 'asegurar_base'), 'no hay forma de bajar la base fijada'
    pedidos = []
    monkeypatch.setattr(llm_destilacion, 'ficha_base', lambda: {'id': 'org/base-nf4', 'revision': 'abc123'})
    monkeypatch.setattr(codificador_ordenes, 'descargar', lambda nombre, revision: pedidos.append((nombre, revision)) or 'ruta')
    assert llm_destilacion.asegurar_base() == 'ruta' and pedidos == [('org/base-nf4', 'abc123')]
    fuente = (Path(__file__).resolve().parents[1] / 'tools' / 'asistente_qlora.py').read_text(encoding='utf-8')
    assert "a.add_argument('--descargar-base'" in fuente and 'asegurar_base()' in fuente


def test_113_rf86_la_orden_de_cada_unidad_lleva_los_ajustes_de_la_gpu_grande(tmp_path, monkeypatch, capsys):
    """113:RF-86 — el 2026-11-30, al separar las celdas por grupo (RF-80), los ajustes quedaron locales a la cola y
    ninguna familia recibió los de la GPU grande: MASAC entrenó 200 episodios sin sus hiperparámetros de referencia,
    MADRL 40 iteraciones y el pronóstico sin su lote. La orden de cada unidad lleva el ajuste de su familia."""
    import sys
    import types
    pytest.importorskip('torch')
    _, cola = _cola_del_cuaderno()
    base = tmp_path / 'drive'
    (base / 'candidatos').mkdir(parents=True)
    paquete = base / 'paquetes' / 'ficticio_x'
    (paquete / 'datos').mkdir(parents=True)
    (paquete / 'manifiesto.json').write_text(json.dumps({'revision': 'a' * 40, 'familia': 'ficticia', 'ficheros': [],
                                                         'huella': 'h'}), encoding='utf-8')
    (base / 'ajustes_colab.json').write_text(json.dumps({
        'grupos': {'ficticia': 'pronostico'}, 'paralelo_max': 1, 'hilos_por_unidad': 1, 'gpu_grande_gib': 38,
        'gpu_grande': {'ficticia': '--ajuste-de-referencia 7'}, 'epocas_maximas': {}}), encoding='utf-8')
    orden = '-c "import sys;print(\'recibido\', \' \'.join(sys.argv[1:]), flush=True)"'
    falso = types.SimpleNamespace(
        FAMILIAS={'ficticia': {}}, verificar_paquete=lambda c: None,
        perfil_colab=lambda g, v: {'gpu': 'GPU', 'vram_gib': 95, 'nota': 'GPU grande', 'epocas': 3, 'semillas': [11]},
        orden_de_entrenamiento=lambda fam, datos, salida, semilla, epocas: f'{orden} --salida {Path(salida).as_posix()}',
        manifiesto_candidato=lambda **k: {'artefactos': []})
    espacio = {'BASE': base, 'COLA': ['ficticio_x'], 'EPOCAS': 0, 'SEMILLAS': '', 'EXPERIMENTO': 'x',
               'REPO': tmp_path, 'codigo_de': lambda m: falso, 'json': json, 'sys': sys, 'Path': Path, 'os': os,
               'subprocess': __import__('subprocess')}
    monkeypatch.chdir(tmp_path)
    fuente = cola.replace('#@title', '#').replace("Path('/content/trabajo')", f"Path({str(tmp_path / 'trabajo')!r})")
    exec(compile(fuente, 'celda4', 'exec'), espacio)
    espacio['vram'] = 95.0
    espacio['entrenar_grupo']('pronostico')
    registros = ' '.join(p.read_text(encoding='utf-8') for p in (tmp_path / 'trabajo').glob('*.registro.txt'))
    assert '--ajuste-de-referencia 7' in registros, 'la orden no lleva el ajuste de la GPU grande de su familia'


def test_113_rf87_dos_familias_con_los_mismos_datos_no_se_confunden(tmp_path):
    """113:RF-87 — 30-11: MADRL y MASAC con el mismo grafo dan la misma huella, y «traer» rechazaba los de MADRL con
    «familia madrl_obras con un paquete de masac_obras»."""
    m, _ = _paquete(tmp_path)
    otra = dict(m, familia='masac_obras')
    carpeta = tmp_path / 'drive' / 'otra_paquete'
    carpeta.mkdir(parents=True)
    (carpeta / 'manifiesto.json').write_text(json.dumps(otra), encoding='utf-8')
    paquetes = er.paquetes_de(tmp_path / 'drive')
    assert er.verificar_candidato(_candidato(tmp_path, m, nombre='c_a'), revision=REV, paquetes=paquetes)
    assert er.verificar_candidato(_candidato(tmp_path, otra, nombre='c_b'), revision=REV, paquetes=paquetes)


# ---------------------------------------------------------------- 114:RF-34 (2026-12-01): con la red real de un sistema

def test_114_rf34_el_paquete_de_obras_sale_con_su_factibilidad_medida(tmp_path, monkeypatch):
    """114:RF-34 — el 2026-12-01 salió a Colab la red real de un sistema que ninguna acción podía dejar en norma y se
    gastaron tres semillas en una A100. La factibilidad se mide antes con la red real (CSG_RED_SISTEMA, fuera de git):
    sin comprobación, una familia de obras no se prepara. Desde el 2026-12-06 (114:RF-98 a RF-103) los agentes eligen
    entre los escalones de la escalera del conversor y la red llega a norma con ellos: el manifiesto dice con qué
    contrato de acciones y el aviso de la sobretensión de valle que ya estaba al empezar."""
    from convertersmartgrid.adaptadores.masac_entorno import factibilidad_de_carpeta

    carpeta = os.environ.get('CSG_RED_SISTEMA')
    if not carpeta:
        pytest.skip('CSG_RED_SISTEMA: la carpeta con grafo.json y parametros.json de un sistema real')
    monkeypatch.setenv('CSG_ASISTENTE_DATA', str(tmp_path / 'asistente'))
    origen = tmp_path / 'red'
    origen.mkdir()
    (origen / 'grafo.json').write_bytes((Path(carpeta) / 'grafo.json').read_bytes())
    (origen / 'parametros.json').write_bytes((Path(carpeta) / 'parametros.json').read_bytes())
    with pytest.raises(ValueError, match='factibilidad'):
        er.preparar_paquete(origen, familia='masac_obras', revision=REV, destino=tmp_path / 'drive', repositorio=REPO)
    assert not (tmp_path / 'drive').exists() or not any((tmp_path / 'drive').glob('masac_obras_*'))
    m = er.preparar_paquete(origen, familia='masac_obras', revision=REV, destino=tmp_path / 'drive', repositorio=REPO,
                            factibilidad=factibilidad_de_carpeta)
    f = m['factibilidad']
    assert f['factible'] is True and f['escalera']['en_norma'] is True and f['acciones'] == 'escalera-v1'
    assert all('ya estaba al empezar' in a['aviso'] for a in f['avisos'])


def test_113_rf23_la_factibilidad_del_manifiesto_sale_con_los_seudonimos_de_su_red(tmp_path, monkeypatch):
    """113:RF-23 (113 T8, ensayo corto del 2026-12-09) — el grafo salía con seudónimos, pero la factibilidad que se mide
    en el equipo (114:RF-34) iba al manifiesto del paquete con las rutas de DIgSILENT de la red: las obras de la escalera
    («alimentador:…:banco:ElmTerm:…»), las claves de sus módulos y los agentes sin acciones. En el ensayo de MASAC
    salieron a Drive el alimentador, el cliente de la barra y la estructura del proyecto. Ahora cada ruta, también dentro
    de un identificador compuesto, lleva el mismo seudónimo que en el grafo del paquete."""
    monkeypatch.setenv('CSG_ASISTENTE_DATA', str(tmp_path / 'asistente'))
    barra = 'ElmTerm:Red\\ALIMFALSO.ElmNet\\N5_CLIENTEFALSO.ElmTerm'
    origen = tmp_path / 'red'
    origen.mkdir()
    (origen / 'grafo.json').write_text(json.dumps({'nodos': {barra: {'kv': 10.0}}, 'ramas': []}), encoding='utf-8')
    (origen / 'parametros.json').write_text('{}', encoding='utf-8')

    def factible(_carpeta, _familia):
        return {'factible': True, 'acciones': 'escalera-v1', 'avisos': [{'barra': barra, 'aviso': 'ya estaba'}],
                'escalera': {'en_norma': True, 'obras': [f'alimentador:F0:banco:{barra}'], 'modulos': {barra: 1}},
                'sin_acciones': [f'sistema:{barra}'], 'agentes': 2, 'nsga2': None}

    m = er.preparar_paquete(origen, familia='masac_obras', revision=REV, destino=tmp_path / 'drive', repositorio=REPO,
                            factibilidad=factible)
    carpeta = tmp_path / 'drive' / f'masac_obras_{REV[:8]}_{m["huella"][:8]}'
    texto = (carpeta / 'manifiesto.json').read_text(encoding='utf-8')
    for nombre in ('ALIMFALSO', 'CLIENTEFALSO', 'ElmNet'):
        assert nombre not in texto, f'{nombre} salió en el manifiesto'
    seudo, = json.loads((carpeta / 'datos' / 'grafo.json').read_text(encoding='utf-8'))['nodos']
    f = m['factibilidad']
    assert f['escalera']['obras'] == [f'alimentador:F0:banco:{seudo}'], 'la obra nombra la barra del grafo del paquete'
    assert list(f['escalera']['modulos']) == [seudo] and f['sin_acciones'] == [f'sistema:{seudo}']
    assert f['avisos'] == [{'barra': seudo, 'aviso': 'ya estaba'}] and f['factible'] is True


def test_113_rf117_la_cache_del_entrenamiento_no_se_trae_ni_se_exige(tmp_path):
    """113:RF-117 — 2026-12-06: los candidatos del intérprete traídos de Colab ocupaban 15 GiB en el equipo, 13,7 de ellos
    la caché del prefijo (``cache_prefijo/tanda_*.f16``) que el afinado deja en su corrida y que nunca debía conservarse
    (070:RF-94). El manifiesto no la lista, el «traer» no la copia y un candidato antiguo que la listaba vale sin ella."""
    from convertersmartgrid.aplicacion.asistente.destilacion_integral import CARPETA_CACHE_PREFIJO

    assert CARPETA_CACHE_PREFIJO in getattr(er, 'INTERMEDIOS_DE_ENTRENAMIENTO', ()), 'la caché del prefijo es intermedia'
    m, paquetes = _paquete(tmp_path)
    c = tmp_path / 'candidatos' / 'con_cache'
    (c / 'interprete' / CARPETA_CACHE_PREFIJO).mkdir(parents=True)
    (c / 'adaptador.safetensors').write_bytes(b'pesos')
    (c / 'interprete' / CARPETA_CACHE_PREFIJO / 'tanda_0001.f16').write_bytes(b'\0' * 64)
    manifiesto = er.manifiesto_candidato(familia=m['familia'], revision=REV, paquete=m['huella'], semilla=11,
                                         entorno={}, hiperparametros={}, metricas={}, carpeta=c, ahora=_ahora)
    assert [a['ruta'] for a in manifiesto['artefactos']] == ['adaptador.safetensors'], 'la caché no es un artefacto'

    # Un candidato de antes, cuyo manifiesto sí listaba la caché, se trae sin ella y se sigue aceptando.
    antiguo = dict(manifiesto, artefactos=manifiesto['artefactos'] + [
        {'ruta': f'interprete/{CARPETA_CACHE_PREFIJO}/tanda_0001.f16',
         'sha256': er._sha(c / 'interprete' / CARPETA_CACHE_PREFIJO / 'tanda_0001.f16')}])
    (c / 'candidato.json').write_text(json.dumps(antiguo), encoding='utf-8')
    r, = er.traer_candidatos(tmp_path / 'candidatos', tmp_path / 'local', revision=REV, paquetes=paquetes)
    assert r['aceptado'], r
    traido = tmp_path / 'local' / m['familia'] / 'con_cache'
    assert (traido / 'adaptador.safetensors').is_file()
    assert not any(p.name == CARPETA_CACHE_PREFIJO for p in traido.rglob('*')), 'la caché no se copia'
    assert er.verificar_candidato(traido, revision=REV, paquetes=paquetes)['familia'] == m['familia']
    # Lo que sí es del modelo se sigue exigiendo.
    (traido / 'adaptador.safetensors').unlink()
    with pytest.raises(er.CandidatoRechazado, match='adaptador.safetensors'):
        er.verificar_candidato(traido, revision=REV, paquetes=paquetes)


def test_113_rf25_la_fila_del_interprete_cuenta_el_corpus_integral_que_sale():
    """113:RF-25 — la fila del intérprete dice las órdenes que salen a Colab: las confirmadas, las del maestro, las de
    plata y las «ninguna», no solo las confirmadas (06-12: decía «45 órdenes» con 1 564 en el corpus)."""
    from convertersmartgrid.presentacion.web import entrenar_colab
    texto = entrenar_colab.texto_corpus({'confirmadas': 45, 'maestro': 899, 'plata': 91, 'ninguna': 529})
    assert texto == '1564 órdenes del asistente (45 confirmadas, 899 del maestro, 91 de plata, 529 «ninguna»)', texto
    assert entrenar_colab.texto_corpus({'confirmadas': 0, 'maestro': 0, 'plata': 0, 'ninguna': 0}) == ''


# ---------------------------------------------------------------- 113:RF-140 a RF-151: las familias que faltaban

def test_113_rf144_rf148_rf149_las_ordenes_de_las_familias_nuevas_y_su_puerta_local():
    """113:RF-144, RF-148, RF-149 — usuario, 2026-12-08: «sí, crea las familias que falten en Colab». Cada una entrena con
    la misma orden de ``tools/`` que en el equipo y vuelve por su puerta local; el grupo de su celda y sus ajustes."""
    assert er.orden_de_entrenamiento('asistente_ordenes_llm', datos='D', salida='S', semilla=11, epocas=2) == (
        'tools/asistente_qlora.py entrenar --dataset D --salida S --epocas 2 --semilla 11 --descargar-base '
        '--experimento-autorizado 047-T7')
    assert er.FAMILIAS['asistente_ordenes_llm']['puerta'] == 'tools/llm_destilar.py evaluar'
    assert er.orden_de_entrenamiento('clasificador_informes', datos='D', salida='S', semilla=13) == (
        'tools/asistente_entrenar.py --solo informes --arquitectura vectores --solo-entrenar D --semillas 13 '
        '--descargar-codificador --output-json S/resumen.json')
    assert er.FAMILIAS['clasificador_informes']['puerta'] == (
        'tools/asistente_entrenar.py --solo informes --arquitectura vectores --examinar-colab')
    assert er.orden_de_entrenamiento('pinn_fases', datos='D', salida='S', semilla=12) == (
        'tools/digital_twin_entrenar.py --solo-entrenar D --salida S/modelo --semilla 12 --arquitectura csg3f '
        '--output-json S/resumen.json')
    assert er.FAMILIAS['pinn_fases']['puerta'] == 'tools/digital_twin_entrenar.py --examinar-colab'
    aj = er.ajustes_colab()
    assert aj['grupos']['asistente_ordenes_llm'] == aj['grupos']['clasificador_informes'] == 'lenguaje'
    assert aj['grupos']['pinn_fases'] == 'gemelo' and '--arquitectura csg3f' in aj['gpu_grande']['pinn_fases']
    assert {'047 T7', '043 T13', '082 T12'} <= set(er.TAREAS_COLAB)
    from convertersmartgrid.aplicacion import aprendizaje_continuo as ac
    # 113:RF-157: ya no espera la puerta a mano; su examinador comprueba el origen de Colab antes de publicar.
    import inspect
    from convertersmartgrid.aplicacion.asistente import puerta_lenguaje as pl
    assert 'asistente_ordenes_llm' not in ac.SIN_PUERTA_AUTOMATICA and 'asistente_ordenes_llm' in pl.FAMILIAS
    assert 'comprobar_origen_colab_v7' in inspect.getsource(pl._examinar_ordenes)
    from convertersmartgrid.presentacion.web import entrenar_colab as ec
    assert set(ec.FAMILIAS_NUEVAS) <= set(ec.TITULOS) & set(ec.SALE)
    assert not any(re.search(r'RF-\d', t) for t in (*ec.TITULOS.values(), *(x for par in ec.SALE.values() for x in par)))


def test_113_rf149_la_pinn_por_fases_prepara_con_csg3f_y_sin_episodios_dice_que_falta(tmp_path, monkeypatch):
    """113:RF-149 — el paquete de la PINN por fases se prepara con ``--arquitectura csg3f``; sin episodios
    desequilibrados con la tensión de cada fase, la fila no está lista y dice qué falta."""
    from types import SimpleNamespace

    from convertersmartgrid.presentacion.web import entrenar_colab as ec

    monkeypatch.setenv('CSG_TWIN_DATA', str(tmp_path / 'gemelo'))
    fila = {'dataset': '', 'falta': None}
    ec._fila_nueva('pinn_fases', fila)
    assert fila['falta'] and 'fase' in fila['falta'] and ec.hay_episodios_por_fases() is False
    ordenes = []

    def run_process(orden, **_k):
        ordenes.append(orden)
        informe = Path(orden[orden.index('--output-json') + 1])
        informe.write_text(json.dumps({'preparado': True, 'filas': {'entrenamiento': 3}}), encoding='utf-8')
        return 0

    ctx = SimpleNamespace(run_process=run_process, log=lambda _m: None)
    datos, detalle = ec._dataset_nuevo(None, ctx, 'pinn_fases', tmp_path)
    assert datos == tmp_path / 'para_colab' and detalle == {'filas': {'entrenamiento': 3}}
    assert ordenes[0][-2:] == ['--arquitectura', 'csg3f'] and '--preparar-colab' in ordenes[0]
    ec._dataset_pinn(ctx, tmp_path)
    assert '--arquitectura' not in ordenes[1], 'la PINN del gemelo sigue con su arquitectura de siempre'


def test_113_rf143_rf150_criterios_de_las_familias_nuevas():
    """113:RF-143, RF-150 — cada familia de Colab tiene su criterio de reentreno: el clasificador por los informes
    corregidos, los corpus sellados por uno nuevo y el conocimiento por sus fuentes cambiadas."""
    from convertersmartgrid.aplicacion import criterios_reentreno as cr

    # La validación cruzada es el mismo intérprete: se recomienda con su criterio.
    assert set(er.FAMILIAS) - {'interprete_ordenes_cruzada'} <= set(cr.CRITERIOS)
    nuevos = [{'origen': 'corregido'}] * 3 + [{'origen': 'generado'}] * 17
    d = cr.decidir('clasificador_informes', nuevos=20, al_entrenar=40, hay_modelo_en_uso=True,
                   medida=cr.fraccion_corregidas(nuevos), en_uso_desde='2026-12-01T00:00:00')
    assert d['recomendar'] and 'corrigió' in d['motivo']
    assert not cr.decidir('clasificador_informes', nuevos=19, hay_modelo_en_uso=False)['recomendar']
    for familia in ('asistente_ordenes_llm', 'asistente_redaccion', 'asistente_conocimiento'):
        assert cr.decidir(familia, nuevos=1, hay_modelo_en_uso=False)['recomendar'], familia
        assert not cr.decidir(familia, nuevos=0, hay_modelo_en_uso=False)['recomendar'], familia


def test_050_rf71_cada_familia_del_ciclo_dice_su_familia_de_colab_o_por_que_no():
    """050:RF-71, 113:RF-151 — ninguna familia del ciclo queda sin su fila: sus familias de Colab existen, o su motivo."""
    from convertersmartgrid.dominio.contratos_aprendizaje import FAMILIA_COLAB, ORDEN_MODELOS

    assert set(FAMILIA_COLAB) == set(ORDEN_MODELOS)
    for familia, fila in FAMILIA_COLAB.items():
        assert bool(fila.get('colab')) != bool(fila.get('motivo')), familia
        assert set(fila.get('colab') or ()) <= set(er.FAMILIAS), familia
    cubiertas = {f for fila in FAMILIA_COLAB.values() for f in fila.get('colab') or ()}
    otras = {'pronostico_demanda', 'madrl_obras', 'masac_obras', 'multitarea_red', 'masac_operacion'}  # fuera del ciclo común: las vinculadas
    assert set(er.FAMILIAS) - cubiertas == otras


def test_050_rf70_el_dataset_v2_se_rehace_cuando_cambian_sus_fuentes(tmp_path):
    """050:RF-70 — el 08-12 el dataset v2 era del 25-10: cada dataset dice con qué fuentes se construyó, el vigente es
    el más reciente y queda desfasado en cuanto cambia una orden o un informe del asistente."""
    from types import SimpleNamespace

    from convertersmartgrid.aplicacion import aprendizaje_continuo as ac

    asistente, base = tmp_path / 'asistente', tmp_path / 'datasets' / 'asistente'
    asistente.mkdir()
    (asistente / 'ejemplos.jsonl').write_text('{"texto": "a"}\n', encoding='utf-8')
    assert ac.dataset_v2_vigente(base) == base and ac.dataset_v2_desfasado(base, asistente)
    nuevo = base.with_name('dataset_20261208_100000')
    nuevo.mkdir(parents=True)
    (nuevo / 'manifest.json').write_text('{}', encoding='utf-8')
    (nuevo / ac.ARCHIVO_FUENTES_DATASET).write_text(json.dumps({'huella': ac.huella_fuentes_dataset(asistente)}),
                                                    encoding='utf-8')
    assert ac.dataset_v2_vigente(base) == nuevo and not ac.dataset_v2_desfasado(base, asistente)
    (asistente / 'informes.jsonl').write_text('{"texto": "b"}\n', encoding='utf-8')
    assert ac.dataset_v2_desfasado(base, asistente)
    fuente = (_RAIZ / 'tools' / 'construir_dataset_entrenamiento.py').read_text(encoding='utf-8')
    assert 'ARCHIVO_FUENTES_DATASET' in fuente and 'dataset_v2_vigente' in (
        _RAIZ / 'tools' / 'reentrenar_modelos.py').read_text(encoding='utf-8')
    # La vigilancia lo reconstruye por la orden de tools/, en una carpeta nueva.
    from convertersmartgrid.presentacion.web import services
    import os
    anterior = os.environ.get('CSG_ASISTENTE_DATA')
    os.environ['CSG_ASISTENTE_DATA'] = str(asistente)
    try:
        ordenes = []
        ctx = SimpleNamespace(log=lambda _m: None, run_process=lambda o, **_k: ordenes.append(o) or 0)
        hecho = services.regenerar_dataset_v2(ctx)
        assert hecho and hecho['codigo'] == 0 and ordenes[0][1].endswith('construir_dataset_entrenamiento.py')
        assert Path(ordenes[0][ordenes[0].index('--destino') + 1]).name.startswith('dataset_')
    finally:
        if anterior is None:
            os.environ.pop('CSG_ASISTENTE_DATA', None)
        else:
            os.environ['CSG_ASISTENTE_DATA'] = anterior


# ---------------------------------------------------------------- 113:RF-118 y RF-119: las reglas en el paquete

def _paquete_de_obras(tmp_path, monkeypatch):
    monkeypatch.setenv('CSG_ASISTENTE_DATA', str(tmp_path / 'asistente'))
    origen = tmp_path / 'red'
    origen.mkdir()
    (origen / 'grafo.json').write_text(json.dumps(_grafo_con_nombres()), encoding='utf-8')
    m = er.preparar_paquete(origen, familia='madrl_obras', revision=REV, destino=tmp_path / 'drive',
                            repositorio=REPO, factibilidad=_factible)
    return m


def test_113_rf118_el_paquete_de_obras_lleva_la_huella_y_la_lista_de_las_reglas(tmp_path, monkeypatch):
    """113:RF-118 — además de la huella (114:RF-113), cada regla con su id, la cita que la pide y su propia huella; una
    familia que no es de obras no la lleva."""
    from convertersmartgrid.dominio import reglas_conversor as rc

    m = _paquete_de_obras(tmp_path, monkeypatch)
    assert m['reglas'] == rc.huella()
    assert [r['id'] for r in m['reglas_lista']] == [r.id for r in rc.REGLAS]
    assert all(r['cita'] == rc.regla(r['id']).cita and len(r['huella']) == 12 for r in m['reglas_lista'])
    (tmp_path / 'otro').mkdir()
    otro, _ = _paquete(tmp_path / 'otro')
    assert 'reglas_lista' not in otro and 'reglas' not in otro


def test_113_rf119_el_candidato_con_otras_reglas_dice_cuales_cambiaron(tmp_path, monkeypatch):
    """113:RF-119 — el candidato de un paquete con otra huella se rechaza (la política no se usaría, 114:RF-113) y el
    motivo nombra las reglas nuevas, retiradas y cambiadas desde que aprendió; un paquete sin lista las da todas."""
    from convertersmartgrid.dominio import reglas_conversor as rc

    m = _paquete_de_obras(tmp_path, monkeypatch)
    c = _candidato(tmp_path, m)
    assert er.verificar_candidato(c, revision=REV, paquetes={m['huella']: m})['familia'] == 'madrl_obras'
    primera, segunda = m['reglas_lista'][0], m['reglas_lista'][1]
    lista = [{**primera, 'huella': 'x' * 12}] + [r for r in m['reglas_lista'][2:]] + [
        {'id': 'regla_retirada', 'cita': '000:RF-0', 'huella': 'y' * 12}]
    viejo = {**m, 'reglas': '0' * 16, 'reglas_lista': lista}
    with pytest.raises(er.CandidatoRechazado) as e:
        er.verificar_candidato(c, revision=REV, paquetes={m['huella']: viejo})
    motivo = str(e.value)
    assert f"nuevas: {segunda['id']}" in motivo and 'retiradas: regla_retirada' in motivo
    assert f"cambiadas: {primera['id']}" in motivo and rc.huella() in motivo
    assert rc.cambios_desde(None)['cambiadas'] == sorted(r.id for r in rc.REGLAS)
    assert rc.cambios_desde(rc.lista()) == {'nuevas': [], 'retiradas': [], 'cambiadas': []}


def test_118_rf49_el_paquete_lleva_la_base_de_obras_con_su_resumen(tmp_path, monkeypatch):
    """118:RF-49 — con obras en la base, el paquete de Colab lleva su carpeta con el resumen de lo que entra y lo que no;
    con la base vacía no sale nada y se dice por qué."""
    from types import SimpleNamespace

    from convertersmartgrid.aplicacion import catalogo_obras as co
    from convertersmartgrid.presentacion.web import entrenar_colab as ec

    base = tmp_path / 'catalogo_obras.sqlite'
    monkeypatch.setattr(co, 'ruta_catalogo', lambda: base)
    lineas: list[str] = []
    ctx = SimpleNamespace(log=lineas.append)
    assert ec._base_obras_en(ctx, tmp_path / 'vacia') == {'incluida': False, 'motivo': 'la base de obras está vacía'}
    assert not (tmp_path / 'vacia').exists()
    co.ampliar_cartera([{'fuente': 'a', 'codigo': '1', 'tipo': 'seccion_superior', 'clase': 'seccion',
                         'entregable': 'pide'},
                        {'fuente': 'b', 'codigo': '2', 'clase': 'proteccion', 'entregable': 'pide'}], base)
    hecho = ec._base_obras_en(ctx, tmp_path / 'llena')
    assert hecho['incluida'] and hecho['entran'] == 1 and hecho['motivos'][co.FUERA_PROGRAMA] == 1
    assert {f.name for f in (tmp_path / 'llena').iterdir()} == {
        'parametros_catalogo.json', 'prior_acciones.json', 'ejemplos.jsonl', 'resumen.json'}
    assert 'no entran 1 por programa' in lineas[-1]

"""Puerta local automática y modelo en uso de la redacción, el conocimiento y el alumno de órdenes (113:RF-157 a
RF-162), y su uso en operación: preguntas de metodología y normativa y párrafos del expediente (072:RF-186 a RF-188),
respaldo del intérprete de órdenes (047:RF-104, RF-105).

Todo con dobles: ni Ollama real, ni GPU, ni las herramientas de ``tools/`` (el doble escribe lo que ellas escriben).
"""
from __future__ import annotations

import contextlib
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from convertersmartgrid.aplicacion import aprendizaje_continuo as ac
from convertersmartgrid.aplicacion.asistente import almacen, lenguaje_en_uso as leu, puerta_lenguaje as pl
from convertersmartgrid.aplicacion.model_registry import RegistroModelo

PAQUETE = 'a' * 64


@pytest.fixture(autouse=True)
def _almacen(tmp_path, monkeypatch):
    monkeypatch.setenv('CSG_ASISTENTE_DATA', str(tmp_path / 'asistente'))
    (tmp_path / 'asistente').mkdir()


def _json(ruta: Path, dato) -> Path:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(json.dumps(dato, ensure_ascii=False), encoding='utf-8')
    return ruta


def _sha(ruta: Path) -> str:
    return hashlib.sha256(ruta.read_bytes()).hexdigest()


def _candidato(traidos: Path, familia: str, nombre: str, *, dataset_hash: str, prompt_hash: str = 'P') -> Path:
    """Un candidato de lenguaje traído de Colab, con su punto de control final como lo deja ``entrenar_epoca``."""
    c = traidos / familia / nombre
    final = c / 'epoca_1' / 'final'
    (final / 'adaptador').mkdir(parents=True)
    (final / 'adaptador' / 'adapter_model.safetensors').write_bytes(nombre.encode())
    (final / 'adaptador' / 'adapter_config.json').write_text('{}', encoding='utf-8')
    (final / 'optimizador.pt').write_bytes(b'opt')
    artefactos = {p.relative_to(final).as_posix(): _sha(p) for p in final.rglob('*') if p.is_file()}
    _json(final / 'estado.json', {'configuracion': {'dataset_hash': dataset_hash, 'prompt_hash': prompt_hash},
                                  'epoca': 1, 'siguiente_indice': 1, 'ejemplos_vistos_epoca': 1, 'registros_train': 1,
                                  'training_completed': True, 'artefactos': artefactos})
    _json(c / 'candidato.json', {'schema': 'convertersmartgrid-colab-candidato-v1', 'familia': familia,
                                 'revision': 'b' * 40, 'paquete': PAQUETE, 'semilla': 11, 'artefactos': [],
                                 'nombre': nombre})
    return c


class Dobles(pl.Servicios):
    """Ollama y las herramientas de ``tools/`` sin salir del proceso: escriben lo que ellas escribirían."""

    def __init__(self, *, ollama=True, examen=None, ordenes=None, sin_gpu=False):
        self.modelos = [{'name': 'qwen2.5:3b', 'digest': 'q1'}] if ollama else None
        self.ordenes, self.examen, self.metricas, self.sin_gpu = [], examen or {}, ordenes or {}, sin_gpu

    def inventario(self):
        return None if self.modelos is None else list(self.modelos)

    def modelo_configurado(self):
        return 'qwen2.5:3b'

    def turno_gpu(self, nombre):
        if self.sin_gpu:
            raise RuntimeError('GPU ocupada por otro trabajo')
        return contextlib.nullcontext()

    def correr(self, herramienta, *a):
        self.ordenes.append((herramienta, *a))
        arg = dict(zip(a[1::2], a[2::2])) if a and not a[0].startswith('--') else {}
        accion = a[0]
        if (herramienta, accion) == ('llm_destilar.py', 'publicar'):
            modelo, destino = arg['--modelo'], Path(arg['--destino'])
            digest = 'd-' + modelo[-6:]
            self.modelos.append({'name': modelo, 'digest': digest})
            _json(destino / 'runtime.json', {'publicado': True, 'activado': False, 'modelo': modelo,
                                             'modelo_digest': digest, 'sha256_gguf': 'g'})
        elif (herramienta, accion) == ('asistente_qlora.py', 'evaluar'):
            modelo = arg['--modelo-ollama']
            digest = next(m['digest'] for m in self.modelos if m['name'] == modelo)
            _json(Path(arg['--salida']) / 'evaluacion_redaccion.json', {
                'uso': 'redaccion_pide', 'status': 'APROBADO', 'aprobado': True, 'motivos': [],
                'redactado_por': 'ollama', 'ollama': {'modelo': modelo, 'digest': digest}, 'dataset_hash': 'S',
                'particiones': {'prueba': {'perdida': {'candidato': {'por_token': 1.5, 'tokens': 9}}}}})
            return 0
        elif (herramienta, accion) == ('corpus_conocimiento.py', 'examinar'):
            _json(Path(arg['--salida']), {'preguntas': 10, 'umbral': 0.8, **self.examen})
            return 0 if self.examen.get('aprobado') else 1
        elif (herramienta, accion) == ('llm_destilar.py', 'evaluar'):
            modelo, parte = arg['--modelo'], arg['--parte']
            m = self.metricas.get((modelo.split('-')[0] if modelo.startswith('csg') else modelo, parte),
                                  self.metricas.get(modelo, {'acierto_tarea': 0.5, 'f1_datos': 0.5}))
            _json(Path(arg['--destino']) / 'resultado.json', {
                'particion': parte, 'modelo': modelo, 'modelo_digest': 'x', 'dataset_hash': 'V7', 'prompt_hash': 'P',
                'perfil_prompt': 'llm_destilado_v2', 'metricas': m})
        return 0


def _puerta(familia, carpeta, preparado, dobles, registro):
    return ac.puerta_local_de_traido(
        carpeta, registro=registro, preparados={familia: {'huella': PAQUETE, **preparado}},
        examinadores={familia: lambda c, m, p: pl.examinar(familia, c, m, p, servicios=dobles)})


def _redaccion(tmp_path, monkeypatch):
    from convertersmartgrid.aplicacion.asistente import corpus_redaccion
    sellado = almacen.ruta('redaccion') / 'corpus_1'
    _json(sellado / 'dataset_manifest.json', {'dataset_hash': 'S', 'tipo_corpus': 'redaccion_pide'})
    exportacion = _json(tmp_path / 'paquete' / 'para_colab' / 'dataset_manifest.json',
                        {'sellado': {'dataset_hash': 'S'}}).parent
    monkeypatch.setattr(corpus_redaccion, 'huella_exportacion_colab', lambda _d: 'E')
    return {'origen': str(exportacion)}


# ------------------------------------------------------------------ 113:RF-157 a RF-159: la puerta corre sola
def test_113_rf157_rf159_la_redaccion_traida_pasa_su_puerta_sola_y_queda_en_uso(tmp_path, monkeypatch):
    """113:RF-157, RF-159 — la redacción de Colab ya no espera al operador: se publica, se evalúa con lo sellado y, al
    promoverla el registro, queda en uso con su huella; el redactor de la 072 la usa."""
    assert all(f not in ac.SIN_PUERTA_AUTOMATICA for f in pl.FAMILIAS)
    preparado = _redaccion(tmp_path, monkeypatch)
    dobles, registro = Dobles(), RegistroModelo(tmp_path / 'registro')
    c = _candidato(tmp_path / 'traidos', 'asistente_redaccion', 'c1', dataset_hash='E')
    fila = _puerta('asistente_redaccion', c, preparado, dobles, registro)
    assert fila['status'] == 'PROMOVIDO' and fila['activado'] is True, fila
    puntero = leu.en_uso('asistente_redaccion')
    assert puntero['modelo'] == fila['instalado'] and puntero['modelo'].startswith('csg-alumno:redaccion-')
    assert puntero['candidato'] == 'c1' and puntero['anterior'] is None
    herramientas = [o[:2] for o in dobles.ordenes]
    assert herramientas == [('llm_destilar.py', 'publicar'), ('asistente_qlora.py', 'evaluar')]
    assert '--redaccion' in dobles.ordenes[0], 'la redacción se publica con su decodificación'


def test_113_rf157_un_candidato_de_otro_corpus_se_rechaza(tmp_path, monkeypatch):
    """113:RF-157 — un punto de control que no salió del corpus sellado del paquete (ni de su exportación) se rechaza sin
    publicarse."""
    preparado = _redaccion(tmp_path, monkeypatch)
    dobles = Dobles()
    c = _candidato(tmp_path / 'traidos', 'asistente_redaccion', 'ajeno', dataset_hash='OTRO')
    fila = _puerta('asistente_redaccion', c, preparado, dobles, RegistroModelo(tmp_path / 'registro'))
    assert fila['status'] == 'RECHAZADO' and not dobles.ordenes and leu.en_uso('asistente_redaccion') is None


@pytest.mark.parametrize('falta', ['ollama', 'sellado', 'gpu'])
def test_113_rf158_lo_que_falta_para_medir_deja_el_candidato_pendiente(tmp_path, monkeypatch, falta):
    """113:RF-158 — sin Ollama, sin el corpus sellado o sin el turno de la GPU, el candidato queda pendiente con su
    motivo, sin registro ni marca: el ciclo siguiente lo examina otra vez. Nunca «rechazado» por eso."""
    if falta == 'sellado':
        preparado = {'origen': str(tmp_path / 'no_esta')}
        familia, c = 'asistente_redaccion', _candidato(tmp_path / 'traidos', 'asistente_redaccion', 'c1', dataset_hash='E')
    elif falta == 'ollama':
        preparado = _redaccion(tmp_path, monkeypatch)
        familia, c = 'asistente_redaccion', _candidato(tmp_path / 'traidos', 'asistente_redaccion', 'c1', dataset_hash='E')
    else:
        preparado = _conocimiento(tmp_path)
        familia, c = 'asistente_conocimiento', _candidato(tmp_path / 'traidos', 'asistente_conocimiento', 'c1',
                                                          dataset_hash='K')
    dobles = Dobles(ollama=falta != 'ollama', sin_gpu=falta == 'gpu', examen={'aprobado': True, 'acierto_cita': 0.9})
    registro = RegistroModelo(tmp_path / 'registro')
    fila = _puerta(familia, c, preparado, dobles, registro)
    assert fila['status'] == 'PENDIENTE' and fila['motivos'] and fila['registrado_por_su_puerta'] is False, fila
    assert not c.with_name(c.name + ac.SUFIJO_PUERTA).exists(), 'pendiente: sin marca, se vuelve a examinar'
    assert c in list(ac.candidatos_sin_puerta(tmp_path / 'traidos'))
    assert registro.activo(familia) is None


def _conocimiento(tmp_path):
    corpus = tmp_path / 'conocimiento'
    (corpus / 'local').mkdir(parents=True)
    (corpus / 'local' / 'examen_metodologia.jsonl').write_text('{}\n', encoding='utf-8')
    _json(corpus / 'colab' / 'dataset_manifest.json', {'dataset_hash': 'K'})
    return {'origen': str(corpus / 'colab')}


def test_113_rf157_el_conocimiento_aprobado_queda_en_uso_y_el_suspenso_no(tmp_path):
    """113:RF-157, RF-159 — el conocimiento se examina con el examen de la metodología del equipo; con el 80 % de citas
    queda en uso con su examen; por debajo se rechaza y el puntero no se mueve."""
    preparado = _conocimiento(tmp_path)
    registro = RegistroModelo(tmp_path / 'registro')
    malo = _candidato(tmp_path / 'traidos', 'asistente_conocimiento', 'malo', dataset_hash='K')
    fila = _puerta('asistente_conocimiento', malo, preparado,
                   Dobles(examen={'aprobado': False, 'acierto_cita': 0.5}), registro)
    assert fila['status'] == 'RECHAZADO' and 'acierta la cita' in fila['motivos'][0]
    assert leu.en_uso('asistente_conocimiento') is None
    bueno = _candidato(tmp_path / 'traidos', 'asistente_conocimiento', 'bueno', dataset_hash='K')
    fila = _puerta('asistente_conocimiento', bueno, preparado,
                   Dobles(examen={'aprobado': True, 'acierto_cita': 0.9}), registro)
    assert fila['status'] == 'PROMOVIDO', fila
    puntero = leu.en_uso('asistente_conocimiento')
    assert puntero['candidato'] == 'bueno' and puntero['examen']['acierto_cita'] == 0.9


def test_113_rf157_el_conocimiento_de_otro_corpus_queda_bloqueado_por_datos(tmp_path):
    """113:RF-157 — con el corpus reconstruido después del paquete, su examen ya no es el del entrenamiento: queda
    bloqueado por datos, no rechazado."""
    preparado = _conocimiento(tmp_path)
    c = _candidato(tmp_path / 'traidos', 'asistente_conocimiento', 'viejo', dataset_hash='K_ANTERIOR')
    fila = _puerta('asistente_conocimiento', c, preparado, Dobles(), RegistroModelo(tmp_path / 'registro'))
    assert fila['status'] == 'BLOQUEADO_POR_DATOS' and 'reconstruyó' in fila['motivos'][0]


def _ordenes(tmp_path, monkeypatch):
    from convertersmartgrid.aplicacion.asistente import corpus_contrato_llm, llm_destilacion
    _json(almacen.ruta('ordenes_llm') / 'v7' / 'dataset_manifest.json', {'dataset_hash': 'V7', 'prompt_hash': 'P'})
    exportacion = _json(tmp_path / 'pq' / 'para_colab' / 'dataset_manifest.json', {'sellado': {'dataset_hash': 'V7'}})
    monkeypatch.setattr(corpus_contrato_llm, 'comprobar_origen_colab_v7',
                        lambda _d, _c: {'ok': True, 'entrenado_con': 'exportacion_colab'})
    # La elección de 047:RF-60 por sus cifras: aquí basta con quedarse con el mejor F1 de selección.
    monkeypatch.setattr(llm_destilacion, 'elegir_version_llm', lambda informes, manifiesto: {
        **max(informes, key=lambda r: r['metricas']['f1_datos']), 'criterio': 'seleccion'})
    return {'origen': str(exportacion.parent)}


def test_113_rf157_el_alumno_de_ordenes_reemplaza_solo_si_supera_al_de_siempre(tmp_path, monkeypatch):
    """113:RF-157, RF-159 — el alumno de órdenes se mide en selección frente al modelo que reemplazaría (el de Ollama del
    asistente) y en la prueba sellada; si gana, queda en uso con su prueba y su perfil de prompt. Uno que pierde en la
    selección se rechaza; otro que baja la prueba del alumno en uso, también (072:RF-56)."""
    preparado = _ordenes(tmp_path, monkeypatch)
    registro = RegistroModelo(tmp_path / 'registro')
    peor = Dobles(ordenes={('csg', 'seleccion'): {'acierto_tarea': 0.4, 'f1_datos': 0.4},
                           'qwen2.5:3b': {'acierto_tarea': 0.6, 'f1_datos': 0.6}})
    fila = _puerta('asistente_ordenes_llm', _candidato(tmp_path / 'traidos', 'asistente_ordenes_llm', 'peor',
                                                       dataset_hash='V7'), preparado, peor, registro)
    assert fila['status'] == 'RECHAZADO' and 'no supera a qwen2.5:3b' in fila['motivos'][0]
    mejor = Dobles(ordenes={('csg', 'seleccion'): {'acierto_tarea': 0.9, 'f1_datos': 0.9},
                            ('csg', 'prueba'): {'acierto_tarea': 0.88, 'f1_datos': 0.87},
                            'qwen2.5:3b': {'acierto_tarea': 0.6, 'f1_datos': 0.6}})
    fila = _puerta('asistente_ordenes_llm', _candidato(tmp_path / 'traidos', 'asistente_ordenes_llm', 'mejor',
                                                       dataset_hash='V7'), preparado, mejor, registro)
    assert fila['status'] == 'PROMOVIDO', fila
    puntero = leu.en_uso('asistente_ordenes_llm')
    assert puntero['perfil_prompt'] == 'llm_destilado_v2' and puntero['prueba']['metricas']['f1_datos'] == 0.87
    partes = [o[o.index('--parte') + 1] for o in mejor.ordenes if '--parte' in o]
    assert partes == ['seleccion', 'seleccion', 'prueba'], 'candidato y referencia en selección; la prueba, al final'
    baja = Dobles(ordenes={('csg', 'seleccion'): {'acierto_tarea': 0.95, 'f1_datos': 0.95},
                           ('csg', 'prueba'): {'acierto_tarea': 0.80, 'f1_datos': 0.90}})
    baja.modelos.append({'name': puntero['modelo'], 'digest': puntero['digest']})
    fila = _puerta('asistente_ordenes_llm', _candidato(tmp_path / 'traidos', 'asistente_ordenes_llm', 'baja',
                                                       dataset_hash='V7'), preparado, baja, registro)
    assert fila['status'] == 'RECHAZADO' and any('prueba sellada' in m for m in fila['motivos']), fila
    assert leu.en_uso('asistente_ordenes_llm')['candidato'] == 'mejor'


# ------------------------------------------------------------------ 113:RF-159 a RF-162: el puntero
def test_113_rf159_rf160_el_puntero_guarda_el_anterior_y_vuelve_a_el():
    """113:RF-159, RF-160 — el puntero se escribe de una vez con el anterior; volver pone el anterior y, sin anterior,
    quita el puntero (la familia responde con el de siempre). Solo alumnos publicados ``csg-alumno:*``."""
    with pytest.raises(ValueError, match='csg-alumno'):
        leu.poner_en_uso('asistente_conocimiento', {'modelo': 'llama3:8b', 'digest': 'x'})
    leu.poner_en_uso('asistente_conocimiento', {'modelo': 'csg-alumno:conocimiento-uno', 'digest': 'd1'})
    leu.poner_en_uso('asistente_conocimiento', {'modelo': 'csg-alumno:conocimiento-dos', 'digest': 'd2'})
    actual = leu.en_uso('asistente_conocimiento')
    assert actual['anterior']['modelo'] == 'csg-alumno:conocimiento-uno' and 'anterior' not in actual['anterior']
    with pytest.raises(ValueError, match='ya está en uso'):
        leu.poner_en_uso('asistente_conocimiento', {'modelo': 'csg-alumno:conocimiento-dos', 'digest': 'd2'})
    assert leu.volver_al_anterior('asistente_conocimiento')['modelo'] == 'csg-alumno:conocimiento-uno'
    assert leu.volver_al_anterior('asistente_conocimiento') is None
    assert leu.en_uso('asistente_conocimiento') is None


def test_113_rf160_la_web_vuelve_atras_por_el_puntero():
    """113:RF-160 — «volver al anterior» de la web también para las tres familias de lenguaje."""
    from convertersmartgrid.presentacion.web import services
    from convertersmartgrid.presentacion.web.requisitos import UserError
    with pytest.raises(UserError, match='no tiene un modelo propio'):
        services.volver_al_modelo_anterior('redaccion')
    leu.poner_en_uso('asistente_redaccion', {'modelo': 'csg-alumno:redaccion-uno', 'digest': 'd1'})
    assert services.volver_al_modelo_anterior('redaccion') == {'modelo': 'redaccion', 'version': 'el de siempre'}


def _abrir(tags):
    """Un Ollama local de mentira: responde ``/api/tags`` con ``tags`` (``None``: no responde)."""
    class Respuesta(contextlib.AbstractContextManager):
        def __init__(self, cuerpo):
            self.cuerpo = cuerpo

        def __exit__(self, *a):
            return False

        def read(self):
            return json.dumps(self.cuerpo).encode()

    def abrir(peticion, timeout):
        if tags is None:
            raise OSError('conexión rechazada')
        return Respuesta(tags)
    return abrir


def test_113_rf161_rf162_solo_responde_con_la_huella_aprobada_y_queda_trazado():
    """113:RF-161, RF-162 — el modelo del puntero se usa si sigue en Ollama con su huella; con otra huella o con Ollama
    apagado, responde el de siempre y la traza dice por qué; cada uso queda en el registro del asistente."""
    cliente, traza = leu.cliente_en_uso('asistente_conocimiento', abrir=_abrir({'models': []}))
    assert cliente is None and traza['motivo'] == 'sin modelo propio en uso'
    leu.poner_en_uso('asistente_conocimiento', {'modelo': 'csg-alumno:conocimiento-uno', 'digest': 'd1',
                                                'candidato': 'c1'})
    bien = {'models': [{'name': 'csg-alumno:conocimiento-uno', 'digest': 'd1'}]}
    cliente, traza = leu.cliente_en_uso('asistente_conocimiento', abrir=_abrir(bien))
    assert cliente.modelo == 'csg-alumno:conocimiento-uno' and traza['origen'] == 'aprobado' and traza['candidato'] == 'c1'
    otra = {'models': [{'name': 'csg-alumno:conocimiento-uno', 'digest': 'OTRA'}]}
    cliente, traza = leu.cliente_en_uso('asistente_conocimiento', abrir=_abrir(otra))
    assert cliente is None and 'no es la aprobada' in traza['motivo']
    cliente, traza = leu.cliente_en_uso('asistente_conocimiento', abrir=_abrir(None))
    assert cliente is None and 'Ollama no responde' in traza['motivo']
    leu.anotar_uso(traza, uso='pregunta')
    fila = almacen.leer(leu.REGISTRO_USOS)[-1]
    assert fila['familia'] == 'asistente_conocimiento' and fila['modelo'] == 'csg-alumno:conocimiento-uno'


# ------------------------------------------------------------------ 072:RF-186: preguntas de metodología y normativa
def test_072_rf186_la_pregunta_de_metodologia_la_redacta_el_modelo_de_conocimiento(monkeypatch):
    """072:RF-186 — una pregunta de metodología o normativa la redacta el modelo de conocimiento en uso con las citas del
    índice; una del conversor, no; sin modelo, redacta el de siempre."""
    from convertersmartgrid.aplicacion.asistente import indice
    from convertersmartgrid.presentacion.web import services
    assert leu.pregunta_de_conocimiento('¿Qué numeral de la norma del PIDE fija el horizonte?')
    assert not leu.pregunta_de_conocimiento('¿Cómo se convierte un alimentador a DGS?')
    assert services._asistente_conocimiento('¿Cómo se convierte un alimentador?') == (None, None)

    class Redactor:
        def __init__(self, modelo):
            self.modelo, self.preguntas = modelo, []

        def responder(self, pregunta, contexto):
            self.preguntas.append(pregunta)
            return None
    alumno = Redactor('csg-alumno:conocimiento-uno')
    monkeypatch.setattr(leu, 'cliente_en_uso', lambda familia, **_k: (alumno, {'familia': familia, 'origen': 'aprobado',
                                                                              'modelo': alumno.modelo}))
    redactor, traza = services._asistente_conocimiento('¿Qué dice la metodología del VAD?')
    assert redactor is alumno and traza['origen'] == 'aprobado'
    i = indice.Indice.__new__(indice.Indice)
    monkeypatch.setattr(indice, 'recuperar', lambda *_a, **_k: {
        'sabe': True, 'hallados': [{'fuente': 'norma.md', 'texto': 'texto de la norma'}], 'metodos': ['bm25'],
        'avisos': []})
    monkeypatch.setattr(indice, '_lecturas_del_llm', lambda *_a: ([], 0))
    siempre = Redactor('qwen2.5:3b')
    indice.responder(i, '¿Qué dice la metodología del VAD?', siempre, redactor=alumno, usar_vectores=False)
    assert alumno.preguntas and not siempre.preguntas, 'redacta el de conocimiento, no el de siempre'
    indice.responder(i, '¿Qué dice la metodología del VAD?', siempre, usar_vectores=False)
    assert siempre.preguntas, 'sin modelo de conocimiento, el de siempre'


# ------------------------------------------------------------------ 072:RF-187, RF-188: el expediente redactado
TEXTO = 'Años con problemas: 3 de 12. Alternativas formuladas: 45; en la cartera: 7.'


def test_072_rf187_el_parrafo_redactado_conserva_sus_cifras():
    """072:RF-187 — el modelo recibe el párrafo con las cifras ocultas y, si devuelve los mismos marcadores en su orden y
    pasa la revisión de su puerta, cada cifra vuelve a su sitio; el modelo nunca ve una cifra."""
    vistos = []

    def bueno(instruccion):
        vistos.append(instruccion)
        return ('En ‹n› de los ‹n› años hay problemas. Se formularon ‹n› alternativas y ‹n› quedan en la cartera.')
    texto, motivo = leu.redactar_parrafo(TEXTO, bueno)
    assert motivo is None
    assert texto == 'En 3 de los 12 años hay problemas. Se formularon 45 alternativas y 7 quedan en la cartera.'
    assert not any(ch.isdigit() for ch in vistos[0]), 'el modelo no ve las cifras'


@pytest.mark.parametrize('salida, motivo', [
    ('En ‹n› años hay problemas.', 'marcador'),                                        # pierde marcadores
    ('En ‹n› de ‹n› años, ‹n› alternativas y ‹n› en cartera; 99 descartadas.', 'revisión'),  # añade una cifra
    ('', 'no redactó')])
def test_072_rf187_una_redaccion_que_toca_las_cifras_deja_la_plantilla(salida, motivo):
    """072:RF-187 — si la redacción pierde o cambia un marcador, trae una cifra que no estaba o no redacta, el párrafo
    queda con la plantilla y se dice por qué."""
    texto, porque = leu.redactar_parrafo(TEXTO, lambda _i: salida)
    assert texto == TEXTO and motivo in porque


def test_072_rf188_el_expediente_dice_quien_redacto_y_cuantos_parrafos():
    """072:RF-188 — la traza del expediente dice el modelo, los párrafos redactados y los que quedaron con la plantilla,
    con su motivo; sin redactor, la plantilla y ``modelo`` vacío."""
    from convertersmartgrid.adaptadores.expediente_pide import _redaccion
    sin = _redaccion(None, None)
    assert sin['parrafo'] is None and sin['traza']['modelo'] is None
    r = _redaccion(lambda i: 'Hay ‹n› de ‹n› años con problemas; ‹n› alternativas, ‹n› en cartera.' if '‹n›' in i
                   else '', {'modelo': 'csg-alumno:redaccion-uno', 'digest': 'd1'})
    assert r['parrafo'](TEXTO).startswith('Hay 3 de 12 años')
    assert r['parrafo']('Sin cifras aquí.') == 'Sin cifras aquí.'
    t = r['traza']
    assert (t['modelo'], t['redactados'], t['plantilla']) == ('csg-alumno:redaccion-uno', 1, 1)
    assert t['motivos'] == {'el modelo no redactó': 1}


# ------------------------------------------------------------------ 047:RF-104, RF-105: respaldo del intérprete
def test_047_rf104_rf105_el_alumno_de_ordenes_es_el_respaldo_y_su_plan_espera(monkeypatch):
    """047:RF-104, RF-105 — con un alumno de órdenes en uso, el asistente lo consulta en el lugar del Ollama de siempre,
    con su perfil de prompt; si interpretó él, el plan espera la confirmación y dice qué modelo y qué huella."""
    from convertersmartgrid.presentacion.web import services
    configurado = SimpleNamespace(modelo='qwen2.5:3b', tiempo_max_s=30.0, revisar_transformer=False)
    alumno, traza = services._asistente_alumno_ordenes(configurado)
    assert alumno is None and traza['motivo'] == 'sin modelo propio en uso'
    leu.poner_en_uso('asistente_ordenes_llm', {'modelo': 'csg-alumno:ordenes-uno', 'digest': 'd1',
                                               'perfil_prompt': 'llm_destilado_v2', 'candidato': 'c1'})
    pedidos = {}

    def cliente_en_uso(familia, **k):
        pedidos.update(k)
        return SimpleNamespace(modelo='csg-alumno:ordenes-uno'), {'familia': familia, 'origen': 'aprobado'}
    monkeypatch.setattr(leu, 'cliente_en_uso', cliente_en_uso)
    alumno, _ = services._asistente_alumno_ordenes(configurado)
    assert alumno.modelo == 'csg-alumno:ordenes-uno' and pedidos['perfil_prompt'] == 'llm_destilado_v2'
    ws = SimpleNamespace(id='e1')
    plan = SimpleNamespace(id='p1', tarea='estado', interpretado_por='transformer', solo_con_confirmacion=False,
                           razonamiento=[])
    services._asistente_con_alumno_de_ordenes(ws, plan, alumno)
    assert plan.solo_con_confirmacion is False, 'lo entendió el Transformer: nada cambia'
    plan.interpretado_por = 'ollama:csg-alumno:ordenes-uno'
    services._asistente_con_alumno_de_ordenes(ws, plan, alumno)
    assert plan.solo_con_confirmacion is True and 'csg-alumno:ordenes-uno' in plan.razonamiento[-1]
    assert 'RF-' not in plan.razonamiento[-1]
    fila = almacen.leer(leu.REGISTRO_USOS)[-1]
    assert (fila['uso'], fila['modelo'], fila['plan']) == ('orden', 'csg-alumno:ordenes-uno', 'p1')

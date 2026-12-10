"""La puerta local automática de las tres familias de lenguaje traídas de Colab (113:RF-157, RF-158).

Hasta el 2026-12-09 las tres estaban en ``SIN_PUERTA_AUTOMATICA``: su candidato volvía de Colab y quedaba «bloqueado por
datos» hasta que el operador lanzara a mano ``asistente_qlora.py evaluar`` (redacción), ``corpus_conocimiento.py
examinar`` (conocimiento) o ``llm_destilar.py origen-colab``, ``publicar`` y ``evaluar --parte prueba`` (órdenes); y un
aprobado no lo usaba nadie. Aquí corre esa misma puerta, con las mismas herramientas y su turno de la GPU, desde la
etapa de las familias vinculadas (``tools/aprendizaje_continuo.py vinculados``):

1. el candidato salió del corpus sellado que se quedó en el equipo (o de su exportación para Colab);
2. se publica en el Ollama de este equipo como ``csg-alumno:*`` (``llm_destilar.py publicar``);
3. se examina con lo que no salió del equipo (la prueba sellada, el examen de la metodología);
4. si el registro lo promueve, ``al_promover`` lo pone en uso con su puntero (``lenguaje_en_uso``).

Lo que impide medir (Ollama apagado, el corpus sellado que no está, la GPU de otro, una publicación que no termina) deja
el candidato pendiente con su motivo y el ciclo siguiente lo vuelve a examinar (113:RF-107): nunca se rechaza por eso.
"""
from __future__ import annotations

import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Mapping

from . import almacen
from .lenguaje_en_uso import poner_en_uso

#: El nombre corto con que cada familia publica su alumno en Ollama.
CORTOS = {'asistente_redaccion': 'redaccion', 'asistente_conocimiento': 'conocimiento',
          'asistente_ordenes_llm': 'ordenes'}
#: Donde deja cada familia su corpus sellado en el almacén del asistente (065:RF-28).
CARPETA_SELLADOS = {'asistente_redaccion': 'redaccion', 'asistente_ordenes_llm': 'ordenes_llm'}


class Pendiente(Exception):
    """113:RF-158: falta algo para medir; el candidato no se registra y se vuelve a examinar."""


class Servicios:
    """Lo que la puerta usa de fuera: las herramientas de ``tools/`` en su proceso e inventario de Ollama.

    Las pruebas lo sustituyen por dobles (sin Ollama real, sin GPU): la lógica de la puerta es la misma."""

    def __init__(self, raiz: Path | None = None):
        from ...dominio.runtime_paths import raiz_programa
        self.raiz = Path(raiz) if raiz is not None else raiz_programa()

    def correr(self, herramienta: str, *argumentos: str) -> int:
        """Una herramienta de ``tools/`` en un proceso nuevo: así el modelo se reabre fuera de quien lo trajo."""
        r = subprocess.run([sys.executable, '-X', 'utf8', str(self.raiz / 'tools' / herramienta), *argumentos],
                           cwd=self.raiz, capture_output=True, text=True, encoding='utf-8', errors='replace',
                           check=False)
        return r.returncode

    def inventario(self) -> list[dict] | None:
        """Los modelos de Ollama con su huella, o ``None`` si no responde."""
        from .ollama import ClienteOllama
        tags = ClienteOllama(tiempo_max_s=10.0)._pedir('/api/tags')
        return None if tags is None else list(tags.get('models') or [])

    def modelo_configurado(self) -> str | None:
        """El modelo de Ollama del asistente (``ollama.json``): con el que el alumno de órdenes se compara."""
        from .ollama import cliente_configurado
        try:
            return cliente_configurado().modelo
        except ValueError:
            return None

    def turno_gpu(self, nombre: str):
        from ..trabajadores_ml import turno_gpu
        return turno_gpu(nombre)


def _leer(ruta: Path) -> dict | None:
    try:
        dato = json.loads(Path(ruta).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    return dato if isinstance(dato, dict) else None


def _sha(ruta: Path) -> str:
    from .llm_checkpoint import sha256
    return sha256(Path(ruta))


def checkpoint_final(carpeta: Path) -> Path | None:
    """El punto de control completo de la última época que trae el candidato (``epoca_N/final``)."""
    finales = []
    for estado in Path(carpeta).rglob('estado.json'):
        dato = _leer(estado)
        if estado.parent.name == 'final' and dato and dato.get('training_completed'):
            finales.append((int(dato.get('epoca') or 0), estado.parent))
    return max(finales, default=(0, None))[1]


def nombre_modelo(familia: str, candidato_sha: str) -> str:
    """El nombre ``csg-alumno:*`` de un candidato, por su familia y la huella de su ``candidato.json``."""
    return f'csg-alumno:{CORTOS[familia]}-{candidato_sha[:12]}'


def sellado_de(familia: str, exportacion: Path) -> Path | None:
    """El corpus sellado del equipo del que salió la exportación para Colab del paquete (su ``sellado.dataset_hash``)."""
    huella = ((_leer(Path(exportacion) / 'dataset_manifest.json') or {}).get('sellado') or {}).get('dataset_hash')
    raiz = almacen.ruta(CARPETA_SELLADOS[familia])
    if not huella or not raiz.is_dir():
        return None
    for p in sorted(x for x in raiz.iterdir() if x.is_dir()):
        if (_leer(p / 'dataset_manifest.json') or {}).get('dataset_hash') == huella:
            return p
    return None


def _instalado(servicios: Servicios, modelo: str) -> dict | None:
    modelos = servicios.inventario()
    if modelos is None:
        raise Pendiente('Ollama no responde: la puerta se examina cuando vuelva')
    return next((m for m in modelos if m.get('name') == modelo), None)


def _sello() -> str:
    return datetime.now().strftime('%Y%m%d%H%M%S%f')


def publicar(servicios: Servicios, familia: str, carpeta: Path, checkpoint: Path, *, redaccion: bool = False
             ) -> dict[str, Any]:
    """El candidato publicado en Ollama con ``llm_destilar.py publicar``; si ya se publicó en un intento anterior con la
    misma huella, se reutiliza (una puerta pendiente no vuelve a cuantizar)."""
    modelo = nombre_modelo(familia, _sha(Path(carpeta) / 'candidato.json'))
    destino = Path(carpeta).with_name(Path(carpeta).name + '.publicacion')
    runtime = _leer(destino / 'runtime.json')
    hallado = _instalado(servicios, modelo)
    if runtime and hallado and runtime.get('modelo') == modelo and runtime.get('modelo_digest') == hallado.get('digest'):
        return {**runtime, 'ruta': str(destino / 'runtime.json')}
    if hallado is not None:
        raise Pendiente(f'{modelo} quedó en Ollama sin su publicación completa: quítelo con «ollama rm {modelo}» y la '
                        'puerta lo publica otra vez')
    if destino.exists():
        # La publicación a medias se conserva como evidencia y se publica en una carpeta nueva.
        destino.rename(destino.with_name(f'{destino.name}_{_sello()}'))
    orden = ['publicar', '--checkpoint', str(checkpoint), '--destino', str(destino), '--modelo', modelo]
    codigo = servicios.correr('llm_destilar.py', *orden, *(['--redaccion'] if redaccion else []))
    runtime = _leer(destino / 'runtime.json')
    if codigo != 0 or not runtime or runtime.get('publicado') is not True:
        error = (_leer(destino / 'error.json') or {}).get('error')
        raise Pendiente(f'la publicación en Ollama no terminó (código {codigo}): {error or "sin informe"}')
    return {**runtime, 'ruta': str(destino / 'runtime.json')}


def _base(familia: str, modelo: str | None = None) -> dict[str, Any]:
    return {'registro': familia, 'tipo': 'modelo', 'metodo': modelo, 'metricas': {}, 'reapertura': {'ok': False}}


def _rechazo(familia: str, motivo: str, **extra: Any) -> dict[str, Any]:
    return {**_base(familia), 'pasa': False, 'motivos': [motivo], **extra}


def _origen(checkpoint: Path, admitidas: Mapping[str, str], prompt_hash: str | None = None) -> str | None:
    """Con qué se entrenó el punto de control: ``sellado`` o ``exportacion_colab``; ``None`` si con otra cosa."""
    from .llm_checkpoint import verificar_checkpoint
    config = verificar_checkpoint(Path(checkpoint)).get('configuracion') or {}
    if prompt_hash is not None and config.get('prompt_hash') != prompt_hash:
        return None
    return admitidas.get(str(config.get('dataset_hash')))


# ------------------------------------------------------------------ redacción del PIDE (072:RF-53 a RF-57)
def _examinar_redaccion(carpeta: Path, preparado: Mapping[str, Any], servicios: Servicios) -> dict[str, Any]:
    from .corpus_redaccion import huella_exportacion_colab
    familia = 'asistente_redaccion'
    sellado = sellado_de(familia, Path(str(preparado.get('origen') or '')))
    if sellado is None:
        raise Pendiente('el corpus de redacción sellado del paquete no está en este equipo')
    checkpoint = checkpoint_final(carpeta)
    if checkpoint is None:
        return _rechazo(familia, 'el candidato no trae su punto de control final completo')
    meta = _leer(sellado / 'dataset_manifest.json') or {}
    try:
        origen = _origen(checkpoint, {meta.get('dataset_hash'): 'sellado',
                                      huella_exportacion_colab(sellado): 'exportacion_colab'})
    except ValueError as exc:
        return _rechazo(familia, f'el punto de control no se puede leer: {exc}')
    if origen is None:
        return _rechazo(familia, 'el candidato no se entrenó con este corpus sellado ni con su exportación para Colab')
    runtime = publicar(servicios, familia, carpeta, checkpoint, redaccion=True)
    salida = Path(carpeta).with_name(f'{Path(carpeta).name}.redaccion_{_sello()}')
    codigo = servicios.correr('asistente_qlora.py', 'evaluar', '--dataset', str(sellado), '--salida', str(salida),
                              '--adaptador', str(checkpoint / 'adaptador'), '--modelo-ollama', runtime['modelo'])
    ruta = salida / 'evaluacion_redaccion.json'
    ev = _leer(ruta)
    if ev is None or codigo not in (0, 1):
        motivo = (ev or {}).get('error') or f'la evaluación terminó con el código {codigo} sin informe'
        if (ev or {}).get('status') == 'BLOQUEADO_POR_DATOS':
            return _rechazo(familia, f'la evaluación no examinó el candidato: {motivo}')
        raise Pendiente(f'la evaluación de la redacción no llegó a examinar: {motivo}')
    prueba = (((ev.get('particiones') or {}).get('prueba') or {}).get('perdida') or {}).get('candidato') or {}
    metricas = {'perdida_prueba': prueba['por_token']} if isinstance(prueba.get('por_token'), (int, float)) else {}
    pasa = ev.get('aprobado') is True and ev.get('redactado_por') == 'ollama'
    motivos = [str(m) for m in ev.get('motivos') or ()]
    if ev.get('aprobado') is True and not pasa:
        motivos.append('la evaluación no redactó con el modelo publicado en Ollama')

    def al_promover(_candidato: str | None = None) -> str:     # 114:RF-139: el ciclo le pasa su candidato
        from .llm_runtime import activar_redaccion
        return activar_redaccion(ruta, Path(runtime['ruta']), candidato=Path(carpeta).name)['modelo']
    return {**_base(familia, runtime['modelo']), 'pasa': pasa, 'motivos': motivos, 'metricas': metricas,
            'reapertura': {'ok': ev.get('redactado_por') == 'ollama', 'ollama': ev.get('ollama'), 'origen': origen},
            'artefactos': [ruta], 'al_promover': al_promover}


# ------------------------------------------------------------------ conocimiento de normas y estudios (072:RF-97)
def _examinar_conocimiento(carpeta: Path, preparado: Mapping[str, Any], servicios: Servicios) -> dict[str, Any]:
    familia = 'asistente_conocimiento'
    colab = Path(str(preparado.get('origen') or ''))
    corpus = colab.parent
    if not (corpus / 'local' / 'examen_metodologia.jsonl').is_file():
        raise Pendiente('el examen de la metodología del corpus de conocimiento no está en este equipo')
    checkpoint = checkpoint_final(carpeta)
    if checkpoint is None:
        return _rechazo(familia, 'el candidato no trae su punto de control final completo')
    huella = (_leer(colab / 'dataset_manifest.json') or {}).get('dataset_hash')
    try:
        origen = _origen(checkpoint, {huella: 'exportacion_colab'} if huella else {})
    except ValueError as exc:
        return _rechazo(familia, f'el punto de control no se puede leer: {exc}')
    if origen is None:
        # El corpus se construye siempre en la misma carpeta: si se reconstruyó con otros datos, su examen ya no es el
        # que acompañaba a lo que se entrenó. No es un rechazo del modelo: falta el dato con que medirlo.
        return {'falta': 'el corpus de conocimiento se reconstruyó después del paquete: su examen ya no es el del '
                         'entrenamiento'}
    runtime = publicar(servicios, familia, carpeta, checkpoint)
    salida = Path(carpeta).with_name(f'{Path(carpeta).name}.examen_conocimiento_{_sello()}.json')
    try:
        # El examen lo responde Ollama en la GPU: el turno de siempre (071:RF-8), como la evaluación de las órdenes.
        with servicios.turno_gpu('examen-conocimiento'):
            codigo = servicios.correr('corpus_conocimiento.py', 'examinar', '--dataset', str(corpus), '--salida',
                                      str(salida), '--modelo-ollama', runtime['modelo'])
    except (RuntimeError, OSError) as exc:
        raise Pendiente(f'sin el turno de la GPU para el examen: {exc}') from exc
    informe = _leer(salida)
    if informe is None or codigo not in (0, 1):
        raise Pendiente(f'el examen de la metodología terminó con el código {codigo} sin informe')
    if _instalado(servicios, runtime['modelo']) is None:
        raise Pendiente(f"{runtime['modelo']} dejó de estar en Ollama durante el examen")
    pasa = informe.get('aprobado') is True
    motivos = [] if pasa else [f"acierta la cita en {informe.get('acierto_cita', 0):.0%} de las preguntas, por debajo "
                               f"del {informe.get('umbral', 0):.0%}"]
    metricas = {'acierto_cita': informe['acierto_cita']} if isinstance(informe.get('acierto_cita'), (int, float)) else {}

    def al_promover(_candidato: str | None = None) -> str:     # 114:RF-139: el ciclo le pasa su candidato
        return poner_en_uso(familia, {'modelo': runtime['modelo'], 'digest': runtime.get('modelo_digest'),
                                      'uso': 'conocimiento', 'candidato': Path(carpeta).name, 'dataset_hash': huella,
                                      'examen': {'ruta': str(salida), 'sha256': _sha(salida), **metricas},
                                      'runtime': {'ruta': runtime['ruta'], 'sha256': _sha(Path(runtime['ruta']))}}
                            )['modelo']
    return {**_base(familia, runtime['modelo']), 'pasa': pasa, 'motivos': motivos, 'metricas': metricas,
            'reapertura': {'ok': True, 'modelo': runtime['modelo'], 'digest': runtime.get('modelo_digest')},
            'artefactos': [salida], 'al_promover': al_promover}


# ------------------------------------------------------------------ alumno generativo de órdenes (047, 113:RF-147)
def _evaluar_ordenes(servicios: Servicios, carpeta: Path, sellado: Path, modelo: str, parte: str,
                     seleccion: Path | None = None) -> dict[str, Any]:
    destino = Path(carpeta).with_name(f'{Path(carpeta).name}.ordenes_{parte}_{_sello()}')
    codigo = servicios.correr('llm_destilar.py', 'evaluar', '--dataset', str(sellado), '--destino', str(destino),
                              '--modelo', modelo, '--parte', parte,
                              *(['--seleccion', str(seleccion)] if seleccion is not None else []))
    resultado = _leer(destino / 'resultado.json')
    if codigo != 0 or resultado is None:
        error = (_leer(destino / 'error.json') or {}).get('error')
        raise Pendiente(f'la evaluación de {modelo} en {parte} no terminó (código {codigo}): {error or "sin informe"}')
    return {**resultado, 'ruta': str(destino / 'resultado.json')}


def _examinar_ordenes(carpeta: Path, preparado: Mapping[str, Any], servicios: Servicios) -> dict[str, Any]:
    from .corpus_contrato_llm import comprobar_origen_colab_v7
    from .corpus_redaccion import puerta_interprete
    from .lenguaje_en_uso import en_uso
    from .llm_destilacion import elegir_version_llm
    familia = 'asistente_ordenes_llm'
    sellado = sellado_de(familia, Path(str(preparado.get('origen') or '')))
    if sellado is None:
        raise Pendiente('el corpus v7 de órdenes sellado del paquete no está en este equipo')
    checkpoint = checkpoint_final(carpeta)
    if checkpoint is None:
        return _rechazo(familia, 'el candidato no trae su punto de control final completo')
    try:
        origen = comprobar_origen_colab_v7(sellado, checkpoint)
    except (ValueError, OSError) as exc:
        return _rechazo(familia, f'no salió de este corpus sellado: {exc}')
    meta = _leer(sellado / 'dataset_manifest.json') or {}
    runtime = publicar(servicios, familia, carpeta, checkpoint)
    modelo = runtime['modelo']
    # La referencia es el modelo al que reemplazaría: el alumno en uso, o el de Ollama del asistente si no hay ninguno.
    previo = en_uso(familia)
    referencia = None
    for nombre in ((previo or {}).get('modelo'), servicios.modelo_configurado()):
        if nombre and nombre != modelo:
            hallado = _instalado(servicios, nombre)
            if hallado is not None and (nombre != (previo or {}).get('modelo') or
                                        hallado.get('digest') == previo.get('digest')):
                referencia = nombre
                break
    candidato_sel = _evaluar_ordenes(servicios, carpeta, sellado, modelo, 'seleccion')
    informes = [candidato_sel]
    if referencia is not None:
        informes.append(_evaluar_ordenes(servicios, carpeta, sellado, referencia, 'seleccion'))
    try:
        eleccion = elegir_version_llm(informes, manifiesto=meta)
    except ValueError as exc:
        return _rechazo(familia, f'la selección no se pudo decidir: {exc}', metodo=modelo)
    if eleccion['modelo'] != modelo:
        return {**_base(familia, modelo), 'pasa': False, 'reapertura': {'ok': True},
                'motivos': [f'en la selección no supera a {referencia}, el modelo que reemplazaría']}
    ruta_eleccion = Path(carpeta).with_name(f'{Path(carpeta).name}.ordenes_eleccion_{_sello()}') / 'seleccion.json'
    ruta_eleccion.parent.mkdir(parents=True)
    from ...dominio.util import publicar_duradero
    publicar_duradero(ruta_eleccion, json.dumps(eleccion, ensure_ascii=False, indent=2))
    prueba = _evaluar_ordenes(servicios, carpeta, sellado, modelo, 'prueba', seleccion=ruta_eleccion)
    medida = {k: (prueba.get('metricas') or {}).get(k) for k in ('acierto_tarea', 'f1_datos')}
    metricas = {k: v for k, v in medida.items() if isinstance(v, (int, float))}
    motivos = []
    anterior = (previo or {}).get('prueba')
    if isinstance(anterior, Mapping):
        # La prueba sellada del alumno en uso, guardada al ponerlo en uso: el nuevo no puede bajarla (072:RF-56).
        veredicto = puerta_interprete(prueba, anterior)
        if not veredicto['activable_como_interprete']:
            motivos.append(f"en la prueba sellada: {veredicto['motivo']}")
    if len(metricas) != 2:
        motivos.append('la prueba sellada no dio acierto de tarea y F1 de datos')

    def al_promover(_candidato: str | None = None) -> str:     # 114:RF-139: el ciclo le pasa su candidato
        return poner_en_uso(familia, {
            'modelo': modelo, 'digest': runtime.get('modelo_digest'), 'uso': 'ordenes', 'candidato': Path(carpeta).name,
            'perfil_prompt': prueba.get('perfil_prompt'), 'dataset_hash': prueba.get('dataset_hash'),
            'prompt_hash': prueba.get('prompt_hash'), 'entrenado_con': origen.get('entrenado_con'),
            'prueba': {'particion': 'prueba', 'modelo': modelo, 'dataset_hash': prueba.get('dataset_hash'),
                       'prompt_hash': prueba.get('prompt_hash'), 'metricas': metricas,
                       'ruta': prueba['ruta'], 'sha256': _sha(Path(prueba['ruta']))},
            'runtime': {'ruta': runtime['ruta'], 'sha256': _sha(Path(runtime['ruta']))}})['modelo']
    return {**_base(familia, modelo), 'pasa': not motivos, 'motivos': motivos, 'metricas': metricas,
            'reapertura': {'ok': True, 'modelo': modelo, 'digest': runtime.get('modelo_digest')},
            'artefactos': [Path(prueba['ruta']), ruta_eleccion], 'al_promover': al_promover}


_EXAMENES: dict[str, Callable[[Path, Mapping[str, Any], Servicios], dict[str, Any]]] = {
    'asistente_redaccion': _examinar_redaccion, 'asistente_conocimiento': _examinar_conocimiento,
    'asistente_ordenes_llm': _examinar_ordenes}
FAMILIAS = tuple(_EXAMENES)


def examinar(familia: str, carpeta: Path | str, _manifiesto: Mapping[str, Any], preparado: Mapping[str, Any], *,
             servicios: Servicios | None = None) -> dict[str, Any]:
    """113:RF-157, RF-158: la puerta local de un candidato de lenguaje, con la forma de los examinadores de
    ``puerta_local_de_traido``: ``pasa``/``motivos``/``metricas``/``reapertura``/``al_promover``, ``falta`` (bloqueado
    por datos) o ``reintentar`` (pendiente, sin registro)."""
    try:
        return _EXAMENES[familia](Path(carpeta), preparado, servicios or Servicios())
    except Pendiente as exc:
        return {'reintentar': str(exc)}

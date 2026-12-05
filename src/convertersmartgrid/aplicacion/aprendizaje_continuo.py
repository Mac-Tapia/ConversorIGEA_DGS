"""050 — Ciclo común de aprendizaje: instantánea, vistas por familia, ciclo único y conjunto publicado.

Cada familia (LLM, GRU, PINN, evolutivos, recuperador) ya se entrenaba y registraba por su cuenta
(043, 044, 045). Entrenarlas por separado no acreditaba que cooperaran: cada una leía el búfer o el
dataset tal como estuviera en el momento de arrancar, y la web daba por «reentrenado» el último
modelo individual. Este módulo no entrena: fija lo que todas consumen, decide si toca un ciclo,
lo ejecuta con el ``TrainingCoordinator`` existente y publica un conjunto compatible desde el
``RegistroModelo`` común, con su vuelta atrás.
"""
from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import time
import uuid
from typing import Any

from ..dominio.contratos_aprendizaje import (
    ESQUEMA_INSTANTANEA,
    ESQUEMA_INSTANTANEA_MULTIPROYECTO,
    ESQUEMA_CICLO,
    ESQUEMA_CONJUNTO_V1,
    ESQUEMA_CONJUNTO,
    ESQUEMA_CONTEXTO_CICLO,
    ESQUEMA_CONTEXTO_DOCUMENTAL,
    ESQUEMA_CONTEXTO_MIXTO,
    ESQUEMA_INSTANTANEA_MIXTA,
    ESQUEMA_PROCEDENCIA,
    ESQUEMA_PLAN,
    CAMPOS_MATRIZ_PLAN,
    ESTADOS_MATRIZ,
    FUENTES_POR_FAMILIA,
    puertas_de_familia,
    ORIGENES,
    ETIQUETAS_FISICAS,
    ETIQUETAS,
    FAMILIAS_FISICAS,
    FASES,
    APORTES,
    HEX_SHA256 as _HEX,
    CicloBloqueado,
    Muestra,
    contenido_canonico as _canonico,
    huella as _huella,
    crear_observacion_id,
    ruta_de,
    muestra_de_registro
)
from .conjuntos_aprendizaje import (
    leer_objeto_json as _leer,
    leer_puntero as _puntero,
    conjunto_por_id as _conjunto_por_id,
    conjunto_activo,
    detalle_de_familia as _detalle_de_familia,
    version_del_conjunto,
    miembro_del_conjunto,
    registro_comun as _registro_comun,
    miembro_en_uso,
    exigir_sin_conjunto
)

from .experimentos import ContextoExperimento, clave_contexto
from .model_registry import EstadoModelo, RegistroModelo
from ..dominio.runtime_paths import staging_publicacion
from .training_coordinator import ORDEN_MODELOS, TrainingCoordinator, TrainingStage, abrir_guardia_exclusiva, pid_vivo
from ..puertos.puertos_muestras import ProductoresMuestras


#: 050:RF-4: los once campos obligatorios del plan del ciclo.
CAMPOS_PLAN = frozenset({'schema', 'workspace_id', 'raiz', 'contexto', 'fuentes', 'familias',
                         'politica_hash', 'tiempo_s', 'memoria_gib', 'usa_gpu', 'parametros'})
#: 050:RF-4: los parámetros que el ciclo admite del plan.
PARAMETROS_PLAN = frozenset({'semillas', 'zona_horaria', 'cadencia_min', 'horizontes', 'embedding_model'})

#: 050:RF-40: el presupuesto del plan que prepara la vigilancia cuando el operador no declaró ninguno. Cuatro horas
#: caben en una noche de trabajo sin el operador y el coordinador cede igual en cuanto él encola algo (RF-4); 6 GiB
#: dejan unos 10 GiB del equipo de 16 GiB a la web, DIgSILENT y el sistema (el 19-11 la suite y dos colas a la vez
#: acabaron en rc=137 por memoria). La GPU se usa porque la PINN y la GRU solo entrenan en CUDA (045, 046).
PRESUPUESTO_AUTOMATICO = {'tiempo_s': 14400, 'memoria_gib': 6.0, 'usa_gpu': True}
#: 050:RF-55: código de salida de ``tools/aprendizaje_continuo.py plan`` cuando el ciclo corrió sus etapas y no promovió
#: nada (candidato rechazado, familia bloqueada por datos): evaluó sus datos y no se repite con ellos.
CICLO_EVALUADO = 3
#: 050:RF-44: la marca, junto al plan, de que ese plan lo preparó el sistema y puede rehacerlo; sin ella es del operador.
MARCA_PLAN_AUTOMATICO = 'plan.automatico.json'


def cargar_plan_ciclo(ruta: Path | str) -> dict[str, Any]:
    """050:RF-4/8: un plan declarativo explícito; ningún presupuesto ni comando implícitos.

    050:RF-32/34: admite además ``datasets``, ``puertas`` y ``matriz`` (los tres juntos y con su forma); las
    huellas y la existencia de las fuentes las comprueba ``validar_plan_ciclo``, que lee los datos.
    """
    ruta = Path(ruta).resolve()
    contenido = ruta.read_bytes()
    plan = json.loads(contenido)
    campos = set(CAMPOS_PLAN)
    if isinstance(plan, dict) and set(plan) & set(CAMPOS_MATRIZ_PLAN):
        campos |= set(CAMPOS_MATRIZ_PLAN)
    if not isinstance(plan, dict) or set(plan) != campos or plan.get('schema') != ESQUEMA_PLAN:
        raise CicloBloqueado('campos del plan ausentes, desconocidos o esquema inválido')
    if set(CAMPOS_MATRIZ_PLAN) <= set(plan):
        forma = _motivos_forma_matriz(plan)
        if forma:
            raise CicloBloqueado('matriz del plan inválida: ' + '; '.join(forma))
    if any(not isinstance(plan[k], str) or not plan[k].strip()
           for k in ('workspace_id', 'raiz', 'contexto')):
        raise CicloBloqueado('plan sin espacio, raíz o contexto explícitos')
    familias = plan['familias']
    if (not isinstance(familias, list) or not familias or any(not isinstance(f, str) for f in familias)
            or len(set(familias)) != len(familias) or set(familias) - set(ORDEN_MODELOS)):
        raise CicloBloqueado('familias del plan inválidas')
    if not isinstance(plan['politica_hash'], str) or not _HEX.fullmatch(plan['politica_hash']):
        raise CicloBloqueado('política del plan sin SHA-256')
    if (type(plan['usa_gpu']) is not bool or type(plan['tiempo_s']) not in (int, float)
            or type(plan['memoria_gib']) not in (int, float)):
        raise CicloBloqueado('presupuesto del plan inválido')
    Presupuesto(plan['tiempo_s'], plan['memoria_gib'], plan['usa_gpu'])
    fuentes = plan['fuentes']
    if not isinstance(fuentes, dict) or not fuentes or any(
            not isinstance(k, str) or not re.fullmatch(r'[a-z][a-z0-9_]*', k)
            or not isinstance(v, str) or not v.strip() for k, v in fuentes.items()):
        raise CicloBloqueado('fuentes del plan inválidas')
    parametros = plan['parametros']
    if (not isinstance(parametros, dict) or set(parametros) - PARAMETROS_PLAN
            or any(not isinstance(v, (str, int)) or isinstance(v, bool) for v in parametros.values())):
        raise CicloBloqueado('parámetros del plan inválidos')
    def absoluta(texto):
        return str((ruta.parent / texto).resolve())
    return {**plan, 'raiz': absoluta(plan['raiz']),
            'contexto': plan['contexto'] if _HEX.fullmatch(plan['contexto']) else absoluta(plan['contexto']),
            'fuentes': {k: absoluta(v) for k, v in fuentes.items()},
            'plan_hash': hashlib.sha256(contenido).hexdigest()}


def huella_fuente(ruta: Path | str) -> dict[str, Any]:
    """050:RF-32: la huella de una fuente del plan: la de sus ficheros por ruta relativa, como la instantánea."""
    archivos = huellas_de(ruta)
    return {'huella': _huella(archivos), 'ficheros': len(archivos)}


def _motivos_forma_matriz(plan: Mapping[str, Any]) -> list[str]:
    """050:RF-32/34: la forma de ``datasets``, ``puertas`` y ``matriz``, sin leer ningún dato."""
    motivos = []
    datasets, puertas, matriz = plan.get('datasets'), plan.get('puertas'), plan.get('matriz')
    if not isinstance(datasets, dict) or any(
            not isinstance(v, dict) or not isinstance(v.get('huella'), str) or not _HEX.fullmatch(v['huella'])
            for v in datasets.values()):
        motivos.append('cada dataset del plan lleva su huella SHA-256')
    if not isinstance(puertas, dict) or any(
            f not in ORDEN_MODELOS or not isinstance(v, list) or any(not isinstance(x, str) for x in v)
            for f, v in puertas.items()):
        motivos.append('las puertas van por familia conocida, como lista de nombres')
    if not isinstance(matriz, dict) or any(
            f not in ORDEN_MODELOS or not isinstance(v, dict) or v.get('estado') not in ESTADOS_MATRIZ
            or not isinstance(v.get('motivos'), list) for f, v in matriz.items()):
        motivos.append(f'la matriz va por familia conocida, con estado ({", ".join(ESTADOS_MATRIZ)}) y motivos')
    return motivos


def validar_plan_ciclo(plan: Mapping[str, Any], *, base: Path | str | None = None,
                       comprobar_huellas: bool = True) -> list[str]:
    """050:RF-33: todo lo que le falta al plan para preparar el ciclo, en palabras del operador.

    Devuelve la lista entera (vacía si el plan está completo), no el primer fallo: el operador corrige de una
    vez. Las rutas relativas se leen desde ``base`` (la carpeta del plan). Con ``comprobar_huellas`` se
    recalcula la huella de cada dataset: un dataset que cambió después de preparar el plan no entra.
    """
    if not isinstance(plan, Mapping):
        return ['El plan no es un objeto JSON.']
    base = Path(base) if base is not None else Path.cwd()

    def ruta(texto: Any) -> Path:
        return Path(texto) if Path(texto).is_absolute() else base / str(texto)

    faltan = []
    if plan.get('schema') != ESQUEMA_PLAN:
        faltan.append(f'El plan no declara el esquema {ESQUEMA_PLAN}.')
    ausentes = sorted((CAMPOS_PLAN | set(CAMPOS_MATRIZ_PLAN)) - set(plan))
    if ausentes:
        faltan.append(f'Faltan en el plan los campos: {", ".join(ausentes)}.')
    ajenos = sorted(set(plan) - CAMPOS_PLAN - set(CAMPOS_MATRIZ_PLAN) - {'plan_hash'})
    if ajenos:
        faltan.append(f'El plan trae campos que el ciclo no admite: {", ".join(ajenos)}; '
                      'un plan es declarativo y no lleva órdenes.')
    if not str(plan.get('workspace_id') or '').strip():
        faltan.append('Falta el espacio de trabajo del ciclo (--workspace-id): no se deduce de los datos.')
    if not str(plan.get('raiz') or '').strip():
        faltan.append('Falta la carpeta de aprendizaje donde el ciclo deja instantáneas y ciclos (--raiz).')
    contexto = plan.get('contexto')
    if not isinstance(contexto, str) or not contexto.strip():
        faltan.append('Falta el contexto del ciclo: ninguna fuente aportó identidad 043 ni documental.')
    elif not _HEX.fullmatch(contexto) and not ruta(contexto).is_file():
        faltan.append(f'El fichero de contexto del ciclo no existe: {ruta(contexto)}.')
    if not isinstance(plan.get('politica_hash'), str) or not _HEX.fullmatch(plan['politica_hash']):
        faltan.append('Falta la huella SHA-256 de la política de evaluación 044.')
    for campo, opcion, que in (('tiempo_s', '--tiempo-s', 'el tiempo máximo del ciclo en segundos'),
                               ('memoria_gib', '--memoria-gib', 'la memoria máxima del ciclo en GiB')):
        valor = plan.get(campo)
        if type(valor) not in (int, float) or not math.isfinite(valor) or valor <= 0:
            faltan.append(f'Falta {que} ({opcion}): el presupuesto lo declara el operador.')
    if type(plan.get('usa_gpu')) is not bool:
        faltan.append('Falta declarar si el ciclo usa la GPU (usa_gpu).')
    parametros = plan.get('parametros')
    if not isinstance(parametros, Mapping) or set(parametros) - PARAMETROS_PLAN:
        faltan.append(f'Los parámetros del plan solo admiten: {", ".join(sorted(PARAMETROS_PLAN))}.')
    familias = plan.get('familias')
    if not isinstance(familias, list) or not familias:
        faltan.append('El plan no pide ninguna familia de modelo (--familias).')
        familias = []
    desconocidas = sorted({str(f) for f in familias} - set(ORDEN_MODELOS))
    if desconocidas:
        faltan.append(f'Familias desconocidas: {", ".join(desconocidas)}; las del ciclo son {", ".join(ORDEN_MODELOS)}.')
    if len(set(map(str, familias))) != len(familias):
        faltan.append('El plan repite una familia.')
    familias = [f for f in dict.fromkeys(map(str, familias)) if f in ORDEN_MODELOS]
    fuentes = plan.get('fuentes') if isinstance(plan.get('fuentes'), Mapping) else {}
    if not fuentes:
        faltan.append('El plan no declara ninguna fuente de datos.')
    for nombre, valor in sorted(fuentes.items()):
        if not isinstance(valor, str) or not valor.strip() or not ruta(valor).exists():
            faltan.append(f'La fuente {nombre} no existe: {valor}.')
    datasets = plan.get('datasets') if isinstance(plan.get('datasets'), Mapping) else {}
    puertas = plan.get('puertas') if isinstance(plan.get('puertas'), Mapping) else {}
    matriz = plan.get('matriz') if isinstance(plan.get('matriz'), Mapping) else {}
    if set(CAMPOS_MATRIZ_PLAN) <= set(plan):
        faltan += [f'Forma del plan: {m}.' for m in _motivos_forma_matriz(plan)]
    for familia in familias:
        fila = matriz.get(familia)
        if not isinstance(fila, Mapping):
            faltan.append(f'{familia}: no está en la matriz del plan.')
        elif fila.get('estado') != 'listo_para_preflight':
            # La matriz ya dice qué fuente falta y por qué: no se repite fuente a fuente.
            motivos = '; '.join(map(str, fila.get('motivos') or ())) or 'sin motivo escrito'
            faltan.append(f'{familia}: bloqueada por datos ({motivos}); resuélvalo o quítela de --familias.')
            continue
        for nombre in FUENTES_POR_FAMILIA[familia]:
            if nombre not in fuentes:
                faltan.append(f'{familia}: le falta la fuente {nombre}; declárela o quite la familia de --familias.')
            elif nombre not in datasets:
                faltan.append(f'{familia}: la fuente {nombre} no trae su huella en datasets.')
        propias = puertas.get(familia)
        quitadas = [p for p in puertas_de_familia(familia) if not isinstance(propias, list) or p not in propias]
        if quitadas:
            faltan.append(f'{familia}: le faltan las puertas {", ".join(quitadas)}; ninguna se quita desde el plan.')
    if comprobar_huellas:
        for nombre, dato in sorted(datasets.items()):
            valor = fuentes.get(nombre)
            if not isinstance(dato, Mapping) or not isinstance(valor, str) or not ruta(valor).exists():
                continue
            try:
                ahora = huella_fuente(ruta(valor))['huella']
            except (OSError, CicloBloqueado) as exc:
                faltan.append(f'La fuente {nombre} no se puede leer entera: {exc}.')
                continue
            if ahora != dato.get('huella'):
                faltan.append(f'El dataset {nombre} cambió desde que se preparó el plan (huella del plan '
                              f'{str(dato.get("huella"))[:12]}…, ahora {ahora[:12]}…): prepare el plan de nuevo.')
    return faltan


def huella_parametros_ciclo(parametros: Mapping[str, Any]) -> str:
    """050:RF-1/11: la misma huella en `congelar` y en `ciclo`, para que compartan una sola copia."""
    return hashlib.sha256(json.dumps(parametros, sort_keys=True, separators=(',', ':')).encode('utf-8')).hexdigest()


def _sha(ruta: Path) -> str:
    with ruta.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def _ahora() -> str:
    return datetime.now(timezone.utc).isoformat()


def _escribir(ruta: Path, payload: Mapping[str, Any]) -> None:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    with staging_publicacion(ruta) as tmp:
        tmp.write_bytes(_canonico(payload))
        os.replace(tmp, ruta)


# --------------------------------------------------------------------------- T1: instantánea

def _ficheros(ruta: Path) -> list[tuple[str, Path]]:
    """Ficheros de una fuente con su ruta relativa; un enlace podría apuntar fuera y cambiar solo."""
    if ruta.is_symlink():
        raise CicloBloqueado(f'{ruta.name}: es un enlace; se copia el dato, no un puntero')
    if ruta.is_file():
        return [(ruta.name, ruta)]
    salida = []
    for p in sorted(ruta.rglob('*')):
        if p.is_symlink():
            raise CicloBloqueado(f'{p.name}: enlace dentro de la fuente')
        if p.is_file():
            salida.append((p.relative_to(ruta).as_posix(), p))
    return salida


def huellas_de(ruta: Path | str) -> dict[str, str]:
    return {rel: _sha(p) for rel, p in _ficheros(Path(ruta))}


def validar_vista_twin(ruta: Path | str) -> None:
    """050:RF-1/8: el ciclo forzado consume objetos; una raíz viva no es una vista de datos."""
    ruta = Path(ruta)
    if (not ruta.is_dir() or {p.name for p in ruta.iterdir()} != {'objetos'}
            or not (ruta / 'objetos').is_dir()):
        raise CicloBloqueado('twin: declare una vista con solo objetos/; no se copian ni se omiten '
            'silenciosamente modelos, registros, SQLite/WAL u otros archivos de una raíz viva')
    archivos = _ficheros(ruta / 'objetos')
    if not archivos or any(p.suffix.lower() != '.json' for _, p in archivos):
        raise CicloBloqueado('twin: la vista objetos/ exige episodios JSON; sin pesos ni otros binarios')


def crear_contexto_documental(corpus: Mapping[str, str]) -> dict[str, Any]:
    """050:RF-1/3: identidad del corpus; no declara proyecto ni verdad eléctrica."""
    if not isinstance(corpus, Mapping) or not corpus:
        raise CicloBloqueado('contexto documental sin corpus')
    for nombre, sha in corpus.items():
        if not isinstance(nombre, str) or not nombre.strip() or nombre != nombre.strip():
            raise CicloBloqueado('identidad documental vacía o ambigua')
        if not isinstance(sha, str) or not _HEX.fullmatch(sha):
            raise CicloBloqueado(f'{nombre}: huella documental inválida')
    cuerpo = {'schema': ESQUEMA_CONTEXTO_DOCUMENTAL, 'corpus': dict(sorted(corpus.items()))}
    return {**cuerpo, 'contexto_hash': _huella(cuerpo)}


def crear_contexto_ciclo(proyectos: Mapping[str, str], *, documentos: Mapping[str, str] | None = None) -> dict[str, Any]:
    """050:RF-1: contexto agregado sin sustituir las identidades 043 individuales."""
    if not isinstance(proyectos, Mapping) or (not proyectos and not documentos):
        raise CicloBloqueado('contexto de ciclo sin proyectos')
    for proyecto, huella in proyectos.items():
        if not isinstance(proyecto, str) or not proyecto.strip() or proyecto != proyecto.strip():
            raise CicloBloqueado('identidad de proyecto vacía o ambigua en el contexto')
        if not isinstance(huella, str) or not _HEX.fullmatch(huella):
            raise CicloBloqueado(f'{proyecto}: contexto 043 sin SHA-256')
    cuerpo = {'schema': ESQUEMA_CONTEXTO_CICLO, 'proyectos': dict(sorted(proyectos.items()))}
    if documentos is not None:
        crear_contexto_documental(documentos)  # Valida nombres y SHA sin atribuir significado físico.
        cuerpo.update(schema=ESQUEMA_CONTEXTO_MIXTO, documentos=dict(sorted(documentos.items())))
    return {**cuerpo, 'contexto_hash': _huella(cuerpo)}


def _contexto_hash(contexto: ContextoExperimento | Mapping[str, Any] | str) -> str:
    if isinstance(contexto, ContextoExperimento):
        return clave_contexto(contexto)
    if isinstance(contexto, Mapping):
        if contexto.get('schema') == ESQUEMA_CONTEXTO_DOCUMENTAL:
            reconstruido = crear_contexto_documental(contexto.get('corpus'))
        else:
            reconstruido = crear_contexto_ciclo(contexto.get('proyectos'), documentos=contexto.get('documentos'))
        if (contexto.get('schema') != reconstruido['schema']
                or reconstruido['contexto_hash'] != contexto.get('contexto_hash')):
            raise CicloBloqueado('manifiesto del contexto documental o de ciclo modificado')
        return reconstruido['contexto_hash']
    if not isinstance(contexto, str) or not _HEX.fullmatch(contexto):
        raise CicloBloqueado('contexto 043 ausente o sin huella SHA-256')
    return contexto


def registrar_bloqueo(raiz: Path | str, etapa: str, motivos: Sequence[str], *, solo_si_cambia: bool = False,
                      **extra: Any) -> dict | None:
    """050:RF-8: el bloqueo queda escrito; nada anuncia un entrenamiento que no ocurrió.

    050:RF-43: con ``solo_si_cambia`` (la vigilancia, que pregunta cada minuto) se escribe solo si los motivos de esa
    etapa no son los últimos anotados, y devuelve ``None`` si no escribió. El 27-11 ``bloqueos.jsonl`` pesaba 2,6 MB
    de la misma línea, una por minuto; lo que dispara la vuelta (``disparadores``) no cuenta como motivo nuevo.
    """
    raiz = Path(raiz)
    raiz.mkdir(parents=True, exist_ok=True)
    vigentes = raiz / 'bloqueos_vigentes.json'
    firma = _huella({'etapa': etapa, 'motivos': list(map(str, motivos))})
    anteriores: dict[str, Any] = {}
    if solo_si_cambia:
        try:
            anteriores = json.loads(vigentes.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            anteriores = {}
        if not isinstance(anteriores, dict):
            anteriores = {}
        if anteriores.get(etapa) == firma:
            return None
    fila = {'fecha': _ahora(), 'etapa': etapa, 'estado': 'bloqueado', 'motivos': list(motivos), **extra}
    with (raiz / 'bloqueos.jsonl').open('a', encoding='utf-8') as f:
        f.write(json.dumps(fila, ensure_ascii=False, sort_keys=True, default=str) + '\n')
    if solo_si_cambia:
        _escribir(vigentes, {**anteriores, etapa: firma})
    return fila


def olvidar_bloqueo(raiz: Path | str, etapa: str) -> None:
    """050:RF-43: lo resuelto deja de ser el último motivo; si vuelve a pasar, se anota otra vez."""
    vigentes = Path(raiz) / 'bloqueos_vigentes.json'
    try:
        anteriores = json.loads(vigentes.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return
    if isinstance(anteriores, dict) and etapa in anteriores:
        anteriores.pop(etapa)
        _escribir(vigentes, anteriores)


def espacio_mas_reciente(raiz_web: Path | str, excluir: Iterable[str] = ()) -> str | None:
    """050:RF-37: el espacio guardado más recientemente (``workspace.json`` es lo que la web escribe al trabajar).

    Solo cuando la sesión no tiene ninguna corrida: la web prefiere el espacio de su último trabajo. 050:RF-49: nunca
    uno de ``excluir``, los de la aceptación de la versión, que trabajan en DIgSILENT con sus propios proyectos.
    """
    raiz_web = Path(raiz_web)
    if not raiz_web.is_dir():
        return None
    excluir = set(excluir)
    candidatos = []
    for carpeta in raiz_web.iterdir():
        ws = carpeta / 'workspace.json'
        if carpeta.is_dir() and not carpeta.name.startswith('_') and carpeta.name not in excluir and ws.is_file():
            candidatos.append((ws.stat().st_mtime_ns, carpeta.name))
    return max(candidatos)[1] if candidatos else None


def plan_automatico(ruta_plan: Path | str) -> bool:
    """050:RF-44: si el plan de esa ruta lo preparó el sistema: su marca lleva la huella de esos mismos bytes."""
    ruta_plan = Path(ruta_plan)
    try:
        marca = json.loads((ruta_plan.parent / MARCA_PLAN_AUTOMATICO).read_text(encoding='utf-8'))
        return isinstance(marca, dict) and marca.get('plan_sha256') == _sha(ruta_plan)
    except (OSError, ValueError):
        return False


def marcar_plan_automatico(ruta_plan: Path | str, **datos: Any) -> dict:
    """050:RF-44: la marca del plan preparado solo, con lo que se eligió y lo que se omitió."""
    ruta_plan = Path(ruta_plan)
    marca = {'schema': 'convertersmartgrid-learning-plan-auto-v1', 'plan_sha256': _sha(ruta_plan),
             'preparado_en': _ahora(), **datos}
    _escribir(ruta_plan.parent / MARCA_PLAN_AUTOMATICO, marca)
    return marca


def separar_preflight(preparado: Mapping[str, Any]) -> tuple[list[str], dict[str, list[str]]]:
    """050:RF-42: las familias que el preflight dejó preparadas y, aparte, las bloqueadas con sus motivos."""
    por_familia = preparado.get('por_familia') or {}
    listas = [f for f, r in por_familia.items() if (r or {}).get('estado') == 'preparado']
    omitidas = {f: list((r or {}).get('motivos') or ['bloqueada en el preflight'])
                for f, r in por_familia.items() if (r or {}).get('estado') != 'preparado'}
    return listas, omitidas


def congelar_instantanea(fuentes: Mapping[str, Path | str | None], raiz: Path | str, *,
                         contexto: ContextoExperimento | Mapping[str, Any] | str, versiones: Mapping[str, str],
                         obligatorias: Iterable[str] | None = None) -> dict[str, Any]:
    """050:RF-1, RF-2, RF-8: copia verificada de todo lo que el ciclo consume, antes de preparar nada.

    Se copian los datos, no punteros: el búfer del gemelo sigue recibiendo episodios mientras otra
    familia entrena, y una PINN y una GRU que leen el búfer «vivo» aprenden de redes distintas.
    La identidad es la huella del contenido: congelar dos veces lo mismo da la misma instantánea.
    """
    raiz = Path(raiz)
    obligatorias = set(fuentes if obligatorias is None else obligatorias)
    motivos = []
    try:
        ctx = _contexto_hash(contexto)
    except CicloBloqueado as exc:
        ctx, motivos = None, [str(exc)]
    if not versiones or any(not isinstance(k, str) or not isinstance(v, str) or not v.strip()
                            for k, v in versiones.items()):
        motivos.append('versiones de código y modelos sin declarar')
    for nombre in sorted(obligatorias):
        ruta = fuentes.get(nombre)
        if ruta is None or not Path(ruta).exists():
            motivos.append(f'{nombre}: fuente obligatoria ausente')
    antes: dict[str, dict[str, str]] = {}
    if not motivos:
        for nombre, ruta in sorted(fuentes.items()):
            if ruta is None:
                continue
            try:
                if nombre == 'twin':
                    validar_vista_twin(ruta)
                antes[nombre] = huellas_de(ruta)
            except CicloBloqueado as exc:
                motivos.append(str(exc))
                continue
            if not antes[nombre] and nombre in obligatorias:
                motivos.append(f'{nombre}: fuente obligatoria vacía')
    if not motivos and isinstance(contexto, Mapping) and contexto.get('schema') == ESQUEMA_CONTEXTO_DOCUMENTAL:
        custodiadas = {h for archivos in antes.values() for h in archivos.values()}
        if set(contexto['corpus'].values()) - custodiadas:
            motivos.append('contexto documental sin custodia de todos los digests del corpus declarado')
    if motivos:
        registrar_bloqueo(raiz, 'instantanea', motivos)
        raise CicloBloqueado('; '.join(motivos))
    esquema = ESQUEMA_INSTANTANEA_MULTIPROYECTO if isinstance(contexto, Mapping) else ESQUEMA_INSTANTANEA
    if isinstance(contexto, Mapping) and contexto['schema'] != ESQUEMA_CONTEXTO_CICLO:
        esquema = ESQUEMA_INSTANTANEA_MIXTA
    identidad = _huella({'schema': esquema, 'contexto_hash': ctx,
                         'versiones': dict(versiones), 'archivos': antes})
    final = raiz / 'instantaneas' / identidad
    if final.is_dir():
        return verificar_instantanea(final)
    manifiesto = {'schema': esquema, 'snapshot_id': identidad, 'contexto_hash': ctx,
                  'versiones': dict(versiones), 'archivos': antes, 'creada': _ahora(),
                  'origenes': {n: str(Path(r).resolve()) for n, r in fuentes.items() if r is not None},
                  'tipos': {n: 'fichero' if Path(r).is_file() else 'carpeta'
                            for n, r in fuentes.items() if r is not None}}
    if isinstance(contexto, Mapping):
        manifiesto['contextos'] = dict(contexto.get('proyectos', {}))
        if contexto['schema'] == ESQUEMA_CONTEXTO_DOCUMENTAL:
            manifiesto['contexto_documental'] = dict(contexto)
            manifiesto['contextos_documentales'] = {'documental': ctx}
        elif contexto['schema'] == ESQUEMA_CONTEXTO_MIXTO:
            manifiesto['contextos_documentales'] = dict(contexto['documentos'])
    final.parent.mkdir(parents=True, exist_ok=True)
    with staging_publicacion(final) as tmp:
        tmp.mkdir()
        for nombre, ruta in sorted(fuentes.items()):
            if ruta is None:
                continue
            for rel, origen in _ficheros(Path(ruta)):
                destino = tmp / 'datos' / nombre / rel
                destino.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(origen, destino)
        copias = {n: huellas_de(tmp / 'datos' / n) for n in antes}
        despues = {n: huellas_de(fuentes[n]) for n in antes}
        cambiadas = sorted(n for n in antes if despues[n] != antes[n])
        if cambiadas:
            # Un episodio nuevo llegó a mitad de la copia: se repite en el siguiente ciclo, no se mezcla.
            registrar_bloqueo(raiz, 'instantanea', [f'{n}: la fuente cambió durante la copia' for n in cambiadas])
            raise CicloBloqueado(f'fuentes cambiadas durante la copia: {cambiadas}')
        if copias != antes:
            registrar_bloqueo(raiz, 'instantanea', ['la copia no coincide con su fuente'])
            raise CicloBloqueado('la copia no coincide con su fuente')
        (tmp / 'manifiesto.json').write_bytes(_canonico(manifiesto))
        os.replace(tmp, final)
    return verificar_instantanea(final)


def verificar_instantanea(carpeta: Path | str) -> dict[str, Any]:
    """Relee la instantánea; una copia tocada después no pasa por la congelada."""
    carpeta = Path(carpeta)
    manifiesto = _leer(carpeta / 'manifiesto.json')
    esquema = manifiesto.get('schema')
    if esquema not in (ESQUEMA_INSTANTANEA, ESQUEMA_INSTANTANEA_MULTIPROYECTO, ESQUEMA_INSTANTANEA_MIXTA):
        raise CicloBloqueado('instantánea de otro esquema')
    if esquema in (ESQUEMA_INSTANTANEA_MULTIPROYECTO, ESQUEMA_INSTANTANEA_MIXTA) and 'contextos' not in manifiesto:
        raise CicloBloqueado('instantánea de varios proyectos sin mapa de contextos')
    if esquema == ESQUEMA_INSTANTANEA_MIXTA:
        if 'contextos_documentales' not in manifiesto:
            raise CicloBloqueado('instantánea sin contextos documentales')
        if 'contexto_documental' in manifiesto:
            doc = manifiesto['contexto_documental']
            if (_contexto_hash(doc) != manifiesto.get('contexto_hash')
                    or manifiesto['contextos'] or manifiesto['contextos_documentales'] != {'documental': doc['contexto_hash']}):
                raise CicloBloqueado('contexto documental de la instantánea modificado')
            custodiadas = {h for archivos in manifiesto['archivos'].values() for h in archivos.values()}
            if set(doc['corpus'].values()) - custodiadas:
                raise CicloBloqueado('contexto documental sin custodia de todos los digests del corpus declarado')
        elif crear_contexto_ciclo(manifiesto['contextos'], documentos=manifiesto['contextos_documentales'])['contexto_hash'] != manifiesto.get('contexto_hash'):
            raise CicloBloqueado('contexto documental/físico de la instantánea modificado')
    elif 'contextos' in manifiesto:
        agregado = crear_contexto_ciclo(manifiesto['contextos'])
        if agregado['contexto_hash'] != manifiesto.get('contexto_hash'):
            raise CicloBloqueado('mapa de contextos de la instantánea modificado')
    esperado = _huella({'schema': esquema, 'contexto_hash': manifiesto.get('contexto_hash'),
                        'versiones': manifiesto.get('versiones'), 'archivos': manifiesto.get('archivos')})
    if esperado != manifiesto.get('snapshot_id') or carpeta.name != esperado:
        raise CicloBloqueado('manifiesto de instantánea modificado')
    for nombre, huellas in manifiesto['archivos'].items():
        if huellas_de(carpeta / 'datos' / nombre) != huellas:
            raise CicloBloqueado(f'{nombre}: la copia congelada cambió')
    return {**manifiesto, 'ruta': str(carpeta), 'verificada': True}


# --------------------------------------------------------------------------- T2: vistas por familia


def referencia_pinn_ciclo(instantanea: Mapping[str, Any], *, registro: RegistroModelo | None = None) -> dict:
    """050:RF-6/7/8: una vista sin pesos no convierte un previo ausente en primer modelo."""
    registro = _registro_comun(registro)
    miembro = miembro_del_conjunto(registro.raiz.parent / 'aprendizaje', 'pinn', registro=registro)
    esperada = None
    if 'referencia_pinn' in instantanea.get('archivos', {}):
        esperada = _leer(ruta_de(instantanea, 'referencia_pinn'))
        if (set(esperada) != {'schema', 'candidate_id', 'conjunto_id'}
                or esperada['schema'] != 'convertersmartgrid-pinn-reference-v1'
                or any(v is not None and (not isinstance(v, str) or not _HEX.fullmatch(v))
                       for v in (esperada['candidate_id'], esperada['conjunto_id']))):
            raise CicloBloqueado('PINN: referencia declarada inválida')
    if miembro is None:
        if registro.activo('pinn') is not None:
            raise CicloBloqueado('PINN: modelo individual previo sin referencia conjunta compatible; no se ignora al usar la vista')
        if esperada and (esperada['candidate_id'] is not None or esperada['conjunto_id'] is not None):
            raise CicloBloqueado('PINN: referencia declarada ausente; no se degrada a primer modelo')
        return {'estado': 'sin_modelo_previo', 'candidate_id': None, 'conjunto_id': None,
                'retencion_acreditada': False}
    if esperada is None:
        raise CicloBloqueado('PINN: hay conjunto previo; falta sellar referencia_pinn en la captura')
    if any(esperada[k] != miembro[k] for k in ('candidate_id', 'conjunto_id')):
        raise CicloBloqueado('PINN: referencia declarada distinta del conjunto/modelo verificados')
    return {'estado': 'referencia_verificada', 'candidate_id': miembro['candidate_id'],
            'conjunto_id': miembro['conjunto_id'], 'retencion_acreditada': False}


def preparar_fuentes(instantanea: Mapping[str, Any], familias: Sequence[str], *,
                     parametros: Mapping[str, Any] | None = None,
                     destino: Path | str | None = None,
                     productores: ProductoresMuestras | None = None) -> dict[str, Any]:
    """050:RF-2/8: ejecuta productores reales antes de construir cualquier trabajador."""
    instantanea = verificar_instantanea(instantanea['ruta'])
    familias = tuple(familias)
    if not familias or len(set(familias)) != len(familias) or set(familias) - set(ORDEN_MODELOS):
        raise CicloBloqueado('familias vacías, duplicadas o desconocidas')
    if productores is None:
        raise CicloBloqueado('falta el puerto de productores; componga ProductoresReales en la entrada del ciclo')
    procedencia = _leer(ruta_de(instantanea, 'procedencia'))
    if (procedencia.get('schema') != ESQUEMA_PROCEDENCIA
            or not isinstance(procedencia.get('referencias'), dict)):
        raise CicloBloqueado('manifiesto de procedencia inválido')
    referencias = procedencia['referencias']
    muestras, referencia_pinn = [], None
    if 'evolutivos' in familias:
        muestras.extend(productores.evolutivos(instantanea))
    lenguaje = set(familias) & {'transformer', 'clasificador', 'embeddings'}
    if lenguaje:
        muestras.extend(productores.lenguaje(instantanea, referencias, sorted(lenguaje)))
    if 'pinn' in familias:
        validar_vista_twin(ruta_de(instantanea, 'twin'))
        referencia_pinn = referencia_pinn_ciclo(instantanea)
        muestras.extend(productores.pinn(instantanea, referencias))
    if 'gru' in familias:
        muestras.extend(productores.gru(instantanea, referencias, dict(parametros or {})))
    if 'qlora' in familias:
        muestras.extend(productores.qlora(instantanea, referencias))
    resultado = preparar_vistas(instantanea, muestras)
    if referencia_pinn is not None:
        resultado['referencia_pinn'] = referencia_pinn
    if destino is not None:
        _escribir(Path(destino), {**resultado, 'vistas': {f: {p: [asdict(m) for m in ms]
            for p, ms in partes.items()} for f, partes in resultado['vistas'].items()}})
    faltan = sorted(set(familias) - resultado['vistas'].keys())
    if faltan or resultado['cuarentena']:
        raise CicloBloqueado(f'preparación incompleta: familias sin muestras={faltan}; '
                            f'cuarentena={len(resultado["cuarentena"])}')
    return resultado


def preflight_ciclo(instantanea: Mapping[str, Any], familias: Sequence[str], *,
                    parametros: Mapping[str, Any] | None = None,
                    destino: Path | str | None = None,
                    productores: ProductoresMuestras | None = None) -> dict[str, Any]:
    """050:RF-8/10: diagnóstico CPU por familia y contraste conjunto, sin crear trabajadores."""
    instantanea = verificar_instantanea(instantanea['ruta'])
    por_familia, muestras, motivos = {}, [], []
    if not familias or len(set(familias)) != len(familias):
        raise CicloBloqueado('preflight sin familias únicas')
    for familia in familias:
        try:
            r = preparar_fuentes(instantanea, [familia], parametros=parametros, productores=productores)
            por_familia[familia] = {'estado': 'preparado', 'resumen': r['resumen'][familia],
                'particiones_hash': r['particiones_hash'], 'motivos': []}
            if 'referencia_pinn' in r:
                por_familia[familia]['referencia_pinn'] = r['referencia_pinn']
            muestras += [m for partes in r['vistas'].values() for ms in partes.values() for m in ms]
        except (OSError, ValueError, KeyError, TypeError) as exc:
            motivo = f'{familia}: {exc}'
            por_familia[familia] = {'estado': 'bloqueado', 'motivos': [motivo]}
            motivos.append(motivo)
    particiones_hash = None
    if not motivos:
        try:
            particiones_hash = preparar_vistas(instantanea, muestras)['particiones_hash']
        except CicloBloqueado as exc:
            motivos.append(f'conjunto: {exc}')
    resultado = {'schema': 'convertersmartgrid-learning-preflight-v1',
        'snapshot_id': instantanea['snapshot_id'], 'estado': 'bloqueado' if motivos else 'preparado',
        'por_familia': por_familia, 'motivos': motivos, 'particiones_hash': particiones_hash,
        'entrenamiento_ejecutado': False, 'aceptacion_cientifica': False}
    if destino is not None:
        _escribir(Path(destino), resultado)
    return resultado


def _cuarentena(m: Muestra) -> str | None:
    if m.familia in FAMILIAS_FISICAS and m.etiqueta not in ETIQUETAS_FISICAS:
        # 050:RF-3: una tensión que dio el LLM, o el propio gemelo, no es lo que midió DIgSILENT.
        return f'{m.familia}: etiqueta «{m.etiqueta}» no es verdad eléctrica'
    if m.familia in FAMILIAS_FISICAS and m.origen == 'redactado':
        return f'{m.familia}: un dato redactado no es una observación eléctrica'
    if m.etiqueta == 'prediccion':
        return 'la predicción de un modelo no es etiqueta verdadera'
    return None


def preparar_vistas(instantanea: Mapping[str, Any], muestras: Iterable[Muestra], *,
                    historicas: Iterable[Muestra] = ()) -> dict[str, Any]:
    """050:RF-2, RF-3, RF-6: una vista por familia sobre la misma instantánea y las mismas particiones.

    La partición es de la observación, no de la familia: si el episodio X es prueba de la PINN y
    entrenamiento del LLM, el ciclo conjunto se evalúa sobre algo que una de sus partes ya vio.
    El replay solo añade al entrenamiento lo que ya fue entrenamiento: una prueba antigua nunca
    elige hiperparámetros del candidato nuevo.
    """
    sid = instantanea.get('snapshot_id')
    if not isinstance(sid, str) or not instantanea.get('verificada'):
        raise CicloBloqueado('la preparación necesita una instantánea verificada')
    vistas: dict[str, dict[str, list[Muestra]]] = {}
    cuarentena, particion_de, vistos = [], {}, {}
    duplicadas = 0

    def validar_contexto(m):
        permitidos = [*instantanea.get('contextos', {}).values(),
                      *instantanea.get('contextos_documentales', {}).values()]
        if 'contextos' in instantanea and m.contexto not in permitidos:
            raise CicloBloqueado(f'{m.observacion_id}: contexto no declarado en el ciclo')
        if (m.familia in FAMILIAS_FISICAS and 'contextos' in instantanea
                and m.contexto not in instantanea['contextos'].values()):
            raise CicloBloqueado(f'{m.observacion_id}: falta contexto físico 043')

    def repetida(m, *, historica=False):
        clave = (m.familia, m.record_id)
        previa = vistos.get(clave)
        comparable = replace(m, snapshot_id=previa.snapshot_id) if previa is not None and historica else m
        if previa is not None and previa != comparable:
            raise CicloBloqueado(f'{m.record_id}: colisión de identidad de registro')
        if previa is None:
            vistos[clave] = m
        return previa is not None

    for m in muestras:
        if m.snapshot_id != sid:
            raise CicloBloqueado(f'{m.observacion_id}: muestra de otra instantánea')
        validar_contexto(m)
        previa = particion_de.setdefault(m.observacion_id, m.particion)
        if previa != m.particion:
            raise CicloBloqueado(f'{m.observacion_id}: partición distinta entre familias (fuga)')
        if repetida(m):
            duplicadas += 1
            continue
        motivo = _cuarentena(m)
        if motivo:
            cuarentena.append({'observacion_id': m.observacion_id, 'familia': m.familia, 'motivo': motivo})
            continue
        vistas.setdefault(m.familia, {}).setdefault(m.particion, []).append(m)
    replay = 0
    for h in historicas:
        if (h.observacion_id in particion_de and particion_de[h.observacion_id] != 'entrenamiento'
                and h.particion == 'entrenamiento'):
            raise CicloBloqueado(f'{h.observacion_id}: el replay metería en entrenamiento una prueba vigente')
        if h.particion != 'entrenamiento' or _cuarentena(h):
            continue
        validar_contexto(h)
        # Un registro vigente prevalece sobre su copia histórica de otra instantánea.
        if repetida(h, historica=True):
            duplicadas += 1
            continue
        particion_de[h.observacion_id] = h.particion
        vistas.setdefault(h.familia, {}).setdefault('entrenamiento', []).append(h)
        replay += 1
    resumen = {f: {p: len(v) for p, v in partes.items()} for f, partes in sorted(vistas.items())}
    return {'snapshot_id': sid, 'vistas': vistas, 'resumen': resumen, 'cuarentena': cuarentena,
            'replay': replay, 'duplicadas': duplicadas, 'particiones_hash': _huella(sorted(particion_de.items()))}


def validar_propuestas(propuestas: Iterable[Mapping[str, Any]]) -> dict[str, list[dict]]:
    """050:RF-9: un escenario o anotación que propone el propio sistema entra solo con contraste ajeno.

    Lo rechazado no se borra: muestra qué pidió el sistema y por qué no se aceptó.
    """
    aceptadas, rechazadas = [], []
    for p in propuestas:
        motivos = []
        if not p.get('procedencia'):
            motivos.append('sin procedencia')
        contraste = p.get('contraste') or {}
        if contraste.get('fuente') not in ETIQUETAS_FISICAS + ('operador',):
            motivos.append('sin contraste independiente')
        elif contraste.get('fuente') == p.get('autor'):
            motivos.append('el contraste es del mismo autor')
        if p.get('etiqueta') == 'prediccion' or p.get('recompensa_de') == p.get('autor'):
            motivos.append('usa su propia predicción como etiqueta o recompensa')
        if p.get('consistente') is not True:
            motivos.append('consistencia no comprobada')
        (rechazadas if motivos else aceptadas).append({**p, 'motivos': motivos})
    return {'aceptadas': aceptadas, 'rechazadas': rechazadas}


# --------------------------------------------------------------------------- T3: ciclo único

@dataclass(frozen=True)
class Presupuesto:
    """050:RF-4: lo que un ciclo puede gastar; sin declararlo no arranca."""

    tiempo_s: float
    memoria_gib: float
    usa_gpu: bool
    usa_licencia_nativa: bool = False

    def __post_init__(self):
        for nombre in ('tiempo_s', 'memoria_gib'):
            v = getattr(self, nombre)
            if type(v) not in (int, float) or not math.isfinite(v) or v <= 0:
                raise ValueError(f'presupuesto: {nombre} debe ser positivo')


def clave_ciclo(snapshot_id: str, familias: Sequence[str], politica_hash: str) -> str:
    """Idempotencia: la misma instantánea con las mismas familias y política es el mismo ciclo."""
    return _huella({'schema': ESQUEMA_CICLO, 'snapshot_id': snapshot_id,
                    'familias': sorted(familias), 'politica_hash': politica_hash})


def decidir_ciclo(*, datos_nuevos: int, deriva: bool, minimo: int, ultimo_snapshot: str | None,
                  snapshot_actual: str | None) -> dict[str, Any]:
    """050:RF-4: toca un ciclo con datos nuevos válidos (umbral 027) o con deriva; no por reloj."""
    if snapshot_actual is not None and snapshot_actual == ultimo_snapshot:
        return {'toca': False, 'motivo': 'la instantánea ya tuvo su ciclo'}
    if deriva:
        return {'toca': True, 'motivo': 'deriva detectada'}
    if datos_nuevos >= minimo:
        return {'toca': True, 'motivo': f'{datos_nuevos} datos nuevos válidos (mínimo {minimo})'}
    return {'toca': False, 'motivo': f'{datos_nuevos} datos nuevos, menos del mínimo {minimo}'}


def _activos(registro: RegistroModelo, familias: Iterable[str]) -> dict[str, str | None]:
    from .model_registry import registros_de
    salida = {}
    for f in familias:
        for nombre in registros_de(f):
            try:
                a = registro.activo(nombre)
            except ValueError:
                a = {'candidate_id': 'ilegible'}
            salida[nombre] = (a or {}).get('candidate_id')
    return salida


def _leer_propietario(marca: Path) -> dict[str, Any]:
    """050:RF-4/10 — conserva lectura de PID heredado y valida la identidad del formato nuevo."""
    texto = marca.read_text(encoding='utf-8').strip()
    if texto.isdecimal() and int(texto) > 0:
        return {'pid': int(texto)}
    datos = json.loads(texto)
    if (not isinstance(datos, dict) or datos.get('schema') != 'convertersmartgrid-cycle-owner-v1'
            or type(datos.get('pid')) is not int or datos['pid'] <= 0
            or type(datos.get('creado')) not in (int, float) or not math.isfinite(datos['creado'])
            or datos['creado'] <= 0 or not isinstance(datos.get('token'), str)
            or not re.fullmatch(r'[0-9a-f]{32}', datos['token'])):
        raise ValueError('El marcador no identifica un propietario válido.')
    return datos


def _propietario_activo(propietario: Mapping[str, Any]) -> bool:
    """050:RF-4 — un marcador heredado sigue siendo conservador si su PID está vivo."""
    identidad = {'creado': propietario['creado']} if 'creado' in propietario else {}
    return pid_vivo(propietario['pid'], **identidad)


def _retirar_marca_propia(marca: Path, token: str) -> None:
    """050:RF-4 — salir o fallar no retira un marcador que pertenezca a otro arranque."""
    try:
        if _leer_propietario(marca).get('token') == token:
            marca.unlink()
    except (OSError, ValueError):
        pass


def _motivo_de_etapa(etapa: Mapping[str, Any]) -> str:
    """050:RF-51: el motivo de una etapa bloqueada, con la clave que use su orden; sin ninguno, que no lo dio.

    El 2026-11-29 el primer ciclo real quedó bloqueado con «pinn: »: la PINN lo explicaba en «motivo» y en «fallos»
    («3 episodios de prueba de otra red, menos de 10…») y el ciclo solo leía «reason».
    """
    for clave in ('reason', 'motivo', 'error'):
        texto = str(etapa.get(clave) or '').strip()
        if texto:
            return texto
    fallos = [str(f).strip() for f in (etapa.get('fallos') or []) if str(f).strip()]
    return '; '.join(fallos) if fallos else 'la etapa no dio su motivo'


def ejecutar_ciclo(raiz: Path | str, instantanea: Mapping[str, Any], etapas: Sequence[TrainingStage], *,
                   politica_hash: str, presupuesto: Presupuesto, registro: RegistroModelo,
                   operador_ocupado: Callable[[], bool] = lambda: False,
                   memoria_libre_gib: Callable[[], float] | None = None,
                   reloj: Callable[[], float] = time.monotonic,
                   liberar_ollama: Callable[[], Any] = lambda: None,
                   cancelado: Callable[[], bool] = lambda: False) -> dict[str, Any]:
    """050:RF-4 — exclusión por ciclo antes del preflight, también para etapas sin GPU."""
    instantanea = verificar_instantanea(instantanea['ruta'])
    etapas = tuple(etapas)
    clave = clave_ciclo(instantanea['snapshot_id'], [e.name for e in etapas], politica_hash)
    carpeta = Path(raiz) / 'ciclos' / clave
    try:
        guardia = abrir_guardia_exclusiva(carpeta / 'en_curso.guard')
    except BlockingIOError:
        return {'clave': clave, 'estado': 'en_curso', 'repetido': True}
    token = uuid.uuid4().hex
    try:
        return _ejecutar_ciclo_en_exclusion(raiz, instantanea, etapas, politica_hash=politica_hash,
            presupuesto=presupuesto, registro=registro, propietario_token=token,
            operador_ocupado=operador_ocupado, memoria_libre_gib=memoria_libre_gib,
            reloj=reloj, liberar_ollama=liberar_ollama, cancelado=cancelado)
    finally:
        _retirar_marca_propia(carpeta / 'en_curso', token)
        guardia.close()


def _ejecutar_ciclo_en_exclusion(raiz: Path | str, instantanea: Mapping[str, Any], etapas: Sequence[TrainingStage], *,
                   politica_hash: str, presupuesto: Presupuesto, registro: RegistroModelo,
                   propietario_token: str,
                   operador_ocupado: Callable[[], bool] = lambda: False,
                   memoria_libre_gib: Callable[[], float] | None = None,
                   reloj: Callable[[], float] = time.monotonic,
                   liberar_ollama: Callable[[], Any] = lambda: None,
                   cancelado: Callable[[], bool] = lambda: False) -> dict[str, Any]:
    """050:RF-4, RF-5, RF-8: un solo ciclo por instantánea, presupuestado, cancelable y sin promociones sueltas.

    Reutiliza el ``TrainingCoordinator`` (orden, guardia GPU, reanudación). Las etapas reciben ya
    construidas sobre las copias de la instantánea; aquí se comprueba que ninguna cambió por su
    cuenta el modelo en uso, porque el conjunto se publica entero o no se publica.
    """
    raiz = Path(raiz)
    familias = [e.name for e in etapas]
    clave = clave_ciclo(instantanea['snapshot_id'], familias, politica_hash)
    carpeta = raiz / 'ciclos' / clave
    ruta = carpeta / 'ciclo.json'
    if ruta.is_file():
        previo = _leer(ruta)
        if (previo.get('estado') in ('terminado', 'bloqueado', 'cancelado')
                and not (previo.get('estado') == 'bloqueado' and previo.get('reintentable') is True)):
            return {**previo, 'repetido': True}
    marca = carpeta / 'en_curso'
    if marca.exists():
        try:
            propietario = _leer_propietario(marca)
        except (OSError, ValueError):
            return {'clave': clave, 'estado': 'bloqueado', 'repetido': True,
                    'motivos': ['El marcador del proceso no es legible o válido; se conserva.']}
        if _propietario_activo(propietario):
            return {'clave': clave, 'estado': 'en_curso', 'repetido': True}
        # El proceso murió a mitad: se retoma con la reanudación del coordinador, no se empieza otro.
        marca.unlink(missing_ok=True)
    base = {'schema': ESQUEMA_CICLO, 'clave': clave, 'snapshot_id': instantanea['snapshot_id'],
            'contexto_hash': instantanea['contexto_hash'], 'familias': familias,
            'politica_hash': politica_hash, 'presupuesto': vars(presupuesto), 'inicio': _ahora()}

    def cerrar(estado: str, motivos: Sequence[str], **extra) -> dict[str, Any]:
        fila = {**base, 'estado': estado, 'motivos': list(motivos), 'fin': _ahora(), **extra}
        _escribir(ruta, fila)
        _retirar_marca_propia(carpeta / 'en_curso', propietario_token)
        if estado == 'bloqueado':
            registrar_bloqueo(raiz, 'ciclo', motivos, clave=clave)
        return fila

    carpeta.mkdir(parents=True, exist_ok=True)
    if cancelado():
        return cerrar('cancelado', ['cancelado por el trabajo de la cola antes de entrenar'])
    if operador_ocupado():
        # La prioridad es del operador: el ciclo espera, no se registra como hecho ni como fallido.
        return {**base, 'estado': 'pospuesto', 'motivos': ['el operador tiene trabajos en la cola']}
    if presupuesto.usa_licencia_nativa:
        return cerrar('bloqueado', ['el ciclo no toma la licencia nativa: la validación nativa va por el turno de 019'])
    if memoria_libre_gib is not None and memoria_libre_gib() < presupuesto.memoria_gib:
        return cerrar('bloqueado', [f'memoria libre bajo el presupuesto de {presupuesto.memoria_gib} GiB'],
                      reintentable=True)
    if not presupuesto.usa_gpu and any(e.uses_gpu for e in etapas):
        return cerrar('bloqueado', ['el presupuesto no admite GPU y hay etapas que la piden'])
    import psutil
    _escribir(carpeta / 'en_curso', {'schema': 'convertersmartgrid-cycle-owner-v1',
        'pid': os.getpid(), 'creado': psutil.Process().create_time(), 'token': propietario_token})
    # 050:RF-4/10: publicar antes de trabajar; el operador debe poder consultar la
    # identidad real y pedir cancelación mientras se ejecuta cualquier etapa.
    _escribir(ruta, {**base, 'estado': 'en_curso', 'motivos': []})
    antes = _activos(registro, familias)
    inicio = reloj()
    cancelar = carpeta / 'cancelar'

    def vigilada(etapa: TrainingStage) -> TrainingStage:
        def run():
            if cancelar.exists() or cancelado():
                raise ValueError('cancelado por el operador')
            if reloj() - inicio > presupuesto.tiempo_s:
                raise ValueError(f'presupuesto de tiempo agotado ({presupuesto.tiempo_s} s)')
            return etapa.run()
        return TrainingStage(etapa.name, run, uses_gpu=etapa.uses_gpu)

    try:
        informe = TrainingCoordinator([vigilada(e) for e in etapas], carpeta / 'coordinador',
                                      config_hash=clave, liberar_ollama=liberar_ollama).run(resume=True)
    except Exception as exc:  # frontera: el ciclo no se da por empezado si el coordinador no arranca
        return cerrar('bloqueado', [f'coordinador: {exc}'])
    despues = _activos(registro, familias)
    sueltas = sorted(n for n in despues if despues[n] != antes.get(n))
    etapas_inf = informe.get('stages') or []
    if cancelar.exists() or cancelado():
        return cerrar('cancelado', ['cancelado por el operador'], etapas=etapas_inf)
    motivos = []
    try:
        verificar_instantanea(instantanea['ruta'])
    except (OSError, ValueError) as exc:
        motivos.append(f'instantánea alterada durante el ciclo: {exc}')
    if sueltas:
        motivos.append(f'promoción individual durante el ciclo: {sueltas}')
    sin_informe = [e['model'] for e in etapas_inf if e.get('status') in (
        EstadoModelo.ERROR_ENTORNO.value, EstadoModelo.BLOQUEADO_POR_DATOS.value)]
    if sin_informe:
        motivos += [f"{e['model']}: {_motivo_de_etapa(e)}" for e in etapas_inf if e['model'] in sin_informe]
    candidatos = {e['model']: e.get('candidate_id') for e in etapas_inf if e.get('candidate_id')}
    faltan = [f for f in familias if f not in candidatos and f not in sin_informe]
    if faltan:
        motivos.append(f'etapas sin candidato en el registro: {faltan}')
    if motivos:
        return cerrar('bloqueado', motivos, etapas=etapas_inf, candidatos=candidatos, activos_antes=antes)
    return cerrar('terminado', [], etapas=etapas_inf, candidatos=candidatos, activos_antes=antes)


def cancelar_ciclo(raiz: Path | str, clave: str) -> bool:
    """050:RF-4: el operador corta el ciclo; la etapa en curso termina y no empieza la siguiente."""
    if not isinstance(clave, str) or not _HEX.fullmatch(clave):
        raise CicloBloqueado('Identificador de ciclo inválido: se requiere su SHA-256 canónico.')
    carpeta = Path(raiz) / 'ciclos' / clave
    if not (carpeta / 'en_curso').exists():
        return False
    marcador = carpeta / 'cancelar'
    if not marcador.is_file():
        with staging_publicacion(marcador) as temporal:
            temporal.write_text(_ahora(), encoding='utf-8')
            os.replace(temporal, marcador)
    return True


def registrar_aportes(propuesta_id: str, aportes: Mapping[str, Mapping[str, Any]],
                      conjunto: Mapping[str, Any]) -> dict[str, Any]:
    """050:RF-5: de qué versión salió cada parte de una propuesta conjunta.

    Un aporte cita la familia y el candidato del conjunto activo; uno de otro conjunto no cuenta.
    La validación nativa la da DIgSILENT, no un modelo: se cita su evidencia, no un candidato.
    """
    miembros = conjunto.get('miembros') or {}
    fichas, faltan = {}, []
    for clave in APORTES:
        a = aportes.get(clave)
        if not a:
            faltan.append(clave)
            continue
        if clave == 'validacion_nativa':
            if not a.get('evidencia'):
                faltan.append(clave)
                continue
            fichas[clave] = {'evidencia': a['evidencia']}
            continue
        familia, cid = a.get('familia'), a.get('candidate_id')
        if miembros.get(familia) != cid:
            raise CicloBloqueado(f'{clave}: {familia}/{cid} no es del conjunto {conjunto.get("conjunto_id")}')
        fichas[clave] = {'familia': familia, 'candidate_id': cid}
    return {'propuesta_id': propuesta_id, 'conjunto_id': conjunto.get('conjunto_id'), 'aportes': fichas,
            'faltan': faltan, 'completa': not faltan}


# --------------------------------------------------------------------------- T4: retención y conjunto

def evaluar_retencion(candidato: Mapping[str, Mapping[str, float]], vigente: Mapping[str, Mapping[str, float]],
                      *, metricas: Mapping[str, str], tolerancia: float = 0.0) -> dict[str, Any]:
    """050:RF-6: por contexto, el candidato no olvida lo que el vigente ya hacía bien.

    ``candidato`` y ``vigente`` dan, por contexto histórico, sus métricas sobre los mismos ejemplos.
    ``metricas`` dice si cada una se quiere ``alta`` o ``baja``. Un contexto o una métrica ausente
    no se da por retenido.
    """
    if tolerancia < 0 or not math.isfinite(tolerancia):
        raise ValueError('tolerancia inválida')
    fallos = []
    for ctx in sorted(set(vigente) | set(candidato)):
        c, v = candidato.get(ctx), vigente.get(ctx)
        if c is None or v is None:
            fallos.append(f'{ctx}: sin medida del candidato o del vigente')
            continue
        for nombre, sentido in metricas.items():
            a, b = c.get(nombre), v.get(nombre)
            if not all(type(x) in (int, float) and math.isfinite(x) for x in (a, b)):
                fallos.append(f'{ctx}: {nombre} ausente o no finita')
            elif (sentido == 'alta' and a < b - tolerancia) or (sentido == 'baja' and a > b + tolerancia):
                fallos.append(f'{ctx}: {nombre} retrocede ({b:.4g} → {a:.4g})')
    if not vigente:
        fallos.append('sin contextos históricos con que medir la retención')
    return {'retiene': not fallos, 'fallos': fallos}


def evaluar_conjunto(candidato: Mapping[str, float], vigente: Mapping[str, float] | None, *,
                     metricas: Mapping[str, str]) -> dict[str, Any]:
    """050:RF-7: sobre la evidencia reservada común, el conjunto nuevo tiene que mejorar algo y no empeorar nada.

    Un empate no acredita mejora: con el mismo resultado se queda el conjunto en uso.
    """
    fallos, mejoras = [], []
    for nombre, sentido in metricas.items():
        a = candidato.get(nombre)
        if type(a) not in (int, float) or not math.isfinite(a):
            fallos.append(f'{nombre}: ausente o no finita en el candidato')
            continue
        if vigente is None:
            continue
        b = vigente.get(nombre)
        if type(b) not in (int, float) or not math.isfinite(b):
            fallos.append(f'{nombre}: el conjunto vigente no tiene medida comparable')
        elif (a < b) if sentido == 'alta' else (a > b):
            fallos.append(f'{nombre}: empeora ({b:.4g} → {a:.4g})')
        elif a != b:
            mejoras.append(nombre)
    if vigente is not None and not fallos and not mejoras:
        fallos.append('empate: el conjunto nuevo no mejora al vigente')
    return {'aprobado': not fallos, 'fallos': fallos, 'mejoras': mejoras}


def publicar_conjunto(raiz: Path | str, registro: RegistroModelo, ciclo: Mapping[str, Any], *,
                      retencion: Mapping[str, Mapping[str, Any]], conjunta: Mapping[str, Any],
                      obligatorias: Iterable[str]) -> dict[str, Any]:
    """050:RF-7, RF-8: el conjunto se publica entero, con cada miembro aprobado y reabierto, o no se publica.

    El puntero cambia de una vez y el anterior queda para volver. Los consumidores resuelven su
    versión con ``version_del_conjunto``, no con el último candidato de cada familia.
    """
    raiz = Path(raiz)
    motivos = []
    obligatorias = set(obligatorias)
    if not obligatorias:
        motivos.append('familias obligatorias vacías')
    if ciclo.get('estado') != 'terminado':
        motivos.append(f"el ciclo está {ciclo.get('estado')}, no terminado")
    candidatos = dict(ciclo.get('candidatos') or {})
    for familia in sorted(obligatorias):
        cid = candidatos.get(familia)
        if not cid:
            motivos.append(f'{familia}: sin candidato')
            continue
        try:
            _nombre, detalle = _detalle_de_familia(registro, familia, cid)
        except (OSError, ValueError) as exc:
            motivos.append(f'{familia}: {exc}')
            continue
        if (detalle['decision'].get('status') != EstadoModelo.PROMOVIDO.value
                or (detalle['decision'].get('gates') or {}).get('approved') is not True):
            motivos.append(f'{familia}: no pasó sus puertas individuales')
        if detalle['smoke_reload'].get('ok') is not True:
            motivos.append(f'{familia}: no se reabrió')
        if (retencion.get(familia) or {}).get('retiene') is not True:
            motivos.append(f'{familia}: no demuestra retención')
    if conjunta.get('aprobado') is not True:
        motivos += [f'conjunto: {f}' for f in conjunta.get('fallos') or ['evaluación conjunta no aprobada']]
    if motivos:
        registrar_bloqueo(raiz, 'publicacion', motivos, ciclo=ciclo.get('clave'))
        return {'publicado': False, 'motivos': motivos, 'activo': conjunto_activo(raiz)}
    miembros = {f: candidatos[f] for f in sorted(obligatorias)}
    cuerpo = {'schema': ESQUEMA_CONJUNTO, 'miembros': miembros,
              'snapshot_id': ciclo['snapshot_id'], 'ciclo': ciclo['clave'],
              'retencion': dict(retencion), 'conjunta': dict(conjunta)}
    cid = _huella(cuerpo)
    dato = {'conjunto_id': cid, **cuerpo, 'publicado': _ahora()}
    conjunto_activo(raiz)  # No sustituir un puntero previo ilegible sin diagnóstico.
    _escribir(raiz / 'conjuntos' / f'{cid}.json', dato)
    anterior = _puntero(raiz, 'activo.json')
    if anterior is not None and anterior['conjunto_id'] != cid:
        _escribir(raiz / 'conjuntos' / 'anterior.json', anterior)
    _escribir(raiz / 'conjuntos' / 'activo.json', {'conjunto_id': cid})
    leido = conjunto_activo(raiz)
    if leido is None or leido['conjunto_id'] != cid:
        raise CicloBloqueado('la relectura no devuelve el conjunto publicado')
    return {'publicado': True, 'conjunto': leido, 'anterior': (anterior or {}).get('conjunto_id')}


def revertir_conjunto(raiz: Path | str) -> dict[str, Any]:
    """050:RF-7: vuelta al conjunto anterior, comprobada por relectura."""
    raiz = Path(raiz)
    anterior, activo = _puntero(raiz, 'anterior.json'), _puntero(raiz, 'activo.json')
    if anterior is None:
        raise CicloBloqueado('no hay conjunto anterior al que volver')
    # Verificar antes de escribir: un destino dañado no debe romper el vigente.
    _conjunto_por_id(raiz, anterior.get('conjunto_id'))
    _escribir(raiz / 'conjuntos' / 'activo.json', anterior)
    if activo is not None:
        _escribir(raiz / 'conjuntos' / 'anterior.json', activo)
    leido = conjunto_activo(raiz)
    if leido is None or leido['conjunto_id'] != anterior['conjunto_id']:
        raise CicloBloqueado('la relectura no devuelve el conjunto anterior')
    return leido


# --------------------------------------------------------------------------- T5: estado visible

def estado_aprendizaje(raiz: Path | str) -> dict[str, Any]:
    """050:RF-10: cada fase con su estado y motivo reales; nada se da por hecho sin su fichero."""
    raiz = Path(raiz)
    ciclos = []
    errores_diario = []
    for ruta in sorted((raiz / 'ciclos').glob('*/ciclo.json')) if (raiz / 'ciclos').is_dir() else ():
        try:
            ciclo = _leer(ruta)
            if (not isinstance(ciclo, dict) or not isinstance(ciclo.get('snapshot_id'), str)
                    or not _HEX.fullmatch(ciclo['snapshot_id'])
                    or ciclo.get('clave') != ruta.parent.name or not _HEX.fullmatch(ruta.parent.name)
                    or not isinstance(ciclo.get('estado'), str) or not ciclo['estado']):
                raise ValueError('diario de ciclo incompleto o con formato inválido')
            etapas = ciclo.get('etapas') or []
            motivos = ciclo.get('motivos') or []
            candidatos = ciclo.get('candidatos') or {}
            if (not isinstance(etapas, list) or any(not isinstance(e, dict) or not isinstance(e.get('model'), str) for e in etapas)
                    or not isinstance(motivos, list) or any(not isinstance(m, str) for m in motivos)
                    or not isinstance(candidatos, dict) or any(not isinstance(v, str) for v in candidatos.values())):
                raise ValueError('etapas, motivos o candidatos del diario inválidos')
            if ciclo['estado'] == 'en_curso':
                estado_proceso, motivo_proceso = 'en_curso', ''
                try:
                    propietario = _leer_propietario(ruta.parent / 'en_curso')
                except FileNotFoundError:
                    estado_proceso, motivo_proceso = 'interrumpido', 'No consta un proceso activo; falta reanudar el ciclo.'
                except (OSError, ValueError):
                    estado_proceso, motivo_proceso = 'bloqueado', 'El marcador del proceso no es legible o válido.'
                else:
                    if not _propietario_activo(propietario):
                        estado_proceso, motivo_proceso = 'interrumpido', 'El proceso ya no está activo; falta reanudar el ciclo.'
                if estado_proceso != 'en_curso':
                    # El diario es historia: la consulta deriva el estado sin reescribirlo.
                    ciclo = {**ciclo, 'estado_registrado': ciclo['estado'], 'estado': estado_proceso,
                             'motivos': [*motivos, motivo_proceso]}
            if (ruta.parent / 'cancelar').is_file():
                ciclo = {**ciclo, 'cancelacion_solicitada': True}
            ciclos.append(ciclo)
        except (OSError, ValueError) as exc:
            ciclos.append({'clave': ruta.parent.name, 'estado': 'ilegible', 'motivos': [str(exc)]})
            errores_diario.append({'etapa': 'lectura', 'motivos': [f'diario ilegible {ruta.parent.name}: {exc}']})
    ciclos.sort(key=lambda c: str(c.get('fin') or c.get('inicio') or ''))
    ultimo = ciclos[-1] if ciclos else None
    try:
        activo = conjunto_activo(raiz)
    except (OSError, ValueError, CicloBloqueado) as exc:
        activo = {'error': str(exc)}
    bloqueos = list(errores_diario)
    if (raiz / 'bloqueos.jsonl').is_file():
        for numero, linea in enumerate((raiz / 'bloqueos.jsonl').read_text(encoding='utf-8').splitlines(), 1):
            if not linea.strip():
                continue
            try:
                fila = json.loads(linea)
                if (not isinstance(fila, dict) or not isinstance(fila.get('motivos'), list)
                        or any(not isinstance(m, str) for m in fila['motivos'])):
                    raise ValueError('formato inválido')
            except ValueError as exc:
                fila = {'etapa': 'lectura', 'motivos': [f'bloqueo ilegible en línea {numero}: {exc}']}
            bloqueos.append(fila)
        bloqueos = bloqueos[-5:]
    fases = {f: {'estado': 'pendiente', 'motivo': ''} for f in FASES}
    if ultimo and ultimo['estado'] == 'ilegible':
        fases['preparacion'] = {'estado': 'bloqueado', 'motivo': '; '.join(ultimo['motivos'])}
        fases['entrenamiento'] = {'estado': 'bloqueado', 'motivo': 'diario del ciclo ilegible'}
    elif ultimo:
        fases['preparacion'] = {'estado': 'hecho', 'motivo': f"instantánea {ultimo['snapshot_id'][:12]}"}
        etapas = ultimo.get('etapas') or []
        entrenadas = [e['model'] for e in etapas if e.get('training_completed') is True]
        fases['entrenamiento'] = {
            'estado': {'terminado': 'hecho', 'en_curso': 'en_curso'}.get(ultimo['estado'], ultimo['estado']),
            'motivo': '; '.join(ultimo.get('motivos') or ()) or f'entrenadas: {entrenadas}',
            'versiones': ultimo.get('candidatos') or {}}
        if ultimo['estado'] == 'terminado':
            fases['seleccion'] = {'estado': 'hecho', 'motivo': 'candidatos con decisión en el registro',
                                  'versiones': ultimo.get('candidatos') or {}}
    if isinstance(activo, dict) and activo.get('conjunto_id'):
        hecho_aqui = ultimo is not None and activo.get('ciclo') == ultimo.get('clave')
        for f in ('evaluacion', 'publicacion', 'activacion'):
            fases[f] = {'estado': 'hecho' if hecho_aqui else 'anterior',
                        'motivo': f"conjunto {activo['conjunto_id'][:12]}", 'versiones': activo.get('miembros')}
    elif isinstance(activo, dict) and activo.get('error'):
        fases['activacion'] = {'estado': 'bloqueado', 'motivo': activo['error']}
    ultimo_bloqueo = bloqueos[-1] if bloqueos else None
    if ultimo_bloqueo and ultimo_bloqueo.get('etapa') == 'publicacion' and (
            ultimo is None or ultimo_bloqueo.get('ciclo') == ultimo.get('clave')):
        fases['evaluacion'] = {'estado': 'rechazado', 'motivo': '; '.join(ultimo_bloqueo['motivos'])}
    # La aceptación nativa la da DIgSILENT por el turno de 019: aquí solo se dice si consta.
    nativa = (activo or {}).get('aceptacion_nativa') if isinstance(activo, dict) else None
    fases['aceptacion_nativa'] = ({'estado': 'hecho', 'motivo': str(nativa)} if nativa else
                                  {'estado': 'pendiente', 'motivo': 'sin validación en DIgSILENT del conjunto'})
    if errores_diario:
        fases['preparacion'] = {'estado': 'bloqueado', 'motivo': 'Hay diarios ilegibles: no se acredita el último ciclo.'}
    return {'fases': fases, 'ultimo_ciclo': ultimo, 'conjunto_activo': activo, 'bloqueos': bloqueos}

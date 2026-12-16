#!/usr/bin/env python
"""Manifiestos reales del ciclo común de aprendizaje (spec 050, T6): procedencia, contexto y cuarentena.

Lee el dataset v2, las observaciones originales, el búfer del gemelo, el libro de cabeceras, el
corpus sellado y los casos evolutivos, sin escribir en ellos, y deja en una carpeta nueva lo que
``aprendizaje_continuo.py`` exige en la instantánea. Lo que no tiene procedencia demostrable va a
cuarentena con su motivo: aquí no se le fabrica una.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shutil
import sys
from typing import Any

REPO = Path(__file__).resolve().parents[1]
if str(REPO / 'src') not in sys.path:
    sys.path.insert(0, str(REPO / 'src'))

ESQUEMA_COMPLEMENTO = 'convertersmartgrid-learning-context-complement-v1'
SEMILLAS = '11,23,37,53,71'
MODELO_EMBEDDINGS = 'intfloat/multilingual-e5-base'
#: Lo que deja sin preparar la falta de cada ruta (050:RF-21).
FAMILIAS_DE_FUENTE = {'dataset': ['transformer', 'clasificador', 'embeddings'],
                      'twin': ['pinn', 'evolutivos'], 'cabeceras': ['gru'],
                      'llm_dataset': ['qlora'], 'evolutivos_casos': ['evolutivos']}
#: Los campos del contexto 043 que el episodio no garantiza y puede aportar un complemento.
CAMPOS_COMPLEMENTO = ('year', 'period', 'criterio_fijas', 'profile_hash')


def _sha(ruta: Path) -> str:
    with ruta.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def _sellado(manifiesto: Path) -> str:
    """050:RF-17: la fecha de sellado, con zona; un corpus redactado no tiene otra."""
    return datetime.fromtimestamp(manifiesto.stat().st_mtime, timezone.utc).isoformat()


def _referencia(contexto: str, fuente_hash: str, registro_id: str, instante: str, contenido: Any) -> dict:
    from convertersmartgrid.dominio.contratos_aprendizaje import huella
    return {'contexto': contexto, 'fuente_hash': fuente_hash, 'registro_id': registro_id,
            'instante': instante, 'contenido_hash': huella(contenido)}


class Preparacion:
    """Lo que se va reuniendo; cada fuente añade sus referencias y sus motivos."""

    def __init__(self, salida: Path, complemento: dict):
        self.salida = salida
        self.complemento = complemento
        self.referencias: dict[str, dict] = {}
        self.cuarentena: list[dict] = []
        self.proyectos: dict[str, str] = {}
        self.documentos: dict[str, str] = {}
        self.fuentes: dict[str, str] = {}
        self.pendientes: dict[str, dict] = {}
        self.informe: dict[str, Any] = {}

    def apartar(self, fuente: str, registro: str, motivo: str) -> None:
        self.cuarentena.append({'fuente': fuente, 'registro': registro, 'motivo': motivo})

    def pendiente(self, fuente: str, motivo: str) -> None:
        self.pendientes[fuente] = {'motivo': motivo, 'familias': FAMILIAS_DE_FUENTE.get(fuente, [])}


# ------------------------------------------------------------------ identidad 043

def leer_complemento(ruta: Path | None) -> dict:
    """050:RF-13: lo que el episodio no trae solo lo declara su responsable, y se valida."""
    if ruta is None:
        return {'proyectos': {}, 'series': {}}
    dato = json.loads(ruta.read_text(encoding='utf-8'))
    if (not isinstance(dato, dict) or dato.get('schema') != ESQUEMA_COMPLEMENTO
            or not isinstance(dato.get('proyectos', {}), dict) or not isinstance(dato.get('series', {}), dict)):
        raise ValueError(f'{ruta.name}: complemento sin el esquema {ESQUEMA_COMPLEMENTO}')
    if not str(dato.get('declarado_por') or '').strip():
        raise ValueError(f'{ruta.name}: complemento sin declarado_por; lo declarado tiene responsable')
    for proyecto, campos in dato.get('proyectos', {}).items():
        if not isinstance(campos, dict) or set(campos) - {*CAMPOS_COMPLEMENTO, 'origen'}:
            raise ValueError(f'{proyecto}: el complemento solo admite {", ".join(CAMPOS_COMPLEMENTO)} y origen')
    return dato


def _informes_de_calibracion(espacios: list[Path]) -> dict[str, list[tuple[float, Path, dict]]]:
    """Por proyecto, los informes de calibración aplicados que traen objetivo y criterio de fijas."""
    por_proyecto: dict[str, list] = {}
    for raiz in espacios:
        for espacio in sorted(p for p in raiz.iterdir() if p.is_dir() and not p.name.startswith('_')):
            for ruta in (*espacio.glob('runs/*/salida/ajuste_cabecera_aplicacion_*.json'),
                         *espacio.glob('salida/ajuste_cabecera_aplicacion_*.json')):
                try:
                    d = json.loads(ruta.read_text(encoding='utf-8'))
                except (OSError, ValueError):
                    continue
                fecha = (d.get('objetivo') or {}).get('fecha')
                if d.get('project') and fecha and d.get('criterio_fijas'):
                    por_proyecto.setdefault(d['project'], []).append(
                        (ruta.stat().st_mtime, ruta, {'period': str(fecha)[:7], 'criterio_fijas': d['criterio_fijas']}))
    return por_proyecto


def generar_complemento(proyectos, espacios: list[Path], perfil: Path, declarado_por: str) -> tuple[dict, dict]:
    """050:RF-25: mes y criterio de la última calibración de cada proyecto, y la huella del perfil vigente."""
    from convertersmartgrid.aplicacion.evaluacion_modelos import huella
    from convertersmartgrid.dominio.perfil_empresa import datos_perfil
    informes = _informes_de_calibracion(espacios)
    sha_perfil = huella(datos_perfil(perfil))
    salida, sin_informe = {}, {}
    for proyecto in sorted(proyectos):
        filas = informes.get(proyecto)
        if not filas:
            sin_informe[proyecto] = 'sin informe de calibración aplicado con objetivo y criterio de fijas'
            continue
        _, ruta, campos = max(filas, key=lambda f: f[0])
        salida[proyecto] = {**campos, 'profile_hash': sha_perfil, 'origen': {'calibracion': str(ruta)}}
    return ({'schema': ESQUEMA_COMPLEMENTO, 'declarado_por': declarado_por,
             'profile_hash_nota': (f'huella de {perfil} vigente, declarada al preparar el ciclo; '
                                   'los episodios anteriores a 050:RF-23 no la capturaron'),
             'proyectos': salida, 'series': {}}, sin_informe)


def _periodo(valor: Any) -> Any:
    """La lectura nativa guarda el periodo como ``{clientes, maxima, status}``; el contexto usa el de la cabecera."""
    return valor.get('maxima') if isinstance(valor, dict) else valor


def contexto_de_episodio(e, complemento: dict, registro: dict | None = None):
    """050:RF-13/14: ``(ContextoExperimento, None)`` con los 14 campos, o ``(None, motivo)``.

    086:RF-120: ``registro`` es la fila del registro aparte del búfer (``identidad_043.jsonl``) de este episodio, si la
    tiene: completa lo que el episodio no trae, después de lo leído y antes del complemento, y no sustituye a ninguno.
    """
    from convertersmartgrid.aplicacion.experimentos import ContextoExperimento
    fisico = e.contexto_fisico
    if fisico is None:
        return None, 'identidad 043 incompleta: el episodio no trae contexto_fisico'
    if 'ausente' in fisico:
        return None, f'identidad 043 incompleta: {fisico["ausente"]}'
    proyecto = str(e.nativo.get('project') or '')
    declarados = complemento['proyectos'].get(proyecto, {})
    registrados = (registro or {}).get('campos') or {}
    leidos = {'year': fisico.get('year'), 'period': _periodo(fisico.get('period')),
              'criterio_fijas': fisico.get('criterio_fijas'), 'profile_hash': fisico.get('profile_hash')}
    valores = {}
    for campo in CAMPOS_COMPLEMENTO:
        leido, registrado, declarado = leidos[campo], registrados.get(campo), declarados.get(campo)
        if leido is not None and registrado is not None and leido != registrado:
            return None, (f'el registro de identidad 043 contradice al episodio en {campo}: '
                          f'episodio {leido!r}, registrado {registrado!r}')
        leido = leido if leido is not None else registrado
        if leido is not None and declarado is not None and leido != declarado:
            return None, (f'complemento contradice al episodio en {campo}: '
                          f'episodio {leido!r}, declarado {declarado!r}')
        valores[campo] = leido if leido is not None else declarado
    faltan = [c for c in CAMPOS_COMPLEMENTO if c != 'year' and valores[c] is None]
    if faltan:
        return None, f'identidad 043 incompleta: faltan {", ".join(faltan)}'
    try:
        return ContextoExperimento(source_run_id=e.fuente.get('source_run_id'), source_mode=e.fuente.get('source_mode'),
            source_fingerprint=e.fuente.get('source_fingerprint'), project=proyecto,
            feeders=tuple(e.nativo.get('feeders') or ()), case_id=fisico.get('case_id'),
            case_role=fisico.get('case_role'), topology_hash=fisico.get('topology_hash'),
            controls_hash=fisico.get('controls_hash'), scenario_hash=fisico.get('scenario_hash'), **valores), None
    except (TypeError, ValueError) as exc:
        return None, f'identidad 043 inválida: {exc}'


def _anotar_contexto(p: Preparacion, contexto) -> str:
    from convertersmartgrid.aplicacion.experimentos import clave_contexto
    clave = clave_contexto(contexto)
    # Un proyecto tiene varios casos y escenarios, cada uno con su contexto.
    p.proyectos[f'{contexto.project}#{clave[:12]}'] = clave
    return clave


# ------------------------------------------------------------------ dataset v2

def _observaciones(rutas: list[Path]) -> tuple[dict, dict]:
    """``(texto, fecha) → (fichero, huella de la línea)`` de las observaciones originales."""
    indice, ficheros = {}, {}
    for ruta in rutas:
        sha = _sha(ruta)
        ficheros[ruta] = sha
        for linea in ruta.read_text(encoding='utf-8').splitlines():
            if not linea.strip():
                continue
            fila = json.loads(linea)
            if isinstance(fila, dict) and fila.get('texto') and fila.get('fecha'):
                clave = (fila['texto'].strip(), fila['fecha'])
                indice.setdefault(clave, (ruta, hashlib.sha256(linea.encode('utf-8')).hexdigest()))
    return indice, ficheros


def preparar_dataset(p: Preparacion, dataset: Path, observaciones: list[Path]) -> None:
    """050:RF-11/15/17: órdenes e informes contra su observación; consultas contra el dataset sellado."""
    from convertersmartgrid.aplicacion.asistente.dataset_entrenamiento import consultas_recuperacion
    from convertersmartgrid.aplicacion.trabajadores_ml import leer_dataset_v2
    partes, _ = leer_dataset_v2(dataset)
    p.fuentes['dataset'] = str(dataset)
    tabla = p.referencias.setdefault('dataset', {})
    indice, ficheros = _observaciones(observaciones)
    usados = set()
    cuenta = Counter()
    for filas in partes.values():
        for fila in filas:
            if fila.get('tipo') not in ('orden', 'informe'):
                continue
            cuenta[fila['tipo']] += 1
            fecha = (fila.get('provenance') or {}).get('fecha')
            if fila.get('quality') != 'gold_human':
                # 050:RF-26: una plantilla no observa nada: su fuente es la parte del dataset, y sigue siendo maestro.
                continue
            hallada = indice.get((fila['texto'].strip(), fecha)) if fecha else None
            if hallada is None:
                p.apartar('dataset', fila['record_id'],
                          f'{fila["tipo"]} sin observación original con el mismo texto y fecha ({fecha})')
                continue
            ruta, linea = hallada
            usados.add(ruta)
            tabla[fila['record_id']] = _referencia(ficheros[ruta], ficheros[ruta], linea, fecha, fila)
    for i, ruta in enumerate(sorted(usados)):
        p.documentos[f'observaciones_{i}_{ruta.stem}'] = ficheros[ruta]
        p.fuentes[f'observaciones_{i}'] = str(ruta)
    p.informe['dataset'] = {'consumidos': dict(cuenta), 'con_referencia': len(tabla)}
    if not cuenta['informe']:
        p.informe['dataset']['sin_informes'] = 'el dataset no trae registros de informe: clasificador sin muestras'
    manifiesto = _sha(dataset / 'manifest.json')
    instante = _sellado(dataset / 'manifest.json')
    p.documentos['dataset'] = manifiesto
    generados = 0
    for parte, filas in partes.items():
        fuente = _sha(dataset / f'{parte}.jsonl')
        for fila in filas:
            if fila.get('tipo') in ('orden', 'informe') and fila.get('quality') != 'gold_human':
                tabla[fila['record_id']] = _referencia(manifiesto, fuente, fila['record_id'], instante, fila)
                generados += 1
    p.informe['dataset']['generados_con_referencia'] = generados
    for entrenamiento, nombre in ((True, 'retrieval_train'), (False, 'retrieval_test')):
        fichero = dataset / f'{nombre}.jsonl'
        fuente = _sha(fichero) if fichero.is_file() else _sha(dataset / 'train.jsonl')
        try:
            consultas = consultas_recuperacion(dataset, partes, entrenamiento=entrenamiento)
        except ValueError as exc:
            p.apartar('dataset', nombre, f'embeddings: {exc}')
            continue
        for clave, r in consultas:
            tabla[clave] = _referencia(manifiesto, fuente, clave, instante, r)
        p.informe['dataset'][nombre] = len(consultas)
    p.informe['dataset']['instante_consultas'] = {'valor': instante, 'origen': 'fecha de sellado de manifest.json'}


# ------------------------------------------------------------------ búfer del gemelo

def preparar_twin(p: Preparacion, twin: Path) -> dict:
    """050:RF-13/15/16: identidad de todo episodio; solo los que enseñan y la tienen van a la vista."""
    from convertersmartgrid.dominio.digital_twin.episode import episodio_a_dict, leer_episodio
    from convertersmartgrid.adaptadores.digital_twin.oraculo import por_que_no_ensena
    from convertersmartgrid.aplicacion.experimentos import clave_contexto
    objetos = twin / 'objetos'
    if not objetos.is_dir():
        raise ValueError(f'{twin}: no tiene objetos/ de episodios')
    from convertersmartgrid.adaptadores.digital_twin.buffer import leer_identidades_043
    tabla = p.referencias.setdefault('twin', {})
    no_ensenan, rutas, contextos, creados, ensenan = Counter(), {}, [], {}, {}
    # 086:RF-120: lo deducido para los episodios grabados sin identidad, del registro aparte del búfer.
    registro, usados = leer_identidades_043(twin), {}
    total = 0
    for ruta in sorted(objetos.glob('*/*.json')):
        total += 1
        try:
            e = leer_episodio(json.loads(ruta.read_text(encoding='utf-8')))
        except ValueError as exc:
            p.apartar('twin', ruta.stem, f'episodio inválido: {exc}')
            continue
        contexto, motivo = contexto_de_episodio(e, p.complemento, registro.get(e.episode_id))
        if contexto is not None and e.episode_id in registro:
            usados[e.episode_id] = registro[e.episode_id]
        ensena = por_que_no_ensena(e)
        if contexto is not None and e.nativo.get('reopen_verified') is True:
            contextos.append(contexto)
            creados[clave_contexto(contexto)] = e.creado
        if ensena is not None:
            no_ensenan[ensena] += 1
            continue
        if contexto is None:
            p.apartar('twin', e.episode_id, motivo)
            continue
        if e.nativo.get('reopen_verified') is not True:
            p.apartar('twin', e.episode_id, 'episodio que enseña sin reapertura nativa comprobada')
            continue
        # La huella de la fuente combina varios TXT: la fuente custodiable es el objeto inmutable.
        fuente = _sha(ruta)
        tabla[e.episode_id] = _referencia(_anotar_contexto(p, contexto), fuente, e.episode_id,
                                          e.creado, episodio_a_dict(e))
        rutas[e.episode_id] = ruta
        ensenan[e.episode_id] = (e, contexto)
    p.informe['twin'] = {'episodios': total, 'no_ensenan': dict(no_ensenan), 'con_referencia': len(tabla)}
    if registro:
        en_vista = {eid: f for eid, f in usados.items() if eid in tabla}
        p.informe['twin']['identidad_043'] = {'registradas': len(registro), 'completan': len(usados),
                                              'con_referencia': len(en_vista)}
        if en_vista:
            # Lo deducido viaja con la instantánea, como el complemento: con su origen y su responsable.
            _escribir(p.salida / 'identidad_043.json', dict(sorted(en_vista.items())))
            p.fuentes['identidad_043'] = str(p.salida / 'identidad_043.json')
    return {'rutas': rutas, 'contextos': contextos, 'creados': creados, 'ensenan': ensenan}


def escribir_vista(p: Preparacion, rutas: dict[str, Path]) -> None:
    """050:RF-16: copia, no enlace: la vista no puede dar acceso de escritura a los objetos reales."""
    if not rutas:
        p.pendiente('twin', 'ningún episodio que enseña tiene identidad 043 completa; ver cuarentena')
        return
    vista = p.salida / 'vista_twin'
    for eid, ruta in sorted(rutas.items()):
        destino = vista / 'objetos' / ruta.parent.name / ruta.name
        destino.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ruta, destino)
    p.fuentes['twin'] = str(vista)


# ------------------------------------------------------------------ cabeceras

def _proyectos_de_twin(twin: Path) -> set[str]:
    """Los proyectos de los episodios que pueden enseñar, para declarar solo lo que se consume."""
    from convertersmartgrid.dominio.digital_twin.episode import leer_episodio
    from convertersmartgrid.adaptadores.digital_twin.oraculo import por_que_no_ensena
    proyectos = set()
    for ruta in sorted((twin / 'objetos').glob('*/*.json')):
        try:
            e = leer_episodio(json.loads(ruta.read_text(encoding='utf-8')))
        except ValueError:
            continue
        if por_que_no_ensena(e) is None:
            proyectos.add(str(e.nativo.get('project') or ''))
    return proyectos - {''}


def declarar_series(p: Preparacion, idents, proyecto: str, contextos: list, creados: dict) -> None:
    """050:RF-20/27: el libro de un sistema con el caso base más reciente de su proyecto; sin huellas nuevas."""
    from convertersmartgrid.aplicacion.experimentos import clave_contexto
    propios = [c for c in contextos if c.project == proyecto and c.case_role == 'caso_base']
    if not propios:
        p.apartar('cabeceras', proyecto, 'el proyecto declarado para las series no tiene caso base con identidad 043 completa')
        return
    elegido = max(propios, key=lambda c: creados[clave_contexto(c)])
    for ident in idents:
        p.complemento.setdefault('series', {}).setdefault(ident, clave_contexto(elegido))
    p.informe['series_declaradas'] = {'proyecto': proyecto, 'caso': elegido.case_id, 'contexto': clave_contexto(elegido),
                                      'series': len(idents)}


def _contexto_de_serie(p: Preparacion, ident: str, contextos: list):
    """050:RF-20: la serie se vincula a una identidad 043 única, o se dice por qué no."""
    from convertersmartgrid.aplicacion.demanda_medida import hojas_del_alimentador
    from convertersmartgrid.aplicacion.experimentos import clave_contexto
    declarado = p.complemento['series'].get(ident)
    if declarado is not None:
        candidatos = {clave_contexto(c): c for c in contextos if clave_contexto(c) == declarado}
        if not candidatos:
            return None, f'el complemento declara un contexto que no es de ningún episodio: {declarado}'
    else:
        # La medición es de la red como está: se compara con su caso base, no con un estudio.
        candidatos = {clave_contexto(c): c for c in contextos if c.case_role == 'caso_base'
                      and any(hojas_del_alimentador([ident], f) for f in c.feeders)}
    if len(candidatos) != 1:
        return None, (f'{len(candidatos)} identidades 043 de caso base para la serie; '
                      'se exige una, o declararla en el complemento')
    return next(iter(candidatos.values())), None


def preparar_cabeceras(p: Preparacion, libro: Path, contextos: list, *, zona_horaria: str | None,
                       cadencia_min: int | None, horizontes: str | None, proyecto_series: str | None = None,
                       creados: dict | None = None) -> None:
    """050:RF-11/19/20: una referencia por ventana; lo apartado se reporta con su motivo textual."""
    from convertersmartgrid.adaptadores.digital_twin.temporal_entrenamiento import (
        contenido_de_ventana, series_de_aprendizaje, ventanas_de_aprendizaje)
    p.fuentes['cabeceras'] = str(libro)
    tabla = p.referencias.setdefault('cabeceras', {})
    try:
        series = series_de_aprendizaje(libro, zona_horaria=zona_horaria, cadencia_min=cadencia_min,
                                       horizontes=horizontes)
    except ValueError as exc:
        p.apartar('cabeceras', libro.name, str(exc))
        return
    for apartado in series['apartados']:
        p.apartar('cabeceras', apartado['objetivo'], f'objetivo apartado: {apartado["motivo"]}')
    conjunto = series['conjunto']
    informe = p.informe['cabeceras'] = {
        'series': sorted(conjunto.valores), 'apartados': series['apartados'],
        'guarda_gru': 'muestras_aprendizaje bloquea mientras haya objetivos apartados (050:RF-19)' if series['apartados'] else None}
    if not conjunto.valores:
        return
    informe['por_objetivo'] = cifras_de_ventanas(series, cadencia_min)
    try:
        ventanas = ventanas_de_aprendizaje(series, cadencia_min)
    except ValueError as exc:
        p.apartar('cabeceras', libro.name, str(exc))
        return
    if proyecto_series:
        declarar_series(p, sorted({o.ident for o in conjunto.objetivos.values()}), proyecto_series, contextos, creados or {})
    fuente = _sha(libro)
    sin_contexto = Counter()
    for objetivos in ventanas['partes'].values():
        for nombre, emisiones in objetivos.items():
            contexto, motivo = _contexto_de_serie(p, conjunto.objetivos[nombre].ident, contextos)
            if contexto is None:
                if not sin_contexto[nombre]:
                    p.apartar('cabeceras', nombre, motivo)
                sin_contexto[nombre] += len(emisiones)
                continue
            clave = _anotar_contexto(p, contexto)
            for emision in emisiones:
                registro, contenido = contenido_de_ventana(conjunto, nombre, int(emision),
                    contexto_pasos=series['contexto_pasos'], horizonte_max=series['horizonte_max'])
                tabla[registro] = _referencia(clave, fuente, registro, conjunto.instantes[int(emision)].isoformat(), contenido)
    informe.update(ventanas_con_referencia=len(tabla), ventanas_sin_contexto=dict(sin_contexto))


def cifras_de_ventanas(series: dict, cadencia_min: int) -> dict:
    """Por qué una partición se queda sin ventanas, con cifras: días y emisiones por parte."""
    from convertersmartgrid.adaptadores.digital_twin.evaluacion_temporal import POLITICA_TEMPORAL
    conjunto = series['conjunto']
    try:
        ventanas = conjunto.ventanas_comunes(POLITICA_TEMPORAL, contexto_pasos=series['contexto_pasos'],
            horizonte_max=series['horizonte_max'], paso=60 // cadencia_min)
    except ValueError as exc:
        return {'error': str(exc), 'instantes': len(conjunto.instantes)}
    return {'instantes': len(conjunto.instantes),
            'desde': conjunto.instantes[0].isoformat() if conjunto.instantes else None,
            'hasta': conjunto.instantes[-1].isoformat() if conjunto.instantes else None,
            'emisiones_por_parte': {parte: {n: len(ms) for n, ms in objetivos.items()}
                                    for parte, objetivos in ventanas['partes'].items()},
            'politica_minimos_dias': list(POLITICA_TEMPORAL.minimos)}


# ------------------------------------------------------------------ corpus sellado y evolutivos

def preparar_corpus(p: Preparacion, corpus: Path) -> None:
    """050:RF-11/15/17: cada registro sellado contra su parte; maestro sigue siendo maestro."""
    from convertersmartgrid.aplicacion.asistente.llm_destilacion import PARTICIONES, leer_particion_real
    manifiesto = corpus / 'dataset_manifest.json'
    if not manifiesto.is_file():
        p.pendiente('llm_dataset', f'{corpus}: sin dataset_manifest.json')
        return
    sha = _sha(manifiesto)
    instante = _sellado(manifiesto)
    tabla = p.referencias.setdefault('llm_dataset', {})
    for parte in PARTICIONES:
        try:
            registros, _ = leer_particion_real(corpus, parte)
        except (OSError, ValueError, KeyError) as exc:
            p.apartar('llm_dataset', parte, f'corpus: {exc}')
            continue
        fuente = _sha(corpus / f'{parte}.jsonl')
        for r in registros:
            tabla[r['record_id']] = _referencia(sha, fuente, r['record_id'], instante, r)
    p.documentos['llm_dataset'] = sha
    p.fuentes['llm_dataset'] = str(corpus)
    p.informe['llm_dataset'] = {'con_referencia': len(tabla),
        'instante': {'valor': instante, 'origen': 'fecha de sellado de dataset_manifest.json'}}


def preparar_casos(p: Preparacion, casos: Path, twin: Path | None, rutas: dict[str, Path],
                   ensenan: dict | None = None) -> None:
    """050:RF-13/15: el contexto del caso debe ser el de su episodio; no se acepta otro.

    050:RF-2 (2026-11-24): la partición del caso es la de su episodio en el reparto del gemelo. Con un fichero de casos
    fijo (el del 08-11), el episodio 03bd0 era entrenamiento en la PINN y prueba en evolutivos: una fuga entre familias
    que la preparación no veía. Un caso cuya partición no es la de su episodio, o cuyo episodio no tiene partición en el
    gemelo, se aparta con ese motivo; nunca se reasigna en silencio.
    """
    particiones = _particion_pinn(ensenan) if ensenan else None
    from convertersmartgrid.dominio.digital_twin.episode import leer_episodio
    from convertersmartgrid.aplicacion.experimentos import ContextoExperimento
    dato = json.loads(casos.read_text(encoding='utf-8'))
    if twin is None:
        p.pendiente('evolutivos_casos', 'los casos necesitan el búfer de sus episodios')
        return
    tabla = p.referencias.setdefault('evolutivos_casos', {})
    for caso in dato.get('casos') or ():
        rid, eid = str(caso.get('record_id')), str(caso.get('episode_id'))
        ruta = twin / 'objetos' / eid[:2] / f'{eid}.json'
        if not ruta.is_file():
            p.apartar('evolutivos_casos', rid, f'episodio {eid} ausente del búfer')
            continue
        e = leer_episodio(json.loads(ruta.read_text(encoding='utf-8')))
        try:
            contexto = ContextoExperimento(**caso['contexto_043'])
        except (KeyError, TypeError, ValueError) as exc:
            p.apartar('evolutivos_casos', rid, f'contexto_043 inválido: {exc}')
            continue
        propio = e.contexto_fisico or {}
        distintos = [c for c in ('topology_hash', 'controls_hash', 'scenario_hash', 'case_id', 'case_role')
                     if getattr(contexto, c) != propio.get(c)]
        distintos += [c for c in ('source_run_id', 'source_mode', 'source_fingerprint')
                      if getattr(contexto, c) != e.fuente.get(c)]
        if contexto.project != e.nativo.get('project') or list(contexto.feeders) != list(e.nativo.get('feeders') or ()):
            distintos.append('project/feeders')
        if distintos:
            p.apartar('evolutivos_casos', rid, f'contexto_043 distinto del episodio en {", ".join(distintos)}')
            continue
        if particiones is not None:
            del_gemelo = particiones.get(eid)
            if del_gemelo is None:
                p.apartar('evolutivos_casos', rid, f'el episodio {eid} no tiene partición en el reparto del gemelo')
                continue
            if caso.get('particion') != del_gemelo:
                p.apartar('evolutivos_casos', rid, f"fuga entre familias: el caso es «{caso.get('particion')}» y su episodio "
                                                   f"es «{del_gemelo}» en el reparto del gemelo")
                continue
        tabla[rid] = _referencia(_anotar_contexto(p, contexto), _sha(ruta), eid, e.creado, caso)
        rutas[eid] = ruta
    p.fuentes['evolutivos_casos'] = str(casos)
    p.informe['evolutivos_casos'] = {'con_referencia': len(tabla)}


def _escaleras_de(espacios: list[Path], proyecto: str) -> list[dict]:
    """Resultados de escalera del proyecto, con el plan del mismo nombre, del más antiguo al más reciente."""
    salida = []
    for raiz in espacios:
        for espacio in sorted(p for p in raiz.iterdir() if p.is_dir() and not p.name.startswith('_')):
            for ruta in espacio.glob('runs/*/salida/escalera_datos_*.json'):
                d = json.loads(ruta.read_text(encoding='utf-8'))
                plan = espacio / 'planes' / ruta.name
                if d.get('project') == proyecto and d.get('alimentadores') and plan.is_file():
                    salida.append((ruta.stat().st_mtime, ruta, d, json.loads(plan.read_text(encoding='utf-8'))))
    return [{'ruta': r, 'datos': d, 'plan': q} for _, r, d, q in sorted(salida, key=lambda f: f[0])]


def _sufijo(identidad: str) -> str:
    """El nombre en DIgSILENT de un identificador del grafo: ``…\\17472.ElmTerm`` → ``17472``."""
    return identidad.rsplit('\\', 1)[-1].rsplit('.', 1)[0]


def _parametros_bancos(e, escalera: dict, limites, perfil: dict) -> tuple[dict | None, str | None]:
    from convertersmartgrid.dominio.perfil_empresa import bancos_kvar_por_tension
    nodos = e.topologia['grafo']['nodos']
    por_nombre = {_sufijo(n): n for n in nodos}
    nombres = {b for a in escalera['datos']['alimentadores'].values() for b in (a.get('banco_en') or {}).values()}
    candidatos = sorted(por_nombre[n] for n in nombres if n in por_nombre)
    if not candidatos:
        return None, 'ninguna barra de banco_en de la escalera está en el grafo del episodio'
    tensiones = {nodos[n].get('kv') for n in candidatos}
    from convertersmartgrid.aplicacion import catalogo_obras
    # 118:RF-47, RF-48: el ciclo de aprendizaje toma los bancos de la misma base de obras que la escalera y el oráculo.
    modulos = catalogo_obras.bancos_de_la_base(bancos_kvar_por_tension(perfil),
                                               empresa=catalogo_obras.empresa_del_perfil(perfil)) or {}
    if len(tensiones) != 1 or next(iter(tensiones)) not in modulos:
        return None, f'el perfil no da un único módulo de banco para las tensiones {sorted(map(str, tensiones))}'
    costo = ((perfil.get('escalera') or {}).get('costos_unitarios') or {}).get('bancos')
    if costo is None:
        return None, 'falta el costo por banco en el perfil (escalera.costos_unitarios.bancos): sin él no hay objetivo de inversión'
    return {'candidatos': candidatos, 'kvar_modulo': modulos[next(iter(tensiones))], 'costo_modulo': costo,
            'origen_costo': 'perfil: escalera.costos_unitarios.bancos',
            'tension_min_pu': escalera['plan']['tension_min_pu'], 'tension_max_pu': limites.tension_max_pu}, None


def _parametros_maniobras(e, escalera: dict, limites) -> tuple[dict | None, str | None]:
    por_nombre = {_sufijo(r['id']): r['id'] for r in e.topologia['grafo']['ramas'] if r.get('id')}
    nombres = {x.get('enlace') for a in escalera['datos']['alimentadores'].values() for x in a.get('enlaces') or ()}
    maniobras = sorted(por_nombre[n] for n in nombres if n in por_nombre)
    if not maniobras:
        return None, 'la escalera no trae enlaces de maniobra que estén en el grafo del episodio'
    return {'maniobras': maniobras, 'tension_min_pu': escalera['plan']['tension_min_pu'],
            'tension_max_pu': limites.tension_max_pu}, None


def _normalizacion(e, contexto, problema: str, parametros: dict) -> dict:
    """Ideal físico cero y, de nadir, lo medido en el estado actual o la inversión máxima; nunca un valor a mano."""
    from convertersmartgrid.adaptadores.digital_twin.evolutivo import problema_bancos, problema_maniobras
    from convertersmartgrid.adaptadores.digital_twin.problema_optimizacion import evaluar_vector
    factory = problema_bancos if problema == 'bancos' else problema_maniobras
    prob = factory(e.topologia['grafo'], contexto=contexto, modelo_id='normalizacion', **parametros)
    if problema == 'bancos':
        vector, nadir = {v.nombre: 0 for v in prob.variables}, {}
        nadir['inversion'] = [0, parametros['costo_modulo'] * 3 * len(prob.variables)]
    else:
        estado = {r['id']: bool(r.get('cerrada', True)) for r in e.topologia['grafo']['ramas'] if r.get('id')}
        vector, nadir = {v.nombre: int(estado[v.nombre]) for v in prob.variables}, {}
    medido = evaluar_vector(prob, vector)
    if not medido.get('convergio'):
        raise ValueError('el estado actual no converge en el flujo mallado')
    return {**nadir, 'perdidas_kw': [0, medido['objetivos']['perdidas_kw']]}


def _particion_pinn(ensenan: dict) -> dict[str, str]:
    """050:RF-2: la misma partición de la observación que la vista PINN."""
    from convertersmartgrid.adaptadores.digital_twin.oraculo import muestras_y_particiones
    from convertersmartgrid.adaptadores.digital_twin.buffer import Consulta

    class Lectura:
        def consultar(self, consulta):
            return [e for e, _ in ensenan.values()]
    muestras, ids, grupos = muestras_y_particiones(Lectura(), Consulta())
    identidad = {id(m): i for m, i in zip(muestras, ids, strict=True)}
    nombres = {'validacion': 'seleccion'}
    return {identidad[id(m)]: nombres.get(parte, parte) for parte, ms in grupos.items() for m in ms}


def generar_casos(p: Preparacion, destino: Path, proyectos: list[str], espacios: list[Path], ensenan: dict,
                  perfil_ruta: Path) -> Path | None:
    """050:RF-28: casos con los datos guardados de escalera; a lo que le falta un parámetro se le dice cuál."""
    from convertersmartgrid.adaptadores.digital_twin.integration import limites_combinados, normas_de
    from convertersmartgrid.dominio.perfil_empresa import datos_perfil, estructura_empresa
    perfil = datos_perfil(perfil_ruta)
    particiones = _particion_pinn(ensenan) if ensenan else {}
    casos, informe = [], {}
    for proyecto in proyectos:
        escaleras = _escaleras_de(espacios, proyecto)
        propios = sorted(((eid, e, c) for eid, (e, c) in ensenan.items() if e.nativo.get('project') == proyecto), key=lambda f: f[0])
        fila = informe[proyecto] = {'escaleras': len(escaleras), 'episodios': len(propios), 'casos': 0, 'faltan': []}
        if not escaleras or not propios:
            fila['faltan'].append('sin escaleras guardadas o sin episodios que enseñan con identidad 043')
            continue
        hechos = set()
        for eid, e, contexto in propios:
            limites = limites_combinados(perfil, normas_de(estructura_empresa(), e.nativo['feeders']))
            if limites is None:
                fila['faltan'].append(f'{eid}: el perfil no da la banda de tensión de sus normas')
                continue
            escalera = next((x for x in reversed(escaleras)
                             if set(e.nativo['feeders']) >= set(x['datos']['alimentadores'])), escaleras[-1])
            for problema, (parametros, motivo) in (('bancos', _parametros_bancos(e, escalera, limites, perfil)),
                                                   ('maniobras', _parametros_maniobras(e, escalera, limites))):
                if parametros is None:
                    if motivo and f'{problema}: {motivo}' not in fila['faltan']:
                        fila['faltan'].append(f'{problema}: {motivo}')
                    continue
                parte = particiones.get(eid)
                # Un caso por proyecto, problema y parte: los escenarios de un episodio no añaden red distinta.
                if parte is None or (problema, parte) in hechos:
                    continue
                from dataclasses import asdict
                try:
                    normalizacion = _normalizacion(e, contexto, problema, parametros)
                except ValueError as exc:
                    fila['faltan'].append(f'{problema}: {eid}: {exc}')
                    continue
                casos.append({'record_id': f'{problema}:{eid}', 'episode_id': eid, 'contexto_043': asdict(contexto),
                              'problema': problema, 'particion': parte, 'parametros': parametros, 'normalizacion': normalizacion})
                fila['casos'] += 1
                hechos.add((problema, parte))
    p.informe['casos_generados'] = informe
    if not casos:
        p.pendiente('evolutivos_casos', 'ningún problema tiene todos sus parámetros reales; ver informe.casos_generados')
        return None
    ruta = destino / 'casos_evolutivos.json'
    ruta.write_text(json.dumps({'schema': 'convertersmartgrid-optimization-learning-cases-v1', 'casos': casos},
                               ensure_ascii=False, sort_keys=True, indent=1), encoding='utf-8')
    return ruta


# ------------------------------------------------------------------ escritura

def _escribir(ruta: Path, valor: Any) -> None:
    ruta.write_text(json.dumps(valor, ensure_ascii=False, sort_keys=True, indent=1), encoding='utf-8')


def politica_del_ciclo(semillas: str) -> dict:
    """050:RF-30: la huella 044 de las políticas con que se evalúa: la del agente y la temporal, con sus valores."""
    from convertersmartgrid.adaptadores.digital_twin.evaluacion_temporal import POLITICA_TEMPORAL
    from convertersmartgrid.aplicacion.evaluacion_modelos import PoliticaEvaluacion, huella
    agente = PoliticaEvaluacion(modo='agente', semillas=tuple(int(s) for s in semillas.split(',')))
    miembros = {'agente': agente.hash, 'temporal': POLITICA_TEMPORAL.hash}
    return {'huella': huella(miembros), 'miembros': miembros}


def ordenes(p: Preparacion, args, contexto: Path) -> dict:
    """Las dos órdenes con los mismos parámetros: ``ciclo`` reutiliza la copia de ``congelar``."""
    from convertersmartgrid.aplicacion.aprendizaje_continuo import huella_parametros_ciclo
    fuentes = [a for n, r in sorted(p.fuentes.items()) for a in ('--fuente', f'{n}={r}')]
    parametros = {'semillas': args.semillas, 'zona_horaria': args.zona_horaria, 'cadencia_min': args.cadencia_min,
                  'horizontes': args.horizontes, 'embedding_model': args.embedding_model}
    comunes = ['--contexto', str(contexto), *fuentes]
    extra = [a for k, v in (('--zona-horaria', args.zona_horaria), ('--cadencia-min', args.cadencia_min),
                            ('--horizontes', args.horizontes), ('--semillas', args.semillas),
                            ('--embedding-model', args.embedding_model)) if v is not None for a in (k, str(v))]
    politica = politica_del_ciclo(args.semillas)['huella']
    return {'congelar': ['congelar', *comunes, '--version', f'parametros_ciclo={huella_parametros_ciclo(parametros)}'],
            'ciclo_solo_preparar': ['ciclo', *comunes, *extra, '--familias', 'transformer,clasificador,gru,pinn,evolutivos,embeddings,qlora',
                                    '--politica-hash', politica, '--tiempo-s', '<s>', '--memoria-gib', '<GiB>', '--solo-preparar']}


def preparar(args) -> dict:
    from convertersmartgrid.aplicacion.aprendizaje_continuo import ESQUEMA_PROCEDENCIA, crear_contexto_ciclo
    salida: Path = args.salida
    if args.espacios and args.perfil and args.complemento is None and not args.declarado_por.strip():
        raise ValueError('declare --declarado-por: lo que se completa al preparar tiene responsable')
    # 050:RF-11/12: siempre una carpeta nueva; nada se mezcla con otro ensayo ni con un almacén.
    if salida.exists() and any(salida.iterdir()):
        raise ValueError(f'{salida}: la salida debe ser una carpeta nueva o vacía')
    for ruta in (args.dataset, args.twin, args.llm_dataset, *args.espacios):
        if ruta is not None and salida.resolve().is_relative_to(Path(ruta).resolve()):
            if ruta in args.espacios and _en_carpeta_interna(salida, Path(ruta)):
                # 050:RF-36: la preparación automática vive en ``_asistente/aprendizaje``, dentro de la raíz de
                # espacios; los lectores de espacios saltan las carpetas «_», así que no se lee a sí misma.
                continue
            raise ValueError(f'{salida}: la salida no puede estar dentro de la fuente {ruta}')
    salida.mkdir(parents=True, exist_ok=True)
    complemento = leer_complemento(args.complemento)
    sin_calibracion = {}
    if args.espacios and args.perfil and args.twin is not None and args.complemento is None:
        complemento, sin_calibracion = generar_complemento(_proyectos_de_twin(args.twin), list(args.espacios),
                                                           args.perfil, args.declarado_por)
    p = Preparacion(salida, complemento)
    if sin_calibracion:
        p.informe['proyectos_sin_calibracion'] = sin_calibracion
    motivos = getattr(args, 'motivos_pendientes', None) or {}
    if args.dataset is None:
        p.pendiente('dataset', motivos.get('dataset', 'falta --dataset'))
    else:
        try:
            preparar_dataset(p, args.dataset, list(args.observaciones))
        except ValueError as exc:
            if not getattr(args, 'solo_preparar', False):
                raise
            # 050:RF-32: al preparar el plan, un dataset de otro esquema bloquea sus familias; no se elige otro.
            p.pendiente('dataset', motivo_dataset(args.dataset, exc))
    if args.vocabulario is not None:
        p.fuentes['vocabulario'] = str(args.vocabulario)
    rutas, contextos = {}, []
    if args.twin is None:
        p.pendiente('twin', motivos.get('twin', 'falta --twin'))
    else:
        leido = preparar_twin(p, args.twin)
        rutas, contextos = leido['rutas'], leido['contextos']
    creados = leido['creados'] if args.twin is not None else {}
    if args.cabeceras is None:
        p.pendiente('cabeceras', motivos.get('cabeceras', 'falta --cabeceras'))
    else:
        preparar_cabeceras(p, args.cabeceras, contextos, zona_horaria=args.zona_horaria,
                           cadencia_min=args.cadencia_min, horizontes=args.horizontes,
                           proyecto_series=args.proyecto_series, creados=creados)
    if args.llm_dataset is None:
        p.pendiente('llm_dataset', motivos.get('llm_dataset', 'falta --llm-dataset'))
    else:
        preparar_corpus(p, args.llm_dataset)
    casos = args.casos_evolutivos
    if casos is None and args.proyecto_casos and args.twin is not None:
        casos = generar_casos(p, salida, list(args.proyecto_casos), list(args.espacios), leido['ensenan'], args.perfil)
    elif casos is None:
        p.pendiente('evolutivos_casos', motivos.get(
            'evolutivos_casos', 'falta --casos-evolutivos o --proyecto-casos: no hay casos declarados'))
    if casos is not None:
        preparar_casos(p, casos, args.twin, rutas, leido['ensenan'] if args.twin is not None else None)
    if args.referencia_pinn is not None:
        p.fuentes['referencia_pinn'] = str(args.referencia_pinn)
    if args.twin is not None:
        escribir_vista(p, rutas)
    procedencia = salida / 'procedencia.json'
    _escribir(procedencia, {'schema': ESQUEMA_PROCEDENCIA, 'referencias': p.referencias})
    p.fuentes['procedencia'] = str(procedencia)
    contexto = crear_contexto_ciclo(p.proyectos, documentos=p.documentos) if p.documentos else (
        crear_contexto_ciclo(p.proyectos) if p.proyectos else None)
    ruta_contexto = salida / 'contexto_ciclo.json'
    if contexto is not None:
        _escribir(ruta_contexto, contexto)
    _escribir(salida / 'cuarentena.json', p.cuarentena)
    if p.complemento.get('proyectos') or p.complemento.get('series'):
        # Se congela: lo declarado viaja con la instantánea, con su responsable.
        _escribir(salida / 'complemento.json', p.complemento)
        p.fuentes['complemento'] = str(salida / 'complemento.json')
    resumen = {'schema': 'convertersmartgrid-learning-preparation-v1', 'fuentes': p.fuentes,
               'pendientes': p.pendientes, 'informe': p.informe,
               'referencias': {f: len(t) for f, t in p.referencias.items()},
               'proyectos_043': len(p.proyectos), 'documentos': sorted(p.documentos),
               'cuarentena': dict(Counter(f['fuente'] for f in p.cuarentena)),
               'contexto_hash': contexto['contexto_hash'] if contexto else None,
               'politica': politica_del_ciclo(args.semillas),
               'ordenes': ordenes(p, args, ruta_contexto) if contexto else None,
               'entrenamiento_ejecutado': False}
    _escribir(salida / 'preparacion.json', resumen)
    return resumen


# ------------------------------------------------------------------ plan del ciclo (050:RF-32 a RF-35)

#: La fuente cuyas referencias enseñan a cada familia.
PRINCIPAL = {'transformer': 'dataset', 'clasificador': 'dataset', 'embeddings': 'dataset', 'gru': 'cabeceras',
             'pinn': 'twin', 'evolutivos': 'evolutivos_casos', 'qlora': 'llm_dataset'}
ESQUEMA_PREPARACION_PLAN = 'convertersmartgrid-learning-plan-preparation-v1'


def motivo_dataset(dataset: Path, exc: Exception) -> str:
    """050:RF-33: por qué el dataset no sirve y qué otras versiones hay junto a él, sin escoger ninguna."""
    from convertersmartgrid.aplicacion.asistente.dataset_entrenamiento import ESQUEMA_DATASET
    otras = []
    for carpeta in sorted(dataset.parent.glob('dataset*')):
        if carpeta == dataset or not (carpeta / 'manifest.json').is_file():
            continue
        try:
            esquema = json.loads((carpeta / 'manifest.json').read_text(encoding='utf-8')).get('schema')
        except (OSError, ValueError, AttributeError):
            continue
        if esquema == ESQUEMA_DATASET:
            otras.append(carpeta.name)
    texto = f'{dataset} no se lee como dataset v2: {exc}'
    if otras:
        texto += (f'; en el almacén hay otras versiones v2 ({", ".join(otras)}), que solo entran si se declaran '
                  'con --dataset tras revisar su contenido')
    return texto


def fuentes_del_almacen(args) -> None:
    """050:RF-32: lo que no se declara se busca en su sitio del almacén; lo que no está ahí queda pendiente."""
    almacen = getattr(args, 'almacen', None)
    if almacen is None:
        return
    almacen = Path(almacen)
    from convertersmartgrid.dominio.runtime_paths import ruta_vecina

    def pieza(*destino):                     # 065:RF-29: cada pieza en su tipo; con --almacen a mano, junto a él
        return ruta_vecina(almacen, ('_asistente',), destino)

    if args.dataset is None and pieza('_asistente', 'dataset').is_dir():
        args.dataset = pieza('_asistente', 'dataset')
    if not args.observaciones:
        args.observaciones = [r for r in (almacen / 'ejemplos.jsonl', almacen / 'informes.jsonl') if r.is_file()]
    if args.vocabulario is None and (almacen / 'vocabulario.json').is_file():
        args.vocabulario = almacen / 'vocabulario.json'
    twin = pieza('_digital_twin')
    if args.twin is None and (twin / 'objetos').is_dir():
        args.twin = twin
    if getattr(args, 'raiz', None) is None:
        args.raiz = pieza('_asistente', 'aprendizaje')


def _revision() -> str | None:
    import subprocess
    try:
        r = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=REPO, capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        return None
    return (r.stdout.strip() or None) if r.returncode == 0 else None


def matriz_por_familia(resumen: dict, familias: list[str], datasets: dict, recursos: dict,
                       revision: str | None) -> dict:
    """050:RF-34 (D7): por familia, dataset con huella, contexto, referencias, recursos y motivo de bloqueo."""
    from convertersmartgrid.dominio.contratos_aprendizaje import FUENTES_POR_FAMILIA, ORDEN_MODELOS
    fuentes, pendientes = resumen['fuentes'], resumen['pendientes']
    informe_dataset = resumen['informe'].get('dataset') or {}
    matriz = {}
    for familia in ORDEN_MODELOS:
        motivos = []
        for nombre in FUENTES_POR_FAMILIA[familia]:
            if nombre not in fuentes:
                motivos.append(f'falta la fuente {nombre}: '
                               f'{(pendientes.get(nombre) or {}).get("motivo") or "no se declaró ni está en el almacén"}')
        principal = PRINCIPAL[familia]
        referencias = resumen['referencias'].get(principal, 0)
        if principal in fuentes and not referencias:
            motivos.append(f'ningún registro de {principal} tiene procedencia demostrable; ver cuarentena.json')
        if familia == 'clasificador' and informe_dataset.get('sin_informes'):
            motivos.append(informe_dataset['sin_informes'])
        if familia == 'embeddings' and 'dataset' in fuentes and 'retrieval_train' not in informe_dataset:
            motivos.append('el dataset no da consultas de recuperación de entrenamiento; ver cuarentena.json')
        matriz[familia] = {
            'estado': 'bloqueado_por_datos' if motivos else 'listo_para_preflight', 'en_plan': familia in familias,
            'fuentes': {n: (datasets.get(n) or {}).get('huella') for n in FUENTES_POR_FAMILIA[familia]},
            'referencias': referencias, 'cuarentena': resumen['cuarentena'].get(principal, 0),
            'contexto_hash': resumen['contexto_hash'],
            'particiones': 'las fija el preflight del ciclo sobre la instantánea congelada',
            'recursos': recursos, 'revision_codigo': revision, 'motivos': motivos}
    return matriz


def plan_desde_preparacion(resumen: dict, args, salida: Path) -> dict:
    """050:RF-32: el plan con lo preparado y lo declarado; lo no declarado queda vacío para que se diga."""
    from convertersmartgrid.aplicacion.aprendizaje_continuo import ESQUEMA_PLAN, huella_fuente
    from convertersmartgrid.dominio.contratos_aprendizaje import ORDEN_MODELOS, puertas_de_familia
    familias = ([f.strip() for f in args.familias.split(',') if f.strip()] if args.familias
                else list(ORDEN_MODELOS))
    fuentes = {n: str(Path(r).resolve()) for n, r in sorted(resumen['fuentes'].items())}
    datasets = {n: huella_fuente(r) for n, r in fuentes.items() if Path(r).exists()}
    recursos = {'tiempo_s': args.tiempo_s, 'memoria_gib': args.memoria_gib, 'usa_gpu': not args.sin_gpu}
    contexto = salida / 'contexto_ciclo.json'
    parametros = {k: v for k, v in (('semillas', args.semillas), ('zona_horaria', args.zona_horaria),
                                    ('cadencia_min', args.cadencia_min), ('horizontes', args.horizontes),
                                    ('embedding_model', args.embedding_model)) if v is not None}
    return {'schema': ESQUEMA_PLAN, 'workspace_id': args.workspace_id or '',
            'raiz': str(Path(args.raiz).resolve()) if args.raiz else '',
            'contexto': str(contexto.resolve()) if contexto.is_file() else '',
            'fuentes': fuentes, 'familias': familias, 'politica_hash': resumen['politica']['huella'],
            'tiempo_s': args.tiempo_s, 'memoria_gib': args.memoria_gib, 'usa_gpu': not args.sin_gpu,
            'parametros': parametros, 'datasets': datasets,
            'puertas': {f: list(puertas_de_familia(f)) for f in familias if f in ORDEN_MODELOS},
            'matriz': matriz_por_familia(resumen, familias, datasets, recursos, _revision())}


def _escribir_plan(ruta: Path, plan: dict) -> None:
    """Escritura en sitio: un fichero temporal en la misma carpeta y ``os.replace``; nada más se toca."""
    import os
    import tempfile
    ruta.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f'.{ruta.name}.', suffix='.tmp', dir=ruta.parent)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            f.write(json.dumps(plan, ensure_ascii=False, sort_keys=True, indent=1) + '\n')
        os.replace(tmp, ruta)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def solo_preparar(args) -> tuple[int, dict]:
    """050:RF-32 a RF-35: manifiestos en ``--salida`` y plan validado en ``--plan-salida``; sin congelar ni entrenar.

    El plan solo se escribe si ``validar_plan_ciclo`` no encuentra nada que falte; si falta algo, se dice todo
    y no se escribe ningún plan, para que la vigilancia no encole uno incompleto.
    """
    from convertersmartgrid.aplicacion.aprendizaje_continuo import validar_plan_ciclo
    if args.plan_salida is None:
        raise ValueError('declare --plan-salida: la ruta donde se escribe el plan del ciclo')
    plan_salida = Path(args.plan_salida)
    fuentes_del_almacen(args)
    for ruta in (args.dataset, args.twin, args.llm_dataset, args.cabeceras):
        if ruta is not None and plan_salida.resolve().is_relative_to(Path(ruta).resolve()):
            raise ValueError(f'{plan_salida}: el plan no puede escribirse dentro de la fuente {ruta}')
    resumen = preparar(args)
    plan = plan_desde_preparacion(resumen, args, Path(args.salida))
    omitidas = omitir_bloqueadas(plan) if getattr(args, 'omitir_bloqueadas', False) else {}
    faltan = validar_plan_ciclo(plan)
    if omitidas and not plan['familias']:
        faltan.append('Ninguna familia tiene todavía datos con procedencia para entrenar; ver «omitidas».')
    if not faltan:
        _escribir_plan(plan_salida, plan)
    informe = {'schema': ESQUEMA_PREPARACION_PLAN, 'plan_escrito': None if faltan else str(plan_salida),
               'faltan': faltan, 'omitidas': omitidas, 'matriz': plan['matriz'], 'plan': plan,
               'pendientes': resumen['pendientes'], 'entrenamiento_ejecutado': False}
    return (2 if faltan else 0), informe


def omitir_bloqueadas(plan: dict) -> dict[str, list[str]]:
    """050:RF-41: las familias bloqueadas por datos salen del plan con su motivo y el plan sigue con las demás.

    Hasta el 27-11 una sola familia sin fuente dejaba sin plan a las siete, y la vigilancia no entrenaba ninguna.
    Las puertas de las que quedan no cambian (RF-45): solo se quitan las de las familias que no entran.
    """
    omitidas = {f: list(plan['matriz'][f]['motivos']) or ['bloqueada por datos']
                for f in plan['familias'] if plan['matriz'][f]['estado'] != 'listo_para_preflight'}
    plan['familias'] = [f for f in plan['familias'] if f not in omitidas]
    plan['puertas'] = {f: v for f, v in plan['puertas'].items() if f not in omitidas}
    for familia, fila in plan['matriz'].items():
        fila['en_plan'] = familia in plan['familias']
    return omitidas


# ------------------------------------------------------------------ preparación automática (050:RF-36 a RF-41)

#: 050:RF-39: el criterio común de cabeceras es de 15 minutos (``objetivos_del_ciclo``), y con 15 minutos
#: (1, 4, 96) son 15 min, 1 h y 1 día (046:RF-4); otra cadencia exigiría que alguien declare sus horizontes.
CADENCIA_AUTOMATICA = 15
HORIZONTES_AUTOMATICOS = '1,4,96'
#: 050:RF-39: dónde busca la preparación automática el corpus generativo sellado, dentro del almacén.
CORPUS_DEL_ALMACEN = 'corpus_llm'
#: 050:RF-25: lo que completa la preparación automática también tiene responsable, y es este.
DECLARADO_POR_AUTOMATICO = 'vigilancia de la web (preparación automática del plan, 050:RF-36)'


def _en_carpeta_interna(salida: Path, raiz: Path) -> bool:
    """Si ``salida`` cuelga de una carpeta «_» de ``raiz`` (``_asistente``…), que los lectores de espacios saltan."""
    partes = salida.resolve().relative_to(raiz.resolve()).parts
    return bool(partes) and partes[0].startswith('_')


def construir_dataset_v2(almacen: Path, twin: Path, web: Path, destino: Path) -> dict:
    """050:RF-38: un dataset v2 nuevo con lo que hay hoy en el almacén, sin escribir en él.

    ``tools/construir_dataset_entrenamiento.py`` además importa el historial al buzón y guarda el candidato de
    acciones en el almacén: es la orden del operador. Aquí solo se lee: el 27-11 ``_asistente/dataset`` era v1 y
    bloqueaba el Transformer, el clasificador y los embeddings aunque había 45 órdenes nuevas.
    """
    from convertersmartgrid.aplicacion.asistente.dataset_entrenamiento import (
        construir_dataset, escribir_particiones, particionar_dataset)
    normativa = almacen / 'normativa'
    hecho = construir_dataset(almacen, twin, raiz_web=web if web.is_dir() else None,
                              raiz_normativa=normativa if normativa.is_dir() else None)
    manifiesto = escribir_particiones(particionar_dataset(hecho.registros), destino)
    return {'destino': str(destino), 'particiones': {k: v['count'] for k, v in manifiesto['partitions'].items()},
            'calidades': dict(sorted(hecho.inventario.items()))}


def _proyectos_con_escalera(carpeta_espacio: Path) -> list[str]:
    """050:RF-39: los proyectos del espacio con una escalera guardada y su plan, que dan casos evolutivos."""
    proyectos = set()
    for ruta in carpeta_espacio.glob('runs/*/salida/escalera_datos_*.json'):
        try:
            d = json.loads(ruta.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
        if d.get('project') and d.get('alimentadores') and (carpeta_espacio / 'planes' / ruta.name).is_file():
            proyectos.add(str(d['project']))
    return sorted(proyectos)


def fuentes_automaticas(args) -> dict:
    """050:RF-36 a RF-40: lo que la preparación automática elige, y por qué, sin pedir nada al operador.

    Deja ``args`` como si el operador lo hubiera declarado: el resto de la preparación y la validación del plan son
    las mismas (RF-32, RF-33). Lo que no hay se anota en ``args.motivos_pendientes`` con lo que falta.
    """
    from convertersmartgrid.aplicacion.aprendizaje_continuo import PRESUPUESTO_AUTOMATICO, espacio_mas_reciente
    from convertersmartgrid.dominio.perfil_empresa import datos_perfil, ruta_perfil_activo
    if args.almacen is None:
        raise ValueError('declare --almacen: la preparación automática lee el almacén del asistente')
    almacen = Path(args.almacen)
    from convertersmartgrid.dominio.runtime_paths import ESPACIOS, ruta_vecina

    web = ruta_vecina(almacen, ('_asistente',), (ESPACIOS,))                     # 065:RF-29
    raiz_prep = Path(args.salida)
    if raiz_prep.exists() and any(raiz_prep.iterdir()):
        raise ValueError(f'{raiz_prep}: la preparación automática va en una carpeta nueva')
    motivos = args.motivos_pendientes = {}
    eleccion: dict[str, Any] = {}
    if args.workspace_id:
        eleccion['espacio'] = {'id': args.workspace_id, 'origen': 'última corrida por la web'}
    else:
        args.workspace_id = espacio_mas_reciente(web)
        eleccion['espacio'] = {'id': args.workspace_id, 'origen': 'espacio guardado más recientemente'}
    args.salida = raiz_prep / 'manifiestos'
    twin = ruta_vecina(almacen, ('_asistente',), ('_digital_twin',))
    if args.dataset is None:
        args.dataset = raiz_prep / 'dataset_v2'
        eleccion['dataset'] = construir_dataset_v2(almacen, twin, web, args.dataset)
    perfil = Path(args.perfil) if args.perfil else ruta_perfil_activo()
    datos = datos_perfil(perfil) if perfil.is_file() else {}
    args.perfil = perfil if perfil.is_file() else None
    carpeta = web / str(args.workspace_id or '')
    estado = {}
    if args.workspace_id and (carpeta / 'workspace.json').is_file():
        try:
            estado = json.loads((carpeta / 'workspace.json').read_text(encoding='utf-8'))
        except (OSError, ValueError):
            estado = {}
    # La medición de cabecera del espacio, si es un libro y se sabe su zona horaria.
    cabecera = ((estado.get('demanda') or {}).get('cabecera') or {}) if isinstance(estado, dict) else {}
    zona = args.zona_horaria or datos.get('zona_horaria')
    if args.cabeceras is None:
        ruta = Path(str(cabecera.get('path') or ''))
        if not cabecera.get('path'):
            motivos['cabeceras'] = f'el espacio {args.workspace_id} no tiene medición de cabecera cargada'
        elif not ruta.is_file():
            libros = cabecera.get('libros') or []
            motivos['cabeceras'] = (f'la medición de cabecera del espacio es una carpeta de {len(libros)} libros y el '
                                    'ciclo aprende de un libro: declare cuál con --cabeceras'
                                    if ruta.is_dir() else f'no se encuentra la medición de cabecera del espacio: {ruta}')
        elif not zona:
            motivos['cabeceras'] = ('el perfil de la empresa no declara su zona horaria (zona_horaria), y la de las '
                                    'medidas no se supone')
        else:
            args.cabeceras = ruta
    if args.cabeceras is not None:
        args.zona_horaria = zona
        args.cadencia_min = args.cadencia_min or CADENCIA_AUTOMATICA
        args.horizontes = args.horizontes or HORIZONTES_AUTOMATICOS
    # Casos evolutivos de las escaleras guardadas de los proyectos del espacio, con el perfil vigente.
    if args.casos_evolutivos is None and not args.proyecto_casos:
        proyectos = _proyectos_con_escalera(carpeta) if args.workspace_id else []
        if not proyectos:
            motivos['evolutivos_casos'] = f'el espacio {args.workspace_id} no tiene escaleras de obras guardadas'
        elif args.perfil is None:
            motivos['evolutivos_casos'] = 'sin perfil de la empresa no se sacan los parámetros de los casos'
        else:
            args.proyecto_casos = proyectos
    if args.perfil is not None and not args.espacios:
        # Calibraciones y escaleras se leen de todos los espacios, por el nombre del proyecto (RF-25, RF-28).
        args.espacios = [web]
        args.declarado_por = args.declarado_por or DECLARADO_POR_AUTOMATICO
    if args.llm_dataset is None:
        corpus = ruta_vecina(almacen, ('_asistente',), ('_asistente', CORPUS_DEL_ALMACEN))   # 065:RF-28: rag/
        if (corpus / 'dataset_manifest.json').is_file():
            args.llm_dataset = corpus
        else:
            motivos['llm_dataset'] = f'no hay corpus generativo sellado en el almacén ({CORPUS_DEL_ALMACEN}/)'
    if not (twin / 'objetos').is_dir():
        motivos['twin'] = 'el gemelo digital todavía no tiene episodios capturados'
    # 050:RF-40: el presupuesto por defecto declarado, salvo que se dé otro.
    args.tiempo_s = args.tiempo_s or PRESUPUESTO_AUTOMATICO['tiempo_s']
    args.memoria_gib = args.memoria_gib or PRESUPUESTO_AUTOMATICO['memoria_gib']
    args.sin_gpu = args.sin_gpu or not PRESUPUESTO_AUTOMATICO['usa_gpu']
    args.omitir_bloqueadas = True
    eleccion.update(presupuesto={'tiempo_s': args.tiempo_s, 'memoria_gib': args.memoria_gib,
                                 'usa_gpu': not args.sin_gpu},
                    cabeceras=str(args.cabeceras) if args.cabeceras else None,
                    proyectos_casos=list(args.proyecto_casos), corpus=str(args.llm_dataset) if args.llm_dataset else None,
                    perfil=str(args.perfil) if args.perfil else None, sin_fuente=dict(motivos))
    return eleccion


def automatico(args) -> tuple[int, dict]:
    """050:RF-36: prepara el plan sin que nadie lo declare y, si sale, lo marca como preparado por el sistema."""
    from convertersmartgrid.aplicacion.aprendizaje_continuo import marcar_plan_automatico
    if args.plan_salida is None:
        raise ValueError('declare --plan-salida: la ruta donde se escribe el plan del ciclo')
    raiz_prep = Path(args.salida)
    eleccion = fuentes_automaticas(args)
    rc, informe = solo_preparar(args)
    informe.update(automatico=True, preparacion=str(raiz_prep), **eleccion)
    if rc == 0:
        marcar_plan_automatico(args.plan_salida, preparacion=str(raiz_prep), espacio=eleccion['espacio'],
                               familias=informe['plan']['familias'], omitidas=informe['omitidas'])
    return rc, informe


def main(argv=None) -> int:
    a = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    a.add_argument('--salida', type=Path, required=True, help='Carpeta nueva; datos de la distribuidora, fuera de git')
    a.add_argument('--dataset', type=Path, help='Dataset v2 con manifest.json')
    a.add_argument('--observaciones', type=Path, action='append', default=[],
                   help='JSONL original de órdenes o informes con texto y fecha; repetible')
    a.add_argument('--vocabulario', type=Path)
    a.add_argument('--twin', type=Path, help='Búfer del gemelo, con objetos/; solo se lee')
    a.add_argument('--cabeceras', type=Path, help='Libro de medición de cabecera')
    a.add_argument('--llm-dataset', type=Path, help='Corpus generativo sellado')
    a.add_argument('--casos-evolutivos', type=Path, help='Manifiesto de casos de optimización')
    a.add_argument('--referencia-pinn', type=Path, help='Referencia sellada del conjunto previo de la PINN')
    a.add_argument('--complemento', type=Path, help=f'JSON {ESQUEMA_COMPLEMENTO}: {", ".join(CAMPOS_COMPLEMENTO)} por proyecto y series')
    a.add_argument('--espacios', type=Path, action='append', default=[],
                   help='Raíz de espacios de la web, para leer calibraciones y escaleras; repetible; solo se lee')
    a.add_argument('--perfil', type=Path, help='Perfil vigente: huella declarada y parámetros de los casos')
    a.add_argument('--declarado-por', default='', help='Responsable del complemento que se genera con --espacios y --perfil')
    a.add_argument('--proyecto-series', help='Proyecto del sistema del libro: su último caso base da el contexto de las series')
    a.add_argument('--proyecto-casos', action='append', default=[], help='Proyecto cuyas escaleras generan casos evolutivos; repetible')
    a.add_argument('--zona-horaria')
    a.add_argument('--cadencia-min', type=int)
    a.add_argument('--horizontes', help='Horizontes en pasos, separados por coma')
    a.add_argument('--semillas', default=SEMILLAS)
    a.add_argument('--embedding-model', default=MODELO_EMBEDDINGS)
    plan = a.add_argument_group('plan del ciclo (050:RF-32 a RF-35)')
    plan.add_argument('--solo-preparar', action='store_true',
                      help='Prepara y valida el plan del ciclo sin congelar ni entrenar; lo escribe solo en --plan-salida')
    plan.add_argument('--almacen', type=Path, help='Datos del asistente (_asistente): fuentes no declaradas; solo se lee')
    plan.add_argument('--plan-salida', type=Path, help='Ruta del plan.json; solo se escribe si está completo')
    plan.add_argument('--workspace-id', help='Espacio de trabajo del ciclo; no se deduce')
    plan.add_argument('--raiz', type=Path, help='Carpeta de aprendizaje del ciclo; por defecto <almacen>/aprendizaje')
    plan.add_argument('--familias', help='Familias del plan, separadas por coma; por defecto las siete')
    plan.add_argument('--tiempo-s', type=float, help='Tiempo máximo del ciclo, en segundos')
    plan.add_argument('--memoria-gib', type=float, help='Memoria máxima del ciclo, en GiB')
    plan.add_argument('--sin-gpu', action='store_true', help='El ciclo no usa la GPU')
    plan.add_argument('--automatico', action='store_true',
                      help='Lo que hace la vigilancia de la web: elige espacio, fuentes y presupuesto, reconstruye el '
                           'dataset v2 en --salida y omite las familias sin datos, con su motivo')
    plan.add_argument('--informe', type=Path, help='Dónde dejar además el informe JSON de la preparación')
    args = a.parse_args(argv)
    try:
        if args.solo_preparar or args.automatico:
            rc, informe = automatico(args) if args.automatico else solo_preparar(args)
            texto = json.dumps(informe, ensure_ascii=False, indent=1, default=str)
            if args.informe is not None:
                args.informe.parent.mkdir(parents=True, exist_ok=True)
                args.informe.write_text(texto + '\n', encoding='utf-8')
            print(texto)
            return rc
        resumen = preparar(args)
    except (OSError, ValueError) as exc:
        print(f'error: {exc}', file=sys.stderr)
        return 1
    print(json.dumps(resumen, ensure_ascii=False, indent=1))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

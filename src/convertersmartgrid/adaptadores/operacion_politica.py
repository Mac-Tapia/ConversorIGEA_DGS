"""La política que opera el conversor: sus datos, su entrenamiento, su examen y lo que propone (spec 114, RF-180 a RF-186).

Aprende en ``operacion_entorno`` y propone aquí el paso siguiente de un espacio de trabajo real. No ejecuta nada: lo que
propone pasa por el plan del asistente, que espera al operador.
"""
from __future__ import annotations

import json
from collections.abc import Callable, Iterable, Mapping
from dataclasses import replace
from pathlib import Path
from statistics import median
from typing import Any

import numpy as np

from ..aplicacion.asistente.tareas import EFECTOS, ESCRIBE, LICENCIA, TAREAS
from ..dominio import operacion_conversor as oc
from ..dominio.dec_pomdp_conversor import CORRECCIONES
from ..dominio.episodios_conversor import modulo_de_tipo
from ..dominio.util import publicar_duradero, write_json_atomic
from . import operacion_entorno as oe
from .masac_politica import MASAC, ConfigMASAC, cargar_masac, entrenar_masac, guardar_masac

ESQUEMA_DATOS = 'csg-agente-operacion-v1'
ARCHIVO_DATOS, ARCHIVO_TRABAJOS = 'operacion.json', 'trabajos.jsonl'
#: Ajustes elegidos el 2026-12-30 en CPU entre ocho, con dos semillas y solo encargos de entrenamiento: sin las
#: demostraciones en cada lote, una de cada dos se hundía al explorar.
CONFIG = ConfigMASAC(episodios=3000, lote=512, descuento=0.99, tasa_actor=1e-3, tasa_critico=1e-3, tasa_alfa=1e-3,
                     tau=0.02, entropia_objetivo=0.03, actualizaciones_por_paso=1, pasos_por_actualizacion=8, inicio=256, calentamiento=800,
                     parte_previas=0.5, peso_imitacion=0.02, evaluar_cada=250)
DEMOSTRACIONES = 300
#: Tres series de semillas que no se cruzan: con unas se elige la mejor política y con otras se examina.
SEMILLAS_VALIDACION, SEMILLAS_EXAMEN, SEMILLAS_DEMOSTRACION = 2_000_000, 1_000_000, 5_000_000


class OperacionError(ValueError):
    """La política o sus datos no sirven aquí; el texto dice por qué."""


# ------------------------------------------------------------------ datos (RF-183)
def datos_de_trabajos(filas: Iterable[Mapping[str, Any]]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Lo que miden los trabajos terminados de la web: cuánto tarda cada módulo y cómo terminó. Salen el módulo, el estado,
    el síntoma y los segundos; ni el error, ni los parámetros, ni el espacio, que llevan nombres."""
    salida, duraciones = [], {}
    for f in filas:
        modulo = modulo_de_tipo(str(f.get('kind') or ''))
        if modulo not in oc.MODULOS_DEL_AGENTE:
            continue
        estado, segundos = str(f.get('status') or ''), f.get('duracion_s')
        medido = isinstance(segundos, (int, float)) and segundos > 0
        if estado == 'done' and medido:
            duraciones.setdefault(modulo, []).append(float(segundos))
        salida.append({'modulo': modulo, 'estado': estado,
                       'sintoma': oc.sintoma_de(str(f.get('error') or '')) if estado == 'failed' else None,
                       'segundos': round(float(segundos), 1) if medido else None})
    return {'schema': ESQUEMA_DATOS, 'huella': oc.huella_de_operacion(), 'trabajos': len(salida),
            'fallidos': sum(x['estado'] == 'failed' for x in salida),
            'duraciones': {m: {'mediana_s': round(median(v), 1), 'trabajos': len(v)}
                           for m, v in sorted(duraciones.items())}}, salida


def leer_jsonl(ruta: Path) -> list[dict[str, Any]]:
    """Las líneas legibles: un corte de luz deja la última a medias y no debe dejar al agente sin datos."""
    salida = []
    for linea in ruta.read_text(encoding='utf-8', errors='replace').splitlines() if ruta.is_file() else []:
        try:
            fila = json.loads(linea)
        except ValueError:
            continue
        if isinstance(fila, dict):
            salida.append(fila)
    return salida


def preparar(registro: Path, destino: Path) -> dict[str, Any]:
    datos, filas = datos_de_trabajos(leer_jsonl(registro))
    if not filas:
        raise OperacionError('no hay trabajos terminados de los módulos que opera el agente')
    destino.mkdir(parents=True, exist_ok=True)
    write_json_atomic(destino / ARCHIVO_DATOS, datos)
    publicar_duradero(destino / ARCHIVO_TRABAJOS, ''.join(json.dumps(f, ensure_ascii=False) + '\n' for f in filas))
    return datos


def parametros_de_carpeta(carpeta: Path) -> oe.ParametrosOperacion:
    datos = json.loads((carpeta / ARCHIVO_DATOS).read_text(encoding='utf-8'))
    if datos.get('schema') != ESQUEMA_DATOS or datos.get('huella') != oc.huella_de_operacion():
        raise OperacionError('los datos se prepararon con otras tareas, módulos o fallos que los de este código')
    return oe.parametros_de(datos)


# ------------------------------------------------------------------ entrenamiento y examen
def entrenar(p: oe.ParametrosOperacion, cfg: ConfigMASAC, carpeta: Path, *, dispositivo: str = 'cpu',
             metricas: Path | None = None, encargos: int = 100,
             al_episodio: Callable[[int, int], None] | None = None) -> dict[str, Any]:
    """114:RF-180: MASAC en encargos sorteados; la mejor política se elige en otros encargos de entrenamiento, nunca en los
    reservados para el examen."""
    ent = oe.EntornoOperacion(p)
    cfg = replace(cfg, escalar_recompensa=False)
    semillas = range(SEMILLAS_VALIDACION, SEMILLAS_VALIDACION + encargos)
    agente, curva = entrenar_masac(
        ent, cfg, al_episodio, dispositivo, metricas,
        previas=oe.demostraciones(ent, range(SEMILLAS_DEMOSTRACION, SEMILLAS_DEMOSTRACION + DEMOSTRACIONES),
                                  descuento=cfg.descuento),
        evaluar=lambda ag: oe.evaluar(ent, oe.politica(ent, ag), semillas))
    validacion = _sin_filas(oe.evaluar(ent, oe.politica(ent, agente), semillas))
    guardar_masac(carpeta, agente, tarea='operacion', huella_operacion=oc.huella_de_operacion(),
                  parametros=oe.como_dict(p), validacion=validacion, episodios=len(curva))
    return {'episodios': len(curva), 'mejor': getattr(agente, 'mejor', None), 'validacion': validacion}


def cargar(carpeta: Path) -> tuple[MASAC, dict[str, Any]]:
    manifiesto = json.loads((carpeta / 'modelo.json').read_text(encoding='utf-8'))
    if manifiesto.get('huella_operacion') != oc.huella_de_operacion():
        raise OperacionError('la política aprendió otras tareas, módulos o fallos que los de este código: '
                             'hay que volver a entrenarla')
    return cargar_masac(carpeta), manifiesto


def _sin_filas(r: Mapping[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in r.items() if k != 'retornos'}


def _diferencia(a: Mapping[str, Any], b: Mapping[str, Any]) -> dict[str, float]:
    """La diferencia media de retorno en los mismos encargos y su intervalo del 95 %."""
    d = np.asarray(a['retornos']) - np.asarray(b['retornos'])
    margen = 1.96 * float(d.std(ddof=1)) / len(d) ** 0.5
    return {'media': float(d.mean()), 'desde': float(d.mean()) - margen, 'hasta': float(d.mean()) + margen}


def examinar(carpeta: Path, p: oe.ParametrosOperacion | None = None, *, encargos: int = 300) -> dict[str, Any]:
    """114:RF-181, RF-184: en encargos con combinaciones que no entrenó, frente a lo que hace hoy el conversor y frente a
    diagnosticar siempre antes. Pasa si no deja más encargos sin resolver que ninguna, gana en retorno a la primera y no
    pierde frente a la segunda, que es una regla de una línea y no pide entrenar nada."""
    agente, manifiesto = cargar(carpeta)
    p = p or oe.parametros_de_manifiesto(manifiesto['parametros'])
    ent = oe.EntornoOperacion(p, examen=True)
    semillas = range(SEMILLAS_EXAMEN, SEMILLAS_EXAMEN + encargos)
    medidas = {'agente': oe.evaluar(ent, oe.politica(ent, agente), semillas),
               'secuencia': oe.evaluar(ent, oe.regla(ent, diagnostica=False), semillas),
               'diagnostica_antes': oe.evaluar(ent, oe.regla(ent, diagnostica=True), semillas)}
    frente = {k: _diferencia(medidas['agente'], medidas[k]) for k in ('secuencia', 'diagnostica_antes')}
    motivos = []
    mejor_exito = max(medidas['secuencia']['exito'], medidas['diagnostica_antes']['exito'])
    if medidas['agente']['exito'] < mejor_exito:
        motivos.append(f"resuelve el {medidas['agente']['exito']:.1%} de los encargos y las reglas el {mejor_exito:.1%}")
    if frente['secuencia']['desde'] <= 0:
        motivos.append('no gana a la secuencia actual del conversor')
    if frente['diagnostica_antes']['hasta'] < 0:
        motivos.append('pierde frente a diagnosticar siempre antes de corregir')
    return {'pasa': not motivos, 'motivos': motivos, 'encargos': encargos, 'frente_a': frente,
            'supera_a_diagnosticar_antes': frente['diagnostica_antes']['desde'] > 0,
            'sin_examinar': [e for e in oc.ENTREGABLES if e not in medidas['agente']['exito_por_entregable']],
            **{k: _sin_filas(v) for k, v in medidas.items()}}


# ------------------------------------------------------------------ lo que propone en un espacio real (RF-185)
#: Las correcciones que son una tarea del catálogo; las demás las hace el módulo al repetirse o piden al operador.
TAREA_DE_CORRECCION = {'reintentar': 'repetir_trabajo'}


def situacion(filas: Iterable[Mapping[str, Any]], entregable: str) -> dict[str, Any]:
    """Qué está hecho en un espacio y qué falló al final, de sus trabajos terminados en orden. Un módulo hecho da por hechos
    los que necesitó, aunque sus trabajos sean de antes del registro."""
    ultimo: dict[str, Mapping[str, Any]] = {}
    fallo = None
    for f in filas:
        modulo = modulo_de_tipo(str(f.get('kind') or ''))
        if modulo not in oc.MODULOS_DEL_AGENTE or f.get('status') == 'cancelled':
            continue
        ultimo[modulo] = f
        if f.get('status') in ('failed', 'interrumpido'):
            fallo = {'modulo': modulo, 'sintoma': oc.sintoma_de(str(f.get('error') or '')), 'trabajo': f.get('id')}
        elif fallo is not None and fallo['modulo'] == modulo:
            fallo = None
    hechos: set[str] = set()
    for modulo, f in ultimo.items():
        if f.get('status') == 'done':
            hechos |= set(oc.plan_de(modulo))
    pendientes = oc.plan_de(entregable, hechos)
    if fallo is not None and fallo['modulo'] not in pendientes:
        fallo = None                                    # lo que falló no hace falta para lo pedido
    return {'hechos': sorted(hechos), 'pendientes': pendientes, 'fallo': fallo}


def proponer(carpeta: Path, *, entregable: str, clase: str, situacion_: Mapping[str, Any],
             asignadas: Iterable[str] = (), cargada: bool = False) -> dict[str, Any]:
    """El paso que elegiría la política, con lo que haría hoy la secuencia del conversor al lado. No ejecuta nada."""
    if oc.CLASE_EXIGIDA.get(entregable, clase) != clase:
        raise OperacionError('El VNR pide un paquete VNR-GIS como fuente.')
    agente, manifiesto = cargar(carpeta)
    ent = oe.EntornoOperacion(oe.parametros_de_manifiesto(manifiesto['parametros']))
    hechos = set(situacion_['hechos'])
    recalibra = entregable == 'calibracion' and 'importacion' in hechos
    ent.poner(oe.Encargo(entregable, clase, 'recalibracion' if recalibra else 'desde_cero', tuple(sorted(hechos))),
              asignadas=asignadas, cargada=cargada, fallo=situacion_.get('fallo'))
    quien = oe.CORRECTOR if ent.causa is not None else oe.OPERADOR
    obs = ent.observaciones()[quien]
    argumentos = (quien, obs['observation'], obs['action_mask'])
    elegida, de_hoy = oe.politica(ent, agente)(*argumentos), oe.regla(ent, diagnostica=False)(*argumentos)
    return {'agente': quien, 'pendientes': list(situacion_['pendientes']), 'fallo': situacion_.get('fallo'),
            **describir(quien, elegida), 'coincide_con_hoy': elegida == de_hoy, 'hoy': describir(quien, de_hoy)['texto']}


def marcador(propuestas: Iterable[Mapping[str, Any]], terminados: Iterable[Mapping[str, Any]]) -> dict[str, int]:
    """114:RF-185: de los pasos que propuso, cuántos fueron el trabajo que después se hizo bien en su espacio. Es lo que
    dirá si acierta fuera del simulador."""
    por_espacio: dict[Any, list[Mapping[str, Any]]] = {}
    for f in terminados:
        por_espacio.setdefault(f.get('workspace_id'), []).append(f)
    comparadas = aciertos = 0
    for p in propuestas:
        despues = [m for f in por_espacio.get(p.get('espacio'), [])[int(p.get('ya_terminados') or 0):]
                   if f.get('status') == 'done' and (m := modulo_de_tipo(str(f.get('kind') or ''))) in oc.MODULOS_DEL_AGENTE]
        if p.get('modulo') and despues:
            comparadas += 1
            aciertos += despues[0] == p['modulo']
    return {'comparadas': comparadas, 'aciertos': aciertos}


def describir(quien: str, i: int) -> dict[str, Any]:
    """La acción en palabras del operador, la tarea del catálogo que la hace y si necesita su permiso."""
    if quien == oe.OPERADOR:
        tarea, casilla = oe.ACCIONES_OPERADOR[i]
        if tarea == 'nada':
            return {'accion': 'nada', 'tarea': None, 'texto': 'Nada que hacer.', 'pide_permiso': False}
        if casilla:
            return {'accion': tarea, 'tarea': None, 'texto': f'Poner el fichero de la casilla «{casilla}».',
                    'pide_permiso': False}
        efectos = EFECTOS.get(tarea, ())
        return {'accion': tarea, 'tarea': tarea, 'texto': TAREAS[tarea].descripcion.split(' (')[0].rstrip('.') + '.',
                'pide_permiso': ESCRIBE in efectos and LICENCIA in efectos}
    accion = oe.ACCIONES_CORRECTOR[i]
    textos = {**CORRECCIONES, **oc.CORRECCIONES_DEL_TRABAJO, oc.DIAGNOSTICAR: 'mirar la causa del fallo antes de corregir',
              oc.ENTREGAR: 'dejarlo en manos del operador'}
    texto = str(textos[accion]).split(' (')[0].rstrip('.')
    return {'accion': accion, 'tarea': TAREA_DE_CORRECCION.get(accion), 'texto': texto[:1].upper() + texto[1:] + '.',
            'pide_permiso': accion in CORRECCIONES or accion == 'proponer_arreglo'}

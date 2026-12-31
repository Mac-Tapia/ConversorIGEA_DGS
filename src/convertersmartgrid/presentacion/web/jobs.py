"""Trabajos largos fuera de la petición HTTP, con progreso y cancelación.

Una conversión de 96 alimentadores o un escenario base sobre 53.000 barras no caben
en una petición. Se encolan aquí y el navegador sigue su avance por WebSocket.

Hay **un carril por módulo** (002:RF-40: conversión, DIgSILENT, demanda, calibración…), cada uno con
un único hilo que atiende su cola en orden; el carril sale del tipo del trabajo (``CARRIL_DE_TIPO``).
Un módulo no espera a otro (RF-41): una conversión nueva corre mientras una recalibración actualiza
demandas.

DIgSILENT es un **recurso**, no un carril (RF-42): PowerFactory admite **un solo proceso con el
motor a la vez**; si dos guiones lo intentan, el segundo falla con un error que no dice por qué. Cada
trabajo que lo usa lo toma al empezar y lo suelta al terminar, en orden de llegada, y mientras espera
dice quién lo tiene (:class:`RecursoDIgSILENT`).

La cola es de este proceso: si hiciera falta repartir el trabajo entre
máquinas (el *worker* de PowerFactory en Windows y el resto en contenedores), este
módulo es el que se sustituye por Redis/RQ sin tocar las rutas de la API.
"""

from __future__ import annotations

import itertools
import json
import logging
import math
import os
import re
import queue
import subprocess
import threading
import time
import traceback
import uuid
from collections import deque
from contextvars import ContextVar
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable
from convertersmartgrid.dominio.util import cuenta

from ...aplicacion.tiempos_etapa import Cronometro, excedidos, frase
from ...dominio import traza as referencia_soporte

#: 002:RF-40: un carril por módulo, cada uno con su cola y su hilo. Hasta el 2026-12-04 había dos comunes, ``engine`` y
#: ``powerfactory``: esa madrugada un ciclo de aprendizaje detuvo la recalibración de Pisco, y una conversión, una carga
#: de libros o un estudio esperaban unos detrás de otros sin compartir nada. El usuario: «cada módulo tiene que tener su
#: propio carril; no deben mezclarse; deben ser independientes». DIgSILENT no es un carril sino un recurso
#: (:class:`RecursoDIgSILENT`, RF-42): lo toman, en orden de llegada, los trabajos de cualquier carril que lo usan.
#:
#: * «recalibracion» solo espera: sus pasos (``tools/sistema_web.py``) entran por la web en los carriles de su módulo
#:   (conversión, DIgSILENT, demanda, calibración, cargas, obras). En el de calibración se esperaría a sí misma.
#: * «asistente» (spec 026) y «agentes» tampoco compiten: sus pasos encolan en los carriles de cada módulo.
#: * 070:RF-33: «control» solo atiende órdenes de cancelar: con el carril del asistente ocupado la ruta da 409,
#:   y es justo entonces cuando el operador quiere parar lo que corre (un «Recalibrar» de horas).
#: * 110: el envío de correo espera a la red: carril propio, en serie.
#: * 080:RF-61: la búsqueda de publicaciones oficiales espera a la red: carril propio, para no bloquear la entrada.
#: * 050:RF-54 (usuario, 2026-12-04: «el ciclo de aprendizaje debería tener su propio carril; no debería afectar en
#:   nada al conversor»): el ciclo tomaba el carril del motor y la recalibración de Pisco esperó detrás de él.
LANES = ('conversion', 'digsilent', 'demanda', 'calibracion', 'recalibracion', 'cargas', 'obras', 'abierto',
         'planeamiento', 'gemelo', 'agentes', 'asistente', 'aprendizaje', 'correo', 'red', 'control', 'datos')

#: 002:RF-40: el carril de cada tipo de trabajo, en una sola tabla; ninguna ruta lo escribe. Un tipo nuevo sin entrada
#: aquí no se admite (``carril_de`` lo rechaza) y ``tests/test_carriles_por_modulo.py`` lo encuentra en las rutas.
CARRIL_DE_TIPO: dict[str, str] = {
    # conversión: leer la fuente, reconstruir, convertir y el catálogo; comparten el dataset del espacio en memoria.
    'load': 'conversion', 'diagnose': 'conversion', 'reconstruct': 'conversion', 'convert': 'conversion',
    'convert_group': 'conversion', 'catalog': 'conversion', 'vnr_export_dgs': 'conversion',
    'vnr_export_cymdist': 'conversion',
    # DIgSILENT: importar, leer, verificar, escanear y actualizar la red del proyecto.
    'powerfactory': 'digsilent', 'system': 'digsilent', 'pf_projects': 'digsilent', 'pf_escaneo': 'digsilent',
    'pf_traslado_operador': 'digsilent', 'pf_actualizar_red': 'digsilent', 'pf_adoptar_fuente': 'digsilent',
    'pf_verificar_base': 'digsilent', 'pf_verificar': 'digsilent', 'guiones_listar': 'digsilent',
    'guion_ejecutar': 'digsilent', 'pfd_diagnostico': 'digsilent', 'sesion': 'digsilent',
    'pf_borrar_copias': 'digsilent',                    # 086:RF-150: las copias de prueba, desde la web
    # demanda: libros, máximas, fijas y cruce de clientes.
    'demanda_cabecera': 'demanda', 'demanda_comparar_fijas': 'demanda', 'demanda_clientes_index': 'demanda',
    'demanda_cabecera_index': 'demanda', 'clientes_fijos_evolucion': 'demanda',
    # calibración: el ajuste a la máxima y los transformadores; la recalibración, en el suyo (ver arriba).
    'ajuste_simular': 'calibracion', 'ajuste_aplicar': 'calibracion', 'ajuste_transformadores': 'calibracion',
    'recalibrar': 'recalibracion',
    # 030:RF-25: la recalibración por año desde la web; a diferencia de «recalibrar», ella misma corre el guion.
    'recalibrar_anios': 'recalibracion',
    # cargas nuevas.
    'cargas_simular': 'cargas', 'cargas_aplicar': 'cargas', 'cargas_deshacer': 'cargas',
    'mapa_cargas_digsilent': 'cargas',
    # 117:RF-5, RF-7: el motor abierto, en su carril, aparte de DIgSILENT y de las obras: sin DIgSILENT estudia solo, y
    # con él no espera a su recurso.
    'estudio_abierto': 'abierto', 'calibracion_abierta': 'abierto',
    # obras y estudios, con sus informes.
    'obras_bibliotecas': 'obras', 'obras_simular': 'obras', 'obras_aplicar': 'obras', 'obras_retirar': 'obras',
    'obras_escalera': 'obras', 'obras_con_proyecto': 'obras', 'set_nueva_operacion': 'obras', 'estudios': 'obras',
    'estudio': 'obras', 'transferencia': 'obras', 'protecciones_ajustes': 'obras',
    'protecciones_capacidades': 'obras', 'protecciones_fallas': 'obras', 'datos_confiabilidad': 'obras',
    'entradas_estudios': 'obras', 'plano_estudiar': 'obras', 'informe_estudio': 'obras',
    'informe_documentos': 'obras', 'informe_trafo_cargas': 'obras', 'informe_trafo': 'obras',
    'informe_factibilidad': 'obras',
    # planeamiento: PIDE, PIT, VAD y VNR.
    'pide': 'planeamiento', 'pide_encadenado': 'planeamiento', 'pide_demanda': 'planeamiento', 'pit_diagnostico': 'planeamiento', 'pit_expediente': 'planeamiento',
    'pit_pfd': 'planeamiento',
    'pit_f100': 'planeamiento',
    'vad_empresa_modelo': 'planeamiento', 'vad_informe_definitivo': 'planeamiento', 'vnr_estudio': 'planeamiento',
    # gemelo y pronóstico.
    'gemelo_aprender': 'gemelo', 'gemelo_temporal': 'gemelo',
    # 113:RF-99: reentrenar la PINN es entrenar: va con los demás entrenamientos, uno a la vez y sin quitar el del gemelo.
    'gemelo_entrenar': 'aprendizaje',
    'gemelo_evaluar': 'gemelo', 'gemelo_deriva': 'gemelo', 'gemelo_pronostico': 'gemelo',
    'proyeccion_anual': 'gemelo',                       # 031:RF-31: la que sigue a la carga de la medición
    # agentes en sombra.
    'agente_sombra': 'agentes',
    # asistente: interpreta y ejecuta planes; sus pasos van a los carriles de cada módulo.
    'asistente': 'asistente', 'asistente_interpretar': 'asistente', 'asistente_indice': 'asistente',
    'asistente_revision': 'asistente', 'agente_proyecto': 'asistente',
    # aprendizaje: entrenar el asistente y preparar Colab, aparte del conversor (050:RF-54).
    'asistente_entrenar': 'aprendizaje', 'asistente_mejora': 'aprendizaje', 'colab_preparar': 'aprendizaje',
    # 113:RF-163 y 027:RF-83: los datasets regulatorio y del PIDE, desde la web y no desde la consola.
    'dataset_regulatorio': 'aprendizaje', 'pide_dataset': 'aprendizaje',
    'correo_envio': 'correo',
    'vnr_publications': 'red',
    'asistente_control': 'control',
    # datos: copias, descargas y la nube.
    'copia_datos': 'datos', 'archive': 'datos', 'vnr_download': 'datos', 'download': 'datos',
    'nube_importar': 'datos', 'nube_versiones': 'datos', 'nube_traer': 'datos', 'nube_publicar': 'datos',
    'nube_compartir': 'datos',
}
#: 113:RF-99: las bibliotecas de cálculo cuyos hilos se acotan en un entrenamiento en este equipo.
#: PyTorch toma los suyos de ``OMP_NUM_THREADS``.
HILOS_DE_ENTRENAMIENTO = ('OMP_NUM_THREADS', 'MKL_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'NUMEXPR_NUM_THREADS')
#: 113:RF-112: lo que fijó el operador al abrir la web. La conversión pone un hilo en ``os.environ`` mientras reparte
#: (065:RF-25); un entrenamiento lanzado a la vez lo heredaba como si fuera del operador y entrenaba con un hilo.
HILOS_DEL_OPERADOR = {v: os.environ[v] for v in HILOS_DE_ENTRENAMIENTO if os.environ.get(v)}


def entorno_de_entrenamiento_local(entorno: dict[str, str], nucleos: int | None = None) -> tuple[dict[str, str], int]:
    """113:RF-99 (usuario, 2026-12-06: «ajusta bien los carriles y los hilos»): un entrenamiento en este equipo usa la
    mitad de los núcleos y prioridad baja, para que la web, DIgSILENT y la puerta de calidad sigan respondiendo.

    El 06-12 a las 04:26 el PINN entrenó en el equipo con todos los hilos mientras la puerta y DIgSILENT se disputaban
    la memoria. Lo que haya fijado el operador para un hilo se respeta. Devuelve el entorno y las banderas de creación
    del proceso (en Windows, ``BELOW_NORMAL_PRIORITY_CLASS``)."""
    import os
    import subprocess

    from ...aplicacion.entrenamiento_remoto import presupuesto_de

    salida = dict(entorno)
    fraccion = presupuesto_de('local')['fraccion_de_nucleos']                     # 113:RF-100
    hilos = str(max(1, int((nucleos or os.cpu_count() or 2) * fraccion)))
    for v in HILOS_DE_ENTRENAMIENTO:
        salida[v] = HILOS_DEL_OPERADOR.get(v, hilos)                               # 113:RF-112
    return salida, getattr(subprocess, 'BELOW_NORMAL_PRIORITY_CLASS', 0)


def presupuesto_local_s() -> float:
    """113:RF-100: el tope de tiempo de un entrenamiento en este equipo, en segundos."""
    from ...aplicacion.entrenamiento_remoto import presupuesto_de

    return float(presupuesto_de('local')['tiempo_max_h']) * 3600


#: 113:RF-100: los trabajos que entrenan en este equipo (además del ciclo común con su plan, ``aprendizaje:<huella>``).
TIPOS_QUE_ENTRENAN = frozenset({'asistente_entrenar', 'asistente_mejora', 'gemelo_entrenar'})


def entrena_en_el_equipo(kind: str) -> bool:
    """113:RF-100: si el trabajo entrena aquí. El ciclo automático sin la orden de entrenar aquí
    (``aprendizaje:colab``) solo recomienda y examina lo que vuelve de Colab."""
    kind = str(kind or '')
    return kind in TIPOS_QUE_ENTRENAN or (kind.startswith('aprendizaje:') and kind != 'aprendizaje:colab')


class SinRamParaEntrenar(RuntimeError):
    """113:RF-100: el equipo no tiene la RAM libre que pide su presupuesto para entrenar."""


def exigir_ram_local(libre_gib: float | None = None) -> None:
    """113:RF-100: un entrenamiento en este equipo no empieza con menos RAM libre que la de su presupuesto: con la
    web, DIgSILENT y la puerta en 15,7 GiB, empezar sin ella acaba en un «licencia» falso de DIgSILENT o en la web
    caída (06-12). Se dice cuánta hay y que Colab (H100) es la opción por defecto."""
    from ...aplicacion.entrenamiento_remoto import presupuesto_de

    if libre_gib is None:
        import psutil

        libre_gib = psutil.virtual_memory().available / 2 ** 30
    # El operador puede fijar otro mínimo para su equipo (``CSG_ENTRENAR_RAM_MIN_GIB``); las pruebas lo ponen en 0.
    import os

    minimo = float(os.environ.get('CSG_ENTRENAR_RAM_MIN_GIB') or presupuesto_de('local')['ram_libre_min_gib'])
    if libre_gib < minimo:
        raise SinRamParaEntrenar(f'Hay {libre_gib:.1f} GiB de RAM libre y entrenar en este equipo pide {minimo:g}: '
                                 'se entrena en Colab (H100), la opción por defecto, o cuando el equipo la libere.')


#: Tipos que llevan un sufijo variable: el ciclo de aprendizaje se nombra por su disparador (``aprendizaje:automatico``).
CARRIL_DE_PREFIJO: dict[str, str] = {'aprendizaje:': 'aprendizaje'}

#: 002:RF-42: los tipos que siempre usan DIgSILENT: toman el recurso al empezar y lo sueltan al terminar.
#: 113:RF-114: los que usan DIgSILENT tras pasos largos sin él (proyectar la demanda, preparar la calibración en
#: paralelo): lo toman en su primera orden a DIgSILENT y lo tienen hasta terminar. Auditoría del 06-12: lo tenían desde
#: el principio y los demás trabajos que lo necesitaban esperaban durante esos pasos.
DIGSILENT_AL_USARLO = frozenset({'ajuste_simular', 'ajuste_aplicar', 'ajuste_transformadores'})
USAN_DIGSILENT = frozenset({
    'powerfactory', 'pf_projects', 'pf_escaneo', 'pf_traslado_operador', 'pf_actualizar_red', 'pf_verificar_base',
    'pf_verificar', 'guiones_listar', 'guion_ejecutar', 'pfd_diagnostico', 'sesion', 'pf_borrar_copias',
    'ajuste_simular', 'ajuste_aplicar', 'ajuste_transformadores',
    'cargas_simular', 'cargas_aplicar', 'cargas_deshacer', 'mapa_cargas_digsilent',
    'obras_bibliotecas', 'obras_simular', 'obras_aplicar', 'obras_retirar', 'obras_escalera', 'obras_con_proyecto',
    'set_nueva_operacion', 'estudios', 'transferencia', 'protecciones_capacidades', 'protecciones_fallas',
    'datos_confiabilidad', 'informe_trafo_cargas', 'informe_trafo', 'pide', 'gemelo_aprender',
    'recalibrar_anios',                                 # 030:RF-25: «PIDE/Año NN» con pide_pf.py
    'pide_encadenado', 'pide_demanda',                                  # 118:RF-90: los casos de cada año y su escalera
    'pit_pfd',                                          # 107:RF-173 a RF-182: el .pfd del PIT con pit_pf.py
})
#: 002:RF-42: los tipos que usan DIgSILENT según la orden (preparar los casos, el motor elegido, el PIT con su
#: guion, la acción del sistema o el estudio enchufable): la ruta lo dice con ``digsilent=``, porque el tipo no basta.
DIGSILENT_SEGUN_LA_ORDEN = frozenset({'system', 'informe_factibilidad', 'pit_diagnostico', 'pit_expediente',
                                      'plano_estudiar', 'estudio'})
#: Los carriles de antes del 2026-12-04, en los diarios de trabajos guardados (086:RF-9): se leen con el de su tipo.
#: Entonces eran ``LANES = ('engine', 'powerfactory', 'asistente', 'control', 'correo', 'red')``; la frase se conserva
#: porque las preguntas de la 076 la citan en su revisión fijada y su fila sigue pendiente de revisar (090:RF-16).
CARRILES_ANTIGUOS = {'engine': 'conversion', 'powerfactory': 'digsilent'}


def _carril_en_la_tabla(kind: str) -> str | None:
    return CARRIL_DE_TIPO.get(kind) or next((c for p, c in CARRIL_DE_PREFIJO.items() if kind.startswith(p)), None)


def carril_de(kind: str) -> str:
    """002:RF-40: el carril del tipo de trabajo; uno sin entrada en la tabla es un error, nunca un carril genérico."""
    carril = _carril_en_la_tabla(kind)
    if carril is None:
        raise ValueError(f'el tipo de trabajo «{kind}» no tiene carril en jobs.CARRIL_DE_TIPO')
    return carril



QUEUED = 'queued'
RUNNING = 'running'
DONE = 'done'
FAILED = 'failed'
CANCELLED = 'cancelled'
#: 081:RF-17, RF-18: terminó con resultado, y no todo quedó bien; un trabajo los pide con
#: ``estado_trabajo`` en su resultado. «done» solo decía que no hubo excepción: una calibración
#: con 17 alimentadores sin converger salía «done».
PARCIAL = 'parcial'
NO_CONVERGE = 'no_converge'
#: 086:RF-9: el servidor se detuvo con el trabajo a medias; solo sale de leer el diario al arrancar.
INTERRUMPIDO = 'interrumpido'
CON_RESULTADO = (DONE, PARCIAL, NO_CONVERGE)
FINISHED = (*CON_RESULTADO, FAILED, CANCELLED, INTERRUMPIDO)

#: Registro de un trabajo en su diario; un guion muy hablador no llena el disco por esto.
LIMITE_REGISTRO_BYTES = 50 * 2**20
#: Cada cuánto se sincroniza el registro y el avance: un corte de luz pierde a lo sumo esto.
INTERVALO_DIARIO_S = 2.0
#: 096:RF-2: menos que esto suspendido no cuenta (un parpadeo del reloj no es una suspensión).
SUSPENSION_MINIMA_S = 5.0
#: Últimos del residuo seguro; las identidades y cadenas protegidas quedan fuera de esta cap.
MAX_INTERRUMPIDOS = 50
#: 086:RF-114: trabajos en espera por espacio y carril (``CSG_TRABAJOS_EN_COLA_MAX``).
COLA_MAX = 64
#: 086:RF-114: terminados que se conservan en memoria por espacio (``CSG_TRABAJOS_TERMINADOS_MAX``).
TERMINADOS_MAX = 200


def tope_de_entorno(nombre: str, defecto: int) -> int:
    """086:RF-114: el tope de la variable si es un entero positivo; si no, el de por defecto."""
    try:
        valor = int(os.environ.get(nombre, '').strip())
    except ValueError:
        return defecto
    return valor if valor > 0 else defecto


#: Código con que ``run_process`` informa de un guion terminado por pasar su límite de
#: tiempo (spec 011, RF-40); el mismo que usa ``timeout`` de coreutils.
TIEMPO_AGOTADO = 124
#: Código con que ``run_process`` informa de un guion parado porque su trabajo cedió el carril (050:RF-48): el ciclo de
#: aprendizaje deja pasar al operador o a la aceptación en vez de tenerlos esperando detrás de él.
CEDIDO = 125
#: Lo que espera ``run_process`` a que un guion con fichero de cancelación salga solo al ceder, antes de cortarlo.
GRACIA_CEDER_S = 30.0

#: Tiempo para que un guion de PowerFactory escriba su primera línea, que sale cuando
#: DIgSILENT ya ha dado el usuario (spec 005, RF-21). El arranque normal medido el
#: 2026-10-14 fue de unos 20 s; el margen cubre un equipo frío o la licencia lenta.
LIMITE_ARRANQUE_PF_S = 180.0
#: 086:RF-116: la línea con que ``pf_arnes.conectar`` dice que DIgSILENT ya respondió (también dentro del servidor).
MARCA_CONECTADO_PF = 'Conectado a DIgSILENT'


class MemoriaExcedida(RuntimeError):
    """Un trabajo del motor en su proceso pasó el límite de memoria (027:RF-27)."""


#: Límite de memoria de un trabajo del motor en su proceso, en MB (027:RF-27); se cambia con
#: ``CSG_LIMITE_MEMORIA_MB``. Con Nasca (2026-10-27) la web se quedó sin memoria al abrir
#: varias copias de los .xls de cabecera de ~400 MB.
LIMITE_MEMORIA_MB = 6000


def limite_memoria_mb() -> float:
    try:
        return float(os.environ.get('CSG_LIMITE_MEMORIA_MB') or LIMITE_MEMORIA_MB)
    except ValueError:
        return float(LIMITE_MEMORIA_MB)


#: 113:RF-115: memoria común de los procesos de los trabajos, en MB; se cambia con ``CSG_PRESUPUESTO_MEMORIA_MB``.
#: Auditoría del 06-12 (E5): cada carril tenía su límite por proceso, pero no había tope común; una calibración, un
#: pronóstico y un reparto a la vez podían pedir 3 × 6 GB en un equipo con 16 GB y tumbar la web.
def presupuesto_memoria_mb() -> float:
    try:
        valor = float(os.environ.get('CSG_PRESUPUESTO_MEMORIA_MB') or 0)
    except ValueError:
        valor = 0.0
    if valor > 0:
        return valor
    try:
        import psutil

        total = psutil.virtual_memory().total / 2**20
    except Exception:  # noqa: BLE001 - sin psutil, el límite de un proceso
        return limite_memoria_mb()
    return max(limite_memoria_mb(), 0.6 * total)


class PresupuestoMemoria:
    """113:RF-115: los procesos de los trabajos reservan su límite de memoria antes de arrancar.

    Si no cabe, el trabajo espera diciendo quién la tiene, y se puede cancelar mientras espera. Un trabajo solo
    siempre arranca aunque su límite pase del presupuesto: nunca se queda esperando a nadie.
    """

    def __init__(self, total_mb: Callable[[], float] = presupuesto_memoria_mb) -> None:
        self._cond = threading.Condition()
        self._total = total_mb
        self._reservas: dict[int, tuple[str, float]] = {}
        self._ids = itertools.count(1)

    def en_uso(self) -> float:
        with self._cond:
            return sum(mb for _q, mb in self._reservas.values())

    def reservar(self, mb: float, quien: str, cancelado: Callable[[], bool],
                 avisar: Callable[[str], None]) -> int | None:
        """Devuelve la reserva, o ``None`` si lo cancelan mientras espera."""
        with self._cond:
            visto = None
            while self._reservas and sum(m for _q, m in self._reservas.values()) + mb > self._total():
                if cancelado():
                    return None
                duenos = ', '.join(sorted({q for q, _m in self._reservas.values()}))
                if duenos != visto:
                    visto = duenos
                    avisar(duenos)
                self._cond.wait(0.2)
            if cancelado():
                return None
            n = next(self._ids)
            self._reservas[n] = (quien, mb)
            return n

    def soltar(self, n: int | None) -> None:
        if n is None:
            return
        with self._cond:
            if self._reservas.pop(n, None) is not None:
                self._cond.notify_all()


MEMORIA_DE_TRABAJOS = PresupuestoMemoria()


class ResultadoNoEnviado(RuntimeError):
    """El proceso del trabajo terminó su función, pero su resultado no se pudo enviar al trabajo (027:RF-79)."""


#: 027:RF-81: un resultado de más de esto, serializado, vuelve por un fichero temporal y no por la cola.
RESULTADO_EN_COLA_MAX = 4 * 2**20


def _serializado(valor: Any) -> bytes:
    """``valor`` serializado y comprobado en el propio hilo, o la excepción que lo impide.

    ``multiprocessing.Queue.put`` serializa en un hilo aparte: si falla (un objeto que no se serializa o un
    ``MemoryError``), lo escribe en la consola del hijo y el dato se pierde sin que ``put`` lo diga. El 05-12, la
    proyección anual de un sistema real antes de «Con proyecto» acabó así: el trabajo cayó con «terminó sin resultado».
    """
    import pickle

    datos = pickle.dumps(valor, protocol=pickle.HIGHEST_PROTOCOL)
    pickle.loads(datos)          # una excepción con argumentos obligatorios se serializa, pero no se vuelve a crear
    return datos


def _error_enviable(exc: BaseException) -> BaseException:
    """027:RF-80: la excepción del hijo, o una con su tipo, su mensaje y la última línea de su traza si no se envía."""
    try:
        _serializado(exc)
        return exc
    except Exception:  # noqa: BLE001 - excepción que no se puede enviar: se envía su texto
        donde = traceback.extract_tb(exc.__traceback__)[-1:] if exc.__traceback__ else []
        sitio = f' (en {Path(donde[0].filename).name}:{donde[0].lineno})' if donde else ''
        return RuntimeError(f'{type(exc).__name__}: {exc}{sitio}')


def _en_hijo(fn, args, kwargs, cola, cancelado, traza: str | None = None) -> None:
    """Lo que corre en el proceso del trabajo: la función con su avance y su Registro.

    086:RF-127: con la referencia de soporte de su trabajo, en el contexto y en ``CSG_TRAZA`` para sus hijos.
    027:RF-79 a RF-81: el resultado se serializa aquí, antes de la cola: si no se puede, el trabajo falla diciendo qué
    función y por qué; si es grande, vuelve por un fichero temporal.
    """
    if referencia_soporte.valida(traza):
        os.environ[referencia_soporte.VARIABLE] = traza
    try:
        res = fn(*args, progreso=lambda i, n, m='': cola.put(('progreso', (i, n, m))),
                 log=lambda texto: cola.put(('log', texto)), cancelado=cancelado.is_set, **kwargs)
    except BaseException as exc:  # noqa: BLE001 - el padre lo vuelve a lanzar
        cola.put(('error', _error_enviable(exc)))
        return
    nombre = getattr(fn, '__qualname__', None) or repr(fn)
    try:
        datos = _serializado(res)
    except Exception as exc:  # noqa: BLE001 - también MemoryError: se dice en vez de perder el resultado
        cola.put(('error', ResultadoNoEnviado(
            f'{nombre} terminó, pero su resultado ({type(res).__name__}) no se puede enviar al trabajo: '
            f'{type(exc).__name__}: {exc}')))
        return
    if len(datos) <= RESULTADO_EN_COLA_MAX:
        cola.put(('fin', datos))
        return
    import tempfile

    fd, ruta = tempfile.mkstemp(prefix='csg-resultado-', suffix='.pickle')
    try:
        with os.fdopen(fd, 'wb') as fh:
            fh.write(datos)
    except OSError as exc:
        Path(ruta).unlink(missing_ok=True)
        cola.put(('error', ResultadoNoEnviado(
            f'{nombre} terminó, pero su resultado de {len(datos) / 2**20:,.1f} MB no se pudo dejar en disco: {exc}')))
        return
    cola.put(('fin_fichero', ruta))


def _resultado_del_hijo(tipo: str, dato: Any) -> Any:
    """027:RF-81: el resultado que mandó ``_en_hijo``, de la cola o de su fichero temporal, que se borra al leerlo."""
    import pickle

    if tipo == 'fin':
        return pickle.loads(dato)
    ruta = Path(dato)
    try:
        return pickle.loads(ruta.read_bytes())
    finally:
        ruta.unlink(missing_ok=True)


#: 086:RF-86: trabajos que corren solos. La copia de los datos guardaba una mezcla de antes y de después si otro
#: trabajo escribía a la vez; la ruta de la web lo comprobaba, pero VNR-GIS y los reintentos de la vigilancia
#: encolan sin pasar por ella, y entre la comprobación y el encolado podía entrar otro. Lo decide la cola.
EXCLUSIVOS = frozenset({'copia_datos'})


class TrabajoRechazado(RuntimeError):
    """La cola no admite el trabajo mientras corre uno exclusivo, ni uno exclusivo con otros en curso (086:RF-86)."""


#: 086:RF-132 (amplía 028:RF-21): los trabajos que, mientras corren, llevan DIgSILENT de su espacio paso a paso por la
#: web (``tools/sistema_web.py``). Entre dos pasos DIgSILENT queda libre unos segundos, y una acción del operador que
#: entraba ahí dejaba al paso siguiente un 409 que tumbaba la recalibración a media corrida. 002:RF-44: la recalibración
#: no toma el recurso (sus pasos sí, uno a uno); la reserva es de admisión, en su espacio.
RESERVAN_DIGSILENT = frozenset({'recalibrar'})
#: La cabecera con la que ``tools/sistema_web.py`` dice de qué trabajo de la web es la petición (``CSG_TRABAJO_PROPIO``).
CABECERA_TRABAJO_PROPIO = 'x-csg-trabajo-propio'
#: El trabajo dueño de la petición en curso; vacío si la pide el navegador.
TRABAJO_PROPIO: ContextVar[str] = ContextVar('trabajo_propio', default='')


def reserva_de_digsilent(activos: list['Job'], workspace_id: str, usa_digsilent: bool, propio: str) -> str | None:
    """086:RF-132, 002:RF-44: por qué no se admite un trabajo que usa DIgSILENT en un espacio con una recalibración en
    curso, o ``None``.

    Los pasos de la propia recalibración (los que piden con su cabecera) sí entran; los demás se rechazan antes de
    empezar con su motivo, y la recalibración sigue.
    """
    if not usa_digsilent:
        return None
    duenos = [j for j in activos if j.workspace_id == workspace_id and j.kind in RESERVAN_DIGSILENT
              and j.status not in FINISHED]
    if not duenos or any(j.id == propio for j in duenos):
        return None
    return (f'«{duenos[0].title}» está usando DIgSILENT en este espacio: espere a que termine o cancélela; esta '
            'acción no se lanzó.')


class RecursoDIgSILENT:
    """002:RF-42, RF-43: DIgSILENT, un solo dueño en toda la web, en orden de llegada.

    Hasta el 2026-12-04 lo protegía un carril propio, ``powerfactory``, que obligaba a cada módulo que lo usaba a
    esperar en la misma cola que los demás también en sus pasos sin DIgSILENT. Ahora cada trabajo va en el carril de su
    módulo y solo este recurso es común. El turno de máquina del arnés (``pf_arnes.tomar_turno``) sigue por debajo:
    este cuida a los trabajos de la web, aquel a cualquier proceso del equipo.
    """

    def __init__(self) -> None:
        self._cond = threading.Condition()
        self._fila: deque[Job] = deque()
        self._dueno: 'Job | None' = None

    @property
    def dueno(self) -> 'Job | None':
        return self._dueno

    def tomar(self, job: 'Job', avisar: Callable[['Job'], None]) -> bool:
        """Espera su turno y lo toma; ``False`` si lo cancelan mientras espera (RF-43), sin haberlo tomado.

        ``avisar(quien)`` se llama cada vez que cambia el trabajo por el que espera: el dueño o el primero de la fila.
        """
        with self._cond:
            self._fila.append(job)
            visto = None
            try:
                while self._dueno is not None or self._fila[0] is not job:
                    if job.cancel.is_set():
                        return False
                    quien = self._dueno or self._fila[0]
                    if quien is not visto:
                        visto = quien
                        avisar(quien)
                    self._cond.wait(0.2)
                if job.cancel.is_set():
                    return False
                self._dueno = job
                return True
            finally:
                self._fila.remove(job)
                self._cond.notify_all()

    def soltar(self, job: 'Job') -> None:
        """RF-43: lo suelta su dueño al terminar, falle o lo cancelen; otro trabajo no lo suelta por él."""
        with self._cond:
            if self._dueno is job:
                self._dueno = None
                self._cond.notify_all()


class TrabajoPropio:
    """086:RF-132: guarda la cabecera del trabajo dueño de la petición para la reserva de DIgSILENT de la cola.

    Middleware ASGI puro: la variable de contexto llega a la ruta, también a las síncronas, que corren con una copia
    del contexto de la petición.
    """

    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        if scope.get('type') != 'http':
            await self.app(scope, receive, send)
            return
        propio = next((v.decode('latin-1') for k, v in scope.get('headers') or ()
                       if k.decode('latin-1').lower() == CABECERA_TRABAJO_PROPIO), '')
        marca = TRABAJO_PROPIO.set(propio.strip())
        try:
            await self.app(scope, receive, send)
        finally:
            TRABAJO_PROPIO.reset(marca)


class JobCancelled(Exception):
    """El operador canceló el trabajo."""


class PowerFactorySinRespuesta(RuntimeError):
    """Un guion de PowerFactory no llegó a conectar en ``LIMITE_ARRANQUE_PF_S``."""


def _es_sin_gpu(exc: BaseException) -> bool:
    """Si el trabajo falló por no haber GPU CUDA, o por pedir en el instalado lo que es de desarrollo (086:RF-15):
    se avisa sin traza, porque no es un fallo del programa."""
    from ...dominio.edicion import SoloDesarrollo
    from ...aplicacion.training_coordinator import SinGPU

    return isinstance(exc, (SinGPU, SoloDesarrollo))


class EventLog:
    """Registro de eventos numerados de un espacio de trabajo.

    El navegador pide «lo que haya después del número N», así que una reconexión del
    WebSocket no pierde líneas ni las duplica. Se acota para que un lote de 96
    alimentadores no crezca sin límite en memoria.
    """

    def __init__(self, maxlen: int = 5000) -> None:
        self._events: deque[dict] = deque(maxlen=maxlen)
        # 086:RF-115: el número del último evento que salió del registro; un cursor anterior tiene un hueco.
        self._descartado_hasta: int | None = None
        # 086:RF-9: la numeración sigue creciendo entre arranques. Empezaba en 1 en cada proceso, y una pestaña
        # abierta que volvía con ``since=67`` no veía nada hasta que el servidor nuevo pasaba de 67 eventos.
        # Un proceso no escribe más de un evento por microsegundo vivido: el siguiente siempre empieza por encima.
        # Y en microsegundos cabe entero en un número de JavaScript, que llega a 2^53.
        self._last = int(time.time() * 1_000_000)
        self._primero = self._last + 1
        self._seq = itertools.count(self._primero)
        self._cond = threading.Condition()

    @property
    def last_seq(self) -> int:
        return self._last

    def append(self, kind: str, data: dict) -> dict:
        with self._cond:
            seq = next(self._seq)
            event = {'seq': seq, 'ts': time.time(), 'type': kind, 'data': data}
            if self._events.maxlen is not None and len(self._events) == self._events.maxlen and self._events:
                self._descartado_hasta = self._events[0]['seq']
            self._events.append(event)
            self._last = seq
            self._cond.notify_all()
            return event

    def _desde(self, seq: int) -> list[dict]:
        """Lo posterior a ``seq``; si parte ya se descartó, primero ``historial_truncado`` (086:RF-115).

        Sin el marcador, una pestaña que volvía tras un lote largo recibía solo la cola del registro y la tomaba por
        el historial entero. Su número es el del último descartado: el cursor del cliente sigue avanzando igual.
        """
        eventos = [e for e in self._events if e['seq'] > seq]
        hasta = self._descartado_hasta
        if hasta is not None and hasta > seq:
            perdidos = hasta - max(seq, self._primero - 1)
            eventos.insert(0, {'seq': hasta, 'ts': time.time(), 'type': 'historial_truncado',
                               'data': {'perdidos': perdidos, 'hasta': hasta}})
        return eventos

    def since(self, seq: int) -> list[dict]:
        with self._cond:
            return self._desde(seq)

    def wait(self, seq: int, timeout: float) -> list[dict]:
        """Bloquea hasta que haya eventos posteriores a ``seq`` o venza el plazo."""
        with self._cond:
            if self._last <= seq:
                self._cond.wait(timeout)
            return self._desde(seq)


@dataclass
class Job:
    kind: str
    title: str
    workspace_id: str
    lane: str
    fn: Callable[['JobContext'], Any]
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    status: str = QUEUED
    progress: dict | None = None
    result: Any = None
    error: str | None = None
    created_at: float = field(default_factory=time.time)
    started_at: float | None = None
    finished_at: float | None = None
    cancel: threading.Event = field(default_factory=threading.Event)
    # Ver ``JobContext.sin_retorno``: a partir de ahí, cancelar no hace nada.
    irrevocable: bool = field(default=False, repr=False)
    gate: threading.Lock = field(default_factory=threading.Lock, repr=False)
    # 096:RF-5: la petición con que se puede repetir tras caer la web ({'tipo': ..., 'datos': ...}), o None.
    reanudar: dict | None = None
    # 096:RF-6, RF-7: el interrumpido del que viene, y si este ya se relanzó.
    relanzado_de: str | None = None
    relanzado: bool = False
    # 096:RF-6: el servidor puede morir antes que su trabajador; el PID solo se reutiliza.
    proceso: dict | None = None
    # 096:RF-4/6: una instantánea vieja no puede publicarse después de cancelar o finalizar.
    diario_gate: Any = field(default_factory=threading.RLock, repr=False, compare=False)
    # 086:RF-127: la referencia de soporte de la petición que lo encoló; sin petición, una propia.
    traza: str = field(default_factory=lambda: referencia_soporte.actual() or referencia_soporte.nueva())
    # 002:RF-42: si toma el recurso DIgSILENT al empezar.
    usa_digsilent: bool = False
    # 086:RF-190: después terminó bien otro del mismo tipo y ámbito. Se guarda con el interrumpido: el que terminó bien
    # se olvida al cerrar la web, y al abrirla de nuevo el aviso volvía aunque ya estuviera hecho.
    resuelto: bool = False

    def public(self) -> dict:
        return {
            'id': self.id,
            'kind': self.kind,
            'title': self.title,
            'workspace_id': self.workspace_id,
            'lane': self.lane,
            'usa_digsilent': self.usa_digsilent,
            'status': self.status,
            'progress': self.progress,
            'result': self.result,
            'error': self.error,
            'created_at': self.created_at,
            'started_at': self.started_at,
            'finished_at': self.finished_at,
            'cancel_requested': self.cancel.is_set(),
            'traza': self.traza,
            'resuelto': self.resuelto,
        }


Emit = Callable[[str, str, dict], None]
"""``emit(workspace_id, tipo, datos)``: publica un evento en el registro del espacio."""


class JobContext:
    """Lo que un trabajo puede hacer: escribir en el Registro, avanzar, cancelarse."""

    def __init__(self, job: Job, emit: Emit, diario: 'DiarioTrabajos | None' = None) -> None:
        self.job = job
        self._emit = emit
        self._diario = diario
        # 100:RF-16: los demás trabajos sin terminar de la web; ``JobManager`` lo cambia al ejecutar.
        self.pendientes: Callable[[], list[Job]] = list
        #: 113:RF-114: en los trabajos de ``DIGSILENT_AL_USARLO``, cómo tomar DIgSILENT en su primera orden a él.
        self.tomar_digsilent: Callable[[], bool] | None = None
        #: 118:RF-20, RF-24: el tiempo por etapa y alimentador de este trabajo, sea del módulo que sea.
        self.cronometro = Cronometro()

    @property
    def cancel(self) -> threading.Event:
        return self.job.cancel

    def usar_digsilent(self) -> None:
        """113:RF-114: toma DIgSILENT si el trabajo lo pide en su primera orden a él (una sola vez); si lo cancelan
        mientras espera, el trabajo se cancela."""
        if self.tomar_digsilent is None:
            return
        tomar, self.tomar_digsilent = self.tomar_digsilent, None
        if not tomar():
            raise JobCancelled()

    def log(self, text: str) -> None:
        if text:
            if self._diario is not None:
                self._diario.linea(self.job.id, text)
            self._emit(self.job.workspace_id, 'log', {'job': self.job.id, 'text': text})

    def progress(self, index: int, total: int, label: str = '') -> None:
        self.job.progress = {'index': index, 'total': total, 'label': label}
        if self._diario is not None:
            self._diario.avance(self.job)
        self._emit(self.job.workspace_id, 'job', self.job.public())

    def check_cancel(self) -> None:
        if self.job.cancel.is_set():
            raise JobCancelled()

    def anotar_proceso(self, pid: int) -> None:
        """096:RF-6: registrar inmediatamente el Popen propio para impedir un relanzamiento simultáneo."""
        self.job.proceso = {'pid': pid, 'inicio': inicio_de_proceso(pid)}
        if self._diario is not None:
            self._diario.anotar(self.job)

    def _reservar_proceso(self) -> None:
        # 096:RF-6: si el servidor muere tras spawn y antes del PID, queda una identidad incierta, no permiso.
        self.job.proceso = {'estado': 'lanzando'}
        if self._diario is not None and not self._diario.anotar(self.job):
            raise OSError('No se pudo guardar la reserva del proceso; no se crea un trabajador sin diario durable.')

    def _retirar_reserva(self) -> None:
        self.job.proceso = None
        if self._diario is not None:
            self._diario.anotar(self.job)

    def en_proceso(self, fn: Callable[..., Any], *args: Any, limite_mb: float | None = None,
                   **kwargs: Any) -> Any:
        """Ejecuta ``fn`` (de nivel superior, con argumentos que se puedan enviar) en un proceso
        aparte y devuelve su resultado (027:RF-25 a RF-27).

        Leer los libros de cabecera dentro del proceso de la API se llevaba el GIL y la memoria:
        con Chincha, ``/api/health`` tardaba segundos y Nasca agotó la memoria (2026-10-27).
        ``fn`` recibe ``progreso``, ``log`` y ``cancelado``, que llegan al Registro y a la
        cancelación de este trabajo. Si su proceso pasa de ``limite_mb``, se termina con
        :class:`MemoriaExcedida`; la API sigue.
        """
        import multiprocessing as mp

        limite = float(limite_mb if limite_mb is not None else limite_memoria_mb())
        ctx = mp.get_context('spawn')
        cola = ctx.Queue()
        cancelado = ctx.Event()
        proc = ctx.Process(target=_en_hijo, args=(fn, args, kwargs, cola, cancelado, self.job.traza), daemon=True,
                           name=f'csg-motor-{self.job.id}')
        # 113:RF-115: la memoria se reserva antes de arrancar; si no cabe, espera diciendo quién la tiene.
        reserva = MEMORIA_DE_TRABAJOS.reservar(
            limite, self.job.title, self.cancel.is_set,
            lambda quien: self.log(f'Esperando memoria: la usan {quien}.'))
        if reserva is None:
            raise JobCancelled()
        self._reservar_proceso()
        try:
            proc.start()
        except BaseException:
            self._retirar_reserva()
            MEMORIA_DE_TRABAJOS.soltar(reserva)
            raise
        self.anotar_proceso(proc.pid)
        try:
            import psutil

            vigilado = psutil.Process(proc.pid)
        except Exception:  # noqa: BLE001 - sin psutil no hay límite de memoria
            vigilado = None
        try:
            while True:
                try:
                    tipo, dato = cola.get(timeout=0.2)
                except queue.Empty:
                    tipo = None
                if tipo in ('fin', 'fin_fichero'):
                    return _resultado_del_hijo(tipo, dato)          # 027:RF-81
                if tipo == 'error':
                    raise dato
                if tipo == 'log':
                    self.log(dato)
                elif tipo == 'progreso':
                    self.progress(*dato)
                if self.cancel.is_set():
                    cancelado.set()
                if vigilado is not None:
                    try:
                        mb = vigilado.memory_info().rss / 2**20
                    except Exception:  # noqa: BLE001 - el proceso ya terminó
                        mb = 0.0
                    if mb > limite:
                        proc.kill()
                        raise MemoriaExcedida(f'el trabajo usó {mb:,.0f} MB, más que su límite de '
                                              f'{limite:,.0f} MB; se detuvo y la web sigue')
                if tipo is None and not proc.is_alive() and cola.empty():
                    raise RuntimeError(f'el proceso del trabajo terminó sin resultado (código {proc.exitcode})')
        finally:
            if proc.is_alive():
                proc.join(timeout=5)
            if proc.is_alive():
                proc.kill()
            MEMORIA_DE_TRABAJOS.soltar(reserva)                     # 113:RF-115

    def sin_retorno(self) -> None:
        """Punto sin retorno: la cancelación llega antes o ya no llega.

        Al publicar una reconstrucción se sustituye el dataset activo del espacio. Si la
        cancelación pudiera entrar después, el trabajo acabaría «cancelado» con la
        reconstrucción ya publicada, y el operador creería conservar la anterior
        (spec 001, RF-9). La comprobación y la marca van bajo el mismo cerrojo que
        ``JobManager.cancel``, así que no hay hueco entre las dos.
        """
        with self.job.gate:
            self.check_cancel()
            self.job.irrevocable = True

    def run_process(
        self, cmd: list[str], *, env: dict[str, str] | None = None, cwd: str | None = None,
        cancel_file: Path | str | None = None, limite_s: float | None = None,
        limite_arranque_s: float | None = None, _reintento: bool = False,
        ceder: Callable[[], str | None] | None = None, gracia_ceder_s: float = GRACIA_CEDER_S,
    ) -> int:
        """Ejecuta un guion volcando su salida al Registro **línea a línea**.

        La GUI de escritorio, ya retirada, esperaba a que terminara y lo volcaba todo: en un
        escenario base de media hora, el operador no veía nada hasta el final. Aquí
        cada línea llega al navegador en cuanto el guion la escribe.

        Al cancelar se termina el proceso. Para PowerFactory eso es seguro: los
        guiones trabajan sobre el proyecto activo, y un import cortado no deja un DGS
        a medias en la carpeta de salida porque el DGS ya estaba escrito.

        Con ``cancel_file`` no se mata: se crea el fichero y se espera a que el guion
        acabe el alimentador en curso y salga, y se devuelve su código. Matarlo dejaba un
        alimentador con la mitad de sus cargas escritas en la variación (spec 004, RF-19).

        Con ``limite_s``, un guion que pasa ese tiempo se termina y se devuelve
        ``TIEMPO_AGOTADO``: un estudio de contingencias colgado cuesta ese estudio, no el
        trabajo entero (spec 011, RF-39, RF-40).

        Con ``limite_arranque_s``, un guion que en ese tiempo no ha escrito ni una línea se
        termina y se devuelve ``TIEMPO_AGOTADO`` (spec 005, RF-21). El 2026-10-14, tras
        reiniciar la web con sesiones de PowerFactory cortadas, «Leer proyectos» se quedó
        parado en ``GetCurrentUser`` sin escribir nada, y el carril de PowerFactory —con
        todos sus botones— quedó ocupado sin aviso hasta matar el proceso a mano.
        Todo guion de PowerFactory lleva ese límite aunque quien lo lanza no lo pida: el
        mismo cuelgue en el flujo, las cargas o el ajuste dejaba el carril igual de
        ocupado. Si quien lo lanza no lo pidió, el corte es un error con su motivo en vez
        de un código que no esperaba.

        Con ``ceder`` (050:RF-48), cada pocos segundos se pregunta si el trabajo debe soltar el carril; si devuelve
        un motivo, se dice en el Registro, se pide al guion que pare por su ``cancel_file`` y, si en ``gracia_ceder_s``
        no ha salido (o no lo tiene), se termina, y se devuelve ``CEDIDO``.
        """
        import os

        full_env = dict(env if env is not None else os.environ)
        # Sin esto Python hace búfer de la salida del hijo y las líneas llegan en
        # bloques de 8 KB; y en Windows la consola por defecto no es UTF-8.
        full_env.setdefault('PYTHONUNBUFFERED', '1')
        full_env.setdefault('PYTHONIOENCODING', 'utf-8')
        # 086:RF-127: el guion (y la orden de DIgSILENT que deja) lleva la referencia de soporte de su trabajo.
        full_env.setdefault(referencia_soporte.VARIABLE, self.job.traza)
        es_pf = 'PF_PYTHON' in full_env
        if es_pf:
            self.usar_digsilent()                                                   # 113:RF-114
        limite_implicito = es_pf and limite_arranque_s is None
        if limite_implicito:
            limite_arranque_s = LIMITE_ARRANQUE_PF_S
        if es_pf:
            from ...adaptadores.pf_arnes import guiones_de_digsilent
            from ...adaptadores.powerfactory_env import cerrar_guiones_pf_huerfanos

            for h in cerrar_guiones_pf_huerfanos(guiones_de_digsilent()):
                self.log(f"Se cierra un guion de PowerFactory de una sesión anterior que "
                         f"seguía vivo (proceso {h['pid']}): {h['cmd']}")
        # 019:RF-7: un guion de DIgSILENT va al proceso que se queda abierto, por medio de
        # ``tools/pf_cliente.py``, que reescribe su salida y devuelve su código: lo demás
        # (primera línea, cancelación, límites) sigue igual. ``CSG_PF_SERVIDOR=0`` lo apaga.
        # El reintento parte de la orden tal como llegó: reescrita al cliente, ya no se
        # reconocía como guion servible y el segundo corte dejaba el servidor colgado.
        original = cmd
        orden = None
        if es_pf and full_env.get('CSG_PF_SERVIDOR', '1') != '0' and len(cmd) > 1:
            from ...adaptadores.pf_arnes import GUIONES_SERVIBLES, VARIABLE_ORDEN

            if Path(cmd[1]).name in GUIONES_SERVIBLES:
                cmd = [cmd[0], str(Path(cmd[1]).with_name('pf_cliente.py')), *cmd[1:]]
                # 019:RF-20: la orden lleva un nombre conocido para cortar solo la suya.
                orden = uuid.uuid4().hex[:12]
                full_env[VARIABLE_ORDEN] = orden

        def cortar() -> None:
            self._terminar(proc)
            if orden is not None:
                # 019:RF-8, RF-9, RF-20: se retira la orden de la cola y, si el servidor la
                # atendía o sigue sin conectar, se cierra; si atiende la de otro, sigue.
                from ...adaptadores.pf_arnes import cerrar_servidor

                if cerrar_servidor(orden):
                    self.log('Se cierra el proceso de DIgSILENT que atendía la orden.')

        creacion = 0
        if self.job.lane == 'aprendizaje':
            full_env, creacion = entorno_de_entrenamiento_local(full_env)          # 113:RF-99
            if entrena_en_el_equipo(self.job.kind):
                # 113:RF-100: el tope de horas y la RAM libre del presupuesto local, solo para lo que entrena aquí:
                # preparar un paquete de Colab o examinar lo que vuelve no es entrenar.
                tope = presupuesto_local_s()
                limite_s = tope if limite_s is None else min(limite_s, tope)
                exigir_ram_local()
        self.log('$ ' + ' '.join(cmd))
        # Sin consola de entrada: una pregunta del guion o de PowerFactory recibe EOF y
        # falla, en vez de esperar una respuesta que nadie puede dar desde la web.
        self._reservar_proceso()
        try:
            proc = subprocess.Popen(
                cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, encoding='utf-8', errors='replace', env=full_env, cwd=cwd, creationflags=creacion,
            )
        except BaseException:
            self._retirar_reserva()
            raise
        self.anotar_proceso(proc.pid)
        primera_linea = threading.Event()
        # 086:RF-116: un guion de PowerFactory está «arrancado» cuando conecta, no con su primer aviso. El 19-11,
        # «Turno de DIgSILENT liberado: …» desarmó el límite y la importación se quedó 30 min callada sin cortarse.
        # Hasta conectar, cada línea solo reinicia el plazo: esperar turno avisando (019:RF-2) sigue valiendo.
        conectado = threading.Event()
        ultima_linea = [time.monotonic()]

        def pump() -> None:
            assert proc.stdout is not None
            for line in proc.stdout:
                ultima_linea[0] = time.monotonic()
                primera_linea.set()
                if not es_pf or MARCA_CONECTADO_PF in line:
                    conectado.set()
                self.log(line.rstrip('\r\n'))

        reader = threading.Thread(target=pump, daemon=True)
        reader.start()
        avisado = False
        inicio = time.monotonic()
        cedido_en: float | None = None
        ultima_consulta = inicio - 2.0                     # la primera consulta, en seguida
        while proc.poll() is None:
            transcurrido = time.monotonic() - inicio
            if ceder is not None and cedido_en is None and time.monotonic() - ultima_consulta >= 2.0:
                ultima_consulta = time.monotonic()
                motivo = ceder()
                if motivo:
                    cedido_en = time.monotonic()
                    self.log(f'Se cede el carril: {motivo}.')
                    if cancel_file is not None:
                        Path(cancel_file).parent.mkdir(parents=True, exist_ok=True)
                        Path(cancel_file).write_text('ceder\n', encoding='utf-8')
            if cedido_en is not None and (cancel_file is None or time.monotonic() - cedido_en >= gracia_ceder_s):
                cortar()
                reader.join(timeout=5)
                return CEDIDO
            if es_pf:
                callado = time.monotonic() - ultima_linea[0]
                sin_arrancar = (limite_arranque_s is not None and not conectado.is_set()
                                and callado > limite_arranque_s)
            else:
                sin_arrancar = (limite_arranque_s is not None and not primera_linea.is_set()
                                and transcurrido > limite_arranque_s)
            if sin_arrancar or (limite_s is not None and transcurrido > limite_s):
                if sin_arrancar and es_pf and primera_linea.is_set():
                    self.log(f'El guion no escribió nada en {limite_arranque_s:g} s sin haber conectado a '
                             'DIgSILENT: se termina.')
                else:
                    self.log(f'El guion no escribió nada en {limite_arranque_s:g} s: se termina.'
                             if sin_arrancar else
                             f'El guion pasó su límite de {limite_s:g} s: se termina.')
                cortar()
                reader.join(timeout=5)
                if es_pf and sin_arrancar:
                    from ...adaptadores.powerfactory_env import powerfactory_abierto

                    for pid in powerfactory_abierto():
                        self.log(f'PowerFactory está abierto (proceso {pid}) y tiene el '
                                 'usuario de DIgSILENT: ciérrelo y reintente.')
                if limite_implicito and sin_arrancar and not _reintento:
                    # Sin conectar, el guion no ha escrito nada: repetirlo es seguro. El
                    # 2026-10-14, 3 de 15 conexiones se quedaron paradas sin causa a la
                    # vista y las tres conectaron al primer reintento.
                    self.log('Se reintenta una vez: DIgSILENT a veces no entrega el '
                             'usuario a la primera.')
                    self.check_cancel()
                    return self.run_process(original, env=env, cwd=cwd, cancel_file=cancel_file,
                                            limite_s=limite_s, ceder=ceder, gracia_ceder_s=gracia_ceder_s,
                                            _reintento=True)                      # 113:RF-110: sin perder ceder
                if limite_implicito and sin_arrancar:
                    raise PowerFactorySinRespuesta(
                        f'DIgSILENT no respondió en {limite_arranque_s:g} s: no entregó el '
                        'usuario. Cierre la ventana de PowerFactory si está abierta o '
                        'compruebe la licencia, y reintente.')
                return TIEMPO_AGOTADO
            # Un guion que aún no ha escrito nada no ha conectado ni empezado ningún
            # alimentador: con el fichero de cancelación esperaría a que conecte, y si
            # está colgado en la conexión, el botón Cancelar no haría nada.
            if (self.job.cancel.is_set() and cancel_file is not None
                    and conectado.is_set()):
                if not avisado:
                    Path(cancel_file).parent.mkdir(parents=True, exist_ok=True)
                    Path(cancel_file).write_text('cancelar\n', encoding='utf-8')
                    self.log('Cancelación pedida: se termina el alimentador en curso '
                             'y no se empieza otro.')
                    avisado = True
            elif self.job.cancel.is_set():
                cortar()
                reader.join(timeout=5)
                raise JobCancelled()
            time.sleep(0.2)
        reader.join(timeout=5)
        if cedido_en is not None:
            return CEDIDO                                  # salió solo al pedirle que parara (050:RF-48)
        from ...adaptadores.pf_arnes import SIN_RESPUESTA

        if es_pf and proc.returncode == SIN_RESPUESTA:
            # 019:RF-25: el vigía lo terminó porque DIgSILENT no respondió al conectar; sin
            # conectar no hizo nada, y repetirlo es seguro, como sin primera línea.
            if not _reintento:
                # 019:RF-23.
                self.log('Se reintenta una vez: DIgSILENT no respondió al conectar.')
                self.check_cancel()
                return self.run_process(original, env=env, cwd=cwd, cancel_file=cancel_file,
                                        limite_s=limite_s, limite_arranque_s=None if limite_implicito
                                        else limite_arranque_s, ceder=ceder, gracia_ceder_s=gracia_ceder_s,
                                        _reintento=True)                          # 113:RF-110: sin perder ceder
            raise PowerFactorySinRespuesta(
                'DIgSILENT no respondió al conectar, tampoco al reintentar. Cierre la ventana de '
                'PowerFactory si está abierta o compruebe la licencia, y reintente.')
        return proc.returncode

    @staticmethod
    def _terminar(proc: subprocess.Popen) -> None:
        """Termina el guion y sus hijos: el lanzador del venv deja vivo al Python real."""
        from ...adaptadores.powerfactory_env import terminar_arbol

        try:
            terminar_arbol(proc.pid)
        except (OSError, subprocess.SubprocessError):
            pass
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()


VARIABLE_REGISTRO = 'CSG_REGISTRO_TRABAJOS'


def registro_de_trabajos(pid: int) -> Path | None:
    """El fichero donde el servidor ``pid`` anota sus trabajos en curso (spec 001, RF-34).

    Solo lo tiene el servidor que arranca el lanzador (``CSG_REGISTRO_TRABAJOS`` con la
    carpeta): las pruebas que crean la app no escriben en la del operador.
    """
    carpeta = os.environ.get(VARIABLE_REGISTRO)
    return Path(carpeta) / f'{pid}.json' if carpeta else None


def trabajos_anotados(pid: int) -> int | None:
    """Los trabajos en curso que anotó el servidor ``pid``, o None si no anotó nada."""
    ruta = registro_de_trabajos(pid)
    try:
        datos = json.loads(ruta.read_text(encoding='utf-8')) if ruta else None
    except (OSError, ValueError):
        return None
    return datos.get('en_curso') if isinstance(datos, dict) and datos.get('pid') == pid else None


def _estado_del_resultado(resultado: Any) -> str:
    """El estado con que termina un trabajo que no falló (081:RF-17, RF-18, RF-20)."""
    estado = resultado.get('estado_trabajo') if isinstance(resultado, dict) else None
    return estado if estado in (PARCIAL, NO_CONVERGE) else DONE


def inicio_de_proceso(pid: int) -> float | None:
    """Cuándo arrancó ``pid``, o None si ya no existe: un pid solo no basta, Windows los reutiliza."""
    try:
        import psutil

        return psutil.Process(pid).create_time()
    except Exception:  # noqa: BLE001 - ni el proceso ni psutil: se da por muerto
        return None


def proceso_pendiente(identidad: dict | None) -> bool:
    """096:RF-6: un hijo vivo o de identidad ilegible bloquea repetir; nunca se le envían señales."""
    if identidad is None:
        return False
    try:
        import psutil
    except ImportError:
        return True
    try:
        pid, inicio = identidad['pid'], identidad['inicio']
        if type(pid) is not int or pid <= 0:
            return True
        actual = psutil.Process(pid).create_time()
        if type(inicio) not in (int, float) or not math.isfinite(inicio) or inicio <= 0:
            return True
        return actual == inicio
    except psutil.NoSuchProcess:
        return False
    except (ImportError, OSError, psutil.AccessDenied, KeyError, TypeError):
        return True


#: 116:RF-54: los trabajos terminados, uno por línea, junto al diario.
TRABAJOS_TERMINADOS = 'terminados.jsonl'


def registro_de_terminados() -> Path:
    """El registro de los trabajos terminados de esta web (065:RF-28: registros/trabajos)."""
    from ...dominio.runtime_paths import ruta_componente

    return ruta_componente('_trabajos') / TRABAJOS_TERMINADOS


def _ficheros_del_resultado(resultado: Any) -> list[str]:
    """Los ficheros que nombra el resultado de un trabajo (sus informes y libros), sin su contenido."""
    if not isinstance(resultado, dict):
        return []
    textos = [x for v in resultado.values() for x in (v if isinstance(v, list) else [v]) if isinstance(x, str)]
    return sorted({Path(x).name for x in textos if re.fullmatch(r'[^\r\n]{1,255}\.(json|xlsx|docx|pdf|dgs|csv|zip)', x)})


class DiarioTrabajos:
    """Lo que sobrevive a un reinicio de los trabajos sin terminar (086:RF-9).

    Los trabajos vivían solo en memoria: al caer la web, una calibración de horas desaparecía, sin
    rastro de hasta dónde llegó ni de qué dijo DIgSILENT. Cada trabajo sin terminar tiene aquí
    ``<id>.json`` y ``<id>.log``. Terminado con normalidad, los borra, salvo el recibo JSON de un sucesor
    relanzado: impide volver al ancestro si el servidor muere antes de marcarlo. Su resultado y su registro ya
    están donde siempre. Un fallo del diario se avisa en el log del servidor; si impide persistir
    la reserva de lanzamiento, el trabajo falla antes de crear un hijo sin recibo durable.
    """

    def __init__(self, carpeta: Path) -> None:
        self.carpeta = Path(carpeta)
        self._lock = threading.Lock()
        self._ficheros: dict[str, Any] = {}
        self._sincronizado: dict[str, float] = {}
        self._avance: dict[str, float] = {}
        self._mi_pid = os.getpid()
        self._mi_inicio = inicio_de_proceso(self._mi_pid)

    def _ruta(self, job_id: str, extension: str) -> Path:
        return self.carpeta / f'{job_id}.{extension}'

    def anotar(self, job: Job) -> bool:
        from ...dominio.util import write_json_atomic

        # El cerrojo cubre la lectura de TODOS los campos y su publicación durable.
        # Bloquear solo replace permitía que un avance restaurara cancel_requested=False.
        with job.diario_gate:
            try:
                write_json_atomic(self._ruta(job.id, 'json'), {
                    'id': job.id, 'kind': job.kind, 'title': job.title, 'workspace_id': job.workspace_id,
                    'lane': job.lane, 'usa_digsilent': job.usa_digsilent, 'status': job.status, 'progress': job.progress, 'error': job.error,
                    'result': job.result,
                    'created_at': job.created_at, 'started_at': job.started_at, 'finished_at': job.finished_at,
                    'pid': self._mi_pid, 'inicio_proceso': self._mi_inicio,
                    'reanudar': job.reanudar, 'relanzado': job.relanzado,
                    'relanzado_de': job.relanzado_de, 'cancel_requested': job.cancel.is_set(),
                    'proceso': job.proceso, 'traza': job.traza, 'resuelto': job.resuelto,
                })
                return True
            except (OSError, ValueError) as exc:
                logging.getLogger(__name__).warning('Diario de trabajos sin anotar %s: %s', job.id, exc)
                return False

    def avance(self, job: Job) -> None:
        ahora = time.monotonic()
        if ahora - self._avance.get(job.id, 0.0) >= INTERVALO_DIARIO_S:
            self._avance[job.id] = ahora
            self.anotar(job)

    def linea(self, job_id: str, texto: str) -> None:
        try:
            with self._lock:
                fichero = self._ficheros.get(job_id)
                if fichero is None:
                    self.carpeta.mkdir(parents=True, exist_ok=True)
                    fichero = self._ficheros[job_id] = self._ruta(job_id, 'log').open('a', encoding='utf-8')
                if fichero.tell() >= LIMITE_REGISTRO_BYTES:
                    return
                fichero.write(texto + '\n')
                # flush: sobrevive a matar el proceso; fsync de vez en cuando: a un corte de luz.
                fichero.flush()
                ahora = time.monotonic()
                if ahora - self._sincronizado.get(job_id, 0.0) >= INTERVALO_DIARIO_S:
                    self._sincronizado[job_id] = ahora
                    os.fsync(fichero.fileno())
        except (OSError, ValueError) as exc:
            logging.getLogger(__name__).warning('Registro del trabajo %s sin escribir: %s', job_id, exc)

    def _cerrar_registro(self, job_id: str) -> None:
        with self._lock:
            fichero = self._ficheros.pop(job_id, None)
            self._sincronizado.pop(job_id, None)
            self._avance.pop(job_id, None)
        if fichero is not None:
            fichero.close()

    def episodio(self, job: Job) -> None:
        """116:RF-54: una línea por trabajo terminado, para que entre como episodio: qué se pidió, qué dejó y cómo acabó.

        Los trabajos solo vivían en memoria (086:RF-114) y ninguna corrida de la web llegaba a los agentes."""
        datos = (job.reanudar or {}).get('datos')
        fila = {'id': job.id, 'kind': job.kind, 'status': job.status, 'workspace_id': job.workspace_id,
                'duracion_s': round(job.finished_at - job.started_at, 1) if job.finished_at and job.started_at else None,
                'parametros': datos if isinstance(datos, dict) else {}, 'salidas': _ficheros_del_resultado(job.result),
                'error': job.error}
        with self._lock:
            self.carpeta.mkdir(parents=True, exist_ok=True)
            with (self.carpeta / TRABAJOS_TERMINADOS).open('a', encoding='utf-8') as f:
                f.write(json.dumps(fila, ensure_ascii=False, default=str) + '\n')

    def terminar(self, job: Job) -> None:
        """096:RF-6: conservar el recibo final de un sucesor; el registro largo ya no hace falta.

        081:RF-103: el registro de un trabajo fallido o cancelado se conserva (sin su diario, que no se reanuda): es lo
        único que dice qué midió y por qué se paró. Pisco (2026-12-12): al cancelar la escalera de obras se borró su
        registro y el de la recalibración, y la causa de dos horas de medidas sobre una red sin sus cargas se tuvo que
        reconstruir de los informes sueltos.
        """
        with job.diario_gate:
            # 081:RF-103: también el de un trabajo «parcial». Pisco (2026-12-12 03:01): la recalibración terminó
            # «parcial» a los cuatro minutos y su registro se borró al cerrar; no quedó cómo saber qué paso falló.
            if job.status in (FAILED, CANCELLED, PARCIAL) and not job.relanzado_de:
                try:
                    self._cerrar_registro(job.id)
                    self._ruta(job.id, 'json').unlink(missing_ok=True)
                except OSError as exc:
                    logging.getLogger(__name__).warning('Diario del trabajo %s sin retirar: %s', job.id, exc)
                return
            if not job.relanzado_de:
                self.olvidar(job.id)
                return
            if self.anotar(job):
                try:
                    self._cerrar_registro(job.id)
                    self._ruta(job.id, 'log').unlink(missing_ok=True)
                except OSError as exc:
                    logging.getLogger(__name__).warning('Registro final de %s sin retirar: %s', job.id, exc)

    def olvidar(self, job_id: str) -> None:
        """El trabajo terminó: Windows no deja borrar un fichero abierto, primero se cierra."""
        try:
            self._cerrar_registro(job_id)
            self._ruta(job_id, 'json').unlink(missing_ok=True)
            self._ruta(job_id, 'log').unlink(missing_ok=True)
        except OSError as exc:
            logging.getLogger(__name__).warning('Diario del trabajo %s sin retirar: %s', job_id, exc)

    def registro(self, job_id: str, ultimas: int = 2000) -> list[str] | None:
        """Las últimas líneas del registro, o None si este trabajo no tiene."""
        with self._lock:
            fichero = self._ficheros.get(job_id)
            if fichero is not None:
                fichero.flush()
        try:
            lineas = self._ruta(job_id, 'log').read_text(encoding='utf-8', errors='replace').splitlines()
        except OSError:
            return None
        return lineas[-ultimas:]

    def recuperar(self) -> list[Job]:
        """Lo que quedó a medias de un servidor anterior, como interrumpido.

        El de un servidor que sigue vivo no se toca: sigue en marcha, y marcarlo interrumpido
        sería mentira; por eso se compara también la hora de arranque del proceso.
        """
        if not self.carpeta.is_dir():
            return []
        trabajos: list[Job] = []
        leidos: dict[str, Job] = {}
        servidores_vivos: set[str] = set()
        for ruta in sorted(self.carpeta.glob('*.json')):
            try:
                datos = json.loads(ruta.read_text(encoding='utf-8'))
                job = Job(kind=str(datos['kind']), title=str(datos['title']),
                          workspace_id=str(datos['workspace_id']), lane=str(datos['lane']),
                          fn=lambda _ctx: None, id=str(datos['id']), status=str(datos['status']),
                          progress=datos.get('progress'), error=datos.get('error'), result=datos.get('result'),
                          created_at=float(datos['created_at']), started_at=datos.get('started_at'),
                          finished_at=datos.get('finished_at'),
                          reanudar=datos.get('reanudar') if isinstance(datos.get('reanudar'), dict) else None,
                          relanzado_de=datos.get('relanzado_de'), proceso=datos.get('proceso'),
                          relanzado=bool(datos.get('relanzado')), resuelto=bool(datos.get('resuelto')),
                          traza=referencia_soporte.valida(datos.get('traza')) or referencia_soporte.nueva())
            except (OSError, ValueError, KeyError, TypeError) as exc:
                logging.getLogger(__name__).warning('Diario de trabajos ilegible, %s: %s', ruta.name, exc)
                continue
            if datos.get('cancel_requested'):
                job.cancel.set()
            leidos[job.id] = job
            job.usa_digsilent = bool(datos.get('usa_digsilent', job.lane == 'powerfactory'))
            if job.lane not in LANES:
                # De una versión con otros carriles (002:RF-40): el de su tipo; si el tipo ya no existe, el que
                # correspondía a su carril antiguo. Solo se consulta: un trabajo recuperado no vuelve a la cola.
                job.lane = _carril_en_la_tabla(job.kind) or CARRILES_ANTIGUOS.get(job.lane, 'conversion')
            if job.status not in FINISHED:
                pid, inicio = datos.get('pid'), datos.get('inicio_proceso')
                if type(pid) is int and (inicio_de_proceso(pid) == inicio if inicio is not None
                                         else pid == self._mi_pid):
                    servidores_vivos.add(job.id)
                    continue
                registro = self._ruta(job.id, 'log')
                job.finished_at = registro.stat().st_mtime if registro.is_file() else ruta.stat().st_mtime
                job.error = ('El servidor se detuvo con este trabajo a medias: no terminó y su resultado no '
                             'vale. Su registro se conserva; retómelo si hace falta.')
                if isinstance(job.proceso, dict) and job.proceso.get('estado') == 'lanzando':
                    job.error += (' No se confirmó la identidad del trabajador que se estaba lanzando; '
                                  'requiere revisión antes de repetir, sin terminar procesos ambiguos.')
                job.status = INTERRUMPIDO
                self.anotar(job)
            trabajos.append(job)
        trabajos.sort(key=lambda j: j.created_at)
        ancestros_con_sucesor = {j.relanzado_de for j in leidos.values() if j.relanzado_de}
        for job in trabajos:
            if job.id in ancestros_con_sucesor:
                # El sucesor puede pertenecer a un servidor vivo y no aparecer en list().
                # Derivar su exclusión no reescribe el recibo ni se adjudica ese trabajo.
                job.relanzado = True
        enlaces = {identidad: set() for identidad in leidos}
        for j in leidos.values():
            if j.relanzado_de in enlaces:
                enlaces[j.id].add(j.relanzado_de)
                enlaces[j.relanzado_de].add(j.id)

        def cadena(semillas: set[str]) -> set[str]:
            conservar, pendientes = set(semillas), list(semillas)
            while pendientes:
                for relacionado in enlaces[pendientes.pop()] - conservar:
                    conservar.add(relacionado)
                    pendientes.append(relacionado)
            return conservar

        protegidos = cadena(servidores_vivos | {j.id for j in trabajos
            if (j.status == INTERRUMPIDO or j.status not in FINISHED) and proceso_pendiente(j.proceso)})
        residuo = [j for j in trabajos if j.id not in protegidos]
        conservar = cadena(protegidos | {j.id for j in residuo[-MAX_INTERRUMPIDOS:]})
        # La cap es para el residuo seguro: un reloj atrasado o un hijo vivo no autorizan
        # romper una cadena que impide duplicar, ni borrar su log para cumplir una cifra.
        for viejo in trabajos:
            if viejo.id not in conservar:
                self.olvidar(viejo.id)
        return [j for j in trabajos if j.id in conservar]


def _descarga_en_disco(job: Job) -> bool:
    """086:RF-114: una descarga preparada se sirve por su trabajo mientras el fichero exista."""
    ruta = getattr(job, '_archivo_zip', None)
    try:
        return ruta is not None and Path(ruta).is_file()
    except OSError:
        return True


class JobManager:
    def __init__(self, emit: Emit, *, diario: Path | None = None) -> None:
        self._emit = emit
        self._jobs: dict[str, Job] = {}
        self._queues = {lane: queue.Queue() for lane in LANES}
        self._threads: dict[str, threading.Thread] = {}
        self._lock = threading.Lock()
        self._closing = False
        self._admision = threading.RLock()
        self.digsilent = RecursoDIgSILENT()                                      # 002:RF-42
        self._diario = DiarioTrabajos(diario) if diario is not None else None
        if self._diario is not None:
            for job in self._diario.recuperar():
                self._jobs[job.id] = job
                # Un recibo final se consulta, no vuelve a disparar custodia/capturas al arrancar.
                if job.status != INTERRUMPIDO:
                    continue
                try:
                    self._emit(job.workspace_id, 'job', job.public())
                except Exception as exc:  # noqa: BLE001 - un espacio que ya no está no impide arrancar
                    logging.getLogger(__name__).warning('Trabajo interrumpido %s sin publicar: %s', job.id, exc)

    def registro(self, job_id: str, ultimas: int = 2000) -> list[str] | None:
        """El registro guardado de un trabajo, también de uno interrumpido en otra ejecución."""
        return self._diario.registro(job_id, ultimas) if self._diario is not None else None

    def reanudables(self) -> list[Job]:
        """096:RF-5, RF-6: por espacio, el último interrumpido que se puede repetir y aún no se relanzó."""
        ultimos: dict[str, Job] = {}
        todos = self.list()
        ancestros = {j.relanzado_de for j in todos if j.relanzado_de}
        bloqueados = {j.workspace_id for j in todos if (j.status == INTERRUMPIDO or j.status not in FINISHED)
                      and proceso_pendiente(j.proceso)}
        for job in sorted(todos, key=lambda j: j.created_at):
            if job.status == INTERRUMPIDO:
                ultimos[job.workspace_id] = job
            elif job.status not in FINISHED:
                ultimos.pop(job.workspace_id, None)
        return [j for j in ultimos.values() if j.reanudar and not j.relanzado and not j.cancel.is_set()
                and j.id not in ancestros
                and j.workspace_id not in bloqueados]

    def marcar_relanzado(self, job: Job) -> None:
        """096:RF-6: un interrumpido se relanza una sola vez, también tras otro reinicio."""
        with job.diario_gate:
            anterior = job.relanzado
            job.relanzado = True
            if self._diario is not None and not self._diario.anotar(job):
                job.relanzado = anterior
                raise OSError('No se pudo guardar el relanzado durable; la recuperación requiere revisión.')

    def mantenimiento_si_libre(self, fn: Callable[[], Any]) -> Any:
        """062:RF-3: comprobar inactividad y limpiar excluye nuevas admisiones."""
        with self._admision:
            if self.en_curso():
                return None
            return fn()

    # -------------------------------------------------------------- consultas
    def get(self, job_id: str) -> Job | None:
        return self._jobs.get(job_id)

    def list(self, workspace_id: str | None = None) -> list[Job]:
        # Copia bajo el cerrojo: las peticiones llegan en hilos distintos y recorrer el
        # diccionario mientras otra encola un trabajo lanza «changed size during iteration».
        with self._lock:
            todos = list(self._jobs.values())
        jobs = [j for j in todos
                if workspace_id is None or j.workspace_id == workspace_id]
        return sorted(jobs, key=lambda j: j.created_at)

    def active(self, workspace_id: str) -> list[Job]:
        return [j for j in self.list(workspace_id) if j.status not in FINISHED]

    def comprobar_exclusivo(self) -> None:
        """086:RF-86: ``TrabajoRechazado`` si corre un trabajo exclusivo (la copia de los datos)."""
        exclusivo = next((j for j in self.list() if j.kind in EXCLUSIVOS and j.status not in FINISHED), None)
        if exclusivo is not None:
            raise TrabajoRechazado(f'Se está haciendo la copia de los datos («{exclusivo.title}»): espere a que '
                                   'termine o cancélela.')

    def en_curso(self) -> int:
        """Trabajos sin terminar en todos los espacios: el lanzador no cierra un servidor con ellos."""
        return sum(1 for j in self.list() if j.status not in FINISHED)

    # -------------------------------------------------------------- acciones
    def submit(
        self, workspace_id: str, kind: str, title: str,
        fn: Callable[[JobContext], Any], *, lane: str | None = None, digsilent: bool | None = None,
        reanudar: dict | None = None, relanzado_de: str | None = None,
    ) -> Job:
        """Encola un trabajo en el carril de su tipo (002:RF-40).

        ``lane`` solo cuando el tipo no basta (una orden de cancelar al asistente va a «control»); ``digsilent`` solo
        para los tipos de ``DIGSILENT_SEGUN_LA_ORDEN``: los demás lo dicen en ``USAN_DIGSILENT``.
        """
        if lane is None:
            lane = carril_de(kind)
        if digsilent is None:
            digsilent = kind in USAN_DIGSILENT
        with self._admision:
            return self._admitir(workspace_id, kind, title, fn, lane=lane, digsilent=digsilent,
                                 reanudar=reanudar, relanzado_de=relanzado_de)

    def _admitir(
        self, workspace_id: str, kind: str, title: str,
        fn: Callable[[JobContext], Any], *, lane: str, digsilent: bool,
        reanudar: dict | None = None, relanzado_de: str | None = None,
    ) -> Job:
        if lane not in LANES:
            raise ValueError(f'carril desconocido: {lane}')
        if self._closing:
            raise RuntimeError('el servidor se está cerrando')
        self.comprobar_exclusivo()
        # 086:RF-114: la cola tiene tope por espacio y carril; el rechazo va antes del recibo, el evento y la cola.
        en_espera = sum(1 for j in self.list(workspace_id) if j.lane == lane and j.status == QUEUED)
        if en_espera >= tope_de_entorno('CSG_TRABAJOS_EN_COLA_MAX', COLA_MAX):
            raise TrabajoRechazado(f'Ya hay {en_espera} trabajos esperando su turno en esta cola del espacio: '
                                   'espere a que avancen o cancele alguno antes de añadir otro.')
        activos = [j for j in self.list() if j.status not in FINISHED]
        if kind in EXCLUSIVOS and activos:
            raise TrabajoRechazado(f'Hay {cuenta(len(activos), "trabajo", "trabajos")} en curso: la copia se hace con la web en reposo.')
        reservado = reserva_de_digsilent(activos, workspace_id, digsilent, TRABAJO_PROPIO.get())
        if reservado:
            raise TrabajoRechazado(reservado)                                    # 086:RF-132
        job = Job(kind=kind, title=title, workspace_id=workspace_id, lane=lane, fn=fn,
                  reanudar=reanudar, relanzado_de=relanzado_de, usa_digsilent=digsilent)
        # 086:RF-112: con diario, ningún trabajo (nuevo o sucesor) entra en la cola sin su recibo durable.
        if self._diario is not None and not self._diario.anotar(job):
            que = 'del sucesor' if relanzado_de else 'del trabajo'
            raise OSError(f'No se pudo guardar el recibo durable {que}; no se admite ni ejecuta.')
        with self._lock:
            self._jobs[job.id] = job
            self._ensure_worker(lane)
        self._anotar()
        try:
            self._emit(workspace_id, 'job', job.public())
        except Exception:
            # 061:RF-10: un fallo del registro inicial no deja reservado el carril
            # ni permite ejecutar un trabajo cuya admisión no se pudo observar.
            with self._lock:
                self._jobs.pop(job.id,None)
            if self._diario is not None:
                self._diario.olvidar(job.id)  # Aún no entró en la cola ni pudo ejecutar efectos.
            self._anotar()
            raise
        self._queues[lane].put(job)
        return job

    def _anotar(self) -> None:
        """Los trabajos en curso, en el registro que lee el lanzador (spec 001, RF-34)."""
        ruta = registro_de_trabajos(os.getpid())
        if ruta is None:
            return
        try:
            from ...dominio.util import write_json_atomic

            write_json_atomic(ruta, {'pid': os.getpid(), 'en_curso': self.en_curso(),
                                     'hora': time.time()})
        except OSError:
            pass

    def cancel(self, job_id: str) -> Job | None:
        job = self._jobs.get(job_id)
        if job is None or job.status in FINISHED:
            return job
        with job.gate:
            if job.irrevocable:
                return job
            job.cancel.set()
            # 113:RF-110: decidido bajo el mismo candado con que el carril lo pasa a en curso; leído fuera, el carril podía
            # empezarlo entre medias: quedaba «cancelado» mientras corría y se cerraba dos veces.
            sin_empezar = job.status == QUEUED
            if self._diario is not None and not self._diario.anotar(job):
                raise OSError('No se pudo guardar la cancelación durable; sigue pedida en memoria y requiere revisión.')
        if sin_empezar:
            # Aún no empezó: se da por cancelado ya; el hilo lo saltará al sacarlo.
            self._finish(job, CANCELLED)
        else:
            self._emit(job.workspace_id, 'job', job.public())
        return job

    def shutdown(self, timeout_s: float = 30.0) -> None:
        """Cancela lo pendiente y espera a que lo que corre cierre limpio.

        Es la misma regla que el cierre de la ventana de escritorio: matar el hilo a
        mitad de un alimentador dejaba ficheros truncados indistinguibles de válidos.
        El motor, al ver la cancelación, descarta el alimentador en curso entero.
        """
        # Toda admisión que pasó la guardia termina antes de cerrar; las posteriores
        # se rechazan. No esperar a workers bajo _admision: pueden encolar otros pasos.
        with self._admision:
            self._closing = True
            trabajos = self.list()
            hilos = tuple(self._threads.values())
        errores = []
        for job in trabajos:
            if job.status not in FINISHED:
                try:
                    self.cancel(job.id)
                except Exception as exc:  # el cierre debe liberar el resto aunque falle persistir o notificar
                    errores.append(f'{job.id}: {exc}')
        for lane in LANES:
            self._queues[lane].put(None)
        deadline = time.time() + timeout_s
        for thread in hilos:
            thread.join(timeout=max(0.0, deadline - time.time()))
        if errores:
            raise OSError('El cierre terminó con cancelaciones sin confirmar: ' + '; '.join(errores))

    # -------------------------------------------------------------- interno
    def _depurar(self, workspace_id: str) -> None:
        """086:RF-114: deja como mucho el tope de terminados del espacio, quitando los más antiguos.

        Nunca un interrumpido, uno de una cadena de relanzados, el último de cada tipo (el ajuste, la base y la
        máxima lo buscan por su id) ni una descarga con su fichero en disco. Si solo quedan protegidos, se pasa del
        tope: perder un recibo es peor que guardar unos pocos de más.
        """
        tope = tope_de_entorno('CSG_TRABAJOS_TERMINADOS_MAX', TERMINADOS_MAX)
        with self._lock:
            todos = list(self._jobs.values())
        terminados = sorted((j for j in todos if j.workspace_id == workspace_id and j.status in FINISHED),
                            key=lambda j: j.created_at)
        sobran = len(terminados) - tope
        if sobran <= 0:
            return
        cadenas = {j.relanzado_de for j in todos if j.relanzado_de} | {j.id for j in todos if j.relanzado_de}
        ultimo_de_tipo = {j.kind: j.id for j in terminados}
        quitar = []
        for j in terminados:
            if sobran <= 0:
                break
            if (j.status == INTERRUMPIDO or j.id in cadenas or ultimo_de_tipo[j.kind] == j.id
                    or _descarga_en_disco(j)):
                continue
            quitar.append(j.id)
            sobran -= 1
        with self._lock:
            for job_id in quitar:
                self._jobs.pop(job_id, None)

    def _ensure_worker(self, lane: str) -> None:
        thread = self._threads.get(lane)
        if thread is not None and thread.is_alive():
            return
        thread = threading.Thread(target=self._worker, args=(lane,),
                                  name=f'csg-{lane}', daemon=True)
        self._threads[lane] = thread
        thread.start()

    def _worker(self, lane: str) -> None:
        q = self._queues[lane]
        while True:
            job = q.get()
            if job is None:
                return
            if job.status != QUEUED:
                continue
            try:
                self._run(job)
            except Exception as exc:  # noqa: BLE001 - 086:RF-112: la infraestructura no mata el carril
                self._rescatar(job, exc)

    def _rescatar(self, job: Job, exc: BaseException) -> None:
        """086:RF-112: un fallo fuera del cuerpo (diario, evento) termina el trabajo con su causa; el hilo sigue."""
        logging.getLogger(__name__).error('Trabajo %s sin terminar por un fallo de infraestructura: %r', job.id, exc)
        if job.status in FINISHED:
            return
        job.error = (f'Fallo de infraestructura ({exc.__class__.__name__}: {exc}): el trabajo no terminó y su '
                     'resultado no vale; el registro del servidor dice dónde.')
        self._finish(job, FAILED)

    def _run(self, job: Job) -> None:
        with job.gate:                                                          # 113:RF-110
            if job.status != QUEUED or job.cancel.is_set():
                return
            job.status = RUNNING
        job.started_at = time.time()
        if self._diario is not None:
            self._diario.anotar(job)
        try:
            self._emit(job.workspace_id, 'job', job.public())
            ctx = JobContext(job, self._emit, self._diario)
            # 100:RF-16: la importación no borra un proyecto que otro trabajo de cualquier espacio tiene en cola o
            # en curso (25-11: dos clientes importaban el mismo alimentador y se borraban el proyecto en cola).
            ctx.pendientes = lambda: [j for j in self.list() if j is not job and j.status not in FINISHED]
            if job.relanzado_de:
                # 096:RF-5, RF-7
                ctx.log(f'Se relanza solo el trabajo {job.relanzado_de}, interrumpido al caer la web.')
        except Exception as exc:  # noqa: BLE001 - 086:RF-112: un inicio que no se pudo observar no se ejecuta
            job.error = f'No se pudo publicar el inicio del trabajo ({exc}); no se ejecutó.'
            self._finish(job, FAILED)
            return
        if job.usa_digsilent and job.kind in DIGSILENT_AL_USARLO:
            ctx.tomar_digsilent = lambda: self._tomar_digsilent(job, ctx)            # 113:RF-114
        elif job.usa_digsilent and not self._tomar_digsilent(job, ctx):
            ctx.log(f'--- {job.title}: cancelado mientras esperaba DIgSILENT; no llegó a usarlo ---')   # 002:RF-43
            self._finish(job, CANCELLED)
            return
        try:
            self._ejecutar(job, ctx)
        finally:
            self.digsilent.soltar(job)                                           # 002:RF-43: siempre

    def _tomar_digsilent(self, job: Job, ctx: JobContext) -> bool:
        """002:RF-42: espera a DIgSILENT diciendo en su avance y su Registro qué trabajo lo tiene."""
        esperado = []

        def avisar(quien: Job) -> None:
            esperado.append(quien)
            donde = '' if quien.workspace_id == job.workspace_id else ' en otro espacio'
            texto = f'Espera a DIgSILENT: lo tiene «{quien.title}»{donde}.'
            ctx.log(texto)
            ctx.progress(0, 1, texto)

        if not self.digsilent.tomar(job, avisar):
            return False
        if esperado:
            ctx.log('DIgSILENT libre: empieza.')
            job.progress = None
        return True

    @staticmethod
    def _decir_tiempos(ctx: JobContext) -> None:
        """118:RF-20, RF-21: al final de cada trabajo, sus etapas más largas y las que pasan del presupuesto del perfil.
        Informa y nunca decide el resultado: si el perfil no se lee, el trabajo termina igual."""
        if not ctx.cronometro.resumen():
            return
        try:
            from ...dominio.perfil_empresa import completar_planeamiento, datos_perfil

            ctx.log(frase(ctx.cronometro))
            presupuesto = (completar_planeamiento(datos_perfil())[0].get('escalera') or {}).get('presupuesto_s')
            for aviso in excedidos(ctx.cronometro, presupuesto):
                ctx.log(f'Aviso: {aviso}')
        except Exception as exc:  # noqa: BLE001 - justificado: el tiempo informa, no decide el trabajo
            logging.getLogger(__name__).warning('Tiempo por etapa sin decir: %r', exc)

    def _ejecutar(self, job: Job, ctx: JobContext) -> None:
        from .suspension import sin_suspender, suspendido_s

        repetido = False
        while True:
            dormido_antes = suspendido_s()
            try:
                with sin_suspender(), referencia_soporte.en_traza(job.traza):          # 096:RF-1, 086:RF-127
                    job.result = job.fn(ctx)
                self._decir_tiempos(ctx)
                break
            except JobCancelled:
                self._decir_tiempos(ctx)
                ctx.log(f'--- {job.title}: cancelado ---')
                self._finish(job, CANCELLED)
                return
            except Exception as exc:  # noqa: BLE001 - borde: el trabajo informa, no tumba el hilo
                # 086:RF-15: sin GPU no es un fallo del programa: el Registro lo dice en una línea, sin la traza.
                ctx.log(str(exc) if _es_sin_gpu(exc) else traceback.format_exc())
                dormido = suspendido_s() - dormido_antes
                # 096:RF-2 a RF-4: tras una suspensión, una vez; nunca cancelado ni sin suspensión.
                if not repetido and dormido >= SUSPENSION_MINIMA_S and not job.cancel.is_set():
                    repetido = True
                    ctx.log(f'El equipo estuvo suspendido {dormido / 60:.1f} min durante «{job.title}» y falló: '
                            f'se repite una vez, solo. Error: {str(exc) or exc.__class__.__name__}')  # 096:RF-2
                    continue
                self._decir_tiempos(ctx)
                job.error = str(exc) or exc.__class__.__name__
                self._finish(job, FAILED)
                return
        # Un lote cancelado devuelve igual su manifiesto: se conserva como resultado.
        self._finish(job, CANCELLED if job.cancel.is_set() else _estado_del_resultado(job.result))

    def _resolver_anteriores(self, job: Job) -> None:
        """086:RF-190: los interrumpidos, fallidos o cancelados del mismo tipo y ámbito quedan resueltos, también en disco."""
        def ambito(j: Job) -> tuple[str, str, str]:
            return j.workspace_id, j.kind, j.title.removesuffix(' (reintento)')

        for otro in self.list(job.workspace_id):
            if (otro.status not in (INTERRUMPIDO, FAILED, CANCELLED) or otro.resuelto
                    or otro.created_at >= job.created_at or ambito(otro) != ambito(job)):
                continue
            otro.resuelto = True
            if otro.status == INTERRUMPIDO and self._diario is not None:
                self._diario.anotar(otro)          # los otros dos no tienen diario que recuperar (081:RF-103)

    def _finish(self, job: Job, status: str) -> None:
        job.status = status
        job.finished_at = time.time()
        # 086:RF-112: el estado final ya está en memoria y se consulta con get(); que el diario o el evento fallen se
        # dice en el log del servidor, sin volver a llamar al mismo observador roto ni matar el carril.
        try:
            if self._diario is not None:
                self._diario.terminar(job)
                self._diario.episodio(job)                                        # 116:RF-54
        except Exception as exc:  # noqa: BLE001 - ver arriba
            logging.getLogger(__name__).error('Diario del trabajo %s sin cerrar: %r', job.id, exc)
        if status == DONE:
            self._resolver_anteriores(job)
        self._depurar(job.workspace_id)
        self._anotar()
        try:
            self._emit(job.workspace_id, 'job', job.public())
        except Exception as exc:  # noqa: BLE001 - ver arriba
            logging.getLogger(__name__).error('Final del trabajo %s sin publicar: %r', job.id, exc)

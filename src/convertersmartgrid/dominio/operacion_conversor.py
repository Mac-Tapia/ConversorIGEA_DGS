"""Lo que el agente de operación tiene que saber del conversor: qué entregables hay, qué módulo consume qué, qué fallos
aparecen y qué los corrige (spec 114, RF-177 a RF-180).

Usuario, 2026-12-30: «los agentes deben controlar, ejecutar código, corregir los fallos del conversor». Hasta ese día
los dos MADRL solo elegían obras y transferencias; la tupla del conversor entero (``dec_pomdp_conversor``) y sus acciones
(``acciones_conversor``) existían, pero ninguna política las usaba.

Nada de lo que hay aquí repite una regla: las dependencias salen de ``contratos_modulos.MODULOS`` y los fallos de la red,
de ``dec_pomdp_conversor.FALLOS``. Solo se añaden los fallos del propio trabajo (el fichero dañado, el turno de
DIgSILENT, el corte y el error de código), que no son de la red.

Puro: solo datos y reglas.
"""
from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Collection, Iterable
from dataclasses import dataclass
from functools import lru_cache

from .contratos_modulos import MODULOS
from .dec_pomdp_conversor import CORRECCIONES, FALLOS

#: 114:RF-177: el módulo que cada tarea del catálogo deja hecho. ``buscar_maxima`` y ``cargar_fuente`` son pasos previos.
MODULO_DE_TAREA: dict[str, str] = {
    'convertir': 'conversion', 'flujo': 'importacion', 'escanear': 'escaneo', 'cruzar_clientes': 'demanda',
    'calibrar': 'calibracion', 'recalibrar': 'calibracion', 'pronostico': 'proyeccion',
    'cargas_nuevas': 'cargas_nuevas', 'optimizar_con_proyecto': 'obras', 'estudios': 'estudios',
    'informe_estudio': 'informes', 'pide': 'pide', 'pit_expediente': 'pit', 'vad_empresa_modelo': 'vad',
    'vnr_estudio': 'vnr'}
#: Las tareas del agente, en su orden fijo: el índice de una acción es la política, y no puede moverse.
TAREAS_DEL_AGENTE: tuple[str, ...] = ('cargar_fuente', 'buscar_maxima', *MODULO_DE_TAREA)
#: Los módulos que el agente puede dejar hechos, en el orden de ``MODULOS``.
MODULOS_DEL_AGENTE: tuple[str, ...] = tuple(m.nombre for m in MODULOS if m.nombre in set(MODULO_DE_TAREA.values()))
#: Lo que se le puede pedir: el módulo que tiene que quedar hecho.
ENTREGABLES: tuple[str, ...] = MODULOS_DEL_AGENTE
#: Los módulos cuya tarea pide un proyecto de DIgSILENT (dato obligatorio del catálogo; una prueba los compara): sin la
#: importación no hay proyecto, aunque su contrato no lo repita (el del PIDE solo nombra la proyección).
CON_PROYECTO = frozenset({'escaneo', 'calibracion', 'cargas_nuevas', 'obras', 'estudios', 'informes', 'pide'})
#: Lo que solo tiene sentido con una clase de fuente (contrato de ``vnr``: «la red VNR-GIS convertida»).
CLASE_EXIGIDA: dict[str, str] = {'vnr': 'vnr'}


@lru_cache(maxsize=None)
def dependencias(modulo: str) -> tuple[str, ...]:
    """Los módulos cuya salida es una entrada obligatoria de ``modulo`` (``contratos_modulos``), y la importación si su
    tarea trabaja sobre un proyecto."""
    m = next(x for x in MODULOS if x.nombre == modulo)
    return tuple(dict.fromkeys(e.origen.split(':', 1)[1] for e in m.entradas
                               if e.obligatoria and e.origen.startswith('modulo:'))
                 | dict.fromkeys(['importacion'] if modulo in CON_PROYECTO else []))


def plan_de(entregable: str, hechos: Collection[str] = ()) -> list[str]:
    """Los módulos que faltan para ``entregable``, en orden: la secuencia del conversor."""
    orden: list[str] = []

    def visitar(modulo: str) -> None:
        if modulo in hechos or modulo in orden:
            return
        for d in dependencias(modulo):
            visitar(d)
        orden.append(modulo)

    visitar(entregable)
    return orden


# ------------------------------------------------------------------ fallos y correcciones (RF-178)
#: Las correcciones del agente: las de la red (``dec_pomdp_conversor.CORRECCIONES``) y las del trabajo.
CORRECCIONES_DEL_TRABAJO: dict[str, str] = {
    'reintentar': 'repetir el trabajo cortado, que retoma lo hecho (086:RF-9, 026:RF-43)',
    'esperar_turno': 'esperar el turno de DIgSILENT (019)',
    'pedir_fichero': 'pedir al operador el fichero bueno',
    'proponer_arreglo': 'arreglo de código del asistente en una copia aparte, con sus pruebas (026:RF-26)'}
DIAGNOSTICAR = 'diagnosticar'
ENTREGAR = 'entregar_al_operador'
ACCIONES_CORRECTOR: tuple[str, ...] = (DIAGNOSTICAR, *CORRECCIONES, *CORRECCIONES_DEL_TRABAJO, ENTREGAR)

_DE_LA_RED = ('importacion', 'calibracion', 'cargas_nuevas', 'obras', 'estudios', 'pide')
_CON_VARIACIONES = ('cargas_nuevas', 'obras', 'estudios', 'pide')


@dataclass(frozen=True)
class Causa:
    """Lo que de verdad pasó: el agente ve ``sintoma``; la causa, solo si diagnostica."""
    nombre: str
    sintoma: str
    modulos: tuple[str, ...]
    corrigen: tuple[str, ...]
    cita: str


#: De cada fallo de la red: qué se ve sin diagnosticar y en qué módulos aparece.
_SINTOMA: dict[str, tuple[str, tuple[str, ...]]] = {
    'no_converge': ('no_converge', _DE_LA_RED),
    'transformador_impide_converger': ('no_converge', ('calibracion', 'cargas_nuevas')),
    'regulador_invertido': ('no_converge', _DE_LA_RED),
    'tomas_apagadas': ('no_converge', _DE_LA_RED),
    'variacion_inactiva': ('no_converge', _CON_VARIACIONES),
    'hora_anterior_a_la_etapa': ('obra_sin_efecto', ('obras', 'estudios', 'pide')),
    'tension_indefinida': ('tension_anomala', _DE_LA_RED),
    'barra_a_cero': ('tension_anomala', _DE_LA_RED),
    'red_no_convergida_al_importar': ('red_no_converge_al_importar', ('importacion',)),
}
_CON_DIGSILENT = tuple(m.nombre for m in MODULOS if 'digsilent' in m.recursos and m.nombre in MODULOS_DEL_AGENTE)

CAUSAS: tuple[Causa, ...] = (
    *(Causa(f.nombre, *_SINTOMA[f.nombre],
            tuple(c.split(':', 1)[1] for c in f.corrigen if c.startswith('corrector:')), f.cita) for f in FALLOS),
    Causa('digsilent_ocupado', 'digsilent_ocupado', _CON_DIGSILENT, ('esperar_turno',), '019'),
    Causa('trabajo_interrumpido', 'trabajo_fallido', MODULOS_DEL_AGENTE, ('reintentar',), '086:RF-9'),
    Causa('entrada_danada', 'trabajo_fallido', ('conversion', 'demanda', 'proyeccion', 'cargas_nuevas', 'pit', 'vad'),
          ('pedir_fichero',), '«invalid Zip archive» en el registro de trabajos del 2026-12-29'),
    Causa('error_de_codigo', 'trabajo_fallido', MODULOS_DEL_AGENTE, ('proponer_arreglo',), '026:RF-26'),
)
SINTOMAS: tuple[str, ...] = tuple(dict.fromkeys(c.sintoma for c in CAUSAS))


#: Lo que dice el error de un trabajo, por su síntoma; lo que no encaja es un trabajo fallido sin más.
_DICE: tuple[tuple[str, str], ...] = (
    ('red_no_converge_al_importar', r'import\w*.*no converg|no converg\w*.*import'),
    ('no_converge', r'no (?:\w+ )?converg|sin converger'),
    ('digsilent_ocupado', r'(?:digsilent|powerfactory).*(?:ocupad|en uso|turno|abierto)|turno de digsilent'),
    ('obra_sin_efecto', r'(?:obra|variaci[oó]n)\w*.*sin efecto'),
    ('tension_anomala', r'tensi[oó]n\w*.*(?:an[oó]mala|indefinida|a cero|nan)'),
)


def sintoma_de(error: str) -> str:
    """114:RF-185: el síntoma que ve el agente en el error de un trabajo real."""
    texto = ' '.join(error.lower().split())
    return next((s for s, patron in _DICE if re.search(patron, texto)), 'trabajo_fallido')


def causas_de(modulo: str) -> tuple[Causa, ...]:
    return tuple(c for c in CAUSAS if modulo in c.modulos)


def causas_posibles(sintoma: str, modulo: str | None) -> tuple[Causa, ...]:
    """Las causas que explican un síntoma en un módulo; si ninguna es de ese módulo, todas las del síntoma."""
    todas = tuple(c for c in CAUSAS if c.sintoma == sintoma)
    return tuple(c for c in todas if modulo in c.modulos) or todas


def corrige(accion: str, causa: Causa) -> bool:
    return accion in causa.corrigen


#: Lo que hace hoy el conversor ante cada síntoma, en su orden: el oráculo, los transformadores y lo que informa
#: DIgSILENT (``correcciones_convergencia``), y después las de la 118. Es la referencia que la política debe superar.
SECUENCIA_ACTUAL: dict[str, tuple[str, ...]] = {
    'no_converge': tuple(CORRECCIONES), 'red_no_converge_al_importar': ('oraculo',),
    'obra_sin_efecto': ('variaciones_y_hora',), 'tension_anomala': ('digsilent',),
    'digsilent_ocupado': ('esperar_turno',), 'trabajo_fallido': ('reintentar', 'pedir_fichero', 'proponer_arreglo')}


@lru_cache(maxsize=None)
def reservada(entregable: str, clase: str, causa: str, *, una_de: int = 5) -> bool:
    """114:RF-181: una de cada cinco combinaciones de entregable, fuente y causa no se entrena: solo se examina."""
    texto = f'{entregable}|{clase}|{causa}'
    return int(hashlib.sha256(texto.encode('utf-8')).hexdigest()[:8], 16) % una_de == 0


def huella_de_operacion(tareas: Iterable[str] = TAREAS_DEL_AGENTE) -> str:
    """La disposición de acciones, entregables y causas con que se entrenó: con otra, la política no se usa."""
    datos = [list(tareas), list(ACCIONES_CORRECTOR), list(ENTREGABLES), list(SINTOMAS),
             [[c.nombre, c.sintoma, list(c.modulos), list(c.corrigen)] for c in CAUSAS],
             {m: list(dependencias(m)) for m in MODULOS_DEL_AGENTE}]
    return hashlib.sha256(json.dumps(datos, ensure_ascii=False, sort_keys=True).encode('utf-8')).hexdigest()[:16]

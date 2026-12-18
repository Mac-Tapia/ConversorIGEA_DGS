"""Los episodios del conversor desde sus registros reales, en las tablas ``episodios`` y ``pasos`` del dataset
(116:RF-54 a RF-56).

Usuario, 2026-12-17: «cada corrida de la web es un episodio», y la tupla debe contener los estudios eléctricos de la
web, las transferencias de carga y las correcciones de lo que no converge, con «medido en DIgSILENT» frente a «del
oráculo». Cada registro real se traduce a la tupla de ``dec_pomdp_conversor``: su tarea, el agente que la aprende, la
observación, la acción, la recompensa con sus términos, la transición y el fin. Lo que el registro no trae queda en
``faltantes``; nunca se rellena.

:data:`FUENTES_DE_EPISODIOS` dice de dónde sale cada tarea y si hoy hay registros en disco: la que no los tiene queda
declarada, no inventada.

Puro: recibe los registros ya leídos; los lee ``tools/dataset_regulatorio.py``.
"""
from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from .contratos_modulos import MODULOS

MARCAS = ('expediente', 'elaborado_conversor', 'medido_digsilent', 'oraculo')
#: Qué marca lleva una corrección según su origen (``correcciones_convergencia.ORIGENES``).
MARCA_DE_CORRECCION = {'digsilent': 'medido_digsilent', 'transformadores': 'medido_digsilent', 'oraculo': 'oraculo'}
#: La recompensa de una macroacción por cómo terminó su trabajo (``jobs``: 081:RF-17 a RF-20). Cancelado o interrumpido
#: no dice nada de la decisión: sin recompensa.
RECOMPENSA_DE_ESTADO = {'done': 1.0, 'parcial': 0.0, 'no_converge': -1.0, 'failed': -1.0}


@dataclass(frozen=True)
class FuenteDeEpisodios:
    que: str
    tarea: str
    marca: str
    estado: str


FUENTES_DE_EPISODIOS: tuple[FuenteDeEpisodios, ...] = (
    FuenteDeEpisodios('carteras de obras de los expedientes del corpus (116:RF-53)', 'pit, pide, vad, vnr',
                      'expediente', 'con lector: adaptadores/episodios_regulatorios.py'),
    FuenteDeEpisodios('estudios que la web elaboró (estudios_elaborados.estudios_de)', 'estudio_electrico',
                      'elaborado_conversor', 'con lector: episodios_de_estudios'),
    FuenteDeEpisodios('variantes medidas de la escalera y de las transferencias (variantes_medidas.jsonl, 087:RF-17)',
                      'escalera_obras, transferencia', 'medido_digsilent',
                      'con lector: episodio_de_variante; el 2026-12-03 no había ninguna en este equipo'),
    FuenteDeEpisodios('correcciones de lo que no converge (correcciones_convergencia.demostraciones)',
                      'correccion_convergencia', 'medido_digsilent u oraculo',
                      'con lector: episodio_de_correccion; sin fichero propio: se arman desde el resultado de la '
                      'calibración, falta guardarlas al calibrar'),
    FuenteDeEpisodios('trabajos de la web, uno por corrida (jobs)', 'el módulo del trabajo', 'medido_digsilent',
                      'con lector: episodio_de_trabajo; declarado sin registros: los trabajos terminados solo viven en '
                      'memoria (086:RF-114), falta guardarlos en disco'),
)


#: Las claves cuyo texto es una categoría del conversor, no un nombre de la red: salen tal cual. Todo otro texto sale
#: con seudónimo (`alias`): un alimentador, una barra o una obra de la distribuidora no viaja a Colab con su nombre.
CATEGORIAS = frozenset({'tipo', 'alternativa', 'origen', 'estado', 'regla', 'unidad', 'macroaccion', 'fuente',
                        'seccion', 'familia', 'ejemplo', 'cita', 'version_oraculo', 'motivo'})
Alias = Callable[[str], str]


def limpio(valor: Any, alias: Alias, clave: str = '') -> Any:
    """El valor con cada texto que no es una categoría cambiado por su seudónimo, y las claves de un diccionario que
    son nombres (un alimentador como clave) también."""
    if isinstance(valor, Mapping):
        return {(k if k in CATEGORIAS or not k[:1].isupper() else alias(k)): limpio(v, alias, k)
                for k, v in ((str(k), v) for k, v in valor.items())}
    if isinstance(valor, (list, tuple)):
        return [limpio(v, alias, clave) for v in valor]
    if isinstance(valor, str):
        return valor if clave in CATEGORIAS else alias(valor)
    return valor


class EpisodioError(ValueError):
    """Un registro sin lo mínimo para un episodio; el texto dice qué falta."""


def _id(*partes: Any) -> str:
    return 'EPI_' + hashlib.sha256('|'.join(map(str, partes)).encode('utf-8')).hexdigest()[:12]


def _json(v: Any) -> str:
    return json.dumps(v, ensure_ascii=False, sort_keys=True, default=str)


def modulo_de_tipo(kind: str) -> str | None:
    return next((m.nombre for m in MODULOS if kind in m.tipos or any(kind.startswith(p) for p in m.prefijos)), None)


def _episodio(*, alias: Alias, empresa: str, particion: str, tarea: str, agente: str, marca: str, clave: tuple, observacion: Any,
              accion: Any, recompensa: float | None, terminos: Mapping[str, Any], faltantes: list[str],
              periodo: str = '', siguiente: Any = None) -> tuple[dict, dict]:
    if marca not in MARCAS:
        raise EpisodioError(f'marca {marca!r} no es una de {MARCAS}')
    ep = _id(empresa, tarea, *clave)
    episodio = {'empresa': empresa, 'episodio': ep, 'tarea': tarea, 'entregable': tarea, 'periodo': periodo,
                'agente': agente, 'marca': marca, 'pasos': 1, 'faltantes': list(faltantes),
                'particion': particion, 'origen': 'conversor'}
    paso = {'empresa': empresa, 'episodio': ep, 'paso': 0, 'tarea': tarea, 'observacion': _json(limpio(observacion, alias)),
            'accion': _json(limpio(accion, alias)), 'recompensa': recompensa,
            'recompensa_terminos': _json(limpio(dict(terminos), alias)), 'siguiente': _json(limpio(siguiente, alias)), 'hecho': 1, 'faltantes': list(faltantes), 'particion': particion,
            'origen': 'conversor'}
    return episodio, paso


def episodio_de_trabajo(trabajo: Mapping[str, Any], *, empresa: str, particion: str, alias: Alias) -> tuple[dict, dict]:
    """116:RF-54: una corrida de la web es un episodio de un paso de su agente de módulo: la macroacción es su tipo con
    sus parámetros, la observación lo que dejó en su salida, la recompensa cómo terminó."""
    kind = str(trabajo.get('kind') or '')
    agente = modulo_de_tipo(kind)
    if agente is None:
        raise EpisodioError(f'el trabajo {kind!r} no es de ningún módulo de contratos_modulos')
    estado = str(trabajo.get('status') or '')
    faltan = [c for c in ('parametros', 'salidas') if not trabajo.get(c)]
    return _episodio(alias=alias, empresa=empresa, particion=particion, tarea=agente, agente=agente, marca='medido_digsilent',
                     clave=(str(trabajo.get('id') or ''), kind),
                     observacion={'salidas': sorted(trabajo.get('salidas') or [])},
                     accion={'macroaccion': kind, 'parametros': trabajo.get('parametros') or {}},
                     recompensa=RECOMPENSA_DE_ESTADO.get(estado),
                     terminos={'estado': estado, 'duracion_s': trabajo.get('duracion_s')},
                     faltantes=faltan + ([] if estado in RECOMPENSA_DE_ESTADO else ['recompensa']))


def episodio_de_variante(fila: Mapping[str, Any], *, empresa: str, particion: str, alias: Alias) -> tuple[dict, dict]:
    """116:RF-55: una variante medida (087:RF-17): la observación son sus rasgos (lo que vio el oráculo), la acción la
    obra o la maniobra, y la recompensa lo que dijo DIgSILENT; el acierto del oráculo va como término. Una maniobra o
    una transferencia es tarea ``transferencia`` del agente de obras."""
    if 'cumple' not in fila:
        raise EpisodioError('la variante no trae el veredicto de DIgSILENT («cumple»)')
    rasgos = dict(fila.get('rasgos') or {})
    texto = _json({k: fila.get(k) for k in ('variante', 'obras', 'tipo', 'alternativa', 'nombre')}).lower()
    tarea = 'transferencia' if ('transferencia' in texto or 'maniobra' in texto) else 'escalera_obras'
    accion = {k: fila[k] for k in ('variante', 'obras', 'tipo', 'alternativa', 'nombre') if k in fila}
    cumple = bool(fila['cumple'])
    oraculo = rasgos.get('oraculo_cumple')
    terminos = {'cumple_digsilent': cumple,
                'oraculo_acierta': None if oraculo is None else bool(float(oraculo)) == cumple,
                'version_oraculo': fila.get('version_oraculo')}
    faltan = ([] if accion else ['accion']) + ([] if oraculo is not None else ['rasgos.oraculo_cumple'])
    return _episodio(alias=alias, empresa=empresa, particion=particion, tarea=tarea, agente='obras', marca='medido_digsilent',
                     clave=(str(fila.get('sistema') or ''), str(fila.get('grupo') or ''), _json(accion)),
                     observacion={'alimentador': fila.get('grupo'), 'rasgos': rasgos}, accion=accion,
                     recompensa=1.0 if cumple else -1.0, terminos=terminos, faltantes=faltan)


def episodio_de_correccion(demostracion: Mapping[str, Any], *, empresa: str, particion: str, alias: Alias) -> tuple[dict, dict]:
    """116:RF-55: una corrección de lo que no converge (``Demostracion.como_episodio``): el estado de antes, la
    corrección y si convergió después. Las del oráculo llevan su marca, las medidas la de DIgSILENT."""
    origen = str(demostracion.get('origen') or '')
    if origen not in MARCA_DE_CORRECCION:
        raise EpisodioError(f'corrección de origen desconocido: {origen!r}')
    convergio = demostracion.get('convergio')
    return _episodio(alias=alias, empresa=empresa, particion=particion, tarea='correccion_convergencia', agente='corrector',
                     marca=MARCA_DE_CORRECCION[origen],
                     clave=(str(demostracion.get('alimentador') or ''), _json(demostracion.get('correccion'))),
                     observacion={'alimentador': demostracion.get('alimentador'),
                                  'antes': demostracion.get('antes') or {}},
                     accion={'correccion': demostracion.get('correccion') or {}, 'origen': origen},
                     recompensa=None if convergio is None else (1.0 if convergio else -1.0),
                     terminos={'convergio': convergio, 'ejemplo': demostracion.get('ejemplo'),
                               'cita': demostracion.get('cita')},
                     faltantes=[] if convergio is not None else ['convergio'])


def episodio_de_estudio(registro: Mapping[str, Any], *, empresa: str, particion: str, alias: Alias) -> tuple[dict, dict]:
    """116:RF-54: un estudio que elaboró la web (``estudios_elaborados``): la observación son sus datos (el caso), la
    acción lo decidido si el registro lo trae (factible, punto, obra) y la recompensa queda pendiente del flujo que lo
    respalda: el registro del estudio no la trae."""
    datos = dict(registro.get('datos') or {}) if isinstance(registro.get('datos'), Mapping) else {}
    decidido = {k: datos[k] for k in ('factible', 'punto_conexion', 'obra', 'obras', 'cumple') if k in datos}
    faltan = ['recompensa'] + ([] if decidido else ['accion'])
    return _episodio(alias=alias, empresa=empresa, particion=particion, tarea='estudio_electrico', agente='estudios',
                     marca='elaborado_conversor',
                     clave=(str(registro.get('espacio') or ''), str(registro.get('documento') or ''),
                            str(registro.get('seccion') or '')),
                     observacion={'fuente': registro.get('fuente'), 'seccion': registro.get('seccion'),
                                  'datos': {k: v for k, v in datos.items() if k not in decidido}},
                     accion=decidido, recompensa=None, terminos={'cumple': datos.get('cumple')}, faltantes=faltan,
                     periodo=str(datos.get('periodo') or datos.get('anio') or ''))

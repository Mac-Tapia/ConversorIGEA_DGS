"""Los expedientes del corpus como episodios de decisión con la tupla de los agentes del conversor (116:RF-53, RF-54).

Usuario, 2026-12-17: «esa base de datos debe ser adecuada para que los MADRL, el RAG y las familias la usen en el
entrenamiento, con todas las acciones y observaciones según la tupla del POMDP». Una cartera de obras aprobada es una
secuencia de decisiones del coordinador por año: qué familias de obra entran cada año, con qué inversión, y si el
regulador las aprobó. No se inventa otra tupla: es la de las demostraciones del coordinador (114:RF-124,
``madrl_pide.demostraciones_de_coordinador``): el alimentador o la empresa y el año como observación, las familias de
obra con su escalón en los entornos (``madrl_pide.TIPO_DE_FAMILIA``) como acción, las causas del diagnóstico que
resuelven (``CAUSAS_DE_FAMILIA``) y la inversión.

Un expediente no trae el flujo: la demanda, la tensión, la cargabilidad y el déficit de cada año quedan en
``faltantes`` del paso, nunca se rellenan con un valor supuesto. La recompensa lleva sus términos (el costo con signo
negativo, y la aprobación del regulador: 1 aprobada, −1 observada o rechazada); la recompensa es la aprobación, en la
escala de ``recompensa_por_criterio_pide``, y vacía si el expediente no dice el estado.

Cada episodio lleva su ``tarea`` (pit, pide, vad, vnr y, cuando entren, estudio_electrico y transferencia), el agente o
familia que lo usa y su ``marca``: ``expediente`` (publicado por el regulador), ``elaborado_conversor``,
``medido_digsilent`` u ``oraculo``.
"""
from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from collections.abc import Iterable, Mapping
from typing import Any

from ..dominio.antecedentes import CAUSAS_DE_FAMILIA, FAMILIA_DESCONOCIDA, familia_de_obra
from .madrl_pide import TIPO_DE_FAMILIA

TAREAS = ('pit', 'pide', 'vad', 'vnr', 'estudio_electrico', 'transferencia')
MARCAS = ('expediente', 'elaborado_conversor', 'medido_digsilent', 'oraculo')
#: El agente o la familia que aprende de cada tarea (114: el coordinador por SET o área decide las familias de obra).
AGENTE_DE_TAREA = {'pit': 'madrl_obras', 'pide': 'madrl_obras', 'vad': 'madrl_obras', 'vnr': 'madrl_obras',
                   'estudio_electrico': 'madrl_obras', 'transferencia': 'masac_obras'}
TAREA_DE_TABLA = {'obras_pit': 'pit', 'obras_pide': 'pide', 'obras_vad': 'vad', 'elementos_vnr': 'vnr'}
#: Lo que la observación de un paso del entorno trae y un expediente no (114: diagnóstico del alimentador por año).
OBSERVACION_DEL_FLUJO = ('demanda_mw', 'tension_min_pu', 'cargabilidad_max', 'deficit_mw')
APROBACION = {'aprobada': 1.0, 'aprobado': 1.0, 'observada': -1.0, 'rechazada': -1.0, 'desaprobada': -1.0}


def _id(*partes: Any) -> str:
    return 'EPI_' + hashlib.sha256('|'.join(map(str, partes)).encode('utf-8')).hexdigest()[:12]


def _json(v: Any) -> str:
    return json.dumps(v, ensure_ascii=False, sort_keys=True)


def episodios_de_obras(tablas: Mapping[str, Iterable[Mapping[str, Any]]], *, marca: str = 'expediente'
                       ) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """116:RF-53: ``(episodios, pasos)`` de las tablas de obras: un episodio por empresa, entregable y periodo; un paso
    por año de entrada, en orden; el último paso con ``hecho = 1``. Las obras sin año no son un paso: se cuentan en los
    faltantes del episodio."""
    if marca not in MARCAS:
        raise ValueError(f'marca {marca!r} no es una de {MARCAS}')
    episodios, pasos = [], []
    for tabla, tarea in TAREA_DE_TABLA.items():
        grupos: dict[tuple, list[Mapping[str, Any]]] = defaultdict(list)
        for o in tablas.get(tabla) or ():
            grupos[(o['empresa'], o.get('periodo') or '', o.get('particion'), o.get('origen') or 'regulador')].append(o)
        for (empresa, periodo, particion, origen), obras in sorted(grupos.items(), key=lambda kv: kv[0][:2]):
            ep = _id(empresa, tarea, periodo, origen)
            por_anio: dict[int, list[Mapping[str, Any]]] = defaultdict(list)
            sin_anio = 0
            for o in obras:
                if isinstance(o.get('anio_entrada'), int):
                    por_anio[o['anio_entrada']].append(o)
                else:
                    sin_anio += 1
            anios = sorted(por_anio)
            for i, anio in enumerate(anios):
                elegidas = por_anio[anio]
                familias = sorted({familia_de_obra(f"{o.get('tipo') or ''} {o.get('modulo') or ''}")
                                   for o in elegidas} - {FAMILIA_DESCONOCIDA})
                costos = [o.get('costo') for o in elegidas]
                costo = sum(c for c in costos if c is not None) if any(c is not None for c in costos) else None
                aprob = [APROBACION.get(str(o.get('estado_regulador') or '').lower()) for o in elegidas]
                aprob = [a for a in aprob if a is not None]
                terminos = {'costo_usd': -costo if costo is not None else None,
                            'aprobacion_regulador': sum(aprob) / len(aprob) if aprob else None}
                faltan = [*OBSERVACION_DEL_FLUJO, *(f'recompensa.{k}' for k, v in terminos.items() if v is None)]
                siguiente = anios[i + 1] if i + 1 < len(anios) else None
                pasos.append({
                    'empresa': empresa, 'episodio': ep, 'paso': i, 'tarea': tarea, 'particion': particion,
                    'origen': origen,
                    'observacion': _json({'anio': anio, 'periodo': periodo,
                                          'obras_previas': sum(len(por_anio[a]) for a in anios[:i])}),
                    'accion': _json({'familias': familias,
                                     'escalones': sorted({TIPO_DE_FAMILIA[f] for f in familias if f in TIPO_DE_FAMILIA}),
                                     'causas': sorted(set().union(*(CAUSAS_DE_FAMILIA.get(f, frozenset())
                                                                    for f in familias))),
                                     'obras': sorted(str(o.get('obra')) for o in elegidas),
                                     'tipos': sorted({str(o.get('tipo')) for o in elegidas}),
                                     'metrado_km': sum(o.get('metrado') or 0 for o in elegidas
                                                       if o.get('unidad') == 'km'),
                                     'inversion_usd': costo}),
                    # La escala de ``recompensa_por_criterio_pide``: 1 la que aprobó la norma, −1 la descartada; el
                    # costo va como término, sin pesos inventados (el entorno pone los suyos).
                    'recompensa': terminos['aprobacion_regulador'],
                    'recompensa_terminos': _json(terminos),
                    'siguiente': _json({'anio': siguiente} if siguiente is not None else None),
                    'hecho': int(siguiente is None), 'faltantes': faltan})
            episodios.append({'empresa': empresa, 'episodio': ep, 'tarea': tarea, 'entregable': tarea,
                              'periodo': periodo, 'agente': AGENTE_DE_TAREA[tarea], 'marca': marca,
                              'pasos': len(anios), 'particion': particion, 'origen': origen,
                              'faltantes': [*OBSERVACION_DEL_FLUJO,
                                            *([f'anio_entrada de {sin_anio} obras'] if sin_anio else [])]})
    return episodios, pasos

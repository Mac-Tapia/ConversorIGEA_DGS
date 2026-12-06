"""Las trazas del asistente en el harness: éxito por tipo de orden, fallos que se repiten y episodios (043:RF-25, RF-26).

Las trazas las escribe el asistente al ejecutar cada orden (``aplicacion/asistente/trazas.py``). Aquí solo se leen: la
tasa de éxito de cada tarea con su intervalo de Wilson (el mismo contraste que usa el resto del harness), los fallos que
se repiten agrupados por su firma, y los episodios que aprende el ciclo de la 050. Nada de esto promueve un modelo.
"""
from __future__ import annotations

import json
from collections import defaultdict
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from ...dominio.evaluacion_harness.estadistica import intervalo_wilson
from ...dominio.util import publicar_duradero
from ..asistente.trazas import ESQUEMA, RegistroTrazas

ESQUEMA_INFORME = 'convertersmartgrid-trazas-asistente-informe-v1'
ESQUEMA_EPISODIO = 'convertersmartgrid-episodio-orden-v1'
#: Los estados terminales de una traza; «en_curso» es una orden cortada (la web cayó) y se cuenta aparte.
ESTADOS = ('completada', 'error', 'cancelada', 'bucle_sin_progreso')


def leer_trazas(carpetas: Iterable[Path | str]) -> list[dict[str, Any]]:
    """Las trazas de las carpetas dadas: la de un espacio (``asistente_trazas``) o la raíz de los espacios."""
    salida: list[dict[str, Any]] = []
    for carpeta in carpetas:
        carpeta = Path(carpeta)
        if not carpeta.is_dir():
            raise ValueError(f'no es una carpeta: {carpeta.name}')
        directas = list(carpeta.glob('*.json'))
        candidatas = [carpeta] if directas else sorted(p for p in carpeta.glob('*/asistente_trazas') if p.is_dir())
        for c in candidatas:
            salida.extend(RegistroTrazas(c).leer())
    return salida


def _tipo(traza: Mapping[str, Any]) -> str:
    return str((traza.get('intencion') or {}).get('tarea') or traza.get('tipo') or 'sin_tarea')


def exito(traza: Mapping[str, Any]) -> bool:
    """Éxito es terminar con la respuesta completa; parcial o sin converger cuentan si el plan siguió (081:RF-20)."""
    return traza.get('estado') == 'completada' and (traza.get('respuesta') or {}).get('completo') is True


def medir_trazas(trazas: Iterable[Mapping[str, Any]], *, minimo_repeticion: int = 2) -> dict[str, Any]:
    """043:RF-25: la tasa de éxito por tipo de orden, con su intervalo de Wilson al 95 %, y los fallos que se repiten.

    Una cancelada no es un fracaso de la orden: se cuenta, pero sale del denominador. Una «en_curso» es una orden cortada
    sin cerrar (la web cayó): tampoco entra en la tasa, y se cuenta para que se vea.
    """
    if minimo_repeticion < 2:
        raise ValueError('un fallo se repite desde dos veces')
    por_tipo: dict[str, dict[str, int]] = defaultdict(lambda: dict.fromkeys((*ESTADOS, 'en_curso', 'exito'), 0))
    fallos: dict[tuple[str, str], list[str]] = defaultdict(list)
    total = 0
    for t in trazas:
        if t.get('schema') != ESQUEMA:
            raise ValueError('no es una traza del asistente')
        total += 1
        cuenta = por_tipo[_tipo(t)]
        estado = t.get('estado') if t.get('estado') in (*ESTADOS, 'en_curso') else 'error'
        cuenta[estado] += 1
        cuenta['exito'] += exito(t)
        if estado in ('error', 'bucle_sin_progreso') and t.get('firma_error'):
            fallos[(_tipo(t), str(t['firma_error']))].append(str(t.get('id_llamada')))
    tipos = {}
    for tipo, c in sorted(por_tipo.items()):
        n = c['completada'] + c['error'] + c['bucle_sin_progreso']
        bajo, alto = intervalo_wilson(c['exito'], n)
        tipos[tipo] = {**c, 'evaluadas': n, 'tasa_exito': c['exito'] / n if n else None,
                       'ic95': [round(bajo, 4), round(alto, 4)]}
    repetidos = sorted(({'tarea': tarea, 'firma_error': firma, 'veces': len(ids), 'trazas': ids}
                        for (tarea, firma), ids in fallos.items() if len(ids) >= minimo_repeticion),
                       key=lambda f: (-f['veces'], f['tarea'], f['firma_error']))
    return {'schema': ESQUEMA_INFORME, 'trazas': total, 'por_tipo': tipos, 'fallos_repetidos': repetidos,
            'promocion_ejecutada': False}


def episodio_de_traza(traza: Mapping[str, Any]) -> dict[str, Any]:
    """043:RF-26: la traza como episodio del aprendizaje continuo: qué se pidió, qué se hizo y cómo acabó.

    Su observación es la propia llamada: dos ejecuciones de la misma orden son dos episodios (la misma huella de orden
    los agrupa al partir el conjunto, 043:RF-4). Solo lleva lo que ya está saneado en la traza.
    """
    if traza.get('schema') != ESQUEMA:
        raise ValueError('no es una traza del asistente')
    estado = traza.get('estado')
    return {'schema': ESQUEMA_EPISODIO, 'tipo': 'orden_asistente', 'observacion_id': traza['id_llamada'],
            'padre': traza.get('padre'), 'espacio': traza.get('espacio'), 'grupo': traza.get('huella_orden'),
            'instante': traza.get('inicio'), 'intencion': dict(traza.get('intencion') or {}),
            'orden': (traza.get('orden') or {}).get('texto') or '',
            'acciones': [{'herramienta': h.get('herramienta'), 'metodo': h.get('metodo'), 'estado': h.get('estado'),
                          'duracion_s': h.get('duracion_s')} for h in traza.get('herramientas') or []],
            'trabajos': [{'estado': j.get('estado')} for j in traza.get('trabajos') or []],
            'resultado': 'exito' if exito(traza) else str(estado or 'error'),
            'recompensa': 1 if exito(traza) else (0 if estado in ('cancelada', 'en_curso') else -1),
            'firma_error': traza.get('firma_error'),
            'artefactos_comprobados': sum(1 for a in traza.get('artefactos') or [] if a.get('comprobado')),
            'duracion_s': traza.get('duracion_s')}


def publicar_episodios(trazas: Iterable[Mapping[str, Any]], destino: Path | str) -> int:
    """043:RF-26: los episodios de las trazas cerradas, un JSONL publicado de una vez; las «en_curso» aún no enseñan."""
    episodios = [episodio_de_traza(t) for t in trazas if t.get('estado') != 'en_curso']
    episodios.sort(key=lambda e: (str(e['instante']), e['observacion_id']))
    texto = ''.join(json.dumps(e, ensure_ascii=False, sort_keys=True) + '\n' for e in episodios)
    publicar_duradero(Path(destino), texto)
    return len(episodios)

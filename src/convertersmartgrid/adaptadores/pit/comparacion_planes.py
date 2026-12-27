"""Los planes del estudio por años como alternativas del expediente (107:RF-323, art. 5.9.3, 5.9.4 y 11.3 de la Norma Tarifas).

El 26-12 un expediente real comparó cuatro planes completos y eligió uno, y aun así salió «DE DIAGNÓSTICO, no presentable»
con el pendiente «sin alternativas: no hay comparación ni programa»: la comparación (F-205), el programa y los formatos de
obras solo se llenaban con las alternativas que escribe el operador. Aquí nada se vuelve a calcular: cada plan ya trae su
flujo por año y su valor presente (``planes.valorar_plan``), y se le da la forma que esos formatos leen.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from ...dominio.registro_normativo import RegistroNormativo
from .alternativas import MANIOBRA, Comparacion, huella_de_demanda, reglas_de_la_comparacion

__all__ = ['cambios_del_programa', 'comparacion_de_planes']


def _instalacion(e: Mapping[str, Any], set_de: Mapping[str, Any]) -> str:
    """La SET del elemento, por la suya o la de sus barras; una línea, sus dos extremos."""
    if e.get('set'):
        return str(e['set'])
    sets = [str(s) for k in ('desde', 'hasta', 'hv', 'mv', 'lv', 'barra', 'bus') if (s := set_de.get(str(e.get(k))))]
    return ' - '.join(dict.fromkeys(sets)) or str(e.get('nombre') or e.get('id'))


def _cambio(c: Mapping[str, Any], set_de: Mapping[str, Any]) -> dict[str, Any]:
    """Un cambio programado con lo que piden el programa y los formatos: titular, instalación y descripción. La baja nombra
    el elemento por su id, como las del operador."""
    e = c['elemento'] if isinstance(c['elemento'], Mapping) else {'id': c['elemento']}
    tipo = str(c.get('tipo_obra') or e.get('tipo') or '').replace('_', ' ')
    return {**c, 'titular': c.get('titular') or e.get('titular') or '', 'instalacion': c.get('instalacion') or _instalacion(e, set_de),
            'descripcion': c.get('descripcion') or ' '.join(x for x in (tipo, str(e.get('nombre') or e['id'])) if x),
            'elemento': str(e['id']) if c.get('accion') == 'baja' else c['elemento']}


def cambios_del_programa(cambios: Sequence[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    """Los cambios que son una inversión o una baja: una maniobra, una barra del modelo o un traslado de carga no se programan
    como instalación (107:RF-288, RF-299)."""
    return [c for c in cambios if c.get('accion') != MANIOBRA and not c.get('sin_inversion')]


def comparacion_de_planes(planes: Sequence[dict[str, Any]], demanda: Mapping[int, Mapping[str, tuple]], red: Any,
                          registro: RegistroNormativo, *, motor: str, fecha: str | None = None
                          ) -> tuple[Comparacion | None, list[dict[str, Any]], str | None]:
    """(comparación, alternativas con sus cambios, la elegida) de los planes de ``planes.estudiar_planes``. Consume el
    ``resultado`` de cada fila, que es interno: el estudio se escribe sin él. El plan vigente es una referencia y no compite
    (107:RF-309)."""
    propios = []
    for p in planes:
        r = p['valor'].pop('resultado', None)
        if r is None or p.get('referencia'):
            continue
        r.nombre, r.completa, r.cumple = p['plan'], not r.motivos, not p['no_cumplen']
        r.violaciones = [{'elemento': None, 'magnitud': 'fuera_de_norma', 'valor': None, 'limite': None, 'anio': a, 'caso': 'con proyecto'}
                         for a in p['no_cumplen']]
        propios.append((p, r))
    if not propios:
        return None, [], None
    reglas, _ambiguas, _citadas, avisos = reglas_de_la_comparacion(registro, fecha)
    comp = Comparacion(motor, huella_de_demanda(demanda), reglas, [r for _p, r in propios], [], [], list(avisos))
    for p, _r in propios:
        comp.avisos += [a for a in p['valor']['avisos'] if a not in comp.avisos]
    entran = [r for _p, r in propios if r.completa and r.cumple]
    comp.orden = [r.nombre for r in sorted(entran, key=lambda r: (sum(r.valor_presente.values()), r.nombre))]
    comp.fuera_de_comparacion = [r.nombre for _p, r in propios if r not in entran]
    set_de = {str(b['id']): b.get('set') for b in red.de_tipo('barra')}
    for p, _r in propios:                                     # las SET nuevas traen sus barras en el propio plan
        set_de |= {str(c['elemento']['id']): c['elemento'].get('set') for c in p['cambios']
                   if isinstance(c['elemento'], Mapping) and c['elemento'].get('tipo') == 'barra'}
    alternativas = [{'nombre': p['plan'], 'cambios': [_cambio(c, set_de) for c in p['cambios']]} for p, _r in propios]
    return comp, alternativas, next((p['plan'] for p, _r in propios if p.get('elegido')), None)

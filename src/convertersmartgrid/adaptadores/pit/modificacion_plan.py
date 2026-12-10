"""El expediente de una modificación del Plan de Inversiones vigente, con los aspectos mínimos del num. 5.8.3 de la Norma
Tarifas (107:RF-17, RF-121 a RF-125).

Por qué (usuario, 2026-12-08: «el PIT debe cumplir la Norma Tarifas al 100 %»): ``modificacion.json`` solo listaba lo
que se elimina, cambia o agrega con una razón en texto libre. El 5.8.3 pide además un resumen ejecutivo de la
modificación (a), la demanda revisada frente a la del plan vigente (c), las alternativas (d), los formatos (e) y la
reprogramación con su plazo de puesta en operación y las bajas del Período Tarifario vigente (f), salvo que se sustente
que alguno no es relevante; el 5.8.1, que cada razón sea una causal del num. VII del lit. d) del art. 139 del RLCE; y el
5.8.2 (RCD 018-2018-OS/CD), que la postergación de una obra en curso no entre en la modificación.

El pedido (``modificacion`` de ``expediente.emitir``) admite, además de ``vigente`` y ``razones``:
- ``razones``: elemento → ``{'causal', 'sustento'}`` (las causales, de ``pit.modificacion.causales``);
- ``obras_en_curso``: elemento → ``{'hito', 'postergaciones_previas', 'fuerza_mayor'}``;
- ``anio_fijacion``: el año de la fijación del plan vigente (su Período Tarifario empieza en mayo de ese año);
- ``poc``: elemento → AAAA-MM de puesta en operación comercial prevista;
- ``no_relevantes``: aspecto (``a`` a ``f``) → el sustento de por qué no es relevante para el pedido.
"""
from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import asdict
from pathlib import Path
from typing import Any

from ...dominio.registro_normativo import RegistroError, RegistroNormativo
from ...dominio.pit import PitError
from ...dominio.pit.presentacion import (filas_reprogramadas, periodo_tarifario, separar_postergaciones,
                                         validar_causales)
from ...dominio.pit.programa import Programa, comparar_programas

__all__ = ['cambios_de_la_modificacion', 'completar_modificacion', 'demanda_revisada']

#: Los formatos de demanda (Título IV, Capítulo Tercero): los que el 5.8.3.c pide revisar.
_DEMANDA = 'F-1'
#: Los grupos de formatos de información general a costos (Título IV): los del 5.8.3.e.
_FORMATOS_E = ('F-0', 'F-1', 'F-2', 'F-3', 'F-4')


def cambios_de_la_modificacion(vigente: Programa, nuevo: Programa, pedido: Mapping[str, Any],
                               registro: RegistroNormativo) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Los cambios con su causal (5.8.1, 5.8.3.b) y, aparte, las postergaciones de obras en curso (5.8.2)."""
    textos, causales = validar_causales(pedido.get('razones') or {}, registro)
    vig, nue, postergaciones = separar_postergaciones(vigente, nuevo, pedido.get('obras_en_curso') or {}, registro)
    cambios = [{**asdict(c), 'causal': causales.get(c.elemento)} for c in comparar_programas(vig, nue, textos)]
    return cambios, postergaciones


def _numero(v: Any) -> float | None:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def demanda_revisada(vigentes: Sequence[Mapping[str, Any]], nuevas: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Num. 5.8.3.c: cada celda de los formatos de demanda (F-101 a F-124) del plan vigente frente a la revisada, por
    su id (formato, bloque, fila y campo, que dicen la barra, el sistema y el año), con su diferencia."""
    antes = {c['id']: c for c in vigentes if str(c.get('cuadro', '')).startswith(_DEMANDA)}
    ahora = {c['id']: c for c in nuevas if str(c.get('cuadro', '')).startswith(_DEMANDA)}
    filas = []
    for i in sorted(set(antes) & set(ahora)):
        a, d = antes[i].get('valor'), ahora[i].get('valor')
        if a == d:
            continue
        na, nd = _numero(a), _numero(d)
        filas.append({'id': i, 'cuadro': ahora[i]['cuadro'], 'celda': ahora[i].get('celda'), 'vigente': a,
                      'revisada': d, 'diferencia': round(nd - na, 6) if na is not None and nd is not None else None})
    return {'comparadas': len(set(antes) & set(ahora)), 'cambian': filas,
            'solo_vigente': sorted(set(antes) - set(ahora)), 'solo_revisada': sorted(set(ahora) - set(antes)),
            'cuadros': sorted({c['cuadro'] for c in ahora.values()})}


def _aspectos(registro: RegistroNormativo) -> dict[str, str]:
    try:
        return dict(registro.regla('pit.modificacion.aspectos_minimos').regla.valor)
    except RegistroError as exc:
        raise PitError(f'falta la regla pit.modificacion.aspectos_minimos (num. 5.8.3): no se supone qué lleva la '
                       f'modificación ({exc})') from exc


def completar_modificacion(vigente: Path, celdas: Sequence[Mapping[str, Any]], comparacion: Mapping[str, Any] | None,
                           programa: Programa, cambios: list[dict[str, Any]], postergaciones: list[dict[str, Any]],
                           pedido: Mapping[str, Any], registro: RegistroNormativo) -> dict[str, Any]:
    """Los aspectos del 5.8.3 que el expediente de la modificación añade a sus cambios, cada uno hecho, sustentado como
    no relevante o con su hueco nombrado."""
    aspectos = _aspectos(registro)
    no_relevantes = {str(k): str(v or '').strip() for k, v in (pedido.get('no_relevantes') or {}).items()}
    ajenos = sorted(set(no_relevantes) - set(aspectos))
    if ajenos:
        raise PitError(f'no_relevantes: {ajenos} no son aspectos del num. 5.8.3 ({sorted(aspectos)})')
    ruta = Path(vigente) / 'cuadros.json'
    vigentes = json.loads(ruta.read_text(encoding='utf-8')) if ruta.is_file() else []
    demanda = demanda_revisada(vigentes, celdas)
    salida: dict[str, Any] = {'postergaciones_en_curso': postergaciones, 'demanda_revisada': demanda}
    hechos: dict[str, bool] = {'b': bool(cambios or postergaciones), 'c': bool(demanda['comparadas'])}
    alternativas = [a for a in (comparacion or {}).get('alternativas') or () if a.get('completa')]
    orden = list((comparacion or {}).get('orden') or ())
    # 107:RF-131 (5.8.3.d, que remite al 5.7.4): las alternativas van con su F-205, y en él cada una con sus pérdidas
    # valoradas a valor presente; dos alternativas completas sin pérdidas valoradas no son el análisis que pide la norma.
    f205: dict[tuple[Any, Any], dict[str, Any]] = {}
    for c in celdas:
        if c.get('cuadro') == 'F-205' and c.get('fila') not in (0, 'cabecera'):
            f205.setdefault((c.get('bloque'), c.get('fila')), {})[str(c.get('campo'))] = c.get('valor')
    valoradas = {str(f.get('nombre')): f for f in f205.values() if f.get('nombre') is not None}
    sin_valorar = [str(a.get('nombre')) for a in alternativas
                   if not isinstance((valoradas.get(str(a.get('nombre'))) or {}).get('perdidas'), (int, float))]
    salida['alternativas'] = [{'nombre': a.get('nombre'), 'valor_presente': a.get('valor_presente'),
                               'perdidas_vp': (valoradas.get(str(a.get('nombre'))) or {}).get('perdidas'),
                               'costo_total_vp': (valoradas.get(str(a.get('nombre'))) or {}).get('costo_total')}
                              for a in alternativas]
    hechos['d'] = len(alternativas) >= 2 and not sin_valorar
    huecos_d = ([{'campo': 'modificacion.d', 'causa': f'5.8.3.d: el F-205 no trae valoradas las pérdidas de '
                                                      f'{sin_valorar} (num. 5.7.4)'}]
                if len(alternativas) >= 2 and sin_valorar else [])
    hechos['e'] = any(str(c.get('cuadro', '')).startswith(_FORMATOS_E) for c in celdas)
    reprog: dict[str, Any] | None = None
    if pedido.get('anio_fijacion') is not None:
        periodo = periodo_tarifario(int(pedido['anio_fijacion']), registro)
        poc = dict(pedido.get('poc') or {})
        filas = filas_reprogramadas(cambios)
        primero, ultimo = int(periodo['desde'][:4]), int(periodo['hasta'][:4])
        reprog = {'periodo_tarifario_vigente': periodo,
                  'elementos': [{'elemento': f.elemento, 'accion': f.accion, 'anio': f.anio,
                                 'plazo_poc': str(poc.get(f.elemento) or f.anio)[:7],
                                 'precision_poc': 'mes' if poc.get(f.elemento) else 'año (el pedido no declara el mes)'}
                                for f in filas if f.accion == 'alta'],
                  'bajas_del_periodo_vigente': [{'elemento': f.elemento, 'anio': f.anio} for f in filas
                                                if f.accion == 'baja' and primero <= f.anio <= ultimo]}
        salida['reprogramacion'] = reprog
    hechos['f'] = reprog is not None
    elegida = orden[0] if orden else None
    resumen = {'demanda': {'celdas_que_cambian': len(demanda['cambian']), 'cuadros': demanda['cuadros']},
               'nueva_alternativa': ({'nombre': elegida,
                                      'valor_presente': next((a.get('valor_presente') for a in alternativas
                                                              if a.get('nombre') == elegida), None)}
                                     if elegida else None),
               'reprogramacion': {t: sum(1 for c in cambios if c['cambio'] == t) for t in ('elimina', 'cambia', 'agrega')}
               | {'postergaciones_en_curso': len(postergaciones)}}
    salida['resumen_ejecutivo'] = resumen
    hechos['a'] = bool(demanda['comparadas']) and elegida is not None
    estado, huecos = {}, []
    for clave, texto in sorted(aspectos.items()):
        if hechos.get(clave):
            estado[clave] = {'aspecto': texto, 'estado': 'presente'}
        elif no_relevantes.get(clave):
            estado[clave] = {'aspecto': texto, 'estado': 'no relevante', 'sustento': no_relevantes[clave]}
        else:
            estado[clave] = {'aspecto': texto, 'estado': 'falta'}
            huecos.append({'campo': f'modificacion.{clave}',
                           'causa': f'5.8.3.{clave} ({texto}): no está en el expediente ni se sustenta que no sea '
                                    'relevante'})
    salida['aspectos'] = estado
    salida['huecos'] = [*huecos_d, *huecos] if estado.get('d', {}).get('estado') != 'no relevante' else huecos
    return salida

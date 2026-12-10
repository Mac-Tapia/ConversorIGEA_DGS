"""Costeo por armados de las alternativas del PIDE con el SICODI, como el VNR (072:RF-168).

Norma Criterios y Metodología de Planificación para la Elaboración del PIDE (prepublicada), Anexo, arts. 14.1 a) y 17 c.4:
el costo de inversión de cada alternativa se determina por armados con los costos estándar. Hasta el 08-12 el CI salía
del libro CAPEX de la empresa y su desglose por componente con los ítems A a I del VNR; el costeo por armados quedaba
«en falta» porque «el estudio no trae el metrado por armado de cada obra ni los precios del SICODI». Los dos ya los usa
el conversor en el VNR (``aplicacion/vad/vnr_guia.py``): el código VNR del Anexo 2 de cada armado (red, SED, banco,
equipo) y su costo estándar de la tabla del SICODI con ``calcular_vnr``.

El metrado de cada obra sale de lo que la propuesta ya mide (km de MT, kVA de SED, kvar del banco, el equipo) y del
conductor, el tipo de SED y la tensión de baja que declara el perfil (``planificacion.armados``); lo que falte queda
como partida sin código o sin costo, con su motivo, y la obra sin total: nunca un costo supuesto.
"""
from __future__ import annotations

import math
import re
from collections.abc import Iterable, Mapping
from typing import Any

from ..aplicacion.vad.vnr_guia import (SIN_CODIGO, ItemMetrado, VnrGuiaError, calcular_vnr, codigo_de_equipo,
                                       codigo_de_red, codigo_de_sed)
from .vad.vnr_estudio import letra_de_tension

#: Alternativas que se construyen con red de media tensión (km del tramo que cambian o del alimentador nuevo).
DE_RED = ('cambio_seccion', 'nueva_terna', 'refuerzo_red', 'nuevo_alimentador', 'remodelacion', 'enlace_alimentadores')
#: Equipos de protección y seccionamiento, con el prefijo de su código VNR del Anexo 2.
PREFIJO_EQUIPO = {'reconectador': 'RE', 'seccionalizador': 'SL', 'seccionador_bajo_carga': 'SC'}
SIN_ARMADOS = ('el perfil no declara los armados del PIDE («planificacion.armados»: conductor_mt con material y '
               'sección, tipo_sed y kv_bt)')
_BANCO = re.compile(r'BANCO DE CONDENSADORES.*?(\d+)x(\d+(?:,\d+)?) kVAR, (\d+(?:,\d+)?)(?:-(\d+(?:,\d+)?))? kV')


def codigo_de_banco(anexo2: Mapping, kvar: float, kv: float) -> str:
    """El código VNR del banco de condensadores del Anexo 2 que da al menos ``kvar`` a la tensión ``kv``: el menor."""
    opciones = []
    for c in anexo2['codigos']:
        m = _BANCO.search(c['descripcion'])
        if not m:
            continue
        total = int(m.group(1)) * float(m.group(2).replace(',', '.'))
        lo = float(m.group(3).replace(',', '.'))
        hi = float(m.group(4).replace(',', '.')) if m.group(4) else lo
        if lo - 1e-6 <= kv <= hi + 1e-6 and total >= kvar - 1e-6:
            opciones.append((total, c['codigo']))
    if not opciones:
        raise VnrGuiaError(f'banco de {kvar:g} kvar a {kv:g} kV: sin código en el Anexo 2')
    return min(opciones)[1]


def metrado_por_armados(obra: Mapping[str, Any], *, anexo2: Mapping, armados: Mapping[str, Any] | None,
                        postes: str) -> tuple[list[ItemMetrado], list[str]]:
    """072:RF-168: las partidas (código VNR del Anexo 2, cantidad, letra de tensión y estructura) de una alternativa, y
    lo que no se pudo metrar con su motivo. ``postes`` es la letra de la Tabla 11 del sector (la del VNR)."""
    arm = dict(armados or {})
    alt = str(obra.get('alternativa') or '')
    kv = obra.get('kv') or arm.get('kv_mt')
    letra = letra_de_tension(anexo2, float(kv)) if kv else None
    if letra is None:
        return [], [f'{alt}: sin tensión de media de la obra ni «kv_mt» en los armados: no hay letra de la Tabla 9']
    nombre = f"{obra.get('codigo')} {alt}"
    try:
        if alt in DE_RED:
            km = obra.get('km')
            cond = obra.get('conductor') or arm.get('conductor_mt')
            if not km:
                return [], [f'{nombre}: sin km de media tensión medidos de la obra']
            if not cond:
                return [], [f'{nombre}: {SIN_ARMADOS}']
            sub = bool(cond.get('subterranea', arm.get('subterranea', False)))
            codigo = codigo_de_red(anexo2, 'MT', sub, str(cond['material']), float(cond['seccion_mm2']),
                                   int(cond.get('conductores') or 3))
            return [ItemMetrado(codigo, float(km), letra, 'X' if sub else postes, f'{nombre}: red MT')], []
        if alt == 'nueva_sed':
            kva, tipo, kv_bt = obra.get('kva_sed'), arm.get('tipo_sed'), arm.get('kv_bt')
            if not kva:
                return [], [f'{nombre}: sin kVA de SED de la obra']
            if not tipo or not kv_bt:
                return [], [f'{nombre}: {SIN_ARMADOS}']
            bt = letra_de_tension(anexo2, float(kv_bt), baja=True)
            if bt is None:
                return [], [f'{nombre}: {kv_bt} kV de baja sin letra en la Tabla 9']
            # Una SED de catálogo por cada «kva_unidad» del perfil; sin él, una sola con todo el kVA.
            unidad = float(arm.get('kva_unidad') or kva)
            n = max(1, math.ceil(float(kva) / unidad - 1e-9))
            codigo, _kva = codigo_de_sed(anexo2, str(tipo), min(float(kva), unidad))
            return [ItemMetrado(codigo, n, letra, bt, f'{nombre}: {n} SED')], []
        if alt == 'bancos':
            kvar = ((obra.get('obra_011') or {}).get('q_kvar')) or obra.get('q_kvar')
            if not kvar:
                return [], [f'{nombre}: sin kvar del banco']
            return [ItemMetrado(codigo_de_banco(anexo2, float(kvar), float(kv)), 1, letra, postes,
                                f'{nombre}: banco')], []
        if alt in PREFIJO_EQUIPO:
            codigo, _nota = codigo_de_equipo(anexo2, PREFIJO_EQUIPO[alt], float(kv))
            return [ItemMetrado(codigo, int(obra.get('cantidad') or 1), letra, postes, f'{nombre}: equipo')], []
    except (VnrGuiaError, KeyError, TypeError, ValueError) as exc:
        return [ItemMetrado(f'{SIN_CODIGO}{alt}', 0.0, letra, postes, str(exc))], [f'{nombre}: {exc}']
    return [], [f'{nombre}: la alternativa no se arma con el Anexo 2 de distribución (una SET nueva o una obra de la '
                'empresa se valoran con su fuente: módulos de transmisión o su presupuesto)']


def costeo_por_armados(obras: Iterable[Mapping[str, Any]], *, anexo2: Mapping, tabla_costos, sector_sicodi: str,
                       registro, postes: str, armados: Mapping[str, Any] | None,
                       fecha: str | None = None) -> list[dict[str, Any]]:
    """072:RF-168: cada alternativa con sus partidas por armado, su costo estándar del SICODI (``calcular_vnr``, art.
    17.2 de la Guía del VNR) y su total; la que tiene una partida sin costo queda sin total y lo dice."""
    salida = []
    for o in obras:
        items, huecos = metrado_por_armados(o, anexo2=anexo2, armados=armados, postes=postes)
        if not items:
            salida.append({'codigo': o.get('codigo'), 'alternativa': o.get('alternativa'), 'partidas': [],
                           'total': None, 'completo': False, 'huecos': huecos})
            continue
        r = calcular_vnr(items, tabla_costos, sector_sicodi, registro, fecha=fecha)
        partidas = [{'codigo': x.item.codigo, 'cantidad': x.item.cantidad, 'tension': x.item.tension,
                     'estructura': x.item.secundario, 'origen': x.item.origen, 'costo_unitario': x.costo_unitario,
                     'subtotal': x.subtotal, 'motivo': x.motivo or None} for x in r.lineas]
        huecos += [f'{x.item.codigo}: {x.motivo}' for x in r.huecos]
        salida.append({'codigo': o.get('codigo'), 'alternativa': o.get('alternativa'), 'partidas': partidas,
                       'total': r.vnr_ie if r.completo else None, 'completo': r.completo, 'huecos': huecos,
                       'sector_sicodi': sector_sicodi, 'huella_costos': r.huella_costos, 'formula': r.formula})
    return salida

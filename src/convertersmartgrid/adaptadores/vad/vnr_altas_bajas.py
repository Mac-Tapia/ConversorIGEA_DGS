"""Las altas y bajas del año desde el estado y las fechas de cada elemento del expediente (Guía del VNR, RCD
232-2017-OS/CD, art. 9.5 y Anexo 1, num. 3; 108:RF-100).

``vnr_guia.altas_y_bajas`` compara dos inventarios por identificador: un equipo cambiado por otro similar con un
identificador nuevo salía como alta y baja, una transferencia de un ramal a otro alimentador salía como «modificada», y
el estado del elemento (N, E, M, X) con sus fechas no se miraba. La matriz de cobertura del 2026-12-08 lo marcó en los
num. 3.4 a 3.8. Aquí:

- alta: estado N, o fecha de puesta en servicio dentro del año (num. 3.6);
- baja: estado X con fecha de retiro dentro del año (num. 3.6);
- reemplazo (num. 3.4): una baja y un alta del mismo concepto, con el mismo código y en el mismo sitio (el mismo punto
  dentro de la tolerancia del num. 2.2, o el mismo tramo): no es alta ni baja;
- transferencia (num. 3.5): con el expediente anterior, un mismo identificador que cambia de alimentador, de SED o de
  salida: no es alta ni baja;
- transiciones (num. 3.8): con el anterior, un N que sigue en N, un X que sigue en la base o un E que vuelve a N.
"""
from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any

from ...dominio.registro_normativo import RegistroNormativo
from .vnr_validacion import cita

#: Concepto → (clave, campos del sitio (el tramo, la SED o la salida a la que cuelga)).
CONCEPTOS = {
    'tramo_mt': ('CodTramoMT', ('CodSalidaMT',)), 'tramo_bt': ('CodTramoBT', ('CodSalidaBT',)),
    'sed': ('CodSed', ('CodSalidaMT',)), 'estructura': ('CodEstructura', ('CodTramoMT', 'CodTramoBT')),
    'equipo_mt': ('CodEqp', ('CodTramoMT', 'CodSed')), 'luminaria': ('CodLuminaria', ('CodTramoBT',)),
    'control_ap': ('CodEqpControlAP', ('CodSalidaBT',)), 'suministro': ('CodSuministro', ('CodSed',)),
    'suministro_nc': ('CodSumNoConvencional', ('CodSisElectrico',)), 'acometida': ('CodAcometida', ('CodTramoBT',)),
}


def _s(fila: Mapping, campo: str) -> str:
    v = fila.get(campo)
    return '' if v is None else str(v).strip()


def _en_anio(fecha: str, anio: int) -> bool:
    return fecha[:4] == str(anio)


def _punto(fila: Mapping):
    try:
        return float(fila['UTMEste']), float(fila['UTMNorte'])
    except (KeyError, TypeError, ValueError):
        return None


def _mismo_sitio(a: Mapping, b: Mapping, campos: tuple[str, ...], tol: float) -> bool:
    pa, pb = _punto(a), _punto(b)
    if pa is not None and pb is not None:
        return math.dist(pa, pb) <= tol
    return any(_s(a, c) and _s(a, c) == _s(b, c) for c in campos)


def altas_bajas_del_expediente(filas: Mapping[str, list[dict]], anio: int, *,
                               anterior: Mapping[str, list[dict]] | None = None, tolerancia_m: float = 0.10,
                               registro: RegistroNormativo | None = None) -> dict[str, Any]:
    """108:RF-100: las altas, las bajas, los reemplazos, las transferencias y las transiciones de estado inválidas del
    año ``anio``, por concepto. ``filas`` y ``anterior`` son las del expediente (``ExpedienteVnr.filas``)."""
    c36, c34 = cita(registro, 'vnr.guia.anexo1.3.6'), cita(registro, 'vnr.guia.anexo1.3.4')
    c35, c38 = cita(registro, 'vnr.guia.anexo1.3.5'), cita(registro, 'vnr.guia.anexo1.3.8')
    salida: dict[str, Any] = {'anio': anio, 'altas': {}, 'bajas': {}, 'reemplazos': [], 'transferencias': [],
                              'transiciones': [], 'huecos': [],
                              'citas': {'estado_y_fechas': c36, 'reemplazo': c34, 'transferencia': c35,
                                        'estados': c38}}
    for concepto, (clave, sitio) in CONCEPTOS.items():
        lista = filas.get(concepto) or []
        if not lista:
            continue
        if 'EstadoVnr' not in lista[0]:
            salida['huecos'].append(f'{concepto}: sin EstadoVnr; sus altas y bajas no se pueden decir')
            continue
        sin_fechas = 'FecPuestaServicio' not in lista[0]
        if sin_fechas:
            salida['huecos'].append(f'{concepto}: sin fechas (art. 9.5); las altas salen solo del estado N y las '
                                    'bajas del estado X')
        altas = [r for r in lista if _s(r, 'EstadoVnr').upper() == 'N'
                 or (_s(r, 'EstadoVnr').upper() in ('E', 'M') and _en_anio(_s(r, 'FecPuestaServicio'), anio))]
        bajas = [r for r in lista if _s(r, 'EstadoVnr').upper() == 'X'
                 and (sin_fechas or _en_anio(_s(r, 'FecRetiro'), anio))]
        usadas: set[str] = set()
        for b in bajas:
            for a in altas:
                if (_s(a, clave) not in usadas and _s(a, 'CodNorma') == _s(b, 'CodNorma')
                        and _mismo_sitio(a, b, sitio, tolerancia_m)):
                    usadas.add(_s(a, clave))
                    usadas.add('X:' + _s(b, clave))
                    salida['reemplazos'].append({'concepto': concepto, 'baja': _s(b, clave), 'alta': _s(a, clave),
                                                 'codigo': _s(a, 'CodNorma')})
                    break
        salida['altas'][concepto] = sorted(_s(a, clave) for a in altas if _s(a, clave) not in usadas)
        salida['bajas'][concepto] = sorted(_s(b, clave) for b in bajas if 'X:' + _s(b, clave) not in usadas)
        if anterior is None:
            continue
        previo = {_s(r, clave): r for r in anterior.get(concepto) or ()}
        for r in lista:
            ident = _s(r, clave)
            p = previo.get(ident)
            if p is None:
                continue
            antes, ahora = _s(p, 'EstadoVnr').upper(), _s(r, 'EstadoVnr').upper()
            if antes == 'N' and ahora == 'N':
                salida['transiciones'].append({'concepto': concepto, 'elemento': ident,
                                               'motivo': 'sigue en N: tras la aprobación debió pasar a E'})
            elif antes == 'X':
                salida['transiciones'].append({'concepto': concepto, 'elemento': ident,
                                               'motivo': 'eliminado (X) en la remisión anterior y sigue en la base'})
            elif antes in ('E', 'M') and ahora == 'N':
                salida['transiciones'].append({'concepto': concepto, 'elemento': ident,
                                               'motivo': f'pasa de {antes} a N: un elemento existente no vuelve a nuevo'})
            cambio = [c for c in sitio if _s(p, c) != _s(r, c)]
            if cambio and ahora != 'X':
                salida['transferencias'].append({'concepto': concepto, 'elemento': ident,
                                                 'de': {c: _s(p, c) for c in cambio},
                                                 'a': {c: _s(r, c) for c in cambio}})
        salida['altas'][concepto] = [i for i in salida['altas'][concepto]
                                     if not (i in previo and _s(previo[i], 'EstadoVnr').upper() in ('E', 'M', 'N')
                                             and any(t['elemento'] == i for t in salida['transferencias']))]
    return salida

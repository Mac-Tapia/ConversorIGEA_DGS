"""La entrada de los formatos de inversión y COyM (F-301 a F-306 y F-401) del estudio del plan, desde la alternativa elegida
(107:RF-348 a RF-352).

Por qué (2026-12-27): ``pit.plan.formatos_exigidos`` pide esos siete formatos en el estudio del plan (5.7.6), y el expediente
los entregaba como plantilla: sus llenadores (``formatos_tarifas``) solo recibían datos del Estudio de Tarifas, que es otro
estudio (5.10) y llega después. La alternativa elegida ya trae todo lo que piden, cada elemento con su módulo, su año, su costo
y su COyM; aquí se le da la forma que leen. Un plan aprobado los presenta igual: por año del plan y con el costo medio anual
de cada elemento.

No se supone nada: un módulo sin su procedencia en el libro oficial, un elemento sin nivel o un porcentaje de pago que el
estudio no declara quedan vacíos con su motivo.
"""
from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Mapping
from typing import Any

from ...dominio.pit import PitError
from ...dominio.pit import norma as norma_pit
from ...dominio.pit import tarifas as T
from ...dominio.registro_normativo import RegistroNormativo
from .alternativas import con_tension_nominal, pct_del_elemento
from .estudio_tarifas import nivel_del_elemento, parte_del_elemento
from .hojas_vigente import set_de_cada_barra

__all__ = ['CODIGOS', 'MONEDA', 'fuente_inversion']

CODIGOS = ('F-301', 'F-302', 'F-303', 'F-304', 'F-305', 'F-306', 'F-401')
#: La moneda de estos formatos, la de sus propias cabeceras («US$»).
MONEDA = 'USD'
_TRAFOS = ('trafo2', 'trafo3')
_SIN_PAGO = 'el estudio no declara el porcentaje de asignación de pago del elemento (14.1): no se supone'


def _sets_por_barra(red: Any, filas: Iterable[Mapping[str, Any]]) -> dict[str, str]:
    """La SET de cada barra: la suya o, en la barra de alta, que no lleva demanda y por eso no la nombra, la del transformador
    que alimenta."""
    sets = set_de_cada_barra(red, filas)
    for tipo in _TRAFOS:
        for t in red.de_tipo(tipo):
            lados = [str(t[k]) for k in ('hv', 'mv', 'lv') if t.get(k)]
            suya = next((sets[b] for b in reversed(lados) if b in sets), None)
            if suya:
                for b in lados:
                    sets.setdefault(b, suya)
    return sets


def _set_del_elemento(e: Mapping[str, Any], padre: Mapping[str, Any], sets: Mapping[str, str], lado: str,
                      nombres: Mapping[str, str]) -> str | None:
    if e.get('set'):
        return str(e['set'])
    claves = (lado,) if lado in ('desde', 'hasta') else ('lv', 'mv', 'hv', 'barra', 'bus', 'desde', 'hasta')
    barras = [str(padre[k]) for k in claves if padre.get(k)]
    return next((sets[b] for b in barras if b in sets), None) or next((nombres.get(b, b) for b in barras), None)


def _con_primario(e: Mapping[str, Any], padre: Mapping[str, Any], red: Any, barras: Mapping[str, Any]) -> Mapping[str, Any]:
    """La celda de un transformador con la tensión primaria de este, que es la que mide su COyM (107:RF-291)."""
    if padre is e or padre.get('tipo') not in _TRAFOS or e.get('kv_primario') not in (None, ''):
        return e
    return {**e, 'kv_primario': con_tension_nominal(padre, red, barras=barras).get('kv')}


def _procedencia(tabla: Any, codigo: str, unitario: float) -> dict[str, float] | None:
    """Los cuatro componentes del costo unitario del módulo (16.2), del mismo libro oficial con que se valoró."""
    for c in (getattr(tabla, 'filas', None) or {}).values():
        p = getattr(c, 'procedencia', None)
        if c.codigo == codigo and p and abs(c.total - unitario) <= 1e-6 * max(abs(unitario), 1.0):
            suma = sum(p.values())
            return {k: float(p[k]) * unitario / suma for k in T.COMPONENTES} if suma else None
    return None


def fuente_inversion(elegida: Mapping[str, Any], evaluada: Mapping[str, Any], red: Any, tabla: Any,
                     registro: RegistroNormativo, *, area: str, fecha: str, anios: Iterable[int], ubicacion: str = '',
                     demanda_por_set: Iterable[Mapping[str, Any]] = ()) -> dict[str, Any]:
    """107:RF-348: la fuente de F-301 a F-306 y F-401 (``{'fuente', 'estudio', 'entrada'}``) de la alternativa ``elegida``
    (sus ``cambios``) con lo que ya se le valoró (``evaluada``, ``ResultadoAlternativa.como_dict``)."""
    detalle = evaluada.get('inversion_detalle') or {}
    valorados = [*((detalle.get('oficial') or {}).get('valorados') or ()), *(detalle.get('empresa') or ())]
    if not valorados:
        raise PitError('la alternativa elegida no trae la inversión de sus elementos')
    otras = sorted({str(x.get('moneda')) for x in valorados} - {MONEDA})
    if otras:
        raise PitError(f'los formatos de inversión van en US$ y la alternativa está valorada en {", ".join(otras)}: '
                       'convertirla exigiría un tipo de cambio no declarado')
    altas = {str(c['elemento']['id']): c for c in elegida['cambios'] if c.get('accion') == 'alta'}
    barras = {str(b['id']): b for b in [*red.de_tipo('barra'), *(c['elemento'] for c in altas.values()
                                                                if c['elemento'].get('tipo') == 'barra')]}
    nombres = {k: str(b.get('nombre') or k) for k, b in barras.items()}
    sets = _sets_por_barra(red, demanda_por_set)
    for k, b in barras.items():
        if b.get('set'):
            sets.setdefault(k, str(b['set']))
    niveles = T.regla(registro, T.NIVELES_TENSION, fecha)
    agrupacion = T.regla(registro, T.AGRUPACION, fecha)
    tasa = float(T.regla(registro, 'pit.tasa_actualizacion', fecha))
    vida = float(T.regla(registro, 'pit.vida_util_anios', fecha))
    regla_coym = norma_pit.valor(registro, 'pit.coym_pct', fecha)
    coym_de = {}
    for x in evaluada.get('coym_detalle') or ():
        coym_de.setdefault(str(x['elemento']), x)

    elementos: list[dict[str, Any]] = []
    costos, coym, cma, asignacion = {}, {}, {}, {}
    for x in valorados:
        eid = str(x['elemento'])
        cambio = altas.get(eid)
        if cambio is None or cambio.get('anio') is None:
            raise PitError(f'{eid}: la inversión lo valora y la alternativa no lo da de alta con su año')
        e = dict(cambio['elemento'])
        base, _, lado = eid.rpartition('/celda ')
        padre = (altas.get(base) or {}).get('elemento') or e
        nominal = con_tension_nominal(e, red, padre=padre, lado=lado, barras=barras)
        e.update({k: nominal[k] for k in ('kv', 'vn_hv_kv', 'vn_mv_kv', 'vn_lv_kv') if nominal.get(k) not in (None, '')})
        e['set'] = _set_del_elemento(e, padre, sets, lado, nombres)
        e['anio'] = int(cambio['anio'])
        if e.get('tipo') == 'linea':
            for k in ('desde', 'hasta'):
                if e.get(k):
                    e[k] = sets.get(str(e[k])) or nombres.get(str(e[k]), str(e[k]))
        elif not e.get('nombre'):
            e['nombre'] = str(x.get('nombre') or x.get('descripcion') or eid)
        costo, cantidad = float(x['costo']), float(x.get('cantidad') or 1.0)
        codigo = str(x.get('codigo') or '') or None
        unitario = _procedencia(tabla, codigo, float(x['costo_unitario'])) if codigo else None
        e['modulo'] = {'codigo': codigo, 'componentes': unitario}
        e['nivel'] = nivel_del_elemento(e, niveles, red)
        if e['nivel'] == 'MT' and e.get('tipo') == 'compensacion':
            e['parte'], e['_causa_parte'] = 'AT/MT', ''                     # el banco es de la SET, como sus celdas (RF-291)
        else:
            e['parte'], e['_causa_parte'] = parte_del_elemento(e, niveles, agrupacion, red)
        componentes = {k: v * cantidad for k, v in unitario.items()} if unitario else None
        costos[eid] = {'elemento': eid, 'modulo': codigo or x.get('descripcion'), 'cantidad': cantidad, 'factor': 1.0,
                       'costo': costo, 'costo_total': costo, 'componentes': componentes, 'componentes_basico': componentes,
                       'alicuotas': {'comunes': 0.0, 'centro_control': 0.0, 'telecom': 0.0}}
        c = coym_de.get(eid)
        if c is not None:
            coym[eid] = {'coym': float(c['coym']), 'causa': ''}
            codigo_coym, zona = c.get('codigo'), c.get('ubicacion')
        else:
            # Lo que entra el último año del horizonte no llega a tener COyM en el flujo: se calcula con el mismo cuadro.
            pct, d, causa, _aviso = ((None, {}, 'el registro no trae pit.coym_pct', '') if regla_coym is None
                                     else pct_del_elemento(regla_coym, _con_primario(e, padre, red, barras), red, ubicacion))
            coym[eid] = {'coym': None if pct is None else costo * pct / 100, 'causa': causa}
            codigo_coym, zona = d.get('codigo'), d.get('ubicacion')
        e.update(codigo_coym=codigo_coym, region=str(zona or e.get('ubicacion') or ubicacion or '').capitalize() or None)
        cma[eid] = T.cma(costo, coym[eid]['coym'], tasa, vida)
        asignacion[eid] = {'demanda_pct': None, 'generacion_pct': None, 'causa': _SIN_PAGO}
        elementos.append(e)
    por_set = _parte_de_la_set(elementos)
    for e in elementos:
        if e['parte'] is None:
            e['parte'] = por_set.get(str(e['set']))
    entradas = [e['anio'] for e in elementos]
    pedidos = [int(a) for a in anios] or entradas
    estudio = {'area': area, 'fecha': fecha, 'elementos': elementos, 'costos': costos, 'coym': coym, 'cma': cma, 'it': {},
               'asignacion': asignacion, 'reglas': {'tasa': tasa}, 'anios_peaje': None,
               'anios_plan': list(range(min(pedidos + entradas), max(pedidos + entradas) + 1))}
    huella = hashlib.sha256(json.dumps([elegida, detalle], sort_keys=True, default=str).encode('utf-8')).hexdigest()
    return {'fuente': {'nombre': f'alternativa elegida: {elegida.get("nombre")}', 'huella': huella}, 'estudio': estudio,
            'entrada': {}}


def _parte_de_la_set(elementos: Iterable[Mapping[str, Any]]) -> dict[str, str]:
    """La parte del sistema de cada SET, la de sus transformadores nuevos si todos coinciden: la de lo que es de la SET entera
    y no tiene tensión propia."""
    por: dict[str, set[str]] = {}
    for e in elementos:
        if e.get('tipo') in _TRAFOS and e.get('parte'):
            por.setdefault(str(e['set']), set()).add(str(e['parte']))
    return {s: next(iter(p)) for s, p in por.items() if len(p) == 1}

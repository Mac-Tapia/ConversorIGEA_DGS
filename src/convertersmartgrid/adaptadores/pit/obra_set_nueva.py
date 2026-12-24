"""La SET nueva de la escalera del PIT: su sitio, su línea, su transformador, sus celdas y la carga que toma (107:RF-286 a
RF-290).

Todo sale de un dato del área: el punto y la carga, de ``sitio_set.segundo_sitio``; la fuente, de la línea que alimenta hoy
a la SET que se descarga; la longitud, de la recta entre los dos puntos por lo que se desvía de su recta la línea que ya
existe entre esas subestaciones; los parámetros eléctricos, de equipos de la misma red; el tamaño, de la demanda del
F-100. Lo que falta deja la obra sin plantear y lo dice.
"""
from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Any

from ...aplicacion.modulos_estandar import CatalogoObras, ModuloFueraDeCatalogo, cambio_pit
from ...aplicacion.pit.red_area import RedArea
from ...aplicacion.pit.sitio_set import segundo_sitio

__all__ = ['OBRA', 'celdas_de', 'juntas', 'set_nueva']

OBRA = 'set_nueva'
_PROPIO = ('id', 'nombre', 'desde', 'hasta', 'hv', 'lv', 'set', 'abierto_en', 'paralelo', 'reg_barra', 'fuente',
           'longitud_km', 'sn_mva', 'tap_pos')


def juntas(red: RedArea, barra: str) -> set[str]:
    """La barra y las que se le unen por acoplamientos cerrados."""
    vistas, pendientes = {str(barra)}, [str(barra)]
    vecinas: dict[str, list[str]] = {}
    for e in red.de_tipo('union'):
        if e.get('cerrado'):
            vecinas.setdefault(str(e['desde']), []).append(str(e['hasta']))
            vecinas.setdefault(str(e['hasta']), []).append(str(e['desde']))
    while pendientes:
        for v in vecinas.get(pendientes.pop(), ()):
            if v not in vistas:
                vistas.add(v)
                pendientes.append(v)
    return vistas


def _barra(red: RedArea, nombre: Any) -> dict[str, Any] | None:
    suyas = [b for b in red.de_tipo('barra') if b['id'] == nombre] or [
        b for b in red.de_tipo('barra') if str(b.get('nombre')) == str(nombre)]
    return suyas[0] if len(suyas) == 1 else None


def _celda(catalogo: CatalogoObras, clase: str, kv: float | None, eid: str, titular: Any, cantidad: float = 1.0,
           **datos: Any) -> dict[str, Any]:
    m = catalogo.para(clase, kv=kv)
    return cambio_pit(catalogo, clase, {'id': eid, 'tipo': 'celda', 'kv': kv, 'titular': titular, **datos}, cantidad,
                      modulo=m)


def celdas_de(catalogo: CatalogoObras, escalon: str, e: Mapping[str, Any], avisos: list[str]) -> list[dict[str, Any]]:
    """107:RF-290: las celdas de un transformador (una por devanado) o de una terna (una en cada extremo) que se añade.
    Sin ellas, ampliar costaba menos que lo que cuesta y la SET nueva, que sí las lleva, perdía la comparación."""
    if escalon == 'transformador':
        clase, lados = 'celda_transformador', [(k, float(e[f'vn_{k}_kv'])) for k in ('hv', 'mv', 'lv') if e.get(f'vn_{k}_kv')]
    elif escalon == 'terna':
        clase, lados = 'celda_linea', [(k, float(e['kv'])) for k in ('desde', 'hasta') if e.get('kv')]
    else:
        return []
    out = []
    for lado, kv in lados:
        try:
            out.append(_celda(catalogo, clase, kv, f'{e["id"]}/celda {lado}', e.get('titular'),
                              kv_primario=max(x for _l, x in lados)))
        except ModuloFueraDeCatalogo as exc:
            aviso = f'{escalon}: su costo va sin la celda de {kv:g} kV ({exc})'
            if aviso not in avisos:
                avisos.append(aviso)
    return out


def _se_descarga(red: RedArea, barra: str, mt: set[str], viol: Sequence[Mapping[str, Any]]) -> float:
    """Lo que la SET se sale de norma: sus transformadores, sus barras y las líneas que llegan a ella; 0 si nada."""
    alta = juntas(red, barra)
    suyos = {str(e['id']) for t in ('trafo2', 'trafo3') for e in red.de_tipo(t) if str(e['hv']) in alta}
    suyos |= alta | mt | {str(e['id']) for e in red.de_tipo('linea') if {str(e['desde']), str(e['hasta'])} & alta}
    peor = 0.0
    for v in viol:
        if str(v.get('elemento_fuera') or v.get('elemento')) not in suyos:
            continue
        valor, limite = v.get('valor'), v.get('limite')
        peor = max(peor, 1.0 if v.get('elemento_fuera') or valor is None or not limite
                   else abs(float(valor) - float(limite)) / float(limite))
    return peor


def _plantilla(equipos: Sequence[Mapping[str, Any]], sn: float, kv_hv: float, kv_lv: float) -> Mapping[str, Any] | None:
    suyos = [t for t in equipos if abs(float(t['vn_hv_kv']) / kv_hv - 1) <= 0.1 and abs(float(t['vn_lv_kv']) / kv_lv - 1) <= 0.1]
    return min(suyos, key=lambda t: (abs(float(t['sn_mva']) - sn), str(t['id'])), default=None)


def set_nueva(red: RedArea, violaciones: Mapping[int, Sequence[Mapping[str, Any]]], catalogo: CatalogoObras,
              carga: Mapping[str, Any], demanda: Mapping[int, Mapping[str, tuple]], fu: float,
              alimentan: Any) -> tuple[str, list[dict[str, Any]], list[str]] | None:
    """(SET que se descarga, cambios, avisos) de la SET nueva del área: la de la SET existente que más se sale de norma y
    tiene sus SED con punto. ``None`` si ninguna está fuera de norma. ``alimentan(red, barra)`` da las líneas de su
    suministro. La que ya trasladó carga en un año anterior no pide otra."""
    viol = [v for lista in violaciones.values() for v in lista]
    trasladadas = {str(t['desde']) for t in red.de_tipo('traslado')}
    por_set: dict[str, list[Mapping[str, Any]]] = {}
    for s in carga['seds']:
        por_set.setdefault(str(s['set']), []).append(s)
    puntos = {str(s['nombre']): s for s in carga['sets']}
    casos = []
    for nombre, seds in sorted(por_set.items()):
        alta = _barra(red, puntos[nombre]['barra']) if nombre in puntos else None
        if alta is None:
            continue
        suyas = juntas(red, alta['id'])
        bajo = {str(e[k]) for t in ('trafo2', 'trafo3') for e in red.de_tipo(t) if str(e['hv']) in suyas
                for k in ('mv', 'lv') if e.get(k)}
        mt = [b for b in red.de_tipo('barra') if b.get('rol') == 'carga' and str(b['id']) in bajo]
        peor = _se_descarga(red, alta['id'], {str(b['id']) for b in mt}, viol)
        if peor and not trasladadas & {str(b['id']) for b in mt}:
            casos.append((-peor, nombre, alta, mt, seds))
    for _peor, nombre, alta, mt, seds in sorted(casos, key=lambda c: c[:2]):
        opciones = []
        for b in mt:
            suyas_kv = [s for s in seds if abs(float(s['kv']) / float(b['kv']) - 1) <= 0.1]
            sitio = segundo_sitio(suyas_kv, (float(puntos[nombre]['este']), float(puntos[nombre]['norte'])))
            if sitio:
                opciones.append((-sitio['kw'], str(b['id']), b, sitio))
        if not opciones:
            continue
        _kw, _id, b, sitio = min(opciones, key=lambda o: o[:2])
        return nombre, *_armar(red, catalogo, nombre, alta, b, sitio, puntos, demanda, fu, alimentan)
    return None


def _armar(red: RedArea, catalogo: CatalogoObras, nombre: str, alta: Mapping[str, Any], b: Mapping[str, Any],
           sitio: Mapping[str, Any], puntos: Mapping[str, Mapping[str, Any]], demanda: Mapping[int, Mapping[str, tuple]],
           fu: float, alimentan: Any) -> tuple[list[dict[str, Any]], list[str]]:
    avisos: list[str] = []
    kv, kv_mt, titular = float(alta['kv']), float(b['kv']), alta.get('titular')
    punto = (float(sitio['este']), float(sitio['norte']))
    maxima = max((math.hypot(*map(float, c[b['id']])) for c in demanda.values() if b['id'] in c), default=0.0)
    if maxima <= 0:
        return [], [f'SET nueva de {nombre}: {b["id"]} no tiene demanda en el estudio']
    mva = maxima * float(sitio['fraccion']) / fu
    # De dónde sale: la barra del otro extremo de la línea que alimenta a la SET, si tiene punto; si no, de la SET.
    de_barra = {x: s for s in puntos.values() if (h := _barra(red, s['barra'])) for x in juntas(red, h['id'])}
    suyas = juntas(red, alta['id'])
    llegan = [x for x in alimentan(red, alta['id']) if {str(x['desde']), str(x['hasta'])} & suyas]
    otro = next((str(x[k]) for x in llegan for k in ('desde', 'hasta') if str(x[k]) not in suyas), None)
    origen, desvio = str(alta['id']), 1.0
    if otro in de_barra:
        s, aqui = de_barra[otro], puntos[nombre]
        recta = math.dist((float(s['este']), float(s['norte'])), (float(aqui['este']), float(aqui['norte']))) / 1000
        largos = [float(x['longitud_km']) for x in red.de_tipo('linea')
                  if (str(x['desde']) in suyas and str(x['hasta']) == otro) or (str(x['hasta']) in suyas and str(x['desde']) == otro)]
        origen, desvio = otro, max(1.0, min(largos) / recta) if largos and recta else 1.0
    else:
        avisos.append(f'SET nueva de {nombre}: la barra que la alimenta no tiene punto; su línea sale de la propia SET')
        s = puntos[nombre]
    km = math.dist((float(s['este']), float(s['norte'])), punto) / 1000 * desvio
    lineas = [x for x in red.de_tipo('linea') if origen in (str(x['desde']), str(x['hasta'])) and abs(float(x.get('kv') or kv) / kv - 1) <= 0.1]
    linea = min(lineas, key=lambda x: (float(x['max_i_ka']), str(x['id'])), default=None)
    try:
        modulo = catalogo.para('transformador', kv=kv, sn_mva=mva, devanados=2)
        sn = float(modulo.sn_mva or mva)
        tr = _plantilla(red.de_tipo('trafo2'), sn, kv, kv_mt)
        if linea is None or tr is None:
            raise ModuloFueraDeCatalogo('la red no tiene una línea o un transformador de esas tensiones del que tomar sus parámetros')
        base = f'SET nueva {nombre}'
        comun = {'areas': alta.get('areas'), 'titular': titular, 'set': base, 'en_area': 1}
        ids = {k: f'{base}/{k}' for k in ('barra alta', 'barra media', 'linea', 'transformador', 'traslado')}
        copia = lambda e: {k: v for k, v in e.items() if k not in _PROPIO}  # noqa: E731
        cambios: list[dict[str, Any]] = [
            {'accion': 'alta', 'elemento': {**comun, 'id': ids['barra alta'], 'nombre': f'{base} {kv:g}', 'tipo': 'barra', 'kv': kv, 'junto_a': alta['id'],
                                            'este': punto[0], 'norte': punto[1]}, 'sin_inversion': True},
            {'accion': 'alta', 'elemento': {**comun, 'id': ids['barra media'], 'nombre': f'{base} {kv_mt:g}', 'tipo': 'barra', 'kv': kv_mt, 'rol': 'carga',
                                            'junto_a': alta['id']}, 'sin_inversion': True},
            cambio_pit(catalogo, 'terna', {**copia(linea), **comun, 'id': ids['linea'], 'nombre': f'LT {base}', 'tipo': 'linea', 'kv': kv,
                                           'desde': origen, 'hasta': ids['barra alta'], 'longitud_km': km,
                                           'parametros_de': linea['id']}, km, modulo=catalogo.para('terna', kv=kv)),
            cambio_pit(catalogo, 'transformador', {**copia(tr), **comun, 'id': ids['transformador'], 'nombre': f'TP {base}', 'tipo': 'trafo2',
                                                   'hv': ids['barra alta'], 'lv': ids['barra media'], 'sn_mva': sn,
                                                   'pfe_kw': float(tr['pfe_kw']) * sn / float(tr['sn_mva']),
                                                   'parametros_de': tr['id']}, modulo=modulo),
            {'accion': 'alta', 'elemento': {**comun, 'id': ids['traslado'], 'nombre': f'Lod {base}', 'tipo': 'traslado', 'desde': b['id'],
                                            'hasta': ids['barra media'], 'fraccion': float(sitio['fraccion'])}, 'sin_inversion': True}]
    except ModuloFueraDeCatalogo as exc:
        return [], [*avisos, f'SET nueva de {nombre}: {exc}']
    n = len(sitio['alimentadores'])
    for clase, tension, cuantas, datos in (('celda_linea', kv, 2, {}), ('celda_transformador', kv, 1, {}),
                                           ('celda_transformador', kv_mt, 1, {}), ('celda_medicion', kv, 1, {}),
                                           ('celda_medicion', kv_mt, 1, {}),
                                           ('celda_alimentador', kv_mt, n, {'funcion': 'alimentador'})):
        try:
            cambios.append(_celda(catalogo, clase, tension, f'{base}/{clase} {tension:g}', titular, cuantas, set=base,
                                  kv_primario=kv, **datos))
        except ModuloFueraDeCatalogo as exc:
            return [], [*avisos, f'SET nueva de {nombre}: {exc}']
    comunes = catalogo.variantes.get('set_comun') or ()
    if not comunes:
        return [], [*avisos, f'SET nueva de {nombre}: el perfil no declara sus módulos comunes (set_comun)']
    cambios += [cambio_pit(catalogo, 'set_comun', {'id': f'{base}/{m.codigo}', 'tipo': 'celda', 'kv': kv, 'set': base,
                                                   'titular': titular}, modulo=m) for m in comunes]
    for c in cambios:
        c['obra'] = OBRA
    avisos.append(f'SET nueva de {nombre}: en ({punto[0]:.0f}, {punto[1]:.0f}), toma el {sitio["fraccion"]:.0%} de la carga de '
                  f'{kv_mt:g} kV ({", ".join(sitio["alimentadores"])}), {sn:g} MVA y {km:.1f} km de línea desde {origen}; la '
                  'parte que toma es la de la demanda calibrada de hoy, aplicada a todos los años')
    return cambios, avisos

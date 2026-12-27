"""La red de partida del PIT: la red real más las obras ya aprobadas que entran hasta el año de la fijación (spec 107,
RF-266 a RF-271).

La Norma Tarifas (num. 5.7.2) pide estudiar desde las instalaciones existentes más las aprobadas y previstas hasta abril
del año de la fijación. El modelo del periodo anterior no las trae todas: el 23-12 la red exportada tenía un
transformador de 13 MVA donde el F-202 vigente declara uno de 40. Aquí la potencia instalada de cada SET se contrasta con
el F-202 y las obras que faltan se declaran en un JSON local, cada una con su plan, su año y el documento que la prueba;
sin documento no entra. Sus parámetros salen de un equipo del propio modelo (``como``), y el informe lo dice."""
from __future__ import annotations

import json
import re
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

from ...aplicacion.pit.red_area import REQUERIDOS, RedArea
from ...dominio.pit.ambito import PitError
from ...dominio.pit.capacidad_set import MT_MAX_KV, CapacidadSet, nombre_de_set
from .alternativas import aplicar

__all__ = ['ORIGEN', 'cambio_declarado', 'contrastar', 'leer_red_partida', 'palabras_de_set', 'pendientes_de', 'preparar',
           'resolver']

ORIGEN = 'red_partida'
#: Diferencia de potencia instalada que todavía es la misma máquina: el F-202 dice 8,75 y el modelo 8,4 (sin ventilar).
TOLERANCIA_MVA = 0.5
_TRAFO = {'trafo2': (('hv', 'sn_mva'), ('lv', 'sn_mva')),
          'trafo3': (('hv', 'sn_hv_mva'), ('mv', 'sn_mv_mva'), ('lv', 'sn_lv_mva'))}
_PARES = {'hv': ('sn_hv_mva', 'sn_mv_mva'), 'mv': ('sn_mv_mva', 'sn_lv_mva'), 'lv': ('sn_hv_mva', 'sn_lv_mva')}
_CONEXIONES = ('hv', 'mv', 'lv', 'desde', 'hasta', 'barra')
#: Lo que un equipo nuevo no toma del que se le parece: su sitio en la red y la demanda que lleva su barra.
_PROPIO_DE_LA_PLANTILLA = frozenset({'id', 'nombre', 'fuente', 'set', 'rol', 'barra_f121', 'parte_f121', *_CONEXIONES})


# ---------------------------------------------------------------------------------------- la declaración
def leer_red_partida(ruta: Path | str) -> dict[str, Any]:
    """107:RF-266: ``{periodo, obras: [{nombre, plan, anio, titular, sistema, fuente: {documento, pagina}, elementos |
    cambios}]}``. Con ``elementos``, la obra ya está en la red y se comprueba; con ``cambios``, falta y se añade."""
    ruta = Path(ruta)
    try:
        datos = json.loads(ruta.read_text(encoding='utf-8'))
    except (OSError, ValueError) as exc:
        raise PitError(f'red_partida: {ruta.name} no es un JSON ({exc})') from None
    obras = datos.get('obras') if isinstance(datos, dict) else None
    if not isinstance(obras, list) or not obras:
        raise PitError(f'red_partida: {ruta.name} no trae la lista «obras»')
    vistos: set[str] = set()
    for i, o in enumerate(obras, 1):
        nombre = str(o.get('nombre') or f'obra {i}')
        fuente = o.get('fuente') or {}
        faltan = [k for k in ('nombre', 'plan', 'anio', 'titular') if not o.get(k)]
        faltan += [f'fuente.{k}' for k in ('documento', 'pagina') if not fuente.get(k)]
        if faltan:
            raise PitError(f'red_partida: a «{nombre}» le falta {", ".join(faltan)}: sin su documento no entra')
        if bool(o.get('elementos')) == bool(o.get('cambios')):
            raise PitError(f'red_partida: «{nombre}» lleva «elementos» (ya está en la red) o «cambios» (falta), uno solo')
        if nombre in vistos:
            raise PitError(f'red_partida: «{nombre}» está dos veces')
        vistos.add(nombre)
    return datos


def _hallar(red: RedArea, nombre: Any, tipos: Iterable[str] = ()) -> dict[str, Any]:
    """El elemento de ese id o, si es único, de ese nombre: los nombres se repiten («1» son varias barras)."""
    todos = [e for t, lista in red.elementos.items() if not tipos or t in tipos for e in lista]
    porque = [e for e in todos if e['id'] == nombre] or [e for e in todos if str(e.get('nombre')) == str(nombre)]
    if len(porque) != 1:
        raise PitError(f'{nombre!r} ' + ('no está en la red' if not porque else
                                         f'son {len(porque)} elementos de la red: use su id'))
    return porque[0]


def _como(plantilla: Mapping[str, Any], dado: Mapping[str, Any]) -> dict[str, Any]:
    """107:RF-268: el equipo nuevo con los parámetros de uno del modelo. Con otra potencia de alta se conserva su % (otro
    tamaño del mismo diseño); con la misma y otros devanados se conservan sus ohmios, porque la vk % de un transformador
    de tres devanados está en la menor potencia de cada par y copiarla tal cual cambiaría la impedancia."""
    e = {k: v for k, v in plantilla.items() if k not in _PROPIO_DE_LA_PLANTILLA}
    e.update(dado)
    if e['tipo'] == 'trafo3' and e.get('sn_hv_mva') == plantilla.get('sn_hv_mva'):
        for lado, (a, b) in _PARES.items():
            antes = min(float(plantilla[a]), float(plantilla[b]))
            razon = min(float(e[a]), float(e[b])) / antes
            for k in (f'vk_{lado}_percent', f'vkr_{lado}_percent'):
                if k not in dado and e.get(k) not in (None, ''):
                    e[k] = float(e[k]) * razon
    return e


def cambio_declarado(red: RedArea, c: Mapping[str, Any], nuevas: dict[str, str], obra: str) -> dict[str, Any]:
    if c.get('accion') == 'baja':
        return {'accion': 'baja', 'elemento': _hallar(red, c['elemento'])['id']}
    if c.get('accion') != 'alta' or not isinstance(c.get('elemento'), Mapping) or not c['elemento'].get('nombre'):
        raise PitError('cada cambio es una «baja» con su elemento o un «alta» con el elemento y su nombre')
    dado = dict(c['elemento'])
    e = _como(_hallar(red, c['como']), dado) if c.get('como') else dado
    if not e.get('tipo'):
        raise PitError(f'{dado["nombre"]!r} no dice su tipo ni a qué equipo se parece (como)')
    for k in _CONEXIONES:
        if e.get(k) not in (None, ''):
            e[k] = nuevas.get(str(e[k])) or _hallar(red, e[k], ('barra',))['id']
    e['id'] = f'{ORIGEN}/{obra}/{e["nombre"]}'
    faltan = [k for k in REQUERIDOS.get(e['tipo'], ()) if e.get(k) in (None, '')]
    if faltan:
        raise PitError(f'a {e["nombre"]!r} le falta {", ".join(faltan)}: sin eso no se puede calcular')
    e['fuente'] = {'obra': obra, **({'parametros_de': c['como']} if c.get('como') else {})}
    if e['tipo'] == 'barra':
        nuevas[str(e['nombre'])] = e['id']
    return {'accion': 'alta', 'elemento': e}


def resolver(red: RedArea, partida: Mapping[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """107:RF-267: (las obras que faltan, como vinculantes con sus cambios sobre ``red`` y su año; el informe, una fila
    por obra). Una obra cuyo equipo no se halla no detiene a las demás: queda como hueco con su causa y no entra."""
    vinculantes, informe = [], []
    for o in partida['obras']:
        fila = {k: o.get(k) for k in ('nombre', 'plan', 'anio', 'titular', 'sistema', 'fuente')}
        cambios, estado, causa = [], 'en la red', ''
        try:
            if o.get('elementos'):
                equipos = [str(_hallar(red, n)['nombre']) for n in o['elementos']]
            else:
                nuevas: dict[str, str] = {}
                cambios = [cambio_declarado(red, c, nuevas, str(o['nombre'])) for c in o['cambios']]
                equipos = [str(c['elemento']['nombre']) if c['accion'] == 'alta' else f'sale {c["elemento"]}'
                           for c in cambios]
                estado = 'añadida'
        except PitError as exc:
            cambios, equipos, estado, causa = [], [], 'hueco', str(exc)
        informe.append({**fila, 'estado': estado, 'equipos': equipos, 'causa': causa,
                        'parametros_de': sorted({str(c['como']) for c in o.get('cambios') or () if c.get('como')})})
        if cambios:
            vinculantes.append({'nombre': f'{ORIGEN}:{o["anio"]}:{o["nombre"]}', 'anio': int(o['anio']),
                                'origen': ORIGEN, 'instalacion': str(o['nombre']), 'obras': [], 'escalones': [],
                                'cambios': cambios, 'fuente': dict(o['fuente'])})
    return vinculantes, informe


# ---------------------------------------------------------------------------------------- el contraste con el F-202
def _set_de(barras: Sequence[Mapping[str, Any]], sets: Mapping[str, set[str]]) -> str | None:
    """La SET del F-202 de un transformador, por la SET de sus barras de carga (la que más palabras comparte: «STA.
    MARGARITA» es «SANTA MARGARITA») o, sin ninguna, por el nombre de sus barras, que ha de traerlas todas."""
    for b in barras:
        suyas = palabras_de_set(str(b.get('set') or '').replace(str(b.get('barra_f121') or ' '), ' '))
        parecido, clave = max(((len(suyas & w) / len(suyas | w), s) for s, w in sets.items() if suyas | w),
                              default=(0, None))
        if parecido > 0:
            return clave
    for b in barras:
        suyas = palabras_de_set(b.get('nombre'))
        clave = max((s for s, w in sets.items() if w and w <= suyas), key=lambda s: len(sets[s]), default=None)
        if clave:
            return clave
    return None


def palabras_de_set(texto: Any) -> set[str]:
    return {p for p in re.findall(r'[A-Z]{2,}', nombre_de_set(texto)) if p not in ('DE', 'DEL', 'EL', 'LA', 'LAS', 'LOS')}


def contrastar(red: RedArea, sets: Iterable[CapacidadSet], anio: int) -> list[dict[str, Any]]:
    """107:RF-269: la potencia instalada en media tensión de cada SET en ``anio``, la del F-202 y la de la red. Se compara
    en media porque de los transformadores de dos devanados el F-202 solo da ese lado. Una SET que la red no tiene queda
    «sin comparar», no «igual»."""
    por_clave = {s.clave: s for s in sets}
    palabras = {c: palabras_de_set(c) for c in por_clave}
    barras = {b['id']: b for b in red.de_tipo('barra')}
    en_red: dict[str, dict[float, float]] = {}
    for tipo, lados in _TRAFO.items():
        for t in red.de_tipo(tipo):
            conectadas = [barras.get(str(t.get(k))) or {} for k, _ in lados]
            clave = _set_de(conectadas, palabras)
            if clave is None:
                continue
            suma = en_red.setdefault(clave, {})
            for (_, campo), b in list(zip(lados, conectadas, strict=True))[1:]:
                # 22,9 kV es el «23» del F-202; los 10,5 kV de una central no son su «10».
                kv = next((k for k in por_clave[clave].instalada if abs(float(b.get('kv') or 0) - k) <= 0.02 * k), None)
                if kv is not None:
                    suma[kv] = suma.get(kv, 0.0) + float(t.get(campo) or 0)
    out = []
    for clave, s in por_clave.items():
        for kv, serie in sorted(s.instalada.items()):
            if kv > MT_MAX_KV:
                continue
            norma, tiene = float(serie.get(anio) or 0), en_red.get(clave)
            valor = None if tiene is None else tiene.get(kv, 0.0)
            estado = ('sin comparar' if valor is None else
                      'igual' if abs(valor - norma) <= TOLERANCIA_MVA else 'distinta')
            out.append({'set': s.nombre, 'kv': kv, 'anio': anio, 'f202_mva': norma, 'red_mva': valor, 'estado': estado,
                        'filas_f202': [s.filas[0], s.filas[-1]] if s.filas else []})
    return out


def preparar(red: RedArea, partida: Mapping[str, Any], primero: int, sets: Iterable[CapacidadSet] = (),
             ) -> tuple[RedArea, list[dict[str, Any]], dict[str, Any]]:
    """107:RF-267, RF-270: (la red con las obras que entran hasta ``primero``, el primer año del estudio; las posteriores,
    vinculantes desde su año; el informe, con las obras y el contraste de la red ya completa con el F-202)."""
    vinculantes, obras = resolver(red, partida)
    completa = aplicar(red, [c for v in vinculantes if v['anio'] <= primero for c in v['cambios']])
    informe = {'periodo': partida.get('periodo'), 'primer_anio': primero, 'obras': obras,
               'contraste_f202': contrastar(completa, sets, primero)}
    return completa, [v for v in vinculantes if v['anio'] > primero], informe


def pendientes_de(informe: Mapping[str, Any]) -> list[str]:
    """Lo que la red de partida deja sin resolver, para los pendientes del expediente."""
    out = [f'red de partida: «{o["nombre"]}» no entra: {o["causa"]}' for o in informe['obras'] if o['estado'] == 'hueco']
    return out + [f'red de partida: {c["set"]} a {c["kv"]:g} kV tiene {c["red_mva"]:g} MVA en la red y '
                  f'{c["f202_mva"]:g} en el F-202' for c in informe['contraste_f202'] if c['estado'] == 'distinta']

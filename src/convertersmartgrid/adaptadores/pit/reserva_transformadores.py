"""La reserva compartida de transformadores, calculada sobre la red del plan (107:RF-313 a RF-317, RCD 094-2022).

La potencia no servida (PNS) de cada transformador sale de dos flujos, con él y sin él, en la red de cada año con las obras
del plan (art. 5.4). La energía que evita una reserva es la que dejaría de servirse entre reponer el equipo y traer la
reserva: PNS × factor de carga × tasa de falla grave × (horas de reposición − horas de instalación). Una sola reserva para
varios transformadores puede estar ya en uso cuando falla otro: con fallas independientes, un equipo que atiende un grupo
está libre 1/(1+ρ) del tiempo (Erlang B con un servidor, que no depende de la distribución de la reparación). Por eso
agrupar más transformadores no sale gratis y una segunda reserva puede convenir sin que nadie declare los grupos.

La tasa de falla grave se declara como un rango con su documento: la reserva es firme solo si conviene en los dos extremos.
La regla de decisión (B/C, costo de la energía no servida, exclusiones) es la de ``dominio.pit.reserva``.
"""
from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from ...aplicacion.modulos_estandar import (
    CatalogoObras,
    ModuloFueraDeCatalogo,
    cambio_pit,
)
from ...aplicacion.pit.red_area import RedArea
from ...dominio.pit import norma
from ...dominio.pit.ambito import PitError
from ...dominio.pit.capacidad_set import palabras_de_set
from ...dominio.pit.reserva import evaluar_reserva
from ...dominio.registro_normativo import RegistroNormativo
from .alternativas import inversion_de_cambios, regla_vigente
from .obra_set_nueva import juntas
from .red_pandapower import ResultadoFlujo, calcular, con_traslados

__all__ = ['PARAMETROS', 'calcular_reserva', 'energia_evitada', 'leer_parametros', 'pns_del_transformador',
           'tablas_calculadas', 'transformadores_del_area']

#: Lo que el área declara, cada uno con su documento y su página.
PARAMETROS = ('tasa_falla_grave', 'horas_reposicion', 'horas_instalacion', 'costo_racionamiento_usd_mwh')
_LADOS = {'trafo2': ('hv', 'lv'), 'trafo3': ('hv', 'mv', 'lv')}
#: Un mismo nivel de tensión entre dos equipos: 58 y 60 kV, o 10 y 10,3.
_MISMO_NIVEL = 0.1
_HORAS = 8760.0


def leer_parametros(declarado: Mapping[str, Any]) -> dict[str, Any]:
    """107:RF-314: los parámetros con su valor; uno sin documento o sin página no entra."""
    out: dict[str, Any] = {}
    for k in PARAMETROS:
        d = (declarado.get('parametros') or {}).get(k)
        if not isinstance(d, Mapping) or any(d.get(c) in (None, '') for c in ('valor', 'documento', 'pagina')):
            raise PitError(f'reserva: parametros.{k} necesita valor, documento y pagina')
        out[k] = d['valor']
    tasa = out['tasa_falla_grave']
    out['tasa_falla_grave'] = sorted(float(x) for x in (tasa if isinstance(tasa, (list, tuple)) else (tasa,)))
    for k in PARAMETROS[1:]:
        out[k] = float(out[k])
    if not out['tasa_falla_grave'] or out['tasa_falla_grave'][0] <= 0 or not 0 <= out['horas_instalacion'] < out['horas_reposicion']:
        raise PitError('reserva: la tasa de falla grave tiene que ser positiva y la instalación, más corta que la reposición')
    return out


def _niveles(e: Mapping[str, Any]) -> tuple[float, ...]:
    return tuple(sorted((float(e[k]) for k in ('vn_hv_kv', 'vn_mv_kv', 'vn_lv_kv') if e.get(k)), reverse=True))


def _mva(e: Mapping[str, Any]) -> float:
    return float(e.get('sn_hv_mva') or e.get('sn_mva') or 0.0)


def transformadores_del_area(red: RedArea, excluidos: Sequence[str] = ()) -> list[dict[str, Any]]:
    """Los transformadores del área con su SET, sus niveles y su capacidad, en un orden fijo; sin los ``excluidos`` (id o
    nombre: los que la demanda no remunera)."""
    todos = [e for t in _LADOS for e in red.de_tipo(t)]
    marcados = any(e.get('en_area') for e in todos)
    barras = {str(b['id']): b for b in red.de_tipo('barra')}
    out = []
    for e in sorted(todos, key=lambda x: str(x['id'])):
        if (marcados and not e.get('en_area')) or {str(e['id']), str(e.get('nombre'))} & set(excluidos):
            continue
        lados = [str(e[k]) for k in _LADOS[e['tipo']][1:]]
        set_ = next((s for b in lados if (s := (barras.get(b) or {}).get('set'))), None) or e.get('set') or e.get('nombre')
        out.append({'id': str(e['id']), 'nombre': str(e.get('nombre') or e['id']), 'set': str(set_), 'titular': e.get('titular'),
                    'kv': _niveles(e), 'mva': _mva(e), 'lados': lados})
    return out


def pns_del_transformador(red: RedArea, cargas: Mapping[str, tuple[float, float]], eid: str, base: ResultadoFlujo,
                          ) -> tuple[float, str]:
    """107:RF-313: (PNS en MW, cómo se halló) de un transformador en un año. Es lo que queda sin tensión más lo que los
    que siguen en paralelo llevan por encima de su capacidad. Si sin él no hay solución, la carga de sus barras menos la
    capacidad de los otros que las alimentan. ``base``: el flujo con todos. De módulo, para otro proceso."""
    equipos = {str(e['id']): e for t in _LADOS for e in red.de_tipo(t)}
    suyas = set().union(*(juntas(red, equipos[eid][k]) for k in _LADOS[equipos[eid]['tipo']][1:]))
    otros = [e for i, e in equipos.items() if i != eid and suyas & {str(e[k]) for k in _LADOS[e['tipo']][1:]}]
    sin = calcular(red, cargas, fuera=[eid])
    carga = con_traslados(red, cargas)
    p, q = (sum(carga.get(b, (0.0, 0.0))[k] for b in suyas) for k in (0, 1))
    fp = p / (p * p + q * q) ** 0.5 if p > 0 else 1.0
    if base.converge and sin.converge:
        exceso = sum(max(0.0, sin.cargabilidad_pct.get(str(e['id']), 0.0) - max(100.0, base.cargabilidad_pct.get(str(e['id']), 0.0)))
                     / 100 * _mva(e) * fp for e in otros)
        return max(0.0, sin.p_sin_servir_mw - base.p_sin_servir_mw) + exceso, 'flujo'
    return max(0.0, p - sum(_mva(e) for e in otros) * fp), 'balance de sus barras (sin él no hay flujo)'


def _cubre(r: Mapping[str, Any], t: Mapping[str, Any]) -> bool:
    """107:RF-315 (art. 6.3): la reserva sustituye a uno de igual o menor capacidad con sus mismos niveles; una de tres
    devanados, también a uno de dos."""
    cerca = lambda a, b: abs(a / b - 1) <= _MISMO_NIVEL
    return (float(r['mva']) >= 0.99 * float(t['mva']) and cerca(r['kv'][0], t['kv'][0])
            and all(any(cerca(x, y) for x in r['kv'][1:]) for y in t['kv'][1:]))


def energia_evitada(grupo: Sequence[Sequence[float]], tasa: float, p: Mapping[str, Any]) -> list[float]:
    """107:RF-314: la energía (MWh) que evita al año una reserva que atiende ``grupo`` (PNS media de cada año, MW)."""
    if not grupo:
        return []
    libre = 1 / (1 + len(grupo) * tasa * p['horas_reposicion'] / _HORAS)
    horas = tasa * (p['horas_reposicion'] - p['horas_instalacion']) * libre
    return [sum(xs) * horas for xs in zip(*grupo)]


def _factor_propio(t: Mapping[str, Any], declarado: Mapping[str, Any]) -> float | None:
    """107:RF-314: el factor de carga declarado del transformador (por su nombre) o de su SET; ``None``, el del área."""
    valores = declarado.get('valores') or {}
    if valores and not (declarado.get('fuente') or {}).get('documento'):
        raise PitError('reserva: factor_carga necesita fuente.documento')
    if t['nombre'] in valores:
        return float(valores[t['nombre']])
    suyas = palabras_de_set(t['set'])
    de = [(len(w), float(v)) for k, v in valores.items() if (w := palabras_de_set(k)) and w <= suyas]
    return max(de)[1] if de else None


def _repartir(trafos: Sequence[Mapping[str, Any]], reservas: Sequence[Mapping[str, Any]], tasa: float, p: Mapping[str, Any],
              interes: float) -> list[list[int]]:
    """Qué transformadores atiende cada reserva: el reparto que más energía evita en valor presente, moviendo de uno en uno
    mientras mejore. Uno que resta más de lo que aporta (ocupa la reserva de los demás) queda sin ella."""
    def valor(g: Sequence[int]) -> float:
        e = energia_evitada([trafos[i]['media'] for i in g], tasa, p)
        return sum(x / (1 + interes) ** k for k, x in enumerate(e, start=1))

    grupos: list[list[int]] = [[] for _ in reservas]
    peso = lambda i: (-sum(trafos[i]['media']), trafos[i]['id'])
    orden = [i for i in sorted(range(len(trafos)), key=peso) if sum(trafos[i]['media']) > 0]
    mejoro = True
    while mejoro:
        mejoro = False
        for i in orden:
            en = next((k for k, g in enumerate(grupos) if i in g), None)
            sale = 0.0 if en is None else valor([x for x in grupos[en] if x != i]) - valor(grupos[en])
            opciones = [(valor([*g, i]) - valor(g) + sale, -k, k) for k, g in enumerate(grupos)
                        if k != en and _cubre(reservas[k], trafos[i])]
            if en is not None:
                opciones.append((sale, 1, None))
            gana, _d, k = max(opciones, key=lambda o: o[:2], default=(0.0, 0, None))
            if gana > 1e-9:
                if en is not None:
                    grupos[en].remove(i)
                if k is not None:
                    grupos[k].append(i)
                mejoro = True
    return grupos


def _tipos(trafos: Sequence[Mapping[str, Any]], catalogo: CatalogoObras) -> tuple[list[dict[str, Any]], list[str]]:
    """Las reservas posibles: por cada juego de niveles y capacidad que hay en el área, el módulo que lo cubre."""
    out: dict[tuple, dict[str, Any]] = {}
    avisos = []
    for t in trafos:
        try:
            m = catalogo.para('transformador', kv=t['kv'][0], sn_mva=t['mva'], devanados=len(t['kv']))
        except ModuloFueraDeCatalogo as exc:
            avisos.append(f'{t["nombre"]}: sin reserva posible, {exc}')
            continue
        kv = tuple(round(x) for x in t['kv'])
        elemento = {'id': f'reserva/{m.codigo}', 'tipo': 'transformador', 'nombre': 'transformador de reserva'}
        out.setdefault((m.codigo, kv), {'codigo': m.codigo, 'kv': t['kv'], 'mva': float(m.sn_mva or t['mva']),
                                        'cambio': cambio_pit(catalogo, 'transformador', elemento, modulo=m)})
    return [out[k] for k in sorted(out)], avisos


def calcular_reserva(declarado: Mapping[str, Any], *, area: str, redes: Mapping[int, RedArea],
                     demanda: Mapping[int, Mapping[str, tuple[float, float]]], factor_carga: Mapping[int, float],
                     catalogo: CatalogoObras, tablas: Mapping[str, Any], registro: RegistroNormativo, fecha: str | None = None,
                     repartir: Callable[[Callable[..., Any], Sequence[tuple]], list[Any]] | None = None) -> dict[str, Any]:
    """107:RF-313 a RF-317: las reservas que convienen, con la PNS de cada transformador y la evaluación de cada una.

    ``redes`` y ``demanda``: año → la red del plan y su demanda. ``declarado``: ``parametros`` (:data:`PARAMETROS`),
    ``factor_carga`` ({fuente, valores: SET o transformador → factor}; sin él, el del área, que llega en ``factor_carga``),
    ``existentes`` ([{nombre, set, kv, mva, fuente}]), ``excluidos`` ([{nombre, fuente}]) y ``transportables`` (nombres de
    los de más tensión que el límite del registro que sí se pueden trasladar). ``repartir``: ``RepartoN1.repartir``."""
    p = leer_parametros(declarado)
    repartir = repartir or (lambda f, casos: [f(*c) for c in casos])
    for clave in ('existentes', 'excluidos'):
        for x in declarado.get(clave) or ():
            if not x.get('nombre') or not (x.get('fuente') or {}).get('documento'):
                raise PitError(f'reserva: cada entrada de «{clave}» necesita nombre y fuente.documento ({x!r})')
    reglas = {k: regla_vigente(registro, k, fecha) for k in
              ('pit.reserva.horizonte_pns_anios', 'pit.tasa_actualizacion', 'pit.reserva.excluye_trifasicos_mayor_kv')}
    if faltan := [k for k, r in reglas.items() if r is None]:
        raise PitError(f'reserva: falta en el registro {", ".join(faltan)}')
    n, interes, limite = int(reglas['pit.reserva.horizonte_pns_anios']['valor']), float(reglas['pit.tasa_actualizacion']['valor']), float(
        reglas['pit.reserva.excluye_trifasicos_mayor_kv']['valor'])
    calculados = sorted(a for a in redes if a in demanda)
    if not calculados:
        raise PitError('reserva: no hay ningún año con su red y su demanda')
    horizonte = list(range(calculados[0], calculados[0] + n))
    avisos: list[str] = []
    fuera = [x['nombre'] for x in declarado.get('excluidos') or ()]
    por_id: dict[str, dict[str, Any]] = {}
    casos: list[tuple[int, str]] = []
    bases = dict(zip(calculados, repartir(calcular, [(redes[a], demanda[a]) for a in calculados])))
    for a in calculados:
        if not bases[a].converge:
            avisos.append(f'{a}: el flujo del plan no tiene solución; la PNS sale del balance de cada barra')
        for t in transformadores_del_area(redes[a], fuera):
            if t['kv'] and t['kv'][0] > limite and t['nombre'] not in (declarado.get('transportables') or ()):
                texto = f'{t["nombre"]}: {t["kv"][0]:g} kV, más de {limite:g}, sin traslado declarado: por criterios de demanda'
                avisos += [texto] if texto not in avisos else []
                continue
            por_id.setdefault(t['id'], {**t, 'pns': {}, 'metodo': {}})
            casos.append((a, t['id']))
    halladas = repartir(pns_del_transformador, [(redes[a], demanda[a], i, bases[a]) for a, i in casos])
    for (a, i), (mw, como) in zip(casos, halladas):
        por_id[i]['pns'][a], por_id[i]['metodo'][a] = mw, como
    trafos = list(por_id.values())
    for t in trafos:
        # Antes de su entrada y después de su salida un equipo no tiene PNS: es cero, no un año sin calcular.
        t['pns'] = norma.interpolar({a: t['pns'].get(a, 0.0) for a in calculados}, horizonte)[0]
    ultimo = calculados[-1]
    if ultimo < horizonte[-1]:
        raise PitError(f'reserva: el horizonte del registro llega a {horizonte[-1]} y la red del plan, a {ultimo}')
    sin_fc = [a for a in horizonte if a not in factor_carga]
    if sin_fc:
        raise PitError(f'reserva: sin factor de carga en {sin_fc}')
    for t in trafos:
        propio = _factor_propio(t, declarado.get('factor_carga') or {})
        t['fc'] = {a: float(factor_carga[a]) if propio is None else propio for a in horizonte}
        t['media'] = [t['pns'][a] * t['fc'][a] for a in horizonte]

    tipos, sin_modulo = _tipos(trafos, catalogo)
    avisos += sin_modulo
    for x in tipos:
        total, _detalle, falta = inversion_de_cambios([x['cambio']], tablas)
        x['inversion'] = total.get('USD')
        if falta or x['inversion'] is None:
            avisos.append(f'reserva {x["codigo"]}: sin costo en USD ({"; ".join(falta) or sorted(total)})')
    tipos = [x for x in tipos if x['inversion']]
    actuales = [{'nombre': x['nombre'], 'set': x.get('set'), 'kv': tuple(sorted(map(float, x['kv']), reverse=True)),
                 'mva': float(x['mva']), 'existente': True} for x in declarado.get('existentes') or ()]
    huella = hashlib.sha256(json.dumps([declarado, [(t['id'], t['pns']) for t in trafos]], sort_keys=True, default=str).encode()
                            ).hexdigest()
    bajo, alto = p['tasa_falla_grave'][0], p['tasa_falla_grave'][-1]

    def evaluada(tasa: float) -> tuple[dict[str, Any], dict[str, Any]]:
        antes = [energia_evitada([trafos[i]['media'] for i in g], tasa, p) for g in _repartir(trafos, actuales, tasa, p, interes)]
        candidatos, de = [], {}
        for x in tipos:
            grupos = _repartir(trafos, [*actuales, x], tasa, p, interes)
            if not grupos[-1]:
                continue
            despues = [energia_evitada([trafos[i]['media'] for i in g], tasa, p) for g in grupos]
            ens = [max(0.0, sum(e[k] for e in despues if e) - sum(e[k] for e in antes if e)) for k in range(n)]
            # Donde está el que más pierde: es el traslado que más cuesta.
            lugar = max((trafos[i] for i in grupos[-1]), key=lambda t: (sum(t['media']), t['id']))
            nombre = f'{lugar["set"]} · {x["codigo"]} · {"/".join(f"{v:.0f}" for v in x["kv"])} kV'
            candidatos.append({'subestacion': nombre, 'titular': lugar['titular'], 'capacidad_mva': x['mva'],
                               'tension_max_kv': x['kv'][0], 'trifasico': True, 'transportable': True,
                               'inversion_usd': x['inversion'], 'ens_evitada_mwh': ens})
            de[nombre] = {'tipo': x, 'set': lugar['set'], 'atiende': [trafos[i]['nombre'] for i in sorted(grupos[-1])]}
        if not candidatos:
            return {'candidatos': [], 'elegida': None, 'avisos': [], 'reglas': []}, de
        red = {'area': area, 'anios': horizonte, 'huella': huella}
        return evaluar_reserva(registro, {
            'nombre': area, 'red': red, 'tasa': interes, 'costo_racionamiento_usd_mwh': p['costo_racionamiento_usd_mwh'],
            'fuente': {'nombre': 'PNS del conversor sobre la red del plan', 'huella': huella, 'area': area, 'anios': horizonte,
                       'huella_red': huella}, 'candidatos': candidatos}, fecha), de

    elegidas: list[dict[str, Any]] = []
    rondas: list[dict[str, Any]] = []
    while len(elegidas) <= len(trafos):
        e, de = evaluada(bajo)
        rondas.append(e)
        avisos += [a for a in e['avisos'] if a not in avisos]
        mejor = e['elegida']
        # Más fallas ocupan más la reserva: que convenga con la tasa baja no lo asegura con la alta.
        con_alta, de_alta = evaluada(alto) if alto > bajo else (e, de)
        if mejor is None:
            if con_alta['elegida'] is not None:
                f = con_alta['elegida']
                avisos.append(f'otra reserva ({f["subestacion"]}, {f["inversion_usd"]:,.0f} USD) solo conviene con la tasa de falla '
                              f'alta ({alto:g} al año): no es firme')
            break
        tipo = de[mejor['subestacion']]['tipo']
        gemela = next((f for f in con_alta['candidatos'] if de_alta[f['subestacion']]['tipo'] is tipo), None)
        if gemela is None or not gemela['viable']:
            avisos.append(f'reserva {mejor["subestacion"]}: conviene con la tasa de falla baja y no con la alta: no es firme')
            break
        elegidas.append({**mejor, 'nombre': mejor['subestacion'], 'set': de[mejor['subestacion']]['set'], 'codigo': tipo['codigo'],
                         'atiende': de[mejor['subestacion']]['atiende'], 'kv': list(tipo['kv']), 'bc_rango': [mejor['bc'], gemela['bc']],
                         'cambio': tipo['cambio']})
        actuales.append({'nombre': mejor['subestacion'], 'set': elegidas[-1]['set'], 'kv': tipo['kv'], 'mva': tipo['mva']})
    grupos = _repartir(trafos, actuales, bajo, p, interes)
    return {'area': area, 'horizonte': horizonte, 'parametros': {**p, 'fuentes': dict(declarado['parametros'])},
            'transformadores': [{**{k: t[k] for k in ('id', 'nombre', 'set', 'titular', 'mva')}, 'kv': list(t['kv']), 'factor_carga': t['fc'],
                                 'pns_mw': t['pns'], 'metodo': t['metodo']} for t in trafos],
            'elegidas': elegidas, 'rondas': rondas, 'candidatos': rondas[0]['candidatos'],
            'elegida': elegidas[0] if elegidas else None, 'reglas': rondas[0]['reglas'],
            'reservas': [{'nombre': r['nombre'], 'set': r.get('set'), 'mva': r['mva'], 'existente': bool(r.get('existente')),
                          'atiende': [trafos[i]['nombre'] for i in sorted(g)]} for r, g in zip(actuales, grupos)],
            'inversion_usd': sum(e['inversion_usd'] for e in elegidas),
            'avisos': avisos, 'factor_carga': {a: float(factor_carga[a]) for a in horizonte}}


def tablas_calculadas(r: Mapping[str, Any]) -> dict[str, Any]:
    """Las filas de las Tablas 1 y 2 del procedimiento con lo que el conversor calculó; lo que no sabe queda vacío."""
    con_pns = [t for t in r['transformadores'] if any(t['pns_mw'].values())]
    primero = r['horizonte'][0]
    return {
        'tabla_1': [{'Área de Demanda': r['area'], 'Año': primero, 'Titulares de Transmisión': t['titular'], 'Nombre Subestación': t['set'],
                     'Factor de Carga (%)': round(100 * sum(t['factor_carga'].values()) / len(t['factor_carga']), 1),
                     **{f'PNS [MW/Año] Año{k}': round(mw, 2) for k, mw in enumerate(t['pns_mw'].values(), start=1)}} for t in con_pns],
        'tabla_2': [{'Nodo': k, 'Titulares de Transmisión': t['titular'], 'Subestación': t['set'],
                     'Capacidad Estándar del Transformador (MVA)': t['mva'], 'Potencia No Servida (MW)': round(max(t['pns_mw'].values()), 2),
                     'Tiempo de reposición de un Transformador (horas)': r['parametros']['horas_reposicion'],
                     'Tiempo de instalar un Transformador de Reserva Compartida (horas)': r['parametros']['horas_instalacion']}
                    for k, t in enumerate(con_pns, start=1)]}

"""Los planes completos del PIT y su elección (107:RF-296 a RF-298, art. 5.9.3 y 11.3 de la RCD 217-2013).

Una alternativa del PIT es un plan de diez años, no la obra de un año. El 24-12, en un área real, los tres conjuntos de
2025 cumplían y ninguno se elegía: a la obra de 2025 se le pedía tener flujo hasta 2034 sin las que entran después. Aquí
cada estrategia (bancos, refuerzo de líneas, SET nueva) recorre todos los años con sus obras heredadas y se valora entera:
cada inversión y su COyM desde su año, y las pérdidas de la red de cada año.
"""
from __future__ import annotations

import json
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from ...aplicacion.pide_economia import frc
from ...aplicacion.pit.red_area import RedArea
from ...dominio.pit import norma
from ...dominio.registro_normativo import RegistroNormativo
from .alternativas import (
    MANIOBRA,
    ResultadoAlternativa,
    aplicar,
    coym_de_cambios,
    factores_de_carga,
    inversion_de_cambios,
    inversion_por_nivel,
    precios_en,
    precios_validos,
    regla_vigente,
)
from .escalera import CONJUNTOS, MINIMO_ALTERNATIVAS, cierre_de
from .por_anio import Obra, con_las_del_plan

__all__ = ['elegir_plan', 'estudiar_planes', 'valorar_plan']


def valorar_plan(estudio: Any, red: RedArea, demanda: Mapping[int, Mapping[str, tuple]], registro: RegistroNormativo,
                 tablas: Mapping[str, Any], *, fecha: str | None = None, ubicacion: str = '',
                 valoracion: Mapping[str, Any] | None = None, detalle: bool = False) -> dict[str, Any]:
    """107:RF-297: el valor presente de un plan al primer año: inversión, COyM y pérdidas. Lo que falte va a ``motivos``.
    Con ``detalle`` (107:RF-323) añade ``resultado``: el plan como lo leen el F-205, el programa y las hojas del expediente."""
    anios = [int(a['anio']) for a in estudio.anios]
    motivos: list[str] = []
    avisos: list[str] = []
    out = {'inversion': None, 'coym': None, 'perdidas': None, 'valor_presente': None, 'moneda': None, 'por_obra': [],
           'perdidas_mw': {}, 'motivos': motivos, 'avisos': avisos}
    tasa_r, apertura = (regla_vigente(registro, c, fecha) for c in ('pit.tasa_actualizacion', 'pit.coym_pct'))
    motivos += [f'falta la regla {c} en el registro normativo' for c, r in
                (('pit.tasa_actualizacion', tasa_r), ('pit.coym_pct', apertura)) if r is None]
    if not anios or motivos:
        return out
    tasa, a0 = float(tasa_r['valor']), anios[0]
    horizonte = [a for a in norma.anios_del_horizonte(registro, anios, fecha) if a <= anios[-1]]
    red_plan = aplicar(red, [c for o in estudio.obras for c in o.cambios])
    monedas: set[str] = set()
    niveles = regla_vigente(registro, norma.NIVELES, fecha) if detalle else None
    plan = ResultadoAlternativa('', True)
    inversion = coym = 0.0
    for o in estudio.obras:
        total, desglose, faltan = inversion_de_cambios(o.cambios, tablas)
        res = ResultadoAlternativa(o.nombre, True)
        res.inversion_detalle = desglose
        desde = [a for a in horizonte if a >= o.anio_entrada]
        if len(desde) > 1:                                    # el COyM, desde el año siguiente a la entrada (11.3)
            avisos += [a for a in coym_de_cambios(res, o.cambios, red_plan, registro, desde, ubicacion, apertura)[1]
                       if a not in avisos]
        motivos += [f'{o.nombre}: {m}' for m in [*faltan, *res.motivos]]
        monedas |= set(total)
        ci = sum(total.values())
        vp_ci = ci / (1 + tasa) ** (o.anio_entrada - a0)
        vp_coym = sum(v / (1 + tasa) ** (a - a0) for a, por in res.coym_por_anio.items() for v in por.values())
        out['por_obra'].append({'obra': o.nombre, 'anio': o.anio_entrada, 'inversion': ci, 'vp_inversion': vp_ci,
                                'vp_coym': vp_coym})
        inversion, coym = inversion + vp_ci, coym + vp_coym
        if detalle:
            res.inversion = total
            if niveles is not None:
                inversion_por_nivel(res, o.cambios, red_plan, niveles['valor'])
            _sumar(plan, res, 1 / (1 + tasa) ** (o.anio_entrada - a0))
    if len(monedas) > 1:
        motivos.append(f'las obras están en {sorted(monedas)}: no se suman sin tipo de cambio')
    mw = {a['anio']: a['casos']['con'].get('perdidas_mw') for a in estudio.anios}
    motivos += [f'el flujo de {a} no tiene solución: el plan no se valora entero' for a, v in mw.items() if v is None]
    base = estudio.anios[0]['casos']['sin'].get('perdidas_mw')
    out['perdidas_mw'], plan.perdidas_origen, _faltan = norma.interpolar({a: v for a, v in mw.items() if v is not None}, horizonte)
    v = valoracion or {}
    precios, falta = precios_validos(v.get('precios_barra'))
    fc, aviso_fc, falta_fc = factores_de_carga(horizonte, demanda, v.get('factor_carga'), v.get('energia_mwh'))
    coef = regla_vigente(registro, norma.FACTOR_PERDIDAS, fecha)
    en_moneda = precios_en(precios, monedas)
    huecos = [falta, falta_fc, '' if coef else f'falta la regla {norma.FACTOR_PERDIDAS}',
              '' if base is not None else f'el flujo de {a0} sin obras no tiene solución',
              '' if precios is None or en_moneda is not None else 'sin tipo de cambio entre los precios y la inversión']
    huecos = [h for h in huecos if h]
    perdidas = 0.0
    if huecos:
        avisos.append('el plan se compara sin sus pérdidas: ' + '; '.join(huecos))
    elif not motivos:
        avisos += [aviso_fc] if aviso_fc else []
        energia = lambda x, a: x * norma.factor_de_perdidas(fc[a], coef['valor']) * norma.horas_del_anio(a)
        for a, x in out['perdidas_mw'].items():
            valor = ((x - base) * 1000 * 12 * en_moneda['potencia_kw_mes']
                     + (energia(x, a) - energia(base, a0)) * 1000 * en_moneda['energia_kwh'])
            perdidas += valor / (1 + tasa) ** (a - a0)
            plan.perdidas_valor[a], plan.perdidas_mwh[a], plan.factor_carga[a] = valor, energia(x, a), fc[a]
        out['perdidas'] = perdidas
    if not motivos:
        out.update(inversion=inversion, coym=coym, valor_presente=inversion + coym + perdidas,
                   moneda=next(iter(monedas), (en_moneda or {}).get('moneda')))
    if detalle:
        plan.motivos, plan.perdidas_mw = motivos, dict(out['perdidas_mw'])
        if not motivos and out['moneda']:
            m, vida = out['moneda'], regla_vigente(registro, 'pit.vida_util_anios', fecha)
            plan.valor_presente[m] = out['valor_presente']
            plan.valor_presente_desglose[m] = {'inversion': inversion, 'coym': coym, 'perdidas': perdidas, 'total': out['valor_presente'],
                                               'anio_inicial': a0, 'inversion_actualizada': True}
            plan.coym_anual[m] = next((v[m] for _a, v in sorted(plan.coym_por_anio.items()) if v.get(m)), 0.0)
            if vida is not None:
                plan.anualidad[m] = plan.inversion.get(m, 0.0) * frc(tasa, int(vida['valor']))
        out['resultado'] = plan
    return out


def _sumar(plan: ResultadoAlternativa, obra: ResultadoAlternativa, factor: float) -> None:
    """107:RF-323: una obra en el resultado de su plan. La inversión por nivel va actualizada con ``factor``, porque el F-205 pide
    el costo total presente (art. 37) y sus columnas suman la inversión; lo demás, en su año y sin actualizar."""
    for m, v in obra.inversion.items():
        plan.inversion[m] = plan.inversion.get(m, 0.0) + v
    plan.inversion_detalle.setdefault('empresa', []).extend(obra.inversion_detalle.get('empresa') or ())
    if (suyo := obra.inversion_detalle.get('oficial')):
        todo = plan.inversion_detalle.setdefault('oficial', {'valorados': [], 'sin_costo': [], 'total_por_moneda': {}, 'fuentes': {}})
        for k in ('valorados', 'sin_costo'):
            todo[k] += suyo.get(k) or ()
        for m, v in (suyo.get('total_por_moneda') or {}).items():
            todo['total_por_moneda'][m] = todo['total_por_moneda'].get(m, 0.0) + v
        todo['fuentes'] |= suyo.get('fuentes') or {}
    for m, por in obra.inversion_por_nivel.items():
        suma = plan.inversion_por_nivel.setdefault(m, {})
        for n, v in por.items():
            suma[n] = (suma.get(n) or 0.0) + (v or 0.0) * factor
    for a, por in obra.coym_por_anio.items():
        for m, v in por.items():
            anio = plan.coym_por_anio.setdefault(a, {})
            anio[m] = anio.get(m, 0.0) + v
    plan.coym_detalle += obra.coym_detalle
    plan.huecos += obra.huecos


def elegir_plan(planes: Sequence[Mapping[str, Any]]) -> tuple[int | None, str]:
    """107:RF-298: (el plan elegido, por qué): el de menor valor presente entre los que cumplen todos los años. Si ninguno
    cumple, el que deja menos años fuera, y se dice que no es una elección de la norma."""
    valorados = [i for i, p in enumerate(planes) if p['valor']['valor_presente'] is not None]
    cumplen = [i for i in valorados if not planes[i]['no_cumplen']]
    vp = lambda i: (planes[i]['valor']['valor_presente'], i)
    if cumplen:
        return min(cumplen, key=vp), 'cumple todos los años con el menor valor presente (art. 5.9.3)'
    fallan = lambda i: (len(planes[i]['no_cumplen']), planes[i]['elementos_fuera'])
    if valorados:
        return (min(valorados, key=lambda i: (*fallan(i), *vp(i))),
                'ningún plan cumple todos los años: es el que menos deja fuera de norma, no el elegido por la norma')
    if planes:
        return min(range(len(planes)), key=lambda i: (*fallan(i), i)), 'ningún plan se pudo valorar entero'
    return None, 'no hay planes'


def _huella(estudio: Any) -> list[str]:
    """Las obras de un plan sin su orden ni el nombre de la obra que las agrupa: (año, cambio)."""
    return sorted(json.dumps([o.anio_entrada, c], sort_keys=True, default=str) for o in estudio.obras for c in o.cambios)


def _vigente(plan: Mapping[str, Any], estudiar: Callable[..., Any], valorar: Callable[[Any], dict[str, Any]],
             on_progress: Callable[[str, int, int, int], None] | None, frente: Mapping[str, Any], elegido: Any
             ) -> list[dict[str, Any]]:
    """107:RF-309, RF-310, RF-322: la fila del plan vigente y, si deja años fuera de norma, la del mismo plan completado con la
    estrategia del elegido; en los avisos del elegido, lo que resulta de compararlos."""
    def una(nombre: str, estrategia: str | None) -> tuple[dict[str, Any], Any]:
        e = estudiar(estrategia, (lambda i, n, a: on_progress(nombre, i, n, a)) if on_progress is not None else None,
                     obras_dadas=plan['obras'])
        v = valorar(e)
        motivos = [*plan['pendientes'], *v['motivos'], *(['el estudio se canceló antes de su último año'] if e.cancelado else [])]
        return {**_fila(e, nombre, estrategia, v), 'referencia': True, 'elegido': False, 'comparable': not motivos,
                'pendientes': motivos, 'avisos': [*plan['avisos'], *e.avisos], 'aparte': list(plan['aparte']),
                'fuente': plan['fuente'], 'anios': e.anios}, e

    def frente_a(fila: Mapping[str, Any]) -> str:
        propio, v = frente['valor']['valor_presente'], fila['valor']
        if fila['pendientes']:
            return 'su valor presente no es comparable: ' + '; '.join(fila['pendientes'])
        if propio is None:
            return 'el plan elegido no tiene valor presente con el que compararlo'
        dicho = f'su valor presente es {v["valor_presente"]:,.0f} {v["moneda"]} y el del elegido, {propio:,.0f}'
        if v['valor_presente'] < propio and not fila['no_cumplen']:
            dicho += ': el vigente cumple todos los años y cuesta menos, así que el elegido no es el mínimo costo (art. 5.9.3)'
        return dicho

    fila, e = una('plan vigente', None)
    dicho = frente_a(fila)
    if fila['no_cumplen']:
        dicho += f'; en la red del estudio el vigente no cumple en {", ".join(map(str, fila["no_cumplen"]))}'
    elegido.avisos.append(f'plan vigente, como referencia: {dicho}')
    if not fila['no_cumplen'] or not frente.get('estrategia') or e.cancelado:
        return [fila]
    # 107:RF-322: el 26-12 el vigente de un área real incumplía los siete años: su valor presente era el de un plan a medias, y
    # enfrentarlo al de uno que cumple no decía cuál cuesta menos.
    completado, e = una('plan vigente, completado', frente['estrategia'])
    suyas = {o.nombre for o in plan['obras']}
    completado['completan'] = [o.nombre for o in e.obras if o.nombre not in suyas]
    dicho = frente_a(completado)
    if completado['no_cumplen']:
        dicho += f'; ni así cumple en {", ".join(map(str, completado["no_cumplen"]))}'
    elegido.avisos.append(f'plan vigente completado con lo que le falta para cumplir: {dicho}')
    return [fila, completado]


def _fila(e: Any, nombre: str, estrategia: str | None, valor: dict[str, Any]) -> dict[str, Any]:
    fuera = {str(p.get('elemento')) for a in e.anios for p in a['casos']['con']['problemas']}
    return {'plan': nombre.replace('conjunto', 'plan'), 'estrategia': estrategia, 'valor': valor, 'no_cumplen': list(e.no_cumplen),
            'elementos_fuera': len(fuera), 'obras': e.tabla_de_obras(), 'cambios': e.cambios_programados(), 'avisos': list(e.avisos)}


def _con_y_sin_enlaces(elegido: Any, fila: Mapping[str, Any], abiertas: Sequence[Mapping[str, Any]],
                       ) -> list[tuple[str, str | None, dict[str, Any]]]:
    """107:RF-318: los planes que difieren del elegido en el estado de los enlaces que hoy están abiertos: (nombre, estrategia,
    lo que cambia en el estudio). Si los cierra, el plan que la misma estrategia halla sin cerrarlos; si no, el que sale de cerrar
    cada uno en él, completar los años que dejan de cumplir y mejorarlo (107:RF-319)."""
    cerradas = {str(c['elemento']['id']) for o in elegido.obras for c in o.cambios if c.get('accion') == MANIOBRA}
    out: list[tuple[str, str | None, dict[str, Any]]] = []
    if cerradas & {str(e['id']) for e in abiertas}:
        out.append((f'{fila["plan"]}, sin cerrar enlaces', fila['estrategia'], {'cierres': False}))
    for e in abiertas:
        if str(e['id']) not in cerradas and elegido.anios:
            cierre = Obra(f'cerrar {e.get("nombre") or e["id"]}', int(elegido.anios[0]['anio']), [cierre_de(e)])
            out.append((f'{fila["plan"]}, cerrando {e.get("nombre") or e["id"]}', fila['estrategia'], {'obras_dadas': [*elegido.obras, cierre]}))
    return out


def estudiar_planes(estudiar: Callable[..., Any], valorar: Callable[[Any], dict[str, Any]],
                    on_progress: Callable[[str, int, int, int], None] | None = None,
                    vigente: Mapping[str, Any] | None = None, abiertas: Sequence[Mapping[str, Any]] = ()) -> Any:
    """107:RF-296: el estudio por años de cada estrategia y el elegido, con la tabla de todos en ``planes``.
    ``estudiar(estrategia, on_progress)`` hace uno; dos estrategias con las mismas obras son un solo plan.
    ``vigente`` (107:RF-309): el plan aprobado de ``plan_vigente.armar``; se estudia igual y no se elige.
    ``abiertas`` (107:RF-318): las líneas de la red que hoy tienen un extremo abierto."""
    estudios: list[Any] = []
    planes: list[dict[str, Any]] = []
    for estrategia, nombre in CONJUNTOS.items():
        avance = (lambda i, n, a, _x=nombre: on_progress(_x, i, n, a)) if on_progress is not None else None
        e = estudiar(estrategia, avance)
        if e.cancelado:
            e.avisos.append(f'cancelado en el plan «{nombre}»: sin los planes completos no se elige')
            e.planes = planes
            return e
        hechos = [_huella(x) for x in estudios]
        if _huella(e) in hechos:
            # 107:RF-307: el 25-12 la mejora llevó los bancos y las líneas a las mismas obras, y se compararon como dos planes.
            if (previo := e.sin_mejorar) is None or _huella(previo) in hechos:
                continue
            previo.avisos.append(f'plan «{nombre}»: mejorado llega a las mismas obras que otro plan; se compara el suyo, sin '
                                 'mejorar')
            e = previo
        estudios.append(e)
        planes.append(_fila(e, nombre, estrategia, valorar(e)))
    k, motivo = elegir_plan(planes)
    distintos = len(planes)
    if k is not None and abiertas:
        primero, dichos, seguir = k, [], True
        while seguir:
            antes = k
            for nombre, estrategia, cambia in _con_y_sin_enlaces(estudios[antes], planes[antes], abiertas):
                avance = (lambda i, n, a, _x=nombre: on_progress(_x, i, n, a)) if on_progress is not None else None
                e = estudiar(estrategia, avance, **cambia)
                if e.cancelado:
                    dichos.append(f'enlaces: «{nombre}» se canceló; no se compara')
                    break
                if 'obras_dadas' in cambia:
                    propias = {x['anio'] for x in e.escaleras}
                    todas = [*(x for x in estudios[antes].escaleras if x['anio'] not in propias), *e.escaleras]
                    e.escaleras = con_las_del_plan(sorted(todas, key=lambda x: x['anio']), e.obras)
                estudios.append(e)
                planes.append(_fila(e, nombre, estrategia, valorar(e)))
            k, motivo = elegir_plan(planes)
            # 107:RF-319: si abrirlo ganó al plan que lo cerraba, falta cerrarlo en el que ganó. El 26-12, en un área real, ese
            # plan perdía menos con el enlace cerrado y el conversor solo había comparado contra otro, de obras distintas.
            seguir = antes == primero and k != primero and 'cierres' in cambia and not e.cancelado
        for p in planes[distintos:]:
            vp = lambda x: 'sin valor presente' if (v := x['valor']['valor_presente']) is None else f'{v:,.0f} {x["valor"]["moneda"]}'
            falta = f' y no cumple en {", ".join(map(str, p["no_cumplen"]))}' if p['no_cumplen'] else ''
            dichos.append(f'enlaces: «{p["plan"]}» vale {vp(p)}{falta}, frente a {vp(planes[primero])} de «{planes[primero]["plan"]}»')
        estudios[k].avisos += dichos
    for i, p in enumerate(planes):
        p['elegido'] = i == k
    elegido = estudios[k]
    elegido.sin_mejorar = None
    elegido.planes = planes
    if vigente is not None:
        elegido.planes = [*planes, *_vigente(vigente, estudiar, valorar, on_progress, planes[k], elegido)]
    elegido.avisos.append(f'plan elegido: «{planes[k]["plan"]}»; {motivo}')
    if any(e.obras for e in estudios) and distintos < MINIMO_ALTERNATIVAS:
        elegido.avisos.append(f'solo hay {distintos} planes distintos de los {MINIMO_ALTERNATIVAS} que se piden')
    return elegido

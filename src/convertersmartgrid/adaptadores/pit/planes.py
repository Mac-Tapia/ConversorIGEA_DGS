"""Los planes completos del PIT y su elección (107:RF-296 a RF-298, art. 5.9.3 y 11.3 de la RCD 217-2013).

Una alternativa del PIT es un plan de diez años, no la obra de un año. El 24-12, en un área real, los tres conjuntos de
2025 cumplían y ninguno se elegía: a la obra de 2025 se le pedía tener flujo hasta 2034 sin las que entran después. Aquí
cada estrategia (bancos, refuerzo de líneas, SET nueva) recorre todos los años con sus obras heredadas y se valora entera:
cada inversión y su COyM desde su año, y las pérdidas de la red de cada año.
"""
from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from typing import Any

from ...aplicacion.pit.red_area import RedArea
from ...dominio.pit import norma
from ...dominio.registro_normativo import RegistroNormativo
from .alternativas import (
    ResultadoAlternativa,
    aplicar,
    coym_de_cambios,
    factores_de_carga,
    inversion_de_cambios,
    precios_en,
    precios_validos,
    regla_vigente,
)
from .escalera import CONJUNTOS, MINIMO_ALTERNATIVAS

__all__ = ['elegir_plan', 'estudiar_planes', 'valorar_plan']


def valorar_plan(estudio: Any, red: RedArea, demanda: Mapping[int, Mapping[str, tuple]], registro: RegistroNormativo,
                 tablas: Mapping[str, Any], *, fecha: str | None = None, ubicacion: str = '',
                 valoracion: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """107:RF-297: el valor presente de un plan al primer año: inversión, COyM y pérdidas. Lo que falte va a ``motivos``."""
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
    inversion = coym = 0.0
    for o in estudio.obras:
        total, detalle, faltan = inversion_de_cambios(o.cambios, tablas)
        res = ResultadoAlternativa(o.nombre, True)
        res.inversion_detalle = detalle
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
    if len(monedas) > 1:
        motivos.append(f'las obras están en {sorted(monedas)}: no se suman sin tipo de cambio')
    mw = {a['anio']: a['casos']['con'].get('perdidas_mw') for a in estudio.anios}
    motivos += [f'el flujo de {a} no tiene solución: el plan no se valora entero' for a, v in mw.items() if v is None]
    base = estudio.anios[0]['casos']['sin'].get('perdidas_mw')
    out['perdidas_mw'], _origen, _faltan = norma.interpolar({a: v for a, v in mw.items() if v is not None}, horizonte)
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
        out['perdidas'] = perdidas
    if not motivos:
        out.update(inversion=inversion, coym=coym, valor_presente=inversion + coym + perdidas,
                   moneda=next(iter(monedas), (en_moneda or {}).get('moneda')))
    return out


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


def estudiar_planes(estudiar: Callable[..., Any], valorar: Callable[[Any], dict[str, Any]],
                    on_progress: Callable[[str, int, int, int], None] | None = None) -> Any:
    """107:RF-296: el estudio por años de cada estrategia y el elegido, con la tabla de todos en ``planes``.
    ``estudiar(estrategia, on_progress)`` hace uno; dos estrategias con las mismas obras son un solo plan."""
    estudios: list[Any] = []
    planes: list[dict[str, Any]] = []
    for estrategia, nombre in CONJUNTOS.items():
        avance = (lambda i, n, a, _x=nombre: on_progress(_x, i, n, a)) if on_progress is not None else None
        e = estudiar(estrategia, avance)
        if e.cancelado:
            e.avisos.append(f'cancelado en el plan «{nombre}»: sin los planes completos no se elige')
            e.planes = planes
            return e
        obras = [(o.anio_entrada, o.cambios) for o in e.obras]
        if any(obras == [(o.anio_entrada, o.cambios) for o in x.obras] for x in estudios):
            continue
        estudios.append(e)
        fuera = {str(p.get('elemento')) for a in e.anios for p in a['casos']['con']['problemas']}
        planes.append({'plan': nombre.replace('conjunto', 'plan'), 'estrategia': estrategia, 'valor': valorar(e),
                       'no_cumplen': list(e.no_cumplen), 'elementos_fuera': len(fuera), 'obras': e.tabla_de_obras(),
                       'cambios': e.cambios_programados(), 'avisos': list(e.avisos)})
    k, motivo = elegir_plan(planes)
    for i, p in enumerate(planes):
        p['elegido'] = i == k
    elegido = estudios[k]
    elegido.planes = planes
    elegido.avisos.append(f'plan elegido: «{planes[k]["plan"]}»; {motivo}')
    if any(e.obras for e in estudios) and len(planes) < MINIMO_ALTERNATIVAS:
        elegido.avisos.append(f'solo hay {len(planes)} planes distintos de los {MINIMO_ALTERNATIVAS} que se piden')
    return elegido

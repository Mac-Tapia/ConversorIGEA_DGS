"""El corto plazo año a año en DIgSILENT: qué demanda, qué cargas nuevas y qué obras lleva cada año (spec 030, RF-16 a RF-20).

Usuario, 2026-12-03: «para todos los años debe haber todos los casos; va a ser para diagnósticos; por eso en cada año
todos los casos deben ir en carpetas, así como sus escenarios de operación, y las variaciones deben ser por años». Hasta
entonces «PIDE/Año NN» solo se creaba al correr el PIDE de largo plazo (0, 4, 8…), con «Sin proyecto» y la tasa del
sistema; el año 2 de Pisco no existía en DIgSILENT y la escalera (042:RF-133) sí lo medía.

Aquí solo se decide el plan, sin DIgSILENT: el factor de cada alimentador en cada año (el mismo que usa la escalera),
la potencia de cada carga nueva en cada año y las obras de cada año. Lo aplica ``tools/pide_pf.py`` con
``corto_plazo`` en su plan; la web lo arma al terminar «Con proyecto» (``services.pide_corto_plazo_por_anios``).
"""
from __future__ import annotations

import math
from typing import Any, Mapping, Sequence

#: 030:RF-17: de dónde sale el factor de un alimentador, del más fiable al de reserva.
ORIGENES = ('proyeccion_aceptada', 'tasa_del_alimentador', 'perfil')


def anios_del_corto_plazo(periodo: int) -> list[int]:
    """030:RF-16: del año 00 (el de la evaluación) al del periodo, todos: «Año 00» … «Año 04» con un periodo de 4."""
    periodo = int(periodo)
    if periodo < 0:
        raise ValueError(f'el periodo de corto plazo no puede ser negativo: {periodo}')
    return list(range(0, periodo + 1))


def factores_del_alimentador(alimentador: str, periodo: int, *, proyeccion: Mapping[int, float] | None = None,
                             tasa_alimentador: float | None = None,
                             tasa_perfil: float | None = None) -> dict[str, Any]:
    """030:RF-17: el factor de la demanda existente de ``alimentador`` en cada año 0 a ``periodo``.

    El de la proyección aceptada (031:RF-11) si cubre todos los años; si no, ``(1 + tasa)^año`` con la tasa medida en su
    cabecera (029); si no, con la del perfil. El año 00 es la demanda calibrada: factor 1. Lo que se usó se dice, porque
    un año 04 con la tasa del perfil no vale lo mismo que con la proyección aceptada.
    """
    anios = anios_del_corto_plazo(periodo)
    if proyeccion and all(k in proyeccion for k in anios[1:]):
        return {'factores': {0: 1.0, **{k: float(proyeccion[k]) for k in anios[1:]}}, 'origen': 'proyeccion_aceptada',
                'tasa': None, 'aviso': f'{alimentador}: la demanda de cada año, de la proyección aceptada.'}
    for origen, tasa, texto in (('tasa_del_alimentador', tasa_alimentador, 'la tasa medida en su cabecera'),
                                ('perfil', tasa_perfil, 'la tasa del perfil')):
        if tasa is None:
            continue
        tasa = float(tasa)
        falta = '' if origen == 'tasa_del_alimentador' else ' sin tasa medida en su cabecera,'
        return {'factores': {k: (1.0 + tasa) ** k for k in anios}, 'origen': origen, 'tasa': tasa,
                'aviso': f'{alimentador}: sin proyección aceptada,{falta} la demanda de cada año crece con {texto}, '
                         f'{100 * tasa:.2f} %/año.'}
    return {'factores': {k: 1.0 for k in anios}, 'origen': None, 'tasa': None,
            'aviso': f'{alimentador}: sin proyección aceptada ni tasa (de su cabecera o del perfil): la demanda '
                     'existente se queda en la del año 00 en todos los años.'}


def factores_de_la_escalera(alimentador: str, periodo: int, alcance: Mapping[str, Any]) -> dict[str, Any]:
    """030:RF-28: los factores de cada año con el mismo alcance que la escalera (042:RF-133, ``alcance_anual``): la tasa
    manual del operador o la proyección del modelo elegido, con su aviso. El año 00 es la demanda calibrada: factor 1.

    Pisco (2026-12-07): la escalera eligió las obras con la proyección (factor 1,146 en el año 04) y el PIDE por años las
    midió con la tasa de la cabecera (factor 1,73): del año 02 al 04 no convergía. Si al alcance le falta un año, no vale.
    """
    anios = anios_del_corto_plazo(periodo)
    propios = alcance.get('factores') or {}
    if not all(k in propios for k in anios[1:]):
        raise ValueError(f'{alimentador}: el alcance de la escalera no trae todos los años del 01 al {int(periodo):02d}')
    return {'factores': {0: 1.0, **{k: float(propios[k]) for k in anios[1:]}}, 'origen': str(alcance.get('origen')),
            'tasa': alcance.get('tasa'), 'aviso': f"{alimentador}: la demanda de cada año, la misma que la escalera: "
                                                   f"{alcance.get('aviso') or alcance.get('origen')}"}


def fraccion_acumulada(perfil: Sequence[Sequence[Any]] | None, anio: int) -> float:
    """030:RF-18: la fracción del total de una carga nueva en ``anio``: la acumulada de sus columnas de año hasta él y 0
    antes de la primera. ``perfil``: ``[[año, fracción acumulada], ...]`` (030:RF-13, RF-15); sin perfil, entera desde el
    año 00. En el año 00 solo cuenta lo que entra ese año: del libro vigente de Pisco, 700 kW de 94 MW."""
    vistos = [(int(a), float(f)) for a, f in (perfil or [[0, 1.0]]) if int(a) <= int(anio)]
    return max(vistos)[1] if vistos else 0.0


def _siguiente(alternativas: Sequence[Mapping[str, Any]], actual: Mapping[str, Any]) -> Mapping[str, Any] | None:
    """La que sigue cuando ``actual`` deja de aguantar: la de largo plazo (098:RF-37) y, sin ella, la siguiente más cara
    que aguanta más años; nunca la misma."""
    largo = next((a for a in alternativas if a is not actual and a.get('plazo') in ('largo plazo',)), None)
    if largo is not None:
        return largo
    propio = actual.get('aguanta_anios')
    mas = [a for a in alternativas if a is not actual and int(a.get('numero') or 0) > int(actual.get('numero') or 0)
           and (a.get('definitiva') is True or (a.get('aguanta_anios') or 0) > (propio or 0))]
    return mas[0] if mas else None


def obras_por_anio(alternativas_de: Mapping[str, Sequence[Mapping[str, Any]]], periodo: int) -> dict[str, Any]:
    """030:RF-19: las obras de cada alimentador con el año desde el que entran en «Con proyecto».

    La elegida de la escalera (corto plazo) entra en el año 00, salvo que traiga su ``anio_entrada``; la siguiente, el
    año después del último que aguanta la anterior (``aguanta_anios``, 042:RF-133), y así hasta cubrir el periodo. Cada
    obra con sus variaciones (las que la escalera dejó aplicadas); la que no tiene variación se nombra en
    ``sin_variacion`` y no se inventa. Lo que entraría después del periodo es del largo plazo y no va a estos años.
    """
    periodo = int(periodo)
    obras: list[dict[str, Any]] = []
    sin_variacion: list[dict[str, Any]] = []
    fuera: list[dict[str, Any]] = []
    avisos: list[str] = []
    for alimentador in sorted(alternativas_de):
        alts = list(alternativas_de[alimentador] or [])
        actual = next((a for a in alts if a.get('elegida')), None)
        if actual is None:
            continue
        desde = int(actual.get('anio_entrada') or 0)
        vistas: set[str] = set()
        while actual is not None and str(actual.get('nombre')) not in vistas:
            vistas.add(str(actual.get('nombre')))
            fila = {'alimentador': alimentador, 'nombre': actual.get('nombre'), 'anio': desde,
                    'plazo': actual.get('plazo')}
            if desde > periodo:
                fuera.append(fila)
                break
            variaciones = [str(v) for v in actual.get('aplicada') or [] if v]
            if variaciones:
                obras += [{**fila, 'variacion': v} for v in variaciones]
            else:
                sin_variacion.append(fila)
                avisos.append(f"{alimentador}: «{actual.get('nombre')}» entra en el año {desde:02d} y no tiene variación "
                              'aplicada en el proyecto: ese año se diagnostica sin ella.')
            if actual.get('definitiva') is True:
                break
            aguanta = actual.get('aguanta_anios')
            if aguanta is None:
                avisos.append(f"{alimentador}: «{actual.get('nombre')}» no tiene medido hasta qué año aguanta: no se "
                              'sabe cuándo hace falta la siguiente.')
                break
            if int(aguanta) >= periodo:
                break
            siguiente = _siguiente(alts, actual)
            if siguiente is None:
                avisos.append(f"{alimentador}: «{actual.get('nombre')}» deja de aguantar en el año {int(aguanta) + 1:02d} y "
                              'la escalera no dejó otra alternativa para seguir.')
                break
            desde, actual = max(int(aguanta) + 1, desde + 1), siguiente
    return {'obras': obras, 'sin_variacion': sin_variacion, 'fuera_del_periodo': fuera, 'avisos': avisos}


def plan_por_anios(feeders: Sequence[str], periodo: int, factores_de: Mapping[str, Mapping[str, Any]],
                   ingreso: Sequence[Mapping[str, Any]] = (),
                   alternativas_de: Mapping[str, Sequence[Mapping[str, Any]]] | None = None) -> dict[str, Any]:
    """030:RF-16 a RF-19: el plan del corto plazo que lleva ``tools/pide_pf.py`` en ``corto_plazo``.

    ``factores_de``: lo de :func:`factores_del_alimentador` por alimentador; ``ingreso``: cada carga nueva con su
    ``variacion`` y su ``perfil`` (``services._ingreso_de_las_cargas``); ``alternativas_de``: las alternativas guardadas
    de la escalera por alimentador. Las claves de año van como texto, porque el plan viaja en JSON.
    """
    anios = anios_del_corto_plazo(periodo)
    obras = obras_por_anio(alternativas_de or {}, periodo)
    factores = {str(k): {f: float((factores_de.get(f) or {}).get('factores', {}).get(k, 1.0)) for f in feeders}
                for k in anios}
    nuevas = {str(k): {str(c['variacion']): fraccion_acumulada(c.get('perfil'), k) for c in ingreso if c.get('variacion')}
              for k in anios}
    return {'anios': anios, 'periodo': int(periodo), 'factores': factores,
            'origen': {f: (factores_de.get(f) or {}).get('origen') for f in feeders},
            'nuevas': nuevas, 'obras': obras['obras'], 'sin_variacion': obras['sin_variacion'],
            'fuera_del_periodo': obras['fuera_del_periodo'],
            'avisos': [str((factores_de.get(f) or {}).get('aviso')) for f in feeders
                       if (factores_de.get(f) or {}).get('aviso')] + obras['avisos']}


def obras_hasta(obras: Sequence[Mapping[str, Any]], anio: int) -> list[str]:
    """030:RF-19: las variaciones que ve el «Con proyecto» de ``anio``: las que entraron hasta él, ninguna posterior."""
    return sorted({str(o['variacion']) for o in obras if o.get('variacion') and int(o['anio']) <= int(anio)})


#: 030:RF-20: el nombre de cada caso del año en el informe.
NOMBRE_DEL_CASO = {'sin': 'Sin proyecto', 'cargas': 'Cargas nuevas', 'con': 'Con proyecto'}


def _no_cumple(p: Mapping[str, Any]) -> str:
    valor, limite = p.get('valor'), p.get('limite')
    if p.get('tipo') == 'tension' and valor is not None:
        return f"{p.get('elemento')} a {float(valor):.3f} p.u. (límite {float(limite):.3f})"
    if valor is not None:
        que = 'transformador' if p.get('tipo') == 'transformador' else 'tramo'
        return f"{que} {p.get('elemento')} al {float(valor):.0f} % (límite {float(limite):.0f} %)"
    return str(p.get('evidencia') or p.get('causa') or p.get('elemento'))


def resumen_por_anio(anios: Sequence[Mapping[str, Any]], max_por_caso: int = 5) -> list[str]:
    """030:RF-20: una línea por año y caso: su escenario, si converge y lo que no cumple (tensiones, cargabilidad de
    tramos y de transformadores). ``anios``: las filas del informe de ``pide_pf.py`` con su ``diagnostico``."""
    lineas: list[str] = []
    for fila in anios:
        for rol in ('sin', 'cargas', 'con'):
            d = (fila.get('diagnostico') or {}).get(rol)
            if d is None:
                continue
            cabeza = (f"Año {int(fila['anio']):02d} · {NOMBRE_DEL_CASO[rol]} (caso {d.get('caso')}, escenario "
                      f"{d.get('escenario')})")
            if not d.get('converge'):
                lineas.append(f'{cabeza}: no converge.')
                continue
            problemas = list(d.get('problemas') or [])
            if not problemas:
                lineas.append(f'{cabeza}: converge y cumple.')
                continue
            textos = [_no_cumple(p) for p in problemas[:max_por_caso]]
            resto = len(problemas) - len(textos)
            lineas.append(f'{cabeza}: converge; no cumple: ' + '; '.join(textos)
                          + (f'; y {resto} más' if resto > 0 else '') + '.')
    return lineas


# --------------------------------------------------------------------------- recalibrar por año desde la web
#: 030:RF-25: la clave de cada caso en la web (086:RF-161) y su papel en ``tools/pide_pf.py``.
ROL_DE_CASO = {'sin_proyecto': 'sin', 'cargas_nuevas': 'cargas', 'con_proyecto': 'con'}


def demanda_por_carga(sed_kw: Mapping[str, Any], factor: float,
                      fijas_por_sed: Mapping[str, tuple[float, float]] | None = None,
                      medidas: Sequence[str] = ()) -> dict[str, Any]:
    """030:RF-26: cómo llega un alimentador a la máxima de un año sin descuadrar a sus clientes fijos.

    ``sed_kw``: la P que dejó la calibración del año 00 en cada SED (``ws.calibraciones``); ``factor``: la máxima del año
    frente a la del año 00 (031:RF-34); ``fijas_por_sed``: por SED con clientes fijos, la P de sus fijas en el año 00 y en
    el año (031:RF-35); ``medidas``: las SED con demanda medida en «3.1 Demandas en bloque» (041:RF-9), que crecen con
    su alimentador (031:RF-37). Las demás SED (las escaladas) llevan el factor que deja la suma de todas en la del año
    00 por ``factor``. Usuario, 2026-12-05: «con los nuevos pronósticos máximos en cada año y con sus pronósticos de
    clientes fijos»: escalar todo con un solo factor hacía crecer a los clientes fijos con la tasa del alimentador.

    Devuelve el factor de cada SED fija o medida (``cargas``) y el de las escaladas, con las sumas del año. Una SED de
    fijas con más consumo que sus clientes crece entera con ellos: es lo que la calibración dejó fijo.
    """
    factor = float(factor)
    p0 = {str(s): float(v) for s, v in (sed_kw or {}).items() if v is not None and math.isfinite(float(v)) and float(v) > 0}
    cargas: dict[str, float] = {}
    fijas_kw = medidas_kw = 0.0
    for sed, (base, anio) in sorted((fijas_por_sed or {}).items()):
        if sed not in p0:
            continue
        r = float(anio) / float(base) if base and float(base) > 0 else factor
        cargas[sed] = r
        fijas_kw += p0[sed] * r
    for sed in sorted({str(s) for s in medidas} - set(cargas)):
        if sed in p0:
            cargas[sed] = factor
            medidas_kw += p0[sed] * factor
    resto = sum(v for s, v in p0.items() if s not in cargas)
    objetivo = sum(p0.values()) * factor
    avisos: list[str] = []
    if resto <= 0:
        factor_escaladas, escaladas_kw = None, 0.0
    else:
        factor_escaladas = (objetivo - fijas_kw - medidas_kw) / resto
        if factor_escaladas < 0:
            # Las fijas crecen más que su alimentador: no hay escaladas que restar, y se dice.
            avisos.append('las fijas y las SED medidas pasan solas la máxima del año: las escaladas quedan en 0')
            factor_escaladas = 0.0
        escaladas_kw = resto * factor_escaladas
    return {'cargas': cargas, 'factor_escaladas': factor_escaladas, 'fijas_kw': fijas_kw, 'medidas_kw': medidas_kw,
            'escaladas_kw': escaladas_kw, 'avisos': avisos}


def _problema_en_texto(p: Any) -> str:
    return _no_cumple(p) if isinstance(p, Mapping) else str(p)


def informes_por_anio(filas: Sequence[Mapping[str, Any]], anio_base: int, casos: Sequence[str],
                      objetivos: Mapping[int, Mapping[str, Mapping[str, Any]]],
                      bloque: Mapping[int, Mapping[str, float]] | None = None) -> list[dict[str, Any]]:
    """030:RF-27: los ``informes`` del trabajo ``recalibrar_anios``, uno por año y caso pedido, como los lee la web
    (086:RF-163): el caso y su escenario, si converge, las pérdidas, lo que no cumple y, por alimentador, la máxima
    objetivo, la lograda en su cabecera, las fijas, las escaladas con su factor y las cargas nuevas en bloque del año.

    ``filas``: las de ``informe['anios']`` de ``tools/pide_pf.py``; ``casos``: claves de :data:`ROL_DE_CASO`;
    ``objetivos[k][alimentador]``: lo planeado para el año ``k`` (``objetivo_kw``, ``fijas_kw``, ``escaladas_kw``,
    ``factor_escaladas``); ``bloque[k][alimentador]``: kW de cargas nuevas en el año, que solo ven «Cargas nuevas» y «Con
    proyecto». El caso que el proyecto no tiene sale como saltado, con su motivo, en vez de desaparecer.
    """
    salida: list[dict[str, Any]] = []
    for fila in filas:
        k = int(fila['anio'])
        diag = fila.get('diagnostico') or {}
        for clave in casos:
            rol = ROL_DE_CASO[clave]
            d = diag.get(rol)
            base = {'anio': int(anio_base) + k, 'rol': clave, 'caso': '', 'escenario': '', 'converge': None,
                    'saltado': None, 'perdidas_kw': None, 'alimentadores': {}, 'problemas': [], 'contingencia': None}
            if d is None:
                salida.append({**base, 'saltado': f'el proyecto no tiene «{NOMBRE_DEL_CASO[rol]}» que copiar a este año'})
                continue
            cabeceras = d.get('cabeceras_kw') or {}
            alims = {}
            for f, o in sorted((objetivos.get(k) or {}).items()):
                en_bloque = (bloque or {}).get(k, {}).get(f) if rol in ('cargas', 'con') else 0.0
                alims[f] = {'objetivo_kw': o.get('objetivo_kw'), 'lograda_kw': cabeceras.get(f),
                            'fijas_kw': o.get('fijas_kw'), 'escaladas_kw': o.get('escaladas_kw'),
                            'factor_escaladas': o.get('factor_escaladas'), 'bloque_kw': en_bloque}
            problemas = [p for p in d.get('problemas') or [] if not (isinstance(p, Mapping) and p.get('causa') == 'no_converge')]
            salida.append({**base, 'caso': d.get('caso') or '', 'escenario': d.get('escenario') or '',
                           'converge': bool(d.get('converge')), 'perdidas_kw': d.get('perdidas_kw'),
                           'alimentadores': alims, 'problemas': [_problema_en_texto(p) for p in problemas]})
    return salida

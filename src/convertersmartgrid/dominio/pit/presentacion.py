"""Lo que la Norma Tarifas pide al presentar el Plan de Inversiones y su modificación, más allá de las cifras (107:RF-116,
RF-118 a RF-122; num. 5.7.2, 5.7.6, 5.8.1, 5.8.2 y art. 29.2 de la RCD 217-2013-OS/CD).

Por qué un módulo aparte (usuario, 2026-12-08: «el PIT debe cumplir la Norma Tarifas al 100 %»): la matriz de cobertura
dejaba en «parcial» el nivel de tensión por rango, el período tarifario que empieza en mayo, las obras del plan aprobado
que pasan a existentes en abril, el plazo de puesta en operación comercial y el CMA de cada Elemento, las bajas del
siguiente período, las razones de una modificación y las postergaciones de las obras en curso. Todo sale de reglas del
registro (``pit.diagnostico.niveles_tension_rangos_kv``, ``pit.peajes.anio_1_desde_mes``, ``pit.existentes.*``,
``pit.periodo_tarifario_anios``, ``pit.tasa_actualizacion``, ``pit.vida_util_anios``, ``pit.modificacion.*``); lo que
falta se nombra como hueco y no se supone.
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from ..registro_normativo import RegistroError, RegistroNormativo
from ..util import cuenta
from . import PitError
from . import norma as norma_pit
from .programa import FilaPrograma, Programa
from .tarifas import cma as cma_tarifas

__all__ = ['clasificar_obras_del_plan', 'comprobar_redemostradas', 'filas_reprogramadas', 'nivel_por_rango', 'periodo_tarifario', 'propuesta_del_plan',
           'separar_postergaciones', 'sustento_sctpt', 'validar_causales']


def _valor(registro: RegistroNormativo, clave: str, fecha: str | None = None) -> Any:
    try:
        return registro.regla(clave, fecha).regla.valor
    except RegistroError as exc:
        raise PitError(f'falta la regla {clave} en el registro normativo: no se supone ({exc})') from exc


def nivel_por_rango(kv: Any, registro: RegistroNormativo, fecha: str | None = None) -> str | None:
    """MAT, AT, MT o BT de una tensión por los rangos del art. 29.2 (``pit.diagnostico.niveles_tension_rangos_kv``); ``None`` si no cae
    en ninguno (p. ej. 200 kV: no es una de las MAT listadas y no es AT). Antes se clasificaba por la lista del 12.1.1 y
    una línea de 66 kV quedaba sin nivel, aunque el 29.2 la hace AT."""
    return norma_pit.nivel_29_2(kv, _valor(registro, norma_pit.NIVELES_29_2, fecha))


def periodo_tarifario(anio_fijacion: int, registro: RegistroNormativo) -> dict[str, Any]:
    """El período de la fijación: su año 1 empieza en el mes del art. 29.2 (mayo) del año en que entra en vigencia y
    dura los años de ``pit.periodo_tarifario_anios`` (4, num. 5.7.6). Fechas AAAA-MM-DD."""
    mes = int(_valor(registro, 'pit.peajes.anio_1_desde_mes'))
    anios = int(_valor(registro, 'pit.periodo_tarifario_anios'))
    fin_anio, fin_mes = (anio_fijacion + anios, mes - 1) if mes > 1 else (anio_fijacion + anios - 1, 12)
    dias = (31, 29 if fin_anio % 4 == 0 and (fin_anio % 100 or fin_anio % 400 == 0) else 28, 31, 30, 31, 30, 31, 31,
            30, 31, 30, 31)[fin_mes - 1]
    return {'desde': f'{anio_fijacion:04d}-{mes:02d}-01', 'hasta': f'{fin_anio:04d}-{fin_mes:02d}-{dias:02d}',
            'anios': anios, 'reglas': ['pit.peajes.anio_1_desde_mes', 'pit.periodo_tarifario_anios']}


def _mes(texto: Any) -> str | None:
    t = str(texto or '').strip()
    return t[:7] if len(t) >= 7 and t[4] == '-' and t[:4].isdigit() and t[5:7].isdigit() else None


def clasificar_obras_del_plan(obras: Iterable[Mapping[str, Any]], anio_fijacion: int, registro: RegistroNormativo
                              ) -> dict[str, Any]:
    """Num. 5.7.2: de las obras del plan aprobado, las que se prevé poner en operación comercial hasta abril del año de
    la siguiente fijación son existentes; las demás (o las que no se ejecutaron hasta ese abril) solo entran al plan
    nuevo si se demuestra otra vez, con alternativas, que siguen siendo de mínimo costo.

    Cada obra: ``elemento``, ``poc_prevista`` (AAAA-MM) y, si se sabe, ``ejecutada`` (bool). Sin la fecha prevista no
    se clasifica: es un hueco que la nombra."""
    mes = int(_valor(registro, 'pit.existentes.puesta_en_operacion_hasta_mes'))
    corte = f'{anio_fijacion:04d}-{mes:02d}'
    salida: dict[str, Any] = {'corte': corte, 'existentes': [], 'a_redemostrar': [], 'huecos': [],
                              'regla': 'pit.existentes.puesta_en_operacion_hasta_mes'}
    for o in obras:
        elemento = str(o.get('elemento') or '').strip()
        if not elemento:
            raise PitError(f'obra del plan aprobado sin «elemento»: {dict(o)!r}')
        poc = _mes(o.get('poc_prevista'))
        if poc is None:
            salida['huecos'].append({'elemento': elemento, 'causa': 'sin «poc_prevista» (AAAA-MM): no se sabe si es '
                                                                    f'existente al corte de {corte} (num. 5.7.2)'})
            continue
        fila = {'elemento': elemento, 'poc_prevista': poc}
        if poc <= corte and o.get('ejecutada') is not False:
            salida['existentes'].append(fila)
        else:
            motivo = (f'no se ejecutó hasta el último día de {corte}' if poc <= corte
                      else f'su puesta en operación prevista ({poc}) es posterior a {corte}')
            salida['a_redemostrar'].append({**fila, 'motivo': motivo})
    return salida


def comprobar_redemostradas(a_redemostrar: Iterable[Mapping[str, Any]], comparacion: Mapping[str, Any] | None,
                            alternativa: str | None, cambios_elegida: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Num. 5.7.2: cada obra no ejecutada que vuelve al plan nuevo tiene que estar en la alternativa elegida, que ha de
    ser la de mínimo costo de una comparación con al menos otra alternativa completa. Devuelve los huecos."""
    huecos = []
    en_elegida = {str(c.get('elemento')) for c in cambios_elegida if c.get('accion') in ('alta', 'reemplazo')}
    orden = list((comparacion or {}).get('orden') or ())
    completas = [a['nombre'] for a in (comparacion or {}).get('alternativas') or () if a.get('completa')]
    for o in a_redemostrar:
        e = o['elemento']
        if e not in en_elegida:
            continue  # justificado: no se propone otra vez; sale del plan nuevo y no hay nada que demostrar
        if not orden or orden[0] != alternativa:
            huecos.append({'elemento': e, 'causa': f'vuelve al plan sin ser parte de la alternativa de mínimo costo '
                                                   f'(la primera es {orden[0] if orden else "ninguna"}): num. 5.7.2'})
        elif len(completas) < 2:
            huecos.append({'elemento': e, 'causa': 'vuelve al plan sin un análisis comparativo: hace falta al menos otra '
                                                   'alternativa completa (num. 5.7.2)'})
    return huecos


def sustento_sctpt(tipos: Mapping[str, str], sustento: Mapping[str, Mapping[str, Any]], registro: RegistroNormativo
                   ) -> list[dict[str, Any]]:
    """Num. 5.7.2: por cada Elemento de un tipo SCTPT, su concesión definitiva, su descripción y su plazo de puesta en
    operación tienen que estar entre los documentos de sustento (``sustento[fichero]['sctpt']`` = ``{elemento,
    documento}``). Devuelve los huecos: cada documento que falta, por Elemento."""
    regla = _valor(registro, 'pit.existentes.sctpt_sustento')
    exigidos = [str(d) for d in regla['documentos']]
    tipos_sctpt = {str(t).upper() for t in regla['tipos']}
    presentes: dict[str, set[str]] = {}
    for d in sustento.values():
        s = d.get('sctpt') if isinstance(d, Mapping) else None
        if isinstance(s, Mapping):
            presentes.setdefault(str(s.get('elemento')), set()).add(str(s.get('documento')))
    huecos = []
    for elemento, tipo in sorted(tipos.items()):
        if str(tipo).upper() not in tipos_sctpt:
            continue
        for doc in exigidos:
            if doc not in presentes.get(elemento, set()):
                huecos.append({'elemento': elemento, 'documento': doc,
                               'causa': f'{elemento} es {tipo}: falta su «{doc}» entre los documentos de sustento '
                                        '(num. 5.7.2)'})
    return huecos


def propuesta_del_plan(programa: Programa, comparacion: Mapping[str, Any] | None, alternativa: str | None,
                       registro: RegistroNormativo, *, anio_fijacion: int,
                       poc: Mapping[str, str] | None = None) -> dict[str, Any]:
    """Num. 5.7.6: la programación por Elemento con su plazo de puesta en operación comercial y la valorización
    preliminar de su CMA (art. 24.2: CMA = @CI + COyM, @CI con la vida útil y la tasa del registro), y las bajas que se
    prevén en el siguiente Período Tarifario (los 4 años desde mayo del año de la fijación). Las bajas de después se
    listan aparte, para que no entren en la relación del período.

    ``poc``: elemento → AAAA-MM de puesta en operación comercial prevista; sin ella, el plazo es el año del programa y
    lo dice. El CI y el COyM salen de la alternativa elegida (``inversion_detalle`` y ``coym_detalle``)."""
    periodo = periodo_tarifario(anio_fijacion, registro)
    tasa = float(_valor(registro, 'pit.tasa_actualizacion'))
    vida = int(_valor(registro, 'pit.vida_util_anios'))
    elegida = next((a for a in (comparacion or {}).get('alternativas') or () if a.get('nombre') == alternativa), None)
    ci: dict[str, tuple[float, str]] = {}
    coym: dict[str, tuple[float, str]] = {}
    if elegida is not None:
        det = elegida.get('inversion_detalle') or {}
        for v in [*((det.get('oficial') or {}).get('valorados') or ()), *(det.get('empresa') or ())]:
            ci[str(v['elemento'])] = (float(v['costo']), str(v['moneda']))
        for c in sorted(elegida.get('coym_detalle') or (), key=lambda c: c['anio']):
            coym.setdefault(str(c['elemento']), (float(c['coym']), str(c['moneda'])))
    poc = dict(poc or {})
    elementos, huecos = [], []
    for f in programa.filas:
        if f.accion != 'alta':
            continue
        fila: dict[str, Any] = {'elemento': f.elemento, 'anio': f.anio, 'titular': f.titular,
                                'instalacion': f.instalacion}
        mes = _mes(poc.get(f.elemento))
        if mes is not None and int(mes[:4]) != f.anio:
            raise PitError(f'{f.elemento}: su puesta en operación {mes} no es del año del programa ({f.anio})')
        fila['plazo_poc'] = mes or str(f.anio)
        fila['precision_poc'] = 'mes' if mes else 'año (el programa no declara el mes)'
        if f.elemento in ci:
            monto, moneda = ci[f.elemento]
            o = coym.get(f.elemento)
            if o is not None and o[1] != moneda:
                fila['cma'] = None
                huecos.append({'elemento': f.elemento, 'causa': f'CI en {moneda} y COyM en {o[1]}: sin tipo de cambio '
                                                                'no se suman'})
            else:
                # El CMA es el de las tarifas (art. 24.2, ``tarifas.cma``): una sola fórmula para la propuesta del Plan
                # y para el Estudio de Tarifas, sin un segundo cálculo del @CI aquí.
                calculo = cma_tarifas(monto, o[0] if o else None, tasa, vida)
                fila['cma'] = {'ci': round(monto, 2), 'anualidad_ci': round(calculo['anualidad'], 2),
                               'coym': round(o[0], 2) if o else None,
                               'cma': round(calculo['cma'], 2) if calculo.get('cma') is not None else None,
                               'moneda': moneda,
                               'calculo': f'tarifas.cma: @CI = CI·r(1+r)^n/((1+r)^n−1) + COyM, r = {tasa:g}, '
                                          f'n = {vida} (art. 24.2)'}
                if o is None:
                    huecos.append({'elemento': f.elemento, 'causa': 'sin su COyM en la alternativa elegida: el CMA '
                                                                    'queda con su anualidad sola'})
        else:
            fila['cma'] = None
            huecos.append({'elemento': f.elemento, 'causa': 'sin costo de inversión en la alternativa elegida: no se '
                                                            'valoriza su CMA'})
        elementos.append(fila)
    primero, ultimo = int(periodo['desde'][:4]), int(periodo['hasta'][:4])
    bajas = [{'elemento': f.elemento, 'anio': f.anio, 'titular': f.titular, 'instalacion': f.instalacion}
             for f in programa.filas if f.accion == 'baja']
    # Un año del programa que cruza el corte (el del inicio y el del fin del período) entra: el programa va por año y
    # el período por meses; el que no lo cruza queda fuera.
    dentro = [b for b in bajas if primero <= b['anio'] <= ultimo]
    return {'periodo_tarifario': periodo, 'elementos': elementos, 'bajas_del_periodo': dentro,
            'bajas_fuera_del_periodo': [b for b in bajas if b not in dentro], 'huecos': huecos,
            'reglas': [*periodo['reglas'], 'pit.tasa_actualizacion', 'pit.vida_util_anios']}


def validar_causales(razones: Mapping[str, Any], registro: RegistroNormativo) -> tuple[dict[str, str], dict[str, str]]:
    """Num. 5.8.1 y 5.8.3.b: la razón de cada cambio tiene que ser una de las del num. VII del literal d) del art. 139
    del RLCE (``pit.modificacion.causales``): ``{elemento: {'causal': ..., 'sustento': ...}}``. «Otras razones» solo
    con su justificación. Devuelve (elemento → texto de la razón, elemento → causal). Una razón en texto libre ya no
    basta: no dice a qué causal se ciñe."""
    causales = [str(c) for c in _valor(registro, 'pit.modificacion.causales')]
    textos, por_elemento, malas = {}, {}, []
    for elemento, r in razones.items():
        if not isinstance(r, Mapping):
            malas.append(f'{elemento}: la razón tiene que declarar su «causal» (una de {causales}) y su «sustento»')
            continue
        causal, sustento = str(r.get('causal') or ''), str(r.get('sustento') or '').strip()
        if causal not in causales:
            malas.append(f'{elemento}: «{causal}» no es una causal del num. VII del lit. d) del art. 139 del RLCE '
                         f'({causales})')
        elif not sustento:
            malas.append(f'{elemento}: la causal «{causal}» va con su sustento')
        else:
            textos[str(elemento)] = f'{causal}: {sustento}'
            por_elemento[str(elemento)] = causal
    if malas:
        raise PitError('razones de la modificación fuera del num. 5.8.1: ' + '; '.join(malas))
    return textos, por_elemento


def separar_postergaciones(vigente: Programa, nuevo: Programa, en_curso: Mapping[str, Mapping[str, Any]],
                           registro: RegistroNormativo) -> tuple[Programa, Programa, list[dict[str, Any]]]:
    """Num. 5.8.2 (texto de la RCD 018-2018-OS/CD): la postergación de una obra en curso (con contrato de obra vigente
    o suministros en almacén u obra) no es modificación del Plan; va a la División de Supervisión, una vez por período
    salvo fuerza mayor. Se quitan de los dos programas las filas de esas obras cuyo único cambio es un año posterior, y
    se devuelven aparte. ``en_curso``: elemento → ``{hito, postergaciones_previas, fuerza_mayor}``."""
    if not en_curso:
        return vigente, nuevo, []  # justificado: sin obras en curso declaradas no hay nada que separar
    regla = _valor(registro, 'pit.modificacion.obras_en_curso')
    hitos = [str(h) for h in regla['hitos']]
    tope = int(regla['oportunidades_por_periodo'])
    antes = {(f.elemento, f.accion): f for f in vigente.filas}
    quitar: set[tuple[str, str]] = set()
    salida = []
    for f in nuevo.filas:
        datos = en_curso.get(f.elemento)
        a = antes.get((f.elemento, f.accion))
        if datos is None or a is None or f.anio <= a.anio:
            continue
        if {**f.__dict__, 'anio': a.anio} != a.__dict__:
            continue  # justificado: cambia algo más que el año; es una modificación y necesita su causal
        hito = str(datos.get('hito') or '')
        if hito not in hitos:
            raise PitError(f'{f.elemento}: para ser obra en curso necesita uno de los hitos {hitos} (num. 5.8.2), no '
                           f'{hito!r}')
        previas = int(datos.get('postergaciones_previas') or 0)
        fila = {'elemento': f.elemento, 'accion': f.accion, 'anio_vigente': a.anio, 'anio_nuevo': f.anio,
                'hito': hito, 'via': regla['via'], 'regla': 'pit.modificacion.obras_en_curso'}
        if previas >= tope and not datos.get('fuerza_mayor'):
            fila['aviso'] = (f'ya tuvo {cuenta(previas, "postergación", "postergaciones")} en el período: solo con {regla["excepcion"]} '
                             '(num. 5.8.2)')
        salida.append(fila)
        quitar.add((f.elemento, f.accion))

    def sin(p: Programa) -> Programa:
        return Programa(p.area, [x for x in p.filas if (x.elemento, x.accion) not in quitar])

    return sin(vigente), sin(nuevo), salida


def filas_reprogramadas(cambios: Iterable[Mapping[str, Any]]) -> list[FilaPrograma]:
    """Las filas del programa nuevo que la modificación agrega o cambia (num. 5.8.3.f)."""
    return [FilaPrograma(**c['despues']) for c in cambios if c.get('despues')]

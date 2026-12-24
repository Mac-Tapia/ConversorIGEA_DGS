"""La estructura de un ``.pfd`` del PIT y su regla de demanda frente al F-121, para reproducirla (107:RF-177 a RF-182).

Orden del usuario del 2026-12-09: el módulo PIT analiza el ``.pfd`` de referencia (el vigente que carga el operador o
uno ya cargado), lo compara con el F-100 vigente y construye sobre el ``.pfd`` del periodo que declare el operador la
misma organización. El modelo de una fijación real lo mostró: el diagnóstico por año en una carpeta, las alternativas
por sistema en otra, la valorización con el horizonte largo (años 2039, 2044…) en otra; un escenario por caso con su
mismo nombre y la fecha de estudio en el año de su nombre; las variaciones en carpetas por plan («… PI 2013-2017»), y en
ellas muchas etapas en un año distinto del aprobado (la reprogramación). Y el F-121 de cada año en las cargas de las
redes del área en las carpetas de diagnóstico y alternativas, no en las de valorización: unas barras en una carga, otras
repartidas en varias, otras con otro valor. Nada de eso se supone: se lee del diagnóstico.

Todo parte del diagnóstico de ``tools/pfd_diagnostico.py`` (esquema ``csg-pfd-diagnostico-v1``, 004:RF-85 a RF-97): sus
rutas son los nombres completos de DIgSILENT (``…\\Study Cases.IntPrjfolder\\<carpeta>\\<caso>.IntCase``). Ninguna red,
carpeta ni barra va escrita aquí: las redes del área se deducen de dónde caen las barras del F-121, o las da el operador.

- :func:`estructura`: casos y escenarios por carpeta y año, y variaciones por carpeta de plan con la reprogramación;
- :func:`barras_f121`: el F-121 por barra y año, del formato leído con ``reproduccion.leer_formato_publicado``;
- :func:`comparar_f121`: para cada caso y año, cada barra del F-121 en su grupo (en una carga, repartida, con otro
  valor, fuera del área o sin carga);
- :func:`regla_de_construccion`: qué carpetas de casos llevan la demanda y qué cargas lleva cada barra;
- :func:`plan_de_reproduccion`: lo que ``tools/pit_pf.py`` construye sobre el ``.pfd`` del periodo declarado;
- :func:`comparar_estructuras`: el resultado frente al de referencia (misma estructura, sí o no, y las diferencias).
"""
from __future__ import annotations

import itertools
import re
import statistics
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from datetime import datetime, timezone
from typing import Any

from ...dominio.pit import PitError

__all__ = ['ESQUEMA_DIAGNOSTICO', 'GRUPOS', 'KV_TRANSMISION', 'TOLERANCIA_MW', 'barras_f121', 'carpeta_de_obra',
           'comparar_detalle', 'comparar_estructuras', 'comparar_f121', 'variaciones_del_plan',
           'estructura', 'plan_de_reproduccion', 'regla_de_construccion',
           'regla_de_la_base',
           'tensiones_por_codigo']

ESQUEMA_DIAGNOSTICO = 'csg-pfd-diagnostico-v1'
#: El modelo guarda la P del F-121 redondeada a dos decimales: ±0,005 MW, más el error de la coma flotante del ``.pfd``.
TOLERANCIA_MW = 0.0051
#: Los grupos de 107:RF-179, en el orden en que se prueban.
GRUPOS = ('carga', 'reparto', 'otro_valor', 'fuera', 'sin_carga')
#: Una carpeta de casos «lleva el F-121» si la mediana de sus casos tiene al menos esta parte de las barras en una carga
#: o en un reparto. En la fijación real, diagnóstico y alternativas daban 26 a 28 de 45 (más del 55 %) y valorización
#: e ITC 0 a 6: el corte en un tercio separa las dos familias sin rozar ninguna.
PARTE_CON_F121 = 1 / 3
#: Cargas de un reparto: más de tres no se ha visto y la combinatoria crece sin explicar nada.
MAX_REPARTO = 3
#: Candidatas por nombre que se combinan en un reparto (C(12,3) = 220 sumas por barra y caso).
MAX_CANDIDATAS = 12
_CLASES = re.compile(r'\.(IntFolder|IntPrjfolder|IntPrj|IntCase|IntScenario|IntScheme|IntSstage|ElmNet|ElmSite|'
                     r'ElmLod|ElmTerm|ElmSubstat|IntUser)$')
_ANIO = re.compile(r'^(\d{4})(?!\d)')
_PERIODO = re.compile(r'((?:19|20)\d\d)\s*-\s*((?:19|20)\d\d)')
#: «Variaciones PIT 25-29»: en la fijación real, las obras del plan que se fija nombran su periodo con dos cifras.
#: Solo en una carpeta que se dice del plan (PI, PIT, PG, PT), para no leer «A_01-02» como un periodo.
_PERIODO_CORTO = re.compile(r'\bP[IGT]T?\b.*?(?<!\d)(\d\d)\s*-\s*(\d\d)(?!\d)', re.I)


def _periodo_de(texto: str) -> tuple[int, int] | None:
    """El periodo que nombra una carpeta de plan, con cuatro cifras («PI 2021-2025») o con dos («PIT 25-29»)."""
    m = _PERIODO.search(str(texto or ''))
    if m:
        return int(m.group(1)), int(m.group(2))
    m = _PERIODO_CORTO.search(str(texto or ''))
    if m and 0 < int(m.group(2)) - int(m.group(1)) <= 10:
        # «PIT 21-25» trae solo las dos últimas cifras: el siglo es el de hoy (107:RF-11, sin años escritos).
        siglo = datetime.now(timezone.utc).year // 100 * 100
        return siglo + int(m.group(1)), siglo + int(m.group(2))
    return None


# --------------------------------------------------------------------------------------------- rutas del diagnóstico
def _partes(ruta: str | None) -> list[str]:
    return [p for p in str(ruta or '').split('\\') if p]


def _sin_clase(parte: str) -> str:
    return _CLASES.sub('', parte)


def _bajo(ruta: str | None, raiz: str) -> list[str]:
    """Las partes de ``ruta`` bajo la carpeta del proyecto ``raiz`` (``Study Cases``, ``Operation Scenarios``,
    ``Variations``), sin la clase de DIgSILENT. Una ruta sin esa carpeta se toma desde el principio."""
    partes = _partes(ruta)
    for i, p in enumerate(partes):
        if _sin_clase(p) == raiz:
            return [_sin_clase(x) for x in partes[i + 1:]]
    return [_sin_clase(x) for x in partes]


def _carpeta(partes: Sequence[str]) -> str:
    return '\\'.join(partes[:-1]) if len(partes) > 1 else ''


def _anio(nombre: Any) -> int | None:
    m = _ANIO.match(str(nombre or '').strip())
    return int(m.group(1)) if m else None


def _red(ruta: str | None) -> str | None:
    return next((_sin_clase(p) for p in _partes(ruta) if p.endswith('.ElmNet')), None)


def _sitio(ruta: str | None) -> str | None:
    """La instalación de una carga: su ``ElmSite``/``ElmSubstat`` o, si cuelga directo de la red, ``None``."""
    partes = _partes(ruta)
    return next((_sin_clase(p) for p in reversed(partes[:-1]) if p.endswith(('.ElmSite', '.ElmSubstat'))), None)


def _proyecto(diagnostico: Mapping[str, Any]) -> Mapping[str, Any]:
    esquema = diagnostico.get('esquema')
    if esquema not in (None, ESQUEMA_DIAGNOSTICO):
        raise PitError(f'el diagnóstico es {esquema!r}; se espera {ESQUEMA_DIAGNOSTICO!r} (tools/pfd_diagnostico.py)')
    proyectos = diagnostico.get('proyectos') or ([diagnostico] if 'casos' in diagnostico else [])
    if not proyectos:
        raise PitError('el diagnóstico no trae ningún proyecto leído: no hay estructura que analizar')
    return proyectos[0]


# ------------------------------------------------------------------------------------------------ 107:RF-177
def _anio_aprobado(variacion: Mapping[str, Any], carpeta: Sequence[str]) -> int | None:
    """El año en que el plan aprobó la obra: el que encabeza su nombre o el de su subcarpeta de año. ``None`` si el
    modelo no lo dice (una carpeta solo con el periodo no fija el año de cada obra)."""
    return _anio(variacion.get('variacion')) or next(
        (int(p) for p in reversed(carpeta) if re.fullmatch(r'(19|20)\d\d', p)), None)


def estructura(diagnostico: Mapping[str, Any]) -> dict[str, Any]:
    """107:RF-177: la organización de un ``.pfd`` leída de su diagnóstico.

    - ``casos``: cada caso con su ``carpeta``, ``anio`` (el de su nombre), ``anio_estudio`` (el de su fecha), su
      escenario y la carpeta de este, y cuántas variaciones y cargas tiene activas;
    - ``carpetas_casos``: por carpeta, los casos, los años, cuántos tienen el escenario de su mismo nombre y cuántos la
      fecha de estudio en el año de su nombre;
    - ``carpetas_escenarios`` y ``escenarios_sin_caso``;
    - ``variaciones``: cada una con su ``carpeta_plan`` (la carpeta sin la subcarpeta del año), el ``periodo_plan`` que
      nombra la carpeta, el ``anio_aprobado`` y sus etapas con su año; ``reprogramada`` si alguna etapa no cae en el año
      aprobado, ``fuera_del_periodo`` si cae fuera del periodo del plan;
    - ``carpetas_plan``: por carpeta de plan, las variaciones, los años de las etapas y las reprogramadas.
    """
    p = _proyecto(diagnostico)
    casos = []
    for c in p.get('casos') or ():
        partes = _bajo(c.get('ruta'), 'Study Cases')
        fecha = str(c.get('fecha_estudio') or '')
        casos.append({
            'caso': c.get('caso'), 'carpeta': _carpeta(partes), 'anio': _anio(c.get('caso')),
            'anio_estudio': int(fecha[:4]) if fecha[:4].isdigit() else None, 'hora_estudio': c.get('hora_estudio'),
            'escenario': c.get('escenario'),
            'carpeta_escenario': _carpeta(_bajo(c.get('escenario_ruta'), 'Operation Scenarios'))
            if c.get('escenario_ruta') else None,
            'variaciones_activas': len(c.get('variaciones_activas') or ()), 'cargas': len(c.get('cargas') or ())})
    por_carpeta: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for c in casos:
        por_carpeta[c['carpeta']].append(c)
    carpetas_casos = [{
        'carpeta': k, 'casos': len(v), 'anios': sorted({c['anio'] for c in v if c['anio']}),
        'escenario_igual': sum(1 for c in v if c['escenario'] and c['escenario'] == c['caso']),
        'fecha_en_su_anio': sum(1 for c in v if c['anio'] and c['anio'] == c['anio_estudio'])}
        for k, v in sorted(por_carpeta.items())]
    escenarios = p.get('escenarios') or ()
    carpetas_escenarios = Counter(_carpeta(_bajo(e.get('ruta'), 'Operation Scenarios')) for e in escenarios)
    variaciones = []
    for v in p.get('variaciones') or ():
        partes = _bajo(v.get('ruta'), 'Variations')
        carpeta = partes[:-1]
        plan = carpeta[:-1] if carpeta and re.fullmatch(r'(19|20)\d\d', carpeta[-1]) else carpeta
        periodo = next((p for p in map(_periodo_de, reversed(plan)) if p), None)
        aprobado = _anio_aprobado(v, carpeta)
        etapas = [{'etapa': e.get('etapa'), 'anio': e.get('anio'), 'instante': e.get('instante'),
                   'excluida': bool(e.get('excluida'))} for e in v.get('etapas') or ()]
        anios = [e['anio'] for e in etapas if e['anio']]
        variaciones.append({
            'variacion': v.get('variacion'), 'carpeta': '\\'.join(carpeta), 'carpeta_plan': '\\'.join(plan),
            'periodo_plan':
            f'{periodo[0]}-{periodo[1]}' if periodo else None, 'anio_aprobado': aprobado, 'etapas': etapas,
            'reprogramada': bool(aprobado and any(a != aprobado for a in anios)),
            'fuera_del_periodo': bool(periodo and any(not periodo[0] <= a <= periodo[1] for a in anios))})
    por_plan: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for v in variaciones:
        por_plan[v['carpeta_plan']].append(v)
    carpetas_plan = []
    for k, vs in sorted(por_plan.items()):
        anios = sorted({e['anio'] for v in vs for e in v['etapas'] if e['anio']})
        carpetas_plan.append({'carpeta': k, 'variaciones': len(vs), 'anios_etapa': anios,
                              'periodo_plan': next((v['periodo_plan'] for v in vs if v['periodo_plan']), None),
                              'reprogramadas': sum(v['reprogramada'] for v in vs),
                              'fuera_del_periodo': sum(v['fuera_del_periodo'] for v in vs)})
    return {'proyecto': p.get('proyecto'), 'sha256': diagnostico.get('sha256'), 'fichero': diagnostico.get('fichero'),
            'redes': [r.get('red') for r in (p.get('red') or {}).get('redes') or ()],
            'recuento': {'casos': len(casos), 'escenarios': len(escenarios), 'variaciones': len(variaciones)},
            'casos': casos, 'carpetas_casos': carpetas_casos,
            'carpetas_escenarios': [{'carpeta': k, 'escenarios': n} for k, n in sorted(carpetas_escenarios.items())],
            'escenarios_sin_caso': sum(1 for e in escenarios if not e.get('casos')),
            'variaciones': variaciones, 'carpetas_plan': carpetas_plan}


# ------------------------------------------------------------------------------------------------ 107:RF-178
def barras_f121(formato: Mapping[str, Any]) -> list[dict[str, Any]]:
    """El F-121 por barra: ``{barra, set, sistema, kv, p: {año: MW}}`` desde ``reproduccion.leer_formato_publicado``
    (forma ``por_barra``). Un año sin valor no entra: no es demanda cero."""
    if formato.get('forma') != 'por_barra':
        raise PitError(f'el {formato.get("codigo", "formato")} no es por barra: no se compara con las cargas')
    anios = list(formato.get('anios') or ())
    out = []
    for f in formato.get('filas') or ():
        serie = {a: float(v) for a, v in zip(anios, f.get('serie') or ()) if isinstance(v, (int, float))}
        out.append({'barra': str(f['barra']), 'set': f.get('set'), 'sistema': f.get('sistema'),
                    'kv': f.get('tension_kv'), 'p': serie})
    return out


def _clave_nombre(barra: str) -> str:
    """Lo que una barra del F-121 comparte con el nombre de sus cargas: sus letras iniciales sin la tensión ni la
    letra de la sección («ICANT010A» → «icant»)."""
    return re.sub(r'[^a-z]', '', re.sub(r'\d+[A-Za-z]?$', '', barra).lower())[:5]


def _cargas_del_caso(caso: Mapping[str, Any]) -> list[dict[str, Any]]:
    out = []
    for x in caso.get('cargas') or ():
        if x.get('fuera_de_servicio') or x.get('p_mw') is None:
            continue
        p = float(x['p_mw'])
        out.append({'carga': str(x.get('carga')), 'p_mw': p, 'p_escalada': p * float(x.get('escala') or 1.0),
                    'red': _red(x.get('ruta')), 'sitio': _sitio(x.get('ruta')),
                    'barra_modelo': x.get('barra'), 'kv': x.get('kv')})
    return out


def _iguala(valor: float, carga: Mapping[str, Any], tol: float) -> bool:
    return abs(carga['p_mw'] - valor) < tol or abs(carga['p_escalada'] - valor) < tol


def _redes_del_area(proyecto: Mapping[str, Any], barras: Sequence[Mapping[str, Any]], tol: float) -> list[str]:
    """Las redes donde caen las barras del F-121 con su P exacta, por densidad: coincidencias por carga y caso de cada
    red; entran las que tienen al menos una quinta parte de la densidad de la más densa. Contar coincidencias sin más
    no basta: en la fijación real la red troncal del país, con cientos de cargas, sumaba 664 coincidencias por azar (una
    P a dos decimales se repite) frente a 2 229 de la red del área con 47 cargas. Así no se escribe el nombre de ninguna
    red: lo dice el propio modelo, y el operador puede darlas."""
    cuenta: Counter[str] = Counter()
    cargas_por_red: Counter[str] = Counter()
    for c in proyecto.get('casos') or ():
        a = _anio(c.get('caso'))
        cargas = _cargas_del_caso(c)
        if a not in {x for b in barras for x in b['p']}:
            continue
        for x in cargas:
            if x['red']:
                cargas_por_red[x['red']] += 1
        for b in barras:
            v = b['p'].get(a)
            if not v or v <= 0:
                continue
            for x in cargas:
                if x['red'] and _iguala(v, x, tol):
                    cuenta[x['red']] += 1
    densidad = {r: n / cargas_por_red[r] for r, n in cuenta.items() if cargas_por_red[r]}
    if not densidad:
        return []
    tope = max(densidad.values())
    return sorted(r for r, d in densidad.items() if d >= tope / 5)


def _de_carga(x: Mapping[str, Any]) -> dict[str, Any]:
    """Lo que la comparación guarda de cada carga casada: su nombre y P, y su barra del modelo con su tensión cuando el
    diagnóstico la trae (107:RF-235)."""
    salida = {'carga': x['carga'], 'p_mw': x['p_mw']}
    if x.get('barra_modelo'):
        salida['barra_modelo'] = x['barra_modelo']
    if x.get('kv') is not None:
        salida['kv'] = x['kv']
    return salida


def _clasificar(barra: Mapping[str, Any], valor: float, area: list[dict], fuera: list[dict], usadas: set[str],
                tol: float) -> dict[str, Any]:
    base = {'barra': barra['barra'], 'set': barra.get('set'), 'kv': barra.get('kv'), 'p_f121': round(valor, 6)}
    exactas = [x for x in area if _iguala(valor, x, tol)]
    libre = next((x for x in exactas if x['carga'] not in usadas), None) or (exactas[0] if exactas else None)
    if libre is not None:
        usadas.add(libre['carga'])
        return {**base, 'grupo': 'carga', 'cargas': [_de_carga(libre)],
                'total': libre['p_mw'], 'red': libre['red']}
    clave = _clave_nombre(barra['barra'])
    candidatas = [x for x in area if x['carga'] not in usadas and clave and
                  (clave in x['carga'].lower() or clave in str(x['sitio'] or '').lower())][:MAX_CANDIDATAS]
    for k in range(2, MAX_REPARTO + 1):
        for grupo in itertools.combinations(candidatas, k):
            total = sum(x['p_mw'] for x in grupo)
            if abs(total - valor) < tol * k:
                usadas.update(x['carga'] for x in grupo)
                return {**base, 'grupo': 'reparto', 'total': round(total, 6), 'red': grupo[0]['red'],
                        'cargas': [_de_carga(x) for x in grupo]}
    if candidatas:
        total = sum(x['p_mw'] for x in candidatas)
        return {**base, 'grupo': 'otro_valor', 'total': round(total, 6), 'diferencia': round(total - valor, 6),
                'red': candidatas[0]['red'], 'cargas': [{'carga': x['carga'], 'p_mw': x['p_mw']} for x in candidatas]}
    # Fuera del área solo si la carga de otra red además se llama como la barra: una P a dos decimales se repite por
    # azar entre cientos de cargas de la red troncal (en la fijación real, «ICANT023A» igualaba una carga de otra zona
    # del país). Las coincidencias sin el nombre se dicen, pero no clasifican.
    corta = _clave_nombre(barra['barra'])[:3]
    otras = [x for x in fuera if _iguala(valor, x, tol)]
    otra = next((x for x in otras if corta and (corta in x['carga'].lower() or corta in str(x['sitio'] or '').lower())),
                None)
    if otra is not None:
        return {**base, 'grupo': 'fuera', 'red': otra['red'], 'total': otra['p_mw'],
                'cargas': [{'carga': otra['carga'], 'p_mw': otra['p_mw']}]}
    return {**base, 'grupo': 'sin_carga', 'cargas': [], 'total': None, 'red': None,
            'por_azar': [{'carga': x['carga'], 'red': x['red']} for x in otras[:3]]}


def comparar_f121(diagnostico: Mapping[str, Any], barras: Sequence[Mapping[str, Any]], *,
                  redes_area: Iterable[str] | None = None, tolerancia: float = TOLERANCIA_MW) -> dict[str, Any]:
    """107:RF-178, RF-179: para cada caso cuyo año trae el F-121, cada barra con demanda en ese año en un grupo:

    - ``carga``: una carga de las redes del área con su P (±``tolerancia``, el redondeo a dos decimales);
    - ``reparto``: dos o tres cargas de la barra (por su nombre o el de su instalación) que suman su P, con el total;
    - ``otro_valor``: la barra tiene cargas en el modelo pero con otra P (la suma y la diferencia);
    - ``fuera``: su P está en una carga de otra red (fuera del área), con la red;
    - ``sin_carga``: nada en el modelo la lleva.

    ``redes_area`` las da el operador o se deducen de las coincidencias (:func:`_redes_del_area`)."""
    p = _proyecto(diagnostico)
    if not barras:
        raise PitError('el F-121 no trae barras: no hay demanda que comparar con el modelo')
    area_redes = sorted(set(redes_area)) if redes_area else _redes_del_area(p, barras, tolerancia)
    anios_f121 = sorted({a for b in barras for a in b['p']})
    casos = []
    for c in p.get('casos') or ():
        a = _anio(c.get('caso'))
        if a not in anios_f121 or not c.get('cargas'):
            continue
        cargas = _cargas_del_caso(c)
        area = [x for x in cargas if x['red'] in area_redes]
        fuera = [x for x in cargas if x['red'] not in area_redes]
        usadas: set[str] = set()
        filas = []
        # Primero las coincidencias exactas de todas las barras: una barra con reparto no debe llevarse la carga que es
        # de otra barra con su P exacta.
        pendientes = []
        for b in barras:
            v = b['p'].get(a)
            if not v or v <= 0:
                continue
            exactas = [x for x in area if x['carga'] not in usadas and _iguala(v, x, tolerancia)]
            if exactas:
                filas.append(_clasificar(b, v, area, fuera, usadas, tolerancia))
            else:
                pendientes.append((b, v))
        filas += [_clasificar(b, v, area, fuera, usadas, tolerancia) for b, v in pendientes]
        filas.sort(key=lambda f: f['barra'])
        partes = Counter(f['grupo'] for f in filas)
        casos.append({'caso': c.get('caso'), 'carpeta': _carpeta(_bajo(c.get('ruta'), 'Study Cases')), 'anio': a,
                      'barras': filas, 'resumen': {g: partes.get(g, 0) for g in GRUPOS},
                      'con_demanda': len(filas), 'cargas_area': len(area)})
    return {'redes_area': area_redes, 'redes_deducidas': not redes_area, 'tolerancia_mw': tolerancia,
            'anios_f121': anios_f121, 'barras_f121': len(barras), 'casos': casos}


def tensiones_por_codigo(comparacion: Mapping[str, Any]) -> dict[str, Any]:
    """107:RF-235: la tensión de cada código de barra del F-121 en el modelo del PIT, por la carga con que se casa.

    Por qué. Los códigos de las hojas por barra (F-102, F-120, F-121) son los de las simulaciones de Osinergmin y no
    nombran ninguna barra del ``.pfd``: en el modelo de la modificación 2025 de un área real las barras se llaman «1» o
    «12(1)» dentro de su subestación, y el código «VILLA023» es la carga «empresaI_023». El F-121 casa cada código con
    su carga por su P (:func:`comparar_f121`); la tensión es la de la barra del modelo de esa carga, no la que sugiere
    el código. Solo cuentan los grupos ``carga`` y ``reparto`` (la P exacta); ``otro_valor`` casa por el nombre y puede
    ser la carga de otra tensión de la misma SET.

    Devuelve ``{'codigos': {código: {kv, barras, cargas}}, 'sin_tension': {código: motivo}}``: un código cuyas cargas
    caen en barras de tensiones distintas, o cuyo diagnóstico no trae la barra de la carga, queda sin tensión con su
    motivo."""
    kvs: dict[str, set[float]] = defaultdict(set)
    barras_modelo: dict[str, set[str]] = defaultdict(set)
    cargas: dict[str, set[str]] = defaultdict(set)
    sin_barra: set[str] = set()
    for caso in comparacion.get('casos') or ():
        for fila in caso.get('barras') or ():
            if fila.get('grupo') not in ('carga', 'reparto'):
                continue
            codigo = str(fila['barra'])
            for x in fila.get('cargas') or ():
                cargas[codigo].add(str(x.get('carga')))
                if x.get('kv') is None:
                    sin_barra.add(codigo)
                    continue
                kvs[codigo].add(round(float(x['kv']), 3))
                if x.get('barra_modelo'):
                    barras_modelo[codigo].add(str(x['barra_modelo']))
    codigos: dict[str, dict[str, Any]] = {}
    sin_tension: dict[str, str] = {}
    for codigo in sorted(cargas):
        if len(kvs[codigo]) == 1:
            codigos[codigo] = {'kv': next(iter(kvs[codigo])), 'barras': sorted(barras_modelo[codigo]),
                               'cargas': sorted(cargas[codigo])}
        elif len(kvs[codigo]) > 1:
            sin_tension[codigo] = (f'sus cargas del modelo están en barras de distinta tensión '
                                   f'({", ".join(f"{k:g}" for k in sorted(kvs[codigo]))} kV)')
        elif codigo in sin_barra:
            sin_tension[codigo] = 'el diagnóstico del .pfd no trae la barra de su carga: repítalo con esta versión'
    return {'codigos': codigos, 'sin_tension': sin_tension}


# ------------------------------------------------------------------------------------------------ 107:RF-180
#: Desde esta tensión una barra del F-121 sin carga en el modelo es de transmisión: un cliente libre conectado en alta
#: tensión o un nodo cuya demanda el modelo lleva en otra red. En la fijación real, las barras de 220 y 60 kV sin carga
#: (DESIE220, INDEP220, MARCO220, POROMA220, INDEP060) eran todas de ese tipo.
KV_TRANSMISION = 60.0


def _kv_del_nombre(carga: str) -> int | None:
    """La tensión que lleva el nombre de una carga al final («lod Tacam023» → 23, «lod tmora10a» → 10)."""
    m = re.search(r'(\d{2,3})[a-z]?$', str(carga or '').strip().lower())
    return int(m.group(1)) if m else None


def _motivo(grupo: str, filas: Sequence[Mapping[str, Any]]) -> str:
    """107:RF-188: por qué una barra del F-121 está en su grupo, como lo lee el ingeniero: una carga, la carga partida
    en dos o más, la carga de otra tensión de la misma SET, la de otra red, o una barra de transmisión (cliente libre)."""
    f = filas[0]
    try:
        kv = float(f.get('kv')) if f.get('kv') not in (None, '') else None
    except (TypeError, ValueError):
        kv = None
    if grupo == 'carga':
        return 'una carga con su P'
    if grupo == 'reparto':
        return f'carga partida en {len(f.get("cargas") or ())}'
    if grupo == 'otro_valor':
        otras = sorted({x['carga'] for x in f.get('cargas') or ()
                        if kv and _kv_del_nombre(x['carga']) not in (None, round(kv))})
        if otras:
            return f'carga de otra tensión de la misma SET ({", ".join(otras)})'
        return 'carga con otro valor (otra fuente de demanda o un modelado distinto)'
    if grupo == 'fuera':
        return f'carga en otra red ({f.get("red")})'
    if kv is not None and kv >= KV_TRANSMISION:
        return f'barra de {kv:g} kV: cliente libre o nodo de transmisión, sin carga de distribución en el modelo'
    return 'sin carga en el modelo (SET nueva o carga con otro nombre)'


def regla_de_construccion(comparacion: Mapping[str, Any], *, parte: float = PARTE_CON_F121) -> dict[str, Any]:
    """107:RF-180: lo que deja la comparación como regla para construir otro ``.pfd`` igual.

    - ``carpetas_con_f121``: las carpetas de casos cuya mediana tiene al menos ``parte`` de las barras en una carga o en
      un reparto; las demás van a ``carpetas_sin_f121`` (su demanda es de otra fuente y no se toca);
    - ``barras``: por barra, el grupo más frecuente en esas carpetas y sus cargas, con la parte de cada una en un
      reparto (su P entre el total, en promedio): así un año nuevo reparte su F-121 igual; ``estable`` si el grupo fue el
      mismo en todos los casos;
    - ``huecos``: las barras que no se pueden reproducir (otro valor, fuera, sin carga), cada una con su causa."""
    por_carpeta: dict[str, list[float]] = defaultdict(list)
    for c in comparacion.get('casos') or ():
        n = c['con_demanda'] or 1
        por_carpeta[c['carpeta']].append((c['resumen']['carga'] + c['resumen']['reparto']) / n)
    con = sorted(k for k, v in por_carpeta.items() if statistics.median(v) >= parte)
    sin = sorted(k for k in por_carpeta if k not in con)
    vistos: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for c in comparacion.get('casos') or ():
        if c['carpeta'] in con:
            for f in c['barras']:
                vistos[f['barra']].append(f)
    barras, huecos = {}, []
    for barra, filas in sorted(vistos.items()):
        grupo, _ = Counter(f['grupo'] for f in filas).most_common(1)[0]
        de_grupo = [f for f in filas if f['grupo'] == grupo]
        partes_de: dict[str, list[float]] = defaultdict(list)
        for f in de_grupo:
            total = sum(x['p_mw'] for x in f['cargas']) or None
            for x in f['cargas']:
                partes_de[x['carga']].append(x['p_mw'] / total if total else 0.0)
        cargas = [{'carga': k, 'parte': round(sum(v) / len(v), 6)} for k, v in sorted(partes_de.items())
                  if len(v) >= len(de_grupo) / 2] if grupo in ('carga', 'reparto') else \
            [{'carga': k} for k in sorted(partes_de)]
        regla = {'grupo': grupo, 'estable': len({f['grupo'] for f in filas}) == 1, 'cargas': cargas,
                 'red': de_grupo[0].get('red'), 'casos': len(filas)}
        regla['motivo'] = _motivo(grupo, de_grupo)
        if not regla['estable']:
            # En la fijación real, NAZCA023 iba en una carga en unos años y partida en otros: las obras de las
            # alternativas trasladan carga a la SET nueva. Se dice en cuántos casos y con qué grupos.
            otros = Counter(f['grupo'] for f in filas if f['grupo'] != grupo)
            regla['motivo'] += (f'; en {sum(otros.values())} de {len(filas)} casos, otro grupo ('
                                + ', '.join(f'{g} {n}' for g, n in sorted(otros.items()))
                                + '): las obras trasladan carga entre barras')
        if grupo == 'otro_valor':
            dif = [f['diferencia'] for f in de_grupo if f.get('diferencia') is not None]
            regla['causa'] = (f'{regla["motivo"]}: sus cargas en el modelo no llevan la P del F-121 (diferencia media '
                              f'{sum(dif) / len(dif):+.3f} MW)')
        elif grupo == 'fuera':
            regla['causa'] = f'su P está en una carga de la red {regla["red"]!r}, fuera de las redes del área'
        elif grupo == 'sin_carga':
            regla['causa'] = f'{regla["motivo"]}: ninguna carga del modelo lleva su P ni su nombre'
        barras[barra] = regla
        if 'causa' in regla:
            huecos.append({'barra': barra, 'grupo': grupo, 'causa': regla['causa']})
    return {'carpetas_con_f121': con, 'carpetas_sin_f121': sin, 'parte_minima': parte,
            'redes_area': list(comparacion.get('redes_area') or ()), 'barras': barras, 'huecos': huecos}


def _tramos(ruta: Any) -> list[str]:
    """Los nombres de una ruta de DIgSILENT, sin sus clases y en minúsculas."""
    return [re.sub(r'\.(Elm|Int|Sta)\w+$', '', p.strip()).lower() for p in re.split(r'[\\/]', str(ruta or '')) if p.strip()]


def cargas_en_barras(diagnostico: Mapping[str, Any], origen: Mapping[str, str],
                     barras: Mapping[str, str]) -> dict[str, dict[str, float]]:
    """107:RF-242: las cargas del caso de origen conectadas a la barra del modelo de cada código del F-121 (``{código:
    barra}``), con su P como parte. El F-100 dice la barra, no la carga: elegirla por el nombre fue un error (usuario,
    2026-12-23). La barra se da por su nombre o por el final de su ruta («SET\\1»); sin carga, o si el nombre está en
    dos barras, es un error con su causa: no se elige otra."""
    caso = next((c for c in _proyecto(diagnostico).get('casos') or () if (
        _carpeta(_bajo(c.get('ruta'), 'Study Cases')), c.get('caso')) == (origen['carpeta'], origen['caso'])), None)
    if caso is None:
        raise PitError(f'el .pfd base no tiene el caso {origen["carpeta"]}\\{origen["caso"]}')
    cargas = _cargas_del_caso(caso)
    out: dict[str, dict[str, float]] = {}
    for codigo, barra in barras.items():
        final = _tramos(barra)
        suyas = [x for x in cargas if final and _tramos(x['barra_modelo'])[-len(final):] == final]
        if not suyas:
            raise PitError(f'pit.digsilent.barras_f121.{codigo}: ninguna carga en servicio del caso {origen["caso"]} '
                           f'está en la barra «{barra}»')
        if len({x['barra_modelo'] for x in suyas}) > 1:
            raise PitError(f'pit.digsilent.barras_f121.{codigo}: hay varias barras «{barra}»; dé su ruta: '
                           + ', '.join(sorted({str(x['barra_modelo']) for x in suyas})))
        con_p = any(x['p_mw'] for x in suyas)
        out[codigo] = {x['carga']: abs(x['p_mw']) if con_p else 1.0 for x in suyas}
    return out


def regla_de_la_base(comparacion: Mapping[str, Any], barras: Sequence[Mapping[str, Any]],
                     declaradas: Mapping[str, Sequence[str] | Mapping[str, float]] | None = None) -> dict[str, Any]:
    """107:RF-242: qué cargas del ``.pfd`` base lleva cada barra del F-121 vigente (``barras``).

    Los dos modelos nombran distinto la misma carga: el 23-12, de las cargas de la regla del vigente ninguna estaba en el
    del periodo anterior, y su demanda no se habría escrito. ``comparacion`` es la de la base con el F-100 de su propio
    periodo (:func:`comparar_f121`): basta que un caso identifique la carga de la barra por su P, porque qué carga es no
    depende del año. ``declaradas`` (barra → cargas) son las del perfil, para los códigos nuevos, y mandan. La barra sin
    ninguna, o cuya carga ya es de otra, queda en ``huecos`` con su causa: no se elige una por parecido."""
    vistas: dict[str, Counter] = defaultdict(Counter)
    partes: dict[tuple[str, tuple[str, ...]], list[list[float]]] = defaultdict(list)
    redes: dict[str, str | None] = {}
    for c in comparacion.get('casos') or ():
        for f in c['barras']:
            if f['grupo'] not in ('carga', 'reparto'):
                continue
            cargas = sorted(f['cargas'], key=lambda x: x['carga'])
            clave = tuple(x['carga'] for x in cargas)
            total = sum(x['p_mw'] for x in cargas) or None
            vistas[f['barra']][clave] += 1
            partes[(f['barra'], clave)].append([x['p_mw'] / total if total else 1 / len(cargas) for x in cargas])
            redes[f['barra']] = f.get('red')
    propuestas: dict[str, dict[str, Any]] = {}
    for b in barras:
        codigo = b['barra']
        if (declaradas or {}).get(codigo):
            suyas = declaradas[codigo]
            # Una lista reparte por igual; con ``{carga: parte}``, cada una la suya.
            pesos = ({str(k): float(v) for k, v in suyas.items()} if isinstance(suyas, Mapping)
                     else {str(x): 1.0 for x in suyas})
            total = sum(pesos.values())
            if total <= 0:
                raise PitError(f'pit.digsilent.cargas_f121.{codigo}: las partes tienen que sumar más de cero')
            propuestas[codigo] = {'grupo': 'carga' if len(pesos) == 1 else 'reparto', 'estable': True, 'casos': 0,
                                  'cargas': [{'carga': n, 'parte': round(v / total, 6)} for n, v in pesos.items()],
                                  'red': None, 'motivo': 'declarada en el perfil'}
        elif vistas.get(codigo):
            clave, n = vistas[codigo].most_common(1)[0]
            filas = partes[(codigo, clave)]
            propuestas[codigo] = {
                'grupo': 'carga' if len(clave) == 1 else 'reparto', 'estable': len(vistas[codigo]) == 1, 'casos': n,
                'cargas': [{'carga': k, 'parte': round(sum(f[i] for f in filas) / len(filas), 6)}
                           for i, k in enumerate(clave)],
                'red': redes.get(codigo), 'motivo': f'su P del F-100 anterior, en {n} casos de la base'}
    # Una carga es de una sola barra: gana la declarada y, si no, la que más casos identifican.
    duenia: dict[str, str] = {}
    huecos: list[dict[str, Any]] = []
    regla: dict[str, dict[str, Any]] = {}
    for codigo, r in sorted(propuestas.items(), key=lambda x: (x[1]['motivo'] != 'declarada en el perfil',
                                                               -x[1]['casos'], x[0])):
        otra = next((duenia[x['carga']] for x in r['cargas'] if x['carga'] in duenia), None)
        if otra is not None:
            huecos.append({'barra': codigo, 'grupo': 'fuera', 'causa': f'su carga en la base ya es la de {otra}'})
            continue
        duenia.update({x['carga']: codigo for x in r['cargas']})
        regla[codigo] = r
    huecos += [{'barra': b['barra'], 'grupo': 'sin_carga',
                'causa': 'el .pfd base no la identifica con su F-100 y el perfil no la declara'}
               for b in barras if b['barra'] not in propuestas]
    return {'redes_area': list(comparacion.get('redes_area') or ()), 'barras': dict(sorted(regla.items())),
            'huecos': sorted(huecos, key=lambda h: h['barra'])}


# ------------------------------------------------------------------------------------------------ 107:RF-181
def _instante(anio: int, hora: Any) -> int:
    """La fecha de estudio del caso: la del de referencia si cae en su año (la fijación las tiene todas en el año de su
    nombre) y, si no, el 1 de enero de su año."""
    if hora is not None:
        t = datetime.fromtimestamp(float(hora), tz=timezone.utc)
        if t.year == anio:
            return int(float(hora))
    return int(datetime(anio, 1, 1, tzinfo=timezone.utc).timestamp())


def plan_de_reproduccion(referencia: Mapping[str, Any], regla: Mapping[str, Any],
                         barras: Sequence[Mapping[str, Any]], *, obras: Sequence[Mapping[str, Any]] = (),
                         factor_potencia: float | None = None,
                         por_caso: Mapping[tuple[str, str], Sequence[Mapping[str, Any]]] | None = None
                         ) -> dict[str, Any]:
    """107:RF-181: lo que ``tools/pit_pf.py`` construye sobre el ``.pfd`` del periodo declarado para que quede como el
    de referencia (``referencia`` es :func:`estructura` de este).

    107:RF-187: ``por_caso`` (las barras de cada caso de :func:`comparar_f121`, por carpeta y caso) manda sobre la regla
    general en los casos que trae: en la fijación real la misma barra va en una carga en unos años y partida o con otra P
    en otros (las obras de las alternativas trasladan carga a una SET nueva), y la regla única de la barra cambiaba 62
    cargas de 3 684 al reconstruir el propio vigente.

    - ``casos``: cada caso del de referencia en su carpeta, con su nombre, su año, su escenario (en la carpeta de
      escenarios de referencia) y su fecha de estudio; en las carpetas de ``regla['carpetas_con_f121']``, las cargas con
      el F-121 de su año por la regla de cada barra (una carga o el reparto con sus partes) y la Q del factor de
      potencia si se da (si no, la Q se deja como está y se dice);
    - ``variaciones``: las obras con su carpeta de plan, su variación, su etapa y su fecha;
    - ``huecos``: lo que no se reproduce, con su causa (barras de la regla sin reproducir, años sin F-121)."""
    por_barra = {b['barra']: b for b in barras}
    huecos = [dict(h) for h in regla.get('huecos') or ()]
    sin_anio: set[int] = set()
    casos = []
    for c in referencia.get('casos') or ():
        anio = c.get('anio')
        if not anio:
            huecos.append({'caso': c['caso'], 'carpeta': c['carpeta'],
                           'causa': 'su nombre no empieza por un año: no se sabe qué demanda lleva'})
            continue
        fila = {'carpeta': c['carpeta'], 'caso': c['caso'], 'anio': anio, 'instante': _instante(anio, c['hora_estudio']),
                'escenario': c.get('escenario') or c['caso'],
                'carpeta_escenario': c.get('carpeta_escenario') if c.get('carpeta_escenario') is not None
                else c['carpeta'], 'cargas': []}
        propias = (por_caso or {}).get((c['carpeta'], c['caso']))
        if c['carpeta'] in (regla.get('carpetas_con_f121') or ()) and propias is not None:
            for f in propias:
                if f['grupo'] not in ('carga', 'reparto'):
                    continue
                valor = (por_barra.get(f['barra']) or {}).get('p', {}).get(anio)
                if valor is None:
                    sin_anio.add(anio)
                    continue
                total = sum(x['p_mw'] for x in f['cargas']) or None
                for x in f['cargas']:
                    p = valor * (x['p_mw'] / total if total else 1.0)
                    carga = {'carga': x['carga'], 'p_mw': round(p, 2), 'barra': f['barra']}
                    if factor_potencia:
                        carga['q_mvar'] = round(p * (1 / factor_potencia ** 2 - 1) ** 0.5, 2)
                    fila['cargas'].append(carga)
        elif c['carpeta'] in (regla.get('carpetas_con_f121') or ()):
            for barra, r in (regla.get('barras') or {}).items():
                if r['grupo'] not in ('carga', 'reparto'):
                    continue
                valor = (por_barra.get(barra) or {}).get('p', {}).get(anio)
                if valor is None:
                    sin_anio.add(anio)
                    continue
                for x in r['cargas']:
                    p = valor * float(x.get('parte') or 1.0)
                    carga = {'carga': x['carga'], 'p_mw': round(p, 2), 'barra': barra}
                    if factor_potencia:
                        carga['q_mvar'] = round(p * (1 / factor_potencia ** 2 - 1) ** 0.5, 2)
                    fila['cargas'].append(carga)
        casos.append(fila)
    for a in sorted(sin_anio):
        huecos.append({'anio': a, 'causa': f'el F-121 no trae {a} para todas las barras de la regla'})
    variaciones = [{'carpeta': o.get('carpeta') or '', 'variacion': o['variacion'], 'etapa': o['etapa'],
                    'instante': int(o['instante']), 'anio': o.get('anio'), 'obra': o.get('obra')}
                   for o in obras]
    return {'casos': casos, 'variaciones': variaciones, 'huecos': huecos,
            'q': 'del factor de potencia' if factor_potencia else 'la del modelo (sin factor de potencia)',
            'carpetas_con_f121': list(regla.get('carpetas_con_f121') or ())}


def variaciones_del_plan(referencia: Mapping[str, Any], periodo: str) -> list[dict[str, str]]:
    """107:RF-187: las variaciones de la :func:`estructura` cuya carpeta de plan es del ``periodo`` (las obras que el
    conversor quita de la copia para crearlas él)."""
    m = _PERIODO.search(str(periodo or ''))
    if not m:
        raise PitError(f'periodo {periodo!r}: se espera «aaaa-aaaa»')
    codigo = f'{m.group(1)}-{m.group(2)}'
    return [{'carpeta': v['carpeta'], 'variacion': v['variacion']} for v in referencia.get('variaciones') or ()
            if v.get('periodo_plan') == codigo]


def _activas_del_caso(caso: Mapping[str, Any], con_ruta: bool) -> set[str]:
    """Las variaciones activas de un caso, por su ruta bajo «Variations» si el diagnóstico la trae: la fijación real
    repite nombres entre «Alternativa 1» y «Alternativa 2» y por el nombre solo no se distinguen."""
    if con_ruta:
        return {'\\'.join(_bajo(r, 'Variations')) for r in caso.get('variaciones_rutas') or ()}
    return {str(v) for v in caso.get('variaciones_activas') or ()}


def _contenido_de(variacion: Mapping[str, Any]) -> Counter:
    """Lo que la variación da de alta, de baja o cambia, sumadas sus etapas: (tipo, clase, nombre) con su número."""
    return Counter((str(c.get('tipo')), str(c.get('clase')), str(c.get('nombre')))
                   for e in variacion.get('etapas') or () for c in e.get('cambios') or ())


def comparar_detalle(referencia: Mapping[str, Any], resultado: Mapping[str, Any], *, carpetas: Iterable[str],
                     redes_area: Iterable[str], tolerancia: float = TOLERANCIA_MW) -> dict[str, Any]:
    """107:RF-189: lo construido frente al original, de los dos diagnósticos: por caso (los de ``carpetas``), por
    escenario, por variación (carpeta, nombre, años de sus etapas y lo que cambia en la red), por las variaciones
    activas de cada caso y por carga de las ``redes_area`` (su P, ± ``tolerancia``). ``misma`` solo si no hay ninguna
    diferencia.

    El contenido y las activas entran desde el 2026-12-22: en la fijación real, 55 obras con 720 cambios se volvían a
    crear vacías, y 80 casos con 29 conjuntos de variaciones activas salían copiados de uno solo; por nombre, carpeta
    y año aquello era «misma estructura»."""
    pr, ps = _proyecto(referencia), _proyecto(resultado)
    carpetas, redes = set(carpetas), set(redes_area)
    diferencias: list[dict[str, Any]] = []

    def casos_de(p):
        return {(_carpeta(_bajo(c.get('ruta'), 'Study Cases')), c.get('caso')): c for c in p.get('casos') or ()
                if _carpeta(_bajo(c.get('ruta'), 'Study Cases')) in carpetas}

    cr, cs = casos_de(pr), casos_de(ps)
    for k in sorted(set(cr) - set(cs)):
        diferencias.append({'tipo': 'caso_que_falta', 'carpeta': k[0], 'caso': k[1]})
    for k in sorted(set(cs) - set(cr)):
        diferencias.append({'tipo': 'caso_de_mas', 'carpeta': k[0], 'caso': k[1]})
    cargas_iguales = cargas_comparadas = 0
    for k in sorted(set(cr) & set(cs)):
        if (cr[k].get('escenario') or None) != (cs[k].get('escenario') or None):
            diferencias.append({'tipo': 'escenario', 'carpeta': k[0], 'caso': k[1],
                                'original': cr[k].get('escenario'), 'construido': cs[k].get('escenario')})
        con_ruta = bool(cr[k].get('variaciones_rutas')) and 'variaciones_rutas' in cs[k]
        va, vb = _activas_del_caso(cr[k], con_ruta), _activas_del_caso(cs[k], con_ruta)
        if va != vb:
            diferencias.append({'tipo': 'variaciones_activas', 'carpeta': k[0], 'caso': k[1],
                                'original': sorted(va - vb), 'construido': sorted(vb - va),
                                'causa': f'{len(va - vb)} activas solo en el original y {len(vb - va)} solo en lo '
                                         'construido: el caso no estudia la misma red'})
        a = {x['carga']: x for x in _cargas_del_caso(cr[k]) if x['red'] in redes}
        b = {x['carga']: x for x in _cargas_del_caso(cs[k]) if x['red'] in redes}
        for n in sorted(a):
            cargas_comparadas += 1
            if n not in b:
                diferencias.append({'tipo': 'carga_que_falta', 'carpeta': k[0], 'caso': k[1], 'carga': n})
            elif abs(a[n]['p_mw'] - b[n]['p_mw']) >= tolerancia:
                diferencias.append({'tipo': 'carga_p', 'carpeta': k[0], 'caso': k[1], 'carga': n,
                                    'original': a[n]['p_mw'], 'construido': b[n]['p_mw'],
                                    'diferencia': round(b[n]['p_mw'] - a[n]['p_mw'], 6)})
            else:
                cargas_iguales += 1
    er = {e.get('escenario') for e in pr.get('escenarios') or ()}
    es = {e.get('escenario') for e in ps.get('escenarios') or ()}
    for n in sorted(x for x in er - es if x):
        diferencias.append({'tipo': 'escenario_que_falta', 'escenario': n})

    def variaciones_de(p):
        out = {}
        for v in p.get('variaciones') or ():
            partes = _bajo(v.get('ruta'), 'Variations')
            out[('\\'.join(partes[:-1]), v.get('variacion'))] = (
                sorted(e.get('anio') for e in v.get('etapas') or () if e.get('anio')), _contenido_de(v))
        return out

    vr, vs = variaciones_de(pr), variaciones_de(ps)
    for k in sorted(set(vr) - set(vs)):
        diferencias.append({'tipo': 'variacion_que_falta', 'carpeta': k[0], 'variacion': k[1]})
    for k in sorted(set(vs) - set(vr)):
        diferencias.append({'tipo': 'variacion_de_mas', 'carpeta': k[0], 'variacion': k[1]})
    for k in sorted(set(vr) & set(vs)):
        if vr[k][0] != vs[k][0]:
            diferencias.append({'tipo': 'etapas', 'carpeta': k[0], 'variacion': k[1], 'original': vr[k][0],
                                'construido': vs[k][0]})
        faltan, sobran = vr[k][1] - vs[k][1], vs[k][1] - vr[k][1]
        if faltan or sobran:
            diferencias.append({'tipo': 'contenido', 'carpeta': k[0], 'variacion': k[1],
                                'original': sum(vr[k][1].values()), 'construido': sum(vs[k][1].values()),
                                'causa': 'la variación se creó vacía' if not vs[k][1] else
                                         f'{sum(faltan.values())} cambios del original que faltan y '
                                         f'{sum(sobran.values())} de más'})
    cuenta = Counter(d['tipo'] for d in diferencias)
    return {'misma': not diferencias, 'diferencias': diferencias, 'por_tipo': dict(sorted(cuenta.items())),
            'casos': len(cr), 'variaciones': len(vr), 'cargas_comparadas': cargas_comparadas,
            'cargas_iguales': cargas_iguales}


def carpeta_de_obra(base: Mapping[str, Any], periodo: str, anio: int) -> str | None:
    """107:RF-186: la carpeta de una obra del plan nuevo con la convención del ``.pfd`` base (su :func:`estructura`).

    Un PIT anterior guarda sus obras por plan y luego por año (``Variations\\PIT 2017-2021\\2018\\<obra>``): la obra de
    ``anio`` del plan ``periodo`` va en la misma forma, con el periodo nuevo en el nombre de la carpeta del plan
    (``PIT 2025-2029\\2027``). Si la base no tiene ninguna carpeta de plan con periodo y año, ``None``: la obra queda
    en la carpeta que traiga."""
    m_nuevo = _PERIODO.search(str(periodo or ''))
    if not m_nuevo:
        raise PitError(f'periodo {periodo!r}: se espera «aaaa-aaaa»')
    for v in base.get('variaciones') or ():
        partes = [p for p in str(v.get('carpeta') or '').split('\\') if p]
        if len(partes) >= 2 and re.fullmatch(r'(19|20)\d\d', partes[-1]) and _PERIODO.search(partes[-2]):
            plan = _PERIODO.sub(f'{m_nuevo.group(1)}-{m_nuevo.group(2)}', partes[-2], count=1)
            return '\\'.join([*partes[:-2], plan, str(int(anio))])
    return None


# ------------------------------------------------------------------------------------------------ 107:RF-182
def comparar_estructuras(referencia: Mapping[str, Any], resultado: Mapping[str, Any]) -> dict[str, Any]:
    """107:RF-182: el ``.pfd`` construido frente al de referencia (las dos de :func:`estructura`): las mismas carpetas
    de casos con los mismos casos y años, cada caso con el escenario de su nombre y la fecha en su año, y las mismas
    carpetas de plan. ``misma`` solo si no hay ninguna diferencia."""
    diferencias = []

    def casos_de(e):
        return {(c['carpeta'], c['caso']): c for c in e.get('casos') or ()}

    ref, res = casos_de(referencia), casos_de(resultado)
    for k in sorted(set(ref) - set(res)):
        diferencias.append({'tipo': 'caso_que_falta', 'carpeta': k[0], 'caso': k[1]})
    for k in sorted(set(res) - set(ref)):
        diferencias.append({'tipo': 'caso_de_mas', 'carpeta': k[0], 'caso': k[1]})
    for k in sorted(set(ref) & set(res)):
        a, b = ref[k], res[k]
        if a.get('anio_estudio') != b.get('anio_estudio'):
            diferencias.append({'tipo': 'fecha_de_estudio', 'carpeta': k[0], 'caso': k[1],
                                'referencia': a.get('anio_estudio'), 'resultado': b.get('anio_estudio')})
        if (a.get('escenario') == a.get('caso')) != (b.get('escenario') == b.get('caso')):
            diferencias.append({'tipo': 'escenario', 'carpeta': k[0], 'caso': k[1],
                                'referencia': a.get('escenario'), 'resultado': b.get('escenario')})
    planes_ref = {p['carpeta'] for p in referencia.get('carpetas_plan') or ()}
    planes_res = {p['carpeta'] for p in resultado.get('carpetas_plan') or ()}
    for k in sorted(planes_ref - planes_res):
        diferencias.append({'tipo': 'carpeta_de_plan_que_falta', 'carpeta': k})
    return {'misma': not diferencias, 'diferencias': diferencias,
            'casos': {'referencia': len(ref), 'resultado': len(res)},
            'carpetas_plan': {'referencia': len(planes_ref), 'resultado': len(planes_res & planes_ref)}}

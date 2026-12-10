"""Los criterios del planeamiento del PIT que la escalera y la comparación de alternativas no aplicaban (107 T76;
107:RF-150 a RF-157).

Cada función aplica uno o varios numerales de la Norma Tarifas (RCD 217-2013-OS/CD, con los 12.3 de la RCD
018-2018-OS/CD) con su regla citada del registro, y deja lo que falta como hueco con su motivo:

- horizonte y programación (3.14, 5.9.4): los años del estudio con los que «resulten necesarios», la configuración del
  año 30 como objetivo y la rama de la generación (4 años);
- SEA (3.26, 10.4, 11.4): el estudio a solicitud de un interesado en instalaciones SCTLN, sin la restricción de la
  tensión real y con el SER de los sistemas conectados, frente al Plan, que mantiene la tensión real;
- conformación del Plan (10.2, 10.3, 11.2, 11.7): las obras de los 4 años siguientes a la vigencia de los Peajes, las
  del Plan de Transmisión como vinculantes y las bajas del Procedimiento de Altas y Bajas;
- elementos y módulos (3.8, 11.6, 12.1.3): el tramo de línea con un solo Módulo Estándar, el componente mínimo con la
  excepción de la doble terna y las SET fijas;
- criterios básicos (12.1.2, 12.1.4, 12.1.7, 12.1.8.g): la topología del Año Representativo, la configuración de
  barras y el orden de preferencia de las normas;
- dimensionamiento (10.1, 11.5, 12.1.8.a, b, d, e, f; 5.9.3.a): la iteración hasta el mínimo costo, la sección óptima
  del conductor, la capacidad óptima de la transformación, la cargabilidad con la no coincidente, la rotación y el
  traslado de cargas, la compensación que posterga una línea y la red de MT (alimentadores y transferencias);
- calidad y confiabilidad (12.2.1, 12.2.1.b, 12.3.2 a 12.3.5): las interrupciones por punto de entrega frente a la
  NTCSE, los criterios de la RM 129-2009 en el Área 15, la redundancia sin sustento, los sistemas críticos y las obras
  de seguridad pública.
"""
from __future__ import annotations

import math
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from ...dominio.pit import PitError
from ...dominio.registro_normativo import RegistroNormativo
from .demanda_norma import cita, horizonte_generacion

__all__ = ['alimentadores_mt', 'anios_del_estudio', 'aplicar_bajas', 'capacidad_optima_set',
           'cargabilidad_no_coincidente', 'compensacion_admisible', 'configuracion_de_barras', 'converger',
           'criterios_area_15', 'estudio_sea', 'interrupciones_por_punto', 'medidas_sin_inversion',
           'obras_de_seguridad_publica', 'obras_del_plan_de_transmision', 'plan_del_periodo', 'programar_desde_objetivo',
           'red_inicial', 'redundancia_admisible', 'resolver_criterio', 'seccion_optima', 'sin_reubicar_set',
           'sistemas_criticos', 'topologia_del_anio_representativo', 'tramos_de_linea', 'transferencia_mt',
           'validar_modulo_minimo']


def _vp(flujos: Mapping[int, float], tasa: float) -> float:
    """Valor presente al inicio del año 1: el flujo del año t se actualiza t − 1 años (el del año 1 va sin actualizar),
    como el F-205."""
    return sum(v / (1 + tasa) ** (t - 1) for t, v in flujos.items())


# ------------------------------------------------------------------------- 3.14, 3.26, 5.9.4, 10.4, 11.4 (RF-150)
def anios_del_estudio(registro: RegistroNormativo, primeras_violaciones: Sequence[int] = (),
                      fecha: str | None = None) -> dict[str, Any]:
    """Num. 5.9.4: primero el año horizonte (30) como objetivo; luego los años de programación del registro (1, 2, 3,
    4, 5, 8 y 10) y «los años que resulten necesarios»: el primer año de cada violación del diagnóstico que no está
    entre ellos."""
    traza = cita(registro, 'pit.norma_tarifas.5.9.4', fecha)
    horizonte = int(cita(registro, 'pit.horizonte_demanda_anios', fecha)['valor'])
    base = [int(a) for a in cita(registro, 'pit.anios_programacion_demanda', fecha)['valor']]
    extra = sorted({int(a) for a in primeras_violaciones if 0 < int(a) <= horizonte and int(a) not in base})
    return {'objetivo': horizonte, 'anios': sorted(set(base) | set(extra)), 'adicionales': extra, 'traza': traza}


def programar_desde_objetivo(registro: RegistroNormativo, obras_objetivo: Sequence[Mapping[str, Any]],
                             anio_vigencia: int, fecha: str | None = None) -> dict[str, Any]:
    """Num. 5.9.4 y 3.14: la red objetivo es la del año 30 (todas las ``obras_objetivo``); cada obra entra en su
    ``anio_requerido`` (año del horizonte). Las asignadas a la generación (``asignacion``) solo se programan dentro de
    su horizonte de 4 años; las demás, en los 30 de la demanda."""
    gen = horizonte_generacion(registro, anio_vigencia, fecha)
    horizonte = int(cita(registro, 'pit.horizonte_demanda_anios', fecha)['valor'])
    programa: dict[int, list[str]] = {}
    fuera, generacion = [], []
    for o in obras_objetivo:
        anio = int(o['anio_requerido'])
        if (o.get('asignacion') or 'demanda') == 'generacion':
            if anio > len(gen):
                fuera.append({'id': o['id'], 'motivo': f'asignada a la generación y requerida en el año {anio}, fuera de '
                                                       f'su horizonte de {len(gen)} años (num. 3.14 y 7.1.1)'})
                continue
            generacion.append(o['id'])
        elif anio > horizonte:
            fuera.append({'id': o['id'], 'motivo': f'requerida en el año {anio}, fuera del horizonte de {horizonte}'})
            continue
        programa.setdefault(anio, []).append(str(o['id']))
    return {'objetivo': [str(o['id']) for o in obras_objetivo if o['id'] not in {f['id'] for f in fuera}],
            'programa': dict(sorted(programa.items())), 'generacion': generacion, 'anios_generacion': gen,
            'fuera': fuera, 'traza': cita(registro, 'pit.norma_tarifas.5.9.4', fecha)}


def red_inicial(registro: RegistroNormativo, red_real: Any, sea: Any = None, *, desde_sea: bool = False,
                fecha: str | None = None) -> tuple[Any, dict[str, Any]]:
    """Num. 5.9.4: la red inicial del desarrollo es la real o, si el estudio lo declara, el SEA (num. 3.26)."""
    if desde_sea and sea is None:
        raise PitError('el estudio parte del SEA (num. 5.9.4) y no se entregó el SEA')
    return (sea if desde_sea else red_real), {'origen': 'SEA' if desde_sea else 'real',
                                              'traza': cita(registro, 'pit.norma_tarifas.3.26', fecha)}


def estudio_sea(registro: RegistroNormativo, tramos: Sequence[Mapping[str, Any]],
                opciones: Mapping[str, Sequence[Mapping[str, Any]]], solicitud: Mapping[str, Any] | None,
                fecha: str | None = None) -> dict[str, Any]:
    """Num. 10.4 y 11.4: el estudio de determinación del SEA de instalaciones SCTLN, a solicitud de un interesado y
    por requerimiento de Osinergmin (``solicitud``: ``interesado``, ``tipo`` = SCTLN y ``requerimiento``). Para cada
    tramo (``id``, ``kv_real``, ``demanda_mw``) y sus ``opciones`` (``kv``, ``costo_total``, ``capacidad_mw``), el SEA
    elige la de menor costo que lleva la demanda sin mirar la tensión real; el Plan, la de menor costo a la tensión
    real. La configuración de los sistemas conectados es su SER (regla ``pit.sea.criterios``)."""
    criterios = cita(registro, 'pit.sea.criterios', fecha)
    faltan = [k for k in ('interesado', 'requerimiento') if not (solicitud or {}).get(k)]
    if not solicitud or (solicitud.get('tipo') or '').upper() != 'SCTLN' or faltan:
        raise PitError('el SEA se estudia para instalaciones SCTLN, a solicitud de un interesado y por requerimiento '
                       f'de Osinergmin (num. 10.4): falta {faltan or ["tipo SCTLN"]}')
    salida = []
    for t in tramos:
        validas = [o for o in opciones.get(str(t['id'])) or () if float(o['capacidad_mw']) >= float(t['demanda_mw'])]
        sea = min(validas, key=lambda o: (float(o['costo_total']), float(o['kv'])), default=None)
        reales = [o for o in validas if math.isclose(float(o['kv']), float(t['kv_real']))]
        plan = min(reales, key=lambda o: float(o['costo_total']), default=None)
        salida.append({'id': t['id'], 'sea': sea, 'plan': plan,
                       'motivo': '' if sea else 'ninguna opción lleva la demanda del tramo'})
    return {'tramos': salida, 'configuracion_conectados': criterios['valor']['configuracion_conectados'],
            'solicitud': dict(solicitud), 'traza': criterios}


# ------------------------------------------------------------------------------- 10.2, 10.3, 11.2, 11.7 (RF-151)
def plan_del_periodo(registro: RegistroNormativo, filas: Sequence[Mapping[str, Any]], anio_vigencia: int,
                     fecha: str | None = None) -> dict[str, Any]:
    """Num. 10.2: el Plan reúne las obras que entran en operación comercial en los 4 años siguientes a la vigencia de
    los Peajes (``pit.plan.anios_operacion_comercial``); las posteriores se informan aparte."""
    traza = cita(registro, 'pit.plan.anios_operacion_comercial', fecha)
    n = int(traza['valor'])
    plan = [dict(f) for f in filas if anio_vigencia <= int(f['anio']) < anio_vigencia + n]
    despues = [dict(f) for f in filas if int(f['anio']) >= anio_vigencia + n]
    antes = [dict(f) for f in filas if int(f['anio']) < anio_vigencia]
    return {'plan': plan, 'posteriores': despues, 'anteriores': antes,
            'periodo': [anio_vigencia, anio_vigencia + n - 1], 'traza': traza}


def obras_del_plan_de_transmision(registro: RegistroNormativo, plan: Mapping[str, Any] | None, area: str,
                                  fecha: str | None = None) -> dict[str, Any]:
    """Num. 10.3 y 11.2: las instalaciones del Plan de Transmisión vigente que alimentan el área entran al estudio como
    vinculantes. ``plan``: ``documento`` (nombre y sha256), ``vigente_desde`` e ``instalaciones`` (``id``, ``tipo``
    generación o transmisión, ``anio``, ``areas`` y ``elemento``)."""
    traza = cita(registro, 'pit.norma_tarifas.10.3', fecha)
    if not plan or not plan.get('instalaciones'):
        return {'cambios': [], 'traza': traza, 'hueco': 'el operador no cargó el Plan de Transmisión vigente: sus '
                                                         'instalaciones no entran (num. 10.3 y 11.2)'}
    doc = plan.get('documento') or {}
    if not doc.get('nombre') or not doc.get('sha256'):
        raise PitError('Plan de Transmisión: el documento necesita su nombre y su sha256')
    cambios = []
    for i in plan['instalaciones']:
        if area not in (i.get('areas') or ()):
            continue
        if i.get('tipo') not in ('generacion', 'transmision'):
            raise PitError(f'Plan de Transmisión, {i.get("id")}: tipo {i.get("tipo")!r} (generacion o transmision)')
        cambios.append({'accion': 'alta', 'anio': int(i['anio']), 'elemento': dict(i.get('elemento') or {'id': i['id']}),
                        'vinculante': True, 'origen': 'plan_transmision', 'tipo_plan': i['tipo'],
                        'fuente': {'nombre': doc['nombre'], 'huella': doc['sha256']}})
    return {'cambios': cambios, 'traza': traza, 'hueco': '' if cambios else
            f'el Plan de Transmisión no trae instalaciones del área {area}'}


def aplicar_bajas(registro: RegistroNormativo, elementos: Sequence[Mapping[str, Any]],
                  bajas: Sequence[Mapping[str, Any]], anio: int, fecha: str | None = None) -> dict[str, Any]:
    """Num. 11.7: las instalaciones que se dan de baja en el periodo (``bajas``: ``id``, ``anio_baja`` y su
    ``documento`` del Procedimiento de Altas y Bajas) salen de la red del año en que se van y de los siguientes."""
    traza = cita(registro, 'pit.norma_tarifas.11.7', fecha)
    sin_doc = [str(b.get('id')) for b in bajas if not b.get('documento')]
    if sin_doc:
        raise PitError(f'bajas sin su documento del Procedimiento de Altas y Bajas (num. 11.7): {sin_doc}')
    salen = {str(b['id']) for b in bajas if int(b['anio_baja']) <= anio}
    quedan = [dict(e) for e in elementos if str(e.get('id')) not in salen]
    return {'elementos': quedan, 'dados_de_baja': sorted(salen), 'traza': traza}


# --------------------------------------------------------------------------------- 3.8, 11.6, 12.1.3 (RF-152)
def tramos_de_linea(registro: RegistroNormativo, lineas: Sequence[Mapping[str, Any]], barras_set: Sequence[str],
                    derivaciones: Sequence[str], fecha: str | None = None) -> dict[str, Any]:
    """Num. 3.8: un tramo de línea va entre dos SET o entre una SET y un punto de derivación, y le corresponde un solo
    Módulo Estándar. Cada línea trae sus ``secciones`` (``desde``, ``hasta``, ``modulo``) o un solo ``modulo``; las
    secciones seguidas con el mismo módulo y sin SET ni derivación entre ellas forman un tramo."""
    traza = cita(registro, 'pit.norma_tarifas.3.8', fecha)
    nodos = set(barras_set) | set(derivaciones)
    tramos, errores = [], []
    for ln in lineas:
        secs = list(ln.get('secciones') or ()) or [{'desde': ln['desde'], 'hasta': ln['hasta'],
                                                    'modulo': ln.get('modulo')}]
        actual: dict[str, Any] | None = None
        for s in secs:
            if actual is None:
                actual = {'linea': ln['id'], 'desde': s['desde'], 'hasta': s['hasta'], 'modulos': {s.get('modulo')}}
            else:
                actual['hasta'] = s['hasta']
                actual['modulos'].add(s.get('modulo'))
            if s['hasta'] in nodos or s is secs[-1]:
                tramos.append(actual)
                actual = None
        for t in tramos:
            if t['linea'] != ln['id']:
                continue
            if t['desde'] not in nodos or t['hasta'] not in nodos:
                errores.append(f'{ln["id"]}: el tramo {t["desde"]}–{t["hasta"]} no termina en una SET o derivación')
            if len(t['modulos']) != 1 or None in t['modulos']:
                errores.append(f'{ln["id"]}: el tramo {t["desde"]}–{t["hasta"]} tiene los módulos '
                               f'{sorted(map(str, t["modulos"]))}; un tramo lleva un solo Módulo Estándar')
    for t in tramos:
        t['modulos'] = sorted(map(str, t['modulos']))
    return {'tramos': tramos, 'errores': errores, 'traza': traza}


def validar_modulo_minimo(registro: RegistroNormativo, cambios: Sequence[Mapping[str, Any]],
                          modulos_estandar: Sequence[str], fecha: str | None = None) -> dict[str, Any]:
    """Num. 11.6: no entra al Plan un componente que no sea al menos un Módulo Estándar, salvo la línea de doble terna
    que justificadamente se implementa con un solo circuito en la primera etapa (``doble_terna_un_circuito`` con su
    ``justificacion``)."""
    traza = cita(registro, 'pit.norma_tarifas.11.6', fecha)
    codigos = set(modulos_estandar)
    admitidos, rechazados = [], []
    for c in cambios:
        if c.get('accion') != 'alta':
            continue
        e = c.get('elemento') if isinstance(c.get('elemento'), Mapping) else {}
        eid, modulo = str(e.get('id')), c.get('codigo_modulo') or e.get('codigo_modulo')
        if c.get('doble_terna_un_circuito'):
            if c.get('justificacion') and modulo in codigos:
                admitidos.append({'id': eid, 'modulo': modulo, 'excepcion': 'doble terna con un circuito'})
            else:
                rechazados.append({'id': eid, 'motivo': 'doble terna con un solo circuito sin justificación o sin '
                                                        'módulo de doble terna'})
        elif modulo in codigos:
            admitidos.append({'id': eid, 'modulo': modulo})
        else:
            rechazados.append({'id': eid, 'motivo': f'{modulo or "sin código"} no es un Módulo Estándar: componente '
                                                    'menor que un módulo (num. 11.6)'})
    return {'admitidos': admitidos, 'rechazados': rechazados, 'traza': traza}


def sin_reubicar_set(registro: RegistroNormativo, sets_base: Mapping[str, Sequence[float]],
                     cambios: Sequence[Mapping[str, Any]], fecha: str | None = None) -> list[str]:
    """Num. 12.1.3: las SET existentes no cambian de ubicación en el horizonte; devuelve los cambios que lo hacen."""
    cita(registro, 'pit.norma_tarifas.12.1.3', fecha)
    errores = []
    for c in cambios:
        e = c.get('elemento') if isinstance(c.get('elemento'), Mapping) else {}
        s = str(e.get('set') or e.get('id'))
        if s not in sets_base:
            continue
        if c.get('accion') in ('mover', 'reubicar'):
            errores.append(f'{s}: la SET existente no se reubica (num. 12.1.3)')
        elif e.get('tipo') == 'set' and isinstance(e.get('este'), (int, float)):
            x, y = sets_base[s]
            if not (math.isclose(e['este'], x, abs_tol=1) and math.isclose(e['norte'], y, abs_tol=1)):
                errores.append(f'{s}: la obra la ubica en ({e["este"]}, {e["norte"]}) y está en ({x}, {y})')
    return errores


# -------------------------------------------------------------------- 12.1.2, 12.1.4, 12.1.7, 12.1.8.g (RF-153)
def topologia_del_anio_representativo(registro: RegistroNormativo, fecha_red: str, anio_representativo: int,
                                      fecha: str | None = None) -> dict[str, Any]:
    """Num. 12.1.2: la red base es la topología del Año Representativo. La fecha de la red (AAAA-MM-DD) tiene que caer
    en ese año; si no, aviso con las dos fechas."""
    traza = cita(registro, 'pit.norma_tarifas.12.1.2', fecha)
    anio = int(str(fecha_red)[:4])
    cumple = anio == int(anio_representativo)
    return {'cumple': cumple, 'traza': traza, 'aviso': '' if cumple else
            f'la red es del {fecha_red} y el Año Representativo es {anio_representativo}: la topología base no es la '
            'de ese año (num. 12.1.2)'}


def configuracion_de_barras(registro: RegistroNormativo, sets: Sequence[Mapping[str, Any]],
                            costos: Mapping[str, float], fecha: str | None = None) -> dict[str, Any]:
    """Num. 12.1.8.g y 12.1.4: cada SET nueva o ampliada con barra simple en MAT, AT y MT; otra configuración
    (``configuracion``: nivel → nombre) necesita su ``sustento`` y se valora con sus módulos frente a la simple
    (``costos``: «NIVEL:configuración» → costo). Sin sustento, no es admisible y queda la simple."""
    regla = cita(registro, 'pit.barras.configuracion', fecha)
    base = regla['valor']
    filas, no_admisibles = [], []
    for s in sets:
        for nivel, conf in (s.get('configuracion') or {}).items():
            simple = base.get(nivel, 'simple')
            if conf == simple:
                filas.append({'set': s['set'], 'nivel': nivel, 'configuracion': conf, 'sobrecosto': 0.0})
                continue
            if not s.get('sustento'):
                no_admisibles.append({'set': s['set'], 'nivel': nivel, 'configuracion': conf,
                                      'motivo': f'{conf} en {nivel} sin sustento: va barra {simple} (num. 12.1.8.g)'})
                filas.append({'set': s['set'], 'nivel': nivel, 'configuracion': simple, 'sobrecosto': 0.0})
                continue
            c1, c0 = costos.get(f'{nivel}:{conf}'), costos.get(f'{nivel}:{simple}')
            if c1 is None or c0 is None:
                raise PitError(f'{s["set"]}: sin el costo de los módulos de barra {conf} o {simple} en {nivel}: la '
                               'configuración no se valora (num. 12.1.4)')
            filas.append({'set': s['set'], 'nivel': nivel, 'configuracion': conf, 'sobrecosto': float(c1) - float(c0),
                          'sustento': s['sustento']})
    return {'filas': filas, 'no_admisibles': no_admisibles, 'traza': regla}


def resolver_criterio(registro: RegistroNormativo, criterios: Sequence[Mapping[str, Any]],
                      fecha: str | None = None) -> dict[str, Any]:
    """Num. 12.1.7: entre normas que dan criterios distintos (``norma`` y ``valor``), manda la primera del orden de
    preferencia del registro; una disposición del gobierno solo vale si no la contradice el CNE ni una NTP."""
    orden = list(cita(registro, 'pit.normas.orden_preferencia', fecha)['valor'])
    desconocidas = [c['norma'] for c in criterios if c['norma'] not in orden]
    if desconocidas:
        raise PitError(f'normas fuera del orden del num. 12.1.7: {desconocidas}')
    elegibles = list(criterios)
    superiores = [c for c in criterios if c['norma'] in ('CNE', 'NTP')]
    if superiores:
        elegibles = [c for c in criterios if c['norma'] != 'GOBIERNO' or
                     all(c['valor'] == s['valor'] for s in superiores)]
    elegido = min(elegibles, key=lambda c: orden.index(c['norma']))
    return {'elegido': elegido, 'descartados': [c for c in criterios if c is not elegido], 'orden': orden}


# ------------------------------------------------------- 10.1, 11.5, 12.1.8.a, b, d, e, f; 5.9.3.a (RF-154 a 156)
def converger(candidatos: Sequence[Any], evaluar: Callable[[Any], Mapping[str, Any]],
              refinar: Callable[[Any], Sequence[Any]], max_iter: int = 20) -> dict[str, Any]:
    """Num. 10.1: el proceso iterativo hasta la convergencia en la configuración de mínimo costo que cumple calidad y
    confiabilidad. ``evaluar(c)`` da ``costo`` y ``cumple``; ``refinar(c)`` propone las variantes de la elegida
    (otro nivel de tensión, otra sección, otro módulo). Termina cuando la elegida no cambia."""
    vistos: dict[Any, Mapping[str, Any]] = {}
    pendientes = list(candidatos)
    elegida, historial = None, []
    for i in range(max_iter):
        for c in pendientes:
            if c not in vistos:
                vistos[c] = evaluar(c)
        validas = [c for c, r in vistos.items() if r.get('cumple')]
        if not validas:
            raise PitError('ninguna alternativa cumple calidad y confiabilidad: no hay convergencia (num. 10.1)')
        nueva = min(validas, key=lambda c: (float(vistos[c]['costo']), str(c)))
        historial.append({'iteracion': i + 1, 'elegida': nueva, 'costo': vistos[nueva]['costo']})
        if nueva == elegida:
            return {'elegida': elegida, 'iteraciones': i + 1, 'historial': historial, 'evaluadas': len(vistos)}
        elegida = nueva
        pendientes = list(refinar(elegida))
    raise PitError(f'sin convergencia en {max_iter} iteraciones (num. 10.1)')


def seccion_optima(registro: RegistroNormativo, modulos: Sequence[Mapping[str, Any]], demanda_mw: Sequence[float],
                   longitud_km: float, kv: float, precio_energia: float, factor_carga: float, *,
                   fp: float | None = None, fecha: str | None = None) -> dict[str, Any]:
    """Num. 12.1.8.b y F-207: cada sección de los Módulos Estándares de la línea (``modulos``: ``codigo``,
    ``seccion_mm2``, ``r_ohm_km``, ``costo_km``, ``coym_pct`` y ``capacidad_mw``) a valor presente de 30 años
    (``pit.seccion_optima``) de inversión, OyM y pérdidas (I²R con el factor de pérdidas del registro y
    ``precio_energia`` por MWh), con la tasa de ``pit.tasa_actualizacion``. Solo las que llevan la máxima demanda."""
    regla = cita(registro, 'pit.seccion_optima', fecha)
    n = int(regla['valor']['horizonte_anios'])
    if len(demanda_mw) < n:
        raise PitError(f'F-207: la demanda de la línea trae {len(demanda_mw)} años y la sección se elige con {n}')
    tasa = float(cita(registro, 'pit.tasa_actualizacion', fecha)['valor'])
    fpp = cita(registro, 'pit.factor_perdidas', fecha)['valor']
    fp = float(fp if fp is not None else cita(registro, 'pit.factor_potencia_barras_mt', fecha)['valor'])
    fper = float(fpp['a']) * factor_carga + float(fpp['b']) * factor_carga ** 2
    filas = []
    for m in modulos:
        if float(m['capacidad_mw']) < max(demanda_mw[:n]):
            filas.append({**m, 'admisible': False, 'motivo': 'no lleva la máxima demanda del horizonte'})
            continue
        inv = float(m['costo_km']) * longitud_km
        oym = {t: inv * float(m['coym_pct']) / 100 for t in range(2, n + 1)}
        perd = {}
        for t in range(1, n + 1):
            i_ka = float(demanda_mw[t - 1]) / (math.sqrt(3) * kv * fp)
            p_mw = 3 * i_ka ** 2 * float(m['r_ohm_km']) * longitud_km
            perd[t] = p_mw * 8760 * fper * precio_energia
        fila = {**m, 'admisible': True, 'inversion': inv, 'oym': _vp(oym, tasa), 'perdidas': _vp(perd, tasa)}
        fila['total'] = fila['inversion'] + fila['oym'] + fila['perdidas']
        filas.append(fila)
    validas = [f for f in filas if f['admisible']]
    optima = min(validas, key=lambda f: f['total'], default=None)
    return {'filas': filas, 'optima': optima['codigo'] if optima else None, 'tasa': tasa, 'traza': regla,
            'motivo': '' if optima else 'ningún módulo lleva la demanda de la línea'}


def cargabilidad_no_coincidente(registro: RegistroNormativo, trafos: Sequence[Mapping[str, Any]],
                                f120_por_set: Mapping[str, Mapping[int, float]], fecha: str | None = None
                                ) -> list[dict[str, Any]]:
    """Num. 11.5 y F-202: los transformadores con la máxima demanda NO coincidente de su SET (F-120, en MW, a MVA con
    el factor de potencia del num. 12.1.8.c), repartida entre los de la SET por su potencia; por devanado, la
    demanda de cada año y el primero en que supera su capacidad."""
    cita(registro, 'pit.norma_tarifas.11.5', fecha)
    fp = float(cita(registro, 'pit.factor_potencia_barras_mt', fecha)['valor'])
    por_set: dict[str, float] = {}
    for t in trafos:
        por_set[str(t['set'])] = por_set.get(str(t['set']), 0.0) + float(t['sn_mva'])
    filas = []
    for t in trafos:
        dem = f120_por_set.get(str(t['set'])) or {}
        parte = float(t['sn_mva']) / por_set[str(t['set'])]
        for dev, sn in (t.get('devanados') or {'lv': t['sn_mva']}).items():
            serie = {int(a): mw / fp * parte * float(sn) / float(t['sn_mva']) for a, mw in dem.items()}
            supera = next((a for a in sorted(serie) if serie[a] > float(sn)), None)
            filas.append({'set': t['set'], 'trafo': t['id'], 'devanado': dev, 'kv': t.get('kv'), 'capacidad_mva':
                          float(sn), 'anio_fabricacion': t.get('anio_fabricacion'), 'demanda_mva': serie,
                          'anio_supera': supera})
    return filas


def capacidad_optima_set(registro: RegistroNormativo, modulos: Sequence[Mapping[str, Any]],
                         demanda_mva: Mapping[int, float], fecha: str | None = None) -> dict[str, Any]:
    """Num. 12.1.8.e y F-201: para cada tamaño de los Módulos Estándares de transformación (``mva``, ``costo``,
    ``coym_pct``), las unidades que pide cada año con el f.u. máximo del registro, su costo total presente (inversión
    de cada unidad en su año + OyM) con la tasa del registro; la capacidad óptima es la de menor costo."""
    cita(registro, 'pit.norma_tarifas.12.1.8.e', fecha)
    tasa = float(cita(registro, 'pit.tasa_actualizacion', fecha)['valor'])
    fu = float(cita(registro, 'pit.factor_utilizacion_max', fecha)['valor'])
    filas = []
    for m in modulos:
        inv, oym, unidades = {}, {}, 0
        for t in sorted(demanda_mva):
            pide = math.ceil(float(demanda_mva[t]) / (float(m['mva']) * fu) - 1e-9)
            if pide > unidades:
                inv[t] = inv.get(t, 0.0) + (pide - unidades) * float(m['costo'])
                unidades = pide
            oym[t] = unidades * float(m['costo']) * float(m['coym_pct']) / 100
        total = _vp(inv, tasa) + _vp(oym, tasa)
        filas.append({'mva': float(m['mva']), 'unidades': unidades, 'inversion': _vp(inv, tasa), 'oym': _vp(oym, tasa),
                      'costo_total': total})
    optima = min(filas, key=lambda f: (f['costo_total'], f['mva']), default=None)
    return {'filas': filas, 'optima_mva': optima['mva'] if optima else None, 'tasa': tasa}


def alimentadores_mt(registro: RegistroNormativo, demanda_mw: Mapping[str, Mapping[int, float]],
                     capacidad_mw: Mapping[str, float], existentes: Mapping[str, int], fecha: str | None = None
                     ) -> list[dict[str, Any]]:
    """F-204 y num. 12.1.8.a: por SET y año, los alimentadores de MT que pide su demanda no coincidente (F-120) con la
    capacidad por alimentador del VAD vigente (``capacidad_mw``), los existentes, los necesarios y los nuevos."""
    cita(registro, 'pit.norma_tarifas.12.1.8.a', fecha)
    filas = []
    for s, serie in demanda_mw.items():
        cap = capacidad_mw.get(s)
        if not cap:
            filas.append({'set': s, 'motivo': 'sin la capacidad por alimentador del VAD vigente: no se calcula'})
            continue
        hay = int(existentes.get(s, 0))
        anios = {}
        for a in sorted(serie):
            nec = math.ceil(float(serie[a]) / float(cap) - 1e-9)
            nuevos = max(0, nec - hay)
            anios[int(a)] = {'demanda_mw': float(serie[a]), 'existentes': hay, 'necesarios': nec, 'nuevos': nuevos}
            hay += nuevos
        filas.append({'set': s, 'capacidad_mw': float(cap), 'anios': anios, 'motivo': ''})
    return filas


def transferencia_mt(registro: RegistroNormativo, capacidad_mva: Mapping[str, float],
                     demanda_mva: Mapping[str, Mapping[int, float]], enlaces: Sequence[Mapping[str, Any]],
                     fecha: str | None = None) -> list[dict[str, Any]]:
    """Num. 5.9.3.a y 12.1.8.a: la red de MT se evalúa con la de AT. Si una SET pasa su capacidad (con el f.u. máximo)
    y un enlace de MT (``de``, ``a``, ``mva`` transferibles) la une a otra con margen, la transferencia difiere la
    obra de transformación de ese año; si no alcanza, la obra sigue."""
    cita(registro, 'pit.norma_tarifas.5.9.3.a', fecha)
    fu = float(cita(registro, 'pit.factor_utilizacion_max', fecha)['valor'])
    salida = []
    anios = sorted({a for s in demanda_mva.values() for a in s})
    for a in anios:
        for s, serie in demanda_mva.items():
            exceso = float(serie.get(a, 0.0)) - capacidad_mva[s] * fu
            if exceso <= 0:
                continue
            for e in enlaces:
                if e['de'] != s:
                    continue
                margen = capacidad_mva[e['a']] * fu - float(demanda_mva[e['a']].get(a, 0.0))
                mva = min(exceso, float(e['mva']), max(margen, 0.0))
                salida.append({'anio': a, 'de': s, 'a': e['a'], 'mva': mva, 'exceso': exceso,
                               'difiere_obra': mva >= exceso - 1e-9})
                break
            else:
                salida.append({'anio': a, 'de': s, 'a': None, 'mva': 0.0, 'exceso': exceso, 'difiere_obra': False})
    return salida


def medidas_sin_inversion(registro: RegistroNormativo, sets: Mapping[str, Sequence[Mapping[str, Any]]],
                          demanda_mva: Mapping[str, float], costo_rotacion: float, costo_obra_nueva: float,
                          fecha: str | None = None) -> dict[str, Any]:
    """Num. 12.1.8.f y F-203: antes de una instalación nueva, la rotación de transformadores entre SET (el mayor de una
    SET con margen pasa a la que se excede y el suyo vuelve) si las dos quedan con un factor de uso ≤ 1 y cuesta menos
    que la obra nueva (``costo_rotacion`` frente a ``costo_obra_nueva``). Devuelve la redistribución (MVA por SET y
    transformador, potencia instalada y factor de uso) y las medidas."""
    cita(registro, 'pit.norma_tarifas.12.1.8.f', fecha)
    fu_max = float(cita(registro, 'pit.factor_utilizacion_max', fecha)['valor'])
    trafos = {s: [dict(t) for t in ts] for s, ts in sets.items()}

    def instalada(s: str) -> float:
        return sum(float(t['sn_mva']) for t in trafos[s])

    medidas = []
    for s in sorted(trafos):
        if demanda_mva[s] <= instalada(s) * fu_max:
            continue
        for otra in sorted(trafos):
            if otra == s:
                continue
            for t_otra in sorted(trafos[otra], key=lambda t: -float(t['sn_mva'])):
                for t_s in sorted(trafos[s], key=lambda t: float(t['sn_mva'])):
                    if float(t_otra['sn_mva']) <= float(t_s['sn_mva']):
                        continue
                    nueva_s = instalada(s) - float(t_s['sn_mva']) + float(t_otra['sn_mva'])
                    nueva_o = instalada(otra) - float(t_otra['sn_mva']) + float(t_s['sn_mva'])
                    if demanda_mva[s] <= nueva_s * fu_max and demanda_mva[otra] <= nueva_o * fu_max \
                            and costo_rotacion < costo_obra_nueva:
                        trafos[s].remove(t_s)
                        trafos[otra].remove(t_otra)
                        trafos[s].append(t_otra)
                        trafos[otra].append(t_s)
                        medidas.append({'medida': 'rotacion', 'de': otra, 'a': s, 'trafo': t_otra['id'],
                                        'vuelve': t_s['id'], 'costo': costo_rotacion,
                                        'ahorro': costo_obra_nueva - costo_rotacion})
                        break
                else:
                    continue
                break
            if demanda_mva[s] <= instalada(s) * fu_max:
                break
    redistribucion = {s: {'trafos': [{'id': t['id'], 'sn_mva': float(t['sn_mva'])} for t in trafos[s]],
                          'instalada_mva': instalada(s), 'demanda_mva': demanda_mva[s],
                          'factor_uso': round(demanda_mva[s] / instalada(s), 2) if instalada(s) else None}
                      for s in sorted(trafos)}
    pendientes = [s for s, r in redistribucion.items() if r['factor_uso'] is None or r['factor_uso'] > fu_max]
    return {'redistribucion': redistribucion, 'medidas': medidas, 'requieren_obra': pendientes}


def compensacion_admisible(registro: RegistroNormativo, anio_linea_sin: int | None, anio_linea_con: int | None,
                           es_minimo_costo: bool, fecha: str | None = None) -> dict[str, Any]:
    """Num. 12.1.8.d: un compensador reactivo en AT entra solo si posterga una línea nueva (sin él la línea se pide en
    un año anterior al que se pide con él, o con él ya no se pide) y la alternativa con él es la de mínimo costo."""
    traza = cita(registro, 'pit.norma_tarifas.12.1.8.d', fecha)
    posterga = anio_linea_sin is not None and (anio_linea_con is None or anio_linea_con > anio_linea_sin)
    ok = posterga and es_minimo_costo
    motivo = '' if ok else ('no posterga ninguna línea nueva' if not posterga else
                            'posterga la línea pero no es la alternativa de mínimo costo')
    return {'admisible': ok, 'motivo': motivo, 'traza': traza}


# ---------------------------------------------------------------- 12.2.1, 12.2.1.b, 12.3.2 a 12.3.5 (RF-157)
def interrupciones_por_punto(registro: RegistroNormativo, fallas: Sequence[Mapping[str, Any]],
                             puntos: Mapping[str, Sequence[str]], semestres: int, fecha: str | None = None
                             ) -> list[dict[str, Any]]:
    """Num. 12.2.1 y 12.2.1.b: por punto de entrega, el número y la duración (horas) de las interrupciones por semestre
    que originan las fallas (F-208: ``elemento`` y ``duracion_h``) de las líneas y SET de las que depende (``puntos``:
    punto → elementos), frente a las tolerancias N' y D' de la NTCSE para MAT y AT (``pit.calidad.interrupciones``)."""
    regla = cita(registro, 'pit.calidad.interrupciones', fecha)
    nivel = regla['valor']['nivel']
    n_max = float(cita(registro, regla['valor']['numero'], fecha)['valor'][nivel])
    d_max = float(cita(registro, regla['valor']['duracion'], fecha)['valor'][nivel])
    if semestres <= 0:
        raise PitError('la estadística de fallas no cubre ningún semestre')
    salida = []
    for p, elementos in puntos.items():
        propias = [f for f in fallas if str(f['elemento']) in set(map(str, elementos))]
        n = len(propias) / semestres
        d = sum(float(f['duracion_h']) for f in propias) / semestres
        salida.append({'punto': p, 'n_semestre': n, 'd_semestre_h': d, 'n_max': n_max, 'd_max_h': d_max,
                       'cumple': n <= n_max and d <= d_max, 'elementos': sorted({str(f['elemento']) for f in propias})})
    return salida


def criterios_area_15(registro: RegistroNormativo, resultados: Sequence[Mapping[str, Any]],
                      fecha: str | None = None) -> list[dict[str, Any]]:
    """Num. 12.3.2 (RCD 018-2018): en el Área 15 la confiabilidad sigue la RM 129-2009-MEM/DM
    (``pit.area15.criterios_desempeno``): en contingencia, ninguna sobrecarga y la tensión en su rango de emergencia
    por nivel. ``resultados``: por contingencia, ``cargas`` (elemento → p.u.) y ``tensiones`` (barra → (kV, p.u.))."""
    cita(registro, 'pit.norma_tarifas.12.3.2', fecha)
    crit = cita(registro, 'pit.area15.criterios_desempeno', fecha)['valor']
    salida = []
    for r in resultados:
        violaciones = [f'{e}: {c:.2f} p.u., sobrecarga no permitida en contingencia'
                       for e, c in (r.get('cargas') or {}).items() if float(c) > 1.0]
        for b, (kv, pu) in (r.get('tensiones') or {}).items():
            rango = next((x['rango'] for x in crit['emergencia_pu']
                          if ('desde_kv' in x and kv >= x['desde_kv']) or ('hasta_kv' in x and kv <= x['hasta_kv'])),
                         None)
            if rango is None:
                violaciones.append(f'{b}: {kv} kV sin rango de emergencia en la RM 129-2009')
            elif not rango[0] <= float(pu) <= rango[1]:
                violaciones.append(f'{b}: {pu:.3f} p.u. fuera de {rango} en emergencia')
        salida.append({'contingencia': r.get('contingencia'), 'cumple': not violaciones, 'violaciones': violaciones})
    return salida


def redundancia_admisible(registro: RegistroNormativo, cambio: Mapping[str, Any], demanda_mw: float,
                          justificada_por_fallas: bool, fecha: str | None = None) -> dict[str, Any]:
    """Num. 12.3.1 y 12.3.3 (RCD 018-2018): una obra de redundancia (``redundancia``) es admisible si atiende más de la
    demanda de ``pit.n1_demanda_min_mw`` y la estadística de fallas la justifica, o con razones de calidad y
    confiabilidad sustentadas (``sustento``); si no, no es admisible."""
    cita(registro, 'pit.norma_tarifas.12.3.3', fecha)
    umbral = float(cita(registro, 'pit.n1_demanda_min_mw', fecha)['valor'])
    if not cambio.get('redundancia'):
        return {'admisible': True, 'motivo': 'no es una obra de redundancia'}
    if demanda_mw > umbral and justificada_por_fallas:
        return {'admisible': True, 'motivo': f'N-1 de más de {umbral:g} MW justificado por la estadística (12.3.1)'}
    if cambio.get('sustento'):
        return {'admisible': True, 'motivo': 'razones de calidad y confiabilidad sustentadas (12.3.3)'}
    return {'admisible': False, 'motivo': f'redundancia para {demanda_mw:g} MW sin justificación ni sustento: no se '
                                          'considera (num. 12.3.3)'}


def sistemas_criticos(registro: RegistroNormativo, declarados: Sequence[Mapping[str, Any]],
                      propuestas: Mapping[str, Sequence[Mapping[str, Any]]], fecha: str | None = None
                      ) -> list[dict[str, Any]]:
    """Num. 12.3.4 (RCD 018-2018): cada sistema calificado como crítico por la División de Supervisión
    (``declarados``: ``sistema`` y el ``documento`` de la calificación) lleva sus alternativas de confiabilidad
    (``propuestas``: sistema → alternativas). Sin propuesta del titular, queda para la propuesta supletoria de
    Osinergmin y se dice."""
    cita(registro, 'pit.norma_tarifas.12.3.4', fecha)
    salida = []
    for d in declarados:
        if not d.get('documento'):
            raise PitError(f'sistema crítico {d.get("sistema")}: sin el documento de su calificación por la División de '
                           'Supervisión de Electricidad')
        alts = list(propuestas.get(str(d['sistema'])) or ())
        salida.append({'sistema': d['sistema'], 'documento': d['documento'], 'alternativas': alts,
                       'estado': 'con_propuesta' if alts else 'supletoria_osinergmin',
                       'motivo': '' if alts else 'el titular no presenta alternativas: las propone Osinergmin de manera '
                                                 'supletoria (num. 12.3.4)'})
    return salida


def obras_de_seguridad_publica(registro: RegistroNormativo, inventario: Sequence[Mapping[str, Any]],
                               lineas_sst: Sequence[str], fecha: str | None = None) -> dict[str, Any]:
    """Num. 12.3.5 (RCD 018-2018): las obras por seguridad pública solo en líneas del SST que incumplen las distancias
    de seguridad del CNE-Suministro (``condicion`` = ``distancia``) o el ancho mínimo de la faja de servidumbre de su
    Tabla 219 (``faja``), con su ``evaluacion`` (documento de la Supervisión). Una línea que no es del SST o sin
    evaluación no da obra."""
    cita(registro, 'pit.norma_tarifas.12.3.5', fecha)
    obras, rechazadas = [], []
    sst = set(map(str, lineas_sst))
    for i in inventario:
        lid = str(i.get('linea'))
        if lid not in sst:
            rechazadas.append({'linea': lid, 'motivo': 'no es una línea del SST'})
        elif i.get('condicion') not in ('distancia', 'faja'):
            rechazadas.append({'linea': lid, 'motivo': f'condición {i.get("condicion")!r}: solo distancias de '
                                                       'seguridad o faja de servidumbre'})
        elif not i.get('evaluacion'):
            rechazadas.append({'linea': lid, 'motivo': 'sin la evaluación de la División de Supervisión'})
        else:
            obras.append({'accion': 'alta', 'elemento': {'id': f'SEG-{lid}', 'tipo': 'adecuacion_seguridad',
                                                         'linea': lid}, 'condicion': i['condicion'],
                          'evaluacion': i['evaluacion'], 'motivo': 'seguridad pública (num. 12.3.5)'})
    return {'obras': obras, 'rechazadas': rechazadas}

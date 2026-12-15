"""Spec 114 (RF-124 a RF-126): lo que el PIDE enseña a los agentes, con las funciones del conversor y sin copiarlas.

Usuario (2026-12-07): «ya existen muchas obras en los PIDE [de la empresa de referencia]; ahí busca e implementa para el entrenamiento de los
MADRL» y «los MADRL también deberán aprender a diagnosticar los casos sin proyecto, casos con carga, y en el caso con
proyecto deberán proponer nuevas obras según la fórmula de los criterios de selección de alternativas del PIDE».

Tres piezas, cada una con lo que ya calcula el conversor (la IA decide, lo normado calcula):

- Demostraciones del coordinador (RF-124): las obras de las carteras de PIDE (episodios ``pide_aprobado`` y
  ``pide_anterior`` de la 116:RF-15) dicen qué familias de obra lleva cada alimentador en cada año: la decisión del
  coordinador por SET o área, no la de la política por elemento, que solo imita lo medido en DIgSILENT (114:RF-56). Una
  cartera de referencia (la alternativa descartada) no enseña. La métrica de reproducción mide cuánto de la cartera
  aprobada propone el agente, como la 072 T34.
- Diagnóstico (RF-125): la etiqueta de cada caso («Sin proyecto», «Cargas nuevas», «Con proyecto») es el diagnóstico del
  PIDE (``pide.diagnosticar``, art. 8.5) sobre el flujo del motor: cada problema con su causa y las alternativas que la
  resuelven (``pide.ALTERNATIVAS_POR_CAUSA``). El agente aprende a predecirlo y se mide su exactitud por causa.
- Recompensa de «Con proyecto» (RF-126): las obras que propone el agente se ordenan con los criterios de selección de
  alternativas del PIDE (``pide_economia.priorizar``, art. 15, sobre la evaluación del art. 14): la elegida por la norma
  vale 1; otra que cumple, su puntaje frente al de la elegida; una descartada (no cumple la norma, o una ampliación con
  VAN privado negativo), −1.
"""
from __future__ import annotations

import json
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

from ..aplicacion.pide import ALTERNATIVAS_POR_CAUSA, Problema, diagnosticar
from ..aplicacion.pide_economia import Candidata, priorizar
from ..dominio.antecedentes import CAUSAS_DE_FAMILIA, FAMILIA_DESCONOCIDA, familia_de_obra, normalizar_alimentador

ESQUEMA_DEMOSTRACION = 'convertersmartgrid-coordinador-pide-v1'
#: 114:RF-124: cuánto enseña cada cartera según su rol en el catálogo de antecedentes (116:RF-15). La referencia (la
#: alternativa descartada, una plantilla de otra empresa) no enseña: no es lo que se aprobó.
PESO_POR_ETIQUETA = {'pide_aprobado': 1.0, 'pide_anterior': 0.5}
#: 114:RF-125: los casos que diagnostica el agente, los mismos del cuadre y el diagnóstico del conversor (091:RF-39,
#: RF-40) y de los estudios (037).
CASOS_DIAGNOSTICO = ('Sin proyecto', 'Cargas nuevas', 'Con proyecto')


def _anio(episodio: Mapping[str, Any]) -> int | None:
    anio = episodio.get('anio_casos')
    if isinstance(anio, int):
        return anio
    anios = ((episodio.get('elegida') or {}).get('anios') or [])
    return anios[0] if anios and isinstance(anios[0], int) else None


def demostraciones_de_coordinador(episodios: Iterable[Mapping[str, Any]]
                                  ) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """114:RF-124: de los episodios de cartera de PIDE, por alimentador y año, las familias de obra elegidas con su
    inversión, su peso y las causas del diagnóstico que resuelven (``CAUSAS_DE_FAMILIA``); y la cuenta de lo que no
    entró, con su motivo. Un episodio medido (``motor_nativo``) no es de aquí: lo imita la política por elemento."""
    salida: list[dict[str, Any]] = []
    cuenta = {'demostraciones': 0, 'otras_etiquetas': 0, 'sin_alimentador': 0, 'sin_anio': 0, 'sin_familia': 0}
    for ep in episodios:
        etiqueta = (ep.get('procedencia') or {}).get('etiqueta')
        peso = PESO_POR_ETIQUETA.get(str(etiqueta))
        if ep.get('tipo') != 'obras' or ep.get('resultado') != 'con_obra' or peso is None:
            cuenta['otras_etiquetas'] += 1
            continue
        alimentadores = normalizar_alimentador(ep.get('alimentador'))
        if not alimentadores:
            cuenta['sin_alimentador'] += 1
            continue
        anio = _anio(ep)
        if anio is None:
            cuenta['sin_anio'] += 1
            continue
        elegida = ep.get('elegida') or {}
        familias = sorted({str(o.get('familia') or familia_de_obra(o.get('nombre'))) for o in elegida.get('obras') or []}
                          - {FAMILIA_DESCONOCIDA, '', 'None'})
        if not familias:
            cuenta['sin_familia'] += 1
            continue
        causas = sorted(set().union(*(CAUSAS_DE_FAMILIA.get(f, frozenset()) for f in familias)))
        salida.append({'schema': ESQUEMA_DEMOSTRACION, 'empresa': (ep.get('separacion') or {}).get('empresa'),
                       'proyecto': ep.get('proyecto'), 'alimentador': alimentadores[0], 'anio': anio,
                       'familias': familias, 'causas': causas, 'inversion': elegida.get('inversion'),
                       'etiqueta': etiqueta, 'peso': peso, 'cita': dict(ep.get('cita') or {})})
        cuenta['demostraciones'] += 1
    return salida, cuenta


#: 114:RF-124: la familia de obra del PIDE que tiene escalón en los entornos de los agentes (``madrl_obras`` y
#: ``masac_entorno``). Las demás (SET nueva, transformador de potencia, alimentador nuevo…) no son una acción del
#: alimentador: se cuentan, no enseñan.
TIPO_DE_FAMILIA = {'bancos': 'banco', 'reguladores': 'regulador', 'cambio_seccion': 'seccion',
                   'remodelacion': 'seccion', 'nueva_terna': 'terna',
                   # 114:RF-149 (usuario, 2026-12-15: «la escalera debe tener todas las obras de otros PIDE»): las dos
                   # familias de las carteras con escalón en ``escalera-v1`` que no enseñaban.
                   'transferencia': 'transferencia', 'cambio_tension': 'nivel'}
FICHERO_DEMOSTRACIONES = 'demostraciones.jsonl'


def leer_demostraciones_coordinador(carpeta: Any) -> tuple[list[dict[str, Any]], list[str]]:
    """114:RF-124: las demostraciones del coordinador que dejó el paquete en ``carpeta`` (``coordinador/`` de
    ``entrenar_colab``). Sin carpeta o sin fichero, ninguna y se dice; una fila de otro esquema, un error: entrenar con
    filas que no se entienden enseñaría otra cosa sin decirlo."""
    ruta = Path(carpeta) / FICHERO_DEMOSTRACIONES
    if not ruta.is_file():
        return [], [f'sin demostraciones del coordinador en {Path(carpeta).name}']
    filas = []
    for i, linea in enumerate(ruta.read_text(encoding='utf-8').splitlines(), 1):
        if not linea.strip():
            continue
        fila = json.loads(linea)
        if fila.get('schema') != ESQUEMA_DEMOSTRACION:
            raise ValueError(f'{ruta.name}, fila {i}: esquema {fila.get("schema")!r}, no {ESQUEMA_DEMOSTRACION}')
        filas.append(fila)
    return filas, []


def prior_de_tipos(demostraciones: Iterable[Mapping[str, Any]]) -> tuple[dict[str, float], dict[str, Any]]:
    """114:RF-124: qué escalón de obra eligen las carteras de PIDE, pesado por cartera (``peso``), como reparto sobre los
    tipos de acción del entorno (:data:`TIPO_DE_FAMILIA`). Es la decisión del coordinador por SET o área (qué clase de
    obra), no la de la política por elemento (RF-56): los alimentadores de las carteras no son los de la red que se
    entrena. Devuelve el reparto y la cuenta de lo que no tiene escalón."""
    suma: dict[str, float] = {}
    sin_accion: dict[str, int] = {}
    n = 0
    for d in demostraciones:
        n += 1
        peso = float(d.get('peso') or 0.0)
        for f in d.get('familias') or []:
            tipo = TIPO_DE_FAMILIA.get(str(f))
            if tipo is None:
                sin_accion[str(f)] = sin_accion.get(str(f), 0) + 1
            elif peso > 0:
                suma[tipo] = suma.get(tipo, 0.0) + peso
    total = sum(suma.values())
    reparto = {t: v / total for t, v in sorted(suma.items())} if total else {}
    return reparto, {'demostraciones': n, 'familias_sin_accion': dict(sorted(sin_accion.items()))}


def _pares(cartera: Iterable[Mapping[str, Any]]) -> dict[tuple[str, str], list[int]]:
    pares: dict[tuple[str, str], list[int]] = {}
    for d in cartera:
        alims = normalizar_alimentador(d.get('alimentador'))
        if not alims:
            continue
        familias = d.get('familias') or ([d['familia']] if d.get('familia') else [])
        for f in familias:
            pares.setdefault((alims[0], str(f)), []).append(int(d.get('anio') or 0))
    return pares


def reproduccion_de_cartera(propuesta: Iterable[Mapping[str, Any]], aprobada: Iterable[Mapping[str, Any]], *,
                            tolerancia_anios: int = 1) -> dict[str, Any]:
    """114:RF-124 (072 T34): cuánto de la cartera aprobada reproduce el agente, por alimentador y familia de obra:
    precisión, exhaustividad y F1, y de las coincidencias, cuántas caen en su año (con ``tolerancia_anios``). Lo que
    sobra y lo que falta se listan para explicar cada diferencia."""
    p, a = _pares(propuesta), _pares(aprobada)
    comunes = sorted(set(p) & set(a))
    precision = len(comunes) / len(p) if p else 0.0
    exhaustividad = len(comunes) / len(a) if a else 0.0
    f1 = 2 * precision * exhaustividad / (precision + exhaustividad) if precision + exhaustividad else 0.0
    en_su_anio = sum(1 for k in comunes if any(abs(x - y) <= tolerancia_anios for x in p[k] for y in a[k]))
    return {'precision': precision, 'exhaustividad': exhaustividad, 'f1': f1,
            'en_su_anio': en_su_anio / len(comunes) if comunes else 0.0, 'coinciden': len(comunes),
            'sobran': sorted(set(p) - set(a)), 'faltan': sorted(set(a) - set(p))}


def lectura_del_flujo(tensiones: Mapping[str, float], *, kv: Mapping[str, float],
                      lineas: Mapping[str, float] | None = None, transformadores: Mapping[str, float] | None = None,
                      sin_tension: Iterable[str] = ()) -> dict[str, Any]:
    """114:RF-125: el flujo de un caso (del motor abierto o de DIgSILENT) con la forma que lee ``pide.diagnosticar``: la
    tensión de cada barra con su tensión nominal, la cargabilidad de cada línea y transformador y las barras sin
    tensión. No decide nada: solo cambia la forma."""
    return {'topologia': {'barras': {b: {'kv': kv.get(b)} for b in tensiones}},
            'flujo': {'tensiones': {'valores': dict(tensiones), 'sin_tension': list(sin_tension)},
                      'cargabilidad': {'valores': {'lineas': dict(lineas or {}),
                                                   'transformadores': dict(transformadores or {})}}}}


def ejemplo_de_diagnostico(caso: str, lectura: Mapping[str, Any], limites: Mapping[str, float]) -> dict[str, Any]:
    """114:RF-125: el ejemplo supervisado de un caso: sus problemas con la causa que da el diagnóstico del PIDE y las
    alternativas que la resuelven. ``limites`` son los de la norma y el perfil (``tension_min_pu``, ``tension_max_pu``,
    ``cargabilidad_max_pct`` y ``transformador_max_pct``)."""
    if caso not in CASOS_DIAGNOSTICO:
        raise ValueError(f'caso «{caso}» desconocido: {", ".join(CASOS_DIAGNOSTICO)}')
    problemas = diagnosticar(lectura, tension_min_pu=float(limites['tension_min_pu']),
                             tension_max_pu=float(limites['tension_max_pu']),
                             cargabilidad_max_pct=float(limites['cargabilidad_max_pct']),
                             transformador_max_pct=limites.get('transformador_max_pct'))
    return {'caso': caso, **etiquetas_de_diagnostico(problemas)}


def etiquetas_de_diagnostico(problemas: Iterable[Problema]) -> dict[str, Any]:
    """114:RF-125: por causa, los elementos que la tienen, y las alternativas del PIDE que la resuelven."""
    causas: dict[str, list[str]] = {}
    for pr in problemas:
        causas.setdefault(pr.causa, []).append(pr.elemento)
    return {'causas': {c: sorted(set(e)) for c, e in sorted(causas.items())},
            'alternativas': sorted({a for c in causas for a in ALTERNATIVAS_POR_CAUSA.get(c, ())})}


def exactitud_del_diagnostico(predicho: Mapping[str, Iterable[str]], etiquetas: Mapping[str, Iterable[str]]
                              ) -> dict[str, Any]:
    """114:RF-125: la exactitud del diagnóstico del agente frente al del PIDE, por causa (precisión, exhaustividad y
    F1 de los elementos) y su media; una causa que el agente no ve, o que inventa, cuenta como cero.

    Una causa sin elementos en los dos lados no cuenta: una cabeza multietiqueta devuelve todas las causas, las vacías
    también, y un diagnóstico perfecto sacaba menos de 1 (``{'sobretension': []}`` frente a ``{}`` daba 0)."""
    por_causa: dict[str, dict[str, float]] = {}
    for causa in sorted(set(predicho) | set(etiquetas)):
        p, e = set(predicho.get(causa) or ()), set(etiquetas.get(causa) or ())
        if not p and not e:
            continue
        comunes = len(p & e)
        prec = comunes / len(p) if p else 0.0
        exh = comunes / len(e) if e else 0.0
        por_causa[causa] = {'precision': prec, 'exhaustividad': exh,
                            'f1': 2 * prec * exh / (prec + exh) if prec + exh else 0.0}
    media = sum(x['f1'] for x in por_causa.values()) / len(por_causa) if por_causa else 1.0
    return {'por_causa': por_causa, 'f1_medio': media}


#: 113:RF-126: los nombres de los tres casos tal como los nombra ``tools/pide_pf.py`` en el diagnóstico de cada año.
CASO_DE_ROL = {'sin': 'Sin proyecto', 'cargas': 'Cargas nuevas', 'con': 'Con proyecto'}


def lectura_compacta(lectura: Mapping[str, Any]) -> dict[str, Any]:
    """113:RF-125: de la lectura de un caso, solo lo que lee ``pide.diagnosticar``: tensiones, barras sin tensión,
    cargabilidad y la tensión nominal de cada barra. Ni el nombre de las barras (es el del proyecto: «SED…», clientes)
    ni el balance por alimentador (sus claves son nombres de alimentador), que no se pueden sacar con seudónimos."""
    flujo = lectura.get('flujo') or {}
    tensiones = flujo.get('tensiones') or {}
    barras = (lectura.get('topologia') or {}).get('barras') or {}
    valores = dict(tensiones.get('valores') or {})
    carga = (flujo.get('cargabilidad') or {}).get('valores') or {}
    return lectura_del_flujo(valores, kv={b: (barras.get(b) or {}).get('kv') for b in valores},
                             lineas=carga.get('lineas'), transformadores=carga.get('transformadores'),
                             sin_tension=tensiones.get('sin_tension') or ())


def fila_de_candidata(c: Candidata) -> dict[str, Any]:
    """113:RF-126: la candidata con su evaluación del art. 14 y sus criterios del art. 15.3, sin lo que ``priorizar``
    anota después (puntaje, descarte), para que Colab la vuelva a priorizar con el mismo código (:func:`candidata_de`).
    Los avisos de la evaluación no van: citan obras y alimentadores por su nombre."""
    ev = c.evaluacion
    return {'codigo': c.codigo, 'alternativa': c.alternativa, 'problema': c.problema, 'cumple_norma': c.cumple_norma,
            'criterios': dict(c.criterios), 'costo_elevado': c.costo_elevado,
            'evaluacion': {'ci': ev.ci, 'regulada': dict(ev.regulada or {}),
                           'privada': dict(ev.privada) if ev.privada is not None else None,
                           'indicadores': dict(ev.indicadores or {}), 'sin_tipo_de_cambio': ev.sin_tipo_de_cambio}}


def candidata_de(fila: Mapping[str, Any]) -> Candidata:
    """113:RF-126: la candidata de una :func:`fila_de_candidata`, nueva en cada llamada (``priorizar`` la anota)."""
    from ..aplicacion.pide_economia import Evaluacion
    ev = dict(fila['evaluacion'])
    return Candidata(str(fila['codigo']), str(fila['alternativa']), str(fila['problema']), bool(fila['cumple_norma']),
                     Evaluacion(ev.get('ci'), dict(ev.get('regulada') or {}),
                                dict(ev['privada']) if ev.get('privada') is not None else None,
                                dict(ev.get('indicadores') or {}), [], bool(ev.get('sin_tipo_de_cambio'))),
                     dict(fila.get('criterios') or {}), costo_elevado=fila.get('costo_elevado'))


def recompensa_por_criterio_pide(candidatas: Sequence[Candidata], elegidas_del_agente: Mapping[str, str],
                                 pesos: Mapping[str, float]) -> dict[str, Any]:
    """114:RF-126: la recompensa de las obras que propone el agente en «Con proyecto», con los criterios de selección
    de alternativas del PIDE (``pide_economia.priorizar``, art. 15).

    ``candidatas`` son todas las alternativas de cada problema (las del agente y las de la escalera), con su evaluación
    del art. 14; ``elegidas_del_agente``, la que eligió el agente para cada problema. ``priorizar`` anota en cada
    candidata su puntaje, su descarte y si queda sobredimensionada: se le pasan candidatas propias de esta llamada."""
    orden = priorizar(list(candidatas), pesos)
    por_codigo = {c.codigo: c for c in orden}
    elegida_norma: dict[str, Candidata] = {}
    for c in orden:
        if not c.descartada and c.problema not in elegida_norma:
            elegida_norma[c.problema] = c
    detalle: dict[str, dict[str, Any]] = {}
    for problema, codigo in sorted(elegidas_del_agente.items()):
        c = por_codigo.get(codigo)
        if c is None or c.problema != problema:
            raise ValueError(f'la elegida «{codigo}» no es una candidata del problema «{problema}»')
        norma = elegida_norma.get(problema)
        if c.descartada:
            valor, motivo = -1.0, c.descartada
        elif norma is not None and norma.codigo == c.codigo:
            valor, motivo = 1.0, 'la elegida por los criterios del PIDE'
        else:
            base = norma.puntaje if norma is not None else 0.0
            valor = min(c.puntaje / base, 0.999) if base > 0 else 0.0
            motivo = ('sobredimensionada frente a la elegida' if c.sobredimensionada
                      else 'cumple, con menor puntaje que la elegida')
        detalle[problema] = {'elegida_agente': codigo, 'elegida_norma': norma.codigo if norma else None,
                             'valor': valor, 'motivo': motivo, 'puntaje': c.puntaje}
    media = sum(d['valor'] for d in detalle.values()) / len(detalle) if detalle else 0.0
    return {'por_problema': detalle, 'media': media}


#: 113:RF-125, RF-126: los ficheros del paquete con lo del PIDE (``entrenar_colab``: ``pide/``).
FICHERO_DIAGNOSTICOS = 'diagnosticos.jsonl'
FICHERO_CANDIDATAS = 'candidatas.json'
#: Uno de cada tantos ejemplos se aparta para medir la exactitud del diagnóstico aprendido (determinista).
CADA_VALIDACION = 5
_BAJA = ('caida_de_tension', 'factor_de_potencia', 'transformador_sobrecargado')


def _umbral(malos: list[float], buenos: list[float], *, bajo: bool) -> float | None:
    """El punto medio entre el peor valor que cumple y el mejor que no; sin uno de los dos lados, ``None``."""
    if not malos or not buenos:
        return None
    return (max(malos) + min(buenos)) / 2 if bajo else (min(malos) + max(buenos)) / 2


def aprender_limites(ejemplos: Sequence[Mapping[str, Any]]) -> dict[str, float | None]:
    """113:RF-125: los límites que separan lo que el diagnóstico del PIDE marcó de lo que no, aprendidos de los
    ejemplos: la tensión mínima y máxima de las barras y la cargabilidad de las líneas. Es la parte del diagnóstico que
    el agente aprende de los datos; lo demás (la causa de cada problema) es la regla del conversor."""
    bajas, sobre, normales, lineas_malas, lineas_buenas = [], [], [], [], []
    for e in ejemplos:
        flujo = e['lectura']['flujo']
        marcadas = {x for c in _BAJA for x in (e.get('causas') or {}).get(c, ())}
        sobretension = set((e.get('causas') or {}).get('sobretension', ()))
        for barra, v in (flujo['tensiones']['valores'] or {}).items():
            (bajas if barra in marcadas else sobre if barra in sobretension else normales).append(float(v))
        conductor = set((e.get('causas') or {}).get('conductor_insuficiente', ()))
        for linea, pct in ((flujo['cargabilidad']['valores'] or {}).get('lineas') or {}).items():
            (lineas_malas if linea in conductor else lineas_buenas).append(float(pct))
    return {'tension_min_pu': _umbral(bajas, normales, bajo=True),
            'tension_max_pu': _umbral(sobre, normales, bajo=False),
            'cargabilidad_max_pct': _umbral(lineas_malas, lineas_buenas, bajo=False)}


def lo_del_pide_del_paquete(carpeta: Any) -> dict[str, Any]:
    """113:RF-125, RF-126: lo que el entrenamiento aprende de ``pide/`` del paquete y lo que deja medido para la puerta.

    - Diagnóstico: aprende los límites con los ejemplos de entrenamiento (:func:`aprender_limites`) y mide la exactitud
      de su diagnóstico (:func:`exactitud_del_diagnostico`) con uno de cada :data:`CADA_VALIDACION`, que no ve.
    - Candidatas: la elegida por los criterios del PIDE de cada problema (``priorizar``, el código del equipo), que es
      la que vale 1 en la recompensa de «Con proyecto» (:func:`recompensa_por_criterio_pide`).

    Sin carpeta o sin ficheros no se usa y se dice por qué: el paquete sale sin esa parte (113:RF-127)."""
    if carpeta is None or not Path(carpeta).is_dir():
        return {'usado': False, 'motivo': 'el paquete no trae lo del PIDE'}
    carpeta = Path(carpeta)
    salida: dict[str, Any] = {'usado': True}
    ruta = carpeta / FICHERO_DIAGNOSTICOS
    ejemplos = [json.loads(x) for x in ruta.read_text(encoding='utf-8').splitlines() if x.strip()] \
        if ruta.is_file() else []
    if ejemplos:
        validacion = ejemplos[CADA_VALIDACION - 1::CADA_VALIDACION]
        entrenamiento = [e for i, e in enumerate(ejemplos) if (i + 1) % CADA_VALIDACION] or ejemplos
        limites = aprender_limites(entrenamiento)
        medidos = []
        for e in validacion:
            usados = {'tension_min_pu': limites['tension_min_pu'] or 0.0,
                      'tension_max_pu': limites['tension_max_pu'] or float('inf'),
                      'cargabilidad_max_pct': limites['cargabilidad_max_pct'] or float('inf'),
                      'transformador_max_pct': None}
            predicho = etiquetas_de_diagnostico(diagnosticar(e['lectura'], **usados))['causas']
            medidos.append(exactitud_del_diagnostico(predicho, e.get('causas') or {})['f1_medio'])
        salida['diagnostico'] = {'ejemplos': len(ejemplos), 'validacion': len(validacion), 'limites': limites,
                                 'f1_medio': sum(medidos) / len(medidos) if medidos else None}
    else:
        salida['diagnostico'] = {'ejemplos': 0, 'motivo': 'sin ejemplos de diagnóstico en el paquete'}
    ruta = carpeta / FICHERO_CANDIDATAS
    datos = json.loads(ruta.read_text(encoding='utf-8')) if ruta.is_file() else {}
    filas = list(datos.get('candidatas') or [])
    if filas:
        orden = priorizar([candidata_de(f) for f in filas], dict(datos.get('pesos') or {}))
        elegidas: dict[str, str] = {}
        for c in orden:
            if not c.descartada:
                elegidas.setdefault(c.problema, c.codigo)
        salida['candidatas'] = {'candidatas': len(filas), 'problemas': len({f['problema'] for f in filas}),
                                'elegidas_por_la_norma': elegidas}
    else:
        salida['candidatas'] = {'candidatas': 0, 'motivo': 'sin candidatas del PIDE en el paquete'}
    return salida

def lineas_del_pide(r: Mapping[str, Any]) -> list[str]:
    """113:RF-125 a RF-127: lo que dice el registro del entrenamiento de lo aprendido del PIDE, o por qué no se usó."""
    if not r.get('usado'):
        return [f"PIDE: no se usa ({r.get('motivo')})"]
    d, c = r.get('diagnostico') or {}, r.get('candidatas') or {}
    if d.get('ejemplos'):
        f1 = d.get('f1_medio')
        diag = (f"PIDE: diagnóstico aprendido con {d['ejemplos'] - d['validacion']} ejemplos; F1 medio "
                + (f'{f1:.3f}' if f1 is not None else 'sin medir') + f" en {d['validacion']} apartados")
    else:
        diag = f"PIDE: {d.get('motivo')}"
    cand = (f"PIDE: {c['candidatas']} candidatas de {c['problemas']} problemas, con la elegida por los criterios del "
            'PIDE' if c.get('candidatas') else f"PIDE: {c.get('motivo')}")
    return [diag, cand]
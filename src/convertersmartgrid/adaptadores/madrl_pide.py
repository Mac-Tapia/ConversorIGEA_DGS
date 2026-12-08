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

from collections.abc import Iterable, Mapping, Sequence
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

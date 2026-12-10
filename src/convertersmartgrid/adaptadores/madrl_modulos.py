"""Las carteras de los agentes en los módulos normados del PIDE, el PIT y el VAD; al VNR, solo avisos (114 T54, RF-120).

Usuario, 2026-12-07: «tienen que ser los MADRL los que hagan los módulos de PIDE, VAD, VNR, PIT». Con la regla de la
arquitectura elegida ese día, «la IA decide y lo normado calcula»: el agente propone la cartera (qué obra, dónde y en
qué año) y los módulos que ya existen la calculan y la comprueban con su norma. Ninguna cifra del agente llega a un
entregable: su costo es el de su entorno (pesos del modo sombra, costos de la escalera) y no el del módulo estándar ni
el de la metodología del entregable.

- PIDE: las obras que propone se ordenan con los criterios de selección de alternativas (``madrl_pide.
  recompensa_por_criterio_pide`` sobre ``pide_economia.priorizar``, RF-126) junto con las de la escalera.
- PIT: cada alternativa del agente (sus ``cambios`` del catálogo, ``modulos_estandar.cambio_pit``) se evalúa con
  ``pit.alternativas.evaluar``, que la mide en todos los años y la valora con las tablas vigentes; lo que el agente
  traiga como cifra (inversión, costo, valor presente) se quita y se dice.
- VAD: la cartera por años entra como obras con su año de entrada (``ObraPorAnio``) costeadas con el módulo estándar de
  su clase (``modulos_estandar.costear_obras``), y la anualidad la calcula ``vad.pide_vad.anualidad_por_anio`` con la
  tasa y la vida útil del registro. Una obra sin módulo queda como hueco nombrado (costo ``None``), nunca con la cifra
  del agente.
- VNR: el VNR se valora con su Guía (108:RF-20 a RF-25), con lo que hay en servicio. Una obra que el agente propone no
  está en servicio: el VNR solo recibe el aviso de que existe, sin ningún costo.
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from typing import Any

__all__ = ['CLAVES_DE_DINERO', 'MadrlModulosError', 'al_pide', 'al_pit', 'al_vad', 'avisos_al_vnr',
           'cartera_a_los_modulos', 'cartera_del_agente', 'elegidas_de_la_cartera', 'sin_cifras_del_agente']

#: Las claves que llevan dinero en lo que propone un agente: ninguna pasa a un módulo normado.
CLAVES_DE_DINERO = frozenset({'costo', 'costos', 'inversion', 'capex', 'oym', 'coym', 'valor_presente', 'vp', 'vnr',
                              'monto', 'precio', 'anualidad', 'costo_unitario'})


class MadrlModulosError(ValueError):
    """Una cartera del agente que no se puede llevar a un módulo (sin año, sin obras, con dinero en un aviso)."""


def sin_cifras_del_agente(propuesta: Any) -> tuple[Any, list[str]]:
    """La propuesta sin las cifras de dinero que traiga el agente, a cualquier profundidad, y la ruta de cada una."""
    quitadas: list[str] = []

    def limpiar(x: Any, ruta: str) -> Any:
        if isinstance(x, Mapping):
            salida = {}
            for k, v in x.items():
                # El ``costo`` de un cambio del PIT (``modulos_estandar.cambio_pit``) no es dinero: es el módulo del
                # catálogo oficial ({codigo, cantidad, unidad, zona}) con el que el PIT calcula la inversión. Quitarlo
                # dejaba la alternativa sin inversión (09-12, ``test_114_rf120_el_pit_evalua…``); se queda, sin las
                # cifras que el agente le haya puesto dentro.
                if str(k).casefold() in CLAVES_DE_DINERO and not (isinstance(v, Mapping) and 'codigo' in v):
                    quitadas.append(f'{ruta}{k}')
                    continue
                salida[k] = limpiar(v, f'{ruta}{k}.')
            return salida
        if isinstance(x, (list, tuple)):
            return type(x)(limpiar(v, f'{ruta}{i}.') for i, v in enumerate(x))
        return x

    return limpiar(propuesta, ''), quitadas


def cartera_del_agente(entorno: Any) -> list[dict[str, Any]]:
    """Las obras que el agente puso en un episodio por años (``madrl_anios.EntornoAnios`` ya jugado): las vinculantes no
    son suyas (114:RF-130). Cada una con su año de servicio (el siguiente al que la puso, como ``Heredada.en_red``), su
    clase, su elemento, su cantidad (módulos del banco, km de la sección o la terna) y, aparte, su cifra en el entorno."""
    from .madrl_recompensa import cantidad_de

    if not getattr(entorno, 'por_anio', None):
        raise MadrlModulosError('el episodio no se jugó: no hay cartera que llevar a los módulos')
    cartera = []
    for h in entorno.heredadas:
        if not h.es_obra or h.vinculante:
            continue
        cartera.append({'anio_servicio': int(h.anio_entrada) + 1, 'agente': h.agente, 'tipo': h.accion.tipo,
                        'escalon': h.accion.escalon, 'elemento': h.accion.elemento, 'cantidad': cantidad_de(h),
                        'modulo': h.accion.modulo, 'del_agente': {'costo': h.accion.costo * h.modulos}})
    return cartera


def elegidas_de_la_cartera(cartera: Iterable[Mapping[str, Any]], candidatas: Sequence[Any]
                           ) -> tuple[dict[str, str], list[str]]:
    """La alternativa que eligió el agente en cada problema del PIDE: la candidata del mismo alimentador (el problema
    es ``<alimentador>:<causa>``) y de la misma alternativa de la escalera que su obra (``escalera_optima.ALTERNATIVA``
    del escalón). Una obra sin candidata que le corresponda no se asigna a otra: se dice."""
    from ..aplicacion.escalera_optima import ALTERNATIVA

    elegidas: dict[str, str] = {}
    avisos: list[str] = []
    for x in cartera:
        codigo = str(x['agente']).split(':', 1)[-1]
        alternativa = ALTERNATIVA.get(str(x.get('escalon') or ''))
        suya = next((c for c in candidatas if str(c.problema).split(':', 1)[0] == codigo
                     and c.alternativa == alternativa and c.problema not in elegidas), None)
        if suya is None:
            avisos.append(f"{x['tipo']} en {x['elemento']} ({x['agente']}): ninguna candidata del PIDE de "
                          f'{codigo} con esa alternativa')
            continue
        elegidas[suya.problema] = suya.codigo
    return elegidas, avisos


def cartera_a_los_modulos(entorno: Any, candidatas: Sequence[Any] = (), pesos: Mapping[str, float] | None = None
                          ) -> dict[str, Any]:
    """114:RF-120, RF-126: la cartera de un episodio por años ya jugado, llevada a lo que se puede calcular sin más
    datos: el PIDE la ordena con sus criterios (si hay candidatas de su diagnóstico) y el VNR recibe sus avisos.

    El PIT y el VAD piden su registro, sus tablas y su catálogo (``al_pit``, ``al_vad``): quien los tenga los llama con
    esta misma cartera. ``priorizar`` anota en cada candidata su puntaje: se le pasan copias.
    """
    import copy

    cartera = cartera_del_agente(entorno)
    salida: dict[str, Any] = {'cartera': cartera, 'vnr': avisos_al_vnr(cartera), 'avisos': []}
    if not candidatas:
        salida['avisos'].append('sin candidatas del diagnóstico del PIDE: la cartera no se ordena con sus criterios')
        return salida
    elegidas, avisos = elegidas_de_la_cartera(cartera, candidatas)
    salida['avisos'] += avisos
    if elegidas:
        salida['pide'] = al_pide([copy.deepcopy(c) for c in candidatas], elegidas, pesos or {})
    return salida


def al_pide(candidatas: Sequence[Any], elegidas_del_agente: Mapping[str, str], pesos: Mapping[str, float]
            ) -> dict[str, Any]:
    """PIDE: las obras del agente con los criterios de selección del PIDE (RF-126), con las de la escalera."""
    from .madrl_pide import recompensa_por_criterio_pide

    return {'modulo': 'pide', **recompensa_por_criterio_pide(candidatas, elegidas_del_agente, pesos)}


def al_pit(red: Any, alternativas: Iterable[Mapping[str, Any]], demanda: Mapping[int, Mapping[str, tuple]],
           anios: Iterable[int], registro: Any, tablas: Mapping[str, Any], **opciones: Any) -> dict[str, Any]:
    """PIT: las alternativas del agente medidas y valoradas por ``pit.alternativas.evaluar``; sus cifras, fuera."""
    from .pit.alternativas import evaluar

    limpias, quitadas = [], []
    for i, alt in enumerate(alternativas):
        limpia, q = sin_cifras_del_agente(alt)
        if not limpia.get('nombre'):
            raise MadrlModulosError(f'la alternativa {i + 1} del agente no tiene nombre')
        limpias.append(limpia)
        quitadas += [f"{limpia['nombre']}: {x}" for x in q]
    comparacion = evaluar(red, limpias, demanda, anios, registro, tablas, **opciones)
    avisos = [f'cifra del agente descartada (la calcula el PIT): {x}' for x in quitadas]
    return {'modulo': 'pit', 'comparacion': comparacion, 'avisos': avisos}


def al_vad(registro: Any, cartera: Iterable[Mapping[str, Any]], catalogo: Any, *, anio_base: int, anios: int,
           nivel_de: Mapping[str, str] | None = None, **opciones: Any) -> dict[str, Any]:
    """VAD: la cartera por años como obras con su año de entrada, costeadas con el módulo estándar de su clase, y la
    anualidad del registro (``anualidad_por_anio``). ``nivel_de``: el nivel del VAD de cada agente, si el estudio los
    distingue."""
    from ..aplicacion.modulos_estandar import ModuloFueraDeCatalogo, costear_obras
    from ..aplicacion.vad.pide_vad import anualidad_por_anio
    from ..dominio.obra_por_anio import ObraPorAnio

    obras, huecos, descartadas = [], [], []
    for x in cartera:
        nombre = f"{x['agente']} {x['tipo']} {x['elemento']}"
        k = int(x['anio_servicio']) - int(anio_base)
        if k < 0:
            raise MadrlModulosError(f'la obra «{nombre}» entra en {x["anio_servicio"]}, antes del año base {anio_base}')
        if x.get('del_agente'):
            descartadas.append(nombre)
        costo = None
        try:
            v = costear_obras(catalogo, [(x['tipo'], float(x['cantidad']), nombre)])
            if v['valorados']:
                costo = float(sum(float(e['costo']) for e in v['valorados']))
            else:
                huecos.append(f'{nombre}: ' + '; '.join(str(e.get('motivo')) for e in v['sin_costo']))
        except ModuloFueraDeCatalogo as exc:
            huecos.append(f'{nombre}: {exc}')
        obras.append(ObraPorAnio(obra=nombre, anio_entrada=k, costo=costo, alimentador=str(x['agente']),
                                 nivel=(nivel_de or {}).get(str(x['agente']), '')))
    anualidad = anualidad_por_anio(registro, obras, anios=int(anios), anio_base=int(anio_base), **opciones)
    avisos = [f'sin costo del módulo estándar (hueco, no la cifra del agente): {h}' for h in huecos]
    if descartadas:
        avisos.append(f'{len(descartadas)} cifras del agente descartadas: el costo es el del módulo estándar')
    return {'modulo': 'vad', 'obras': obras, 'anualidad': anualidad, 'avisos': avisos}


def avisos_al_vnr(cartera: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """VNR: un aviso por obra propuesta, sin ningún costo. El VNR valora lo que está en servicio con su Guía; una
    propuesta del agente no lo está y su cifra no es la de la Guía."""
    avisos = []
    for x in cartera:
        aviso = {'modulo': 'vnr', 'tipo': 'aviso', 'anio_servicio': int(x['anio_servicio']), 'agente': str(x['agente']),
                 'obra': str(x['tipo']), 'elemento': str(x['elemento']),
                 'texto': (f"obra propuesta por el agente: {x['tipo']} en {x['elemento']} ({x['agente']}), en servicio "
                           f"desde {x['anio_servicio']}; el VNR la valora con su Guía solo cuando esté en servicio")}
        _limpio, quitadas = sin_cifras_del_agente(aviso)
        if quitadas:
            raise MadrlModulosError(f'un aviso al VNR no lleva costos: {quitadas}')
        avisos.append(aviso)
    return avisos


def evaluar_por_anios(carpeta: Any, crear_entorno: Any, politicas: Mapping[str, Any], *, semilla: int,
                      recompensa: Mapping[str, Any] | None = None, candidatas: Sequence[Any] = (),
                      pesos: Mapping[str, float] | None = None, carpeta_frente: Any = None) -> dict[str, Any]:
    """114:RF-115, RF-116, RF-118 y RF-120: cada política (y la escalera del conversor, la referencia) juega un episodio
    por años en el arnés de hilos, con su registro; de cada una, su recompensa vectorial con la cadena de costos de la
    escalera (si se dan los costos) y su cartera llevada a los módulos. El frente de Pareto de las que tienen recompensa
    queda junto a la política (``carpeta_frente``).

    ``crear_entorno`` da un ``madrl_anios.EntornoAnios`` nuevo; ``recompensa``: ``costos``, ``precios`` (``moneda``,
    ``energia_perdidas_mwh``, ``ens_mwh``), ``tasa``, ``coym_pct`` y ``horas_perdidas``. Lo que falte (un costo, un
    precio) se dice con lo que falta y nunca se supone: esa política se queda sin recompensa. Si el registro ya tenía el
    episodio, el arnés no lo repite y aquí se vuelve a jugar sin registrar, solo para leer su cartera.
    """
    from pathlib import Path

    from ..dominio import recompensa_vectorial as rv
    from .arnes_agentes import Arnes, ReglaComoPolitica, Trabajo, entorno_recordado, semilla_de
    from .madrl_anios import jugar_anios
    from .madrl_recompensa import guardar_frente, recompensa_del_episodio

    def escalera(agente: str, _o: Any, m: Any) -> int:
        # La misma regla que ``madrl_anios.escalera_por_anios``: el escalón abierto de cada alimentador (los agentes de
        # ``masac_entorno`` se llaman «alimentador:<código>»); SET y sistema, nada.
        return 1 if str(agente).split(':', 1)[0] == 'alimentador' and len(m) > 1 and m[1] else 0

    creados: dict[str, list[Any]] = {}
    trabajos = []
    todas = {'escalera': ReglaComoPolitica('escalera_por_anios', escalera), **dict(politicas)}
    for nombre, politica in todas.items():
        crear, creados[nombre] = entorno_recordado(crear_entorno)
        trabajos.append(Trabajo(f'anios_{nombre}', crear, politica, 1, semilla))
    resultados = Arnes(Path(carpeta)).correr(trabajos)
    salida: dict[str, Any] = {'por_politica': {}, 'avisos': []}
    candidatos: dict[str, rv.Recompensa] = {}
    for nombre, politica in todas.items():
        res = resultados[f'anios_{nombre}']
        if res.error:
            salida['avisos'].append(f'{nombre}: no se jugó ({res.error})')
            continue
        if creados[nombre]:
            entorno = creados[nombre][-1]
        else:
            entorno = crear_entorno()
            jugar_anios(entorno, lambda a, o, m, _p=politica: _p.elegir(a, o, m, None),
                        semilla=semilla_de(semilla, 0))
        fila: dict[str, Any] = {'resultado': entorno.resultado(nombre), 'registro': str(res.registro),
                                'admitido': (res.episodios[-1]['admitido'] if res.episodios else None)}
        if recompensa:
            try:
                r, avisos = recompensa_del_episodio(
                    entorno, recompensa['costos'], rv.Precios(**recompensa['precios']), tasa=float(recompensa['tasa']),
                    coym_pct=recompensa.get('coym_pct'), horas_perdidas=recompensa.get('horas_perdidas'),
                    admitir_por_confirmar=bool(recompensa.get('admitir_por_confirmar')))
                fila['recompensa'] = r.a_dict()
                fila['avisos'] = avisos
                candidatos[nombre] = r
            except (rv.RecompensaError, KeyError, TypeError) as exc:
                fila['recompensa'] = None
                fila['avisos'] = [f'sin recompensa vectorial: {exc}']
        fila['modulos'] = cartera_a_los_modulos(entorno, candidatas, pesos) if entorno.por_anio else None
        salida['por_politica'][nombre] = fila
    if not recompensa:
        salida['avisos'].append('sin los costos de la escalera: no se calcula la recompensa vectorial ni su frente')
    elif candidatos and carpeta_frente is not None:
        salida['frente'] = guardar_frente(carpeta_frente, candidatos)
    return salida

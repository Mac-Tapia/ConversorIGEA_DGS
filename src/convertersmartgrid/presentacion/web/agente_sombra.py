"""El agente de obras en sombra desde la web: propone, se lee y el operador confirma o deshace (spec 114, T4).

Desde el 2026-12-03 las obras las propone la política MAPPO-GAT de la 074 (114:RF-55), no MASAC.

La propuesta se calcula con la red que el gemelo capturó del proyecto (el mismo búfer de episodios que usan el
oráculo y la 074) y con el motor abierto; DIgSILENT no se abre. No aplica nada: el agente está en sombra hasta pasar
sus puertas (114:RF-7), y confirmar o deshacer solo deja la decisión del operador en el registro de experiencia, para
el siguiente entrenamiento (114:RF-11). Aplicar una obra sigue siendo lo de siempre, con su botón y su confirmación
(114:RF-9).
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from .requisitos import UserError

#: Pesos de la comparación en sombra, en unidades del banco: no son costos de ninguna empresa, solo ordenan la
#: propuesta del agente frente a la escalera con la misma vara (un banco vale 10; una maniobra, 1; un MW de pérdidas, 5).
PESOS_SOMBRA = {'costo_banco': 10.0, 'costo_maniobra': 1.0, 'costo_perdidas_mw': 5.0}
#: 114:RF-29: maniobra y pérdidas de un MW, en bancos: los mismos pesos relativos con el costo del banco del perfil.
MANIOBRA_EN_BANCOS = PESOS_SOMBRA['costo_maniobra'] / PESOS_SOMBRA['costo_banco']
PERDIDAS_MW_EN_BANCOS = PESOS_SOMBRA['costo_perdidas_mw'] / PESOS_SOMBRA['costo_banco']
#: 114:RF-58: la carpeta de la política MAPPO-GAT de obras, dentro de la del agente.
CARPETA_MAPPO = 'modelo_mappo'
#: Propuestas que devuelve la lectura: la web muestra la última y el marcador de todas.
PROPUESTAS_LEIDAS = 10
VARIABLE_DATOS = 'CSG_AGENTE_DATA'
CASOS = ('sin_proyecto', 'con_proyecto')


def raiz_agente() -> Path:
    """``CSG_AGENTE_DATA`` o ``_agente_masac`` junto a los espacios de la web: siempre local, como el gemelo."""
    from ...dominio.runtime_paths import raiz_agente_obras

    return raiz_agente_obras()                                  # 113:RF-105: una sola raíz, también para los criterios


def episodios_de_agentes() -> Path:
    """050:RF-56: donde la escalera de la web deja los episodios de los agentes de obras (114:RF-45)."""
    return raiz_agente() / 'episodios'


def _registro():
    from ...adaptadores.masac_sombra import RegistroExperiencia

    return RegistroExperiencia(raiz_agente() / 'registro')


def exigir_vinculado(ws: Any, project: str) -> str:
    from ...adaptadores.powerfactory_binding import alimentadores_vinculados

    project = str(project or '').strip()
    if not project or not alimentadores_vinculados(ws, project):
        raise UserError(f'El proyecto «{project}» no está vinculado en este espacio.')
    return project


def red_del_proyecto(project: str, caso: str, feeders: list[str]) -> dict[str, Any]:
    """La red del gemelo del proyecto, recortada a los alimentadores pedidos con su camino a la fuente."""
    from ...adaptadores.digital_twin.buffer import BuferEpisodios, Consulta
    from ...adaptadores.digital_twin.evolutivo import red_del_gemelo

    grafo = red_del_gemelo(BuferEpisodios().consultar(Consulta(proyecto=project, caso=caso)))
    if grafo is None:
        raise UserError(f'No hay red capturada de «{project}» en «{caso}»: calibre o estudie el proyecto antes, '
                        'y el gemelo la guarda.')
    return recortar(grafo, feeders)


def recortar(grafo: dict[str, Any], feeders: list[str]) -> dict[str, Any]:
    """La red recortada a los alimentadores pedidos con su camino a la fuente; sin ninguno, entera."""
    from ...adaptadores.madrl_obras import subred, zonas_por_alimentador

    if not feeders:
        return grafo
    ramas = {str(r.get('id')): r for r in grafo.get('ramas') or []}
    zonas = zonas_por_alimentador(grafo)

    def nombre(clave: str) -> str:
        return str((ramas.get(clave) or {}).get('alimentador') or clave)

    pedidos = {f.strip() for f in feeders if f.strip()}
    elegidas = [z for z in zonas if nombre(z) in pedidos or any(p in z for p in pedidos)]
    if not elegidas:
        vistos = ', '.join(sorted(nombre(z) for z in zonas)[:10])
        raise UserError(f'La red capturada no tiene {", ".join(sorted(pedidos))}; tiene: {vistos}.')
    return subred(grafo, {n for z in elegidas for n in zonas[z]})


def _clave(codigo: Any) -> str:
    from ...aplicacion.demanda_medida import clave_codigo

    return clave_codigo(str(codigo or ''))


def modos_de_trabajo(caso: str, codigos: list[str], informes: list[dict[str, Any]],
                     obras_aplicadas: list[dict[str, Any]], project: str, hay_bloque: bool) -> dict[str, str]:
    """114:RF-109, RF-128: el modo de trabajo de cada alimentador de la sombra, por su código, con las reglas del registro.

    En «Sin proyecto», el de su calibración vigente: si fue una recalibración sin cambios físicos (``sin_cambios_fisicos``
    en su informe, 101:RF-21), «recalibracion». En «Con proyecto», si el bloque de cargas nuevas está aplicado y el
    alimentador ya tiene obras, «bloque_con_obras» (042:RF-152). Hasta el 2026-12-07 la sombra no daba ningún modo y
    MAPPO-GAT y MASAC proponían obras donde el conversor solo verifica."""
    from ...dominio import reglas_conversor

    recal = {_clave(i.get('feeder')) for i in informes if i.get('sin_cambios_fisicos')}
    con_obras = {_clave((a.get('obra') or {}).get('alimentador')) for a in obras_aplicadas
                 if a.get('project') == project}
    modos = {}
    for f in codigos:
        if caso == 'con_proyecto':
            modo = reglas_conversor.modo_de_trabajo(bloque=hay_bloque, con_obras=_clave(f) in con_obras)
        else:
            modo = reglas_conversor.modo_de_trabajo(recalibracion=_clave(f) in recal)
        if modo != 'desde_cero':
            modos[f] = modo
    return modos


def protegidos_del_operador(caso: str, obras_aplicadas: list[dict[str, Any]], project: str,
                            identidad_de) -> tuple[list[str], list[str]]:
    """114:RF-112, RF-128: lo que puso el operador en «Con proyecto» (sus obras aplicadas, no las de la escalera,
    042:RF-133), con la identidad que tiene en la red del gemelo; y lo que no se encuentra en ella, para decirlo.

    Nadie escribía ``operador`` en el grafo capturado y la sombra no pedía ningún protegido: la regla
    'obras_del_operador_vinculantes' solo actuaba en las pruebas. Cada clase de obra guarda sus elementos en claves
    distintas: el banco en ``barra``; la sección y la terna en la lista ``tramos`` (escalera_optima, madrl_puerta,
    ``services._misma_obra``); la transferencia en ``tramo``, ``maniobra`` (el corte) y ``enlace`` (el cierre,
    obras_integrales). Hasta el 2026-12-07 solo se leían ``barra`` y ``tramo``, y una sección del operador en dos tramos
    quedaba sin proteger y sin aviso."""
    from .services import ORIGEN_ESCALERA

    if caso != 'con_proyecto':
        return [], []
    protegidos, sin_red = [], []
    for a in obras_aplicadas:
        if a.get('project') != project or a.get('origen', 'operador') == ORIGEN_ESCALERA:
            continue
        obra = a.get('obra') or {}
        nombres = [obra.get(c) for c in ('barra', 'tramo', 'maniobra', 'enlace')] + list(obra.get('tramos') or ())
        for nombre in (str(n or '') for n in nombres):
            if not nombre:
                continue
            ident = identidad_de(nombre)
            (protegidos if ident else sin_red).append(ident or nombre)
    return sorted(set(protegidos)), sorted(set(sin_red))


def condiciones_de_la_sombra(ws: Any, project: str, caso: str, grafo: dict[str, Any],
                             log=lambda _m: None) -> tuple[dict[str, str], list[str]]:
    """114:RF-128: los modos y los protegidos con que proponen MAPPO-GAT y MASAC y con que se arma la regla de referencia,
    leídos del espacio: la calibración vigente, las obras aplicadas y las cargas nuevas del proyecto."""
    from ...adaptadores.coordinacion_agentes import identidades_en_grafo
    from ...adaptadores.mappo_sombra import nombres_de_agente
    from . import services

    codigos = sorted({a.split(':', 1)[1] for a in nombres_de_agente(grafo).values()})
    aplicadas = list(getattr(ws, 'obras_aplicadas', None) or [])
    try:
        informes = services.informes_de_la_calibracion_vigente(ws, project)
        hay_bloque = caso == 'con_proyecto' and bool(services.cargas_nuevas_aplicadas(ws, project))
    except (OSError, ValueError) as exc:
        log(f'Modos de trabajo de la sombra: no se leen ({exc}); todos desde cero.')
        informes, hay_bloque = [], False
    modos = modos_de_trabajo(caso, codigos, informes, aplicadas, project, hay_bloque)
    protegidos, sin_red = protegidos_del_operador(caso, aplicadas, project, identidades_en_grafo(grafo))
    for f, modo in sorted(modos.items()):
        log(f'{f}: en modo «{modo}», el agente no propone obras (114:RF-109).')
    if protegidos:
        log(f'{len(protegidos)} elemento(s) del operador protegidos para los agentes y la regla (114:RF-112).')
    if sin_red:
        log(f"Obras del operador que no están en la red capturada: {', '.join(sin_red)}; no se pueden proteger.")
    return modos, protegidos


def factor_valle_de_red(ws: Any, feeders: list[str], log=lambda _m: None) -> float | None:
    """114:RF-28: el factor de valle de los alimentadores de la red, de la medición de cabecera del espacio (073).

    El 2026-11-29 el paquete de MASAC salió con ``factor_valle`` nulo y el agente solo veía la máxima, aunque los bancos
    se comprueban también en el valle. Se mide con el último año que tenga libros; lo que no se pueda medir se dice y
    no bloquea.
    """
    from datetime import date

    from ...aplicacion import valle as vl
    from ...dominio.perfil_empresa import datos_perfil
    from . import services
    if ws is None or not feeders:
        log('Valle sin comprobar: sin el espacio o sin los alimentadores de la red; el agente ve solo la máxima.')
        return None
    try:
        aj = vl.ajustes_de(datos_perfil())
        pares = [(f, m) for f in feeders for m in services.demanda_medidores(ws, f)['medidores']]
        for anio in (date.today().year, date.today().year - 1):
            libros = services.libros_de_cabecera(ws, str(anio))
            if not libros:
                continue
            curvas, _avisos = vl.curvas_medidas(libros, pares, alias=services.demanda_alias())
            factor, detalle = vl.factor_de_valle(curvas, aj, str(anio))
            if factor is not None:
                log(f'Valle del agente: {detalle}; factor {factor:.3f}.')
                return round(factor, 4)
            log(f'Valle sin comprobar en {anio}: {detalle}.')
    except Exception as exc:  # noqa: BLE001 - como la escalera (073:RF-24): el valle no bloquea; se dice el motivo
        log(f'Valle sin comprobar: {exc}; el agente ve solo la máxima.')
    return None


def _en_km(unidad: str, _km: str = 'km') -> bool:
    """La unidad de un costo por km, escrita como la escriba el libro («km», «Km.», «KM»)."""
    return str(unidad or '').strip().casefold().rstrip('.') == 'km'


def _capex_del_espacio(ws: Any, esc: dict, log) -> tuple[dict, str]:
    """114:RF-99: los costos por alternativa del libro CAPEX vigente del espacio, sin escalar (la escala la pone
    ``costos_de_alternativas``, como en la escalera), y su nombre; sin libro legible, nada, y se dice."""
    from ...adaptadores.entrada.capex import leer_capex_con_procedencia
    from ...aplicacion.pide_economia import costos_por_alternativa
    from ...dominio.perfil_empresa import datos_perfil
    from . import services
    try:
        vigente = services.capex_vigente(ws)
        if not vigente:
            return {}, ''
        conf = (datos_perfil().get('planificacion') or {}).get('capex') or {}
        obras, _avisos, _recibo = leer_capex_con_procedencia(
            Path(vigente['ruta']), conf, contexto_unidades={'moneda': esc.get('moneda'),
                                                             'escala_aplicada': esc.get('escala_capex'), 'tipo_cambio': None})
        return costos_por_alternativa(obras), str(vigente['nombre'])
    except Exception as exc:  # noqa: BLE001 - sin CAPEX legible, la cadena sigue con el oficial; se dice
        log(f'Costos del agente: el libro CAPEX no se lee ({exc}).')
        return {}, ''


#: 114:RF-99: lo que costea cada escalón de los agentes, con la alternativa de la escalera y su unidad.
COSTOS_DE_ESCALON = (('banco', 'bancos', None), ('seccion_km', 'seccion', 'km'), ('terna_km', 'terna', 'km'),
                     ('regulador', 'regulador', None))


def costos_de_red(ws: Any, log=lambda _m: None) -> dict[str, Any]:
    """114:RF-29, RF-99: el costo de cada escalón de los agentes con la misma cadena que la escalera
    (``escalera_optima.costos_de_alternativas``): el libro CAPEX vigente del espacio con la escala del perfil, los
    oficiales de Osinergmin (SICODI) de ``escalera.costos_osinergmin``, los de ``escalera.costos_unitarios`` del perfil y,
    lo que siga faltando, lo que la escalera deduce o toma de referencia, por confirmar. Cada costo dice su origen. Un
    escalón sin costo no se ofrece, y se dice.

    Hasta el 2026-12-06 solo se costeaban el banco (del perfil) y la terna, y el banco automático tenía su propio costo.
    """
    from ...aplicacion import escalera_optima as eo
    from ...dominio.perfil_empresa import datos_perfil
    perfil = datos_perfil()
    esc = perfil.get('escalera') or {}
    pc = eo.parametros_de_costos(perfil)
    capex, libro = _capex_del_espacio(ws, esc, log) if ws is not None else ({}, '')
    oficiales: dict = {}
    if ws is not None:
        from . import services
        oficiales, avisos = services.costos_osinergmin_de_la_escalera(getattr(ws, 'root', None), perfil, pc.moneda)
        for a in avisos:
            log(f'Costos del agente: {a}')
    try:
        costos = eo.costos_de_alternativas(capex, pc, oficiales)
    except eo.EscaleraError as exc:
        log(f'Costos del agente: el libro CAPEX {libro} no se usa ({exc}).')
        costos = eo.costos_de_alternativas({}, pc, oficiales)
    salida: dict[str, Any] = {}
    origenes: dict[str, str] = {}
    for clave, escalon, unidad in COSTOS_DE_ESCALON:
        c = costos.get(eo.ALTERNATIVA[escalon]) or {}
        valor = c.get('costo_unitario')
        if valor and unidad and not _en_km(c.get('unidad', unidad), unidad):
            log(f"Costos del agente: {escalon} viene en «{c.get('unidad')}», no por km: no se ofrece.")
            valor = None
        salida[clave] = float(valor) if valor else None
        origen = str(c.get('origen') or '')
        origenes[clave] = f'libro CAPEX {libro}' if origen == 'capex' and libro else origen
    log('Costos del agente: ' + '; '.join(
        f"{escalon} {f'{salida[clave]:g} ({origenes[clave]})' if salida[clave] else 'sin costo: no se ofrece'}"
        for clave, escalon, _u in COSTOS_DE_ESCALON) + '.')
    return {**salida, 'origenes': origenes}


def parametros_de_red(grafo: dict[str, Any], banco_kvar: float | None, *, ws: Any = None, feeders: list[str] = (),
                      log=lambda _m: None):
    """Los límites del perfil (los mismos de los estudios), el banco del perfil por tensión, o el que pide el operador,
    y las reglas y los costos de la escalera.

    114:RF-28, RF-29, RF-99 a RF-101: con el espacio, además, el factor de valle de su medición y los costos de cada
    escalón con la cadena de la escalera; maniobras y pérdidas, con sus mismos pesos en bancos.
    """
    from ...adaptadores.madrl_obras import ParametrosObras, kv_comun_de
    from ...adaptadores.masac_entorno import ParametrosAgente
    from ...aplicacion import escalera_optima as eo
    from ...aplicacion.estudios_pf import EstudiosError, limites_de_perfil
    from ...dominio.perfil_empresa import (
        PerfilError,
        bancos_kvar_por_tension,
        datos_perfil,
    )

    try:
        limites = limites_de_perfil()
        perfil = datos_perfil()
        por_tension = bancos_kvar_por_tension(perfil)
        reglas = eo.reglas_de_obras(perfil)
    except (EstudiosError, PerfilError, eo.EscaleraError) as exc:
        raise UserError(str(exc)) from exc
    # 114:RF-100: el módulo de cada tensión del perfil (073:RF-17); el que pide el operador vale para toda la red.
    por_kv = () if banco_kvar is not None or not por_tension else tuple((kv, q / 1000.0) for kv, q in por_tension.items())
    if banco_kvar is None and por_tension:
        kv = kv_comun_de(grafo)
        if kv is not None:
            banco_kvar = min(por_tension.items(), key=lambda x: (abs(x[0] - kv), x[0]))[1]
    if banco_kvar is None:
        raise UserError('Indique el tamaño del banco en kvar: el perfil de empresa no lo da para la tensión de esta red.')
    costos = costos_de_red(ws, log) if ws is not None else dict.fromkeys(('banco', 'seccion_km', 'terna_km', 'regulador'))
    banco = costos['banco'] or PESOS_SOMBRA['costo_banco']
    obras = ParametrosObras(limites.tension_min_pu, limites.tension_max_pu, limites.cargabilidad_max_pct,
                            banco_kvar / 1000.0, banco, costo_terna_km=costos['terna_km'], candidatos=3,
                            max_bancos=reglas['modulos_max'] or 3, max_pasos=4, bancos_mvar_por_kv=por_kv,
                            costo_seccion_km=costos['seccion_km'], costo_regulador=costos['regulador'],
                            factor_seguridad_obras=reglas['factor_seguridad_obras'],
                            regulador_min_km=reglas['regulador_min_km'], margen_sin_tasa=reglas['margen_sin_tasa'],
                            tolerancia_pu=reglas['tolerancia_pu'], tolerancia_carga_pct=reglas['tolerancia_carga_pct'])
    return ParametrosAgente(obras, MANIOBRA_EN_BANCOS * banco, PERDIDAS_MW_EN_BANCOS * banco,
                            factor_valle=factor_valle_de_red(ws, list(feeders), log) if ws is not None else None)


def carpeta_politica_obras() -> Path:
    """114:RF-58: la carpeta de la política MAPPO-GAT de obras del modo sombra; la de MASAC (``modelo``) queda aparte."""
    return raiz_agente() / CARPETA_MAPPO


def politica_de_obras() -> Any:
    """114:RF-55, RF-57: la política MAPPO-GAT instalada, en la CPU; sin ella, se dice y no se propone nada.

    Hasta el 2026-12-03 la web entrenaba aquí una MASAC de 30 episodios si no había ninguna. En Colab, MASAC no aprendió
    las obras de Pisco (0 de 3 semillas en norma) y MAPPO-GAT sí (3 de 3): ni se entrena en la web ni se usa MASAC
    en su lugar.
    """
    from ...adaptadores.madrl_politica import PoliticaError, cargar_mappo

    carpeta = exigir_politica_de_obras()
    try:
        return cargar_mappo(carpeta)
    except PoliticaError as exc:
        raise UserError(f'La política de obras instalada no se puede usar: {exc}') from exc


def exigir_politica_de_obras() -> Path:
    """114:RF-57: antes de encolar, que haya una política MAPPO-GAT instalada y de esta observación, sin abrir torch."""
    import json

    from ...adaptadores.madrl_obras import EntornoError, exigir_contrato, exigir_reglas
    from ...adaptadores.madrl_politica import NOMBRE_METODO, OBSERVACIONES

    carpeta = carpeta_politica_obras()
    if not (carpeta / 'modelo.json').is_file():
        raise UserError(f'Aún no hay una política {NOMBRE_METODO} de obras en uso: entrénela en Colab (política de '
                        'obras), pásela por su puerta e instálela; mientras tanto, la escalera decide las obras.')
    try:
        manifiesto = json.loads((carpeta / 'modelo.json').read_text(encoding='utf-8'))
    except (OSError, ValueError) as exc:
        raise UserError(f'La política de obras instalada no se lee: {exc}') from exc
    if manifiesto.get('observacion') not in OBSERVACIONES:                        # 114:RF-114: con o sin fases
        raise UserError(f'La política de obras instalada se entrenó con otra observación: vuelva a entrenar la '
                        f'{NOMBRE_METODO} e instálela.')
    try:
        exigir_contrato(manifiesto, f'La política {NOMBRE_METODO} de obras instalada')      # 114:RF-103
        exigir_reglas(manifiesto, f'La política {NOMBRE_METODO} de obras instalada')        # 114:RF-113
    except EntornoError as exc:
        raise UserError(str(exc)) from exc
    return carpeta


def demanda_del_proyecto(ws: Any, project: str, log=lambda _m: None):
    """114:RF-47: la proyección aceptada del proyecto (la misma de la escalera) y la evolución de sus fijos, con sus
    versiones; ``None`` si no hay ninguna de las dos. Lo que no se pueda leer se dice y no bloquea la propuesta."""
    from ...adaptadores.coordinacion_agentes import (
        CoordinacionError,
        contexto_de_demanda,
    )
    from ...aplicacion.escalera_optima import periodo_de_corto_plazo
    from ...dominio.perfil_empresa import datos_perfil
    from . import evolucion_fijas, services

    try:
        demanda = contexto_de_demanda(services.carpeta_de_proyeccion(ws, project), project,
                                      periodo_de_corto_plazo(datos_perfil()), evolucion=evolucion_fijas.ultimo(ws))
    except (CoordinacionError, OSError, ValueError, KeyError) as exc:
        log(f'Pronóstico del agente: no se lee ({exc}); el agente ve solo la red.')
        return None
    for aviso in (demanda.avisos if demanda else ()):
        log(f'Pronóstico del agente: {aviso}.')
    return demanda


def _aporte_de_la_politica(carpeta: Path):
    from ...adaptadores.coordinacion_agentes import aporte_de_politica

    return aporte_de_politica(carpeta) if (carpeta / 'modelo.json').is_file() else None


def proponer(ws: Any, ctx: Any, project: str, feeders: list[str], caso: str, banco_kvar: float | None) -> dict[str, Any]:
    """El trabajo: la red del gemelo, la política y la propuesta en sombra junto a la escalera, registrada.

    114:RF-50: la coordina el director, con las mismas versiones para todos: el pronóstico aceptado y los fijos del
    proyecto, el PINN del conjunto publicado si su puerta vale para esta red (si no, el motor abierto), la política en
    uso con su huella y la explicación del asistente, que queda en el registro de trabajos. 114:RF-55: la política es la
    MAPPO-GAT de obras instalada; sin ella no se propone (RF-57).
    """
    from ...adaptadores.coordinacion_agentes import Director, pinn_en_uso

    project = exigir_vinculado(ws, project)
    if caso not in CASOS:
        raise UserError(f'El caso es «sin_proyecto» o «con_proyecto», no «{caso}».')
    politica = politica_de_obras()
    # 086:RF-184: la cancelación se mira entre cada paso, antes de proponer: sin ella, cancelar esperaba a que el
    # director terminara y registrara una propuesta que el operador ya no quería (recorrido e2e f14, L7).
    ctx.check_cancel()
    grafo = red_del_proyecto(project, caso, feeders)
    ctx.check_cancel()
    p = parametros_de_red(grafo, banco_kvar, ws=ws, feeders=list(feeders), log=ctx.log)
    ctx.check_cancel()
    modos, protegidos = condiciones_de_la_sombra(ws, project, caso, grafo, ctx.log)          # 114:RF-128
    ctx.check_cancel()
    demanda = demanda_del_proyecto(ws, project, ctx.log)
    ctx.check_cancel()
    pinn, sin_pinn = pinn_en_uso(ctx.log)
    ctx.check_cancel()
    ctx.progress(1, 1, 'Proponiendo en sombra')
    contexto = {'espacio': ws.id, 'proyecto': project, 'caso': caso, 'feeders': list(feeders)}
    r = Director(registro=_registro(), log=ctx.log).coordinar(
        grafo, p, politica, demanda=demanda, pinn=pinn, sin_pinn=sin_pinn,
        aporte_politica=_aporte_de_la_politica(carpeta_politica_obras()), contexto=contexto,
        protegidos=protegidos, modos=modos)
    if r.get('maniobras_sin_uso'):                                                          # 114:RF-129
        ctx.log(f"Maniobras ofrecidas sin su uso en la red capturada (interruptor o seccionador no consta): "
                f"{', '.join(r['maniobras_sin_uso'][:10])}.")
    quien = {'agente': 'acierta el agente', 'regla': 'acierta la regla actual', 'empate': 'empatan'}[r['acierta']]
    ctx.log(f'Propuesta en sombra de {project}: {quien}. No se aplicó nada.')
    ctx.log(f"Explicación (114:RF-49): {r['explicacion']['texto']}")
    for motivo in r['publicacion']['motivos']:
        ctx.log(f'No se publica: {motivo}.')
    # «entrenada» sigue en la respuesta de la API: desde 114:RF-57 la web ya no entrena ninguna.
    return {'project': project, 'entrenada': False, 'propuesta': r['propuesta'], 'acierta': r['acierta'],
            'aplicada': False}


def lo_que_la_confirmo(f: dict[str, Any], d: dict[str, Any]) -> str:
    """114:RF-49: tras la explicación de la decisión, qué la midió, qué dijo DIgSILENT y con qué versiones."""
    from ...adaptadores.coordinacion_agentes import ContratoVersiones

    partes = []
    if (f.get('agente') or {}).get('motor'):
        partes.append(f"Medida con {f['agente']['motor']}")
    partes.append('confirmada por DIgSILENT' if d.get('confirmo') == 'digsilent' else 'sin confirmar en DIgSILENT')
    if f.get('versiones'):
        contrato = ContratoVersiones.desde(f['versiones'])
        partes.append('versiones ' + ', '.join(f'{a.familia} {a.version}' for a in contrato.aportes
                                               if a.familia in ('pronostico', 'oraculo', 'politica')))
    return '; '.join(partes) + '.'


def _vista(f: dict[str, Any]) -> dict[str, Any]:
    """Lo que necesita la web de una propuesta: sin las observaciones del agente, que son para entrenar."""
    resumen = ('en_norma', 'costo', 'costo_maniobras', 'vm_min', 'perdidas_mw', 'obras')
    return {'propuesta': f['propuesta'], 'fecha': f.get('fecha'), 'caso': f.get('caso'), 'feeders': f.get('feeders') or [],
            'acierta': f['acierta'], 'agente': {k: f['agente'].get(k) for k in resumen},
            'regla': {k: f['regla'].get(k) for k in resumen},
            'decisiones': [{'id': d['id'], 'agente': d['agente'], 'tipo': d['accion']['tipo'],
                            'elemento': d['accion']['elemento'],
                            'explicacion': f"{d['explicacion']} {lo_que_la_confirmo(f, d)}",
                            'estado': d['estado'], 'confirmo': d['confirmo']} for d in f['decisiones']]}


def estado(ws: Any, project: str) -> dict[str, Any]:
    """Las propuestas del proyecto y el marcador frente a la regla actual (114:RF-7)."""
    project = exigir_vinculado(ws, project)
    reg = _registro()
    modelo = carpeta_politica_obras() / 'modelo.json'
    return {'project': project, 'modo': 'sombra', 'aciertos': reg.aciertos(proyecto=project),
            'propuestas': [_vista(f) for f in reg.propuestas(proyecto=project)[:PROPUESTAS_LEIDAS]],
            'hay_politica': modelo.is_file()}


def decidir(ws: Any, ident: str, accion: str) -> dict[str, Any]:
    """El operador confirma o deshace una decisión: queda en el registro y no se aplica nada (114:RF-9, RF-11)."""
    from ...adaptadores.masac_sombra import SombraError

    reg = _registro()
    try:
        d = reg.decision(ident)
    except SombraError as exc:
        raise UserError(str(exc)) from exc
    exigir_vinculado(ws, d.get('proyecto') or '')
    if d['estado'] != 'propuesta':
        raise UserError(f'Esa propuesta ya está {d["estado"]}.')
    if accion == 'confirmar':
        reg.confirmar(ident, 'operador')
    else:
        reg.deshacer(ident, 'operador')
    d = reg.decision(ident)
    guardar_correccion(ws, d, accion)
    return {'id': ident, 'estado': d['estado'], 'confirmo': d['confirmo'], 'aplicada': False}


def cuadres_de_la_calibracion(ws: Any, project: str, feeders: list[str]) -> dict[str, dict[str, Any]]:
    """114:RF-127: el cuadre de la calibración vigente de cada alimentador de la escalera, para su episodio. Uno sin
    calibración en ella sale «sin máxima calibrada»; lo que juzga es ``reglas_conversor.episodio_admitido``."""
    from ...aplicacion.resumen_casos import cuadre_de_calibracion
    from . import services

    por = {_clave(i.get('feeder')): i for i in services.informes_de_la_calibracion_vigente(ws, project)}
    return {f: cuadre_de_calibracion(por.get(_clave(f))) for f in feeders}


def guardar_episodios_de_obras(ws: Any, ctx: Any, project: str, resultado: dict[str, Any], *, fase: str,
                               ofrecidas: dict[str, list], objetivos: dict[str, Any], revision: str) -> dict | None:
    """114:RF-45: al terminar la escalera, un episodio por alimentador, con obra o sin ella, con su procedencia.

    Lo llama la escalera de la web; no la para nunca: lo que no se pueda guardar se dice en el registro del trabajo.
    """
    from ...adaptadores.coordinacion_agentes import (
        AlmacenEpisodios,
        ContratoVersiones,
        CoordinacionError,
        aporte_de,
        episodios_de_escalera,
    )
    from ...aplicacion.escalera_optima import REGLA_DE_PLAZOS
    from ...dominio.perfil_empresa import datos_perfil
    from . import services

    feeders = [str(a.get('alimentador')) for a in resultado.get('alimentadores') or []]
    if not feeders:
        return None
    red: dict[str, Any] = {}

    def grafo_de(f: str) -> dict[str, Any] | None:
        if 'grafo' not in red:
            try:
                red['grafo'] = red_del_proyecto(project, 'con_proyecto', [])
            except UserError:
                red['grafo'] = None
        return recortar(red['grafo'], [f]) if red['grafo'] is not None else None

    reg = _registro()

    def correcciones_de(f: str) -> list[dict[str, Any]]:
        # Lo que el operador confirmó o deshizo del agente en este proyecto y alimentador (114:RF-49).
        return [{'id': d['id'], 'agente': d['agente'], 'accion': d['accion'], 'estado': d['estado'],
                 'confirmo': d['confirmo']} for d in reg.decisiones()
                if d.get('proyecto') == project and d['estado'] != 'propuesta' and d['agente'] == f'alimentador:{f}']

    try:
        nativo = services.native_action_context(ws, project, feeders, 'obras')
        demanda = demanda_del_proyecto(ws, project, ctx.log)
        regla = aporte_de('regla', f'escalera 042 ({REGLA_DE_PLAZOS}, código {revision})', revision,
                          'código del conversor (087:RF-50)')
        contrato = ContratoVersiones((*(demanda.aportes if demanda else ()), regla))
        r = episodios_de_escalera(resultado, AlmacenEpisodios(raiz_agente() / 'episodios'), proyecto=project,
                                  contexto_nativo=nativo, empresa=str(datos_perfil().get('codigo_empresa') or ''),
                                  fase=fase, ofrecidas=ofrecidas, grafo_de=grafo_de, objetivos=objetivos,
                                  demanda=demanda, correcciones_de=correcciones_de, contrato=contrato,
                                  cuadres=cuadres_de_la_calibracion(ws, project, feeders))       # 114:RF-127
    except (UserError, CoordinacionError, OSError, ValueError, KeyError, TypeError) as exc:
        ctx.log(f'Episodios del agente: no se guardan ({exc}); la escalera sigue.')
        return None
    ctx.log(f"Episodios del agente (114:RF-45): {len(r['guardados'])} guardados, {len(r['repetidos'])} ya estaban, "
            f"de la fuente {r['separacion']['fuente']}.")
    for aviso in r['avisos']:
        ctx.log(f'Episodios del agente: {aviso}.')
    return r


def guardar_correccion(ws: Any, decision: dict[str, Any], accion: str) -> bool:
    """114:RF-49, RF-45: la corrección del operador queda también como episodio, con la fuente de su proyecto.

    Se separa por la fuente firmada del proyecto (018); si el proyecto ya no la da, por el propio espacio, y se dice.
    """
    from ...adaptadores.coordinacion_agentes import (
        AlmacenEpisodios,
        CoordinacionError,
        episodio_de_correccion,
        separacion_de,
    )
    from ...dominio.perfil_empresa import datos_perfil
    from . import services

    try:
        nativo = services.native_action_context(ws, str(decision.get('proyecto') or ''), [], 'agente_sombra')
        separacion = separacion_de(nativo, str(datos_perfil().get('codigo_empresa') or ''))
    except (UserError, CoordinacionError, OSError, ValueError, KeyError):
        separacion = {'fuente': 'sin_fuente_firmada', 'empresa': f'espacio_{ws.id}'}
    return AlmacenEpisodios(raiz_agente() / 'episodios').guardar(
        episodio_de_correccion(decision, accion, 'operador', separacion=separacion))

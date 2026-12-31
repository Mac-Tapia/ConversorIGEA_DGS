"""El agente de obras en sombra desde la web: propone, se lee y el operador confirma o deshace (spec 114, T4).

Desde el 2026-12-03 las obras las propone la política MAPPO-GAT de la 074 (114:RF-55), no MASAC.

La propuesta se calcula con la red que el gemelo capturó del proyecto (el mismo búfer de episodios que usan el
oráculo y la 074) y con el motor abierto; DIgSILENT no se abre. No aplica nada: el agente está en sombra hasta pasar
sus puertas (114:RF-7), y confirmar o deshacer solo deja la decisión del operador en el registro de experiencia, para
el siguiente entrenamiento (114:RF-11). Aplicar una obra sigue siendo lo de siempre, con su botón y su confirmación
(114:RF-9).
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from ...dominio.util import cuenta
from .requisitos import UserError

#: Pesos de la comparación en sombra, en unidades del banco: no son costos de ninguna empresa, solo ordenan la
#: propuesta del agente frente a la escalera con la misma vara (un banco vale 10; una maniobra, 1; un MW de pérdidas, 5).
PESOS_SOMBRA = {'costo_banco': 10.0, 'costo_maniobra': 1.0, 'costo_perdidas_mw': 5.0}
#: 114:RF-29: maniobra y pérdidas de un MW, en bancos: los mismos pesos relativos con el costo del banco del perfil.
MANIOBRA_EN_BANCOS = PESOS_SOMBRA['costo_maniobra'] / PESOS_SOMBRA['costo_banco']
PERDIDAS_MW_EN_BANCOS = PESOS_SOMBRA['costo_perdidas_mw'] / PESOS_SOMBRA['costo_banco']
#: 114:RF-58: la carpeta de la política MAPPO-GAT de obras, dentro de la del agente.
CARPETA_MAPPO = 'modelo_mappo'
#: 114:RF-27: la de la MASAC promovida (`carpeta_politica_masac`).
CARPETA_MASAC = 'modelo'
#: 114:RF-185: la del agente que opera el conversor.
CARPETA_OPERACION = 'modelo_operacion'
#: 114:RF-122: la evaluación por sistema que trae una política para su puerta de control (`registrar_control`).
EVIDENCIA_CONTROL = 'evidencia_control.json'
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

    grafo = red_del_gemelo(BuferEpisodios().con_la_red(Consulta(proyecto=project, caso=caso)))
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
        log(f'{cuenta(len(protegidos), "elemento del operador protegido", "elementos del operador protegidos")} para los agentes y la regla (114:RF-112).')
    if sin_red:
        log(f"Obras del operador que no están en la red capturada: {', '.join(sin_red)}; no se pueden proteger.")
    transferencias_sin_declarar(ws, grafo, codigos, log)                                    # 114:RF-96
    return modos, protegidos


def transferencias_sin_declarar(ws: Any, grafo: dict[str, Any], codigos: list[str],
                                log=lambda _m: None) -> dict[str, list[dict[str, Any]]] | None:
    """114:RF-95, RF-96: las transferencias que el operador hizo sin declararlas, vistas en las curvas de cabecera de
    los alimentadores de cada SET (uno baja y otro sube lo mismo a la vez), con los umbrales del perfil
    (``agentes.cambios_perfil``: ``umbral``, ``tolerancia``, ``ventana``). Se dicen al operador en el registro del
    trabajo; no entran en la observación de la política instalada, que se entrenó sin ellas y cambiaría de tamaño.

    Sin los umbrales en el perfil, sin libros o con un alimentador de varios medidores (su cabecera no es una curva) se
    dice y la propuesta sigue: no se suponen umbrales ni se suman medidores."""
    from datetime import date

    from ...adaptadores.masac_entorno import EntornoAgenteError
    from ...adaptadores.masac_escenarios import cambios_por_set
    from ...aplicacion import valle as vl
    from ...dominio.perfil_empresa import datos_perfil
    from . import services

    umbrales = ((datos_perfil().get('agentes') or {}).get('cambios_perfil') or {})
    if not all(k in umbrales for k in ('umbral', 'tolerancia', 'ventana')):
        log('Transferencias sin declarar: el perfil no trae sus umbrales (agentes.cambios_perfil); no se buscan.')
        return None
    try:
        medidores = {f: services.demanda_medidores(ws, f)['medidores'] for f in codigos}
        varios = sorted(f for f, m in medidores.items() if len(m) != 1)
        if varios:
            log(f"Transferencias sin declarar: {', '.join(varios)} sin un único medidor de cabecera; quedan fuera.")
        pares = [(f, m[0]) for f, m in medidores.items() if len(m) == 1]
        anio = str(date.today().year)
        libros = services.libros_de_cabecera(ws, anio) or services.libros_de_cabecera(ws, str(int(anio) - 1))
        if not libros or len(pares) < 2:
            log('Transferencias sin declarar: sin libros de cabecera o sin dos alimentadores medidos; no se buscan.')
            return None
        curvas, avisos = vl.curvas_medidas(libros, pares, alias=services.demanda_alias())
        for aviso in avisos:
            log(f'Transferencias sin declarar: {aviso}')
        por_fecha = {f: {t: kw for t, kw, *_ in curvas.get(m) or () if t is not None and kw is not None}
                     for f, m in pares}
        comunes = sorted(set.intersection(*(set(x) for x in por_fecha.values() if x)) if any(por_fecha.values())
                         else set())
        series = {f: [x[t] for t in comunes] for f, x in por_fecha.items() if x}
        hallados = cambios_por_set(series, grafo, umbral=float(umbrales['umbral']),
                                   tolerancia=float(umbrales['tolerancia']), ventana=int(umbrales['ventana']))
    except (EntornoAgenteError, OSError, ValueError, KeyError, TypeError) as exc:
        log(f'Transferencias sin declarar: no se buscan ({exc}); la propuesta sigue.')
        return None
    for set_codigo, eventos in sorted(hallados.items()):
        for e in eventos:
            cuando = comunes[e['indice']] if 0 <= e['indice'] < len(comunes) else e['indice']
            log(f"Transferencia sin declarar en {set_codigo}: {e['cede']} cede {e['kw']:.0f} kW a {e['recibe']} "
                f'({cuando}).')
    return hallados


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
    # 118:RF-47, RF-48: los agentes costean por la misma vía que la escalera y el oráculo: la base de obras.
    from ...aplicacion import catalogo_obras
    empresa = catalogo_obras.empresa_del_perfil(perfil)
    try:
        costos = catalogo_obras.costos_de_la_base(capex, pc, oficiales, empresa=empresa)
    except eo.EscaleraError as exc:
        log(f'Costos del agente: el libro CAPEX {libro} no se usa ({exc}).')
        costos = catalogo_obras.costos_de_la_base({}, pc, oficiales, empresa=empresa)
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
        # Desde la base, el origen es «catálogo (capex, fecha)»: el libro se nombra igual.
        origenes[clave] = f'libro CAPEX {libro}' if origen.startswith('catálogo (capex') and libro else origen
    log('Costos del agente: ' + '; '.join(
        f"{escalon} {f'{salida[clave]:g} ({origenes[clave]})' if salida[clave] else 'sin costo: no se ofrece'}"
        for clave, escalon, _u in COSTOS_DE_ESCALON) + '.')
    return {**salida, 'origenes': origenes}


#: 114:RF-97: cuánto puede separarse la tensión del banco del perfil de la de la red para que sea «su» banco. Un banco
#: de 13,2 kV no es el de una red de 10 kV (la e2e F14: la ficticia da 13,2 y 33 kV y la red de juguete es de 10 kV).
TOLERANCIA_TENSION_BANCO = 0.10


def banco_de_tension(por_tension: dict[float, float] | None, kv: float | None) -> float | None:
    """114:RF-97, RF-100: el banco del perfil para la tensión de la red (la más cercana, dentro de su tolerancia);
    sin tensión, sin bancos o sin ninguno de su tensión, ninguno: el operador lo escribe en la tarjeta."""
    if not por_tension or not kv:
        return None
    tension, kvar = min(por_tension.items(), key=lambda x: (abs(x[0] - kv), x[0]))
    return kvar if abs(tension - kv) <= TOLERANCIA_TENSION_BANCO * kv else None


def pide_banco(project: str) -> bool:
    """114:RF-97: si la tarjeta debe pedir el tamaño del banco: el perfil no lo da para la tensión de la red guardada.

    La e2e F14 lo halló: sin él, la propuesta caía con «Indique el tamaño del banco» y la tarjeta no tenía dónde
    escribirlo. Sin red guardada o sin perfil legible no se pide: la propuesta dirá lo que falta al pedirla."""
    import sqlite3

    from ...adaptadores.madrl_obras import kv_comun_de
    from ...aplicacion import catalogo_obras
    from ...dominio.perfil_empresa import PerfilError, bancos_kvar_por_tension, datos_perfil

    try:
        grafo = red_del_proyecto(project, 'sin_proyecto', [])
        perfil = datos_perfil()
        por_tension = catalogo_obras.bancos_de_la_base(bancos_kvar_por_tension(perfil),          # 118:RF-48
                                                       empresa=catalogo_obras.empresa_del_perfil(perfil))
    except (UserError, PerfilError, OSError, ValueError, sqlite3.Error):
        return False
    return banco_de_tension(por_tension, kv_comun_de(grafo)) is None


def parametros_de_red(grafo: dict[str, Any], banco_kvar: float | None, *, ws: Any = None, feeders: list[str] = (),
                      log=lambda _m: None):
    """Los límites del perfil (los mismos de los estudios), el banco del perfil por tensión, o el que pide el operador,
    y las reglas y los costos de la escalera.

    114:RF-28, RF-29, RF-99 a RF-101: con el espacio, además, el factor de valle de su medición y los costos de cada
    escalón con la cadena de la escalera; maniobras y pérdidas, con sus mismos pesos en bancos.
    """
    from ...adaptadores.madrl_obras import ParametrosObras, kv_comun_de
    from ...adaptadores.masac_entorno import ParametrosAgente
    from ...aplicacion import catalogo_obras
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
        # 118:RF-48: el módulo de cada tensión, el de la base de esta empresa (el del perfil entra antes en ella).
        por_tension = catalogo_obras.bancos_de_la_base(bancos_kvar_por_tension(perfil),
                                                       empresa=catalogo_obras.empresa_del_perfil(perfil))
        reglas = eo.reglas_de_obras(perfil)
    except (EstudiosError, PerfilError, eo.EscaleraError) as exc:
        raise UserError(str(exc)) from exc
    # 114:RF-100: el módulo de cada tensión del perfil (073:RF-17); el que pide el operador vale para toda la red.
    por_kv = () if banco_kvar is not None or not por_tension else tuple((kv, q / 1000.0) for kv, q in por_tension.items())
    if banco_kvar is None:
        banco_kvar = banco_de_tension(por_tension, kv_comun_de(grafo))
    if banco_kvar is None:
        raise UserError('Indique el tamaño del banco en kvar: el perfil de empresa no lo da para la tensión de esta red.')
    costos = costos_de_red(ws, log) if ws is not None else dict.fromkeys(('banco', 'seccion_km', 'terna_km', 'regulador'))
    banco = costos['banco'] or PESOS_SOMBRA['costo_banco']
    obras = ParametrosObras(limites.tension_min_pu, limites.tension_max_pu, limites.cargabilidad_max_pct,
                            banco_kvar / 1000.0, banco, costo_terna_km=costos['terna_km'], candidatos=3,
                            max_bancos=reglas['modulos_max'] or 3, max_pasos=0, bancos_mvar_por_kv=por_kv,       # RF-159
                            conductores=catalogo_obras.conductores_de_la_red(                                   # RF-160
                                grafo, empresa=catalogo_obras.empresa_del_perfil(perfil)),
                            costo_seccion_km=costos['seccion_km'], costo_regulador=costos['regulador'],
                            factor_seguridad_obras=reglas['factor_seguridad_obras'],
                            regulador_min_km=reglas['regulador_min_km'], margen_sin_tasa=reglas['margen_sin_tasa'],
                            tolerancia_pu=reglas['tolerancia_pu'], tolerancia_carga_pct=reglas['tolerancia_carga_pct'])
    if ws is not None:
        obras = obras_con_la_norma(obras, grafo, ws, perfil, log)
    return ParametrosAgente(obras, MANIOBRA_EN_BANCOS * banco, PERDIDAS_MW_EN_BANCOS * banco,
                            factor_valle=factor_valle_de_red(ws, list(feeders), log) if ws is not None else None)


#: 114:RF-73 (T42): el entregable con cuya metodología se plantean las obras de los agentes en sombra: las de la
#: escalera de «Con proyecto» son las del PIDE (``modulos_estandar.CLAVE_DEL_PERFIL``: ``escalera.modulos_obra``).
ENTREGABLE_OBRAS = 'pide'


def obras_con_la_norma(obras: Any, grafo: dict[str, Any], ws: Any, perfil: dict[str, Any], log=lambda _m: None) -> Any:
    """114:RF-73, RF-74 (T42): los ``ParametrosObras`` del agente con los límites de la norma por nivel, los módulos
    del catálogo que declara el perfil (``escalera.modulos_obra``) y su costo en valor presente
    (``agentes_norma.parametros_obras_del_perfil``), cuando el espacio tiene registro, catálogo y tablas de costo
    vigentes. Sin alguno, siguen los del perfil y se dice cuál falta: nunca un valor del código.

    Hasta el 2026-12-09 el enganche estaba escrito y nadie lo llamaba: la sombra juzgaba con los límites del perfil
    aunque el gemelo ya juzgaba con la biblioteca (RF-75)."""
    from datetime import date

    from ...adaptadores.agentes_norma import parametros_obras_del_perfil
    from ...adaptadores.madrl_obras import kv_comun_de
    from ...adaptadores.pit.armado import PitError, tablas_de_costos
    from ...dominio.metodologia_entregables import metodologia
    from . import services

    if not ((perfil.get('escalera') or {}).get('modulos_obra')):
        log('Norma del agente: el perfil no declara escalera.modulos_obra; obras y límites del perfil.')
        return obras
    kv = kv_comun_de(grafo)
    if kv is None:
        log('Norma del agente: la red no tiene una tensión común; límites del perfil.')
        return obras
    registro = services.registro_normativo_del_pide([])
    if registro is None:
        log('Norma del agente: el registro normativo no se lee; obras y límites del perfil.')
        return obras
    try:
        tablas, pendientes = tablas_de_costos(perfil, Path(getattr(ws, 'root', '.')), date.today().isoformat())
    except PitError as exc:
        log(f'Norma del agente: las tablas de costo no se leen ({exc}); obras y límites del perfil.')
        return obras
    for p in pendientes:
        log(f'Norma del agente: {p}.')
    nuevas, avisos = parametros_obras_del_perfil(obras, metodologia(registro, ENTREGABLE_OBRAS), kv, perfil, tablas,
                                                 registro)
    for a in avisos:
        log(f'Norma del agente: {a}.')
    log(f'Norma del agente: obras de {len(nuevas.modulos)} módulos del catálogo, límites '
        f'{nuevas.tension_min_pu:g}–{nuevas.tension_max_pu:g} p.u. ({ENTREGABLE_OBRAS}).')
    return nuevas


def carpeta_politica_masac() -> Path:
    """114:RF-27: la carpeta de la política MASAC del modo sombra, aparte de la MAPPO-GAT de las obras (RF-58). La deja
    aquí el aprendizaje continuo cuando el registro promueve un candidato de Colab (050:RF-59); hasta el 2026-12-08 la
    puerta lo aprobaba y no lo instalaba en ninguna parte."""
    return raiz_agente() / CARPETA_MASAC


def carpeta_politica_obras() -> Path:
    """114:RF-58: la carpeta de la política MAPPO-GAT de obras del modo sombra; la de MASAC (``modelo``) queda aparte."""
    return raiz_agente() / CARPETA_MAPPO


def carpeta_politica_operacion() -> Path:
    """114:RF-185: la política que propone el paso siguiente del conversor, en sombra."""
    return raiz_agente() / CARPETA_OPERACION


def agente_operacion(ws: Any, entregable: str, proyecto: str | None = None) -> dict:
    """114:RF-185: el paso siguiente que propone el agente de operación para dejar hecho ``entregable`` en este espacio.

    En sombra: no ejecuta nada. Si el paso es una tarea del catálogo, queda como plan que espera al operador. Cada
    propuesta queda registrada con lo que haría hoy el conversor, para medir cuántas acierta en trabajos reales."""
    from ...adaptadores import operacion_politica as op
    from ...adaptadores.acciones_conversor import CLASE_DE_CASILLA
    from ...aplicacion import director_agentes as da
    from ...aplicacion.asistente import almacen
    from ...dominio import operacion_conversor as oc
    from . import services
    from .jobs import registro_de_terminados

    if entregable not in oc.ENTREGABLES:
        raise UserError(f'El agente no opera «{entregable}».')
    proyecto = (proyecto or '').strip() or None
    if proyecto is not None and proyecto not in services.asistente_vocabulario(ws).get('proyecto', []):
        raise UserError(f'El proyecto {proyecto} no está en este espacio.')
    casillas = sorted(s for s in getattr(ws, 'inputs', None) or {} if s in CLASE_DE_CASILLA)
    clase = next((CLASE_DE_CASILLA[s] for s in casillas), None)
    filas = [f for f in op.leer_jsonl(registro_de_terminados()) if f.get('workspace_id') == ws.id]
    s = op.situacion(filas, entregable)
    out: dict[str, Any] = {'entregable': entregable, 'en_uso': False, 'hecho': not s['pendientes'], 'plan': None,
                           'marcador': op.marcador(almacen.leer('agente_operacion'), op.leer_jsonl(registro_de_terminados()))}
    if out['hecho']:
        return out
    if clase is None:
        raise UserError('Elija primero los ficheros de la red en «Entradas».')
    carpeta = carpeta_politica_operacion()
    if not (carpeta / 'modelo.json').is_file():
        return out
    try:
        r = op.proponer(carpeta, entregable=entregable, clase=clase, situacion_=s, asignadas=casillas,
                        cargada=bool(getattr(ws, 'loaded_at', None)))
    except op.OperacionError as exc:
        raise UserError(str(exc)) from exc
    out.update(en_uso=True, propuesta=r)
    almacen.anotar('agente_operacion', {'espacio': ws.id, 'entregable': entregable, 'accion': r['accion'],
                                        'modulo': oc.MODULO_DE_TAREA.get(r['accion']), 'hoy': r['hoy'],
                                        'coincide_con_hoy': r['coincide_con_hoy'], 'ya_terminados': len(filas)})
    if r['tarea']:
        estado = {'proyecto': proyecto} if proyecto else {}
        out['plan'] = services.plan_propuesto(ws, da.decision_del_agente(r['tarea'], estado, r['texto']), estado)
    return out


#: 114:RF-138: junto a una política instalada tras pasar su puerta: su familia, su versión y de dónde salió. Sin este
#: fichero la política solo propone en sombra; con él, entra en la escalera de obras como una alternativa más.
PROMOCION = 'promocion.json'


def instalar_promovida(modelo: Path, *, familia: str, version: str, origen: str, log=lambda _m: None) -> Path:
    """114:RF-138: deja la política que pasó su puerta en su carpeta (MAPPO-GAT en ``modelo_mappo``, MASAC en
    ``modelo``), con la anterior guardada para volver atrás, su puerta de control (RF-122) y su ``promocion.json``."""
    from datetime import datetime

    from ...adaptadores.masac_sombra import instalar_politica
    from ...dominio.util import write_json_atomic

    destino = {'madrl_obras': carpeta_politica_obras, 'masac_operacion': carpeta_politica_operacion}.get(
        familia, carpeta_politica_masac)()
    destino.parent.mkdir(parents=True, exist_ok=True)
    instalar_politica(modelo, destino)
    write_json_atomic(destino / PROMOCION, {'familia': familia, 'version': str(version), 'origen': origen,
                                            'instalada': datetime.now().isoformat(timespec='seconds')})
    if familia != 'masac_operacion':       # la puerta de control es de las obras; la operación siempre pide confirmación
        registrar_control(destino, log)
    return destino


def promocion_de(carpeta: Path) -> dict[str, Any] | None:
    """114:RF-138: la familia y la versión de la política promovida de ``carpeta``; ``None`` si no pasó su puerta."""
    try:
        datos = json.loads((carpeta / PROMOCION).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    if not isinstance(datos, dict) or not datos.get('familia') or not datos.get('version'):
        return None
    return {'familia': str(datos['familia']), 'version': str(datos['version'])}


def obras_del_agente_para_la_escalera(grafo: dict[str, Any], log=lambda _m: None) -> dict[str, Any] | None:
    """114:RF-138: lo que propone la política MAPPO-GAT promovida en la red de «Con proyecto» que lee el oráculo, para
    que la escalera lo mida como una alternativa más. ``None`` (la escalera sigue como hoy) sin política promovida o si
    no se puede proponer; nunca para la escalera."""
    from ...adaptadores.madrl_obras import EntornoError, exigir_contrato, exigir_reglas
    from ...adaptadores.madrl_puerta import obras_de_la_politica, parametros_de

    carpeta = carpeta_politica_obras()
    procedencia = promocion_de(carpeta)
    if procedencia is None:
        return None
    try:
        manifiesto = json.loads((carpeta / 'modelo.json').read_text(encoding='utf-8'))
        exigir_contrato(manifiesto, 'La política promovida')                                # 114:RF-103
        exigir_reglas(manifiesto, 'La política promovida')                                  # 114:RF-113
        parametros = parametros_de(manifiesto)
        politica = politica_de_obras()
        _medida, obras = obras_de_la_politica(grafo, parametros, politica,
                                              factor_valle=manifiesto.get('factor_valle'))
    except (UserError, EntornoError, ImportError, OSError, ValueError, KeyError, TypeError) as exc:
        log(f"Agente en la escalera: la política {procedencia['familia']} {procedencia['version']} no propone "
            f"({exc}); la escalera sigue con sus alternativas.")
        return None
    return {'procedencia': procedencia, 'obras': obras}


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
    pinn, sin_pinn = pinn_en_uso(ctx.log, grafo)                                            # 082:RF-108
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
    juez = r.get('juez')                                                                    # 114:RF-119
    if juez and juez['estado'] == 'hecho':
        ctx.log('Motor abierto: la propuesta ' + ('pasaría el escudo de cortocircuito y fiabilidad'
                                                  if juez['admitida'] else f"no pasaría el escudo: {juez['motivo']}")
                + (f"; flujo {juez['flujo']['estudio']} ({juez['flujo']['estado']})" if juez.get('flujo') else '')
                + '.')
        for estudio, motivo in sorted(juez['pendientes'].items()):
            ctx.log(f'Motor abierto: {estudio} sin calcular ({motivo}).')
    elif juez:
        ctx.log(f"Motor abierto: {juez['motivo']}; la propuesta sigue.")
    quien = {'agente': 'acierta el agente', 'regla': 'acierta la regla actual', 'empate': 'empatan'}[r['acierta']]
    ctx.log(f'Propuesta en sombra de {project}: {quien}. No se aplicó nada.')
    ctx.log(f"Explicación: {r['explicacion']['texto']}")  # 114:RF-49
    for motivo in r['publicacion']['motivos']:
        ctx.log(f'No se publica: {motivo}.')
    # «entrenada» sigue en la respuesta de la API: desde 114:RF-57 la web ya no entrena ninguna.
    return {'project': project, 'entrenada': False, 'propuesta': r['propuesta'], 'acierta': r['acierta'],
            'aplicada': False}


def cartera_del_agente_en_el_pide(ws: Any, ctx: Any, project: str, feeders: list[str], candidatas: list,
                                  pesos: dict[str, float] | None) -> dict[str, Any] | None:
    """114:RF-115, RF-120 y RF-126: en el PIDE, la política MASAC instalada juega los años del corto plazo sobre la red
    del proyecto, con la demanda de la proyección aceptada; su cartera pasa por los criterios de selección del PIDE
    frente a las candidatas del diagnóstico, y el VNR recibe sus avisos. Va en sombra: no se aplica ni cambia la
    cartera del PIDE, que sigue siendo la de la escalera.

    La demanda entra como factor de cada alimentador y año, no en la observación: la política se entrenó sin ella y
    con ella cambiaría de tamaño. Sin la política, sin sus reglas vigentes o sin la proyección, se dice y el PIDE
    sigue."""
    from datetime import date

    from ...adaptadores.madrl_anios import AniosError, EntornoAnios, jugar_anios
    from ...adaptadores.madrl_modulos import MadrlModulosError, cartera_a_los_modulos
    from ...adaptadores.madrl_obras import motivo_de_reglas
    from ...adaptadores.masac_entorno import EntornoAgenteError, parametros_de

    carpeta = carpeta_politica_masac()
    if not (carpeta / 'modelo.json').is_file():
        ctx.log('Cartera del agente: no hay política MASAC instalada; el PIDE sigue con la escalera.')
        return None
    manifiesto = json.loads((carpeta / 'modelo.json').read_text(encoding='utf-8'))
    motivo = motivo_de_reglas(manifiesto, 'La política MASAC instalada')
    if motivo or not manifiesto.get('parametros'):
        ctx.log(f"Cartera del agente: {motivo or 'la política MASAC no trae sus parámetros'}; no se propone.")
        return None
    demanda = demanda_del_proyecto(ws, project, ctx.log)
    if demanda is None or not demanda.por_alimentador:
        ctx.log('Cartera del agente: sin la proyección aceptada del proyecto no hay años que jugar.')
        return None
    from ...adaptadores.masac_politica import cargar_masac

    base = date.today().year
    anios = list(range(base, base + int(demanda.periodo) + 1))
    factores = {str(c): {base + k: float(demanda.factor(c, k)) for k in range(1, int(demanda.periodo) + 1)}
                for c in demanda.por_alimentador}
    try:
        entorno = EntornoAnios(red_del_proyecto(project, 'sin_proyecto', list(feeders)),
                               parametros_de(manifiesto['parametros']), anios, factores=factores)
        agente = cargar_masac(carpeta)
        if {k: tuple(v) for k, v in entorno.dimensiones().items()} != {k: tuple(v) for k, v in agente.dims.items()}:
            ctx.log('Cartera del agente: la red del proyecto da otras dimensiones que las de la política; no se propone.')
            return None
        ctx.check_cancel()
        jugar_anios(entorno, lambda a, o, m: agente.actuar(a.split(':', 1)[0], o, m, deterministico=True), semilla=1)
        modulos = cartera_a_los_modulos(entorno, candidatas, pesos)
    except (AniosError, EntornoAgenteError, MadrlModulosError, ValueError, KeyError) as exc:
        ctx.log(f'Cartera del agente: no se propone ({exc}); el PIDE sigue con la escalera.')
        return None
    res = entorno.resultado('agente_en_sombra')
    for aviso in modulos['avisos']:
        ctx.log(f'Cartera del agente: {aviso}.')
    pide = modulos.get('pide')
    ctx.log(f"Cartera del agente en sombra: {len(modulos['cartera'])} obras de {anios[0]} a {anios[-1]}, en norma "
            f"{'sí' if res.get('en_norma') else 'no'}" + (f", {pide['media']:.2f} con los criterios del PIDE" if pide
                                                           else '') + '. No se aplicó nada.')
    return {'aplicada': False, 'anios': anios, 'en_norma': bool(res.get('en_norma')), 'cartera': modulos['cartera'],
            'vnr': modulos['vnr'], 'pide': pide, 'avisos': modulos['avisos']}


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


def modo_de_la_politica() -> tuple[str, str]:
    """114:RF-7, RF-122: el modo que la puerta de control dejó registrado para la política de obras, y por qué.

    Hasta el 2026-12-09 ``estado`` decía «sombra» escrito a mano: un veredicto de control registrado no se veía en la web.
    Aunque diga «control», la web sigue sin aplicar nada por su cuenta: lo aplica el operador.
    """
    from ...adaptadores.registro_control import modo_registrado

    return modo_registrado(carpeta_politica_obras())


def registrar_control(carpeta: Path, log=lambda _m: None) -> dict[str, Any]:
    """114:RF-122, RF-113 y 082:RF-18: al instalar una política traída de Colab, la puerta de control decide con la
    evidencia que hay y deja su veredicto junto a la política.

    La evidencia por sistema (VP de la política y de la escalera, violaciones tras el escudo, si el sistema estaba en el
    entrenamiento) la trae la política en ``evidencia_control.json``; la concordancia del «factible» con DIgSILENT es la
    congelada por la escalera de esta máquina. Lo que falte no se inventa: la puerta deja la política en sombra y dice
    qué faltó.
    """
    from ...adaptadores import pf_arnes
    from ...adaptadores.registro_control import modo_registrado, registrar_veredicto
    from ...dominio import concordancia_oraculo as co
    from ...dominio.puerta_control import veredicto_de_control

    def leer(ruta: Path, falta: str) -> Any:
        try:
            return json.loads(ruta.read_text(encoding='utf-8'))
        except FileNotFoundError:
            log(f'Puerta de control: {falta}.')
        except (OSError, ValueError) as exc:
            log(f'Puerta de control: {ruta.name} no se lee ({exc}).')
        return None

    manifiesto = leer(carpeta / 'modelo.json', 'la política no trae su manifiesto') or {}
    evidencia = leer(carpeta / EVIDENCIA_CONTROL, 'la política no trae su evaluación por sistema') or []
    sistemas = (evidencia.get('sistemas') or []) if isinstance(evidencia, dict) else evidencia
    concordancia = leer(pf_arnes.ruta_cola().parent / co.FICHERO_CONGELADO,
                        'aún no hay variantes medidas en DIgSILENT con que medir la concordancia') or []
    v = veredicto_de_control(sistemas if isinstance(sistemas, list) else [], concordancia,
                             huella_reglas_politica=manifiesto.get('reglas'))
    registrar_veredicto(carpeta, v)
    modo, motivo = modo_registrado(carpeta)
    log(f'Puerta de control: {modo} ({motivo}).')
    for m in v['motivos']:
        log(f'Puerta de control: {m}.')
    return {'modo': modo, 'motivo': motivo, 'motivos': list(v['motivos'])}


def estado(ws: Any, project: str) -> dict[str, Any]:
    """Las propuestas del proyecto y el marcador frente a la regla actual (114:RF-7); el modo es el registrado por la
    puerta de control (RF-122), sombra mientras no haya uno vigente."""
    project = exigir_vinculado(ws, project)
    reg = _registro()
    modelo = carpeta_politica_obras() / 'modelo.json'
    modo, motivo = modo_de_la_politica()
    return {'project': project, 'modo': modo, 'motivo_modo': motivo, 'aciertos': reg.aciertos(proyecto=project),
            'propuestas': [_vista(f) for f in reg.propuestas(proyecto=project)[:PROPUESTAS_LEIDAS]],
            'hay_politica': modelo.is_file(), 'pide_banco': pide_banco(project)}          # 114:RF-97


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
    # 114:RF-122: con qué modo se decidió; ni en control se aplica nada desde aquí (RF-9).
    return {'id': ident, 'estado': d['estado'], 'confirmo': d['confirmo'], 'aplicada': False,
            'modo': modo_de_la_politica()[0]}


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
        crono = getattr(ctx, 'cronometro', None)
        presupuesto = (datos_perfil().get('escalera') or {}).get('presupuesto_s') or {}
        r = episodios_de_escalera(resultado, AlmacenEpisodios(raiz_agente() / 'episodios'), proyecto=project,
                                  contexto_nativo=nativo, empresa=str(datos_perfil().get('codigo_empresa') or ''),
                                  fase=fase, ofrecidas=ofrecidas, grafo_de=grafo_de, objetivos=objetivos,
                                  demanda=demanda, correcciones_de=correcciones_de, contrato=contrato,
                                  cuadres=cuadres_de_la_calibracion(ws, project, feeders),       # 114:RF-127
                                  segundos=crono.de_digsilent() if crono else None,              # 114:RF-153
                                  presupuesto_s=presupuesto.get('por_alimentador'))
    except (UserError, CoordinacionError, OSError, ValueError, KeyError, TypeError) as exc:
        ctx.log(f'Episodios del agente: no se guardan ({exc}); la escalera sigue.')
        return None
    ctx.log(f"Episodios del agente: {len(r['guardados'])} guardados, {len(r['repetidos'])} ya estaban, "
            f"de la fuente {r['separacion']['fuente']}.")  # 114:RF-45
    for aviso in r['avisos']:
        ctx.log(f'Episodios del agente: {aviso}.')
    return r


def _correcciones_en_disco(ws: Any, project: str, demos: list[dict[str, Any]]) -> None:
    """116:RF-55: las correcciones de lo que no converge, junto a las variantes medidas, para ``dataset_regulatorio``."""
    if getattr(ws, 'out_dir', None) is None:
        return
    with (Path(ws.out_dir) / 'correcciones_convergencia.jsonl').open('a', encoding='utf-8') as f:
        f.writelines(json.dumps({**d, 'proyecto': project}, ensure_ascii=False, default=str) + '\n' for d in demos)


def guardar_demostraciones(ws: Any, ctx: Any, project: str, resultado: dict[str, Any]) -> dict[str, Any] | None:
    """114:RF-110, RF-45: al terminar la calibración, cada corrección del conversor ante un flujo que no convergía (los
    transformadores cambiados por rondas y los intentos del flujo de DIgSILENT de cada informe) queda en el almacén de
    episodios de los agentes, con la fuente del proyecto.

    Lo llama la calibración de la web; no la para nunca: lo que no se pueda guardar se dice en el registro del trabajo.
    """
    from ...adaptadores.coordinacion_agentes import (
        AlmacenEpisodios,
        CoordinacionError,
        episodio_de_demostracion,
        separacion_de,
    )
    from ...adaptadores.correcciones_convergencia import demostraciones
    from ...dominio.perfil_empresa import datos_perfil
    from . import services

    informes = [i for i in resultado.get('informes') or [] if isinstance(i, dict) and i.get('feeder')]
    try:
        demos = demostraciones(resultado_calibracion=resultado,
                               informes_digsilent={str(i['feeder']): i for i in informes})
        if not demos:
            return None
        _correcciones_en_disco(ws, project, demos)                                    # 116:RF-55
        nativo = services.native_action_context(ws, project, [str(i['feeder']) for i in informes], 'calibracion')
        separacion = separacion_de(nativo, str(datos_perfil().get('codigo_empresa') or ''))
        almacen = AlmacenEpisodios(raiz_agente() / 'episodios')
        guardadas = sum(almacen.guardar(episodio_de_demostracion(d, proyecto=project, separacion=separacion))
                        for d in demos)
    except (UserError, CoordinacionError, OSError, ValueError, KeyError, TypeError) as exc:
        ctx.log(f'Demostraciones del agente: no se guardan ({exc}); la calibración sigue.')
        return None
    buenas = sum(1 for d in demos if d.get('ejemplo') == 'bueno')
    ctx.log(f'Demostraciones del agente: {guardadas} correcciones de convergencia guardadas de {len(demos)} '
            f'({buenas} que convergieron), de la fuente {separacion["fuente"]}.')
    return {'guardadas': guardadas, 'demostraciones': len(demos), 'buenas': buenas}


def guardar_propuesta_descartada(ws: Any, ctx: Any, project: str, descarte: dict[str, Any]) -> bool:
    """114:RF-140: la propuesta del agente promovido que el oráculo o DIgSILENT descartaron queda como episodio, con la
    fuente del proyecto, para el reentreno. Lo llama la escalera de la web; nunca la para."""
    from ...adaptadores.coordinacion_agentes import (
        AlmacenEpisodios,
        CoordinacionError,
        episodio_de_propuesta_descartada,
        separacion_de,
    )
    from ...dominio.perfil_empresa import datos_perfil
    from . import services

    try:
        nativo = services.native_action_context(ws, project, [str(descarte.get('alimentador') or '')], 'obras')
        separacion = separacion_de(nativo, str(datos_perfil().get('codigo_empresa') or ''))
        return AlmacenEpisodios(raiz_agente() / 'episodios').guardar(
            episodio_de_propuesta_descartada(descarte, proyecto=project, separacion=separacion))
    except (UserError, CoordinacionError, OSError, ValueError, KeyError, TypeError) as exc:
        ctx.log(f'Propuesta del agente: su episodio no se guarda ({exc}); la escalera sigue.')
        return False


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

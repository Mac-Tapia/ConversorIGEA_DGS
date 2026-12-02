"""El agente MASAC en sombra desde la web: propone, se lee y el operador confirma o deshace (spec 114, T4).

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
#: Episodios con que se entrena la primera política, en CPU, si aún no hay ninguna.
EPISODIOS_PRIMERA_POLITICA = 30
#: Propuestas que devuelve la lectura: la web muestra la última y el marcador de todas.
PROPUESTAS_LEIDAS = 10
VARIABLE_DATOS = 'CSG_AGENTE_DATA'
CASOS = ('sin_proyecto', 'con_proyecto')


def raiz_agente() -> Path:
    """``CSG_AGENTE_DATA`` o ``_agente_masac`` junto a los espacios de la web: siempre local, como el gemelo."""
    env = os.environ.get(VARIABLE_DATOS, '').strip()
    if env:
        return Path(env)
    from ...dominio.runtime_paths import raiz_datos_web

    return raiz_datos_web() / '_agente_masac'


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
    from ...adaptadores.madrl_obras import subred, zonas_por_alimentador

    grafo = red_del_gemelo(BuferEpisodios().consultar(Consulta(proyecto=project, caso=caso)))
    if grafo is None:
        raise UserError(f'No hay red capturada de «{project}» en «{caso}»: calibre o estudie el proyecto antes, '
                        'y el gemelo la guarda.')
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


def _terna_del_capex(ws: Any, esc: dict, log) -> tuple[float | None, str]:
    """114:RF-29: el costo por km de la terna nueva en el libro CAPEX vigente del espacio, en la moneda de trabajo."""
    from ...adaptadores.entrada.capex import leer_capex_con_procedencia
    from ...aplicacion import escalera_optima as eo
    from ...aplicacion.pide_economia import costos_en_moneda_de_trabajo, costos_por_alternativa
    from ...dominio.perfil_empresa import datos_perfil
    from . import services
    try:
        vigente = services.capex_vigente(ws)
        if not vigente:
            return None, ''
        conf = (datos_perfil().get('planificacion') or {}).get('capex') or {}
        obras, _avisos, _recibo = leer_capex_con_procedencia(
            Path(vigente['ruta']), conf, contexto_unidades={'moneda': esc.get('moneda'),
                                                             'escala_aplicada': esc.get('escala_capex'), 'tipo_cambio': None})
        terna = costos_en_moneda_de_trabajo(costos_por_alternativa(obras), esc.get('escala_capex')).get(
            eo.ALTERNATIVA['terna']) or {}
    except Exception as exc:  # noqa: BLE001 - sin CAPEX legible, la cadena sigue con el oficial; se dice
        log(f'Costos del agente: el libro CAPEX no se lee ({exc}).')
        return None, ''
    if terna.get('costo_unitario') and _en_km(terna.get('unidad', 'km'), 'km'):
        return float(terna['costo_unitario']), f"libro CAPEX {vigente['nombre']}"
    return None, ''


def costos_de_red(ws: Any, log=lambda _m: None) -> dict[str, float | None]:
    """114:RF-29: el costo del banco y de un km de terna, de los mismos sitios que la escalera.

    El banco, el de ``escalera.costos_unitarios.bancos`` del perfil; la terna, por km, el del perfil, el del libro CAPEX
    vigente del espacio (``capex_vigente``, con la moneda y la escala del perfil, como el PIDE) o el oficial de
    Osinergmin (SICODI) de ``escalera.costos_osinergmin``, en ese orden. No pasa por los parámetros enteros de la escalera: esos piden el
    tipo de cambio de los precios de pérdidas, que escribe el operador en la web, y aquí no se usan. Sin costos, el banco
    queda con su peso de siempre y no se ofrecen ternas, y se dice.
    """
    from ...aplicacion import escalera_optima as eo
    from ...dominio.perfil_empresa import datos_perfil
    esc = datos_perfil().get('escalera') or {}
    propios = esc.get('costos_unitarios') or {}
    banco = propios.get('bancos')
    terna = propios.get(eo.ALTERNATIVA['terna'])
    origen = 'perfil'
    if not terna and ws is not None:
        terna, origen = _terna_del_capex(ws, esc, log)
    if not terna and ws is not None:
        from . import services
        oficiales, avisos = services.costos_osinergmin_de_la_escalera(getattr(ws, 'root', None), datos_perfil(),
                                                                 str(esc.get('moneda') or ''))
        for a in avisos:
            log(f'Costos del agente: {a}')
        oficial = oficiales.get(eo.ALTERNATIVA['terna']) or {}
        if oficial.get('costo_unitario') and _en_km(oficial.get('unidad', 'km'), 'km'):
            terna, origen = oficial['costo_unitario'], oficial.get('origen') or 'osinergmin'
    # 114:RF-35: hacer automático un banco fijo existente, de ``escalera.costos_unitarios.banco_automatico``; sin él no
    # se ofrece, y la factibilidad (RF-34) dice si una sobretensión de valle se queda sin acción.
    automatico = propios.get('banco_automatico')
    log(f"Costos del agente: banco {banco if banco else 'sin costo del perfil'}; terna por km "
        f"{f'{terna} ({origen})' if terna else 'sin costo: no se ofrecen ternas'}; banco automático "
        f"{automatico if automatico else 'sin costo del perfil (escalera.costos_unitarios.banco_automatico): no se ofrece'}.")
    return {'banco': float(banco) if banco else None, 'terna_km': float(terna) if terna else None,
            'banco_automatico': float(automatico) if automatico else None}


def parametros_de_red(grafo: dict[str, Any], banco_kvar: float | None, *, ws: Any = None, feeders: list[str] = (),
                      log=lambda _m: None):
    """Los límites del perfil (los mismos de los estudios) y el banco del perfil por tensión, o el que pide el operador.

    114:RF-28, RF-29: con el espacio, además, el factor de valle de su medición y los costos del banco y de la terna de
    la escalera; maniobras y pérdidas, con sus mismos pesos en bancos.
    """
    from collections import Counter

    from ...adaptadores.madrl_obras import ParametrosObras
    from ...adaptadores.masac_entorno import ParametrosAgente
    from ...aplicacion.estudios_pf import EstudiosError, limites_de_perfil
    from ...dominio.perfil_empresa import PerfilError, bancos_kvar_por_tension, datos_perfil

    try:
        limites = limites_de_perfil()
        por_tension = bancos_kvar_por_tension(datos_perfil())
    except (EstudiosError, PerfilError) as exc:
        raise UserError(str(exc)) from exc
    if banco_kvar is None and por_tension:
        # La tensión de media más frecuente de la red: la de sus alimentadores.
        kv = Counter(round(float(d.get('kv') or 0), 1) for d in (grafo.get('nodos') or {}).values()
                     if 1 <= float(d.get('kv') or 0) < 35).most_common(1)
        if kv:
            banco_kvar = next((v for t, v in por_tension.items() if abs(t - kv[0][0]) <= 0.2), None)
    if banco_kvar is None:
        raise UserError('Indique el tamaño del banco en kvar: el perfil de empresa no lo da para la tensión de esta red.')
    costos = costos_de_red(ws, log) if ws is not None else {'banco': None, 'terna_km': None, 'banco_automatico': None}
    banco = costos['banco'] or PESOS_SOMBRA['costo_banco']
    obras = ParametrosObras(limites.tension_min_pu, limites.tension_max_pu, limites.cargabilidad_max_pct,
                            banco_kvar / 1000.0, banco, costo_terna_km=costos['terna_km'], candidatos=3, max_bancos=3,
                            max_pasos=4)
    return ParametrosAgente(obras, MANIOBRA_EN_BANCOS * banco, PERDIDAS_MW_EN_BANCOS * banco,
                            factor_valle=factor_valle_de_red(ws, list(feeders), log) if ws is not None else None,
                            costo_banco_automatico=costos.get('banco_automatico'))


def _politica(entorno, ctx) -> tuple[Any, bool]:
    """La política guardada si vale para estos huecos de acción; si no hay ninguna, se entrena la primera en CPU."""
    from ...adaptadores.masac_politica import ConfigMASAC, cargar_masac, entrenar_masac, guardar_masac

    carpeta = raiz_agente() / 'modelo'
    if (carpeta / 'modelo.json').is_file():
        politica = cargar_masac(carpeta)
        if politica.dims == entorno.dimensiones():
            return politica, False
        ctx.log('La política guardada es de otros huecos de acción: se entrena otra para estos.')
    ctx.log(f'Aún no hay política del agente: se entrena una en CPU con {EPISODIOS_PRIMERA_POLITICA} episodios.')

    def avance(hechos: int, total: int) -> None:
        ctx.check_cancel()
        ctx.progress(hechos, total + 1, 'Entrenando la política del agente')

    politica, _curva = entrenar_masac(entorno, ConfigMASAC(episodios=EPISODIOS_PRIMERA_POLITICA), al_episodio=avance)
    guardar_masac(carpeta, politica, origen='primera política, entrenada desde la web')
    return politica, True


def proponer(ws: Any, ctx: Any, project: str, feeders: list[str], caso: str, banco_kvar: float | None) -> dict[str, Any]:
    """El trabajo: la red del gemelo, la política y la propuesta en sombra junto a la escalera, registrada."""
    from ...adaptadores.masac_entorno import EntornoAgente
    from ...adaptadores.masac_sombra import proponer_en_sombra

    project = exigir_vinculado(ws, project)
    if caso not in CASOS:
        raise UserError(f'El caso es «sin_proyecto» o «con_proyecto», no «{caso}».')
    grafo = red_del_proyecto(project, caso, feeders)
    p = parametros_de_red(grafo, banco_kvar, ws=ws, feeders=list(feeders), log=ctx.log)
    politica, entrenada = _politica(EntornoAgente(grafo, p), ctx)
    ctx.progress(1, 1, 'Proponiendo en sombra')
    contexto = {'espacio': ws.id, 'proyecto': project, 'caso': caso, 'feeders': list(feeders)}
    r = proponer_en_sombra(grafo, p, politica, registro=_registro(), contexto=contexto)
    quien = {'agente': 'acierta el agente', 'regla': 'acierta la regla actual', 'empate': 'empatan'}[r['acierta']]
    ctx.log(f'Propuesta en sombra de {project}: {quien}. No se aplicó nada.')
    return {'project': project, 'entrenada': entrenada, 'propuesta': r['propuesta'], 'acierta': r['acierta'],
            'aplicada': False}


def _vista(f: dict[str, Any]) -> dict[str, Any]:
    """Lo que necesita la web de una propuesta: sin las observaciones del agente, que son para entrenar."""
    resumen = ('en_norma', 'costo', 'costo_maniobras', 'vm_min', 'perdidas_mw', 'obras')
    return {'propuesta': f['propuesta'], 'fecha': f.get('fecha'), 'caso': f.get('caso'), 'feeders': f.get('feeders') or [],
            'acierta': f['acierta'], 'agente': {k: f['agente'].get(k) for k in resumen},
            'regla': {k: f['regla'].get(k) for k in resumen},
            'decisiones': [{'id': d['id'], 'agente': d['agente'], 'tipo': d['accion']['tipo'],
                            'elemento': d['accion']['elemento'], 'explicacion': d['explicacion'],
                            'estado': d['estado'], 'confirmo': d['confirmo']} for d in f['decisiones']]}


def estado(ws: Any, project: str) -> dict[str, Any]:
    """Las propuestas del proyecto y el marcador frente a la regla actual (114:RF-7)."""
    project = exigir_vinculado(ws, project)
    reg = _registro()
    modelo = raiz_agente() / 'modelo' / 'modelo.json'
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
    return {'id': ident, 'estado': d['estado'], 'confirmo': d['confirmo'], 'aplicada': False}

#!/usr/bin/env python
"""Verifica en DIgSILENT cada año del horizonte del PIDE (spec 024, T13, RF-51 a RF-53).

Para cada año pedido escala la demanda con el factor de escala de cargas del ``ComLdf``
((1 + tasa)^año), ejecuta el flujo en el caso pedido y diagnostica con la norma del perfil
(``convertersmartgrid.aplicacion.pide``). Al terminar devuelve el factor a su valor. Con
``casos_por_anio`` conserva casos/escenarios propios, en la carpeta de su tipo de estudio (118:RF-25:
``tipo_estudio`` ``pide`` o ``largo_plazo``; con ``corto_plazo``, el corto plazo por años, en la del PIDE); ``modo=anual`` continúa las
copias del corto plazo, con una proyección anual aceptada y obras físicas declaradas:
en el año que falla prueba, encima de las acumuladas, las obras candidatas en el orden de
la escalera (``alternativa``) y se queda con la primera que cumple (072 T14). Nunca cambia los casos
originales ni sustituye un perfil anual ausente por la tasa.

    python tools/pide_pf.py --plan plan.json --output-json informe.json

El plan: ``{"project", "folder", "feeders", "case", "tasa", "anios": [0, 4, 8, ...],
"limites": {...}, "native_action_context"}``. Con ``"contingencias": true`` el año 00 lleva además su N-1
(072:RF-180); el año 00 deja siempre en ``red_anio_00`` la P y la Q de tramos y SED y las pérdidas de los
transformadores (072:RF-181, RF-185).
El modo anual recibe además ``estudio_id``, ``corto_plazo``, ``anio_fin`` y
``proyeccion_anual`` (ruta/SHA del perfil con su evaluación). Con ``casos_por_anio``, ``estudios_por_anio``
(``contingencias``, ``confiabilidad``, ``protecciones`` con el plan de fallas de la 049 en ``protecciones``) y
``alternativas_por_anio`` (``codigo``, ``alimentador``, ``anio``, ``variaciones``) añaden los estudios de cada año y la
medida de cada alternativa con su obra sola (072:RF-160 a RF-163); ``anios_estudios`` y ``anios_estudios_con`` (años
relativos) acotan dónde se corren en «Sin proyecto» y en «Con proyecto», y una lista vacía es ninguno. La spec 072 y
``leer_proyeccion_anual`` documentan el contrato; la emite ``tools/proyeccion_anual.py``
(spec 031), no el pronóstico a 28 días de la 089.

Códigos de salida: 0 leído (con o sin problemas), 2 sin proyecto, sin caso o sin tasa,
1 error inesperado, 3 sin API.
"""
from __future__ import annotations

import argparse
import json
import traceback
import math
import re
from pathlib import Path

from cargas_pf import Alimentadores, activar_proyecto, clave_pf, flujo_de_carga, escala_de_carga, escribir_carga, escribir_entradas, error_relectura, crear_variacion, foto_carga, reguladores_al_dia, u_minima_de_fases
from casos_pf import (
    _escenario_de,
    _marcar,
    anio_del_plan,
    casos_de_la_carpeta,
    es_de_carga_nueva,
    quedo_sin_guardar,
    nombre_cargas_nuevas,
    objetos_de_variacion,
    rol_de,
)
from casos_pf import caso as caso_del_sistema
from digital_twin_snapshot_pf import CASOS, _caso, resultados
from estudios_pf import _num

from convertersmartgrid.adaptadores.digital_twin.native_snapshot import identidad_nativa
from convertersmartgrid.dominio.native_action import native_action_block_report
from convertersmartgrid.aplicacion.pide import PideError, diagnosticar, leer_json_con_huella, leer_proyeccion_anual
from convertersmartgrid.aplicacion.pide_corto_plazo import fraccion_acumulada, resumen_por_anio
from convertersmartgrid.dominio.comprobacion_flujo import comprobar_tras_flujo, texto_tras_flujo, UMBRAL_PU, UMBRAL_MW
from convertersmartgrid.dominio.carpetas_estudio import carpeta_estudio, marca_del_caso, reutilizacion, tipo_del_plan_pide


#: Los casos de cada año del PIDE, con su papel y su nombre (030:RF-1).
CASOS_DEL_ANIO = (('sin', 'Sin proyecto'), ('cargas', 'Cargas nuevas'), ('con', 'Con proyecto'))


def _carpeta(padre, nombre: str):
    """La subcarpeta ``nombre`` de ``padre``, creada si falta."""
    return next((x for x in padre.GetContents('*.IntFolder') if x.loc_name == nombre), None) \
        or padre.CreateObject('IntFolder', nombre)


def _ruta(padre, partes):
    """La carpeta de ``partes`` bajo ``padre`` (118:RF-25, ``carpetas_estudio``), creando las que falten."""
    for parte in partes:
        padre = _carpeta(padre, parte)
    return padre


def _del_operador(ruta: str, clase: str) -> PideError:
    """118:RF-25: lo que se llama igual y no lleva la marca del conversor es del operador: se dice y se para."""
    que = 'el caso' if clase == 'IntCase' else 'el escenario'
    return PideError(f'{que} «{ruta}» ya existe y no lleva la marca del conversor: es del operador y no se borra ni se '
                     'renombra. Renómbrelo o muévalo a otra carpeta y vuelva a lanzar el estudio.')


def origenes_del_pide(app, plan: dict) -> dict:
    """Los casos del proyecto que se copian a cada año: «Sin proyecto», «Cargas nuevas» y «Con
    proyecto», los del año de medición si los hay (030:RF-1)."""
    anio = anio_del_plan(plan)
    out = {}
    sin = caso_del_sistema(app, 'sin', anio) or _caso(app, 'Sin proyecto')
    if sin is not None:
        out['sin'] = sin
    cargas = _caso(app, nombre_cargas_nuevas(anio))
    if cargas is not None:
        out['cargas'] = cargas
    con = caso_del_sistema(app, 'con', anio)
    if con is not None:
        out['con'] = con
    return out


def fraccion_en(perfil, anio: int) -> float:
    """La fracción del total de una carga nueva en el año ``anio`` del PIDE: la acumulada de sus
    partes hasta él, 0 antes de la primera (030:RF-11, RF-15, RF-18). ``perfil``: ``[[año, acumulada]]``. La regla es
    una sola, la del plan del corto plazo, para que la web y DIgSILENT no den dos potencias al mismo año."""
    return fraccion_acumulada(perfil, anio)


def cargas_nuevas_del_proyecto(app, pedidas: list | None = None) -> dict[str, list]:
    """Las cargas (``ElmLod``) de las variaciones de carga nueva con su perfil de ingreso: el de
    ``pedidas`` (``[{'variacion', 'perfil'}]``) o entera en el año 00 (030:RF-9, RF-11, RF-15)."""
    perfiles = {str(p['variacion']): p.get('perfil') or [[int(p.get('anio') or 0), 1.0]]
                for p in pedidas or [] if p.get('variacion')}
    carpeta = app.GetProjectFolder('scheme')
    out: dict[str, list] = {}
    for v in (carpeta.GetContents('*.IntScheme', 1) if carpeta else []):
        if not es_de_carga_nueva(v):
            continue
        perfil = next((x for nombre, x in perfiles.items()
                       if v.loc_name == nombre or v.loc_name.startswith(nombre + '(')), [[0, 1.0]])
        for clase, nombre in objetos_de_variacion(v):
            if clase == 'ElmLod':
                out[nombre] = perfil
    return out


def demanda_de_las_cargas(app) -> dict[str, dict]:
    """118:RF-113: P, Q, escala y servicio de cada carga del caso activo, por su ruta: lo que guarda su escenario."""
    return {clave_pf(c): {'p': float(c.plini or 0.0), 'q': float(c.qlini or 0.0), 'escala': float(c.scale0),
                          'fuera': int(getattr(c, 'outserv', 0) or 0), 'nombre': c.loc_name}
            for c in app.GetCalcRelevantObjects('*.ElmLod') or []}


def _sin_numero(nombre: str) -> str:
    """El nombre sin el «(n)» que DIgSILENT añade al copiar."""
    return re.sub(r'\(\d+\)$', '', nombre)


def solo_las_nuevas(nuevas: dict[str, list], fotos: dict[str, dict]) -> dict[str, list]:
    """118:RF-114: las cargas nuevas con el nombre que tienen en la red, y solo las que «Sin proyecto» no tiene.

    La etapa de una carga nueva guarda también las fases de SED que ya existían, si se calibró con ella grabando: en dos
    sistemas (2026-12-29) eso hacía «nuevas» a 306 y 61 SED, que no crecían y en el año 00 quedaban apagadas. Y la carga de
    la etapa puede llamarse «X(2)» y la de la red «X(1)»: 34 de 42 y 24 de 34 no se reconocían, crecían como las demás y
    entraban enteras antes de su año."""
    existentes = {d['nombre'] for d in fotos['sin'].values()}
    propias = {n: perfil for n, perfil in nuevas.items() if n not in existentes}
    por_base: dict[str, list] = {}
    for n, perfil in propias.items():
        base = _sin_numero(n)
        # Dos cargas con el mismo nombre recortado: vale la que entra antes, para no dejar fuera demanda.
        if base not in por_base or perfil < por_base[base]:
            por_base[base] = perfil
    en_red = {d['nombre'] for rol in ('cargas', 'con') for d in (fotos.get(rol) or {}).values()} - existentes
    return {**propias, **{n: propias.get(n) or por_base[_sin_numero(n)] for n in en_red if _sin_numero(n) in por_base}}


def poner_la_demanda(app, foto: dict[str, dict], factores: dict[str, float], nuevas: dict[str, list], anio: int, *,
                     como_hoy: bool = False) -> list[str]:
    """118:RF-113: las cargas del caso activo, con la P, la Q y la escala que tiene su caso de hoy (``foto``) por el factor
    del año; las nuevas, con lo que entró hasta el año, sin crecer (030:RF-9, RF-18). ``como_hoy``: también las nuevas
    como en el caso de hoy. Las que no tienen factor no se tocan. Devuelve las que el caso de hoy no tiene.

    Un caso de año reutilizado guarda en su escenario la P y la Q de cuando se creó, y antes solo se le cambiaba la escala:
    los años de dos sistemas (2026-12-29) seguían con la demanda de antes de recalibrar y cumplían la norma que el caso de
    hoy no cumplía."""
    ajenas = []
    for c in app.GetCalcRelevantObjects('*.ElmLod') or []:
        clave = clave_pf(c)
        hoy, nueva = foto.get(clave), c.loc_name in nuevas
        if nueva and not como_hoy:
            f = fraccion_en(nuevas[c.loc_name], anio)
            c.outserv = 0 if f > 0 else 1
            # La que hoy está a escala 0 (apagada) no deja sin potencia al año en que ya entró.
            c.scale0 = ((hoy or {}).get('escala') or 1.0) * f
            continue
        if not nueva and clave not in factores:
            continue
        if hoy is None:
            ajenas.append(c.loc_name)
            continue
        if abs(float(c.plini or 0.0) - hoy['p']) > 1e-9 or abs(float(c.qlini or 0.0) - hoy['q']) > 1e-9:
            escribir_entradas(c, hoy['p'], hoy['q'])
        if int(getattr(c, 'outserv', 0) or 0) != hoy['fuera']:
            c.outserv = hoy['fuera']
        c.scale0 = hoy['escala'] * (1.0 if nueva else factores[clave])
    return sorted(ajenas)


def factores_de_las_cargas(app, factor_de, alimentador_en_sin: dict[str, float], factor_de_carga=None) -> dict[str, float]:
    """El factor del año de cada carga del caso activo: el suyo propio (030:RF-26), el de su alimentador o, si en este caso
    no cuelga de ninguno (pasó a una troncal o a una SET nueva), el que tenía en «Sin proyecto» (118:RF-113)."""
    out = {}
    for elm in app.GetActiveProject().GetContents('*.ElmFeeder', 1):
        f = factor_de(elm)
        if f is None:
            continue
        for c in elm.GetObjs('ElmLod'):
            propio = factor_de_carga(c) if factor_de_carga is not None else None
            out[clave_pf(c)] = f if propio is None else propio
    return {**alimentador_en_sin, **out}


def _exigir_destino_anual(copia, origen, carpeta, nombre, clase):
    """072:RF-23/28: AddCopy no autoriza escribir sin identificar su destino nuevo."""
    if (copia is None or copia.GetClassName() != clase
            or clave_pf(copia) == clave_pf(origen)
            or clave_pf(copia.GetParent()) != clave_pf(carpeta) or copia.loc_name != nombre):
        raise PideError(f'no se creó una copia anual independiente de {clase}')


def _comprobar_copia_activa(app, caso, escenario):
    actual, esc_actual = app.GetActiveStudyCase(), app.GetActiveScenario()
    if (actual is None or clave_pf(actual) != clave_pf(caso) or escenario is None
            or esc_actual is None or clave_pf(esc_actual) != clave_pf(escenario)):
        raise PideError('el caso y escenario activos no son la copia anual identificada')


def _estado_de_maniobra(app) -> dict:
    """118:RF-89: abierto o cerrado cada interruptor y en servicio o no cada tramo del caso activo, por su ruta."""
    return {clave_pf(o): (o, atributo, getattr(o, atributo))
            for clase, atributo in (('ElmCoup', 'on_off'), ('StaSwitch', 'on_off'), ('ElmLne', 'outserv'))
            for o in app.GetCalcRelevantObjects(f'*.{clase}') or [] if getattr(o, atributo, None) is not None}


def _foto_del_origen(app) -> dict:
    """118:RF-89: lo que un caso de año reutilizado tiene que tener de su origen, con el origen activo."""
    ldf = app.GetFromStudyCase('ComLdf')
    return {'variaciones': list(app.GetActiveNetworkVariations() or []),
            'hora': int(getattr(app.GetActiveStudyCase(), 'iStudyTime', 0) or 0),
            'iopt_at': int(getattr(ldf, 'iopt_at', 0) or 0), 'maniobra': _estado_de_maniobra(app),
            'fuentes': {clave_pf(x): float(x.usetp) for x in app.GetCalcRelevantObjects('*.ElmXnet') or []
                        if getattr(x, 'usetp', None) is not None}}


def poner_la_operacion(app, foto: dict, *, maniobras: bool = True) -> list[str]:
    """118:RF-116: la tensión de cada fuente y, con ``maniobras``, los interruptores y tramos del caso activo como en
    ``foto``. Devuelve lo que cambió."""
    cambiados = []
    for x in app.GetCalcRelevantObjects('*.ElmXnet') or []:
        suya = foto['fuentes'].get(clave_pf(x))
        if suya is not None and getattr(x, 'usetp', None) is not None and abs(float(x.usetp) - suya) > 1e-7:
            x.usetp = suya
            cambiados.append(x.loc_name)
    if maniobras:
        for clave, (o, atributo, valor) in _estado_de_maniobra(app).items():
            suya = foto['maniobra'].get(clave)
            if suya is not None and suya[2] != valor:
                setattr(o, atributo, suya[2])
                cambiados.append(o.loc_name)
    return sorted(cambiados)


def poner_al_dia_el_reutilizado(app, caso, foto: dict, retirables=(), retiradas: list | None = None) -> list[str]:
    """118:RF-89: el caso de un año que ya existía recibe las variaciones que su origen ganó desde entonces, con la
    hora, el ajuste de tomas y las maniobras que las acompañan; con el escenario del año activo. Devuelve las variaciones.

    Pisco (2026-12-17): los años 08 a 20 se copiaron antes de que «Con proyecto» tuviera sus quince obras y sus
    dieciséis cargas nuevas, y cada corrida los reutilizaba sin ellas: el año 20 no convergía. Nasca, año 04: con las
    obras activas pero la hora del caso anterior a sus etapas, DIgSILENT tampoco las aplicaba, y sin avisar. Solo se
    añade: lo que el caso del año tiene de más se queda, salvo las obras de ``retirables`` (118:RF-111).

    118:RF-111: ``retirables`` son las obras del conversor elegidas para «Con proyecto» y no para un año. Si el origen ya no
    las usa, el año tampoco. Nasca (2026-12-29): la SET nueva sustituyó a siete obras en «Con proyecto» y los años 00 a 04
    las seguían arrastrando; el 00, con el regulador al 109 %. Quedan en ``retiradas``.
    """
    del_origen = {clave_pf(v) for v in foto['variaciones']}
    sobran = [v for v in app.GetActiveNetworkVariations() or []
              if v.loc_name in set(retirables) and clave_pf(v) not in del_origen]
    for v in sobran:
        v.Deactivate()
    if retiradas is not None:
        retiradas += sorted(v.loc_name for v in sobran)
    activas = {clave_pf(v) for v in app.GetActiveNetworkVariations() or []}
    faltan = [v for v in foto['variaciones'] if clave_pf(v) not in activas]
    if int(getattr(caso, 'iStudyTime', 0) or 0) < foto['hora']:
        # Antes de activar: cada variación mira la hora del caso. ``SetStudyTime`` es la que DIgSILENT conserva (Nasca,
        # 2026-12-17, releída después); escribir el atributo no siempre se mantenía (SM298, 2026-10-29).
        if hasattr(caso, 'SetStudyTime'):
            caso.SetStudyTime(foto['hora'])
        else:
            caso.iStudyTime = foto['hora']
    for v in faltan:
        v.Activate()
    if faltan or sobran:
        if foto['iopt_at']:
            app.GetFromStudyCase('ComLdf').iopt_at = 1       # un regulador de las obras no actúa sin él (098:RF-34)
    # 118:RF-116: la tensión de las fuentes, siempre la de su origen, que la recalibración cambia sin añadir variaciones.
    poner_la_operacion(app, foto, maniobras=bool(faltan or sobran))
    return sorted(v.loc_name for v in faltan)


def casos_del_anio(app, origenes: dict, anio: int, factor_de, fotos: dict | None = None,
                   nuevas: dict[str, list] | None = None, *, estudio_id: str | None = None,
                   factor_de_carga=None, modulo: str = 'pide', tipo: str | None = None, retirables=()) -> dict:
    """«<carpeta del estudio>/Año NN» en casos y en escenarios, con un caso y un escenario por papel; la demanda de
    cada carga, por el factor de su alimentador (030:RF-1 a RF-3, RF-5, RF-8). ``factor_de(elm)``:
    el factor del año del ``ElmFeeder``; ``fotos``: la demanda de hoy de cada papel (:func:`demanda_de_las_cargas`), sobre
    la que se aplica, para que un año nunca escale el de otro (118:RF-113). Cada papel parte del suyo: «Cargas nuevas» y
    «Con proyecto» llevan un crecimiento que «Sin proyecto» no tiene. ``factor_de_carga(c)``, si lo hay, da el factor propio
    de una carga (``None``: el de su alimentador): 030:RF-26, los clientes fijos con su propia proyección.

    118:RF-25: la carpeta es la de ``modulo``/``tipo`` (``carpetas_estudio``): el PIDE y el corto plazo por años en
    «PIDE», el largo plazo en «Largo plazo». Un caso o escenario del mismo nombre que dejó el conversor para este estudio
    y año (su marca) se reutiliza, sin borrarlo ni duplicarlo; uno sin la marca es del operador y se para antes de crear
    nada del año. Antes se borraba (``Delete``) todo lo que se llamara igual: el largo plazo pisaba al PIDE."""
    fotos = fotos or {}
    nuevas = nuevas or {}
    if estudio_id:
        for origen in origenes.values():
            if origen.Activate() != 0 or clave_pf(app.GetActiveStudyCase()) != clave_pf(origen):
                raise PideError('no se activó el origen de la copia anual')
    destino = carpeta_estudio(modulo, tipo, anio, estudio_id)
    casos = _ruta(app.GetProjectFolder('study'), destino.casos)
    escenarios = _ruta(app.GetProjectFolder('scen', 1), destino.escenarios)
    # 118:RF-25: qué hay ya en la carpeta del año, decidido para todos los papeles antes de crear ninguno, para no dejar
    # el año a medias si uno de sus casos es del operador.
    previos = {}
    for rol, nombre in CASOS_DEL_ANIO:
        if origenes.get(rol) is None:
            continue
        existente = next((x for x in casos.GetContents('*.IntCase') if x.loc_name == nombre), None)
        esc_existente = next((x for x in escenarios.GetContents('*.IntScenario') if x.loc_name == nombre), None)
        if estudio_id:
            if existente is not None:
                raise PideError('la copia anual ya existe; no se sobrescribe')
            if esc_existente is not None:
                raise PideError('el escenario anual ya existe; no se sobrescribe')
            previos[rol] = (None, None)
            continue
        marca = marca_del_caso(modulo, tipo, anio, rol)
        ruta = f'{destino.ruta_casos}/{nombre}'
        que_caso = reutilizacion(rol_de(existente) if existente is not None else None, marca,
                                 existe=existente is not None)
        if que_caso == 'del_operador':
            raise _del_operador(ruta, 'IntCase')
        marca_esc = rol_de(esc_existente) if esc_existente is not None else None
        if esc_existente is not None and marca_esc is None and que_caso == 'reutilizar':
            # Los escenarios del PIDE de antes de la 118 no llevaban marca: el del mismo nombre junto a su caso marcado
            # es el que dejó el conversor con él.
            marca_esc = marca
        if reutilizacion(marca_esc, marca, existe=esc_existente is not None) == 'del_operador':
            raise _del_operador(ruta, 'IntScenario')
        previos[rol] = (existente, esc_existente)
    out = {}
    for rol, nombre in CASOS_DEL_ANIO:
        origen = origenes.get(rol)
        if origen is None:
            continue
        existente, esc_existente = previos[rol]
        esc_origen = None if estudio_id else _escenario_de(app, origen)
        rc_origen = origen.Activate()           # el de una corrida anterior no puede estar activo
        if estudio_id and (rc_origen != 0 or clave_pf(app.GetActiveStudyCase()) != clave_pf(origen)):
            raise PideError('no se reabrió el origen de la copia anual')
        if estudio_id:
            esc_origen = app.GetActiveScenario()
            if esc_origen is None:
                raise PideError('el origen anual no tiene escenario identificado')
        foto = _foto_del_origen(app) if existente is not None else None             # 118:RF-89
        # RF-5 y 118:RF-25: el del conversor se reutiliza (sin duplicar); si no hay, copia del origen.
        caso = existente if existente is not None else casos.AddCopy(origen, nombre)
        if estudio_id:
            _exigir_destino_anual(caso, origen, casos, nombre, 'IntCase')
        rc_caso = caso.Activate()
        if estudio_id and (rc_caso != 0 or clave_pf(app.GetActiveStudyCase()) != clave_pf(caso)):
            raise PideError('no se activó la nueva copia anual')
        _marcar(caso, marca_del_caso(modulo, tipo, anio, rol))                   # RF-8
        actual = app.GetActiveScenario()
        if actual is not None:
            rc_esc = actual.Deactivate(0)
            if estudio_id and (rc_esc != 0 or app.GetActiveScenario() is not None):
                raise PideError('no se apartó el escenario antes de crear la copia anual')
        if esc_existente is not None:
            esc = esc_existente
        else:
            esc = escenarios.AddCopy(esc_origen, nombre) if esc_origen is not None \
                else escenarios.CreateObject('IntScenario', nombre)
        if estudio_id:
            _exigir_destino_anual(esc, esc_origen, escenarios, nombre, 'IntScenario')
        else:
            _marcar(esc, marca_del_caso(modulo, tipo, anio, rol))               # 118:RF-25: reconocible la próxima vez
        rc_esc = esc.Activate()
        if estudio_id:
            if rc_esc != 0:
                raise PideError('no se activó el nuevo escenario anual')
            _comprobar_copia_activa(app, caso, esc)
        sumadas = (poner_al_dia_el_reutilizado(app, caso, foto, retirables) if foto is not None else [])    # 118:RF-89, RF-111
        parados = [] if estudio_id else reguladores_al_dia(app)                                  # 118:RF-88
        if fotos:
            # RF-3, RF-9, RF-11, RF-15, RF-18 y RF-26, en el escenario del año: las variaciones no se tocan, porque son las
            # mismas para todos los años.
            poner_la_demanda(app, fotos[rol], factores_de_las_cargas(
                app, factor_de, {k: g for k, elm in (fotos.get('alimentador') or {}).items()
                                 if (g := factor_de(elm)) is not None}, factor_de_carga), nuevas, int(anio))
        if estudio_id:
            _comprobar_copia_activa(app, caso, esc)
        if quedo_sin_guardar(esc):
            raise PideError(f'no se guardó el escenario {clave_pf(esc)}')
        ruta = f'{destino.ruta_casos}/{nombre}'
        out[rol] = {'caso': ruta, 'escenario': ruta, 'objeto': caso}
        if sumadas:
            out[rol]['variaciones_sumadas'] = sumadas
        if parados:
            out[rol]['tomas_activadas_por'] = parados
        if estudio_id:
            out[rol]['objeto_escenario'] = esc
    return out


def _inventario_anual(app, proyecto, plan, cargas):
    """El alcance se relee: una maniobra puede trasladar cargas entre los alimentadores elegidos."""
    alims = Alimentadores(app, proyecto, plan['feeders'])
    inventario = {c: {} for c in ('ElmTerm', 'ElmLne', 'ElmTr2', 'ElmTr3', 'ElmLod')}
    raiz = clave_pf(proyecto) + '\\'
    for nombre in plan['feeders']:
        for clase, objetos in inventario.items():
            for obj in alims.elm[nombre].GetObjs(clase):
                key = clave_pf(obj)
                if not key.startswith(raiz):
                    raise PideError(f'objeto ajeno al proyecto en el alcance anual: {key}')
                objetos[key] = obj
    if not inventario['ElmTerm'] or set(inventario['ElmLod']) != set(cargas):
        faltan = sorted(set(cargas) - set(inventario['ElmLod']))
        nuevas = sorted(set(inventario['ElmLod']) - set(cargas))
        raise PideError(f'cambió la cobertura física anual: cargas ausentes {faltan}, no previstas {nuevas}')
    # Un ElmFeeder puede omitir la BT de una carga que sí enumera. Su terminal
    # conectado también pertenece al alcance; no desaparece por esa omisión.
    for carga, _nombre in cargas.values():
        barra = getattr(getattr(carga, 'bus1', None), 'cterm', None)
        if barra is not None:
            key = clave_pf(barra)
            if not key.startswith(raiz):
                raise PideError(f'conexión ajena al proyecto de una carga anual: {key}')
            inventario['ElmTerm'][key] = barra
    return inventario


def _comprobar_demanda_anual(cargas, filas, representacion):
    for key, (carga, _nombre) in cargas.items():
        por_fase = int(getattr(carga, 'i_sym', 0) or 0) == 1
        unidades = {'plini': 'MW', 'qlini': 'Mvar'}
        if por_fase:
            unidades.update({f'{a}{f}': u for f in 'rst' for a, u in (('plini', 'MW'), ('qlini', 'Mvar'))})
        entradas = {a: _num(carga, a) for a in (*unidades, 'scale0')}
        # El corto plazo todavía no tiene filas de proyección: sus agregados
        # finitos no acreditan las seis entradas por fase que consumirá el motor.
        if any(v is None for v in entradas.values()):
            raise PideError(f'la demanda nativa anual no es finita o está incompleta: {key}')
        try:
            correctas = all(str(carga.GetAttributeUnit(a)) == u for a, u in unidades.items())
        except Exception as exc:
            raise PideError(f'unidades de demanda anual no verificadas: {key}') from exc
        if not correctas:
            raise PideError(f'unidades de demanda anual no verificadas: {key}')
        for prefijo in ('plini', 'qlini'):
            total = sum(entradas[f'{prefijo}{f}'] for f in 'rst') if por_fase else entradas[prefijo]
            if not math.isfinite(total * entradas['scale0']):
                raise PideError(f'la demanda efectiva anual por fase o escala no es finita: {key}')
        if int(getattr(carga, 'outserv', 0) or 0):
            raise PideError(f'carga anual retirada de servicio: {key}')
        if representacion is not None and any(getattr(carga, a, None) != v for a, v in representacion[key].items()):
            raise PideError(f'cambió la representación física de la carga anual: {key}')
        if filas is None:
            continue
        fila = filas[key]
        if carga.scale0 != 1.0 or error_relectura(carga, fila['p_kw'] / 1000.0, fila['q_kvar'] / 1000.0):
            raise PideError(f'la obra o el flujo cambiaron la demanda anual aceptada: {key}')
        if int(getattr(carga, 'i_sym', 0) or 0) == 1:
            foto = foto_carga(carga)
            if any(not math.isclose(float(foto[f'{attr}{f}']), fila['fases'][f][campo] / 1000.0,
                       abs_tol=1e-9, rel_tol=1e-6)
                   for f in 'rst' for attr, campo in (('plini', 'p_kw'), ('qlini', 'q_kvar'))):
                raise PideError(f'la obra o el flujo cambiaron las fases anuales aceptadas: {key}')


def _servicio_anual(inventario, cargas, limites):
    """Lectura nativa por identidad; el dictamen BT/consumo sigue siendo el común de 081."""
    barras = [{'nombre': key, 'uknom_kv': _num(b, 'uknom'), 'u_pu': u_minima_de_fases(b)}
              for key, b in inventario['ElmTerm'].items() if not getattr(b, 'outserv', 0)]
    demandas, problemas = [], []
    for key, (carga, _nombre) in cargas.items():
        barra = getattr(getattr(carga, 'bus1', None), 'cterm', None)
        if barra is None or clave_pf(barra) not in inventario['ElmTerm']:
            raise PideError(f'falta la conexión física de la carga anual: {key}')
        if int(getattr(barra, 'outserv', 0) or 0):
            # PF puede conservar m:u y consumo de un cálculo previo. Esas
            # magnitudes no vuelven a poner en servicio el terminal retirado.
            problemas.append({'causa': 'conexion_fuera_de_servicio', 'elemento': key,
                              'barra': clave_pf(barra)})
        p, q = _num(carga, 'm:Psum:bus1'), _num(carga, 'm:Qsum:bus1')
        if p is None or q is None:
            raise PideError(f'falta lectura de consumo P/Q de la carga anual: {key}')
        por_fase = int(getattr(carga, 'i_sym', 0) or 0) == 1
        programada = (sum(float(getattr(carga, f'plini{f}')) for f in 'rst') if por_fase else float(carga.plini)) * float(carga.scale0)
        reactiva = (sum(float(getattr(carga, f'qlini{f}')) for f in 'rst') if por_fase else float(carga.qlini)) * float(carga.scale0)
        if por_fase:
            for fase, nativa in zip('rst', 'ABC'):
                if max(abs(float(getattr(carga, f'{a}{fase}'))) for a in ('plini', 'qlini')) <= UMBRAL_MW:
                    continue  # una fase declarada sin demanda no inventa una fase física activa
                u = _num(barra, f'm:u:{nativa}')
                if u is None:
                    raise PideError(f'falta tensión de la fase {nativa} requerida por {key}')
                # 042:RF-155: sin tensión es servicio y cuenta siempre; la banda, solo en una barra de media (la de baja
                # de la SED no es violación, usuario 2026-12-10).
                de_media = float(getattr(barra, 'uknom', 0) or 0) >= 1.0
                if u <= UMBRAL_PU or (de_media and not limites['tension_min_pu'] <= u <= limites['tension_max_pu']):
                    problemas.append({'causa': 'fase_no_servida_o_fuera_de_banda', 'elemento': key,
                                      'fase': nativa, 'valor': u})
        demandas.append({'nombre': key, 'barra': clave_pf(barra), 'programada_mw': programada,
                         'consumo_mw': p, 'en_servicio': True})
        if ((u_minima_de_fases(barra) or 0) <= UMBRAL_PU
                or (abs(reactiva) > UMBRAL_MW and abs(q) < UMBRAL_MW)):
            problemas.append({'causa': 'carga_no_servida', 'elemento': key})
    tras = comprobar_tras_flujo(barras, demandas)
    if not tras['limpio']:
        problemas.append({'causa': 'servicio_incompleto', 'evidencia': texto_tras_flujo(tras)})
    return problemas


def _medida_anual(app, proyecto, plan: dict, barras: dict, *, por_fase: bool = False,
                  demanda_absoluta: bool = True, cargas=None, filas=None, representacion=None,
                  comprobar_cancelacion=None) -> dict:
    """072:RF-25 — converger y cumplir son resultados distintos de una relectura."""
    if not cargas:
        raise PideError('falta el inventario de cargas del estudio anual')
    _comprobar_demanda_anual(cargas, filas, representacion)
    ldf = app.GetFromStudyCase('ComLdf')
    if demanda_absoluta:
        ldf.scLoadFac = 100.0
    if demanda_absoluta and ldf.scLoadFac != 100.0:
        raise PideError('no se fijó el flujo al 100 % de las demandas anuales absolutas')
    if comprobar_cancelacion is not None:
        comprobar_cancelacion()  # la lectura nativa previa puede haber tardado; aún no comenzó el motor
    flujo = flujo_de_carga(app, monofasicos=True if por_fase else None)
    if not flujo['converged']:
        return {'converge': False, 'cumple': False, 'problemas': [{'causa': 'no_converge'}]}
    lectura = {'flujo': resultados(app, proyecto, clave_pf(proyecto), plan['feeders']),
               'topologia': {'barras': barras}}
    inventario = _inventario_anual(app, proyecto, plan, cargas)
    _comprobar_demanda_anual(cargas, filas, representacion)
    lectura['topologia']['barras'] = {identidad_nativa('ElmTerm', key, clave_pf(proyecto)):
        {'nombre': b.loc_name, 'kv': _num(b, 'uknom')} for key, b in inventario['ElmTerm'].items()}
    tensiones, capacidad = lectura['flujo'].get('tensiones') or {}, lectura['flujo'].get('cargabilidad') or {}
    if tensiones.get('unidad') != 'p.u.' or capacidad.get('unidad') != '%':
        raise PideError('unidades de tensión/cargabilidad anual no verificadas')
    valores, sin_tension = tensiones.get('valores') or {}, set(tensiones.get('sin_tension') or [])
    esperadas = {identidad_nativa('ElmTerm', key, clave_pf(proyecto))
                 for key, b in inventario['ElmTerm'].items() if not getattr(b, 'outserv', 0)}
    if not esperadas or esperadas - (set(valores) | sin_tension):
        raise PideError('faltan tensiones para cubrir el inventario físico anual')
    valores = {key: valores[key] if key in valores else 0.0 for key in esperadas}
    if any(type(v) not in (int, float) or not math.isfinite(v) for v in valores.values()):
        raise PideError('faltan tensiones finitas para aceptar el año')
    grupos = capacidad.get('valores') or {}
    medidas = {'lineas': {}, 'transformadores': {}}
    for clase, grupo in (('ElmLne', 'lineas'), ('ElmTr2', 'transformadores'), ('ElmTr3', 'transformadores')):
        for key, obj in inventario[clase].items():
            if getattr(obj, 'outserv', 0):
                continue
            ident = identidad_nativa(clase, key, clave_pf(proyecto))
            # El lector común actualmente cubre Tr2; Tr3 exige su lectura nativa,
            # nunca se omite por no existir una entrada en ese lector.
            valor = _num(obj, 'c:loading') if clase == 'ElmTr3' else (grupos.get(grupo) or {}).get(ident)
            if type(valor) not in (int, float) or not math.isfinite(valor):
                raise PideError(f'falta cargabilidad finita del inventario anual: {key}')
            medidas[grupo][ident] = valor
    lectura['flujo']['tensiones'] = {**tensiones, 'valores': valores, 'sin_tension': sorted(esperadas & sin_tension)}
    lectura['flujo']['cargabilidad'] = {**capacidad, 'valores': medidas}
    problemas = diagnosticar(lectura, **plan['limites'])
    problemas = [p.__dict__ for p in problemas] + _servicio_anual(inventario, cargas, plan['limites'])
    return {'converge': True, 'cumple': not problemas, 'problemas': problemas,
            'vm_min': min(valores.values()),
            'perdidas_kw': ((lectura['flujo'].get('perdidas') or {}).get('valores') or {}).get('total')}


def _demanda_del_anio(app, caso, origen, filas, cargas, estudio, anio, rol, variaciones_demanda,
                      *, escenario_esperado=None) -> None:
    """072:RF-24/27 — P/Q por fase quedan en una variación propia, nunca en la red global.

    Los totales equilibrados usan el escritor común. Las fases explícitas se
    escriben literalmente, sin el reparto proporcional de la calibración.
    La variación de demanda del año anterior se sustituye, no cuenta como obra.
    """
    if caso.Activate() != 0 or clave_pf(app.GetActiveStudyCase()) != clave_pf(caso):
        raise PideError('no se activó la copia anual')
    _comprobar_copia_activa(app, caso, escenario_esperado)
    for v in list(app.GetActiveNetworkVariations() or []):
        if clave_pf(v) in variaciones_demanda and v.Deactivate() != 0:
            raise PideError('no se apartó la demanda por fases del año anterior')
    por_fase = any(int(getattr(cargas[key][0], 'i_sym', 0) or 0) == 1 for key in filas)
    if por_fase:
        variacion, _etapa = crear_variacion(app, f'PIDE_demanda_{estudio}_{anio}_{rol}', f'{estudio}_{anio}_{rol}')
        variaciones_demanda.add(clave_pf(variacion))
    for key, fila in filas.items():
        _comprobar_copia_activa(app, caso, escenario_esperado)
        carga = cargas[key][0]
        carga.scale0 = 1.0
        if int(getattr(carga, 'i_sym', 0) or 0) == 1:
            for f, valores in fila['fases'].items():
                setattr(carga, f'plini{f}', valores['p_kw'] / 1000.0)
                setattr(carga, f'qlini{f}', valores['q_kvar'] / 1000.0)
        else:
            escribir_carga(carga, fila['p_kw'] / 1000.0, fila['q_kvar'] / 1000.0)
        error = error_relectura(carga, fila['p_kw'] / 1000.0, fila['q_kvar'] / 1000.0)
        if error:
            raise PideError(error)
    escenario = app.GetActiveScenario()
    _comprobar_copia_activa(app, caso, escenario_esperado)
    if quedo_sin_guardar(escenario):
        raise PideError(f'no se guardó el escenario anual {anio}')
    if origen.Activate() != 0 or clave_pf(app.GetActiveStudyCase()) != clave_pf(origen):
        raise PideError('no se reabrió el origen antes de releer la copia anual')
    if caso.Activate() != 0 or clave_pf(app.GetActiveStudyCase()) != clave_pf(caso):
        raise PideError('no se reabrió la copia anual')
    _comprobar_copia_activa(app, caso, escenario_esperado)
    for key, fila in filas.items():
        carga = cargas[key][0]
        if error_relectura(carga, fila['p_kw'] / 1000.0, fila['q_kvar'] / 1000.0) or carga.scale0 != 1.0:
            raise PideError(f'la relectura anual no conserva P/Q de {key}')
        if int(getattr(carga, 'i_sym', 0) or 0) == 1:
            foto = foto_carga(carga)
            if any(not math.isclose(float(foto[f'{attr}{f}']), fila['fases'][f][campo] / 1000.0, abs_tol=1e-9, rel_tol=1e-6)
                   for f in 'rst' for attr, campo in (('plini', 'p_kw'), ('qlini', 'q_kvar'))):
                raise PideError(f'la relectura anual no conserva las fases de {key}')


class _PideCancelado(Exception):
    """072:RF-27: salida cooperativa que conserva la restitución del finally."""


def ejecutar_anual(app, plan: dict, *, cancelado=None) -> tuple[dict, int]:
    """072:RF-27: conserva por separado el proyecto estudiado y el contexto inicial."""
    inicial = (app.GetActiveProject(), app.GetActiveStudyCase(), app.GetActiveScenario())
    variaciones = list(app.GetActiveNetworkVariations() or [])
    etapa = app.GetRecordingStage()
    hora = getattr(inicial[1], 'iStudyTime', None) if inicial[1] else None
    informe = {'project': plan.get('project'), 'modo': 'anual', 'estado': 'bloqueado',
               'anios': [], 'aceptacion_nativa': False, 'avisos': []}
    codigo = 2
    try:
        leer_proyeccion_anual(plan)
        if cancelado is not None and cancelado():
            informe['estado'], codigo = 'cancelado', 0
        else:
            objetivo = activar_proyecto(app, plan['project'], plan.get('folder'))
            if objetivo is None or app.GetActiveProject() is None or clave_pf(app.GetActiveProject()) != clave_pf(objetivo):
                raise PideError('no se activó el proyecto anual solicitado')
            # La captura interior ocurre DESPUÉS de activar el objetivo. Así no
            # se usan fotos del proyecto A para certificar restaurar el B.
            informe, codigo = _ejecutar_anual_en_activo(app, plan, cancelado=cancelado)
    except Exception as exc:  # borde nativo: también restituye si falló activar el objetivo
        informe['error'] = f'{type(exc).__name__}: {exc}'
    finally:
        diferencias = []
        objetivo_restituido = informe.get('restitucion')
        try:
            proyecto, caso, escenario = inicial
            if proyecto is not None and proyecto.Activate() != 0:
                raise PideError('no se restituyó el proyecto inicial')
            if caso is not None and caso.Activate() != 0:
                raise PideError('no se restituyó el caso inicial')
            elif caso is None and app.GetActiveStudyCase() is not None and app.GetActiveStudyCase().Deactivate() != 0:
                raise PideError('no se desactivó el caso temporal')
            if escenario is not None and escenario.Activate() != 0:
                raise PideError('no se restituyó el escenario inicial')
            elif escenario is None and app.GetActiveScenario() is not None and app.GetActiveScenario().Deactivate(0) != 0:
                raise PideError('no se desactivó el escenario temporal')
            for v in reversed(app.GetActiveNetworkVariations() or []):
                if v.Deactivate() != 0:
                    raise PideError('no se apartó una variación del contexto temporal')
            for v in variaciones:
                if v.Activate() != 0:
                    raise PideError('no se restituyó una variación inicial')
            if etapa is not None and etapa.Activate(1) != 0:
                raise PideError('no se restituyó la etapa inicial')
            if hora is not None:
                caso.iStudyTime = hora
                if caso.iStudyTime != hora:
                    diferencias.append('hora inicial')
            if proyecto is None and app.GetActiveProject() is not None and app.GetActiveProject().Deactivate() != 0:
                raise PideError('no se desactivó el proyecto temporal')
            for esperado, actual, nombre in zip(inicial,
                    (app.GetActiveProject(), app.GetActiveStudyCase(), app.GetActiveScenario()),
                    ('proyecto inicial', 'caso inicial', 'escenario inicial')):
                if (clave_pf(esperado) if esperado else None) != (clave_pf(actual) if actual else None):
                    diferencias.append(nombre)
            if {clave_pf(v) for v in app.GetActiveNetworkVariations() or []} != {clave_pf(v) for v in variaciones}:
                diferencias.append('variaciones iniciales')
            actual = app.GetRecordingStage()
            if (clave_pf(actual) if actual else None) != (clave_pf(etapa) if etapa else None):
                diferencias.append('etapa inicial')
        except Exception as exc:
            diferencias.append(f'{type(exc).__name__}: {exc}')
        if objetivo_restituido and not objetivo_restituido['ok']:
            diferencias.extend(objetivo_restituido['diferencias'])
        informe['restitucion'] = {'ok': not diferencias, 'diferencias': diferencias,
                                  'objetivo': objetivo_restituido}
        if diferencias:
            informe['estado'], codigo = 'bloqueado_restitucion', 2
            informe['error'] = 'no se pudo confirmar la restitución del objetivo y del contexto inicial'
    return informe, codigo


def anio_que_vuelve_a_fallar(evidencia: dict) -> int | None:
    """072 T14, 098:RF-39, RF-40: el año en que el estudio dijo que la de corto plazo vuelve a fallar.

    La aceptación del corto plazo lo trae como ``vuelve_a_fallar`` del estudio de «Con proyecto»: un
    ``{'anio': n, ...}`` o uno por alimentador; vale el primero. Sin él, ``None``: no se inventa.
    """
    dato = evidencia.get('vuelve_a_fallar') if isinstance(evidencia, dict) else None
    if not isinstance(dato, dict):
        return None
    filas = [dato] if 'anio' in dato else [v for v in dato.values() if isinstance(v, dict)]
    anios = [f['anio'] for f in filas if type(f.get('anio')) is int]
    return min(anios) if anios else None


def cerrar_punto_de_partida(informe: dict) -> None:
    """072 T14: el primer año que falla medido en DIgSILENT frente al que dio el estudio, y un aviso si difieren.

    El estudio busca ese año con el oráculo y lo confirma en dos años (098:RF-39); el PIDE lo mide con la
    proyección aceptada, que puede ser otra demanda. La diferencia se dice; no bloquea ni se corrige sola.
    """
    punto = informe.get('punto_de_partida')
    if not punto:
        return
    medido = informe.get('primer_anio_incumplimiento')
    punto['primer_anio_medido'] = medido
    estudio = punto.get('anio_del_estudio')
    if estudio is None or (medido is None and informe.get('estado') != 'completo'):
        punto['coincide'] = None
        return
    punto['coincide'] = estudio == medido
    if not punto['coincide']:
        informe['avisos'].append(
            f'El estudio de «Con proyecto» dio que la obra de corto plazo vuelve a fallar en el año {estudio}; '
            + (f'con la proyección aceptada falla en el año {medido}.' if medido is not None
               else 'con la proyección aceptada no falla en ningún año del horizonte.'))


def _ejecutar_anual_en_activo(app, plan: dict, *, cancelado=None) -> tuple[dict, int]:
    """072:RF-23 a RF-28 — continúa copias del corto plazo con demanda anual aceptada.

    Las variaciones son obras físicas preparadas por la vía de obras existente.
    Su ausencia no se cubre con una propuesta textual ni con parámetros inventados.
    La conservación se comprueba incluso al fallar entre dos años.
    """
    informe = {'project': plan.get('project'), 'modo': 'anual', 'estado': 'bloqueado', 'anios': [],
               'primer_anio_incumplimiento': None, 'aceptacion_nativa': False, 'avisos': []}
    inicial_proyecto, inicial_caso, inicial_escenario = app.GetActiveProject(), app.GetActiveStudyCase(), app.GetActiveScenario()
    variaciones_iniciales = list(app.GetActiveNetworkVariations() or [])
    etapa_inicial = app.GetRecordingStage()
    hora_inicial = getattr(inicial_caso, 'iStudyTime', None) if inicial_caso else None
    cargas_iniciales = list(inicial_proyecto.GetContents('*.ElmLod', 1)) if inicial_proyecto else []
    fotos = {clave_pf(c): (c, float(c.plini), float(c.qlini), float(c.scale0), getattr(c, 'pf_recap', None)) for c in cargas_iniciales}
    fisica = [(obj, atributo, clave_pf(getattr(obj, atributo)) if atributo == 'typ_id' else getattr(obj, atributo))
              for clase, atributos in (('ElmTr2', ('typ_id',)), ('ElmLne', ('typ_id', 'dline')),
                                        ('ElmCoup', ('on_off',)), ('StaSwitch', ('on_off',)),
                                        ('ElmLod', ('i_sym', 'phtech', 'pf_recap', 'plinir', 'plinis', 'plinit', 'qlinir', 'qlinis', 'qlinit')))
              for obj in (inicial_proyecto.GetContents(f'*.{clase}', 1) if inicial_proyecto else [])
              for atributo in atributos if getattr(obj, atributo, None) is not None]
    ldf_inicial = app.GetFromStudyCase('ComLdf')
    factor_inicial = getattr(ldf_inicial, 'scLoadFac', None)
    modo_flujo_inicial = getattr(ldf_inicial, 'iopt_net', None)
    fechas_etapas = []
    codigo = 2
    def comprobar_cancelacion():
        if cancelado is not None and cancelado():
            raise _PideCancelado()
    try:
        comprobar_cancelacion()
        datos = leer_proyeccion_anual(plan)
        comprobar_cancelacion()
        estudio = str(plan.get('estudio_id') or '')
        if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,79}', estudio) or estudio in ('.', '..'):
            raise PideError('falta un identificador de estudio nuevo y válido')
        proyecto = app.GetActiveProject()
        if proyecto is None:
            raise PideError('no existe el proyecto anual solicitado')
        fechas_etapas = [(s, getattr(s, 'tAcTime', None)) for s in app.GetProjectFolder('scheme').GetContents('*.IntSstage', 1)]
        # 118:RF-25: el PIDE anual en «PIDE/<estudio>», el de largo plazo en «Largo plazo/<estudio>».
        modulo, tipo = tipo_del_plan_pide({k: v for k, v in plan.items() if k != 'corto_plazo'})
        raiz_estudio = carpeta_estudio(modulo, tipo).casos[0]
        for folder in (app.GetProjectFolder('study'), app.GetProjectFolder('scen', 1)):
            for pide in folder.GetContents('*.IntFolder'):
                if pide.loc_name == raiz_estudio and any(x.loc_name == estudio for x in pide.GetContents('*.IntFolder')):
                    raise PideError(f'el estudio {estudio} ya existe; no se sobrescribe')
        corto = plan['corto_plazo']
        evidencia = leer_json_con_huella(corto['evidencia'], 'aceptación del corto plazo')
        if evidencia.get('estado') != 'aceptado' or any(evidencia.get(k) != corto.get(k) for k in ('caso', 'escenario', 'anio', 'anio_base', 'variaciones')):
            raise PideError('la aceptación del corto plazo no corresponde al caso, escenario y obras solicitados')
        comprobar_cancelacion()
        origenes = [c for c in app.GetProjectFolder('study').GetContents('*.IntCase', 1) if clave_pf(c) == corto['caso']]
        if len(origenes) != 1:
            raise PideError('el caso de corto plazo no tiene una identidad completa única')
        previo = origenes[0]
        if previo.Activate() != 0 or clave_pf(app.GetActiveScenario()) != corto['escenario']:
            raise PideError('no se reabrió el escenario de corto plazo declarado')
        activas_corto = {clave_pf(v) for v in app.GetActiveNetworkVariations() or []}
        acumuladas = set(corto['variaciones'])
        if not acumuladas.issubset(activas_corto):
            raise PideError('faltan obras de corto plazo activas en el caso declarado')
        feeders = set(plan['feeders'])
        candidatos = [f for f in proyecto.GetContents('*.ElmFeeder', 1) if f.loc_name in feeders]
        encontrados = {f.loc_name: f for f in candidatos}
        if len(encontrados) != len(candidatos):
            raise PideError('identidad ambigua de alimentador dentro del proyecto')
        if set(encontrados) != feeders or not feeders:
            raise PideError('faltan alimentadores del estudio anual')
        alims = Alimentadores(app, proyecto, sorted(feeders))
        cargas, barras = {}, {}
        for nombre in sorted(encontrados):
            feeder = alims.elm[nombre]
            for carga in feeder.GetObjs('ElmLod'):
                key = clave_pf(carga)
                if key in cargas:
                    raise PideError('una carga pertenece a más de un alimentador del plan')
                cargas[key] = (carga, nombre)
                if any(str(carga.GetAttributeUnit(a)) != unidad for a, unidad in (('plini', 'MW'), ('qlini', 'Mvar'))):
                    raise PideError(f'unidades no verificadas MW/Mvar en {key}')
            for barra in feeder.GetObjs('ElmTerm'):
                barras[identidad_nativa('ElmTerm', clave_pf(barra), clave_pf(proyecto))] = {
                    'nombre': barra.loc_name, 'kv': _num(barra, 'uknom'), 'alimentador': nombre}
        for anio, filas in datos['por_anio'].items():
            if set(filas) != set(cargas):
                raise PideError(f'año {anio}: la proyección no cubre exactamente las cargas físicas del estudio')
            for key, fila in filas.items():
                carga, feeder = cargas[key]
                if fila['alimentador'] != feeder:
                    raise PideError(f'la proyección de {key} pertenece a otro alimentador')
                if int(getattr(carga, 'i_sym', 0) or 0) == 1:
                    if not fila.get('fases'):
                        raise PideError(f'falta proyección por fase compatible de {key}; no se reparten totales')
                    if any(str(carga.GetAttributeUnit(f'{a}{f}')) != unidad for f in 'rst' for a, unidad in (('plini', 'MW'), ('qlini', 'Mvar'))):
                        raise PideError(f'unidades por fase no verificadas en {key}')
                modo = str(getattr(carga, 'mode_inp', '')).upper()
                if int(getattr(carga, 'i_sym', 0) or 0) == 0 and modo in ('PC', 'SC', 'QC') and int(getattr(carga, 'pf_recap', 0) or 0) != int(fila['q_kvar'] < 0):
                    raise PideError(f'falta representación de Q con su signo en el escenario de {key}')
        variaciones = {clave_pf(v): v for v in app.GetProjectFolder('scheme').GetContents('*.IntScheme', 1)}
        representacion = {key: {a: getattr(c, a, None) for a in ('i_sym', 'phtech', 'mode_inp')}
                          for key, (c, _f) in cargas.items()}
        declaradas = set()
        # 072 T14 (aclaración de RF-25): una obra es lo declarado para un año con la misma ``alternativa`` (sin ella,
        # todo lo del año, como siempre: una sección con su maniobra va junta); las alternativas de un año van en el
        # orden de la escalera (1 bancos, 2 sección, …). Cada obra es candidata desde su año y la que no se usa sigue
        # disponible para los años siguientes.
        grupos: dict[tuple[int, int], list[str]] = {}
        for obra in plan.get('obras_por_anio') or []:
            anio, identidad, alternativa = obra['anio'], obra['variacion'], obra.get('alternativa', 0)
            if type(anio) is not int or anio not in datos['por_anio'] or identidad not in variaciones:
                raise PideError(f'obra anual sin variación física identificada: {identidad}')
            if type(alternativa) is not int or alternativa < 0:
                raise PideError(f'alternativa no válida de la obra anual {identidad}')
            if identidad in activas_corto or identidad in declaradas:
                raise PideError(f'obra anual ya activa o declarada dos veces: {identidad}')
            declaradas.add(identidad)
            grupos.setdefault((anio, alternativa), []).append(identidad)
        candidatas = [(anio, ids) for (anio, _alt), ids in sorted(grupos.items())]
        informe['punto_de_partida'] = {'anio_del_estudio': anio_que_vuelve_a_fallar(evidencia),
                                       'primer_anio_medido': None, 'coincide': None}
        informe['proyeccion'] = {'modelo': datos['modelo'], 'dataset_sha256': datos['dataset_sha256'],
                                  'archivo_sha256': plan['proyeccion_anual']['sha256'], 'anio_base': datos['anio_base']}
        # La aceptación documental no cubre un cambio posterior de la red: el
        # corto plazo debe seguir cumpliendo antes de crear las copias anuales.
        ldf_corto = app.GetFromStudyCase('ComLdf')
        opciones_corto = {k: getattr(ldf_corto, k, None) for k in ('scLoadFac', 'iopt_net')}
        try:
            comprobar_cancelacion()
            informe['corto_plazo'] = _medida_anual(app, proyecto, plan, barras,
                por_fase=any(int(getattr(c, 'i_sym', 0) or 0) == 1 for c, _f in cargas.values()),
                demanda_absoluta=False, cargas=cargas, representacion=representacion,
                comprobar_cancelacion=comprobar_cancelacion)
        finally:
            for k, v in opciones_corto.items():
                if v is not None and getattr(ldf_corto, k, None) != v:
                    setattr(ldf_corto, k, v)
                    if getattr(ldf_corto, k, None) != v:
                        raise PideError('no se conservaron las opciones del flujo de corto plazo')
        if not informe['corto_plazo']['cumple']:
            raise PideError('el caso de corto plazo no cumple actualmente; debe resolverse antes del PIDE anual')
        variaciones_demanda = set()
        for anio, filas in datos['por_anio'].items():
            comprobar_cancelacion()
            origen = previo
            casos = casos_del_anio(app, {'sin': origen, 'con': origen}, anio, lambda _f: None, estudio_id=estudio,
                                   modulo=modulo, tipo=tipo)
            for rol in ('sin', 'con'):
                comprobar_cancelacion()
                caso = casos[rol]['objeto']
                _demanda_del_anio(app, caso, origen, filas, cargas, estudio, anio, rol, variaciones_demanda,
                                  escenario_esperado=casos[rol]['objeto_escenario'])
            comprobar_cancelacion()
            por_fase = any(int(getattr(c, 'i_sym', 0) or 0) == 1 for c, _f in cargas.values())
            antes = _medida_anual(app, proyecto, plan, barras, por_fase=por_fase,
                cargas=cargas, filas=filas, representacion=representacion,
                comprobar_cancelacion=comprobar_cancelacion)
            fila_anual = {'anio': anio, 'anio_calendario': datos['anio_base'] + anio, 'antes': antes,
                          'casos': {r: c['caso'] for r, c in casos.items()}, 'obras_aplicadas': []}
            informe['anios'].append(fila_anual)
            comprobar_cancelacion()
            despues = None
            if not antes['cumple']:
                if informe['primer_anio_incumplimiento'] is None:
                    informe['primer_anio_incumplimiento'] = anio
                disponibles = [ids for a, ids in candidatas if a <= anio and not set(ids) & acumuladas]
                if not disponibles:
                    raise PideError(f'año {anio}: falta una obra física para los incumplimientos medidos')
                # 072 T14: la obra que pida el año, encima de las acumuladas: una a una en el orden de la
                # escalera, y se para en la primera que cumple; la que no cumple se retira y sigue disponible.
                fila_anual['obras_probadas'] = []
                elegidas, descartadas = None, []
                for ids in disponibles:
                    for identidad in ids:
                        comprobar_cancelacion()
                        if variaciones[identidad].Activate() != 0:
                            raise PideError(f'no se activó la obra {identidad}')
                    medida = _medida_anual(app, proyecto, plan, barras, por_fase=por_fase,
                        cargas=cargas, filas=filas, representacion=representacion,
                        comprobar_cancelacion=comprobar_cancelacion)
                    fila_anual['obras_probadas'].append({'variaciones': list(ids), 'cumple': medida['cumple'],
                                                         'problemas': len(medida.get('problemas') or [])})
                    if medida['cumple'] or len(disponibles) == 1:
                        # Con una sola candidata, su medida es la de «después»: si no cumple, el año se bloquea.
                        elegidas, despues = list(ids), medida
                        break
                    for identidad in reversed(ids):
                        if variaciones[identidad].Deactivate() != 0:
                            raise PideError(f'no se retiró la obra probada {identidad}')
                    descartadas.extend(ids)
                if elegidas is None:
                    # Ninguna sola basta: todas las disponibles juntas (la combinación de la escalera, 042:RF-56).
                    elegidas, descartadas = [i for ids in disponibles for i in ids], []
                    for identidad in elegidas:
                        comprobar_cancelacion()
                        if variaciones[identidad].Activate() != 0:
                            raise PideError(f'no se activó la obra {identidad}')
                fila_anual['obras_aplicadas'] = list(elegidas)
                activas = {clave_pf(v) for v in app.GetActiveNetworkVariations() or []} - variaciones_demanda
                if not (acumuladas | set(elegidas)).issubset(activas):
                    raise PideError('la relectura no conserva las obras acumuladas')
                if activas & set(descartadas):
                    raise PideError('una obra probada que no cumple quedó activa')
                acumuladas |= set(elegidas)
            comprobar_cancelacion()
            fila_anual['despues'] = despues if despues is not None else _medida_anual(
                app, proyecto, plan, barras, por_fase=por_fase,
                cargas=cargas, filas=filas, representacion=representacion,
                comprobar_cancelacion=comprobar_cancelacion)
            fila_anual['obras_acumuladas'] = sorted(acumuladas)
            if not fila_anual['despues']['cumple']:
                raise PideError(f'año {anio}: las obras declaradas no resuelven el incumplimiento')
            previo = casos['con']['objeto']
            comprobar_cancelacion()
        informe['estado'], codigo = 'completo', 0
    except _PideCancelado:
        informe['estado'], codigo = 'cancelado', 0
        informe['avisos'].append('Cancelación solicitada: no se inicia otra etapa; se restituyó el estado original si la relectura lo confirma.')
    except Exception as exc:  # borde nativo: conservar también los años ya medidos ante errores de la API
        informe['error'] = f'{type(exc).__name__}: {exc}'
        informe['estado'] = 'incompleto' if informe['anios'] else 'bloqueado'
    finally:
        cerrar_punto_de_partida(informe)
        diferencias = []
        try:
            for etapa, fecha in fechas_etapas:
                if fecha is not None and etapa.tAcTime != fecha:
                    etapa.tAcTime = fecha
                    if etapa.tAcTime != fecha:
                        diferencias.append(f'fecha de {clave_pf(etapa)}')
            if inicial_proyecto is not None and inicial_proyecto.Activate() != 0:
                raise PideError('no se restituyó el proyecto inicial')
            if inicial_caso is not None and inicial_caso.Activate() != 0:
                raise PideError('no se restituyó el caso inicial')
            elif inicial_caso is None and app.GetActiveStudyCase() is not None:
                if app.GetActiveStudyCase().Deactivate() != 0:
                    raise PideError('no se desactivó el caso temporal')
            actual = app.GetActiveScenario()
            if inicial_escenario is not None:
                if inicial_escenario.Activate() != 0:
                    raise PideError('no se restituyó el escenario inicial')
            elif actual is not None and actual.Deactivate(0) != 0:
                raise PideError('no se desactivó el escenario temporal')
            deseadas = {clave_pf(v) for v in variaciones_iniciales}
            # Reaplicar la pila completa evita que quitar una obra tardía sobre
            # el mismo equipo deshaga también la obra corta que debe conservarse.
            for v in reversed(app.GetActiveNetworkVariations() or []):
                if v.Deactivate() != 0:
                    raise PideError('no se desactivó una variación durante la restitución')
            for v in variaciones_iniciales:
                if v.Activate() != 0:
                    raise PideError('no se restituyó una variación original')
            if etapa_inicial is not None and etapa_inicial.Activate(1) != 0:
                raise PideError('no se restituyó la etapa que grababa')
            if hora_inicial is not None:
                inicial_caso.iStudyTime = hora_inicial
                if inicial_caso.iStudyTime != hora_inicial:
                    diferencias.append('hora del caso')
            for key, (carga, p, q, escala, recap) in fotos.items():
                if (float(carga.plini), float(carga.qlini), float(carga.scale0)) != (p, q, escala):
                    if int(getattr(carga, 'i_sym', 0) or 0) == 0:
                        if recap is not None:
                            carga.pf_recap = recap
                        escribir_carga(carga, p, q)
                        carga.scale0 = escala
                if (float(carga.plini), float(carga.qlini), float(carga.scale0)) != (p, q, escala):
                    diferencias.append(key)
            if factor_inicial is not None:
                ldf_inicial.scLoadFac = factor_inicial
                if ldf_inicial.scLoadFac != factor_inicial:
                    diferencias.append('factor del flujo')
            if modo_flujo_inicial is not None:
                ldf_inicial.iopt_net = modo_flujo_inicial
                if ldf_inicial.iopt_net != modo_flujo_inicial:
                    diferencias.append('modo del flujo')
            if inicial_proyecto is None and app.GetActiveProject() is not None:
                if app.GetActiveProject().Deactivate() != 0:
                    diferencias.append('proyecto temporal')
            for esperado, actual, etiqueta in ((inicial_proyecto, app.GetActiveProject(), 'proyecto'),
                    (inicial_caso, app.GetActiveStudyCase(), 'caso'), (inicial_escenario, app.GetActiveScenario(), 'escenario')):
                if (clave_pf(esperado) if esperado else None) != (clave_pf(actual) if actual else None):
                    diferencias.append(etiqueta)
            if {clave_pf(v) for v in app.GetActiveNetworkVariations() or []} != deseadas:
                diferencias.append('variaciones')
            etapa_actual = app.GetRecordingStage()
            if (clave_pf(etapa_inicial) if etapa_inicial else None) != (clave_pf(etapa_actual) if etapa_actual else None):
                diferencias.append('etapa que graba')
            for obj, atributo, esperado in fisica:
                actual = clave_pf(getattr(obj, atributo)) if atributo == 'typ_id' else getattr(obj, atributo)
                if actual != esperado:
                    diferencias.append(f'{clave_pf(obj)}:{atributo}')
        except Exception as exc:  # el fallo de restitución forma parte del informe, nunca se oculta
            diferencias.append(f'{type(exc).__name__}: {exc}')
        informe['restitucion'] = {'ok': not diferencias, 'diferencias': diferencias}
        if diferencias:
            informe['error'] = 'no se pudo confirmar la restitución del estado original'
            informe['estado'], codigo = 'bloqueado_restitucion', 2
    return informe, codigo


def fotos_de_hoy(app, origenes: dict, elms) -> dict[str, dict]:
    """118:RF-113: la demanda de hoy de cada papel y, en ``alimentador``, el de cada carga en «Sin proyecto»."""
    fotos: dict[str, dict] = {}
    for rol, origen in origenes.items():
        origen.Activate()
        fotos[rol] = demanda_de_las_cargas(app)
        if rol == 'sin':
            fotos['alimentador'] = {clave_pf(c): e for e in elms for c in e.GetObjs('ElmLod')}
    origenes['sin'].Activate()
    return fotos


def restituir_la_demanda(app, origenes: dict, fotos: dict[str, dict]) -> list[str]:
    """Cada caso del proyecto con la demanda de su foto; devuelve los que hubo que corregir."""
    corregidos = []
    for rol, origen in origenes.items():
        origen.Activate()
        cambio = False
        for c in app.GetCalcRelevantObjects('*.ElmLod') or []:
            d = fotos[rol].get(clave_pf(c))
            if d is None:
                continue
            if abs(float(c.plini or 0.0) - d['p']) > 1e-9 or abs(float(c.qlini or 0.0) - d['q']) > 1e-9:
                escribir_entradas(c, d['p'], d['q'])
                cambio = True
            if float(c.scale0) != d['escala']:
                c.scale0 = d['escala']
                cambio = True
            if int(getattr(c, 'outserv', 0) or 0) != d['fuera']:
                c.outserv = d['fuera']
                cambio = True
        if cambio:
            corregidos.append(origen.loc_name)
    return corregidos


def _operacion_de_hoy(app) -> dict:
    """La tensión de cada fuente y las maniobras del caso activo: lo que la demanda sola no pone al día."""
    return {**{k: v for k, (_o, _a, v) in _estado_de_maniobra(app).items()},
            **{clave_pf(x): round(float(x.usetp), 6) for x in app.GetCalcRelevantObjects('*.ElmXnet') or []
               if getattr(x, 'usetp', None) is not None}}


def demanda_de_los_anios(app, plan: dict, *, cancelado=None) -> tuple[dict, int]:
    """118:RF-115: los casos de los años con la demanda del caso de hoy del mismo papel y el crecimiento de cada año, sin
    crear casos ni tocar variaciones, obras ni maniobras. ``plan``: ``anios`` y ``factores`` (año → alimentador → factor).

    El año 00 es el de hoy: también sus cargas nuevas. De cada caso se dice la norma, y qué tensiones de fuente, maniobras y
    variaciones lo separan del de hoy. Los casos del proyecto se releen al final: si alguno cambió, se corrige y se dice."""
    informe = {'project': plan['project'], 'modo': 'demanda', 'hoy': {}, 'anios': {}, 'avisos': []}
    proyecto = activar_proyecto(app, plan['project'], plan.get('folder'))
    if proyecto is None:
        return {**informe, 'error': f"no existe el proyecto {plan['project']!r}"}, 2
    origenes = origenes_del_pide(app, plan)
    if 'sin' not in origenes:
        return {**informe, 'error': 'el proyecto no tiene «Sin proyecto»'}, 2
    feeders = set(plan.get('feeders') or [])
    elms = [e for e in proyecto.GetContents('*.ElmFeeder', 1) if e.loc_name in feeders]
    inicial = app.GetActiveStudyCase()
    fotos, operacion, variaciones = {}, {}, {}
    try:
        fotos = fotos_de_hoy(app, origenes, elms)
        nuevas = solo_las_nuevas(cargas_nuevas_del_proyecto(app, plan.get('cargas_nuevas')), fotos)
        for rol, origen in origenes.items():
            origen.Activate()
            operacion[rol] = _operacion_de_hoy(app)
            variaciones[rol] = {v.loc_name for v in app.GetActiveNetworkVariations() or []}
            informe['hoy'][rol] = medir_la_norma(app, proyecto, feeders)
        for anio in plan['anios']:
            if cancelado is not None and cancelado():
                informe['cancelado'] = True
                break
            factores = plan['factores'][str(int(anio))]
            en_sin = {k: factores[e.loc_name] for k, e in fotos['alimentador'].items() if e.loc_name in factores}
            carpeta = f'PIDE/Año {int(anio):02d}'
            casos, filas = casos_de_la_carpeta(app, carpeta, con_sin=True), {}
            informe['anios'][carpeta] = filas
            for rol, nombre in CASOS_DEL_ANIO:
                caso = casos.get(rol)
                if rol not in origenes:
                    continue
                if caso is None:
                    informe['avisos'].append(f'{carpeta} no tiene «{nombre}».')
                    continue
                caso.Activate()
                ajenas = poner_la_demanda(app, fotos[rol], factores_de_las_cargas(
                    app, lambda e, fs=factores: fs.get(e.loc_name), en_sin), nuevas, int(anio), como_hoy=int(anio) == 0)
                escenario = app.GetActiveScenario()
                if escenario is None:
                    return {**informe, 'error': f'«{nombre}» de {carpeta} no tiene escenario: su demanda sería la de todos'}, 2
                if quedo_sin_guardar(escenario):
                    return {**informe, 'error': f'no se guardó el escenario de «{nombre}» de {carpeta}'}, 2
                ahora = _operacion_de_hoy(app)
                suyas = {v.loc_name for v in app.GetActiveNetworkVariations() or []}
                filas[rol] = {**medir_la_norma(app, proyecto, feeders), 'cargas_sin_caso_de_hoy': ajenas,
                              'operacion_distinta_de_hoy': sorted(k for k in set(ahora) & set(operacion[rol])
                                                                  if ahora[k] != operacion[rol][k]),
                              'variaciones_que_faltan': sorted(variaciones[rol] - suyas),
                              'variaciones_de_mas': sorted(suyas - variaciones[rol])}
                print(f'  {carpeta} · {nombre}: ' + ('converge' if filas[rol]['converge'] else 'no converge')
                      + f", {len(filas[rol]['fuera_de_norma'])} fuera de norma", flush=True)
    finally:
        if fotos:
            informe['casos_de_hoy_restituidos'] = restituir_la_demanda(app, origenes, fotos)
        if inicial is not None:
            inicial.Activate()
    return informe, 0


def medir_la_norma(app, proyecto, feeders) -> dict:
    """El caso activo: si converge, qué alimentadores salen de la norma y qué reguladores pasan de su capacidad."""
    from cargas_pf import _norma_tras_bloque

    if not flujo_de_carga(app)['converged']:
        return {'converge': False, 'fuera_de_norma': {}, 'reguladores_sobrecargados': {}}
    alims = Alimentadores(app, proyecto, list(feeders or []))
    cargas = {r.loc_name: _num(r, 'c:loading') for r in app.GetCalcRelevantObjects('*.ElmVoltreg') or []
              if not int(getattr(r, 'outserv', 0) or 0)}
    return {'converge': True, 'fuera_de_norma': _norma_tras_bloque(alims, list(feeders or [])).get('fuera_de_norma') or {},
            'reguladores_sobrecargados': {n: round(c, 1) for n, c in cargas.items() if c is not None and c > 100.0}}


def encadenar_anio(app, plan: dict) -> tuple[dict, int]:
    """118:RF-90: «Cargas nuevas» del año parte del «Con proyecto» del anterior, y «Con proyecto» del año, de ella.

    Usuario, 2026-12-17: «el caso con carga es copia del caso con proyecto del anterior, y este pasa como copia al con
    proyecto, donde se implementa la obra necesaria». ``plan``: ``anterior`` («PIDE/Año 03», o vacío: los casos del
    proyecto) y ``casos_de_anio``. Cada caso conserva la demanda de su año; de su origen recibe las variaciones, la hora,
    las tomas y las maniobras que le falten. Los dos quedan con su flujo hecho y su escenario guardado.
    """
    informe = {'project': plan['project'], 'modo': 'encadenar', 'anio': plan.get('casos_de_anio'), 'casos': {}}
    if activar_proyecto(app, plan['project'], plan.get('folder')) is None:
        return {**informe, 'error': f"no existe el proyecto {plan['project']!r}"}, 2
    anterior = (casos_de_la_carpeta(app, plan['anterior']) if plan.get('anterior')
                else {'con': caso_del_sistema(app, 'con', anio_del_plan(plan))})
    del_anio = casos_de_la_carpeta(app, plan['casos_de_anio'])
    faltan = [n for n, c in ((f"«Con proyecto» de {plan.get('anterior') or 'el proyecto'}", anterior.get('con')),
                             (f"«Cargas nuevas» de {plan['casos_de_anio']}", del_anio.get('cargas')),
                             (f"«Con proyecto» de {plan['casos_de_anio']}", del_anio.get('con'))) if c is None]
    if faltan:
        return {**informe, 'error': f"falta {', '.join(faltan)}: cree antes los casos de los años"}, 2
    inicial = app.GetActiveStudyCase()
    try:
        origen = anterior['con']
        for rol, nombre in (('cargas', 'Cargas nuevas'), ('con', 'Con proyecto')):
            origen.Activate()
            foto = _foto_del_origen(app)
            caso = del_anio[rol]
            caso.Activate()
            retiradas: list[str] = []
            sumadas = poner_al_dia_el_reutilizado(app, caso, foto, plan.get('obras_sin_anio') or (), retiradas)
            parados = reguladores_al_dia(app)                                                    # 118:RF-88
            escenario = app.GetActiveScenario()
            if escenario is not None and quedo_sin_guardar(escenario):
                return {**informe, 'error': f"no se guardó el escenario de «{nombre}» de {plan['casos_de_anio']}"}, 2
            flujo = flujo_de_carga(app)
            informe['casos'][nombre] = {'converge': flujo['converged'], 'vm_min': flujo.get('vm_min'),
                                        'barra': flujo.get('vm_min_bus'), 'variaciones_sumadas': sumadas,
                                        'obras_retiradas': retiradas,
                                        'tomas_activadas_por': parados}
            print(f"  {plan['casos_de_anio']} · {nombre}: " + ('converge' if flujo['converged'] else 'no converge')
                  + (f", {len(sumadas)} variaciones recibidas" if sumadas else ''), flush=True)
            origen = caso
    finally:
        if inicial is not None:
            inicial.Activate()
    return informe, 0


def igualar_anios(app, plan: dict) -> tuple[dict, int]:
    """118:RF-112 y RF-116: los tres casos de cada año como los de hoy, sin elegir ninguna obra nueva ni tocar su demanda.

    Cada caso recibe la tensión de las fuentes, las maniobras y las variaciones del caso de hoy del mismo papel. «Cargas
    nuevas» de un año posterior al 00 parte del «Con proyecto» de hoy (118:RF-90, RF-117) y solo pierde las que este ya no usa. Se mide
    antes y después: el caso que deja de converger vuelve a como estaba, y «Con proyecto» también si con las obras de hoy
    un alimentador sale de la norma. Que salga por la tensión o las maniobras de hoy no se deshace: es lo que hay.

    Ica (2026-12-29): una SET estaba a 1,022 p.u. en los casos de hoy y a 1,034 en los años, y un alimentador fuera de la
    norma hoy la cumplía en el año 4."""
    informe = {'project': plan['project'], 'modo': 'igualar', 'anios': {}}
    proyecto = activar_proyecto(app, plan['project'], plan.get('folder'))
    if proyecto is None:
        return {**informe, 'error': f"no existe el proyecto {plan['project']!r}"}, 2
    origenes = origenes_del_pide(app, plan)
    if 'con' not in origenes:
        return {**informe, 'error': 'el proyecto no tiene «Con proyecto»'}, 2
    inicial = app.GetActiveStudyCase()
    try:
        fotos = {}
        for rol, origen in origenes.items():
            origen.Activate()
            fotos[rol] = _foto_del_origen(app)
        rutas = {rol: {clave_pf(v) for v in f['variaciones']} for rol, f in fotos.items()}
        for carpeta in plan['carpetas']:
            casos = casos_de_la_carpeta(app, carpeta, con_sin=True)
            filas = {}
            for rol, nombre in CASOS_DEL_ANIO:
                if rol not in fotos:
                    continue
                if casos.get(rol) is None:
                    filas[rol] = {'error': f'no tiene «{nombre}»'}
                    continue
                casos[rol].Activate()
                foto = fotos[rol]
                if rol == 'cargas':
                    # 118:RF-117: desde el año 01, siempre: es el «Con proyecto» del año anterior, tenga ya obras o no.
                    # Ica (2026-12-29): cuatro años seguían sin ninguna y el 04 dejaba de converger al recibir sus cargas.
                    obras = rutas['con'] - rutas['cargas']
                    if (not _es_el_anio_cero(carpeta)
                            or any(clave_pf(v) in obras for v in app.GetActiveNetworkVariations() or [])):
                        foto = fotos['con']
                filas[rol] = _igualar_el_caso(app, proyecto, casos[rol], rol, foto, plan)
                escenario = app.GetActiveScenario()
                if escenario is not None and quedo_sin_guardar(escenario):
                    return {**informe, 'error': f'no se guardó el escenario de «{nombre}» de {carpeta}'}, 2
                print(f'  {carpeta} · {nombre}: ' + _dicho(filas[rol]), flush=True)
            informe['anios'][carpeta] = {**filas.pop('con'), 'otros_casos': filas}
    finally:
        if inicial is not None:
            inicial.Activate()
    return informe, 0


def _es_el_anio_cero(carpeta: str) -> bool:
    """Si la carpeta de casos («PIDE/Año 00») es la del año de partida, que no tiene un año anterior del que heredar."""
    numero = re.search(r'(\d+)\s*$', carpeta)
    return numero is None or int(numero.group(1)) == 0


def _igualar_el_caso(app, proyecto, caso, rol: str, foto: dict, plan: dict) -> dict:
    """El caso activo de un año como ``foto``, con su medida antes y después (118:RF-112, RF-116)."""
    def medir() -> dict:
        return medir_la_norma(app, proyecto, plan.get('feeders') or [])

    retirables = plan.get('obras_sin_anio') or ()
    de_hoy = {clave_pf(v) for v in foto['variaciones']}
    propias = [v for v in app.GetActiveNetworkVariations() or []
               if clave_pf(v) not in de_hoy and v.loc_name not in set(retirables)]
    previa, antes, retiradas, sumadas = _foto_del_origen(app), medir(), [], []
    fila = {'antes': antes}
    # Una obra elegida para el año abre y cierra tramos que en el caso de hoy están de otra forma: esas maniobras se quedan.
    fila['operacion_cambiada'] = poner_la_operacion(app, foto, maniobras=not propias)
    if rol != 'con':
        sumadas = poner_al_dia_el_reutilizado(app, caso, foto, retirables, retiradas)
    despues = medir() if fila['operacion_cambiada'] or sumadas or retiradas else antes
    if antes['converge'] and not despues['converge']:
        _devolver_el_anio(app, caso, previa)
        fila['devuelto'] = 'no converge como el caso de hoy'
    elif rol == 'con':
        con_operacion = _foto_del_origen(app)
        sumadas = poner_al_dia_el_reutilizado(app, caso, foto, retirables, retiradas)
        if sumadas or retiradas:
            sin_obras, despues = despues, medir()
            peor = sorted(set(despues['fuera_de_norma']) - set(sin_obras['fuera_de_norma']))
            if (sin_obras['converge'] and not despues['converge']) or peor:
                _devolver_el_anio(app, caso, con_operacion)
                fila['devuelto'] = ('no converge con las obras de hoy' if not despues['converge']
                                    else f"{', '.join(peor)} fuera de norma con las obras de hoy")
    # Nasca (2026-12-29): una obra del año que «Con proyecto» no usa y que no está en el registro de obras (puede ser del
    # operador) se queda, pero se dice: sin esto el año parecía igual al de hoy.
    ahora = _operacion_de_hoy(app)
    quiere = {**{k: v for k, (_o, _a, v) in foto['maniobra'].items()}, **{k: round(v, 6) for k, v in foto['fuentes'].items()}}
    fila.update(variaciones_sumadas=sumadas, obras_retiradas=retiradas, despues=despues,
                se_quedan_de_mas=sorted(v.loc_name for v in app.GetActiveNetworkVariations() or [] if clave_pf(v) not in de_hoy),
                operacion_distinta_de_hoy=sorted(k for k in set(ahora) & set(quiere) if ahora[k] != quiere[k]))
    return fila


def _dicho(fila: dict) -> str:
    """El resultado de un caso igualado, en una línea del registro."""
    if fila.get('devuelto'):
        return f"vuelve a como estaba: {fila['devuelto']}"
    return (f"fuentes y maniobras cambiadas: {len(fila['operacion_cambiada'])}; "
            f"obras retiradas: {', '.join(fila['obras_retiradas']) or 'ninguna'}; "
            f"variaciones recibidas: {', '.join(fila['variaciones_sumadas']) or 'ninguna'}"
            + (f"; se quedan, sin usarse hoy: {', '.join(fila['se_quedan_de_mas'])}" if fila['se_quedan_de_mas'] else ''))


def _devolver_el_anio(app, caso, foto: dict) -> None:
    """Las variaciones, la hora, el ajuste de tomas y las maniobras de ``foto`` en el caso activo (118:RF-112)."""
    suyas = {clave_pf(v) for v in foto['variaciones']}
    for v in list(app.GetActiveNetworkVariations() or []):
        if clave_pf(v) not in suyas:
            v.Deactivate()
    if int(getattr(caso, 'iStudyTime', 0) or 0) != foto['hora'] and hasattr(caso, 'SetStudyTime'):
        caso.SetStudyTime(foto['hora'])
    activas = {clave_pf(v) for v in app.GetActiveNetworkVariations() or []}
    for v in foto['variaciones']:
        if clave_pf(v) not in activas:
            v.Activate()
    app.GetFromStudyCase('ComLdf').iopt_at = foto['iopt_at']
    poner_la_operacion(app, foto)


def ejecutar(app, plan: dict, *, cancelado=None) -> tuple[dict, int]:
    """Diagnóstico de cada año con la demanda escalada. Devuelve (informe, código)."""
    if plan.get('modo') == 'igualar':
        return igualar_anios(app, plan)
    if plan.get('modo') == 'demanda':
        return demanda_de_los_anios(app, plan, cancelado=cancelado)
    if plan.get('modo') == 'encadenar':
        return encadenar_anio(app, plan)
    if plan.get('modo') == 'anual':
        return ejecutar_anual(app, plan, cancelado=cancelado)
    informe = {'project': plan['project'], 'case': plan.get('case'), 'anios': [], 'avisos': []}
    tasa = plan.get('tasa')
    # 030:RF-17: el corto plazo trae el factor de cada alimentador en cada año, ya decidido; la tasa sola no hace falta.
    if tasa is None and not plan.get('corto_plazo'):
        return {**informe, 'error': 'falta la tasa de crecimiento de la demanda'}, 2
    proyecto = activar_proyecto(app, plan['project'], plan.get('folder'))
    if proyecto is None:
        return {**informe, 'error': f"no existe el proyecto {plan['project']!r}"}, 2
    nombre_caso = CASOS.get(plan.get('case') or '', plan.get('case'))
    if nombre_caso:
        caso = _caso(app, nombre_caso)
        if caso is None:
            return {**informe, 'error': f'el proyecto no tiene el caso «{nombre_caso}»'}, 2
        caso.Activate()
    ldf = app.GetFromStudyCase('ComLdf')
    original = getattr(ldf, 'scLoadFac', None)
    if original is None:
        return {**informe, 'error': 'este DIgSILENT no da el factor de escala de cargas del ComLdf'}, 2
    raiz = clave_pf(proyecto)
    lim = plan['limites']
    # Alimentador y tensión de cada barra y línea: con ellos se construye la obra que
    # resuelve el problema (banco en su barra, terna en su tramo; 024:RF-45, RF-47).
    barras, de_linea = {}, {}
    elms = {f.loc_name: f for f in proyecto.GetContents('*.ElmFeeder', 1)}
    for feeder in plan.get('feeders') or []:
        elm = elms.get(feeder)
        if elm is None:
            continue
        for b in elm.GetObjs('ElmTerm'):
            barras[identidad_nativa('ElmTerm', clave_pf(b), raiz)] = {
                'nombre': b.loc_name, 'kv': _num(b, 'uknom'), 'alimentador': feeder}
        for ln in elm.GetObjs('ElmLne'):
            de_linea[ln.loc_name] = feeder
        informe.setdefault('km_por_alimentador', {})[feeder] = sum(float(getattr(ln, 'dline', 0) or 0)
                                                                   for ln in elm.GetObjs('ElmLne'))
    por_nombre = {v['nombre']: v for v in barras.values()}
    informe['barras_mt'] = sorted(v['nombre'] for v in barras.values() if (v['kv'] or 0) >= 1)
    # 029:RF-4: con tasa por alimentador, cada uno escala sus cargas con la suya (``scale0``) y el
    # factor del flujo queda en 1; al terminar, cada carga vuelve a su valor.
    por_alim = {str(a): float(x) for a, x in (plan.get('tasa_por_alimentador') or {}).items()}
    if plan.get('casos_por_anio') or plan.get('corto_plazo'):
        try:
            return _por_anios(app, plan, informe, proyecto, raiz, lim, barras, de_linea, por_nombre,
                              float(tasa or 0.0), por_alim, cancelado=cancelado)
        except PideError as exc:            # 118:RF-25: un caso del operador en la carpeta del año: se dice y se para
            return {**informe, 'error': str(exc)}, 2
    cargas = {a: list(elms[a].GetObjs('ElmLod')) for a in por_alim if a in elms}
    base_scale = {clave_pf(c): escala_de_carga(c) for cs in cargas.values() for c in cs}
    try:
        for anio in plan.get('anios') or [0]:
            factor = (1 + float(tasa)) ** int(anio)
            if cargas:
                for a, cs in cargas.items():
                    f = (1 + por_alim[a]) ** int(anio)
                    for c in cs:
                        c.scale0 = base_scale[clave_pf(c)] * f
                # Los alimentadores sin tasa propia, con la del sistema; los demás ya escalados.
                for a, elm in elms.items():
                    if a in cargas or a not in (plan.get('feeders') or []):
                        continue
                    for c in elm.GetObjs('ElmLod'):
                        base_scale.setdefault(clave_pf(c), escala_de_carga(c))
                        c.scale0 = base_scale[clave_pf(c)] * factor
                ldf.scLoadFac = float(original)
            else:
                ldf.scLoadFac = float(original) * factor
            flujo = flujo_de_carga(app)
            fila = {'anio': int(anio), 'factor': factor, 'converge': flujo['converged']}
            if flujo['converged']:
                lectura = {'flujo': resultados(app, proyecto, raiz, list(plan.get('feeders') or [])),
                           'topologia': {'barras': barras}}
                problemas = diagnosticar(lectura, **lim)
                fila['problemas'] = []
                for p in problemas:
                    sitio = por_nombre.get(p.elemento) or {}
                    linea = p.elemento.removesuffix('.ElmLne')
                    fila['problemas'].append({**p.__dict__, 'kv': sitio.get('kv'),
                                              'alimentador': sitio.get('alimentador') or de_linea.get(linea)})
                tensiones = lectura['flujo']['tensiones']['valores']
                fila['vm_min'] = min(tensiones.values()) if tensiones else None
                fila['cabeceras_kw'] = lectura['flujo']['balance']['valores']['cabeceras']
                _anotar_la_red(informe, fila, lectura, barras)
                if not informe['anios']:
                    _anexo_del_anio_00(app, proyecto, plan, informe, cancelado=cancelado)    # 072:RF-180, RF-181
            else:
                fila['problemas'] = [{'tipo': 'flujo', 'elemento': 'red', 'causa': 'no_converge',
                                      'evidencia': 'el flujo no converge con esta demanda'}]
            informe['anios'].append(fila)
    finally:
        ldf.scLoadFac = original
        for elm in elms.values():
            for c in elm.GetObjs('ElmLod'):
                if clave_pf(c) in base_scale:
                    c.scale0 = base_scale[clave_pf(c)]
    if por_alim:
        informe['tasa_por_alimentador'] = por_alim
    return informe, 0


def distancias_desde_cabecera(aristas, origen) -> dict:
    """La distancia eléctrica (km) de cada barra a la cabecera por el camino más corto de la red (072:RF-181).

    ``aristas``: ``(barra_a, barra_b, km)``. Dijkstra, porque un alimentador con enlaces cerrados tiene más de un camino
    y la distancia del perfil de P y Q del art. 8.4.b es la del recorrido de la corriente, no la del primer camino hallado.
    """
    import heapq

    vecinos: dict = {}
    for a, b, km in aristas:
        vecinos.setdefault(a, []).append((b, km))
        vecinos.setdefault(b, []).append((a, km))
    dist = {origen: 0.0}
    cola = [(0.0, 0, origen)]
    orden = 1
    while cola:
        d, _, n = heapq.heappop(cola)
        if d > dist.get(n, math.inf):
            continue
        for m, km in vecinos.get(n, ()):
            nd = d + km
            if nd < dist.get(m, math.inf):
                dist[m] = nd
                heapq.heappush(cola, (nd, orden, m))
                orden += 1
    return dist


def _kw(o, atributo: str) -> float | None:
    v = _num(o, atributo)
    return None if v is None else v * 1000.0


def _sed_de_carga(c) -> str:
    """La SED de una carga: su barra de baja ``{sed}_BT`` (la que crea el DGS por SED) o, sin ella, la carga."""
    barra = getattr(getattr(c, 'bus1', None), 'cterm', None)
    nombre = getattr(barra, 'loc_name', '') or ''
    return nombre[:-3] if nombre.endswith('_BT') else c.loc_name


def red_del_anio(app, proyecto, feeders: list[str]) -> dict:
    """072:RF-181, RF-185: lo que el Anexo pide del flujo del año 00 que el diagnóstico no guardaba.

    * ``tramos``: P y Q de cada tramo en el extremo del lado de la cabecera, su distancia a ella y su cargabilidad
      (perfil de P y Q del art. 8.4.b). El signo es el de DIgSILENT en ese extremo: positivo si sale de la barra.
    * ``sed``: P y Q de cada SED (suma de sus cargas, ``m:Psum:bus1``), la demanda y el fp del Formato N° 04.
    * ``trafos``: las pérdidas de cada transformador de distribución, la componente «SED» de las pérdidas técnicas de
      la Tabla N° 4.

    Antes ``tools/pide_pf.py`` solo devolvía la tensión de las barras de baja y las pérdidas totales: el perfil, la demanda
    de cada SED y las pérdidas de los transformadores quedaban vacíos en el Anexo.
    """
    elms = {f.loc_name: f for f in proyecto.GetContents('*.ElmFeeder', 1)}
    tramos, sed, trafos = [], {}, {}
    for f in feeders:
        elm = elms.get(f)
        if elm is None:
            continue
        lineas = list(elm.GetObjs('ElmLne'))
        aristas = []
        for ln in lineas:
            a = getattr(getattr(ln, 'bus1', None), 'cterm', None)
            b = getattr(getattr(ln, 'bus2', None), 'cterm', None)
            if a is not None and b is not None and not getattr(ln, 'outserv', 0):
                aristas.append((id(a), id(b), float(getattr(ln, 'dline', 0) or 0)))
        for cp in elm.GetObjs('ElmCoup'):
            a = getattr(getattr(cp, 'bus1', None), 'cterm', None)
            b = getattr(getattr(cp, 'bus2', None), 'cterm', None)
            if a is not None and b is not None and getattr(cp, 'on_off', 1):
                aristas.append((id(a), id(b), 0.0))
        origen = getattr(getattr(elm, 'obj_id', None), 'cterm', None)
        dist = distancias_desde_cabecera(aristas, id(origen)) if origen is not None else {}
        for ln in lineas:
            a = getattr(getattr(ln, 'bus1', None), 'cterm', None)
            b = getattr(getattr(ln, 'bus2', None), 'cterm', None)
            da, db = dist.get(id(a)), dist.get(id(b))
            lado = 2 if (da is None or (db is not None and db < da)) else 1
            cerca = db if lado == 2 else da
            tramos.append({'alimentador': f, 'tramo': ln.loc_name, 'distancia_km': cerca,
                           'p_kw': _kw(ln, f'm:Psum:bus{lado}'), 'q_kvar': _kw(ln, f'm:Qsum:bus{lado}'),
                           'cargabilidad_pct': _num(ln, 'c:loading'),
                           # 042:RF-158: la corriente del flujo y la nominal del tramo (``Inom_a``, la de su tipo por
                           # sus ternas, en kA) para juzgar la ampacidad corregida por la temperatura ambiente.
                           'corriente_a': _kw(ln, f'm:I:bus{lado}'), 'inom_a': _kw(ln, 'Inom_a')})
        for c in elm.GetObjs('ElmLod'):
            s = sed.setdefault(_sed_de_carga(c), {'alimentador': f, 'p_kw': 0.0, 'q_kvar': 0.0})
            p, q = _kw(c, 'm:Psum:bus1'), _kw(c, 'm:Qsum:bus1')
            # Una carga sin resultado deja la SED sin dato: sumar las otras daría una demanda menor que la real.
            s['p_kw'] = None if p is None or s['p_kw'] is None else s['p_kw'] + p
            s['q_kvar'] = None if q is None or s['q_kvar'] is None else s['q_kvar'] + q
        for tr in elm.GetObjs('ElmTr2'):
            # «c:Ploss» son las pérdidas totales del transformador en kW; algunas versiones solo dan «c:Losses».
            kw = _num(tr, 'c:Ploss')
            # 042:RF-158: su potencia (``Snom_a``, MVA) y su carga en el flujo, para la capacidad de los transformadores.
            kva, carga_pct = _kw(tr, 'Snom_a'), _num(tr, 'c:loading')
            trafos[tr.loc_name] = {'alimentador': f, 'perdidas_kw': kw if kw is not None else _num(tr, 'c:Losses'),
                                   'kva': kva, 'carga_kva': None if kva is None or carga_pct is None
                                   else kva * carga_pct / 100.0}
    return {'tramos': tramos, 'sed': sed, 'trafos': trafos}


def contingencias_del_diagnostico(app, proyecto, plan: dict, informe: dict, *, cancelado=None) -> None:
    """072:RF-180: el N-1 de los tramos troncales del año 00 con el ``ComSimoutage`` de DIgSILENT (art. 8.1 y 8.4).

    Es el mismo N-1 de los estudios (011:RF-36, ``estudios_pf._contingencias``): un ``ComOutage`` por tramo troncal,
    leído con su traza y borrado al terminar. Cada contingencia sale con la forma que juzga el Anexo
    (``pide_diagnostico.diagnostico_en_contingencia``) y que consumen los rubros de calidad y seguridad (072:RF-158):
    tensión mínima, cargabilidad máxima y la carga sin atender, que es la cabecera del año menos la que el alimentador
    sirve con el tramo fuera.
    """
    import estudios_pf

    feeders = list(plan.get('feeders') or [])
    alims = Alimentadores(app, proyecto, feeders)
    base = estudios_pf.medidas(alims, feeders, True)
    datos = {'avisos': []}
    motivo = estudios_pf._contingencias(app, plan, alims, feeders, datos, cancelado or (lambda: False))
    out = []
    for c in datos.get('contingencias') or []:
        m = (c.get('medidas') or {}).get(c['alimentador']) or {}
        antes = (base.get(c['alimentador']) or {}).get('cabecera_kw')
        ahora = m.get('cabecera_kw')
        sin = None if not c['converge'] or antes is None or ahora is None else max(0.0, antes - ahora)
        out.append({'elemento': c['contingencia'], 'alimentador': c['alimentador'], 'converge': c['converge'],
                    'vm_min_pu': m.get('vm_min'), 'cargabilidad_max_pct': m.get('cargabilidad_max'),
                    'kw_sin_atender': sin, 'kw_sin_servir': sin})
    informe['contingencias'] = out
    informe['contingencias_sin_troncal'] = datos.get('sin_troncal') or []
    informe['avisos'] += datos['avisos'] + ([f'Contingencias del diagnóstico: {motivo}.'] if motivo else [])


def _anexo_del_anio_00(app, proyecto, plan: dict, informe: dict, *, cancelado=None) -> None:
    """La red del año 00 (072:RF-181) y, si el plan lo pide, su N-1 (072:RF-180); una vez por informe."""
    if 'red_anio_00' in informe:
        return
    informe['red_anio_00'] = red_del_anio(app, proyecto, list(plan.get('feeders') or []))
    if plan.get('contingencias'):
        contingencias_del_diagnostico(app, proyecto, plan, informe, cancelado=cancelado)


def resumen_de_la_red(tensiones: dict, barras: dict, fps: dict, km_de: dict) -> tuple[dict, list[dict]]:
    """La tensión por alimentador y por barra de baja de cada SED (072:RF-16).

    La tensión mínima global se repetía en cada alimentador de F03, y el DGS sí crea una barra
    ``{sed}_BT`` por SED: con la barra se puede decir de qué alimentador o SED es cada medida.
    """
    por_alim: dict[str, dict] = {}
    baja: list[dict] = []
    for ident, u in tensiones.items():
        b = barras.get(ident)
        if b is None:
            continue
        a = b['alimentador']
        fila = por_alim.setdefault(a, {'kv': None, 'vm_min': None, 'fp': fps.get(a), 'km': km_de.get(a)})
        if (b['kv'] or 0) >= 1:
            fila['kv'] = max(fila['kv'] or 0, b['kv'])
            fila['vm_min'] = min(fila['vm_min'] if fila['vm_min'] is not None else u, u)
        else:
            baja.append({'sed': b['nombre'].removesuffix('_BT'), 'alimentador': a, 'kv': b['kv'], 'vm': u})
    return por_alim, baja


def _anotar_la_red(informe: dict, fila: dict, lectura: dict, barras: dict) -> None:
    """F03, F04 y F05 de un año; las barras de baja solo en el primero, que es el diagnóstico de F04."""
    flujo = lectura['flujo']
    # F05 y la evaluación con y sin proyecto (072:RF-14): sin dato, queda vacío y se nombra.
    fila['perdidas_kw'] = ((flujo.get('perdidas') or {}).get('valores') or {}).get('total')
    fila['por_alimentador'], baja = resumen_de_la_red(flujo['tensiones']['valores'], barras,
                                                      flujo['balance'].get('fp_cabeceras') or {},
                                                      informe.get('km_por_alimentador') or {})
    if not informe['anios']:
        fila['sed_bt'] = baja


def obras_del_anio(obras: list[dict], anio: int) -> tuple[list[str], list[str]]:
    """Las variaciones de obra que ya entraron en ``anio`` y las que aún no (072:RF-12).

    Cada año conserva las obras de los anteriores. La copia de «Con proyecto» las trae todas: sin esto,
    el año 04 se calculaba con las obras del año 16 y parecía resuelto antes de construirlas.
    """
    entrada: dict[str, int] = {}
    for o in obras:
        nombre, a = str(o['variacion']), int(o['anio'])
        entrada[nombre] = min(a, entrada.get(nombre, a))
    return sorted(n for n, a in entrada.items() if a <= anio), sorted(n for n, a in entrada.items() if a > anio)


def _con_obras_del_anio(app, proyecto, raiz, caso, plan, anio, lim, barras) -> dict:
    """«Con proyecto» de un año con sus obras: las variaciones son del caso copiado, no del proyecto.

    Lo aplicado se relee de DIgSILENT en vez de suponerlo, y una variación que ya no exista se nombra:
    el operador pudo borrarla, y eso no invalida el año (cambios manuales: aviso, no bloqueo).
    """
    caso.Activate()
    carpeta = app.GetProjectFolder('scheme')
    todas = {v.loc_name: v for v in (carpeta.GetContents('*.IntScheme', 1) if carpeta else [])}
    entran, salen = obras_del_anio(plan['obras_por_anio'], anio)
    activas = {v.loc_name for v in (app.GetActiveNetworkVariations() or [])}
    for nombre in salen:
        if nombre in activas and nombre in todas:
            todas[nombre].Deactivate()
    for nombre in entran:
        if nombre not in activas and nombre in todas:
            todas[nombre].Activate()
    activas = {v.loc_name for v in (app.GetActiveNetworkVariations() or [])}
    out = {'obras': sorted(n for n in entran if n in activas), 'sin_aplicar': sorted(n for n in entran if n not in activas)}
    return {**out, **_diagnostico_del_activo(app, proyecto, raiz, plan, lim, barras)}


def _guardar_lectura(plan: dict, anio, rol: str, lectura: dict | None) -> None:
    """113:RF-125: la lectura de un caso para los ejemplos de diagnóstico de los agentes, en el fichero que pide la web
    (``lecturas_agentes``), una línea por año y caso. Sin fichero, nada: el PIDE no depende de esto."""
    ruta = plan.get('lecturas_agentes')
    if not ruta or not lectura:
        return
    from convertersmartgrid.adaptadores.madrl_pide import CASO_DE_ROL, lectura_compacta
    fila = {'anio': int(anio), 'caso': CASO_DE_ROL[rol], 'lectura': lectura_compacta(lectura)}
    with open(ruta, 'a', encoding='utf-8', newline='\n') as f:
        f.write(json.dumps(fila, ensure_ascii=False) + '\n')


def _diagnostico_del_activo(app, proyecto, raiz, plan, lim, barras, *, detalle: bool = False,
                            al_leer=None) -> dict:
    """Flujo y diagnóstico del caso activo con su escenario (030:RF-20): tensiones, cargabilidad de tramos y de
    transformadores con la norma del perfil. Cada problema con su tipo, valor y límite, para decir lo que no cumple.

    Con ``detalle`` (072:RF-163) deja además la tensión de cada barra y la cargabilidad de cada tramo y transformador:
    el anexo de la evaluación técnica de las alternativas pide los resultados por barra y por elemento, no solo el
    peor de cada alimentador."""
    flujo = flujo_de_carga(app)
    out = {'converge': flujo['converged']}
    if flujo['converged']:
        lectura = {'flujo': resultados(app, proyecto, raiz, list(plan.get('feeders') or [])),
                   'topologia': {'barras': barras}}
        out['problemas'] = [dict(p.__dict__) for p in diagnosticar(lectura, **lim)]
        if al_leer is not None:
            al_leer(lectura)                                                    # 113:RF-125
        out['perdidas_kw'] = ((lectura['flujo'].get('perdidas') or {}).get('valores') or {}).get('total')
        # 030:RF-27: la cabecera lograda de cada alimentador, para compararla con la máxima objetivo del año.
        out['cabeceras_kw'] = ((lectura['flujo'].get('balance') or {}).get('valores') or {}).get('cabeceras')
        if detalle:
            tensiones = (lectura['flujo'].get('tensiones') or {}).get('valores') or {}
            out['vm_min'] = min(tensiones.values()) if tensiones else None
            out['tensiones'] = dict(tensiones)
            out['cargabilidad'] = dict((lectura['flujo'].get('cargabilidad') or {}).get('valores') or {})
    return out


# ------------------------------------------------------------------ 072:RF-160 a RF-163: estudios de cada año
#: Los estudios que el diagnóstico y la evaluación técnica del PIDE piden en cada año, además de la operación normal
#: (Norma Criterios y Metodología … del PIDE (prepublicada), Anexo, arts. 8.4, 10 b y 13): la operación en contingencia
#: (N-1 de la troncal, el de la spec 011), la confiabilidad (``ComRel3``, el de la spec 012) y la protección y el
#: seccionamiento (la traza de cortocircuito, el de la spec 049). Cada uno reutiliza el guion de su spec; se registran
#: por nombre para que el plan los pida y para que la prueba los sustituya por dobles del arnés.
ESTUDIOS_DEL_ANIO: dict = {}
#: Los años en que se corren por defecto: el 00 del diagnóstico y los cinco de la evaluación técnica (art. 10 b). Correr
#: el N-1 y el ComRel3 en los veinte años multiplicaba el turno de DIgSILENT sin que la norma lo pida.
ANIOS_DE_LOS_ESTUDIOS = (0, 4, 8, 12, 16, 20)
ANIOS_DE_LAS_ALTERNATIVAS = (4, 8, 12, 16, 20)


def _estudio(nombre: str):
    def registrar(f):
        ESTUDIOS_DEL_ANIO[nombre] = f
        return f
    return registrar


def contingencia_para_pide(c: dict, intacto: dict) -> dict:
    """072:RF-160: una contingencia del N-1 con la potencia que deja sin atender: la cabecera de su alimentador en la red
    intacta menos la que queda tras la falta. Sin convergencia o sin cabecera no se supone ninguna: queda vacía con su
    motivo (antes el PIDE solo tenía las contingencias de un estudio guardado de la spec 011, nunca las de cada año)."""
    f = c.get('alimentador')
    fila = {'alimentador': f, 'elemento': c.get('contingencia'), 'converge': bool(c.get('converge'))}
    if not c.get('converge'):
        return {**fila, 'kw_sin_atender': None,
                'motivo': c.get('motivo') or 'el flujo tras la contingencia no converge'}
    med = (c.get('medidas') or {}).get(f) or {}
    antes, despues = (intacto.get(f) or {}).get('cabecera_kw'), med.get('cabecera_kw')
    if antes is None or despues is None:
        return {**fila, 'kw_sin_atender': None, 'motivo': 'DIgSILENT no dio la potencia de cabecera del alimentador'}
    return {**fila, 'kw_sin_atender': max(0.0, float(antes) - float(despues)), 'vm_min': med.get('vm_min'),
            'cargabilidad_max': med.get('cargabilidad_max'), 'barras_sin_tension': len(med.get('sin_tension') or []),
            'motivo': None}


@_estudio('contingencias')
def estudio_contingencias(app, proyecto, plan, feeders, cancelado) -> dict:
    """072:RF-160: el N-1 de la troncal del caso activo con ``ComSimoutage`` (``estudios_pf._contingencias``)."""
    from estudios_pf import _contingencias, medidas

    alims = Alimentadores(app, proyecto, feeders)
    intacto = medidas(alims, feeders, True)
    informe = {'avisos': []}
    motivo = _contingencias(app, plan, alims, feeders, informe, cancelado)
    return {'contingencias': [contingencia_para_pide(c, intacto) for c in informe.get('contingencias') or []],
            'sin_troncal': list(informe.get('sin_troncal') or []), 'avisos': informe['avisos'], 'motivo': motivo,
            **({'cancelado': True} if informe.get('cancelado') else {})}


@_estudio('confiabilidad')
def estudio_confiabilidad(app, proyecto, plan, feeders, cancelado) -> dict:
    """072:RF-161: SAIFI, SAIDI y ENS de cada alimentador con ``ComRel3`` (``confiabilidad_pf.fiabilidad``).

    El caso del año es una copia: si la variación «Datos de confiabilidad» del libro de la empresa existe y no está
    activa en él, se activa para el estudio y se desactiva al terminar; sin ella, el motivo de la spec 012."""
    from confiabilidad_pf import VARIACION, con_datos, fiabilidad

    activada = None
    if not con_datos(app):
        carpeta = app.GetProjectFolder('scheme')
        v = next((x for x in (carpeta.GetContents('*.IntScheme', 1) if carpeta else []) if x.loc_name == VARIACION),
                 None)
        if v is not None:
            v.Activate()
            activada = v if con_datos(app) else None
    informe = {'avisos': []}
    try:
        motivo = fiabilidad(app, plan, Alimentadores(app, proyecto, feeders), feeders, informe)
    finally:
        if activada is not None:
            activada.Deactivate()
    return {'red': informe.get('red') or {}, 'avisos': informe['avisos'], 'motivo': motivo}


@_estudio('protecciones')
def estudio_protecciones(app, proyecto, plan, feeders, cancelado) -> dict:
    """072:RF-162: las fallas del plan de la spec 049 (``plan['protecciones']``) con ``ComShc`` y ``ComShctrace`` en el
    caso activo; los atributos de ``ComShc`` vuelven a su valor. Sin plan de fallas, ninguna y su motivo."""
    from protecciones_pf import _capturar, _definir_falla, _por_nombre

    p = plan.get('protecciones') or {}
    if not p.get('fallas'):
        return {'fallas': [], 'motivo': 'sin plan de fallas de protecciones preparado para el proyecto'}  # spec 049
    shc, traza = app.GetFromStudyCase('ComShc'), app.GetFromStudyCase('ComShctrace')
    if shc is None or traza is None:
        return {'fallas': [], 'motivo': 'el caso no tiene ComShc o ComShctrace'}
    atributos = p['atributos_comshc']
    previos = {a: shc.GetAttribute(a) for a in atributos.values()}
    todos = _por_nombre(app, ('ElmRelay', 'RelFuse'))
    dispositivos = {d['id']: todos[d['id']] for d in p.get('dispositivos') or [] if d['id'] in todos}
    faltan = [d['id'] for d in p.get('dispositivos') or [] if d['id'] not in todos]
    fallas = []
    try:
        for falla in p['fallas']:
            if cancelado():
                break
            fila = {k: falla.get(k) for k in ('id', 'tipo', 'ubicacion', 'fase', 'r_ohm', 'x_ohm', 'protegen')}
            try:
                motivo = _definir_falla(app, shc, falla, atributos)
                fila.update({'estado': 'no_evaluada', 'motivo': motivo} if motivo else _capturar(traza, dispositivos))
            except Exception as exc:  # noqa: BLE001 - una falla que revienta no tumba las demás (049:RF-4)
                fila.update(estado='no_evaluada', motivo=f'{type(exc).__name__}: {exc}')
            fallas.append(fila)
    finally:
        for a, v in previos.items():
            shc.SetAttribute(a, v)
    return {'fallas': fallas, 'faltan': faltan, 'motivo': None}


def estudios_del_caso(app, proyecto, plan, cancelado=None) -> dict:
    """072:RF-160 a RF-162: los estudios de ``plan['estudios_por_anio']`` en el caso activo. Uno que falla se dice y
    no tumba los demás ni el año: el diagnóstico de la operación normal ya está leído."""
    feeders = list(plan.get('feeders') or [])
    out = {}
    for nombre in plan.get('estudios_por_anio') or ():
        f = ESTUDIOS_DEL_ANIO.get(nombre)
        if f is None:
            out[nombre] = {'motivo': f'estudio «{nombre}» desconocido'}
            continue
        try:
            out[nombre] = f(app, proyecto, plan, feeders, cancelado or (lambda: False))
        except Exception as exc:  # noqa: BLE001 - el informe dice qué estudio falló y por qué
            out[nombre] = {'motivo': f'{type(exc).__name__}: {exc}'}
    return out


def alternativas_del_anio(app, proyecto, raiz, caso, plan, anio, lim, barras, cancelado=None) -> dict:
    """072:RF-163: cada alternativa del PIDE medida en el «Sin proyecto» del año con solo su obra: sus variaciones se
    activan, se corre el flujo con el detalle por barra y por elemento y los estudios del año, y se desactivan.

    Antes la evaluación técnica tomaba el «Con proyecto» con toda la cartera, y la confiabilidad de una alternativa que
    cambia la topología quedaba sin medir: con su obra sola, el resultado es de la alternativa."""
    caso.Activate()
    carpeta = app.GetProjectFolder('scheme')
    todas = {v.loc_name: v for v in (carpeta.GetContents('*.IntScheme', 1) if carpeta else [])}
    out = {}
    for alt in plan.get('alternativas_por_anio') or ():
        if int(alt.get('anio') or 0) > int(anio):
            continue
        if cancelado is not None and cancelado():
            break
        pedidas = [str(n) for n in alt.get('variaciones') or ()]
        activas = {v.loc_name for v in (app.GetActiveNetworkVariations() or [])}
        puestas = []
        for nombre in pedidas:
            if nombre in todas and nombre not in activas:
                todas[nombre].Activate()
                puestas.append(todas[nombre])
        ahora = {v.loc_name for v in (app.GetActiveNetworkVariations() or [])}
        fila = {'alimentador': alt.get('alimentador'), 'variaciones': sorted(n for n in pedidas if n in ahora),
                'sin_aplicar': sorted(n for n in pedidas if n not in ahora)}
        try:
            if not fila['variaciones']:
                fila.update(converge=None, motivo='ninguna variación de la alternativa está en el proyecto')
            else:
                fila.update(_diagnostico_del_activo(app, proyecto, raiz, plan, lim, barras, detalle=True))
                if fila.get('converge'):
                    fila['estudios'] = estudios_del_caso(app, proyecto, plan, cancelado)
        finally:
            # Las variaciones de la alternativa no se quedan: la del año siguiente se mide sobre la misma red.
            for v in reversed(puestas):
                v.Deactivate()
        out[str(alt['codigo'])] = fila
    return out


def _por_anios(app, plan, informe, proyecto, raiz, lim, barras, de_linea, por_nombre, tasa, por_alim, *, cancelado=None):
    """030:RF-1 a RF-7: cada año en su carpeta, con sus casos y escenarios, y su diagnóstico en el
    «Sin proyecto» del año. El caso que estaba activo vuelve a estarlo al terminar (RF-6)."""
    inicial = app.GetActiveStudyCase()
    # 118:RF-25: el PIDE y el corto plazo por años en «PIDE/Año NN» (la misma cadena de años); el largo plazo, aparte.
    try:
        modulo, tipo = tipo_del_plan_pide(plan)
    except ValueError as exc:
        return {**informe, 'error': str(exc)}, 2
    origenes = origenes_del_pide(app, plan)
    if 'sin' not in origenes:
        return {**informe, 'error': 'el proyecto no tiene «Sin proyecto» para copiar a los años del PIDE'}, 2
    # 030:RF-25: solo los casos pedidos desde la web; «Sin proyecto» se copia siempre, porque su flujo es el del año.
    pedidos = set(((plan.get('corto_plazo') or {}).get('casos')) or ())
    if pedidos:
        origenes = {r: o for r, o in origenes.items() if r == 'sin' or r in pedidos}
    feeders = set(plan.get('feeders') or [])
    elms = [e for e in proyecto.GetContents('*.ElmFeeder', 1) if e.loc_name in feeders]
    fotos = fotos_de_hoy(app, origenes, elms)                                     # 118:RF-113
    nuevas = solo_las_nuevas(cargas_nuevas_del_proyecto(app, plan.get('cargas_nuevas')), fotos)   # RF-9, RF-11
    if nuevas:
        informe['cargas_nuevas'] = nuevas
    # 030:RF-16 a RF-20: el corto plazo trae sus años (0 al periodo), el factor de cada alimentador en cada año (el de la
    # escalera, RF-17) y las obras con su año (RF-19); cada año se diagnostica en sus tres casos (RF-20).
    corto = plan.get('corto_plazo') or None
    anios = corto['anios'] if corto else (plan.get('anios') or [0])
    if corto:
        informe['corto_plazo'] = {'periodo': corto.get('periodo'), 'origen': corto.get('origen') or {},
                                  'sin_variacion': corto.get('sin_variacion') or []}
        plan = {**plan, 'obras_por_anio': [{'variacion': o['variacion'], 'anio': int(o['anio'])}
                                           for o in corto.get('obras') or [] if o.get('variacion')]}
    # 030:RF-26: el factor propio de las SED con clientes fijos o medidas, por año y por nombre de la carga.
    por_carga = (corto or {}).get('factores_carga') or {}
    try:
        for anio in anios:
            # 030:RF-25 (086:RF-162): cancelar desde la web termina el año en curso y no empieza otro; el ``finally``
            # deja los casos del proyecto como estaban.
            if cancelado is not None and cancelado():
                informe['cancelado'] = True
                break

            def factor_de_carga(c, anio=anio):
                return (por_carga.get(str(int(anio))) or {}).get(c.loc_name)

            def factor_de(elm, anio=anio):
                if elm.loc_name not in feeders:
                    return None
                if corto:
                    return (corto['factores'].get(str(int(anio))) or {}).get(elm.loc_name)
                return (1 + por_alim.get(elm.loc_name, tasa)) ** int(anio)

            casos = casos_del_anio(app, origenes, int(anio), factor_de, fotos, nuevas,
                                   factor_de_carga=factor_de_carga if por_carga else None,
                                   modulo=modulo, tipo=tipo,                                 # 118:RF-25
                                   retirables=plan.get('obras_sin_anio') or ())              # 118:RF-111
            casos['sin']['objeto'].Activate()
            flujo = flujo_de_carga(app)
            fila = {'anio': int(anio), 'factor': (1 + tasa) ** int(anio), 'converge': flujo['converged'],
                    'casos': {r: {k: v for k, v in c.items() if k != 'objeto'} for r, c in casos.items()}}   # RF-7
            if corto:
                fila['factores'] = dict(corto['factores'].get(str(int(anio))) or {})                     # RF-17
            if flujo['converged']:
                lectura = {'flujo': resultados(app, proyecto, raiz, list(plan.get('feeders') or [])),
                           'topologia': {'barras': barras}}
                fila['problemas'] = []
                for p in diagnosticar(lectura, **lim):
                    sitio = por_nombre.get(p.elemento) or {}
                    linea = p.elemento.removesuffix('.ElmLne')
                    fila['problemas'].append({**p.__dict__, 'kv': sitio.get('kv'),
                                              'alimentador': sitio.get('alimentador') or de_linea.get(linea)})
                tensiones = lectura['flujo']['tensiones']['valores']
                fila['vm_min'] = min(tensiones.values()) if tensiones else None
                fila['cabeceras_kw'] = lectura['flujo']['balance']['valores']['cabeceras']
                _anotar_la_red(informe, fila, lectura, barras)
                _guardar_lectura(plan, anio, 'sin', lectura)                            # 113:RF-125
                if not informe['anios']:
                    _anexo_del_anio_00(app, proyecto, plan, informe, cancelado=cancelado)    # 072:RF-180, RF-181
            else:
                fila['problemas'] = [{'tipo': 'flujo', 'elemento': 'red', 'causa': 'no_converge',
                                      'evidencia': 'el flujo no converge con esta demanda'}]
            # 072:RF-160 a RF-163: la contingencia, la confiabilidad y la protección del año en su «Sin proyecto», y
            # cada alternativa con su obra sola, en los años de la norma; el resultado va con el año, en el informe.
            # Una lista vacía es «ninguno» (la segunda corrida de la web ya tiene los del año sin obras), no «los de
            # siempre»: por eso se mira si la clave está, no si la lista tiene algo.
            anios_est = plan['anios_estudios'] if 'anios_estudios' in plan else ANIOS_DE_LOS_ESTUDIOS
            en_estudios = int(anio) in {int(x) for x in anios_est}
            anios_con = plan['anios_estudios_con'] if 'anios_estudios_con' in plan else ANIOS_DE_LOS_ESTUDIOS
            en_estudios_con = int(anio) in {int(x) for x in anios_con}
            if plan.get('estudios_por_anio') and flujo['converged'] and en_estudios:
                fila['estudios'] = estudios_del_caso(app, proyecto, plan, cancelado)
            if plan.get('alternativas_por_anio') and \
                    int(anio) in set(plan.get('anios_alternativas') or ANIOS_DE_LAS_ALTERNATIVAS):
                fila['alternativas'] = alternativas_del_anio(app, proyecto, raiz, casos['sin']['objeto'], plan,
                                                             int(anio), lim, barras, cancelado)
            if plan.get('obras_por_anio') and 'con' in casos:
                fila['con_proyecto'] = _con_obras_del_anio(app, proyecto, raiz, casos['con']['objeto'], plan,
                                                           int(anio), lim, barras)
                if plan.get('estudios_por_anio') and fila['con_proyecto'].get('converge') and en_estudios_con:
                    fila['con_proyecto']['estudios'] = estudios_del_caso(app, proyecto, plan, cancelado)
            if corto:
                # RF-20: los tres casos del año, cada uno con su escenario. «Sin proyecto» ya se midió arriba; «Con
                # proyecto» con sus obras hasta este año (RF-19) si las hay.
                diag = {'sin': {'converge': flujo['converged'],
                                'problemas': [p for p in fila['problemas'] if p.get('causa') != 'no_converge'],
                                'perdidas_kw': fila.get('perdidas_kw'), 'cabeceras_kw': fila.get('cabeceras_kw')}}
                if 'cargas' in casos:
                    casos['cargas']['objeto'].Activate()
                    diag['cargas'] = _diagnostico_del_activo(
                        app, proyecto, raiz, plan, lim, barras,
                        al_leer=lambda lec: _guardar_lectura(plan, anio, 'cargas', lec))     # 113:RF-125
                if 'con' in casos:
                    if 'con_proyecto' not in fila:
                        casos['con']['objeto'].Activate()
                        fila['con_proyecto'] = {'obras': [], 'sin_aplicar': [],
                                                **_diagnostico_del_activo(
                                                    app, proyecto, raiz, plan, lim, barras,
                                                    al_leer=lambda lec: _guardar_lectura(plan, anio, 'con', lec))}
                    diag['con'] = fila['con_proyecto']
                for rol, d in diag.items():
                    d.update(caso=casos[rol]['caso'], escenario=casos[rol]['escenario'])
                fila['diagnostico'] = diag
            informe['anios'].append(fila)
        if corto:
            informe['resumen_por_anio'] = resumen_por_anio(informe['anios'])                       # RF-20
        if por_carga:
            # 030:RF-26: una SED fija que no está en el proyecto se nombra: sus escaladas se calcularon contando con ella.
            nombres = {c.loc_name for e in elms for c in e.GetObjs('ElmLod')}
            informe['cargas_sin_encontrar'] = sorted({n for d in por_carga.values() for n in d} - nombres)
    finally:
        # RF-6: los casos del proyecto con su demanda de antes. En DIgSILENT cada escenario guarda
        # la suya y esto no cambia nada; si algo escribió fuera de su escenario, lo deshace. Cada caso, con su demanda
        # (118:RF-113): con la de «Sin proyecto» para todos, «Cargas nuevas» y «Con proyecto» perdían su crecimiento.
        restituir_la_demanda(app, origenes, fotos)
        if inicial is not None:
            inicial.Activate()
    if por_alim:
        informe['tasa_por_alimentador'] = por_alim
    return informe, 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description='Cada año del horizonte del PIDE en DIgSILENT, con la '
                                            'demanda escalada y el diagnóstico de la norma (spec 024)')
    p.add_argument('--plan', required=True)
    p.add_argument('--output-json', required=True)
    p.add_argument('--cancel-file', help='PIDE anual: cancelar entre etapas y restituir antes de salir')
    args = p.parse_args(argv)
    plan = json.loads(Path(args.plan).read_text(encoding='utf-8'))
    salida = Path(args.output_json)
    flag = Path(args.cancel_file) if args.cancel_file else None
    if flag is not None:
        print('PIDE: protocolo de cancelación cooperativa listo; la restitución precede a la salida.', flush=True)
        if flag.exists():
            salida.write_text(json.dumps({'project': plan.get('project'), 'modo': plan.get('modo'),
                'estado': 'cancelado', 'anios': [], 'aceptacion_nativa': False,
                **({'procedencia_capex': plan['procedencia_capex']} if plan.get('procedencia_capex') else {}),
                'restitucion': {'ok': True, 'diferencias': [], 'sin_abrir_motor': True}},
                ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
            return 0
    blocked = native_action_block_report(plan, 'pide')
    if blocked:
        if plan.get('procedencia_capex'):
            blocked['procedencia_capex'] = plan['procedencia_capex']
        salida.write_text(json.dumps(blocked, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
        print(blocked['error'])
        return 2
    from convertersmartgrid.adaptadores.pf_arnes import PFNoDisponible, conectar

    try:
        app = conectar('pide_pf.py')
    except PFNoDisponible as exc:
        print(f'ERROR: {exc}')
        return 3
    try:
        informe, codigo = ejecutar(app, plan, cancelado=(lambda: flag.exists()) if flag else None)
    except Exception as exc:  # noqa: BLE001 - el informe queda siempre escrito (008:RF-17)
        informe, codigo = {'project': plan.get('project'), 'error': repr(exc),
                           'traza': traceback.format_exc()}, 1
    if plan.get('procedencia_capex'):
        informe['procedencia_capex'] = plan['procedencia_capex']
    salida.write_text(json.dumps(informe, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    print(f"PIDE de {plan.get('project')}: código {codigo}")
    return codigo


if __name__ == '__main__':
    raise SystemExit(main())

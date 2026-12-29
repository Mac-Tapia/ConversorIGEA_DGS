#!/usr/bin/env python
"""Obras de mejora de la spec 011 en un proyecto de DIgSILENT.

Con ``--bibliotecas`` solo lee lo que el formulario de la web ofrece para elegir:

- de cada alimentador marcado, su tensión, sus barras, sus tramos con su tipo y sus
  ternas, sus SED con el tipo de transformador, y sus condensadores y reguladores
  (RF-88);
- los tipos de la clase que pide cada obra (``TypLne``, ``TypTr2``, ``TypVoltreg``,
  ``TypRecl``) de la biblioteca del proyecto (RF-89), de la global de DIgSILENT (RF-90)
  y, si el plan lo pide, de otro proyecto (RF-91), cada uno con los datos que deciden
  la elección (RF-94).

El otro proyecto se lee sin activarlo: activarlo cerraría el del operador, y con él
el caso y las variaciones que tiene activos. Leer no escribe nada en ningún proyecto.

``copiar_tipo`` trae un tipo a la biblioteca del proyecto, de él mismo con datos nuevos
o de otra biblioteca (RF-60, RF-92, RF-93): nunca cambia el original (RF-59). Dentro
del proyecto copia con ``AddCopy``; desde la global o desde otro proyecto, con
``PasteCopy``, porque la referencia de Python de PF 2024 dice que ``AddCopy`` no sirve
entre proyectos distintos (plan, «Métodos de la API comprobados»).

Sin ``--bibliotecas`` aplica las obras del plan (``--simular``: dice lo que haría, sin
escribir nada, RF-69). Las reglas comunes a todas (RF-57 a RF-60, RF-64 a RF-67):

1. Lee la red y los tipos y planifica todas las obras con
   ``convertersmartgrid.aplicacion.obras_pf.plan_simulacion``: lo que se aplica es lo que se simuló. Cada
   alimentador se lee en el caso de sus obras («Con proyecto» si todas son de allí, si no
   «Sin proyecto»), con la troncal del camino más largo (spec 016).
2. Mide «Sin proyecto» antes de tocar nada: cabecera y tensión mínima por alimentador.
3. Por obra: una variación nueva, creada en el primero de sus casos; copia los tipos que
   pide y la construye (``CONSTRUCTORES``, uno por clase, tareas T13 a T15). Si algo
   falla al construirla, la variación se borra: nunca queda una obra a medias.
4. La activa solo en sus casos y la desactiva en los demás; en el «Caso base» nunca.
5. En cada caso donde está activa, un flujo de carga. Si no converge, la obra queda
   inactiva en ese caso, se conserva en el proyecto y el informe da el diagnóstico del
   ajuste (spec 006, RF-15), leído antes de desactivarla.
6. Vuelve a medir «Sin proyecto»: en los alimentadores sin obras activas allí, la
   cabecera y la tensión mínima tienen que ser las de antes. Si cambian, una obra tocó
   algo compartido, y el informe dice el alimentador y el valor.
7. Reabre el proyecto y relee (048:RF-9): cada obra sigue en su variación, graba algo y está
   activa solo donde quedó; el «Caso base», y «Sin proyecto» si ninguna obra es de allí,
   tienen la misma foto que antes de aplicar. Sin eso, ``persistencia.ok`` es falso y sale 2.

    python tools/obras_pf.py --bibliotecas --plan plan.json --output-json informe.json
    python tools/obras_pf.py --plan plan.json --output-json informe.json [--simular]
        [--cancel-file cancelar.flag]

El plan lleva ``project``, ``folder`` y ``feeders`` como el de los estudios; ``obras``
(como las guarda la web, ``Obra.a_dict``); y, si se quieren, ``clases`` (por defecto las
cuatro) y ``otro_proyecto`` (la ruta del proyecto en la carpeta). Se cancela entre obras,
nunca a mitad de una.

Códigos de salida: 0 hecho, 2 no se pudo (el informe dice por qué), 3 sin API.
"""

from __future__ import annotations

import functools
import argparse
import contextlib
import copy
import json
import os
import math
import re
import time
import traceback
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable, Iterable

from ajuste_cabecera_pf import _clave_objeto_nativo, cargas_sed, diagnostico, fichas_del_plan
from cargas_pf import (
    escala_de_carga,
    _en_sed, carpeta_de_alimentadores,
    Alimentadores, activar_proyecto, adaptar_banco, cabecera_de, cifras_de_banco, clave_pf, crear_variacion,
    error_inesperado, es_cable, completar_diagrama, etapas_al_dia, distancia_m, fases_de_barra, flujo_con_mensajes, flujo_de_carga,
    flujo_de_carga_con_mensajes,
    gps_de,
    leer_cabecera, leer_red, medir_estado,
    nombre_libre, nombre_pf, partir_tramo, trazado_de, u_minima_de_fases,
)
from casos_pf import (
    NOMBRES, anio_del_plan, casos_de_su_anio, casos_del_proyecto, con_o_copia, crear_con_proyecto, es_de_carga_nueva,
    nombre_caso, por_que_no_converge, quedo_sin_guardar, sin_a_con_proyecto,
)
from estudios_pf import medida
from _plural import cuenta, plural  # noqa: E402

from convertersmartgrid.adaptadores.carpeta_pf import buscar_proyecto, nombre_de_perfil
from convertersmartgrid.aplicacion.instalacion_ternas import factor_de_capacidad, instalacion
from convertersmartgrid.dominio.perfil_empresa import datos_perfil
from convertersmartgrid.adaptadores.pf_arnes import proyecto_de as _proyecto_de
from convertersmartgrid.aplicacion import sitio_set
from convertersmartgrid.aplicacion.vias import ruta_por_vias
from convertersmartgrid.dominio.native_action import native_action_block_report
from convertersmartgrid.aplicacion.obras_pf import (
    ATRIBUTOS_TIPO, BANDA_TENSION_PU, ESTADO_SERVICIO, SOLO_CON_PROYECTO, Obra, ObrasError, RedAlimentador, Tipo,
    clasificar_restos, diferencias_sin_proyecto, escribir_aperturas, fichero_aperturas, foto_de_referencia,
    fuera_de_servicio, leer_aperturas, mismos_datos, misma_apertura, plan_simulacion, red_de_lectura, resolver_copia,
    resumen_tipo, tipo_de_ficha, validar_obra, veredicto_persistencia,
)
from convertersmartgrid.aplicacion.estudios_pf import EstudiosError, limites_de_perfil
from convertersmartgrid.dominio.naming import feeder_short_name
from convertersmartgrid.aplicacion.obras_pf import nombre_copia, punto_indicado, rama_de_set
from convertersmartgrid.dominio.troncal import (Conexion, TroncalError, aguas_abajo, camino_y_ramales, extremos_del_enlace,
                              punto_en_troncal)
from convertersmartgrid.dominio.troncal import troncal as troncal_de

#: Las clases de tipo que piden las obras (RF-89), en el orden en que se listan.
CLASES_TIPO = tuple(ATRIBUTOS_TIPO)


# =========================================================================== tipos
def casos_del_plan(app, plan: dict) -> dict[str, object]:
    """118:RF-90: los casos con que trabaja el plan: los del proyecto o, si lo pide, los de un año del PIDE."""
    return casos_de_su_anio(app, plan, casos_del_proyecto(app, anio_del_plan(plan)))


def datos_tipo(obj) -> dict:
    """Los datos de ``ATRIBUTOS_TIPO`` que tiene el tipo; los que no tiene no se inventan."""
    datos = {}
    for atributo in ATRIBUTOS_TIPO.get(obj.GetClassName(), ()):
        valor = getattr(obj, atributo, None)
        if isinstance(valor, (bool, int, float, str)):
            datos[atributo] = valor
    return datos


def _tipos_en(carpeta, clase: str) -> list:
    """Los tipos de la clase en la carpeta y sus subcarpetas, por nombre."""
    if carpeta is None:
        return []
    return sorted(carpeta.GetContents(f'*.{clase}', 1) or [], key=lambda o: o.loc_name.lower())


def ficha(obj, origen: str, proyecto: str = '') -> dict:
    """Un tipo como lo lista el formulario (RF-94)."""
    datos = datos_tipo(obj)
    clase = obj.GetClassName()
    return {'nombre': obj.loc_name, 'clase': clase, 'origen': origen, 'proyecto': proyecto,
            'datos': datos, 'resumen': resumen_tipo(clase, datos)}


def biblioteca_de_otro(proyecto):
    """La biblioteca de tipos de un proyecto sin activarlo.

    ``app.GetLocalLibrary`` solo sirve para el activo. En un proyecto de DIgSILENT la
    biblioteca de equipos es la carpeta con ``iopt_typ='equip'``, dentro de la
    «Library» (``iopt_typ='lib'``); si el proyecto no la tiene así (uno hecho a mano), se
    usa la «Library» entera.
    """
    carpetas = [c for c in proyecto.GetContents('*.IntPrjfolder') or []]
    for c in carpetas:
        if getattr(c, 'iopt_typ', None) == 'equip':
            return c
    for lib in (c for c in carpetas if getattr(c, 'iopt_typ', None) == 'lib'):
        for c in lib.GetContents('*.IntPrjfolder') or []:
            if getattr(c, 'iopt_typ', None) == 'equip':
                return c
        return lib
    return None


def leer_tipos(app, clases, otro=None, nombre_otro: str = '') -> list[dict]:
    """Los tipos de las tres bibliotecas, ordenados por clase, origen y nombre.

    042:RF-46: los de ``otro`` llevan el nombre con que se pidió: el proyecto puede conservar su nombre anterior, y quien busca el
    tipo lo busca por el nombre que pidió (Pisco, 2026-11-04: el nombre anterior frente a `CSG_Biblioteca_tipos`).
    """
    out = []
    origenes = [('proyecto', '', lambda c: app.GetLocalLibrary(c)),
                ('global', '', lambda c: app.GetGlobalLibrary(c))]
    if otro is not None:
        lib = biblioteca_de_otro(otro)
        origenes.append(('otro', nombre_otro or otro.loc_name, lambda _c: lib))
    for clase in clases:
        for origen, proyecto, carpeta in origenes:
            out += [ficha(o, origen, proyecto) for o in _tipos_en(carpeta(clase), clase)]
    return out


def copiar_tipo(app, original, nombre: str, cambios: dict | None = None) -> tuple[object, bool, str]:
    """El tipo con los datos del original y ``cambios``, en la biblioteca del proyecto.

    Devuelve ``(tipo, reutiliza, aviso)``. Si ya hay uno con ese nombre y esos datos, es
    ese (RF-62, RF-93); si lo hay con otros datos, la copia toma otro nombre y el aviso lo
    dice (RF-63). El original no se toca (RF-59): los cambios se escriben en la copia.
    """
    clase = original.GetClassName()
    local = app.GetLocalLibrary(clase)
    if local is None:
        raise RuntimeError('el proyecto activo no tiene biblioteca de tipos')
    datos = {**datos_tipo(original), **(cambios or {})}
    existentes = _tipos_en(local, clase)
    final, reutiliza, aviso = resolver_copia(
        nombre, clase, datos, {o.loc_name: Tipo(o.loc_name, clase, datos_tipo(o)) for o in existentes})
    if reutiliza:
        return next(o for o in existentes if o.loc_name.lower() == final.lower()), True, aviso
    # La biblioteca global no está en ningún proyecto: sin la comprobación de None, con el
    # proyecto activo sin resolver se tomaba por «el mismo» y se copiaba con AddCopy.
    de = _proyecto_de(original)
    if de is not None and de is app.GetActiveProject():
        nuevo = local.AddCopy(original, final)
    else:
        error, nuevo = local.PasteCopy(original)
        if error or nuevo is None:
            # Desde el proyecto biblioteca de los reguladores (025:RF-59), sin activar,
            # PasteCopy daba código 1 (Pisco, 2026-10-24): AddCopy y, si tampoco, un tipo nuevo
            # de la clase con los datos del original, que se comprueban abajo.
            try:
                nuevo = local.AddCopy(original, final)
            except Exception:  # noqa: BLE001 - se prueba la siguiente forma
                nuevo = None
            if nuevo is None:
                nuevo = local.CreateObject(clase, final)
                if nuevo is not None:
                    for atributo, valor in datos_tipo(original).items():
                        setattr(nuevo, atributo, valor)
            if nuevo is None:
                raise RuntimeError(f'DIgSILENT no dejó copiar el tipo {original.loc_name!r} '
                                   f'al proyecto (código {error})')
        nuevo.loc_name = final
    for atributo, valor in (cambios or {}).items():
        setattr(nuevo, atributo, valor)
    leidos = datos_tipo(nuevo)
    if not mismos_datos(leidos, datos):
        raise RuntimeError(f'La copia {final!r} no quedó con los datos pedidos: {leidos} '
                           f'en vez de {datos}')
    return nuevo, False, aviso


# =========================================================================== red
def _tension_de_cabecera(elm, barras: list[dict]) -> float | None:
    """La tensión de la barra de la cabecera; sin cabecera, la mayor del alimentador.

    La mayor sirve porque en un alimentador de media las barras de baja de las SED
    tienen menos tensión; la cabecera es la que manda si el ``ElmFeeder`` la tiene.
    """
    kv = getattr(cabecera_de(elm), 'uknom', None)
    if isinstance(kv, (int, float)) and kv > 0:
        return float(kv)
    tensiones = [b['kv'] for b in barras if b['kv']]
    return max(tensiones) if tensiones else None


def leer_alimentador(elm) -> dict:
    """Lo del alimentador que ofrece el formulario (RF-88), cada lista por nombre."""
    def nombre(o):
        return o.loc_name

    def tipo(o):
        return getattr(getattr(o, 'typ_id', None), 'loc_name', None)

    terminales = list(elm.GetObjs('ElmTerm'))
    cabecera = cabecera_de(elm)
    if cabecera is not None and all(b is not cabecera for b in terminales):
        terminales.append(cabecera)       # la migración la cambia también (RF-86)
    barras = [{'nombre': b.loc_name, 'kv': getattr(b, 'uknom', None)}
              for b in sorted(terminales, key=nombre)]
    return {
        'kv': _tension_de_cabecera(elm, barras),
        'barras': barras,
        'tramos': [{'nombre': ln.loc_name, 'tipo': tipo(ln), 'nlnum': int(getattr(ln, 'nlnum', 1) or 1),
                    'cable': es_cable(ln), 'largo_m': float(getattr(ln, 'dline', 0.0) or 0.0) * 1000.0}
                   for ln in sorted(elm.GetObjs('ElmLne'), key=nombre)],
        # La barra de media de cada SED: la migración cambia las de la parte que pasa (016:RF-54).
        'trafos': [{'nombre': tr.loc_name, 'tipo': tipo(tr),
                    'barra': getattr(getattr(getattr(tr, 'bushv', None), 'cterm', None), 'loc_name', None)}
                   for tr in sorted(elm.GetObjs('ElmTr2'), key=nombre)],
        'condensadores': [{'nombre': o.loc_name, 'kv': getattr(o, 'ushnm', None),
                           'barra': getattr(getattr(getattr(o, 'bus1', None), 'cterm', None), 'loc_name', None)}
                          for o in sorted(elm.GetObjs('ElmShnt'), key=nombre)],
        'reguladores': [{'nombre': o.loc_name, 'tipo': tipo(o)}
                        for o in sorted(elm.GetObjs('ElmVoltreg'), key=nombre)],
    }


# =========================================================================== órdenes
def bibliotecas(app, plan: dict) -> tuple[dict, int]:
    """Alimentadores y tipos para el formulario. Devuelve (informe, código de salida)."""
    clases = list(plan.get('clases') or CLASES_TIPO)
    informe: dict[str, Any] = {'project': plan.get('project'), 'clases': clases,
                               'alimentadores': {}, 'tipos': [], 'avisos': []}
    malas = sorted(set(clases) - set(CLASES_TIPO))
    if malas:
        return {**informe, 'error': f'clases de tipo desconocidas: {", ".join(malas)}'}, 2
    proyecto = activar_proyecto(app, plan['project'], plan.get('folder'))
    if proyecto is None:
        return {**informe, 'error': f"no existe el proyecto {plan['project']!r} en DIgSILENT"}, 2

    alims = Alimentadores(app, proyecto, plan.get('feeders') or [])
    for f in alims.elegidos:
        elm = alims.elm.get(f)
        if elm is None:
            informe['avisos'].append(f'El alimentador {f} no está en el proyecto.')
            continue
        informe['alimentadores'][f] = leer_alimentador(elm)

    # 042:RF-40: a la tensión que se lee de cada alimentador, para cualquier empresa.
    tensiones = sorted({float(a['kv']) for a in informe['alimentadores'].values() if a.get('kv')})
    informe['tensiones_kv'] = tensiones
    # 042:RF-168: los tipos que faltan se crean una vez por tensión en el trabajo. Pisco (2026-12-12): la escalera pedía
    # la biblioteca alimentador por alimentador (6 veces, unos 44 s cada una) y siempre «0 creados, 7 ya estaban».
    hechas = {round(float(x), 3) for x in plan.get('tensiones_ya_preparadas') or []}
    tensiones_nuevas = [kv for kv in tensiones if round(kv, 3) not in hechas]
    tensiones = tensiones_nuevas
    if plan.get('secciones_nuevas') and tensiones:
        # 042:RF-30: los normalizados que no están en ninguna biblioteca, desde su ficha.
        from convertersmartgrid.aplicacion.catalog import filas_de_conductores, tipo_de_ficha
        from convertersmartgrid.aplicacion.reglas import catalogo_del_proyecto

        filas = filas_de_conductores(catalogo_del_proyecto())
        conductores = [t for c in plan['secciones_nuevas'] for kv in tensiones if (t := tipo_de_ficha(c, kv, filas)) is not None]
        informe['conductores_creados'] = crear_tipos_conductor(app, conductores, informe['avisos'], plan.get('folder'))
        if app.GetActiveProject() is not proyecto:
            proyecto.Activate()
    if plan.get('crear_reguladores') and tensiones:
        # 042:RF-34: sin esto, todas las variantes con regulador fallaban por el tipo que faltaba.
        reguladores, _codigo = crear_tipos_regulador(app, {'tensiones_kv': tensiones, 'folder': plan.get('folder')})
        informe['avisos'] += list(reguladores.get('avisos') or []) + ([reguladores['error']] if reguladores.get('error') else [])
        informe['reguladores_creados'] = [r['nombre'] for r in reguladores.get('creados') or []]
        if app.GetActiveProject() is not proyecto:
            proyecto.Activate()
    otro = None
    ruta = plan.get('otro_proyecto')
    if ruta:
        otro = buscar_proyecto(app, ruta, plan.get('folder') or nombre_de_perfil())
        if otro is None:
            informe['avisos'].append(f'No existe el proyecto {ruta!r}: se listan solo los tipos '
                                     'del proyecto y de la biblioteca global.')
        elif otro is proyecto:
            informe['avisos'].append(f'{ruta!r} es el mismo proyecto: sus tipos ya están listados.')
            otro = None
        elif biblioteca_de_otro(otro) is None:
            informe['avisos'].append(f'El proyecto {ruta!r} no tiene biblioteca de tipos.')
            otro = None
    # 042:RF-168: sin nada creado y con los tipos ya leídos en el trabajo, no se leen otra vez las tres bibliotecas.
    creados = informe.get('conductores_creados') or informe.get('reguladores_creados')
    if plan.get('sin_tipos') and not creados:
        informe['tipos_omitidos'] = True
        return informe, 0
    informe['tipos'] = leer_tipos(app, clases, otro, str(plan.get('otro_proyecto') or ''))
    return informe, 0


#: Proyecto de DIgSILENT, en la carpeta del usuario, con los tipos de catálogo (025:RF-59).
#: La biblioteca global no deja escribir al usuario (sonda del 2026-10-24: ``CreateObject``
#: en ``\Lib`` y sus carpetas devuelve nada); las obras lo leen como «otro proyecto».
BIBLIOTECA_TIPOS = 'CSG_Biblioteca_tipos'


def _proyecto_biblioteca(app, nombre: str, avisos: list[str], carpeta: str | None = None):
    """El proyecto biblioteca y su carpeta de tipos; se crean si faltan.

    118:RF-25: con ``carpeta`` (la de la empresa del plan, donde está su proyecto), se busca primero en ella y después
    en la raíz del usuario, para usar la que ya existe y no duplicarla; una nueva se crea en la carpeta de la empresa.
    Antes se creaba siempre en la raíz del usuario, mezclada con los proyectos hechos a mano y con los de otras
    empresas."""
    from convertersmartgrid.adaptadores.carpeta_pf import buscar_carpeta
    from convertersmartgrid.dominio.util import NOMBRES_ANTERIORES_PF

    usuario = app.GetCurrentUser()
    destino = buscar_carpeta(usuario, carpeta) if carpeta else None
    if carpeta and destino is None:
        avisos.append(f'La carpeta {carpeta!r} no está en DIgSILENT: la biblioteca de tipos se busca en la raíz del '
                      'usuario.')
    proyectos = [*(destino.GetContents('*.IntPrj') or [] if destino is not None else []),
                 *(usuario.GetContents('*.IntPrj') or [])]
    proyecto = next((p for p in proyectos if p.loc_name == nombre), None)
    if proyecto is None and nombre in NOMBRES_ANTERIORES_PF:
        # La biblioteca de antes del cambio de nombre, con los tipos que ya usan las obras.
        proyecto = next((p for p in proyectos if p.loc_name == NOMBRES_ANTERIORES_PF[nombre]), None)
    if proyecto is not None and biblioteca_de_otro(proyecto) is None and not proyecto.GetContents('*'):
        # Uno vacío, de un intento con ``CreateObject('IntPrj')``: DIgSILENT no deja crearle
        # carpetas así (2026-10-24), y vacío no guarda nada.
        proyecto.Delete()
        proyecto = None
    if proyecto is None:
        padre = destino if destino is not None else usuario
        if hasattr(app, 'CreateProject'):
            proyecto = _crear_proyecto_en(app, nombre, destino)
        else:
            proyecto = padre.CreateObject('IntPrj', nombre)
            lib = proyecto.CreateObject('IntPrjfolder', 'Library')
            lib.iopt_typ = 'lib'
            lib.CreateObject('IntPrjfolder', 'Equipment Type Library').iopt_typ = 'equip'
        donde = f'la carpeta {carpeta!r}' if destino is not None else 'la carpeta del usuario'
        if proyecto is None:
            raise RuntimeError(f'DIgSILENT no dejó crear el proyecto {nombre!r} en {donde}')
        avisos.append(f'Se creó el proyecto {nombre!r} en {donde} para los tipos de catálogo.')
    equip = biblioteca_de_otro(proyecto)
    if equip is None:
        proyecto.Activate()
        equip = app.GetProjectFolder('equip', 1)
    if equip is None:
        raise RuntimeError(f'el proyecto {nombre!r} no tiene biblioteca de tipos')
    return proyecto, equip


def _crear_proyecto_en(app, nombre: str, destino):
    """``app.CreateProject`` con su carpeta (118:RF-25). La API de PowerFactory admite la carpeta padre como tercer
    argumento; si esta versión no la admite, se crea en la raíz y se mueve a ``destino`` (``Move`` devuelve 0)."""
    if destino is None:
        return app.CreateProject(nombre, 'Red')
    try:
        return app.CreateProject(nombre, 'Red', destino)
    except TypeError:
        proyecto = app.CreateProject(nombre, 'Red')
        if proyecto is not None and destino.Move(proyecto) != 0:
            raise RuntimeError(f'DIgSILENT creó {nombre!r} en la raíz del usuario y no dejó moverlo a su carpeta')
        return proyecto


def _iguales(leidos: dict, pedidos: dict) -> bool:
    """DIgSILENT guarda en coma flotante simple: 22,9/√3 vuelve como 13,2213…"""
    return all(isinstance(leidos.get(k), (int, float)) and math.isclose(float(leidos[k]), float(v), rel_tol=1e-5)
               for k, v in pedidos.items())


def crear_tipos_conductor(app, conductores: list[dict], avisos: list[str], carpeta: str | None = None) -> list[str]:
    """042:RF-30: un ``TypLne`` en el proyecto biblioteca por cada conductor que no tiene ningún tipo de su código a
    su tensión (±10 %) en el proyecto, la biblioteca global o la de tipos. Devuelve los nombres creados. ``carpeta``:
    la de la empresa del plan, donde va la biblioteca (118:RF-25)."""
    try:
        _p, equip = _proyecto_biblioteca(app, BIBLIOTECA_TIPOS, avisos, carpeta)
    except RuntimeError as exc:
        avisos.append(f'No se crearon los conductores normalizados: {exc}')
        return []
    existentes = (_tipos_en(app.GetLocalLibrary('TypLne'), 'TypLne') + _tipos_en(app.GetGlobalLibrary('TypLne'), 'TypLne')
                  + _tipos_en(equip, 'TypLne'))

    def a_tension(o, kv) -> bool:
        return abs(float(getattr(o, 'uline', 0) or 0) - kv) <= 0.1 * kv

    creados = []
    for c in conductores:
        kv = float(c['kv'])
        if any(o.loc_name.upper().startswith(c['codigo'].upper()) and a_tension(o, kv) for o in existentes):
            continue
        # En la biblioteca del proyecto activo: en la del proyecto biblioteca, sin activarlo, DIgSILENT no deja
        # crear un TypLne (Pisco, 2026-11-03: CreateObject devolvió None para AA24003D).
        local = app.GetLocalLibrary('TypLne')
        tipo = (local.CreateObject('TypLne', c['nombre']) if local is not None else None) or equip.CreateObject('TypLne', c['nombre'])
        if tipo is None:
            avisos.append(f"DIgSILENT no dejó crear el tipo {c['nombre']!r}.")
            continue
        ref = next((o for o in existentes if a_tension(o, kv)), None)
        if ref is not None and getattr(ref, 'frnom', None):
            tipo.frnom = ref.frnom                                   # la frecuencia de la red, no la de fábrica
        for atributo, valor in c['datos'].items():
            setattr(tipo, atributo, valor)
        leidos = {a: getattr(tipo, a, None) for a in c['datos']}
        if not _iguales(leidos, c['datos']):
            tipo.Delete()
            avisos.append(f"El tipo {c['nombre']!r} no quedó con los datos de su ficha: {leidos}.")
            continue
        existentes.append(tipo)
        creados.append(c['nombre'])
        avisos.append(f"Se creó el tipo {c['nombre']} en la biblioteca del proyecto: {c['datos']['sline'] * 1000:.0f} A, "
                      f"R {c['datos']['rline']:.4f} Ω/km, de su ficha ({c.get('fuente') or 'catálogo'}).")
    return creados


def crear_tipos_regulador(app, plan: dict) -> tuple[dict, int]:
    """Los ``TypVoltreg`` del catálogo para cada tensión del plan, en el proyecto biblioteca
    (025:RF-59). Los que ya existen con ese nombre no se tocan ni se duplican."""
    from convertersmartgrid.aplicacion.catalogo_reguladores import CatalogoError, FABRICANTE, unidades_para

    nombre = plan.get('biblioteca') or BIBLIOTECA_TIPOS
    informe: dict[str, Any] = {'biblioteca': nombre, 'fabricante': FABRICANTE,
                               'creados': [], 'existentes': [], 'avisos': []}
    try:
        _proyecto, equip = _proyecto_biblioteca(app, nombre, informe['avisos'], plan.get('folder'))   # 118:RF-25
    except RuntimeError as exc:
        return {**informe, 'error': str(exc)}, 2
    existentes = {o.loc_name.lower() for o in _tipos_en(equip, 'TypVoltreg')}
    for kv in sorted({float(k) for k in plan.get('tensiones_kv') or []}):
        try:
            unidades = unidades_para(kv)
        except CatalogoError as exc:
            informe['avisos'].append(str(exc))
            continue
        for u in unidades:
            if u.nombre.lower() in existentes:
                informe['existentes'].append(u.nombre)
                continue
            tipo = equip.CreateObject('TypVoltreg', u.nombre)
            if tipo is None:
                # 042:RF-34: sin activar, DIgSILENT no deja escribir en el proyecto biblioteca (Pisco, 2026-11-03).
                _proyecto.Activate()
                equip = app.GetProjectFolder('equip', 1) or equip
                tipo = equip.CreateObject('TypVoltreg', u.nombre)
            if tipo is None:
                return {**informe, 'error': f'DIgSILENT no dejó crear el tipo {u.nombre!r}'}, 2
            for atributo, valor in u.datos_tipo().items():
                setattr(tipo, atributo, valor)
            try:
                tipo.desc = [u.descripcion()]
            except Exception:  # noqa: BLE001, S110 - la descripción no decide nada
                pass
            leidos = {a: getattr(tipo, a, None) for a in u.datos_tipo()}
            if not _iguales(leidos, u.datos_tipo()):
                tipo.Delete()
                return {**informe, 'error': f'el tipo {u.nombre!r} no quedó con los datos del catálogo: {leidos}'}, 2
            existentes.add(u.nombre.lower())
            informe['creados'].append({'nombre': u.nombre, 'kv': kv, 'corriente_a': u.corriente_a,
                                       'unidad_v': u.tension_unidad_v})
    print(f"Tipos de regulador: {len(informe['creados'])} creados, "
          f"{len(informe['existentes'])} ya estaban, en {nombre}.")
    return informe, 0


# =========================================================================== aplicar
class Contexto:
    """Lo que recibe el constructor de una obra, con su variación ya grabando.

    Clase normal y no ``dataclass``: las pruebas cargan este guion sin registrarlo en
    ``sys.modules``, y ``dataclasses`` lo busca ahí al resolver las anotaciones.
    """

    def __init__(self, app, proyecto, obra: Obra, fila: dict, red: RedAlimentador, elm, *,
                 alims=None, redes=None, plan=None):
        self.app, self.proyecto, self.obra, self.fila, self.red = app, proyecto, obra, fila, red
        self.elm = elm
        """El ``ElmFeeder`` del alimentador de la obra."""
        self.alims = alims
        self.redes = dict(redes or {})
        """Las redes leídas de todos los alimentadores: el enlace necesita la del que cede."""
        self.plan = dict(plan or {})
        self.casos: dict = {}
        """098:RF-34: los casos de la obra por su papel; el flujo que la obra ajusta es el de cada uno."""
        self.tipos: dict = {}
        """``(clase, nombre del original)`` → tipo copiado o reutilizado en el proyecto."""
        self.copias: dict = {}
        """Nombre que planificó la simulación → tipo copiado: si al copiar hubo que darle
        otro nombre (RF-63), el constructor sigue encontrándolo por el planificado."""

    def tipo(self, clase: str, nombre: str):
        """El tipo que la fila manda asignar: una copia de esta obra o uno del proyecto."""
        if nombre in self.copias:
            return self.copias[nombre]
        hallado = next((o for o in _tipos_en(self.app.GetLocalLibrary(clase), clase)
                        if o.loc_name.lower() == nombre.lower()), None)
        if hallado is None:
            raise RuntimeError(f'no está el tipo {nombre!r} ({clase}) en la biblioteca del proyecto')
        return hallado

    def objeto(self, clase: str, nombre: str):
        """El elemento del alimentador con ese nombre; error si no está."""
        candidatos = list(self.elm.GetObjs(clase))
        if clase == 'ElmTerm' and cabecera_de(self.elm) is not None:
            candidatos.append(cabecera_de(self.elm))
        hallado = next((o for o in candidatos if o.loc_name == nombre), None)
        if hallado is None:
            raise RuntimeError(f'no está {nombre!r} ({clase}) en el alimentador '
                               f'{self.obra.alimentador}')
        return hallado


#: Clase de obra → la función que la construye dentro de su variación (T13 a T15, abajo);
#: una clase sin constructor se rechaza al aplicar, no a medias.
CONSTRUCTORES: dict[str, Callable[[Contexto], None]] = {}

#: Nombre de caso → su rol en ``casos_pf``.
ROL_DE_CASO = {nombre: rol for rol, nombre in NOMBRES.items()}


# =========================================================================== constructores
#: ``ElmShnt.shtype``: 2 es «C», solo condensador (localización en-GB de PF 2024).
SHUNT_C = 2


def principio_del_tramo(elm, linea) -> tuple:
    """``(cubículo, barra)`` del extremo del tramo más cercano a la cabecera.

    Se recorre la red del alimentador desde la barra de su cabecera: el orden de los
    cubículos (``obj_bus``) dice cómo se dibujó el tramo en el export, no hacia dónde
    fluye la potencia, y un tramo dibujado al revés dejaría el reconectador o el
    regulador aguas abajo de lo que protege o regula.
    """
    cabecera = cabecera_de(elm)
    if cabecera is None:
        raise RuntimeError(f'el alimentador {elm.loc_name} no tiene cabecera: no se sabe dónde '
                           'empieza cada tramo')
    barras = list(elm.GetObjs('ElmTerm'))
    if all(clave_pf(b) != clave_pf(cabecera) for b in barras):
        barras.append(cabecera)
    extremos: dict[int, list] = {}
    cubiculos = {}
    for barra in barras:
        cubiculos[clave_pf(barra)] = list(barra.GetContents('*.StaCubic') or [])
        for cub in cubiculos[clave_pf(barra)]:
            elemento = getattr(cub, 'obj_id', None)
            if elemento is not None:
                extremos.setdefault(clave_pf(elemento), []).append((barra, cub))
    distancia = {clave_pf(cabecera): 0}
    cola = [cabecera]
    while cola:
        barra = cola.pop(0)
        for cub in cubiculos.get(clave_pf(barra), []):
            elemento = getattr(cub, 'obj_id', None)
            if elemento is None:                     # cubículo vacío: no lleva a ninguna barra
                continue
            for otra, _ in extremos.get(clave_pf(elemento), []):
                if clave_pf(otra) not in distancia:
                    distancia[clave_pf(otra)] = distancia[clave_pf(barra)] + 1
                    cola.append(otra)
    lados = [(distancia[clave_pf(b)], i, b, c) for i, (b, c) in enumerate(extremos.get(clave_pf(linea), []))
             if clave_pf(b) in distancia]
    if not lados:
        raise RuntimeError(f'el tramo {linea.loc_name} no tiene camino hasta la cabecera')
    _, _, barra, cub = min(lados)
    return cub, barra


def _aviso_del_flujo(ctx, atributo: str, que: str) -> None:
    """Avisa si el flujo de carga del caso no ajusta lo que la obra deja regulando."""
    ldf = ctx.app.GetFromStudyCase('ComLdf')
    if ldf is not None and not getattr(ldf, atributo, 0):
        ctx.fila['avisos'].append(
            f'El flujo de carga del caso no tiene activo el ajuste automático de {que} '
            f'(ComLdf.{atributo}): la obra queda con la consigna puesta, pero no regula en los '
            'estudios hasta que se active.')


def _ldf_del_caso(app, caso):
    """098:RF-34: el ``ComLdf`` de ``caso``, sin depender de cuál esté activo.

    La obra se construye con activo el primero de sus casos (``_aplicar_una``), que puede ser «Sin proyecto»: activar el
    ajuste en el flujo del caso activo no lo activaba en «Con proyecto», donde se mide. Las órdenes de cálculo cuelgan del
    caso; si no se encuentra la suya, el del caso activo solo si ``caso`` es el activo.
    """
    if caso is not None and hasattr(caso, 'GetContents'):
        propio = next(iter(caso.GetContents('*.ComLdf') or []), None)
        if propio is not None:
            return propio
    activo = app.GetActiveStudyCase()
    if caso is None or activo is caso or (activo is not None and _ruta_de(activo) == _ruta_de(caso)):
        return app.GetFromStudyCase('ComLdf')
    return None


def anotar_valor(ctx, clase: str, obj, atributo: str, nuevo, caso=None) -> None:
    """098:RF-34: como :func:`abrir`: anota el valor de ``atributo`` en la fila y en disco antes de cambiarlo, y lo cambia.

    Si la orden muere tras cambiarlo, la siguiente lo restituye (081:RF-82); al borrar la variante evaluada, también.
    """
    anotar_valores(ctx, [(clase, obj, atributo, nuevo, caso)])


def anotar_valores(ctx, cambios: list[tuple]) -> None:
    """098:RF-34: :func:`anotar_valor` de un lote ``(clase, objeto, atributo, nuevo, caso)``, con el registro de disco
    escrito una vez: con cientos de transformadores con toma, una escritura por cada uno tardaba más que la medida."""
    if not cambios:
        return
    entradas_nuevas = []
    for clase, obj, atributo, _nuevo, caso in cambios:
        caso = caso if caso is not None else ctx.app.GetActiveStudyCase()
        if clase == 'ComLdf' and not ctx.plan.get('evaluando'):
            _guardar_original(ctx.plan, caso, atributo, getattr(obj, atributo, 0))           # 098:RF-34
        e = {'clase': clase, 'nombre': getattr(obj, 'loc_name', '') or '', 'ruta': _ruta_de(obj), 'atributo': atributo,
             'valor': getattr(obj, atributo, 0), 'nuevo': _nuevo, 'caso': getattr(caso, 'loc_name', '') or '',
             'caso_ruta': _ruta_de(caso) if caso is not None else ''}
        ctx.fila.setdefault('valores', []).append(e)
        entradas_nuevas.append(e)
    if ctx.plan.get('project'):
        ruta = fichero_aperturas(ctx.plan)
        entradas = leer_aperturas(ruta)
        entradas += [{**e, 'proyecto': ctx.plan['project'], 'variacion': ctx.fila.get('variacion') or '',
                      'evaluando': bool(ctx.plan.get('evaluando')), 'fecha': time.strftime('%Y-%m-%dT%H:%M:%S'),
                      'accion': 'valor'} for e in entradas_nuevas]
        try:
            escribir_aperturas(ruta, entradas)
        except OSError as exc:
            ctx.fila.setdefault('avisos', []).append(f'No se pudo anotar en disco el cambio de {cuenta(len(cambios), "valor", "valores")}: '
                                                     f'{exc}; si la orden muere, no se restituirán solos (098:RF-34).')
    for _clase, obj, atributo, nuevo, _caso in cambios:
        setattr(obj, atributo, nuevo)


def _activar_en_el_flujo(ctx, atributo: str, que: str, propios=()) -> None:
    """098:RF-34: el flujo de cada caso de la obra ajusta lo que la obra deja regulando; si no lo hacía, se activa y se anota.

    CHN192 (2026-11-07): con ``ComLdf.iopt_at = 0`` las variantes con «+ regulador 500 A» y «300 A» daban la misma
    tensión que sin él (0,956 frente a 0,956): el regulador se quedaba en su toma central. Al borrar la variante
    evaluada, el flujo vuelve a como estaba (como lo abierto, 081:RF-81); en la obra aplicada, se queda y se dice.
    """
    casos = list((getattr(ctx, 'casos', None) or {}).values()) or [ctx.app.GetActiveStudyCase()]
    activados = []
    for caso in casos:
        nombre = getattr(caso, 'loc_name', '') or ''
        ldf = _ldf_del_caso(ctx.app, caso)
        if ldf is None:
            ctx.fila['avisos'].append(f'No se encontró el flujo de carga de «{nombre}»: la obra no regula allí hasta que se '
                                      f'active su ajuste automático de {que} (ComLdf.{atributo}).')
            continue
        if getattr(ldf, atributo, 0):
            continue
        anotar_valor(ctx, 'ComLdf', ldf, atributo, 1, caso)
        activados.append(nombre)
        ctx.fila['avisos'].append(f'Se activa el ajuste automático de {que} del flujo de «{nombre}» (ComLdf.{atributo}): '
                                  'sin él la obra no regula.')
    if activados and atributo == 'iopt_at':
        _otras_tomas(ctx, propios)


#: 098:RF-34, RF-36: anotaciones del registro que no son una apertura de una obra: el valor del flujo antes de la
#: primera obra con regulador, el diario de una sustitución y la obra apartada de la medida.
ACCIONES_ESPECIALES = ('original', 'sustitucion', 'apartada')


def _guardar_original(plan: dict, caso, atributo: str, valor) -> None:
    """098:RF-34: el ``ComLdf.<atributo>`` del caso antes de la primera obra aplicada que lo activó, por proyecto y caso.

    Con dos obras con regulador, la segunda ya lo encontraba activo y no anotaba nada: retiradas las dos, el flujo se
    quedaba con el ajuste de tomas que no había puesto el operador. Se guarda una vez y se restituye al retirar la última
    obra con regulador (:func:`restituir_flujo_original`)."""
    if not plan.get('project'):
        return
    ruta = fichero_aperturas(plan)
    entradas = leer_aperturas(ruta)
    clave = (plan['project'], _ruta_de(caso), atributo)
    if any(e.get('accion') == 'original' and (e.get('proyecto'), e.get('caso_ruta'), e.get('atributo')) == clave
           for e in entradas):
        return
    entradas.append({'accion': 'original', 'proyecto': plan['project'], 'caso': getattr(caso, 'loc_name', '') or '',
                     'caso_ruta': _ruta_de(caso), 'clase': 'ComLdf', 'atributo': atributo, 'valor': valor,
                     'fecha': time.strftime('%Y-%m-%dT%H:%M:%S')})
    try:
        escribir_aperturas(ruta, entradas)
    except OSError:
        pass


def restituir_flujo_original(app, plan: dict, casos: dict, avisos: list[str]) -> int:
    """098:RF-34: el ajuste del flujo como estaba antes de la primera obra con regulador, cuando ya no queda ninguna
    variación activa con regulador en ese caso; mientras quede, sigue y se dice."""
    if not plan.get('project'):
        return 0
    ruta = fichero_aperturas(plan)
    entradas = leer_aperturas(ruta)
    if not any(e.get('accion') == 'original' and e.get('proyecto') == plan['project'] for e in entradas):
        return 0
    por_ruta = {_ruta_de(c): c for c in casos.values()}
    por_nombre = {c.loc_name: c for c in casos.values()}
    inicial = app.GetActiveStudyCase()
    hechos, quedan = 0, []
    try:
        for e in entradas:
            if e.get('accion') != 'original' or e.get('proyecto') != plan['project']:
                quedan.append(e)
                continue
            caso = por_ruta.get(e.get('caso_ruta')) or por_nombre.get(e.get('caso'))
            if caso is None:
                quedan.append(e)
                continue
            caso.Activate()
            otros = _reguladores_activos(app)
            if otros:
                avisos.append(f"El ajuste de tomas del flujo de «{e.get('caso')}» sigue activo: lo necesitan "
                              + ', '.join(otros[:5]) + '.')
                quedan.append(e)
                continue
            ldf = _ldf_del_caso(app, caso)
            if ldf is not None and getattr(ldf, e['atributo'], None) != e.get('valor'):
                setattr(ldf, e['atributo'], e.get('valor'))
                hechos += 1
    finally:
        if inicial is not None and app.GetActiveStudyCase() is not inicial:
            inicial.Activate()
    if len(quedan) != len(entradas):
        try:
            escribir_aperturas(ruta, quedan)
        except OSError:
            pass
    return hechos


#: 098:RF-34: los atributos de toma automática de cada clase con tomas (``ElmTr3``, uno por devanado).
TOMAS_AUTOMATICAS = {'ElmTr2': ('ntrcn',), 'ElmTr3': ('ntrcn', 'ntrcn_h', 'ntrcn_m', 'ntrcn_l'), 'ElmVoltreg': ('ntrcn',)}


def _otras_tomas(ctx, propios=()) -> None:
    """098:RF-34: con el ajuste de tomas activado por la obra, los equipos con toma automática también regulan: los
    transformadores de dos y tres devanados y los reguladores que no son de esta obra.

    Midiendo, se dejan fijos (anotados en un solo lote): la variante tiene que cumplir por su obra, no porque se movieron
    otras tomas que sin ella no se movían. Aplicada, se dice cuáles regulan ahora en «Con proyecto».
    """
    mios = {_ruta_de(o) for o in propios or ()}
    otras = []
    for clase, atributos in TOMAS_AUTOMATICAS.items():
        for t in ctx.app.GetCalcRelevantObjects(f'*.{clase}') or []:
            if _ruta_de(t) in mios:
                continue
            for a in atributos:
                try:
                    valor = getattr(t, a)
                except AttributeError:
                    continue
                if int(valor or 0):
                    otras.append((clase, t, a))
    if not otras:
        return
    nombres = sorted({str(t.loc_name) for _c, t, _a in otras})
    lista = ', '.join(nombres[:10]) + (f' y {len(nombres) - 10} más' if len(nombres) > 10 else '')
    otras_n = len(nombres)
    if ctx.plan.get('evaluando'):
        anotar_valores(ctx, [(c, t, a, 0, None) for c, t, a in otras])
        ctx.fila['avisos'].append(f'Mientras se mide, {cuenta(otras_n, "equipo", "equipos")} con toma automática '
                                  f'{plural(otras_n, "queda", "quedan")} con la toma fija ({lista}): la variante no cumple gracias a ellos; al borrarla vuelven.')
    else:
        ctx.fila['avisos'].append(f'Con el ajuste de tomas activo, también {plural(otras_n, "regula", "regulan")} {cuenta(otras_n, "equipo", "equipos")} con toma '
                                  f'automática: {lista}.')


def restituir_valores(app, casos: dict, valores: list[dict], avisos: list[str]) -> int:
    """098:RF-34: lo que :func:`anotar_valor` cambió, como estaba, en el caso donde se cambió (por su nombre completo).

    En orden inverso: si el mismo atributo se anotó dos veces, el primero es el original."""
    por_ruta = {_ruta_de(c): c for c in casos.values()}
    por_nombre = {c.loc_name: c for c in casos.values()}
    inicial = app.GetActiveStudyCase()
    hechos = 0
    try:
        for e in reversed(valores):
            caso = por_ruta.get(e.get('caso_ruta')) or por_nombre.get(e.get('caso'))
            if caso is None and e.get('caso'):
                avisos.append(f"No está el caso «{e['caso']}»: {e.get('clase')} {e.get('nombre')}.{e['atributo']} queda "
                              'como lo dejó la obra.')
                continue
            if caso is not None:
                caso.Activate()
            objs = ([_ldf_del_caso(app, caso)] if e.get('clase') == 'ComLdf'
                    else _con_nombre(app, e['clase'], e['nombre'], e.get('ruta')))
            if e.get('clase') == 'ComLdf' and e['atributo'] == 'iopt_at' and not e.get('valor'):
                otros = _reguladores_activos(app)
                if otros:
                    # 2 obras con regulador comparten el flujo: apagarlo al retirar una dejaba la otra sin regular.
                    avisos.append(f"El ajuste de tomas del flujo de «{e.get('caso')}» sigue activo: lo necesitan "
                                  + ', '.join(otros[:5]) + '.')
                    continue
            for o in objs:
                if o is not None and getattr(o, e['atributo'], None) != e['valor']:
                    setattr(o, e['atributo'], e['valor'])
                    hechos += 1
            guardar_escenario(app)                                               # 118:RF-72: como lo abierto
    finally:
        if inicial is not None and app.GetActiveStudyCase() is not inicial:
            inicial.Activate()
    return hechos


def _reguladores_activos(app) -> list[str]:
    """098:RF-34: las variaciones activas en el caso activo que graban un regulador (o lo tienen en sus etapas)."""
    out = []
    for v in app.GetActiveNetworkVariations() or []:
        try:
            etapas = v.GetContents('*.IntSstage') or []
            if any(e.GetContents('*.ElmVoltreg', 1) for e in etapas):
                out.append(v.loc_name)
        except AttributeError:
            continue
    return sorted(out)


def restituir_el_flujo(app, casos: dict, filas: list[dict], plan: dict | None = None) -> list[str]:
    """098:RF-34: lo que :func:`_activar_en_el_flujo` y :func:`_otras_tomas` cambiaron, como estaba; los avisos."""
    valores = [e for f in filas for e in f.get('valores') or []]
    # Las filas de antes de anotar en disco: ``[caso, atributo, valor]`` del flujo.
    valores += [{'clase': 'ComLdf', 'caso': x[0], 'atributo': x[1], 'valor': x[2]}
                for f in filas for x in f.get('flujo_activado') or []]
    avisos: list[str] = []
    if valores:
        restituir_valores(app, casos, valores, avisos)
        if plan is not None:
            quitar_aperturas(plan, filas)
    return avisos


def _barra_con_tres_fases(ctx, barra):
    """La barra de un banco trifásico nuevo: la pedida o la compatible más cercana (081:RF-8).

    Un banco trifásico en una barra de dos fases dejó sin flujo toda la calibración de un sistema. Sin ninguna
    barra compatible, queda en la pedida y se avisa (081:RF-9): nunca se rechaza por sus fases.
    """
    from convertersmartgrid.dominio.comprobacion_fases import Barra, ubicar_nuevo

    fases = fases_de_barra
    if fases(barra) >= 3:
        return barra
    def distancia(b) -> float:
        return math.hypot(float(getattr(b, 'GPSlat', 0) or 0) - float(getattr(barra, 'GPSlat', 0) or 0),
                          float(getattr(b, 'GPSlon', 0) or 0) - float(getattr(barra, 'GPSlon', 0) or 0)) * 111_000.0

    otras = {b.loc_name: b for b in ctx.elm.GetObjs('ElmTerm')
             if b is not barra and math.isclose(float(b.uknom), float(barra.uknom), rel_tol=1e-3)}
    ubicacion = ubicar_nuevo('banco', ctx.obra.barra, 3, Barra(barra.loc_name, fases(barra)),
                             [(Barra(n, fases(b)), distancia(b)) for n, b in otras.items()])
    if ubicacion.nota:
        ctx.fila.setdefault('avisos', []).append(ubicacion.nota)
    return otras.get(ubicacion.barra, barra)


def construir_condensador(ctx) -> None:
    """Banco de condensadores en la barra, fijo o regulando por escalones (RF-71, RF-72)."""
    o = ctx.obra
    barra = ctx.objeto('ElmTerm', o.barra)
    barra = _barra_con_tres_fases(ctx, barra)                                   # 081:RF-8, RF-9
    red = barra.GetParent()
    banco = red.CreateObject('ElmShnt', nombre_libre(red, 'ElmShnt', f'Banco_{o.barra}'))
    cub = barra.CreateObject('StaCubic', nombre_pf(f'Cub_{banco.loc_name}'))
    cub.obj_id, cub.obj_bus = banco, 0
    banco.shtype = SHUNT_C
    banco.ushnm = float(barra.uknom)
    # ``qcapn`` es la potencia de un escalón: la total es escalones × qcapn (spec 012,
    # ComCapo instala sus bancos igual en DIgSILENT real).
    banco.qcapn = o.q_kvar / 1000.0 / o.escalones
    banco.ncapx = banco.ncapa = o.escalones
    n_fases = fases_de_barra(barra)
    adaptar_banco(banco, n_fases)                          # 081:RF-68: queda como dice el aviso
    if n_fases < 3:
        ctx.fila.setdefault('avisos', []).append(f'{banco.loc_name}: {cifras_de_banco(o.q_kvar, float(barra.uknom), n_fases)}')
    banco.i_cont = 0                                       # escalones discretos
    if o.consigna_pu:                                      # RF-72
        banco.iswitch = 1
        banco.usetp_mn = o.consigna_pu - BANDA_TENSION_PU
        banco.usetp_mx = o.consigna_pu + BANDA_TENSION_PU
        _aviso_del_flujo(ctx, 'iopt_asht', 'los escalones de los condensadores')
    else:
        banco.iswitch = 0


def construir_reconectador(ctx) -> None:
    """Interruptor con protección y reenganche al principio del tramo, sin relé (RF-73).

    Lo que usan la confiabilidad y la ubicación de reconectadores de DIgSILENT son las
    marcas del interruptor (``rel_hasProt``, ``rel_hasRecl``; comprobado en DIgSILENT real
    con la spec 012). El relé con su bloque ``RelRecl`` no se crea: sin su ``TypRelay``,
    DIgSILENT no calcula el flujo («missing type», NA293, 2026-10-24), y ese tipo es de las
    protecciones (RF-73b).
    """
    o = ctx.obra
    cub, _barra = principio_del_tramo(ctx.elm, ctx.objeto('ElmLne', o.tramo))
    interruptor = next(iter(cub.GetContents('*.StaSwitch') or []), None)
    if interruptor is None:
        interruptor = cub.CreateObject('StaSwitch', nombre_pf(f'Reconectador_{o.tramo}'))
    else:
        # Un cubículo admite un solo interruptor: el que ya tenía pasa a reconectador.
        ctx.fila['avisos'].append(f'El principio del tramo {o.tramo} ya tenía el interruptor '
                                  f'{interruptor.loc_name}: pasa a ser el reconectador.')
    interruptor.aUsage, interruptor.on_off = 'cbk', 1
    interruptor.rel_hasProt, interruptor.rel_hasRecl = 1, 1


def construir_regulador(ctx) -> None:
    """Regulador intercalado al principio del tramo, con una barra nueva (RF-75, RF-76).

    El cubículo del tramo pasa de su barra a la nueva y el regulador queda entre las
    dos: partir la línea cambiaría su longitud y su trazado GPS (spec 010).
    """
    o = ctx.obra
    cub, origen = principio_del_tramo(ctx.elm, ctx.objeto('ElmLne', o.tramo))
    red = origen.GetParent()
    nueva = red.CreateObject('ElmTerm', nombre_libre(red, 'ElmTerm', f'{o.tramo}_REG'))
    nueva.uknom = origen.uknom
    for atributo in ('iUsage', 'GPSlat', 'GPSlon'):
        if getattr(origen, atributo, None) is not None:
            setattr(nueva, atributo, getattr(origen, atributo))
    if nueva.Move(cub) != 0:
        # 025:RF-76: grabando en una variación DIgSILENT no deja mover el cubículo (PN197 y
        # SI293, 2026-10-24); el tramo pasa a un cubículo nuevo de la barra nueva, por el
        # mismo lado, como conecta la línea la obra de enlace.
        # La API da un envoltorio nuevo en cada acceso: se compara por nombre completo.
        cabeza = getattr(ctx.elm, 'obj_id', None)
        if cabeza is not None and clave_pf(cabeza) == clave_pf(cub):
            # Vaciar el cubículo de la cabecera dejaría el alimentador sin su principio.
            raise RuntimeError(f'el tramo {o.tramo} sale de la cabecera: el regulador va en uno '
                               'posterior de la troncal')
        linea = ctx.objeto('ElmLne', o.tramo)
        lado = int(getattr(cub, 'obj_bus', 0) or 0)
        cub.obj_id = None
        nuevo = nueva.CreateObject('StaCubic', nombre_pf(f'Cub_{o.tramo}_REG'))
        nuevo.obj_id, nuevo.obj_bus = linea, lado
        conectado = getattr(nuevo, 'obj_id', None)
        if conectado is None or clave_pf(conectado) != clave_pf(linea):
            raise RuntimeError(f'DIgSILENT no dejó pasar el tramo {o.tramo} a la barra nueva')
    regulador = red.CreateObject('ElmVoltreg', nombre_libre(red, 'ElmVoltreg', f'Regulador_{o.tramo}'))
    regulador.typ_id = ctx.tipo('TypVoltreg', ctx.fila['tipo'])
    # Lado S en la barra de origen (la fuente), lado L en la nueva (el tramo).
    for barra, lado, nombre in ((origen, 0, 'CubS'), (nueva, 1, 'CubL')):
        c = barra.CreateObject('StaCubic', nombre_pf(f'{nombre}_{regulador.loc_name}'))
        c.obj_id, c.obj_bus = regulador, lado
    regulador.usetp = o.consigna_pu
    regulador.usp_low = o.consigna_pu - BANDA_TENSION_PU
    regulador.usp_up = o.consigna_pu + BANDA_TENSION_PU
    regulador.ntrcn, regulador.i_cont, regulador.nntap1 = 1, 0, 0
    _activar_en_el_flujo(ctx, 'iopt_at', 'las tomas', propios=(regulador,))


def construir_seccion(ctx) -> None:
    """El tipo de línea de la obra en cada tramo que lista la fila (RF-77, RF-78).

    Los tramos y el tipo (copiado a la tensión del alimentador si hacía falta, RF-79) los
    decidió la simulación; los que ya lo tenían no están en la fila.
    """
    for e in ctx.fila['elementos']:
        # Con toda la troncal, los tramos de cable llevan su propio tipo (016:RF-7).
        ctx.objeto('ElmLne', e['elemento']).typ_id = ctx.tipo('TypLne', e.get('tipo') or ctx.fila['tipo'])


def construir_terna(ctx) -> None:
    """Una terna más en cada tramo de la fila, con el mismo tipo (RF-80) o con el de la obra (042:RF-98).

    Se suma a lo que el tramo tiene en el caso donde se crea la obra, que ya incluye las
    obras anteriores activas allí (dos obras sobre el mismo tramo se suman, casos límite).
    Si la simulación decidió que el conductor cambia, la fila trae su tipo: el tramo pasa a él
    antes de sumar la terna, para que los dos circuitos sean iguales (usuario, 2026-11-07).
    """
    for e in ctx.fila['elementos']:
        linea = ctx.objeto('ElmLne', e['elemento'])
        if e.get('tipo'):
            linea.typ_id = ctx.tipo('TypLne', e['tipo'])
        linea.nlnum = int(getattr(linea, 'nlnum', 1) or 1) + 1
        _instalar_ternas(ctx.fila, linea, getattr(ctx.obra, 'configuracion', ''))


def _instalar_ternas(fila: dict, linea, configuracion: str = '') -> None:
    """Las ternas subterráneas de un tramo: su configuración y su capacidad (084:RF-12 a RF-15).

    ``fline`` es el factor de reducción del ``ElmLne``: el tipo sigue siendo el del catálogo y es la
    línea la que lleva la capacidad para esa instalación. Sin el dato del fabricante no se toca.
    """
    tipo = getattr(linea, 'typ_id', None)
    inst = instalacion(tipo=getattr(tipo, 'loc_name', '') or '', ternas=int(getattr(linea, 'nlnum', 1) or 1),
                       cable=bool(es_cable(linea)), perfil=datos_perfil(), configuracion=configuracion)
    if inst is None:
        return
    factor = factor_de_capacidad(inst, float(getattr(tipo, 'sline', 0) or 0) * 1000)
    if factor is not None:
        linea.fline = factor
    fila.setdefault('instalaciones', []).append({**inst, 'tramo': linea.loc_name, 'factor': factor})
    fila['avisos'] += [a for a in inst['avisos'] if a not in fila['avisos']]


def _trazados_de_la_red(app) -> list:
    """El trazado de cada línea calculable: la red de la que la SET nueva se aparta (084:RF-9)."""
    out = []
    for ln in app.GetCalcRelevantObjects('*.ElmLne') or []:
        puntos = trazado_de(ln) or tuple(p for p in (gps_de(getattr(getattr(ln, c, None), 'cterm', None))
                                                     for c in ('bus1', 'bus2')) if p is not None)
        if puntos:
            out.append((ln.loc_name, puntos))
    return out


def _ambos_flujos(app) -> dict:
    """El flujo equilibrado y el desequilibrado en el punto final; deja el modo y los resultados (084:RF-8).

    Una SET reubicada a mano solo quedó aceptada con los dos (2026-11-02). Con líneas de menos de tres
    fases ``flujo_de_carga`` obliga al desequilibrado (054:RF-7): se dice el modo que corrió de verdad.
    """
    ldf = app.GetFromStudyCase('ComLdf')
    inicial = getattr(ldf, 'iopt_net', 0)
    out = {}
    try:
        for nombre, modo in (('equilibrado', 0), ('desequilibrado', 1)):
            ldf.iopt_net = modo
            f = flujo_de_carga(app)
            out[nombre] = {'converge': f['converged'], 'vmin': f.get('vm_min'), 'vmax': f.get('vm_max'),
                           'modo': int(getattr(ldf, 'iopt_net', modo) or 0)}
    finally:
        ldf.iopt_net = inicial
    flujo_de_carga(app)
    return out


#: Clase de elemento → clase de su tipo, para los cambios de tipo de la migración.
TIPO_DE_ELEMENTO = {'ElmLne': 'TypLne', 'ElmTr2': 'TypTr2', 'ElmVoltreg': 'TypVoltreg'}


def _fuentes_en(barra) -> list:
    """Las redes externas (``ElmXnet``) conectadas a la barra."""
    return [c.obj_id for c in barra.GetContents('*.StaCubic') or []
            if getattr(c, 'obj_id', None) is not None and c.obj_id.GetClassName() == 'ElmXnet']


def construir_tension(ctx) -> None:
    """El alimentador entero a la tensión nueva, elemento a elemento (RF-81 a RF-86, RF-96
    a RF-103).

    Aplica exactamente lo que listó la simulación: ``uknom`` de las barras de media y de
    la cabecera, una copia de tipo a la tensión nueva para cada tipo de línea, de SED
    (solo la alta) y de regulador, y ``ushnm`` de los condensadores de media. No crea
    barras ni transformadores (RF-96) y solo toca lo del alimentador (RF-97). La fuente
    queda en su barra con su consigna en p.u. (RF-100, RF-101).

    No se usa ``ComFeedertool`` (plan, T15): con su tolerancia de tensión del 30 % no
    cambia el tipo de una línea si la tensión nueva está cerca, sus tipos nuevos no llevan
    el sufijo del conversor y el objeto de enlace que exige no es ``ComLink``.
    """
    destino = ctx.obra.kv_destino
    for e in ctx.fila['elementos']:
        elemento = ctx.objeto(e['clase'], e['elemento'])
        if e['clase'] == 'ElmTerm':
            elemento.uknom = destino
        elif e['clase'] == 'ElmShnt':
            elemento.ushnm = destino
        else:
            elemento.typ_id = ctx.tipo(TIPO_DE_ELEMENTO[e['clase']], e['tipo'])
    cabecera = cabecera_de(ctx.elm)
    fuentes = _fuentes_en(cabecera) if cabecera is not None else []
    if not fuentes:
        ctx.fila['avisos'].append('No hay ninguna red externa en la barra de cabecera: '
                                  'compruebe en DIgSILENT de dónde se alimenta.')
    for fuente in fuentes:                                              # RF-101
        pu = float(getattr(fuente, 'usetp', 1.0) or 1.0)
        ctx.fila['avisos'].append(
            f'La fuente {fuente.loc_name} queda en {cabecera.loc_name} con su consigna de '
            f'{pu:g} p.u., que a {destino:g} kV son {pu * destino:.3f} kV.')


def _limites(plan: dict):
    """Los de los estudios (011:RF-35): del perfil de empresa, con los que cambie el plan."""
    try:
        return limites_de_perfil().con(**{k: v for k, v in (plan.get('limites') or {}).items()
                                          if k in ('tension_min_pu', 'tension_max_pu',
                                                   'cargabilidad_max_pct')})
    except EstudiosError as exc:
        raise RuntimeError(str(exc)) from None


def _dentro(red, medida_flujo: dict, limites) -> tuple[list[str], dict]:
    """Tramos de la troncal con sus dos barras dentro de tensión y su carga bajo el límite (016:RF-26).

    Devuelve los tramos y, para avisar (RF-30, RF-32), la tensión mínima y la cargabilidad
    máxima de la troncal con su barra y su tramo.
    """
    u = dict(medida_flujo['barras'])
    carga = {n: c for n, _clase, c in medida_flujo['elementos']}
    por_nombre = red.topologia.por_nombre()
    dentro, peor_u, peor_c = [], None, None
    for nombre in red.troncal:
        tramo = por_nombre[nombre]
        tensiones = [(u[b], b) for b in (tramo.desde, tramo.hasta) if u.get(b) is not None]
        for v in tensiones:
            peor_u = v if peor_u is None or v[0] < peor_u[0] else peor_u
        c = carga.get(nombre)
        if c is not None:
            peor_c = (c, nombre) if peor_c is None or c > peor_c[0] else peor_c
        ok_u = len(tensiones) == 2 and all(limites.tension_min_pu <= v <= limites.tension_max_pu
                                           for v, _ in tensiones)
        if ok_u and (c is None or c < limites.cargabilidad_max_pct):
            dentro.append(nombre)
    return dentro, {'u': peor_u, 'carga': peor_c}


def _conexion_indicada(texto: str, red, tramos, minima, quien: str) -> Conexion:
    """La barra o el punto que indica el operador (016:RF-31): un punto, sobre su troncal."""
    punto = punto_indicado(texto)
    if punto is None:
        barra = red.topologia.barras.get(texto)
        if barra is None:
            raise RuntimeError(f'la barra {texto} no es del alimentador {quien}')
        return Conexion('', 0.0, barra.gps or (0.0, 0.0), 0.0, barra=texto)
    conexion = punto_en_troncal(red.topologia, tramos, punto, minima)
    if conexion is None:
        raise RuntimeError(f'ningún tramo de la troncal de {quien} tiene coordenadas')
    return conexion


def _barra_de(ctx, conexion: Conexion, f: str, lado: str):
    """La barra donde se engancha el enlace: la indicada, o la que deja partir el tramo (RF-29)."""
    elm = ctx.alims.elm[f]
    if not conexion.parte:
        barras = list(elm.GetObjs('ElmTerm'))
        cabecera = cabecera_de(elm)
        if cabecera is not None:
            barras.append(cabecera)
        hallada = next((b for b in barras if b.loc_name == conexion.barra), None)
        if hallada is None:
            raise RuntimeError(f'no está la barra {conexion.barra} en el alimentador {f}')
        return hallada
    linea = next((ln for ln in elm.GetObjs('ElmLne') if ln.loc_name == conexion.tramo), None)
    if linea is None:
        raise RuntimeError(f'no está el tramo {conexion.tramo} en el alimentador {f}')
    nombre = nombre_libre(linea.GetParent(), 'ElmTerm', f'ENLACE_{lado}_{feeder_short_name(f)}')
    barra, _ = partir_tramo(ctx.app, linea, conexion.fraccion, nombre, gps=conexion.gps)
    return barra


def _describir(conexion: Conexion) -> dict:
    return {'tramo': conexion.tramo, 'barra': conexion.barra, 'parte': conexion.parte,
            'fraccion': round(conexion.fraccion, 4), 'gps': list(conexion.gps)}


def _salida_de_digsilent(app, tope: int = 4) -> str:
    """Las últimas líneas de la ventana de salida de DIgSILENT, o nada si no se pueden leer."""
    try:
        lineas = [str(x).strip() for x in (app.GetOutputWindow().GetContent() or [])]
    except Exception:  # noqa: BLE001 - versiones o dobles sin ventana de salida
        return ''
    return ' | '.join(ln for ln in lineas[-tope:] if ln)


def _seccionador_del_enlace(app, cubiculos, nombre: str, fila: dict):
    """El seccionador abierto del enlace: del lado del que cede y, si DIgSILENT no lo crea allí,
    del lado del que recibe (016:RF-91).

    Pisco (2026-12-07, SI112 → SI213 a 22,9 kV): ``CreateObject`` devolvió ``None`` en el cubículo
    del lado de SI213 y la transferencia acababa en «'NoneType' object has no attribute 'aUsage'»,
    sin decir por qué. Un enlace normalmente abierto separa igual con el seccionador en cualquiera
    de sus dos extremos; si no se crea en ninguno, el error dice lo que respondió DIgSILENT.
    """
    for i, cub in ((1, cubiculos[1]), (0, cubiculos[0])):
        seccionador = cub.CreateObject('StaSwitch', nombre)
        if seccionador is not None:
            if i == 0:
                fila['avisos'].append(f'DIgSILENT no creó el seccionador {nombre} en {cubiculos[1].loc_name}: '
                                      f'queda abierto en el otro extremo del enlace, {cub.loc_name}.')
            return seccionador
    dice = _salida_de_digsilent(app)
    raise RuntimeError(f'DIgSILENT no creó el seccionador {nombre} en ninguno de los dos extremos del enlace'
                       + (f'; dice: {dice}' if dice else ''))


def construir_enlace(ctx) -> None:
    """Línea nueva entre dos alimentadores, abierta del lado del que cede (016:RF-26 a RF-43).

    El caso es «Con proyecto» y la variación de la obra ya graba. El flujo de antes del
    enlace decide los tramos de la troncal del que recibe donde puede engancharse (RF-26);
    los dos puntos los da ``troncal.extremos_del_enlace`` (RF-27, RF-28) o el operador
    (RF-31). Cada punto parte su tramo dentro de la variación, o usa la barra si está a
    menos de la distancia mínima (RF-20). La línea va en recta, con el trazado de sus dos
    extremos, y el seccionador del lado del que cede queda abierto: IN191 es de 10 kV y
    TA295 de 22,9 kV, y cerrado el flujo no converge (usuario, 2026-10-14). Nunca se cierra
    aquí (RF-62).
    """
    o, app, fila = ctx.obra, ctx.app, ctx.fila
    recibe, cede = ctx.red, ctx.redes.get(o.cede)
    if cede is None or cede.topologia is None or recibe.topologia is None:
        raise RuntimeError(f'no se leyó la red de {o.alimentador} o de {o.cede}')
    limites = _limites(ctx.plan)
    flujo = flujo_de_carga(app)
    candidatos, peor, medido = list(recibe.troncal), {}, None
    if flujo['converged']:
        medido = medida(ctx.elm)
        candidatos, peor = _dentro(recibe, medido, limites)
    elif not o.origen:
        raise RuntimeError(f'el flujo de «Con proyecto» no converge antes del enlace: no se sabe '
                           f'qué tramos de {o.alimentador} están dentro de los límites; indique '
                           f'el punto de origen')
    if not o.origen and not candidatos:                                    # RF-30
        u = peor.get('u') or (None, '?')
        c = peor.get('carga') or (None, '?')
        raise RuntimeError(
            f'ningún tramo de la troncal de {o.alimentador} está dentro de los límites '
            f'({limites.tension_min_pu:g} a {limites.tension_max_pu:g} p.u., '
            f'{limites.cargabilidad_max_pct:g} %): tensión mínima {u[0]} p.u. en {u[1]}, '
            f'cargabilidad máxima {c[0]} % en {c[1]}')
    minima = o.minima_m
    try:
        if o.origen:
            salida = _conexion_indicada(o.origen, recibe, recibe.troncal, minima, o.alimentador)
        if o.destino:
            llegada = _conexion_indicada(o.destino, cede, cede.troncal, minima, o.cede)
        if not o.origen and not o.destino:
            salida, llegada = extremos_del_enlace(recibe.topologia, candidatos, cede.topologia,
                                                  cede.troncal, minima)
        elif not o.destino:
            llegada = punto_en_troncal(cede.topologia, cede.troncal, salida.gps, minima)
        elif not o.origen:
            salida = punto_en_troncal(recibe.topologia, candidatos, llegada.gps, minima)
    except TroncalError as exc:                                                       # RF-33
        raise RuntimeError(f'{exc}: no se crea el enlace; indique los dos puntos') from None
    if salida is None or llegada is None:
        raise RuntimeError('ningún tramo de las troncales tiene coordenadas: no se crea el '
                           'enlace; indique los dos puntos')
    if o.origen and medido is not None:                                           # RF-32
        por_nombre = recibe.topologia.por_nombre()
        if salida.parte:
            fuera, donde = salida.tramo not in candidatos, f'el tramo {salida.tramo}'
            barras_punto = (por_nombre[salida.tramo].desde, por_nombre[salida.tramo].hasta)
        else:
            fuera = not any(salida.barra in (por_nombre[n].desde, por_nombre[n].hasta)
                            for n in candidatos)
            donde, barras_punto = f'la barra {salida.barra}', (salida.barra,)
        if fuera:
            u = dict(medido['barras'])
            carga = {n: c for n, _clase, c in medido['elementos']}
            tensiones = ', '.join(f'{b} {u[b]:.3f} p.u.' for b in barras_punto if u.get(b) is not None)
            cargabilidad = carga.get(salida.tramo) if salida.parte else None
            fila['avisos'].append(
                f'El origen que indica el operador, {donde}, está fuera de los límites '
                f'({tensiones or "sin tensión"}'
                f'{f", cargabilidad {cargabilidad:.1f} %" if cargabilidad is not None else ""}): '
                f'se usa igual.')

    origen = _barra_de(ctx, salida, o.alimentador, 'R')
    destino = _barra_de(ctx, llegada, o.cede, 'C')
    a = gps_de(origen) or salida.gps
    b = gps_de(destino) or llegada.gps
    # RF-81 a RF-87: por la vía, con sus curvas, si el perfil habilita un enrutador.
    ruta = ruta_por_vias(tuple(a), tuple(b), datos_perfil().get('vias'))
    fila['avisos'] += ruta.avisos
    largo_m = ruta.largo_m
    red = origen.GetParent()
    linea = red.CreateObject('ElmLne', nombre_libre(red, 'ElmLne', f'Enlace_{o.alimentador}_{o.cede}'))
    linea.typ_id = ctx.tipo('TypLne', fila['tipo'])                                  # RF-38
    linea.dline = max(largo_m / 1000.0, 1e-6)                                         # RF-34
    # Entre tensiones distintas DIgSILENT no calcula con la línea en servicio, aunque el
    # seccionador esté abierto («Line is connected between different voltage levels»,
    # IN191 + TA295, 2026-10-15): queda fuera de servicio hasta que una migración iguale
    # las tensiones y la ponga en servicio (RF-76).
    distinta = not math.isclose(float(getattr(origen, 'uknom', 0) or 0),
                                float(getattr(destino, 'uknom', 0) or 0), rel_tol=1e-3)
    linea.nlnum, linea.outserv = 1, int(distinta)
    if distinta:
        fila['avisos'].append(
            f'{origen.loc_name} ({origen.uknom:g} kV) y {destino.loc_name} ({destino.uknom:g} kV) '
            f'tienen tensiones distintas: la línea {linea.loc_name} queda fuera de servicio '
            f'hasta migrar la parte de {o.cede} que pasa.')
    linea.SetAttribute('GPScoords', [list(p) for p in ruta.puntos])                  # RF-35
    cubiculos = []
    for lado, (barra, cola) in enumerate(((origen, o.alimentador), (destino, o.cede))):
        cub = barra.CreateObject('StaCubic', nombre_pf(f'Cub_{linea.loc_name}_{cola}'))
        cub.obj_id, cub.obj_bus = linea, lado
        cubiculos.append(cub)
    seccionador = _seccionador_del_enlace(ctx.app, cubiculos, nombre_pf(f'SECC_{linea.loc_name}'), fila)
    seccionador.aUsage, seccionador.on_off = 'dct', 0                                # RF-36
    if int(getattr(seccionador, 'on_off', 1)) != 0:                                   # RF-43
        raise RuntimeError(f'el seccionador {seccionador.loc_name} no quedó abierto')
    fila['enlace'] = {**fila.get('enlace', {}), 'linea': linea.loc_name,
                      'seccionador': seccionador.loc_name, 'largo_m': round(largo_m, 1),
                      'trazado': ruta.resumen(),
                      'origen': {**_describir(salida), 'barra_final': origen.loc_name},
                      'destino': {**_describir(llegada), 'barra_final': destino.loc_name},
                      'candidatos': len(candidatos)}


def _tipo_a_tension(ctx, objeto, clase: str, campo: str, origen: float, destino: float):
    """La copia a la tensión de destino del tipo de ``objeto`` (011:RF-82, RF-83, RF-99).

    La que copió la obra por la simulación si está; si no (una mitad que dejó un enlace de
    la misma tanda, que la simulación no conocía), se copia aquí con el mismo nombre y las
    mismas reglas, una vez por tipo original.
    """
    base = getattr(objeto, 'typ_id', None)
    if base is None:
        raise RuntimeError(f'{objeto.loc_name} no tiene tipo: no se sabe a qué copiarlo')
    hecho = ctx.tipos.get((clase, base.loc_name))
    if hecho is not None:
        return hecho
    datos = datos_tipo(base)
    if datos.get(campo) is not None and math.isclose(float(datos[campo]), destino):
        return base
    copia, _reutiliza, aviso = copiar_tipo(
        ctx.app, base, nombre_copia(base.loc_name, kv=destino, kv_origen=origen),
        {**datos, campo: destino})
    if aviso:
        ctx.fila['avisos'].append(aviso)
    ctx.tipos[(clase, base.loc_name)] = copia
    return copia


def _cubiculos(app, linea) -> list:
    """Los cubículos de los extremos de ``linea``: ``bus1``/``bus2`` en DIgSILENT; sin ellos
    (el doble de las pruebas), los del proyecto que la apuntan."""
    if hasattr(linea, 'bus1'):
        return [c for c in (linea.bus1, getattr(linea, 'bus2', None)) if c is not None]
    proyecto = app.GetActiveProject()
    return [c for c in (proyecto.GetContents('*.StaCubic', 1) if proyecto else [])
            if getattr(c, 'obj_id', None) is linea]


def _barras_de(app, linea) -> set[str]:
    return {c.cterm.loc_name for c in _cubiculos(app, linea)
            if getattr(c, 'cterm', None) is not None}


def _kw_sin_alimentar(ctx, fuera: set[str]) -> float:
    """La demanda escrita de las barras que dejan de alimentarse y de la baja de sus SED (017:RF-42f)."""
    barras = set(fuera)
    for trafo in ctx.elm.GetObjs('ElmTr2'):
        if getattr(getattr(getattr(trafo, 'bushv', None), 'cterm', None), 'loc_name', None) in fuera:
            baja = getattr(getattr(getattr(trafo, 'buslv', None), 'cterm', None), 'loc_name', None)
            if baja:
                barras.add(baja)
    return sum(float(getattr(c, 'plini', 0.0) or 0.0) * escala_de_carga(c) * 1000.0
               for c in ctx.elm.GetObjs('ElmLod')
               if getattr(getattr(getattr(c, 'bus1', None), 'cterm', None), 'loc_name', None) in barras)


def construir_migracion_camino(ctx) -> None:
    """Solo el camino a la SED y las SED de sus barras, a la tensión de destino; se abren los ramales (017:RF-42, RF-42d).

    Se recalcula con la red de ahora, como la migración desde un nodo. Todo se comprueba antes de la primera escritura y
    se relee después: lo que lance una excepción aquí lo borra ``_grabar_una`` con su variación (RF-42e).
    """
    o, fila = ctx.obra, ctx.fila
    origen, destino = float(fila['kv_origen']), float(o.kv_destino)
    flujo_de_carga(ctx.app)
    cabecera = cabecera_de(ctx.elm)
    if cabecera is None:
        raise RuntimeError(f'el alimentador {o.alimentador} no dice su cabecera')
    try:
        camino = camino_y_ramales(leer_red(ctx.elm, cabecera), cabecera.loc_name, fila['hasta']['barra'])
    except TroncalError as exc:
        raise RuntimeError(str(exc)) from None
    dentro = set(camino.barras)
    barras = {b.loc_name: b for b in ctx.elm.GetObjs('ElmTerm')}
    barras[cabecera.loc_name] = cabecera
    lineas = {ln.loc_name: ln for ln in ctx.elm.GetObjs('ElmLne')}
    acopladores = {c.loc_name: c for c in ctx.elm.GetObjs('ElmCoup')}
    # 016:RF-90: la red leída también pasa por los equipos en serie; un ramal que empieza en uno se abre fuera de servicio.
    en_serie = {o.loc_name: (c, o) for c in ('ElmVoltreg', 'ElmZpu', 'ElmSind') for o in ctx.elm.GetObjs(c)}
    faltan = [n for n in camino.barras if n not in barras] + [n for n in camino.ramales
                                                              if n not in lineas and n not in acopladores and n not in en_serie]
    if faltan:
        raise RuntimeError(f'la red leída nombra elementos que el alimentador no devuelve: {", ".join(sorted(faltan))}')
    # Las copias de tipo antes de escribir: una que falte para aquí, sin haber cambiado ninguna tensión.
    tipos_lineas = [(lineas[n], _tipo_a_tension(ctx, lineas[n], 'TypLne', 'uline', origen, destino))
                    for n in camino.tramos if n in lineas]
    trafos = [tr for tr in ctx.elm.GetObjs('ElmTr2')
              if getattr(getattr(getattr(tr, 'bushv', None), 'cterm', None), 'loc_name', None) in dentro]
    tipos_trafos = [(tr, _tipo_a_tension(ctx, tr, 'TypTr2', 'utrn_h', origen, destino)) for tr in trafos]
    kw_fuera = _kw_sin_alimentar(ctx, set(camino.fuera))
    a_cambiar = [barras[n] for n in camino.barras if math.isclose(float(getattr(barras[n], 'uknom', 0) or 0), origen)]
    for barra in a_cambiar:
        barra.uknom = destino
    for objeto, tipo in tipos_lineas + tipos_trafos:
        objeto.typ_id = tipo
    for banco in ctx.elm.GetObjs('ElmShnt'):
        donde = getattr(getattr(getattr(banco, 'bus1', None), 'cterm', None), 'loc_name', None)
        if donde in dentro and math.isclose(float(getattr(banco, 'ushnm', 0) or 0), origen):
            banco.ushnm = destino
    for ramal in camino.ramales:
        # 042:RF-19, 081:RF-80: anotado antes de abrirlo, para volver a cerrarlo si la obra no llega a quedar.
        if ramal in lineas:
            abrir(ctx, 'ElmLne', lineas[ramal])
        elif ramal in acopladores:
            abrir(ctx, 'ElmCoup', acopladores[ramal])
        else:
            abrir(ctx, *en_serie[ramal])
    a_medias = ([b.loc_name for b in a_cambiar if not math.isclose(float(b.uknom), destino)]
                + [n for n in camino.ramales if (n in lineas and not int(lineas[n].outserv))
                   or (n in acopladores and int(acopladores[n].on_off))
                   or (n in en_serie and not int(en_serie[n][1].outserv))])
    if a_medias:
        raise RuntimeError(f'la migración no quedó entera, no se aplica: {", ".join(sorted(a_medias))}')
    reguladores = [r.loc_name for r in ctx.elm.GetObjs('ElmVoltreg')
                   if getattr(getattr(getattr(r, 'bus1', None), 'cterm', None), 'loc_name', None) in dentro]
    if reguladores:
        fila['avisos'].append(f'Los reguladores de la troncal no se cambian: {", ".join(sorted(reguladores))}; '
                              f'revíselos a {destino:g} kV.')
    parte = {'barras': len(camino.barras), 'tramos': len(tipos_lineas), 'seds': len(trafos), 'entrada': None,
             'ramales': list(camino.ramales), 'sin_alimentar': {**fila.get('parte', {}).get('sin_alimentar', {}),
                                                                'barras': len(camino.fuera), 'kw': round(kw_fuera, 1)}}
    fila['parte'] = parte
    PARTES_MIGRADAS[fila.get('variacion') or ''] = (frozenset(dentro), origen, destino)        # 016:RF-92
    if camino.ramales:
        fila['avisos'].append(f'Con los ramales abiertos salen del flujo {kw_fuera:.1f} kW de demanda escrita: la mejora de '
                              f'«Con proyecto» incluye esa baja, no es solo efecto de la migración.')


def _celda_nueva(ctx, nodo, nombre_salida: str, kv: float) -> None:
    """La salida nueva en la barra de la tensión de destino de la SET, y el alimentador sale por ella (042:RF-51).

    Con la barra de 10 kV compartida, cambiar su tensión pasaría también a los demás alimentadores; por eso una celda
    en la barra de 22,9 kV y no un cambio de la cabecera. El ``ElmFeeder`` conserva su nombre y queda en la celda nueva.
    """
    salida = next((b for b in ctx.app.GetCalcRelevantObjects('*.ElmTerm') if b.loc_name == nombre_salida), None)
    if salida is None or nodo is None:
        raise RuntimeError(f'sin la barra {nombre_salida} o sin el nodo para la celda nueva de {ctx.obra.alimentador}')
    red = salida.GetParent()
    celda = red.CreateObject('ElmCoup', nombre_libre(red, 'ElmCoup', nombre_pf(f'CELDA_{ctx.obra.alimentador}_{kv:g}kV')))
    celda.aUsage, celda.on_off = 'cbk', 1
    cubiculo = None
    for barra, lado in ((salida, 0), (nodo, 1)):
        c = barra.CreateObject('StaCubic', nombre_pf(f'Cub_{celda.loc_name}_{lado}'))
        c.obj_id, c.obj_bus = celda, lado
        cubiculo = cubiculo or c
    ctx.elm.obj_id = cubiculo
    ctx.fila['salida_nueva'] = {'celda': celda.loc_name, 'barra': salida.loc_name, 'nodo': nodo.loc_name}


#: IEC 60076-5, tabla 1, si el perfil no da la suya: hasta tantos MVA, tanta uk en %.
UK_IEC_HASTA_MVA = ((0.63, 4.0), (1.25, 5.0), (2.5, 6.0), (6.3, 7.0), (25.0, 10.0))


def _elevador_dedicado(ctx, cabecera, nodo, origen: float, destino: float) -> None:
    """El transformador solo para esta salida, de la barra compartida al primer nodo (042:RF-61).

    La barra sigue a su tensión para los demás alimentadores. El ``ElmFeeder`` sale por el lado de baja, en esa barra:
    orientado desde ahí, sigue viendo aguas abajo lo que pasó de tensión, con su nombre.
    """
    if cabecera is None or nodo is None:
        raise RuntimeError(f'sin cabecera o sin el nodo para el elevador de {ctx.obra.alimentador}')
    mva = float(ctx.obra.elevador_mva)
    cfg = (datos_perfil().get('planificacion') or {}).get('transformador_set') or {}
    equip = ctx.app.GetProjectFolder('equip') or ctx.proyecto
    tipo = equip.CreateObject('TypTr2', nombre_libre(equip, 'TypTr2', nombre_pf(f'TR_ELEVADOR_{mva:g}MVA_{origen:g}-{destino:g}kV')))
    tipo.strn, tipo.utrn_h, tipo.utrn_l = mva, destino, origen
    tipo.uktr = next((uk for hasta, uk in sorted(cfg.get('uk_pct_hasta_mva') or UK_IEC_HASTA_MVA) if mva <= float(hasta)),
                     UK_IEC_HASTA_MVA[-1][1])
    red = cabecera.GetParent()
    tr = red.CreateObject('ElmTr2', nombre_libre(red, 'ElmTr2', nombre_pf(f'TR_ELEVADOR_{ctx.obra.alimentador}')))
    tr.typ_id, tr.ntnum, tr.outserv, tr.nntap = tipo, 1, 0, 0
    alta = nodo.CreateObject('StaCubic', nombre_pf(f'Cub_{tr.loc_name}_alta'))
    alta.obj_id, alta.obj_bus = tr, 0
    baja = cabecera.CreateObject('StaCubic', nombre_pf(f'Cub_{tr.loc_name}_baja'))
    baja.obj_id, baja.obj_bus = tr, 1
    ctx.elm.obj_id = baja
    ctx.fila['elevador'] = {'transformador': tr.loc_name, 'mva': mva, 'barra': cabecera.loc_name, 'nodo': nodo.loc_name}


def _transformador_de_set(ctx, cabecera, nodo, destino: float) -> None:
    """042:RF-178: la SET sin barra de la tensión de destino recibe un transformador nuevo de su alta a esa tensión, con
    su barra de destino nueva, y la salida pasa por una celda en ella.

    Usuario (2026-12-12): «para migrar a 22,9 kV se debe considerar si la SET tiene barra de 22,9 kV; si no, proponer un
    trafo de 60/22,9 kV»; IC107 (Ica) salía con un elevador dedicado de 10/22,9 kV colgado de la barra de 10 kV, que
    carga todavía el transformador de 10 kV de la SET. La alta es la barra de esa tensión de la SET si el modelo la tiene
    (``barra_de_destino``); si la SET está modelada desde su media con una red externa, se crea la barra de alta con una
    red externa de los datos de la de cabecera, como en la SET nueva (``construir_set_nueva``). Las barras nuevas llevan
    el GPS de la cabecera: otro alimentador de la misma SET que pase después sale por una celda en la misma barra
    (042:RF-51) y no pone otro transformador.
    """
    if cabecera is None or nodo is None:
        raise RuntimeError(f'sin cabecera o sin el nodo para el transformador de la SET de {ctx.obra.alimentador}')
    media = _barra_de_set_a(ctx, cabecera, destino)
    _celda_nueva(ctx, nodo, media.loc_name, destino)


def _barra_de_set_a(ctx, cabecera, destino: float):
    """La barra nueva de ``destino`` kV de la SET de ``cabecera``, con su transformador nuevo desde la alta (042:RF-178).

    La comparten la migración con transformador de SET y la troncal nueva a otra tensión (118:RF-33: TM105 de Chincha,
    2026-12-15, con su celda en 22,9 kV mientras el alimentador sigue en 10 kV)."""
    o, app, fila = ctx.obra, ctx.app, ctx.fila
    alta_kv = float(o.kv_alta or 60.0)
    mva = float(o.transformador_set_mva)
    red = cabecera.GetParent()
    gps = gps_de(cabecera)
    base = nombre_pf(f'{red.loc_name}')
    creados = []

    def barra_nueva(kv: float, sufijo: str):
        barra = red.CreateObject('ElmTerm', nombre_libre(red, 'ElmTerm', nombre_pf(f'B_{base}_{sufijo}')))
        barra.uknom, barra.iUsage = kv, 0
        if gps:
            try:
                barra.SetAttribute('GPSlat', float(gps[0]))
                barra.SetAttribute('GPSlon', float(gps[1]))
            except Exception:  # noqa: BLE001, S110  # justificado: una versión sin GPS en la barra; la barra vale igual
                pass
        creados.append(barra.loc_name)
        return barra

    alta = barra_de_destino(app, cabecera, alta_kv)
    xnet_nueva = None
    if alta is None:
        fuentes = _fuentes_en(cabecera)
        if not fuentes:
            raise RuntimeError(f'la SET de {o.alimentador} no tiene barra de {alta_kv:g} kV ni red externa en su cabecera: '
                               'no se sabe con qué alimentar su transformador nuevo')
        alta = barra_nueva(alta_kv, f'{alta_kv:g}kV')
        xnet_nueva = red.CreateObject('ElmXnet', nombre_libre(red, 'ElmXnet', nombre_pf(f'Red_{base}_{alta_kv:g}kV')))
        for a in ATRIBUTOS_RED_EXTERNA:
            valor = getattr(fuentes[0], a, None)
            if valor is not None:
                try:
                    setattr(xnet_nueva, a, valor)
                except Exception:  # noqa: BLE001, S110  # justificado: un atributo que no tiene esta versión de DIgSILENT
                    pass
        xnet_nueva.bustp = 'SL'
        cub = alta.CreateObject('StaCubic', nombre_pf(f'Cub_{xnet_nueva.loc_name}'))
        cub.obj_id, cub.obj_bus = xnet_nueva, 0
    media = barra_nueva(destino, f'{destino:g}kV')
    cfg = (datos_perfil().get('planificacion') or {}).get('transformador_set') or {}
    equip = app.GetProjectFolder('equip') or ctx.proyecto
    tipo = equip.CreateObject('TypTr2', nombre_libre(equip, 'TypTr2', nombre_pf(f'TR_SET_{mva:g}MVA_{alta_kv:g}-{destino:g}kV')))
    tipo.strn, tipo.utrn_h, tipo.utrn_l = mva, alta_kv, destino
    tipo.uktr = _uk_del_perfil(mva, cfg)
    frecuencia = float(getattr(red, 'frnom', 0) or 0)
    if frecuencia:
        tipo.frnom = frecuencia
    tipo.itapch, tipo.tap_side = 1, 0
    tipo.dutap = float(cfg.get('toma_paso_pct') or 0.0)
    tipo.ntpmn, tipo.ntpmx, tipo.nntap0 = -int(cfg.get('tomas') or 0), int(cfg.get('tomas') or 0), 0
    tr = red.CreateObject('ElmTr2', nombre_libre(red, 'ElmTr2', nombre_pf(f'TR_{base}_{alta_kv:g}-{destino:g}kV')))
    tr.typ_id, tr.ntnum, tr.outserv, tr.nntap = tipo, 1, 0, 0
    # Como la SET nueva (042:RF-16): la media nueva a la consigna de la cabecera actual, con el cambiador regulando.
    fuentes = _fuentes_en(cabecera)
    consigna = float(getattr(fuentes[0], 'usetp', 0) or 1.0) if fuentes else 1.0
    for atributo, valor in (('ntrcn', 1), ('usetp', consigna)):
        try:
            setattr(tr, atributo, valor)
        except Exception:  # noqa: BLE001, S110  # justificado: un atributo que no tiene esta versión de DIgSILENT
            pass
    for barra, lado in ((alta, 0), (media, 1)):
        c = barra.CreateObject('StaCubic', nombre_pf(f'Cub{lado + 1}_{tr.loc_name}'))
        c.obj_id, c.obj_bus = tr, lado
    fila['transformador_set'] = {'transformador': tr.loc_name, 'mva': mva, 'kv_alta': alta_kv, 'kv_media': destino,
                                 'barra_alta': alta.loc_name, 'barra_media': media.loc_name, 'barras_nuevas': creados,
                                 'red_externa_nueva': xnet_nueva.loc_name if xnet_nueva is not None else None}
    if xnet_nueva is not None:
        fila['avisos'].append(f'La SET de {o.alimentador} está modelada desde su media: su barra de {alta_kv:g} kV se crea '
                              f'con una red externa de los datos de la de cabecera ({xnet_nueva.loc_name}).')
    return media


def barra_de_destino(app, cabecera, kv: float, radio_m: float = 500.0):
    """La barra principal a ``kv`` de la misma SET: la más cercana a la cabecera, por GPS (042:RF-51).

    Por posición y no por nombre: cada empresa llama a sus barras a su manera, y de la SET no hay otro dato común.
    """
    origen = gps_de(cabecera)
    if not origen:
        return None
    mejor, mejor_m = None, radio_m
    for barra in app.GetCalcRelevantObjects('*.ElmTerm'):
        if (int(getattr(barra, 'iUsage', 1) or 0) == 0 and abs(float(getattr(barra, 'uknom', 0) or 0) - kv) < 0.05 * kv
                and (punto := gps_de(barra))):
            metros = 111320.0 * math.hypot(punto[0] - origen[0], (punto[1] - origen[1]) * math.cos(math.radians(origen[0])))
            if metros <= mejor_m:
                mejor, mejor_m = barra, metros
    return mejor


def construir_migracion(ctx) -> None:
    """Lo que queda aguas abajo del nodo, a la tensión de destino (016:RF-54 a RF-58).

    El caso es «Con proyecto» y la variación de la obra ya graba. La parte que pasa se
    vuelve a calcular aquí, con la red de ahora: un enlace de la misma tanda pudo partir un
    tramo de esa parte, y la mitad nueva no estaba en la simulación (IN191 cede a TA295 y
    el enlace llega a su troncal, 2026-10-15). Cambian las barras de media, los tipos de
    las líneas y de las SED (solo la alta) y se abre el tramo que entra al nodo; nada más
    del alimentador (RF-57).
    """
    if ctx.obra.hasta:
        construir_migracion_camino(ctx)
        return
    o, fila = ctx.obra, ctx.fila
    origen, destino = float(fila['kv_origen']), float(o.kv_destino)
    # Un flujo antes de leer, como el enlace: sin él, el ElmFeeder no daba el nodo que
    # partió el enlace de la misma variación activa («no tiene camino cerrado desde su
    # cabecera»; IN191 + TA295, 2026-10-15, la simulación sí lo encontraba).
    flujo_de_carga(ctx.app)
    cabecera = cabecera_de(ctx.elm)
    if cabecera is None:
        raise RuntimeError(f'el alimentador {o.alimentador} no dice su cabecera')
    try:
        parte = aguas_abajo(leer_red(ctx.elm, cabecera), cabecera.loc_name, o.nodo)
    except TroncalError as exc:
        raise RuntimeError(str(exc)) from None
    dentro = set(parte.barras)
    planificados = {e['elemento'] for e in fila['elementos']}
    barras = {b.loc_name: b for b in ctx.elm.GetObjs('ElmTerm')}
    for nombre in parte.barras:                                                     # RF-55
        barra = barras.get(nombre)
        if barra is not None and math.isclose(float(getattr(barra, 'uknom', 0) or 0), origen):
            barra.uknom = destino
    lineas = {ln.loc_name: ln for ln in ctx.elm.GetObjs('ElmLne')}
    # Toda línea con sus dos barras en la parte que pasa, no solo los tramos del árbol:
    # los que cierran un anillo quedaban a 10 kV entre barras de 22,9 y el flujo no se
    # ejecutaba (IN191, SEC_1091_1059394 y SEC_1091_1059767, 2026-10-15).
    anillo = [n for n, ln in lineas.items() if n not in set(parte.tramos)
              and len(_barras_de(ctx.app, ln)) == 2 and _barras_de(ctx.app, ln) <= dentro]
    nuevos = []
    # 087:RF-32, RF-33: a un vecino de la misma tensión la parte solo cambia de alimentador: ni tipos ni tensiones.
    misma = math.isclose(origen, destino, rel_tol=1e-3)
    for nombre in list(parte.tramos) + anillo:                                      # RF-56
        linea = lineas.get(nombre)
        if linea is None or misma:
            continue                                     # un seccionador: no tiene tensión
        linea.typ_id = _tipo_a_tension(ctx, linea, 'TypLne', 'uline', origen, destino)
        if nombre not in planificados:
            nuevos.append(nombre)
    for trafo in ([] if misma else ctx.elm.GetObjs('ElmTr2')):                       # RF-54
        alta = getattr(getattr(getattr(trafo, 'bushv', None), 'cterm', None), 'loc_name', None)
        if alta in dentro:
            trafo.typ_id = _tipo_a_tension(ctx, trafo, 'TypTr2', 'utrn_h', origen, destino)
    entrada = parte.entrada                                                          # RF-58
    acopladores = {c.loc_name: c for c in ctx.elm.GetObjs('ElmCoup')}
    if o.salida or o.elevador_mva or o.transformador_set_mva:
        bancos = [s for s in ctx.elm.GetObjs('ElmShnt')
                  if getattr(getattr(getattr(s, 'bus1', None), 'cterm', None), 'loc_name', None) in dentro]
        if o.salida:
            _celda_nueva(ctx, barras.get(o.nodo), o.salida, destino)                 # 042:RF-51
        elif o.transformador_set_mva:
            _transformador_de_set(ctx, cabecera, barras.get(o.nodo), destino)        # 042:RF-178
        else:
            _elevador_dedicado(ctx, cabecera, barras.get(o.nodo), origen, destino)   # 042:RF-61
        for banco in bancos:
            banco.ushnm = destino
    # 081:RF-80: la transferencia y el traslado (087:RF-31) abrían la entrada sin anotarla: al cortarse la escalera en
    # Pisco (2026-11-07), nada la volvió a cerrar y «Con proyecto» quedó con 724 barras de media sin tensión.
    if entrada in lineas:
        # 098:RF-12: se abre la maniobra que ya tiene el tramo, como hace el operador (CA191 a CHN192, 2026-11-07);
        # solo un tramo sin ella (una migración pedida a mano, 016) sale de servicio, y se dice.
        cub = next((c for c in (getattr(lineas[entrada], 'bus1', None), getattr(lineas[entrada], 'bus2', None))
                    if c is not None and (c.GetContents('*.StaSwitch') or [])), None)
        if cub is not None:
            abrir(ctx, 'StaSwitch', (cub.GetContents('*.StaSwitch') or [])[0])
            if not misma:
                # 016:RF-95: entre dos tensiones el tramo de entrada queda con una barra a cada una, y DIgSILENT no
                # ejecuta el flujo aunque su seccionador esté abierto. Pisco (2026-12-07), SI112 → SI213: «SEC_1091_313552.
                # ElmLne: Nominal voltage differs by -56,33 % from bus voltage … Load flow calculation not executed».
                abrir(ctx, 'ElmLne', lineas[entrada])
        else:
            # 098:RF-68 (usuario, Chincha 2026-12-13): sin maniobra en la troncal se instala un seccionador nuevo en el
            # tramo que se abre, como haría la cuadrilla; el enlace queda cerrado en su punto de unión (más abajo).
            nuevo = None
            if o.seccionador_nuevo:
                cub_n = next((c for c in (getattr(lineas[entrada], 'bus1', None), getattr(lineas[entrada], 'bus2', None))
                              if c is not None), None)
                nuevo = cub_n.CreateObject('StaSwitch', nombre_pf(f'SECC_{entrada}')) if cub_n is not None else None
            if nuevo is not None:
                nuevo.on_off = 1
                try:
                    nuevo.aUsage = 'dct'                                   # seccionador (no interruptor)
                except Exception:  # noqa: BLE001, S110  # justificado: el uso es informativo; abrir es lo que cuenta
                    pass
                abrir(ctx, 'StaSwitch', nuevo)
                if not misma:
                    abrir(ctx, 'ElmLne', lineas[entrada])                    # 016:RF-95: entre dos tensiones
                fila['avisos'].append(f'{entrada} no tenía interruptor ni seccionador: se instala el seccionador '
                                      f'{nuevo.loc_name}, abierto, para separar la parte que pasa.')
            else:
                abrir(ctx, 'ElmLne', lineas[entrada])
                fila['avisos'].append(f'{entrada} no tiene interruptor ni seccionador: sale de servicio para separar la '
                                      'parte que pasa.')
    elif entrada in acopladores:
        abrir(ctx, 'ElmCoup', acopladores[entrada])
    if nuevos:
        fila['avisos'].append(f'La parte que pasa tiene tramos que no estaban en la simulación '
                              f'(los que partió un enlace o cierran un anillo): '
                              f'{", ".join(nuevos)}; pasan también a {destino:g} kV.')
    # RF-76, RF-80: el enlace que llega a la parte que pasa ya une barras de la misma
    # tensión; se pone en servicio y se cierra, porque esa parte solo se alimenta por él.
    # Fuera de servicio no la da GetCalcRelevantObjects: se busca en los datos de red, o en
    # el proyecto si no hay esa carpeta.
    donde = ctx.app.GetProjectFolder('netdat') or ctx.app.GetActiveProject()
    for linea in (donde.GetContents('Enlace_*.ElmLne', 1) if donde else []):
        cubiculos = _cubiculos(ctx.app, linea)
        barras = [getattr(c, 'cterm', None) for c in cubiculos]
        abierto = any(int(getattr(sw, 'on_off', 1)) == 0 for cub in cubiculos for sw in (cub.GetContents('*.StaSwitch') or []))
        # 087:RF-32: el de la misma tensión quedó en servicio con su seccionador abierto (016:RF-36): también se cierra.
        if (int(getattr(linea, 'outserv', 0)) or abierto) and any(b is not None and b.loc_name in dentro
                                                                   for b in barras)                 and all(b is not None and math.isclose(float(b.uknom), destino, rel_tol=1e-3) for b in barras):
            linea.outserv = 0
            # RF-80: la parte que pasa ya no cuelga de su alimentador (se abrió el tramo de
            # entrada) y sin el enlace cerrado quedaba sin servicio: 142 SED de IN191 en
            # «Con proyecto», y la transferencia no hallaba camino (2026-10-15).
            cerrados = []
            for cub in cubiculos:
                for sw in (cub.GetContents('*.StaSwitch') or []):
                    if int(getattr(sw, 'on_off', 1)) == 0:
                        sw.on_off = 1
                        cerrados.append(sw.loc_name)
            cuales = ', '.join(cerrados) or 'sin seccionador'
            fila['avisos'].append(f'El enlace {linea.loc_name} ya une barras de {destino:g} kV: '
                                  f'queda en servicio y cerrado ({cuales}); la parte que pasa '
                                  f'se alimenta por él.')
    otros = [] if o.salida or o.elevador_mva or o.transformador_set_mva else [
        s.loc_name for s in ctx.elm.GetObjs('ElmShnt') + ctx.elm.GetObjs('ElmVoltreg')
        if getattr(getattr(getattr(s, 'bus1', None), 'cterm', None), 'loc_name', None) in dentro]
    if otros:
        fila['avisos'].append(f'Los bancos y reguladores de la parte que pasa no se cambian: '
                              f'{", ".join(sorted(otros))}; revíselos a {destino:g} kV.')
    fila['parte'] = {**fila.get('parte', {}), 'barras': len(parte.barras),
                     'tramos': len([n for n in parte.tramos if n in lineas]),
                     'entrada': entrada}
    PARTES_MIGRADAS[fila.get('variacion') or ''] = (frozenset(dentro), origen, destino)        # 016:RF-92


def construir_consigna(ctx) -> None:
    """Consigna de la red externa de la cabecera (019:RF-12).

    Es dato de operación: queda en el escenario del caso activo al construir, que es
    «Con proyecto» porque la obra solo va allí; «Sin proyecto» conserva la suya.
    """
    cabecera = cabecera_de(ctx.elm)
    fuentes = _fuentes_en(cabecera) if cabecera is not None else []
    if not fuentes:
        raise RuntimeError(f'no hay red externa en la cabecera de {ctx.obra.alimentador}')
    # 098:RF-74: va al escenario, no a la variación: borrar la variante evaluada no la devuelve si no se anotó.
    anotar_valores(ctx, [('ElmXnet', fuente, 'usetp', float(ctx.obra.consigna_pu), None) for fuente in fuentes])


#: Atributos de la red externa de cabecera que se copian a la de la SET nueva (042:RF-5).
ATRIBUTOS_RED_EXTERNA = ('usetp', 'phiini', 'snss', 'snssmin', 'rntxn', 'rntxnmin', 'z2tz1', 'x0tx1',
                         'r0tx0', 'cmax', 'cmin')
#: Cuánto se acerca la SET nueva a la barra que peor queda en cada intento, y cuántos (042:RF-10).
ACERCAR = 0.35
INTENTOS_SET = 6


def _uk_del_perfil(mva: float, cfg: dict) -> float:
    """La uk de la tabla del perfil para esa potencia (IEC 60076-5, tabla 1)."""
    for hasta, uk in sorted(cfg.get('uk_pct_hasta_mva') or []):
        if mva <= float(hasta):
            return float(uk)
    raise RuntimeError(f'el perfil no da la uk de un transformador de {mva:g} MVA '
                       '(planificacion.transformador_set.uk_pct_hasta_mva)')


def _hacia(a: tuple[float, float], b: tuple[float, float], f: float) -> tuple[float, float]:
    return a[0] + f * (b[0] - a[0]), a[1] + f * (b[1] - a[1])


def validar_salida_set_existente(proyecto, origen, destino, tipo, nombre, circuitos, ruta) -> dict:
    """063:RF-36, RF-38: preflight de solo lectura, sin exigir etapa o escenario.

    Valida los objetos ya resueltos y la polilínea explícita antes de abrir cualquier
    etapa de obra. Devuelve metadatos JSON, con rutas completas; no devuelve objetos
    nativos ni consulta servicios de mapas. El caller verifica además las colisiones
    entre salidas del mismo lote, todavía no creadas.
    """
    if proyecto is None or proyecto.GetClassName() != 'IntPrj':
        raise ValueError('La salida requiere el objeto nativo del proyecto vinculado.')
    identidad = clave_pf(proyecto)
    for etiqueta, obj, clase in (('origen', origen, 'ElmTerm'), ('destino', destino, 'ElmTerm'),
                                 ('tipo', tipo, 'TypLne')):
        if obj is None or obj.GetClassName() != clase:
            raise ValueError(f'{etiqueta}: se requiere un objeto {clase} resuelto, no un nombre.')
        propietario = _proyecto_de(obj)
        if propietario is None or clave_pf(propietario) != identidad:
            raise ValueError(f'{etiqueta}: el objeto no pertenece al proyecto vinculado.')
    if clave_pf(origen) == clave_pf(destino):
        raise ValueError('Los terminales de origen y destino deben ser distintos.')
    tensiones = [float(getattr(obj, attr, 0) or 0) for obj, attr in
                 ((origen, 'uknom'), (destino, 'uknom'), (tipo, 'uline'))]
    if (any(not math.isfinite(kv) or kv < 1 for kv in tensiones)
            or any(not math.isclose(kv, tensiones[0], rel_tol=1e-4, abs_tol=.001) for kv in tensiones[1:])):
        raise ValueError('Las barras de media tensión y el tipo propio deben tener la misma tensión nominal.')
    if type(circuitos) is not int or circuitos < 1:
        raise ValueError('El número de circuitos requiere un entero positivo.')
    if not isinstance(nombre, str) or not nombre or nombre_pf(nombre) != nombre:
        raise ValueError('El nombre explícito de la salida debe cumplir el formato nativo de 40 caracteres.')
    if not isinstance(ruta, (list, tuple)) or len(ruta) < 2:
        raise ValueError('La salida necesita una ruta GPS explícita con al menos dos puntos.')
    puntos = []
    for p in ruta:
        if (not isinstance(p, (list, tuple)) or len(p) != 2
                or any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) for v in p)
                or not -90 <= p[0] <= 90 or not -180 <= p[1] <= 180):
            raise ValueError('La ruta contiene coordenadas GPS incompletas o no válidas.')
        puntos.append([float(p[0]), float(p[1])])
    gps_origen, gps_destino = gps_de(origen), gps_de(destino)
    if gps_origen is None or gps_destino is None:
        raise ValueError('Los dos terminales necesitan coordenadas nativas verificables.')
    errores_extremos = [distancia_m(gps_origen, puntos[0]), distancia_m(gps_destino, puntos[-1])]
    # Un metro cubre la serialización decimal del trazado; no desplaza ningún terminal.
    if any(e > 1. for e in errores_extremos):
        raise ValueError('Los extremos de la ruta explícita no coinciden con el GPS nativo de los terminales.')
    largo_m = sum(distancia_m(a, b) for a, b in zip(puntos, puntos[1:]))
    if not math.isfinite(largo_m) or largo_m <= 0:
        raise ValueError('La ruta no tiene longitud física positiva.')
    red = origen.GetParent()
    while red is not None and red.GetClassName() != 'ElmNet':
        red = red.GetParent()
    if red is None:
        raise ValueError('El terminal de origen no pertenece a una red ElmNet del proyecto.')
    for clase in ('ElmLne', 'ElmFeeder'):
        if any(obj.loc_name == nombre for obj in proyecto.GetContents(f'*.{clase}', 1)):
            raise ValueError(f'Ya existe {nombre}.{clase}; no se renombra ni reutiliza una salida anterior.')
    nombres_cubiculos = [nombre_pf(f'Cub_{i}_{nombre}') for i in (0, 1)]
    for barra, n in zip((origen, destino), nombres_cubiculos):
        if any(c.loc_name == n for c in barra.GetContents('*.StaCubic')):
            raise ValueError(f'Ya existe el cubículo {n}; no se modifica una conexión anterior.')
    return {'red': clave_pf(red), 'origen': clave_pf(origen), 'destino': clave_pf(destino),
            'tipo': clave_pf(tipo), 'tipo_nombre': tipo.loc_name, 'nombre': nombre,
            'circuitos': circuitos, 'kv': tensiones[0], 'GPScoords': puntos,
            'largo_m': largo_m, 'longitud_km': largo_m / 1000.,
            'GPS_origen': list(gps_origen), 'GPS_destino': list(gps_destino),
            'error_extremos_m': errores_extremos, 'nombres_cubiculos': nombres_cubiculos}


def construir_salida_set_existente(app, proyecto, origen, destino, tipo, nombre, circuitos, ruta) -> dict:
    """063:RF-36, RF-38: crea cuatro objetos en la etapa que ya abrió el caller.

    El caller mantiene la responsabilidad de revertir su etapa si falla la API.
    El constructor no activa nada ni toca la SET, sus coordenadas o sus tipos;
    repite el preflight para detectar colisiones aparecidas después de validar el lote.
    """
    if proyecto is None or proyecto.GetClassName() != 'IntPrj':
        raise ValueError('La salida requiere el objeto nativo del proyecto vinculado.')
    identidad = clave_pf(proyecto)
    activo = app.GetActiveProject()
    if activo is None or clave_pf(activo) != identidad:
        raise ValueError('El proyecto vinculado no es el proyecto activo.')
    etapa = app.GetRecordingStage()
    if etapa is None or _proyecto_de(etapa) is None or clave_pf(_proyecto_de(etapa)) != identidad:
        raise ValueError('El caller debe abrir una etapa propia del proyecto antes de construir la salida.')
    if app.GetActiveScenario() is not None:
        raise ValueError('El escenario debe estar inactivo para registrar la salida en su etapa propia.')
    datos = validar_salida_set_existente(proyecto, origen, destino, tipo, nombre, circuitos, ruta)
    red = origen.GetParent()
    while red.GetClassName() != 'ElmNet':
        red = red.GetParent()
    puntos, largo_m = datos['GPScoords'], datos['largo_m']

    linea = red.CreateObject('ElmLne', nombre)
    if linea is None:
        raise RuntimeError('La API no creó la línea de la salida.')
    linea.typ_id, linea.nlnum, linea.outserv = tipo, circuitos, 0
    linea.dline = largo_m / 1000.
    linea.SetAttribute('GPScoords', puntos)
    # 084:RF-12: una salida de dos o más ternas es una instalación como las demás.
    instalada: dict = {'avisos': []}
    _instalar_ternas(instalada, linea)
    cubiculos = []
    for lado, (barra, n) in enumerate(zip((origen, destino), datos['nombres_cubiculos'])):
        cub = barra.CreateObject('StaCubic', n)
        if cub is None:
            raise RuntimeError('La API no creó uno de los cubículos de la salida.')
        cub.obj_id, cub.obj_bus = linea, lado
        cubiculos.append(cub)
    feeder = red.CreateObject('ElmFeeder', nombre)
    if feeder is None:
        raise RuntimeError('La API no creó el alimentador de la salida.')
    feeder.obj_id, feeder.iorient = cubiculos[0], 0
    if (clave_pf(linea.typ_id) != clave_pf(tipo) or linea.nlnum != circuitos or linea.outserv != 0
            or not math.isclose(float(linea.dline), largo_m / 1000., rel_tol=1e-6)
            or linea.GetAttribute('GPScoords') != puntos
            or any(clave_pf(c.obj_id) != clave_pf(linea) or c.obj_bus != i
                   or clave_pf(c.cterm) != clave_pf(b)
                   for i, (c, b) in enumerate(zip(cubiculos, (origen, destino))))
            or clave_pf(feeder.obj_id) != clave_pf(cubiculos[0]) or feeder.iorient != 0):
        raise RuntimeError('La relectura inmediata de la salida no conserva sus datos y conexiones.')
    return {'linea': clave_pf(linea), 'nombre': linea.loc_name, 'feeder': clave_pf(feeder),
            'feeder_nombre': feeder.loc_name, 'cubiculos': [clave_pf(c) for c in cubiculos],
            'origen': clave_pf(origen), 'destino': clave_pf(destino), 'tipo': clave_pf(tipo),
            'tipo_nombre': tipo.loc_name, 'kv': datos['kv'], 'circuitos': circuitos,
            'instalaciones': instalada.get('instalaciones', []), 'avisos_ternas': instalada['avisos'],
            'longitud_km': float(linea.dline), 'largo_m': largo_m, 'GPScoords': puntos,
            'GPS_origen': datos['GPS_origen'], 'GPS_destino': datos['GPS_destino'],
            'error_extremos_m': datos['error_extremos_m'], 'etapa': clave_pf(etapa),
            'objetos_creados': [clave_pf(o) for o in (linea, *cubiculos, feeder)]}


#: 118:RF-51: vueltas de refuerzo por carga; cada una mide otra vez, porque al repartir la corriente cambia el flujo.
VUELTAS_REFUERZO = 3


def circuitos_para_carga(carga_pct: float, circuitos: int, limite_pct: float) -> int:
    """118:RF-51: los circuitos en paralelo que dejan un tramo en su límite de carga.

    La corriente se reparte por igual entre circuitos iguales, así que la carga de cada uno es la del tramo por
    ``circuitos / n``. TM102 de Chincha (2026-12-15): la SET nueva para una carga de 6,9 MW salía con un solo circuito
    del conductor de la troncal, al 110 %, y la escalera la proponía igual en cada vuelta."""
    n = max(int(circuitos or 1), 1)
    if not limite_pct or carga_pct <= limite_pct:
        return n
    return max(n + 1, math.ceil(n * float(carga_pct) / float(limite_pct)))


def _reforzar_por_carga(app, lineas_set, limite_pct: float, fila: dict) -> list[dict]:
    """118:RF-51: los tramos de la SET nueva y de la rama que pasa a ella que quedan sobre el límite, con los circuitos
    que piden, medidos otra vez; antes la SET solo se juzgaba por la tensión y quedaba sobrecargada."""
    hechos: dict[str, dict] = {}
    for _ in range(VUELTAS_REFUERZO):
        flujo = flujo_de_carga(app)
        if not flujo.get('converged'):
            break
        cambio = False
        for ln in lineas_set:
            carga = _resultado(ln, 'c:loading')
            antes = int(getattr(ln, 'nlnum', 1) or 1)
            n = circuitos_para_carga(carga or 0.0, antes, limite_pct)
            if n != antes:
                ln.nlnum = n
                cambio = True
                previo = hechos.get(ln.loc_name, {'circuitos_antes': antes, 'carga_antes_pct': round(float(carga), 1)})
                hechos[ln.loc_name] = {**previo, 'circuitos': n}
        if not cambio:
            break
    if hechos:
        flujo_de_carga(app)
        for nombre, h in hechos.items():
            ln = next(x for x in lineas_set if x.loc_name == nombre)
            h['carga_pct'] = _resultado(ln, 'c:loading')
        fila['avisos'].append('Tramos de la SET nueva reforzados por carga: ' + '; '.join(
            f"{k} de {h['circuitos_antes']} a {h['circuitos']} circuitos ({h['carga_antes_pct']:.1f} % antes)"
            for k, h in hechos.items()) + '.')
    return [{'tramo': k, **h} for k, h in hechos.items()]


def _red_de(obj):
    """La red (``ElmNet``) que contiene el objeto, por encima de su subestación si está en una; sin ella, su carpeta."""
    padre = primero = obj.GetParent()
    while padre is not None:
        if padre.GetClassName() == 'ElmNet':
            return padre
        padre = padre.GetParent() if hasattr(padre, 'GetParent') else None
    return primero


def _tipo_de_la_entrada(linea):
    """118:RF-61: el conductor del tramo de entrada de la rama, que ya llevaba lo mismo que la línea nueva; ``None`` si no
    es una línea trifásica. El más largo de la troncal de NA203 (Nasca, 2026-12-16) era el de 70 mm² de la cola: al 114 %."""
    tipo = getattr(linea, 'typ_id', None)
    return tipo if tipo is not None and fases_de_tipo(tipo) == 3 else None


def cargar_set_nueva(app, fila: dict) -> None:
    """118:RF-58: la carga del transformador de la SET nueva y de sus líneas con el caso completo, del último flujo.

    Se mide aquí y no al construirla: la obra se graba con las cargas nuevas apartadas (``_apartar_cargas_nuevas``) y la
    SET de Nasca (2026-12-16) decía 23,9 % cuando con sus cargas queda al 68 %."""
    s = fila.get('set_nueva') or {}
    nombres = {n['transformador'] for n in s.get('niveles') or ()}
    if not nombres:
        return
    cargas = [_resultado(t, 'c:loading') for t in app.GetCalcRelevantObjects('*.ElmTr2') or [] if t.loc_name in nombres]
    carga = s['carga_pct'] = max((c for c in cargas if c is not None), default=None)
    tope = s.get('carga_max_pct')
    if tope and (carga is None or carga > tope):
        s['cumple'] = False
        fila['avisos'].append(f'El transformador de la SET nueva queda al {"?" if carga is None else f"{carga:.1f}"} %, '
                              f'sobre el máximo pedido de {tope:g} %: pase menos carga a la SET.')
    nuevas = {x['linea']: x for x in s.get('alimentadores_nuevos') or ()}
    for ln in app.GetCalcRelevantObjects('*.ElmLne') or []:
        if ln.loc_name in nuevas and (c := _resultado(ln, 'c:loading')) is not None:
            nuevas[ln.loc_name]['carga_pct'] = c
            if c > float(s.get('limite_lineas_pct') or 100.0):
                s['cumple'] = False
                fila['avisos'].append(f'{ln.loc_name} queda al {c:.1f} %: pide otro conductor o más circuitos.')


def construir_set_nueva(ctx) -> None:
    """SET nueva con su transformador y las ramas que pasan a ella (042:RF-5, RF-6, RF-10, RF-11).

    Barras de alta y de media en el punto, red externa con los datos de la de cabecera
    (usuario, 2026-10-31: «red externa con datos de la SET actual»), transformador del módulo
    PIT con la uk de la norma, y por rama una línea desde la barra de media hasta su nodo, su
    tramo de entrada abierto y un ``ElmFeeder`` nuevo. Después, mientras alguna barra de media
    quede fuera de los límites, la SET se acerca a la que peor queda y se recalculan las líneas.

    118:RF-57: con ``punto_fijo`` el punto es el del operador y se mide solo ahí (la SET que ordenó el 2026-12-16 con sus
    coordenadas: es su terreno). 118:RF-58: con ``carga_max_pct``, un transformador por encima no cumple y se dice.
    """
    o, app, fila = ctx.obra, ctx.app, ctx.fila
    punto = punto_indicado(o.destino)
    cabecera = cabecera_de(ctx.elm)
    fuentes = _fuentes_en(cabecera) if cabecera is not None else []
    if not fuentes:
        raise RuntimeError(f'no hay red externa en la cabecera de {o.alimentador}: no se sabe con qué '
                           'datos alimentar la SET nueva')
    cfg = (datos_perfil().get('planificacion') or {}).get('transformador_set') or {}
    # 084:RF-9: antes de crear nada, para que la SET no se aparte de sus propias salidas.
    cfg_sitio = sitio_set.parametros(datos_perfil())
    trazados = _trazados_de_la_red(app)
    punto_inicial = punto
    red = cabecera.GetParent()
    kv_mt = float(cabecera.uknom)
    # 052:RF-19: con el nombre que da el operador («SET BOREALIS» → SET_BOREALIS_AT, TR_SET_BOREALIS…).
    base = nombre_pf(getattr(o, 'nombre_set', '') or 'SET_NUEVA')
    # 118:RF-60: la SET nueva es una subestación propia de la red, no parte de la SET de la cabecera: la que ordenó el
    # operador (Nasca, 2026-12-16) quedaba dentro de la SET existente, sin símbolo en el diagrama.
    malla = _red_de(cabecera)
    red = malla.CreateObject('ElmSubstat', nombre_libre(malla, 'ElmSubstat', base))
    at = red.CreateObject('ElmTerm', nombre_libre(red, 'ElmTerm', f'{base}_AT'))
    mt = red.CreateObject('ElmTerm', nombre_libre(red, 'ElmTerm', f'{base}_MT'))
    at.uknom, at.iUsage, mt.uknom, mt.iUsage = float(o.kv_alta), 0, kv_mt, 0
    xnet = red.CreateObject('ElmXnet', nombre_libre(red, 'ElmXnet', f'Red_{base}'))
    copiados = []
    for a in ATRIBUTOS_RED_EXTERNA:
        valor = getattr(fuentes[0], a, None)
        if valor is not None:
            try:
                setattr(xnet, a, valor)
                copiados.append(a)
            except Exception:  # noqa: BLE001, S110 - un atributo que no tiene esta versión
                pass
    xnet.bustp = 'SL'
    cub = at.CreateObject('StaCubic', nombre_pf('Cub_Red_SET_NUEVA'))
    cub.obj_id, cub.obj_bus = xnet, 0
    equip = app.GetProjectFolder('equip') or ctx.proyecto
    tipo_tr = equip.CreateObject('TypTr2', nombre_libre(
        equip, 'TypTr2', nombre_pf(f'TR_SET_NUEVA_{o.mva:g}MVA_{o.kv_alta:g}-{kv_mt:g}kV')))
    tipo_tr.strn, tipo_tr.utrn_h, tipo_tr.utrn_l = float(o.mva), float(o.kv_alta), kv_mt
    tipo_tr.uktr = _uk_del_perfil(float(o.mva), cfg)
    frecuencia = float(getattr(malla, 'frnom', 0) or 0)
    if frecuencia:
        tipo_tr.frnom = frecuencia
    tipo_tr.itapch, tipo_tr.tap_side = 1, 0
    tipo_tr.dutap = float(cfg.get('toma_paso_pct') or 0.0)
    tipo_tr.ntpmn, tipo_tr.ntpmx, tipo_tr.nntap0 = -int(cfg.get('tomas') or 0), int(cfg.get('tomas') or 0), 0
    tr = red.CreateObject('ElmTr2', nombre_libre(red, 'ElmTr2', f'TR_{base}'))
    # 042:RF-14: n transformadores iguales en paralelo son un ElmTr2 con ntnum = n (cada uno con
    # la uk de su potencia); NA293 + NA295 pedían 45,5 MVA y el mayor módulo era de 40.
    tr.typ_id, tr.ntnum, tr.outserv, tr.nntap = tipo_tr, int(getattr(o, 'unidades', None) or 1), 0, 0
    # 042:RF-16: la media de la SET nueva a la consigna de la cabecera actual, con el cambiador en
    # carga regulando y, para el flujo del caso aunque no ajuste tomas, en la toma que la deja ahí.
    # Sin regular, la red externa en 60 kV con la consigna copiada dejaba la media baja y 15 barras
    # de NA293 + NA295 bajo 0,95 p.u. con la SET BOREALIS en su mejor punto (2026-11-01).
    consigna = float(getattr(fuentes[0], 'usetp', 0) or 1.0)
    regula = {}
    for atributo, valor in (('ntrcn', 1), ('usetp', consigna)):
        try:
            setattr(tr, atributo, valor)
            regula[atributo] = valor
        except Exception:  # noqa: BLE001, S110 - un atributo que no tiene esta versión
            pass
    _aviso_del_flujo(ctx, 'iopt_at', 'las tomas')
    for barra, lado, nombre in ((at, 0, 'Cub1_TR_SET_NUEVA'), (mt, 1, 'Cub2_TR_SET_NUEVA')):
        c = barra.CreateObject('StaCubic', nombre_pf(nombre))
        c.obj_id, c.obj_bus = tr, lado
    # 042:RF-20: una barra de media por tensión, cada una con su transformador desde la alta.
    medias = {round(kv_mt, 1): mt}
    transformadores = [tr]
    niveles = [{'kv': kv_mt, 'barra': mt.loc_name, 'transformador': tr.loc_name}]

    def media_de(kv: float):
        if round(kv, 1) in medias:
            return medias[round(kv, 1)]
        barra = red.CreateObject('ElmTerm', nombre_libre(red, 'ElmTerm', nombre_pf(f'{base}_MT_{kv:g}kV')))
        barra.uknom, barra.iUsage = kv, 0
        tipo = equip.CreateObject('TypTr2', nombre_libre(
            equip, 'TypTr2', nombre_pf(f'TR_SET_NUEVA_{o.mva:g}MVA_{o.kv_alta:g}-{kv:g}kV')))
        tipo.strn, tipo.utrn_h, tipo.utrn_l, tipo.uktr = float(o.mva), float(o.kv_alta), kv, tipo_tr.uktr
        if frecuencia:
            tipo.frnom = frecuencia
        tipo.itapch, tipo.tap_side, tipo.dutap = 1, 0, tipo_tr.dutap
        tipo.ntpmn, tipo.ntpmx, tipo.nntap0 = tipo_tr.ntpmn, tipo_tr.ntpmx, 0
        otro = red.CreateObject('ElmTr2', nombre_libre(red, 'ElmTr2', nombre_pf(f'TR_{base}_{kv:g}kV')))
        otro.typ_id, otro.ntnum, otro.outserv, otro.nntap = tipo, tr.ntnum, 0, 0
        for atributo, valor in regula.items():
            setattr(otro, atributo, valor)
        for b, lado in ((at, 0), (barra, 1)):
            c = b.CreateObject('StaCubic', nombre_pf(f'Cub{lado + 1}_{otro.loc_name}'))
            c.obj_id, c.obj_bus = otro, lado
        medias[round(kv, 1)] = barra
        transformadores.append(otro)
        niveles.append({'kv': kv, 'barra': barra.loc_name, 'transformador': otro.loc_name})
        return barra

    lineas = []
    for texto in o.ramas:
        alim, nodo, conexion = rama_de_set(texto)                                      # 118:RF-59
        elm = ctx.alims.elm.get(alim) if ctx.alims is not None else None
        rama_red = ctx.redes.get(alim)
        if elm is None or rama_red is None or rama_red.topologia is None:
            raise RuntimeError(f'no se leyó el alimentador {alim} de la rama {texto}')
        barras = {b.loc_name: b for b in elm.GetObjs('ElmTerm')}
        for n in dict.fromkeys((nodo, conexion)):
            if n not in barras:
                raise RuntimeError(f'el nodo {n} no está en {alim}')
        parte = aguas_abajo(rama_red.topologia, rama_red.cabecera, nodo)
        if conexion != nodo and conexion not in parte.barras:
            raise RuntimeError(f'la barra {conexion} no está en la rama de {nodo} de {alim}')
        lineas_f = {ln.loc_name: ln for ln in elm.GetObjs('ElmLne')}
        acopladores = {c.loc_name: c for c in elm.GetObjs('ElmCoup')}
        if parte.entrada in lineas_f:
            abrir(ctx, 'ElmLne', lineas_f[parte.entrada])                               # 042:RF-19, 081:RF-80
        elif parte.entrada in acopladores:
            abrir(ctx, 'ElmCoup', acopladores[parte.entrada])
        tipo = (ctx.tipo('TypLne', o.tipo.nombre) if o.tipo is not None else
                _tipo_de_la_entrada(lineas_f.get(parte.entrada)) or tipo_de_la_troncal(rama_red.troncal, lineas_f))
        if tipo is None:
            raise RuntimeError(f'sin tipo de línea para el alimentador nuevo hasta {nodo}: indíquelo')
        linea = malla.CreateObject('ElmLne', nombre_libre(malla, 'ElmLne', nombre_pf(f'SETN_{alim}_{nodo}')))
        linea.typ_id, linea.nlnum, linea.outserv = tipo, 1, 0
        salida_mt = media_de(float(getattr(barras[conexion], 'uknom', 0) or kv_mt))         # 042:RF-20
        for barra, lado in ((salida_mt, 0), (barras[conexion], 1)):
            c = barra.CreateObject('StaCubic', nombre_pf(f'Cub_{linea.loc_name}_{lado}'))
            c.obj_id, c.obj_bus = linea, lado
            if lado == 0:
                salida = c
        # 042:RF-146: la salida es una celda con su interruptor, como la del expreso (087:RF-35); sin él la línea nueva
        # quedaba unida a la barra sin nada que la maniobre ni la proteja.
        interruptor = salida.CreateObject('StaSwitch', nombre_pf(f'CB_{linea.loc_name}'))
        if interruptor is None:
            dice = _salida_de_digsilent(app)
            raise RuntimeError(f'DIgSILENT no creó el interruptor de la salida {linea.loc_name}'
                               + (f'; dice: {dice}' if dice else ''))
        interruptor.aUsage, interruptor.on_off = 'cbk', 1
        carpeta = carpeta_de_alimentadores(app, malla)                                   # 118:RF-60
        nuevo = carpeta.CreateObject('ElmFeeder', nombre_libre(carpeta, 'ElmFeeder', nombre_pf(f'SETN_{alim}_{nodo}')))
        nuevo.obj_id, nuevo.iorient = salida, 0
        # 118:RF-51: los tramos de la rama que pasa a la SET, para vigilar su carga con la SET puesta.
        dentro = set(parte.barras)
        rama = [lineas_f[t.nombre] for t in rama_red.topologia.tramos or ()
                if t.nombre in lineas_f and t.desde in dentro and t.hasta in dentro]
        lineas.append({'linea': linea, 'nodo': barras[conexion], 'abre_en': nodo, 'alimentador': alim, 'entrada': parte.entrada,
                       'feeder': nuevo.loc_name, 'rama': rama})

    def situar(p: tuple[float, float]) -> None:
        for b in (red, at, *medias.values()):
            b.GPSlat, b.GPSlon = p
        for x in lineas:
            fin = gps_de(x['nodo']) or p
            ruta = ruta_por_vias(tuple(p), tuple(fin), datos_perfil().get('vias'))
            x['linea'].dline = max(ruta.largo_m / 1000.0, 1e-6)
            x['linea'].SetAttribute('GPScoords', [list(q) for q in ruta.puntos])
            x['largo_m'] = ruta.largo_m

    limites = _limites(ctx.plan)
    tomas = int(cfg.get('tomas') or 0)

    def medir() -> tuple[dict, list]:
        # 042:RF-144: si no converge, lo que dice DIgSILENT. SI112 de Pisco (2026-12-07) quedó en «no converge» sin
        # ningún motivo y la SET nueva se dejó inactiva sin saber por qué.
        flujo = flujo_de_carga_con_mensajes(app)
        if not flujo['converged'] and regula.get('ntrcn') and _lazo_externo(flujo):
            # 042:RF-147: SI112 de Pisco (2026-12-07): «Outer loop did not converge» en los seis puntos probados. El
            # lazo externo es el de las tomas; la SET nueva pasa a toma fija (la que deja la media en la consigna, RF-16)
            # y se mide otra vez. Lo dice el aviso: nada cambia en silencio.
            for t in transformadores:
                t.ntrcn = 0
            regula['ntrcn'] = 0
            fila['avisos'].append('El lazo externo de DIgSILENT no convergía con el cambiador de la SET nueva '
                                  'regulando: queda con toma fija, ajustada a la consigna.')
            flujo = flujo_de_carga_con_mensajes(app)
        fuera = []
        if flujo['converged']:
            for b in app.GetCalcRelevantObjects('*.ElmTerm'):
                u = u_minima_de_fases(b) if float(getattr(b, 'uknom', 0) or 0) >= 1.0 else None
                if u is not None and not limites.tension_min_pu <= u <= limites.tension_max_pu:
                    fuera.append((u, b))
        return flujo, fuera

    def u_media() -> float | None:
        return u_minima_de_fases(mt)

    def ajustar_toma() -> None:
        """RF-16: la toma fija que deja la media más cerca de la consigna, con la pendiente medida."""
        tr.nntap = 0
        if not tomas or not medir()[0]['converged'] or (u0 := u_media()) is None:
            return
        tr.nntap = 1
        u1 = u_media() if medir()[0]['converged'] else None
        tr.nntap = 0
        if u1 is None or abs(u1 - u0) < 1e-6:
            return
        tr.nntap = max(-tomas, min(tomas, round((consigna - u0) / (u1 - u0))))

    def clave(x: dict) -> tuple:
        return (bool(x['converge']), -int(x['fuera']), float(x['vmin'] or 0.0))

    fijo = bool(getattr(o, 'punto_fijo', False))                                      # 118:RF-57
    intentos, mejor, paso = [], None, ACERCAR
    for _n in range(1 if fijo else INTENTOS_SET):                                     # RF-10
        # 084:RF-9: acercarse a la barra que cae es acercarse a la red: cada punto se aparta antes de medirlo.
        if cfg_sitio.retiro_m is not None and not fijo:
            punto = sitio_set.apartar(punto, trazados, cfg_sitio.calles, cfg_sitio.retiro_m) or punto
        situar(punto)
        ajustar_toma()
        flujo, fuera = medir()
        intento = {'lat': punto[0], 'lon': punto[1], 'converge': flujo['converged'], 'fuera': len(fuera),
                   'vmin': flujo.get('vm_min'), 'vmin_barra': flujo.get('vm_min_bus'),
                   'toma': int(getattr(tr, 'nntap', 0) or 0),
                   'u_media': u_media() if flujo['converged'] else None}
        if not flujo['converged']:
            intento['mensajes'] = list(flujo.get('mensajes') or [])
        intentos.append(intento)
        peor = min(fuera, key=lambda x: x[0])[1] if fuera else None
        if not flujo['converged'] and lineas:
            # 042:RF-144: sin converger no hay barra «fuera» a la que acercarse; antes se paraba en el primer punto
            # (SI112, 2026-12-07). Se acerca al nodo de la rama que recibe, como el expreso que sí convergía.
            peor = lineas[0]['nodo']
        if mejor is None or clave(intento) > clave(mejor['intento']):
            mejor = {'intento': intento, 'punto': punto, 'peor': peor}
        else:
            paso /= 2                  # empeoró: se vuelve al mejor y se acerca la mitad (2026-11-01)
        if flujo['converged'] and not fuera:
            break
        destino = gps_de(mejor['peor']) if mejor['peor'] is not None else None
        if destino is None:
            break
        punto = _hacia(mejor['punto'], destino, paso)
    # El punto que queda es el mejor probado: antes quedaba el último, sin medir, y en NA293 +
    # NA295 la SET BOREALIS acabó a 18 km de las cargas con 460 barras fuera (2026-11-01).
    punto, elegido = mejor['punto'], mejor['intento']
    if elegido is not intentos[-1]:
        situar(punto)
        tr.nntap = elegido['toma']
        flujo_de_carga(app)
    reforzadas = _reforzar_por_carga(app, [ln for x in lineas for ln in (x['linea'], *x['rama'])],
                                     float(limites.cargabilidad_max_pct), fila)          # 118:RF-51
    flujos_finales = _ambos_flujos(app)                                               # 084:RF-8
    sitio = sitio_set.revisar(punto, trazados, cfg_sitio)
    sitio.update(movido=not sitio_set.mismo_punto(punto, punto_inicial),
                 original={'lat': punto_inicial[0], 'lon': punto_inicial[1]})
    sitio['frase'] = sitio_set.frase(sitio)
    fila['avisos'] += [a for a in sitio['avisos'] if a not in fila['avisos']]
    no_convergen = [k for k, v in flujos_finales.items() if not v['converge']]
    if no_convergen:
        dice = (elegido.get('mensajes') or [])[-3:]
        fila['avisos'].append(f'En el punto final no converge el flujo {" ni el ".join(no_convergen)}'
                              + (f'; DIgSILENT dice: {" | ".join(dice)}' if dice else '') + '.')
    cumple = bool(elegido['converge'] and not elegido['fuera'] and not no_convergen)
    if not cumple and fijo:
        fila['avisos'].append(f'En el punto que indicó el operador quedan {elegido["fuera"]} barras de media fuera de '
                              f'{limites.tension_min_pu:g} a {limites.tension_max_pu:g} p.u.; la SET no se mueve.')
    elif not cumple:
        fila['avisos'].append(f'Ningún punto de los {len(intentos)} probados deja todas las barras de media '
                              f'entre {limites.tension_min_pu:g} y {limites.tension_max_pu:g} p.u.; queda el '
                              f'mejor, con {elegido["fuera"]} fuera.')
    fila['set_nueva'] = {**fila.get('set_nueva', {}), 'lat': punto[0], 'lon': punto[1], 'cumple': cumple,
                         'toma': elegido['toma'], 'u_media': elegido['u_media'], 'consigna_pu': consigna,
                         'regula': regula, 'sitio': sitio, 'punto_fijo': fijo,
                         'carga_max_pct': getattr(o, 'carga_max_pct', None), 'limite_lineas_pct': float(limites.cargabilidad_max_pct),
                         'flujos_en_punto': {'lat': punto[0], 'lon': punto[1], **flujos_finales},
                         'intentos': intentos, 'transformador': tr.loc_name, 'tipo_transformador': tipo_tr.loc_name,
                         'uk_pct': tipo_tr.uktr, 'red_externa': xnet.loc_name, 'copiado_de': fuentes[0].loc_name,
                         'niveles': niveles, 'reforzadas': reforzadas,                       # 118:RF-51
                         'atributos_copiados': copiados,
                         'alimentadores_nuevos': [{k: x[k] for k in ('alimentador', 'entrada', 'abre_en', 'feeder', 'largo_m')}
                                                  | {'linea': x['linea'].loc_name, 'nodo': x['nodo'].loc_name}
                                                  for x in lineas]}


def construir_expreso(ctx) -> None:
    """Alimentador expreso desde la barra de media de la SET del alimentador (042:RF-22).

    Por rama: una línea de la cabecera hasta el nodo, por las vías, con el tipo de la troncal (o el de la obra),
    su tramo de entrada abierto y un ``ElmFeeder`` nuevo. La zona no justifica una SET nueva.
    """
    hechos = []
    for texto in ctx.obra.ramas:
        alim, _, nodo = texto.partition('/')
        elm = ctx.alims.elm.get(alim) if ctx.alims is not None else None
        rama_red = ctx.redes.get(alim)
        if elm is None or rama_red is None or rama_red.topologia is None:
            raise RuntimeError(f'no se leyó el alimentador {alim} de la rama {texto}')
        cabecera = cabecera_de(elm)
        barras = {b.loc_name: b for b in elm.GetObjs('ElmTerm')}
        if cabecera is None or nodo not in barras:
            raise RuntimeError(f'{alim}: sin cabecera o sin el nodo {nodo}')
        parte = aguas_abajo(rama_red.topologia, rama_red.cabecera, nodo)
        lineas_f = {ln.loc_name: ln for ln in elm.GetObjs('ElmLne')}
        acopladores = {c.loc_name: c for c in elm.GetObjs('ElmCoup')}
        # 042:RF-183: la rama pasa entera y sola al alimentador nuevo. Se abre su entrada y también cualquier otro tramo
        # cerrado que la una con el resto del alimentador viejo (un lazo, un enlace normalmente cerrado): con él, las SED
        # trasladadas seguirían conectadas por los dos lados. Cada apertura queda registrada para restituirla (081:RF-80),
        # y se relee: lo que no quede abierto para la obra.
        uniones = uniones_con_el_resto(rama_red.topologia.tramos, parte.barras, parte.entrada)
        abiertos = []
        for nombre_t in [x for x in [parte.entrada, *uniones] if x]:
            if nombre_t in lineas_f:
                abrir(ctx, 'ElmLne', lineas_f[nombre_t])                                # 042:RF-19, 081:RF-80
                abierto = int(getattr(lineas_f[nombre_t], 'outserv', 0) or 0) == 1
            elif nombre_t in acopladores:
                abrir(ctx, 'ElmCoup', acopladores[nombre_t])
                abierto = int(getattr(acopladores[nombre_t], 'on_off', 1)) == 0
            else:
                abierto = False
            if not abierto:
                raise RuntimeError(f'{alim}: no se pudo abrir {nombre_t} para separar la rama de {nodo} del alimentador '
                                   'viejo: quedaría con doble conexión')                     # 042:RF-183
            abiertos.append(nombre_t)
        tipo = (ctx.tipo('TypLne', ctx.obra.tipo.nombre) if ctx.obra.tipo is not None else
                tipo_de_la_troncal(rama_red.troncal, lineas_f))                          # 042:RF-180
        if tipo is None:
            raise RuntimeError(f'sin tipo de línea para el alimentador expreso hasta {nodo}: indíquelo')
        # 118:RF-33: la troncal nueva a otra tensión sale de la barra de esa tensión de la SET (la que ya tenga o una
        # nueva con su transformador), y la rama que pasa cambia de tensión como en la migración (016:RF-54 a RF-56):
        # sus barras de media, sus tramos y la alta de sus SED. El alimentador viejo sigue en la suya.
        salida_barra = cabecera
        origen_kv = float(getattr(cabecera, 'uknom', 0) or 0)
        destino_kv = float(ctx.obra.kv_destino or 0)
        if destino_kv and not _misma_tension(origen_kv, destino_kv):
            salida_barra = barra_de_destino(ctx.app, cabecera, destino_kv) or _barra_de_set_a(ctx, cabecera, destino_kv)
            # La parte que pasa, recorrida en el modelo con la entrada ya abierta (042:RF-187), no la topología leída
            # antes: en TM105 (2026-12-15) esa no tenía el extremo de la troncal, y SEC_1091_963057/963059/963061 y
            # el banco BC_CAL_TM105_1 quedaron a 10 kV entre barras de 22,9: «Nominal voltage differs by -56,33 %».
            medias = [b for b in recorrido_desde(barras[nodo], tope=cabecera)['barras']
                      if clave_pf(b) != clave_pf(cabecera) and _misma_tension(getattr(b, 'uknom', 0), origen_kv)]
            dentro_kv = {b.loc_name for b in medias}
            for b in medias:
                b.uknom = destino_kv
            for ln in ctx.app.GetCalcRelevantObjects('*.ElmLne') or []:
                if len(_barras_de(ctx.app, ln)) == 2 and _barras_de(ctx.app, ln) <= dentro_kv \
                        and ln.loc_name not in abiertos:
                    ln.typ_id = _tipo_a_tension(ctx, ln, 'TypLne', 'uline', origen_kv, destino_kv)
            for trafo in ctx.app.GetCalcRelevantObjects('*.ElmTr2') or []:
                if _barra_del_lado(trafo, 'bushv') in dentro_kv:
                    trafo.typ_id = _tipo_a_tension(ctx, trafo, 'TypTr2', 'utrn_h', origen_kv, destino_kv)
            for banco in ctx.app.GetCalcRelevantObjects('*.ElmShnt') or []:
                if _barra_del_lado(banco, 'bus1') in dentro_kv:
                    banco.ushnm = destino_kv
            # El tipo de la troncal, copiado a la tensión de destino igual que los de la rama.
            tipo = _tipo_a_tension(ctx, SimpleNamespace(typ_id=tipo, loc_name=tipo.loc_name), 'TypLne', 'uline',
                                   origen_kv, destino_kv)
            # La entrada, entre dos tensiones, ya la dejó fuera de servicio ``abrir`` más arriba, anotada para
            # restituirla (016:RF-95, 081:RF-80).
        red = salida_barra.GetParent()
        linea = red.CreateObject('ElmLne', nombre_libre(red, 'ElmLne', nombre_pf(f'EXP_{alim}_{nodo}')))
        linea.typ_id, linea.nlnum, linea.outserv = tipo, 1, 0
        cabecera = salida_barra
        for barra, lado in ((cabecera, 0), (barras[nodo], 1)):
            c = barra.CreateObject('StaCubic', nombre_pf(f'Cub_{linea.loc_name}_{lado}'))
            c.obj_id, c.obj_bus = linea, lado
            if lado == 0:
                salida = c
        # 087:RF-35: la salida nueva es una celda: su interruptor en el cubículo de la barra de la SET.
        interruptor = salida.CreateObject('StaSwitch', nombre_pf(f'CB_{linea.loc_name}'))
        interruptor.aUsage, interruptor.on_off = 'cbk', 1
        inicio, fin = gps_de(cabecera), gps_de(barras[nodo])
        largo_m = 0.0
        if inicio and fin:
            ruta = ruta_por_vias(tuple(inicio), tuple(fin), datos_perfil().get('vias'))
            largo_m = ruta.largo_m
            linea.SetAttribute('GPScoords', [list(q) for q in ruta.puntos])
        linea.dline = max(largo_m / 1000.0, 1e-3)
        carpeta = carpeta_de_alimentadores(ctx.app, red)                                 # 118:RF-60
        nuevo = carpeta.CreateObject('ElmFeeder', nombre_libre(carpeta, 'ElmFeeder', nombre_pf(f'EXP_{alim}_{nodo}')))
        nuevo.obj_id, nuevo.iorient = salida, 0
        # 042:RF-182: antes de medir, que esté bien modelado: un extremo suelto o una rama que no pasa no la ve el flujo.
        kv_barra = getattr(cabecera, 'uknom', None)
        # Las SED y cargas que pasan, por su conexión a las barras de la rama (no depende de que DIgSILENT ya haya
        # recorrido el ``ElmFeeder`` nuevo, que recién creado puede volver vacío).
        dentro = set(parte.barras)
        seds_rama = [tr for tr in elm.GetObjs('ElmTr2') or [] if _barra_del_lado(tr, 'bushv') in dentro]
        baja = {_barra_del_lado(tr, 'buslv') for tr in seds_rama} - {None}
        cargas_n = sum(1 for ld in elm.GetObjs('ElmLod') or [] if _barra_del_lado(ld, 'bus1') in dentro | baja)
        # 042:RF-187: lo que alimenta de verdad el expreso, recorrido en el modelo desde su llegada por lo que conduce, sin
        # pasar por la barra de la SET. Antes se pedía al ``ElmFeeder`` recién creado, que vuelve vacío hasta que DIgSILENT
        # rehace la topología, y entonces se comparaba la rama consigo misma: en SM218 (Ica, 2026-12-13) no podía fallar.
        otras_cabeceras = {}
        for f_otro in carpeta.GetContents('*.ElmFeeder') or []:
            b_otro = cabecera_de(f_otro)
            if b_otro is not None and clave_pf(f_otro) != clave_pf(nuevo) and b_otro.loc_name != cabecera.loc_name:
                otras_cabeceras[b_otro.loc_name] = f_otro.loc_name
        recorrido = recorrido_desde(barras[nodo], tope=cabecera)
        halladas = [t.loc_name for t in recorrido['barras'] if clave_pf(t) != clave_pf(cabecera) and (
                    not kv_barra or abs(float(getattr(t, 'uknom', 0) or 0) - float(kv_barra)) < 0.1 * float(kv_barra))]
        llega_a = sorted({otras_cabeceras[t.loc_name] for t in recorrido['barras'] if t.loc_name in otras_cabeceras})
        # Las barras del alimentador viejo: una de ellas alcanzada fuera de la rama es doble conexión; las que no son de él
        # (la barra propia de una carga nueva) son del expreso.
        conocidas = {b for t in rama_red.topologia.tramos or () for b in (t.desde, t.hasta)}
        # Cada extremo, releído del modelo: la barra que tiene un cubículo con la línea nueva en ese lado.
        extremos = [next((b.loc_name for b in (cabecera, barras[nodo])
                          if any(clave_pf(getattr(c, 'obj_id', None) or b) == clave_pf(linea)
                                 and int(getattr(c, 'obj_bus', -1)) == lado
                                 for c in b.GetContents('*.StaCubic') or [])), None) for lado in (0, 1)]
        fallos = fallos_fisicos_del_expreso(
            extremos=extremos, esperados=[cabecera.loc_name, nodo], interruptor_cerrado=int(interruptor.on_off) == 1,
            kv_tipo=getattr(tipo, 'uline', None), kv_barra=kv_barra, fases_tipo=getattr(tipo, 'nlnph', None),
            barras_rama=parte.barras, barras_halladas=halladas, barras_conocidas=conocidas,
            otras_cabeceras=llega_a)
        if fallos:
            raise RuntimeError(f"alimentador expreso hasta {nodo} mal modelado: {'; '.join(fallos)}")
        seds = len(seds_rama)
        # 042:RF-187: lo que el recorrido halló conectado, que es lo que DIgSILENT calculará con el expreso.
        seds_r, cargas_r = len(recorrido['seds']), len(recorrido['cargas'])
        if (seds_r, cargas_r) != (seds, cargas_n):
            print(f'  expreso hasta {nodo}: la topología leída da {seds} SED y {cargas_n} cargas; conectadas en el '
                  f'modelo, {seds_r} y {cargas_r}', flush=True)
        seds, cargas_n = seds_r, cargas_r
        print(f'  expreso {linea.loc_name}: {extremos[0]} → {extremos[1]}, {getattr(tipo, "loc_name", "")}, '
              f'{len(parte.barras)} barras de media, {seds} SED y {cargas_n} cargas; abiertos {", ".join(abiertos)}'
              + (f' ({len(uniones)} para que la rama no quede con doble conexión)' if uniones else ''),
              flush=True)  # 042:RF-182, RF-183
        # 087:RF-34: la salida, el trazado y la llegada, georreferenciados.
        hechos.append({'alimentador': alim, 'nodo': nodo, 'entrada': parte.entrada, 'linea': linea.loc_name,
                       'tipo': getattr(tipo, 'loc_name', None),                              # 042:RF-181
                       'verificado': {'barras': len(parte.barras), 'seds': seds, 'cargas': cargas_n,  # 042:RF-182
                                      'abiertos': abiertos, 'uniones_abiertas': uniones},             # 042:RF-183
                       'feeder': nuevo.loc_name, 'largo_m': largo_m, 'desde': cabecera.loc_name,
                       'celda': {'barra': cabecera.loc_name, 'interruptor': interruptor.loc_name},
                       'salida_gps': list(inicio) if inicio else None, 'llegada_gps': list(fin) if fin else None,
                       'trazado': [list(q) for q in ruta.puntos] if inicio and fin else []})
    ctx.fila['expreso'] = {'alimentadores_nuevos': hechos}
    # 042:RF-19, 118:RF-33: abrir la entrada y las uniones es del escenario, como en la transferencia: sin guardarlo, al
    # reactivar el caso la rama volvía a estar unida al alimentador viejo. TM105 (2026-12-15): el escenario se tuvo que
    # guardar a mano para conservar la apertura de la entrada de la troncal en 22,9 kV.
    escenario = ctx.app.GetActiveScenario() if hasattr(ctx.app, 'GetActiveScenario') else None
    if escenario is not None and not ctx.plan.get('evaluando'):
        escenario.Save()


def _barra_del_lado(obj, lado: str):
    """El nombre de la barra del extremo ``lado`` (``bus1``, ``bushv``…) de un elemento, o ``None``."""
    return getattr(getattr(getattr(obj, lado, None), 'cterm', None), 'loc_name', None)


def uniones_con_el_resto(tramos, barras_rama, entrada) -> list[str]:
    """042:RF-183: los tramos cerrados que unen la rama trasladada con el resto del alimentador, aparte de su entrada.

    Usuario (Ica, 2026-12-13): una SED que pasa a la troncal nueva no puede seguir conectada por el alimentador viejo: con
    un lazo o un enlace cerrado, la rama quedaría alimentada por los dos lados."""
    dentro = set(barras_rama)
    return sorted({t.nombre for t in tramos or () if getattr(t, 'cerrado', True) and t.nombre != entrada
                   and (t.desde in dentro) != (t.hasta in dentro)})


def recorrido_desde(inicio, *, tope=None, maximo: int = 50000) -> dict[str, list]:
    """042:RF-187: las barras, SED y cargas conectadas a ``inicio`` en el modelo, por lo que conduce.

    Un elemento conduce si está en servicio, si es un acoplador cerrado y si ningún interruptor de sus cubículos está
    abierto. ``tope`` (la barra de la SET) se alcanza pero no se cruza: por ella se llegaría a toda la red. Es lo que
    calculará DIgSILENT con el expreso puesto, sin depender del ``ElmFeeder`` recién creado."""
    lados = ('bus1', 'bus2', 'bushv', 'busmv', 'buslv')

    def abierto(cub) -> bool:
        return any(not int(getattr(sw, 'on_off', 1)) for sw in (cub.GetContents('*.StaSwitch') or []))

    # Por ``clave_pf`` y no por ``id()`` ni ``is``: DIgSILENT da un envoltorio nuevo en cada acceso y Python reutiliza el
    # ``id`` del que se descarta. Ica (2026-12-13): con ``id()``, la troncal de SM218 desde 10441 «no llevaba» 363 de sus
    # 366 barras y la barra de la SET no se reconocía como tope; el doble de las pruebas reutiliza el objeto y no lo veía.
    clave_tope = clave_pf(tope) if tope is not None else None
    visto, cola, barras, seds, cargas, elementos = {clave_pf(inicio)}, [inicio], [inicio], [], [], set()
    while cola and len(barras) < maximo:
        t = cola.pop()
        if clave_tope is not None and clave_pf(t) == clave_tope:
            continue
        for o in t.GetConnectedElements() or []:
            if o is None or clave_pf(o) in elementos:
                continue
            elementos.add(clave_pf(o))
            if int(getattr(o, 'outserv', 0) or 0):
                continue
            clase = o.GetClassName()
            if clase == 'ElmCoup' and not int(getattr(o, 'on_off', 1)):
                continue
            cubs = [c for c in (getattr(o, lado, None) for lado in lados) if c is not None]
            if any(abierto(c) for c in cubs):
                continue
            if clase == 'ElmLod':
                cargas.append(o)
            elif clase == 'ElmTr2':
                seds.append(o)
            for c in cubs:
                otra = getattr(c, 'cterm', None)
                if otra is not None and clave_pf(otra) not in visto:
                    visto.add(clave_pf(otra))
                    barras.append(otra)
                    cola.append(otra)
    return {'barras': barras, 'seds': seds, 'cargas': cargas}


def fallos_fisicos_del_expreso(*, extremos, esperados, interruptor_cerrado: bool, kv_tipo, kv_barra, fases_tipo,
                               barras_rama, barras_halladas, entrada_abierta: bool = True,
                               uniones: tuple | list = (), barras_conocidas=None,
                               otras_cabeceras: tuple | list = ()) -> list[str]:
    """042:RF-182: lo que está mal modelado en el alimentador expreso recién construido, antes de medirlo; ``[]`` si nada.

    Usuario (Ica, 2026-12-13): la troncal nueva desde la celda tiene que estar bien modelada en DIgSILENT, conectada a
    las SED y los tramos de su rama, sin fallos físicos. Un extremo suelto o una rama que no pasa al alimentador nuevo
    no los ve el flujo: las barras sin tensión no cuentan como fuera de norma."""
    fallos = []
    if not entrada_abierta:
        fallos.append('el tramo de entrada de la rama sigue cerrado: la rama queda conectada a los dos alimentadores')
    if uniones:
        fallos.append(f"la rama sigue unida al alimentador viejo por {len(uniones)} tramos cerrados "
                      f"({', '.join(list(uniones)[:5])}): doble conexión")                       # 042:RF-183
    if tuple(extremos) != tuple(esperados):
        fallos.append(f"la línea une {' y '.join(str(e) for e in extremos)}, no {' y '.join(str(e) for e in esperados)}")
    if not interruptor_cerrado:
        fallos.append('el interruptor de la celda está abierto')
    if kv_tipo and kv_barra and abs(float(kv_tipo) - float(kv_barra)) > 0.1 * float(kv_barra):
        fallos.append(f'el conductor es de {float(kv_tipo):.1f} kV y la barra de {float(kv_barra):.1f} kV')
    if fases_tipo is not None and int(fases_tipo) != 3:
        fallos.append(f'el conductor tiene {int(fases_tipo)} fases, no 3')
    if otras_cabeceras:
        fallos.append(f"la rama llega a la cabecera de {', '.join(otras_cabeceras)}: doble alimentación")  # 042:RF-187
    rama, halladas = set(barras_rama), set(barras_halladas)
    faltan, sobran = sorted(rama - halladas), halladas - rama
    if barras_conocidas is not None:
        sobran &= set(barras_conocidas)       # 042:RF-187: la barra propia de una carga nueva no es del viejo
    sobran = sorted(sobran)
    if faltan:
        fallos.append(f"{len(faltan)} barras de la rama no pasan al alimentador nuevo ({', '.join(faltan[:5])})")
    if sobran:
        fallos.append(f"{len(sobran)} barras de fuera de la rama entran en el alimentador nuevo ({', '.join(sobran[:5])})")
    return fallos


def tipo_de_la_troncal(troncal, lineas: dict):
    """042:RF-180: el tipo de línea del alimentador expreso, sin uno indicado: el que más longitud suma en la troncal.

    Ica (2026-12-13): el expreso tomaba el tipo del primer tramo de la troncal de SM218, la salida de la celda (31 m de
    cable de 70 mm², N207003D), para una línea de unos 15 km; la troncal es de AAAC 120 mm² (AA12003D) en casi toda su
    longitud. ``None`` si ningún tramo de la troncal tiene tipo."""
    largo: dict[str, float] = {}
    tipos: dict[str, Any] = {}
    for nombre in troncal or ():
        ln = lineas.get(nombre)
        tipo = getattr(ln, 'typ_id', None)
        if tipo is None:
            continue
        # La API devuelve otro envoltorio del mismo tipo en cada lectura: se agrupa por su ruta, no por el objeto.
        lleno = getattr(tipo, 'GetFullName', None)
        clave = str(lleno() if callable(lleno) else getattr(tipo, 'loc_name', id(tipo)))
        tipos[clave] = tipo
        largo[clave] = largo.get(clave, 0.0) + float(getattr(ln, 'dline', 0.0) or 0.0)
    if not largo:
        return None
    return tipos[max(largo, key=lambda k: largo[k])]


def barra_trifasica_aguas_arriba(camino, fases: dict, validas) -> str | None:
    """042:RF-122: la primera barra trifásica de ``validas`` (las que existen sin las cargas nuevas) subiendo por el
    camino eléctrico desde la carga hacia la cabecera; ``None`` si no hay ninguna.

    LL202 (2026-11-30): la escalera midió «bancos 2×450 kvar» en la barra 12884, que lleva dos fases; al evaluar el banco
    se adaptó a dos fases y cumplía (0,952 p.u.), al aplicarlo se llevó a una trifásica a 3,3 km y la carga quedó a
    0,9489. Lo que se evalúa tiene que ser lo que se aplica: un banco trifásico, en una barra trifásica."""
    for tramo in reversed(list(camino or [])):
        for b in (tramo.get('hasta'), tramo.get('desde')):
            if b and b in validas and int(fases.get(b) or 0) >= 3:
                return str(b)
    return None


def extremo_de_conexion(extremos, sed: str) -> str | None:
    """042:RF-119: el extremo de la línea de enlace ``LNE_<sed>`` que es de la red, no de la SED de la carga.

    LL202 (2026-11-30): el operador llevó a mano la carga nueva SEN0001 de la barra 12703, a 8,7 km, a un nodo nuevo
    (``Terminal``) a mitad de un tramo trifásico; la escalera la seguía midiendo en 12703 porque leía la barra del
    registro del espacio. Lo que cuenta es dónde entra hoy su línea de enlace."""
    propios = (str(sed), f'NODE_{sed}')
    for nombre in extremos:
        if nombre and not any(str(nombre).startswith(p) for p in propios):
            return str(nombre)
    return None


def conexiones_reales(app, cargas_sed: dict) -> dict[str, str]:
    """042:RF-119: ``{barra del registro: barra donde entra hoy la línea de enlace de su SED}``, solo las que cambiaron."""
    if not cargas_sed:
        return {}
    lineas = {ln.loc_name: ln for ln in app.GetCalcRelevantObjects('*.ElmLne') or []}
    salida = {}
    for barra, sed in cargas_sed.items():
        ln = lineas.get(nombre_pf(f'LNE_{sed}'))
        if ln is None:
            continue
        extremos = [getattr(getattr(ln, a, None), 'cterm', None) for a in ('bus1', 'bus2')]
        real = extremo_de_conexion([getattr(t, 'loc_name', None) for t in extremos], sed)
        if real and real != barra:
            salida[barra] = real
    return salida


def barras_propias_de_cargas(nombres_terminales, cargas_sed) -> list[str]:
    """042:RF-123: las barras propias de cada carga nueva (la de su SED y su ``NODE_``), al final de su línea de enlace,
    de entre ``nombres_terminales`` (las de media que existen con las cargas activas).

    LL202 (2026-11-30): con RF-119 la carga se medía donde entra su enlace («Terminal», 0,952 p.u.) y su propia barra,
    a 0,933 p.u., quedaba «sin comparación» porque no existe sin la carga: la escalera aplicó un cambio de sección que
    dejaba la carga nueva fuera de la norma."""
    propias = set()
    for por_alim in (cargas_sed or {}).values():
        for sed in (por_alim or {}).values():
            propias |= {nombre_pf(str(sed)), nombre_pf(f'NODE_{sed}')}
    return sorted(n for n in nombres_terminales if n in propias)


def con_bancos(variante) -> bool:
    """042:RF-120: si la variante lleva bancos (condensadores): solo esas se miden también en el valle."""
    return any(str(o.get('clase')) == 'condensador' for o in (variante or {}).get('obras') or [])


def _estado_de(elm) -> dict:
    """Tensión mínima de media y carga máxima de los tramos de un alimentador con el último flujo (098:RF-24)."""
    us = [u_minima_de_fases(b) for b in elm.GetObjs('ElmTerm') if float(getattr(b, 'uknom', 0) or 0) > 1.0]
    cs = [_resultado(ln, 'c:loading') for ln in elm.GetObjs('ElmLne')]
    us, cs = [u for u in us if u is not None], [c for c in cs if c is not None]
    return {'u_min': round(min(us), 4) if us else None, 'carga_max_pct': round(max(cs), 1) if cs else None}


def construir_maniobra(ctx) -> None:
    """098:RF-21, RF-24: la transferencia por un enlace que ya existe, sin construir nada.

    Se cierra el enlace si estaba abierto y se abre la maniobra, las dos anotadas (081:RF-80) para que la variante
    evaluada se restituya; después dice qué SED pasaron, con cuántos kW, y la tensión mínima y la carga máxima de los dos
    alimentadores antes y después. CA191 y CHN192 (2026-11-07): el enlace ya existía y no se probaba.
    """
    from cargas_pf import potencia

    o, fila, app = ctx.obra, ctx.fila, ctx.app
    maniobra = next(iter(_con_nombre(app, o.maniobra_clase, o.maniobra, o.maniobra_ruta or None)), None)
    if maniobra is None and o.seccionador_nuevo and o.tramo:
        # 098:RF-69: el camino hasta el enlace existente no tenía maniobra: se instala el seccionador en su tramo.
        linea = next(iter(_con_nombre(app, 'ElmLne', o.tramo, None)), None)
        cub = next((c for c in (getattr(linea, 'bus1', None), getattr(linea, 'bus2', None)) if c is not None), None)
        maniobra = cub.CreateObject('StaSwitch', nombre_pf(o.maniobra or f'SECC_{o.tramo}')) if cub is not None else None
        if maniobra is not None:
            maniobra.on_off = 1
            fila.setdefault('avisos', []).append(f'Se instala el seccionador {maniobra.loc_name} en {o.tramo}.')
    enlace = next(iter(_con_nombre(app, o.enlace_clase, o.enlace, o.enlace_ruta or None)), None)
    if maniobra is None or enlace is None:
        raise RuntimeError(f'no está {o.maniobra if maniobra is None else o.enlace} en el proyecto: la transferencia '
                           'por el enlace existente no se puede hacer')
    vecino = (ctx.alims.elm.get(o.vecino) if ctx.alims is not None else None)
    if vecino is None:
        raise RuntimeError(f'el alimentador {o.vecino} que recibe no está en el proyecto')
    flujo_de_carga(app)
    cargas = {c.loc_name: c for c in ctx.elm.GetObjs('ElmLod')}
    antes = {o.alimentador: _estado_de(ctx.elm), o.vecino: _estado_de(vecino)}
    cerrado = (not int(getattr(enlace, 'outserv', 0) or 0)
               and (o.enlace_clase not in ('ElmCoup', 'StaSwitch') or int(getattr(enlace, 'on_off', 1) or 0)))
    if not cerrado:
        cerrar_anotado(ctx, o.enlace_clase, enlace)
    abrir(ctx, o.maniobra_clase, maniobra)
    flujo = flujo_de_carga(app)
    del_vecino = {c.loc_name for c in vecino.GetObjs('ElmLod')}
    pasan = sorted(n for n in cargas if n in del_vecino)
    fila['transferencia'] = {
        'enlace': o.enlace, 'enlace_cerrado_antes': bool(cerrado), 'maniobra': o.maniobra, 'vecino': o.vecino,
        'sed': pasan, 'kw': round(sum(potencia(cargas[n])[0] for n in pasan), 1),
        'antes': antes, 'despues': {o.alimentador: _estado_de(ctx.elm), o.vecino: _estado_de(vecino)},
        'converge': bool(flujo.get('converged'))}
    escenario = app.GetActiveScenario()
    if escenario is not None and not ctx.plan.get('evaluando'):
        escenario.Save()                     # 042:RF-19: abrir y cerrar son del escenario; la obra aplicada queda en él
    fila.setdefault('avisos', []).append(
        f"Transferencia de {o.alimentador} a {o.vecino} por {o.enlace}"
        + ('' if cerrado else ' (se cierra)') + f', abriendo {o.maniobra}: pasan {len(pasan)} SED, '
        f"{fila['transferencia']['kw']:,.1f} kW (098:RF-24).")


def construir_transformador(ctx) -> None:
    """087:RF-86: el transformador de la SED al tipo de su ficha (copiado por ``_grabar_una`` de ``fila['tipos']``) y
    ``ntnum`` a sus unidades en paralelo (042:RF-14), en la variación de la obra: «Sin proyecto» no cambia."""
    tr = ctx.objeto('ElmTr2', ctx.obra.transformador)
    tr.typ_id = ctx.tipo('TypTr2', ctx.fila['tipo'])
    tr.ntnum = int(ctx.obra.unidades or 1)


CONSTRUCTORES.update(set_nueva=construir_set_nueva, expreso=construir_expreso, maniobra=construir_maniobra,
                     transformador=construir_transformador)
CONSTRUCTORES.update(condensador=construir_condensador, reconectador=construir_reconectador,
                     regulador=construir_regulador, seccion=construir_seccion,
                     terna=construir_terna, tension=construir_tension, enlace=construir_enlace,
                     migracion=construir_migracion, consigna=construir_consigna)

#: Obras que necesitan la troncal o la red: sin tramos indicados, la sección y la terna
#: van a la troncal (RF-77, RF-80); el enlace se apoya en las dos troncales y la migración
#: toma lo que queda aguas abajo de un nodo (spec 016).
CON_TRONCAL = ('seccion', 'terna', 'enlace', 'migracion', 'set_nueva', 'expreso')


def leer_troncal(elm, f: str) -> tuple[tuple[str, ...], object, str, list[str]]:
    """(troncal, red, cabecera, avisos) del alimentador en el caso activo (016:RF-1, RF-2).

    Es la troncal del camino más largo de ``convertersmartgrid.dominio.troncal``, no la de ``ComBbone``:
    DIgSILENT solo dibuja troncales entre alimentadores con un enlace, e IN191 no tenía
    ninguno (2026-10-14). El N-1 y la transferencia siguen con ``ComBbone`` (016:RF-10).
    Solo cuentan las líneas: un seccionador del camino une, pero no se le cambia el tipo.
    """
    cabecera = cabecera_de(elm)
    if cabecera is None:
        return (), None, '', [f'{f}: el ElmFeeder no dice su cabecera; sin troncal, la sección y '
                              'la terna necesitan los tramos indicados.']
    red = leer_red(elm, cabecera)
    t = troncal_de(red, cabecera.loc_name)
    lineas = {ln.loc_name for ln in elm.GetObjs('ElmLne')}
    avisos = []
    if t.mallas:
        avisos.append(f'{f}: hay anillos cerrados; para la troncal cada barra cuelga de su camino '
                      f'más corto y se dejan fuera {", ".join(t.mallas)}.')
    return tuple(n for n in t.tramos if n in lineas), red, cabecera.loc_name, avisos


def _fuente_de_tipo(app, tipo: dict, plan: dict):
    """El tipo original que la fila del plan manda copiar, en su biblioteca."""
    clase, origen = tipo['clase'], tipo['origen']
    if origen == 'proyecto':
        carpeta = app.GetLocalLibrary(clase)
    elif origen == 'global':
        carpeta = app.GetGlobalLibrary(clase)
    else:
        otro = buscar_proyecto(app, plan.get('otro_proyecto') or '',
                               plan.get('folder') or nombre_de_perfil())
        carpeta = biblioteca_de_otro(otro) if otro is not None else None
    hallado = next((o for o in _tipos_en(carpeta, clase)
                    if o.loc_name.lower() == tipo['desde'].lower()), None)
    if hallado is None:
        raise RuntimeError(f"no está el tipo {tipo['desde']!r} ({clase}) en la biblioteca {origen}")
    return hallado


def _leer(app, plan, alims, feeders, obras, casos) -> tuple[dict, list, list[str]]:
    """Redes, tipos y avisos de la lectura, cada alimentador en el caso de sus obras.

    En «Sin proyecto», salvo los alimentadores cuyas obras son todas de «Con proyecto»
    (el enlace y la migración), que se leen allí: la red sobre la que se hace la obra
    (016:RF-2), con lo que ya tenga «Con proyecto», como un enlace abierto anterior.
    """
    redes, avisos = {}, []
    toca: dict[str, set[str]] = {}
    solo_con: dict[str, bool] = {}
    for o in obras:
        # 042:RF-6: la SET nueva toca también los alimentadores de sus ramas.
        for g in (o.alimentador, o.cede, *(r.partition('/')[0] for r in o.ramas)):
            if g:
                toca.setdefault(g, set()).add(o.clase)
                solo_con[g] = solo_con.get(g, True) and NOMBRES['sin'] not in o.casos
    con_troncal = {f for f, clases in toca.items() if clases & set(CON_TRONCAL)}
    # También las obras que el operador pone solo en «Con proyecto»: tras una migración,
    # la parte que pasó cuelga de otro alimentador allí (SEC_1091_307903 de IN191 lo
    # alimenta TA295), y leída en «Sin proyecto» la terna se rechazaba (2026-10-15).
    en_con = {f for f, clases in toca.items()
              if clases <= set(SOLO_CON_PROYECTO) or solo_con.get(f)}
    # 042:RF-166: al evaluar variantes, la red y los tipos se leen una vez por orden. Cada variante se borra y su red
    # se restituye antes de la siguiente, así que la lectura es la misma. Pisco (2026-12-12): CHI201 leía en cada
    # variante el alimentador entero, con su flujo, y toda la biblioteca de tipos. Sus 3 flujos de medida tardaban
    # 2,6 s y la orden 159 s.
    memoria = plan.get('_lecturas') if isinstance(plan.get('_lecturas'), dict) else None
    clave = (tuple(sorted(f for f in feeders if f in en_con)), tuple(sorted(f for f in feeders if f not in en_con)),
             tuple(sorted(con_troncal)), str(plan.get('otro_proyecto') or ''))
    if memoria is not None and clave in memoria:
        casos['sin'].Activate()
        return copy.deepcopy(memoria[clave])
    for rol, grupo in (('con', [f for f in feeders if f in en_con]),
                       ('sin', [f for f in feeders if f not in en_con])):
        if not grupo:
            continue
        # Sin «Con proyecto» todavía (se crea después de las obras de «Sin proyecto»,
        # 016:RF-12), su red es la de «Sin proyecto».
        (casos.get(rol) or casos['sin']).Activate()
        # La obra se graba con las cargas nuevas apartadas (ver _apartar_cargas_nuevas): se
        # lee la misma red sobre la que se escribe, sin sus barras de la troncal partida.
        apartadas = _apartar_cargas_nuevas(app) if rol in casos and rol == 'con' else []
        try:
            # El ElmFeeder da sus objetos según la última topología calculada: sin un flujo
            # después de cambiar las variaciones activas, el nodo que creó el enlace unas
            # veces estaba en IN191 y otras no (2026-10-15).
            flujo_de_carga(app)
            _leer_grupo(grupo, alims, con_troncal, redes, avisos)
        finally:
            for v in apartadas:
                v.Activate()
    casos['sin'].Activate()
    otro = None
    if plan.get('otro_proyecto'):
        otro = buscar_proyecto(app, plan['otro_proyecto'], plan.get('folder') or nombre_de_perfil())
        if otro is None or biblioteca_de_otro(otro) is None:
            avisos.append(f"No se pudo leer el proyecto {plan['otro_proyecto']!r}.")
            otro = None
    tipos = [tipo_de_ficha(t) for t in leer_tipos(app, CLASES_TIPO, otro, str(plan.get('otro_proyecto') or ''))]
    if memoria is not None:
        memoria[clave] = copy.deepcopy((redes, tipos, avisos))                # 042:RF-166
    return redes, tipos, avisos


def _apartar_cargas_nuevas(app) -> list:
    """Desactiva las variaciones de cargas nuevas (007) del caso activo y las devuelve.

    DIgSILENT no deja grabar una etapa nueva con tres o más etapas activas de la misma
    fecha, ni con ``Activate(1)`` ni cambiando el orden de reactivación: IN191 + TA295
    (2026-10-15, sonda en el proyecto), con las nueve cargas nuevas de TA295 activas en
    «Con proyecto», el enlace no grababa; con dos, sí. La 007 ya crea cada carga con las
    demás apartadas; la obra hace lo mismo y se devuelven antes de su flujo.
    """
    apartadas = [v for v in (app.GetActiveNetworkVariations() or []) if es_de_carga_nueva(v)]
    for v in apartadas:
        v.Deactivate()
    return apartadas


def _leer_grupo(grupo, alims, con_troncal, redes, avisos) -> None:
    """Lee la red de cada alimentador del grupo en el caso activo."""
    for f in grupo:
        elm = alims.elm.get(f)
        if elm is None:
            avisos.append(f'El alimentador {f} no está en el proyecto.')
            continue
        leido = leer_alimentador(elm)
        # RF-102: si otro alimentador sale de la misma barra, comparte barra y fuente, y
        # migrar esa barra lo cambiaría también a él. Por su clave y no con ``is``: la API da
        # un objeto nuevo en cada acceso, y la barra de la SET 91 de Nasca, de la que salen
        # NA293, NA295 y los demás, no se veía compartida (2026-10-24).
        cabecera = cabecera_de(elm)
        propia = clave_pf(cabecera) if cabecera is not None else None
        leido['cabecera_compartida_con'] = sorted(
            g for g, otro in alims.elm.items()
            if g != f and propia is not None and (c := cabecera_de(otro)) is not None
            and clave_pf(c) == propia)
        troncal, topologia, nombre_cabecera = (), None, ''
        if f in con_troncal:
            troncal, topologia, nombre_cabecera, avisos_troncal = leer_troncal(elm, f)
            avisos += avisos_troncal
        try:
            redes[f] = red_de_lectura(f, leido, troncal=troncal, topologia=topologia,
                                      cabecera=nombre_cabecera)
        except ObrasError as exc:
            avisos.append(str(exc))


def _aplicar_una(app, plan, proyecto, casos, alims, obra: Obra, fila: dict, red,
                 redes=None, conjunto: bool = False) -> None:
    """Una obra en su variación y en sus casos. Deja en ``fila`` lo que pasó.

    Solo en los casos que ya existen: si falta «Con proyecto», ``aplicar`` lo crea después
    como copia de «Sin proyecto» y la obra pasa a él con la copia (016:RF-12).
    """
    roles = [ROL_DE_CASO[c] for c in obra.casos if ROL_DE_CASO[c] in casos]
    casos[roles[0]].Activate()
    apartadas = _apartar_cargas_nuevas(app) if roles[0] == 'con' else []
    try:
        _grabar_una(app, plan, proyecto, casos, alims, obra, fila, red, redes)
        if apartadas and fila['variacion'] and obra.clase in ('terna', 'seccion'):
            _obra_en_sus_mitades(app, fila, apartadas)                                     # 082:RF-114
        if apartadas and fila['variacion'] and obra.clase == 'expreso' and obra.kv_destino:
            _tension_en_las_cargas_nuevas(app, fila, apartadas)                            # 118:RF-33
    finally:
        if apartadas:
            casos['con'].Activate()
            for v in apartadas:
                v.Activate()
    if apartadas and fila['variacion']:
        # Una obra y una carga que graban el mismo objeto (p. ej. el mismo tramo de la
        # troncal partido) se pisarían: se avisa, no se decide cuál manda.
        # Por la ruta dentro de la etapa: «Cub_0» o «Terminal» se repiten en cada tramo.
        propios = _grabados(_variacion(app, fila['variacion']))
        mitades = {f'{m}.ElmLne' for m in fila.get('mitades') or []}
        comunes = sorted(n for n in set().union(*(_grabados(v) for v in apartadas)) & propios
                         # SplitLine llama «Terminal» y «Cub_0/1» a lo que crea en cada etapa:
                         # objetos distintos con el mismo nombre, no el mismo objeto.
                         if not re.fullmatch(r'Terminal\.ElmTerm|Cub_\d+\.StaCubic', n.lstrip('\\'))
                         # 082:RF-114: la mitad la cambia la obra a propósito, sobre la que creó la carga.
                         and n.rsplit('\\', 1)[-1] not in mitades)
        if comunes:
            fila['avisos'].append('La obra y alguna carga nueva graban los mismos objetos: '
                                  + ', '.join(comunes[:10]))
    if not fila['variacion']:
        return
    variacion = _variacion(app, fila['variacion'])
    # Activa solo en sus casos (RF-57); en el «Caso base», nunca (RF-58).
    for rol in NOMBRES:
        if rol not in casos:
            continue
        casos[rol].Activate()
        if rol in roles:
            variacion.Activate()
        else:
            variacion.Deactivate()

    fila['casos_activos'], fila['flujo'] = [], {}
    if conjunto:
        return                    # 042:RF-23: el flujo es del plan completo, después de crearlas todas
    for rol in roles:                                                     # RF-66
        _flujo_con_la_obra(app, proyecto, casos, obra, fila, variacion, rol, plan=plan)


def _tension_en_las_cargas_nuevas(app, fila: dict, apartadas: list) -> None:
    """118:RF-33: lo que una carga nueva creó dentro de la rama que pasa a otra tensión, también a esa tensión.

    TM105 (Chincha, 2026-12-15): la troncal nueva en 22,9 kV se graba con las cargas nuevas apartadas; al devolverlas,
    la barra que partió el tramo y sus mitades (SEC_1091_883991(1), SEC_1091_1080985(1)) seguían a 10 kV entre barras
    de 22,9: «Line is connected between different voltage levels» y el flujo no se ejecutaba. Como con las mitades de
    la terna (082:RF-114): cada carga se activa sola, se recorre en el modelo desde la llegada de la troncal y lo que
    está a la tensión vieja se graba a la nueva en la etapa de la obra; nunca en la de la carga."""
    etapa = app.GetRecordingStage()
    hechos = [x for x in (fila.get('expreso') or {}).get('alimentadores_nuevos') or []]
    if etapa is None or not hechos:
        return
    destino = float(fila.get('kv_destino') or 0) or None
    for h in hechos:
        salida = next((b for b in app.GetCalcRelevantObjects('*.ElmTerm') or [] if b.loc_name == h.get('desde')), None)
        llegada = next((b for b in app.GetCalcRelevantObjects('*.ElmTerm') or [] if b.loc_name == h.get('nodo')), None)
        if salida is None or llegada is None:
            continue
        destino = destino or float(getattr(salida, 'uknom', 0) or 0)
        for v in apartadas:
            v.Activate()
            try:
                if app.GetRecordingStage() is None or clave_pf(app.GetRecordingStage()) != clave_pf(etapa):
                    etapa.Activate(1)
                if app.GetRecordingStage() is None or clave_pf(app.GetRecordingStage()) != clave_pf(etapa):
                    fila['avisos'].append(f'Con la carga nueva {v.loc_name} activa, la etapa de la troncal nueva no '
                                          'graba: lo que esa carga creó en la rama no se pasa de tensión.')
                    continue
                medias = [b for b in recorrido_desde(llegada, tope=salida)['barras']
                          if clave_pf(b) != clave_pf(salida) and float(getattr(b, 'uknom', 0) or 0) >= 1.0
                          and not _misma_tension(getattr(b, 'uknom', 0), destino)]
                if not medias:
                    continue
                origen = float(medias[0].uknom)
                ctx = SimpleNamespace(tipos={}, fila=fila, app=app)
                dentro = {b.loc_name for b in medias}
                for b in medias:
                    b.uknom = destino
                dentro |= {b.loc_name for b in recorrido_desde(llegada, tope=salida)['barras']}
                cambiados = []
                for ln in app.GetCalcRelevantObjects('*.ElmLne') or []:
                    if _barras_de(app, ln) <= dentro and len(_barras_de(app, ln)) == 2 and ln.typ_id is not None \
                            and not _misma_tension(getattr(ln.typ_id, 'uline', 0), destino):
                        ln.typ_id = _tipo_a_tension(ctx, ln, 'TypLne', 'uline', origen, destino)
                        cambiados.append(ln.loc_name)
                for tr in app.GetCalcRelevantObjects('*.ElmTr2') or []:
                    if _barra_del_lado(tr, 'bushv') in dentro and tr.typ_id is not None \
                            and not _misma_tension(getattr(tr.typ_id, 'utrn_h', 0), destino):
                        tr.typ_id = _tipo_a_tension(ctx, tr, 'TypTr2', 'utrn_h', origen, destino)
                        cambiados.append(tr.loc_name)
                fila['avisos'].append(f'Lo que creó la carga nueva {v.loc_name} en la rama pasa también a {destino:g} '
                                      f'kV: {len(medias)} barras y {", ".join(cambiados) or "ningún tramo"}.')
            finally:
                v.Deactivate()


#: 082:RF-114: lo que la terna y la sección cambian en el tramo y la mitad partida lleva igual: el conductor, los
#: circuitos y el factor de la instalación de las ternas (``_instalar_ternas``).
ATRIBUTOS_DE_LA_MITAD = ('typ_id', 'nlnum', 'fline')


def _obra_en_sus_mitades(app, fila: dict, apartadas: list) -> None:
    """082:RF-114: la terna o la sección del tramo «X», también en su mitad «X(n)», que creó una carga nueva al partirlo.

    NA203 (Nasca, 2026-12-08): la obra se graba con las variaciones de las cargas nuevas apartadas
    (``_apartar_cargas_nuevas``), cuando la mitad aún no existe, y ``_Plan.tramo`` lleva «X(1)» a «X»: la mitad se
    quedaba con su único circuito, al 190 % en las 147 variantes medidas, y ninguna llegaba a la máxima. La mitad es el
    mismo tramo físico. Se activa solo la variación de la carga que la creó (con ella y la obra no se llega a las tres
    etapas activas que impiden grabar), se copia lo de «X» a la mitad grabando en la etapa de la obra, y se vuelve a
    apartar. Si la etapa de la obra deja de grabar, la mitad no se toca y se dice: nunca se graba en la de la carga.
    """
    etapa = app.GetRecordingStage()
    if etapa is None:
        return
    hechas: list[str] = []
    for e in fila.get('elementos') or []:
        entero = str(e.get('elemento') or '')
        if not entero:
            continue
        patron = re.compile(re.escape(entero) + r'\(\d+\)')
        for v in apartadas:
            mitades = sorted({n.rsplit('\\', 1)[-1][:-len('.ElmLne')] for n in _grabados(v)
                              if n.endswith('.ElmLne') and patron.fullmatch(n.rsplit('\\', 1)[-1][:-len('.ElmLne')])})
            if not mitades:
                continue
            v.Activate()
            try:
                grabando = app.GetRecordingStage()
                if grabando is None or clave_pf(grabando) != clave_pf(etapa):
                    etapa.Activate(1)
                    grabando = app.GetRecordingStage()
                if grabando is None or clave_pf(grabando) != clave_pf(etapa):
                    fila['avisos'].append(f"La obra no llega a {', '.join(mitades)}, la mitad de {entero} que creó la "
                                          f'carga nueva {v.loc_name}: con ella activa, la etapa de la obra no graba '
                                          '')
                    continue
                lineas: dict[str, list] = {}
                for ln in app.GetCalcRelevantObjects('*.ElmLne') or []:
                    if ln.loc_name == entero or ln.loc_name in mitades:
                        lineas.setdefault(ln.loc_name, []).append(ln)
                origen = lineas.get(entero) or []
                for m in mitades:
                    destino = lineas.get(m) or []
                    if len(origen) != 1 or len(destino) != 1:
                        fila['avisos'].append(f'La obra no llega a {m}: no hay una sola línea {entero} y una sola {m} '
                                              'en la red.')
                        continue
                    for atributo in ATRIBUTOS_DE_LA_MITAD:
                        valor = getattr(origen[0], atributo, None)
                        if valor is not None and getattr(destino[0], atributo, None) != valor:
                            setattr(destino[0], atributo, valor)
                    hechas.append(m)
                    fila['avisos'].append(f'La obra va también en {m}, la mitad de {entero} que creó la carga nueva '
                                          f'{v.loc_name}.')
            finally:
                v.Deactivate()
    if hechas:
        fila['mitades'] = hechas


def flujo_del_plan(app, proyecto, casos, filas: list[dict], plan: dict | None = None) -> dict:
    """042:RF-23: un solo flujo de «Con proyecto» con todas las obras del plan; si no converge, se apagan todas."""
    con = [f for f in filas if f.get('variacion') and not f.get('error')]
    if not con or 'con' not in casos:
        return {'obras': 0}
    nombre = NOMBRES['con']
    casos['con'].Activate()
    flujo = flujo_de_carga(app)
    for f in con:
        f['flujo'][nombre] = {'converge': flujo['converged'], 'en_conjunto': True}
        if flujo['converged']:
            f['casos_activos'].append(nombre)
            cargar_set_nueva(app, f)                                             # 118:RF-58
    if flujo['converged']:
        return {'obras': len(con), 'converge': True, 'vm_min': flujo.get('vm_min')}
    diag = diagnostico(Alimentadores(app, proyecto, sorted({f['alimentador'] for f in con})),
                       con[0]['alimentador'], {}, {})
    for f in con:
        _variacion(app, f['variacion']).Deactivate()
        cerrar_lo_abierto(app, f, plan)                                       # 042:RF-19
        f['flujo'][nombre]['diagnostico'] = diag
        f['avisos'].append(f'Con el plan completo ({len(con)} obras), el flujo de «{nombre}» no converge: '
                           'quedan inactivas y se conservan en el proyecto.')
    return {'obras': len(con), 'converge': False}


def _grabados(variacion) -> set[str]:
    """Lo que graban las etapas de la variación, por su ruta relativa a la etapa."""
    out = set()
    for etapa in variacion.GetContents('*.IntSstage'):
        raiz = etapa.GetFullName()
        out |= {o.GetFullName().replace(raiz, '', 1) for o in etapa.GetContents('*', 1)}
    return out


def _variacion(app, nombre: str):
    carpeta = app.GetProjectFolder('scheme')
    return next(v for v in carpeta.GetContents('*.IntScheme', 1) if v.loc_name == nombre)


def _grabar_una(app, plan, proyecto, casos, alims, obra: Obra, fila: dict, red,
                redes) -> None:
    """Crea la variación de la obra y graba en ella; si falla, la borra y deja el error."""
    try:
        variacion, _etapa = crear_variacion(app, fila['variacion'], fila['variacion'])
    except RuntimeError as exc:
        fila.update(variacion='', error=f'no se pudo crear la obra: {exc}')
        return
    fila['variacion'] = variacion.loc_name
    _anotar_creada(plan, variacion.loc_name)                                          # 098:RF-36
    try:
        ctx = Contexto(app, proyecto, obra, fila, red, alims.elm[obra.alimentador], alims=alims,
                       redes=redes, plan=plan)
        ctx.casos = {r: casos[r] for r in (ROL_DE_CASO.get(c) for c in obra.casos) if r in casos}
        for t in fila['tipos']:                                            # RF-60
            copia, reutiliza, aviso = copiar_tipo(app, _fuente_de_tipo(app, t, plan),
                                                  t['nombre'], t['datos'])
            ctx.copias[t['nombre']] = copia
            t.update(nombre=copia.loc_name, reutiliza=reutiliza)
            if aviso:
                fila['avisos'].append(aviso)
            ctx.tipos[(t['clase'], t['desde'])] = copia
        CONSTRUCTORES[obra.clase](ctx)
    except Exception as exc:  # noqa: BLE001 - la obra no queda a medias; las demás siguen
        # Activa y grabando, DIgSILENT no la borra y se quedaba con lo escrito a medias
        # (una Obra_migracion_IN191 inactiva con 1457 objetos, 2026-10-15).
        variacion.Deactivate()
        variacion.Delete()
        cerrar_lo_abierto(app, fila, plan)                                    # 042:RF-19
        fila.update(variacion='', error=f'no se pudo crear la obra: {exc}')
        return



#: Variación de una migración → (barras de la parte que pasa, kV de origen, kV de destino) (016:RF-92).
PARTES_MIGRADAS: dict[str, tuple[frozenset, float, float]] = {}
#: Ajustes del ``ComLdf`` que solo cambian cómo busca la solución, no el resultado, por orden (016:RF-93; los mismos
#: de la calibración, ``ajuste_cabecera.ESCALERA`` sin la adaptación del modelo, que vuelve las cargas impedancia).
# 016:RF-96: «Outer loop did not converge» (SET nueva de SI112, Pisco, 2026-12-07) es el lazo de tomas y bancos, que
# tiene su propio tope (``ictrlx``); subir solo el de Newton (``itrlx``) no lo toca.
AJUSTES_DEL_SOLVER = (('más iteraciones', 'itrlx', ('x', 3)), ('más iteraciones del lazo externo', 'ictrlx', ('x', 3)),
                      ('paso automático', 'iStepAdapt', 1))


def _flujo_y_mensajes(app) -> dict:
    """:func:`flujo_de_carga` de este módulo y, si no converge, ``mensajes`` de la ventana de salida (016:RF-94)."""
    ventana = app.GetOutputWindow() if hasattr(app, 'GetOutputWindow') else None
    if ventana is not None:                     # sin ventana (el doble de las pruebas), solo el código del flujo
        ventana.Clear()
    flujo = flujo_de_carga(app)
    if not flujo['converged']:
        lineas = _salida_de_digsilent(app, tope=40).split(' | ')
        marcadas = [x for x in lineas if re.match(r'(?i)(err|warn)\b', x)]
        utiles = marcadas or [x for x in lineas if re.search(r'(?i)error|converg|iteration|iteraci', x)]
        flujo['mensajes'] = utiles[-5:] or [f"el flujo no converge (código {flujo.get('return_code')})"]
    return flujo


def _misma_tension(a, b) -> bool:
    return math.isclose(float(a or 0), float(b or 0), rel_tol=2e-2)


def _terminales(app, objeto) -> list:
    return [c.cterm for c in _cubiculos(app, objeto) if getattr(c, 'cterm', None) is not None]


def _cerrado(app, objeto) -> bool:
    if int(getattr(objeto, 'outserv', 0) or 0):
        return False
    if objeto.GetClassName() == 'ElmCoup' and not int(getattr(objeto, 'on_off', 1)):
        return False
    return all(int(getattr(sw, 'on_off', 1)) for c in _cubiculos(app, objeto) for sw in (c.GetContents('*.StaSwitch') or []))


def _obra_que_graba(app, en_sin: set[str], clase: str, clave: str):
    """La variación de obra activa cuya etapa cambia ese objeto; la última en aplicarse si son varias."""
    candidatas = []
    for v in app.GetActiveNetworkVariations() or []:
        if clave_pf(v) in en_sin:
            continue
        for etapa in v.GetContents('*.IntSstage') or []:
            for o in etapa.GetContents(f'*.{clase}', 1) or []:
                raiz = getattr(o, 'root_id', None)
                if clave_pf(raiz if raiz is not None else o) == clave:
                    candidatas.append((int(getattr(etapa, 'tAcTime', 0) or 0), len(candidatas), v))
    return max(candidatas)[2] if candidatas else None


def _alimenta(barra) -> bool:
    """Si de la barra cuelga una fuente: la red externa o la baja de un transformador de potencia."""
    for cub in barra.GetContents('*.StaCubic') or []:
        o = getattr(cub, 'obj_id', None)
        clase = o.GetClassName() if o is not None else ''
        if clase in ('ElmXnet', 'ElmTr3'):
            return True
        baja = getattr(getattr(o, 'buslv', None), 'cterm', None) if clase == 'ElmTr2' else None
        if baja is not None and clave_pf(baja) == clave_pf(barra):
            return True
    return False


def _partes_del_tramo(app, linea, largo: float, sin: dict, con: dict) -> list:
    """Los trozos en que se partió después ``linea``: los tramos seguidos, sin tocar por la obra, que suman ``largo``."""
    def vecinos(ln):
        for t in _terminales(app, ln):
            for cub in t.GetContents('*.StaCubic') or []:
                o = getattr(cub, 'obj_id', None)
                if o is not None and o.GetClassName() == 'ElmLne' and clave_pf(o) != clave_pf(ln):
                    yield o

    k0 = clave_pf(linea)
    pendientes = [(sin[k0][0], [linea])]
    while pendientes:
        suma, trozos = pendientes.pop()
        if len(trozos) > 1 and math.isclose(suma, largo, rel_tol=1e-3):
            return trozos[1:]
        ya = {clave_pf(x) for x in trozos}
        for o in vecinos(trozos[-1]):
            k = clave_pf(o)
            if k not in ya and k in sin and sin[k][1:] == sin[k0][1:] and con.get(k) == sin[k] \
                    and suma + sin[k][0] <= largo * 1.001:
                pendientes.append((suma + sin[k][0], [*trozos, o]))
    return []


def obras_al_dia(app, casos: dict) -> dict:
    """118:RF-109, RF-110: las obras de «Con proyecto» que ya existen, extendidas a lo que se añadió después en su zona.

    Ica (2026-12-28): con la obra que pasa un alimentador de 10 a 22,9 kV ya hecha, el operador partió un tramo de esa zona
    con un interruptor. La etapa de la obra guarda el tramo entero, así que en «Con proyecto» la primera mitad seguía con la
    longitud total y el conductor nuevo, y la barra, el interruptor y la otra mitad quedaban a 10 kV entre barras de 22,9:
    DIgSILENT no ejecutaba el flujo de ningún «Con proyecto», tampoco el de los años. Se escribe en la etapa de la obra,
    que es la misma en todos los casos, y nunca en la variación del operador ni en la red de partida: ahí lo suyo está bien.

    Una parte sin migrar que llega hasta una fuente (el operador cerró un enlace con otro alimentador) no se cambia: se
    dice. Deja activos el caso, la hora y la etapa que grababa.
    """
    from ajuste_cabecera_pf import variacion_grabando

    out: dict[str, list] = {'corregidas': [], 'avisos': []}
    if casos.get('sin') is None or casos.get('con') is None:
        return out
    inicial = app.GetActiveStudyCase()

    def de_lineas():
        return {clave_pf(ln): (float(getattr(ln, 'dline', 0) or 0), clave_pf(ln.typ_id), int(getattr(ln, 'nlnum', 1) or 1))
                for ln in app.GetCalcRelevantObjects('*.ElmLne') or [] if getattr(ln, 'typ_id', None) is not None}

    def tension(o) -> float:
        return float(getattr(o, 'uknom', 0) or 0)

    try:
        casos['sin'].Activate()
        en_sin = {clave_pf(v) for v in app.GetActiveNetworkVariations() or []}
        kv_sin = {clave_pf(b): tension(b) for b in app.GetCalcRelevantObjects('*.ElmTerm') or []}
        lineas_sin = de_lineas()
        casos['con'].Activate()
        barras = {clave_pf(b): b for b in app.GetCalcRelevantObjects('*.ElmTerm') or []}
        lineas = {clave_pf(ln): ln for ln in app.GetCalcRelevantObjects('*.ElmLne') or []}
        lineas_con = de_lineas()
        cambios: list[tuple] = []                                 # (variación, objeto, atributo, valor, qué se dice)

        # 118:RF-110: el tramo que la etapa guarda entero y después se partió: su largo de ahora y la obra en sus trozos.
        for k, ln in lineas.items():
            if k not in lineas_sin or lineas_con.get(k, (0,))[0] <= lineas_sin[k][0] * 1.001:
                continue
            trozos = _partes_del_tramo(app, ln, lineas_con[k][0], lineas_sin, lineas_con)
            obra = _obra_que_graba(app, en_sin, 'ElmLne', k) if trozos else None
            if obra is None:
                continue
            cambios.append((obra, ln, 'dline', lineas_sin[k][0],
                            f'{ln.loc_name}: {lineas_con[k][0]:.4g} → {lineas_sin[k][0]:.4g} km'))
            for t in trozos:
                if lineas_con[k][1] != lineas_sin[k][1]:
                    cambios.append((obra, t, 'typ_id', ln.typ_id, f'{t.loc_name}: conductor {ln.typ_id.loc_name}'))
                if lineas_con[k][2] != lineas_sin[k][2]:
                    cambios.append((obra, t, 'nlnum', lineas_con[k][2], f'{t.loc_name}: {lineas_con[k][2]} ternas'))
        con_tipo = {clave_pf(o) for _v, o, a, _x, _d in cambios if a == 'typ_id'}

        # 118:RF-109: lo que cuelga, por lo cerrado, de una barra migrada y sigue a la tensión de origen.
        migradas = {k: (kv_sin[k], tension(b)) for k, b in barras.items()
                    if kv_sin.get(k, 0) >= 1 and tension(b) >= 1 and not _misma_tension(kv_sin[k], tension(b))}
        vistas: set[str] = set()

        def unidas(k):
            for cub in barras[k].GetContents('*.StaCubic') or []:
                rama = getattr(cub, 'obj_id', None)
                if rama is None or rama.GetClassName() not in ('ElmLne', 'ElmCoup') or not _cerrado(app, rama):
                    continue
                for t in _terminales(app, rama):
                    if clave_pf(t) != k and clave_pf(t) in barras:
                        yield clave_pf(t)

        zonas = []
        for k in sorted(migradas):
            origen, destino = migradas[k]
            for semilla in unidas(k):
                if semilla in vistas or semilla in migradas or not _misma_tension(tension(barras[semilla]), origen):
                    continue
                zona, pendientes = {semilla}, [semilla]
                while pendientes:
                    for otra in unidas(pendientes.pop()):
                        if otra not in zona and otra not in migradas and _misma_tension(tension(barras[otra]), origen):
                            zona.add(otra)
                            pendientes.append(otra)
                vistas |= zona
                nombres = ', '.join(sorted(barras[z].loc_name for z in zona)[:5])
                obra = _obra_que_graba(app, en_sin, 'ElmTerm', k)
                if any(_alimenta(barras[z]) for z in zona) or obra is None:
                    out['avisos'].append(f'{barras[k].loc_name} ({destino:g} kV) queda unida a {nombres} ({origen:g} kV) '
                                         + ('y a su fuente: abra ese enlace; ' if obra is not None else
                                            'sin una obra que la haya migrado: ') + 'no se cambia nada.')
                    continue
                zonas.append((obra, zona, origen, destino))
                cambios += [(obra, barras[z], 'uknom', destino, f'barra {barras[z].loc_name}: {origen:g} → {destino:g} kV')
                            for z in sorted(zona)]

        previa, hora = app.GetRecordingStage(), int(getattr(casos['con'], 'iStudyTime', 0) or 0)
        for obra in {clave_pf(c[0]): c[0] for c in cambios}.values():
            variacion_grabando(app, obra.loc_name, 'obra')
            for v, o, atributo, valor, dice in cambios:
                if v is obra or clave_pf(v) == clave_pf(obra):
                    setattr(o, atributo, valor)
                    out['corregidas'].append(dice)
            for _v, zona, origen, destino in (z for z in zonas if clave_pf(z[0]) == clave_pf(obra)):
                dentro = zona | {k for k, par in migradas.items() if _misma_tension(par[1], destino)}
                out['corregidas'] += _tipos_a_la_tension(app, lineas.values(), zona, dentro, con_tipo, origen, destino)
        if cambios:
            if previa is not None and clave_pf(previa) != clave_pf(app.GetRecordingStage() or previa):
                variacion_grabando(app, previa.GetParent().loc_name, 'obra')
            if hora and int(getattr(casos['con'], 'iStudyTime', 0) or 0) != hora and hasattr(casos['con'], 'SetStudyTime'):
                casos['con'].SetStudyTime(hora)
    finally:
        if inicial is not None:
            inicial.Activate()
    return out


def _tipos_a_la_tension(app, lineas, zona: set[str], dentro: set[str], hechas: set[str], origen: float,
                        destino: float) -> list[str]:
    """Los tipos de línea y de la alta de las SED y los bancos que tocan ``zona``, a la tensión de destino (118:RF-109)."""
    dice = []
    for ln in lineas:
        extremos = {clave_pf(t) for t in _terminales(app, ln)}
        tipo = getattr(ln, 'typ_id', None)
        if (extremos & zona and extremos <= dentro and clave_pf(ln) not in hechas and tipo is not None
                and _misma_tension(getattr(tipo, 'uline', None), origen)):
            ln.typ_id = copiar_tipo(app, tipo, nombre_copia(tipo.loc_name, kv=destino, kv_origen=origen),
                                    {**datos_tipo(tipo), 'uline': destino})[0]
            dice.append(f'{ln.loc_name}: conductor a {destino:g} kV')
    for trafo in app.GetCalcRelevantObjects('*.ElmTr2') or []:
        alta, tipo = getattr(getattr(trafo, 'bushv', None), 'cterm', None), getattr(trafo, 'typ_id', None)
        if (alta is not None and clave_pf(alta) in zona and tipo is not None
                and _misma_tension(getattr(tipo, 'utrn_h', None), origen)):
            trafo.typ_id = copiar_tipo(app, tipo, nombre_copia(tipo.loc_name, kv=destino, kv_origen=origen),
                                       {**datos_tipo(tipo), 'utrn_h': destino})[0]
            dice.append(f'{trafo.loc_name}: alta a {destino:g} kV')
    for banco in app.GetCalcRelevantObjects('*.ElmShnt') or []:
        donde = getattr(getattr(banco, 'bus1', None), 'cterm', None)
        if donde is not None and clave_pf(donde) in zona and _misma_tension(getattr(banco, 'ushnm', None), origen):
            banco.ushnm = destino
            dice.append(f'banco {banco.loc_name}: a {destino:g} kV')
    return dice


def corregir_tensiones_de_la_migracion(app, fila: dict, plan: dict | None = None) -> list[str]:
    """Lo que quedó a la tensión de origen dentro de la parte que pasa, a la de destino (016:RF-92).

    Pisco (2026-12-07): el traslado de la rama de SI112 a SI213 (10 → 22,9 kV) no convergía y la obra quedaba inactiva
    sin decir qué faltaba. La migración cambia lo que el alimentador devuelve; lo que cuelga de la parte por fuera de él
    (la barra de media de una SED, otra mitad de un tramo) o un banco a la tensión de origen deja dos niveles de tensión
    unidos sin transformador, y DIgSILENT no resuelve ese flujo. Se recorre la parte por lo cerrado (líneas y acopladores,
    nunca a través de un transformador) y se corrige lo que haya: barras, tipos de línea y de la alta de las SED, y
    bancos. Devuelve una línea por corrección; los reguladores no se cambian solos: se dicen.
    """
    registro = PARTES_MIGRADAS.get(fila.get('variacion') or '')
    if registro is None:
        return []
    dentro, origen, destino = registro
    if _misma_tension(origen, destino):
        return []
    barras = {b.loc_name: b for b in app.GetCalcRelevantObjects('*.ElmTerm')}
    alcance = {n for n in dentro if n in barras}
    # Lo de otro alimentador no pasa aunque un tramo cerrado lo una a la parte: ese tramo es frontera y sale de servicio
    # abajo. El que recibe la parte (el que ya contiene alguna de sus barras) no cuenta como otro.
    ajenas: set[str] = set()
    for alim in app.GetCalcRelevantObjects('*.ElmFeeder') or []:
        if alim.loc_name == fila.get('alimentador'):
            continue
        suyas = {b.loc_name for b in alim.GetObjs('ElmTerm') or []}
        if not suyas & alcance:
            ajenas |= suyas
    pendientes = list(alcance)
    while pendientes:
        barra = barras[pendientes.pop()]
        for cub in barra.GetContents('*.StaCubic') or []:
            rama = getattr(cub, 'obj_id', None)
            if rama is None or rama.GetClassName() not in ('ElmLne', 'ElmCoup') or not _cerrado(app, rama):
                continue
            for otra in _terminales(app, rama):
                if otra.loc_name not in alcance and otra.loc_name in barras and otra.loc_name not in ajenas:
                    alcance.add(otra.loc_name)
                    pendientes.append(otra.loc_name)
    hechas = []
    for n in sorted(alcance):
        if _misma_tension(barras[n].uknom, origen):
            barras[n].uknom = destino
            hechas.append(f'barra {n}: {origen:g} → {destino:g} kV')
    for linea in app.GetCalcRelevantObjects('*.ElmLne'):
        extremos = {t.loc_name for t in _terminales(app, linea)}
        tipo = getattr(linea, 'typ_id', None)
        if (extremos and extremos <= alcance and tipo is not None
                and _misma_tension(getattr(tipo, 'uline', None), origen)):
            copia, _r, _a = copiar_tipo(app, tipo, nombre_copia(tipo.loc_name, kv=destino, kv_origen=origen),
                                        {**datos_tipo(tipo), 'uline': destino})
            linea.typ_id = copia
            hechas.append(f'tipo de {linea.loc_name}: {tipo.loc_name} → {copia.loc_name}')
    for trafo in app.GetCalcRelevantObjects('*.ElmTr2'):
        alta = getattr(getattr(getattr(trafo, 'bushv', None), 'cterm', None), 'loc_name', None)
        tipo = getattr(trafo, 'typ_id', None)
        if alta in alcance and tipo is not None and _misma_tension(getattr(tipo, 'utrn_h', None), origen):
            copia, _r, _a = copiar_tipo(app, tipo, nombre_copia(tipo.loc_name, kv=destino, kv_origen=origen),
                                        {**datos_tipo(tipo), 'utrn_h': destino})
            trafo.typ_id = copia
            hechas.append(f'tipo de {trafo.loc_name}: {tipo.loc_name} → {copia.loc_name}')
    for banco in app.GetCalcRelevantObjects('*.ElmShnt'):
        donde = getattr(getattr(getattr(banco, 'bus1', None), 'cterm', None), 'loc_name', None)
        if donde in alcance and _misma_tension(getattr(banco, 'ushnm', None), origen):
            banco.ushnm = destino
            hechas.append(f'banco {banco.loc_name}: {origen:g} → {destino:g} kV')
    # 016:RF-95: un tramo en servicio con una barra a cada tensión es la frontera de la parte que pasa: sale de servicio,
    # anotado para volver si la obra no queda. DIgSILENT no ejecuta el flujo con él aunque su seccionador esté abierto.
    anotador = SimpleNamespace(app=app, plan=plan if plan is not None else {}, fila=fila)
    for linea in app.GetCalcRelevantObjects('*.ElmLne'):
        extremos = _terminales(app, linea)
        if (len(extremos) == 2 and not int(getattr(linea, 'outserv', 0) or 0)
                and {t.loc_name for t in extremos} & alcance
                and not _misma_tension(extremos[0].uknom, extremos[1].uknom)):
            abrir(anotador, 'ElmLne', linea)
            hechas.append(f'fuera de servicio {linea.loc_name}, entre {extremos[0].uknom:g} y {extremos[1].uknom:g} kV')
    reguladores = sorted(r.loc_name for r in app.GetCalcRelevantObjects('*.ElmVoltreg')
                         if {t.loc_name for t in _terminales(app, r)} & alcance)
    if reguladores:
        fila['avisos'].append(f'Reguladores en la parte que pasa a {destino:g} kV, sin cambiar: {", ".join(reguladores)}.')
    return hechas


def _lazo_externo(flujo: dict) -> bool:
    """Si DIgSILENT dice que no convergió el lazo externo (tomas, bancos y controles), no el de Newton."""
    return any('outer loop' in str(m).lower() for m in flujo.get('mensajes') or ())


def _con_ajustes_del_solver(app, fila: dict, plan: dict | None) -> tuple[dict, list[str]]:
    """El flujo con los ajustes de :data:`AJUSTES_DEL_SOLVER`, uno sobre otro, hasta converger (016:RF-93).

    Si converge, los ajustes se quedan en el caso mientras se mide la obra (como ``ajustes_del_flujo_conservados`` de la
    calibración), anotados como los demás valores de la obra (098:RF-34) para restituirlos al borrar la variante; si no,
    vuelve cada uno a su valor.
    """
    ldf = app.GetFromStudyCase('ComLdf')
    antes, usados = {}, []
    flujo = {'converged': False}
    anotador = SimpleNamespace(app=app, plan=plan if plan is not None else {}, fila=fila)
    for etiqueta, atributo, valor in AJUSTES_DEL_SOLVER:
        actual = getattr(ldf, atributo, None)
        if ldf is None or actual is None:
            continue
        nuevo = int(actual) * valor[1] if isinstance(valor, tuple) else valor
        if nuevo == actual:
            continue
        antes[atributo] = actual
        anotar_valor(anotador, 'ComLdf', ldf, atributo, nuevo)
        usados.append(f'{etiqueta} ({atributo}: {actual} → {nuevo})')
        flujo = _flujo_y_mensajes(app)
        if flujo['converged']:
            return flujo, usados
    for atributo, valor in antes.items():
        setattr(ldf, atributo, valor)
    return flujo, [f'{u}, sin converger: vuelve a su valor' for u in usados]


def _flujo_con_la_obra(app, proyecto, casos, obra: Obra, fila: dict, variacion, rol: str,
                       plan: dict | None = None) -> None:
    """El flujo del caso con la obra activa; si no converge, se corrige lo que se pueda y, solo si aun así no converge,
    la obra queda inactiva allí con lo que dice DIgSILENT (016:RF-92 a RF-94)."""
    nombre = NOMBRES[rol]
    casos[rol].Activate()
    # 016:RF-92, RF-95: la migración se construye con las cargas nuevas apartadas (025:RF-69) y estas vuelven después;
    # lo suyo que cuelga de la parte (Pisco, 2026-12-07: barras, línea, tramo partido y transformador de SU FUNDO GINI)
    # quedaba a 10 kV. Se revisa siempre antes del primer flujo, solo con la etapa de la obra grabando: lo corregido es
    # de la obra y se va con ella.
    previas = []
    etapa = app.GetRecordingStage()
    if etapa is not None and getattr(etapa, 'GetParent', None) and _misma_variacion(etapa.GetParent(), variacion):
        previas = corregir_tensiones_de_la_migracion(app, fila, plan)
        if previas:
            fila['avisos'].append(f'Pasa también a {PARTES_MIGRADAS[fila["variacion"]][2]:g} kV lo que cuelga de la '
                                  f'parte: {"; ".join(previas[:8])}' + (f' y {len(previas) - 8} más' if len(previas) > 8
                                                                        else '') + '.')
    flujo = _flujo_y_mensajes(app)
    fila['flujo'][nombre] = {'converge': flujo['converged']}
    intentos = [f'corregido a la tensión de destino: {"; ".join(previas[:8])}'] if previas else []
    if not flujo['converged']:
        fila['flujo'][nombre]['mensajes'] = list(flujo.get('mensajes') or [])
        if not flujo['converged'] and (plan or {}).get('ajustes_solo_diagnostico'):
            # 087:RF-81: en la escalera, una obra vale si la red converge con ella tal cual; más iteraciones o el paso
            # automático no corrigen nada físico y el resultado no puede depender de ellos (usuario, 2026-12-08: «no
            # converge = error, se corrige en físico»).
            intentos.append('sin ajustes del flujo: en la escalera no cuentan como corrección')
        elif not flujo['converged']:
            flujo, usados = _con_ajustes_del_solver(app, fila, plan)                    # 016:RF-93
            if usados:
                intentos.append('ajustes del flujo: ' + ', '.join(usados))
        if flujo['converged']:
            fila['flujo'][nombre].update(converge=True, corregido=intentos)
            fila['avisos'].append(f'Con la obra, el flujo de «{nombre}» no convergía; converge tras: '
                                  + ' | '.join(intentos) + '.')
    if flujo['converged']:
        fila['casos_activos'].append(nombre)
        cargar_set_nueva(app, fila)                                              # 118:RF-58
        return
    dice = list(flujo.get('mensajes') or fila['flujo'][nombre].get('mensajes') or [])
    fila['flujo'][nombre]['mensajes'] = dice
    # RF-67: el diagnóstico se lee antes de desactivarla, con lo que dejó este flujo.
    fila['flujo'][nombre]['diagnostico'] = diagnostico(
        Alimentadores(app, proyecto, [obra.alimentador]), obra.alimentador, {}, {})
    variacion.Deactivate()
    cerrar_lo_abierto(app, fila, plan)                                        # 042:RF-19
    # 016:RF-94: con lo que dice DIgSILENT y lo que se probó, para corregir la causa y no solo saber que no converge.
    fila['avisos'].append(f'Con la obra, el flujo de «{nombre}» no converge: queda inactiva '
                          'en ese caso y se conserva en el proyecto'
                          + (f'; se probó: {" | ".join(intentos)}' if intentos else '')
                          + (f'; DIgSILENT dice: {" | ".join(dice[-3:])}' if dice else '') + '.')


def _misma_variacion(a, b) -> bool:
    try:
        return a.GetFullName() == b.GetFullName()
    except Exception:  # noqa: BLE001
        return a is b


def cerrar_lo_abierto(app, fila: dict, plan: dict | None = None) -> list[str]:
    """042:RF-19: abrir es dato del escenario; con la obra inactiva, lo abierto se vuelve a cerrar en el caso activo.

    081:RF-81: también lo que quedó fuera de servicio, que ``GetCalcRelevantObjects`` no devuelve; y sale del registro.
    """
    cerrados = []
    for entrada in fila.get('abiertos') or []:
        clase, nombre = entrada[0], entrada[1]
        for obj in _con_nombre(app, clase, nombre, entrada[3] if len(entrada) > 3 else None):
            _cerrar(clase, obj)
            cerrados.append(nombre)
    reabiertos = []
    for entrada in fila.get('cerrados') or []:                                   # 098:RF-21
        for obj in _con_nombre(app, entrada[0], entrada[1], entrada[3] if len(entrada) > 3 else None):
            _reabrir(entrada[0], obj)
            reabiertos.append(entrada[1])
    if cerrados:
        fila.setdefault('avisos', []).append('La obra quedó inactiva: se vuelven a cerrar ' + ', '.join(cerrados)
                                             + ', que había abierto (042:RF-19).')
    if reabiertos:
        fila.setdefault('avisos', []).append('La obra quedó inactiva: se vuelven a abrir ' + ', '.join(reabiertos)
                                             + ', que había cerrado (098:RF-21).')
    if plan is not None:
        quitar_aperturas(plan, [fila])
    return cerrados


# =========================================================================== aperturas (081:RF-80 a RF-85)
# Abrir un tramo o una llave es dato de operación: con el escenario del caso activo, DIgSILENT lo guarda en el escenario y
# no en la etapa de la variación que graba (042:RF-19; referencia de Python de PF 2024, IntScenario: «Saves the current
# active value of all operational attributes», y el escenario manda sobre la red). Borrar la variación de una variante no
# lo deshace. Pisco (2026-11-07): la escalera se cortó mientras medía una transferencia (087:RF-31) y «Con proyecto» se
# quedó con SEC_1091_1055499 y SEC_1091_957116 fuera de servicio, 724 barras de media sin tensión y la confirmación
# conjunta rehaciendo obras sobre una red rota. Por eso cada apertura se anota antes de hacerla, en la fila y en disco, y
# se restituye al borrar la variante o al empezar la orden siguiente.

def _con_nombre(app, clase: str, nombre: str, ruta: str | None = None) -> list:
    """Los elementos con ese nombre, también fuera de servicio: ``GetCalcRelevantObjects`` no devuelve esos (RF-81).

    098:RF-12: con ``ruta`` (el nombre completo), solo ese. Un interruptor de cubículo no tiene nombre único («Switch»
    en cada tramo que parte ``SplitLine``): sin ella se habrían cerrado todos los del mismo nombre."""
    # Por el nombre también aquí: el doble filtra el patrón solo por la clase.
    vivos = [o for o in (app.GetCalcRelevantObjects(f'{nombre}.{clase}') or []) if getattr(o, 'loc_name', nombre) == nombre]
    if not vivos and hasattr(app, 'GetProjectFolder'):
        donde = app.GetProjectFolder('netdat') or app.GetActiveProject()
        vivos = [o for o in ((donde.GetContents(f'{nombre}.{clase}', 1) if donde is not None else None) or [])
                 if o.loc_name == nombre and o.GetClassName() == clase]
    return [o for o in vivos if o.GetFullName() == ruta] if ruta else vivos


def _reabrir(clase: str, obj) -> None:
    """098:RF-21: lo que una obra cerró (el enlace existente), otra vez abierto."""
    if clase in ('ElmCoup', 'StaSwitch'):
        obj.on_off = 0
    else:
        obj.outserv = 1


def cerrar_anotado(ctx, clase: str, obj) -> None:
    """098:RF-21: como :func:`abrir`, pero al revés: anota que se cierra, en la fila y en disco, y después cierra.

    El enlace existente de una transferencia se cierra en «Con proyecto»; al borrar la variante evaluada o si la orden
    muere, se vuelve a abrir (081:RF-81, RF-82). Por su nombre completo (098:RF-19)."""
    caso = getattr(ctx.app.GetActiveStudyCase(), 'loc_name', '') or ''
    completo = obj.GetFullName()
    ctx.fila.setdefault('cerrados', []).append([clase, obj.loc_name, caso, completo])
    if ctx.plan.get('project'):
        ruta = fichero_aperturas(ctx.plan)
        entradas = leer_aperturas(ruta)
        entradas.append({'proyecto': ctx.plan['project'], 'caso': caso, 'clase': clase, 'nombre': obj.loc_name,
                         'variacion': ctx.fila.get('variacion') or '', 'evaluando': bool(ctx.plan.get('evaluando')),
                         'fecha': time.strftime('%Y-%m-%dT%H:%M:%S'), 'ruta': completo, 'accion': 'cerrar'})
        try:
            escribir_aperturas(ruta, entradas)
        except OSError as exc:
            ctx.fila.setdefault('avisos', []).append(f'No se pudo anotar en disco el cierre de {obj.loc_name}: {exc} '
                                                     '(098:RF-21).')
    _cerrar(clase, obj)


def _cerrar(clase: str, obj) -> None:
    if clase in ('ElmCoup', 'StaSwitch'):
        obj.on_off = 1
    if clase != 'StaSwitch':
        obj.outserv = 0


def abrir(ctx, clase: str, obj) -> None:
    """081:RF-80: anota la apertura en la fila y en el registro de disco, y después abre."""
    caso = getattr(ctx.app.GetActiveStudyCase(), 'loc_name', '') or ''
    # 098:RF-12: un interruptor de cubículo va con su nombre completo; su nombre no es único.
    completo = obj.GetFullName() if clase == 'StaSwitch' else None
    ctx.fila.setdefault('abiertos', []).append([clase, obj.loc_name, caso] + ([completo] if completo else []))  # 042:RF-19
    if ctx.plan.get('project'):
        ruta = fichero_aperturas(ctx.plan)
        entradas = leer_aperturas(ruta)
        entradas.append({'proyecto': ctx.plan['project'], 'caso': caso, 'clase': clase, 'nombre': obj.loc_name,
                         'variacion': ctx.fila.get('variacion') or '', 'evaluando': bool(ctx.plan.get('evaluando')),
                         'fecha': time.strftime('%Y-%m-%dT%H:%M:%S'), **({'ruta': completo} if completo else {})})
        try:
            escribir_aperturas(ruta, entradas)
        except OSError as exc:
            ctx.fila.setdefault('avisos', []).append(f'No se pudo anotar en disco la apertura de {obj.loc_name}: {exc}; '
                                                     'si la orden muere, no se restituirá sola (081:RF-80).')
    if clase in ('ElmCoup', 'StaSwitch'):
        obj.on_off = 0
    else:
        obj.outserv = 1


def quitar_aperturas(plan: dict, filas: list[dict]) -> None:
    """Saca del registro las aperturas de ``filas``: ya restituidas, o de una obra que queda aplicada (RF-81)."""
    if not plan.get('project'):
        return
    propias = [{'caso': (e[2] if len(e) > 2 else ''), 'clase': e[0], 'nombre': e[1]}
               for f in filas for e in list(f.get('abiertos') or []) + list(f.get('cerrados') or [])]
    propias += [{'caso': e.get('caso') or '', 'clase': e.get('clase'), 'nombre': e.get('nombre')}      # 098:RF-34
                for f in filas for e in f.get('valores') or []]
    if not propias:
        return
    ruta = fichero_aperturas(plan)
    entradas = leer_aperturas(ruta)
    # Sin la variación en la comparación: al fallar una obra, su fila pierde el nombre de la variación (``_grabar_una``).
    quedan = [e for e in entradas if e.get('accion') in ACCIONES_ESPECIALES
              or not any(misma_apertura({**e, 'variacion': None}, {**p, 'variacion': None}) for p in propias)]
    if len(quedan) != len(entradas):
        try:
            escribir_aperturas(ruta, quedan)
        except OSError:
            pass


def restituir_lo_abierto(app, casos: dict, filas: list[dict], plan: dict) -> list[str]:
    """081:RF-81: lo que abrieron las obras de una variante, otra vez cerrado en el caso donde se abrió.

    Al borrar la variante se borra lo que grabó su variación, pero no lo que el escenario guardó al abrir."""
    por_caso: dict[str, list] = {}
    for f in filas:
        for accion in ('abiertos', 'cerrados'):                                  # 098:RF-21: también lo cerrado
            for e in f.get(accion) or []:
                por_caso.setdefault(e[2] if len(e) > 2 else '', []).append((accion, e))
    if not por_caso:
        return []
    por_nombre = {c.loc_name: c for c in casos.values()}
    cerrados = []
    for caso, entradas in por_caso.items():
        if por_nombre.get(caso) is not None:
            por_nombre[caso].Activate()
        for accion, e in entradas:
            for obj in _con_nombre(app, e[0], e[1], e[3] if len(e) > 3 else None):
                (_reabrir if accion == 'cerrados' else _cerrar)(e[0], obj)
                cerrados.append(e[1])
        guardar_escenario(app)             # 118:RF-72: el sorteo guardó la maniobra; sin esto, al reabrir el caso vuelve
    quitar_aperturas(plan, filas)
    return cerrados


def restituir_pendientes(app, plan: dict, casos: dict, informe: dict) -> list[dict]:
    """081:RF-82: al empezar una orden, lo que dejó abierto una orden de obras que no terminó, otra vez cerrado.

    Lo de una obra aplicada (no evaluada) cuya variación sigue activa en su caso es la obra: se respeta. Lo restituido se
    guarda en el escenario del caso y el informe lo dice con su lista."""
    if not plan.get('project'):
        return []
    ruta = fichero_aperturas(plan)
    todas = [e for e in leer_aperturas(ruta) if e.get('proyecto') in (None, plan['project'])]
    especiales = [e for e in todas if e.get('accion') in ACCIONES_ESPECIALES]
    recuperadas = ([] if plan.get('solo_aperturas')
                   else _recuperar_especiales(app, plan, casos, especiales, informe))      # 098:RF-36
    entradas = [e for e in todas if e.get('accion') not in ACCIONES_ESPECIALES]
    if not entradas:
        return recuperadas
    por_nombre = {c.loc_name: c for c in casos.values()}
    carpeta = app.GetProjectFolder('scheme')
    existen = {v.loc_name for v in ((carpeta.GetContents('*.IntScheme', 1) if carpeta else None) or [])}
    inicial = app.GetActiveStudyCase()
    restituidas: list[dict] = []
    respetadas: list[dict] = []
    quedan: list[dict] = []
    try:
        for caso in dict.fromkeys(e.get('caso') or '' for e in entradas):
            objeto_caso = por_nombre.get(caso)
            grupo = [e for e in entradas if (e.get('caso') or '') == caso]
            if objeto_caso is None:
                quedan += grupo          # de otro año o de un caso que no se ha abierto: espera a su orden
                continue
            objeto_caso.Activate()
            activas = {v.loc_name for v in app.GetActiveNetworkVariations() or []}
            hechas = 0
            for e in grupo:
                if not e.get('evaluando') and e.get('variacion') and e['variacion'] in activas:
                    respetadas.append(e)
                    continue
                if e.get('accion') == 'valor':                                  # 098:RF-34
                    objs = ([_ldf_del_caso(app, objeto_caso)] if e.get('clase') == 'ComLdf'
                            else _con_nombre(app, e['clase'], e['nombre'], e.get('ruta')))
                    for obj in objs:
                        if obj is not None:
                            setattr(obj, e['atributo'], e.get('valor'))
                            hechas += 1
                    restituidas.append(e)
                    continue
                for obj in _con_nombre(app, e['clase'], e['nombre'], e.get('ruta')):
                    (_reabrir if e.get('accion') == 'cerrar' else _cerrar)(e['clase'], obj)       # 098:RF-21
                    hechas += 1
                restituidas.append(e)
            escenario = app.GetActiveScenario()
            if hechas and escenario is not None:
                escenario.Save()
    finally:
        if inicial is not None and app.GetActiveStudyCase() is not inicial:
            inicial.Activate()
    try:
        # Lo especial que sigue vigente (el valor original del flujo, la sustitución en curso de esta orden) se queda.
        vigentes = [e for e in leer_aperturas(ruta) if e.get('accion') in ACCIONES_ESPECIALES]
        escribir_aperturas(ruta, quedan + vigentes)
    except OSError:
        pass
    if restituidas:
        nombres = ', '.join(sorted({f"{e['nombre']} en «{e.get('caso')}»" for e in restituidas}))
        informe.setdefault('avisos', []).append(
            f'Una orden de obras anterior no terminó y dejó abierto {nombres}: se vuelve a cerrar, como estaba (081:RF-82).')
        sueltas = sorted({e['variacion'] for e in restituidas if e.get('evaluando') and e.get('variacion') in existen})
        if sueltas:
            informe['avisos'].append('Quedan en el proyecto las variaciones de la evaluación cortada: '
                                     + ', '.join(sueltas) + '; retírelas con las obras del alimentador.')
    informe['aperturas_restituidas'] = [{k: e.get(k) for k in ('caso', 'clase', 'nombre', 'variacion')} for e in restituidas]
    return restituidas


def _esquemas(app) -> dict:
    carpeta = app.GetProjectFolder('scheme')
    return {v.loc_name: v for v in ((carpeta.GetContents('*.IntScheme', 1) if carpeta is not None else None) or [])}


def _diario(plan: dict, entrada: dict) -> None:
    """098:RF-36: el paso de una sustitución en el registro de disco, para completarla o deshacerla si la orden muere."""
    ruta = fichero_aperturas(plan)
    entradas = [e for e in leer_aperturas(ruta) if not (e.get('accion') == entrada.get('accion')
                                                         and e.get('id') == entrada.get('id'))]
    escribir_aperturas(ruta, entradas + [entrada])


def _quitar_diario(plan: dict, accion: str, ident: str) -> None:
    """Saca la entrada del diario; un fallo de disco no deshace nada: se queda y la siguiente orden la mira (098:RF-36)."""
    try:
        ruta = fichero_aperturas(plan)
        entradas = leer_aperturas(ruta)
        quedan = [e for e in entradas if not (e.get('accion') == accion and e.get('id') == ident)]
        if len(quedan) != len(entradas):
            escribir_aperturas(ruta, quedan)
    except OSError:
        pass


def _leer_diario(plan: dict, accion: str, ident: str) -> dict | None:
    try:
        return next((e for e in leer_aperturas(fichero_aperturas(plan))
                     if e.get('accion') == accion and e.get('id') == ident), None)
    except OSError:
        return None


def _anotar_creada(plan: dict, nombre: str) -> None:
    """098:RF-36: el nombre exacto de cada variación que crea la obra nueva de una sustitución, en su diario, en cuanto se
    crea: si algo falla, se borra esa y ninguna otra (una ``Obra_*`` que el operador cree entre medias no se toca)."""
    ident = plan.get('sustitucion_en_curso')
    if not ident or not plan.get('project'):
        return
    try:
        entrada = _leer_diario(plan, 'sustitucion', ident)
        if entrada is not None:
            entrada['creadas'] = list(dict.fromkeys(list(entrada.get('creadas') or []) + [nombre]))
            _diario(plan, entrada)
    except OSError:
        pass


def anotar_apartadas(plan: dict, caso, nombres: list[str], operacion=None) -> str | None:
    """098:RF-36: la obra que se aparta de la medida por su nombre, anotada antes, con su operación: si la orden muere con
    ella apartada, la siguiente la vuelve a activar y le devuelve su operación (:func:`restituir_pendientes`)."""
    if not nombres or not plan.get('project'):
        return None
    ident = f'{time.time_ns():x}'
    try:
        _diario(plan, {'accion': 'apartada', 'id': ident, 'proyecto': plan['project'],
                       'caso': getattr(caso, 'loc_name', '') or '', 'variaciones': list(nombres),
                       'operacion': list(operacion or []), 'operacion_deshecha': False,
                       'fecha': time.strftime('%Y-%m-%dT%H:%M:%S')})
    except OSError:
        return None
    return ident


def apartar_obras_con_su_operacion(app, plan: dict, casos: dict, ident: str | None, avisos: list[str]) -> set[str]:
    """098:RF-36 (H): medir «sin ella» una obra con operación (una maniobra, una transferencia, un regulador) es medirla
    también sin lo que abrió, cerró o activó en el flujo: se deshace, anotado en su diario, y vuelve al terminar."""
    operacion = list(plan.get('operacion_apartadas') or [])
    if not operacion or not ident:
        return set()
    entrada = _leer_diario(plan, 'apartada', ident)
    if entrada is not None:
        entrada['operacion_deshecha'] = True
        _diario(plan, entrada)
    return deshacer_operacion(app, plan, casos, operacion, avisos)


def devolver_y_releer(app, caso, variaciones: list) -> list[str]:
    """087:RF-77: activa otra vez en ``caso`` las variaciones apartadas y lo comprueba releyendo las activas; la que no
    aparece se activa una vez más. Devuelve las que siguen sin volver (vacía si todas volvieron).

    «Delete en etapa no deshace» (2026-11): lo que se cree hecho en DIgSILENT se relee; una carga apartada para medir
    que no vuelve dejaría «Con proyecto» sin ella sin que nadie lo dijera."""
    if not variaciones:
        return []
    caso.Activate()
    for v in variaciones:
        v.Activate()
    faltan = list(variaciones)
    for _intento in range(2):
        activas = {v.loc_name for v in app.GetActiveNetworkVariations() or []}
        faltan = [v for v in faltan if v.loc_name not in activas]
        if not faltan:
            return []
        for v in faltan:
            v.Activate()
    return sorted(v.loc_name for v in faltan)


def devolver_apartadas(app, plan: dict, casos: dict, ident: str | None, ajenas: list) -> list[str]:
    """098:RF-36: lo apartado, otra vez activo, y la operación de la obra apartada, otra vez como la dejó.

    087:RF-77: devuelve las apartadas que, releídas, no volvieron a quedar activas."""
    faltan: list[str] = []
    try:
        if ajenas:
            faltan = devolver_y_releer(app, casos['con'], ajenas)
    finally:
        try:
            entrada = _leer_diario(plan, 'apartada', ident) if ident else None
            if entrada is not None and entrada.get('operacion_deshecha'):
                _guardar_escenarios(app, casos, rehacer_operacion(app, plan, casos, entrada.get('operacion') or []))
        finally:
            if ident:
                _quitar_diario(plan, 'apartada', ident)
    return faltan


def avisar_no_devueltas(informe: dict, faltan: list[str]) -> None:
    """087:RF-77: lo apartado que la relectura no halla activo se dice en el informe, no se calla."""
    if faltan:
        informe['no_devueltas'] = list(faltan)
        informe.setdefault('avisos', []).append(
            'No volvieron a quedar activas en «Con proyecto» tras medir: ' + ', '.join(faltan)
            + '; actívelas antes de seguir.')


def _reactivar(app, caso, nombres) -> list[str]:
    if caso is not None:
        caso.Activate()
    activas = {v.loc_name for v in app.GetActiveNetworkVariations() or []}
    esquemas = _esquemas(app)
    hechas = []
    for n in nombres or ():
        v = esquemas.get(n)
        if v is not None and n not in activas:
            v.Activate()
            hechas.append(n)
    return hechas


def _de_obra(nombre: str, feeders) -> bool:
    """098:RF-36: solo se borra una variación de obra de los alimentadores de la orden, nunca otra cosa."""
    return str(nombre).startswith('Obra_') and any(es_obra_de(str(nombre), f) for f in feeders or ())


def _borrar_variaciones(app, casos: dict, nombres, feeders) -> tuple[list[str], list[str]]:
    """098:RF-36: la obra vieja retirada por sus nombres exactos, una a una (si una no se deja borrar, las demás sí), con
    un reintento; las que siguen, desactivadas en cada caso. Devuelve las borradas y las que quedan."""
    pedidas = [n for n in nombres or () if _de_obra(n, feeders)]
    for _intento in range(2):
        esquemas = _esquemas(app)
        for n in pedidas:
            v = esquemas.get(n)
            if v is None:
                continue
            try:
                for rol in ('sin', 'con'):
                    if rol in casos:
                        casos[rol].Activate()
                        v.Deactivate()
                v.Delete()
            except Exception:  # noqa: BLE001 - una que no se borra no impide las demás; se dice al final
                continue
        if not set(pedidas) & set(_esquemas(app)):
            break
    quedan = sorted(set(pedidas) & set(_esquemas(app)))
    return [n for n in pedidas if n not in quedan], quedan


def _borrar_creadas(app, casos: dict, nombres, feeders) -> list[str]:
    """098:RF-36: lo creado por la obra nueva de una sustitución que no queda, por sus nombres exactos del diario: es
    temporal de esta orden. Devuelve las que no se dejaron desactivar o borrar."""
    esquemas = _esquemas(app)
    quedan = []
    nombres = [n for n in nombres or () if _de_obra(n, feeders)]
    for n in nombres:
        v = esquemas.get(n)
        if v is None:
            continue
        try:
            for rol in ('sin', 'con'):
                if rol in casos:
                    casos[rol].Activate()
                    v.Deactivate()
            v.Delete()
        except Exception:  # noqa: BLE001 - se dice y la vieja no se reactiva encima
            quedan.append(n)
    return sorted(set(quedan) | (set(nombres or ()) & set(_esquemas(app))))


def _hay_original(plan: dict, caso_nombre: str) -> bool:
    try:
        return any(e.get('accion') == 'original' and e.get('proyecto') == plan.get('project')
                   and e.get('caso') == caso_nombre for e in leer_aperturas(fichero_aperturas(plan)))
    except OSError:
        return False


def deshacer_operacion(app, plan: dict, casos: dict, filas: list[dict], avisos: list[str]) -> set[str]:
    """098:RF-34, RF-36: lo que hicieron en la operación las obras de ``filas`` (lo abierto, lo cerrado, las tomas), como
    estaba; el ajuste de tomas del flujo, como antes de la primera obra con regulador si ya no queda ninguna (con su
    valor guardado; en las obras de antes de guardarlo, con el de la obra, con la misma guarda). Devuelve los casos
    donde algo cambió."""
    cambiados: set[str] = set()
    for f in filas:
        for accion in ('abiertos', 'cerrados'):
            for e in f.get(accion) or []:
                caso = e[2] if len(e) > 2 else ''
                if restituir_lo_abierto(app, casos, [{accion: [e]}], plan):
                    cambiados.add(caso)
    valores = [e for f in filas for e in f.get('valores') or []
               if not (e.get('clase') == 'ComLdf' and e.get('atributo') == 'iopt_at'
                       and _hay_original(plan, e.get('caso') or ''))]
    for e in valores:
        if restituir_valores(app, casos, [e], avisos):
            cambiados.add(e.get('caso') or '')
    if restituir_flujo_original(app, plan, casos, avisos):
        cambiados |= {c.loc_name for c in casos.values()}
    return cambiados


def rehacer_operacion(app, plan: dict, casos: dict, filas: list[dict]) -> set[str]:
    """098:RF-36: la operación de las obras de ``filas`` otra vez como la dejaron: lo abierto, abierto; lo cerrado,
    cerrado; los valores, el que pusieron (el ajuste de tomas, activo, con su valor de antes guardado otra vez)."""
    por_nombre = {c.loc_name: c for c in casos.values()}
    cambiados: set[str] = set()
    for f in filas:
        for accion in ('abiertos', 'cerrados'):
            for e in f.get(accion) or []:
                caso = e[2] if len(e) > 2 else ''
                if por_nombre.get(caso) is not None:
                    por_nombre[caso].Activate()
                for obj in _con_nombre(app, e[0], e[1], e[3] if len(e) > 3 else None):
                    (_reabrir if accion == 'abiertos' else _cerrar)(e[0], obj)
                    cambiados.add(caso)
        for e in f.get('valores') or []:
            nuevo = e.get('nuevo', 1 if e.get('clase') == 'ComLdf' else None)
            if nuevo is None:
                continue
            caso = por_nombre.get(e.get('caso'))
            if caso is not None:
                caso.Activate()
            objs = ([_ldf_del_caso(app, caso)] if e.get('clase') == 'ComLdf'
                    else _con_nombre(app, e['clase'], e['nombre'], e.get('ruta')))
            for o in objs:
                if o is None or getattr(o, e['atributo'], None) == nuevo:
                    continue
                if e.get('clase') == 'ComLdf' and caso is not None:
                    _guardar_original(plan, caso, e['atributo'], getattr(o, e['atributo'], 0))          # 098:RF-34
                setattr(o, e['atributo'], nuevo)
                cambiados.add(e.get('caso') or '')
    return cambiados


def _guardar_escenarios(app, casos: dict, nombres: set[str]) -> None:
    """Guarda el escenario solo de los casos donde algo cambió: guardar otro guardaba lo ajeno (098:RF-36)."""
    if not nombres:
        return
    for c in casos.values():
        if c.loc_name in nombres:
            c.Activate()
            escenario = app.GetActiveScenario() if hasattr(app, 'GetActiveScenario') else None
            if escenario is not None:
                escenario.Save()


def deshacer_sustitucion(app, plan: dict, casos: dict, creadas, viejas, operacion, operacion_nueva,
                         operacion_deshecha: bool, avisos: list[str], feeders) -> None:
    """098:RF-36: la nueva, fuera (lo que hizo en la operación y lo que creó, por sus nombres); la vieja, otra vez activa
    con su operación. La vieja no se recrea: nunca se borró. Si lo nuevo no se deja quitar, la vieja no se reactiva
    encima: se dice. Cada paso en su ``try``."""
    cambiados: set[str] = set()
    quedan: list[str] = []
    try:
        cambiados |= deshacer_operacion(app, plan, casos, list(operacion_nueva or []), avisos)
    finally:
        try:
            quedan = _borrar_creadas(app, casos, creadas, feeders)
        finally:
            try:
                if quedan:
                    avisos.append('No se pudo quitar lo creado de la obra nueva (' + ', '.join(quedan) + '): la vieja '
                                  'no se reactiva encima; revise «Con proyecto».')
                else:
                    _reactivar(app, casos.get('con'), viejas)
            finally:
                try:
                    if operacion_deshecha and not quedan:
                        cambiados |= rehacer_operacion(app, plan, casos, list(operacion or []))
                finally:
                    _guardar_escenarios(app, casos, cambiados)


class _Deshacer(Exception):
    """La obra nueva de una sustitución no quedó como debía: se deshace (098:RF-36)."""


class _Cancelada(_Deshacer):
    """086:RF-184: el operador canceló la sustitución con la nueva ya creada: se deshace como si no hubiera quedado."""


def _por_que_no_queda(hecho: dict, casos_con: set[str]) -> str | None:
    """098:RF-36: por qué la obra nueva no quedó. ``casos_activos`` dice el papel («Con proyecto»), no el nombre del caso
    del año («Con proyecto 2026»): se aceptan los dos."""
    if hecho.get('error'):
        return str(hecho['error'])
    filas = hecho.get('obras') or []
    if not filas:
        return 'no se creó ninguna obra'
    for f in filas:
        if f.get('error'):
            return f"{f.get('variacion') or f.get('clase')}: {f['error']}"
        if not f.get('variacion'):
            return f"{f.get('clase')}: no se creó su variación"
        if not casos_con & set(f.get('casos_activos') or []):
            return f"{f['variacion']} no quedó activa en «{sorted(casos_con)[0]}»"
        if not all(x.get('converge') for x in (f.get('flujo') or {}).values()):
            return f"con {f['variacion']} el flujo no converge"
    return None


def _operacion_de(filas) -> list[dict]:
    return [{'variacion': f.get('variacion'), **{k: f[k] for k in ('abiertos', 'cerrados', 'valores') if f.get(k)}}
            for f in filas or [] if any(f.get(k) for k in ('abiertos', 'cerrados', 'valores'))]


def sustituir(app, plan: dict, *, cancelado=lambda: False) -> tuple[dict, int]:
    """098:RF-36: la obra nueva en lugar de la vieja de la escalera, sin quedarse nunca sin obra.

    Con la vieja desactivada por su nombre en «Con proyecto» y su operación deshecha (guardada en el escenario), se
    aplica la nueva; si queda activa y su flujo converge, desde ahí solo se va hacia delante: se borra la vieja (con un
    reintento) y lo que no se deje borrar queda desactivado y se dice. Si algo falla antes (también una excepción o la
    orden cortada), se borra lo creado de la nueva (por sus nombres exactos, anotados al crearse) con su operación, y la
    vieja vuelve, activa y con su operación. Cada paso va al registro de disco: si el proceso muere,
    :func:`restituir_pendientes` completa o deshace.

    086:RF-184: ``cancelado`` (el fichero de cancelación) se mira antes de tocar nada y con la nueva creada, antes de
    darla por buena: cancelar antes no cambia nada; después, deshace la nueva y deja la vieja como estaba. Desde que la
    nueva se da por buena ya no se mira: borrar la vieja a medias dejaría el proyecto sin ninguna de las dos.
    """
    s = dict(plan.get('sustituir') or {})
    viejas = [str(x) for x in s.get('variaciones') or []]
    operacion = list(s.get('operacion') or [])
    base: dict[str, Any] = {'project': plan.get('project'), 'modo': 'sustituir', 'obras': [], 'avisos': []}
    if not viejas:
        return {**base, 'error': 'sin las variaciones de la obra que se sustituye'}, 2
    proyecto = activar_proyecto(app, plan['project'], plan.get('folder'))
    if proyecto is None:
        return {**base, 'error': f"no existe el proyecto {plan['project']!r} en DIgSILENT"}, 2
    casos = casos_del_plan(app, plan)
    if 'con' not in casos:
        return {**base, 'error': 'falta «Con proyecto»'}, 2
    feeders = sorted({str(f) for f in plan.get('feeders') or ()} | {str(o.get('alimentador')) for o in plan.get('obras') or []}
                     | ({str(s['alimentador'])} if s.get('alimentador') else set()))
    if cancelado():                                                                           # 086:RF-184
        return {**base, 'cancelado': True,
                'error': 'cancelado antes de empezar: la obra vieja sigue como estaba'}, 2
    ident = f'{time.time_ns():x}'
    entrada = {'accion': 'sustitucion', 'id': ident, 'proyecto': plan['project'], 'caso': casos['con'].loc_name,
               'paso': 'inicio', 'viejas': viejas, 'operacion': operacion, 'apartadas': [], 'creadas': [],
               'feeders': feeders, 'obras': list(plan.get('obras') or []), 'eleccion': s.get('eleccion'),
               'fecha': time.strftime('%Y-%m-%dT%H:%M:%S')}
    _diario(plan, entrada)
    plan_en_curso = {**plan, 'sustituir': None, 'sustitucion_en_curso': ident}
    inicial = app.GetActiveStudyCase()
    hecho: dict = {}
    apartadas: list[str] = []
    deshecha = False
    try:
        try:
            casos['con'].Activate()
            activas = {v.loc_name for v in app.GetActiveNetworkVariations() or []}
            esquemas = _esquemas(app)
            apartadas = [n for n in viejas if n in activas]
            entrada.update(paso='vieja_apartada', apartadas=apartadas)
            _diario(plan, entrada)
            for n in apartadas:
                esquemas[n].Deactivate()
            entrada['paso'] = 'operacion_deshecha'
            _diario(plan, entrada)
            deshecha = True
            _guardar_escenarios(app, casos, deshacer_operacion(app, plan, casos, operacion, base['avisos']))
            hecho, _rc = aplicar(app, plan_en_curso)
            entrada = _leer_diario(plan, 'sustitucion', ident) or entrada
            creadas = [f['variacion'] for f in hecho.get('obras') or [] if f.get('variacion')]
            entrada.update(paso='nueva_creada', creadas=list(dict.fromkeys(list(entrada.get('creadas') or []) + creadas)),
                           operacion_nueva=_operacion_de(hecho.get('obras')),
                           nuevas=[{'variacion': f['variacion'], 'obra': (plan.get('obras') or [])[int(f['obra']) - 1]}
                                   for f in hecho.get('obras') or []
                                   if f.get('variacion') and 1 <= int(f.get('obra') or 0) <= len(plan.get('obras') or [])])
            _diario(plan, entrada)
            if cancelado():                                                                   # 086:RF-184
                raise _Cancelada('cancelada por el operador antes de dar la nueva por buena')
            motivo = _por_que_no_queda(hecho, {NOMBRES['con'], casos['con'].loc_name})
            if motivo:
                raise _Deshacer(motivo)
            entrada['paso'] = 'nueva_verificada'
            _diario(plan, entrada)
        except BaseException as exc:
            leida = _leer_diario(plan, 'sustitucion', ident) or entrada
            creadas = list(dict.fromkeys(list(leida.get('creadas') or [])
                                         + [f['variacion'] for f in (hecho or {}).get('obras') or [] if f.get('variacion')]))
            try:
                deshacer_sustitucion(app, plan, casos, creadas, apartadas, operacion, _operacion_de((hecho or {}).get('obras')),
                                     deshecha, base['avisos'], feeders)
            finally:
                try:
                    # Lo que la nueva anotó al abrir y no llegó a quitar del registro, como estaba (081:RF-82).
                    restituir_pendientes(app, plan_en_curso, casos, {'avisos': base['avisos']})
                finally:
                    _quitar_diario(plan, 'sustitucion', ident)
            informe = {**base, **(hecho or {})}
            motivo = str(exc) or type(exc).__name__
            for f in informe.get('obras') or []:
                f['error'] = f'deshecha: {motivo}'
            informe['sustitucion'] = {'hecha': False, 'motivo': motivo, 'deshechas': creadas}
            if isinstance(exc, _Cancelada):
                informe['cancelado'] = True
            informe['avisos'] = list(informe.get('avisos') or []) + base['avisos'] + [
                f'La obra nueva no queda ({motivo}): se deshace lo creado y vuelve la vieja, activa.']
            if isinstance(exc, _Deshacer):
                return informe, 2
            raise
        # Desde aquí, hacia delante: la nueva está comprobada; nunca se deshace.
        sin_borrar: list[str] = []
        borradas: list[str] = []
        try:
            borradas, sin_borrar = _borrar_variaciones(app, casos, viejas, feeders)
        except Exception as exc:  # noqa: BLE001 - la nueva se queda; lo que no se borró se dice
            sin_borrar = sorted(set(viejas) & set(_esquemas(app)))
            base['avisos'].append(f'Al borrar la obra vieja: {exc}.')
        if sin_borrar:
            try:
                casos['con'].Activate()
                for n in sin_borrar:
                    v = _esquemas(app).get(n)
                    if v is not None:
                        v.Deactivate()
            except Exception:  # noqa: BLE001
                pass
        hecho['sustitucion'] = {'hecha': True, 'retiradas': borradas, 'sin_borrar': sin_borrar,
                                'nuevas': [f['variacion'] for f in hecho.get('obras') or [] if f.get('variacion')]}
        hecho['avisos'] = list(hecho.get('avisos') or []) + base['avisos']
        if sin_borrar:
            hecho['avisos'].append('La obra vieja no se borró entera: quedan ' + ', '.join(sin_borrar)
                                   + ', desactivadas en «Con proyecto»; retírelas a mano.')
        _quitar_diario(plan, 'sustitucion', ident)
        return hecho, 0 if not sin_borrar else 2
    finally:
        if inicial is not None and app.GetActiveStudyCase() is not inicial:
            inicial.Activate()


def _recuperar_especiales(app, plan: dict, casos: dict, especiales: list[dict], informe: dict) -> list[dict]:
    """098:RF-36: lo que dejó a medias una orden que murió: la sustitución se completa si la nueva ya quedó comprobada y
    se deshace si no; la obra apartada de la medida vuelve a estar activa, con su operación. Lo de la orden en curso no
    se toca (``sustitucion_en_curso``, ``diarios_en_curso``)."""
    hechas = []
    en_curso = {plan.get('sustitucion_en_curso')} | set(plan.get('diarios_en_curso') or ())
    for e in especiales:
        if e.get('id') in en_curso:
            continue
        avisos = informe.setdefault('avisos', [])
        if e.get('accion') == 'sustitucion':
            feeders = e.get('feeders') or []
            if e.get('paso') == 'nueva_verificada':
                borradas, quedan = _borrar_variaciones(app, casos, e.get('viejas') or [], feeders)
                avisos.append('Una sustitución quedó a medias con la obra nueva ya comprobada: se borra la vieja, '
                              + ', '.join(borradas or quedan) + '.')
            else:
                deshacer_sustitucion(app, plan, casos, e.get('creadas') or [], e.get('apartadas') or [],
                                     e.get('operacion') or [], e.get('operacion_nueva') or [],
                                     e.get('paso') in ('operacion_deshecha', 'nueva_creada'), avisos, feeders)
                avisos.append('Una sustitución quedó a medias: se deshace la obra nueva ('
                              + (', '.join(e.get('creadas') or []) or 'nada') + ') y la vieja vuelve, activa.')
            _quitar_diario(plan, 'sustitucion', e['id'])
            hechas.append(e)
        elif e.get('accion') == 'apartada':
            por_nombre = {c.loc_name: c for c in casos.values()}
            vueltas = _reactivar(app, por_nombre.get(e.get('caso')), e.get('variaciones') or [])
            if e.get('operacion_deshecha'):
                _guardar_escenarios(app, casos, rehacer_operacion(app, plan, casos, e.get('operacion') or []))
            if vueltas:
                avisos.append('Una medida que se cortó dejó apartada ' + ', '.join(vueltas)
                              + ': vuelve a estar activa.')
            _quitar_diario(plan, 'apartada', e['id'])
            hechas.append(e)
    if hechas:
        informe['especiales_recuperadas'] = [{k: e.get(k) for k in ('accion', 'paso', 'viejas', 'variaciones', 'nuevas',
                                                                    'eleccion', 'proyecto')}
                                             for e in hechas]
    return hechas


def _barras_de_elemento(clase: str, obj) -> list:
    """Las barras que une un elemento de :data:`ESTADO_SERVICIO`; de una llave, las de su cubículo y su elemento."""
    if clase == 'StaSwitch':
        cub = obj.GetParent()
        barras = [getattr(cub, 'cterm', None)]
        elem = getattr(cub, 'obj_id', None)
        if elem is not None:
            barras += [getattr(getattr(elem, a, None), 'cterm', None) for a in ('bus1', 'bus2', 'bushv', 'buslv')]
        return [b for b in barras if b is not None]
    return [b for b in (getattr(getattr(obj, a, None), 'cterm', None) for a in ('bus1', 'bus2', 'bushv', 'buslv'))
            if b is not None]


def _estado_servicio(app) -> dict[str, tuple]:
    """Por nombre completo, de cada elemento que corta un camino: ``(clase, objeto, fuera, valores)``. Una pasada por
    clase sobre los datos de red, que traen también lo fuera de servicio (P2: nunca una por alimentador)."""
    donde = app.GetProjectFolder('netdat') or app.GetActiveProject()
    out = {}
    for clase, atributos in ESTADO_SERVICIO.items():
        for o in ((donde.GetContents(f'*.{clase}', 1) if donde is not None else None) or []):
            valores = {a: getattr(o, a, None) for a in atributos}
            out[o.GetFullName()] = (clase, o, fuera_de_servicio(clase, valores), valores)
    return out


def _sin_tension(app) -> set[str] | None:
    """Las barras sin tensión tras un flujo (``ElmTerm.IsEnergized`` a 0); ``None`` si DIgSILENT no lo sabe."""
    flujo_de_carga(app)
    out, sabe = set(), False
    for b in app.GetCalcRelevantObjects('*.ElmTerm') or []:
        try:
            estado = int(b.IsEnergized())
        except Exception:  # noqa: BLE001 - sin el dato, no cuenta
            continue
        if estado in (0, 1):
            sabe = True
        if estado == 0:
            out.add(b.loc_name)
    return out if sabe else None


def comprobar_servicio_con_proyecto(app, plan: dict, casos: dict, informe: dict) -> dict:
    """081:RF-83 a RF-85: lo que está fuera de servicio o abierto en «Con proyecto» y en servicio en «Sin proyecto», sin
    variación activa que lo explique, vuelve a como está en «Sin proyecto» si es un resto; si puede ser del operador, se
    avisa sin tocarlo.

    Explica una diferencia la variación activa de «Con proyecto» (de obra o de carga nueva) que graba el elemento o una
    de sus barras. Es un resto lo anotado en el registro de aperturas y lo que deja sin tensión barras que en «Sin
    proyecto» la tienen.
    """
    resultado: dict[str, Any] = {'restituidos': [], 'respetados': [], 'explicados': []}
    if 'sin' not in casos or 'con' not in casos:
        return resultado
    inicial = app.GetActiveStudyCase()
    try:
        casos['sin'].Activate()
        sin = _estado_servicio(app)
        casos['con'].Activate()
        con = _estado_servicio(app)
        candidatos = [{'clave': k, 'nombre': f'{v[1].loc_name} ({v[0]})', 'clase': v[0], 'objeto': v[1]}
                      for k, v in con.items() if v[2] and k in sin and not sin[k][2]]
        if not candidatos:
            return resultado
        grabados = set()
        for v in app.GetActiveNetworkVariations() or []:
            grabados |= {r.rsplit('\\', 1)[-1] for r in _grabados(v)}
        explicados = {c['clave'] for c in candidatos
                      if f"{c['objeto'].loc_name}.{c['clase']}" in grabados
                      or any(f'{b.loc_name}.ElmTerm' in grabados for b in _barras_de_elemento(c['clase'], c['objeto']))}
        anotadas = {(e.get('clase'), e.get('nombre')) for e in leer_aperturas(fichero_aperturas(plan))
                    if plan.get('project') and e.get('caso') in (None, '', casos['con'].loc_name)}
        anotados = {c['clave'] for c in candidatos if (c['clase'], c['objeto'].loc_name) in anotadas}
        dudosos = [c for c in candidatos if c['clave'] not in explicados and c['clave'] not in anotados]
        cortan: set[str] = set()
        if dudosos:
            muertas_con = _sin_tension(app)
            casos['sin'].Activate()
            muertas_sin = _sin_tension(app)
            casos['con'].Activate()
            if muertas_con is not None and muertas_sin is not None:
                nuevas = muertas_con - muertas_sin
                cortan = {c['clave'] for c in dudosos
                          if any(b.loc_name in nuevas for b in _barras_de_elemento(c['clase'], c['objeto']))}
        clasificado = clasificar_restos(candidatos, explicados=explicados, cortan=cortan, anotados=anotados)
        resultado['explicados'] = clasificado['explicados']
        resultado['respetados'] = clasificado['respetar']
        a_restituir = [c for c in candidatos if c['clave'] not in explicados and c['clave'] in anotados | cortan]
        nombre_con = casos['con'].loc_name
        if a_restituir:
            escenario = app.GetActiveScenario()
            if escenario is None:
                # RF-85: sin escenario, escribir el servicio cambiaría la red de todos los casos, no solo «Con proyecto».
                resultado['sin_escenario'] = sorted(c['nombre'] for c in a_restituir)
                informe.setdefault('avisos', []).append(
                    f'«{nombre_con}» no tiene escenario de operación: no se restituyen '
                    + ', '.join(resultado['sin_escenario']) + ', fuera de servicio o abiertos sin variación que lo '
                    'explique (081:RF-85).')
            else:
                for c in a_restituir:
                    for a, v in sin[c['clave']][3].items():          # los valores leídos en «Sin proyecto»
                        if v is not None:
                            setattr(c['objeto'], a, v)
                    resultado['restituidos'].append(c['nombre'])
                escenario.Save()
                informe.setdefault('avisos', []).append(
                    f'«{nombre_con}» tenía fuera de servicio o abiertos, sin ninguna variación que lo explique, '
                    + ', '.join(resultado['restituidos']) + f', que en «{casos["sin"].loc_name}» están en servicio: '
                    'se vuelven a poner como allí en el escenario de «' + nombre_con + '» (081:RF-83).')
                restantes = [e for e in leer_aperturas(fichero_aperturas(plan))
                             if (e.get('clase'), e.get('nombre')) not in {(c['clase'], c['objeto'].loc_name)
                                                                          for c in a_restituir}]
                try:
                    escribir_aperturas(fichero_aperturas(plan), restantes)
                except OSError:
                    pass
        if resultado['respetados']:
            informe.setdefault('avisos', []).append(
                f'«{nombre_con}» tiene fuera de servicio o abiertos ' + ', '.join(resultado['respetados'])
                + f', en servicio en «{casos["sin"].loc_name}», sin variación que lo explique; no dejan barras sin tensión '
                'y pueden ser un cambio del operador: no se tocan (081:RF-84).')
    finally:
        if inicial is not None and app.GetActiveStudyCase() is not inicial:
            inicial.Activate()
    informe['servicio_con_proyecto'] = resultado
    return resultado


def _crear_con_proyecto(app, proyecto, casos, aplicadas, informe, plan: dict | None = None) -> None:
    """«Con proyecto» como copia de «Sin proyecto» con sus obras ya hechas (016:RF-11, RF-12).

    Usuario, 2026-10-14: «lo que se modifica en Sin proyecto debe pasar a Con proyecto y la
    copia se hace una vez modificado el Sin proyecto». La copia lleva las variaciones
    activas de «Sin proyecto», y con ellas las obras; aquí se comprueba que están activas
    y se ejecuta el flujo de «Con proyecto» con cada una.
    """
    anio = informe.get('anio_casos')                                    # 025:RF-41
    casos['con'] = crear_con_proyecto(app, casos['sin'], anio)
    informe['avisos'].append(f"El proyecto no tenía «{nombre_caso('con', anio)}»: se creó como "
                             f"copia de «{nombre_caso('sin', anio)}» después de aplicar sus obras.")
    carpeta = app.GetProjectFolder('scheme')
    por_nombre = {v.loc_name: v for v in (carpeta.GetContents('*.IntScheme', 1) if carpeta else [])}
    for obra, fila in aplicadas:
        variacion = por_nombre.get(fila.get('variacion'))
        if fila['error'] or variacion is None or NOMBRES['sin'] not in fila['casos_activos']:
            continue
        casos['con'].Activate()
        if variacion.loc_name not in {v.loc_name for v in (app.GetActiveNetworkVariations() or [])}:
            variacion.Activate()
        _flujo_con_la_obra(app, proyecto, casos, obra, fila, variacion, 'con', plan=plan)


def _comprobar_sin_proyecto(app, casos, alims, feeders, antes, informe) -> None:
    """RF-64 y RF-65: «Sin proyecto» igual que antes donde no hay obras activas."""
    casos['sin'].Activate()
    con_obras = {f['alimentador'] for f in informe['obras']
                 if NOMBRES['sin'] in f.get('casos_activos', [])}
    libres = [f for f in feeders if f not in con_obras]
    despues = medir_estado(app, alims, feeders)
    diferencias = diferencias_sin_proyecto(antes['feeders'], despues['feeders'], libres)
    informe['comprobacion'] = {'alimentadores': libres, 'diferencias': diferencias}
    for d in diferencias:
        informe['avisos'].append(
            f"En «Sin proyecto», {d['alimentador']} no tiene obras y su {d['medida']} pasó "
            f"de {d['antes']} a {d['despues']}: una obra tocó algo compartido.")


# =========================================================================== persistencia (048:RF-9)
#: Lo que se fotografía de cada clase en el caso de referencia: lo que una obra escribe (tipo, ternas, servicio,
#: estado de los interruptores, escalones, tomas, demanda). Sin flujo: dos flujos de la misma red no dan las mismas
#: cifras al decimal, y la cabecera de los alimentadores sin obras ya la compara RF-64.
ATRIBUTOS_FOTO = {
    'ElmLne': ('typ_id', 'nlnum', 'outserv', 'dline'),
    'ElmTr2': ('typ_id', 'outserv', 'nntap'),
    'ElmShnt': ('outserv', 'ncapx', 'ncapa', 'qcapn'),
    'ElmVoltreg': ('typ_id', 'outserv', 'usetp'),
    'ElmTerm': ('outserv', 'uknom'),
    'ElmCoup': ('on_off', 'outserv'),
    'StaSwitch': ('on_off',),
    'ElmLod': ('plini', 'qlini', 'scale0', 'outserv'),
}


def leer_foto(app, caso) -> dict:
    """La foto del caso (048:RF-9): una pasada por clase sobre toda la red, nunca una por alimentador (P2).

    Toda la red y no solo la de las obras: lo que una obra no debe tocar es justamente lo que no es suyo (un
    tipo compartido, la carga de otro alimentador).
    """
    caso.Activate()
    filas = []
    for clase, atributos in ATRIBUTOS_FOTO.items():
        for o in app.GetCalcRelevantObjects(f'*.{clase}') or []:
            filas.append({'nombre': o.GetFullName(), 'clase': clase,
                          'datos': {a: getattr(o, a, None) for a in atributos}})
    return foto_de_referencia(filas)


def roles_de_referencia(obras: list[Obra]) -> list[str]:
    """Los casos que las obras no deben cambiar: el «Caso base» siempre (011:RF-58); «Sin proyecto» si ninguna es de allí."""
    return ['base'] + ([] if any(NOMBRES['sin'] in o.casos for o in obras) else ['sin'])


def releer_obras(app, filas: list[dict], casos: dict) -> dict[str, dict]:
    """De cada variación de las obras, leída de nuevo del proyecto: si está, cuánto graba y en qué casos está activa.

    Lo activo se lee una vez por caso, no una por obra.
    """
    carpeta = app.GetProjectFolder('scheme')
    por_nombre = {v.loc_name: v for v in (carpeta.GetContents('*.IntScheme', 1) if carpeta else []) or []}
    activas, sin_vigor, perdidos = {}, {}, {}
    for rol in NOMBRES:
        if rol in casos:
            casos[rol].Activate()
            for fila in filas:
                # 098:RF-75: la consigna es dato del escenario y su variación queda vacía: se relee su valor.
                for e in (fila.get('valores') or []) if fila.get('clase') == 'consigna' else []:
                    if e.get('caso_ruta') == _ruta_de(casos[rol]):
                        obj = next(iter(_con_nombre(app, e['clase'], e['nombre'], e.get('ruta') or None)), None)
                        hay = getattr(obj, e['atributo'], None)
                        if hay is None or abs(float(hay) - float(e['nuevo'])) > 1e-6:
                            perdidos.setdefault(fila.get('variacion'), []).append(
                                f"{e['nombre']}: {e['atributo']} es {hay} y se puso {e['nuevo']}")
            hora = int(getattr(casos[rol], 'iStudyTime', 0) or 0)
            vivas = list(app.GetActiveNetworkVariations() or [])
            activas[NOMBRES[rol]] = {v.loc_name for v in vivas}
            # 081:RF-78: una etapa posterior a la hora del caso no se aplica aunque su variación esté activa.
            sin_vigor[NOMBRES[rol]] = {v.loc_name for v in vivas if (etapas := v.GetContents('*.IntSstage') or [])
                                       and all(int(getattr(s, 'tAcTime', 0) or 0) > hora for s in etapas)}
    out = {}
    for fila in filas:
        nombre = fila.get('variacion')
        if not nombre:
            continue
        v = por_nombre.get(nombre)
        out[nombre] = {'existe': v is not None, 'objetos': len(_grabados(v)) if v is not None else 0,
                       'activa_en': [c for c, nombres in activas.items() if nombre in nombres],
                       'sin_vigor_en': [c for c, nombres in sin_vigor.items() if nombre in nombres],
                       **({'valores_perdidos': perdidos.get(nombre, [])} if fila.get('clase') == 'consigna' else {})}
    return out


def comprobar_persistencia(app, plan: dict, filas: list[dict], fotos_antes: dict[str, dict],
                           anio: int | None) -> dict:
    """048:RF-9: reabre el proyecto y relee las obras y la foto de los casos de referencia.

    Reabrir es desactivar y volver a activar el proyecto, como la lectura del gemelo (024:RF-27): lo que cuenta es
    lo guardado en la base de DIgSILENT, no lo que el proceso tenía en memoria al escribirlo. Deja activo el caso
    que DIgSILENT activa al reabrir, que es el último que tenía el proyecto (el del operador, que ``aplicar`` ya
    devolvió).
    """
    proyecto = app.GetActiveProject()
    if proyecto is not None:
        proyecto.Deactivate()
    proyecto = activar_proyecto(app, plan['project'], plan.get('folder'))
    if proyecto is None:
        return {'ok': False, 'reabierto': False, 'obras': [], 'referencias': {},
                'error': 'el proyecto no se pudo volver a activar para releer las obras'}
    casos = casos_del_plan(app, plan)
    inicial = app.GetActiveStudyCase()
    try:
        relectura = releer_obras(app, filas, casos)
        referencias = {NOMBRES[rol]: {'antes': foto, 'despues': leer_foto(app, casos[rol]) if rol in casos else None}
                       for rol, foto in fotos_antes.items()}
    finally:
        if inicial is not None and app.GetActiveStudyCase() is not inicial:
            inicial.Activate()
    return {**veredicto_persistencia(filas, relectura, referencias), 'reabierto': True}


def _avisos_de_persistencia(persistencia: dict, avisos: list[str]) -> None:
    for o in persistencia.get('obras') or []:
        if not o['ok']:
            avisos.append(f"La obra {o['variacion']} no persiste como se aplicó: {o['motivo']}.")
    for caso, ref in (persistencia.get('referencias') or {}).items():
        if not ref['igual']:
            avisos.append(f"Las obras cambiaron «{caso}», que es la referencia: {'; '.join(ref['cambios'][:5])}"
                          f"{' …' if ref['total_cambios'] > 5 else ''}.")
    if persistencia.get('error'):
        avisos.append(f"No se pudo comprobar que las obras persisten: {persistencia['error']}.")


#: Elementos con sitio en la red, y los atributos con sus barras (042:RF-36).
CLASES_CON_SITIO = ('ElmLne', 'ElmShnt', 'ElmVoltreg', 'ElmTerm', 'ElmTr2')


def _extremos_de(objeto) -> list:
    """Las barras de un elemento: él mismo si es barra; si no, las de sus conexiones."""
    if objeto.GetClassName() == 'ElmTerm':
        return [objeto]
    return [t for t in (getattr(getattr(objeto, a, None), 'cterm', None) for a in ('bus1', 'bus2', 'bushv', 'buslv'))
            if t is not None]


def _punto_de(barra, transformar, crs) -> dict | None:
    gps = gps_de(barra)
    if not gps:
        return None
    punto = {'barra': barra.loc_name, 'lat': gps[0], 'lon': gps[1]}
    if transformar is not None:
        este, norte = transformar.transform(gps[1], gps[0])
        punto.update(crs=crs, este=round(este, 1), norte=round(norte, 1))
    return punto


def georreferenciar_obras(app, filas: list[dict]) -> None:
    """042:RF-36: ``ubicacion`` de cada obra con su variación, con «Con proyecto» activo.

    Se lee de lo que grabó su etapa, sin saber de cada clase de obra: la que venga mañana también queda situada.
    """
    from convertersmartgrid.adaptadores.geography import make_transformer

    crs = datos_perfil().get('crs_origen')
    try:
        transformar = make_transformer('EPSG:4326', crs) if crs else None
    except (ImportError, ValueError):
        transformar = None
    vivos = {(clase, o.loc_name): o for clase in CLASES_CON_SITIO for o in app.GetCalcRelevantObjects(f'*.{clase}') or []}
    carpeta = app.GetProjectFolder('scheme')
    variaciones = {v.loc_name: v for v in (carpeta.GetContents('*.IntScheme', 1) if carpeta is not None else []) or []}
    for fila in filas:
        v = variaciones.get(fila.get('variacion'))
        if v is None:
            continue
        ubicacion = []
        for etapa in v.GetContents('*.IntSstage') or []:
            for o in etapa.GetContents('*', 1) or []:
                vivo = vivos.get((o.GetClassName(), o.loc_name))
                if vivo is None:
                    continue
                puntos = [p for p in (_punto_de(b, transformar, crs) for b in _extremos_de(vivo)) if p]
                ubicacion.append({'elemento': vivo.loc_name, 'clase': vivo.GetClassName(), 'puntos': puntos})
        fila['ubicacion'] = ubicacion
        if any(not u['puntos'] for u in ubicacion):
            fila.setdefault('avisos', []).append('Hay elementos de esta obra sin coordenadas en sus barras (042:RF-36).')


#: 042:RF-109: atributo del color de una variación («Variation Colour» del manual de PF 2024, 16.2); el primero que
#: tenga la versión instalada.
ATRIBUTOS_COLOR_VARIACION = ('icolor', 'iColor')


def _tiene(obj, atributo: str) -> bool:
    """Si el objeto tiene el atributo en esta versión de DIgSILENT, sin escribir nada para saberlo."""
    try:
        if hasattr(obj, 'HasAttribute'):
            return bool(obj.HasAttribute(atributo))
        obj.GetAttribute(atributo)
        return True
    except Exception:  # noqa: BLE001 - un atributo que no es de esta clase o versión
        return False


def _valor_de_estilo(valor, color):
    return color if valor == 'color' else valor


def _poner_estilo(obj, atributos: dict, color, avisos: set) -> bool:
    """Escribe los atributos del estilo que tenga el objeto; el que no tenga se dice una vez (042:RF-112). Cierto si
    cambió alguno."""
    cambio = False
    for atributo, valor in atributos.items():
        valor = _valor_de_estilo(valor, color)
        if valor is None or not _tiene(obj, atributo):
            avisos.add(f'{obj.GetClassName()}.{atributo}')
            continue
        if obj.GetAttribute(atributo) != valor:
            obj.SetAttribute(atributo, valor)
            cambio = True
    return cambio


def _con_estilo(obj, atributos: dict, color) -> bool:
    """Si el objeto lleva ya todos los atributos del estilo de obra: así se reconoce lo que marcó una obra retirada."""
    return bool(atributos) and all(_tiene(obj, a) and obj.GetAttribute(a) == _valor_de_estilo(v, color)
                                   for a, v in atributos.items())


#: 118:RF-64: lo que nunca es de una obra de esa clase. Solo las clases cuya variación toca un único tipo de equipo: una
#: migración de tensión o una SET nueva sí graban cargas y acopladores suyos.
AJENO_A_LA_OBRA = {'terna': ('ElmLod', 'ElmCoup'), 'seccion': ('ElmLod',), 'condensador': ('ElmLod', 'ElmCoup'),
                   'transformador': ('ElmLod', 'ElmCoup'), 'regulador': ('ElmLod', 'ElmCoup')}


def registros_ajenos(variaciones) -> dict[str, list[str]]:
    """118:RF-64: por variación de obra, los elementos grabados en ella que no son de esa obra.

    Con una etapa activa DIgSILENT siempre graba en alguna, y al terminar una obra queda grabando la suya: lo que se
    cambia después en el caso cae en ella. Nasca (2026-12-16): la obra de un transformador guardaba el acoplador de
    cabecera de otro alimentador, y una terna, 319 cargas; al apartar la obra se iba también eso."""
    salida: dict[str, list[str]] = {}
    for v in variaciones or ():
        clase = next((k for k in AJENO_A_LA_OBRA if v.loc_name.startswith(f'Obra_{k}_')), None)
        if clase is None:
            continue
        ajenos = sorted(o.loc_name for s in v.GetContents('*.IntSstage') or [] for o in s.GetContents() or []
                        if o.GetClassName() in AJENO_A_LA_OBRA[clase])
        if ajenos:
            salida[v.loc_name] = ajenos
    return salida


def _avisar_registros_ajenos(app, informe: dict) -> None:
    ajenos = registros_ajenos(app.GetActiveNetworkVariations())
    if not ajenos:
        return
    informe['registros_ajenos'] = ajenos
    informe['avisos'].append('Cada obra va en su variación y estas guardan elementos que no son suyos: ' + '; '.join(
        f'{n} ({", ".join(x[:3])}{f" y {len(x) - 3} más" if len(x) > 3 else ""})' for n, x in sorted(ajenos.items())) + '.')


def _resaltar_sin_tumbar(app, proyecto, informe: dict) -> None:
    """Marcar las obras en los diagramas no puede perder las obras ya aplicadas ni las ya retiradas."""
    try:
        informe['resaltado'] = resaltar_obras(app, proyecto)
        informe['avisos'] += informe['resaltado']['avisos']
    except Exception as exc:  # noqa: BLE001 - sin el estilo las obras calculan igual; se dice
        informe['avisos'].append(f'No se pudieron marcar las obras en los diagramas: {type(exc).__name__}: {exc}.')


#: 042:RF-121: las variaciones que crea el conversor y que no son obra ni carga nueva: quedan en el color normal.
AUXILIARES_DEL_CONVERSOR = ('Fichas_', 'SED_NTP_')


def colores_de_variaciones(nombres, estilo: dict) -> dict[str, int]:
    """042:RF-121: el color de cada variación: las ``Obra_*`` en orden de nombre con ``colores_obras`` (vuelve a empezar
    si hay más obras que colores), las ``Carga_*`` con ``color_cargas_nuevas`` y las auxiliares del conversor (fichas de
    conductores y de SED) con ``color_indice``. Las del operador, con otro nombre, no se tocan: su color es suyo."""
    paleta = list(estilo.get('colores_obras') or [estilo.get('color_indice')])
    obras = sorted(n for n in nombres if str(n).startswith('Obra_'))
    salida = {n: paleta[i % len(paleta)] for i, n in enumerate(obras)}
    for n in nombres:
        if n in salida:
            continue
        if str(n).startswith('Carga_'):
            salida[n] = estilo.get('color_cargas_nuevas')
        elif str(n).startswith(AUXILIARES_DEL_CONVERSOR):
            salida[n] = estilo.get('color_indice')
    return {n: c for n, c in salida.items() if c is not None}


def resaltar_obras(app, proyecto, estilo: dict | None = None) -> dict:
    """042:RF-109 a RF-112: las obras nuevas, coloreadas y achuradas en todos los diagramas, en cualquier proyecto.

    Usuario (2026-11-25): «los achurados y coloreados deben ser como se hizo en NA205_NA203, esto debe ser universal
    para cualquier proyecto en DIgSILENT para identificar las nuevas obras». Las obras son las variaciones ``Obra_*``,
    también las del operador: lo que no es de ninguna no se marca. Se hace con lo nativo de DIgSILENT: el color de
    cada variación y el coloreado «Modificaciones en variaciones» (``SetColscheme.SetColouring``), que pinta lo que la
    obra añade o cambia y deja de pintarlo solo cuando la obra se retira. Los atributos de ``grafico`` y ``conector``
    del estilo van a los símbolos de lo que las obras graban; los símbolos no están en la variación (016:RF-89), así
    que en cada pasada se recalcula todo: el que lleva el estilo de obra y ya no es de ninguna vuelve a ``normal``.
    Se llama con «Con proyecto» activo, después de dibujar las obras.
    """
    from convertersmartgrid.dominio.perfil_empresa import estilo_obras_graficas

    estilo = estilo_obras_graficas(datos_perfil()) if estilo is None else estilo
    hecho: dict[str, Any] = {'variaciones': [], 'graficos': 0, 'normales': 0, 'coloreado': [], 'avisos': []}
    sin_atributo: set[str] = set()
    # Índice de la paleta, como icolor de la variación e iCol del símbolo en NA203_NA205 (1 y 4): un ARGB de
    # EncodeColour en un atributo de paleta no daría el color pedido.
    color = estilo['color_indice']
    carpeta = app.GetProjectFolder('scheme')
    todas = list((carpeta.GetContents('*.IntScheme', 1) if carpeta is not None else None) or [])
    obras = sorted((v for v in todas if str(v.loc_name).startswith('Obra_')), key=lambda v: str(v.loc_name))
    # 042:RF-121: cada obra con su color (en orden de nombre, el mismo en cada pasada), las cargas nuevas con el suyo y
    # las demás variaciones (fichas de conductores, SED…) en el color normal, para que solo resalte lo que se propone.
    colores = colores_de_variaciones([str(v.loc_name) for v in todas], estilo)
    hecho['colores'] = {}
    de_obra: dict = {}
    for v in todas:
        objetivo = colores.get(str(v.loc_name))
        atributo = next((a for a in ATRIBUTOS_COLOR_VARIACION if _tiene(v, a)), None)
        if objetivo is not None and atributo is None:
            sin_atributo.add('IntScheme.' + '/'.join(ATRIBUTOS_COLOR_VARIACION))
        elif objetivo is not None:
            if v.GetAttribute(atributo) != objetivo:
                v.SetAttribute(atributo, objetivo)
            if v in obras:
                hecho['variaciones'].append(v.loc_name)
            hecho['colores'][v.loc_name] = objetivo
    for v in obras:
        for etapa in v.GetContents('*.IntSstage') or []:
            for o in etapa.GetContents('*', 1) or []:
                de_obra.setdefault((o.GetClassName(), o.loc_name), colores.get(str(v.loc_name), color))
    if estilo['grafico'] or estilo['conector']:
        for net in proyecto.GetContents('*.IntGrfnet', 1) or []:
            for grf in net.GetContents('*.IntGrf') or []:
                obj = getattr(grf, 'pDataObj', None)
                if obj is None:
                    continue
                conectores = list(grf.GetContents('*.IntGrfcon') or []) if estilo['conector'] else []
                if (obj.GetClassName(), obj.loc_name) in de_obra:
                    propio = de_obra[(obj.GetClassName(), obj.loc_name)]          # 042:RF-121: el de su obra
                    cambio = _poner_estilo(grf, estilo['grafico'], propio, sin_atributo)
                    for con in conectores:
                        cambio = _poner_estilo(con, estilo['conector'], propio, sin_atributo) or cambio
                    hecho['graficos'] += 1
                elif any(_con_estilo(grf, estilo['grafico'], c)
                         or any(_con_estilo(k, estilo['conector'], c) for k in conectores)
                         for c in {color, *(estilo.get('colores_obras') or [])}):        # 042:RF-121
                    normal = estilo['normal']
                    _poner_estilo(grf, {a: normal[a] for a in estilo['grafico']}, color, sin_atributo)
                    for con in conectores:
                        _poner_estilo(con, {a: normal[a] for a in estilo['conector']}, color, sin_atributo)
                    hecho['normales'] += 1
    if estilo.get('modo'):
        for esquema in proyecto.GetContents('*.SetColscheme', 1) or []:
            for pagina in estilo['paginas']:
                try:
                    ok = esquema.SetColouring(str(pagina), -1, -1, estilo['modo'])
                except Exception as exc:  # noqa: BLE001 - un esquema que no se deja no impide los demás
                    ok, sin_atributo = 0, sin_atributo | {f'SetColscheme.SetColouring ({type(exc).__name__})'}
                hecho['coloreado'].append({'esquema': esquema.loc_name, 'pagina': pagina, 'ok': bool(ok)})
        if not hecho['coloreado']:
            hecho['avisos'].append('El proyecto no tiene esquema de coloreado (SetColscheme): las obras se ven con su '
                                   'color al elegir «Modificaciones en variaciones» en el coloreado del diagrama.')
    if sin_atributo:
        hecho['avisos'].append('Esta versión de DIgSILENT no tiene, del estilo de las obras, '
                               + ', '.join(sorted(sin_atributo)) + '; se omiten.')
    return hecho


def aplicar(app, plan: dict, *, simular: bool = False,
            cancelado=lambda: False) -> tuple[dict, int]:
    """Simula o aplica las obras del plan. Devuelve (informe, código de salida)."""
    informe: dict[str, Any] = {'project': plan.get('project'),
                               'modo': 'simular' if simular else 'aplicar', 'obras': [],
                               'avisos': [], 'cancelado': False, 'comprobacion': None}
    try:
        obras = [validar_obra(o) for o in plan.get('obras') or []]
    except ObrasError as exc:
        return {**informe, 'error': f'obra no válida: {exc}'}, 2
    if not obras:
        return {**informe, 'error': 'el plan no trae obras'}, 2
    proyecto = activar_proyecto(app, plan['project'], plan.get('folder'))
    if proyecto is None:
        return {**informe, 'error': f"no existe el proyecto {plan['project']!r} en DIgSILENT"}, 2
    # 025:RF-41: con ``anio_casos``, las obras van a los casos de ese año; los de otro año
    # no se tocan. Las obras siguen nombrando su caso por su papel («Sin/Con proyecto»).
    anio = informe['anio_casos'] = anio_del_plan(plan)
    casos = casos_del_plan(app, plan)
    if 'base' not in casos or 'sin' not in casos:
        return {**informe, 'error': f"el proyecto no tiene los casos «Caso base» y "
                                    f"«{nombre_caso('sin', anio)}»: prepare los casos primero"}, 2

    feeders = sorted({o.alimentador for o in obras} | {o.cede for o in obras if o.cede} | {o.vecino for o in obras if o.vecino}
                     | set(plan.get('feeders') or []))
    evaluando = bool(plan.get('evaluando'))
    if not evaluando:
        restituir_pendientes(app, plan, casos, informe)                           # 081:RF-82
    alims = Alimentadores(app, proyecto, feeders)
    inicial = app.GetActiveStudyCase()
    # 025:RF-69: la obra elegida por la escalera se comprueba con las cargas nuevas de los
    # alimentadores sin resolver apartadas, como se evaluó; vuelven al terminar.
    ajenas = []
    if 'con' in casos and (plan.get('apartar_cargas_de') or plan.get('apartar_variaciones')):
        casos['con'].Activate()
        ajenas = _apartar_cargas_de(app, list(plan.get('apartar_cargas_de') or []),
                                    plan.get('apartar_variaciones'))                  # 042:RF-2
    try:
        casos['sin'].Activate()
        redes, tipos, avisos = _leer(app, plan, alims, feeders, obras, casos)
        informe['avisos'] += avisos
        carpeta = app.GetProjectFolder('scheme')
        ocupadas = [v.loc_name for v in (carpeta.GetContents('*.IntScheme', 1) if carpeta else [])]
        filas = plan_simulacion(obras, redes, tipos, variaciones=ocupadas)
        if simular:                                                       # RF-69
            informe['obras'] = filas
            return informe, 2 if any(f['error'] for f in filas) else 0
        # 025:RF-49: al evaluar variantes de la escalera, sus obras se miden y se borran: ni
        # sincronizar, ni comprobar «Sin proyecto», que no tocan, ni dibujarlas.
        if not evaluando:
            # 048:RF-9: la foto de los casos de referencia antes de escribir nada, también de la sincronización.
            fotos_antes = {rol: leer_foto(app, casos[rol]) for rol in roles_de_referencia(obras) if rol in casos}
            casos['sin'].Activate()
        if 'con' in casos and not evaluando:                     # 014:RF-31 a RF-34
            informe['sin_a_con'] = sin_a_con_proyecto(app, casos, plan.get('no_copiar_a_con') or ())   # 098:RF-48
            informe['avisos'] += informe['sin_a_con']['avisos']
        for fila in filas:
            if not fila['error'] and fila['clase'] not in CONSTRUCTORES:
                fila['error'] = f"las obras de clase {fila['clase']} todavía no se pueden aplicar"

        antes = {'converged': False} if evaluando else medir_estado(app, alims, feeders)  # RF-64
        if not antes['converged'] and not evaluando:
            informe['avisos'].append('«Sin proyecto» no converge antes de las obras: no se puede '
                                     'comprobar después que no cambió.')
        # Sin «Con proyecto», primero las obras de «Sin proyecto»; después se crea «Con
        # proyecto» como su copia, y luego van las que son solo de «Con proyecto» (016:RF-12).
        pares = list(enumerate(zip(obras, filas)))
        if 'con' not in casos:
            pares.sort(key=lambda p: NOMBRES['sin'] not in p[1][0].casos)
        hechas: list[tuple[int, tuple]] = []
        for i, (obra, fila) in pares:
            if cancelado():
                informe['cancelado'] = True
                break
            if 'con' not in casos and NOMBRES['sin'] not in obra.casos:
                _crear_con_proyecto(app, proyecto, casos, [p for _, p in hechas], informe, plan)
            if not fila['error']:
                _aplicar_una(app, plan, proyecto, casos, alims, obra, fila, redes[obra.alimentador],
                             redes, conjunto=bool(plan.get('en_conjunto')))
            hechas.append((i, (obra, fila)))
        if plan.get('en_conjunto') and not informe['cancelado']:
            informe['plan_completo'] = flujo_del_plan(app, proyecto, casos, [f for _, (_, f) in hechas], plan)
        if 'con' not in casos and not informe['cancelado']:
            _crear_con_proyecto(app, proyecto, casos, [p for _, p in hechas], informe, plan)
        informe['obras'] = [fila for _, (_, fila) in sorted(hechas, key=lambda h: h[0])]
        if not evaluando:
            # 081:RF-81: lo que abrieron las obras que quedan aplicadas es parte de ellas: sale del registro. Lo de una
            # variante evaluada lo restituye ``evaluar`` al borrarla.
            quitar_aperturas(plan, informe['obras'])
        if antes['converged']:
            _comprobar_sin_proyecto(app, casos, alims, feeders, antes, informe)
        if 'con' in casos and not evaluando and any(f.get('variacion') for f in informe['obras']):
            # 016:RF-89: el enlace y las mitades de un tramo partido, en el diagrama; en
            # «Con proyecto», que tiene también las obras de «Sin proyecto».
            casos['con'].Activate()
            try:
                georreferenciar_obras(app, informe['obras'])             # 042:RF-36
            except Exception as exc:  # noqa: BLE001 - situarlas no puede perder las obras ya aplicadas
                informe['avisos'].append(f'No se pudieron leer las coordenadas de las obras: {exc}.')
            informe['dibujo'] = completar_diagrama(app, proyecto)
            _resaltar_sin_tumbar(app, proyecto, informe)                          # 042:RF-109 a RF-112
            _avisar_registros_ajenos(app, informe)                                # 118:RF-64
    finally:
        # 087:RF-77: las cargas apartadas para aplicar la elegida vuelven, comprobado con una relectura.
        avisar_no_devueltas(informe, devolver_y_releer(app, casos['con'], ajenas) if ajenas else [])
        if inicial is not None and app.GetActiveStudyCase() is not inicial:
            inicial.Activate()

    if not evaluando:
        try:
            informe['persistencia'] = comprobar_persistencia(app, plan, informe['obras'], fotos_antes, anio)
        except Exception as exc:  # noqa: BLE001 - releer no puede perder las obras ya aplicadas
            informe['persistencia'] = {'ok': False, 'reabierto': False, 'obras': [], 'referencias': {},
                                       'error': f'{type(exc).__name__}: {exc}'}
        _avisos_de_persistencia(informe['persistencia'], informe['avisos'])
    fallos = any(f['error'] or not all(x['converge'] for x in f.get('flujo', {}).values())
                 for f in informe['obras'])
    diferencias = bool((informe['comprobacion'] or {}).get('diferencias'))
    sin_persistir = not evaluando and not informe['persistencia']['ok']
    return informe, 2 if fallos or diferencias or sin_persistir or informe['cancelado'] else 0


# =========================================================================== escalera optimizada
def _resultado(obj, atributo: str) -> float | None:
    try:
        v = obj.GetAttribute(atributo)
    except Exception:  # noqa: BLE001 - sin resultado del flujo
        return None
    return float(v) if isinstance(v, (int, float)) and math.isfinite(float(v)) else None


def fases_de_tipo(tipo) -> int:
    """042:RF-140: las fases (1, 2 o 3) del tipo de un tramo, ``nlnph``; sin el dato, 3.

    NJA202 (2026-12-04): los 23 tramos monofásicos y los 3 bifásicos del camino de 98 km pasaban a un tipo trifásico con
    la sección y el flujo de «Con proyecto» dejaba de converger (``rc`` 1, ninguna tensión); solo con los trifásicos,
    converge. La escalera lee las fases para no cambiarles el tipo."""
    try:
        n = int(getattr(tipo, 'nlnph', 3) or 3)
    except (TypeError, ValueError):
        return 3
    return n if n in (1, 2, 3) else 3


@contextlib.contextmanager
def bancos_fuera_en_valle(alims, feeders):
    """073:RF-43: los bancos (``ElmShnt``) de los alimentadores del perfil en ``bancos_automaticos_en_valle``, fuera de
    servicio mientras se mide el valle, y como estaban al salir.

    Usuario (Chincha, 2026-12-14): CA101 quedaba a 1,076 p.u. a demanda media con sus 4 bancos de calibración fijos, y el
    valle rechazaba todo banco nuevo y la sección escalonada: «desactiva los bancos». El oráculo hace lo mismo
    (``optimizacion_oraculo.Oraculo.en_valle``): los dos juzgan con la misma red."""
    from convertersmartgrid.adaptadores.optimizacion_oraculo import bancos_automaticos_en_valle

    marcados = bancos_automaticos_en_valle()
    apagados = []
    try:
        for f in feeders or ():
            elm = (getattr(alims, 'elm', None) or {}).get(f) if str(f) in marcados else None
            for banco in (elm.GetObjs('ElmShnt') if elm is not None else []) or []:
                if not int(getattr(banco, 'outserv', 0) or 0):
                    banco.outserv = 1
                    apagados.append(banco)
        yield apagados
    finally:
        for banco in apagados:
            banco.outserv = 0


def reponer_cargas(app, plan: dict) -> tuple[dict, int]:
    """042:RF-32: activa en «Con proyecto» las variaciones de ``variaciones`` que estén desactivadas."""
    informe: dict[str, Any] = {'project': plan.get('project'), 'modo': 'reponer_cargas', 'repuestas': [], 'avisos': []}
    proyecto = activar_proyecto(app, plan['project'], plan.get('folder'))
    if proyecto is None:
        return {**informe, 'error': f"no existe el proyecto {plan['project']!r} en DIgSILENT"}, 2
    anio = anio_del_plan(plan)
    casos = casos_del_plan(app, plan)
    if con_o_copia(app, casos, anio, informe.setdefault('avisos', [])) is None:                   # 098:RF-53
        return {**informe, 'error': f"falta «{nombre_caso('con', anio)}»"}, 2
    # 042:RF-200: con «Cargas nuevas», «Con proyecto» tiene sus mismas cargas del bloque y nada más de cargas; la lista
    # de la última aplicación ya no manda.
    from casos_pf import caso_cargas_nuevas

    nuevas = caso_cargas_nuevas(app, anio) if plan.get('flujo_nuevo') else None     # 042:RF-192: el existente, igual
    if nuevas is not None:
        # 042:RF-200, RF-202 (usuario, Chincha 2026-12-14): «Con proyecto» ya existe con las obras de los alimentadores que
        # cumplen; se trabaja sobre él, sin copiarlo de nuevo ni renovar escenarios. Cada orden lo copiaba otra vez desde
        # «Cargas nuevas» y renombraba el anterior: un riesgo para lo ya hecho en los demás alimentadores.
        apartar = set(plan.get('apartar') or ())
        inicial = app.GetActiveStudyCase()
        try:
            # 042:RF-201: la carga que el operador aparta («va a otro punto de diseño») se desactiva en los dos casos.
            for c in (nuevas, casos['con']):
                c.Activate()
                for v in app.GetActiveNetworkVariations() or []:
                    if v.loc_name in apartar:
                        v.Deactivate()
                        informe.setdefault('apartadas', []).append(f'{v.loc_name} ({c.loc_name})')
        finally:
            if inicial is not None:
                inicial.Activate()
        if informe.get('apartadas'):
            informe['avisos'].append(f"Apartadas por el operador, desactivadas: {', '.join(informe['apartadas'])}.")
        # 042:RF-200: la carga que no dejó converger «Cargas nuevas» queda allí desactivada y el caso convergido; en «Con
        # proyecto» se activa, porque las obras son las que la resuelven (la de 1750 kW de TM105).
        _activar_variaciones_en_con(app, casos['con'], set(plan.get('variaciones') or ()) - apartar, informe)
        _lineas_de_carga_a_su_demanda(app, set(plan.get('variaciones') or ()) - apartar, plan, informe)  # 118:RF-53
        if informe['repuestas']:
            informe['avisos'].append(f"Activadas en «{casos['con'].loc_name}» para resolverlas con obras (en «{nuevas.loc_name}» "
                                     f"no dejaron converger): {', '.join(informe['repuestas'])}.")
        return informe, 0
    _activar_variaciones_en_con(app, casos['con'], set(plan.get('variaciones') or ()), informe)
    _lineas_de_carga_a_su_demanda(app, set(plan.get('variaciones') or ()), plan, informe)    # 118:RF-53
    return informe, 0


def _lineas_de_carga_a_su_demanda(app, nombres: set[str], plan: dict, informe: dict) -> None:
    """118:RF-53: la línea propia de cada carga del bloque, con los circuitos que pide su demanda, en su variación; lo
    cambiado va al informe. Va aquí porque ninguna obra puede tocarla: se graban con las cargas apartadas."""
    from cargas_pf import linea_a_su_demanda

    carpeta = app.GetProjectFolder('scheme')
    limite = float(_limites(plan).cargabilidad_max_pct or 100.0)
    for v in (carpeta.GetContents('*.IntScheme', 1) if carpeta is not None else []) or []:
        if v.loc_name not in nombres:
            continue
        cambio = linea_a_su_demanda(v, limite)
        if cambio:
            informe.setdefault('lineas_corregidas', []).append(cambio)
            informe['avisos'].append(f"{cambio['linea']} ({v.loc_name}): no lleva sus {cambio['corriente_a']:.0f} A; pasa "
                                     f"de {cambio['circuitos_antes']} a {cambio['circuitos']} circuitos.")


def _activar_variaciones_en_con(app, con, nombres: set[str], informe: dict) -> None:
    """042:RF-32: activa en ``con`` las variaciones de ``nombres`` que estén desactivadas; las repuestas van al informe."""
    inicial = app.GetActiveStudyCase()
    try:
        con.Activate()
        activas = {v.loc_name for v in app.GetActiveNetworkVariations() or []}
        carpeta = app.GetProjectFolder('scheme')
        for v in (carpeta.GetContents('*.IntScheme', 1) if carpeta is not None else []) or []:
            if v.loc_name in nombres and v.loc_name not in activas:
                v.Activate()
                informe['repuestas'].append(v.loc_name)
        ahora = {v.loc_name for v in app.GetActiveNetworkVariations() or []}
        if faltan := sorted(nombres - ahora):
            informe['avisos'].append(f"No se pudieron activar: {', '.join(faltan)}.")
    finally:
        if inicial is not None:
            inicial.Activate()


def verificar_manuales(app, plan: dict) -> tuple[dict, int]:
    """118:RF-74: los alimentadores del plan con cambios hechos a mano en «Con proyecto» y, con un flujo, si cumplen la
    norma. No propone, no costea y no retira nada; solo pone al día las etapas fechadas después de la hora del caso y las
    obras que ya existen, con lo añadido después en su zona (:func:`obras_al_dia`).

    Usuario (Chincha, 2026-12-17): «cuando hay cambios manuales en físico en DIgSILENT, el conversor solo debe correr los
    flujos; no le interesa si las obras puestas cuestan más o menos, solo ver si están dentro de normativa». La escalera
    seguía midiendo variantes sobre un alimentador que el operador ya había cerrado."""
    from cargas_pf import _norma_tras_bloque
    from casos_pf import cambios_a_mano

    informe: dict[str, Any] = {'project': plan.get('project'), 'modo': 'verificar_manuales', 'manuales': {}, 'avisos': []}
    proyecto = activar_proyecto(app, plan['project'], plan.get('folder'))
    if proyecto is None:
        return {**informe, 'error': f"no existe el proyecto {plan['project']!r} en DIgSILENT"}, 2
    casos = casos_del_plan(app, plan)
    if casos.get('con') is None or casos.get('sin') is None:
        return informe, 0                                     # sin «Con proyecto» no hay nada puesto a mano en él
    al_dia = obras_al_dia(app, casos)                                              # 118:RF-109, RF-110
    if al_dia['corregidas']:
        informe['obras_al_dia'] = al_dia['corregidas']
        informe['avisos'].append('Las obras de «Con proyecto» se extienden a lo añadido después en su zona: '
                                 + '; '.join(al_dia['corregidas'][:12]) + '.')
    informe['avisos'] += al_dia['avisos']
    inicial = app.GetActiveStudyCase()
    try:
        alims = Alimentadores(app, proyecto, plan.get('feeders') or [])
        pedir = (app, casos, plan.get('feeders') or [], alims, plan.get('registradas') or ())
        informe['manuales'], sin_lugar = cambios_a_mano(*pedir)
        if informe['manuales'] or sin_lugar:
            # Lo que graba una etapa posterior a la hora del caso no está en la red: el banco de 450 kvar que puso el
            # operador (2026-12-02, con el caso al 2026-10-05) no era de ningún alimentador hasta adelantarla.
            informe['etapas_adelantadas'] = etapas_al_dia(app)
            informe['manuales'], sin_lugar = cambios_a_mano(*pedir)
        if sin_lugar:
            informe['avisos'].append('Variaciones puestas a mano en «Con proyecto» fuera de los alimentadores marcados: '
                                     + ', '.join(sin_lugar) + '.')
        if informe['manuales']:
            informe['converge'], informe['mensajes'] = flujo_con_mensajes(app)
            if informe['converge']:
                informe.update(_norma_tras_bloque(alims, list(informe['manuales'])))
    finally:
        if inicial is not None:
            inicial.Activate()
    return informe, 0


def es_obra_de(nombre: str, alimentador: str) -> bool:
    """``Obra_<clase>_<alimentador>`` (042:RF-60, RF-145); la regla vive en ``aplicacion.obras_pf`` desde la 042:RF-152,
    que la comparte con el guion de cargas."""
    from convertersmartgrid.aplicacion.obras_pf import es_obra_de as _es_obra_de

    return _es_obra_de(nombre, alimentador)


#: 118:RF-63: con lo que empieza la descripción de la obra que un replanteo dejó fuera.
MARCA_REPLANTEO = 'Apartada en el replanteo'


def apartada_en_replanteo(variacion) -> bool:
    """118:RF-63: la obra que el operador dejó fuera al replantear, marcada en la descripción de su variación: se conserva
    en el proyecto y no se reactiva sola. Con la SET nueva de Nasca (2026-12-16) sobraban siete refuerzos y la corrida
    siguiente los habría vuelto a activar como si un fallo los hubiera apagado (042:RF-173)."""
    texto = getattr(variacion, 'desc', None) or ''
    texto = ' '.join(str(x) for x in texto) if isinstance(texto, (list, tuple)) else str(texto)
    return texto.startswith(MARCA_REPLANTEO)


def _sin_elemento(simbolo) -> bool:
    """Si el símbolo no representa nada. Al borrar la variación, DIgSILENT no vacía ``pDataObj``: sigue dando el elemento,
    ya en su papelera (``Set\\Tmp\\RecB``) y con ``IsDeleted() == 1``; medido en Nasca (2026-12-16), donde mirar solo si
    era ``None`` contaba 0 símbolos sueltos y los dejaba en el diagrama."""
    elemento = getattr(simbolo, 'pDataObj', None)
    if elemento is None:
        return True
    borrado = getattr(elemento, 'IsDeleted', None)
    return bool(borrado()) if callable(borrado) else False


def _simbolos_con_objeto(proyecto) -> list:
    """Los símbolos de los diagramas que hoy representan un elemento (118:RF-62)."""
    return [g for g in proyecto.GetContents('*.IntGrf', 1) or [] if not _sin_elemento(g)]


def _quitar_simbolos_sin_objeto(antes: list) -> int:
    """118:RF-62: borra de ``antes`` los símbolos que se quedaron sin elemento al retirar la obra; los que ya estaban sueltos
    no son suyos y no se tocan. Los símbolos no van en la variación: rehecha dos veces la SET nueva de Nasca
    (2026-12-16), el diagrama tenía tres juegos de sus líneas, dos sin nada detrás."""
    sueltos = [g for g in antes if _sin_elemento(g)]
    for g in sueltos:
        g.Delete()
    return len(sueltos)


def retirar_obras(app, plan: dict) -> tuple[dict, int]:
    """042:RF-60: borra las variaciones de obra ``variaciones`` de ``feeders``, por su nombre exacto; las de carga, las de
    otros alimentadores y las que no se nombran no se tocan.

    098:RF-36: la web nombra solo las que aplicó la escalera. Por el patrón ``Obra_<clase>_<alim>`` se borraban también
    las que el operador hizo desde la pestaña de obras (040:RF-8, 014:RF-3: un cambio manual se respeta y se avisa)."""
    informe: dict[str, Any] = {'project': plan.get('project'), 'modo': 'retirar_obras', 'retiradas': [], 'avisos': []}
    proyecto = activar_proyecto(app, plan['project'], plan.get('folder'))
    if proyecto is None:
        return {**informe, 'error': f"no existe el proyecto {plan['project']!r} en DIgSILENT"}, 2
    anio = anio_del_plan(plan)
    casos = casos_del_plan(app, plan)
    if con_o_copia(app, casos, anio, informe.setdefault('avisos', [])) is None:                   # 098:RF-53
        return {**informe, 'error': f"falta «{nombre_caso('con', anio)}»"}, 2
    inicial = app.GetActiveStudyCase()
    feeders = [str(f) for f in plan.get('feeders') or ()]
    pedidas = set(plan.get('variaciones') or ())
    if not pedidas:
        informe['avisos'].append('Sin los nombres exactos de las obras a retirar no se borra ninguna.')
        return informe, 0
    try:
        casos['con'].Activate()
        carpeta = app.GetProjectFolder('scheme')
        con_objeto = _simbolos_con_objeto(proyecto)                                   # 118:RF-62
        for v in (carpeta.GetContents('*.IntScheme', 1) if carpeta is not None else []) or []:
            if v.loc_name in pedidas and any(es_obra_de(v.loc_name, f) for f in feeders):
                nombre = v.loc_name
                v.Deactivate()                      # activa y grabando, DIgSILENT no la borra (2026-10-15)
                v.Delete()
                informe['retiradas'].append(nombre)
        informe['simbolos_retirados'] = _quitar_simbolos_sin_objeto(con_objeto) if informe['retiradas'] else 0
        sin_borrar = sorted(pedidas - set(informe['retiradas']))
        if sin_borrar:
            informe['avisos'].append('No se retiran, por no estar en el proyecto o no ser obra de los alimentadores '
                                     'pedidos: ' + ', '.join(sin_borrar) + '.')
        # 098:RF-36: lo que la obra retirada abrió, cerró o cambió en el flujo es del escenario y del caso, no de su
        # variación: sin esto, CHN192 se quedaba con el ajuste de tomas y lo abierto de la obra que ya no está.
        filas = [f for f in plan.get('operacion_de_obras') or [] if f.get('variacion') in informe['retiradas']]
        cambiados = deshacer_operacion(app, plan, casos, filas, informe['avisos']) if filas else set()
        if not filas:
            # 098:RF-34: el ajuste de tomas, como antes de la primera obra con regulador, si ya no queda ninguna.
            cambiados = {c.loc_name for c in casos.values()} if restituir_flujo_original(
                app, plan, casos, informe['avisos']) else set()
        # Solo el escenario de los casos donde algo cambió: guardar otro guardaba lo ajeno.
        _guardar_escenarios(app, casos, cambiados)
        if filas:
            quitar_aperturas(plan, filas)
            informe['operacion_restituida'] = sorted(f['variacion'] for f in filas)
        if informe['retiradas']:
            # 042:RF-110: el símbolo que marcó una obra retirada vuelve a su estilo sin obra.
            casos['con'].Activate()
            _resaltar_sin_tumbar(app, proyecto, informe)
    finally:
        if inicial is not None:
            inicial.Activate()
    return informe, 0


# =========================================================================== año en que vuelve a fallar (098:RF-39, RF-40)
def anio_de_problemas(app, plan: dict) -> tuple[dict, int]:
    """098:RF-39, RF-40: con la obra de corto plazo puesta en «Con proyecto», si el alimentador cumple con la demanda
    de los años ``anios`` (por ``(1 + tasa)^año``, las cargas nuevas constantes, 030:RF-9) y por qué no. Con ``buscar``,
    el primer año que falla hasta el horizonte, por bisección. Se mide en un escenario temporal (025:RF-51): la red del
    caso queda como estaba."""
    informe: dict[str, Any] = {'project': plan.get('project'), 'modo': 'anio_problemas', 'anios': {}, 'avisos': []}
    proyecto = activar_proyecto(app, plan['project'], plan.get('folder'))
    if proyecto is None:
        return {**informe, 'error': f"no existe el proyecto {plan['project']!r} en DIgSILENT"}, 2
    casos = casos_del_plan(app, plan)
    if 'con' not in casos:
        return {**informe, 'error': 'falta «Con proyecto»'}, 2
    from convertersmartgrid.aplicacion.escalera_optima import definitiva, parametros, primer_anio_que_falla

    feeders = [str(f) for f in plan.get('feeders') or ()]
    p = parametros(plan.get('parametros') or {}, plan.get('tipo_cambio'))
    tasa = float(plan.get('tasa') or 0.0)
    alims = Alimentadores(app, proyecto, feeders)
    inicial = app.GetActiveStudyCase()
    try:
        # Las existentes, las de «Sin proyecto» (063:RF-39): las cargas nuevas no crecen (030:RF-9).
        if 'sin' in casos:
            casos['sin'].Activate()
        flujo_de_carga(app)
        existentes = {c.loc_name for f in feeders for c in _cargas_de(alims, f)}
        casos['con'].Activate()
        flujo_de_carga(app)
        # 042:RF-188: también los alimentadores que la obra creó en «Con proyecto» (el expreso) y las barras de las cargas
        # nuevas, estén donde estén. Ica (2026-12-13): el expreso de SM218 se dio por bueno midiendo solo SM218, cuando las
        # cargas nuevas y sus líneas de 15 km ya eran de los alimentadores nuevos y nadie las miraba.
        extra = [str(f) for f in plan.get('feeders_nuevos') or () if str(f) not in feeders]
        alims_con = Alimentadores(app, proyecto, feeders + extra) if extra else alims
        sin_elm = [f for f in extra if f not in alims_con.elm]
        if sin_elm:
            return {**informe, 'error': f"no están en «Con proyecto» los alimentadores nuevos {', '.join(sin_elm)}"}, 2
        barras_nuevas = [str(b) for b in plan.get('barras') or ()]

        def medir(anio: int) -> bool:
            if str(anio) in informe['anios']:
                return informe['anios'][str(anio)]['cumple']
            with _Sorteo(app, alims, feeders, existentes) as s:
                s.escalar({f: (1.0 + tasa) ** int(anio) for f in feeders})
                medida = medida_para_criterio(app, alims_con, feeders + extra, ligera=True, barras=barras_nuevas)
                faltan = sorted(set(barras_nuevas) - set(medida.get('u') or {}))
                bien, motivos = definitiva(medida, p)
                if faltan and medida.get('converge'):
                    bien, motivos = False, [*motivos, f"sin tensión en {', '.join(faltan[:5])}"]   # 042:RF-188
            informe['anios'][str(anio)] = {'cumple': bool(bien), 'motivos': list(motivos)}
            print(f"  año {anio}: {'cumple' if bien else 'no cumple: ' + '; '.join(motivos)}", flush=True)
            return bool(bien)

        for anio in plan.get('anios') or []:
            medir(int(anio))
        if plan.get('buscar'):
            informe['primer_anio'] = primer_anio_que_falla(medir, int(plan.get('desde') or 1), int(plan['buscar']))
    finally:
        if inicial is not None and app.GetActiveStudyCase() is not inicial:
            inicial.Activate()
    informe['medidos'] = len(informe['anios'])
    return informe, 0


#: Lo que une dos barras en serie sin ser una línea: el camino eléctrico pasa por ello (042:RF-44).
EQUIPOS_EN_SERIE = ('ElmCoup', 'ElmVoltreg', 'ElmTr2', 'ElmZpu', 'ElmSind')


def _ruta_de(obj) -> str:
    """098:RF-19: el nombre completo con que se encuentra de nuevo el mismo elemento; su nombre si no lo da."""
    try:
        return str(obj.GetFullName())
    except AttributeError:
        return str(getattr(obj, 'loc_name', ''))


def puentes_de_la_red(app) -> list[dict]:
    """042:RF-44: los equipos en serie en servicio, como tramos de largo 0 que no llevan obra; un acoplador abierto no une nada."""
    out = []
    for clase in EQUIPOS_EN_SERIE:
        for o in app.GetCalcRelevantObjects(f'*.{clase}') or []:
            if int(getattr(o, 'outserv', 0) or 0) or (clase == 'ElmCoup' and not int(getattr(o, 'on_off', 1) or 0)):
                continue
            barras = [t for t in (getattr(getattr(o, a, None), 'cterm', None) for a in ('bus1', 'bus2', 'bushv', 'buslv')) if t is not None]
            if len(barras) == 2:
                out.append({'nombre': o.loc_name, 'desde': barras[0].loc_name, 'hasta': barras[1].loc_name, 'largo_m': 0.0, 'puente': True,
                            # 098:RF-11: un acoplador es una maniobra; un transformador o un regulador no se abren.
                            'maniobra': ({'nombre': o.loc_name, 'clase': 'ElmCoup', 'ruta': _ruta_de(o)}
                                         if clase == 'ElmCoup' else None)})
    return out


def maniobra_del_tramo(linea) -> dict | None:
    """098:RF-11: el interruptor o seccionador de un cubículo del tramo, el de su ``bus1`` primero; ``None`` sin él."""
    for lado in ('bus1', 'bus2'):
        cub = getattr(linea, lado, None)
        for sw in ((cub.GetContents('*.StaSwitch') if cub is not None else None) or []):
            # 098:RF-19: con su nombre completo: los de cubículo se llaman casi siempre igual («Switch»).
            return {'nombre': sw.loc_name, 'clase': 'StaSwitch', 'ruta': _ruta_de(sw)}
    return None


#: 098:RF-29: barras bajo el límite que da la lectura por alimentador, de la más baja a la menos.
MAX_BAJAS = 10


def marcar_cortes_del_operador(app, alims, plan: dict, enlaces: dict, avisos: list[str]) -> None:
    """098:RF-43: el enlace abierto por donde la zona transferida por el operador volvería a su alimentador es otro punto
    de corte de la misma transferencia: se marca (``devuelve_zona``) para probar a pasar por él menos carga, abriendo
    otra maniobra de la zona, aunque el que la recibe de vuelta aún no tenga margen: se miden los dos (098:RF-25).
    CHN192 (2026-11-07) recibía la cola de CA191 (unos 1 730 kW) y quedaba en 0,703 p.u.; CA191, sin ella, en 0,986."""
    if not (plan.get('dgs_fuente') or plan.get('tramos_dgs')) or not any(enlaces.values()):
        return
    try:
        from transferencia_operador_pf import leer_transferencias

        zonas, _objs, _frente = leer_transferencias(app, alims, plan, interesan=list(enlaces))
    except Exception as exc:  # noqa: BLE001 - sin la lectura de la transferencia, los enlaces siguen como están
        avisos.append(f'No se pudo leer la transferencia del operador para mover su corte: {exc}.')
        return
    for z in zonas:
        cortes = {r.clave for r in z.cerrar} | {r.nombre for r in z.cerrar}
        for e in enlaces.get(z.hacia) or []:
            if e.get('vecino') == z.desde and not e.get('cerrado') and (e.get('ruta') in cortes or e.get('enlace') in cortes):
                e['devuelve_zona'] = True
                e['zona_kw'] = round(sum(float(c.p_kw or 0.0) for c in z.cargas), 1)


#: 098:RF-42: lo que une dos tensiones distintas: un transformador; un acoplador o un tramo, no.
UNEN_TENSIONES = ('ElmTr2', 'ElmTr3')


def tensiones_distintas(barras) -> tuple[float, float] | None:
    """098:RF-42: las tensiones nominales de dos barras si difieren más de un 2 %; ``None`` si son la misma o falta."""
    kv = [float(getattr(b, 'uknom', 0) or 0) for b in barras]
    if len(kv) != 2 or min(kv) <= 0:
        return None
    return (kv[0], kv[1]) if abs(kv[0] - kv[1]) > 0.02 * max(kv) else None


def enlaces_existentes(app, alims, feeders, tramos_red: list[dict], margen: dict,
                       descartados: list | None = None, extra=()) -> dict[str, list[dict]]:
    """098:RF-21, RF-22, RF-27: por cada alimentador de ``feeders``, lo que ya une una barra suya con una de otro
    alimentador del proyecto, abierto o cerrado.

    Acopladores, tramos y equipos en serie, con sus interruptores, en una pasada por clase para todos (nada de recorrer
    la red una vez por alimentador). De cada uno, su barra en el alimentador y las maniobras del camino eléctrico de la
    cabecera hasta ella (los tramos con su interruptor y los acopladores, 098:RF-11), en orden; y el margen del vecino
    con el flujo de ahora (087:RF-32). CA191 y CHN192 (2026-11-07): el enlace con CHN192 ya existía y la escalera no lo
    veía.
    """
    from convertersmartgrid.aplicacion.escalera_optima import camino_electrico

    pedidos = set(feeders)
    out: dict[str, list[dict]] = {f: [] for f in feeders}
    de_barra: dict[str, str] = {}
    for g, elm in alims.elm.items():
        cab_g = cabecera_de(elm)
        for b in elm.GetObjs('ElmTerm'):
            if cab_g is not None and b.loc_name == cab_g.loc_name:
                continue                                  # la barra de la SET la comparten: no es un enlace
            de_barra.setdefault(b.loc_name, g)
    for clase in ('ElmCoup', 'ElmLne') + tuple(c for c in EQUIPOS_EN_SERIE if c not in ('ElmCoup',)):
        # 098:RF-44: el enlace del operador deshecho en «Con proyecto» puede estar fuera de servicio, y
        # ``GetCalcRelevantObjects`` no lo da: va aparte, por su nombre.
        vistos_e = {_ruta_de(o) for o in app.GetCalcRelevantObjects(f'*.{clase}') or []}
        for o in list(app.GetCalcRelevantObjects(f'*.{clase}') or []) + [x for x in extra
                                                                         if x.GetClassName() == clase
                                                                         and _ruta_de(x) not in vistos_e]:
            lados = [getattr(o, a, None) for a in (('bushv', 'buslv') if clase == 'ElmTr2' else ('bus1', 'bus2'))]
            barras = [getattr(c, 'cterm', None) for c in lados]
            if any(b is None for b in barras):
                continue
            duenos = [de_barra.get(b.loc_name) for b in barras]
            if None in duenos or duenos[0] == duenos[1] or not pedidos & set(duenos):
                continue
            # 098:RF-42: tras pasar CHN192 a 22,9 kV, «Breaker/Switch» unía 10 kV con 22,9 kV: cerrarlo no es posible.
            distintas = tensiones_distintas(barras) if clase not in UNEN_TENSIONES else None
            if distintas:
                if descartados is not None:
                    descartados.append({'enlace': o.loc_name, 'clase': clase, 'kv': list(distintas),
                                        'alimentadores': list(duenos)})
                continue
            cerrado = (not int(getattr(o, 'outserv', 0) or 0)
                       and not (clase == 'ElmCoup' and not int(getattr(o, 'on_off', 1) or 0))
                       and all(int(getattr(s, 'on_off', 1) or 0) for c in lados if c is not None
                               for s in (c.GetContents('*.StaSwitch') or [])))
            for lado, f in enumerate(duenos):
                if f not in pedidos:
                    continue
                propia, vecino = barras[lado], duenos[1 - lado]
                cab = cabecera_de(alims.elm[f])
                camino = camino_electrico(tramos_red, cab.loc_name, propia.loc_name) if cab is not None else []
                puntos = [{'rama': t['nombre'], 'barra': t.get('hasta'), 'maniobra': t['maniobra']} for t in camino
                          if t.get('maniobra') and t['maniobra'].get('nombre') != o.loc_name]
                # 098:RF-69: los tramos del camino, para abrir uno con un seccionador nuevo si el camino no tiene maniobra.
                tramos_c = [{'rama': t['nombre'], 'barra': t.get('hasta')} for t in camino
                            if t.get('nombre') and t.get('nombre') != o.loc_name and not t.get('puente')]
                out[f].append({'enlace': o.loc_name, 'clase': clase, 'ruta': o.GetFullName(), 'cerrado': bool(cerrado),
                               'vecino': vecino, 'barra': propia.loc_name, 'puntos': puntos, 'tramos': tramos_c,
                               **(margen.get(vecino) or {})})
    return {f: sorted(x, key=lambda e: (e['vecino'], e['enlace'])) for f, x in out.items()}


#: 098:RF-32: lo que se compara de cada objeto que graban las variaciones activas.
ATRIBUTOS_DE_HUELLA = ('outserv', 'on_off', 'plini', 'qlini', 'scale0', 'dline', 'nlnum', 'ncapa', 'ncapx', 'usetp',
                       'ntrcn', 'nntap', 'qcapn', 'uknom')


def _atributos(o, nombres) -> dict:
    out = {}
    for a in nombres:
        try:
            out[a] = getattr(o, a)
        except AttributeError:
            continue
    return out


def _de_tipo(o):
    """098:RF-32: del tipo, su nombre y lo eléctrico: un tipo de igual nombre con otra sección es otra red."""
    tipo = getattr(o, 'typ_id', None)
    if tipo is None:
        return None
    return [getattr(tipo, 'loc_name', None), _atributos(tipo, ('sline', 'rline', 'xline', 'uline'))]


def huella_de_la_red(app, alims, feeders) -> str | None:
    """098:RF-32: la huella de lo que se mide, con el contenido de las variaciones y no solo sus nombres.

    Dos variaciones con el mismo nombre y otra potencia (una carga nueva con otros kW, una obra rehecha) daban la misma
    huella con solo los nombres, y la escalera reutilizaba una medida de otra red. Lleva lo que graba cada etapa activa
    (cada objeto, con :data:`ATRIBUTOS_DE_HUELLA` y su tipo) y la suma de la demanda de cada alimentador. Sin poder
    leerla, ``None``: no se reutiliza nada."""
    import hashlib

    try:
        partes = []
        for v in sorted(app.GetActiveNetworkVariations() or [], key=lambda x: x.loc_name):
            for etapa in v.GetContents('*.IntSstage') or []:
                raiz = etapa.GetFullName()
                for o in etapa.GetContents('*', 1) or []:
                    partes.append([v.loc_name, o.GetFullName().replace(raiz, '', 1), _atributos(o, ATRIBUTOS_DE_HUELLA),
                                   _de_tipo(o)])
        # El estado de operación lo guarda el escenario, no la etapa (042:RF-19): lo abierto y lo fuera de servicio. Solo
        # de los alimentadores en estudio (el plan trae también sus vecinos): toda la red tardaba en una de 200.
        escenario = app.GetActiveScenario() if hasattr(app, 'GetActiveScenario') else None
        partes.append(['escenario', getattr(escenario, 'loc_name', None)])
        for f in sorted(feeders):
            elm = alims.elm.get(f)
            if elm is None:
                continue
            for clase in ('ElmLne', 'ElmCoup', 'ElmTr2', 'ElmLod', 'ElmShnt', 'ElmVoltreg'):
                objs = list(elm.GetObjs(clase) or [])
                partes.append([f, clase, sorted([_ruta_de(o), _atributos(o, ('outserv', 'on_off')), _de_tipo(o)]
                                                for o in objs)])
                if clase == 'ElmLne':
                    llaves = [sw for ln in objs for lado in ('bus1', 'bus2')
                              for sw in ((getattr(ln, lado, None).GetContents('*.StaSwitch') or [])
                                         if getattr(ln, lado, None) is not None else [])]
                    partes.append([f, 'StaSwitch', sorted([_ruta_de(sw), _atributos(sw, ('on_off',))] for sw in llaves)])
        for f in sorted(feeders):
            elm = alims.elm.get(f)
            cargas = list(elm.GetObjs('ElmLod')) if elm is not None else []
            partes.append([f, round(sum(float(getattr(c, 'plini', 0) or 0) * escala_de_carga(c)
                                        for c in cargas if not int(getattr(c, 'outserv', 0) or 0)), 3),
                           round(sum(float(getattr(c, 'qlini', 0) or 0) * escala_de_carga(c)
                                     for c in cargas if not int(getattr(c, 'outserv', 0) or 0)), 3), len(cargas)])
    except (AttributeError, TypeError, ValueError, RuntimeError):
        return None
    datos = json.dumps(partes, sort_keys=True, ensure_ascii=False, default=str)
    if not datos:
        return None
    return hashlib.sha256(datos.encode('utf-8')).hexdigest()


def demanda_por_barra(app) -> dict[str, tuple[float, list[str]]]:
    """087:RF-84: por barra, los kVA de las cargas activas que cuelgan de ella (lo escrito por su factor de escala, 015:RF-44)
    y sus nombres, de la mayor a la menor. Sin flujo: vale también cuando «Con proyecto» no converge."""
    from ajuste_cabecera_pf import potencia_efectiva

    por: dict[str, list[tuple[float, str]]] = {}
    for c in app.GetCalcRelevantObjects('*.ElmLod') or []:
        barra = getattr(getattr(c, 'bus1', None), 'cterm', None)
        if barra is None or int(getattr(c, 'outserv', 0) or 0):
            continue
        por.setdefault(barra.loc_name, []).append((math.hypot(*potencia_efectiva(c)), c.loc_name))
    return {b: (sum(s for s, _ in xs), [n for _, n in sorted(xs, key=lambda x: (-x[0], x[1]))]) for b, xs in por.items()}


def seds_sobrecargadas(elm, con: dict, sin: dict, fichas: dict | None, motivo_sin_fichas: str | None = None) -> list[dict]:
    """087:RF-84: las SED del alimentador cuya demanda en «Con proyecto» (``con``, de :func:`demanda_por_barra` con todas
    las cargas nuevas) pasa del umbral de su transformador (``calibracion.transformadores_sed``, 80 %), con la propuesta de
    su ficha (101; 020:RF-6 a RF-12). Solo las que crecen con las cargas nuevas (``sin``, la misma lectura sin ellas) o
    pasan del 100 %: lo que ya estaba entre el umbral y el 100 % sin proyecto no es obra de estas cargas.

    Ica (2026-12-08): una carga nueva de 1 500 kVA en una SED de 50 kVA dejaba «Con proyecto» sin converger, y la escalera
    no tenía la obra que lo corrige: la carga iba a la SET nueva.
    """
    from ajuste_cabecera_pf import transformadores_de
    from convertersmartgrid.aplicacion.trafos_sed import nombre_tipo, proponer

    umbral = float(fichas['umbral_carga_pct']) if fichas else 100.0
    out, vistas = [], set()
    for tr in sorted(elm.GetObjs('ElmTr2'), key=lambda o: o.loc_name):
        baja = getattr(getattr(tr, 'buslv', None), 'cterm', None)
        if baja is None or baja.loc_name in vistas or int(getattr(tr, 'outserv', 0) or 0):
            continue
        vistas.add(baja.loc_name)
        s, nombres = con.get(baja.loc_name) or (0.0, [])
        if not s or not nombres:
            continue
        # Los transformadores de la barra, como los ve la carga de la SED (020:RF-9), sin buscar la carga en el ElmFeeder.
        trs = transformadores_de(SimpleNamespace(bus1=SimpleNamespace(cterm=baja)))
        instalados = sum(float(t['kva'] or 0.0) * int(t['unidades'] or 1) for t in trs)
        if not instalados:
            continue
        pct = 100.0 * s / instalados
        antes = (sin.get(baja.loc_name) or (0.0, []))[0]
        if pct <= umbral + 1e-9 or (s <= antes + 1e-6 and pct <= 100.0 + 1e-9):
            continue
        existentes = (sin.get(baja.loc_name) or (0.0, []))[1]
        x = {'sed': existentes[0] if existentes else nombres[0], 'barra': baja.loc_name, 'kva_carga': round(s, 1),
             'kva_carga_sin': round(antes, 1), 'kva': instalados, 'carga_pct': round(pct, 1), 'transformadores': trs}
        if fichas is None:
            x['propuesta'] = {'kva': None, 'motivo': motivo_sin_fichas or 'el perfil de empresa no trae tablas de fichas '
                              'de transformadores (calibracion.transformadores_sed)'}
        elif len({(float(t['kva'] or 0.0), int(t['unidades'] or 1), t['kv_at']) for t in trs}) != 1:
            x['propuesta'] = {'kva': None, 'motivo': f'la SED tiene {len(trs)} transformadores distintos: no se sabe cómo '
                                                     'se reparten su carga'}
        else:
            # 087:RF-96: iguales en paralelo se reparten la carga por partes iguales; cada uno se cambia por la ficha de su
            # parte. PA217 de Pisco (2026-12-12): TR_SE30642 y TR_SE30642-2 al 102,5 % quedaban sin obra («no se sabe
            # cuál cambiar») y el cierre daba el alimentador fuera de norma.
            prop = proponer(s / len(trs), trs[0]['kv_at'], fichas['tablas'], umbral)
            if len(trs) > 1:
                prop['por_unidad'] = len(trs)
            if prop['kva'] is not None:
                prop['tipo_nuevo'] = nombre_tipo(prop['kva'], prop['codigo'], trs[0]['kv_at'], trs[0]['v_bt'],
                                                 trs[0]['grupo'])
            x['propuesta'] = prop
        out.append(x)
    return out


def datos_escalera(app, plan: dict) -> tuple[dict, int]:
    """Lo que necesita armar las variantes de la escalera, en «Con proyecto <año>» (025:RF-49,
    RF-60): la troncal de cada alimentador desde la cabecera, leída sin las cargas nuevas
    (sobre esa red graban las obras), con el largo de cada tramo; su corriente y su tensión con
    todas las cargas; el primer tramo que queda bajo ``tension_min_pu``, en qué tramo de la
    troncal cae cada barra de ``barras`` (por su posición GPS) y cuáles de ellas existen sin las
    cargas nuevas (``existen``): un banco en el nodo que crea la variación de una carga
    dependería de ella (Pisco, 2026-10-23: NODE_T_PI_1 y NODE_T_PI_11; 025:RF-44).
    """
    informe: dict[str, Any] = {'project': plan.get('project'), 'modo': 'datos_escalera',
                               'alimentadores': {}, 'avisos': []}
    proyecto = activar_proyecto(app, plan['project'], plan.get('folder'))
    if proyecto is None:
        return {**informe, 'error': f"no existe el proyecto {plan['project']!r} en DIgSILENT"}, 2
    anio = informe['anio_casos'] = anio_del_plan(plan)
    casos = casos_del_plan(app, plan)
    if con_o_copia(app, casos, anio, informe.setdefault('avisos', [])) is None:                   # 098:RF-53
        return {**informe, 'error': f"falta «{nombre_caso('con', anio)}»"}, 2
    feeders = list(plan.get('feeders') or [])
    alims = Alimentadores(app, proyecto, feeders)
    vmin = float(plan.get('tension_min_pu') or 0)
    inicial = app.GetActiveStudyCase()
    troncales: dict[str, list[dict]] = {}
    extremos: dict[str, list[tuple]] = {}             # nombres de las dos barras de cada tramo
    posiciones: dict[str, list[list]] = {}            # y su posición GPS
    existen: dict[str, list[str]] = {}                # barras pedidas que no crea ninguna carga
    sin_cargas_de: dict[str, set[str]] = {}
    media_de: dict[str, list[str]] = {}               # barras de media del alimentador (087:RF-55)
    ajenas: list = []
    diario_apartadas = None
    try:
        # 081:RF-82, RF-83: antes de leer la escalera, «Con proyecto» sin restos de una orden cortada. Pisco (2026-11-07):
        # leída con dos tramos abiertos de una transferencia a medias, toda la escalera se rehízo sobre una red rota.
        restituir_pendientes(app, plan, casos, informe)
        comprobar_servicio_con_proyecto(app, plan, casos, informe)
        falta = con_proyecto_con_sus_cargas(app, casos, [b for f in feeders for b in (plan.get('barras') or {}).get(f, [])])
        if falta:                                                                   # 081:RF-101
            informe['error'] = falta
            print(f'ERROR: {falta}', flush=True)
            return informe, 1
        if plan.get('reactivar_obras'):
            # 042:RF-203 con RF-173: la confirmación conjunta reactiva las obras de sus alimentadores que existen
            # apagadas; no las rehace. Chincha (2026-12-15): las de CA101 estaban apagadas, la conjunta no midió y la
            # ronda rehizo su escalera durante hora y media (11 variantes) para acabar en otra obra. Solo las que el
            # espacio da por aplicadas: una sustituida que sigue en el proyecto no vuelve.
            from convertersmartgrid.aplicacion.obras_pf import obras_apagadas

            carpeta = app.GetProjectFolder('scheme') if hasattr(app, 'GetProjectFolder') else None
            todas = {v.loc_name: v for v in (carpeta.GetContents('*.IntScheme', 1) if carpeta else [])
                     if not apartada_en_replanteo(v)}                                  # 118:RF-63
            pedidas = {str(n) for n in plan['reactivar_obras']}
            activas_antes = [v.loc_name for v in app.GetActiveNetworkVariations() or []]
            informe['reactivadas'] = [n for n in obras_apagadas(todas, activas_antes, feeders)
                                      if n in pedidas and todas[n].Activate() == 0]
        # 025:RF-73: el estado de «Con proyecto» con el que se medirá; una evaluación anterior
        # solo se reutiliza si es el mismo.
        informe['variaciones_activas'] = sorted(v.loc_name for v in app.GetActiveNetworkVariations() or [])
        diario_apartadas = anotar_apartadas(plan, casos['con'], list(plan.get('apartar_obras') or []),
                                            plan.get('operacion_apartadas'))                       # 098:RF-36
        ajenas = _apartar_cargas_de(app, list(plan.get('apartar_cargas_de') or []),
                                    plan.get('apartar_variaciones'), plan.get('apartar_obras'))   # RF-69, 042:RF-2
        apartar_obras_con_su_operacion(app, plan, casos, diario_apartadas, informe['avisos'])
        # 098:RF-32: la red tal como se mide, sin lo apartado (también la obra que se compara, 098:RF-36).
        informe['huella_red'] = huella_de_la_red(app, alims, feeders)
        apartadas = _apartar_cargas_nuevas(app)
        try:
            flujo_de_carga(app)          # el ElmFeeder da sus objetos según la última topología
            for f in feeders:
                elm = alims.elm.get(f)
                if elm is None:
                    informe['avisos'].append(f'{f}: no está en el proyecto.')
                    continue
                tramos, red, _cab, av = leer_troncal(elm, f)
                informe['avisos'] += av
                por = red.por_nombre() if red is not None else {}
                troncales[f] = [{'nombre': n, 'largo_m': float(por[n].largo_m) if n in por else 0.0}
                                for n in tramos]
                extremos[f] = [((por[n].desde, por[n].hasta) if n in por else ()) for n in tramos]
                posiciones[f] = [[red.barras[b].gps for b in ext if b in red.barras and red.barras[b].gps]
                                 for ext in extremos[f]]
                sin_cargas = sin_cargas_de[f] = {b.loc_name for b in elm.GetObjs('ElmTerm')}
                # 087:RF-55: donde la búsqueda puede poner bancos, en todo el alimentador y sin las cargas nuevas.
                media_de[f] = sorted(b.loc_name for b in elm.GetObjs('ElmTerm')
                                     if float(getattr(b, 'uknom', 0) or 0) >= 1.0)
                existen[f] = [b for b in (plan.get('barras') or {}).get(f, []) if b in sin_cargas]
            demanda_sin = demanda_por_barra(app)                              # 087:RF-84: sin las cargas nuevas
        finally:
            for v in apartadas:
                v.Activate()
        flujo = flujo_de_carga(app)                                   # con todas las cargas
        demanda_con = demanda_por_barra(app)                                  # 087:RF-84: con todas
        fichas_sed, motivo_fichas = fichas_del_plan(plan)
        informe['converge'] = bool(flujo['converged'])
        if not informe['converge'] and plan.get('diagnosticar_partida'):
            # 087:RF-76: sin converger de partida, ninguna variante puede validarse; antes de medirlas, qué cargas nuevas
            # lo rompen y qué dice DIgSILENT. Ica (2026-12-08): IN110 probó 19 variantes en dos horas, todas «no aplicada:
            # … no converge», con «Con proyecto» que ya no convergía sin ninguna obra. Lo apartado no entra en el
            # aislamiento: solo las cargas activas; todas quedan como estaban.
            informe['partida'] = por_que_no_converge(app, casos['con'], flujo_con_mensajes,
                                                     list(plan.get('alimentadores_sistema') or feeders),
                                                     orden=list(plan.get('orden_cargas') or []))
        # 042: una ampliación (040:RF-4) cuelga de la barra de baja de su SED; lo que mide la
        # escalera es la de media (025:RF-50). Con la de baja, en NA293 + NA295 (2026-10-31) todas
        # las variantes salían «la carga nueva en SE50150_BT queda a ? p.u.».
        terminales = {b.loc_name: b for b in app.GetCalcRelevantObjects('*.ElmTerm')}
        media: dict[str, str] = {}
        for f in troncales:
            # 042:RF-119: con todas las cargas activas, la barra donde entra hoy la línea de enlace de cada una (también
            # si el operador la cambió a mano); sin línea de enlace, la del registro.
            reales = conexiones_reales(app, (plan.get('cargas_sed') or {}).get(f) or {})
            if reales:
                informe['avisos'].append(f"{f}: cargas nuevas medidas donde entran hoy en DIgSILENT: "
                                         + ', '.join(f'{b} → {r}' for b, r in reales.items()) + '.')
            for nombre in (plan.get('barras') or {}).get(f, []):
                m = _media_de(terminales.get(reales.get(nombre, nombre)))
                media[nombre] = m.loc_name if m is not None else reales.get(nombre, nombre)
            existen[f] = list(dict.fromkeys(
                [media.get(b, b) for b in existen.get(f, [])]
                + [media[b] for b in (plan.get('barras') or {}).get(f, [])
                   if media.get(b, b) != b and media[b] in sin_cargas_de.get(f, set())]))
        # 063:RF-32: el camino eléctrico de la cabecera a cada carga, con todas las cargas y el
        # flujo que convergió; sobre él van sección y terna, y el banco en su barra de aguas arriba.
        from convertersmartgrid.aplicacion.escalera_optima import camino_electrico
        from convertersmartgrid.aplicacion.obras_integrales import con_maniobras
        tramos_red = []
        for ln in app.GetCalcRelevantObjects('*.ElmLne') or []:
            a = getattr(getattr(ln, 'bus1', None), 'cterm', None)
            b = getattr(getattr(ln, 'bus2', None), 'cterm', None)
            if a is None or b is None or int(getattr(ln, 'outserv', 0) or 0):
                continue
            tipo = getattr(ln, 'typ_id', None)
            i = _resultado(ln, 'm:I:bus1') if flujo['converged'] else None
            tramos_red.append({'nombre': ln.loc_name, 'desde': a.loc_name, 'hasta': b.loc_name,
                               'u': ({a.loc_name: u_minima_de_fases(a), b.loc_name: u_minima_de_fases(b)}
                                     if flujo['converged'] else {}),                  # 042:RF-47
                               'largo_m': float(getattr(ln, 'dline', 0) or 0) * 1000,
                               'corriente_a': i * 1000 if i is not None else None,
                               'tipo': tipo.loc_name if tipo is not None else None,
                               'cable': bool(es_cable(ln)),                # 084:RF-16
                               'inom_a': (float(getattr(tipo, 'sline', 0) or 0) * 1000
                                          if tipo is not None else None),
                               'fases': fases_de_tipo(tipo),                             # 042:RF-140
                               'maniobra': maniobra_del_tramo(ln)})                      # 098:RF-11
        tramos_red += puentes_de_la_red(app)                                  # 042:RF-44
        margen = None                  # 098:RF-21: el de cada vecino, una vez para todos
        for f, troncal in troncales.items():
            elm = alims.elm[f]
            lineas = {ln.loc_name: ln for ln in elm.GetObjs('ElmLne')}
            barras = {b.loc_name: b for b in elm.GetObjs('ElmTerm')}
            # 098:RF-29: las barras de media del alimentador bajo el límite con «Con proyecto» como está (todas las cargas):
            # un alimentador sin cargas nuevas que viola límites también lleva su escalera. CHN192 (2026-11-07) quedó
            # en 0,73 p.u. en la zona que recibió y la escalera solo trabajó CA191.
            # Pisco (2026-12-17): AL107, fuera de servicio por no tener medición (022:RF-112), daba sus barras a 0 p.u. como
            # «bajo el límite» y salía fuera de norma cada año del PIDE. Una barra sin tensión está desenergizada, no baja:
            # ninguna obra la corrige.
            bajas = sorted((u, n) for n, b in barras.items() if float(getattr(b, 'uknom', 0) or 0) > 1.0
                           and flujo['converged'] and vmin and (u := u_minima_de_fases(b)) is not None and 0.01 < u < vmin)
            corriente, fuera = None, None
            for i, (t, ext) in enumerate(zip(troncal, extremos[f])):
                ln = lineas.get(t['nombre'])
                c = _resultado(ln, 'm:I:bus1') if ln is not None and flujo['converged'] else None
                corriente = c * 1000 if c is not None else corriente  # partido por una carga: el anterior
                t['corriente_a'] = corriente
                # 063:RF-30: el conductor de cada tramo, para que el cambio de sección solo suba de
                # sección (SM298, 2026-11-01: «sección CU 50 mm²» bajaba casi toda la troncal).
                tipo = getattr(ln, 'typ_id', None) if ln is not None else None
                if tipo is not None:
                    t['tipo'] = tipo.loc_name
                    t['inom_a'] = float(getattr(tipo, 'sline', 0) or 0) * 1000
                    t['fases'] = fases_de_tipo(tipo)                       # 042:RF-140
                    t['cable'] = bool(es_cable(ln))                        # 084:RF-16
                    # 042:RF-128: para la ubicación óptima del banco en la troncal, la impedancia del tramo (Ω, con sus
                    # circuitos en paralelo) y la reactiva que lleva en el flujo (kvar).
                    km, circuitos = float(getattr(ln, 'dline', 0) or 0), max(int(getattr(ln, 'nlnum', 1) or 1), 1)
                    t['r_ohm'] = float(getattr(tipo, 'rline', 0) or 0) * km / circuitos
                    t['x_ohm'] = float(getattr(tipo, 'xline', 0) or 0) * km / circuitos
                # 082:RF-29: la suma de sus fases; en el flujo desequilibrado ``m:Q`` es la de una fase.
                q = _resultado(ln, 'm:Qsum:bus1') if ln is not None and flujo['converged'] else None
                if q is not None:
                    t['q_kvar'] = q * 1000
                if len(ext) == 2 and ext[1] in barras:
                    t['hasta_trifasica'] = int(fases_de_barra(barras[ext[1]]) or 0) >= 3      # 042:RF-122, RF-128
                    t['hasta_en_sed'] = _en_sed(barras[ext[1]])                               # 022:RF-148
                # 063:RF-31: los nodos de inicio y fin de cada tramo, para decir dónde va la obra.
                if len(ext) == 2:
                    t['desde'], t['hasta'] = ext
                us = [u for u in (u_minima_de_fases(barras[b]) for b in ext if b in barras) if u]
                if fuera is None and vmin and us and min(us) < vmin:
                    fuera = i
            puntos = posiciones[f]
            indices = {}
            for nombre in dict.fromkeys(media.get(b, b) for b in (plan.get('barras') or {}).get(f, [])):
                barra = barras.get(nombre) or terminales.get(nombre)
                g = gps_de(barra) if barra is not None else None
                candidatos = [(distancia_m(g, q), i) for i, ps in enumerate(puntos) for q in ps if q] if g else []
                if candidatos:
                    indices[nombre] = min(candidatos)[1]
                else:
                    informe['avisos'].append(f'{f}: la barra {nombre} no tiene posición GPS; sin tramo de '
                                             'la troncal para su terna o su sección.')
            # 063:RF-25: la barra de una carga que crea su propia variación (NODE_T_ al partir un
            # tramo) no existe sin ella; su banco va en la barra existente de ese tramo de la
            # troncal, la de aguas arriba. SM298 (2026-11-01): CLIENTE K quedaba sin escalón de bancos.
            sin_ellas = sin_cargas_de.get(f, set())
            # 042:RF-122: las fases de cada barra, para que el banco vaya siempre en una trifásica.
            fases_barra = {b.loc_name: fases_de_barra(b) for b in elm.GetObjs('ElmTerm')}
            banco_en = {}
            for nombre, i in indices.items():
                if nombre in sin_ellas or i >= len(extremos[f]):
                    continue
                existente = next((b for b in extremos[f][i] if b in sin_ellas and int(fases_barra.get(b) or 0) >= 3),
                                 None)
                if existente is not None:
                    banco_en[nombre] = existente
            cab = cabecera_de(elm)
            caminos = {}
            for nombre in dict.fromkeys(media.get(b, b) for b in (plan.get('barras') or {}).get(f, [])):
                c = con_maniobras(camino_electrico(tramos_red, cab.loc_name, nombre)) if cab is not None else []  # 098:RF-11
                if c:
                    caminos[nombre] = c
                    # 042:RF-122: la primera trifásica existente aguas arriba por el camino real; también si la barra de
                    # la carga existe pero no lleva las tres fases.
                    if nombre not in sin_ellas or int(fases_barra.get(nombre) or 0) < 3:
                        arriba = barra_trifasica_aguas_arriba(c, fases_barra, sin_ellas)
                        if arriba is not None:
                            banco_en[nombre] = arriba
                else:
                    informe['avisos'].append(f'{f}: sin camino eléctrico hasta {nombre}: sus obras se colocan por cercanía GPS.')
            # 042:RF-43: los tramos de cualquier ramal que pasan del límite con las cargas nuevas.
            limite = float(plan.get('cargabilidad_max_pct') or 0)
            por_nombre = {t['nombre']: t for t in tramos_red}
            sobrecargados = []
            for ln in (lineas.values() if limite and flujo['converged'] else ()):
                carga = _resultado(ln, 'c:loading')
                if carga is not None and carga > limite:
                    sobrecargados.append({**por_nombre.get(ln.loc_name, {}), 'nombre': ln.loc_name, 'carga_pct': float(carga),
                                          'largo_m': float(getattr(ln, 'dline', 0) or 0) * 1000,
                                          'nlnum': int(getattr(ln, 'nlnum', 1) or 1)})
            nivel = None
            if plan.get('migrar_a_kv') and cab is not None:                    # 042:RF-50 a RF-53
                salida = barra_de_destino(app, cab, float(plan['migrar_a_kv']))
                con_cabecera = [t for t in tramos_red if cab.loc_name in (t['desde'], t['hasta'])
                                and t['nombre'] in {x.loc_name for x in list(elm.GetObjs('ElmLne')) + list(elm.GetObjs('ElmCoup'))}]
                primero = (con_cabecera[0]['hasta'] if con_cabecera and con_cabecera[0]['desde'] == cab.loc_name
                           else con_cabecera[0]['desde'] if con_cabecera else '')
                nivel = {'salida': salida.loc_name if salida is not None else '', 'nodo': primero,
                         'km': sum(float(getattr(ln, 'dline', 0) or 0) for ln in elm.GetObjs('ElmLne')),
                         'seds': len(elm.GetObjs('ElmTr2')),
                         'compartida': any(g != f and (c := cabecera_de(otro)) is not None and clave_pf(c) == clave_pf(cab)
                                           for g, otro in alims.elm.items())}
            # 098:RF-21: los enlaces que ya existen con los vecinos, para transferir sin construir nada.
            if margen is None:
                margen = {}
                for g, otro in alims.elm.items():
                    us = [u_minima_de_fases(b) for b in otro.GetObjs('ElmTerm') if flujo['converged']
                          and float(getattr(b, 'uknom', 0) or 0) > 1.0]
                    cs = [_resultado(ln, 'c:loading') for ln in otro.GetObjs('ElmLne') if flujo['converged']]
                    us, cs = [u for u in us if u is not None], [c for c in cs if c is not None]
                    margen[g] = {'u_min': min(us) if us else None, 'carga_max_pct': max(cs) if cs else None}
                descartados: list = []
                del_operador = [o for n in plan.get('enlaces_del_operador') or () for c in ('ElmLne', 'ElmCoup')
                                for o in _con_nombre(app, c, str(n))]                          # 098:RF-44
                enlaces = enlaces_existentes(app, alims, list(troncales), tramos_red, margen, descartados, del_operador)
                marcar_cortes_del_operador(app, alims, plan, enlaces, informe['avisos'])           # 098:RF-43
                for d_ in descartados:                                                    # 098:RF-42
                    informe['avisos'].append(
                        f"El enlace {d_['enlace']} entre {' y '.join(d_['alimentadores'])} une {d_['kv'][0]:g} kV con "
                        f"{d_['kv'][1]:g} kV sin transformador: no se propone transferir por él.")
            # 042:RF-171: la consigna de la red externa de su cabecera, para el escalón de la toma de la SET.
            consignas = [float(getattr(x, 'usetp', 0) or 0) for x in (_fuentes_en(cab) if cab is not None else [])]
            informe['alimentadores'][f] = {'troncal': troncal, 'fuera_desde': fuera, 'indices': indices, 'nivel': nivel,
                                           'fuente_pu': max(consignas) if consignas else None,
                                           'enlaces': enlaces.get(f, []),
                                           'bajas': [{'barra': n, 'u': round(u, 4)} for u, n in bajas[:MAX_BAJAS]],
                                           'banco_en': banco_en, 'caminos': caminos, 'sobrecargados': sobrecargados,
                                           'seds_sobrecargadas': seds_sobrecargadas(elm, demanda_con, demanda_sin,
                                                                                    fichas_sed, motivo_fichas),
                                           'existen': existen.get(f, []), 'barras_media': media_de.get(f, []),
                                           'media': {b: media.get(b, b) for b in (plan.get('barras') or {}).get(f, [])}}
    finally:
        avisar_no_devueltas(informe, devolver_apartadas(app, plan, casos, diario_apartadas, ajenas))   # 098:RF-36, 087:RF-77
        if inicial is not None and app.GetActiveStudyCase() is not inicial:
            inicial.Activate()
    return informe, 0


def barras_media_de_todos(app) -> dict[str, list[str]]:
    """118:RF-52: las barras de media de cada alimentador del proyecto, solo sus nombres y sin flujos.

    El grafo del oráculo es el sistema entero, pero ``barras_media`` llegaba solo de los alimentadores del plan, y el
    oráculo juzga siempre la barra que no está en ningún alimentador del mapa (082:RF-116). TM102 de Chincha
    (2026-12-15): el expreso desde su celda se rechazaba por 12032 y 12034 de CA101 (0,946 p.u., con y sin la obra) y
    por una barra a 0,831 de otra SET, que DIgSILENT no mide para TM102; quedaba la SET nueva, y la escalera se repetía."""
    out: dict[str, list[str]] = {}
    for fdr in app.GetCalcRelevantObjects('*.ElmFeeder') or []:
        barras = sorted(b.loc_name for b in fdr.GetObjs('ElmTerm') or []
                        if float(getattr(b, 'uknom', 0) or 0) >= 1.0)
        if barras:
            out.setdefault(fdr.loc_name, barras)
    return out


def datos_oraculo(app, plan: dict) -> tuple[dict, int]:
    """Lo de ``datos_escalera`` y, en la misma lectura, el grafo eléctrico de «Con proyecto» con
    todas las cargas nuevas del plan activas y, por cada una, su nodo, su P y su Q (052:RF-1).

    Una sola lectura por optimización: el oráculo calcula después cada variante sin volver a
    DIgSILENT. La carga nueva se busca por el nombre con que la crea la 007 (``nombre_pf`` de
    su SED); su variación se activa solo para leerla y se deja como estaba.
    """
    import sys

    aqui = str(Path(__file__).resolve().parent)
    if aqui not in sys.path:                  # cargado como módulo suelto (pruebas, servidor)
        sys.path.insert(0, aqui)
    import digital_twin_snapshot_pf as snap

    informe, codigo = datos_escalera(app, plan)
    informe['modo'] = 'datos_oraculo'
    if codigo:
        return informe, codigo
    proyecto = app.GetActiveProject()
    casos = casos_del_plan(app, plan)
    inicial = app.GetActiveStudyCase()
    pedidas = {str(c.get('variacion')) for c in plan.get('nuevas') or []}
    activadas: list = []
    ajenas: list = []
    diario_apartadas = None
    try:
        casos['con'].Activate()
        # 087:RF-74: la red que lee el oráculo es la que mide DIgSILENT en la escalera, sin la obra que se compara
        # (098:RF-36). Pisco (2026-12-03, PA217): leída con Obra_terna_PA217, Obra_terna_PA217_2 y Obra_seccion_PA217
        # activas, el oráculo daba 0,974 p.u. en la carga nueva SU-443 a cualquier variante, porque la medía sobre la
        # terna de la corrida anterior; DIgSILENT, con ellas apartadas, medía 0,932 y las rechazaba: 9 de 9 en desacuerdo.
        diario_apartadas = anotar_apartadas(plan, casos['con'], list(plan.get('apartar_obras') or []),
                                            plan.get('operacion_apartadas'))
        # 087:RF-88: y sin las cargas que DIgSILENT confirmó que impiden converger. Ica (2026-12-09): la carga de IN112
        # de una corrida anterior no dejaba converger «Con proyecto»; el oráculo la leía activa, no convergía ni sin las
        # cargas nuevas y las 25 escaleras se midieron variante a variante en DIgSILENT.
        ajenas = _apartar_cargas_de(app, [], plan.get('apartar_variaciones') or (), plan.get('apartar_obras'))
        apartar_obras_con_su_operacion(app, plan, casos, diario_apartadas, informe['avisos'])
        activas = {v.loc_name for v in app.GetActiveNetworkVariations() or []}
        pedidas -= set(plan.get('apartar_variaciones') or ())
        carpeta = app.GetProjectFolder('scheme')
        for v in (carpeta.GetContents('*.IntScheme', 1) if carpeta is not None else []):
            if v.loc_name in pedidas and v.loc_name not in activas:
                v.Activate()
                activadas.append(v)
        # 098:RF-30, 082:RF-149: ``u_medida`` y las tomas son las del último flujo, y activar un caso borra sus resultados.
        # Nasca e Ica (2026-12-29): leído el caso de un año con otro abierto, ninguna barra llevaba su tensión y el oráculo
        # daba 1,042 p.u. donde DIgSILENT medía 1,060.
        flujo_de_carga(app)
        raiz = snap.clave_pf(proyecto)
        grafo = snap.grafo(app, proyecto, raiz, list(plan.get('feeders') or []))
        informe['barras_media_sistema'] = barras_media_de_todos(app)                       # 118:RF-52
        # El largo de cada tramo, para el cambio de sección (052:RF-2).
        largos = {snap._id(ln, raiz): float(getattr(ln, 'dline', 0.0) or 0.0)
                  for ln in app.GetCalcRelevantObjects('*.ElmLne')}
        for r in grafo.get('ramas') or []:
            if r.get('id') in largos:
                r['largo_km'] = largos[r['id']]
        # Lo que pone cada variación, por diferencia: la red con ella activa y sin ella. Una carga
        # nueva aparece; una ampliación de un cliente existente (040) cambia su P y su Q. Por el
        # nombre, en NA293 + NA295 (2026-11-01) solo se hallaban 3 de 35.
        def foto() -> dict:
            out = {}
            for c in app.GetCalcRelevantObjects('*.ElmLod'):
                if int(getattr(c, 'outserv', 0) or 0):
                    continue
                escala = escala_de_carga(c)
                out[c.GetFullName()] = (c, float(getattr(c, 'plini', 0.0) or 0.0) * escala,
                                        float(getattr(c, 'qlini', 0.0) or 0.0) * escala)
            return out

        variaciones = {v.loc_name: v for v in (app.GetActiveNetworkVariations() or [])}
        con_todas = foto()
        nuevas = []
        for c in plan.get('nuevas') or []:
            v = variaciones.get(str(c.get('variacion')))
            if v is None:
                informe['avisos'].append(f"la variación {c.get('variacion')} de {c.get('sed')} no está activa "
                                         'en «Con proyecto»')
                continue
            v.Deactivate()
            try:
                sin_ella = foto()
            finally:
                v.Activate()
            cambios = []
            for clave, (obj, pc, qc) in con_todas.items():
                ps, qs = sin_ella.get(clave, (None, 0.0, 0.0))[1:]
                if abs(pc - ps) > 1e-9 or abs(qc - qs) > 1e-9:
                    cambios.append((obj, pc - ps, qc - qs))
            if not cambios:
                informe['avisos'].append(f"la variación {c.get('variacion')} de {c.get('sed')} no cambia ninguna "
                                         'carga en «Con proyecto»')
                continue
            obj, dp, dq = max(cambios, key=lambda t: abs(t[1]))
            # Su cubículo: el ``bus1`` o, si aún no lo da, el que la apunta (como la conecta la 007).
            cub = getattr(obj, 'bus1', None) or next(
                (k for k in app.GetCalcRelevantObjects('*.StaCubic') if getattr(k, 'obj_id', None) is obj), None)
            nuevas.append({**c, 'nodo': snap._barra(cub, raiz), 'p_mw': sum(t[1] for t in cambios),
                           'q_mvar': sum(t[2] for t in cambios), 'objeto': obj.loc_name})
        informe['grafo'] = grafo
        informe['nuevas'] = nuevas
    finally:
        try:
            for v in activadas:
                v.Deactivate()
        finally:
            devolver_apartadas(app, plan, casos, diario_apartadas, ajenas)             # 087:RF-74, 098:RF-36
            if inicial is not None and app.GetActiveStudyCase() is not inicial:
                inicial.Activate()
    return informe, 0


def _cargas_de(alims, feeder: str) -> list:
    """Las cargas en servicio del alimentador, en todas sus troncales (063:RF-39).

    ``ElmFeeder.GetObjs`` solo ve lo que cuelga de su cubículo: en SM298 (2026-11-02), 242 de 306
    cargas; las 64 de la segunda troncal (1,698 MW) no se escalaban en los sorteos y las pérdidas
    salían en 2 126 kW en vez de 428 kW. ``cargas_sed`` une la topología y ``p:alimentador``, como la
    calibración (CA191: 95 de 168).
    """
    cargas = {_clave_objeto_nativo(c): c for c in cargas_sed(alims, feeder)[0].values()}
    # La lista de ``alims`` se guardó en «Sin proyecto»: la carga nueva de «Con proyecto» solo la ve
    # el ElmFeeder en el caso activo. Sin esto, CLIENTE K (1 100 kW) salía como pérdidas.
    elm = alims.elm.get(feeder)
    for c in (elm.GetObjs('ElmLod') if elm is not None else []):
        if not getattr(c, 'outserv', 0):
            cargas.setdefault(_clave_objeto_nativo(c), c)
    return list(cargas.values())


#: 042:RF-89: lo que tarda cada parte de las medidas ligeras, para saber dónde se va el tiempo.
TIEMPOS = {'flujos': 0, 'flujo_s': 0.0, 'lectura_s': 0.0}
#: 042:RF-89: las fases se miran una vez por caso: una obra de la escalera no las cambia.
_MONOFASICOS: dict[str, bool] = {}


def _monofasicos_del_caso(app) -> bool:
    caso = getattr(app.GetActiveStudyCase(), 'loc_name', '')
    if caso not in _MONOFASICOS:
        from convertersmartgrid.adaptadores.dgs import red_con_monofasicos

        _MONOFASICOS[caso] = red_con_monofasicos(app)
    return _MONOFASICOS[caso]


#: 087:RF-51: las obras que cambian qué alimenta a qué: tras borrarlas, un flujo para que el ElmFeeder lo vea.
TOPOLOGIA = frozenset({'enlace', 'migracion', 'tension', 'expreso', 'set_nueva'})


def medida_para_criterio(app, alims, feeders: list[str], *, ligera: bool = False,
                         barras: Iterable[str] = (), flujo: dict | None = None) -> dict[str, Any]:
    """Lo que juzga ``escalera_optima.cumple``: si converge, la tensión de cada barra de media
    y la carga de cada tramo de los alimentadores, y sus pérdidas (025:RF-50, RF-53).

    ``barras``: las de las cargas nuevas, que se miden estén en el alimentador que estén (042:RF-148).
    ``flujo``: el flujo ya corrido con lo que está activo; se leen sus resultados sin correr otro (042:RF-169: un flujo
    del sistema y la lectura de cada alimentador por separado).
    """
    inicio = time.perf_counter()
    if flujo is None:
        flujo = (flujo_de_carga(app, extremos=False, monofasicos=_monofasicos_del_caso(app)) if ligera
                 else flujo_de_carga(app))
    medio = time.perf_counter()
    out: dict[str, Any] = {'converge': bool(flujo['converged']), 'u': {}, 'carga': {}, 'perdidas_kw': None}
    if ligera:
        TIEMPOS['flujos'] += 1
        TIEMPOS['flujo_s'] += medio - inicio
    if not out['converge']:
        return out

    def objetos(f, clase):
        # 025:RF-75: los del alimentador en este caso y con esta variante; la lista guardada de
        # ``alims`` es la de «Sin proyecto», sin la barra de la carga nueva (NODE_T_CH_9 de
        # PN197 salía «a ? p.u.», 2026-10-24).
        elm = alims.elm.get(f)
        if elm is None:
            return alims.objetos(f, clase)
        try:
            return list(elm.GetObjs(clase))
        except Exception:  # noqa: BLE001 - se usa la lista guardada
            return alims.objetos(f, clase)

    for f in feeders:
        for b in objetos(f, 'ElmTerm'):
            try:
                if float(getattr(b, 'uknom', 0) or 0) >= 1.0 and b.HasResults():
                    u = u_minima_de_fases(b)                    # 082:RF-29: la peor fase, lo que juzga la escalera
                    if u is not None:
                        out['u'][b.loc_name] = u
            except Exception:  # noqa: BLE001, S110 - sin resultado, no cuenta
                pass
        for ln in objetos(f, 'ElmLne'):
            try:
                out['carga'][ln.loc_name] = float(ln.GetAttribute('c:loading'))
            except Exception:  # noqa: BLE001, S110
                pass
        # 082:RF-145: el regulador, con el mismo límite y el nombre que le da el oráculo (RF-136). Sin él, DIgSILENT daba por
        # buena una obra con el regulador en un tramo de dos ternas, que lleva la corriente de las dos y pasaba de su
        # nominal con la demanda alta (2026-12-29, un sistema real).
        for reg in objetos(f, 'ElmVoltreg'):
            if int(getattr(reg, 'outserv', 0) or 0):
                continue
            carga_reg = _resultado(reg, 'c:loading')
            if carga_reg is not None:
                out['carga'][f"regulador en {str(reg.loc_name).removeprefix('Regulador_')}"] = carga_reg
        # 042:RF-28: los transformadores de la SET que alimenta al alimentador, con el mismo límite.
        elm = alims.elm.get(f)
        cab = cabecera_de(elm) if elm is not None else None
        # 042:RF-177: la tensión de la barra de la SET de donde sale, con la variante puesta. Ica (2026-12-12): el paso de
        # IN112 a 22,9 kV por una celda en B_SET44_22_9kV llevó sus barras de cabecera a 1,0566 p.u., la tensión a la que
        # ya trabaja esa barra con IN215 e IN216; el criterio lo daba «sale de los límites» y descartaba la obra que
        # dejaba en norma a las cargas, Lomas de Carhuas incluida. Tras la celda nueva el ElmFeeder sale de esa barra.
        try:
            # 082:RF-29: la peor fase, por el sitio común; ``m:u`` no lo es en el flujo desequilibrado.
            u_cab = u_minima_de_fases(cab) if cab is not None and cab.HasResults() else None
        except Exception:  # noqa: BLE001 - sin resultado, sin fuente
            u_cab = None
        if u_cab:
            out.setdefault('fuentes', {})[f] = u_cab
        for c in (cab.GetContents('*.StaCubic') if cab is not None else []) or []:
            e = getattr(c, 'obj_id', None)
            if e is not None and e.GetClassName() in ('ElmTr2', 'ElmTr3'):
                try:
                    out['carga'][e.loc_name] = float(e.GetAttribute('c:loading'))
                except Exception:  # noqa: BLE001, S110
                    pass
    # 042:RF-148: la barra de una carga nueva que una transferencia pasó a otro alimentador ya no está en el suyo; sin
    # medirla, la confirmación del sistema decía «la carga nueva en NODE_T_SU_FUNDO_GINI queda a ? p.u.» (Pisco,
    # 2026-12-07, SI112 a SI213). Se busca en toda la red, por su nombre.
    faltan = {str(b) for b in barras} - set(out['u'])
    relevantes = getattr(app, 'GetCalcRelevantObjects', None) if faltan else None
    for b in (relevantes('*.ElmTerm') or []) if relevantes is not None else []:
        if b.loc_name not in faltan:
            continue
        # 042:RF-191 (usuario, 2026-12-13: «la baja tensión es solo informativa; genera errores y faltas que dicen que no
        # cumple»): la carga nueva que cuelga de la barra de baja de su SED (una ampliación, 040:RF-4) se juzga en la de
        # media de esa SED, nunca en la de baja. Solo la escalera la pasaba a la de media; la medida del expreso (RF-188),
        # la del año de problemas y la confirmación la dejaban sin tensión y «queda a ? p.u.» la daba por no cumple.
        m = _media_de(b)
        try:
            if m is not None and float(getattr(m, 'uknom', 0) or 0) >= 1.0 and m.HasResults():
                u = u_minima_de_fases(m)
                if u is not None:
                    out['u'][b.loc_name] = u
        except Exception:  # noqa: BLE001, S110  # justificado: sin resultado queda sin tensión y la confirmación la dice «?»
            pass
    if ligera:                                                                  # 042:RF-89: el criterio no usa pérdidas
        TIEMPOS['lectura_s'] += time.perf_counter() - medio
        return out
    # 087:RF-42: las barras de media sin servicio de toda la red, no solo de estos alimentadores: una parte que una
    # transferencia o un traslado deja colgando sale de su ElmFeeder y, sin resultado, no la veía el criterio.
    # Solo con la máxima: escalar la demanda en los sorteos no cambia la topología.
    if getattr(app, 'GetCalcRelevantObjects', None) is not None:
        out['aisladas'] = barras_sin_servicio(app)
    # 025:RF-70: lo que entra por la cabecera menos lo que consumen las cargas en el flujo; con
    # su potencia nominal, a 0,88 p.u. las pérdidas de SI293 salían −2044 kW (2026-10-24).
    # 087:RF-51: lo que entra por todas las cabeceras menos lo que consumen todas sus cargas, cada una una vez. Con una
    # transferencia, la parte que pasa sigue en la lista de su alimentador de antes y en el ElmFeeder del que la recibe;
    # por alimentador se contaba dos veces y las pérdidas salían negativas (CHI291 a SC215, Pisco, 2026-11-04).
    entra, consumo, vistas = 0.0, 0.0, set()
    for f in feeders:
        elm = alims.elm.get(f)
        cab = leer_cabecera(elm) if elm is not None else None
        if cab is None or not cab.converge or cab.kw is None:
            out['perdidas_kw'] = None
            return out
        entra += cab.kw
        for c in _cargas_de(alims, f):                                           # 063:RF-39
            clave = c.GetFullName() if hasattr(c, 'GetFullName') else id(c)
            if clave in vistas:
                continue
            vistas.add(clave)
            x = _resultado(c, 'm:Psum:bus1')
            if x is None:
                out['perdidas_kw'] = None
                return out
            consumo += x
    out['perdidas_kw'] = entra - 1000 * consumo if feeders else None
    return out


def _apartar_cargas_de(app, feeders: list[str], variaciones=(), obras=()) -> list:
    """Desactiva en el caso activo las variaciones de cargas nuevas de ``feeders`` y las
    devuelve, para volver a activarlas (025:RF-69). Una carga es ``Carga_<SED>_<alim>_…``.

    042:RF-1 a RF-3: también las de ``variaciones``, por su nombre: la escalera carga a carga
    mide las k mayores del alimentador con las demás suyas apartadas.
    """
    tokens = [f'_{nombre_pf(f)}_' for f in feeders]
    nombres = set(variaciones or ())
    # 098:RF-36: la obra que se compara con la de corto plazo se mide fuera, por su nombre exacto, y vuelve después.
    de_obra = set(obras or ())
    apartadas = [v for v in (app.GetActiveNetworkVariations() or [])
                 if v.loc_name in de_obra
                 or (es_de_carga_nueva(v) and (v.loc_name in nombres
                                               or any(t in v.loc_name[len('Carga_'):] for t in tokens)))]
    for v in apartadas:
        v.Deactivate()
    return apartadas


def base_guardada(ruta: str | None, sorteos: int, valle: int) -> tuple[list, list] | None:
    """087:RF-28: los sorteos base ya medidos en este trabajo; ``None`` si no están o no son de estos sorteos.

    Con las etapas de 042:RF-87 puede haber solo los primeros: valen, y los que faltan se miden al necesitarlos.
    """
    if not ruta:
        return None
    try:
        datos = json.loads(Path(ruta).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    if not datos.get('sorteos') or len(datos['sorteos']) > sorteos or len(datos.get('valle') or []) != valle:
        return None
    return datos['sorteos'], datos['valle']


def guardar_base(ruta: str | None, sin_sorteos: list, sin_valle: list) -> None:
    """Si no se puede escribir, se medirá otra vez: no es razón para fallar la evaluación."""
    if not ruta:
        return
    try:
        temporal = Path(f'{ruta}.tmp')
        temporal.write_text(json.dumps({'sorteos': sin_sorteos, 'valle': sin_valle}), encoding='utf-8')
        os.replace(temporal, ruta)
    except OSError:
        pass


def con_proyecto_con_sus_cargas(app, casos, barras: Iterable[str]) -> str | None:
    """«Con proyecto» activo, con las etapas de sus variaciones aplicadas, y cada barra de carga nueva en el cálculo;
    si falta alguna, el motivo (081:RF-101).

    Pisco (2026-12-11): «Con proyecto» tenía su hora antes de las etapas de las cargas nuevas del bloque; sus variaciones
    estaban activas y sus cargas no entraban. La escalera midió dos horas AL209 sin ellas: las barras propias de PI_4 y
    PI_11 daban «?» y las demás la tensión de la fuente sin carga, y cada variante salía «no cumple» por las cargas que
    faltaban, no por la obra. Antes de medir, las etapas se ponen al día; si aun así falta una barra, no se mide nada.
    """
    casos['con'].Activate()
    adelantadas = etapas_al_dia(app)
    if adelantadas:
        print(f"  «{NOMBRES['con']}»: etapas adelantadas a su hora: {', '.join(adelantadas)}", flush=True)
    pedidas = [b for b in dict.fromkeys(barras or []) if b]
    if not pedidas:
        return None
    en_calculo = {t.loc_name for t in app.GetCalcRelevantObjects('*.ElmTerm') or []}
    faltan = [b for b in pedidas if b not in en_calculo]
    if faltan:
        return (f"en «{NOMBRES['con']}» no están las barras de {cuenta(len(faltan), 'carga nueva', 'cargas nuevas')} "
                f"({', '.join(faltan[:6])}): sus variaciones no se aplican en ese caso; no se mide ninguna obra sobre "
                'una red sin sus cargas')
    return None


def guardar_escenario(app) -> None:
    """118:RF-72: guarda el escenario activo, si lo hay; si DIgSILENT no puede, se dice y no se sigue."""
    escenario = app.GetActiveScenario()
    if escenario is not None and quedo_sin_guardar(escenario):
        raise RuntimeError(f'DIgSILENT no guardó el escenario «{escenario.loc_name}»')


def barras_sin_servicio(app) -> list[str]:
    """087:RF-42: las barras de media sin servicio de toda la red del caso activo."""
    relevantes = getattr(app, 'GetCalcRelevantObjects', None)
    aisladas = []
    for b in (relevantes('*.ElmTerm') or []) if relevantes is not None else []:
        try:
            if float(getattr(b, 'uknom', 0) or 0) >= 1.0 and int(b.IsEnergized()) == 0:
                aisladas.append(b.loc_name)
        except Exception:  # noqa: BLE001, S110 - sin el dato, no cuenta
            pass
    return sorted(aisladas)


class _Sorteo:
    """Escenario temporal, copia del del caso, donde se escalan las cargas existentes por el
    factor de su alimentador; se borra al salir y vuelve el escenario del caso (025:RF-51).

    073:RF-25, RF-39: en valle, las cargas nuevas también: apagadas o a su potencia.
    """

    def __init__(self, app, alims, feeders, existentes: set[str]):
        self.app, self.alims, self.feeders, self.existentes = app, alims, feeders, existentes

    def __enter__(self):
        app = self.app
        self.original = app.GetActiveScenario()
        if self.original is None:
            # Sin escenario, escribir la demanda cambiaría la red del caso, no un escenario.
            raise RuntimeError(f'«{app.GetActiveStudyCase().loc_name}» no tiene escenario de '
                               'operación: no se sortea sobre él')
        carpeta = app.GetProjectFolder('scen', 1)
        nombre = nombre_libre(carpeta, 'IntScenario', 'CSG_sorteo_escalera')
        self.base, self.nuevas = {}, {}
        # 118:RF-72: DIgSILENT no copia un escenario con cambios sin guardar: ``AddCopy`` devuelve ``None``. Chincha
        # (2026-12-16): la transferencia de TM106 a TM103 acababa de abrir la cabecera; la copia salió vacía con el
        # escenario ya desactivado, y «Con proyecto» quedó sin él, con 79 cargas sin servicio. Se guarda antes, y no se
        # desactiva el del caso hasta tener la copia. Lo maniobrado se deshace y se guarda al retirar la variante.
        guardar_escenario(app)
        self.temporal = carpeta.AddCopy(self.original, nombre)
        if self.temporal is None:
            raise RuntimeError(f'DIgSILENT no copió el escenario «{self.original.loc_name}»: no se sortea sobre él')
        self.original.Deactivate(0)
        self.temporal.Activate()
        try:
            return self._leer_cargas()
        except BaseException:
            # 081:RF-102: un fallo al entrar no llega a ``__exit__``; sin esto el temporal quedaba activo en el caso
            # (Pisco, 2026-12-12: «CSG_sorteo_escalera» se quedó en «Con proyecto» tras un error al leer sus cargas).
            self.__exit__()
            raise

    def _leer_cargas(self):
        # 063:RF-28: se escala ``scale0``, no ``plini``/``qlini``. Sonda en una copia de SM298
        # (2026-11-02): las existentes daban 7,2 MW; tras escribir ``plini × 0,35`` en el
        # escenario, 9,1 MW, y lo mismo con cualquier factor (en PC escribir la Q mueve el cos φ
        # y la calibración vive en ``scale0``). Todos los sorteos medían la misma red: CLIENTE K a
        # 0,938 p.u. con factores de 0,35 a 0,74, y las variantes salían al 94,5 %. Con
        # ``scale0 × 0,35`` la demanda bajó a 3,2 MW e CLIENTE K subió a 0,960 p.u.
        self.base = {}
        self.nuevas = {}
        for f in self.feeders:
            for c in _cargas_de(self.alims, f):                              # 063:RF-39
                destino = self.base if c.loc_name in self.existentes else self.nuevas
                destino[id(c)] = (c, f, float(getattr(c, 'scale0', 1.0) or 0.0))
        return self

    def escalar(self, factores: dict[str, float], factor_nuevas: float | None = None,
                por_nombre_nuevas: dict[str, float] | None = None) -> None:
        for c, f, s0 in self.base.values():
            c.scale0 = s0 * float(factores.get(f, 1.0))
        if factor_nuevas is not None:
            for c, _f, s0 in self.nuevas.values():
                c.scale0 = s0 * float(factor_nuevas)
        if por_nombre_nuevas is not None:
            # 042:RF-133: cada carga nueva con la fracción que ya entró en ese año (0 antes de su año de ingreso).
            for c, _f, s0 in self.nuevas.values():
                fraccion = next((float(x) for n, x in por_nombre_nuevas.items()
                                 if n and str(c.loc_name).startswith(str(n)[:36])), None)
                if fraccion is not None:
                    c.scale0 = s0 * fraccion

    def __exit__(self, *exc):
        try:
            for c, _f, s0 in (*self.base.values(), *self.nuevas.values()):      # todavía en el temporal
                c.scale0 = s0
            self.temporal.Deactivate(0)
        finally:
            self.original.Activate()
            self.temporal.Delete()
        return False


#: 098:RF-28: lo que dice la evaluación de una variante que no quedó aplicada donde se mide.
NO_APLICADA = 'no aplicada'


def _clave_obras(obras) -> str:
    return json.dumps(sorted(json.dumps(o, sort_keys=True, ensure_ascii=False) for o in obras), ensure_ascii=False)


def _sin_regulador(v: dict) -> str:
    """098:RF-34: la clave de las obras de la variante sin sus reguladores."""
    return _clave_obras([o for o in v.get('obras') or [] if o.get('clase') != 'regulador'])


def sin_cambio(antes: dict, despues: dict, tol_u: float = 1e-6, tol_carga: float = 1e-4) -> bool:
    """098:RF-28: si dos medidas convergidas dan las mismas tensiones y cargas, barra por barra y tramo por tramo."""
    if not (antes.get('converge') and despues.get('converge')):
        return False
    ua, ud = antes.get('u') or {}, despues.get('u') or {}
    ca, cd = antes.get('carga') or {}, despues.get('carga') or {}
    if not ud or set(ua) != set(ud) or set(ca) != set(cd):
        return False
    return (all(abs(float(ua[b] or 0) - float(ud[b] or 0)) <= tol_u for b in ud)
            and all(abs(float(ca[e] or 0) - float(cd[e] or 0)) <= tol_carga for e in cd))


def consigna_ofrecida(plan: dict) -> bool:
    """042:RF-171: si alguna variante del plan es la consigna de cabecera (la toma de la SET)."""
    return any(o.get('clase') == 'consigna' for v in plan.get('variantes') or [] for o in v.get('obras') or [])


def evaluar(app, plan: dict, *, cancelado=lambda: False) -> tuple[dict, int]:
    """Cada variante de la escalera en «Con proyecto <año>»: con la máxima y, si cumple, en los
    sorteos; sin dejar ninguna obra ni el escenario temporal (025:RF-50 a RF-52b, RF-44b).

    ``plan``: ``project``, ``anio_casos``, ``feeders``, ``variantes`` (``nombre`` y ``obras``),
    ``barras_cargas`` (las barras de media de las cargas nuevas), ``sorteos`` (``factores``
    por alimentador), ``parametros`` (el perfil con ``escalera``, ``planificacion`` y
    ``estudios``) y ``valle`` (sus ``puntos``, 073:RF-25). Devuelve por variante si cumple con la
    máxima, la fracción de sorteos que cumplen, sus pérdidas con la máxima y lo medido en valle.
    """
    from convertersmartgrid.aplicacion.escalera_optima import (cumple, cumple_en_valle, definitiva, grupo_economico,
                                                    hace_falta_seguir, parametros, plan_de_corto_plazo,
                                                    plan_de_horizonte)
    from convertersmartgrid.adaptadores.informes import clasificar_bajo_limite
    from convertersmartgrid.aplicacion.valle import CASOS_CARGAS, anotar_punto, sin_comprobar
    if plan.get('objetivo_absoluto'):
        # 098:RF-60: el alimentador sin cargas nuevas se juzga con la norma, no contra «Sin proyecto» (la misma red).
        cumple = functools.partial(cumple, absoluto=True)
    # 042:RF-118: aquí y no arriba: escalera_optima arrastra módulos con itertools.pairwise, que no tiene el Python
    # 3.9 de los DIgSILENT antiguos (103:RF-5); el guion se carga con él.
    from convertersmartgrid.aplicacion.escalera_optima import puntos_criticos as _puntos_criticos

    informe: dict[str, Any] = {'project': plan.get('project'), 'modo': 'evaluar', 'variantes': [],
                               'avisos': [], 'cancelado': False,
                               'mide_reguladores': True}                       # 082:RF-145, RF-147
    plan = {**plan, '_lecturas': {}}                 # 042:RF-166: la red y los tipos, una vez por orden
    try:
        p = parametros(plan.get('parametros') or {}, plan.get('tipo_cambio'))       # 025:RF-67
    except ValueError as exc:
        return {**informe, 'error': str(exc)}, 2
    proyecto = activar_proyecto(app, plan['project'], plan.get('folder'))
    if proyecto is None:
        return {**informe, 'error': f"no existe el proyecto {plan['project']!r} en DIgSILENT"}, 2
    anio = informe['anio_casos'] = anio_del_plan(plan)
    casos = casos_del_plan(app, plan)
    if 'sin' not in casos or 'con' not in casos:
        return {**informe, 'error': f"faltan «{nombre_caso('sin', anio)}» o «{nombre_caso('con', anio)}»"}, 2
    feeders = list(plan.get('feeders') or [])
    restituir_pendientes(app, plan, casos, informe)                               # 081:RF-82
    alims = Alimentadores(app, proyecto, feeders)
    barras = list(plan.get('barras_cargas') or [])
    sorteos = list(plan.get('sorteos') or [])
    # 073:RF-25: los puntos de valle de la medición. ``scale0`` lleva P y Q juntas: aquí la Q va con
    # el factor de la P, y lo exacto es la calibración a valle en su caso (T8).
    puntos_valle = list((plan.get('valle') or {}).get('puntos') or [])
    if puntos_valle:
        informe['avisos'].append('En valle, la Q se escala con el factor de la P (scale0): la Q medida entra con '
                                 'la calibración a valle.')
    inicial = app.GetActiveStudyCase()
    falta = con_proyecto_con_sus_cargas(app, casos, barras)                       # 081:RF-101
    if falta:
        informe['error'] = falta
        print(f'ERROR: {falta}', flush=True)
        if inicial is not None:
            inicial.Activate()
        return informe, 1
    # 042:RF-123: con las cargas nuevas activas, también su barra propia: la tensión que cuenta es la de la carga.
    barras = list(dict.fromkeys(barras + barras_propias_de_cargas(
        [t.loc_name for t in app.GetCalcRelevantObjects('*.ElmTerm') or [] if float(getattr(t, 'uknom', 0) or 0) > 1.0],
        plan.get('cargas_sed'))))
    # 042:RF-149: las obras aprobadas del alimentador se miden antes de apartarlas; si con ellas ya cumple, no se reabre la
    # escalera. Pisco (2026-12-07): tras corregir solo el banco de PA111, AL209 y CHI201 apartaban sus obras ya
    # confirmadas en el conjunto (087:RF-45) y volvían a probar variantes: trabajo doble.
    activas = {v.loc_name for v in app.GetActiveNetworkVariations() or []}
    propias = [n for n in plan.get('apartar_obras') or [] if n in activas]
    # 082:RF-137: la concordancia no se salta: mide las variantes con las obras apartadas aunque con ellas ya cumpla.
    # Chincha (2026-12-16): CA105 con su migración daba «ya cumple» en cada tanda y no dejaba ninguna fila medida.
    if propias and not plan.get('aplicando_elegida') and not plan.get('solo_medir'):
        con_obras = medida_para_criterio(app, alims, feeders, barras=barras)
        casos['sin'].Activate()
        sin_obras = medida_para_criterio(app, alims, feeders, barras=barras)
        casos['con'].Activate()
        bien, motivos = cumple(sin_obras, con_obras, barras, p)
        if bien and consigna_ofrecida(plan) and any(u > p.tension_max_pu for u in (con_obras.get('u') or {}).values()):
            bien, motivos = False, ['sobre la tensión máxima por la fuente: se prueba la consigna de cabecera']   # 042:RF-171
        if bien:
            informe['ya_cumple'] = {'fraccion': 1.0, 'perdidas_kw': con_obras.get('perdidas_kw'), 'con_sus_obras': propias,
                                    'medida': 'con la máxima y sus obras aprobadas; los sorteos y el valle, en la '
                                              'confirmación del sistema (087:RF-45)'}
            print(f"  «Con proyecto» ya cumple con sus obras ({', '.join(propias)}): no se reabre la escalera", flush=True)
            if inicial is not None:
                inicial.Activate()
            return informe, 0
        informe['avisos'].append(f"Con sus obras ({', '.join(propias)}) no cumple: {'; '.join(list(motivos)[:3])}; se reabre "
                                 'la escalera.')
    ajenas: list = []
    diario_apartadas = None
    try:
        # 098:RF-36: dentro del ``try``: lo apartado vuelve aunque falle a mitad; la obra apartada, anotada en disco.
        diario_apartadas = anotar_apartadas(plan, casos['con'], list(plan.get('apartar_obras') or []),
                                            plan.get('operacion_apartadas'))
        ajenas = _apartar_cargas_de(app, list(plan.get('apartar_cargas_de') or []),
                                    plan.get('apartar_variaciones'), plan.get('apartar_obras'))   # RF-69, 098:RF-36
        por_no_converger = sorted(set(plan.get('apartadas_por_no_converger') or ())
                                  & {v.loc_name for v in ajenas})
        if por_no_converger:
            # 087:RF-77: «Con proyecto» no convergía con ellas; las obras de este alimentador se juzgan sin ellas.
            informe['apartadas_por_no_converger'] = por_no_converger
            print('  Se miden con estas cargas apartadas, porque «Con proyecto» no converge con ellas: '
                  + ', '.join(por_no_converger) + '; vuelven al terminar.', flush=True)
        apartar_obras_con_su_operacion(app, plan, casos, diario_apartadas, informe['avisos'])
        # «Sin proyecto» con la máxima y con cada sorteo, una sola vez (RF-50).
        casos['sin'].Activate()
        existentes = {c.loc_name for f in feeders for c in _cargas_de(alims, f)}   # 063:RF-39
        for f in feeders:
            # 063:RF-40: una troncal fuera del ElmFeeder entra en la evaluación, y se dice.
            elm = alims.elm.get(f)
            crudo = getattr(elm, 'crudo', elm)
            vistas = {c.loc_name for c in (crudo.GetObjs('ElmLod') if crudo is not None else [])}
            fuera = [c.loc_name for c in _cargas_de(alims, f) if c.loc_name not in vistas]
            if fuera:
                informe['avisos'].append(f'{f}: {len(fuera)} cargas de otra troncal, fuera de su ElmFeeder, entran '
                                         'en los sorteos, las pérdidas y el criterio.')
        sin_max = medida_para_criterio(app, alims, feeders, barras=barras)
        informe['sin_proyecto'] = {'converge': sin_max['converge'], 'perdidas_kw': sin_max['perdidas_kw']}
        # 118:RF-73: barras sin servicio antes de poner ninguna obra: el criterio rechazaría todas por ellas. Chincha
        # (2026-12-17): con la cabecera de TM106 abierta, PE105, PN101 y CHN102 probaron dos horas de variantes y todas
        # salieron «no cumple: 236 barras de media quedan aisladas», las mismas 236 en los tres.
        if sin_max.get('aisladas') is not None:
            # Solo las que en «Sin proyecto» tenían servicio: las barras propias de las cargas nuevas las mira 081:RF-101.
            servidas = {b.loc_name for b in app.GetCalcRelevantObjects('*.ElmTerm') or []} - set(sin_max['aisladas'])
            casos['con'].Activate()
            flujo_de_carga(app)
            rotas = sorted(servidas & set(barras_sin_servicio(app)))
            casos['sin'].Activate()
            if rotas:
                informe['error'] = (f"«{NOMBRES['con']}» tiene {cuenta(len(rotas), 'barra', 'barras')} de media sin servicio "
                                    f"antes de probar ninguna obra ({', '.join(rotas[:6])}): falta cerrar una cabecera o un "
                                    'enlace; no se mide ninguna obra sobre esa red')
                print(f"ERROR: {informe['error']}", flush=True)
                return informe, 1
        # 087:RF-28: la referencia sin obra se mide una vez por trabajo y se guarda; 042:RF-87 y RF-88: solo
        # la de los sorteos que van a usarse. Juntas: lo guardado puede ser solo la primera etapa.
        base = base_guardada(plan.get('base_sin_fichero'), len(sorteos), len(puntos_valle))
        sin_sorteos, sin_valle = (list(base[0]), list(base[1])) if base is not None else ([], [])
        # 042:RF-87: en la primera etapa, y sin etapas (0) o con pocos sorteos, todos.
        en_primera = len(sorteos) if not 0 < p.sorteos_etapa < len(sorteos) else p.sorteos_etapa

        def referencia_hasta(n: int) -> bool:
            """042:RF-88: la referencia sin obra de los sorteos que van a usarse; ``False`` si se cancela."""
            if n <= len(sin_sorteos):
                return True
            with _Sorteo(app, alims, feeders, existentes) as s:
                for i in range(len(sin_sorteos), n):
                    if i % 10 == 0 and cancelado():
                        informe['cancelado'] = True
                        return False
                    s.escalar(sorteos[i]['factores'])
                    sin_sorteos.append(medida_para_criterio(app, alims, feeders, ligera=True, barras=barras))
            if base is not None or puntos_valle_listos():
                guardar_base(plan.get('base_sin_fichero'), sin_sorteos, sin_valle)
            return True

        def puntos_valle_listos() -> bool:
            return len(sin_valle) == len(puntos_valle)

        if puntos_valle and not puntos_valle_listos():
            with _Sorteo(app, alims, feeders, existentes) as s, bancos_fuera_en_valle(alims, feeders):   # 073:RF-43
                for pt in puntos_valle:
                    s.escalar(pt['factores'], 0.0)
                    sin_valle.append(medida_para_criterio(app, alims, feeders, ligera=True, barras=barras))
        if not referencia_hasta(en_primera):
            return informe, 2
        guardar_base(plan.get('base_sin_fichero'), sin_sorteos, sin_valle)

        def medir_valle() -> dict[str, Any]:
            """Lo que está activo en cada punto de valle, sin las cargas nuevas y con ellas, en un
            escenario temporal (073:RF-17, RF-25, RF-39)."""
            from convertersmartgrid.adaptadores.optimizacion_oraculo import MOTIVO_SIN_VALLE, sin_valle as no_juzga_valle
            if feeders and all(no_juzga_valle(f) for f in feeders):                       # 073:RF-44, como el oráculo
                return sin_comprobar(MOTIVO_SIN_VALLE)
            fila = sin_comprobar()
            casos_valle = CASOS_CARGAS if barras else CASOS_CARGAS[:1]
            with _Sorteo(app, alims, feeders, existentes) as s, bancos_fuera_en_valle(alims, feeders):   # 073:RF-43
                for pt, sin_i in zip(puntos_valle, sin_valle):
                    for caso, factor_nuevas in casos_valle:
                        s.escalar(pt['factores'], factor_nuevas)
                        con = medida_para_criterio(app, alims, feeders, ligera=True, barras=barras)
                        bien, motivos = cumple_en_valle(sin_i, con, barras if factor_nuevas else [], p)    # 042:RF-85
                        anotar_punto(fila, pt, caso, bien, motivos, con.get('u') or {})
            return fila

        def con_variante(v, medir):
            """Crea las obras de ``v``, mide con ``medir()`` y las borra (RF-54); ``None`` y el
            error si no se pudieron crear."""
            # 098:RF-34: ``aplicar`` dentro del ``try``: si se corta a mitad, lo que alcanzó a cambiar (variaciones,
            # aperturas, el flujo y las tomas) se deshace igual, con lo anotado en disco de esta variante.
            hecho: dict = {}
            try:
                hecho, _rc = aplicar(app, {**plan, 'obras': v['obras'], 'evaluando': True})
                errores = [o['error'] for o in hecho.get('obras') or [] if o.get('error')] + (
                    [hecho['error']] if hecho.get('error') else [])
                # 098:RF-28: una obra que quedó inactiva en «Con proyecto» (su flujo no convergió, 011:RF-66) no se mide
                # como si estuviera: CA191 (2026-11-07) dio «cambio a 22.9 kV» con las tensiones de sin obra.
                inactivas = [o for o in hecho.get('obras') or [] if o.get('variacion') and not o.get('error')
                             and NOMBRES['con'] in (o.get('casos') or [])
                             and NOMBRES['con'] not in (o.get('casos_activos') or [])]
                if inactivas and not errores:
                    errores = [f"{NO_APLICADA}: {o['variacion']} quedó inactiva en «{NOMBRES['con']}»: "
                               + '; '.join(a for a in o.get('avisos') or [] if 'no converge' in a)[:900] for o in inactivas]
                if errores:
                    return None, '; '.join(errores)
                casos['con'].Activate()
                return medir(), None
            finally:
                filas_v = list(hecho.get('obras') or [])
                creadas = [o['variacion'] for o in filas_v if o.get('variacion')]
                # 098:RF-34: cada restitución en su ``try``: si una falla, las otras se hacen igual.
                try:
                    carpeta = app.GetProjectFolder('scheme')
                    por_nombre = {x.loc_name: x for x in (carpeta.GetContents('*.IntScheme', 1) if carpeta else [])}
                    for n in creadas:
                        var = por_nombre.get(n)
                        if var is not None:
                            for rol in ('sin', 'con'):
                                casos[rol].Activate()
                                var.Deactivate()
                            var.Delete()
                finally:
                    try:
                        # 081:RF-81: lo abierto es dato del escenario y sobrevive a la variación borrada (Pisco, 2026-11-07).
                        restituir_lo_abierto(app, casos, filas_v, plan)
                    finally:
                        try:
                            informe['avisos'] += restituir_el_flujo(app, casos, filas_v, plan)       # 098:RF-34
                        finally:
                            if not filas_v:
                                # ``aplicar`` no llegó a devolver sus filas: lo anotado en disco de esta evaluación.
                                # 098:RF-36: lo apartado y la sustitución de esta corrida no son restos.
                                restos = restituir_pendientes(app, {**plan, 'solo_aperturas': True}, casos, {})
                                if restos:
                                    informe['avisos'].append(
                                        f"«{v['nombre']}» se cortó al crearse: se restituye lo que anotó, "
                                        + ', '.join(sorted({str(e.get('nombre')) for e in restos})) + '.')
                # 087:RF-51: una obra que cambia la topología (enlace, migración) deja el ElmFeeder con la red de la variante
                # hasta otro flujo; sin él, la siguiente creación de la misma obra no hallaba su nodo («no tiene camino
                # cerrado desde su cabecera», CHI291, Pisco, 2026-11-04) y sus sorteos y su alcance salían vacíos.
                if creadas and any(o.get('clase') in TOPOLOGIA for o in v['obras']):
                    casos['con'].Activate()
                    flujo_de_carga(app)

        def bajas(con: dict[str, Any]) -> dict[str, Any]:
            """086:RF-48: de cada barra, solo las que quedan bajo el límite con la máxima; las dos medidas ya están
            hechas, y guardar la ``u`` entera por variante pesaría sin que nadie la use (SI192, 2026-11-04)."""
            return clasificar_bajo_limite(sin_max.get('u') or {}, con.get('u') or {}, barras, p.tension_min_pu, p.tolerancia_pu)

        fallidos: list[dict] = []        # 063:RF-28: qué sorteos fallan y por qué, de la última variante
        certeza: dict = {}               # 087:RF-9: sorteos usados y probabilidad de cumplir, de la última variante

        def sortear(desde=0, hasta=None, fallos_antes=0):
            """Fracción de sorteos que cumplen; deja de sortear en cuanto ya no puede llegar a la
            del perfil (RF-72). Anota en ``fallidos`` el instante, el factor y el motivo de cada
            sorteo que falla: en SM298 (2026-11-01) tres variantes se quedaban en el 94,5 % y no se
            sabía si era por la máxima o por el valle."""
            # 087:RF-8: con la marca del plan se para también a favor, en cuanto la certeza lo permite; sigue
            # contando lo de la etapa anterior (042:RF-87), para no empezar de cero la posterior.
            from convertersmartgrid.dominio.seleccion_bayesiana import Seguimiento

            hasta = len(sorteos) if hasta is None else hasta
            seg = Seguimiento(len(sorteos), p.cumplimiento, bayesiana=bool(plan.get('parada_bayesiana')),
                              cumplen=desde - fallos_antes, fallan=fallos_antes)
            admite = int((1 - p.cumplimiento) * len(sorteos) + 1e-9)
            if not desde:
                fallidos.clear()
            with _Sorteo(app, alims, feeders, existentes) as s:
                for i, (sorteo, sin_i) in enumerate(zip(sorteos[desde:hasta], sin_sorteos[desde:hasta]), desde):
                    if i % 10 == 0 and cancelado():          # una variante puede llevar minutos
                        informe['cancelado'] = True
                        return None
                    s.escalar(sorteo['factores'])
                    bien, motivos = cumple(sin_i, medida_para_criterio(app, alims, feeders, ligera=True, barras=barras), barras, p)
                    if not bien:
                        fallidos.append({'instante': sorteo.get('instante'), 'factores': sorteo.get('factores'),
                                         'motivos': list(motivos)[:3]})
                    if seg.anota(bien):
                        break
            certeza.clear()
            certeza.update(seg.resumen())                                    # 087:RF-9
            if seg.bayesiana:
                return seg.fraccion()
            fallos = seg.fallan
            if fallos > admite:
                # En la primera etapa, sobre lo medido: con más fallos de los que caben no hay que seguir.
                return (len(sorteos) - fallos) / len(sorteos) if hasta == len(sorteos) else seg.cumplen / seg.medidos
            return (hasta - fallos) / hasta

        def por_etapas(v=None):
            """042:RF-87: la primera etapa y, si queda cerca del criterio, el resto; ``(fracción, error, medidos)``.
            Con la parada bayesiana (087:RF-8), el resto solo si la posterior aún no ha decidido."""
            medir = (lambda f: con_variante(v, f)) if v is not None else (lambda f: (f(), None))
            n = len(sorteos)
            fraccion, error = medir(lambda: sortear(0, en_primera))
            decidida = bool(certeza.get('parada')) if plan.get('parada_bayesiana') else False
            if error or fraccion is None or decidida or not hace_falta_seguir(fraccion, en_primera, n, p):
                return fraccion, error, certeza.get('sorteos_usados') or en_primera
            fallos = round((1 - fraccion) * en_primera)
            casos['sin'].Activate()
            listo = referencia_hasta(n)
            casos['con'].Activate()
            if not listo:
                return None, None, en_primera
            fraccion, error = medir(lambda: sortear(en_primera, n, fallos))
            return fraccion, error, certeza.get('sorteos_usados') or n

        def de_cada_alimentador() -> dict[str, set[str]]:
            """Los nombres de barras y tramos de cada alimentador, para saber a quién culpar de un motivo."""
            out: dict[str, set[str]] = {}
            for f in feeders:
                elm = alims.elm.get(f)
                try:
                    objs = list(elm.GetObjs('ElmTerm')) + list(elm.GetObjs('ElmLne')) if elm is not None else []
                except Exception:  # noqa: BLE001 - sin el alimentador, sin nombres
                    objs = []
                out[f] = {o.loc_name for o in objs}
            return out

        def confirmar_conjunto(con: dict[str, Any]) -> dict[str, Any]:
            """087:RF-45, RF-46: el sistema entero con todas sus obras y sus cargas nuevas, en un solo flujo por instante.

            Pisco (2026-11-04, el usuario): «¿por qué DIgSILENT corre alimentador por alimentador y no todo el sistema?».
            Cada escalón se elige con los otros apartados (025:RF-69); juntos pueden pesar en la SET o el vecino que
            comparten. Aquí se mide todo junto y se dice de qué alimentadores son los motivos.
            """
            bien, motivos = cumple(sin_max, con, barras, p)
            fila: dict[str, Any] = {'maxima': bien, 'motivos': list(motivos), 'fraccion': None, 'perdidas_kw': con.get('perdidas_kw'),
                                    'aisladas': sorted(set(con.get('aisladas') or []) - set(sin_max.get('aisladas') or [])),
                                    'bajo_limite': bajas(con)}
            textos = list(motivos)
            # Todos los motivos de cada alimentador, no solo los 5 primeros: con sus barras y tramos.
            nombres = de_cada_alimentador()
            por_alimentador: dict[str, list[str]] = {}
            for f, propios in nombres.items():
                sin_f = {**sin_max, 'u': {b: x for b, x in (sin_max.get('u') or {}).items() if b in propios},
                         'carga': {e: x for e, x in (sin_max.get('carga') or {}).items() if e in propios}}
                con_f = {**con, 'u': {b: x for b, x in (con.get('u') or {}).items() if b in propios},
                         'carga': {e: x for e, x in (con.get('carga') or {}).items() if e in propios}}
                ok_f, motivos_f = cumple(sin_f, con_f, [b for b in barras if b in propios], p)
                if not ok_f:
                    por_alimentador[f] = list(motivos_f)
            if bien and sorteos:
                fila['fraccion'], error, fila['sorteos_medidos'] = por_etapas()
                fila['error'] = error
                fila['certeza'] = dict(certeza)
                textos += [m for x in fallidos for m in x.get('motivos') or []]
            if bien and puntos_valle:
                fila.update(medir_valle())
                textos += list(fila.get('valle_motivos') or [])
            for f, propios in nombres.items():
                if f not in por_alimentador and any(n in t for t in textos[len(motivos):] for n in propios if len(n) > 3):
                    por_alimentador[f] = [t for t in textos[len(motivos):] if any(n in t for n in propios if len(n) > 3)][:5]
            fila['cumple'] = bool(bien and (fila['fraccion'] is None or fila['fraccion'] >= p.cumplimiento)
                                  and fila.get('valle') is not False)
            fila['por_alimentador'] = por_alimentador
            return fila

        # RF-74: con lo que ya tiene «Con proyecto» (una obra de una escalera anterior), si
        # cumple no se prueba ninguna variante.
        casos['con'].Activate()
        con_actual = medida_para_criterio(app, alims, feeders, barras=barras)
        if plan.get('solo_confirmar'):
            informe['conjunto'] = confirmar_conjunto(con_actual)                 # 087:RF-45
            if not con_actual.get('converge'):
                # 087:RF-70: sin converger, todos los alimentadores salen culpables; antes de ninguna ronda, qué cargas
                # nuevas lo rompen y qué dice DIgSILENT. Nasca (2026-12-03) rehacía la escalera de los 17 por una.
                informe['conjunto']['no_converge'] = por_que_no_converge(app, casos['con'], flujo_con_mensajes,
                                                                         list(feeders))
            return informe, 0
        def primeras_en_conjunto() -> dict[str, Any]:
            """042:RF-169: las variantes de varios alimentadores, una de cada uno por ronda, en un mismo flujo del sistema.

            Usuario (2026-12-12): «DIgSILENT puede validar todo el sistema en una sola ejecución de flujos, no
            necesariamente por cada alimentador, y lo hace en segundos». Cada ronda pone la siguiente variante de cada
            alimentador que sigue en el conjunto, corre un flujo y lee a cada uno por separado: su variante se juzga con
            sus barras y sus tramos frente a su «Sin proyecto», con el mismo criterio que su escalera. Lo que miden dos
            alimentadores (el transformador de la SET que comparten) se juzga aparte: si no cumple, la variante no es solo
            suya y cada uno la mide en su escalera. Un alimentador deja el conjunto en su primera variante que cumple con
            la máxima (sus sorteos, su alcance y su valle los mide su escalera) o en la que no se puede juzgar así (no se
            crea, el flujo de todos no converge, deja barras de sus cargas sin tensión o no cambia nada en él): desde ahí
            sigue con su escalera propia, que no repite lo medido aquí (098:RF-32).
            """
            pedidas = plan.get('primeras_en_conjunto') or {}
            pendientes = [f for f in feeders if (pedidas.get(f) or {}).get('variantes')]
            salida: dict[str, dict[str, Any]] = {f: {'filas': [], 'sigue': None} for f in pendientes}
            medias = [t.loc_name for t in app.GetCalcRelevantObjects('*.ElmTerm') or []
                      if float(getattr(t, 'uknom', 0) or 0) > 1.0]
            barras_de = {f: list(dict.fromkeys([str(b) for b in pedidas[f].get('barras_cargas') or []]
                                               + barras_propias_de_cargas(medias, {f: pedidas[f].get('cargas_sed') or {}})))
                         for f in pendientes}

            def leer(activos: list[str]) -> dict[str, dict[str, Any]]:
                """Un flujo del sistema y la medida de cada alimentador, como la toma su escalera."""
                flujo = flujo_de_carga(app)
                return {f: medida_para_criterio(app, alims, [f], barras=barras_de[f], flujo=flujo) for f in activos}

            def a_su_escalera(fs, motivo: str) -> None:
                for f in list(fs):
                    if f in pendientes:
                        pendientes.remove(f)
                        salida[f]['sigue'] = motivo
                        print(f'  {f}: sigue con su escalera: {motivo}', flush=True)

            casos['sin'].Activate()
            sin_de = leer(pendientes)
            nombres = de_cada_alimentador()                       # con la red de «Sin proyecto», de quién es cada barra
            casos['con'].Activate()
            con_de = leer(pendientes)
            # Sin obra, cada alimentador se mide igual que en su escalera: el mismo flujo de todo el sistema.
            for f in list(pendientes):
                if not con_de[f].get('converge'):
                    a_su_escalera([f], f"«{NOMBRES['con']}» no converge sin obra")
                elif cumple(sin_de[f], con_de[f], barras_de[f], p)[0]:
                    a_su_escalera([f], 'ya cumple con la máxima sin obra; su escalera lo confirma con sus sorteos')
            vistos: dict[str, int] = {}
            for f in pendientes:
                for k in set(con_de[f].get('u') or {}) | set(con_de[f].get('carga') or {}):
                    vistos[k] = vistos.get(k, 0) + 1
            compartidos = {k for k, n in vistos.items() if n > 1}

            def parte(m: dict[str, Any], suyo) -> dict[str, Any]:
                return {**m, 'u': {b: x for b, x in (m.get('u') or {}).items() if suyo(b)},
                        'carga': {e: x for e, x in (m.get('carga') or {}).items() if suyo(e)}}

            def propia(m: dict[str, Any], f: str) -> dict[str, Any]:
                fuera = parte(m, lambda k: k not in compartidos)
                if m.get('aisladas') is not None:
                    fuera['aisladas'] = [b for b in m['aisladas'] if b in nombres.get(f, ())]
                return fuera

            ronda = 0
            while pendientes:
                if cancelado():
                    informe['cancelado'] = True
                    break
                a_su_escalera([f for f in pendientes if ronda >= len(pedidas[f]['variantes'])], 'sin más variantes')
                juntas = [(f, pedidas[f]['variantes'][ronda]) for f in pendientes]
                if not juntas:
                    break
                errores: dict[str, str] = {}

                def poner(resto, puestas):
                    """Crea cada variante de la ronda dentro de la anterior y mide con todas; la que no se crea, fuera."""
                    if not resto:
                        return puestas, leer(puestas)
                    f, v = resto[0]
                    medido, error = con_variante(v, lambda: poner(resto[1:], puestas + [f]))
                    if error is not None:
                        errores[f] = error
                        return poner(resto[1:], puestas)
                    return medido

                puestas, con_v = poner(juntas, [])
                for f, error in errores.items():
                    a_su_escalera([f], f"«{dict(juntas)[f]['nombre']}» no se crea con las de los demás: {error[:300]}")
                if not all(con_v[f].get('converge') for f in puestas):
                    a_su_escalera(puestas, 'el flujo con las variantes de todos no converge')
                    break
                aisladas = set(next(iter(con_v.values()), {}).get('aisladas') or ())
                aisladas -= set(next(iter(sin_de.values()), {}).get('aisladas') or ())
                if any(not any(b in propios for propios in nombres.values()) for b in aisladas):
                    a_su_escalera(puestas, 'deja barras aisladas que no son de ningún alimentador del conjunto')
                    break
                if compartidos:
                    juntos = {'converge': True, 'u': {}, 'carga': {}}
                    antes = {'converge': True, 'u': {}, 'carga': {}}
                    for f in puestas:
                        for m, a in ((con_v[f], juntos), (sin_de[f], antes)):
                            c = parte(m, lambda k: k in compartidos)
                            a['u'].update(c['u'])
                            a['carga'].update(c['carga'])
                    bien_c, motivos_c = cumple(antes, juntos, [], p)
                    if not bien_c:
                        de_todos = [f for f in puestas if compartidos & (set(con_v[f].get('u') or {})
                                                                         | set(con_v[f].get('carga') or {}))]
                        a_su_escalera(de_todos, 'lo que comparte con los demás no cumple: ' + '; '.join(motivos_c[:3]))
                for f in [f for f in puestas if f in pendientes]:
                    v, con_f = dict(juntas)[f], con_v[f]
                    u = con_f.get('u') or {}
                    sin_tension = [b for b in barras_de[f] if u.get(b) is None]
                    if sin_tension:
                        a_su_escalera([f], f"«{v['nombre']}» deja sin tensión {', '.join(sin_tension[:6])} (081:RF-101)")
                        continue
                    if sin_cambio(propia(con_de[f], f), propia(con_f, f)):
                        a_su_escalera([f], f"«{v['nombre']}» no cambia nada en él (098:RF-28)")
                        continue
                    bien, motivos = cumple(propia(sin_de[f], f), propia(con_f, f), barras_de[f], p)
                    cargas_max = [float(c) for c in (con_f.get('carga') or {}).values() if c is not None]
                    fila = {'nombre': v['nombre'], 'maxima': bool(bien), 'motivos': list(motivos), 'fraccion': None,
                            'perdidas_kw': con_f.get('perdidas_kw'), 'error': None, 'sin_sortear': None,
                            'u_cargas': {b: u.get(b) for b in barras_de[f]},
                            'u_min_mt': min(u.values()) if u else None, 'u_max_mt': max(u.values()) if u else None,
                            'puntos_criticos': _puntos_criticos(u, (sin_de[f] or {}).get('u'), u_min=p.tension_min_pu,
                                                                u_max=p.tension_max_pu),
                            'bajo_limite': clasificar_bajo_limite((sin_de[f] or {}).get('u') or {}, u, barras_de[f],
                                                                  p.tension_min_pu, p.tolerancia_pu),
                            'carga_max_pct': max(cargas_max) if cargas_max else None,
                            'en_conjunto': sorted(puestas)}
                    salida[f]['filas'].append(fila)
                    print(f"  {f}: {v['nombre']}: máxima {'cumple' if bien else 'no cumple'}, medida con "
                          f"{', '.join(g for g in sorted(puestas) if g != f) or 'ninguno más'}", flush=True)
                    if bien:
                        # Sus sorteos, su alcance y su valle, con su variante sola, en su escalera.
                        a_su_escalera([f], f"«{v['nombre']}» cumple con la máxima")
                ronda += 1
            return salida

        if plan.get('primeras_en_conjunto'):
            informe['primeras'] = primeras_en_conjunto()                            # 042:RF-169
            return informe, 0
        # 087:RF-44: al aplicar la obra ya elegida no hay sorteos (042:RF-59) y sin ellos «ya cumple» con la máxima
        # salía al 100 %: CHI291 (Pisco, 2026-11-04) se dio por resuelto con su sección elegida y sin aplicarla.
        # 042:RF-171: con la consigna de cabecera ofrecida y barras sobre el máximo, no «ya cumple»: la sobretensión de la
        # fuente se perdona a las obras (RF-162), pero la toma de la SET la corrige. AL209 de Pisco (2026-12-12), a 1,058.
        sobre_max = consigna_ofrecida(plan) and any(u > p.tension_max_pu for u in (con_actual.get('u') or {}).values())
        if not plan.get('aplicando_elegida') and not sobre_max and cumple(sin_max, con_actual, barras, p)[0]:

            fraccion = por_etapas()[0] if sorteos else 1.0
            if fraccion is None:
                return informe, 2
            if fraccion >= p.cumplimiento:
                informe['ya_cumple'] = {'fraccion': fraccion, 'perdidas_kw': con_actual['perdidas_kw'],
                                        'bajo_limite': bajas(con_actual),              # 086:RF-48
                                        # 042:RF-118: también sin obras, dónde cae más la tensión.
                                        'puntos_criticos': _puntos_criticos(con_actual.get('u'), (sin_max or {}).get('u'),
                                                                            u_min=p.tension_min_pu, u_max=p.tension_max_pu)}
                if puntos_valle:                                                       # 073:RF-26
                    informe['ya_cumple'].update(medir_valle())
                print(f'  «Con proyecto» ya cumple: sorteos {100 * fraccion:.0f} %', flush=True)
                return informe, 0

        # Fase 1: todas con la máxima (RF-52b); con eso ya se sabe su costo anual entero.
        variantes = list(plan.get('variantes') or [])
        filas = []
        clases_que_cumplen: set = set()                                     # 042:RF-55
        primera_que_cumple = None                                           # 042:RF-90
        # 042:RF-91: los años los pone el perfil aquí: el plan solo trae la tasa.
        horizonte = plan.get('horizonte')
        if horizonte and feeders and not horizonte.get('anual'):
            # 098:RF-37: con ``periodo``, el año que tiene que aguantar la de corto plazo; si no, la vida útil (042).
            # 042:RF-133: el plan año a año ya trae sus años, factores y cargas nuevas: se usa tal cual.
            horizonte = (plan_de_corto_plazo if horizonte.get('periodo') else plan_de_horizonte)(
                feeders[0], horizonte.get('tasa'), p)
        hay_definitiva = False

        def alcance():
            if horizonte.get('anual'):
                return alcance_anual()
            primeros: list[str] = []
            with _Sorteo(app, alims, feeders, existentes) as s:
                for anios in horizonte['anios']:
                    s.escalar(horizonte['factores'][str(anios)])
                    # 042:RF-107: el horizonte de vida útil, con el límite de planeamiento; el periodo, con el de los estudios.
                    bien, motivos = definitiva(medida_para_criterio(app, alims, feeders, ligera=True, barras=barras), p,
                                               largo_plazo=not horizonte.get('periodo'))
                    if bien:
                        return {'definitiva': anios == horizonte['anios'][0], 'aguanta_anios': anios, 'motivos': primeros,
                                'mas_corto': min(horizonte['anios']), 'probados': sorted(horizonte['anios'])}
                    primeros = primeros or list(motivos)
            # 098:RF-35: 0 es medido y sin llegar ni al horizonte más corto; sin medir, la fila no lleva horizonte.
            return {'definitiva': False, 'aguanta_anios': 0, 'motivos': primeros, 'mas_corto': min(horizonte['anios']),
                    'probados': sorted(horizonte['anios'])}

        def alcance_anual():
            """042:RF-133: año a año, del 1 al periodo, con la demanda de cada año y las cargas nuevas que ya entraron;
            aguanta hasta el último año seguido que cumple, y se dice el primero que falla.

            042:RF-135: si la demanda no baja de un año al siguiente, primero el último: si aguanta, aguanta los
            anteriores y basta un flujo; si no, se miden los anteriores en orden."""
            por_anio: dict[str, Any] = {}
            aguanta = 0
            anios = list(horizonte['anios'])
            with _Sorteo(app, alims, feeders, existentes) as s:
                if len(anios) > 1 and demanda_no_baja(horizonte, anios):
                    ultimo = anios[-1]
                    s.escalar(horizonte['factores'][str(ultimo)],
                              por_nombre_nuevas=(horizonte.get('nuevas') or {}).get(str(ultimo)))
                    medida = medida_para_criterio(app, alims, feeders, ligera=True, barras=barras)
                    bien, motivos = definitiva(medida, p, largo_plazo=False)
                    if bien:
                        por_anio = {str(a): {'cumple': True, 'motivos': [], 'deducido_del_anio': ultimo}
                                    for a in anios[:-1]}
                        por_anio[str(ultimo)] = {'cumple': True, 'motivos': [],
                                                 'perdidas_kw': (medida or {}).get('perdidas_kw')}   # 042:RF-137
                        return {'definitiva': True, 'aguanta_anios': ultimo, 'motivos': [], 'por_anio': por_anio,
                                'anual': True, 'mas_corto': min(anios), 'probados': [str(ultimo)]}
                    anios = anios[:-1] + [ultimo]          # el último ya falló; se mide de nuevo solo si llegan todos
                    falla_ultimo = list(motivos)
                else:
                    falla_ultimo = None
                for anio in anios:
                    if falla_ultimo is not None and anio == anios[-1]:
                        por_anio[str(anio)] = {'cumple': False, 'motivos': falla_ultimo}
                        return {'definitiva': False, 'aguanta_anios': aguanta, 'motivos': falla_ultimo,
                                'anio_que_falla': anio, 'por_anio': por_anio, 'anual': True,
                                'mas_corto': min(horizonte['anios']), 'probados': sorted(por_anio, key=int)}
                    s.escalar(horizonte['factores'][str(anio)],
                              por_nombre_nuevas=(horizonte.get('nuevas') or {}).get(str(anio)))
                    medida = medida_para_criterio(app, alims, feeders, ligera=True, barras=barras)
                    bien, motivos = definitiva(medida, p, largo_plazo=False)
                    # 042:RF-137: las pérdidas de cada año, para el valor presente a 10 años.
                    por_anio[str(anio)] = {'cumple': bool(bien), 'motivos': list(motivos),
                                           'perdidas_kw': (medida or {}).get('perdidas_kw')}
                    if not bien:
                        return {'definitiva': False, 'aguanta_anios': aguanta, 'motivos': list(motivos),
                                'anio_que_falla': anio, 'por_anio': por_anio, 'anual': True,
                                'mas_corto': min(horizonte['anios']), 'probados': sorted(por_anio, key=int)}
                    aguanta = anio
            return {'definitiva': True, 'aguanta_anios': aguanta, 'motivos': [], 'por_anio': por_anio, 'anual': True,
                    'mas_corto': min(horizonte['anios']), 'probados': sorted(por_anio, key=int)}

        k_perdidas = float(plan.get('costo_por_kw_perdido') or 0.0)
        confirmadas: list[float] = []                                       # 042:RF-135: costo anual de cada una
        buscando_definitiva = False

        def confirmar(v, fila) -> None:
            confirmadas.append(float(v['costo_base']) + k_perdidas * float(fila.get('perdidas_kw') or 0.0))

        # 042:RF-167: lo que la variante necesita si cumple con la máxima (su alcance y la primera etapa de sorteos) se
        # mide con la misma creación. Pisco (2026-12-12): la sección de 61 km de CHI201 se creó tres veces (máxima,
        # alcance y sorteos), con su lectura, sus flujos y su restitución; los flujos de medida eran 2,6 s de 159.
        precalculo: dict[str, dict[str, Any]] = {}

        def medir_con_la_misma_creacion(v, con, en_valle) -> None:
            if not (con.get('converge') and v.get('costo_base') is not None
                    and (plan.get('alternativas') or plan.get('basta_una'))
                    and (en_valle or {}).get('valle') is not False and cumple(sin_max, con, barras, p)[0]):
                return
            extra: dict[str, Any] = {}
            if horizonte:
                extra['horizonte'] = alcance()
            if sorteos:
                # Solo la primera etapa: su referencia sin obra ya está medida. La segunda la mide en «Sin proyecto»
                # (042:RF-88), donde esta variante puede estar activa; esa sigue por ``por_etapas``.
                fraccion = sortear(0, en_primera)
                decidida = bool(certeza.get('parada')) if plan.get('parada_bayesiana') else False
                if fraccion is not None and (decidida or not hace_falta_seguir(fraccion, en_primera, len(sorteos), p)):
                    extra.update(fraccion=fraccion, sorteos_medidos=certeza.get('sorteos_usados') or en_primera,
                                 sorteos_fallidos=list(fallidos), certeza=dict(certeza))
            precalculo[v['nombre']] = extra

        def alcance_de(v):
            """042:RF-167: el alcance medido con su creación; si no, se crea para medirlo."""
            pre = precalculo.get(v['nombre']) or {}
            return (pre['horizonte'], None) if 'horizonte' in pre else con_variante(v, alcance)

        def etapas_de(v):
            """042:RF-167: los sorteos medidos con su creación; si no, por etapas, creándola."""
            pre = precalculo.get(v['nombre']) or {}
            if 'fraccion' not in pre:
                return por_etapas(v)
            fallidos[:] = pre['sorteos_fallidos']
            certeza.clear()
            certeza.update(pre['certeza'])
            return pre['fraccion'], None, pre['sorteos_medidos']

        def ya_basta(resto) -> bool:
            """042:RF-135: con las alternativas del perfil que cumplen (variantes, aunque sean del mismo tipo) se para en
            cuanto ninguna de las que quedan puede costar menos que la última de ellas: su costo sin pérdidas ya no
            baja de ahí. Si ninguna aguanta el periodo se sigue hasta la primera que aguanta, y ahí se para."""
            nonlocal buscando_definitiva
            if plan.get('solo_medir'):                                      # 082:RF-141: se mide todo lo pedido
                return False
            n = int(plan['alternativas'])
            if len(confirmadas) < n:
                return False
            if horizonte and not hay_definitiva:
                buscando_definitiva = True
                return False
            if buscando_definitiva:
                return True
            tope = sorted(confirmadas)[n - 1]
            return not any(float(x['costo_base']) < tope for x in resto if x.get('costo_base') is not None)

        medidas_sin_regulador: dict[str, tuple[str, dict]] = {}                       # 098:RF-34
        perdidas_seguidas = 0                                                         # 081:RF-104
        midio_las_barras = False                                                      # 081:RF-104
        con_tension_sin_obra = {b for b, x in ((con_actual or {}).get('u') or {}).items() if x is not None}
        # 098:RF-32: las ya medidas con la misma huella (la web las da): no se miden, pero cuentan para parar.
        conocidas = {str(x.get('nombre')): x for x in plan.get('ya_medidas') or [] if x.get('nombre')}
        for i_v, v in enumerate(variantes):
            if cancelado():
                informe['cancelado'] = True
                break
            if (primera_que_cumple is not None and not plan.get('solo_medir')                 # 082:RF-141
                    and len(filas) - primera_que_cumple >= p.variantes_tras_cumplir):
                informe['avisos'].append(f'Se paró tras {p.variantes_tras_cumplir} variantes más desde la primera que '
                                         f'cumple, con {cuenta(len(clases_que_cumplen), "alternativa", "alternativas")}.')
                break
            if v['nombre'] in conocidas:
                fila = {**conocidas[v['nombre']], 'reutilizada': True}
                filas.append((v, fila))
                print(f"  {v['nombre']}: ya medida con la misma red", flush=True)
                cumple_aqui = bool(fila.get('maxima')) and v.get('costo_base') is not None and fila.get('valle') is not False
                if plan.get('alternativas') and cumple_aqui:                            # 042:RF-55
                    primera_que_cumple = len(filas) if primera_que_cumple is None else primera_que_cumple
                    if horizonte and not fila.get('horizonte'):                     # 098:RF-37
                        fila['horizonte'], error = alcance_de(v)
                        fila['error'] = fila['error'] or error
                    hay_definitiva = hay_definitiva or bool((fila.get('horizonte') or {}).get('definitiva'))
                    clases_que_cumplen.add(frozenset(v.get('escalones') or ()))
                    confirmar(v, fila)
                    if ya_basta(variantes[i_v + 1:]):                               # 042:RF-135
                        break
                elif plan.get('basta_una') and cumple_aqui and (fila.get('fraccion') or 0) >= p.cumplimiento:   # 073:RF-18
                    if horizonte and not fila.get('horizonte'):                     # 042:RF-129
                        fila['horizonte'], error = alcance_de(v)
                        fila['error'] = fila['error'] or error
                    if horizonte and not (fila.get('horizonte') or {}).get('definitiva'):
                        continue                                                    # 042:RF-129: no aguanta el periodo
                    informe['basta_una'] = fila['nombre']
                    break
                continue
            fila = {'nombre': v['nombre'], 'maxima': False, 'motivos': [], 'fraccion': None,
                    'perdidas_kw': None, 'error': None, 'sin_sortear': None}
            def medir_todo(v=v):
                # 073:RF-30: con la obra ya creada, también en valle: crearla otra vez cuesta minutos.
                # 042:RF-120: el valle solo se mide en las variantes con bancos, que son las que pueden subir la tensión
                # con poca demanda; sección, terna, regulador o migración se dimensionan con la máxima demanda.
                # Usuario (2026-11-30, LL202): «solo debería ser del valle solo para bancos; lo de sección solo debe ser
                # en su máxima demanda».
                con = medida_para_criterio(app, alims, feeders, barras=barras)
                en_valle = medir_valle() if puntos_valle and con.get('converge') and con_bancos(v) else None
                medir_con_la_misma_creacion(v, con, en_valle)                       # 042:RF-167
                return con, en_valle

            medido, fila['error'] = con_variante(v, medir_todo)
            con_max, en_valle = medido if medido is not None else (None, None)
            if fila['error'] and fila['error'].startswith(NO_APLICADA):
                fila['no_aplicada'] = fila['error']                                     # 098:RF-28
            elif con_max is not None and (base := medidas_sin_regulador.get(_sin_regulador(v))) is not None \
                    and _sin_regulador(v) != _clave_obras(v['obras']) and sin_cambio(base[1], con_max):
                # 098:RF-34: el regulador no cambia nada: sin él la variante es otra que ya se midió.
                fila['no_aplicada'] = fila['error'] = (f'{NO_APLICADA}: el regulador no cambia ninguna tensión ni corriente '
                                                       f'respecto de «{base[0]}»')
                con_max, en_valle = None, None
            elif con_max is not None and sin_cambio(con_actual, con_max):
                # 098:RF-28: ni una tensión ni una corriente cambió: la variante no se aplicó donde se mide.
                fila['no_aplicada'] = fila['error'] = (f'{NO_APLICADA}: con ella no cambia ninguna tensión ni corriente '
                                                       f"de «{NOMBRES['con']}» respecto de sin obra")
                con_max, en_valle = None, None
            if con_max is not None:
                medidas_sin_regulador.setdefault(_clave_obras(v['obras']), (v['nombre'], con_max))
            fila.update(en_valle or {})
            mejora = ''
            if con_max is not None:
                fila['perdidas_kw'] = con_max['perdidas_kw']
                fila['maxima'], fila['motivos'] = cumple(sin_max, con_max, barras, p)
                # 063:RF-28: cuánto deja cada escalón, también cuando no basta: la tensión de cada
                # barra de carga nueva y la mínima de media (SM298: «primero debiste probar con
                # bancos, ver cuánto mejora»).
                u = con_max.get('u') or {}
                fila['u_cargas'] = {b: u.get(b) for b in barras}
                sin_tension = [b for b in barras if u.get(b) is None] if con_max.get('converge') else []
                if sin_tension and set(sin_tension) <= con_tension_sin_obra and (midio_las_barras or perdidas_seguidas < 2):
                    # 081:RF-104: sin obra esas barras tienen tensión: es esta variante la que las deja fuera del cálculo
                    # (Pisco, 2026-12-12: la sección de AL209 hasta SEC_1091_1189533(1) dejó 11 sin tensión y los bancos
                    # del mismo peldaño las medían; el trabajo entero falló dos veces, la segunda con «bancos + esa
                    # sección» justo después). Se descarta y la escalera sigue mientras otra variante las haya medido;
                    # si ninguna las mide en tres seguidas, ya no es la variante sino la red (RF-101).
                    perdidas_seguidas += 1
                    fila['no_aplicada'] = fila['error'] = (
                        f"{NO_APLICADA}: deja {cuenta(len(sin_tension), 'la barra', 'las barras')} de carga nueva "
                        f"{', '.join(sin_tension[:6])} fuera del cálculo de «{NOMBRES['con']}», que sin obra tienen tensión")
                    print(f"  {v['nombre']}: {fila['no_aplicada']}", flush=True)
                    filas.append((v, fila))
                    continue
                if sin_tension:
                    # 081:RF-101: una carga nueva sin tensión no es una obra que no cumple: la red dejó de tener sus cargas.
                    # Pisco (2026-12-11): AL209 midió así 32 variantes en dos horas; se para en la primera.
                    fila['error'] = informe['error'] = (
                        f"con «{v['nombre']}», {cuenta(len(sin_tension), 'la barra', 'las barras')} de carga nueva "
                        f"{', '.join(sin_tension[:6])} {'queda' if len(sin_tension) == 1 else 'quedan'} fuera del "
                        f"cálculo de «{NOMBRES['con']}»: la escalera se detiene sin dar la variante por no cumplir")
                    print(f"ERROR: {informe['error']}", flush=True)
                    filas.append((v, fila))
                    break
                perdidas_seguidas = 0
                midio_las_barras = True
                fila['u_min_mt'] = min(u.values()) if u else None
                fila['u_max_mt'] = max(u.values()) if u else None                    # 082:RF-112
                # 042:RF-118: los puntos más críticos, con su caída y cómo estaban sin la obra.
                fila['puntos_criticos'] = _puntos_criticos(u, (sin_max or {}).get('u'), u_min=p.tension_min_pu,
                                                           u_max=p.tension_max_pu)
                fila['bajo_limite'] = bajas(con_max)                                   # 086:RF-48
                cargas_max = [float(c) for c in (con_max.get('carga') or {}).values() if c is not None]
                fila['carga_max_pct'] = max(cargas_max) if cargas_max else None      # 087:RF-22
                partes = [f'{b} a {x:.3f} p.u.' for b, x in fila['u_cargas'].items() if x is not None]
                if fila['u_min_mt'] is not None:
                    partes.append(f"mínima de media {fila['u_min_mt']:.3f} p.u.")
                mejora = f" ({'; '.join(partes)})" if partes else ''
            print(f"  {v['nombre']}: " + (fila['no_aplicada'] if fila.get('no_aplicada') else
                                          f"máxima {'cumple' if fila['maxima'] else 'no cumple'}{mejora}"), flush=True)
            filas.append((v, fila))
            # 042:RF-2: para saber si las cargas caben basta una variante con costo que cumpla;
            # la más barata solo hace falta al aplicar. Se sortea en cuanto cumple la máxima y,
            # si también cumple en los sorteos, no se prueba ninguna más (NA293 + NA295,
            # 2026-11-01: cada prueba recorría las 20 y las 40 variantes, unos 60 min).
            if (plan.get('alternativas') and fila['maxima'] and v.get('costo_base') is not None
                    and fila.get('valle') is not False):                                # 042:RF-55
                clase = frozenset(v.get('escalones') or ())
                primera_que_cumple = len(filas) if primera_que_cumple is None else primera_que_cumple
                # 098:RF-37: el alcance de cada una que cumple, no solo de la primera de su clase: la de largo plazo es
                # la más barata que aguanta el horizonte, y sin medirlas no se sabe cuál es.
                if horizonte:                                                  # 042:RF-92
                    fila['horizonte'], error = alcance_de(v)
                    fila['error'] = fila['error'] or error
                    hay_definitiva = hay_definitiva or bool((fila['horizonte'] or {}).get('definitiva'))
                    print(f"  {v['nombre']}: alcance {fila['horizonte']}", flush=True)
                clases_que_cumplen.add(clase)
                confirmar(v, fila)
                if ya_basta(variantes[i_v + 1:]):                                   # 042:RF-135
                    informe['parada'] = (f"{len(confirmadas)} alternativas que cumplen y ninguna de las "
                                         f"{len(variantes) - i_v - 1} que quedan puede costar menos")
                    break
            elif (plan.get('basta_una') and fila['maxima'] and v.get('costo_base') is not None
                    and fila.get('valle') is not False):                                # 073:RF-18
                if sorteos:
                    fila['fraccion'], error, fila['sorteos_medidos'] = etapas_de(v)         # 042:RF-88
                    fila['error'] = fila['error'] or error
                    fila['sorteos_fallidos'] = list(fallidos)
                    fila['certeza'] = dict(certeza)
                else:
                    fila['fraccion'] = 1.0
                print(f"  {v['nombre']}: sorteos {100 * (fila['fraccion'] or 0):.0f} %", flush=True)
                if (fila['fraccion'] or 0) >= p.cumplimiento:
                    if horizonte:
                        # 042:RF-129: la que cumple hoy y no aguanta el periodo no detiene la escalera: LL202 (2026-11-30)
                        # aplicó un regulador que no aguantaba ningún año sin medir los calibres mayores ni la terna.
                        fila['horizonte'], error = alcance_de(v)
                        fila['error'] = fila['error'] or error
                        print(f"  {v['nombre']}: alcance {fila['horizonte']}", flush=True)
                        if not (fila['horizonte'] or {}).get('definitiva'):
                            continue
                    informe['basta_una'] = fila['nombre']
                    break
        if informe.get('basta_una') or (plan.get('basta_una') and not plan.get('alternativas')):
            informe['variantes'] = [f for _v, f in filas]
            return informe, 0
        # Fase 2 (RF-71): de la más barata a la más cara, hasta la primera que cumple en los sorteos.
        k = float(plan.get('costo_por_kw_perdido') or 0.0)

        def costo(v, fila):
            return float(v['costo_base']) + k * float(fila['perdidas_kw'] or 0.0)

        candidatas = sorted(((v, f) for v, f in filas if f['maxima'] and v.get('costo_base') is not None
                             and f.get('valle') is not False),
                            key=lambda vf: (grupo_economico(vf[0].get('escalones')), costo(*vf), vf[1]['nombre']))   # 042:RF-56
        for v, fila in filas:
            if fila['maxima'] and v.get('costo_base') is None:
                fila['sin_sortear'] = 'sin costo: no se puede elegir, no se sortea'
            elif fila['maxima'] and fila.get('valle') is False:                        # 073:RF-18
                fila['sin_sortear'] = 'no cumple en valle: los sorteos no lo compensan, no se sortea'
        ganadora = None
        # 042:RF-135: las alternativas se desarrollan completas, con sus sorteos; sin ``alternativas``, solo la primera.
        a_sortear = int(plan.get('alternativas') or 1)
        if plan.get('solo_medir'):
            # 082:RF-141: CA105 (Chincha, 2026-12-17): la que cumplía la máxima y se quedaba sin sortear no dejaba fila, y
            # cuatro de las seis tandas de tres variantes daban una sola.
            a_sortear = max(len(candidatas), 1)
        pasan = 0
        for v, fila in candidatas:
            if informe['cancelado'] or cancelado():
                informe['cancelado'] = True
                break
            if pasan >= a_sortear:
                fila['sin_sortear'] = (f"no se sortea: «{ganadora}» cuesta menos y ya cumple" if a_sortear == 1 else
                                       f'no se sortea: ya hay {a_sortear} alternativas que cumplen en los sorteos')
                continue
            if fila.get('reutilizada') and fila.get('fraccion') is not None:
                pass                                       # 098:RF-32: sus sorteos ya se hicieron con la misma red
            elif not sorteos:
                fila['fraccion'] = 1.0
            else:
                fila['fraccion'], error, fila['sorteos_medidos'] = etapas_de(v)             # 042:RF-88
                fila['error'] = fila['error'] or error
                fila['sorteos_fallidos'] = list(fallidos)                     # 063:RF-28
            print(f"  {v['nombre']}: sorteos {100 * (fila['fraccion'] or 0):.0f} %", flush=True)
            if (fila['fraccion'] or 0) >= p.cumplimiento:
                pasan += 1
                ganadora = ganadora or fila['nombre']
        informe['tiempos_medida'] = TIEMPOS                                     # 042:RF-89
        if horizonte and not hay_definitiva and clases_que_cumplen:
            informe['avisos'].append('Ninguna alternativa es definitiva a la vida útil dentro del tope de variantes.')
        informe['variantes'] = [f for _v, f in filas]
        print(f"  Tiempos de las medidas ligeras: {TIEMPOS['flujos']} flujos, {TIEMPOS['flujo_s']:.1f} s de flujo y "
              f"{TIEMPOS['lectura_s']:.1f} s de lectura.", flush=True)
    finally:
        avisar_no_devueltas(informe, devolver_apartadas(app, plan, casos, diario_apartadas, ajenas))   # 098:RF-36, 087:RF-77
        if inicial is not None and app.GetActiveStudyCase() is not inicial:
            inicial.Activate()
    return informe, (1 if informe.get('error') else 0)                             # 081:RF-101


def demanda_no_baja(horizonte: dict, anios: list) -> bool:
    """042:RF-135: los factores de cada alimentador no bajan de un año al siguiente y las cargas nuevas de un año siguen
    en los siguientes; entonces, si aguanta el último año, aguanta los anteriores."""
    factores = horizonte.get('factores') or {}
    nuevas = horizonte.get('nuevas') or {}
    for a, b in zip(anios, anios[1:]):
        fa, fb = factores.get(str(a)) or {}, factores.get(str(b)) or {}
        if any(float(fb.get(x, 0.0)) < float(v) for x, v in fa.items()):
            return False
        if not set(nuevas.get(str(a)) or ()) <= set(nuevas.get(str(b)) or ()):
            return False
    return True


def _media_de(barra):
    """La barra de media de una barra de baja: la de alta de su transformador; si ya es de media
    o no tiene transformador, ella misma."""
    if barra is None or float(getattr(barra, 'uknom', 0) or 0) >= 1.0:
        return barra
    for e in barra.GetConnectedElements():
        if e.GetClassName() == 'ElmTr2':
            alta = getattr(getattr(e, 'bushv', None), 'cterm', None)
            if alta is not None and alta is not barra:
                return alta
    return barra


def _barra_de_media(carga):
    """La barra de media de la SED de una carga."""
    return _media_de(getattr(getattr(carga, 'bus1', None), 'cterm', None))


def datos_set_nueva(app, plan: dict) -> tuple[dict, int]:
    """La red de cada alimentador en «Con proyecto <año>» para la SET nueva (042:RF-6, RF-7, RF-9).

    Cabecera y tensión, barras con su GPS, tramos con su largo y si están cerrados, y cada carga
    con su barra de media y lo que consume (lo escrito por su factor de escala, 015:RF-44). Con
    las cargas nuevas activas: sus barras son las que pasan a la SET nueva. No cambia nada.
    """
    from ajuste_cabecera_pf import potencia_efectiva

    informe: dict[str, Any] = {'project': plan.get('project'), 'modo': 'datos_set_nueva',
                               'alimentadores': {}, 'avisos': []}
    proyecto = activar_proyecto(app, plan['project'], plan.get('folder'))
    if proyecto is None:
        return {**informe, 'error': f"no existe el proyecto {plan['project']!r} en DIgSILENT"}, 2
    anio = anio_del_plan(plan)
    casos = casos_del_plan(app, plan)
    if con_o_copia(app, casos, anio, informe.setdefault('avisos', [])) is None:                   # 098:RF-53
        return {**informe, 'error': f"falta «{nombre_caso('con', anio)}»"}, 2
    feeders = list(plan.get('feeders') or [])
    alims = Alimentadores(app, proyecto, feeders)
    inicial = app.GetActiveStudyCase()
    try:
        casos['con'].Activate()
        # 042:RF-15: las barras de la red sin las cargas nuevas, que es como la obra lee y graba;
        # la rama que pasa a la SET nueva se abre en una de ellas.
        existentes: dict[str, list[str]] = {}
        apartadas = _apartar_cargas_nuevas(app)
        try:
            flujo_de_carga(app)
            for f in feeders:
                elm = alims.elm.get(f)
                if elm is not None:
                    existentes[f] = sorted({b.loc_name for b in elm.GetObjs('ElmTerm')})
        finally:
            for v in apartadas:
                v.Activate()
        flujo_de_carga(app)              # el ElmFeeder da sus objetos según la última topología
        for f in feeders:
            elm = alims.elm.get(f)
            cabecera = cabecera_de(elm) if elm is not None else None
            if cabecera is None:
                informe['avisos'].append(f'{f}: no está en el proyecto o no dice su cabecera.')
                continue
            red = leer_red(elm, cabecera)
            cargas = []
            for c in elm.GetObjs('ElmLod'):
                barra = _barra_de_media(c)
                if barra is None or int(getattr(c, 'outserv', 0) or 0):
                    continue
                p, q = potencia_efectiva(c)
                cargas.append({'nombre': c.loc_name, 'barra': barra.loc_name, 'kw': p, 'kvar': q})
            # 042: las cargas que pasan a la SET nueva son justo las que la escalera apartó, así
            # que en «Con proyecto» no están activas y no se encuentran por su nombre: se llega a
            # su barra de media desde la barra que dio la escalera (NA293 + NA295, 2026-10-31:
            # 29 de 32 quedaban fuera de la SET nueva con «no está activa»).
            terminales = {b.loc_name: b for b in app.GetCalcRelevantObjects('*.ElmTerm')}
            # 042:RF-119: la barra donde entra hoy la línea de enlace de cada carga nueva (también si el operador
            # la cambió a mano); sin línea de enlace, la del registro.
            reales = conexiones_reales(app, (plan.get('cargas_sed') or {}).get(f) or {})
            media = {}
            for nombre in (plan.get('barras') or {}).get(f, []):
                m = _media_de(terminales.get(reales.get(nombre, nombre)))
                if m is not None:
                    media[nombre] = m.loc_name
            if reales:
                informe['avisos'].append(f"{f}: cargas nuevas medidas donde entran hoy en DIgSILENT: "
                                         + ', '.join(f'{b} → {r}' for b, r in reales.items()) + '.')
            informe['alimentadores'][f] = {
                'media': media, 'existentes': existentes.get(f),
                'cabecera': cabecera.loc_name, 'kv': float(getattr(cabecera, 'uknom', 0) or 0),
                'barras': [{'nombre': b.nombre, 'kv': b.kv, 'gps': list(b.gps) if b.gps else None}
                           for b in red.barras.values()],
                'tramos': [{'nombre': t.nombre, 'desde': t.desde, 'hasta': t.hasta, 'largo_m': t.largo_m,
                            'cerrado': t.cerrado,
                            # 084:RF-1: el trazado real, no la recta entre barras.
                            **({'puntos': [list(q) for q in t.trazado]} if t.trazado else {})}
                           for t in red.tramos],
                'cargas': cargas}
    finally:
        if inicial is not None:
            inicial.Activate()
    return informe, 0


def _gps_por_la_red(barra, con_gps: dict, max_barras: int = 500) -> tuple[Any, str | None]:
    """098:RF-20: las coordenadas de la barra con GPS más cercana a ``barra`` por la red, en número de ramas, y su
    nombre; ``(None, None)`` si no hay ninguna a ``max_barras`` barras. Solo lee."""
    if barra is None:
        return None, None
    vistas, frente = {barra.loc_name}, [barra]
    while frente and len(vistas) <= max_barras:
        siguiente = []
        for t in frente:
            for e in t.GetConnectedElements() or []:
                for c in ('bus1', 'bus2', 'bushv', 'buslv'):
                    o = getattr(getattr(e, c, None), 'cterm', None)
                    if o is None or o.loc_name in vistas:
                        continue
                    vistas.add(o.loc_name)
                    g = con_gps.get(o.loc_name) or gps_de(o)
                    if g:
                        return g, o.loc_name
                    siguiente.append(o)
        frente = siguiente
    return None, None


def datos_vecinos(app, plan: dict) -> tuple[dict, int]:
    """087:RF-32, RF-33: los alimentadores vecinos de cada nodo, con su margen en «Con proyecto <año>».

    De cada otro ``ElmFeeder`` del proyecto: su barra de media más cercana al nodo, la distancia en recta, su tensión,
    su tensión mínima y su carga máxima con el flujo de ahora. Solo los que quedan a menos de ``radio_km`` (15 si el
    plan no lo da): uno más lejos no es una transferencia sino un alimentador nuevo. No cambia nada.
    """
    informe: dict[str, Any] = {'project': plan.get('project'), 'modo': 'datos_vecinos', 'vecinos': {}, 'avisos': []}
    proyecto = activar_proyecto(app, plan['project'], plan.get('folder'))
    if proyecto is None:
        return {**informe, 'error': f"no existe el proyecto {plan['project']!r} en DIgSILENT"}, 2
    anio = anio_del_plan(plan)
    casos = casos_del_plan(app, plan)
    if con_o_copia(app, casos, anio, informe.setdefault('avisos', [])) is None:                   # 098:RF-53
        return {**informe, 'error': f"falta «{nombre_caso('con', anio)}»"}, 2
    radio_m = float(plan.get('radio_km') or 15.0) * 1000.0
    inicial = app.GetActiveStudyCase()
    try:
        casos['con'].Activate()
        flujo = flujo_de_carga(app)
        if not flujo['converged'] and casos.get('sin') is not None:
            # 087:RF-97: sin flujo de «Con proyecto», el margen de los vecinos se lee en «Sin proyecto», y DIgSILENT mide
            # después cada traslado con los dos alimentadores (098:RF-25). Ica (2026-12-12): con «Con proyecto» sin
            # converger por la carga de IN112 todos los vecinos salían sin margen, y ni IN112 ni IN111 (a TA225, que pidió
            # el usuario) tuvieron un solo traslado ni transferencia con enlace nuevo que medir.
            casos['sin'].Activate()
            flujo = flujo_de_carga(app)
            informe['avisos'].append('El flujo de «Con proyecto» no converge: el margen de los vecinos es el de «Sin '
                                     'proyecto»; cada traslado se mide después con los dos alimentadores.')
        if not flujo['converged']:
            informe['avisos'].append('El flujo de «Con proyecto» no converge: sin margen de los vecinos.')
        todos = {f.loc_name: f for f in app.GetCalcRelevantObjects('*.ElmFeeder')}
        # Una pasada por alimentador, no una por nodo: sus barras de media con GPS, tensión y resultado.
        resumen: dict[str, dict[str, Any]] = {}
        for nombre, elm in todos.items():
            barras = [b for b in elm.GetObjs('ElmTerm') if float(getattr(b, 'uknom', 0) or 0) > 1.0]
            u = [x for b in barras if flujo['converged'] and b.HasResults(0) and (x := u_minima_de_fases(b)) is not None]
            carga = [ln.GetAttribute('c:loading') for ln in elm.GetObjs('ElmLne') if flujo['converged'] and ln.HasResults(0)]
            cabecera = cabecera_de(elm)
            resumen[nombre] = {'gps': [(b.loc_name, g) for b in barras for g in [gps_de(b)] if g],
                               'kv': float(getattr(cabecera, 'uknom', 0) or 0) if cabecera is not None else None,
                               'u_min': min(u) if u else None, 'carga_max_pct': max(carga) if carga else None}
        for f, nodos in (plan.get('nodos') or {}).items():
            propio = dict((resumen.get(f) or {}).get('gps', []))
            barras_f = {b.loc_name: b for b in todos[f].GetObjs('ElmTerm')} if f in todos else {}
            for nodo in nodos:
                punto = propio.get(nodo)
                if punto is None:
                    # 098:RF-20: sin GPS propio, el de la barra con GPS más cercana por la red. CA191 + CHN192
                    # (2026-11-07): 12333, 11969 y la barra nueva de CH_10 no tenían coordenadas, la búsqueda de vecinos
                    # salía vacía y la escalera daba la transferencia por imposible sin haberla probado.
                    punto, desde = _gps_por_la_red(barras_f.get(nodo), propio)
                    if punto is None:
                        informe['avisos'].append(f'{f}: la barra {nodo} no tiene coordenadas ni las tiene ninguna barra '
                                                 'cercana por la red: sin vecinos para ella.')
                        continue
                    informe['avisos'].append(f'{f}: la barra {nodo} no tiene coordenadas: se toman las de {desde}, la '
                                             'más cercana por la red.')
                filas = []
                for nombre, r in resumen.items():
                    if nombre == f or not r['gps']:
                        continue
                    barra, g = min(r['gps'], key=lambda par: distancia_m(tuple(punto), tuple(par[1])))
                    d = distancia_m(tuple(punto), tuple(g))
                    if d <= radio_m:
                        filas.append({'alimentador': nombre, 'barra': barra, 'distancia_m': round(d, 1), 'kv': r['kv'],
                                      'u_min': r['u_min'], 'carga_max_pct': r['carga_max_pct']})
                informe['vecinos'].setdefault(f, {})[nodo] = sorted(filas, key=lambda x: x['distancia_m'])
    finally:
        if inicial is not None:
            inicial.Activate()
    return informe, 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description='Obras de mejora de la spec 011 en DIgSILENT')
    p.add_argument('--plan', required=True, help='Plan JSON preparado por la web')
    p.add_argument('--output-json', required=True, help='Dónde dejar el informe')
    p.add_argument('--bibliotecas', action='store_true',
                   help='Solo leer alimentadores y tipos de las bibliotecas para el formulario')
    p.add_argument('--simular', action='store_true',
                   help='Decir lo que haría cada obra sin escribir en el proyecto')
    p.add_argument('--cancel-file', help='Si este fichero aparece, para entre obras')
    p.add_argument('--tipos-regulador', action='store_true',
                   help='Crear los reguladores del catálogo en el proyecto biblioteca (025:RF-59)')
    p.add_argument('--evaluar', action='store_true',
                   help='Medir las variantes de la escalera con la máxima y los sorteos, sin dejarlas (025:RF-50)')
    p.add_argument('--retirar-obras', action='store_true',
                   help='borra las variaciones de obra de los alimentadores del plan (042:RF-60)')
    p.add_argument('--reponer-cargas', action='store_true',
                   help='Activa en «Con proyecto» las cargas nuevas del plan que estén desactivadas (042:RF-32)')
    p.add_argument('--verificar-manuales', action='store_true',
                   help='Qué alimentadores tienen cambios a mano en «Con proyecto» y si cumplen la norma, sin obras nuevas')
    p.add_argument('--anio-problemas', action='store_true',
                   help='En qué año el alimentador, con la obra de corto plazo, vuelve a salir de límites (098:RF-39)')
    p.add_argument('--escalera-datos', action='store_true',
                   help='Troncal, corrientes y tramo de cada carga nueva para la escalera (025:RF-49)')
    p.add_argument('--oraculo-datos', action='store_true',
                   help='Grafo de «Con proyecto» y nodo de cada carga nueva para el oráculo (052:RF-1)')
    p.add_argument('--set-nueva-datos', action='store_true',
                   help='Red y cargas de cada alimentador en «Con proyecto» para la SET nueva (042:RF-6)')
    p.add_argument('--vecinos', action='store_true',
                   help='Alimentadores vecinos de cada nodo y su margen, para transferir o trasladar (087:RF-32)')
    args = p.parse_args(argv)
    plan = json.loads(Path(args.plan).read_text(encoding='utf-8'))
    # Crear tipos de catálogo no toca ninguna red convertida: no lleva contexto de acción.
    blocked = None if args.tipos_regulador else native_action_block_report(plan, ('obras', 'obras_bibliotecas'))
    if blocked:
        if plan.get('procedencia_capex'):
            blocked['procedencia_capex'] = plan['procedencia_capex']
        Path(args.output_json).write_text(
            json.dumps(blocked, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
        print(blocked['error'])
        return 2
    # 019:RF-1 a RF-6: turno del motor de la máquina, reintento con el motor ocupado y
    # primera línea al responder, comunes a todos los guiones.
    from convertersmartgrid.adaptadores.pf_arnes import PFNoDisponible, conectar

    try:
        app = conectar('obras_pf.py')
    except PFNoDisponible as exc:
        print(f'ERROR: {exc}')
        return 3

    def cancelado() -> bool:
        return bool(args.cancel_file) and Path(args.cancel_file).exists()

    try:
        if args.tipos_regulador:
            informe, codigo = crear_tipos_regulador(app, plan)
        elif args.evaluar:
            informe, codigo = evaluar(app, plan, cancelado=cancelado)
        elif args.reponer_cargas:
            informe, codigo = reponer_cargas(app, plan)
        elif args.verificar_manuales:
            informe, codigo = verificar_manuales(app, plan)                          # 118:RF-74
        elif args.retirar_obras:
            informe, codigo = retirar_obras(app, plan)
        elif args.anio_problemas:
            informe, codigo = anio_de_problemas(app, plan)                           # 098:RF-39
        elif args.escalera_datos:
            informe, codigo = datos_escalera(app, plan)
        elif args.oraculo_datos:
            informe, codigo = datos_oraculo(app, plan)
        elif args.set_nueva_datos:
            informe, codigo = datos_set_nueva(app, plan)
        elif args.vecinos:
            informe, codigo = datos_vecinos(app, plan)
        elif args.bibliotecas:
            informe, codigo = bibliotecas(app, plan)
        elif plan.get('sustituir') and not args.simular:
            informe, codigo = sustituir(app, plan, cancelado=cancelado)              # 098:RF-36, 086:RF-184
        else:
            informe, codigo = aplicar(app, plan, simular=args.simular, cancelado=cancelado)
    except Exception as exc:  # noqa: BLE001 - el informe dice el error en vez de perderse
        traceback.print_exc()
        informe, codigo = error_inesperado(plan, args.simular, exc), 1
    if plan.get('procedencia_capex'):
        informe['procedencia_capex'] = plan['procedencia_capex']
    Path(args.output_json).write_text(
        json.dumps(informe, indent=2, ensure_ascii=False, default=str) + '\n', encoding='utf-8')
    print(f'Informe: {args.output_json}')
    return codigo


if __name__ == '__main__':
    raise SystemExit(main())


"""Carpeta de DIgSILENT donde quedan los proyectos importados desde DGS (spec 005).

Cada DGS importado creaba un proyecto suelto en la raíz del usuario, junto a los hechos a
mano, y «Leer proyectos» tenía que abrirlos todos: en la prueba del 2026-10-09 seguía a
los seis minutos con 3,7 GB de memoria. Los proyectos del conversor van ahora a una
carpeta propia, y la lectura solo mira esa carpeta.

El nombre de la carpeta es una convención de cada empresa (constitución P13): sale de
``config/perfil_empresa.json``, local y fuera de git, como ``demanda_medida_alias.json``.
Sin perfil, la carpeta se llama :data:`NOMBRE_POR_DEFECTO`.

Este módulo no importa ``powerfactory``: la web valida el nombre antes de abrir
DIgSILENT (RF-4), y los guiones de ``tools/`` lo usan con el Python de la API.
"""
from __future__ import annotations

import json
import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..dominio.util import NOMBRES_ANTERIORES_PF

NOMBRE_POR_DEFECTO = 'ConverterSmartGrid'
#: Clave del perfil de empresa. Cuando exista el perfil de la spec 002 (RF-31), la
#: clave pasa a él con el mismo nombre.
CLAVE_PERFIL = 'carpeta_proyectos_pf'
#: DIgSILENT corta ``loc_name`` a 40 caracteres; un nombre más largo dejaría la carpeta
#: con otro nombre y la siguiente lectura no la encontraría.
LARGO_MAXIMO = 40
#: Los que Windows no admite en un nombre de fichero, más el punto, que DIgSILENT usa
#: para separar el nombre de la clase («SI293.IntPrj»). Por comprobar en PF 2024 (T12).
NO_ADMITIDOS = frozenset('\\/:*?"<>|.')


class CarpetaError(ValueError):
    """El nombre de la carpeta o el perfil de empresa no son válidos."""


def ruta_perfil() -> Path:
    from ..dominio.perfil_empresa import ruta_perfil_activo

    return ruta_perfil_activo()


def validar_nombre(nombre: object) -> str:
    """El nombre limpio de espacios en los extremos, o :class:`CarpetaError` que lo nombra."""
    if not isinstance(nombre, str):
        raise CarpetaError(f'El nombre de la carpeta de DIgSILENT debe ser un texto, no {nombre!r}.')
    limpio = nombre.strip()
    if not limpio:
        raise CarpetaError(f'El nombre de la carpeta de DIgSILENT está vacío: {nombre!r}.')
    if len(limpio) > LARGO_MAXIMO:
        raise CarpetaError(
            f'El nombre de la carpeta de DIgSILENT supera {LARGO_MAXIMO} caracteres: {nombre!r}.')
    malos = sorted({c for c in limpio if c in NO_ADMITIDOS or not c.isprintable()})
    if malos:
        raise CarpetaError(
            f'El nombre de la carpeta de DIgSILENT lleva caracteres no admitidos '
            f'({" ".join(repr(c) for c in malos)}): {nombre!r}.')
    return limpio


def nombre_de_perfil(ruta: Path | None = None) -> str:
    """Nombre de la carpeta según el perfil de empresa, o el de por defecto si no lo da."""
    ruta = ruta_perfil() if ruta is None else Path(ruta)
    if not ruta.is_file():
        return NOMBRE_POR_DEFECTO
    try:
        datos = json.loads(ruta.read_text(encoding='utf-8'))
    except (OSError, ValueError) as exc:
        raise CarpetaError(f'No se pudo leer el perfil de empresa {ruta.name}: {exc}') from exc
    if not isinstance(datos, dict):
        raise CarpetaError(f'El perfil de empresa {ruta.name} debe ser un objeto JSON.')
    nombre = datos.get(CLAVE_PERFIL)
    if nombre is None:
        return NOMBRE_POR_DEFECTO
    try:
        return validar_nombre(nombre)
    except CarpetaError as exc:
        raise CarpetaError(f'{exc} (perfil {ruta.name}, clave {CLAVE_PERFIL!r})') from exc


@dataclass(frozen=True)
class DecisionCarpeta:
    """En qué carpeta de DIgSILENT va una fuente, y por qué (081:RF-50 a RF-55)."""

    carpeta: str
    empresa: str | None              # la que manda: la de la fuente o la que dijo el operador
    origen: str                      # 'fuente', 'operador', 'perfil' (supuesto) o 'sin_empresa'
    supuesto: bool = False
    aviso: str | None = None


def carpeta_de_empresa(empresa: str) -> str:
    """El nombre de carpeta de una empresa, siempre válido (081:RF-52): un nombre raro no impide importar."""
    limpio = ''.join('_' if c in NO_ADMITIDOS or not c.isprintable() else c for c in str(empresa)).strip()
    return validar_nombre(limpio[:LARGO_MAXIMO].strip() or NOMBRE_POR_DEFECTO)


def decidir_carpeta(empresa_fuente: object, empresa_operador: object, propias: Iterable[object],
                    carpeta_perfil: Callable[[], str], *, hay_perfil: bool) -> DecisionCarpeta:
    """La única regla de la carpeta de una fuente (081:RF-50 a RF-55), para cualquier fuente y empresa.

    La empresa es la que dice la fuente o, si no lo dice (un TXT o una .mdb), la que indicó el operador. La
    suya, la del perfil; otra, la de su nombre. Sin saberla no se bloquea: la del perfil como supuesto y, sin
    perfil, una neutra; y se dice. Antes una fuente sin empresa o un perfil sin código acababan en la carpeta del
    perfil, mezclados con los proyectos de esa empresa.

    ``carpeta_perfil`` se llama solo si hace falta: un perfil roto no afecta a una fuente de otra empresa.
    """
    fuente, operador = str(empresa_fuente or '').strip(), str(empresa_operador or '').strip()
    empresa, origen = (fuente, 'fuente') if fuente else (operador, 'operador')
    if empresa:
        if empresa.casefold() in {str(x).strip().casefold() for x in propias if x}:
            try:
                return DecisionCarpeta(carpeta_perfil(), empresa, origen)
            except CarpetaError:                                               # 081:RF-61: con la empresa basta
                pass
        carpeta = carpeta_de_empresa(empresa)
        return DecisionCarpeta(carpeta, empresa, origen,
                               aviso=f'La fuente es de la empresa {empresa}: se importa en su carpeta «{carpeta}» de DIgSILENT.')
    try:
        carpeta = carpeta_perfil()             # sin perfil, ``nombre_de_perfil`` da la neutra
    except CarpetaError as exc:                                                # 081:RF-61, cambia 005:RF-4 en la web
        return DecisionCarpeta(NOMBRE_POR_DEFECTO, None, 'sin_empresa', supuesto=True,
                               aviso=f'{exc} Se importa en la carpeta neutra «{NOMBRE_POR_DEFECTO}»: corrija el perfil.')
    if hay_perfil:
        return DecisionCarpeta(carpeta, None, 'perfil', supuesto=True,
                               aviso=f'La fuente no dice su empresa: se supone la del perfil, carpeta «{carpeta}». '
                                     'Si es de otra empresa, indíquela en el espacio antes de importar.')
    return DecisionCarpeta(carpeta, None, 'sin_empresa', supuesto=True,
                           aviso=f'Ni la fuente ni un perfil dicen la empresa: se importa en la carpeta neutra «{carpeta}». '
                                 'Indique la empresa en el espacio para que vaya a la suya.')


# --------------------------------------------------------------------------- árbol
# Las funciones siguientes reciben objetos de la API de PowerFactory (o el doble de
# tests/fake_pf.py) y solo usan GetContents, GetClassName, CreateObject y loc_name.

#: Separador de la ruta de un proyecto dentro de la carpeta. «/» no es un carácter
#: admitido en un nombre de DIgSILENT, así que no se confunde con uno.
SEPARADOR = '/'


def _hijos(objeto, clase: str) -> list:
    return [h for h in (objeto.GetContents() or []) if h.GetClassName() == clase]


def buscar_carpeta(usuario, nombre: str):
    """La ``IntFolder`` de la raíz del usuario con ese nombre, o None.

    Solo la raíz y solo carpetas: un proyecto que se llame igual, o una subcarpeta con
    ese nombre en otro sitio, no es la carpeta de importación.
    """
    for carpeta in _hijos(usuario, 'IntFolder'):
        if carpeta.loc_name == nombre:
            return carpeta
    return None


def asegurar_carpeta(usuario, nombre: str):
    """La carpeta de importación, creada en la raíz del usuario si aún no existe (RF-5)."""
    carpeta = buscar_carpeta(usuario, nombre)
    if carpeta is None:
        carpeta = usuario.CreateObject('IntFolder', nombre)
    if carpeta is None:
        raise CarpetaError(
            f'DIgSILENT no dejó crear la carpeta {nombre!r} en la raíz del usuario.')
    return carpeta


def nombre_libre(carpeta, nombre: str) -> str:
    """``nombre`` o el primero libre de ``nombre_2``, ``nombre_3``… en la carpeta (RF-7).

    Se compara sin distinguir mayúsculas, porque DIgSILENT tampoco las distingue al
    buscar un objeto por nombre. Solo cuentan los proyectos de la propia carpeta: los
    de la raíz, importados antes de la spec 005, se quedan donde están (RF-20).
    """
    ocupados = {p.loc_name.lower() for p in _hijos(carpeta, 'IntPrj')}
    # 107:RF-240: libre o no, el nombre cabe en los 40 caracteres de DIgSILENT. El 22-12 la copia de trabajo de
    # «BD PI 25-29 SEIN-GRT - AD0_b941f1045a» con «_csg» tenía 41: DIgSILENT la guardó cortada y la lectura del PIT
    # buscó el nombre entero, no la encontró y dejó la copia en la carpeta.
    nombre = nombre[:LARGO_MAXIMO]
    if nombre.lower() not in ocupados:
        return nombre
    n = 2
    while True:
        sufijo = f'_{n}'
        candidato = nombre[:LARGO_MAXIMO - len(sufijo)] + sufijo
        if candidato.lower() not in ocupados:
            return candidato
        n += 1


#: El sello con que el conversor nombra cada importación (``20261103-013907_CSG_SISTEMA_PISCO``).
SELLO = re.compile(r'^(\d{8}-\d{6})_(.+)$')


def versiones_anteriores(nombres: Iterable[str], nuevo: str) -> list[str]:
    """005:RF-22: los nombres con el mismo resto tras el sello de ``nuevo`` y un sello anterior.

    Sin sello (hechos a mano, respaldos) no hay versión que comparar: no se devuelve ninguno.
    """
    m = SELLO.match(nuevo)
    if m is None:
        return []
    sello, resto = m.group(1), m.group(2).lower()
    out = []
    for n in nombres:
        o = SELLO.match(n)
        if o is not None and n != nuevo and o.group(2).lower() == resto and o.group(1) < sello:
            out.append(n)
    return sorted(out)


def nombre_de_importacion(sello: str, red: str, fuente: str | None = None) -> str:
    """``<sello>_CSG_<fuente>_<red>`` (056:RF-1, 058:RF-4); sin fuente, ``<sello>_CSG_<red>``.

    DIgSILENT corta ``loc_name`` a :data:`LARGO_MAXIMO`: un nombre más largo lleva la huella de ``red`` y su final.
    """
    import hashlib

    prefijo = f'{sello}_CSG_' + (f'{fuente}_' if fuente else '')
    candidato = f'{prefijo}{red}'
    if len(candidato) <= LARGO_MAXIMO:
        return candidato
    huella = hashlib.sha256(red.encode('utf-8')).hexdigest()[:8]
    return f'{prefijo}{huella}_{red[-8:]}'[:LARGO_MAXIMO]


#: Las siglas de fuente que lleva el nombre de un proyecto importado (056:RF-1); ``None``, los de antes de la 056.
SIGLAS_DE_FUENTE = ('TXT', 'MDB', 'VNR', None)
#: Un sello posterior a cualquier importación real: con él, toda versión del grupo con sello cuenta como anterior.
_SELLO_FUTURO = '99999999-999999'


def proyectos_que_borraria(rutas: Iterable[str], red: str, fuente: str | None) -> list[str]:
    """005:RF-24: los proyectos de la carpeta que la 005:RF-22 borraría al importar ``red`` de esa fuente.

    La misma regla de :func:`versiones_anteriores`, con el nombre que tendría la importación. Solo cuentan los de
    la propia carpeta: la 005:RF-22 no baja a las subcarpetas. Sin fuente conocida, cualquiera de las siglas, para
    no dejar fuera uno que sí se borraría. Copia de PA297 (2026-11-13): un espacio nuevo, sin vínculo, iba a
    importar ``PA297`` y a borrar ``20261112-113130_CSG_TXT_PA297``, el que el usuario ya había trabajado.
    """
    nombres = [r for r in rutas if SEPARADOR not in r]
    siglas = (fuente.upper(),) if fuente else SIGLAS_DE_FUENTE
    return sorted({n for sigla in siglas
                   for n in versiones_anteriores(nombres, nombre_de_importacion(_SELLO_FUTURO, red, sigla))})


#: Un nombre de proyecto importado dentro de un texto (el título de un trabajo de la web), con su sello delante.
_NOMBRE_CON_SELLO = re.compile(r'\b\d{8}-\d{6}_\S+')


def proyectos_nombrados(textos: Iterable[str | None]) -> set[str]:
    """100:RF-16: los proyectos importados que nombran estos textos, por su sello (``<sello>_<resto>``).

    Los trabajos de DIgSILENT de la web llevan su proyecto en el título («Ajustar … · <proyecto>»).
    """
    return {m.group(0).rstrip('.,;:)»') for t in textos if t for m in _NOMBRE_CON_SELLO.finditer(str(t))}


def proyecto_ausente(ruta: str, carpeta: str | None) -> str:
    """100:RF-17: por qué un guion no encuentra su proyecto, con el proyecto, la carpeta y la causa probable.

    El 25-11 una calibración en cola encontró su proyecto borrado por la importación de otra versión del mismo
    alimentador (005:RF-22) y el informe solo decía «'NoneType' object has no attribute 'GetContents'».
    """
    return (f'El proyecto {ruta!r} ya no está en DIgSILENT (ni en la carpeta {carpeta!r} ni en la raíz del usuario): '
            'lo pudo retirar la importación de otra versión del mismo alimentador, o se borró a mano. '
            'Conviértalo e impórtelo de nuevo antes de repetir esta orden.')


def eliminar_versiones_anteriores(app, carpeta, nuevo: str, conservar: Iterable[str] = ()) -> list[str]:
    """005:RF-22: borra de la carpeta las versiones obsoletas de ``nuevo``, salvo la activa y las de ``conservar``.

    Pisco (2026-11-03): cinco importaciones del mismo sistema quedaban en la carpeta y el operador no
    sabía cuál era la vigente. Devuelve un aviso por cada una, borrada o no.

    100:RF-16: ``conservar`` son los proyectos con trabajos de la web aún en cola o en curso. El 25-11 dos clientes
    importaban el mismo alimentador a la vez y cada importación borraba el proyecto que el otro tenía en cola para
    calibrar.
    """
    proyectos = {p.loc_name: p for p in _hijos(carpeta, 'IntPrj')}
    activo = app.GetActiveProject()
    ocupados = {c.lower() for c in conservar}
    avisos = []
    for nombre in versiones_anteriores(proyectos, nuevo):
        p = proyectos[nombre]
        if activo is not None and activo is p:
            avisos.append(f'{nombre} es una versión anterior de {nuevo}, pero está activo: no se borra.')
            continue
        if nombre.lower() in ocupados:
            avisos.append(f'{nombre} es una versión anterior de {nuevo}, pero tiene trabajos pendientes en la web: '
                          'no se borra.')
            continue
        try:
            ok = int(p.Delete() or 0) == 0
        except Exception as exc:  # noqa: BLE001 - se dice y la importación sigue valiendo
            ok, nombre = False, f'{nombre} ({exc})'
        avisos.append(f'Se eliminó la versión anterior {nombre}.' if ok else
                      f'No se pudo eliminar la versión anterior {nombre}.')
    return avisos


def proyectos_de(carpeta) -> list[tuple[str, object]]:
    """``[(ruta relativa, IntPrj)]`` de la carpeta y sus subcarpetas, por ruta.

    Solo baja por ``IntFolder``: de un proyecto lee el nombre y nada más, para no abrir
    su contenido (RF-13), que es lo que hacía tardar minutos la lectura.
    """
    hallados: list[tuple[str, object]] = []

    def bajar(actual, prefijo: list[str]) -> None:
        for hijo in actual.GetContents() or []:
            clase = hijo.GetClassName()
            if clase == 'IntPrj':
                hallados.append((SEPARADOR.join([*prefijo, hijo.loc_name]), hijo))
            elif clase == 'IntFolder':
                bajar(hijo, [*prefijo, hijo.loc_name])

    bajar(carpeta, [])
    return sorted(hallados, key=lambda par: par[0].lower())


def proyecto_por_ruta(carpeta, ruta: str):
    """El proyecto de esa ruta relativa a la carpeta, o None (RF-16)."""
    *subcarpetas, nombre = ruta.split(SEPARADOR)
    actual = carpeta
    for parte in subcarpetas:
        actual = next((c for c in _hijos(actual, 'IntFolder') if c.loc_name == parte), None)
        if actual is None:
            return None
    return next((p for p in _hijos(actual, 'IntPrj') if p.loc_name == nombre), None)


# --------------------------------------------------------------------------- alimentadores
def _datos_de_red(proyecto) -> list:
    """Carpetas «Network Data» (``iopt_typ='netdat'``) del proyecto, sin activarlo.

    ``app.GetProjectFolder('netdat')`` solo sirve para el proyecto activo, y leer no activa
    nada (RF-15): se buscan a mano, directamente en el proyecto o dentro de «Network
    Model», que es donde las deja la importación de un DGS.
    """
    carpetas = _hijos(proyecto, 'IntPrjfolder')
    hallados = [c for c in carpetas if getattr(c, 'iopt_typ', None) == 'netdat']
    for modelo in carpetas:
        if getattr(modelo, 'iopt_typ', None) == 'netmod':
            hallados += [c for c in _hijos(modelo, 'IntPrjfolder')
                         if getattr(c, 'iopt_typ', None) == 'netdat']
    return hallados


def _nombres(donde: list, patron: str) -> set[str]:
    return {o.loc_name for d in donde for o in (d.GetContents(patron, 1) or [])}


def alimentadores_de(proyecto) -> tuple[list[str], str | None]:
    """Alimentadores del proyecto y, si no se pudo buscar solo en la red, la nota de por qué.

    Se busca solo en los datos de red (RF-17): buscar ``ElmFeeder`` en todo el proyecto
    abría también casos de estudio, resultados y bibliotecas, y en la prueba del
    2026-10-09 eso tenía la lectura más de seis minutos. Un proyecto hecho a mano sin
    «Network Data» se busca entero, como antes (RF-18).

    El DGS crea un ``ElmFeeder`` por alimentador; un proyecto sin ninguno muestra sus
    ``ElmNet`` (spec 004), salvo la red de resumen.
    """
    donde, nota = _datos_de_red(proyecto), None
    if not donde:
        donde = [proyecto]
        nota = (f'{proyecto.loc_name}: sin carpeta de datos de red; se buscaron los '
                'alimentadores en todo el proyecto.')
    nombres = _nombres(donde, '*.ElmFeeder')
    if not nombres:
        nombres = {n for n in _nombres(donde, '*.ElmNet') if 'summary' not in n.lower()}
    return sorted(nombres), nota


# --------------------------------------------------------------------------- activar
def buscar_proyecto(app, ruta: str, carpeta: str):
    """El proyecto de ``ruta`` en la carpeta, sin activarlo; None si no existe.

    ``app.ActivateProject(nombre)`` solo busca en la raíz del usuario: tras importar en
    la carpeta, un estudio de ``run_one_study.py`` no encontraba el proyecto, o activaba
    uno antiguo de la raíz con el mismo nombre. Si la ruta no está en la carpeta, se
    busca un proyecto de la raíz con ese nombre exacto, para seguir usando los
    importados antes de la spec 005 (RF-20). Las obras (spec 011, RF-91) leen así los
    tipos de otro proyecto sin cambiar cuál está activo.
    """
    usuario = app.GetCurrentUser()
    destino = buscar_carpeta(usuario, carpeta)
    proyecto = proyecto_por_ruta(destino, ruta) if destino is not None else None
    if proyecto is None and SEPARADOR not in ruta:
        proyecto = next((p for p in _hijos(usuario, 'IntPrj') if p.loc_name == ruta), None)
    if proyecto is None and ruta in NOMBRES_ANTERIORES_PF:
        # El de antes del cambio de nombre, con sus tipos ya creados (058:RF-9).
        return buscar_proyecto(app, NOMBRES_ANTERIORES_PF[ruta], carpeta)
    return proyecto


def activar_proyecto(app, ruta: str, carpeta: str):
    """Activa por objeto el proyecto de ``ruta`` en la carpeta (``buscar_proyecto``)."""
    proyecto = buscar_proyecto(app, ruta, carpeta)
    if proyecto is None:
        return None
    # 019:RF-7: en el proceso que se queda abierto, el proyecto de la orden anterior sigue
    # activo; activarlo otra vez costaba minutos en CA191.
    activo = app.GetActiveProject() if hasattr(app, 'GetActiveProject') else None
    if activo is not None and activo.GetFullName() == proyecto.GetFullName():
        return proyecto
    proyecto.Activate()
    return proyecto


def carpeta_de_la_empresa(perfil: Mapping[str, Any], empresa: str | None) -> str:
    """118:RF-25: la carpeta de DIgSILENT de ``empresa`` con la regla única de las fuentes
    (``carpeta_pf.decidir_carpeta``, 081:RF-50 a RF-55): la suya, la del perfil (``carpeta_proyectos_pf``); otra
    empresa, la de su nombre; sin empresa, la del perfil como supuesto o la neutra. Lee el perfil que se le da, no el
    fichero: la web ya lo tiene cargado.

    Vive aquí y no en ``pit.obras_pfd``: ``pit.motores`` la necesita y desde allí cerraba un ciclo de importación
    (motores → obras_pfd → por_anio → alternativas → motores)."""
    datos = dict(perfil or {})

    def del_perfil() -> str:
        nombre = datos.get(CLAVE_PERFIL)
        return NOMBRE_POR_DEFECTO if nombre is None else validar_nombre(nombre)

    propias = (datos.get('codigo_empresa'), datos.get('nombre_empresa'), datos.get('empresa'))
    return decidir_carpeta(empresa, None, propias, del_perfil, hay_perfil=bool(datos)).carpeta

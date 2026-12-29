#!/usr/bin/env python
"""Demandas y cargas nuevas en un proyecto existente de DIgSILENT (spec 004).

Recibe el plan de ``convertersmartgrid.aplicacion.cargas_pf.armar_plan``: el proyecto, los alimentadores
elegidos en orden, las demandas por SED y las cargas nuevas. No necesita nada de la
conversión: qué carga coincide y dónde se conecta cada carga nueva se decide aquí,
mirando el proyecto (RF-1).

Sustituye a tres guiones que hacían lo mismo con distinta envoltura, y corrige lo que
encontró la revisión del 2026-10-08:

- Todo va a **una variación nueva** con nombre libre (RF-3, RF-4). Antes: un escenario
  por alimentador, que nunca pueden estar activos a la vez, o la red base sin vuelta
  atrás.
- Una SED sin coincidencia se **omite** y se informa; no es un error ni deshace nada
  (RF-7).
- La línea de enlace usa un **tipo que ya existe** en el proyecto, con su R y X (RF-12).
  Antes se creaba un ``TypLne`` con R y X a cero si el código no estaba.
- La carga nueva se escribe **como una demanda**: solo los datos de su modo y releída
  (RF-14). Antes se escribían P, Q, cos φ y S, y en modo P–cos φ DIgSILENT recalculaba P.
- Tensiones y frecuencia salen del proyecto (RF-13), no de 22,9 kV, 0,22 kV y 60 Hz.
- Se cancela **entre alimentadores** (RF-19): la web crea ``--cancel-file`` y el guion
  termina el alimentador en curso.

    python tools/cargas_pf.py --plan plan.json --output-json informe.json \\
        [--simular] [--cancel-file cancelar.flag]

Spec 011: si el proyecto ya tiene los casos «Caso base», «Sin proyecto» y «Con
proyecto», las demandas se escriben en «Sin proyecto» (RF-51) y las cargas nuevas en
«Con proyecto» (RF-52), con el escenario de cada caso apagado mientras se escribe
(RF-55); la variación de las demandas queda activa también en «Con proyecto» (RF-54) y,
al terminar, «Con proyecto» tiene activas todas las cargas nuevas (011:RF-8). El «Caso
base» no se toca (RF-53).

Códigos de salida: 0 hecho, 2 algún fallo al escribir o crear, 3 sin API.
"""

from __future__ import annotations

import argparse
import json
import math
from contextlib import contextmanager
import re
import sys
import traceback
from collections import Counter
from pathlib import Path

from convertersmartgrid.aplicacion.cargas_pf import FRACCION_LINEA_LARGA, distancia_es, verificar_ubicacion, zona_del_alimentador
from convertersmartgrid.aplicacion.cargas_pf import RADIO_DUPLICADA_M, es_incremento, partes_de_la_misma_fila
from convertersmartgrid.dominio.native_action import native_action_block_report
from convertersmartgrid.adaptadores.pf_arnes import borrar_en_su_proyecto
from convertersmartgrid.dominio.troncal import Barra, Red, Tramo, cortar_trazado, punto_en_troncal, red_de
from convertersmartgrid.dominio.troncal import troncal as troncal_de
if str(Path(__file__).resolve().parent) not in sys.path:  # ``_plural``, también cargado suelto (086:RF-110)
    sys.path.append(str(Path(__file__).resolve().parent))
from _plural import cuenta, plural  # noqa: E402

MAX_NOMBRE = 40               # loc_name de DIgSILENT
REFERENCIAS_DIBUJO = 12       # barras dibujadas cercanas con que se mide la escala
RADIO_TIERRA_M = 6_371_000.0
# Baja tensión hasta 1 kV (IEC 60038), en cualquier empresa: una carga nueva se engancha
# en media, nunca en la barra de BT de una SED existente (RF-48).
MAX_BT_KV = 1.0
# 016:RF-88: la SED nueva cuelga del nodo de media si su punto queda a 25 m o menos; a
# más, un cable desde el nodo hasta su punto, al lado de alta de la SED (usuario,
# 2026-10-16). Antes se tendía cable con cualquier distancia, de 1 m incluso.
CABLE_MINIMO_M = 25.0
# DIgSILENT guarda lo que crea la etapa en una sola carpeta y renombra lo que repite
# nombre: la SED «CH_9», su barra «CH_9(1)» y la carga «CH_9(2)» (PN197, 2026-10-16).
SUFIJO_PF = re.compile(r'\(\d+\)$')
# 014:RF-30: a esta distancia o menos de una carga nueva ya creada, la fila del libro es
# esa misma carga aunque traiga otro nombre (usuario, 2026-10-16: «por el nombre y el
# mismo punto de coordenadas»). El libro da el punto con 6 decimales, unos 0,1 m.
MISMO_PUNTO_M = 1.0
# 040:RF-12: con sufijo, DIgSILENT deja la base en 34 caracteres: «Cesar_Alberto_Monge_Marquez_
# SE50324» se guardó como «…_SE5032(2)» y «SU_Fundo_Luciana__propiedad_de_Agricola_» como
# «…_de_Agr(3)» (NA293, 2026-10-31). Una base de esta longitud o más pudo quedar recortada.
BASE_RECORTADA = 32
# 040:RF-3: a esta distancia o menos de la barra de baja de una SED existente, la fila del
# libro es una ampliación de ese cliente (usuario, 2026-10-31). En NA293 + NA295 «Cesar
# Alberto Monge Marquez SE50324» cayó a 3 m de SE50324, HONGWEN a 1 m de SE50323 y AGROPEX
# «250 A 1000KW» a 26 m de SE50150, y se crearon como SED nuevas junto a las que ya había.
AMPLIACION_M = 30.0
# Palabras del nombre de una fila: «SE50324» o «SE50290-7» son una; espacios y signos separan.
_SEPARADOR = re.compile(r'[^\w\-]+')


# =========================================================================== nombres
def nombre_pf(texto: str) -> str:
    """DIgSILENT admite 40 caracteres y no acepta . / \\ ni otros signos en loc_name."""
    return re.sub(r'[^A-Za-z0-9_\-]', '_', texto)[:MAX_NOMBRE]


def carpeta_de_alimentadores(app, red):
    """115:RF-4, 118:RF-60: los alimentadores van en la carpeta de alimentadores del proyecto
    (``GetDataFolder('ElmFeeder', 1)``, que la crea si falta; UserManual §14.6), no dentro de una red ni de una SET: allí
    ``GetObjs`` los da vacíos (los de la SET nueva de Nasca, 2026-12-16). Solo si DIgSILENT no la da, en la red."""
    try:
        return app.GetDataFolder('ElmFeeder', 1) or red
    except Exception:  # noqa: BLE001 - una versión sin la función (103)
        return red


def nombre_libre(folder, clase: str, base: str) -> str:
    """``base`` o, si ya existe, ``base_2``, ``base_3``… sin pasar de 40 caracteres (RF-4).

    Con la hora al minuto y el nombre recortado, dos ejecuciones daban el mismo nombre,
    y deshacer por nombre podía borrar el trabajo de la otra.
    """
    base = nombre_pf(base)
    usados = {o.loc_name for o in folder.GetContents(f'*.{clase}')}
    if base not in usados:
        return base
    n = 2
    while True:
        sufijo = f'_{n}'
        candidato = base[:MAX_NOMBRE - len(sufijo)] + sufijo
        if candidato not in usados:
            return candidato
        n += 1


# =========================================================================== geometría
def gps_de(obj) -> tuple[float, float] | None:
    try:
        lat, lon = float(obj.GPSlat), float(obj.GPSlon)
    except (AttributeError, TypeError, ValueError):
        return None
    if not (math.isfinite(lat) and math.isfinite(lon)) or (lat == 0 and lon == 0):
        return None      # DIgSILENT deja 0,0 cuando no hay posición
    return lat, lon


# =========================================================================== red (spec 016)
def cabecera_de(elm):
    """La barra de la cabecera: la del cubículo con que se define el ``ElmFeeder``."""
    cubiculo = getattr(elm, 'obj_id', None)
    return getattr(cubiculo, 'cterm', None) if cubiculo is not None else None


def clave_pf(obj) -> str:
    """Identidad estable de un objeto de DIgSILENT: su nombre completo.

    La API de PF 2024 devuelve un envoltorio de Python nuevo en cada acceso, así que ni
    ``id()`` ni ``is`` reconocen el mismo objeto: con ``id()``, los dos extremos de cada
    línea de IN191 quedaron separados y la red salió sin tramos (copia de IN191_TA295,
    2026-10-15). El doble de las pruebas reutiliza el objeto y no lo notaba.
    """
    return obj.GetFullName()


def es_cable(linea) -> bool:
    """El tipo dice si es cable (``cohl_`` = 0, como lo escribe el DGS); sin él, ``inAir``."""
    cohl = getattr(getattr(linea, 'typ_id', None), 'cohl_', None)
    if cohl is not None:
        return int(cohl) == 0
    en_aire = getattr(linea, 'inAir', None)
    return en_aire is not None and int(en_aire) == 0


def trazado_de(linea) -> tuple[tuple[float, float], ...]:
    """``GPScoords`` de la línea, (latitud, longitud) por fila; vacío si no tiene dos puntos."""
    try:
        filas = linea.GetAttribute('GPScoords') or []
    except Exception:  # noqa: BLE001 - un elemento sin el atributo no tiene trazado
        filas = []
    puntos = tuple((float(f[0]), float(f[1])) for f in filas
                   if len(f) >= 2 and not (float(f[0]) == 0 and float(f[1]) == 0))
    return puntos if len(puntos) >= 2 else ()


def _cerrado(objeto, cubiculos) -> bool:
    """En servicio y sin un interruptor abierto en sus cubículos (016:RF-4)."""
    if int(getattr(objeto, 'outserv', 0) or 0):
        return False
    if objeto.GetClassName() == 'ElmCoup' and int(getattr(objeto, 'on_off', 1) or 0) == 0:
        return False
    return all(int(getattr(sw, 'on_off', 1) or 0) != 0
               for cub in cubiculos for sw in (cub.GetContents('*.StaSwitch') or []))


#: 016:RF-2, RF-90: lo que une dos barras de media del alimentador; solo las líneas tienen largo y trazado.
TRAMOS_DE_LA_RED = ('ElmLne', 'ElmCoup', 'ElmVoltreg', 'ElmZpu', 'ElmSind')


def leer_red(elm, cabecera=None) -> Red:
    """La red del alimentador en el caso activo, para ``convertersmartgrid.dominio.troncal`` (016:RF-2).

    Tramos son sus líneas y sus acopladores: un seccionador ``ElmCoup`` cerrado une dos
    barras igual que una línea, y abierto corta el camino. Los extremos salen de los
    cubículos de sus barras (``obj_bus`` 0 es ``bus1``, desde donde ``SplitLine`` cuenta el
    porcentaje). Un elemento con un extremo fuera del alimentador (un enlace con otro) no
    es un tramo suyo.

    016:RF-90: los equipos en serie (regulador, impedancia, reactancia) también unen, como un
    tramo de largo 0. En Pisco (2026-12-07) el regulador que una obra anterior dejó en PA217
    partía la red: 188 de 779 barras quedaban sin camino y la SET nueva no se creaba.
    """
    barras = list(elm.GetObjs('ElmTerm'))
    if cabecera is not None and all(clave_pf(b) != clave_pf(cabecera) for b in barras):
        barras.append(cabecera)
    extremos: dict[str, list] = {}
    objetos: dict[str, object] = {}
    for barra in barras:
        for cub in barra.GetContents('*.StaCubic') or []:
            o = getattr(cub, 'obj_id', None)
            if o is None or o.GetClassName() not in TRAMOS_DE_LA_RED:
                continue
            clave = clave_pf(o)
            objetos[clave] = o
            extremos.setdefault(clave, []).append((int(getattr(cub, 'obj_bus', 0) or 0), barra, cub))
    tramos = []
    for clave, lados in extremos.items():
        if len(lados) != 2:
            continue
        o = objetos[clave]
        (_, desde, c1), (_, hasta, c2) = sorted(lados, key=lambda x: x[0])
        linea = o.GetClassName() == 'ElmLne'
        tramos.append(Tramo(o.loc_name, desde.loc_name, hasta.loc_name,
                            float(getattr(o, 'dline', 0.0) or 0.0) * 1000.0 if linea else 0.0,
                            cerrado=_cerrado(o, (c1, c2)), cable=linea and es_cable(o),
                            trazado=trazado_de(o) if linea else ()))
    return red_de([Barra(b.loc_name, getattr(b, 'uknom', None), gps_de(b)) for b in barras], tramos)


def partir_tramo(app, linea, fraccion: float, nombre: str, gps=None):
    """Parte ``linea`` con ``Application.SplitLine`` en la variación que graba (016:RF-16 a RF-22).

    ``fraccion`` se cuenta desde ``bus1``. DIgSILENT deja a las dos mitades el tipo, las
    ternas, el estado y la longitud repartida (RF-17, RF-18), pero llama ``Terminal`` a la
    barra, la deja sin GPS y da a las dos el trazado entero (sonda del 2026-10-14, T1 de la
    016): el nombre, las coordenadas y el trazado de cada mitad se ponen aquí (RF-19).
    Devuelve (barra nueva, mitad nueva).
    """
    if app.GetRecordingStage() is None:
        raise RuntimeError(f'no hay una variación grabando: el tramo {linea.loc_name} se parte '
                           'solo dentro de la de la obra o de la carga')
    if int(getattr(linea, 'outserv', 0) or 0):
        raise RuntimeError(f'el tramo {linea.loc_name} está fuera de servicio: no se parte')
    if not 0 < fraccion < 1:
        raise RuntimeError(f'el punto del tramo {linea.loc_name} es un extremo: se conecta en su '
                           'barra, sin partirlo')
    trazado = trazado_de(linea)
    barra = app.SplitLine(linea, 100.0 * fraccion, 0, 0, 0)
    if not barra:
        raise RuntimeError(f'DIgSILENT no partió el tramo {linea.loc_name}')
    barra.loc_name = nombre
    mitades = cortar_trazado(trazado, fraccion) if trazado else None
    punto = gps or (mitades[0][-1] if mitades else None)
    if punto is not None:
        barra.GPSlat, barra.GPSlon = float(punto[0]), float(punto[1])
    copia = next((c.obj_id for c in barra.GetContents('*.StaCubic') or []
                  if getattr(c, 'obj_id', None) is not None
                  and clave_pf(c.obj_id) != clave_pf(linea)
                  and c.obj_id.GetClassName() == 'ElmLne'), None)
    if mitades and copia is not None:
        linea.SetAttribute('GPScoords', [list(q) for q in mitades[0]])
        copia.SetAttribute('GPScoords', [list(q) for q in mitades[1]])
    return barra, copia


def distancia_m(a: tuple[float, float], b: tuple[float, float]) -> float:
    """Haversine entre dos (lat, lon)."""
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 2 * RADIO_TIERRA_M * math.asin(math.sqrt(h))


def a_metros(origen: tuple[float, float], punto: tuple[float, float]) -> tuple[float, float]:
    """(lat, lon) → metros locales este/norte respecto a ``origen``; basta para dibujar."""
    norte = math.radians(punto[0] - origen[0]) * RADIO_TIERRA_M
    este = math.radians(punto[1] - origen[1]) * RADIO_TIERRA_M * math.cos(math.radians(origen[0]))
    return este, norte


# =========================================================================== proyecto
def activar_proyecto(app, ruta: str, carpeta: str | None = None):
    """Activa el proyecto de ``ruta`` en la carpeta de importación (spec 005, RF-16).

    Antes buscaba por nombre en la raíz del usuario; los proyectos importados están ahora
    en la carpeta, y en la raíz puede quedar uno antiguo con el mismo nombre. Sin carpeta
    en el plan (planes anteriores a la spec 005), la del perfil de empresa. Respeta el
    caso de estudio activo del proyecto.
    """
    from convertersmartgrid.adaptadores.carpeta_pf import activar_proyecto as activar
    from convertersmartgrid.adaptadores.carpeta_pf import nombre_de_perfil

    proyecto = activar(app, ruta, carpeta or nombre_de_perfil())
    if proyecto is None:
        return None
    if app.GetActiveStudyCase() is None:
        estudios = app.GetProjectFolder('study')
        casos = list(estudios.GetContents('*.IntCase')) if estudios else []
        if casos:
            casos[0].Activate()
    return proyecto


def alimentadores_nativos(obj) -> set[str]:
    """Etiquetas ``p:alimentador``; PowerFactory puede releerlas como una lista."""
    try:
        valor = obj.GetAttribute('p:alimentador')
    except Exception:  # noqa: BLE001 - modelos antiguos no tienen la columna
        try:
            valor = getattr(obj, 'p:alimentador')
        except Exception:  # noqa: BLE001
            return set()
    valores = valor if isinstance(valor, (list, tuple, set)) else (valor,)
    return {str(v).strip() for v in valores if str(v or '').strip()}


class ElmCompleto:
    """El ``ElmFeeder`` con todas las troncales de su cabecera en ``GetObjs`` (063:RF-39).

    El ``ElmFeeder`` solo abarca lo que cuelga de su cubículo. Un medidor con dos salidas tiene
    una troncal fuera: SM298 (2026-11-02), 242 de 306 cargas y 1,698 MW; CA191 (2026-10-15), 95
    de 168. Lo demás se delega en el objeto; a la API de DIgSILENT se le pasa ``crudo``.
    """

    __slots__ = ('crudo', '_alims')

    def __init__(self, elm, alims):
        object.__setattr__(self, 'crudo', elm)
        object.__setattr__(self, '_alims', alims)

    def __getattr__(self, nombre):
        return getattr(self.crudo, nombre)

    def __setattr__(self, nombre, valor):
        setattr(self.crudo, nombre, valor)

    def GetObjs(self, clase):
        # Sin comparar nombres aquí: ``GetFullName`` en cada medida de 200 sorteos pasó SM298 de 3 a
        # más de 10 minutos. Lo repetido se descarta una vez, en ``_recorrer_fuera``.
        return list(self.crudo.GetObjs(clase)) + list(
            self._alims.fuera_del_elm(self.crudo.loc_name).get(clase) or [])


class Alimentadores:
    """Objetos de cada alimentador elegido, por clase. Sin ``ElmFeeder``, todo el proyecto."""

    def __init__(self, app, proyecto, elegidos):
        self.app = app
        self.elegidos = list(elegidos)
        self.elm = {f.loc_name: ElmCompleto(f, self) for f in proyecto.GetContents('*.ElmFeeder', 1)}
        self.sin_elm = [f for f in self.elegidos if f not in self.elm]
        self._cache = {}
        self._fuera: dict = {}
        self._fuera_clave = None

    def _clave_red(self):
        """Lo que cambia la red que se ve: el caso activo y sus variaciones."""
        try:
            caso = self.app.GetActiveStudyCase()
            return (clave_pf(caso) if caso is not None else '',
                    tuple(sorted(clave_pf(v) for v in self.app.GetActiveNetworkVariations() or [])))
        except Exception:  # noqa: BLE001 - un doble sin casos: una sola red
            return ('', ())

    def _etiquetadas(self) -> dict:
        """Cargas por ``p:alimentador``, una sola pasada por toda la red (no una por alimentador)."""
        por_alim: dict = {}
        try:
            cargas = self.app.GetCalcRelevantObjects('*.ElmLod') or []
        except Exception:  # noqa: BLE001 - sin red calculable, nada que añadir
            return por_alim
        for c in cargas:
            for etiqueta in alimentadores_nativos(c):
                por_alim.setdefault(etiqueta, []).append(c)
        return por_alim

    def fuera_del_elm(self, feeder: str) -> dict[str, list]:
        """Por clase, lo de ``feeder`` que su ``ElmFeeder`` no abarca: se llega desde sus cargas
        etiquetadas, sin pasar la cabecera, un interruptor abierto ni otro alimentador."""
        clave = self._clave_red()
        if clave != self._fuera_clave:
            self._fuera_clave, self._fuera = clave, {'_etiquetadas': self._etiquetadas()}
        if feeder not in self._fuera:
            self._fuera[feeder] = self._recorrer_fuera(feeder)
        return self._fuera[feeder]

    def _recorrer_fuera(self, feeder: str) -> dict[str, list]:
        elm = self.elm.get(feeder)
        etiquetadas = self._fuera['_etiquetadas'].get(feeder) or []
        if elm is None or not etiquetadas:
            return {}
        propias = {clave_pf(c) for c in elm.crudo.GetObjs('ElmLod')}
        vencidas = self.etiquetas_vencidas()                                # 022:RF-127: de quien la alimenta
        semillas = [c for c in etiquetadas if clave_pf(c) not in propias
                    and vencidas.get(clave_pf(c), feeder) == feeder]
        if not semillas:
            return {}
        cabecera = cabecera_de(elm.crudo)
        barrera = {clave_pf(cabecera)} if cabecera is not None else set()
        for nombre, otro in self.elm.items():
            if nombre != feeder:
                barrera |= {clave_pf(b) for b in otro.crudo.GetObjs('ElmTerm')}
        out: dict[str, dict] = {}
        pendientes = [t for t in (getattr(getattr(c, 'bus1', None), 'cterm', None) for c in semillas)
                      if t is not None]
        vistas: set[str] = set()
        while pendientes:
            barra = pendientes.pop()
            k = clave_pf(barra)
            if k in vistas or k in barrera:
                continue
            vistas.add(k)
            out.setdefault('ElmTerm', {})[k] = barra
            for cub in barra.GetContents('*.StaCubic') or []:
                o = getattr(cub, 'obj_id', None)
                if o is None:
                    continue
                clase = o.GetClassName()
                if clase == 'ElmLod':
                    etiquetas = alimentadores_nativos(o)
                    if not etiquetas or feeder in etiquetas:
                        out.setdefault(clase, {})[clave_pf(o)] = o
                    continue
                abierto = (clase == 'ElmCoup' and not int(getattr(o, 'on_off', 1) or 0)) or any(
                    not int(getattr(s, 'on_off', 1) or 0) for s in cub.GetContents('*.StaSwitch') or [])
                if abierto:
                    continue
                out.setdefault(clase, {})[clave_pf(o)] = o
                for lado in ('bus1', 'bus2', 'bushv', 'buslv'):
                    otra = getattr(getattr(o, lado, None), 'cterm', None)
                    if otra is not None:
                        pendientes.append(otra)
        fuera = {}
        for clase, objs in out.items():
            ya = {clave_pf(o) for o in elm.crudo.GetObjs(clase)}
            fuera[clase] = [o for k, o in objs.items() if k not in ya]
        return fuera

    def etiquetas_vencidas(self) -> dict[str, str]:
        """022:RF-127: carga (``clave_pf``) → alimentador que la alimenta, cuando su etiqueta está vencida.

        Pisco(1) (2026-12-11), copia hecha antes de que la actualización de la red pusiera al día las etiquetas
        (022:RF-110): la cabecera de PO101 alimentaba sus 88 cargas por la topología, pero llevaban
        ``p:alimentador`` = AL108, y la calibración daba a AL108 18 092 kW con 3 536 kW en su cabecera y a PO101 una
        sola carga. Una etiqueta vencida se reconoce en su alimentador: la mayoría de lo que alimenta lleva la etiqueta
        de otro. Una transferencia del operador (098) se lleva solo una parte de la red, y la etiqueta sigue mandando.
        """
        clave = ('_vencidas', self._clave_red())
        if clave not in self._cache:
            vencidas: dict[str, str] = {}
            for nombre, elm in self.elm.items():
                try:
                    cargas = list(elm.crudo.GetObjs('ElmLod') or [])
                except Exception:  # noqa: BLE001  # justificado: sin topología no hay qué comparar; manda la etiqueta (022:RF-127)
                    continue
                ajenas = []
                propias = 0
                for c in cargas:
                    etiquetas = alimentadores_nativos(c)
                    if not etiquetas:
                        continue
                    if nombre in etiquetas:
                        propias += 1
                    else:
                        ajenas.append(c)
                if len(ajenas) >= 2 and len(ajenas) > propias:
                    vencidas.update({clave_pf(c): nombre for c in ajenas})
            self._cache[clave] = vencidas
        return self._cache[clave]

    def objetos(self, feeder: str, clase: str) -> list:
        clave = (feeder, clase)
        if clave not in self._cache:
            elm = self.elm.get(feeder)
            objs = []
            if elm is not None:
                try:
                    objs = list(elm.GetObjs(clase))
                except Exception:  # noqa: BLE001 - se cae a todo el proyecto
                    objs = []
            if not objs and elm is None:
                objs = list(self.app.GetCalcRelevantObjects(f'*.{clase}'))
            self._cache[clave] = objs
        return self._cache[clave]


# =========================================================================== medidas
# De ``ajuste_cabecera_pf.py`` (spec 006): la spec 007 mide la cabecera con y sin cada
# carga nueva, y el ajuste ya importa de aquí; al revés sería una importación circular.
def _num(obj, attr) -> float | None:
    try:
        v = float(obj.GetAttribute(attr))
    except Exception:  # noqa: BLE001 - atributo sin resultados o que no existe
        try:
            v = float(getattr(obj, attr))
        except Exception:  # noqa: BLE001
            return None
    return v if math.isfinite(v) else None


# 082:RF-29: la tensión de la peor fase de cada barra, del sitio común de todos los guiones (también los que no cargan
# este módulo); aquí se reexporta para los que ya la importaban de cargas_pf.
from convertersmartgrid.dominio.lectura_fases_pf import tensiones_de_fases, u_minima_de_fases  # noqa: E402,F401


def potencia(obj) -> tuple[float, float]:
    """kW y kVAR que tiene escritos la carga en el escenario activo, los que usa el flujo.

    En una carga desequilibrada (``i_sym=1``) las fases son dato de la red, que comparten
    los casos, y ``plini`` lo deriva DIgSILENT en el escenario activo al escribirlas. En
    CA191 (2026-10-15) las fases valían lo calibrado en los tres casos, pero «Con proyecto»
    conservaba en su escenario la ``plini`` del archivo (SE20250: 98 kW en fases, 32,4 kW
    en ``plini``) y el flujo usaba esa. Antes se sumaban las fases y no se veía. Solo sin
    ``plini`` se suman las fases.
    """
    p, q = getattr(obj, 'plini', None), getattr(obj, 'qlini', None)
    if p is None and int(getattr(obj, 'i_sym', 0) or 0) == 1:
        p = sum(float(getattr(obj, f'plini{f}', 0.0) or 0.0) for f in 'rst')
        q = sum(float(getattr(obj, f'qlini{f}', 0.0) or 0.0) for f in 'rst')
    return float(p or 0.0) * 1000.0, float(q or 0.0) * 1000.0


def consumo_kw(obj) -> float:
    """kW que consume la carga en el último flujo (``m:Psum:bus1``); sin resultado, lo escrito (007:RF-41)."""
    try:
        if obj.HasResults():
            p = obj.GetAttribute('m:Psum:bus1')
            if p is not None:
                return float(p) * 1000.0
    except Exception:  # noqa: BLE001, S110 - sin resultados: lo escrito
        pass
    return potencia(obj)[0]


def medir_cabecera(app, elm):
    """Ejecuta el flujo y devuelve lo que entra por la cabecera del alimentador.

    La cabecera es la rama del cubículo ``obj_id`` del ``ElmFeeder``, en el lado de ese
    cubículo. ``m:Psum:busN`` es lo que sale de la barra hacia la rama: si el alimentador
    está orientado hacia la barra (``iorient`` = 1), lo que entra en él es lo contrario.
    """
    from convertersmartgrid.dominio.ajuste_cabecera import Medida

    ldf = app.GetFromStudyCase('ComLdf')
    rc = ldf.Execute()
    if rc != 0 or not app.IsLdfValid():
        return Medida(False, motivo=f'el flujo de carga no converge (código {rc})')
    return leer_cabecera(elm)


def _frontera_cabecera(elm):
    """Cubículo medido, método, troncales y fuentes activas de la barra de cabecera."""
    cub_feeder = elm.obj_id
    rama = getattr(cub_feeder, 'obj_id', None)
    if rama is not None and rama.GetClassName() == 'ElmCoup':
        # 022:RF-22: en la red unida por SET el ElmFeeder está en el interruptor de
        # cabecera, en la barra de la SET que comparten varios alimentadores. Lo que entra
        # en este es lo que pasa por su interruptor; la red externa de la barra sumaría
        # todos ellos (con «FUENTE_UNICA»).
        return cub_feeder, 'INTERRUPTOR_DE_CABECERA', [], []
    try:
        barra = cub_feeder.GetParent()
        cubiculos = [c for c in barra.GetContents('*.StaCubic')
                     if getattr(c, 'obj_id', None) is not None
                     and not int(getattr(c.obj_id, 'outserv', 0) or 0)]
    except Exception:  # noqa: BLE001 - proyectos antiguos conservan la rama ElmFeeder
        return cub_feeder, 'RAMA_ELMFEEDER', [], []
    fuentes = [c for c in cubiculos if c.obj_id.GetClassName() == 'ElmXnet']
    clases_troncal = {'ElmLne', 'ElmTr2', 'ElmTr3'}
    troncales = [c for c in cubiculos if c.obj_id.GetClassName() in clases_troncal]
    if len(troncales) < 2:
        return cub_feeder, 'RAMA_ELMFEEDER', troncales, fuentes
    if len(fuentes) == 1:
        return fuentes[0], 'FUENTE_UNICA', troncales, fuentes
    # Nunca usar una sola rama como sustituto de una cabecera multitroncal: sin una
    # frontera común única, el objetivo del medidor no puede reconciliarse con toda la red.
    return cub_feeder, 'MULTITRONCAL_SIN_MEDIDOR_UNICO', troncales, fuentes


def _leer_cubiculo(cub, signo: float):
    rama = cub.obj_id
    lado = int(getattr(cub, 'obj_bus', 0) or 0) + 1
    p, q = _num(rama, f'm:Psum:bus{lado}'), _num(rama, f'm:Qsum:bus{lado}')
    return rama, p, q, lado, signo


def _signo_fuente(cub, troncales) -> float:
    """Signo del ElmXnet que hace su P coherente con la suma de salidas de la barra."""
    _rama, p, _q, _lado, _ = _leer_cubiculo(cub, 1.0)
    salidas = [_leer_cubiculo(c, 1.0)[1] for c in troncales]
    salidas = [x for x in salidas if x is not None]
    if p is None or not salidas:
        return 1.0
    total = sum(salidas)
    return 1.0 if abs(p - total) <= abs(-p - total) else -1.0


def leer_cabecera(elm):
    """Lo que entra por la cabecera según el último flujo, sin volver a ejecutarlo.

    La verificación de la spec 008 mide varios alimentadores con un solo flujo.
    """
    from convertersmartgrid.dominio.ajuste_cabecera import Medida

    cub, metodo, troncales, fuentes = _frontera_cabecera(elm)
    # Un ``ElmFeeder`` puede apuntar solo a una de varias troncales que salen de la
    # misma barra (CA191: dos salidas y un solo medidor). Cuando hay una única fuente
    # externa en esa barra, su cubículo es la frontera medida común y agrega todas las
    # troncales. PowerFactory no conserva la misma convención de signo del ElmXnet en
    # todos los proyectos; se elige la que coincide con la suma de salidas de la barra.
    if metodo == 'FUENTE_UNICA':
        signo = _signo_fuente(cub, troncales)
        rama, p, q, _lado, _signo = _leer_cubiculo(cub, signo)
        if p is None or q is None:
            return Medida(False, motivo=f'sin resultados en la fuente ({rama.loc_name})')
        return Medida(True, signo * p * 1000.0, signo * q * 1000.0)
    if metodo == 'MULTITRONCAL_SIN_MEDIDOR_UNICO':
        return Medida(
            False,
            motivo=(f'{len(troncales)} troncales en la barra de cabecera, pero se '
                    f'detectaron {len(fuentes)} fuentes ElmXnet: no se puede demostrar '
                    'un medidor común único y no se calibrará con una rama parcial'),
        )

    rama, p, q, _lado, _signo = _leer_cubiculo(cub, 1.0)
    if p is None or q is None:
        return Medida(False, motivo=f'sin resultados en la cabecera ({rama.loc_name})')
    signo = -1.0 if int(getattr(elm, 'iorient', 0) or 0) == 1 else 1.0
    return Medida(True, signo * p * 1000.0, signo * q * 1000.0)


def detalle_cabecera(elm) -> dict:
    """Frontera de medición y flujo individual de las troncales, para auditoría."""
    cub, metodo, troncales, fuentes = _frontera_cabecera(elm)
    signo_fuente = _signo_fuente(cub, troncales) if metodo == 'FUENTE_UNICA' else 1.0
    rama, p, q, lado, signo = _leer_cubiculo(
        cub, signo_fuente if metodo == 'FUENTE_UNICA' else
        (-1.0 if int(getattr(elm, 'iorient', 0) or 0) == 1 else 1.0))
    filas = []
    for troncal in troncales:
        elemento, tp, tq, tlado, _ = _leer_cubiculo(troncal, 1.0)
        filas.append({
            'cubiculo': str(getattr(troncal, 'loc_name', '') or ''),
            'elemento': str(getattr(elemento, 'loc_name', '') or ''),
            'clase': str(elemento.GetClassName()), 'lado': tlado,
            'kw': None if tp is None else tp * 1000.0,
            'kvar': None if tq is None else tq * 1000.0,
        })
    return {
        'metodo': metodo,
        'barra': str(getattr(cub.GetParent(), 'loc_name', '') or ''),
        'cubiculo_medidor': str(getattr(cub, 'loc_name', '') or ''),
        'elemento_medidor': str(getattr(rama, 'loc_name', '') or ''),
        'clase_medidor': str(rama.GetClassName()), 'lado_medidor': lado,
        'kw': None if p is None or metodo == 'MULTITRONCAL_SIN_MEDIDOR_UNICO'
        else signo * p * 1000.0,
        'kvar': None if q is None or metodo == 'MULTITRONCAL_SIN_MEDIDOR_UNICO'
        else signo * q * 1000.0,
        'cantidad_fuentes': len(fuentes),
        'cantidad_troncales': len(filas), 'troncales': filas,
    }


# =========================================================================== demandas
def resolver_demandas(alims: Alimentadores, demandas: list[dict]):
    """Cada fila → (alimentador, ElmLod) o un motivo. Solo lectura (RF-6, RF-7, RF-8).

    La SED se busca en los alimentadores elegidos. Si está en dos (red unida), decide la
    hoja del libro si se llama como uno de ellos; si no, es ambigua.
    """
    indice = {}
    for feeder in alims.elegidos:
        por_nombre = {}
        for obj in alims.objetos(feeder, 'ElmLod'):
            por_nombre.setdefault(obj.loc_name, []).append(obj)
        indice[feeder] = por_nombre
    asignadas = {f: [] for f in alims.elegidos}
    omitidas, ambiguas = [], []
    usados = {}
    for fila in demandas:
        sed = fila['sed']
        donde = [(f, indice[f][sed]) for f in alims.elegidos if sed in indice[f]]
        if not donde:
            omitidas.append({'sed': sed, 'motivo': 'no está en los alimentadores elegidos'})
            continue
        if len(donde) > 1:
            por_hoja = [d for d in donde if d[0] == fila.get('hoja')]
            if len(por_hoja) != 1:
                ambiguas.append({'sed': sed, 'motivo': 'está en ' + ', '.join(f for f, _ in donde)})
                continue
            donde = por_hoja
        feeder, objs = donde[0]
        if len(objs) > 1:
            ambiguas.append({'sed': sed, 'motivo': f'{len(objs)} cargas con ese nombre en {feeder}'})
            continue
        obj = objs[0]
        if clave_pf(obj) in usados:
            omitidas.append({'sed': sed, 'motivo': f'repetida en el libro (ya en la hoja {usados[clave_pf(obj)]})'})
            continue
        usados[clave_pf(obj)] = fila.get('hoja')
        asignadas[feeder].append((fila, obj))
    return asignadas, omitidas, ambiguas


def escala_de_carga(carga) -> float:
    """082:RF-150: el factor de escala (``scale0``) de la carga; 1 solo si no lo tiene. Una escala de 0 es una carga sin
    demanda, no una sin dato: con ``or 1.0`` entraba entera (Ica, 2026-12-29: 22 cargas, 4 MW, y un tramo al 236 % en el
    oráculo que DIgSILENT medía al 117 %)."""
    escala = getattr(carga, 'scale0', None)
    return 1.0 if escala is None else float(escala)


def foto_carga(obj) -> dict:
    nombres = ('mode_inp', 'i_sym', 'plini', 'qlini', 'slini', 'coslini', 'pf_recap',
               'plinir', 'plinis', 'plinit', 'qlinir', 'qlinis', 'qlinit')
    return {n: getattr(obj, n, None) for n in nombres}


#: Unidades con que se escriben y leen las demandas (035:RF-14): ``plini`` en MW y ``qlini``
#: y ``qcapn`` en Mvar. Son un ajuste del proyecto (``SetPrj.cspqexp``), no de DIgSILENT.
UNIDADES_ESPERADAS = {'plini': 'MW', 'qlini': 'Mvar', 'qcapn': 'Mvar'}


def unidades_del_proyecto(app) -> dict:
    """Las unidades de P y Q de las cargas y de los bancos del proyecto activo (035:RF-14).

    Todo el ajuste escribe ``kW / 1000``: en un proyecto con las cargas en kW quedarían mil
    veces menores sin aviso. SM298 (sonda del 2026-10-29): ``cspqexp`` «M», MW y Mvar.
    """
    leidas: dict[str, str | None] = {}
    for clase, atributos in (('ElmLod', ('plini', 'qlini')), ('ElmShnt', ('qcapn',))):
        obj = next(iter(app.GetCalcRelevantObjects(f'*.{clase}') or []), None)
        for a in atributos:
            try:
                leidas[a] = None if obj is None else str(obj.GetAttributeUnit(a)).strip() or None
            except Exception:  # noqa: BLE001 - versión sin GetAttributeUnit: no se sabe
                leidas[a] = None
    distintas = {a: u for a, u in leidas.items() if u is not None and u != UNIDADES_ESPERADAS[a]}
    return {'leidas': leidas, 'esperadas': dict(UNIDADES_ESPERADAS), 'correctas': not distintas,
            'distintas': distintas}


def error_de_unidades(unidades: dict) -> str | None:
    """El motivo para no escribir nada si las unidades no son MW y Mvar (035:RF-15)."""
    if unidades.get('correctas', True):
        return None
    return ('El proyecto de DIgSILENT tiene la potencia de cargas o bancos en ' + ', '.join(
        f'{u} ({a})' for a, u in unidades['distintas'].items()) + ' y el ajuste escribe en MW y '
        'Mvar: cambie las unidades en Proyecto › Ajustes del proyecto › Variables de entrada '
        '(cargas y generadores en «M») y vuelva a calibrar. No se escribió nada.')


def escribir_carga(obj, p_mw: float, q_mvar: float) -> None:
    """Escribe solo las ENTRADAS del modo de la carga (``mode_inp``), con el signo de Q.

    De P, Q, S y cos φ solo dos son datos y el resto se deriva: asignar los cuatro hacía
    que DIgSILENT recalculara P desde la S anterior y el cambio se perdía (RF-9).
    """
    fases = ('r', 's', 't')
    p_old = [float(getattr(obj, f'plini{f}', 0.0) or 0.0) for f in fases]
    q_old = [float(getattr(obj, f'qlini{f}', 0.0) or 0.0) for f in fases]
    if int(getattr(obj, 'i_sym', 0) or 0) == 1 and str(getattr(obj, 'phtech', '') or '').startswith('3PH') and all(
            max(v) - min(v) <= 1e-6 * max(map(abs, v)) for v in (p_old, q_old)):
        # 054:RF-12: las fases son dato de la red, comunes a todos los casos, y P y Q del modo son del escenario. Con las
        # fases reescritas, el «Caso base» de Pisco (2026-11-03) consumía 148,9 MW de la base calibrada en vez de sus
        # 27,4 MW, y no convergía. Una trifásica con fases iguales es equilibrada: su potencia va en el escenario.
        obj.i_sym = 0
    if int(getattr(obj, 'i_sym', 0) or 0) == 1:
        # Desequilibrada: P y Q por fase son los datos; se conserva el reparto.
        sp, sq = sum(p_old), sum(q_old)
        p_new = [x * p_mw / sp for x in p_old] if sp else [p_mw / 3.0] * 3
        q_new = [x * q_mvar / sq for x in q_old] if sq else [q_mvar / 3.0] * 3
        for f, pv, qv in zip(fases, p_new, q_new):
            setattr(obj, f'plini{f}', pv)
            setattr(obj, f'qlini{f}', qv)
        # DIgSILENT guarda la fase sin carga como 8·10⁻¹¹, no como 0 (una SED de un alimentador real,
        # 2026-11-01): una fase cuenta si pasa de una millonésima de la mayor.
        # 054:RF-11: las tres fases con valor no la hacen trifásica: una SED monofásica con 0 kW en el archivo las
        # recibe a partes iguales, y volviendo aquí no se escribía su modo: 194 de 228 de CHI291 sin carga (2026-11-03).
        tecnica = str(getattr(obj, 'phtech', '') or '')
        no_trifasica = bool(tecnica) and not tecnica.startswith('3PH')
        if not no_trifasica and sum(1 for x in p_old if abs(x) > 1e-6 * max(map(abs, p_old), default=0.0)) == 3:
            return
        # Una SED monofásica o bifásica sin tipo de carga queda «1PH PH-E» y el flujo consume
        # sus entradas de modo (``plini`` y ``coslini`` en PC), no sus fases (054, medido en
        # caso real): además de las fases se escriben las de su modo. Sin esto, las SED
        # monofásicas de un alimentador real (2026-11-01) se quedaban con la plini de la importación, y con
        # solo ``qlini`` (que en PC no es dato) las de 0205 quedaban con FP 1.
    escribir_entradas(obj, p_mw, q_mvar)


def escribir_entradas(obj, p_mw: float, q_mvar: float) -> None:
    """P y Q en las entradas del modo de la carga, que guarda el escenario; sin tocar sus fases, que son dato de la red y
    comunes a todos los casos (054:RF-12)."""
    s = math.hypot(p_mw, q_mvar)
    cos = abs(p_mw) / s if s else 1.0
    modo = str(getattr(obj, 'mode_inp', '') or 'PC').upper()
    if modo == 'PQ':
        obj.plini, obj.qlini = p_mw, q_mvar
    elif modo == 'SC':
        obj.slini, obj.coslini = s, cos
    elif modo == 'SP':
        obj.slini, obj.plini = s, p_mw
    elif modo == 'QC':
        obj.qlini, obj.coslini = q_mvar, cos
    else:
        obj.plini, obj.coslini = p_mw, cos
    if modo in ('PC', 'SC', 'QC') and hasattr(obj, 'pf_recap'):
        obj.pf_recap = 1 if q_mvar < 0 else 0      # 1 = capacitiva


def error_relectura(obj, p_mw: float, q_mvar: float) -> str:
    """Vacío si DIgSILENT dejó lo pedido; si no, qué dejó. Recalcular no es aplicar."""
    foto = foto_carga(obj)
    if int(foto.get('i_sym') or 0) == 1:
        p = sum(float(foto.get(n) or 0.0) for n in ('plinir', 'plinis', 'plinit'))
        q = sum(float(foto.get(n) or 0.0) for n in ('qlinir', 'qlinis', 'qlinit'))
    else:
        p, q = float(foto.get('plini') or 0.0), float(foto.get('qlini') or 0.0)
    if abs(p - p_mw) > 1e-6 + 1e-4 * abs(p_mw) or abs(q - q_mvar) > 1e-6 + 1e-4 * abs(q_mvar):
        return f'DIgSILENT dejó P/Q={p:.6f}/{q:.6f} MW/Mvar (pedido {p_mw:.6f}/{q_mvar:.6f})'
    return ''


def grabar_en_escenario(app, filas, apagar=()) -> dict | None:
    """Escribe las demandas también en el escenario activo y lo guarda (006:RF-27, 004:RF-54).

    La potencia de una carga es dato de operación: con un escenario activo, DIgSILENT usa
    la que guarda él y no la de la variación. SI293 (2026-10-12) cuadró a 1.622 kW con el
    escenario apagado y, al restaurarlo, la cabecera daba 229 kW, los de antes del ajuste.
    ``filas``: ``(nombre, carga, p_mw, q_mvar)``; ``apagar``: ``(nombre, carga)`` que
    quedan fuera de servicio. Sin escenario activo, ``None``.
    """
    esc = app.GetActiveScenario()
    if esc is None:
        return None
    fallos = []
    for nombre, obj, p_mw, q_mvar in filas:
        try:
            escribir_carga(obj, p_mw, q_mvar)
            error = error_relectura(obj, p_mw, q_mvar)
        except Exception as exc:  # noqa: BLE001 - una SED no tumba las demás
            error = f'{type(exc).__name__}: {exc}'
        if error:
            fallos.append({'sed': nombre, 'error': f'en el escenario {esc.loc_name}: {error}'})
    for nombre, obj in apagar:
        try:
            obj.outserv = 1
        except Exception as exc:  # noqa: BLE001
            fallos.append({'sed': nombre, 'error': f'en el escenario {esc.loc_name}: '
                                                   f'{type(exc).__name__}: {exc}'})
    esc.Save()
    return {'escenario': esc.loc_name, 'cargas': len(filas), 'fallos': fallos}


# =========================================================================== cargas nuevas
def _tipo_de_barra(barra):
    """Tipo de una línea que llega a la barra: tiene su R y X reales (RF-12)."""
    for cub in barra.GetContents('*.StaCubic'):
        obj = getattr(cub, 'obj_id', None)
        if obj is not None and obj.GetClassName() == 'ElmLne' and getattr(obj, 'typ_id', None) is not None:
            return obj.typ_id
    return None


def _tipo_del_alimentador(alims, feeder, barra):
    """Tipo de línea más usado del alimentador a la tensión de la barra (RF-39).

    A igual número de líneas, el de nombre menor, para que dos ejecuciones elijan el mismo.
    """
    kv = float(getattr(barra, 'uknom', 0) or 0)
    cuenta: dict[str, list] = {}
    for linea in alims.objetos(feeder, 'ElmLne'):
        tipo = getattr(linea, 'typ_id', None)
        if tipo is None:
            continue
        nominal = float(getattr(tipo, 'uline', 0) or 0)
        if kv and nominal and abs(nominal - kv) > 0.2 * kv:
            continue
        cuenta.setdefault(tipo.loc_name, [0, tipo])[0] += 1
    if not cuenta:
        return None
    _nombre, (_n, tipo) = min(cuenta.items(), key=lambda kv_: (-kv_[1][0], kv_[0]))
    return tipo


def _red_de(obj):
    actual = obj
    while actual is not None:
        try:
            if actual.GetClassName() == 'ElmNet':
                return actual
            actual = actual.GetParent()
        except Exception:  # noqa: BLE001
            break
    return None


def _tension_bt(alims: Alimentadores, feeder: str) -> float | None:
    """BT más frecuente de los transformadores de SED del alimentador (RF-13)."""
    tensiones = Counter()
    for tr in alims.objetos(feeder, 'ElmTr2'):
        typ = getattr(tr, 'typ_id', None)
        valor = getattr(typ, 'utrn_l', None) if typ is not None else None
        if valor:
            tensiones[round(float(valor), 4)] += 1
    if not tensiones:
        return None
    return min(tensiones.items(), key=lambda kv: (-kv[1], kv[0]))[0]


def _de_media(barra) -> bool:
    """Barra donde se puede enganchar una SED nueva por cercanía (RF-48).

    El conversor da a la barra de BT de cada SED el GPS de su nodo de MT: sin este filtro
    la «más cercana» podía ser una de 0,38 kV, y la línea de enlace de media acababa en ella.
    """
    try:
        return float(getattr(barra, 'uknom', 0) or 0) > MAX_BT_KV
    except (TypeError, ValueError):
        return False


def _en_sed(barra) -> bool:
    try:
        padre = barra.GetParent()
        return padre is not None and padre.GetClassName() == 'ElmSubstat'
    except Exception:  # noqa: BLE001
        return False


def _alimentador_por_el_punto(carga, puntos: list[tuple[tuple[float, float], str]]) -> str | None:
    """El alimentador de la SED existente más cercana a la carga (040:RF-11), o ``None``."""
    pos = gps_de(carga) or gps_de(carga.GetParent())
    if pos is None or not puntos:
        return None
    return min(puntos, key=lambda x: (distancia_m(x[0], pos), x[1]))[1]


def indice_de_cargas_nuevas(app, feeders, alims: Alimentadores | None = None) -> dict[tuple[str, str], dict]:
    """``(alimentador, nombre)`` → variaciones de carga nueva que guardan esa carga (014:RF-23).

    Se recorren una vez por trabajo todas las variaciones ``Carga_…`` del proyecto,
    activas o no: ``ElmFeeder.GetObjs`` solo ve la red del caso activo, y una carga creada
    antes en una variación apagada no se veía y se volvía a crear.

    040:RF-11: una variación cuyo nombre ya no dice el alimentador (cortado a 40 caracteres
    antes de RF-10) es del alimentador de la SED existente más cercana a su carga, y lleva
    ``sin_alimentador_en_nombre`` para renombrarla al reutilizarla.
    """
    c011 = _casos_011()
    carpeta = app.GetProjectFolder('scheme')
    out: dict[tuple[str, str], dict] = {}
    puntos = None
    for v in (carpeta.GetContents('*.IntScheme', 1) if carpeta else []):
        if not c011.es_de_carga_nueva(v):
            continue
        feeder = c011._de_alimentador(v.loc_name, 'Carga_', list(feeders))
        sin_nombre = feeder is None
        if sin_nombre and alims is None:
            continue
        if sin_nombre and puntos is None:
            puntos = [(pos, f) for f in alims.elegidos for o in alims.objetos(f, 'ElmLod')
                      for pos in [_gps_de_sed(o)] if pos is not None]
        for etapa in v.GetContents('*.IntSstage'):
            # 040:RF-6: la que creó una SED es una carga nueva aparte; la de una ampliación
            # solo guarda su carga, en la SED que ya existía.
            con_sed = bool(etapa.GetContents('*.ElmSubstat', 1))
            for carga in etapa.GetContents('*.ElmLod', 1):
                # Por el nombre sin el sufijo que pone la etapa (014:RF-29): con «CH_9(2)»
                # no se reconocía CH_9, se creaba otra que partía de nuevo el trozo de la
                # primera y «Con proyecto» no ejecutaba el flujo («Cubicle/Feeder Not
                # found» en NODE_T_CH_9, PN197, 2026-10-16).
                nombre = SUFIJO_PF.sub('', carga.loc_name)
                f = feeder if not sin_nombre else _alimentador_por_el_punto(carga, puntos or [])
                if f is None:
                    continue
                d = out.setdefault((f, nombre), {'variaciones': [], 'carga': carga, 'con_sed': [],
                                                 'feeder': f, 'sin_alimentador_en_nombre': [],
                                                 # 040:RF-12: DIgSILENT recorta la base a 34
                                                 # caracteres al añadir el sufijo; una base
                                                 # corta («N1(2)») no se recortó.
                                                 'recortado': (nombre != carga.loc_name
                                                               and len(nombre) >= BASE_RECORTADA)})
                if v.loc_name not in d['variaciones']:
                    d['variaciones'].append(v.loc_name)
                if con_sed and v.loc_name not in d['con_sed']:
                    d['con_sed'].append(v.loc_name)
                if sin_nombre and v.loc_name not in d['sin_alimentador_en_nombre']:
                    d['sin_alimentador_en_nombre'].append(v.loc_name)
    return out


def nombres_en_red(app, alims: Alimentadores, caso) -> set[str]:
    """Cargas y SED de los alimentadores en la red de ``caso`` (014:RF-25), sin la caché."""
    previo = app.GetActiveStudyCase()
    if caso is not None and previo is not caso:
        caso.Activate()
    nombres: set[str] = set()
    for f in alims.elegidos:
        elm = alims.elm.get(f)
        for clase in ('ElmLod', 'ElmSubstat'):
            objs = (list(elm.GetObjs(clase)) if elm is not None
                    else list(app.GetCalcRelevantObjects(f'*.{clase}')))
            # Sin el sufijo de la etapa: la carga activa de CH_9 se llama «CH_9(2)» (014:RF-29).
            nombres.update(SUFIJO_PF.sub('', o.loc_name) for o in objs)
    # 040:RF-13: también lo de todo el proyecto en la red del caso (otros alimentadores de la SET o del sistema, y lo
    # que el operador conectó a mano con la sigla de la carga): por su nombre, no se crea otra.
    for clase in ('ElmLod', 'ElmSubstat'):
        nombres.update(SUFIJO_PF.sub('', o.loc_name) for o in app.GetCalcRelevantObjects(f'*.{clase}') or [])
    if previo is not None and app.GetActiveStudyCase() is not previo:
        previo.Activate()
    return nombres


def _diferencias_con_la_fila(sed: str, carga, fila: dict) -> list[str]:
    """014:RF-28: la carga ya creada no se cambia; solo se dice en qué difiere del libro."""
    avisos = []
    try:
        kw = potencia(carga)[0]
    except Exception:  # noqa: BLE001 - sin potencia legible no hay con qué comparar
        kw = None
    if kw is not None and fila.get('kw') is not None and not math.isclose(
            kw, float(fila['kw']), rel_tol=1e-3, abs_tol=0.01):
        avisos.append(f"{sed}: ya creada con {kw:.1f} kW y el libro da {float(fila['kw']):.1f} kW; "
                      'no se crea otra.')
    lat, lon = getattr(carga, 'GPSlat', None), getattr(carga, 'GPSlon', None)
    if fila.get('lat') is not None and lat is not None and (
            abs(float(lat) - float(fila['lat'])) > 1e-6 or abs(float(lon) - float(fila['lon'])) > 1e-6):
        avisos.append(f"{sed}: ya creada en ({float(lat):.6f}, {float(lon):.6f}) y el libro la da en "
                      f"({float(fila['lat']):.6f}, {float(fila['lon']):.6f}); no se crea otra.")
    return avisos


def _en_el_punto(carga, punto: tuple[float, float], radio_m: float = MISMO_PUNTO_M) -> bool:
    """La carga ya creada está a ``radio_m`` o menos de ``punto`` (014:RF-30, 099:RF-14)."""
    lat, lon = getattr(carga, 'GPSlat', None), getattr(carga, 'GPSlon', None)
    if not lat or not lon:
        return False
    return distancia_m((float(lat), float(lon)), punto) <= radio_m


def entradas_del_indice(indice: dict, candidatos: list[str], nombre: str,
                        exactas_de_otras: set | frozenset = frozenset()) -> list[dict]:
    """Las cargas nuevas ya creadas con ``nombre`` en esos alimentadores (014:RF-27, RF-29).

    040:RF-12: si no hay ninguna con el nombre entero, la que DIgSILENT guardó recortada para
    añadirle su sufijo: «Cesar_Alberto_Monge_Marquez_SE5032(2)» es «…_SE50324» (NA293,
    2026-10-31), y sin esto se buscaba por el punto y se tomaba la variación de otra fila.

    099:RF-11: la recortada que es el nombre entero de otra fila del libro (``exactas_de_otras``) es de esa fila. Nasca
    (2026-12-03): «<cliente> S.A.C. <expediente>» tomaba por su prefijo la carga de «<cliente> S.A.C.», y las dos
    filas acababan con la misma variación, activa dos veces en «Con proyecto».
    """
    exactas = [indice[(f, nombre)] for f in candidatos if (f, nombre) in indice]
    if exactas:
        return exactas
    return [d for (f, n), d in sorted(indice.items(), key=lambda x: x[0])
            if f in candidatos and d.get('recortado') and nombre.startswith(n) and (f, n) not in exactas_de_otras]


def _de_otro_expediente(d: dict, fila: dict) -> bool:
    """099:RF-11: la huella de la carga guarda un expediente distinto del de la fila: es la carga de otra solicitud."""
    h = huella_de(d['carga']) or {}
    a, b = str(h.get('expediente') or '').strip(), str(fila.get('expediente') or '').strip()
    return bool(a and b and a != b)


def creadas_de_la_fila(fila: dict, candidatos: list[str], indice: dict,
                       ya: dict | None = None) -> tuple[list[dict], str]:
    """Las cargas nuevas ya creadas para la fila: por su nombre (014:RF-27) o, si no, en su mismo punto (014:RF-30).

    099:RF-5: también para borrar la de una fila repetida. CH_20 (CA191, 2026-11-07) se creó el 2026-11-05 con su
    descripción, «Carga_SU-1770KW-Ti_CA191_…», y por la sigla no se hallaba: quedó activa y con CH_23 el flujo no
    convergía.

    099:RF-11: ni la de otro expediente por su huella, ni la recortada que reclama otra fila por su nombre entero, ni
    una variación que otra fila de este envío ya reemplaza (``ya['exactas']``, ``ya['reemplazadas']``)."""
    ya = ya or {}
    otras = frozenset(ya.get('exactas') or ())
    fuera = set(ya.get('reemplazadas') or ()) | set(ya.get('tomadas') or ())
    halladas = entradas_del_indice(indice, candidatos, nombre_pf(fila['sed']), otras)
    halladas = [d for d in halladas if not _de_otro_expediente(d, fila)
                and not (fuera and set(d['variaciones']) <= fuera)]
    criterio = 'ya existe'
    if not halladas:
        # 040:RF-13 (usuario, 2026-12-03: «antes de insertar se debe verificar si ya existe o no en DIgSILENT… nada debe
        # duplicarse… para todos los alimentadores, ya sea solo, por SET o sistema eléctrico»): por su nombre, en
        # cualquier alimentador del proyecto. Una carga creada en una corrida por SET o por sistema, o que pasó a otro
        # alimentador de su SET, no se veía desde la corrida de su alimentador solo y se creaba otra. El mismo punto se
        # sigue buscando solo en su alimentador: en otro es otra carga (040:RF-2).
        otros = sorted({f for f, _n in indice} - set(candidatos))
        halladas = [d for d in entradas_del_indice(indice, otros, nombre_pf(fila['sed']), otras)
                    if not _de_otro_expediente(d, fila) and not (fuera and set(d['variaciones']) <= fuera)]
        if halladas:
            criterio = f"ya existe en {', '.join(sorted({d['feeder'] for d in halladas}))}"
    # 040:RF-16: una ampliación movida al punto de su cliente no es la carga de ese cliente por estar en su punto.
    # 099:RF-14 (usuario, 2026-12-07): una carga nueva a 25 m o menos en su alimentador es la misma (se reutiliza,
    # o se reemplaza si cambió: la conexión va precisa en su coordenada, 004:RF-76); un incremento de potencia, en
    # la fila o en la carga ya creada, va aparte de la carga de su cliente.
    if not halladas and fila.get('lat') is not None and not es_incremento(fila):
        punto = (float(fila['lat']), float(fila['lon']))
        halladas = [d for (f, n), d in sorted(indice.items(), key=lambda x: x[0])
                    if f in candidatos and (f, n) not in otras
                    and _en_el_punto(d['carga'], punto, RADIO_DUPLICADA_M)
                    and not ((huella_de(d['carga']) or {}).get('incremento') or es_incremento(n))
                    # 030:RF-31: otra parte anual de la misma fila del libro, en el mismo punto, es otra carga.
                    and not partes_de_la_misma_fila(fila, {**(huella_de(d['carga']) or {}), 'sed': n})
                    and not (fuera and set(d['variaciones']) <= fuera)]
        if halladas:
            otros = ', '.join(sorted({SUFIJO_PF.sub('', d['carga'].loc_name) for d in halladas}))
            criterio = f'ya existe en el mismo punto, como {otros},'
    return halladas, criterio


def ya_creada(fila: dict, candidatos: list[str], existentes: set[str], ya: dict | None):
    """La carga del libro ya existe: ``(no_creada, avisos)``, o ``None`` si hay que crearla.

    014:RF-24 a RF-27: por su nombre en su alimentador; en una variación de carga nueva se
    reutiliza esa variación, y en la red de «Con proyecto» fuera de una variación tampoco se
    crea. 040:RF-7 (cambia 014:RF-26): en dos o más se conserva la primera por su nombre y las
    demás van en ``eliminar``; antes no se tocaba ninguna y «Con proyecto» sumaba la carga
    tantas veces como variaciones tuviera activas.
    """
    sed = fila['sed']
    nombre = nombre_pf(sed)
    indice = (ya or {}).get('indice') or {}
    en_red = (ya or {}).get('red')
    halladas, criterio = creadas_de_la_fila(fila, candidatos, indice, ya)
    # 099:RF-11: la variación que otra fila de este envío reemplaza no se reutiliza (NA205, Nasca, 2026-12-03).
    fuera = set((ya or {}).get('reemplazadas') or ()) | set((ya or {}).get('tomadas') or ())
    variaciones = sorted({v for d in halladas for v in d['variaciones']} - fuera)
    if variaciones:
        conserva, sobran = variaciones[0], variaciones[1:]
        if ya is not None:
            ya.setdefault('tomadas', set()).add(conserva)                    # 099:RF-11: ya es de esta fila
        no_creada = {'sed': sed, 'motivo': f'{criterio} en la variación {conserva}: se reutiliza, '
                                           'activa en «Con proyecto»',
                     'variacion': conserva, 'reutilizada': True,
                     'alimentador': next((d.get('feeder') for d in halladas if conserva in d['variaciones']), None)}
        no_creada['existente'] = ficha_de_existente(halladas[0]['carga'], no_creada['alimentador'], variaciones,
                                                    'se reutiliza')                          # 004:RF-77
        avisos = _diferencias_con_la_fila(sed, halladas[0]['carga'], fila)
        if sobran:
            no_creada['eliminar'] = sobran
            avisos.append(f"{sed}: estaba en {len(variaciones)} variaciones de carga nueva; se "
                          f"conserva {conserva} y se eliminan {', '.join(sobran)}.")
        return no_creada, avisos
    if sed in existentes:
        return {'sed': sed, 'motivo': 'ya existe en el alimentador'}, []
    if en_red is not None and nombre in en_red:
        return ({'sed': sed, 'motivo': 'ya existe en la red de «Con proyecto», fuera de una '
                                       'variación de carga nueva'}, [])
    return None


#: 004:RF-76: la huella de la fila con que se creó la carga, en su descripción: con ella se sabe si la fila cambió sin
#: depender de lo que el escenario activo diga de su potencia, y sin tomar por cambio de la fila lo que el operador
#: retocó a mano en DIgSILENT (eso solo se avisa, 014:RF-28).
HUELLA = 'CSG 004:RF-76 '


def huella_de_la_fila(fila: dict) -> dict:
    return {'lat': fila.get('lat'), 'lon': fila.get('lon'), 'kw': fila.get('kw'), 'kvar': fila.get('kvar'),
            'kva': fila.get('kva_instalado'), 'barra': fila.get('barra') or '',
            # 004:RF-77: las coordenadas como se escribieron, para decir dónde está la que ya existe.
            'coord_x': fila.get('coord_x'), 'coord_y': fila.get('coord_y'),
            # 099:RF-11: el expediente, para no tomar por suya la carga de otra solicitud del mismo cliente.
            'expediente': str(fila.get('expediente') or '').strip(),
            # 030:RF-31: la fila del libro y la parte anual, para no tomar una parte por la otra en el mismo punto.
            'grupo_partes': str(fila.get('grupo_partes') or ''), 'parte': int(fila.get('parte') or 0),
            # 099:RF-14: un incremento de potencia va junto a la carga de su cliente, nunca en su lugar.
            'incremento': es_incremento(fila)}


def ficha_de_existente(carga, feeder: str | None, variaciones: list[str], accion: str,
                       cambios: list[str] | None = None) -> dict:
    """La carga nueva que ya está en DIgSILENT: su nombre, su punto y su potencia, y qué se hará con ella (004:RF-77).

    El operador pidió (2026-11-13) que, antes de conectar, se revise en DIgSILENT si la carga sola o del bloque ya existe
    y se diga «ya existe» con el nombre, las coordenadas y la potencia: SECA001 se aplicó a las 18:20 y otra vez, como
    SECA0001, a las 19:33, y solo un aviso de texto decía que se reemplazaba. La potencia y el punto son los de la
    huella con que se creó; sin huella (antes del 2026-11-12), los que lee DIgSILENT.
    """
    h = huella_de(carga) or {}
    pos = (h['lat'], h['lon']) if h.get('lat') is not None and h.get('lon') is not None else _gps_de_sed(carga)
    kw = h.get('kw') if h.get('kw') is not None else float(getattr(carga, 'plini', 0) or 0) * 1000.0
    kvar = h.get('kvar') if h.get('kvar') is not None else float(getattr(carga, 'qlini', 0) or 0) * 1000.0
    utm = [h['coord_x'], h['coord_y']] if h.get('coord_x') is not None and h.get('coord_y') is not None else None
    return {'existente': SUFIJO_PF.sub('', carga.loc_name), 'alimentador': feeder, 'variaciones': list(variaciones),
            'kw': round(float(kw), 1), 'kvar': round(float(kvar), 1),
            'lat': pos[0] if pos else None, 'lon': pos[1] if pos else None, 'utm': utm,
            'accion': accion, 'cambios': list(cambios or [])}


def huella_de(carga) -> dict | None:
    """La huella que dejó :func:`crear_carga`; ``None`` en una carga de antes del 2026-11-12."""
    desc = getattr(carga, 'desc', None)
    for linea in ([desc] if isinstance(desc, str) else list(desc or [])):
        if isinstance(linea, str) and linea.startswith(HUELLA):
            try:
                return json.loads(linea[len(HUELLA):])
            except ValueError:
                return None
    return None


def _distinto(a, b, rel: float = 1e-3, abs_: float = 0.01) -> bool:
    if a is None or b is None:
        return False
    return not math.isclose(float(a), float(b), rel_tol=rel, abs_tol=abs_)


def cambios_de_la_carga(carga, fila: dict) -> list[str]:
    """Qué cambió la fila frente a la carga ya creada: su ubicación, su kW, su kVAR, su kVA o su barra (004:RF-76).

    Con la huella, contra la fila con que se creó. Sin ella (las creadas antes del 2026-11-12), solo su ubicación: el
    GPS es dato de la carga, y la potencia que se lee depende del escenario activo y de lo que el operador retocó, que
    no son cambios de la fila; esa diferencia se sigue avisando (014:RF-28) sin borrar nada."""
    h = huella_de(carga)
    if h is not None:
        lat, lon, kw, kvar = h.get('lat'), h.get('lon'), h.get('kw'), h.get('kvar')
    else:
        lat, lon = getattr(carga, 'GPSlat', None), getattr(carga, 'GPSlon', None)
        kw = kvar = None
    cambios = []
    if fila.get('lat') is not None and lat is not None and lon is not None and distancia_m(
            (float(lat), float(lon)), (float(fila['lat']), float(fila['lon']))) > MISMO_PUNTO_M:
        cambios.append('su ubicación')
    if _distinto(kw, fila.get('kw')):
        cambios.append('su kW')
    if _distinto(kvar, fila.get('kvar')):
        cambios.append('su kVAR')
    if h is not None:
        if _distinto(h.get('kva'), fila.get('kva_instalado')):
            cambios.append('su kVA')
        # 004:RF-143: la barra solo cuenta si no se sabe el punto. Pisco (2026-12-12): nueve cargas del bloque, en el
        # mismo punto UTM y con la misma descripción, se borraron y se volvieron a crear porque la columna de barra del
        # libro decía otra cosa; «Con proyecto» perdió las cargas con que se eligieron sus obras.
        mismo_punto = fila.get('lat') is not None and lat is not None and 'su ubicación' not in cambios
        if not mismo_punto and (h.get('barra') or '') != (fila.get('barra') or ''):
            cambios.append('su barra')
    return cambios


#: 004:RF-143: lo que se corrige en la misma carga, sin borrarla ni crear otra variación.
SOLO_POTENCIA = frozenset({'su kW', 'su kVAR', 'su kVA'})


def actualizar_potencia(carga, fila: dict) -> None:
    """004:RF-143: la carga del bloque que ya está, en su punto, toma la potencia nueva del libro y su huella; su
    variación, su conexión y su sitio en «Con proyecto» no se tocan."""
    escribir_carga(carga, float(fila['plini_mw']), float(fila['qlini_mvar']))
    try:
        carga.desc = [HUELLA + json.dumps(huella_de_la_fila(fila), sort_keys=True)]
    except (AttributeError, TypeError) as exc:
        # Sin huella, la próxima vez se compara con su GPS y su potencia (004:RF-77); se dice, no se calla.
        print(f"  aviso: {getattr(carga, 'loc_name', '?')}: su huella no se pudo escribir ({exc})", flush=True)


def reemplazo_de(fila: dict, candidatos: list[str], ya: dict | None) -> dict | None:
    """004:RF-76 (cambia 014:RF-24 y RF-28): la carga ya creada que difiere de la fila se reemplaza; sus variaciones van
    a eliminar, con la carga y la línea de conexión anteriores. Sin cambios, ``None``: se reutiliza (004:RF-77).

    SE0001 (PA297, 2026-11-12) se creó con un dígito de menos en Y, cerca del Polo Sur; al corregirla se reutilizaba
    la mal puesta por su nombre."""
    halladas, _criterio = creadas_de_la_fila(fila, candidatos, (ya or {}).get('indice') or {}, ya)
    variaciones = sorted({v for d in halladas for v in d['variaciones']}
                         - set((ya or {}).get('reemplazadas') or ()) - set((ya or {}).get('tomadas') or ()))
    if not variaciones:
        return None
    cambios = cambios_de_la_carga(halladas[0]['carga'], fila)
    if not cambios:
        return None
    if set(cambios) <= SOLO_POTENCIA and fila.get('plini_mw') is not None and fila.get('qlini_mvar') is not None:
        actualizar_potencia(halladas[0]['carga'], fila)                          # 004:RF-143
        if ya is not None:
            ya.setdefault('en_digsilent', []).append(
                {**ficha_de_existente(halladas[0]['carga'], halladas[0].get('feeder'), variaciones,
                                      'se actualiza su potencia', cambios), 'sed': fila['sed']})
        return None
    que = cambios[0] if len(cambios) == 1 else ', '.join(cambios[:-1]) + ' y ' + cambios[-1]
    existente = ficha_de_existente(halladas[0]['carga'], halladas[0].get('feeder'), variaciones,
                                   'se reemplaza', cambios)
    return {'variaciones': variaciones, 'cambios': cambios, 'existente': existente,
            'aviso': f"{fila['sed']}: cambió {que}; se reemplaza la carga anterior ({', '.join(variaciones)})."}


def fuera_del_libro(indice: dict, elegidos, filas_del_libro: list[dict]) -> list[dict]:
    """099:RF-13: las cargas nuevas que el conversor creó en los alimentadores marcados y que ninguna fila del libro
    reclama ya: se retiran con su variación, para que el bloque de cada alimentador sea el del libro.

    Una fila reclama la carga cuya huella guarda su expediente, en cualquier alimentador marcado (el expediente es la
    solicitud). Sin ninguna así, la de su nombre (o la que DIgSILENT recortó para su sufijo, 040:RF-12) en su alimentador
    y, si no, en otro marcado (040:RF-13), siempre que su huella no guarde otro expediente. Las cargas sin huella (de
    antes del 2026-11-12) no se tocan: no se sabe si las creó el conversor. Pisco (2026-12-07): el libro v2_1 deja una
    sola solicitud de SUREXPORT (PA217), Huayruro (AL209) y Castrovirreyna (CHI201), y las del libro anterior seguían
    activas en «Cargas nuevas» y «Con proyecto» junto a las nuevas."""
    if not filas_del_libro:
        return []
    marcados = {str(f).strip().upper(): f for f in elegidos}
    entradas = {}
    for (f, n), d in sorted(indice.items(), key=lambda x: x[0]):
        if f not in elegidos or not d.get('variaciones'):
            continue
        h = huella_de(d['carga'])
        if h is None:
            continue
        entradas[(f, n)] = (d, str(h.get('expediente') or '').strip())
    reclamadas = set()
    for fila in filas_del_libro:
        exp = str(fila.get('expediente') or '').strip()
        por_exp = {k for k, (_d, e) in entradas.items() if exp and e == exp}
        if por_exp:
            reclamadas |= por_exp
            continue
        nombre = nombre_pf(str(fila.get('sed') or ''))
        suyo = marcados.get(str(fila.get('alimentador') or '').strip().upper())

        def _suya(k, d, e):
            return (k[1] == nombre or (d.get('recortado') and nombre.startswith(k[1]))) and not (exp and e and e != exp)
        propias = {k for k, (d, e) in entradas.items() if k[0] == suyo and _suya(k, d, e)}
        reclamadas |= propias or {k for k, (d, e) in entradas.items() if _suya(k, d, e)}
    fuera = []
    for (f, n), (d, e) in entradas.items():
        if (f, n) in reclamadas:
            continue
        que = f'su expediente {e}' if e else 'su nombre'
        fuera.append({'sed': SUFIJO_PF.sub('', d['carga'].loc_name), 'alimentador': f, 'fuera_del_libro': True,
                      'motivo': f'ninguna fila del libro en {f} la reclama ({que}): se retira del bloque',
                      'eliminar': sorted(d['variaciones'])})
    return fuera


def _gps_de_sed(carga) -> tuple[float, float] | None:
    """El punto de una SED existente: el de la barra de baja de su carga, o el de la carga o la SED."""
    barra = getattr(getattr(carga, 'bus1', None), 'cterm', None)
    for obj in (barra, carga, carga.GetParent()):
        pos = gps_de(obj) if obj is not None else None
        if pos is not None:
            return pos
    return None


def sed_existentes(alims: Alimentadores, ya: dict | None) -> dict[str, list[dict]]:
    """Alimentador → SED de la red con su carga, su barra de baja y su punto (040:RF-3).

    Las cargas de la red que no son de una variación de carga nueva: la que creó antes el
    sistema no es un cliente existente aunque su variación esté activa. Se lee una vez por
    trabajo, con el índice de las cargas nuevas (014:RF-23).
    """
    nuevas = {(f, n) for f, n in ((ya or {}).get('indice') or {})}
    out: dict[str, list[dict]] = {}
    for f in alims.elegidos:
        lista = []
        for carga in alims.objetos(f, 'ElmLod'):
            nombre = SUFIJO_PF.sub('', carga.loc_name)
            if (f, nombre) in nuevas:
                continue
            barra = getattr(getattr(carga, 'bus1', None), 'cterm', None)
            lista.append({'sed': nombre, 'carga': carga, 'barra': barra, 'gps': _gps_de_sed(carga),
                          'kva': _kva_de_la_barra(barra)})                         # 042:RF-26
        out[f] = sorted(lista, key=lambda s: str(s['sed']))
    return out


def _kva_de_la_barra(barra) -> float | None:
    """La potencia instalada de los transformadores que llegan a la barra de baja de la SED, en kVA (042:RF-26)."""
    total = 0.0
    for c in (barra.GetContents('*.StaCubic') if barra is not None else []) or []:
        e = getattr(c, 'obj_id', None)
        if e is not None and e.GetClassName() == 'ElmTr2' and getattr(e, 'typ_id', None) is not None:
            total += float(getattr(e.typ_id, 'strn', 0) or 0) * 1000.0 * max(1, int(getattr(e, 'ntnum', 1) or 1))
    return total or None


def _demanda_kva(fila: dict) -> float:
    """La demanda de la fila en kVA, con su factor de potencia si lo trae."""
    kw = float(fila.get('kw') or 0.0)
    fp = float(fila.get('fp') or 0.0)
    return kw / fp if 0 < fp <= 1 else kw


def ampliacion_de(fila: dict, existentes: list[dict], radio_m: float = AMPLIACION_M) -> dict | None:
    """La SED existente de la que la fila del libro es ampliación (040:RF-3), o ``None``.

    Por una palabra del nombre que es el de la SED, a cualquier distancia («Cesar Alberto Monge
    Marquez SE50324»); si no, la más cercana a ``radio_m`` o menos de su barra de baja.
    """
    punto = (float(fila['lat']), float(fila['lon'])) if fila.get('lat') is not None else None
    por_nombre = {s['sed'].upper(): s for s in existentes}
    # 093:RF-4: nombrada por su sigla, la SED de una ampliación también se busca en su descripción.
    for palabra in _SEPARADOR.split(f"{fila.get('sed') or ''} {fila.get('descripcion') or ''}"):
        s = por_nombre.get(palabra.upper()) if palabra else None
        if s is not None:
            d = distancia_m(s['gps'], punto) if (s['gps'] and punto) else None
            return {**s, 'distancia_m': d, 'criterio': f"su nombre lleva la SED {s['sed']}"}
    cliente = (fila.get('ampliacion') or {}).get('cliente')
    if cliente:
        # 040:RF-18: la ampliación por su nombre (RF-14) es de la SED existente de su cliente, a cualquier distancia:
        # Nasca (2026-12-03) creaba una SED con 55 km de línea para «SU-<a> a <b> kW-<cliente>-…» con su cliente ya
        # conectado en el alimentador.
        from convertersmartgrid.aplicacion.cargas_pf import mismo_cliente

        s = next((s for s in existentes if mismo_cliente(cliente, s['sed'])), None)
        if s is not None:
            d = distancia_m(s['gps'], punto) if (s['gps'] and punto) else None
            return {**s, 'distancia_m': d, 'criterio': f"es ampliación de {cliente}, de la SED {s['sed']}"}
    if punto is None:
        return None
    cerca = sorted((distancia_m(s['gps'], punto), s['sed'], i)
                   for i, s in enumerate(existentes) if s['gps'] is not None)
    if not cerca or cerca[0][0] > radio_m:
        return None
    d, _n, i = cerca[0]
    s = existentes[i]
    if s.get('kva') and _demanda_kva(fila) > float(s['kva']):
        # 042:RF-26: una carga que no cabe en el transformador de la SED cercana no es su ampliación.
        fila['_no_ampliacion'] = (f"a {d:.0f} m de la SED {s['sed']}, pero su demanda ({_demanda_kva(fila):,.0f} kVA) "
                                  f"pasa de su transformador ({float(s['kva']):,.0f} kVA): SED nueva (042:RF-26)")
        return None
    return {**s, 'distancia_m': d, 'criterio': f"a {d:.0f} m de la SED {s['sed']}"}


def _troncales(alims: Alimentadores):
    """Alimentador → (red, tramos de su troncal, líneas por nombre), calculado una vez.

    ``None`` si no hay ``ElmFeeder`` o no dice su cabecera: sin ellos no hay troncal, y la
    carga va a la barra más cercana, como antes de la spec 016.
    """
    cache: dict[str, tuple | None] = {}

    def de(f: str):
        if f not in cache:
            elm = alims.elm.get(f)
            cabecera = cabecera_de(elm) if elm is not None else None
            if cabecera is None:
                cache[f] = None
            else:
                red = leer_red(elm, cabecera)
                lineas = {ln.loc_name: ln for ln in elm.GetObjs('ElmLne')}
                # 016:RF-78 (cambia RF-45): cualquier tramo de media, no solo la troncal.
                # Con solo la troncal, IC_11, IC_12, IC_15 e IC_17 de TA295 caían en el
                # mismo punto de SEC_1091_815724, a 5-7 km de sus coordenadas (usuario,
                # 2026-10-15: «ubicadas de acuerdo a su punto de coordenada»).
                # Ni el enlace entre alimentadores (016, normalmente abierto): IC_13 caía en
                # Enlace_TA295_IN191, a 720 m de su punto (2026-10-15).
                # 016:RF-78: solo las líneas que son tramos de la red leída, con sus dos
                # extremos en barras del alimentador (RF-2). En CA191_CHN192 (2026-11-13) el
                # ElmFeeder traía SEC_1091_315216 con un extremo fuera, y aplicar las cargas
                # acababa con «KeyError: 'SEC_1091_315216'».
                en_red = red.por_nombre()
                # 025:RF-87: ni la línea de conexión de otra carga nueva (LNE_…): es de su variación y, con ella
                # apagada, no tiene barras. Nasca (2026-12-03) partía LNE_PREDIO_MINERA_DEL_NORTE_E_I_R_L_ y
                # aplicar las cargas acababa con «el tramo … no tiene barras en sus extremos».
                tramos = tuple(n for n in sorted(lineas)
                               if n in en_red
                               and not int(getattr(lineas[n], 'outserv', 0) or 0)
                               and not n.startswith(('Enlace_', 'LNE_')))
                cache[f] = (red, tramos, lineas)
        return cache[f]
    return de


def fases_de_barra(barra) -> int:
    """Las fases que lleva una barra del proyecto (054:RF-3)."""
    from convertersmartgrid.dominio.comprobacion_fases import fases_de_phtech

    return fases_de_phtech(getattr(barra, 'phtech', 0))


def es_trifasica(barra) -> bool:
    """Si la barra lleva las tres fases, con neutro o sin él (054:RF-10)."""
    return fases_de_barra(barra) >= 3


def fases_de_tipo(tipo, atributo: str) -> int:
    """Las fases de un tipo de línea (``nlnph``) o de transformador (``nt2ph``); tres si no lo dice."""
    return int(getattr(tipo, atributo, 3) or 3)


def fases_en_el_punto(barra, conexion: dict | None) -> int:
    """Las fases donde se engancharía la SED: las de la barra o, si parte un tramo, las de ese tramo (081:RF-67).

    El tramo que se parte puede llevar menos fases que el extremo que se tomó de referencia: un ramal
    monofásico que sale de una barra trifásica. Mirando solo la barra, la SED trifásica caía sobre la
    barra nueva del ramal, que DIgSILENT rechaza como el resto de esta clase de fallos.
    """
    if conexion is not None:
        return fases_de_tipo(getattr(conexion['linea'], 'typ_id', None), 'nlnph')
    return fases_de_barra(barra)


def ubicar_sed_nueva(sed: str, barra, fases_punto: int, cercanas: list, punto):
    """Con el contrato común (081:RF-8, RF-9), ``(barra, distancia, ubicación)`` de una SED nueva.

    La barra compatible más cercana y, sin ninguna, la pedida con sus fases: nunca se rechaza. Las
    barras de media internas de una SED solo cuentan si no hay otras (004:RF-48).
    """
    from convertersmartgrid.dominio.comprobacion_fases import Barra as BarraFases
    from convertersmartgrid.dominio.comprobacion_fases import ubicar_nuevo

    lista = ([c for c in cercanas if not c[2]] or list(cercanas)) if punto is not None else []
    opciones = {b.loc_name: (b, distancia_m(pos, punto)) for b, pos, _interna in lista}
    u = ubicar_nuevo('SED', sed, 3, BarraFases(barra.loc_name, fases_punto),
                     [(BarraFases(n, fases_de_barra(b)), d) for n, (b, d) in opciones.items()])
    destino, distancia = opciones[u.barra] if u.reubicado else (barra, None)
    return destino, distancia, u


def cifras_de_sed_adaptada(fila: dict, kv: float, n: int) -> str:
    """Lo que supone dejar la SED con ``n`` fases (081:RF-66): su potencia y la corriente de más."""
    from convertersmartgrid.dominio.comprobacion_fases import corriente_por_fase_a

    kw, kvar = float(fila.get('kw') or 0.0), float(fila.get('kvar') or 0.0)
    kva = float(fila.get('kva_instalado') or 0.0) or math.hypot(kw, kvar)
    con_n, con_tres = corriente_por_fase_a(kva, kv, n), corriente_por_fase_a(kva, kv, 3)
    corriente = '' if con_n is None else f'; a {kv:g} kV, {con_n:.1f} A por fase frente a {con_tres:.1f} A con tres'
    return f'{kva:g} kVA, {kw:g} kW y {kvar:g} kvar en {cuenta(n, "fase", "fases")}{corriente}.'


def cifras_de_banco(kvar: float, kv: float, n: int) -> str:
    """Lo que supone dejar un banco nuevo con ``n`` fases (081:RF-68)."""
    from convertersmartgrid.dominio.comprobacion_fases import corriente_por_fase_a

    corriente = corriente_por_fase_a(kvar, kv, n)
    a_tension = f' a {kv:g} kV' if kv else ''
    return (f'{kvar:g} kvar{a_tension} en {cuenta(n, "fase", "fases")}'
            + ('' if corriente is None else f', {corriente:.1f} A por fase') + '.')


def poner_fases(n: int, *barras) -> None:
    """Las barras nuevas con ``n`` fases; una trifásica queda como la deja DIgSILENT (054:RF-3)."""
    if n < 3:
        from convertersmartgrid.adaptadores.dgs import PHTECH_POR_FASES

        for barra in barras:
            if barra is not None:
                barra.phtech = PHTECH_POR_FASES[n]


def adaptar_banco(banco, n: int) -> None:
    """Un banco nuevo con ``n`` fases (081:RF-68): ``ctech`` e ``ilcph``, como los escribe el DGS.

    Sin esto el aviso decía «con las fases de esa barra» y el banco seguía trifásico, que es justo lo
    que deja a DIgSILENT sin flujo en todo el proyecto.
    """
    if n < 3:
        from convertersmartgrid.dominio.comprobacion_fases import LETRAS_POR_FASES
        from convertersmartgrid.adaptadores.dgs import _capacitor_technology

        banco.ctech, banco.ilcph = _capacitor_technology(LETRAS_POR_FASES[n])


def tipo_de_linea_con_fases(proyecto, typ_folder, tipo, n: int):
    """``(tipo, nuevo)``: el tipo con ``n`` fases, para la línea de enlace de una SED nueva (081:RF-65).

    El tipo elegido sale de la red y puede tener otras fases que la SED: una línea trifásica en una
    barra de una fase para todo el proyecto. Se copia para no arrastrar a las líneas que ya lo usan,
    con el nombre de las variantes del DGS (``_1F``, 054:RF-2), y se reutiliza si ya está.
    """
    if tipo is None or fases_de_tipo(tipo, 'nlnph') == n:
        return tipo, False
    base = re.sub(r'_[12]F$', '', tipo.loc_name)
    propio = nombre_pf(f'{base[:MAX_NOMBRE - 3]}_{n}F')
    con_fases = {t.loc_name: t for t in proyecto.GetContents('*.TypLne', 1) if fases_de_tipo(t, 'nlnph') == n}
    for nombre in ((base, propio) if n == 3 else (propio,)):
        if nombre in con_fases:
            return con_fases[nombre], False
    copia = typ_folder.AddCopy(tipo, propio)
    copia.nlnph, copia.nneutral = n, 0
    return copia, True


def resolver_nuevas(alims: Alimentadores, proyecto, nuevas: list[dict], ya: dict | None = None,
                    minima_m: float | None = None, repetidas: list[dict] | None = None,
                    tope_m: float | None = None, rechazadas: list[dict] | None = None,
                    filas_del_libro: list[dict] | None = None):
    """Cada carga nueva → cómo se conecta, o el motivo para no crearla. Solo lectura.

    Devuelve (resueltas por alimentador, no creadas, avisos). Solo se buscan barras en
    los alimentadores marcados (spec 007, RF-25). Una fila cuyo alimentador (TRONCAL) no
    está marcado no se crea (RF-29): el libro de planificación trae las cargas de todos
    los alimentadores, y con SI293 marcado se colgaban de su barra más cercana las 27 de
    otros alimentadores, una a 216 km (2026-10-13). Sin alimentador en la fila, el más
    cercano entre los marcados (RF-36).

    Spec 016: la carga con coordenadas y sin barra va al punto más cercano de la troncal
    (016:RF-45), no a la barra existente más cercana: en SI293 esa barra era el nodo de una
    SED, que solo tenía su seccionador (007:RF-39). Si el punto cae dentro de un tramo, la
    carga lo parte al crearse, en su variación (RF-46); a menos de ``minima_m`` de una
    barra, se engancha en ella (RF-20).
    """
    tipos = {t.loc_name: t for t in proyecto.GetContents('*.TypLne', 1)}
    troncales = _troncales(alims)
    sin_troncal_gps: set[str] = set()
    existentes = {o.loc_name for f in alims.elegidos for clase in ('ElmLod', 'ElmSubstat')
                  for o in alims.objetos(f, clase)}
    barras = {f: alims.objetos(f, 'ElmTerm') for f in alims.elegidos}
    # RF-48: por cercanía solo barras de media, y a igual distancia la de la red antes que
    # la barra MT interna de una SED, que en un proyecto convertido tiene el mismo GPS.
    cercanas = {f: [(b, pos, _en_sed(b)) for b in barras[f] if _de_media(b)
                    for pos in [gps_de(b)] if pos is not None] for f in alims.elegidos}
    resueltas = {f: [] for f in alims.elegidos}
    no_creadas, avisos = [], []
    # 004:RF-75, RF-79: la zona de cada alimentador con sus barras de media de la red (no las internas de una SED, que
    # repiten el GPS de su nodo), una vez por alimentador; ``tope_m`` es el del perfil, que manda sobre el radio.
    zonas: dict[str, object] = {}

    def _zona(f):
        if f not in zonas:
            zonas[f] = zona_del_alimentador(f, [(b.loc_name, pos[0], pos[1]) for b, pos, interna in cercanas.get(f, [])
                                                if not interna], tope_m, 'barras de media de DIgSILENT')
        return zonas[f]
    # RF-28: un alimentador sin barras con GPS se dice una vez, no carga por carga.
    sin_gps = {f for f in alims.elegidos if not cercanas[f]}
    avisados = set()
    # El libro escribe la TRONCAL a mano: «si293 » es SI293.
    marcados = {str(f).strip().upper(): f for f in alims.elegidos}
    de_otros: dict[str, int] = {}
    indice = (ya or {}).get('indice') or {}
    sed_de = sed_existentes(alims, ya)                   # 040:RF-3, una vez por trabajo
    vistas: dict[str, list[tuple[tuple[float, float], str, dict]]] = {}   # 040:RF-1
    # 099:RF-1 a RF-4: el mismo cliente dos veces en el mismo alimentador del libro, por su nombre o por su punto:
    # cuenta la última fila. CH_20 y CH_23 (Tierra Larga, CA191) estaban a 2,6 km y se creaban las dos.
    from convertersmartgrid.aplicacion.cargas_pf import duplicadas_por_cliente
    superadas = duplicadas_por_cliente(nuevas, RADIO_DUPLICADA_M)                    # 099:RF-14
    # 030:RF-31: las partes anuales de cada fila del libro, por su grupo, para no tomar una por ampliación de otra.
    hermanas_de: dict[str, set[str]] = {}
    for x in nuevas:
        if x.get('parte'):
            hermanas_de.setdefault(str(x.get('grupo_partes') or ''), set()).add(nombre_pf(x['sed']))
    # 099:RF-8: las repetidas que la web ya quitó del plan no llegan como filas; solo se borra lo que se creó para ellas.
    previas = [r for r in repetidas or [] if r.get('sed') not in {f['sed'] for f in nuevas}]
    superadas.update({r['sed']: r.get('cuenta') or '' for r in previas})
    if ya is not None:
        # 099:RF-11: una variación, una fila. La carga cuyo nombre entero es el de una fila es de esa fila, y la variación
        # que una fila reemplaza no la reutiliza otra: en NA205 (Nasca, 2026-12-03) una carga quedó activa dos veces.
        ya['exactas'] = {(f, nombre_pf(x['sed'])) for x in nuevas for f in alims.elegidos
                         if (f, nombre_pf(x['sed'])) in indice}
        ya['reemplazadas'] = set()                       # de este envío: una segunda pasada empieza de cero
        ya['tomadas'] = set()                            # las que reutiliza una fila de este envío
    # 099:RF-13: lo que el libro ya no trae en los alimentadores marcados sale del bloque, antes de las filas: así
    # ninguna fila reutiliza la variación que se retira.
    for x in fuera_del_libro(indice, list(alims.elegidos), filas_del_libro or []):
        no_creadas.append(x)
        avisos.append(f"{x['sed']} ({x['alimentador']}): {x['motivo']} ({', '.join(x['eliminar'])}).")
        if ya is not None:
            ya['reemplazadas'].update(x['eliminar'])
    # 004:RF-121: la carga creada antes para una fila que ahora la web rechaza por su ubicación no se queda activa en
    # «Con proyecto». Nasca (2026-12-03): la ampliación creada a 55 km seguía en su variación tras corregir el libro.
    # Solo por su nombre: su punto es justo lo que está mal.
    for r in rechazadas or []:
        if r.get('sed') in {f['sed'] for f in nuevas}:
            continue
        suyo = str(r.get('alimentador') or '').strip().upper()
        donde = [marcados[suyo]] if suyo in marcados else list(alims.elegidos)
        halladas = entradas_del_indice(indice, donde, nombre_pf(r['sed']), (ya or {}).get('exactas') or frozenset())
        variaciones = sorted({v for d in halladas for v in d['variaciones']})
        if variaciones:
            no_creadas.append({'sed': r['sed'], 'alimentador': r.get('alimentador'), 'rechazada': True,
                               'motivo': r.get('mensaje') or 'su ubicación se rechazó', 'eliminar': variaciones})
    for fila in previas + list(nuevas):
        sed = fila['sed']
        if sed in superadas:
            vigente = superadas[sed]
            suyo = str(fila.get('alimentador') or '').strip()
            dup = {'sed': sed, 'alimentador': suyo or None, 'duplicada_de': vigente,
                   'motivo': f'el mismo cliente que {vigente}, posterior en el libro: cuenta {vigente}'}
            halladas, _criterio = creadas_de_la_fila(fila, list(alims.elegidos), indice, ya)
            variaciones = sorted({v for d in halladas for v in d['variaciones']})
            if variaciones:
                dup['eliminar'] = variaciones                              # 040:RF-6, 099:RF-5
            no_creadas.append(dup)
            avisos.append(f'{sed}: el mismo cliente que {vigente} en el libro ({suyo or "sin alimentador"}); '
                          f'cuenta {vigente}, la última fila, y {sed} no se crea.')
            continue
        candidatos = list(alims.elegidos)
        suyo = str(fila.get('alimentador') or '').strip()
        if suyo:
            if suyo.upper() not in marcados:
                de_otros[suyo] = de_otros.get(suyo, 0) + 1
                no_creadas.append({'sed': sed, 'motivo': f'el libro la da en {suyo}, que no está '
                                                         'entre los alimentadores marcados'})
                continue
            candidatos = [marcados[suyo.upper()]]
        punto_fila = (float(fila['lat']), float(fila['lon'])) if fila.get('lat') is not None else None
        # 004:RF-75: sin la geografía de la red convertida la web no midió el punto; se mide aquí, con las barras de
        # media con GPS del alimentador, antes de crear ni conectar nada. SE0001 (PA297, 2026-11-12) se conectó desde
        # cerca del Polo Sur con una línea de miles de km.
        # Solo con su TRONCAL: sin ella manda 007:RF-31 (la barra más cercana de los marcados, sin umbral).
        zona = _zona(candidatos[0]) if suyo else None
        if punto_fila is not None and zona is not None and not fila.get('ubicacion'):
            u = verificar_ubicacion(fila, zona)
            if u['fuera']:
                no_creadas.append({'sed': sed, 'alimentador': candidatos[0], 'motivo': u['mensaje'], 'ubicacion': u})
                avisos.append(u['mensaje'])
                continue
            fila = {**fila, 'ubicacion': u}
        nombre = nombre_pf(sed)
        entrada = next(iter(entradas_del_indice(indice, candidatos, nombre, (ya or {}).get('exactas') or frozenset())),
                       None)
        # 040:RF-1, RF-2: el mismo punto en el mismo alimentador del libro es la misma carga
        # («Fundo Luciana» y «SU Fundo Luciana…» en NA293); en otro alimentador, no.
        clave = suyo.upper()
        # 040:RF-16: la ampliación que la web movió al punto de su cliente no es duplicada de él por el punto.
        de_quien = (fila.get('ampliacion') or {}).get('de')
        # 099:RF-14: a 25 m o menos en su alimentador es duplicada, salvo un incremento de potencia (van las dos).
        # 030:RF-31: las otras partes anuales de su fila van en el mismo punto y no son su duplicada.
        primera = next((n for p, n, otra in vistas.get(clave, [])
                        if punto_fila is not None and distancia_m(p, punto_fila) <= RADIO_DUPLICADA_M
                        and n != de_quien and not es_incremento(fila) and not es_incremento(otra)
                        and not partes_de_la_misma_fila(fila, otra)), None)
        if primera is not None:
            dup = {'sed': sed, 'alimentador': suyo or None, 'duplicada_de': primera,
                   'motivo': f'duplicada de {primera}: mismo alimentador y mismo punto en el libro'}
            # 099:RF-11: solo las variaciones de esta fila; la que reutiliza la primera es suya y no se borra.
            propias, _criterio = creadas_de_la_fila(fila, candidatos, indice, ya)
            propias_v = sorted({v for d in propias for v in d['variaciones']} - set((ya or {}).get('tomadas') or ()))
            if propias_v:
                dup['eliminar'] = propias_v                                # 040:RF-6
            no_creadas.append(dup)
            avisos.append(f'{sed}: duplicada de {primera} en el libro (mismo alimentador y mismo '
                          'punto); no se crea.')
            continue
        if punto_fila is not None:
            vistas.setdefault(clave, []).append((punto_fila, sed, fila))
        # 040:RF-3, RF-4: la ampliación de un cliente existente no es duplicada ni SED nueva.
        # Una fila que se llama igual que una SED es esa SED, y sigue 004:RF-15.
        amp = None
        # 030:RF-31: una parte anual no es ampliación de la SED de otra parte de su fila (ya creada en una retoma).
        hermanas = hermanas_de.get(str(fila.get('grupo_partes') or ''), set()) - {sed} if fila.get('parte') else set()
        # 040:RF-19 (PE104 de Chincha, 2026-12-13): la SED que la propia fila creó antes como SED nueva no es la de un
        # cliente existente. Se tomaba por ella (a 0 m, con su mismo nombre): la carga pasaba a «ampliación», su
        # variación se borraba por «creada antes como SED nueva» y la ampliación no podía colgarse de la barra que se
        # acababa de borrar; cada retoma la perdía y la volvía a crear (15:14, 18:29, 20:30). Una SED de la red con el
        # mismo nombre que la fila no es su ampliación: o la creó esta fila, o es la propia SED y la reconoce ``ya_creada``.
        hermanas = set(hermanas) | {nombre}
        for f in (candidatos if sed not in existentes else []):
            a = ampliacion_de(fila, [s for s in sed_de[f] if s['sed'] not in hermanas] if hermanas else sed_de[f])
            if a is not None and (amp is None or (a['distancia_m'] or 0.0) < (amp[1]['distancia_m'] or 0.0)):
                amp = (f, a)
        if amp is None and fila.get('_no_ampliacion'):
            avisos.append(f"{sed}: {fila.pop('_no_ampliacion')}.")
        if amp is not None:
            feeder, a = amp
            con_sed = sorted(entrada['con_sed']) if entrada else []
            como_amp = sorted(set(entrada['variaciones']) - set(con_sed)) if entrada else []
            if como_amp:
                ya_amp = {'sed': sed, 'variacion': como_amp[0], 'reutilizada': True,
                          'motivo': f"ampliación de {a['sed']} ya creada en la variación {como_amp[0]}: "
                                    'se reutiliza, activa en «Con proyecto»'}
                if como_amp[1:] + con_sed:
                    ya_amp['eliminar'] = como_amp[1:] + con_sed
                no_creadas.append(ya_amp)
                continue
            if a['barra'] is None:
                no_creadas.append({'sed': sed, 'motivo': f"ampliación de {a['sed']} ({a['criterio']}), "
                                                         'pero su carga no está conectada a una barra'})
                continue
            bt = a['barra']
            resueltas[feeder].append({
                'fila': fila, 'barra': bt, 'distancia_m': a['distancia_m'],
                'criterio': f"ampliación de {a['sed']}: {a['criterio']}", 'partir': None, 'nota': None,
                'tipo': None, 'origen_tipo': '', 'tension_mt_kv': None,
                'tension_bt_kv': float(getattr(bt, 'uknom', 0) or 0), 'red': None, 'frecuencia_hz': 0.0,
                'ampliacion': {'sed': a['sed'], 'barra': bt.loc_name, 'carga': a['carga'],
                               'criterio': a['criterio'], 'distancia_m': a['distancia_m']},
                'eliminar': con_sed,
            })
            avisos.append(f"{sed}: ampliación de la SED {a['sed']} ({a['criterio']}); no se crea "
                          f'SED: su carga va a la barra de baja {bt.loc_name}.')
            existentes.add(sed)
            continue
        # 004:RF-76, RF-77: la ya creada se reutiliza solo si es la misma; si cambió, se reemplaza.
        reemplazo = reemplazo_de(fila, candidatos, ya)
        if reemplazo is not None:
            avisos.append(reemplazo['aviso'])
            if ya is not None:                                                  # 004:RF-77
                # En ``ya``, el del trabajo: la fila puede ser una copia (la de su ubicación, 004:RF-73).
                ya.setdefault('en_digsilent', []).append({**reemplazo['existente'], 'sed': sed})
                ya.setdefault('reemplazadas', set()).update(reemplazo['variaciones'])      # 099:RF-11
        repetida = None if reemplazo is not None else ya_creada(fila, candidatos, existentes, ya)
        if repetida is not None:
            no_creadas.append(repetida[0])
            avisos += repetida[1]
            continue
        punto = (fila['lat'], fila['lon']) if fila.get('lat') is not None else None
        eleccion = None
        sobre_barra = ''
        if fila.get('barra'):
            halladas = [(f, b) for f in candidatos for b in barras[f] if b.loc_name == fila['barra']]
            if len(halladas) > 1:
                por_hoja = [h for h in halladas if h[0] == fila.get('hoja')]
                halladas = por_hoja if len(por_hoja) == 1 else halladas
            if len(halladas) != 1:
                motivo = (f"la barra {fila['barra']} no está en los alimentadores elegidos" if not halladas
                          else f"la barra {fila['barra']} está en varios alimentadores")
                # RF-50: un libro de planificación llama «BARRA» a la de la subestación, no
                # a una barra del proyecto (SI293, 2026-10-12); con coordenadas, se ubica por ellas.
                if punto is None:
                    no_creadas.append({'sed': sed, 'motivo': motivo})
                    continue
                sobre_barra = f'{motivo}: se ubica por sus coordenadas (RF-50)'
            else:
                feeder, barra = halladas[0]
                pos = gps_de(barra)
                dist = distancia_m(pos, punto) if (pos and punto) else None
                eleccion = (feeder, barra, dist, 'barra indicada')
        conexion = None
        if eleccion is None and punto is not None:
            mejor = None
            clave_mejor = None
            for f in candidatos:
                t = troncales(f)
                if t is not None:                                       # 016:RF-45
                    c = punto_en_troncal(t[0], t[1], punto, minima_m)
                    if c is None:
                        sin_troncal_gps.add(f)
                        continue
                    clave = (c.distancia_m, False, f, c.tramo)
                    if clave_mejor is None or clave < clave_mejor:
                        mejor, clave_mejor = (f, c), clave
                    continue
                for b, pos, interna in cercanas[f]:
                    d = distancia_m(pos, punto)
                    clave = (d, interna, f, b.loc_name)
                    if clave_mejor is None or clave < clave_mejor:
                        mejor, clave_mejor = (f, b, d), clave
            if mejor is None:
                nuevos = sorted((set(candidatos) & sin_gps | set(candidatos) & sin_troncal_gps) - avisados)
                if nuevos:
                    avisos.append(f"Ninguna barra de media ni tramo de la troncal de {', '.join(nuevos)} tiene "
                                  'coordenadas en DIgSILENT: no se conecta por coordenadas ninguna carga '
                                  'suya.')
                    avisados.update(nuevos)
                no_creadas.append({'sed': sed, 'motivo': 'ninguna barra de los alimentadores tiene GPS'})
                continue
            if len(mejor) == 2:
                f, conexion = mejor
                _red, _tramos, lineas = troncales(f)
                tramo = _red.por_nombre()[conexion.tramo]
                extremo = conexion.barra or tramo.desde
                barra_ref = next((b for b in barras[f] if b.loc_name == extremo), None)
                if barra_ref is None:
                    barra_ref = next(b for b in barras[f] if b.loc_name in (tramo.desde, tramo.hasta))
                criterio = ('barra de la troncal más cercana' if conexion.barra
                            else 'punto de la troncal más cercano')
                eleccion = (f, barra_ref, conexion.distancia_m, criterio)
                if conexion.barra:
                    conexion = None                       # se engancha en la barra, sin partir
                else:
                    conexion = {'linea': lineas[conexion.tramo], 'tramo': conexion.tramo,
                                'fraccion': conexion.fraccion, 'gps': conexion.gps}
            else:
                eleccion = (*mejor, 'barra más cercana por GPS')
        elif eleccion is None:
            no_creadas.append({'sed': sed, 'motivo': 'sin barra ni coordenadas'})
            continue
        feeder, barra, dist, criterio = eleccion
        fases_sed = 3
        fases_punto = fases_en_el_punto(barra, conexion)
        if fases_punto < 3:
            # 054:RF-10: una SED trifásica en un ramal de dos fases dejaba sin flujo todo el proyecto. Sin
            # barra trifásica no se creaba y la carga se perdía; ahora se adapta (081:RF-64, cambia 054:RF-10).
            pedida = barra.loc_name
            barra, otra_dist, ubicacion = ubicar_sed_nueva(sed, barra, fases_punto, cercanas[feeder], punto)
            if ubicacion.reubicado:
                dist, conexion = otra_dist, None
                criterio = f'barra trifásica más cercana: {pedida} lleva {cuenta(fases_punto, "fase", "fases")}'
                avisos.append(ubicacion.nota)
            else:
                fases_sed = ubicacion.n
                criterio = f'{criterio}; adaptada a {cuenta(fases_sed, "fase", "fases")}'
                avisos.append(f"{ubicacion.nota} "
                              f"{cifras_de_sed_adaptada(fila, float(getattr(barra, 'uknom', 0) or 0), fases_sed)}")
        tipo, origen_tipo = None, ''
        if con_cable(dist):                        # hace falta una línea de enlace (RF-88)
            if fila.get('tipo_linea') and fila['tipo_linea'] in tipos:
                tipo, origen_tipo = tipos[fila['tipo_linea']], 'de la fila'
            elif conexion is not None:
                tipo, origen_tipo = getattr(conexion['linea'], 'typ_id', None), 'del tramo que se parte'
            else:
                tipo, origen_tipo = _tipo_de_barra(barra), 'de la red'
            if tipo is None:
                # RF-39: SI293, 2026-10-13: la barra más cercana a «SU Fundo El Eden» era el
                # nodo de una SED sin línea propia (solo su seccionador) y la única carga del
                # libro para SI293 no se creó. Se toma el tipo más usado del alimentador.
                tipo = _tipo_del_alimentador(alims, feeder, barra)
                origen_tipo = 'el más usado del alimentador' if tipo is not None else ''
            if tipo is None:
                no_creadas.append({'sed': sed, 'motivo': f'ninguna línea llega a {barra.loc_name} y '
                                                         'la fila no da un tipo de línea del proyecto'})
                continue
        bt = fila.get('tension_bt_kv') or _tension_bt(alims, feeder)
        if not bt:
            no_creadas.append({'sed': sed, 'motivo': 'sin tensión de baja: ni en la fila ni en '
                                                     'los transformadores del alimentador'})
            continue
        red = _red_de(barra)
        zona_f = _zona(feeder)
        radio = zona_f.radio_m if zona_f is not None else (fila.get('ubicacion') or {}).get('radio_m')
        if con_cable(dist) and dist is not None and radio and dist > FRACCION_LINEA_LARGA * radio:
            # 004:RF-79: una línea de conexión de la mitad del alimentador o más casi siempre es una coordenada mal
            # escrita.
            avisos.append(f'{sed}: su línea de conexión mide {distancia_es(dist)}, más que la mitad del radio de '
                          f'{feeder} ({distancia_es(radio)}): revise su ubicación.')
        resueltas[feeder].append({
            'fila': fila, 'barra': barra, 'distancia_m': dist, 'criterio': criterio,
            'partir': conexion,
            'nota': sobre_barra or None,
            'tipo': tipo, 'origen_tipo': origen_tipo,
            'tension_mt_kv': float(getattr(barra, 'uknom', 0) or 0),
            'tension_bt_kv': float(bt), 'red': red,
            'frecuencia_hz': float(getattr(red, 'frnom', 0) or 0) if red is not None else 0.0,
            'fases': fases_sed,
            'radio_m': round(radio, 1) if radio else None,                        # 004:RF-79
            # 004:RF-76: la variación de la carga anterior se elimina antes de crear la nueva (040:RF-6).
            'eliminar': list(reemplazo['variaciones']) if reemplazo else [],
            'reemplaza': {k: reemplazo[k] for k in ('variaciones', 'cambios')} if reemplazo else None,
        })
        existentes.add(sed)
    # 016:RF-47 (cambia con RF-77): dos cargas en el mismo tramo lo parten una tras otra;
    # la segunda parte el trozo que dejó la primera, con su variación activa.
    for f, lista in resueltas.items():
        por_tramo: dict[str, list[str]] = {}
        for r in lista:
            if r['partir']:
                por_tramo.setdefault(r['partir']['tramo'], []).append(r['fila']['sed'])
        for tramo, seds in sorted(por_tramo.items()):
            if len(seds) > 1:
                avisos.append(f"{', '.join(seds)} caen en el mismo tramo {tramo}: la primera lo "
                              'parte y las demás se conectan en un extremo existente del tramo, '
                              'cada una independiente.')
    if de_otros:
        total = sum(de_otros.values())
        detalle = ', '.join(f'{f} ({n})' for f, n in sorted(de_otros.items()))
        avisos.append(f'{cuenta(total, "carga nueva", "cargas nuevas")} del libro {plural(total, "es", "son")} de '
                      f'alimentadores no marcados ({detalle}): {plural(total, "no se crea", "no se crean")}.')
    return resueltas, no_creadas, avisos


def _tipo_trafo(alims, feeder, typ_folder, kva: float, mt: float, bt: float, frecuencia: float, n: int = 3):
    """Tipo de transformador: el del alimentador que ya coincide o uno hecho a su imagen.

    Antes se creaba un ``TypTr2`` por SED con uk 4 % y Dyn5 fijos. Ahora se reutiliza el
    que tenga la misma potencia, tensiones y fases (081:RF-69: con fases reales, una SED
    monofásica de 100 kVA daría su tipo a una trifásica de 100 kVA); si no, se copia la
    impedancia del más parecido y, si tiene sus fases, el grupo de conexión. Con menos de
    tres fases, alta y baja en D, como 054:RF-4 midió en DIgSILENT.
    """
    strn = kva / 1000.0
    tipos = [getattr(tr, 'typ_id', None) for tr in alims.objetos(feeder, 'ElmTr2')]
    tipos = [t for t in tipos if t is not None]
    iguales = [t for t in tipos if fases_de_tipo(t, 'nt2ph') == n]
    for t in iguales:
        if (abs(float(t.strn) - strn) < 1e-9 and abs(float(t.utrn_h) - mt) < 1e-6
                and abs(float(t.utrn_l) - bt) < 1e-6):
            return t, False, ''
    modelo = min(iguales or tipos, key=lambda t: abs(float(t.strn) - strn), default=None)
    nombre = nombre_pf(f'TR_{kva:g}kVA_{mt:g}_{bt:g}kV' + (f'_{n}F' if n < 3 else ''))
    ya = [t for t in typ_folder.GetContents('*.TypTr2') if t.loc_name == nombre]
    if ya:
        return ya[0], False, ''
    nuevo = typ_folder.CreateObject('TypTr2', nombre)
    nuevo.nt2ph, nuevo.strn, nuevo.utrn_h, nuevo.utrn_l = n, strn, mt, bt
    if frecuencia:
        nuevo.frnom = frecuencia
    aviso = ''
    grupo = ('D', 'YN', 5) if n == 3 else ('D', 'D', 0)
    if modelo is not None:
        escala = strn / float(modelo.strn) if float(modelo.strn) else 1.0
        nuevo.uktr = getattr(modelo, 'uktr')
        if fases_de_tipo(modelo, 'nt2ph') == n:
            grupo = tuple(getattr(modelo, attr) for attr in ('tr2cn_h', 'tr2cn_l', 'nt2ag'))
        nuevo.tr2cn_h, nuevo.tr2cn_l, nuevo.nt2ag = grupo
        nuevo.pcutr = float(getattr(modelo, 'pcutr', 0) or 0) * escala
    else:
        nuevo.uktr = 4.0
        nuevo.tr2cn_h, nuevo.tr2cn_l, nuevo.nt2ag = grupo
        nuevo.pcutr = max(strn * 10.0, 0.1)
        aviso = (f'{nombre}: el alimentador no tiene transformadores de referencia; '
                 f'uk 4 % y {"Dyn5" if n == 3 else "Dd0"} típicos, revíselos')
    return nuevo, True, aviso


def con_cable(distancia_m: float | None) -> bool:
    """016:RF-88: cable hasta el punto de la carga solo a más de :data:`CABLE_MINIMO_M`."""
    return (distancia_m or 0.0) > CABLE_MINIMO_M


def crear_ampliacion(feeder, r) -> dict:
    """La carga de una ampliación, en la barra de baja de su SED, en la etapa que graba (040:RF-4).

    Sin SED, transformador, línea ni barra: el cliente ya existe, y crear otra SED a su lado
    es lo que duplicaba a «Cesar Alberto Monge Marquez SE50324» en NA293 (2026-10-31). Se suma
    al cliente como una carga más de su SED, y no cambiando la potencia de la que tiene: esa es
    dato del escenario calibrado y no se podría activar y desactivar carga a carga (007:RF-12).
    """
    fila, barra, amp = r['fila'], r['barra'], r['ampliacion']
    sed = fila['sed']
    carga = amp['carga'].GetParent().CreateObject('ElmLod', nombre_pf(sed))
    carga.mode_inp, carga.i_sym, carga.outserv = 'PC', 0, 0
    escribir_carga(carga, float(fila['plini_mw']), float(fila['qlini_mvar']))
    cub = barra.CreateObject('StaCubic', nombre_pf(f'Cub_{sed}'))
    cub.obj_id, cub.obj_bus = carga, 0
    punto = gps_de(barra)
    if punto is not None:
        try:
            carga.GPSlat, carga.GPSlon = punto
        except Exception:  # noqa: BLE001, S110 - sin GPS la carga calcula igual
            pass
    return {
        'sed': sed, 'alimentador': feeder, 'barra': barra.loc_name, 'criterio': r['criterio'],
        'distancia_m': r['distancia_m'], 'tipo_linea': None, 'origen_tipo_linea': None,
        'tension_mt_kv': None, 'tension_bt_kv': r['tension_bt_kv'],
        'kva_instalado': fila['kva_instalado'], 'kw': fila['kw'], 'kvar': fila['kvar'],
        'tipo_trafo': None, 'tipo_trafo_nuevo': None, 'aviso': None,
        'error_relectura': error_relectura(carga, float(fila['plini_mw']), float(fila['qlini_mvar'])) or None,
        'dibujo': None, 'tramo_partido': None, 'cable': False,
        'ampliacion': {k: amp[k] for k in ('sed', 'barra', 'criterio', 'distancia_m')},
    }


def transformador_de_la_ampliacion(plan: dict, r: dict, creada: dict) -> dict:
    """Carga de la SED con la ampliación y, si pasa del umbral, el transformador de ficha (040:RF-5).

    Lo que consume su carga en «Sin proyecto» (lo escrito por su factor de escala, 015:RF-44)
    más el incremento de la fila. Se propone, no se cambia: el operador lo aplica desde la web
    como las SED sobrecargadas de la calibración (spec 020).
    """
    from convertersmartgrid.aplicacion.trafos_sed import sed_sobre_umbral

    # ``tools/ajuste_cabecera_pf.py`` importa este módulo: por eso no se importa arriba.
    try:
        import ajuste_cabecera_pf as ajuste
    except ImportError:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import ajuste_cabecera_pf as ajuste
    fichas_del_plan, potencia_efectiva = ajuste.fichas_del_plan, ajuste.potencia_efectiva
    proponer_transformadores, transformadores_de = ajuste.proponer_transformadores, ajuste.transformadores_de

    amp = r['ampliacion']
    p, q = potencia_efectiva(amp['carga'])
    kva_carga = math.hypot(p + float(creada['kw'] or 0.0), q + float(creada['kvar'] or 0.0))
    trs = transformadores_de(amp['carga'])
    kva = sum(t['kva'] * t['unidades'] for t in trs)
    fichas, motivo = fichas_del_plan(plan)
    umbral = float(fichas['umbral_carga_pct']) if fichas else 100.0
    out = {'kva_sed': kva or None, 'kva_carga': kva_carga, 'umbral_carga_pct': umbral,
           'carga_pct': 100.0 * kva_carga / kva if kva else None, 'propuesta': None}
    sobre = sed_sobre_umbral({amp['sed']: kva_carga}, {amp['sed']: kva}, umbral)
    if sobre:
        proponer_transformadores(sobre, {amp['sed']: amp['carga']}, fichas, motivo)
        out['propuesta'] = sobre[0]['propuesta']
    return out


def transformador_de_ficha(plan: dict | None, fila: dict, mt: float, fases: int) -> tuple[dict | None, str]:
    """El transformador de una carga nueva con la ficha del perfil (004:RF-68, RF-69).

    En PE192 (2026-11-06) el Vivero Los Viñeros pedía 245,5 kVA y, sin kVA en el libro, la
    serie R10 al 100 % le dio 250 kVA: DIgSILENT lo midió al 102,9 % y el informe pidió «obras
    adicionales» por un transformador del cliente. Con fichas manda la regla de las SED
    sobrecargadas (020:RF-6, RF-7): la menor potencia con la máxima en el umbral del perfil.
    Con el kVA del libro, su ficha si la tabla la tiene. Devuelve la propuesta (o ``None``) y
    el motivo de no tenerla.
    """
    from convertersmartgrid.aplicacion.trafos_sed import proponer, tabla_para

    if fases < 3:
        return None, 'las fichas del perfil son de transformadores trifásicos'
    try:
        import ajuste_cabecera_pf as ajuste
    except ImportError:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import ajuste_cabecera_pf as ajuste
    fichas, motivo = ajuste.fichas_del_plan(plan or {})
    if fichas is None:
        return None, motivo or 'el perfil de empresa no trae fichas de transformadores'
    kva_libro = float(fila.get('kva_instalado') or 0.0)
    sin_cabida = (kva_libro > 0 and math.hypot(float(fila['kw'] or 0.0), float(fila['kvar'] or 0.0))
                  > kva_libro * float(fichas['umbral_carga_pct']) / 100.0)
    if fila.get('kva_deducido') or sin_cabida:
        # 004:RF-150: el kVA del libro que no lleva la demanda de la carga no se usa: se dimensiona como sin él. Chincha
        # (2026-12-14): las cargas nuevas llegaban con 630 kVA para 6,9 MW (Harduk, TM102), 1,75 MW (Herrajes, TM105) y
        # 1,05 MW (Buganvilla, CA101); con el transformador al 1100 % «Con proyecto» no convergía con ninguna obra.
        # Aclaración de 004:RF-68: DIgSILENT mide la cargabilidad por corriente; elegidos al 80 % a la
        # nominal, en PE192 quedaron al 83,5 % y al 81,3 % con la baja a 0,96 p.u. Se cuenta a la mínima.
        u_min = float((plan or {}).get('tension_min_pu') or 1.0)
        demanda = math.hypot(float(fila['kw'] or 0.0), float(fila['kvar'] or 0.0)) / max(u_min, 0.5)
        p = proponer(demanda, mt, fichas['tablas'], float(fichas['umbral_carga_pct']))
        return (p, '') if p['kva'] is not None else (None, p['motivo'])
    tabla = tabla_para(fichas['tablas'], mt)
    kva = float(fila['kva_instalado'])
    clave = int(kva) if kva.is_integer() else kva
    if tabla is None or clave not in tabla['fichas']:
        return None, f'las fichas del perfil no tienen {kva:g} kVA a {mt:g} kV'
    po, pc, io, uk = tabla['fichas'][clave]
    demanda = math.hypot(float(fila['kw'] or 0.0), float(fila['kvar'] or 0.0))
    return ({'kva': clave, 'unidades': 1, 'po_w': po, 'pc_w': pc, 'io_pct': io, 'uk_pct': uk,
             'norma': tabla['norma'], 'codigo': tabla['codigo'],
             'carga_pct_prevista': 100.0 * demanda / kva}, '')


def _tipo_de_ficha(typ_folder, p: dict, mt: float, bt: float, frecuencia: float):
    """El tipo trifásico con la ficha (004:RF-69), con el nombre de 020:RF-21; uno que ya
    exista con ese nombre se reutiliza solo si tiene la misma ficha (020:RF-22)."""
    from convertersmartgrid.aplicacion.trafos_sed import nombre_tipo

    try:
        import ajuste_cabecera_pf as ajuste
    except ImportError:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import ajuste_cabecera_pf as ajuste
    nombre = nombre_tipo(p['kva'], p.get('codigo') or '', mt, bt * 1000.0, 'DYN5')
    valores = {a: p[k] * f for a, (k, f) in ajuste.FICHA_EN_TIPO.items()}
    for t in typ_folder.GetContents('*.TypTr2'):
        if t.loc_name.startswith(nombre) and all(
                math.isclose(float(getattr(t, a, 0) or 0.0), v, rel_tol=1e-4, abs_tol=1e-6)
                for a, v in valores.items()):
            return t, False
    t = typ_folder.CreateObject('TypTr2', nombre_libre(typ_folder, 'TypTr2', nombre))
    t.nt2ph, t.utrn_h, t.utrn_l = 3, mt, bt
    if frecuencia:
        t.frnom = frecuencia
    t.tr2cn_h, t.tr2cn_l, t.nt2ag = 'D', 'YN', 5
    for a, v in valores.items():
        setattr(t, a, v)
    return t, True


def transformador_a_su_demanda(app, variacion, plan: dict | None) -> dict | None:
    """004:RF-150: el transformador de la SED de una carga del bloque ya creada que no lleva su demanda se cambia, en el
    mismo objeto, a la ficha del perfil para esa demanda (tipo y unidades en paralelo); la carga, su variación y su sitio
    en «Con proyecto» no se tocan, como la potencia (004:RF-143). Sin fichas en el perfil, nada. Devuelve lo cambiado.

    Chincha (2026-12-14): las cargas se crearon con los 630 kVA del libro para 6,9 MW, 1,75 MW y 1,05 MW; «Con proyecto»
    no convergía con ninguna obra de la red y la escalera terminaba en una SET nueva que tampoco lo hacía converger."""
    objetos = [o for e in variacion.GetContents('*.IntSstage', 1) for o in e.GetContents()]
    trafos = [o for o in objetos if o.GetClassName() == 'ElmTr2' and o.loc_name.startswith('TR_')]
    cargas = [o for o in objetos if o.GetClassName() == 'ElmLod']
    if len(trafos) != 1 or not cargas:
        return None
    tr, tipo = trafos[0], trafos[0].typ_id
    if tipo is None:
        return None
    kva = float(getattr(tipo, 'strn', 0) or 0) * 1000.0 * max(1, int(getattr(tr, 'ntnum', 1) or 1))
    kw = sum(float(getattr(c, 'plini', 0) or 0) for c in cargas) * 1000.0
    kvar = sum(float(getattr(c, 'qlini', 0) or 0) for c in cargas) * 1000.0
    mt, bt = float(getattr(tipo, 'utrn_h', 0) or 0), float(getattr(tipo, 'utrn_l', 0) or 0)
    ficha, _motivo = transformador_de_ficha(plan, {'kw': kw, 'kvar': kvar, 'kva_instalado': kva}, mt,
                                            int(getattr(tipo, 'nt2ph', 3) or 3))
    if ficha is None or float(ficha['kva']) * int(ficha['unidades']) <= kva:
        return None
    nuevo, _creado = _tipo_de_ficha(app.GetProjectFolder('equip'), ficha, mt, bt, float(getattr(tipo, 'frnom', 0) or 0))
    tr.typ_id, tr.ntnum = nuevo, int(ficha['unidades'])
    return {'variacion': variacion.loc_name, 'transformador': tr.loc_name, 'antes_kva': kva,
            'kva': float(ficha['kva']), 'unidades': int(ficha['unidades']), 'demanda_kva': math.hypot(kw, kvar)}


def circuitos_por_demanda(corriente_a: float, nominal_a: float, actuales: int, limite_pct: float) -> int:
    """118:RF-53: los circuitos iguales en paralelo que llevan ``corriente_a`` sin pasar de ``limite_pct`` de su
    corriente nominal; nunca menos de los que ya tiene."""
    n = max(int(actuales or 1), 1)
    if nominal_a <= 0 or limite_pct <= 0:
        return n
    return max(n, math.ceil(corriente_a / (nominal_a * limite_pct / 100.0)))


def linea_a_su_demanda(variacion, limite_pct: float = 100.0) -> dict | None:
    """118:RF-53: la línea propia de una carga del bloque ya creada (``LNE_<SED>``, del nodo de la red a su SED) con los
    circuitos en paralelo que pide su demanda, con el mismo conductor y en el mismo objeto de su variación, como su
    transformador (004:RF-150). Sin línea propia, sin conductor con corriente nominal o si ya la lleva, nada.

    TM102 de Chincha (2026-12-15): la carga de 6,9 MW a 10 kV colgaba de 0,2 km de un solo circuito, al 120 %; ninguna
    obra de la red podía reforzarlo, porque las obras se graban con las variaciones de las cargas apartadas, y la escalera
    terminaba en una SET nueva que dejaba ese mismo tramo sobrecargado."""
    objetos = [o for e in variacion.GetContents('*.IntSstage', 1) for o in e.GetContents()]
    lineas = [o for o in objetos if o.GetClassName() == 'ElmLne' and o.loc_name.startswith('LNE_')]
    cargas = [o for o in objetos if o.GetClassName() == 'ElmLod']
    if len(lineas) != 1 or not cargas:
        return None
    ln, tipo = lineas[0], lineas[0].typ_id
    nominal_a = float(getattr(tipo, 'sline', 0) or 0) * 1000.0 if tipo is not None else 0.0
    kv = float(getattr(tipo, 'uline', 0) or 0) if tipo is not None else 0.0
    if nominal_a <= 0 or kv <= 0:
        return None
    kw = sum(float(getattr(c, 'plini', 0) or 0) * escala_de_carga(c) for c in cargas) * 1000.0
    kvar = sum(float(getattr(c, 'qlini', 0) or 0) * escala_de_carga(c) for c in cargas) * 1000.0
    corriente = math.hypot(kw, kvar) / (math.sqrt(3) * kv)
    antes = max(int(getattr(ln, 'nlnum', 1) or 1), 1)
    n = circuitos_por_demanda(corriente, nominal_a, antes, limite_pct)
    if n <= antes:
        return None
    ln.nlnum = n
    return {'variacion': variacion.loc_name, 'linea': ln.loc_name, 'circuitos_antes': antes, 'circuitos': n,
            'corriente_a': round(corriente, 1), 'nominal_a': round(nominal_a, 1)}


def crear_carga(alims, proyecto, typ_folder, diagrama, feeder, r, plan=None) -> dict:
    """Crea la carga resuelta en la etapa que graba. Devuelve lo creado (RF-14).

    Si la carga va dentro de un tramo de la troncal, primero lo parte en esta misma
    variación (016:RF-46) y se engancha en la barra nueva. La de una ampliación, solo su
    carga en la SED que ya existe (040:RF-4).
    """
    if r.get('ampliacion'):
        return crear_ampliacion(feeder, r)
    fila, barra, red = r['fila'], r['barra'], r['red']
    sed = fila['sed']
    fases = int(r.get('fases') or 3)                                     # 081:RF-64
    contenedor = red if red is not None else barra.GetParent()
    partido = None
    if r.get('partir'):
        p = r['partir']
        nombre = nombre_libre(p['linea'].GetParent(), 'ElmTerm', f'NODE_T_{sed}')
        barra, _ = partir_tramo(alims.app, p['linea'], p['fraccion'], nombre, gps=p['gps'])
        poner_fases(fases, barra)                                        # 081:RF-65
        p['barra_nueva'] = barra
        partido = {'tramo': p['tramo'], 'fraccion': round(p.get('fraccion_tramo', p['fraccion']), 4)}
    mt, bt = r['tension_mt_kv'], r['tension_bt_kv']
    linea, nueva_barra = None, None
    tipo_linea, tipo_linea_nuevo = r['tipo'], False
    sub = contenedor.CreateObject('ElmSubstat', nombre_pf(sed))
    if con_cable(r['distancia_m']):                                      # 016:RF-88
        # 118:RF-65: el cable termina en la barra de media de dentro de la SED, con su interruptor en el cubículo, como en
        # el DGS. Con un nodo aparte y un acoplador entre los dos, en el diagrama el cable acababa en el nodo y el símbolo
        # de la SED quedaba suelto (usuario, 2026-12-16: «deben ser iguales a las que vienen del DGS, unidas a los cables»).
        nueva_barra = sub.CreateObject('ElmTerm', nombre_pf(f'NODE_{sed}'))
        nueva_barra.uknom, nueva_barra.iUsage, nueva_barra.outserv = mt, 0, 0
        nueva_barra.GPSlat, nueva_barra.GPSlon = float(fila['lat']), float(fila['lon'])
        poner_fases(fases, nueva_barra)                                  # 081:RF-65
        linea = contenedor.CreateObject('ElmLne', nombre_pf(f'LNE_{sed}'))
        tipo_linea, tipo_linea_nuevo = tipo_de_linea_con_fases(proyecto, typ_folder, r['tipo'], fases)
        linea.typ_id = tipo_linea
        linea.dline = max(r['distancia_m'] / 1000.0, 1e-6)
        linea.nlnum = 1
        # 016:RF-89: el cable con su trazado, del nodo al punto; sin él los cables de
        # IN191 + TA295 tenían 0 vértices (2026-10-16).
        if gps_de(barra) is not None:
            linea.SetAttribute('GPScoords', [list(gps_de(barra)), [float(fila['lat']), float(fila['lon'])]])
        for extremo, (term, lado) in enumerate(((barra, 0), (nueva_barra, 1)), start=1):
            cub = term.CreateObject('StaCubic', nombre_pf(f'Cub{extremo}_LNE_{sed}'))
            cub.obj_id, cub.obj_bus = linea, lado
        interruptor = cub.CreateObject('StaSwitch', nombre_pf(f'SW_{sed}'))
        interruptor.on_off, interruptor.aUsage = 1, 'cbk'
    # 004:RF-68, RF-69: con fichas en el perfil, el transformador y su tipo salen de ellas.
    ficha, sin_ficha = transformador_de_ficha(plan, fila, mt, fases)
    unidades = int(ficha['unidades']) if ficha else 1
    kva_tr = float(ficha['kva']) if ficha else float(fila['kva_instalado'])
    sub.sShort, sub.sType = 'T', (f'{unidades} × {kva_tr:g} kVA' if unidades > 1 else f'{kva_tr:g} kVA')
    # 004:RF-123: la barra de media con su sufijo, como la de baja. Pisco(1) (10-12): con el nombre de la SED, DIgSILENT
    # no admitió otro objeto igual en la misma carpeta y las 22 cargas quedaron «FE_SI213_27(1)»: la carga, no la barra,
    # es la que lleva el nombre de la carga nueva.
    b_mt = nueva_barra
    if b_mt is None:
        b_mt = sub.CreateObject('ElmTerm', nombre_pf(f'{sed}_MT'))
        b_mt.uknom, b_mt.iUsage = mt, 0
    b_bt = sub.CreateObject('ElmTerm', nombre_pf(f'{sed}_BT'))
    b_bt.uknom, b_bt.iUsage = bt, 0
    poner_fases(fases, b_mt, b_bt)                                       # 081:RF-65; 054:RF-4: BT 1PH
    if ficha:
        tipo_tr, tipo_nuevo = _tipo_de_ficha(typ_folder, ficha, mt, bt, r['frecuencia_hz'])
        aviso = ''
    else:
        tipo_tr, tipo_nuevo, aviso = _tipo_trafo(alims, feeder, typ_folder, kva_tr,
                                                 mt, bt, r['frecuencia_hz'], fases)
        if (plan or {}).get('transformadores_sed') is not None:
            aviso = '; '.join(x for x in (aviso, f'{sed}: transformador sin ficha, {sin_ficha} '
                                                 '(004:RF-69)') if x)
    tr = sub.CreateObject('ElmTr2', nombre_pf(f'TR_{sed}'))
    tr.typ_id, tr.ntnum, tr.outserv = tipo_tr, unidades, 0
    for term, lado, nombre in ((b_mt, 0, 'Cub1_TR'), (b_bt, 1, 'Cub2_TR')):
        cub = term.CreateObject('StaCubic', nombre_pf(f'{nombre}_{sed}'))
        cub.obj_id, cub.obj_bus = tr, lado
    if nueva_barra is None:              # sin cable: el interruptor une la SED a su nodo
        sw = sub.CreateObject('ElmCoup', nombre_pf(f'SW_{sed}'))
        sw.on_off, sw.aUsage, sw.nphase = 1, 'cbk', fases
        for term, lado, nombre in ((barra, 0, 'Cub1_SW'), (b_mt, 1, 'Cub2_SW')):
            cub = term.CreateObject('StaCubic', nombre_pf(f'{nombre}_{sed}'))
            cub.obj_id, cub.obj_bus = sw, lado
    carga = sub.CreateObject('ElmLod', nombre_pf(sed))
    carga.mode_inp, carga.i_sym, carga.outserv = 'PC', 0, 0
    escribir_carga(carga, float(fila['plini_mw']), float(fila['qlini_mvar']))
    try:
        carga.desc = [HUELLA + json.dumps(huella_de_la_fila(fila), sort_keys=True)]          # 004:RF-76
    except Exception:  # noqa: BLE001, S110 - sin huella, se compara con su GPS y su potencia
        pass
    cub = b_bt.CreateObject('StaCubic', nombre_pf(f'Cub_{sed}'))
    cub.obj_id, cub.obj_bus = carga, 0
    # RF-49: sin GPS, la SED nueva no salía en el diagrama geográfico aunque la fila
    # trajera sus coordenadas; el conversor pone el de su nodo a la SED y a sus barras.
    punto = ((float(fila['lat']), float(fila['lon'])) if fila.get('lat') is not None
             else gps_de(barra))
    if punto is not None:
        for obj in (sub, b_mt, b_bt, carga):
            try:
                obj.GPSlat, obj.GPSlon = punto
            except Exception:  # noqa: BLE001, S110 - una clase sin GPS no impide crearla
                pass
    error = error_relectura(carga, float(fila['plini_mw']), float(fila['qlini_mvar']))
    dibujo = None
    if diagrama is not None:
        try:
            dibujo = diagrama.dibujar(r, nueva_barra, linea, sub)
        except Exception as exc:  # noqa: BLE001 - sin dibujo la carga calcula igual
            dibujo = {'error': f'{type(exc).__name__}: {exc}'}
    return {
        'sed': sed, 'alimentador': feeder, 'barra': barra.loc_name, 'criterio': r['criterio'],
        'distancia_m': r['distancia_m'], 'tipo_linea': getattr(tipo_linea, 'loc_name', None),
        'tipo_linea_nuevo': tipo_linea_nuevo, 'fases': fases,
        'origen_tipo_linea': r['origen_tipo'] or None, 'tension_mt_kv': mt, 'tension_bt_kv': bt,
        'kva_instalado': kva_tr * unidades, 'kw': fila['kw'], 'kvar': fila['kvar'],
        'tipo_trafo': tipo_tr.loc_name, 'tipo_trafo_nuevo': tipo_nuevo,
        'transformador': ({k: ficha[k] for k in ('kva', 'unidades', 'norma', 'carga_pct_prevista')}
                          if ficha else None),                                   # 004:RF-68
        'aviso': aviso or None, 'error_relectura': error or None, 'dibujo': dibujo,
        'tramo_partido': partido, 'cable': con_cable(r['distancia_m']),
        **_ubicacion_y_linea(r),                                                       # 004:RF-72, RF-78
    }


def cubiculos_de(proyecto, elemento) -> list:
    """Los cubículos de los dos extremos de ``elemento``, con el caso activo."""
    if hasattr(elemento, 'bus1'):
        return [c for c in (getattr(elemento, 'bus1', None), getattr(elemento, 'bus2', None)) if c is not None]
    clave = clave_pf(elemento)               # el doble de las pruebas: los cubículos del proyecto que lo apuntan
    return [c for c in proyecto.GetContents('*.StaCubic', 1)
            if getattr(c, 'obj_id', None) is not None and clave_pf(c.obj_id) == clave]


def _grabar_en(app, etapa) -> bool:
    """Deja grabando ``etapa``; si otras de la misma fecha lo impiden, con las demás apartadas un momento."""
    etapa.Activate(1)
    if not _misma(app.GetRecordingStage(), etapa):
        propia = etapa.GetParent()
        otras = [v for v in (app.GetActiveNetworkVariations() or []) if not _misma(v, propia)]
        for v in otras:
            v.Deactivate()
        etapa.Activate(1)
        for v in otras:
            v.Activate()
    return _misma(app.GetRecordingStage(), etapa)


def sed_a_su_cable(app, proyecto, variacion) -> dict | None:
    """118:RF-67: la SED de una carga nueva ya creada, con la conexión del DGS (RF-65), en su misma variación.

    Antes el cable ``LNE_<SED>`` terminaba en un nodo ``NODE_<SED>`` de fuera y un acoplador lo unía con la SED. Se pasa el
    cable a la barra de media de la SED, que toma el nombre del nodo, y se quitan el nodo y el acoplador, que son de la misma
    variación. Solo si del nodo no cuelga nada más: lo del operador o de una obra no se toca y se dice. ``None`` si ya está
    así o si la carga no lleva cable. Con la variación activa; deja grabando la etapa que grababa."""
    etapas = variacion.GetContents('*.IntSstage') or []
    propias = {o.loc_name for e in etapas for o in e.GetContents() or [] if o.GetClassName() == 'ElmSubstat'}
    for sub in app.GetCalcRelevantObjects('*.ElmSubstat') or []:
        if sub.loc_name not in propias:
            continue
        for sw in sub.GetContents('*.ElmCoup') or []:
            cubs = cubiculos_de(proyecto, sw)
            fuera = [c for c in cubs if clave_pf(c.GetParent().GetParent()) != clave_pf(sub)]
            dentro = [c for c in cubs if clave_pf(c.GetParent().GetParent()) == clave_pf(sub)]
            if len(fuera) != 1 or len(dentro) != 1:
                continue
            nodo, barra = fuera[0].GetParent(), dentro[0].GetParent()
            nombre = nodo.loc_name
            if not nombre.startswith('NODE_') or nombre.startswith('NODE_T_') or _en_sed(nodo):
                continue
            ramas = [c for c in nodo.GetContents('*.StaCubic') or [] if getattr(c, 'obj_id', None) is not None
                     and clave_pf(c.obj_id) != clave_pf(sw)]
            if len(ramas) != 1 or not ramas[0].obj_id.loc_name.startswith('LNE_'):
                return {'variacion': variacion.loc_name, 'sed': sub.loc_name, 'omitida': 'del nodo cuelga algo más: '
                        + (', '.join(sorted(c.obj_id.loc_name for c in ramas)) or 'nada')}
            linea, lado, cubiculo = ramas[0].obj_id, ramas[0].obj_bus, ramas[0].loc_name
            # Chincha (2026-12-16): el cable de una carga lo había vuelto a conectar el operador con la variación de otra
            # grabando; rehacerlo aquí dejaría dos cubículos en el mismo extremo.
            ajenas = sorted({v.loc_name for v in app.GetActiveNetworkVariations() or [] if not _misma(v, variacion)
                             for e in v.GetContents('*.IntSstage') or [] for o in e.GetContents() or []
                             if o.GetClassName() == 'StaCubic' and getattr(o, 'obj_id', None) is not None
                             and clave_pf(o.obj_id) == clave_pf(linea)})
            if ajenas:
                return {'variacion': variacion.loc_name, 'sed': sub.loc_name,
                        'omitida': f'su cable está reconectado en {", ".join(ajenas)}'}
            previa = app.GetRecordingStage()
            etapa = max(etapas, key=lambda s: int(getattr(s, 'tAcTime', 0) or 0))
            if not _grabar_en(app, etapa):
                return {'variacion': variacion.loc_name, 'sed': sub.loc_name, 'omitida': 'su etapa no quedó grabando'}
            try:
                simbolos = [g for g in proyecto.GetContents('*.IntGrf', 1) or []
                            if getattr(g, 'pDataObj', None) is not None and clave_pf(g.pDataObj) == clave_pf(nodo)]
                for o in (ramas[0], dentro[0], sw, nodo, *simbolos):
                    borrar_en_su_proyecto(o, proyecto)                                # 084:RF-26
                barra.loc_name = nombre
                cub = barra.CreateObject('StaCubic', cubiculo)
                cub.obj_id, cub.obj_bus = linea, lado
                interruptor = cub.CreateObject('StaSwitch', nombre_pf(f'SW_{sub.loc_name}'))
                interruptor.on_off, interruptor.aUsage = 1, 'cbk'
            finally:
                if previa is not None and not _misma(app.GetRecordingStage(), previa):
                    _grabar_en(app, previa)
            unida = any(clave_pf(c.GetParent()) == clave_pf(barra) for c in cubiculos_de(proyecto, linea))
            return {'variacion': variacion.loc_name, 'sed': sub.loc_name, 'linea': linea.loc_name, 'barra': barra.loc_name,
                    'unida': unida}
    return None


# =========================================================================== dibujo
#: De la barra al símbolo de su banco, en unidades del diagrama: la de los bancos ya dibujados en Chincha (2026-12-16).
SEPARACION_BANCO = 34.0


class Diagrama:
    """Símbolos ya dibujados del proyecto, para situar la carga nueva en el unifilar."""

    def __init__(self, proyecto):
        self.proyecto = proyecto
        self.por_obj, self.tamanos = {}, {}
        for grfnet in proyecto.GetContents('*.IntGrfnet', 1):
            for grf in grfnet.GetContents('*.IntGrf'):
                obj = getattr(grf, 'pDataObj', None)
                if obj is not None:
                    # Por la clave y no por id(): la API de DIgSILENT da un objeto Python
                    # nuevo en cada llamada, y ninguna carga nueva de IN191 + TA295 se
                    # dibujaba («no está en ningún diagrama», 2026-10-15).
                    self.por_obj[clave_pf(obj)] = (grf, grfnet, obj)
                sym = getattr(grf, 'sSymNam', '')
                if sym and sym not in self.tamanos:
                    self.tamanos[sym] = (grf.rSizeX, grf.rSizeY)

    def _pos(self, obj):
        hallado = self.por_obj.get(clave_pf(obj))
        return ((hallado[0].rCenterX, hallado[0].rCenterY), hallado[1]) if hallado else (None, None)

    def _escala(self, punto, diagrama=None):
        """Terreno (m) → diagrama por mínimos cuadrados con las barras dibujadas más cercanas.

        Solo con las de ``diagrama``: cada diagrama tiene su propio origen (022:RF-65), y una
        barra de la SET vecina daría la posición en el marco de otra hoja.
        """
        refs = []
        propio = clave_pf(diagrama) if diagrama is not None else None
        for grf, net, obj in self.por_obj.values():
            if propio is not None and clave_pf(net) != propio:
                continue
            gps = gps_de(obj)
            if gps is not None:
                refs.append((distancia_m(gps, punto), gps, (grf.rCenterX, grf.rCenterY)))
        refs = sorted(refs, key=lambda r: r[0])[:REFERENCIAS_DIBUJO]
        if len(refs) < 2:
            return None
        pts = [(*a_metros(punto, gps), gx, gy) for _d, gps, (gx, gy) in refs]
        mx = sum(p[0] for p in pts) / len(pts)
        my = sum(p[1] for p in pts) / len(pts)
        mgx = sum(p[2] for p in pts) / len(pts)
        mgy = sum(p[3] for p in pts) / len(pts)
        den = sum((p[0] - mx) ** 2 + (p[1] - my) ** 2 for p in pts)
        if den < 1.0:
            return None
        s = sum((p[0] - mx) * (p[2] - mgx) + (p[1] - my) * (p[3] - mgy) for p in pts) / den
        return None if s <= 0 else (lambda x, y: (s * (x - mx) + mgx, s * (y - my) + mgy))

    def _simbolo(self, grfnet, nombre, sym, obj, xy, rot=0):
        grf = grfnet.CreateObject('IntGrf', nombre_pf(nombre))
        grf.sSymNam, grf.pDataObj = sym, obj
        grf.rCenterX, grf.rCenterY = float(xy[0]), float(xy[1])
        grf.rSizeX, grf.rSizeY = map(float, self.tamanos.get(sym, (1.0, 1.0)))
        grf.iRot, grf.iVis, grf.iLevel, grf.iCol = rot, 1, 1, 1
        return grf

    def dibujar(self, r, nueva_barra, linea, sub):
        ancla, grfnet = self._pos(r['barra'])
        if ancla is None:
            return {'dibujada': False, 'motivo': f"{r['barra'].loc_name} no está en ningún diagrama"}
        fila = r['fila']
        # 118:RF-66: sin cable, encima de su nodo, como el DGS; por sus coordenadas quedaba hasta a 25 m del cable.
        destino = None if nueva_barra is not None else ancla
        if destino is None and fila.get('lat') is not None:
            escala = self._escala((fila['lat'], fila['lon']), grfnet)
            if escala is not None:
                destino = escala(0.0, 0.0)
        if destino is None:
            paso = 3 * self.tamanos.get('SecSubProd', (1.0, 1.0))[0]
            destino = (ancla[0] + paso, ancla[1] - paso)
        if nueva_barra is not None and linea is not None:
            centro = ((ancla[0] + destino[0]) / 2, (ancla[1] + destino[1]) / 2)
            rot = round(math.degrees(math.atan2(destino[1] - ancla[1], destino[0] - ancla[0]))) % 360
            g = self._simbolo(grfnet, f'G_{linea.loc_name}', 'd_lin', linea, centro, rot)
            for nr, extremo in ((0, ancla), (1, destino)):
                con = g.CreateObject('IntGrfcon', nombre_pf(f'GCO_{nr + 1}_{linea.loc_name}'))
                con.iDatConNr = nr
                largo = con.GetAttributeLength('rX') or 20
                for attr, valores in (('rX', [centro[0], extremo[0]]), ('rY', [centro[1], extremo[1]])):
                    con.SetAttribute(attr, [float(v) for v in valores] + [-1.0] * (largo - 2))
        self._simbolo(grfnet, f'gnoT {sub.loc_name}', 'SecSubProd', sub, destino)
        return {'dibujada': True, 'x': destino[0], 'y': destino[1]}

    def completar(self, app, *, simular: bool = False) -> dict:
        """Dibuja lo que la red activa tiene con GPS y sin símbolo (016:RF-89).

        ``SplitLine`` y la obra de enlace crean barras y líneas sin símbolo: en IN191 +
        TA295 (2026-10-16) el enlace por la vía, de 6,3 km y 140 vértices, estaba en «Con
        proyecto» y no se veía en el diagrama, ni la mitad nueva de cada tramo partido ni
        su nodo. Se dibujan como el DGS (spec 010): la barra en su punto y la línea por su
        trazado, con los extremos en sus barras. Los símbolos no van en la variación: en
        los casos sin ella DIgSILENT los muestra sin datos. Las barras de dentro de una SED
        y los tramos de 1 m o menos no se dibujan, como en el DGS.

        022:RF-146: también la SED con su transformador y todo banco. En Chincha (2026-12-16) cuatro SED
        nuevas colgaban de un nodo que ``SplitLine`` acababa de crear, todavía sin símbolo: :meth:`dibujar` las
        dejaba («no está en ningún diagrama») y esta pasada ponía su nodo y su línea, pero no la SED.
        """
        hechos = {'barras': [], 'lineas': [], 'sed': [], 'bancos': [], 'sed_juntas': []}
        for b in sorted(app.GetCalcRelevantObjects('*.ElmTerm') or [], key=lambda o: o.loc_name):
            if clave_pf(b) in self.por_obj or _en_sed(b) or gps_de(b) is None:
                continue
            if simular or self._barra(b):
                hechos['barras'].append(b.loc_name)
        for s in sorted(app.GetCalcRelevantObjects('*.ElmSubstat') or [], key=lambda o: o.loc_name):
            # Con transformador y carga: la barra de una SET ya tiene su propio símbolo. 118:RF-60: salvo la SET nueva,
            # con su red externa y ninguna barra dibujada: sus líneas salían de un punto sin nada.
            if not simular and self._juntar_sed(s):                                     # 118:RF-66
                hechos['sed_juntas'].append(s.loc_name)
            if clave_pf(s) in self.por_obj or gps_de(s) is None or not s.GetContents('*.ElmTr2'):
                continue
            if not s.GetContents('*.ElmLod') and (not s.GetContents('*.ElmXnet') or any(
                    clave_pf(b) in self.por_obj for b in s.GetContents('*.ElmTerm'))):
                continue
            if simular or self._sed(s):
                hechos['sed'].append(s.loc_name)
        for ln in sorted(app.GetCalcRelevantObjects('*.ElmLne') or [], key=lambda o: o.loc_name):
            if clave_pf(ln) in self.por_obj or float(getattr(ln, 'dline', 0) or 0) * 1000.0 <= 1.0:
                continue
            if simular or self._linea(ln):
                hechos['lineas'].append(ln.loc_name)
        for b in sorted(app.GetCalcRelevantObjects('*.ElmShnt') or [], key=lambda o: o.loc_name):
            # También los de la calibración. Usuario (2026-12-16): «todo tiene que tener su símbolo, deben ser visibles en
            # los grid, como los bancos».
            if clave_pf(b) in self.por_obj:
                continue
            if simular or self._banco(b):
                hechos['bancos'].append(b.loc_name)
        return hechos

    def _referencias(self):
        """(GPS, posición, diagrama) de lo dibujado, leído una vez."""
        if getattr(self, '_refs', None) is None:
            self._refs = [(gps, (grf.rCenterX, grf.rCenterY), net)
                          for grf, net, obj in self.por_obj.values()
                          for gps in [gps_de(obj)] if gps is not None]
        return self._refs

    def _al_diagrama(self, punto):
        """Terreno → diagrama alrededor de ``punto`` y el diagrama de lo más cercano."""
        refs = self._referencias()
        if not refs:
            return None, None
        net = min(refs, key=lambda r: distancia_m(r[0], punto))[2]
        escala = self._escala(punto, net)
        if escala is None:
            return None, None
        return (lambda q: escala(*a_metros(punto, q))), net

    def _registrar(self, grf, net, obj):
        self.por_obj[clave_pf(obj)] = (grf, net, obj)
        gps = gps_de(obj)
        if gps is not None and getattr(self, '_refs', None) is not None:
            self._refs.append((gps, (grf.rCenterX, grf.rCenterY), net))

    def _barra(self, barra) -> bool:
        punto = gps_de(barra)
        mapa, net = self._al_diagrama(punto)
        if mapa is None:
            return False
        grf = self._simbolo(net, f'G_{barra.loc_name}', 'PointTerm', barra, mapa(punto))
        self._registrar(grf, net, barra)
        return True

    def _nodo_de_sed(self, sub):
        """118:RF-66: dónde va el símbolo de una SED unida a la red por su propio interruptor (la carga nueva sin cable): en
        el de su nodo. Si el nodo está dentro de otra SED, al lado de esa, tocándola. ``(None, None)`` si no es el caso."""
        for sw in sub.GetContents('*.ElmCoup') or []:
            for cub in cubiculos_de(self.proyecto, sw):
                barra = getattr(cub, 'cterm', None) or cub.GetParent()
                padre = barra.GetParent()
                if clave_pf(padre) == clave_pf(sub):
                    continue
                pos, net = self._pos(barra)
                if pos is not None:
                    return pos, net
                pos, net = self._pos(padre)
                if pos is not None:
                    return (pos[0] + self.tamanos.get('SecSubProd', (1.0, 1.0))[0], pos[1]), net
        return None, None

    def _juntar_sed(self, sub) -> bool:
        """118:RF-66: el símbolo ya dibujado lejos de su nodo pasa a él. Cuatro proyectos, 2026-12-16: 8 SED de cargas nuevas
        a entre 4 y 44 unidades de su cable."""
        hallado = self.por_obj.get(clave_pf(sub))
        if hallado is None:
            return False
        pos, net = self._nodo_de_sed(sub)
        grf = hallado[0]
        if pos is None or clave_pf(net) != clave_pf(hallado[1]) or math.dist(pos, (grf.rCenterX, grf.rCenterY)) <= 0.5:
            return False
        grf.rCenterX, grf.rCenterY = float(pos[0]), float(pos[1])
        return True

    def _sed(self, sub) -> bool:
        pos, net = self._nodo_de_sed(sub)
        if pos is not None:
            self._registrar(self._simbolo(net, f'gnoT {sub.loc_name}', 'SecSubProd', sub, pos), net, sub)
            return True
        punto = gps_de(sub)
        mapa, net = self._al_diagrama(punto)
        if mapa is None:
            return False
        # En el símbolo de su nodo si lo tiene (mismo punto del terreno): así no queda al lado de su línea.
        cerca = min((r for r in self._referencias() if clave_pf(r[2]) == clave_pf(net)),
                    key=lambda r: distancia_m(r[0], punto))
        xy = cerca[1] if distancia_m(cerca[0], punto) <= 1.0 else mapa(punto)
        self._registrar(self._simbolo(net, f'gnoT {sub.loc_name}', 'SecSubProd', sub, xy), net, sub)
        return True

    def _banco(self, banco) -> bool:
        barra = getattr(getattr(banco, 'bus1', None), 'cterm', None)
        if barra is None:       # el doble de las pruebas: el cubículo del proyecto que lo apunta
            barra = next((c.GetParent() for c in self.proyecto.GetContents('*.StaCubic', 1)
                          if getattr(c, 'obj_id', None) is banco), None)
        pos, net = self._pos(barra) if barra is not None else (None, None)
        if pos is None:
            return False
        centro = (pos[0] + SEPARACION_BANCO, pos[1] - SEPARACION_BANCO)
        grf = self._simbolo(net, f'G_{banco.loc_name}', 'd_shunt', banco, centro)
        con = grf.CreateObject('IntGrfcon', nombre_pf(f'GCO_1_{banco.loc_name}'))
        con.iDatConNr = 0
        largo = con.GetAttributeLength('rX') or 20
        for attr, valores in (('rX', [centro[0], pos[0]]), ('rY', [centro[1], pos[1]])):
            con.SetAttribute(attr, [float(v) for v in valores] + [-1.0] * (largo - 2))
        self._registrar(grf, net, banco)
        return True

    def _linea(self, linea) -> bool:
        from convertersmartgrid.adaptadores.dgs import PUNTOS_POR_CONECTOR_PF, _line_irot, _puntos_que_dan_la_forma

        if hasattr(linea, 'bus1'):
            cubiculos = [getattr(linea, 'bus1', None), getattr(linea, 'bus2', None)]
        else:       # el doble de las pruebas: los cubículos del proyecto que la apuntan
            cubiculos = sorted((c for c in self.proyecto.GetContents('*.StaCubic', 1)
                                if getattr(c, 'obj_id', None) is linea),
                               key=lambda c: getattr(c, 'obj_bus', 0))
        extremos = [c.cterm for c in cubiculos if c is not None and getattr(c, 'cterm', None) is not None]
        if len(extremos) != 2:
            return False
        trazado = list(trazado_de(linea)) or [g for g in map(gps_de, extremos) if g is not None]
        if len(trazado) < 2:
            return False
        medio = trazado[len(trazado) // 2]
        mapa, net = self._al_diagrama(medio)
        if mapa is None:
            return False
        camino = [mapa(q) for q in trazado]
        # Los extremos, en el símbolo de cada barra; el trazado puede ir de bus2 a bus1.
        # 118:RF-65: la barra de dentro de una SED no tiene símbolo; su cable termina en el de la SED.
        pos = [self._pos(b)[0] or (self._pos(b.GetParent())[0] if _en_sed(b) else None)
               or mapa(gps_de(b) or trazado[0]) for b in extremos]
        def d2(a, b):
            return (a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2
        if d2(camino[0], pos[0]) + d2(camino[-1], pos[1]) > d2(camino[0], pos[1]) + d2(camino[-1], pos[0]):
            pos.reverse()
        camino[0], camino[-1] = pos[0], pos[1]
        if len(camino) == 2:
            camino.insert(1, ((camino[0][0] + camino[1][0]) / 2, (camino[0][1] + camino[1][1]) / 2))
        mitad = len(camino) // 2
        centro = camino[mitad]
        grf = self._simbolo(net, f'G_{linea.loc_name}', 'd_lin', linea, centro, _line_irot(camino))
        for nr, puntos in ((0, list(reversed(camino[:mitad + 1]))), (1, camino[mitad:])):
            puntos = _puntos_que_dan_la_forma(puntos, PUNTOS_POR_CONECTOR_PF)
            con = grf.CreateObject('IntGrfcon', nombre_pf(f'GCO_{nr + 1}_{linea.loc_name}'))
            con.iDatConNr = nr
            largo = con.GetAttributeLength('rX') or PUNTOS_POR_CONECTOR_PF
            for attr, valores in (('rX', [p[0] for p in puntos]), ('rY', [p[1] for p in puntos])):
                con.SetAttribute(attr, [float(v) for v in valores] + [-1.0] * (largo - len(valores)))
        self._registrar(grf, net, linea)
        return True


def color_codificado(app, rgb) -> int:
    """El color RGB como lo guarda DIgSILENT en un atributo de color (``Application.EncodeColour``).

    Sin el método (el doble de las pruebas), el mismo entero ARGB con signo: la sonda de Pisco (2026-12-07) leyó así
    los colores que ya tenían sus alimentadores, p. ej. -15572290 para (18, 98, 190)."""
    r, g, b = (int(x) for x in rgb)
    codificar = getattr(app, 'EncodeColour', None)
    if callable(codificar):
        return int(codificar(r, g, b, 255))
    valor = (255 << 24) | (r << 16) | (g << 8) | b
    return valor - (1 << 32) if valor >= 1 << 31 else valor


def colorear_alimentadores(app, proyecto, caso_base, estilo: dict | None = None) -> dict:
    """042:RF-150 y RF-151: los alimentadores con colores oscuros distintos y las cargas nuevas en azul.

    Usuario (2026-12-07, Pisco): «las nuevas cargas deben ser de color azul para distinguir en DIgSILENT dónde se ha
    dibujado», «no deben ser del mismo color del feeder» y «los feeders deben ser de diferentes colores; color oscuro
    debe ser». Con lo nativo de DIgSILENT: el coloreado «Alimentadores» pinta cada uno con el ``icolor`` de su
    ``ElmFeeder``, y «Modificaciones en variaciones», cada variación con el suyo. Cada alimentador toma en orden de
    nombre un color de ``colores_alimentadores`` (los del mismo nombre, el mismo) y cada variación ``Carga_*``
    ``color_cargas_nuevas``. El color del alimentador es dato de la red: se escribe con el «Caso base» activo y sin
    etapa que grabe, para que no quede en una variación; si graba alguna, no se toca y se dice.
    """
    from convertersmartgrid.dominio.perfil_empresa import datos_perfil, estilo_obras_graficas

    estilo = estilo_obras_graficas(datos_perfil()) if estilo is None else estilo
    hecho: dict = {'alimentadores': {}, 'cambiados': 0, 'variaciones': 0, 'avisos': []}
    carpeta = app.GetProjectFolder('scheme')
    for v in (carpeta.GetContents('*.IntScheme', 1) if carpeta is not None else None) or []:
        if str(v.loc_name).startswith('Carga_') and getattr(v, 'icolor', None) != estilo['color_cargas_nuevas']:
            try:
                v.icolor = estilo['color_cargas_nuevas']
                hecho['variaciones'] += 1
            except Exception as exc:  # noqa: BLE001 - una versión sin el atributo: se dice una vez
                hecho['avisos'].append(f'La variación {v.loc_name} no admite color: {type(exc).__name__}.')
                break
    previo = app.GetActiveStudyCase()
    try:
        if caso_base is not None and not _misma(previo, caso_base):
            caso_base.Activate()
        if app.GetRecordingStage() is not None:
            hecho['avisos'].append('Los alimentadores no se recolorean: en el «Caso base» graba una etapa y su '
                                   'color quedaría en esa variación.')
            return hecho
        feeders = sorted(proyecto.GetContents('*.ElmFeeder', 1) or [], key=lambda f: str(f.loc_name))
        paleta = estilo['colores_alimentadores']
        nombres = sorted({str(f.loc_name) for f in feeders})
        color_de = {n: color_codificado(app, paleta[i % len(paleta)]) for i, n in enumerate(nombres)}
        for f in feeders:
            color = color_de[str(f.loc_name)]
            if getattr(f, 'icolor', None) != color:
                f.icolor = color
                hecho['cambiados'] += 1
        hecho['alimentadores'] = color_de
    finally:
        if previo is not None and not _misma(app.GetActiveStudyCase(), previo):
            previo.Activate()
    return hecho


def completar_diagrama(app, proyecto) -> dict:
    """016:RF-89 con el caso activo; un fallo del dibujo no tumba lo que ya se creó."""
    try:
        return Diagrama(proyecto).completar(app)
    except Exception as exc:  # noqa: BLE001 - sin dibujo la red calcula igual
        return {'error': f'{type(exc).__name__}: {exc}'}


# =========================================================================== variación
#: Las etapas del conversor van, en segundos, entre la hora del estudio menos esto y ella.
VENTANA_ETAPAS_S = 1_000_000
#: 081:RF-100: un caso del mismo sistema está a menos de esto de otro; los años del PIDE (spec 030), a uno o más.
UN_ANIO_S = 365 * 86_400


def limite_de_etapas_del_sistema(app, hora: int) -> int:
    """Hasta qué fecha una etapa es del sistema y no de un año del PIDE: la hora más alta de los casos del proyecto a
    menos de un año de ``hora``, y nunca menos que ``hora + VENTANA_ETAPAS_S`` (081:RF-100).

    Pisco (2026-12-11): cada recalibración adelanta 10⁶ s la hora de los casos que calibra; «Sin proyecto» y «Cargas
    nuevas» quedaron en …176030 y «Con proyecto» en …176023. Las cargas nuevas del bloque se fecharon con la hora de
    «Cargas nuevas» y en «Con proyecto» quedaron después de su hora: inactivas con su variación activa. La de PI_4 quedó
    un segundo más allá de la ventana fija y ninguna se adelantaba; la escalera midió dos horas AL209 sin sus cargas.
    """
    tope = hora + VENTANA_ETAPAS_S
    try:
        carpeta = app.GetProjectFolder('study')
        casos = carpeta.GetContents('*.IntCase', 1) if carpeta is not None else []
    except Exception:  # noqa: BLE001 - sin carpeta de casos vale la ventana fija
        casos = []
    for c in casos or []:
        t = int(getattr(c, 'iStudyTime', 0) or 0)
        if hora < t < hora + UN_ANIO_S:
            tope = max(tope, t)
    return tope


def fecha_de_etapa_nueva(carpeta, hora_estudio: int) -> int:
    """La fecha de activación de una etapa nueva: la siguiente libre antes del estudio.

    Con tres o más etapas activas de la misma fecha, DIgSILENT no aplica ninguna, y sin
    avisar: IN191 + TA295 (2026-10-15, sonda en el proyecto), con las nueve cargas nuevas
    de TA295 en la fecha del estudio, «Con proyecto» calculaba sin ninguna carga ni obra;
    con dos, sí entraban. Cada etapa toma su segundo, en el orden en que se crea, de modo
    que la más nueva (una obra sobre las cargas) se aplica la última, y todas antes de la
    hora del estudio para que estén activas.
    """
    desde = hora_estudio - VENTANA_ETAPAS_S
    usadas = {int(s.tAcTime) for v in (carpeta.GetContents('*.IntScheme', 1) if carpeta else [])
              for s in v.GetContents('*.IntSstage') if desde <= int(s.tAcTime) < hora_estudio}
    if not usadas:
        return desde
    if max(usadas) + 1 < hora_estudio:
        return max(usadas) + 1
    # 042:RF-25: sin hueco después de la última, el libre más alto anterior; nunca un segundo ya usado.
    # Pisco (2026-11-03): 14 cargas nuevas y las fichas en hora - 1, y DIgSILENT no aplicaba 5 de ellas.
    t = hora_estudio - 1
    while t in usadas and t > desde:
        t -= 1
    return t


def _adelantar_en_orden(carpeta, hora: int, tarde: list) -> None:
    """118:RF-105: ``tarde``, en su orden, justo antes de ``hora`` y después de las que ya estaban.

    Sin segundos libres tras la última, :func:`fecha_de_etapa_nueva` da el libre más alto de antes, cada vez uno menor:
    treinta etapas de «Con proyecto» de Pisco (2026-12-18) quedaron del revés y delante de las fichas, la obra que pasa
    SI112 a 22,9 kV dejó de mandar y el caso no calculaba. En ese caso se adelantan también las de antes, lo justo, y
    las intercaladas que este caso no tiene activas: otro caso sí, y allí su orden también manda.
    """
    if not tarde:
        return
    ultima = max(int(s.tAcTime) for s in tarde)
    todas = sorted((s for v in (carpeta.GetContents('*.IntScheme', 1) if carpeta else [])
                    for s in v.GetContents('*.IntSstage') or [] if hora - VENTANA_ETAPAS_S <= int(s.tAcTime) <= ultima),
                   key=lambda s: int(s.tAcTime))
    previas = [s for s in todas if int(s.tAcTime) < hora]
    if not previas or int(previas[-1].tAcTime) + len(tarde) < hora:
        for s in tarde:
            s.tAcTime = fecha_de_etapa_nueva(carpeta, hora)
        return
    fechas, libre = [], hora - 1
    for s in reversed([s for s in todas if int(s.tAcTime) != hora]):
        t = min(int(s.tAcTime), libre)
        fechas.append((t, s))
        libre = t - 1
    # De la más antigua a la más nueva: ninguna coincide de paso con una que aún no se movió.
    for t, s in reversed(fechas):
        if int(s.tAcTime) != t:
            s.tAcTime = t


def etapas_al_dia(app) -> list[str]:
    """Que se apliquen las etapas de las variaciones activas fechadas justo después del estudio.

    Una etapa posterior a la hora del caso no se aplica aunque su variación esté activa, y
    DIgSILENT no avisa. SM298 (2026-10-29, sonda en el proyecto): la etapa de SED_NTP_, con
    los once transformadores nuevos, quedó un segundo después de la hora de «Sin proyecto»;
    la recalibración midió con las SED de 50 kVA y las fijas a 0,55 p.u. El usuario: la
    recalibración considera todos los cambios ya hechos en la red. Cada una se adelanta a la
    siguiente fecha libre antes del estudio, como toda etapa nueva (:func:`fecha_de_etapa_nueva`);
    subir la hora del caso no se mantenía (la sonda la volvió a leer en la de antes). Solo las de
    la ventana del sistema (``VENTANA_ETAPAS_S``): una fechada años después (los años del PIDE,
    spec 030) es a propósito. Devuelve sus variaciones.
    """
    caso = app.GetActiveStudyCase()
    if caso is None:
        return []
    hora = int(getattr(caso, 'iStudyTime', 0) or 0)
    carpeta = app.GetProjectFolder('scheme')
    movidas = []
    tope = limite_de_etapas_del_sistema(app, hora)                                  # 081:RF-100
    # 118:RF-70: todas juntas y por su fecha, no variación por variación: manda la última que graba un objeto. Chincha
    # (2026-12-16): las 40 variaciones se adelantaron en el orden de la lista, las cargas nuevas quedaron después de las
    # obras que pasan su alimentador a 22,9 kV y devolvieron diez tramos a 10 kV; «Con proyecto» dejó de calcular.
    tarde = [(int(s.tAcTime), v, s) for v in list(app.GetActiveNetworkVariations() or [])
             for s in v.GetContents('*.IntSstage') or [] if hora < int(getattr(s, 'tAcTime', 0) or 0) <= tope]
    _adelantar_en_orden(carpeta, hora, [s for _t, _v, s in sorted(tarde, key=lambda x: x[0])])
    for _t, v, _s in tarde:
        if v.loc_name not in movidas:
            movidas.append(v.loc_name)
    for v in {v.loc_name: v for _t, v, _s in tarde}.values():
        # Desactivar y volver a activar hace que DIgSILENT vuelva a mirar sus etapas.
        v.Deactivate()
        v.Activate()
    # 022:RF-132: con las etapas en su orden, un elemento con cubículos de más o un cubículo sin elemento impide calcular
    # el caso; se quitan de la etapa del conversor que los añadió y se dice lo hecho.
    reparados = cubiculos_sueltos_reparados(app)
    etapas_al_dia.reparados = reparados
    for r in reparados:
        que = r.get('elemento') or r.get('huerfano')
        print(f"  cubículos de {que}: " + (r['error'] if r.get('error') else
              f"quitados {', '.join(r['borrados'])} de {', '.join(r['etapas'])}"), flush=True)   # 022:RF-132
    return sorted(movidas)


def reguladores_sin_actuar(app) -> list[str]:
    """118:RF-88: los reguladores en servicio y en automático del caso activo cuyo flujo no mueve tomas.

    Nasca (2026-12-17): el operador dejó su regulador de LL203 en automático y el flujo tenía ``ComLdf.iopt_at = 0``:
    la toma se quedaba en el centro, el alimentador en 0,719 p.u. y el año 04 no convergía."""
    ldf = app.GetFromStudyCase('ComLdf')
    if ldf is None or int(getattr(ldf, 'iopt_at', 1) or 0):
        return []
    return sorted(str(r.loc_name) for r in app.GetCalcRelevantObjects('*.ElmVoltreg') or []
                  if not int(getattr(r, 'outserv', 0) or 0) and int(getattr(r, 'ntrcn', 0) or 0))


def reguladores_al_dia(app) -> list[str]:
    """118:RF-88: el flujo del caso activo mueve las tomas si hay un regulador en automático; devuelve cuáles."""
    parados = reguladores_sin_actuar(app)
    if parados:
        app.GetFromStudyCase('ComLdf').iopt_at = 1
    return parados


#: 022:RF-132: las variaciones del conversor que pueden quitar lo que añadieron; nunca las de una carga nueva.
PREFIJOS_DEL_CONVERSOR = ('SED_NTP_', 'Fichas_')
#: 022:RF-132: cuántos cubículos tiene cada clase de elemento; uno de más apunta al mismo extremo y DIgSILENT no calcula.
EXTREMOS_DE_CLASE = {'ElmLne': 2, 'ElmCoup': 2, 'ElmTr2': 2, 'ElmVoltreg': 2, 'ElmTr3': 3, 'ElmZpu': 2, 'ElmSind': 2,
                     'ElmLod': 1, 'ElmLodlv': 1, 'ElmShnt': 1, 'ElmGenstat': 1, 'ElmPvsys': 1, 'ElmSym': 1,
                     'ElmXnet': 1, 'ElmAsm': 1}


def cubiculos_sueltos_reparados(app) -> list[dict]:
    """022:RF-132: un elemento con más cubículos que extremos en el caso activo se queda con los de la etapa más nueva;
    los demás se quitan de la etapa del conversor que los añadió (``SED_NTP_``, ``Fichas_``), grabando en ella. La
    variación de una carga nueva no se toca nunca: en la recalibración se apartan y quedan con su demanda entera
    (usuario, 2026-12-11). Si el cubículo de más no es de una etapa del conversor, se dice y no se toca. Devuelve lo
    hecho por elemento.

    Pisco (2026-12-11): la etapa de ``SED_NTP_`` había grabado, en una corrida anterior, la línea de la carga nueva SU
    FUNDO GINI conectada directa a su SED (cubículos ``Cub_1``); la de la carga la tenía en su nodo con su interruptor.
    Mientras ``SED_NTP_`` iba después, mandaba ella; al adelantarla :func:`etapas_al_dia`, mandó la de la carga y el
    ``Cub_1`` de ``SED_NTP_`` siguió apuntando a la línea: «Cubicle/Feeder … point to same Element», y ni «Cargas
    nuevas» ni «Con proyecto» calculaban. Un objeto que añadió una etapa se quita borrándolo con esa misma etapa
    grabando; el ``Delete`` de la copia guardada en la etapa no deshace nada (LL203, 27-11).
    """
    caso = app.GetActiveStudyCase()
    if caso is None:
        return []
    hora = int(getattr(caso, 'iStudyTime', 0) or 0)
    # Cada cubículo visto en una etapa activa, con la hora de la etapa más nueva que lo escribe.
    por_elemento: dict[str, dict] = {}
    huerfanos: dict[str, tuple] = {}
    for v in list(app.GetActiveNetworkVariations() or []):
        for s in v.GetContents('*.IntSstage') or []:
            t = int(getattr(s, 'tAcTime', 0) or 0)
            if t > hora:
                continue
            for c in s.GetContents('*.StaCubic', 1) or []:
                real = getattr(c, 'root_id', None) or c
                elemento = getattr(real, 'obj_id', None)
                if elemento is None:
                    # Huérfano: lo escribe la etapa y no apunta a ningún elemento («… 'Not found.'» en DIgSILENT).
                    huerfanos[real.GetFullName()] = (real, s)
                    continue
                d = por_elemento.setdefault(elemento.GetFullName(), {'elemento': elemento, 'cubiculos': {}})
                clave = real.GetFullName()
                anterior = d['cubiculos'].get(clave)
                if anterior is None or t > anterior[1]:
                    d['cubiculos'][clave] = (real, t, s)
    hechos: list[dict] = []
    for d in por_elemento.values():
        elemento = d['elemento']
        extremos = EXTREMOS_DE_CLASE.get(elemento.GetClassName())
        # Solo los que siguen apuntando a él en el caso: los de una etapa posterior borrados no cuentan.
        vivos = [x for x in d['cubiculos'].values() if _misma(getattr(x[0], 'obj_id', None), elemento)]
        if extremos is None or len(vivos) <= extremos:
            continue
        vivos.sort(key=lambda x: x[1], reverse=True)
        quedan, sobran = vivos[:extremos], vivos[extremos:]
        ajenos = [x for x in sobran if not x[2].GetParent().loc_name.startswith(PREFIJOS_DEL_CONVERSOR)]
        if ajenos:
            hechos.append({'elemento': elemento.loc_name, 'error': 'el cubículo de más no es de una etapa del '
                           'conversor: no se toca', 'sobran': [f'{x[0].GetParent().loc_name}\\{x[0].loc_name}'
                                                                for x in sobran]})
            continue
        antes = app.GetRecordingStage()
        borrados, etapas = [], []
        for real, _t, etapa in sobran:
            etapa.Activate(1)
            if not _misma(app.GetRecordingStage(), etapa):
                continue
            nombre = f'{real.GetParent().loc_name}\\{real.loc_name}'
            if real.Delete() == 0:
                borrados.append(nombre)
                etapas.append(etapa.GetParent().loc_name)
        if antes is not None and not _misma(app.GetRecordingStage(), antes):
            antes.Activate(1)
        restantes = [x for x in vivos if _misma(getattr(x[0], 'obj_id', None), elemento)]
        hechos.append({'elemento': elemento.loc_name, 'etapas': sorted(set(etapas)), 'borrados': borrados,
                       'quedan': [f'{x[0].GetParent().loc_name}\\{x[0].loc_name}' for x in quedan],
                       'error': None if len(restantes) <= extremos else
                       f'siguen {len(restantes)} cubículos para {extremos} extremos'})
    for real, etapa in huerfanos.values():
        if getattr(real, 'obj_id', None) is not None:
            continue
        nombre = f'{real.GetParent().loc_name}\\{real.loc_name}'
        if not etapa.GetParent().loc_name.startswith(PREFIJOS_DEL_CONVERSOR):
            hechos.append({'elemento': None, 'huerfano': nombre, 'error': 'cubículo sin elemento fuera de una etapa '
                           'del conversor: no se toca'})
            continue
        antes = app.GetRecordingStage()
        etapa.Activate(1)
        borrado = _misma(app.GetRecordingStage(), etapa) and real.Delete() == 0
        if antes is not None and not _misma(app.GetRecordingStage(), antes):
            antes.Activate(1)
        hechos.append({'elemento': None, 'huerfano': nombre, 'etapas': [etapa.GetParent().loc_name],
                       'borrados': [nombre] if borrado else [],
                       'error': None if borrado else 'no se pudo quitar de su etapa'})
    return hechos


def crear_variacion(app, nombre_base: str, etiqueta_etapa: str):
    """Variación nueva con nombre libre y una etapa que **graba** (RF-3, RF-4)."""
    carpeta = app.GetProjectFolder('scheme')
    nombre = nombre_libre(carpeta, 'IntScheme', nombre_base)
    variacion = carpeta.CreateObject('IntScheme', nombre)
    if variacion is None:
        raise RuntimeError(f'no se pudo crear la variación {nombre}')
    caso = app.GetActiveStudyCase()
    hora = int(getattr(caso, 'iStudyTime', 0) or 0)
    instante = fecha_de_etapa_nueva(carpeta, hora)
    nombre_etapa = nombre_pf(f'Etapa_{etiqueta_etapa}')
    # NewStage(…, 1) activa la variación y deja la etapa grabando; devuelve un entero.
    variacion.NewStage(nombre_etapa, instante, 1)
    # Y lleva la hora del caso a la de la etapa: con la fecha propia de RF-74, cada carga
    # nueva la retrasaba y las etapas anteriores quedaban después de la hora del estudio,
    # inactivas aunque su variación lo estuviera (IN191 + TA295, 2026-10-15: 29 etapas
    # retrasaron «Con proyecto» 335 días y el nodo del enlace no existía).
    if caso is not None and int(getattr(caso, 'iStudyTime', 0) or 0) != hora:
        caso.iStudyTime = hora
    etapa = next((s for s in variacion.GetContents('*.IntSstage') if s.loc_name == nombre_etapa), None)
    if etapa is not None and not _misma(app.GetRecordingStage(), etapa):
        etapa.Activate(1)
    if caso is not None and int(getattr(caso, 'iStudyTime', 0) or 0) < hora:
        # Volver a subir la hora no se mantiene (081:RF-78): CA191 + PE194 (2026-11-07), la obra nueva quedó
        # en …149, «Con proyecto» bajó a esa hora y dejó sin aplicar las etapas de fichas (…150) y de SED NTP
        # (…151): 687 barras sin tensión y la obra inactiva (044 y 048, T4). Se adelantan esas etapas.
        etapas_al_dia(app)
    otras = []
    if etapa is not None and not _misma(app.GetRecordingStage(), etapa):
        # Con otras etapas activas de la misma fecha PF puede no dejar grabando ninguna, ni
        # con Activate(1) (manual de PF 2024, 16.5). SI293, 2026-10-12, en una copia del
        # proyecto: con sus cuatro ajustes activos no grababa; sola, la etapa nueva graba y
        # sigue grabando al reactivar las otras… hasta la cuarta. Qué combinación lo impide
        # no lo dice el manual: se prueba y se comprueba al final, sin suponerlo.
        otras = [v for v in app.GetActiveNetworkVariations() if not _misma(v, variacion)]
        for v in otras:
            v.Deactivate()
        etapa.Activate(1)
        for v in otras:
            v.Activate()
    if etapa is None or not _misma(app.GetRecordingStage(), etapa):
        # Activa y vacía, se sumaría a las etapas de la misma fecha que ya impidieron grabar
        # y el siguiente intento fallaría igual. Inactiva tampoco sirve: la obra de enlace
        # de IN191 + TA295 (2026-10-15) se negaba a repetirse porque «ya hay una» con ese
        # nombre; vacía no guarda nada del operador y se borra.
        variacion.Deactivate()
        variacion.Delete()
        detalle = (': DIgSILENT no la deja grabar con estas variaciones activas en la misma '
                   'fecha; desactive las que no hagan falta y repita: '
                   + ', '.join(v.loc_name for v in otras)) if otras else ''
        raise RuntimeError(f'la etapa de {nombre} no quedó grabando: no se escribe nada'
                           + detalle)
    return variacion, etapa


def _misma(a, b) -> bool:
    if a is None or b is None:
        return False
    try:
        return a.GetFullName() == b.GetFullName()
    except Exception:  # noqa: BLE001
        return a is b


#: Por debajo de esto una barra no tiene tensión: está en una isla sin fuente (063:RF-43, 008:RF-29).
UMBRAL_SIN_TENSION = 0.1
#: Desde aquí una barra es de media tensión, en kV (063:RF-44, 008:RF-29).
KV_MINIMO_MT = 1.0


def flujo_de_carga(app, *, extremos: bool = True, monofasicos: bool | None = None) -> dict:
    """``ComLdf`` con lo activo; convergencia y tensiones extremas (RF-18).

    054:RF-7: con líneas o trafos de menos de 3 fases, el flujo desequilibrado; si no, el que
    tenga el caso (un estudio puede haber pedido el desequilibrado a propósito)."""
    from convertersmartgrid.adaptadores.dgs import red_con_monofasicos

    ldf = app.GetFromStudyCase('ComLdf')
    # 042:RF-89: recorrer la red en cada sorteo costaba más que el flujo: quien repite ya lo sabe.
    if red_con_monofasicos(app) if monofasicos is None else monofasicos:
        ldf.iopt_net = 1
    ret = ldf.Execute()
    valido = app.IsLdfValid()
    out = {'return_code': ret, 'ldf_valid': bool(valido), 'converged': ret == 0 and bool(valido)}
    if out['converged'] and extremos:
        tensiones = []
        for bus in app.GetCalcRelevantObjects('*.ElmTerm'):
            try:
                if bus.HasResults():
                    # 082:RF-29: la mínima con la peor fase y la máxima con la más alta, no ``m:u``.
                    fases = tensiones_de_fases(bus)
                    tensiones.append((min(fases) if fases else None, bus.loc_name,
                                      float(getattr(bus, 'uknom', 0) or 0) >= KV_MINIMO_MT,
                                      max(fases) if fases else None))
            except Exception:  # noqa: BLE001, S110
                pass
        # 008:RF-29 (la regla de 063:RF-43 y RF-44): una barra a 0 p.u. es una isla sin fuente, no una caída
        # (un tramo fuera de servicio abierto por sus dos extremos, 080:RF-55, deja la suya así: «vm_min 0,0» en la
        # copia VNR-GIS del 17-11). La mínima y la máxima, en media tensión entre las barras con tensión.
        out['sin_tension'] = sorted(n for _u, n, _mt, alta in tensiones if alta is None or alta <= UMBRAL_SIN_TENSION)
        vivas = [t for t in tensiones if t[3] is not None and t[3] > UMBRAL_SIN_TENSION]
        juzgadas = [t for t in vivas if t[2]] or vivas
        if juzgadas:
            baja, alta = min(juzgadas), max(juzgadas, key=lambda t: (t[3], t[1]))
            out.update(vm_min=baja[0], vm_min_bus=baja[1], vm_max=alta[3], vm_max_bus=alta[1])
    return out


def flujo_de_carga_con_mensajes(app) -> dict:
    """:func:`flujo_de_carga` y, si no converge, ``mensajes``: lo que dice DIgSILENT en su ventana
    de salida (errores y advertencias) para decir por qué (025:RF-66, 008:RF-30).

    La verificación (2026-11-20) decía «no converge» con solo ``return_code 1``; la ventana
    decía «Newton-Raphson … Maximum number of iterations reached». Limpiar la ventana no
    escribe en el proyecto.
    """
    ventana = None
    try:
        ventana = app.GetOutputWindow()
        ventana.Clear()
    except Exception:  # noqa: BLE001, S110 - sin ventana, solo el código del flujo
        ventana = None
    flujo = flujo_de_carga(app)
    if flujo['converged']:
        return flujo
    lineas = []
    if ventana is not None:
        try:
            lineas = [str(x).strip() for x in (ventana.GetContent() or [])]
        except Exception:  # noqa: BLE001, S110
            lineas = []
    # DIgSILENT marca sus líneas con «err  -» y «warn -»; un flujo que no arranca (código 1,
    # IC_11 de TA295 sin su obra, 2026-10-24) no dice «error» ni «converg». Primero las
    # marcadas: el Newton escribe una línea por iteración («Load flow iteration: 0 … 75»).
    marcadas = [x for x in lineas if re.match(r'(?i)(err|warn)\b', x)]
    utiles = marcadas or [x for x in lineas if re.search(r'(?i)error|converg|iteration|iteraci', x)]
    flujo['mensajes'] = utiles[-5:] or [f"el flujo no converge (código {flujo['return_code']})"]
    return flujo


def flujo_con_mensajes(app) -> tuple[bool, list[str]]:
    """El flujo del caso activo y, si no converge, lo que dice DIgSILENT en su ventana de
    salida (errores y advertencias), para decir por qué (025:RF-66)."""
    flujo = flujo_de_carga_con_mensajes(app)
    return bool(flujo['converged']), list(flujo.get('mensajes') or [])


def verificar_con_proyecto(app, caso_con, alimentadores, alims=None, a_mano=()) -> dict:
    """042:RF-152: «Con proyecto» con sus obras como están y el bloque de cargas nuevas recién aplicado: si converge (con
    lo que dice DIgSILENT si no) y qué obras tiene cada alimentador marcado. No escribe nada en el proyecto y deja
    activo el caso que estaba.

    Pisco (2026-12-07): tras el libro nuevo, la escalera se reabría sobre las 11 obras ya hechas. El usuario: «en caso
    con proyecto déjalos los proyectos u obras, solo verifica si converge, ya no hagas cambios».

    042:RF-154: si converge y llegan los alimentadores del proyecto (``alims``), también qué alimentadores con obras
    quedan fuera de la norma (``fuera_de_norma``, con su motivo). Nasca (2026-12-07): NA205 tenía obras, convergía y se
    quedó con una sobrecarga del 248 % porque solo se miraba la convergencia.

    118:RF-74: en los alimentadores de ``a_mano`` (los que el operador cambió en «Con proyecto») ni se reactiva una obra
    apagada ni se saca un banco de servicio: lo dejó así el operador."""
    from convertersmartgrid.aplicacion.obras_pf import obras_apagadas, reparto_del_bloque

    previo = app.GetActiveStudyCase()
    norma: dict = {}
    reactivadas: list[str] = []
    bancos_fuera: dict[str, list[str]] = {}
    try:
        caso_con.Activate()
        # 042:RF-173: las obras que ya existen y quedaron apagadas se reactivan; no se rehacen ni se duplican.
        carpeta = app.GetProjectFolder('scheme') if hasattr(app, 'GetProjectFolder') else None
        todas = {v.loc_name: v for v in (carpeta.GetContents('*.IntScheme', 1) if carpeta else [])}
        for nombre in obras_apagadas(todas, variaciones_activas(app), [f for f in alimentadores if f not in a_mano]):
            if todas[nombre].Activate() == 0:
                reactivadas.append(nombre)
        reparto = reparto_del_bloque(variaciones_activas(app), alimentadores)
        converge, mensajes = flujo_con_mensajes(app)
        if converge and alims is not None and alimentadores:
            # 042:RF-155: la norma de todos los marcados, no solo de los que tienen obras: el que cumple con el bloque
            # sin obras solo se verifica. Nasca (2026-12-08): LL202, LL204, NA102 y NA101 volvían a la escalera
            # «desde cero» sin mirar antes si ya cumplían, y la retoma repetía horas de DIgSILENT.
            norma = _norma_tras_bloque(alims, list(alimentadores))
            # 042:RF-176: el que solo queda fuera por sobretensión prueba con sus bancos fuera de servicio; si cumple, se
            # cierra ahí y no sube la escalera.
            bancos_fuera = bancos_fuera_por_sobretension(app, alims, norma, a_mano)
            if bancos_fuera:
                reparto = reparto_del_bloque(variaciones_activas(app), alimentadores)
    finally:
        if previo is not None:
            previo.Activate()
    return {'caso': getattr(caso_con, 'loc_name', 'Con proyecto'), 'converge': bool(converge),
            'mensajes': mensajes, **reparto, **norma, **({'obras_reactivadas': reactivadas} if reactivadas else {}),
            **({'bancos_fuera': bancos_fuera} if bancos_fuera else {})}


def bancos_en_servicio(elm) -> list:
    """042:RF-176: los bancos de condensadores del alimentador que están en servicio (``ElmShnt`` con ``qcapn`` > 0)."""
    out = []
    for s in elm.GetObjs('ElmShnt') or []:
        try:
            if not int(getattr(s, 'outserv', 0) or 0) and float(getattr(s, 'qcapn', 0) or 0) > 0:
                out.append(s)
        except (TypeError, ValueError):
            continue
    return out


def bancos_fuera_por_sobretension(app, alims, norma: dict, a_mano=()) -> dict[str, list[str]]:
    """042:RF-176: en «Con proyecto» (el caso activo), cada alimentador fuera de norma solo por sobretensión deja sus
    bancos fuera de servicio en su variación (``Obra_banco_fuera_<alimentador>``), corre el flujo y, si cumple la norma,
    se queda así y sale de ``fuera_de_norma``; si no, los bancos vuelven a servicio y la variación recién creada se
    quita. Devuelve, por alimentador, los bancos que quedaron fuera de servicio.

    Usuario (Pisco, 2026-12-12): «si hay sobretensión en barra, solo desactiva el banco, corre el flujo y ve si cumple;
    ahí se cierra sin rehacer nada»."""
    from convertersmartgrid.aplicacion.obras_pf import NOMBRE_BANCOS_FUERA, fuera_de_norma_tras_bloque, solo_sobretension

    import ajuste_cabecera_pf as ajuste

    fuera, estados, lim = norma.get('fuera_de_norma') or {}, norma.get('estados') or {}, norma.get('limites') or {}
    if not fuera or not lim:
        return {}
    limites = (lim['tension_min_pu'], lim['tension_max_pu'], lim['cargabilidad_max_pct'])
    apagados: dict[str, list[str]] = {}
    for f in list(fuera):
        elm = alims.elm.get(f)
        if elm is None or f in a_mano or not solo_sobretension(estados.get(f) or {}, *limites):
            continue
        bancos = bancos_en_servicio(elm)
        if not bancos:
            continue
        variacion, creada = ajuste.variacion_grabando(app, NOMBRE_BANCOS_FUERA.format(f), 'banco_fuera')
        for s in bancos:
            s.outserv = 1
        converge, _mensajes = flujo_con_mensajes(app)
        nuevo = estado_de_norma(elm) if converge else None
        if nuevo is not None and not fuera_de_norma_tras_bloque({f: nuevo}, *limites):
            apagados[f] = [s.loc_name for s in bancos]
            estados[f] = nuevo
            fuera.pop(f, None)
            print(f'{f}: con {", ".join(apagados[f])} fuera de servicio cumple la norma.', flush=True)
            continue
        for s in bancos:
            s.outserv = 0
        if creada:
            variacion.Deactivate()
            variacion.Delete()
        print(f'{f}: con sus bancos fuera de servicio sigue fuera de norma; los bancos vuelven a servicio.',
              flush=True)
    if apagados:
        flujo_con_mensajes(app)
    return apagados


def estado_de_norma(elm) -> dict:
    """042:RF-154, RF-155: con el flujo que acaba de converger, la tensión mínima y la máxima del alimentador en sus
    barras de media (por su peor fase, 082:RF-29), con su barra, y la mayor cargabilidad de sus líneas y transformadores
    con su elemento: lo mismo que juzgan la escalera y el diagnóstico (091:RF-40).

    Se lee del ``ElmFeeder`` en el momento, sin la caché de los alimentadores: las obras de «Con proyecto» añaden tramos
    y transformadores que no estaban cuando se llenó con otro caso activo."""
    tensiones, cargas, sin_leer = [], [], []
    for b in elm.GetObjs('ElmTerm') or []:
        try:
            # 042:RF-155: solo las barras de media, como la escalera y el diagnóstico (091:RF-40). Usuario (2026-12-10):
            # «solo en media tensión, no metas para nada barra de baja tensión».
            if float(getattr(b, 'uknom', 0) or 0) >= KV_MINIMO_MT and b.HasResults():
                fases = tensiones_de_fases(b)
                vivas = [u for u in fases if u > UMBRAL_SIN_TENSION]
                if vivas:
                    tensiones.append((min(vivas), max(vivas), b.loc_name))
        except Exception as exc:  # noqa: BLE001 - una barra sin resultados no decide, pero se dice cuál (ADR-005)
            sin_leer.append(f'{getattr(b, "loc_name", "?")}: {type(exc).__name__}')
    # 042:RF-175 (091:RF-57; usuario, 2026-12-12: «las cargabilidades de los trafos o SED no deberían ser juzgatorias, solo
    # informativas»): la cargabilidad que se juzga es la de las líneas; la de los transformadores se informa aparte.
    trafos = []
    for clase, destino in (('ElmLne', cargas), ('ElmTr2', trafos)):
        for o in elm.GetObjs(clase) or []:
            c = _num(o, 'c:loading')
            if c is not None:
                destino.append((c, o.loc_name))
    baja = min(tensiones, key=lambda t: t[0]) if tensiones else None
    alta = max(tensiones, key=lambda t: t[1]) if tensiones else None
    cab = cabecera_de(elm)
    try:
        fuente = max(tensiones_de_fases(cab)) if cab is not None and cab.HasResults() and tensiones_de_fases(cab) else None
    except Exception:  # noqa: BLE001 - sin la cabecera, la tensión alta se juzga como siempre
        fuente = None
    return {'tension_minima': [baja[0], baja[2]] if baja else None,
            'tension_maxima': [alta[1], alta[2]] if alta else None,
            'cargabilidad_maxima': list(max(cargas)) if cargas else None,
            'cargabilidad_transformador': list(max(trafos)) if trafos else None,     # informativa
            'tension_fuente': fuente,
            **({'barras_sin_leer': sin_leer} if sin_leer else {})}


def _norma_tras_bloque(alims, con_obras: list[str]) -> dict:
    """042:RF-154: ``estados`` y ``fuera_de_norma`` de los alimentadores con obras, con los límites del perfil (011:RF-35).
    Si no se puede medir, se dice en ``norma_error`` y la verificación sigue como la de la RF-152."""
    from convertersmartgrid.aplicacion.estudios_pf import limites_de_perfil
    from convertersmartgrid.aplicacion.obras_pf import fuera_de_norma_tras_bloque

    try:
        lim = limites_de_perfil()
        estados = {f: estado_de_norma(alims.elm[f]) for f in con_obras if alims.elm.get(f) is not None}
        return {'estados': estados,
                'limites': {'tension_min_pu': lim.tension_min_pu, 'tension_max_pu': lim.tension_max_pu,
                            'cargabilidad_max_pct': lim.cargabilidad_max_pct},
                'fuera_de_norma': fuera_de_norma_tras_bloque(estados, lim.tension_min_pu, lim.tension_max_pu,
                                                             lim.cargabilidad_max_pct)}
    except Exception as exc:  # noqa: BLE001 - sin la norma, la verificación de la RF-152 vale igual; se dice
        return {'norma_error': f'{type(exc).__name__}: {exc}'}


def _carga_kva_de_la_sed(trafo) -> float:
    """S de las cargas en servicio de la SED del transformador, en kVA (MW y Mvar, 035:RF-14)."""
    padre = trafo.GetParent() if hasattr(trafo, 'GetParent') else None
    total_p = total_q = 0.0
    for c in (padre.GetContents('*.ElmLod', 1) if padre is not None else []) or []:
        if int(getattr(c, 'outserv', 0) or 0):
            continue
        escala = escala_de_carga(c)
        total_p += float(getattr(c, 'plini', 0.0) or 0.0) * escala
        total_q += float(getattr(c, 'qlini', 0.0) or 0.0) * escala
    return 1000.0 * math.hypot(total_p, total_q)


def _kva_del_trafo(trafo) -> float | None:
    tipo = getattr(trafo, 'typ_id', None)
    kva = float(getattr(tipo, 'strn', 0) or 0) * 1000.0 * max(1, int(getattr(trafo, 'ntnum', 1) or 1))
    return kva or None


def variaciones_del_conversor_apagadas(app, proyecto: str) -> list[dict]:
    """008:RF-31: ``Fichas_<proyecto>`` y ``SED_NTP_<proyecto>`` que existen y no están activas, sin activarlas.

    Lo que hay en sus etapas se lee como está guardado (008:RF-18: la verificación no escribe ni activa nada). De cada una:
    cuántos transformadores tiene su etapa y, de esos, cuántos quedan por encima del 100 % con lo activo (las cargas de su
    SED frente a los kVA del archivo). El 2026-11-20 la calibración dejó las cargas para los de ``SED_NTP_`` y el servidor
    la apagó: 7 transformadores, todos por encima del 100 %, el más cargado al 2 048 %, y nadie lo decía.
    """
    from convertersmartgrid.aplicacion.escaneo import PREFIJOS_CATALOGO

    carpeta = app.GetProjectFolder('scheme') if hasattr(app, 'GetProjectFolder') else None
    if carpeta is None:
        return []
    todas = carpeta.GetContents('*.IntScheme', 1) or []
    activas = list(app.GetActiveNetworkVariations() or [])
    activos = None
    out: list[dict] = []
    for prefijo in PREFIJOS_CATALOGO:
        nombre = nombre_pf(f'{prefijo}{proyecto}')
        variacion = next((v for v in todas if v.loc_name == nombre or v.loc_name.startswith(nombre + '(')), None)
        if variacion is None or any(a is variacion or _misma(variacion, a) for a in activas):
            continue
        fila = {'variacion': variacion.loc_name, 'transformadores': 0, 'objetos': 0,
                'sobre_100': None, 'maxima_pct': None, 'aviso': ''}
        try:
            trafos = []
            for etapa in variacion.GetContents('*.IntSstage') or []:
                fila['objetos'] += len(etapa.GetContents('*', 1) or [])
                trafos += list(etapa.GetContents('*.ElmTr2', 1) or [])
            nombres = sorted({t.loc_name for t in trafos})
            fila['transformadores'] = len(nombres)
            if nombres:
                if activos is None:
                    activos = {t.loc_name: t for t in (app.GetCalcRelevantObjects('*.ElmTr2') or [])}
                pct = []
                for nombre_tr in nombres:
                    tr = activos.get(nombre_tr)
                    kva = _kva_del_trafo(tr) if tr is not None else None
                    if kva:
                        pct.append(100.0 * _carga_kva_de_la_sed(tr) / kva)
                if pct:
                    fila['sobre_100'] = sum(1 for x in pct if x > 100.0)
                    fila['maxima_pct'] = round(max(pct), 1)
        except Exception as exc:  # noqa: BLE001 - el aviso va igual, sin las cifras que no se pudieron leer
            fila['lectura'] = f'{type(exc).__name__}: {exc}'
        if fila['transformadores']:
            texto = (f"«{fila['variacion']}» existe y está apagada: sus {fila['transformadores']} transformadores "
                     'vuelven a los kVA del archivo')
            if fila['sobre_100'] is not None:
                texto += f"; {fila['sobre_100']} quedan por encima del 100 % con lo activo"
                if fila['sobre_100']:
                    texto += f" (el más cargado, al {fila['maxima_pct']:.0f} %)"
        else:
            texto = f"«{fila['variacion']}» existe y está apagada: sus {fila['objetos']} cambios no se aplican"
        fila['aviso'] = texto + '. No se activa al verificar; una calibración la enciende.'
        out.append(fila)
    return out


def estado_del_alimentador(alims, feeder: str) -> dict:
    """Tensión mínima de media y tramos sobre el 100 % con el último flujo que convergió."""
    tensiones = []
    for b in alims.objetos(feeder, 'ElmTerm'):
        try:
            if float(getattr(b, 'uknom', 0) or 0) >= 1.0 and b.HasResults():
                if (u := u_minima_de_fases(b)) is not None:                  # 082:RF-29
                    tensiones.append((u, b.loc_name))
        except Exception:  # noqa: BLE001, S110
            pass
    sobre = []
    for ln in alims.objetos(feeder, 'ElmLne'):
        try:
            c = float(ln.GetAttribute('c:loading'))
        except Exception:  # noqa: BLE001, S110
            continue
        if c > 100.0:
            sobre.append((c, ln.loc_name))
    sobre.sort(reverse=True)
    return {'tension_minima': min(tensiones) if tensiones else None,
            'sobrecargados': len(sobre), 'peor_tramo': sobre[0] if sobre else None}


def _num_es(x: float, decimales: int) -> str:
    return f'{x:,.{decimales}f}'.replace(',', ' ').replace('.', ',')


def motivo_de_carga(sed: str, feeder: str | None, kw: float | None, antes: dict,
                    mensajes: list[str]) -> dict:
    """Con qué carga deja de converger «Cargas nuevas» y por qué, para la web (025:RF-66)."""
    partes = [f'con {sed}' + (f' ({feeder}' + (f', {_num_es(kw, 0)} kW' if kw else '') + ')' if feeder else '')
              + ' el flujo ya no converge; queda inactiva']
    u = antes.get('tension_minima')
    if u:
        partes.append(f'justo antes, la tensión mínima de {feeder} era {_num_es(u[0], 3)} p.u. en {u[1]}')
    if antes.get('sobrecargados'):
        c, n = antes['peor_tramo']
        partes.append(f"{antes['sobrecargados']} tramos sobre el 100 % (el peor, {n}, al {_num_es(c, 0)} %)")
    if mensajes:
        partes.append('DIgSILENT: ' + ' | '.join(mensajes[-3:]))
    return {'sed': sed, 'alimentador': feeder, 'kw': kw, 'antes': antes, 'mensajes': mensajes,
            'texto': '; '.join(partes) + '.'}


def _a_cargas_nuevas(app, c011, casos, anio, alims, plan, informe, variaciones) -> None:
    """«Cargas nuevas <año>» con estas variaciones de carga, una a una (025:RF-61 a RF-66)."""
    filas = {nombre_pf(str(n.get('sed') or '')): n for n in plan.get('nuevas') or []}

    def de(v):
        """SED, alimentador y kW de una variación ``Carga_<SED>_<alim>_…``."""
        for clave in sorted(filas, key=len, reverse=True):
            if clave and v.loc_name.startswith(f'Carga_{clave}_'):
                f = filas[clave]
                kw = f.get('kw')
                return str(f.get('sed')), f.get('alimentador') or None, float(kw) if kw is not None else None
        return v.loc_name, None, None

    def antes(_app, v):
        _sed, feeder, _kw = de(v)
        return estado_del_alimentador(alims, feeder) if feeder in alims.elm else {}

    def explicar(v, previo, mensajes):
        sed, feeder, kw = de(v)
        return motivo_de_carga(sed, feeder, kw, previo, mensajes)

    # 042:RF-200: las cargas del bloque viven en «Cargas nuevas», no en «Con proyecto»: primero las de esta inserción,
    # en su orden, y después las de otras inserciones que allí están activas. Un proyecto de antes, sin «Cargas
    # nuevas», las toma por última vez de «Con proyecto».
    # Solo en el camino del proyecto nuevo (042:RF-192: «no modifiques el flujo del existente o actualización»); el
    # existente sigue tomando las cargas de «Con proyecto» (025:RF-63).
    nuevo = bool(plan.get('flujo_nuevo'))
    previo = (c011.caso_cargas_nuevas(app, anio) if nuevo else None) or casos['con']
    previo.Activate()
    otras = [v for v in (app.GetActiveNetworkVariations() or []) if c011.es_de_carga_nueva(v)]
    if not nuevo:
        nombres = {v.loc_name for v in otras}
        variaciones = [v for v in variaciones if v.loc_name in nombres]
    vistas: set[str] = set()
    variaciones = [v for v in variaciones if not (v.loc_name in vistas or vistas.add(v.loc_name))]
    variaciones += sorted((v for v in otras if v.loc_name not in vistas), key=lambda v: v.loc_name)
    # 025:RF-79 a RF-83: copia fresca de «Sin proyecto» en cada inserción, comparada objeto a objeto en los
    # alimentadores marcados antes de activar las cargas. En el proyecto nuevo «Con proyecto» no se compara ni se
    # verifica aquí: recibe después las mismas cargas (042:RF-200).
    out = c011.cargas_nuevas(app, casos['sin'], anio, variaciones, flujo_con_mensajes,
                             antes=antes, explicar=explicar, feeders=alims.elegidos,
                             con=None if nuevo else casos['con'])
    informe['cargas_nuevas'] = out
    informe['avisos'] += out['avisos']
    nuevas = c011.caso_cargas_nuevas(app, anio) if nuevo else None
    if out.get('converge') and nuevas is not None:
        # 042:RF-200: «Con proyecto», copia de «Cargas nuevas» convergido, con sus obras; nada de cargas aparte.
        hecho = c011.con_copia_de_cargas_nuevas(app, casos['con'], nuevas, anio)
        informe['con_desde_cargas_nuevas'] = hecho
        informe['avisos'] += hecho['avisos']
        casos['con'] = c011.caso(app, 'con', anio) or casos['con']


def tecnico_economico(app, tec: dict) -> dict:
    """``ComTececo`` sobre las variaciones activas del caso, como hacía el lote.

    Solo se sobrescriben los ajustes que decide el plan; el resto queda como lo dejó el
    operador (manual, 12.8).
    """
    orden = app.GetFromStudyCase('ComTececo')
    if orden is None:
        return {'ok': False, 'error': 'el caso de estudio no admite la orden ComTececo'}
    for attr, valor in (tec.get('comtececo') or {}).items():
        orden.SetAttribute(attr, valor)
    ventana = app.GetOutputWindow()
    try:
        ventana.Clear()
    except Exception:  # noqa: BLE001, S110
        pass
    rc = orden.Execute()
    lineas = [str(x) for x in (ventana.GetContent() or [])]
    resumen = [ln for ln in lineas
               if any(k in ln for k in ('NPV', 'Net Present', 'Total', 'Error', 'error'))][-40:]
    return {'ok': rc == 0, 'return_code': rc, 'parametros': tec.get('parametros'), 'resumen': resumen}


# =========================================================================== base (spec 007)
def variaciones_activas(app) -> list[str]:
    """Nombres de las variaciones activas, para el informe (spec 007, RF-8)."""
    try:
        return sorted(v.loc_name for v in (app.GetActiveNetworkVariations() or []))
    except Exception:  # noqa: BLE001 - versiones sin el método: no se informa
        return []


def variaciones_de_la_base(app, base: dict | None) -> tuple[list, list[str]]:
    """Las variaciones de la base que existen y los nombres de las que no (RF-7)."""
    if not base:
        return [], []
    carpeta = app.GetProjectFolder('scheme')
    por_nombre = {v.loc_name: v for v in (carpeta.GetContents('*.IntScheme', 1) if carpeta else [])}
    nombres = list(base.get('variaciones') or [])
    return [por_nombre[n] for n in nombres if n in por_nombre], [n for n in nombres if n not in por_nombre]


def nombre_de_carga(carpeta, sed: str, feeder: str, stamp: str, usados: set[str]) -> str:
    """``Carga_<SED>_<alimentador>_<stamp>``, sin repetir una variación existente (RF-10).

    ``usados`` lleva los nombres ya dados en esta ejecución: al simular no se crea nada,
    y dos cargas no pueden anunciar el mismo nombre.
    """
    # 040:RF-10: se recorta la SED, nunca el alimentador ni el sello. Con todo recortado al
    # final, «Carga_SU_Predio_3H_MINING_GROUP_SAC_NA20» perdió NA293 (2026-10-31): ni el índice
    # de las cargas creadas ni los casos la reconocían, y se habría creado otra vez.
    cola = nombre_pf(f'_{feeder}_{stamp}' if stamp else f'_{feeder}')
    base = nombre_pf(f'Carga_{sed}')[:max(MAX_NOMBRE - len(cola), len('Carga_') + 1)] + cola
    base = base[:MAX_NOMBRE]
    existentes = {o.loc_name for o in carpeta.GetContents('*.IntScheme')} | usados if carpeta else usados
    nombre, n = base, 2
    while nombre in existentes:
        sufijo = f'_{n}'
        nombre, n = base[:MAX_NOMBRE - len(sufijo)] + sufijo, n + 1
    usados.add(nombre)
    return nombre


def medir_estado(app, alims: Alimentadores, feeders: list[str]) -> dict:
    """Un flujo y, por alimentador, su cabecera, sus pérdidas y su tensión mínima.

    Pérdidas = kW que entra por la cabecera − Σ kW de sus cargas (plan de la spec 007).
    Las cargas y barras se piden al ``ElmFeeder`` en cada medida, sin la caché de
    ``Alimentadores``: la carga nueva solo existe mientras su variación está activa.
    """
    flujo = flujo_de_carga(app)
    out = {'converged': flujo['converged'], 'vm_min': flujo.get('vm_min'),
           'vm_min_bus': flujo.get('vm_min_bus'), 'feeders': {}}
    for feeder in feeders:
        fila = {'cabecera': None, 'perdidas_kw': None, 'vm_min': None, 'vm_min_bus': None, 'motivo': None}
        elm = alims.elm.get(feeder)
        if not flujo['converged']:
            fila['motivo'] = 'el flujo de carga no converge'
        elif elm is None or getattr(elm, 'obj_id', None) is None:
            fila['motivo'] = 'sin ElmFeeder con cabecera'
        else:
            medida = leer_cabecera(elm)
            if medida.converge:
                # 007:RF-41: lo que consume cada carga en el flujo, no su plini escrita. PRUEBA_007
                # (2026-11-05): TM195 daba −4 573 kW; sus escaladas consumen plini × scale0.
                kw_cargas = sum(consumo_kw(o) for o in elm.GetObjs('ElmLod')
                                if not getattr(o, 'outserv', 0))
                fila.update(cabecera={'kw': medida.kw, 'kvar': medida.kvar},
                            perdidas_kw=medida.kw - kw_cargas)
            else:
                fila['motivo'] = medida.motivo
            # 008:RF-29 también por alimentador: la mínima entre las barras con tensión y de media si las hay, por su
            # ``uknom`` y no por su nombre, para cualquier proyecto. NA(1), 11-12: NA205 daba 0,857 en SE50096_BT,
            # una barra de baja, y escondía la mínima de media.
            vivas = [(u, b.loc_name, float(getattr(b, 'uknom', 0) or 0) >= KV_MINIMO_MT)
                     for b in elm.GetObjs('ElmTerm')                                            # 082:RF-29
                     if b.HasResults() and (u := u_minima_de_fases(b)) is not None and u > UMBRAL_SIN_TENSION]
            tensiones = sorted(t[:2] for t in ([t for t in vivas if t[2]] or vivas))
            if tensiones:
                fila['vm_min'], fila['vm_min_bus'] = tensiones[0]
        out['feeders'][feeder] = fila
    return out


def _resta(x, y):
    return None if x is None or y is None else x - y


def diferencia(con: dict, sin: dict | None, feeder: str) -> dict | None:
    """Con proyecto menos sin proyecto en la cabecera, las pérdidas y la tensión mínima (RF-33)."""
    a = (con.get('feeders') or {}).get(feeder) or {}
    b = ((sin or {}).get('feeders') or {}).get(feeder) or {}
    if not a.get('cabecera') or not b.get('cabecera'):
        return None
    return {'kw': a['cabecera']['kw'] - b['cabecera']['kw'],
            'kvar': a['cabecera']['kvar'] - b['cabecera']['kvar'],
            'perdidas_kw': _resta(a.get('perdidas_kw'), b.get('perdidas_kw')),
            'vm_min': _resta(a.get('vm_min'), b.get('vm_min'))}


# =========================================================================== orquestación
def _crearian(r: dict, variacion: str) -> dict:
    """Lo que se haría con la carga (RF-18; 016:RF-49: el tramo y si se parte)."""
    partir = r.get('partir')
    return {'sed': r['fila']['sed'], 'barra': r['barra'].loc_name, 'criterio': r['criterio'],
            'tramo': partir['tramo'] if partir else None, 'parte': bool(partir),
            'fraccion': round(partir['fraccion'], 4) if partir else None,
            'distancia_m': r['distancia_m'], 'cable': con_cable(r['distancia_m']),
            'tipo_linea': getattr(r['tipo'], 'loc_name', None),
            'origen_tipo_linea': r['origen_tipo'] or None, 'tension_mt_kv': r['tension_mt_kv'],
            'tension_bt_kv': r['tension_bt_kv'], 'variacion': variacion, 'nota': r.get('nota'),
            'fases': int(r.get('fases') or 3),
            **_ubicacion_y_linea(r),                                                   # 004:RF-72, RF-78
            'ampliacion': ({k: r['ampliacion'][k] for k in ('sed', 'barra', 'criterio', 'distancia_m')}
                           if r.get('ampliacion') else None)}


def _ubicacion_y_linea(r: dict) -> dict:
    """004:RF-72, RF-76, RF-78: el nodo más cercano medido antes de conectar, la longitud de la línea de conexión que
    se crea (ninguna si se engancha en la barra) y la carga que reemplaza."""
    d = r.get('distancia_m')
    return {'ubicacion': r['fila'].get('ubicacion'), 'radio_m': r.get('radio_m'),
            'longitud_linea_m': (round(float(d), 1) if (d is not None and con_cable(d) and not r.get('ampliacion'))
                                 else None),
            'reemplaza': r.get('reemplaza')}


def variaciones_que_sobran(no_creadas: list[dict], resueltas: dict, por_nombre: dict, c011) -> list[dict]:
    """Variaciones de carga nueva que guardan una fila duplicada o una ampliación creada como
    SED nueva (040:RF-6, RF-7), con su motivo. Nunca una que se reutiliza ni una que no sea
    ``Carga_…`` (040:RF-8)."""
    conservadas = {x['variacion'] for x in no_creadas if x.get('reutilizada')}
    out: dict[str, dict] = {}

    def anotar(nombres, sed, motivo):
        for n in nombres or []:
            v = por_nombre.get(n)
            if v is not None and c011.es_de_carga_nueva(v) and n not in conservadas and n not in out:
                out[n] = {'variacion': n, 'sed': sed, 'motivo': motivo}

    for x in no_creadas:
        if x.get('rechazada'):
            motivo = f"su fila se rechazó por su ubicación: {x.get('motivo')}"
        elif x.get('duplicada_de'):
            motivo = f"fila duplicada de {x['duplicada_de']} en el libro"
        elif x.get('reutilizada') and str(x.get('motivo', '')).startswith('ampliación'):
            motivo = 'la ampliación se creó antes como SED nueva'
        elif x.get('fuera_del_libro'):
            # 004:RF-76: el libro nuevo ya no la trae en su alimentador. Pisco (11-12, libro v3): diez cargas de los
            # libros del 03-12 y 07-12 salían con «la carga ya está en None», que no dice por qué se retira.
            motivo = x.get('motivo') or 'ninguna fila del libro la reclama: se retira del bloque'
        else:
            motivo = f"la carga ya está en {x.get('variacion')}"
        anotar(x.get('eliminar'), x['sed'], motivo)
    for lista in resueltas.values():
        for r in lista:
            if r.get('reemplaza'):
                motivo = f"cambió {', '.join(r['reemplaza']['cambios'])}; se reemplaza la carga anterior"
            elif r.get('ampliacion'):
                motivo = f"ampliación de {r['ampliacion']['sed']} creada antes como SED nueva"
            else:
                motivo = 'sobra'
            anotar(r.get('eliminar'), r['fila']['sed'], motivo)
    return [out[n] for n in sorted(out)]


def eliminar_variaciones(app, lista: list[dict], por_nombre: dict) -> list[dict]:
    """Desactiva en cada caso de estudio y elimina las variaciones de ``lista`` (040:RF-6).

    En DIgSILENT las variaciones activas son de cada caso: borrar una que sigue activa en otro
    caso deja ese caso con una referencia rota. Deja activo el caso que lo estaba.
    """
    objs = [por_nombre[x['variacion']] for x in lista]
    proyecto = app.GetActiveProject()
    previo = app.GetActiveStudyCase()
    estudio = app.GetProjectFolder('study')
    for caso in (estudio.GetContents('*.IntCase', 1) if estudio else []):
        caso.Activate()
        activas = list(app.GetActiveNetworkVariations() or [])
        for v in objs:
            if v in activas:
                v.Deactivate()
    if previo is not None:
        previo.Activate()
    hechas = []
    for x, v in zip(lista, objs):
        try:
            v.Deactivate()
            fallo = borrar_en_su_proyecto(v, proyecto)                     # 084:RF-26
        except Exception as exc:  # noqa: BLE001 - una que no se borra no impide las demás
            fallo = f'{type(exc).__name__}: {exc}'
        hechas.append({**x, 'eliminada': not fallo, **({'error': str(fallo)} if fallo else {})})
    return hechas


def _casos_011():
    """``tools/casos_pf.py``, que importa este módulo: por eso no se importa arriba."""
    try:
        import casos_pf
    except ImportError:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import casos_pf
    return casos_pf


def ejecutar(app, plan: dict, *, simular: bool, cancelado=lambda: False) -> tuple[dict, int]:
    """Aplica (o simula) el plan en el proyecto. Devuelve (informe, código de salida).

    Spec 007: la base (las variaciones del ajuste) se activa primero; las demandas van a
    su variación, que forma con la base el estado sin proyecto; se mide ese estado una
    vez, y cada carga nueva se crea en su propia variación, se mide con proyecto y se
    desactiva antes de la siguiente. Al terminar queda activa la base y ninguna carga.
    """
    proyecto = activar_proyecto(app, plan['project'], plan.get('folder'))
    if proyecto is None:
        return {'error': f"no existe el proyecto {plan['project']!r} en la carpeta "
                         f"{plan.get('folder')!r} de DIgSILENT"}, 2
    alims = Alimentadores(app, proyecto, plan['feeders'])
    base = plan.get('base') or None
    informe = {
        'project': proyecto.loc_name, 'project_path': plan['project'],
        'modo': 'simular' if simular else 'aplicar',
        'feeders': [], 'avisos': list(plan.get('avisos') or []), 'cancelado': False,
        'sin_alimentador': [], 'ambiguas': [], 'no_creadas': [], 'cargas': [],
        'base': base, 'variaciones_activas_inicio': variaciones_activas(app),
        'calibradas_cambiadas': list(plan.get('calibradas_cambiadas') or []),
    }
    variaciones_base, faltan = variaciones_de_la_base(app, base)
    if faltan:
        # RF-7: sin su base, las cargas se sumarían a otra red: no se aplica nada.
        return {**informe, 'error': f"la variación base {', '.join(faltan)} ya no existe en el "
                                    'proyecto: no se aplica nada'}, 2
    if alims.sin_elm:
        informe['avisos'].append('sin ElmFeeder (se buscó en todo el proyecto): '
                                 + ', '.join(alims.sin_elm))
    asignadas, omitidas, ambiguas = resolver_demandas(alims, plan.get('demandas') or [])
    # 015:RF-16, RF-17, RF-28: las demandas van a «Sin proyecto» y las cargas nuevas a «Con
    # proyecto», que se crean si faltan, solo con el «Caso base» verificado (014:RF-19).
    # Al simular no se crea nada.
    c011 = _casos_011()
    # 025:RF-36, RF-38: con la base calibrada en un año, en los casos de ese año; los de
    # otro año no se tocan.
    anio = c011.anio_del_plan(plan)
    nombre_sin, nombre_con = c011.nombre_caso('sin', anio), c011.nombre_caso('con', anio)
    casos = c011.tres_casos(app, anio)
    if not simular and not casos and (plan.get('nuevas') or plan.get('demandas')):
        pedido = {'project': plan['project'], 'folder': plan.get('folder'),
                  'feeders': list(plan['feeders']), 'anio_casos': anio}
        if 'caso_base_sin_verificar' in plan:
            pedido['caso_base_sin_verificar'] = plan['caso_base_sin_verificar']
        preparados, rc = c011.preparar_con(app, pedido)
        if rc:
            return {**informe, 'error': preparados.get('error')}, 2
        if any((preparados.get('casos') or {}).get(r, {}).get('creado') for r in ('sin', 'con')):
            informe['casos_preparados'] = preparados.get('casos')
        casos = c011.tres_casos(app, anio)
    if casos and not simular:
        # 014:RF-31 a RF-34: lo hecho a mano en «Sin proyecto», también en «Con proyecto»,
        # antes de apagar ningún escenario para escribir.
        informe['sin_a_con'] = c011.sin_a_con_proyecto(app, casos)
        informe['avisos'] += informe['sin_a_con']['avisos']
    # 014:RF-23: una vez por trabajo, no por carga.
    # 040:RF-13: las variaciones de carga nueva de todos los alimentadores del proyecto, no solo de los elegidos.
    red_base = app.GetProjectFolder('netdat')
    del_proyecto = sorted({*alims.elegidos, *(f.loc_name for f in (red_base.GetContents('*.ElmFeeder', 1)
                                                                    if red_base is not None else []))})
    ya = {'indice': indice_de_cargas_nuevas(app, del_proyecto, alims),
          'red': nombres_en_red(app, alims, casos['con']) if casos else None}
    resueltas, no_creadas, avisos = resolver_nuevas(alims, proyecto, plan.get('nuevas') or [], ya,
                                                    minima_m=plan.get('minima_m'),
                                                    repetidas=plan.get('repetidas_del_libro'),
                                                    tope_m=plan.get('distancia_max_al_nodo_m'),      # 004:RF-73
                                                    rechazadas=plan.get('ubicaciones_rechazadas'),   # 004:RF-121
                                                    filas_del_libro=plan.get('filas_del_libro'))     # 099:RF-13
    informe['reutilizadas'] = [x for x in no_creadas if x.get('reutilizada')]
    # 004:RF-77: antes de conectar, lo que ya está en DIgSILENT, con su nombre, su punto y su potencia.
    informe['ya_en_digsilent'] = (
        [{**x['existente'], 'sed': x['sed']} for x in no_creadas if x.get('existente')]
        + list(ya.get('en_digsilent') or []))
    por_nombre_var = {v.loc_name: v for v in (app.GetProjectFolder('scheme').GetContents('*.IntScheme', 1)
                                              if app.GetProjectFolder('scheme') else [])}
    reutilizadas = [por_nombre_var[x['variacion']] for x in informe['reutilizadas']
                    if x['variacion'] in por_nombre_var] if casos else []
    informe['sin_alimentador'], informe['ambiguas'], informe['no_creadas'] = omitidas, ambiguas, no_creadas
    informe['avisos'] += avisos
    informe['duplicadas'] = [x for x in no_creadas if x.get('duplicada_de')]          # 040:RF-1
    sobran = variaciones_que_sobran(no_creadas, resueltas, por_nombre_var, c011)
    if simular:
        informe['eliminarian'] = sobran
    elif sobran:
        # 040:RF-6: antes de crear nada, para que «Con proyecto» no sume dos veces una carga.
        informe['eliminadas'] = eliminar_variaciones(app, sobran, por_nombre_var)
        for x in informe['eliminadas']:
            informe['avisos'].append(
                f"{x['variacion']} ({x['sed']}): {'eliminada' if x['eliminada'] else 'no se pudo eliminar'}"
                f" del proyecto: {x['motivo']}" + (f"; DIgSILENT: {x['error']}" if x.get('error') else '')
                + '.')
    if not simular:
        # 040:RF-11: la reutilizada cuyo nombre ya no dice su alimentador se renombra, para
        # que los casos (casos_pf.clasificar) la cuenten como carga de ese alimentador.
        nombres_dados: set[str] = set()
        for x in informe['reutilizadas']:
            v = por_nombre_var.get(x['variacion'])
            if (v is None or not x.get('alimentador')
                    or c011._de_alimentador(v.loc_name, 'Carga_', list(alims.elegidos))):
                continue
            viejo = v.loc_name
            v.loc_name = nombre_de_carga(app.GetProjectFolder('scheme'), x['sed'], x['alimentador'],
                                         plan.get('stamp') or '', nombres_dados)
            x['variacion'], x['renombrada_de'] = v.loc_name, viejo
            informe['avisos'].append(f"{viejo} ({x['sed']}): su nombre ya no decía el alimentador; "
                                     f"se renombra {v.loc_name}.")
        for x in informe['reutilizadas']:                                               # 004:RF-150
            v = por_nombre_var.get(x['variacion'])
            cambio = transformador_a_su_demanda(app, v, plan) if v is not None else None
            if cambio:
                informe.setdefault('transformadores_corregidos', []).append({**cambio, 'sed': x['sed']})
                informe['avisos'].append(
                    f"{x['sed']}: su transformador de {cambio['antes_kva']:g} kVA no lleva sus "
                    f"{cambio['demanda_kva']:.0f} kVA; pasa a {cambio['unidades']} × {cambio['kva']:g} kVA de la ficha.")
            linea = linea_a_su_demanda(v, float((plan.get('limites') or {}).get('cargabilidad_max_pct') or 100.0)) \
                if v is not None else None                                               # 118:RF-53
            if linea:
                informe.setdefault('lineas_corregidas', []).append({**linea, 'sed': x['sed']})
                informe['avisos'].append(f"{x['sed']}: su línea {linea['linea']} no lleva sus {linea['corriente_a']:.0f} A; "
                                         f"pasa de {linea['circuitos_antes']} a {linea['circuitos']} circuitos.")
    carpeta = app.GetProjectFolder('scheme')
    stamp = plan.get('stamp') or ''
    nombre_demandas = plan.get('variacion_demandas') or plan.get('variacion') or f'Demandas_{stamp}'

    if simular:
        usados: set[str] = set()
        if any(asignadas.values()):
            # 015:RF-27: las demandas, en el escenario de «Sin proyecto», sin variación.
            informe['demandas_en'] = nombre_sin
        for feeder in alims.elegidos:
            informe['feeders'].append({
                'feeder': feeder,
                'actualizarian': [{'sed': f['sed'], 'antes': foto_carga(o),
                                   'despues': {'kw': f['kw'], 'kvar': f['kvar']}}
                                  for f, o in asignadas[feeder]],
                # RF-18: la barra, el criterio y la variación que tendría cada carga.
                'crearian': [_crearian(r, nombre_de_carga(carpeta, r['fila']['sed'], feeder, stamp, usados))
                             for r in resueltas[feeder]],
            })
        # 008:RF-21: simular no toca nada; las activas al terminar son las de antes. Sin esto la web
        # decía «al terminar: ninguna» (PRUEBA_007, 2026-11-06), como la rama de abajo el 2026-10-13.
        informe['variaciones_activas_fin'] = variaciones_activas(app)
        return informe, 0

    if not any(asignadas.values()) and not any(resueltas.values()):
        # 008:RF-21: con todas las filas ya en el proyecto, coinciden; no es que no coincida ninguna.
        # 025:RF-86: y si las filas quedaron sin crear, se dice cada una con su motivo. En la T27 del 22-11 la carga
        # unitaria del formulario se llamaba como una carga de «Con proyecto» (014:RF-25) y el aviso decía que ninguna
        # fila coincidía en el proyecto.
        sin_crear = [x for x in no_creadas if not x.get('reutilizada')]
        if reutilizadas:
            informe['avisos'].append(
                'Nada nuevo que aplicar: ' + plural(len(reutilizadas), 'la carga del libro ya está en el proyecto y se '
                                                    'reutiliza.', f'las {len(reutilizadas)} cargas del libro ya están en '
                                                    'el proyecto y se reutilizan.'))
        elif sin_crear:
            informe['avisos'].append(
                'Nada que aplicar: ' + plural(len(sin_crear), 'la fila no se crea', f'las {len(sin_crear)} filas no se '
                                              'crean') + ': ' + '; '.join(f"{x['sed']}: {x['motivo']}"
                                                                          for x in sin_crear) + '.')
        else:
            informe['avisos'].append('Nada que aplicar: ninguna fila coincide en el proyecto.')
        # 008:RF-21: los alimentadores del proyecto, aunque no se cree nada; la web los nombra en la escalera
        # de obras y decía «cambio de sección en , varias variantes» (PRUEBA_007, 2026-11-06).
        informe['feeders'] = [{'feeder': f, 'actualizadas': [], 'creadas': [], 'fallos': []} for f in alims.elegidos]
        if reutilizadas:
            # 014:RF-24: todas las del libro ya existían; sus variaciones, activas en «Con proyecto» igualmente. En el
            # proyecto nuevo, en «Cargas nuevas», y de allí las mismas en «Con proyecto» (042:RF-200).
            previo = app.GetActiveStudyCase()
            casos['con'].Activate()
            _obras_de_las_reutilizadas(app, c011, anio, casos, informe)
            if not plan.get('flujo_nuevo'):
                for v in reutilizadas:
                    v.Activate()
            _a_cargas_nuevas(app, c011, casos, anio, alims, plan, informe, reutilizadas)  # 025:RF-61
            if previo is not None:
                previo.Activate()
            _verificar_bloque(app, casos, alims.elegidos, informe, alims)             # 042:RF-152, RF-154
        # Sin esto la web decía «al terminar: ninguna» con el ajuste aún activo (2026-10-13).
        informe['variaciones_activas_fin'] = variaciones_activas(app)
        return informe, 0

    # Con un escenario activo, los datos de operación (las demandas) irían a él y no a
    # la variación. Se desactiva sin guardar —este proceso no tiene cambios propios en
    # él— y se vuelve a activar al final. Con los tres casos de la spec 011, cada caso
    # tiene el suyo, y se apaga el del caso en que se escribe.
    inicial = app.GetActiveStudyCase()
    apagados: list = []
    esc_con = None

    def entrar(caso):
        if caso is not None:
            caso.Activate()
        esc = app.GetActiveScenario()
        if esc is not None:
            esc.Deactivate(0)
            apagados.append((caso, esc))

    if casos:
        informe['casos'] = {'demandas': nombre_sin, 'cargas': nombre_con}
        informe['anio_casos'] = anio            # 025:RF-44: la escalera, en los casos de ese año
        # 015:RF-27: en «Sin proyecto» las demandas se escriben con su escenario activo,
        # que es donde quedan; ninguna variación graba allí.
        casos['sin'].Activate()
    else:
        entrar(None)
    dem_var = None
    previas_con: list = []
    fallos = 0
    de_cargas: list = []
    por_feeder = {f: {'feeder': f, 'actualizadas': [], 'creadas': [], 'fallos': []} for f in alims.elegidos}
    empezados: list[str] = []
    try:
        # RF-6: la base, antes de crear ninguna variación.
        for v in variaciones_base:
            v.Activate()
        informe['base_activada'] = [v.loc_name for v in variaciones_base]

        # Fase 1, demandas (RF-19, RF-35): con los tres casos, en el escenario de «Sin
        # proyecto» (015:RF-27); sin ellos, en su variación, como antes de la 015.
        if any(asignadas.values()) and not casos:
            variacion, _etapa = crear_variacion(app, nombre_demandas, stamp)
            dem_var = variacion
            informe['variacion'] = informe['variacion_demandas'] = variacion.loc_name
        elif any(asignadas.values()):
            informe['demandas_en'] = nombre_sin
        for feeder in alims.elegidos:
            if cancelado():
                informe['cancelado'] = True
                informe['avisos'].append(f'Cancelado: no se empezó {feeder} ni los siguientes.')
                break
            empezados.append(feeder)
            print(f'== {feeder}')
            r_feeder = por_feeder[feeder]
            for fila, obj in asignadas[feeder]:
                antes = foto_carga(obj)
                try:
                    escribir_carga(obj, float(fila['plini_mw']), float(fila['qlini_mvar']))
                    error = error_relectura(obj, float(fila['plini_mw']), float(fila['qlini_mvar']))
                except Exception as exc:  # noqa: BLE001 - una SED no tumba el alimentador
                    error = f'{type(exc).__name__}: {exc}'
                if error:
                    r_feeder['fallos'].append({'sed': fila['sed'], 'error': error})
                else:
                    r_feeder['actualizadas'].append({'sed': fila['sed'], 'antes': antes,
                                                     'despues': foto_carga(obj)})

        # Fase 2, una variación por carga nueva (RF-9 a RF-17).
        con_cargas = [f for f in empezados if resueltas[f]]
        if con_cargas and not informe['cancelado'] and casos:
            # RF-52: las cargas en «Con proyecto», sobre la base y las demandas. Las cargas
            # de otras aplicaciones se apagan mientras tanto: la referencia sin proyecto
            # de cada carga es la base (007:RF-32), y se vuelven a encender al final.
            # 014:RF-21, RF-22: antes, lo que el operador tiene activo en «Sin proyecto».
            # (sin_a_con_proyecto, al empezar, ya las activó y lo dijo)
            informe['variaciones_operador_activadas'] = (informe.get('sin_a_con') or {}).get(
                'variaciones', [])
            # 042:RF-200: las cargas se crean y se miden en «Cargas nuevas», copia de «Sin proyecto», nunca sobre las
            # obras de «Con proyecto». Sin él (proyecto nuevo), primero la copia, todavía sin cargas.
            caso_cargas = c011.caso_cargas_nuevas(app, anio) if plan.get('flujo_nuevo') else casos['con']
            if caso_cargas is None:
                c011.cargas_nuevas(app, casos['sin'], anio, [], flujo_con_mensajes, feeders=alims.elegidos)
                caso_cargas = c011.caso_cargas_nuevas(app, anio)
            entrar(caso_cargas or casos['con'])
            for v in variaciones_base + ([dem_var] if dem_var is not None else []):
                v.Activate()
            todas = carpeta.GetContents('*.IntScheme', 1) if carpeta else []
            # Sin las que eliminó 040:RF-6, que ya no están en la carpeta.
            previas_con = c011.clasificar(todas, list(alims.elegidos), [], None)['cargas']
            for v in previas_con:
                v.Deactivate()
            # 081:RF-78: antes de medir la referencia y cada carga. PRUEBA_007 (2026-11-06): medidas aquí
            # con las etapas de la base aún sin aplicar, ninguna carga daba su diferencia (007:RF-33).
            adelantadas = etapas_al_dia(app)
            if adelantadas:
                informe['avisos'].append(f'«{app.GetActiveStudyCase().loc_name}» no veía las etapas de '
                                         + ', '.join(adelantadas) + ' por su fecha: se adelantan antes de medir las cargas.')
        # El escenario del caso en que se crean las cargas (042:RF-200: «Cargas nuevas»).
        esc_con = next((e for c, e in apagados if casos and c is not None and c is not casos.get('sin')), None)
        if con_cargas and not informe['cancelado']:
            with _con_escenario(esc_con):
                sin = medir_estado(app, alims, con_cargas)      # RF-32: una vez, como referencia
            informe['sin_proyecto'] = sin
            typ_folder = app.GetProjectFolder('equip') or proyecto
            diagrama = Diagrama(proyecto)
            usados: set[str] = set()
            tramos: dict = {}                     # 016:RF-77: tramo → variaciones que lo parten
            # 025:RF-47: también las cargas nuevas de otra tanda que ya parten un tramo; una
            # nueva en ese tramo va a su extremo, no lo parte otra vez.
            carpeta_var = app.GetProjectFolder('scheme')
            for v in (carpeta_var.GetContents('*.IntScheme', 1) if carpeta_var else []):
                if c011.es_de_carga_nueva(v):
                    for clase, n in c011.objetos_de_variacion(v):
                        if clase == 'ElmLne':
                            tramos.setdefault(n, []).append((v, None))
            for feeder in con_cargas:
                for r in resueltas[feeder]:
                    if cancelado():
                        informe['cancelado'] = True
                        informe['avisos'].append(f"Cancelado: no se empezó {r['fila']['sed']} ni las siguientes.")
                        break
                    creada = _una_carga(app, plan, alims, proyecto, typ_folder, diagrama, feeder, r,
                                        nombre_de_carga(carpeta, r['fila']['sed'], feeder, stamp, usados),
                                        sin, de_cargas, tramos, esc_con)
                    if creada.get('error'):
                        por_feeder[feeder]['fallos'].append({'sed': r['fila']['sed'], 'error': creada['error']})
                        continue
                    if creada['error_relectura']:
                        por_feeder[feeder]['fallos'].append({'sed': creada['sed'], 'error': creada['error_relectura']})
                    por_feeder[feeder]['creadas'].append(creada)
                    informe['cargas'].append({k: creada.get(k) for k in (
                        'sed', 'alimentador', 'variacion', 'barra', 'criterio', 'distancia_m', 'nota', 'fases',
                        'con_proyecto', 'delta', 'economia', 'tecnico_economico', 'ampliacion',
                        'ubicacion', 'longitud_linea_m', 'radio_m', 'reemplaza')})        # 004:RF-72, RF-76, RF-78
                    amp = creada.get('ampliacion')
                    if amp and amp.get('propuesta'):
                        p = amp['propuesta']
                        # Por encima de la mayor ficha, unidades iguales en paralelo (020:RF-7):
                        # «630 kVA» para los 1777 kVA de AGROPEX (NA293, 2026-10-31) no decía cuántas.
                        unidades = int(p.get('unidades') or 1)
                        cuantas = f'{unidades} × ' if unidades > 1 else ''
                        informe['avisos'].append(
                            f"{creada['sed']}: con la ampliación, la SED {amp['sed']} pide "
                            f"{amp['kva_carga']:.0f} kVA ({amp['carga_pct']:.0f} % de {amp['kva_sed']:g} kVA, "
                            f"umbral {amp['umbral_carga_pct']:g} %): "
                            + (f"se propone {cuantas}{p['kva']:g} kVA ({p.get('tipo_nuevo') or p.get('codigo')}), "
                               f"al {p.get('carga_pct_prevista', 0):.0f} %, sin aplicarlo" if p.get('kva')
                               else f"sin propuesta: {p.get('motivo')}")
                            + '.')
                if informe['cancelado']:
                    break
            print(f"  cargas nuevas: {len(informe['cargas'])}, cada una en su variación")
        # El flujo que queda: la base y las demandas, sin ninguna carga nueva (RF-17), con
        # el escenario que guarda las demandas calibradas (016:RF-79).
        with _con_escenario(esc_con):
            informe['flujo'] = flujo_de_carga(app)
        # Solo las que se escribieron bien en la variación: la que falló, falla igual.
        bien = {(f, x['sed']) for f in empezados for x in por_feeder[f]['actualizadas']}
        actualizadas = [(fila['sed'], obj, float(fila['plini_mw']), float(fila['qlini_mvar']))
                        for f in empezados for fila, obj in asignadas[f]
                        if (f, fila['sed']) in bien]
        if actualizadas:
            informe['escenarios'] = _demandas_al_escenario(app, casos, apagados, actualizadas)
            for g in informe['escenarios']:
                informe['avisos'] += [f"{x['sed']}: {x['error']}" for x in g['fallos']]
    finally:
        # RF-17: también si algo revienta, ninguna variación de carga queda activa.
        for v in de_cargas:
            try:
                v.Deactivate()
            except Exception:  # noqa: BLE001, S110 - se informa en variaciones_activas_fin
                pass
        # Y el escenario del operador no se queda apagado, en ningún caso.
        for caso, esc in apagados:
            if caso is not None:
                caso.Activate()
            if app.GetActiveScenario() is None:
                esc.Activate()
                informe['avisos'].append(
                    f'El escenario {esc.loc_name} vuelve a estar activo: sus demandas '
                    'mandan sobre las de la variación mientras esté activo.')
        if casos:
            # RF-54 y 011:RF-8: «Con proyecto» con las demandas y con todas las cargas. 042:RF-200: en el proyecto nuevo
            # sus cargas del bloque no se activan aquí: son las que queden en «Cargas nuevas», copiadas al final por
            # ``_a_cargas_nuevas``.
            casos['con'].Activate()
            for v in ([dem_var] if dem_var is not None else []) + (
                    [] if plan.get('flujo_nuevo') else previas_con + de_cargas):
                v.Activate()
            # 081:RF-78: con todo ya encendido, las etapas de la base (Fichas_, SED_NTP_) fechadas
            # tras la hora de «Con proyecto» se adelantan. PRUEBA_007 (2026-11-06): sin esto seguía
            # con SE20497 en 1 × 160 kVA para 1 429 kW y no convergía ni sin cargas nuevas.
            adelantadas = etapas_al_dia(app)
            if adelantadas:
                informe['avisos'].append('«Con proyecto» no veía las etapas de ' + ', '.join(adelantadas)
                                         + ' por su fecha: se adelantan a la hora del caso.')
            # 014:RF-24: la variación de una carga que ya existía queda activa en «Con
            # proyecto», también si no se creó ninguna otra.
            if reutilizadas:
                _obras_de_las_reutilizadas(app, c011, anio, casos, informe)
            if not plan.get('flujo_nuevo'):
                for v in reutilizadas:
                    v.Activate()
            if informe['cargas'] or reutilizadas:
                informe['sed_a_su_cable'] = [x for v in app.GetActiveNetworkVariations() or [] if c011.es_de_carga_nueva(v)
                                             for x in [sed_a_su_cable(app, proyecto, v)] if x]           # 118:RF-67
                informe['dibujo'] = completar_diagrama(app, proyecto)       # 016:RF-89
                # 025:RF-43: si no converge con todas, qué cargas no caben juntas. 042:RF-194: en el proyecto nuevo no se
                # busca en «Con proyecto», que solo recibe obras: lo que no cabe lo dice el oráculo antes de la escalera.
                juntas = None if plan.get('flujo_nuevo') else c011.cargas_que_no_convergen_juntas(
                    app, casos['con'], lambda a: bool(flujo_de_carga(a).get('converged')))
                if juntas:
                    informe['no_convergen_juntas'] = juntas
                    solas = juntas['solas_que_no_convergen']
                    informe['avisos'].append(
                        f"«{juntas['caso']}» no converge con sus {len(juntas['cargas'])} cargas nuevas"
                        + (f"; solas tampoco: {', '.join(solas)}" if solas else '; cada una sola, sí')
                        + (f"; basta quitar una de: {', '.join(juntas['basta_quitar_una_de'])}"
                           if juntas['basta_quitar_una_de'] else '')
                        + '. Hacen falta obras: la escalera de obras.')
                # 025:RF-61 a RF-66: la situación real con las cargas nuevas y sin obras. 042:RF-200: en el proyecto
                # nuevo, «Cargas nuevas» queda convergido y «Con proyecto» recibe sus mismas cargas.
                _a_cargas_nuevas(app, c011, casos, anio, alims, plan, informe,
                                 previas_con + de_cargas + reutilizadas)
                if not plan.get('flujo_nuevo'):                                      # 042:RF-194: solo obras
                    _verificar_bloque(app, casos, alims.elegidos, informe, alims)     # 042:RF-152, RF-154
            if inicial is not None:
                inicial.Activate()
        if casos:
            # 042:RF-150, RF-151: las cargas nuevas en azul y cada alimentador con su color oscuro.
            try:
                informe['colores'] = colorear_alimentadores(app, proyecto, casos.get('base'))
                informe['avisos'] += informe['colores']['avisos']
            except Exception as exc:  # noqa: BLE001 - sin colores la red calcula igual; se dice
                informe['avisos'].append(f'No se pudieron poner los colores: {type(exc).__name__}: {exc}.')
        informe['variaciones_activas_fin'] = variaciones_activas(app)
    informe['feeders'] = [por_feeder[f] for f in empezados]
    fallos = sum(len(f['fallos']) for f in informe['feeders'])
    print(f'  fallos {fallos}')
    return informe, (2 if fallos else 0)


def _verificar_bloque(app, casos, alimentadores, informe, alims=None) -> None:
    """042:RF-152: la verificación de «Con proyecto» en el informe; la web y ``sistema_web.py`` deciden con ella qué
    alimentadores solo se verifican y cuáles van por la escalera (RF-153). Si falla, se dice y la escalera sigue. Con
    ``alims``, también los que quedan fuera de norma (RF-154)."""
    if casos.get('con') is None:
        return
    try:
        a_mano: dict = {}
        if alims is not None and casos.get('sin') is not None:
            from casos_pf import cambios_a_mano
            from obras_pf import obras_al_dia

            al_dia = obras_al_dia(app, casos)                                               # 118:RF-109, RF-110
            informe['avisos'] += [*(f'Obra extendida a lo añadido después: {c}.' for c in al_dia['corregidas']),
                                  *al_dia['avisos']]

            inicial = app.GetActiveStudyCase()
            try:
                a_mano, _otras = cambios_a_mano(app, casos, list(alimentadores), alims)         # 118:RF-74
            finally:
                if inicial is not None:
                    inicial.Activate()
        informe['con_proyecto_verificado'] = verificar_con_proyecto(app, casos['con'], list(alimentadores),
                                                                    alims, a_mano=a_mano)     # 042:RF-154
    except Exception as exc:  # noqa: BLE001 - sin verificación, el flujo de siempre; se dice
        informe['avisos'].append(f'«Con proyecto» no se pudo verificar: {type(exc).__name__}: {exc}.')


def _obras_de_las_reutilizadas(app, c011, anio, casos, informe) -> None:
    """Con el caso «Con proyecto <año>» activo, las obras sobre las que se crearon las cargas
    reutilizadas de los casos sin año, activas también aquí (025:RF-42), con la operación
    que dejaron en el escenario de «Con proyecto» (025:RF-42b). Sin año, nada: son del
    mismo «Con proyecto»."""
    if not anio:
        return
    activo = app.GetActiveStudyCase()
    obras = c011.obras_del_con_proyecto_sin_anio(app)
    if activo is not None:
        activo.Activate()
    ya = {v.loc_name for v in (app.GetActiveNetworkVariations() or [])}
    nuevas = [v for v in obras if v.loc_name not in ya]
    for v in nuevas:
        v.Activate()
    informe['obras_activadas'] = sorted(v.loc_name for v in nuevas)
    if nuevas:
        informe['avisos'].append(
            f"Las cargas reutilizadas se crearon sobre obras de «{c011.NOMBRES['con']}»; activas "
            f"también en «{c011.nombre_caso('con', anio)}»: " + ', '.join(informe['obras_activadas'])
            + '.')
    if obras and casos:
        # También si ya estaban activas: la operación del escenario no la trae la variación.
        operacion = c011.operacion_de_las_obras(app, casos)
        informe['operacion_de_las_obras'] = operacion
        informe['avisos'] += operacion['avisos']


def _demandas_al_escenario(app, casos, apagados, filas) -> list[dict]:
    """Las demandas también en el escenario de operación (RF-54, RF-55).

    Se escriben en la variación con el escenario apagado (RF-3) pero, al restaurarlo,
    manda la potencia que guarda él (spec 006, RF-27). Con los tres casos, en los de «Sin
    proyecto» y «Con proyecto»; el del «Caso base» guarda el ajuste y no se toca.
    """
    previo = app.GetActiveStudyCase()
    grabados = []
    for caso in ([casos['sin'], casos['con']] if casos else [None]):
        if caso is not None:
            caso.Activate()
        if app.GetActiveScenario() is None:
            # El que se apagó para escribir en la variación vuelve ya, para grabar en él.
            esc = next((e for c, e in apagados if c is caso), None)
            if esc is not None:
                esc.Activate()
        g = grabar_en_escenario(app, filas)
        if g is not None:
            grabados.append(g)
    if previo is not None and app.GetActiveStudyCase() is not previo:
        previo.Activate()
    return grabados


@contextmanager
def _con_escenario(escenario):
    """Mide con el escenario de operación encendido y lo vuelve a apagar sin guardar.

    Se apaga para que lo escrito vaya a la variación, pero las demandas calibradas están
    en él: sin él, «Con proyecto» de IN191 + TA295 sumaba 45,8 MW de datos del elemento en
    vez de 13,7 calibrados y no convergía, y todas las medidas de las cargas salían sin
    flujo (2026-10-15).
    """
    if escenario is not None:
        escenario.Activate()
    try:
        yield
    finally:
        if escenario is not None:
            escenario.Deactivate(0)


def _a_un_extremo(r: dict, quien: str) -> dict:
    """La conexión de ``r`` cuando otra carga nueva ya parte su tramo (025:RF-47).

    Usuario, 2026-10-23: «cada carga debe ser totalmente independiente». Antes se conectaba
    en el nodo que dejó la otra carga (016:RF-77), y CH_8 de TM195 colgaba de NODE_T_CH_3:
    al desactivar CH_3, CH_8 se quedaba sin conexión. Partir otra vez el mismo tramo en otra
    variación tampoco vale: juntas lo dejaban partido dos veces sobre la misma línea y el
    flujo no se ejecutaba (IN191 + TA295, 2026-10-15). Se conecta en la barra existente más
    cercana de los dos extremos del tramo original, con su propia línea hasta su punto: no
    toca nada que cree otra variación.
    """
    p = r['partir']
    linea, fila = p['linea'], r['fila']
    extremos = [t for t in (getattr(getattr(linea, lado, None), 'cterm', None) for lado in ('bus1', 'bus2'))
                if t is not None]
    if not extremos:
        # 025:RF-87: un tramo sin barras (objeto de una variación apagada) no tumba todas las cargas: esta va a la
        # barra de la red elegida para ella.
        return {**r, 'partir': None,
                'criterio': f"{r.get('criterio') or 'barra más cercana'} (el tramo {p['tramo']} no tiene barras)"}
    punto = (float(fila['lat']), float(fila['lon']))
    con_gps = [(distancia_m(gps_de(t), punto), t) for t in extremos if gps_de(t)]
    if con_gps:
        dist, barra = min(con_gps, key=lambda x: x[0])
    else:
        dist, barra = r['distancia_m'], extremos[0 if p.get('fraccion', 0) < 0.5 else -1]
    tipo = r.get('tipo') or getattr(linea, 'typ_id', None)
    return {**r, 'partir': None, 'barra': barra, 'distancia_m': dist, 'tipo': tipo,
            'origen_tipo': r.get('origen_tipo') or 'del tramo que se parte',
            'criterio': f"extremo existente de {p['tramo']} (ese tramo ya lo parte {quien})"}


def _una_carga(app, plan, alims, proyecto, typ_folder, diagrama, feeder, r, nombre, sin, de_cargas,
               tramos=None, escenario=None) -> dict:
    """Una carga en su variación: crear, medir con proyecto, evaluar y desactivar (RF-11 a RF-15, RF-22).

    025:RF-47 y RF-48 (cambian 016:RF-77): si otra carga nueva ya partió su tramo, esta va a
    un extremo existente (:func:`_a_un_extremo`) y se mide con las variaciones de las demás
    cargas inactivas. Colgar del nodo de otra dejaba a CH_8 de TM195 sin red al desactivar
    CH_3 (2026-10-23); partir otra vez el tramo original lo dejaba partido dos veces en
    «Con proyecto» (IN191 + TA295, 2026-10-15) y el flujo no convergía.
    """
    tramos = {} if tramos is None else tramos
    p = r.get('partir')
    # 025:RF-47: con el tramo ya partido por otra carga, esta va a un extremo existente y no
    # se activa ninguna variación ajena: cada carga se mide y se desactiva sola.
    otras = [v for v, _ in tramos.get(p['tramo'], [])] if p else []
    if otras:
        r = _a_un_extremo(r, ', '.join(v.loc_name for v in otras))
    variacion, etapa = crear_variacion(app, nombre, plan.get('stamp') or '')
    de_cargas.append(variacion)
    try:
        creada = crear_carga(alims, proyecto, typ_folder, diagrama, feeder, r, plan)
    except Exception as exc:  # noqa: BLE001 - sin la carga, su variación no sirve
        variacion.Deactivate()
        de_cargas.remove(variacion)
        try:
            variacion.Delete()
        except Exception:  # noqa: BLE001, S110
            pass
        return {'error': f'{type(exc).__name__}: {exc}'}
    if p and r.get('partir') is not None:
        tramos.setdefault(p['tramo'], []).append((variacion, r['partir'].get('barra_nueva')))
    elif p:
        tramos[p['tramo']].append((variacion, r['barra']))
    nota = r.get('nota')
    if otras:
        nota = ((nota + ' ') if nota else '') + (
            f"El tramo {p['tramo']} ya lo parte {', '.join(v.loc_name for v in otras)}: se conecta "
            f"en su extremo {getattr(r['barra'], 'loc_name', r['barra'])}, independiente de esa "
            'carga.')
    creada.update(variacion=variacion.loc_name, nota=nota)
    if plan.get('costos') and not r.get('ampliacion'):     # la ampliación no construye SED ni línea
        from convertersmartgrid.dominio.economia import CostosUnitarios, datos_etapa

        eco = datos_etapa([{'sed_code': creada['sed'], 'installed_kva': creada['kva_instalado'],
                            'length_km': (creada['distancia_m'] or 0) / 1000.0}],
                          CostosUnitarios(**plan['costos']))
        for attr in ('InvCosts', 'OrigVal', 'ScrVal', 'AddCosts', 'LifeSpan'):
            etapa.SetAttribute(attr, eco[attr])
        creada['economia'] = eco
    # 081:RF-78: activar la etapa de la carga lleva la hora del caso a su fecha, que queda por debajo de
    # las etapas de la base. PRUEBA_007 (2026-11-06): cada carga se medía sin los trafos de SED_NTP_ y
    # ninguna daba su diferencia con «Sin proyecto» (007:RF-33).
    etapas_al_dia(app)
    with _con_escenario(escenario):
        con = medir_estado(app, alims, [feeder])            # RF-13: base + esta carga
        creada['con_proyecto'] = con
        creada['delta'] = diferencia(con, sin, feeder)    # RF-33
        if plan.get('tec'):
            creada['tecnico_economico'] = tecnico_economico(app, plan['tec'])   # RF-22, RF-23
    if r.get('ampliacion'):
        creada['ampliacion'].update(transformador_de_la_ampliacion(plan, r, creada))   # 040:RF-5
    variacion.Deactivate()                                # RF-12: la siguiente no la ve
    print(f"  {creada['sed']} → {creada['barra']} en {variacion.loc_name}")
    return creada


def deshacer(app, plan: dict, aplicado: dict, *, simular: bool, cancelado=lambda: False) -> tuple[dict, int]:
    """Borra lo que creó una aplicación anterior, según su informe (spec 007, RF-38).

    SI293 (2026-10-13) creó 28 cargas nuevas, 27 de otros alimentadores (RF-29). Cada
    carga vive en su variación y se va con ella; los símbolos del diagrama y los tipos
    de transformador nuevos no están en la variación y se borran aparte. Un tipo que use
    todavía algún transformador del proyecto se deja.

    086:RF-184: ``cancelado`` (el fichero de cancelación de la web) se mira entre dos variaciones, nunca a mitad de una:
    lo borrado se queda borrado y lo que falta se dice en ``pendientes``; volver a deshacer con el mismo informe sigue
    donde quedó, porque lo ya borrado pasa a ``no_estaban``.
    """
    proyecto = activar_proyecto(app, plan['project'], plan.get('folder'))
    if proyecto is None:
        return {'error': f"no existe el proyecto {plan['project']!r} en la carpeta "
                         f"{plan.get('folder')!r} de DIgSILENT"}, 2
    if aplicado.get('project') and aplicado['project'] != proyecto.loc_name:
        return {'error': f"el informe es del proyecto {aplicado['project']!r}, no de "
                         f'{proyecto.loc_name!r}: no se borra nada'}, 2
    creadas = [c for f in aplicado.get('feeders') or [] for c in f.get('creadas') or []]
    nombres = list(dict.fromkeys(c['variacion'] for c in creadas if c.get('variacion')))
    carpeta = app.GetProjectFolder('scheme')
    por_nombre = {v.loc_name: v for v in (carpeta.GetContents('*.IntScheme', 1) if carpeta else [])}
    informe = {'project': proyecto.loc_name, 'modo': 'simular' if simular else 'deshacer',
               'variaciones': [], 'no_estaban': [n for n in nombres if n not in por_nombre],
               'simbolos': [], 'tipos': [], 'tipos_en_uso': [], 'cancelado': False}
    for nombre in nombres:
        v = por_nombre.get(nombre)
        if v is None:
            continue
        if cancelado():                                                                       # 086:RF-184
            informe['cancelado'] = True
            break
        if not simular:
            v.Deactivate()
            borrar_en_su_proyecto(v, proyecto)                             # 084:RF-26
        informe['variaciones'].append(nombre)
    if informe['cancelado']:
        # Los símbolos y los tipos solo de las cargas cuya variación ya se fue: los de las demás siguen en uso.
        hechas = set(informe['variaciones']) | set(informe['no_estaban'])
        informe['pendientes'] = [n for n in nombres if n not in hechas]
        creadas = [c for c in creadas if c.get('variacion') in hechas]
    # Los nombres que da ``Diagrama.dibujar``.
    simbolos = set()
    for c in creadas:
        # 022:RF-146: también la que no se dibujó al crearla: la dibujó después ``Diagrama.completar``.
        if c.get('sed'):
            sed = nombre_pf(c['sed'])
            simbolos |= {nombre_pf(f'G_{nombre_pf(f"NODE_{sed}")}'),
                         nombre_pf(f'G_{nombre_pf(f"LNE_{sed}")}'), nombre_pf(f'gnoT {sed}')}
    for grfnet in proyecto.GetContents('*.IntGrfnet', 1) if simbolos else []:
        for grf in grfnet.GetContents('*.IntGrf'):
            if grf.loc_name in simbolos:
                informe['simbolos'].append(grf.loc_name)
                if not simular:
                    borrar_en_su_proyecto(grf, proyecto)                   # 084:RF-26
    # 081:RF-65: también la copia del tipo de línea con otras fases, que hizo esta inserción.
    for campo, marca, clase, tipo_clase in (('tipo_trafo', 'tipo_trafo_nuevo', 'ElmTr2', 'TypTr2'),
                                            ('tipo_linea', 'tipo_linea_nuevo', 'ElmLne', 'TypLne')):
        nuevos = {c[campo] for c in creadas if c.get(marca) and c.get(campo)}
        if not nuevos:
            continue
        en_uso = {getattr(getattr(t, 'typ_id', None), 'loc_name', None)
                  for t in proyecto.GetContents(f'*.{clase}', 1)}
        typ_folder = app.GetProjectFolder('equip') or proyecto
        for tipo in typ_folder.GetContents(f'*.{tipo_clase}', 1):
            if tipo.loc_name not in nuevos:
                continue
            if tipo.loc_name in en_uso:
                informe['tipos_en_uso'].append(tipo.loc_name)
                continue
            informe['tipos'].append(tipo.loc_name)
            if not simular:
                borrar_en_su_proyecto(tipo, proyecto)                      # 084:RF-26
    informe['variaciones_activas_fin'] = variaciones_activas(app)
    return informe, 2 if informe['cancelado'] else 0


def error_inesperado(plan: dict, simular: bool, exc: BaseException) -> dict:
    """Informe de un guion que revienta: el error con su tipo y dónde ocurrió (118:RF-71), para que la web lo muestre.

    Chincha (2026-12-16): la escalera se cortó con «'NoneType' object has no attribute 'Activate'» y, con 100 llamadas
    iguales en el guion y la salida de la orden ya borrada, no se pudo saber cuál."""
    pila = traceback.extract_tb(exc.__traceback__)
    donde = f' [{Path(pila[-1].filename).name}:{pila[-1].lineno}]' if pila else ''
    informe = {'project': plan.get('project'), 'modo': 'simular' if simular else 'aplicar',
               'avisos': [], 'cancelado': False,
               'error': f'error inesperado del guion: {type(exc).__name__}: {exc}{donde}'}
    if plan.get('feeder'):
        informe['feeder'] = plan['feeder']
    return informe


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description='Cargas en un proyecto existente de DIgSILENT')
    p.add_argument('--plan', required=True)
    p.add_argument('--output-json', required=True)
    p.add_argument('--simular', action='store_true', help='Informa sin escribir (RF-17)')
    p.add_argument('--cancel-file', help='Si aparece, no se empieza otro alimentador (RF-19) ni, al deshacer, otra '
                   'variación (086:RF-184)')
    p.add_argument('--deshacer', metavar='INFORME',
                   help='Borra lo que creó la aplicación de ese informe (spec 007, RF-38)')
    args = p.parse_args(argv)
    plan = json.loads(Path(args.plan).read_text(encoding='utf-8'))
    blocked = native_action_block_report(plan, 'cargas')
    if blocked:
        Path(args.output_json).write_text(
            json.dumps(blocked, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
        print(blocked['error'])
        return 2
    # 019:RF-1 a RF-6: turno del motor de la máquina, reintento con el motor ocupado y
    # primera línea al responder, comunes a todos los guiones.
    from convertersmartgrid.adaptadores.pf_arnes import PFNoDisponible, conectar

    try:
        app = conectar('cargas_pf.py')
    except PFNoDisponible as exc:
        print(f'ERROR: {exc}')
        return 3
    flag = Path(args.cancel_file) if args.cancel_file else None
    if args.deshacer:
        aplicado = json.loads(Path(args.deshacer).read_text(encoding='utf-8'))
        informe, codigo = deshacer(app, plan, aplicado, simular=args.simular,
                                   cancelado=lambda: bool(flag and flag.exists()))           # 086:RF-184
        Path(args.output_json).write_text(
            json.dumps(informe, indent=2, ensure_ascii=False, default=str) + '\n', encoding='utf-8')
        print(json.dumps(informe, indent=2, ensure_ascii=False, default=str))
        return codigo
    try:
        informe, codigo = ejecutar(app, plan, simular=args.simular,
                                   cancelado=lambda: bool(flag and flag.exists()))
    except Exception as exc:  # noqa: BLE001 - el informe dice el error en vez de perderse
        # «Ajustar SI293 a la máxima» (2026-10-10) acabó con el código 1 y sin informe: la
        # web solo podía decir «vea el Registro». La traza sigue yendo al Registro.
        traceback.print_exc()
        informe, codigo = error_inesperado(plan, args.simular, exc), 1
    informe['plan_errores_de_fila'] = plan.get('row_errors') or []
    if not args.simular and codigo == 0 and plan.get('nuevas'):
        # 004:RF-139, RF-140: con el bloque aplicado, en la misma sesión, que el libro y la tasa estén de verdad en
        # DIgSILENT alimentador por alimentador; ``sistema_web.py`` no sigue a las obras si no cuadra.
        from auditar_bloque_pf import auditoria_tras_el_bloque

        no_convergen = [x.get('sed') for x in (informe.get('cargas_nuevas') or {}).get('no_convergen') or []]
        informe['auditoria_bloque'] = auditoria_tras_el_bloque(app, plan, Path(args.plan).parent,
                                                               no_convergen=no_convergen)   # 004:RF-151
    Path(args.output_json).write_text(
        json.dumps(informe, indent=2, ensure_ascii=False, default=str) + '\n', encoding='utf-8')
    print(f'Informe: {args.output_json}')
    return codigo


if __name__ == '__main__':
    raise SystemExit(main())

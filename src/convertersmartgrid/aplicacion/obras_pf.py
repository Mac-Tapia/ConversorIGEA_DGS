"""Lo que las obras de mejora de la spec 011 deciden sin DIgSILENT.

El guion ``tools/obras_pf.py`` lee del proyecto las barras, los tramos, la troncal y los
tipos de cada alimentador, y aplica las obras. Aquí está lo que no necesita
PowerFactory, para probarlo con redes sorteadas:

- el modelo de cada obra y su validación al definirla en el formulario (RF-56, RF-58);
- el nombre de la variación de cada obra, sin repetir uno que ya exista (RF-56);
- el nombre de la copia de un tipo, con el sufijo de tensión del conversor (RF-61);
- cuándo dos tipos son el mismo, para reutilizar una copia o no (RF-62, RF-63);
- el plan de la simulación: por obra, los elementos que cambiaría, los tipos que
  copiaría y su variación, sin escribir nada (RF-69);
- la foto del caso de referencia y el veredicto de persistencia de las obras aplicadas,
  releídas tras reabrir el proyecto (048:RF-9).

La spec 016 añade la sección de toda la troncal (la del camino más largo, ``troncal.py``),
el enlace entre dos alimentadores y la migración a otra tensión de lo que queda aguas
abajo de un nodo, y fija el orden de los casos: lo que se hace en «Sin proyecto» pasa
siempre a «Con proyecto» (016:RF-11, RF-13), y las construcciones nuevas van solo en
«Con proyecto» (016:RF-14, RF-25, RF-53).

Por qué se copian los tipos y nunca se editan (RF-59): DIgSILENT no graba los tipos en
las variaciones. Cambiar ``uline`` de un ``TypLne`` compartido para migrar un
alimentador lo cambiaría también en «Sin proyecto» y en los demás alimentadores. La
copia es un objeto nuevo que solo usa quien la variación de la obra se lo asigna.

Ninguna tensión está fijada aquí (RF-85, P13): la de origen es la que se lee del
alimentador y la de destino la que da el operador.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from dataclasses import asdict, dataclass, field
from typing import Any, Callable, Iterable, Mapping, Sequence

from .estudios_pf import CASO_BASE, CON_PROYECTO, SIN_PROYECTO
from .instalacion_ternas import CONFIGURACIONES
# 042:RF-178: la alta del transformador nuevo de una SET sin barra de destino, si la obra no la dice: la misma que supone
# la SET nueva sin módulo en el libro (se anota en el plan).
from .set_nueva import KV_ALTA_SUPUESTA as KV_ALTA_SET_SUPUESTA
from ..dominio.naming import feeder_short_name, nombre_con_tension, sufijo_tension
from ..dominio.troncal import Red, TroncalError, aguas_abajo, camino_hasta, camino_y_ramales
from ..dominio.util import publicar_duradero, cuenta

#: DIgSILENT no admite más en ``loc_name``.
LARGO_MAXIMO = 40
#: Media banda de tensión del banco que regula y del regulador, en p.u. alrededor de la
#: consigna: la misma que el DGS da a los cambiadores de toma (``dgs.py``, 0,99 a 1,01).
#: Sin banda, DIgSILENT movería escalones y tomas en cada iteración sin asentarse.
BANDA_TENSION_PU = 0.01
#: Casos en que se puede activar una obra; el «Caso base» nunca (RF-58).
CASOS = (SIN_PROYECTO, CON_PROYECTO)
CLASES = ('condensador', 'reconectador', 'regulador', 'seccion', 'terna', 'tension', 'enlace',
          'migracion', 'consigna', 'set_nueva', 'expreso', 'maniobra', 'transformador')
#: Obras que construyen algo nuevo o cambian la tensión de una parte: solo en «Con
#: proyecto» (016:RF-14, RF-25, RF-53). La consigna de cabecera también (019:RF-12). El cambio del
#: transformador de una SED por las cargas nuevas, también (087:RF-86): en «Sin proyecto» lo hace la calibración (101).
SOLO_CON_PROYECTO = ('enlace', 'migracion', 'consigna', 'set_nueva', 'expreso', 'maniobra', 'transformador')
#: Clase de tipo que pide cada obra (RF-89). El banco no tiene tipo; la migración copia los que
#: ya usa el alimentador. La terna lo tiene opcional: el conductor de sus dos circuitos (042:RF-98).
CLASE_DE_TIPO = {'reconectador': 'TypRecl', 'regulador': 'TypVoltreg', 'seccion': 'TypLne', 'terna': 'TypLne',
                 'enlace': 'TypLne', 'set_nueva': 'TypLne', 'expreso': 'TypLne'}
#: De dónde puede venir un tipo (RF-89 a RF-91).
ORIGENES = ('proyecto', 'global', 'otro')

#: Datos que se leen de cada tipo y que deciden si dos son el mismo (RF-62). Son los del
#: esquema DGS de PF (``schemas/pf21_dgs_1_8_4.json``) más la sección ``qurs``: con menos,
#: dos conductores de la misma tensión y corriente pero distinta resistencia pasarían
#: por iguales y una obra reutilizaría el que no es. ``TypRecl`` no está en el esquema
#: y sus datos son de protecciones, que esta iteración no estudia (RF-74): se compara
#: solo por nombre.
ATRIBUTOS_TIPO = {
    'TypLne': ('uline', 'sline', 'InomAir', 'qurs', 'cohl_', 'rline', 'xline', 'rline0',
               'xline0', 'bline', 'bline0', 'Ithr', 'tmax', 'rtemp', 'systp', 'nlnph',
               'nneutral', 'frnom'),
    'TypTr2': ('strn', 'frnom', 'utrn_h', 'utrn_l', 'uktr', 'pcutr', 'uk0tr', 'ur0tr',
               'tr2cn_h', 'tr2cn_l', 'nt2ag', 'curmg', 'pfe', 'nt2ph', 'zx0hl_n', 'itapch',
               'tap_side', 'dutap', 'phitr', 'nntap0', 'ntpmn', 'ntpmx'),
    'TypVoltreg': ('type', 'config', 'frnom', 'Un', 'In', 'pcReg', 'nntap0', 'ntapmin',
                   'ntapmax', 'uk', 'pcu'),
    'TypRecl': (),
}
#: Lo que se muestra junto a cada tipo para elegirlo (RF-94), con su unidad. En
#: ``TypLne``, ``sline`` es la corriente nominal en kA y ``qurs`` la sección.
RESUMEN_TIPO = {
    'TypLne': (('uline', 'kV'), ('sline', 'kA'), ('qurs', 'mm²')),
    'TypTr2': (('strn', 'MVA'), ('utrn_h', 'kV'), ('utrn_l', 'kV')),
    'TypVoltreg': (('Un', 'kV'), ('In', 'A'), ('pcReg', '%'), ('ntapmax', 'pasos')),
    'TypRecl': (),
}
#: ``config`` de un ``TypVoltreg`` en estrella: el valor que trae uno nuevo, con ``Un`` =
#: 7,62 kV = 13,2/√3 (sonda en DIgSILENT, 2026-10-24).
CONFIG_ESTRELLA = 2


def tension_de_unidad(kv_linea: float, config: Any = CONFIG_ESTRELLA) -> float:
    """``Un`` de un ``TypVoltreg``: la de cada unidad monofásica (DIgSILENT: «Rated values
    for single-phase unit»). En estrella, la de fase; en otra conexión, la de línea.

    Antes se ponía la de línea: un regulador de 22,9 kV quedaba con unidades de 22,9 kV en
    estrella, √3 veces la tensión que ven.
    """
    estrella = config is None or int(config) == CONFIG_ESTRELLA
    return float(kv_linea) / math.sqrt(3) if estrella else float(kv_linea)


class ObrasError(ValueError):
    """Obra que no se puede definir o aplicar; el mensaje es para el operador."""


# --------------------------------------------------------------------------- modelo
@dataclass(frozen=True)
class TipoRef:
    """El tipo que elige el operador en una de las tres bibliotecas."""

    nombre: str
    clase: str
    origen: str = 'proyecto'
    proyecto: str = ''
    """Solo con ``origen='otro'``: el proyecto de DIgSILENT de donde se trae (RF-91)."""


@dataclass(frozen=True)
class Tipo:
    """Un tipo leído de una biblioteca, con los datos que lo distinguen."""

    nombre: str
    clase: str
    datos: Mapping[str, Any]
    origen: str = 'proyecto'
    proyecto: str = ''


@dataclass(frozen=True)
class Tramo:
    nombre: str
    tipo: str
    nlnum: int = 1
    cable: bool = False
    """Subterráneo: la sección de toda la troncal le da el tipo de cable (016:RF-7)."""
    largo_m: float = 0.0


#: La mitad que deja ``SplitLine`` al conectar una carga nueva en un tramo: «SEC_1091_1081392(1)».
MITAD_PARTIDA = re.compile(r'\(\d+\)$')


@dataclass(frozen=True)
class RedAlimentador:
    """Lo que el guion lee de un alimentador en el proyecto."""

    alimentador: str
    kv: float
    """Tensión de la cabecera: la de origen de una migración (RF-85)."""
    barras: Mapping[str, float]
    """Barra → ``uknom`` en kV; las de baja de las SED también están."""
    tramos: Mapping[str, Tramo]
    troncal: tuple[str, ...] = ()
    """Tramos de la troncal de las obras: la del camino más largo (016:RF-1)."""
    trafos: Mapping[str, str] = field(default_factory=dict)
    """Transformador de SED → nombre de su ``TypTr2``."""
    condensadores: Mapping[str, float | None] = field(default_factory=dict)
    """Banco → ``ushnm`` en kV: la migración cambia solo los de media (RF-84)."""
    reguladores: Mapping[str, str] = field(default_factory=dict)
    """Regulador → nombre de su ``TypVoltreg``."""
    cabecera_compartida_con: tuple[str, ...] = ()
    """Alimentadores que comparten la barra de cabecera o la fuente (RF-102)."""
    topologia: Red | None = None
    """La red de ``troncal.py``: la migración toma de ella lo que queda aguas abajo."""
    cabecera: str = ''
    trafo_barra: Mapping[str, str] = field(default_factory=dict)
    """Transformador de SED → su barra de media: la migración cambia los de la parte que pasa."""
    banco_barra: Mapping[str, str] = field(default_factory=dict)
    """Banco → su barra: la migración solo por la troncal cambia los de sus barras (017:RF-42)."""


@dataclass(frozen=True)
class Obra:
    """Una obra como la define el operador. Solo lleva los campos de su clase."""

    clase: str
    alimentador: str
    casos: tuple[str, ...]
    barra: str = ''
    tramo: str = ''
    tramos: tuple[str, ...] = ()
    q_kvar: float | None = None
    escalones: int | None = None
    consigna_pu: float | None = None
    rango_pct: float | None = None
    pasos: int | None = None
    """Pasos a cada lado de la toma central del regulador (``ntapmax`` = −``ntapmin``)."""
    tipo: TipoRef | None = None
    kv_destino: float | None = None
    toda_troncal: bool = False
    """Sección de todos los tramos de la troncal (016:RF-6)."""
    hasta: str = ''
    """Sección o migración de la troncal de la cabecera a esta SED o barra (017:RF-41, RF-42)."""
    tipo_cable: TipoRef | None = None
    """Para los tramos de cable de la troncal (016:RF-7)."""
    cede: str = ''
    """Enlace: el alimentador que cede; ``alimentador`` es el que recibe (016:RF-23)."""
    minima_m: float | None = None
    """Distancia mínima a una barra para no partir el tramo (016:RF-20, RF-67)."""
    origen: str = ''
    destino: str = ''
    """Barra, o «latitud, longitud», que indica el operador (016:RF-31)."""
    nodo: str = ''
    #: 042:RF-51: la barra de la SET a la tensión de destino donde se crea la celda nueva.
    salida: str = ''
    #: 042:RF-61: los MVA del transformador elevador dedicado en la salida, si no hay barra de destino.
    elevador_mva: float | None = None
    #: 042:RF-178: los MVA del transformador nuevo de la SET, de su alta (``kv_alta``) a la tensión de destino, con una barra
    #: nueva de esa tensión y la celda de la salida, si la SET no tiene barra de destino.
    transformador_set_mva: float | None = None
    """Migración: desde dónde se pasa a la tensión de destino (016:RF-51)."""
    ramas: tuple[str, ...] = ()
    """SET nueva: ``ALIMENTADOR/NODO`` de cada rama que pasa a ella (042:RF-6)."""
    mva: float | None = None
    """SET nueva: potencia del transformador del módulo PIT (042:RF-7)."""
    kv_alta: float | None = None
    """SET nueva: tensión de alta del módulo PIT (042:RF-5)."""
    unidades: int | None = None
    #: Nombre de la SET nueva que da el operador (052:RF-19), p. ej. «SET <sitio>».
    nombre_set: str = ''
    #: 118:RF-57: el punto de la SET nueva es el del operador (su terreno): no se acerca a la red ni se aparta de ella.
    punto_fijo: bool = False
    #: 118:RF-58: lo más que se deja cargar el transformador de la SET nueva (%); lo demás sigue en sus alimentadores.
    carga_max_pct: float | None = None
    #: Terna subterránea: «ducto», «triangular» o «rectangular» (084:RF-12); sin ella, la del perfil.
    configuracion: str = ''
    #: 098:RF-21: transferencia por un enlace que ya existe: el vecino que recibe, la maniobra que se abre (con su rama
    #: del grafo en ``tramo``) y el enlace, que se cierra si estaba abierto. Con su nombre completo (098:RF-19).
    vecino: str = ''
    maniobra: str = ''
    maniobra_clase: str = ''
    maniobra_ruta: str = ''
    enlace: str = ''
    enlace_clase: str = ''
    enlace_ruta: str = ''
    enlace_cerrado: bool = False
    """SET nueva: transformadores iguales en paralelo; sin dato, uno (042:RF-14)."""
    #: 087:RF-86: el cambio del transformador de una SED: la SED, su ``ElmTr2``, los kVA de la ficha (``unidades`` en
    #: paralelo), sus pérdidas, corriente de vacío y tensión de cortocircuito, y el nombre del ``TypTr2`` nuevo (020:RF-21).
    sed: str = ''
    transformador: str = ''
    kva: float | None = None
    po_w: float | None = None
    pc_w: float | None = None
    io_pct: float | None = None
    uk_pct: float | None = None
    tipo_nuevo: str = ''
    #: 098:RF-68: la migración desde una barra sin maniobra instala un seccionador nuevo en el tramo que se abre.
    seccionador_nuevo: bool = False

    def a_dict(self) -> dict[str, Any]:
        """Lo que se guarda en el espacio de trabajo; ``validar_obra`` lo reconstruye."""
        out = {}
        for clave, valor in asdict(self).items():
            if valor is None or valor == '' or valor == () or valor is False:
                continue
            out[clave] = list(valor) if isinstance(valor, tuple) else valor
        return out


# --------------------------------------------------------------------------- validación
def _numero(datos: Mapping, clave: str, que: str, *, entero: bool = False,
            requerido: bool = True) -> float | int | None:
    valor = datos.get(clave)
    if valor is None or valor == '':
        if requerido:
            raise ObrasError(f'Falta {que}.')
        return None
    try:
        if isinstance(valor, bool):
            raise ValueError
        numero = float(valor)
    except (TypeError, ValueError):
        raise ObrasError(f'{que[0].upper()}{que[1:]} tiene que ser un número: {valor!r}.') from None
    if not math.isfinite(numero) or numero <= 0 or (entero and numero != int(numero)):
        clase = 'un entero positivo' if entero else 'un número positivo'
        raise ObrasError(f'{que[0].upper()}{que[1:]} tiene que ser {clase}: {valor!r}.')
    return int(numero) if entero else numero


def _texto(datos: Mapping, clave: str, que: str) -> str:
    valor = str(datos.get(clave) or '').strip()
    if not valor:
        raise ObrasError(f'Falta {que}.')
    return valor


def _casos(valor: Any, clase: str = '') -> tuple[str, ...]:
    """Los casos de la obra, con las reglas del usuario del 2026-10-14 (spec 016).

    «Lo que se modifica en Sin proyecto debe pasar a Con proyecto»: una obra en «Sin
    proyecto» va también en «Con proyecto» y pedirla solo en «Sin proyecto» es un error
    (016:RF-11, RF-13). «Las construcciones de nueva línea se hacen ya en Con proyecto»:
    el enlace y la migración, solo allí (016:RF-14, RF-25, RF-53).
    """
    pedidos = [valor] if isinstance(valor, str) else list(valor or [])
    if not pedidos:
        raise ObrasError(f'Elija al menos un caso para la obra: {" o ".join(CASOS)}.')
    if CASO_BASE in pedidos:
        raise ObrasError(f'Una obra no se activa nunca en el «{CASO_BASE}»: es la red de '
                         f'referencia, sin calibrar.')
    malos = sorted(set(pedidos) - set(CASOS))
    if malos:
        raise ObrasError(f'No es un caso de obras: {", ".join(map(repr, malos))}; '
                         f'los que hay son {" y ".join(CASOS)}.')
    if clase in SOLO_CON_PROYECTO and SIN_PROYECTO in pedidos:
        raise ObrasError(f'La obra {clase} construye algo nuevo: va solo en «{CON_PROYECTO}», '
                         f'en su variación, no en «{SIN_PROYECTO}».')
    if CON_PROYECTO not in pedidos:
        raise ObrasError(f'Lo que se hace en «{SIN_PROYECTO}» pasa siempre a «{CON_PROYECTO}»: '
                         f'elija los dos casos.')
    return tuple(c for c in CASOS if c in pedidos)


def _decimal(datos: Mapping, clave: str, que: str) -> float | None:
    """Un número opcional que puede ser 0 (la distancia mínima)."""
    valor = datos.get(clave)
    if valor is None or valor == '':
        return None
    try:
        if isinstance(valor, bool):
            raise ValueError
        numero = float(valor)
    except (TypeError, ValueError):
        raise ObrasError(f'{que[0].upper()}{que[1:]} tiene que ser un número: {valor!r}.') from None
    if not math.isfinite(numero) or numero < 0:
        raise ObrasError(f'{que[0].upper()}{que[1:]} no puede ser negativa: {valor!r}.')
    return numero


def punto_indicado(texto: str) -> tuple[float, float] | None:
    """«-14.03, -75.77» → (latitud, longitud); ``None`` si es el nombre de una barra."""
    m = re.fullmatch(r'\s*(-?\d+(?:\.\d+)?)\s*[,;]\s*(-?\d+(?:\.\d+)?)\s*', texto or '')
    if not m:
        return None
    lat, lon = float(m.group(1)), float(m.group(2))
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise ObrasError(f'El punto {texto!r} no es una latitud y longitud válidas.')
    return lat, lon


def _tipo_ref(valor: Any, clase_obra: str, *, requerido: bool) -> TipoRef | None:
    clase = CLASE_DE_TIPO[clase_obra]
    if not valor:
        if requerido:
            raise ObrasError(f'Falta el tipo ({clase}) de la obra {clase_obra}.')
        return None
    if isinstance(valor, TipoRef):
        valor = asdict(valor)
    nombre = str(valor.get('nombre') or '').strip()
    if not nombre:
        raise ObrasError(f'Falta el nombre del tipo ({clase}) de la obra {clase_obra}.')
    if valor.get('clase', clase) != clase:
        raise ObrasError(f'El tipo de una obra {clase_obra} tiene que ser {clase}, '
                         f'no {valor.get("clase")}.')
    origen = valor.get('origen') or 'proyecto'
    if origen not in ORIGENES:
        raise ObrasError(f'Origen de tipo desconocido: {origen!r}; los que hay son '
                         f'{", ".join(ORIGENES)}.')
    proyecto = str(valor.get('proyecto') or '').strip()
    if origen == 'otro' and not proyecto:
        raise ObrasError(f'Falta el proyecto de DIgSILENT de donde se trae el tipo {nombre!r}.')
    return TipoRef(nombre, clase, origen, proyecto if origen == 'otro' else '')


def _lista(valor: Any) -> tuple[str, ...]:
    if isinstance(valor, str):
        valor = [valor]
    vistos = []
    for v in valor or []:
        v = str(v).strip()
        if v and v not in vistos:
            vistos.append(v)
    return tuple(vistos)


def _validar_consigna(comunes: dict[str, Any], datos: Mapping[str, Any]) -> Obra:
    """Consigna de la red externa de la cabecera, en p.u., dentro del perfil (019:RF-12).

    En CA191 (2026-10-15), con el conductor y los bancos nuevos SE20701 seguía en 0,942 pu y
    la cabecera a 1,05 pu (la máxima del perfil) lo llevó a 1,007; se hizo con un guion
    suelto porque no había clase de obra.
    """
    from .estudios_pf import limites_de_perfil

    consigna = _numero(datos, 'consigna_pu', 'la consigna de tensión de la cabecera (p.u.)')
    lim = limites_de_perfil()
    if not lim.tension_min_pu <= consigna <= lim.tension_max_pu:
        raise ObrasError(f'La consigna de la cabecera tiene que estar entre '
                         f'{lim.tension_min_pu:g} y {lim.tension_max_pu:g} p.u. (límites del '
                         f'perfil): {consigna:g}.')
    return Obra(**comunes, consigna_pu=consigna)


#: Clase de obra → su validación, para las que no están en ``validar_obra`` (019:RF-11):
#: una clase nueva se añade aquí, en ``_PLANES`` y en ``CONSTRUCTORES`` del guion, sin
#: tocar la lógica común de variaciones, casos y flujos.
def rama_de_set(texto: str) -> tuple[str, str, str]:
    """``(alimentador, nodo, conexión)`` de ``ALIMENTADOR/NODO`` o ``ALIMENTADOR/NODO@BARRA`` (042:RF-6, 118:RF-59).

    En el nodo se abre la rama que pasa a la SET nueva; la línea llega a la barra de conexión, que sin dato es el nodo.
    La SET que el operador ordenó el 2026-12-16 está a 78 m de la troncal de un alimentador y la rama que le toca se
    abre 3 km antes: hasta el nodo serían 3 km de línea nueva en paralelo con la troncal que ya hay."""
    alim, _, resto = str(texto).partition('/')
    nodo, arroba, conexion = resto.partition('@')
    return alim.strip(), nodo.strip(), conexion.strip() if arroba else nodo.strip()


def _validar_set_nueva(comunes: dict[str, Any], datos: Mapping[str, Any]) -> Obra:
    """SET nueva con su punto, sus ramas, su potencia y su tensión de alta (042:RF-5, RF-6, RF-11)."""
    destino = str(datos.get('destino') or '').strip()
    if punto_indicado(destino) is None:
        raise ObrasError('Indique el punto de la SET nueva como «latitud, longitud».')
    ramas = _lista(datos.get('ramas'))
    if not ramas:
        raise ObrasError('La SET nueva necesita al menos una rama que pase a ella (ALIMENTADOR/NODO).')
    for r in ramas:
        alim, nodo, conexion = rama_de_set(r)
        if not alim or not nodo or not conexion:
            raise ObrasError(f'La rama {r!r} tiene que ser ALIMENTADOR/NODO o ALIMENTADOR/NODO@BARRA.')
    return Obra(**comunes, destino=destino, ramas=ramas,
                mva=_numero(datos, 'mva', 'la potencia del transformador de la SET nueva (MVA)'),
                kv_alta=_numero(datos, 'kv_alta', 'la tensión de alta de la SET nueva (kV)'),
                unidades=_numero(datos, 'unidades', 'los transformadores en paralelo de la SET nueva',
                                 entero=True, requerido=False),
                tipo=_tipo_ref(datos.get('tipo'), 'set_nueva', requerido=False),
                nombre_set=str(datos.get('nombre_set') or '').strip(),
                punto_fijo=bool(datos.get('punto_fijo')),                                        # 118:RF-57
                carga_max_pct=_decimal(datos, 'carga_max_pct', 'la carga máxima del transformador de la SET nueva (%)'))


def _validar_expreso(comunes: dict[str, Any], datos: Mapping[str, Any]) -> Obra:
    """Alimentador expreso desde la SET del alimentador hasta cada nodo (042:RF-22)."""
    ramas = _lista(datos.get('ramas'))
    if not ramas:
        raise ObrasError('El alimentador expreso necesita al menos una rama (ALIMENTADOR/NODO).')
    for r in ramas:
        alim, _, nodo = r.partition('/')
        if not alim.strip() or not nodo.strip():
            raise ObrasError(f'La rama {r!r} tiene que ser ALIMENTADOR/NODO.')
    # 118:RF-33 (usuario, TM105 de Chincha, 2026-12-15): la troncal nueva con su propia celda puede ir a otra tensión
    # (22,9 kV) mientras el alimentador existente sigue en la suya; la SET sin esa barra recibe su transformador nuevo.
    kv_destino = _numero(datos, 'kv_destino', 'la tensión de la troncal nueva (kV)', requerido=False)
    mva = _decimal(datos, 'transformador_set_mva', 'los MVA del transformador nuevo de la SET')
    if kv_destino and not mva:
        raise ObrasError('La troncal nueva a otra tensión necesita los MVA del transformador nuevo de la SET.')
    return Obra(**comunes, ramas=ramas, tipo=_tipo_ref(datos.get('tipo'), 'expreso', requerido=False),
                kv_destino=kv_destino, transformador_set_mva=mva,
                kv_alta=_decimal(datos, 'kv_alta', 'la tensión de alta de la SET (kV)'))


#: 098:RF-21: lo que se puede abrir y por dónde se puede recibir sin construir nada.
CLASES_MANIOBRA = ('StaSwitch', 'ElmCoup')
CLASES_ENLACE = ('StaSwitch', 'ElmCoup', 'ElmLne')


def _validar_maniobra(comunes: dict[str, Any], datos: Mapping[str, Any]) -> Obra:
    """098:RF-21: abrir una maniobra que ya existe para que la cola pase al vecino por un enlace que ya existe."""
    vecino = _texto(datos, 'vecino', 'el alimentador vecino que recibe')
    if vecino == comunes['alimentador']:
        raise ObrasError(f'La transferencia pasa carga a otro alimentador: {vecino} cede y recibe.')
    clase_m = str(datos.get('maniobra_clase') or '').strip()
    clase_e = str(datos.get('enlace_clase') or '').strip()
    if clase_m not in CLASES_MANIOBRA:
        raise ObrasError(f'La maniobra que se abre es un {" o un ".join(CLASES_MANIOBRA)}: no {clase_m or "nada"!r}.')
    if clase_e not in CLASES_ENLACE:
        raise ObrasError(f'El enlace es un {", ".join(CLASES_ENLACE)}: no {clase_e or "nada"!r}.')
    return Obra(**comunes, vecino=vecino, tramo=str(datos.get('tramo') or '').strip(),
                barra=str(datos.get('barra') or '').strip(),
                maniobra=_texto(datos, 'maniobra', 'la maniobra que se abre'), maniobra_clase=clase_m,
                maniobra_ruta=str(datos.get('maniobra_ruta') or '').strip(),
                enlace=_texto(datos, 'enlace', 'el enlace existente con el vecino'), enlace_clase=clase_e,
                enlace_ruta=str(datos.get('enlace_ruta') or '').strip(),
                enlace_cerrado=bool(datos.get('enlace_cerrado')),
                seccionador_nuevo=bool(datos.get('seccionador_nuevo')))                        # 098:RF-69


def _validar_transformador(comunes: dict[str, Any], datos: Mapping[str, Any]) -> Obra:
    """087:RF-86: el transformador de una SED por el de su ficha (101; 020:RF-6 a RF-12), con todos sus datos."""
    return Obra(**comunes, sed=_texto(datos, 'sed', 'la SED del transformador'),
                transformador=_texto(datos, 'transformador', 'el transformador (ElmTr2) que se cambia'),
                kva=_numero(datos, 'kva', 'la potencia del transformador nuevo (kVA)'),
                unidades=_numero(datos, 'unidades', 'los transformadores en paralelo', entero=True, requerido=False) or 1,
                po_w=_numero(datos, 'po_w', 'las pérdidas en vacío de la ficha (W)'),
                pc_w=_numero(datos, 'pc_w', 'las pérdidas en el cobre de la ficha (W)'),
                io_pct=_numero(datos, 'io_pct', 'la corriente de vacío de la ficha (%)'),
                uk_pct=_numero(datos, 'uk_pct', 'la tensión de cortocircuito de la ficha (%)'),
                tipo_nuevo=_texto(datos, 'tipo_nuevo', 'el nombre del tipo nuevo (TypTr2)'))


VALIDADORES: dict[str, Callable[[dict[str, Any], Mapping[str, Any]], Obra]] = {
    'transformador': _validar_transformador,
    'maniobra': _validar_maniobra,
    'consigna': _validar_consigna,
    'set_nueva': _validar_set_nueva,
    'expreso': _validar_expreso,
}


def validar_obra(datos: Mapping[str, Any]) -> Obra:
    """La obra del formulario o del espacio de trabajo, o un error que dice qué falta.

    Solo comprueba la obra en sí. Que su barra, tramo o tipo existan en el proyecto lo
    dice ``plan_simulacion``, con lo leído de DIgSILENT.
    """
    clase = str(datos.get('clase') or '').strip()
    if clase not in CLASES:
        raise ObrasError(f'No hay obras de la clase {clase!r}; las que hay son '
                         f'{", ".join(CLASES)}.')
    comunes: dict[str, Any] = {
        'clase': clase,
        'alimentador': _texto(datos, 'alimentador', 'el alimentador de la obra'),
        'casos': _casos(datos.get('casos'), clase)}
    if clase in VALIDADORES:
        return VALIDADORES[clase](comunes, datos)
    if clase == 'condensador':
        return Obra(**comunes, barra=_texto(datos, 'barra', 'la barra del banco'),
                    q_kvar=_numero(datos, 'q_kvar', 'la potencia reactiva del banco (kvar)'),
                    escalones=_numero(datos, 'escalones', 'el número de escalones', entero=True),
                    consigna_pu=_numero(datos, 'consigna_pu', 'la consigna de tensión (p.u.)',
                                        requerido=False))
    if clase == 'reconectador':
        return Obra(**comunes, tramo=_texto(datos, 'tramo', 'el tramo del reconectador'),
                    tipo=_tipo_ref(datos.get('tipo'), clase, requerido=False))
    if clase == 'regulador':
        return Obra(**comunes, tramo=_texto(datos, 'tramo', 'el tramo del regulador'),
                    consigna_pu=_numero(datos, 'consigna_pu', 'la consigna de tensión (p.u.)'),
                    rango_pct=_numero(datos, 'rango_pct', 'el rango de regulación (%)'),
                    pasos=_numero(datos, 'pasos', 'el número de pasos', entero=True),
                    tipo=_tipo_ref(datos.get('tipo'), clase, requerido=True))
    if clase == 'seccion':
        toda = bool(datos.get('toda_troncal'))
        tramos = _lista(datos.get('tramos'))
        hasta = str(datos.get('hasta') or '').strip()
        if sum((toda, bool(tramos), bool(hasta))) > 1:
            raise ObrasError('Elija «toda la troncal», unos tramos o la SED hasta la que llega la '
                             'troncal: solo una de las tres.')
        return Obra(**comunes, tramos=tramos, toda_troncal=toda, hasta=hasta,
                    tipo=_tipo_ref(datos.get('tipo'), clase, requerido=True),
                    tipo_cable=_tipo_ref(datos.get('tipo_cable'), clase, requerido=False))
    if clase == 'terna':
        configuracion = str(datos.get('configuracion') or '').strip().lower()
        if configuracion and configuracion not in CONFIGURACIONES:
            raise ObrasError(f'La configuración de las ternas es una de {", ".join(CONFIGURACIONES)}: '
                             f'no {configuracion!r}.')
        # 042:RF-98, RF-101: el conductor de los dos circuitos, aéreo y de cable; sin él, como antes.
        return Obra(**comunes, tramos=_lista(datos.get('tramos')), configuracion=configuracion,
                    tipo=_tipo_ref(datos.get('tipo'), clase, requerido=False),
                    tipo_cable=_tipo_ref(datos.get('tipo_cable'), clase, requerido=False))
    if clase == 'enlace':
        cede = _texto(datos, 'cede', 'el alimentador que cede')
        if cede == comunes['alimentador']:
            raise ObrasError(f'El enlace une dos alimentadores distintos: {cede} cede y recibe.')
        origen, destino = (str(datos.get(k) or '').strip() for k in ('origen', 'destino'))
        for texto in (origen, destino):
            punto_indicado(texto)
        return Obra(**comunes, cede=cede, tipo=_tipo_ref(datos.get('tipo'), clase, requerido=True),
                    minima_m=_decimal(datos, 'minima_m', 'la distancia mínima (m)'),
                    origen=origen, destino=destino)
    if clase == 'migracion':
        hasta = str(datos.get('hasta') or '').strip()
        if hasta and str(datos.get('nodo') or '').strip():
            raise ObrasError('Elija el nodo desde el que pasa lo de aguas abajo o la SED hasta la que pasa la troncal: '
                             'solo uno de los dos.')
        return Obra(**comunes, hasta=hasta,
                    nodo='' if hasta else _texto(datos, 'nodo', 'el nodo desde el que se pasa a la tensión de destino'),
                    salida=str(datos.get('salida') or '').strip(),
                    elevador_mva=_decimal(datos, 'elevador_mva', 'los MVA del elevador'),
                    transformador_set_mva=_decimal(datos, 'transformador_set_mva',
                                                   'los MVA del transformador nuevo de la SET'),        # 042:RF-178
                    kv_alta=_decimal(datos, 'kv_alta', 'la tensión de alta de la SET (kV)'),
                    kv_destino=_numero(datos, 'kv_destino', 'la tensión de destino (kV)'),
                    seccionador_nuevo=bool(datos.get('seccionador_nuevo')))                    # 098:RF-68
    return Obra(**comunes, kv_destino=_numero(datos, 'kv_destino',
                                              'la tensión de destino (kV)'))


# --------------------------------------------------------------------------- nombres
def nombre_pf(texto: str) -> str:
    """Solo letras, dígitos, ``_`` y ``-``: DIgSILENT no acepta ``.`` ni ``/`` en un nombre."""
    return re.sub(r'[^A-Za-z0-9_\-]', '_', texto)[:LARGO_MAXIMO]


def nombre_libre(base: str, ocupados: Iterable[str]) -> str:
    """``base`` o el primero libre de ``base_2``, ``base_3``… sin pasar de 40 caracteres.

    Sin distinguir mayúsculas, porque DIgSILENT tampoco las distingue al buscar por nombre.
    """
    base = nombre_pf(base)
    usados = {o.lower() for o in ocupados}
    candidato, n = base, 1
    while candidato.lower() in usados:
        n += 1
        sufijo = f'_{n}'
        candidato = base[:LARGO_MAXIMO - len(sufijo)] + sufijo
    return candidato


#: Prefijo de las variaciones de las obras: el informe de los estudios lista por él las
#: obras activas en cada caso (RF-68).
PREFIJO_VARIACION = 'Obra_'


def base_variacion(obra: Obra) -> str:
    """La obra y el alimentador; el enlace, los dos (016:RF-24)."""
    base = f'{PREFIJO_VARIACION}{obra.clase}_{feeder_short_name(obra.alimentador)}'
    if obra.clase == 'enlace':
        base += f'_{feeder_short_name(obra.cede)}'
    if obra.clase == 'maniobra':
        base += f'_{feeder_short_name(obra.vecino)}'
    if obra.clase == 'transformador':                  # 087:RF-86: una variación por SED, con su nombre
        base += f'_{obra.sed}'
    return nombre_pf(base)


def nombre_variacion(obra: Obra, ocupadas: Iterable[str]) -> str:
    """La obra y el alimentador, sin repetir ninguna variación del proyecto (RF-56)."""
    return nombre_libre(base_variacion(obra), ocupadas)


def nombre_copia(original: str, *, kv: float | None = None, kv_origen: float | None = None,
                 cambio: str = '') -> str:
    """Nombre de la copia de un tipo: el del original y el cambio (RF-61).

    La tensión lleva el sufijo del conversor (``naming``), para que el mismo conductor a
    22,9 kV se llame igual lo cree el DGS o una obra. Si el original ya lleva el sufijo
    de su tensión (un DGS de red unida), se cambia en vez de acumular otro:
    ``AAAC_70_10kV`` pasa a ``AAAC_70_22_9kV``, no a ``AAAC_70_10kV_22_9kV``.
    """
    base = original
    if kv_origen is not None:
        viejo = '_' + sufijo_tension(kv_origen)
        if base.lower().endswith(viejo.lower()):
            base = base[:-len(viejo)]
    if kv is not None:
        cola = '_' + sufijo_tension(kv)
        nombre = nombre_con_tension(base, kv)
    else:
        cola = f'_{cambio}'
        nombre = base + cola
    nombre = re.sub(r'[^A-Za-z0-9_\-]', '_', nombre)
    if len(nombre) > LARGO_MAXIMO:
        nombre = nombre[:LARGO_MAXIMO - len(cola)] + nombre[-len(cola):]
    return nombre


# --------------------------------------------------------------------------- tipos
def resumen_tipo(clase: str, datos: Mapping[str, Any]) -> str:
    """``22.9 kV · 0.21 kA · 70 mm²``: los datos que deciden la elección (RF-94).

    Un dato que el tipo no tiene no se muestra, en vez de mostrarse como 0.
    """
    partes = []
    for atributo, unidad in RESUMEN_TIPO.get(clase, ()):
        valor = datos.get(atributo)
        if isinstance(valor, (int, float)) and not isinstance(valor, bool):
            partes.append(f'{valor:g} {unidad}')
    return ' · '.join(partes)


def mismos_datos(a: Mapping[str, Any], b: Mapping[str, Any]) -> bool:
    """Dos tipos son el mismo si tienen los mismos datos.

    Los números se comparan con tolerancia relativa de 1e-6: DIgSILENT guarda algunos en
    simple precisión. IN191 + TA295 (2026-10-15): ``uline`` de un TypLne escrito a 22.9 se
    leía 22.899999618…, y con 1e-9 la migración tomaba por distintos los tipos de 22,9 kV
    ya importados, hacía copias «_2» y rechazaba la suya propia.
    """
    if set(a) != set(b):
        return False
    for clave, x in a.items():
        y = b[clave]
        if isinstance(x, (int, float)) and isinstance(y, (int, float)) \
                and not isinstance(x, bool) and not isinstance(y, bool):
            if not math.isclose(x, y, rel_tol=1e-6, abs_tol=1e-9):
                return False
        elif x != y:
            return False
    return True


def resolver_copia(nombre: str, clase: str, datos: Mapping[str, Any],
                   proyecto: Mapping[str, Tipo]) -> tuple[str, bool, str]:
    """Nombre de la copia, si se reutiliza una que ya está y el aviso para el operador.

    Con el mismo nombre y los mismos datos se reutiliza (RF-62). Con el mismo nombre y
    otros datos no se toca: la copia toma el siguiente nombre libre y se dice (RF-63).
    """
    indice = {(t.clase, t.nombre.lower()): t for t in proyecto.values()}
    candidato, n = nombre, 1
    while True:
        existente = indice.get((clase, candidato.lower()))
        if existente is None or mismos_datos(existente.datos, datos):
            aviso = '' if candidato == nombre else (
                f'Ya hay un tipo {nombre!r} ({clase}) con otros datos: la copia se llama '
                f'{candidato!r}.')
            return candidato, existente is not None, aviso
        n += 1
        sufijo = f'_{n}'
        candidato = nombre[:LARGO_MAXIMO - len(sufijo)] + sufijo


# --------------------------------------------------------------------------- simulación
@dataclass
class _Estado:
    """Cómo queda un alimentador con las obras planificadas antes, en su orden."""

    kv: float
    barras: dict[str, float]
    tipo_tramo: dict[str, str]
    nlnum: dict[str, int]
    trafos: dict[str, str]

    @classmethod
    def de(cls, red: RedAlimentador) -> '_Estado':
        return cls(red.kv, dict(red.barras), {k: t.tipo for k, t in red.tramos.items()},
                   {k: t.nlnum for k, t in red.tramos.items()}, dict(red.trafos))

    def copia(self) -> '_Estado':
        return _Estado(self.kv, dict(self.barras), dict(self.tipo_tramo), dict(self.nlnum),
                       dict(self.trafos))


class _Plan:
    """Una obra que se planifica: lo que cambiaría, sin tocar el estado hasta acabar bien."""

    def __init__(self, obra: Obra, red: RedAlimentador, estado: _Estado,
                 proyecto: dict[str, Tipo], ajenos: Mapping[tuple, Tipo], *,
                 redes: Mapping[str, RedAlimentador] | None = None,
                 estados: Mapping[str, _Estado] | None = None,
                 ocupadas: Iterable[str] = (), destinos: Mapping[str, str] | None = None):
        self.obra, self.red = obra, red
        self.redes = dict(redes or {})
        self.estados = dict(estados or {})
        self.ocupadas = list(ocupadas)
        self.destinos = dict(destinos or {})
        self.estado = estado.copia()
        self.proyecto = dict(proyecto)
        self.ajenos = ajenos
        self.elementos: list[dict[str, str]] = []
        self.tipos: list[dict[str, Any]] = []
        self.avisos: list[str] = []
        self.extra: dict[str, Any] = {}
        self._copiados: dict[tuple[str, str], str] = {}

    # Lo que se lee
    def tramo(self, nombre: str) -> str:
        if nombre not in self.estado.tipo_tramo:
            # La obra se lee y se graba con las cargas nuevas apartadas (DIgSILENT no graba con tres o más etapas
            # activas); el camino de la escalera se calcula con ellas, y la que se conectó partiendo un tramo dejó
            # su mitad «(1)». Apartada la carga, esa mitad es el tramo entero. CA191 (2026-11-07): toda terna o
            # sección por «SEC_1091_1081392(1)» fallaba con «no es del alimentador» y salía «no cumple».
            entero = MITAD_PARTIDA.sub('', nombre)
            if entero != nombre and entero in self.estado.tipo_tramo:
                return entero
            raise ObrasError(f'El tramo {nombre!r} no es del alimentador {self.red.alimentador}.')
        return nombre

    def tramos(self) -> list[str]:
        """Los que indica el operador o, si no indica ninguno, la troncal (RF-78, RF-80);
        con una SED de destino, el camino de la cabecera a ella (017:RF-41)."""
        if self.obra.hasta:
            return list(dict.fromkeys(self.tramo(t) for t in self.camino_hasta()))
        pedidos = list(self.obra.tramos) or list(self.red.troncal)
        if not pedidos:
            raise ObrasError(f'No se leyó la troncal del alimentador {self.red.alimentador}: '
                             f'indique los tramos.')
        return list(dict.fromkeys(self.tramo(t) for t in pedidos))

    def camino_hasta(self) -> tuple[str, ...]:
        """La troncal de la cabecera a la SED o barra ``hasta`` de la obra (017:RF-41, RF-42b).

        La SED se busca por su transformador (lleva a su barra de media) o por la barra.
        Una que no está en el alimentador no se cambia y se dice cuál es (RF-42c).
        """
        o, red = self.obra, self.red
        if red.topologia is None or not red.cabecera:
            raise ObrasError(f'No se leyó la red del alimentador {o.alimentador}: no se sabe qué '
                             f'tramos van de la cabecera a {o.hasta}.')
        barra = red.trafo_barra.get(o.hasta, o.hasta)
        try:
            tramos = camino_hasta(red.topologia, red.cabecera, barra)
        except TroncalError:
            raise ObrasError(f'La SED {o.hasta} no está en el alimentador {o.alimentador}: no se '
                             f'evalúa la obra de la troncal hasta ella.') from None
        if not tramos:
            raise ObrasError(f'{o.hasta} es la cabecera de {o.alimentador}: no hay troncal hasta ella.')
        largos = {t.nombre: t.largo_m for t in red.topologia.tramos}
        self.extra['hasta'] = {'sed': o.hasta, 'barra': barra, 'tramos': len(tramos),
                               'largo_m': round(sum(largos.get(t, 0.0) for t in tramos), 1)}
        return tramos

    def traer(self, ref: TipoRef) -> Tipo:
        if ref.origen == 'proyecto':
            tipo = next((t for t in self.proyecto.values()
                         if t.clase == ref.clase and t.nombre.lower() == ref.nombre.lower()), None)
        else:
            tipo = self.ajenos.get((ref.origen, ref.proyecto.lower(), ref.clase, ref.nombre.lower()))
        if tipo is None:
            donde = {'proyecto': 'del proyecto', 'global': 'global de DIgSILENT',
                     'otro': f'del proyecto {ref.proyecto!r}'}[ref.origen]
            raise ObrasError(f'No está el tipo {ref.nombre!r} ({ref.clase}) en la biblioteca {donde}.')
        return tipo

    # Lo que se cambia
    def elemento(self, nombre: str, clase: str, cambio: str, tipo: str = '') -> None:
        """Un elemento que cambia; ``tipo``, el que se le asigna si cambia de tipo."""
        fila = {'elemento': nombre, 'clase': clase, 'cambio': cambio}
        if tipo:
            fila['tipo'] = tipo
        if clase == 'ElmLne':
            # 017:RF-155: el largo de cada tramo, para la longitud a intervenir del resumen ejecutivo.
            topo = getattr(self.red, 'topologia', None)
            largo = next((t.largo_m for t in getattr(topo, 'tramos', None) or () if t.nombre == nombre), None)
            if largo is not None:
                fila['largo_m'] = round(float(largo), 1)
        self.elementos.append(fila)

    def con_datos(self, base: Tipo, datos: Mapping[str, Any], nombre: str) -> str:
        """El tipo que tendrá el elemento: el mismo si ya sirve, o una copia (RF-59, RF-60).

        Un tipo de otra biblioteca siempre se copia al proyecto (RF-92). Una obra que
        necesita la misma copia dos veces (la migración, un tipo por original, RF-99) la
        lista una vez.
        """
        if base.origen == 'proyecto' and mismos_datos(base.datos, datos):
            return base.nombre
        clave = (base.clase, base.nombre)
        if clave in self._copiados:
            return self._copiados[clave]
        final, reutiliza, aviso = resolver_copia(nombre, base.clase, datos, self.proyecto)
        if aviso:
            self.avisos.append(aviso)
        self.tipos.append({'nombre': final, 'clase': base.clase, 'desde': base.nombre,
                           'origen': base.origen, 'proyecto': base.proyecto,
                           'reutiliza': reutiliza, 'datos': dict(datos)})
        self.proyecto[final] = Tipo(final, base.clase, dict(datos))
        self._copiados[clave] = final
        return final

    def fila(self) -> dict[str, Any]:
        return {'elementos': self.elementos, 'tipos': self.tipos, 'avisos': self.avisos,
                **self.extra}


def _condensador(p: _Plan) -> None:
    o = p.obra
    if o.barra not in p.estado.barras:
        raise ObrasError(f'La barra {o.barra!r} no es del alimentador {o.alimentador}.')
    modo = (f'regulando {o.consigna_pu:g} p.u. por escalones' if o.consigna_pu
            else 'fijo, con todos los escalones conectados')
    p.elemento(f'Banco en {o.barra}', 'ElmShnt',
               f'nuevo: {o.q_kvar:g} kvar en {o.escalones} escalones a '
               f'{p.estado.barras[o.barra]:g} kV, {modo}')


def _consigna(p: _Plan) -> None:
    """La red externa de la cabecera a la consigna pedida (019:RF-12)."""
    p.elemento('Red externa de la cabecera', 'ElmXnet',
               f'usetp → {p.obra.consigna_pu:g} p.u. (escenario de «{CON_PROYECTO}»)')


#: 011:RF-73b: un relé sin su ``TypRelay`` deja el flujo sin calcular («missing type», Nasca,
#: 2026-10-24), y elegir el tipo de relé es de las protecciones, fuera de esta spec (RF-74).
AVISO_SIN_RELE = ('El tipo de reenganche {tipo} no se usa: el relé no se crea, porque sin su '
                  'tipo de relé DIgSILENT no calcula el flujo, y ese tipo es de las '
                  'protecciones (011:RF-73b). El interruptor queda marcado con protección y '
                  'reenganche, que es lo que leen la confiabilidad y la ubicación de '
                  'reconectadores.')


def _reconectador(p: _Plan) -> None:
    o = p.obra
    tramo = p.tramo(o.tramo)
    p.elemento(f'Reconectador en {tramo}', 'StaSwitch',
               'nuevo, cerrado, al principio del tramo, con protección y reenganche')
    if o.tipo:
        p.avisos.append(AVISO_SIN_RELE.format(tipo=o.tipo.nombre))
    p.avisos.append('El reconectador no cambia el flujo de carga ni los estudios de esta '
                    'iteración: su efecto está en la fiabilidad y las protecciones.')


def _regulador(p: _Plan) -> None:
    o = p.obra
    tramo = p.tramo(o.tramo)
    base = p.traer(o.tipo)
    # Los pasos son a cada lado de la toma central (usuario, 2026-10-12), como el rango de
    # ``pcReg``, que DIgSILENT da en «+/-»: la toma neutra es la 0.
    datos = {**base.datos, 'Un': tension_de_unidad(p.estado.kv, base.datos.get('config')),
             'pcReg': o.rango_pct,
             'ntapmax': o.pasos, 'ntapmin': -o.pasos, 'nntap0': 0}
    tipo = p.con_datos(base, datos, nombre_copia(base.nombre, cambio=f'{o.rango_pct:g}pct_{o.pasos}p'))
    p.extra['tipo'] = tipo
    p.elemento(f'{tramo}_REG', 'ElmTerm', f'nueva, a {p.estado.kv:g} kV, entre el regulador y el tramo')
    p.elemento(f'Cubículo de {tramo}', 'StaCubic', f'pasa a la barra {tramo}_REG')
    p.elemento(f'Regulador en {tramo}', 'ElmVoltreg',
               f'nuevo, {tipo}, consigna {o.consigna_pu:g} p.u., ±{o.pasos} pasos, {o.rango_pct:g} %')


def _a_tension(p: _Plan, ref: TipoRef) -> str:
    """El tipo de línea a la tensión del alimentador, copiado si hace falta (RF-79).

    ``uline`` decide la tensión nominal de la línea en DIgSILENT.
    """
    base = p.traer(ref)
    kv = p.estado.kv
    otra = base.datos.get('uline')
    nombre = (base.nombre if otra is not None and math.isclose(otra, kv)
              else nombre_copia(base.nombre, kv=kv, kv_origen=otra))
    return p.con_datos(base, {**base.datos, 'uline': kv}, nombre)


def _toda_la_troncal(p: _Plan, tipo: str) -> None:
    """Todos los tramos de la troncal del camino más largo a la sección pedida (016:RF-6 a RF-9).

    Los aéreos, al tipo pedido, sean del material y la sección que sean (usuario,
    2026-10-14: «toda la troncal pasa a 120 mm²», también el cobre de 25 mm² de IN191).
    Los de cable, al tipo de cable si se da; si no, se quedan y se listan.
    """
    o, red = p.obra, p.red
    if not red.troncal:
        raise ObrasError(f'No se leyó la troncal del alimentador {o.alimentador}.')
    cable = _a_tension(p, o.tipo_cable) if o.tipo_cable else ''
    if cable:
        p.extra['tipo_cable'] = cable
    cambian: dict[str, float] = {}
    sin_cambiar = []
    for nombre in red.troncal:
        tramo = red.tramos.get(nombre)
        if tramo is None:
            raise ObrasError(f'El tramo {nombre!r} de la troncal no es del alimentador '
                             f'{o.alimentador}.')
        nuevo = cable if tramo.cable else tipo
        if not nuevo:
            sin_cambiar.append(nombre)
            continue
        antes = p.estado.tipo_tramo[nombre]
        if antes == nuevo:
            continue
        p.elemento(nombre, 'ElmLne', f'typ_id {antes} → {nuevo}', nuevo)
        p.estado.tipo_tramo[nombre] = nuevo
        cambian[antes] = cambian.get(antes, 0.0) + tramo.largo_m
    if sin_cambiar:
        p.avisos.append(f'Sin tipo de cable, se quedan como están los tramos de cable de la '
                        f'troncal: {", ".join(sin_cambiar)}.')
    p.extra['troncal'] = {
        'tramos': len(red.troncal),
        'largo_m': round(sum(red.tramos[n].largo_m for n in red.troncal), 1),
        'cambian_m': {k: round(v, 1) for k, v in sorted(cambian.items())},
        'cables_sin_cambiar': sin_cambiar}


def _seccion(p: _Plan) -> None:
    o = p.obra
    tipo = _a_tension(p, o.tipo)
    p.extra['tipo'] = tipo
    if o.toda_troncal:
        _toda_la_troncal(p, tipo)
        return
    # Con una SED de destino, el camino a ella es la troncal de la obra (017:RF-41).
    troncal = set() if o.hasta else set(p.red.troncal)
    if not troncal and not o.hasta:
        p.avisos.append('No se leyó la troncal del alimentador: no se comprueba si los tramos '
                        'son de ella.')
    for tramo in p.tramos():
        if troncal and tramo not in troncal:                       # RF-87
            p.avisos.append(f'El tramo {tramo} no es de la troncal: se cambia igual.')
        antes = p.estado.tipo_tramo[tramo]
        if antes == tipo:
            p.avisos.append(f'El tramo {tramo} ya tiene el tipo {tipo}.')
            continue
        p.elemento(tramo, 'ElmLne', f'typ_id {antes} → {tipo}', tipo)
        p.estado.tipo_tramo[tramo] = tipo


def _conductor_de_terna(p: _Plan, tramo: str) -> str:
    """El tipo con que quedan los dos circuitos del tramo, o ``''`` si la terna es de su mismo tipo (042:RF-98 a RF-100).

    Usuario (2026-11-07), tras PE192: «la nueva terna debe ser en 120 mm², ambas ternas; solo una terna debe ser
    240 mm²». El conductor más delgado que el de la obra pasa a él; el de igual o más corriente añade la terna de
    su tipo, y se dice. Es la regla de ``escalera_optima.obra_terna``, aquí con los tipos leídos de DIgSILENT.
    """
    o, red = p.obra, p.red
    if o.tipo is None and o.tipo_cable is None:
        return ''                                                   # 042:RF-101: la obra guardada, como antes
    cable = bool(getattr(red.tramos.get(tramo), 'cable', False))
    ref = o.tipo_cable if cable else o.tipo
    if ref is None:
        p.avisos.append(f"La terna no trae el conductor {'de cable' if cable else 'aéreo'}: la de {tramo} se añade "
                        'de su mismo tipo.')
        return ''
    try:
        nueva = float(p.traer(ref).datos.get('sline') or 0.0)
    except ObrasError as exc:
        p.avisos.append(f'{exc} La terna de {tramo} se añade de su mismo tipo.')
        return ''
    antes = p.estado.tipo_tramo[tramo]
    actual = next((t for t in p.proyecto.values() if t.clase == 'TypLne' and t.nombre.lower() == antes.lower()), None)
    sline = actual.datos.get('sline') if actual is not None else None
    if not isinstance(sline, (int, float)) or not nueva or float(sline) >= nueva:
        p.avisos.append(f'{tramo} ya tiene {antes}, de igual o más corriente que {ref.nombre} o sin dato de ella: la '
                        'terna se añade de su mismo tipo.')
        return ''
    return _a_tension(p, ref)


def _terna(p: _Plan) -> None:
    for tramo in p.tramos():
        n = p.estado.nlnum[tramo]
        nuevo = _conductor_de_terna(p, tramo)
        if nuevo:
            antes = p.estado.tipo_tramo[tramo]
            p.elemento(tramo, 'ElmLne', f'typ_id {antes} → {nuevo}, nlnum {n} → {n + 1}', nuevo)
            p.estado.tipo_tramo[tramo] = nuevo
        else:
            p.elemento(tramo, 'ElmLne', f'nlnum {n} → {n + 1}')
        p.estado.nlnum[tramo] = n + 1


def _tipo_del_proyecto(p: _Plan, clase: str, nombre: str, donde: str) -> Tipo:
    try:
        return p.traer(TipoRef(nombre, clase))
    except ObrasError:
        raise ObrasError(f'Falta en la biblioteca del proyecto el tipo {nombre!r} ({clase}) '
                         f'de {donde}.') from None


def _tipos_a_tension(p: _Plan, tramos: Iterable[str], trafos: Iterable[str],
                     origen: float, destino: float) -> None:
    """Una copia de tipo a la tensión de destino por tipo original (RF-82, RF-83, RF-99)."""
    estado = p.estado
    for tramo in tramos:
        base = _tipo_del_proyecto(p, 'TypLne', estado.tipo_tramo[tramo], f'el tramo {tramo}')
        nuevo = p.con_datos(base, {**base.datos, 'uline': destino},
                            nombre_copia(base.nombre, kv=destino, kv_origen=origen))
        p.elemento(tramo, 'ElmLne', f'typ_id {base.nombre} → {nuevo}', nuevo)
        estado.tipo_tramo[tramo] = nuevo
    # En las SED cambia solo la alta: la baja y la potencia quedan (RF-83, RF-103).
    for trafo in trafos:
        base = _tipo_del_proyecto(p, 'TypTr2', estado.trafos[trafo], f'la SED {trafo}')
        nuevo = p.con_datos(base, {**base.datos, 'utrn_h': destino},
                            nombre_copia(base.nombre, kv=destino, kv_origen=origen))
        p.elemento(trafo, 'ElmTr2', f'typ_id {base.nombre} → {nuevo}', nuevo)
        estado.trafos[trafo] = nuevo


def _tension(p: _Plan) -> None:
    o, red, estado = p.obra, p.red, p.estado
    if red.cabecera_compartida_con:
        raise ObrasError(
            f'La barra de cabecera o la fuente de {o.alimentador} alimentan también a '
            f'{", ".join(red.cabecera_compartida_con)}: no se migra desde ella. Pase la salida con una celda nueva en '
            f'la barra de destino de la SET, con un transformador elevador dedicado o a una '
            f'SET nueva.')
    origen, destino = estado.kv, o.kv_destino
    if math.isclose(origen, destino):
        raise ObrasError(f'El alimentador {o.alimentador} ya está a {origen:g} kV.')
    p.extra.update(kv_origen=origen, kv_destino=destino)

    # Las barras de media son las que están a la tensión de origen (RF-85); las de baja
    # de las SED tienen otra y no se tocan.
    for barra in sorted(b for b, v in estado.barras.items() if math.isclose(v, origen)):
        p.elemento(barra, 'ElmTerm', f'uknom {origen:g} → {destino:g} kV')
        estado.barras[barra] = destino

    _tipos_a_tension(p, sorted(estado.tipo_tramo), sorted(estado.trafos), origen, destino)
    # Los condensadores y reguladores de media pasan a la tensión nueva (RF-84); un banco
    # de baja en una SED tiene otra tensión y se queda.
    for nombre, kv in sorted(red.condensadores.items()):
        if kv is not None and math.isclose(kv, origen):
            p.elemento(nombre, 'ElmShnt', f'ushnm {origen:g} → {destino:g} kV')
    for nombre, tipo in sorted(red.reguladores.items()):
        base = _tipo_del_proyecto(p, 'TypVoltreg', tipo, f'el regulador {nombre}')
        nuevo = p.con_datos(base, {**base.datos, 'Un': destino},
                            nombre_copia(base.nombre, kv=destino, kv_origen=origen))
        p.elemento(nombre, 'ElmVoltreg', f'typ_id {base.nombre} → {nuevo}', nuevo)
    p.avisos.append(f'La fuente de la cabecera conserva su consigna en p.u., ahora sobre '
                    f'{destino:g} kV.')
    estado.kv = destino


def _extremo(texto: str, red: RedAlimentador, quien: str, por_defecto: str) -> str:
    """Cómo se describe un extremo del enlace; el que da el operador se comprueba (RF-31)."""
    if not texto:
        return por_defecto
    punto = punto_indicado(texto)
    if punto is not None:
        return f'el punto {punto[0]:g}, {punto[1]:g} que indica el operador'
    if texto not in red.barras:
        raise ObrasError(f'La barra {texto!r} no es del alimentador {quien}.')
    return f'la barra {texto} que indica el operador'


def _enlace(p: _Plan) -> None:
    """Una línea nueva entre dos alimentadores, abierta en el lado del que cede (016:RF-23 a RF-44).

    Los dos puntos dependen del flujo de «Con proyecto» (RF-26) y de las coordenadas: los
    calcula el guion; aquí se dice qué se hará y se comprueba lo que no necesita DIgSILENT.
    """
    o = p.obra
    cede = p.redes.get(o.cede)
    if cede is None:
        raise ObrasError(f'El alimentador {o.cede!r} que cede no está en el proyecto leído.')
    base = base_variacion(o).lower()
    otra = base_variacion(Obra('enlace', o.cede, o.casos, cede=o.alimentador)).lower()
    for v in p.ocupadas:
        if v.lower() in (base, otra) or v.lower().startswith((base + '_', otra + '_')):
            raise ObrasError(f'Ya hay una obra de enlace entre {o.alimentador} y {o.cede}: '
                             f'la variación {v}.')
    tipo = _a_tension(p, o.tipo)                              # a la tensión del que recibe (RF-38)
    p.extra['tipo'] = tipo
    kv_recibe = p.estado.kv
    kv_cede = (p.estados.get(o.cede) or _Estado.de(cede)).kv
    origen = _extremo(o.origen, p.red, o.alimentador,
                      f'el punto de la troncal de {o.alimentador} más cercano a la de {o.cede}, '
                      f'entre los tramos dentro de los límites de tensión y cargabilidad')
    destino = _extremo(o.destino, cede, o.cede,
                       f'el punto de la troncal de {o.cede} más cercano al origen')
    minima = ('sin distancia mínima: se parte el tramo salvo en una barra' if o.minima_m is None
              else f'a menos de {o.minima_m:g} m de una barra, se conecta en ella')
    p.elemento('Línea de enlace', 'ElmLne',
               f'nueva, {tipo}, en línea recta desde {origen} hasta {destino} ({minima})', tipo)
    p.elemento('Seccionador del enlace', 'StaSwitch',
               f'nuevo, abierto, en el extremo de {o.cede}: el punto de enlace')
    if not math.isclose(kv_recibe, kv_cede):
        p.avisos.append(f'{o.alimentador} es de {kv_recibe:g} kV y {o.cede} de {kv_cede:g} kV: el '
                        f'enlace se crea a {kv_recibe:g} kV y queda abierto; no se puede cerrar '
                        f'hasta migrar a {kv_recibe:g} kV la parte de {o.cede} que pasa.')
    p.extra['enlace'] = {'recibe': o.alimentador, 'cede': o.cede, 'kv_recibe': kv_recibe,
                         'kv_cede': kv_cede, 'minima_m': o.minima_m, 'origen': o.origen,
                         'destino': o.destino}


def _migracion_camino(p: _Plan) -> None:
    """Solo el camino de la cabecera a la SED y las SED de sus barras, a otra tensión; lo que cuelga se abre (017:RF-42).

    El usuario, 2026-11-04: lectura A de «se está migrando según la troncal que va a <sitio>». Con todo lo que cuelga,
    como en la 016 desde la cabecera, se migraría el alimentador entero. Abrir los ramales deja demanda sin alimentar y
    el flujo mejora por eso: se dice, con cuánta, para que nadie lea esa mejora como efecto de la obra (RF-42f).
    """
    o, red, estado = p.obra, p.red, p.estado
    if red.cabecera_compartida_con:
        # Como en la obra del alimentador entero (011:RF-102): esa barra alimenta a otros, que quedarían a otra tensión.
        raise ObrasError(f'La barra de cabecera o la fuente de {o.alimentador} alimentan también a '
                         f'{", ".join(red.cabecera_compartida_con)}: la troncal no se migra desde ella. Migre desde un '
                         f'nodo con enlace o lleve la rama a una SET nueva.')
    tramos = p.camino_hasta()                                                    # RF-42c
    camino = camino_y_ramales(red.topologia, red.cabecera, p.extra['hasta']['barra'])
    origen, destino = estado.kv, o.kv_destino
    if math.isclose(origen, destino):
        raise ObrasError(f'El alimentador {o.alimentador} ya está a {origen:g} kV.')
    dentro, fuera = set(camino.barras), set(camino.fuera)
    for barra in camino.barras:
        kv = estado.barras.get(barra)
        if kv is not None and math.isclose(kv, origen):
            p.elemento(barra, 'ElmTerm', f'uknom {origen:g} → {destino:g} kV')
            estado.barras[barra] = destino
    lineas = [n for n in tramos if n in estado.tipo_tramo]
    trafos = sorted(tr for tr, b in red.trafo_barra.items() if b in dentro and tr in estado.trafos)
    _tipos_a_tension(p, lineas, trafos, origen, destino)
    for nombre, kv in sorted(red.condensadores.items()):
        if red.banco_barra.get(nombre) in dentro and kv is not None and math.isclose(kv, origen):
            p.elemento(nombre, 'ElmShnt', f'ushnm {origen:g} → {destino:g} kV')
    for ramal in camino.ramales:                                                 # RF-42d
        p.elemento(ramal, 'ElmLne' if ramal in estado.tipo_tramo else 'ElmCoup', 'se abre: ramal que cuelga de la troncal que se migra')
    sin_alimentar = sorted(tr for tr, b in red.trafo_barra.items() if b in fuera)
    if camino.ramales:                                                           # RF-42f
        p.avisos.append(f'Se abren {cuenta(len(camino.ramales), "ramal que cuelga", "ramales que cuelgan")} de la troncal: {len(sin_alimentar)} SED y '
                        f'{cuenta(len(fuera), "barra queda sin alimentar", "barras quedan sin alimentar")} a {origen:g} kV, y su demanda sale del flujo de '
                        f'«Con proyecto». Hay que alimentarlas por otra vía.')
    p.extra.update(kv_origen=origen, kv_destino=destino,
                   parte={'barras': len(camino.barras), 'tramos': len(lineas), 'seds': len(trafos), 'entrada': None,
                          'ramales': list(camino.ramales),
                          'sin_alimentar': {'seds': len(sin_alimentar), 'barras': len(fuera)}})


def _migracion(p: _Plan) -> None:
    """Lo que queda aguas abajo de un nodo, a otra tensión (016:RF-51 a RF-66)."""
    if p.obra.hasta:
        _migracion_camino(p)
        return
    o, red, estado = p.obra, p.red, p.estado
    if red.topologia is None or not red.cabecera:
        raise ObrasError(f'No se leyó la red del alimentador {o.alimentador}: no se sabe qué '
                         f'queda aguas abajo del nodo.')
    if o.nodo not in red.topologia.barras and o.nodo not in red.barras:
        raise ObrasError(f'El nodo {o.nodo} no es del alimentador {o.alimentador}.')
    if o.nodo == red.cabecera:
        raise ObrasError(f'El nodo {o.nodo} es la cabecera de {o.alimentador}: para migrar el '
                         f'alimentador entero, use la obra de cambio de tensión.')
    try:
        parte = aguas_abajo(red.topologia, red.cabecera, o.nodo)
    except TroncalError as exc:
        raise ObrasError(f'El nodo {o.nodo} no es del alimentador {o.alimentador}: {exc}.') from None
    origen, destino = estado.kv, o.kv_destino
    dentro = set(parte.barras)
    # 087:RF-32, RF-33: a un vecino de la misma tensión la parte solo cambia de alimentador, por el enlace que llega a
    # ella: ni barras ni tipos cambian. Sin ese enlace no hay traslado que hacer. CHI291 a SC215 (Pisco, 2026-11-04):
    # el enlace de 0,25 km no se probaba porque aquí se rechazaba toda migración a la misma tensión.
    misma = math.isclose(origen, destino)
    if misma and (p.destinos.get(o.alimentador) or '') not in dentro:
        raise ObrasError(f'El alimentador {o.alimentador} ya está a {origen:g} kV: sin un enlace que llegue a la parte '
                         f'que pasa, no hay traslado.')
    for barra in ([] if misma else parte.barras):
        kv = estado.barras.get(barra)
        if kv is not None and math.isclose(kv, origen):              # las de media (RF-55)
            p.elemento(barra, 'ElmTerm', f'uknom {origen:g} → {destino:g} kV')
            estado.barras[barra] = destino
    tramos = [n for n in parte.tramos if n in estado.tipo_tramo]
    trafos = sorted(tr for tr, barra in red.trafo_barra.items()
                    if barra in dentro and tr in estado.trafos)
    if not misma:
        _tipos_a_tension(p, tramos, trafos, origen, destino)
    # Con el tramo de entrada cerrado la parte que pasa sigue unida a la que no (RF-58).
    nueva_salida = o.salida or o.elevador_mva or o.transformador_set_mva
    p.elemento(parte.entrada, 'ElmLne' if parte.entrada in estado.tipo_tramo or not nueva_salida else 'ElmCoup',
               'se abre (fuera de servicio): separa la parte que pasa de la que no pasa')
    if o.elevador_mva:                                                  # 042:RF-61
        p.elemento(f'Elevador {o.elevador_mva:g} MVA {origen:g}/{destino:g} kV → {o.nodo}', 'ElmTr2',
                   f'nuevo: alimenta la parte que pasa desde {red.cabecera}')
        p.extra['elevador_mva'] = o.elevador_mva
    if o.transformador_set_mva:                                         # 042:RF-178
        alta = o.kv_alta or KV_ALTA_SET_SUPUESTA
        p.elemento(f'Transformador de la SET {o.transformador_set_mva:g} MVA {alta:g}/{destino:g} kV', 'ElmTr2',
                   f'nuevo: de la barra de {alta:g} kV de la SET de {red.cabecera} a una barra nueva de {destino:g} kV')
        p.elemento(f'Celda nueva {destino:g} kV → {o.nodo}', 'ElmCoup',
                   f'nueva: alimenta la parte que pasa desde la barra nueva de {destino:g} kV')
        p.extra.update(transformador_set_mva=o.transformador_set_mva, kv_alta=alta)
    if nueva_salida:
        if o.salida:                                                    # 042:RF-51
            p.elemento(f'Celda nueva {o.salida} → {o.nodo}', 'ElmCoup', f'nueva: alimenta la parte que pasa desde {o.salida}')
            p.extra['salida'] = o.salida
        for nombre, kv in sorted(red.condensadores.items()):
            if red.banco_barra.get(nombre) in dentro and kv is not None and math.isclose(kv, origen):
                p.elemento(nombre, 'ElmShnt', f'ushnm {origen:g} → {destino:g} kV')
    for nombre in sorted(
            t.nombre for t in red.topologia.tramos
            if t.cerrado and t.nombre != parte.entrada and t.nombre not in parte.tramos
            and ((t.desde in dentro) != (t.hasta in dentro))):
        p.avisos.append(f'El tramo {nombre} une también la parte que pasa con la que no pasa '
                        f'(un anillo): ábralo, o la red queda con dos tensiones unidas.')
    destino_enlace = p.destinos.get(o.alimentador)
    if destino_enlace and destino_enlace not in dentro:                 # RF-66
        p.avisos.append(f'El punto de enlace ({destino_enlace}) no queda en la parte que pasa: '
                        f'esa parte se quedará sin alimentación.')
    p.extra.update(kv_origen=origen, kv_destino=destino, nodo=o.nodo,
                   parte={'barras': len(parte.barras), 'tramos': len(tramos), 'seds': len(trafos),
                          'entrada': parte.entrada})


def _set_nueva(p: _Plan) -> None:
    """SET nueva y las ramas que pasan a ella (042:RF-5, RF-6, RF-11).

    Lo que no necesita DIgSILENT: que cada nodo sea de su alimentador y no su cabecera, y el
    tramo que se abre. El punto final lo ajusta el guion con el flujo (RF-10).
    """
    o = p.obra
    ramas = []
    for texto in o.ramas:
        alim, nodo, conexion = rama_de_set(texto)
        red = p.redes.get(alim)
        if red is None:
            raise ObrasError(f'El alimentador {alim!r} de la rama {texto!r} no está en el proyecto leído.')
        if red.topologia is None or not red.cabecera:
            raise ObrasError(f'No se leyó la red de {alim}: no se sabe qué pasa a la SET nueva.')
        if nodo == red.cabecera:
            raise ObrasError(f'El nodo {nodo} es la cabecera de {alim}: no puede pasar a otra SET.')
        try:
            parte = aguas_abajo(red.topologia, red.cabecera, nodo)
        except TroncalError as exc:
            raise ObrasError(f'El nodo {nodo} no es del alimentador {alim}: {exc}.') from None
        if conexion != nodo and conexion not in parte.barras:                                    # 118:RF-59
            raise ObrasError(f'La barra {conexion} no está en la rama de {nodo} de {alim}: la SET nueva no la alimentaría.')
        ramas.append({'alimentador': alim, 'nodo': nodo, 'conexion': conexion, 'entrada': parte.entrada,
                      'barras': len(parte.barras)})
        p.elemento(f'Alimentador nuevo hasta {conexion}', 'ElmLne',
                   f'nuevo, desde la barra de media de la SET nueva hasta {conexion} de {alim}')
        p.elemento(parte.entrada or nodo, 'ElmLne', f'se abre: la rama de {nodo} pasa a la SET nueva')
    kv_mt = p.estado.kv
    p.elemento('SET nueva', 'ElmTerm', f'barras de {o.kv_alta:g} y {kv_mt:g} kV en {o.destino}')
    p.elemento('Red externa de la SET nueva', 'ElmXnet',
               f'con la tensión y la potencia de cortocircuito de la de cabecera de {o.alimentador}')
    n = o.unidades or 1
    p.elemento('Transformador de la SET nueva', 'ElmTr2',
               f"nuevo, {f'{n} × ' if n > 1 else ''}{o.mva:g} MVA, {o.kv_alta:g}/{kv_mt:g} kV"
               + (' en paralelo' if n > 1 else ''))
    p.extra['set_nueva'] = {'punto': o.destino, 'mva': o.mva, 'unidades': n, 'kv_alta': o.kv_alta, 'kv_media': kv_mt,
                            'ramas': ramas, 'tipo': o.tipo.nombre if o.tipo else None}


def _expreso(p: _Plan) -> None:
    """Alimentador expreso desde la barra de media de la SET del alimentador (042:RF-22)."""
    ramas = []
    for texto in p.obra.ramas:
        alim, _, nodo = texto.partition('/')
        red = p.redes.get(alim.strip())
        if red is None or red.topologia is None or not red.cabecera:
            raise ObrasError(f'No se leyó la red de {alim}: no se sabe qué pasa al alimentador expreso.')
        if nodo == red.cabecera:
            raise ObrasError(f'El nodo {nodo} es la cabecera de {alim}.')
        try:
            parte = aguas_abajo(red.topologia, red.cabecera, nodo.strip())
        except TroncalError as exc:
            raise ObrasError(f'El nodo {nodo} no es del alimentador {alim}: {exc}.') from None
        ramas.append({'alimentador': alim.strip(), 'nodo': nodo.strip(), 'entrada': parte.entrada,
                      'barras': len(parte.barras)})
        p.elemento(f'Alimentador expreso hasta {nodo}', 'ElmLne',
                   f'nuevo, desde la barra de media de la SET de {alim} hasta {nodo}')
        p.elemento(parte.entrada or nodo, 'ElmLne', f'se abre: la rama de {nodo} pasa al alimentador expreso')
    p.extra['expreso'] = {'ramas': ramas, 'tipo': p.obra.tipo.nombre if p.obra.tipo else None}
    if p.obra.kv_destino:                                                                   # 118:RF-33
        alta = p.obra.kv_alta or 60.0
        p.elemento(f'Transformador de la SET {p.obra.transformador_set_mva:g} MVA {alta:g}/{p.obra.kv_destino:g} kV',
                   'ElmTr2', 'nuevo, con su barra de la tensión de la troncal nueva')
        p.extra['expreso'].update(kv_destino=p.obra.kv_destino, transformador_set_mva=p.obra.transformador_set_mva,
                                  kv_alta=alta)


def _maniobra(p: _Plan) -> None:
    """098:RF-21, RF-24: qué se abre y qué se cierra; qué SED pasan lo mide el guion con la red de ahora."""
    o = p.obra
    if o.vecino not in p.redes:
        raise ObrasError(f'El alimentador {o.vecino!r} que recibe no está en el proyecto leído.')
    p.elemento(o.maniobra, o.maniobra_clase, f'se abre: lo de aguas abajo pasa a {o.vecino} por {o.enlace}')
    p.elemento(o.enlace, o.enlace_clase, 'enlace existente: ya cerrado' if o.enlace_cerrado else 'se cierra: es el enlace existente')
    p.extra['transferencia_existente'] = {'vecino': o.vecino, 'maniobra': o.maniobra, 'enlace': o.enlace}


#: 087:RF-86: los datos del ``TypTr2`` que fija la ficha (los de ``ajuste_cabecera_pf.FICHA_EN_TIPO``): MVA, kW y %.
FICHA_EN_TYPTR2 = {'strn': ('kva', 1e-3), 'pfe': ('po_w', 1e-3), 'pcutr': ('pc_w', 1e-3), 'curmg': ('io_pct', 1.0),
                   'uktr': ('uk_pct', 1.0), 'uk0tr': ('uk_pct', 1.0)}


def _transformador(p: _Plan) -> None:
    """087:RF-86: el transformador de la SED pasa a una copia de su tipo con la ficha (020:RF-21: misma tensión y grupo,
    otra potencia, pérdidas, corriente de vacío y cortocircuito) y ``ntnum`` a las unidades en paralelo."""
    o = p.obra
    actual = p.estado.trafos.get(o.transformador)
    if actual is None:
        raise ObrasError(f'El transformador {o.transformador!r} no es del alimentador {o.alimentador}.')
    base = _tipo_del_proyecto(p, 'TypTr2', actual, f'la SED {o.sed}')
    datos = {**base.datos, **{a: float(getattr(o, campo)) * k for a, (campo, k) in FICHA_EN_TYPTR2.items()}}
    tipo = p.con_datos(base, datos, nombre_pf(o.tipo_nuevo))
    p.extra['tipo'] = tipo
    p.extra['transformador_sed'] = {'sed': o.sed, 'transformador': o.transformador, 'antes': actual, 'tipo': tipo,
                                    'kva': o.kva, 'unidades': o.unidades or 1}
    p.elemento(o.transformador, 'ElmTr2', f'typ_id {actual} → {tipo}, {o.unidades or 1} × {o.kva:g} kVA', tipo)
    p.estado.trafos[o.transformador] = tipo


_PLANES = {'transformador': _transformador, 'maniobra': _maniobra, 'condensador': _condensador, 'reconectador': _reconectador, 'regulador': _regulador,
           'seccion': _seccion, 'terna': _terna, 'tension': _tension, 'enlace': _enlace,
           'migracion': _migracion, 'consigna': _consigna, 'set_nueva': _set_nueva, 'expreso': _expreso}


def plan_simulacion(obras: Iterable[Obra], redes: Mapping[str, RedAlimentador],
                    tipos: Iterable[Tipo], *, variaciones: Iterable[str] = (),
                    destinos_enlace: Mapping[str, str] | None = None) -> list[dict[str, Any]]:
    """Por obra, lo que haría al aplicarse, sin escribir en el proyecto (RF-69).

    Las obras se planifican en el orden en que llegan: dos obras sobre el mismo tramo
    (sección y terna) se suman, y una copia que planifica una obra la reutiliza la
    siguiente (RF-62). Una obra que no se puede aplicar lleva su ``error`` y no cuenta
    para las demás.

    ``destinos_enlace``: alimentador que cede → barra del punto de enlace, la que calcula
    el guion; con ella la migración avisa si el enlace no queda en la parte que pasa
    (016:RF-66). Un enlace de la lista con la barra de destino indicada cuenta igual.
    """
    destinos = dict(destinos_enlace or {})
    tipos = list(tipos)
    proyecto = {t.nombre: t for t in tipos if t.origen == 'proyecto'}
    ajenos = {(t.origen, t.proyecto.lower(), t.clase, t.nombre.lower()): t
              for t in tipos if t.origen != 'proyecto'}
    ocupadas = list(variaciones)
    estados: dict[str, _Estado] = {}
    out = []
    for i, obra in enumerate(obras, 1):
        fila: dict[str, Any] = {'obra': i, 'clase': obra.clase, 'alimentador': obra.alimentador,
                                'casos': list(obra.casos), 'variacion': '', 'elementos': [],
                                'tipos': [], 'avisos': [], 'error': ''}
        red = redes.get(obra.alimentador)
        if red is None:
            fila['error'] = f'El alimentador {obra.alimentador!r} no está en el proyecto leído.'
            out.append(fila)
            continue
        estado = estados.setdefault(obra.alimentador, _Estado.de(red))
        plan = _Plan(obra, red, estado, proyecto, ajenos, redes=redes, estados=estados,
                     ocupadas=ocupadas, destinos=destinos)
        try:
            _PLANES[obra.clase](plan)
        except ObrasError as exc:
            fila['error'] = str(exc)
            out.append(fila)
            continue
        estados[obra.alimentador] = plan.estado
        proyecto = plan.proyecto
        if obra.clase == 'enlace' and obra.destino and punto_indicado(obra.destino) is None:
            destinos.setdefault(obra.cede, obra.destino)
        fila['variacion'] = nombre_variacion(obra, ocupadas)
        ocupadas.append(fila['variacion'])
        fila.update(plan.fila())
        out.append(fila)
    return out


# --------------------------------------------------------------------------- aplicar
def tipo_de_ficha(ficha: Mapping[str, Any]) -> Tipo:
    """Un tipo como lo lista ``tools/obras_pf.py --bibliotecas``."""
    return Tipo(ficha['nombre'], ficha['clase'], dict(ficha.get('datos') or {}),
                ficha.get('origen') or 'proyecto', ficha.get('proyecto') or '')


def red_de_lectura(alimentador: str, leido: Mapping[str, Any], *,
                   troncal: Iterable[str] = (), topologia: Red | None = None,
                   cabecera: str = '') -> RedAlimentador:
    """Un alimentador como lo lee ``tools/obras_pf.py --bibliotecas`` (RF-88).

    Un alimentador sin tensión de cabecera leída no se puede migrar ni dar tensión a
    un tipo copiado: es un error, no un 0 que haría pasar la migración por buena.
    """
    kv = leido.get('kv')
    if not isinstance(kv, (int, float)) or kv <= 0:
        raise ObrasError(f'No se leyó la tensión del alimentador {alimentador}.')
    return RedAlimentador(
        alimentador=alimentador, kv=float(kv),
        barras={b['nombre']: b['kv'] for b in leido.get('barras') or []
                if isinstance(b.get('kv'), (int, float))},
        tramos={t['nombre']: Tramo(t['nombre'], t.get('tipo') or '', int(t.get('nlnum') or 1),
                                   bool(t.get('cable')), float(t.get('largo_m') or 0.0))
                for t in leido.get('tramos') or []},
        troncal=tuple(troncal),
        trafos={t['nombre']: t.get('tipo') or '' for t in leido.get('trafos') or []},
        condensadores={c['nombre']: c.get('kv') for c in leido.get('condensadores') or []},
        reguladores={r['nombre']: r.get('tipo') or '' for r in leido.get('reguladores') or []},
        cabecera_compartida_con=tuple(leido.get('cabecera_compartida_con') or ()),
        topologia=topologia, cabecera=cabecera,
        trafo_barra={t['nombre']: t['barra'] for t in leido.get('trafos') or [] if t.get('barra')},
        banco_barra={c['nombre']: c['barra'] for c in leido.get('condensadores') or [] if c.get('barra')})


#: Diferencia que la comprobación de «Sin proyecto» tolera (RF-64): la red es la misma, así
#: que solo cabe el ruido del Newton entre dos flujos, muy por debajo de estos valores.
TOLERANCIA_KW = 0.01
TOLERANCIA_PU = 1e-5


def diferencias_sin_proyecto(antes: Mapping[str, Any], despues: Mapping[str, Any],
                             feeders: Iterable[str]) -> list[dict[str, Any]]:
    """Los alimentadores cuya cabecera o tensión mínima cambió en «Sin proyecto» (RF-64, RF-65).

    ``antes`` y ``despues`` son medidas por alimentador (``cabecera`` con ``kw`` y ``kvar``,
    y ``vm_min``), como las de ``medir_estado`` de ``tools/cargas_pf.py``. Solo se miran
    los ``feeders`` dados: los que no tienen obras activas en ese caso. Un cambio allí
    quiere decir que una obra tocó algo compartido, como un tipo.
    """
    out = []
    for feeder in sorted(feeders):
        a, d = antes.get(feeder) or {}, despues.get(feeder) or {}
        pares = [('cabecera_kw', (a.get('cabecera') or {}).get('kw'),
                  (d.get('cabecera') or {}).get('kw'), TOLERANCIA_KW),
                 ('cabecera_kvar', (a.get('cabecera') or {}).get('kvar'),
                  (d.get('cabecera') or {}).get('kvar'), TOLERANCIA_KW),
                 ('vm_min', a.get('vm_min'), d.get('vm_min'), TOLERANCIA_PU)]
        for medida, x, y, tolerancia in pares:
            if x is None and y is None:
                continue
            if x is None or y is None or abs(x - y) > tolerancia:
                out.append({'alimentador': feeder, 'medida': medida, 'antes': x, 'despues': y})
    return out


# --------------------------------------------------------------------------- persistencia (048:RF-9)
#: Cifras decimales de cada valor de la foto: lo que escribe una obra cambia mucho más que esto, y dos lecturas
#: de la misma red no deben diferir por la coma flotante (0,1 + 0,2 no es 0,3).
DECIMALES_FOTO = 6
#: Cambios que el informe enumera de una foto; el total va aparte.
MAX_CAMBIOS_FOTO = 20


def valor_de_foto(valor: Any) -> Any:
    """Un atributo leído de DIgSILENT, en forma comparable: un objeto por su nombre, un número redondeado."""
    if valor is None or isinstance(valor, (bool, str, int)):
        return valor
    if isinstance(valor, float):
        return round(valor, DECIMALES_FOTO) if math.isfinite(valor) else repr(valor)
    nombre = getattr(valor, 'loc_name', None)
    return str(nombre) if nombre is not None else repr(valor)


def foto_de_referencia(filas: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """La foto del caso de referencia: de cada elemento, por su nombre completo, su clase y sus datos (048:RF-9).

    Determinista: no depende del orden en que se leyeron. El ``sha256`` la resume; ``elementos`` dice qué
    cambió cuando dos no coinciden.
    """
    elementos = {}
    for f in filas:
        datos = {str(k): valor_de_foto(v) for k, v in (f.get('datos') or {}).items()}
        elementos[str(f['nombre'])] = {'clase': str(f.get('clase') or ''), **dict(sorted(datos.items()))}
    elementos = dict(sorted(elementos.items()))
    sello = hashlib.sha256(json.dumps(elementos, sort_keys=True, ensure_ascii=False).encode('utf-8')).hexdigest()
    return {'elementos': elementos, 'n': len(elementos), 'sha256': sello}


def cambios_de_foto(antes: Mapping[str, Any], despues: Mapping[str, Any]) -> list[str]:
    """Qué cambió entre dos fotos del mismo caso, elemento por elemento, con el valor de antes y el de después."""
    if antes.get('sha256') == despues.get('sha256'):
        return []
    a, d = antes.get('elementos') or {}, despues.get('elementos') or {}
    out = []
    for nombre in sorted(set(a) | set(d)):
        if nombre not in d:
            out.append(f'{nombre}: ya no está')
        elif nombre not in a:
            out.append(f'{nombre}: es nuevo')
        elif a[nombre] != d[nombre]:
            out += [f'{nombre} {k}: {a[nombre].get(k)!r} → {d[nombre].get(k)!r}'
                    for k in sorted(set(a[nombre]) | set(d[nombre])) if a[nombre].get(k) != d[nombre].get(k)]
    return out


def veredicto_persistencia(filas: Iterable[Mapping[str, Any]], relectura: Mapping[str, Mapping[str, Any]],
                           referencias: Mapping[str, Mapping[str, Any]]) -> dict[str, Any]:
    """Si las obras aplicadas persisten como se aplicaron y el caso de referencia no cambió (048:RF-9).

    ``filas`` son las del informe de ``aplicar`` (``variacion``, ``casos_activos``, ``error``). ``relectura``, por
    variación, lo leído al reabrir el proyecto: ``existe``, ``objetos`` (lo que graban sus etapas) y ``activa_en``
    (los casos donde está activa). ``referencias``, por caso, sus fotos ``antes`` y ``despues``.

    Una obra persiste si su variación sigue en el proyecto, graba algo y está activa exactamente donde quedó al
    aplicarla, nunca en el «Caso base» (011:RF-58). La que no convergió quedó inactiva a propósito (011:RF-66):
    persiste si sigue ahí, inactiva. Sin ninguna obra aplicada no hay nada que dar por persistido.
    """
    obras = []
    for fila in filas:
        nombre = fila.get('variacion')
        if not nombre or fila.get('error'):
            continue
        leida = relectura.get(nombre) or {}
        esperada = sorted(fila.get('casos_activos') or [])
        activa = sorted(leida.get('activa_en') or [])
        motivo = None
        if not leida.get('existe'):
            motivo = 'la variación no está en el proyecto al reabrirlo'
        elif fila.get('clase') == 'consigna' and leida.get('valores_perdidos', ['no se releyó']):
            # 098:RF-75: la consigna no está en la variación sino en el escenario: persiste si al releerlo sigue su valor.
            motivo = 'la consigna no quedó en el escenario: ' + '; '.join(leida.get('valores_perdidos') or ['no se releyó'])
        elif not int(leida.get('objetos') or 0) and fila.get('clase') not in ('maniobra', 'consigna'):
            # 098:RF-21: la transferencia por un enlace existente solo abre y cierra: es dato de operación, que guarda
            # el escenario de «Con proyecto» (042:RF-19), y su variación queda vacía a propósito.
            motivo = 'la variación no graba ningún objeto'
        elif CASO_BASE in activa:
            motivo = 'la variación está activa en el «Caso base»'
        elif sorted(set(esperada) & set(leida.get('sin_vigor_en') or [])):
            # 081:RF-78: activa pero con sus etapas después de la hora del caso: DIgSILENT no la aplica ni avisa. PE10
            # (2026-11-07): la obra salía persistida mientras «Con proyecto» no aplicaba las etapas de la base.
            motivo = ('la variación está activa en ' + ', '.join(sorted(set(esperada) & set(leida['sin_vigor_en'])))
                      + ', pero ninguna de sus etapas está en vigor a la hora del caso: DIgSILENT no la aplica')
        elif activa != esperada:
            motivo = (f'la variación está activa en {", ".join(activa) or "ningún caso"} y quedó activa en '
                      f'{", ".join(esperada) or "ninguno"}')
        obras.append({'variacion': nombre, 'existe': bool(leida.get('existe')),
                      'objetos': int(leida.get('objetos') or 0), 'activa_en': list(leida.get('activa_en') or []),
                      'esperada_en': list(fila.get('casos_activos') or []), 'ok': motivo is None, 'motivo': motivo})
    refs = {}
    for caso, fotos in referencias.items():
        antes, despues = fotos.get('antes') or {}, fotos.get('despues') or {}
        cambios = cambios_de_foto(antes, despues) if antes and despues else ['sin foto que comparar']
        refs[caso] = {'antes': antes.get('sha256'), 'despues': despues.get('sha256'), 'elementos': antes.get('n'),
                      'igual': not cambios, 'cambios': cambios[:MAX_CAMBIOS_FOTO], 'total_cambios': len(cambios)}
    motivo = None if obras else 'ninguna obra quedó aplicada: no hay nada que dar por persistido'
    ok = bool(obras) and all(o['ok'] for o in obras) and all(r['igual'] for r in refs.values())
    return {'ok': ok, 'motivo': motivo, 'obras': obras, 'referencias': refs}


# =========================================================================== aperturas (081:RF-80 a RF-85)
#: De cada clase que corta un camino, lo que dice si está fuera de servicio o abierta (081:RF-83).
ESTADO_SERVICIO: dict[str, tuple[str, ...]] = {
    'ElmLne': ('outserv',),
    'ElmTr2': ('outserv',),
    'ElmCoup': ('on_off', 'outserv'),
    'StaSwitch': ('on_off',),
}

#: Carpeta del registro de aperturas si el plan no da su fichero. Fuera de la carpeta del trabajo, que cambia en cada
#: orden: la orden siguiente tiene que encontrarlo también tras reiniciar la web (081:RF-82).
VARIABLE_APERTURAS = 'CSG_APERTURAS_DIR'


def fuera_de_servicio(clase: str, datos: Mapping[str, Any]) -> bool:
    """081:RF-83: un tramo o un transformador con ``outserv``, o un acoplador o una llave con ``on_off`` a 0."""
    if int(datos.get('outserv') or 0):
        return True
    return 'on_off' in ESTADO_SERVICIO.get(clase, ()) and datos.get('on_off') is not None and not int(datos['on_off'])


def fichero_aperturas(plan: Mapping[str, Any]):
    """El registro de lo que las obras abren en este proyecto (081:RF-80): el del plan o uno por proyecto y carpeta."""
    import os
    from pathlib import Path

    if plan.get('aperturas_fichero'):
        return Path(str(plan['aperturas_fichero']))
    carpeta = Path(os.environ.get(VARIABLE_APERTURAS) or (Path.home() / '.convertersmartgrid' / 'aperturas_pf'))
    clave = hashlib.sha256(f"{plan.get('folder') or ''}|{plan.get('project') or ''}".encode('utf-8')).hexdigest()[:16]
    legible = re.sub(r'[^A-Za-z0-9_-]+', '_', str(plan.get('project') or 'proyecto'))[:60]
    return carpeta / f'{legible}_{clave}.json'


def leer_aperturas(ruta) -> list[dict[str, Any]]:
    """Las aperturas anotadas y aún sin restituir (081:RF-82)."""
    from pathlib import Path

    ruta = Path(ruta)
    if not ruta.exists():
        return []
    try:
        datos = json.loads(ruta.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return []
    return [e for e in ((datos.get('aperturas') if isinstance(datos, dict) else None) or []) if isinstance(e, dict)]


def escribir_aperturas(ruta, entradas: Sequence[Mapping[str, Any]]) -> None:
    """Escribe el registro de una vez (``publicar_duradero``); sin entradas lo borra: no queda nada que restituir."""
    from pathlib import Path

    ruta = Path(ruta)
    if not entradas:
        try:
            ruta.unlink()
        except FileNotFoundError:
            pass
        return
    ruta.parent.mkdir(parents=True, exist_ok=True)
    publicar_duradero(ruta, json.dumps({'aperturas': list(entradas)}, ensure_ascii=False, indent=1))   # 001:RF-5


def misma_apertura(a: Mapping[str, Any], b: Mapping[str, Any]) -> bool:
    """Dos anotaciones de la misma apertura: mismo caso, elemento y variación de la obra."""
    return all(a.get(k) == b.get(k) for k in ('caso', 'clase', 'nombre', 'variacion'))


def clasificar_restos(candidatos: Sequence[Mapping[str, Any]], *, explicados: set[str], cortan: set[str],
                      anotados: set[str]) -> dict[str, list[str]]:
    """081:RF-83, RF-84: de lo fuera de servicio o abierto en «Con proyecto» y en servicio en «Sin proyecto», qué se restituye.

    ``candidatos`` lleva ``clave`` y ``nombre`` de cada uno. Lo que explica una variación activa (``explicados``) no se
    toca: es una obra o una carga nueva. De lo demás se restituye lo anotado en el registro de aperturas (``anotados``) y lo
    que deja sin tensión barras que en «Sin proyecto» la tienen (``cortan``). Pisco (2026-11-07): una escalera cortada a
    mitad dejó abiertos SEC_1091_1055499 y SEC_1091_957116 sin variación que los explicase, y 724 barras de media sin
    tensión. Lo que no corta nada ni está anotado puede ser un cambio del operador: se respeta y se avisa (los cambios
    manuales en DIgSILENT son intencionales).
    """
    out: dict[str, list[str]] = {'explicados': [], 'restituir': [], 'respetar': []}
    for c in candidatos:
        clave = str(c['clave'])
        if clave in explicados:
            out['explicados'].append(str(c['nombre']))
        elif clave in anotados or clave in cortan:
            out['restituir'].append(str(c['nombre']))
        else:
            out['respetar'].append(str(c['nombre']))
    return {k: sorted(v) for k, v in out.items()}


def es_obra_de(nombre: str, alimentador: str) -> bool:
    """``Obra_<clase>_<alimentador>`` con su número si se repite; otro alimentador no entra por parecerse (042:RF-60).

    042:RF-145: el enlace se llama ``Obra_enlace_<recibe>_<cede>`` y es de los dos. Pisco (2026-12-07): el patrón no lo
    reconocía (el otro alimentador lleva dígitos) y el retiro lo dejaba en el proyecto. Vive aquí desde la 042:RF-152,
    porque el guion de cargas también tiene que saber qué obras tiene cada alimentador.

    042:RF-174 (Nasca, 2026-12-12): la obra de un equipo lleva su nombre al final, ``Obra_transformador_NA203_SE50324``;
    sin él no era de NA203, la verificación del bloque no la reactivó y TR_SE50324 salía al 233 %."""
    a, otro = re.escape(alimentador), r'[A-Za-z0-9\-]+'
    return bool(re.fullmatch(rf'Obra_(?:[A-Za-z_]+?_{a}(?:_{otro})?|enlace_{a}_{otro}|enlace_{otro}_{a})(_\d+)?',
                             str(nombre)))


def obras_apagadas(del_proyecto: Iterable[str], activas: Iterable[str], alimentadores: Iterable[str]) -> list[str]:
    """042:RF-173: las obras de los alimentadores que existen en el proyecto y no están activas en «Con proyecto»; se
    vuelven a activar antes de decidir qué alimentadores tienen obras, para adaptarse a lo hecho y no rehacerlo.

    Nasca (2026-12-12): un fallo del guion de calibración dejó apagadas en «Con proyecto» las 10 obras de LL202, LL203,
    LL204, NA203 y NA205; la verificación del bloque no vio ninguna y mandó cuatro alimentadores «desde cero» por la
    escalera, que habría creado obras nuevas encima de las que ya estaban."""
    activas = {str(v) for v in activas}
    alims = [str(a) for a in alimentadores]
    return sorted({str(n) for n in del_proyecto
                   if str(n) not in activas and any(es_obra_de(str(n), a) for a in alims)})


#: 118:RF-74: variaciones que el conversor crea con un nombre que no lleva el alimentador al final.
PREFIJOS_SIN_ALIMENTADOR = ('Obra_set_nueva_', 'Obra_operacion_SET_', 'Obra_salida_SET_')


def variaciones_a_mano(en_con: Iterable[str], en_sin: Iterable[str], alimentadores: Iterable[str],
                       registradas: Iterable[str] = ()) -> list[str]:
    """118:RF-74: las variaciones activas en «Con proyecto» que puso el operador en DIgSILENT: ni están en «Sin proyecto»
    (lo de allí es la red de partida), ni las aplicó el conversor (``registradas``), ni llevan uno de sus nombres.
    ``alimentadores``: todos los del proyecto.

    Chincha (2026-12-17): ``Obra_seccion_120mm2_F1`` y ``Obra_banco_450kvar_F1`` se parecen a las del conversor, pero las
    del conversor son ``Obra_<clase>_<alimentador>``, con una de sus clases. La terna que él mismo aplicó no cuenta."""
    from .escaneo import PREFIJOS_PROPIOS

    propios = tuple(p for p, _que in PREFIJOS_PROPIOS if p != PREFIJO_VARIACION) + PREFIJOS_SIN_ALIMENTADOR
    ajenas = {str(v) for v in en_sin} | {str(v) for v in registradas}
    alims = [str(a) for a in alimentadores]
    clases = tuple(f'{PREFIJO_VARIACION}{k}_' for k in (*CLASES, 'banco_fuera'))
    return sorted({str(n) for n in en_con if str(n) not in ajenas and not str(n).startswith(propios)
                   and not (str(n).startswith(clases) and any(es_obra_de(str(n), a) for a in alims))})


def reparto_del_bloque(variaciones: Iterable[str], alimentadores: Iterable[str]) -> dict[str, Any]:
    """042:RF-152: de las variaciones activas en «Con proyecto», qué alimentadores ya tienen obras (solo se verifica la
    convergencia) y cuáles empiezan de cero (la escalera normal).

    Pisco (2026-12-07): al actualizar el libro de cargas nuevas, la escalera se reabría sobre las 11 obras ya hechas. El
    usuario: «en caso con proyecto déjalos los proyectos u obras, solo verifica si converge, ya no hagas cambios»."""
    nombres = sorted({str(v) for v in variaciones})
    con_obras: dict[str, list[str]] = {}
    desde_cero: list[str] = []
    for alim in alimentadores:
        suyas = [n for n in nombres if es_obra_de(n, str(alim))]
        if suyas:
            con_obras[str(alim)] = suyas
        else:
            desde_cero.append(str(alim))
    return {'con_obras': con_obras, 'desde_cero': desde_cero}


#: 042:RF-176: la variación de «Con proyecto» que deja fuera de servicio los bancos de un alimentador con sobretensión.
#: Lleva el prefijo de las obras para que la verificación la reconozca como suya (``es_obra_de``) y no la rehaga.
NOMBRE_BANCOS_FUERA = 'Obra_banco_fuera_{}'


def solo_sobretension(estado: Mapping[str, Any], tension_min_pu: float, tension_max_pu: float,
                      cargabilidad_max_pct: float) -> bool:
    """042:RF-176: si lo único que deja fuera de norma a un alimentador es la tensión alta de una barra de media: ninguna
    bajo el mínimo y ningún tramo sobre su límite. Solo entonces se prueba con sus bancos fuera de servicio.

    Usuario (Pisco, 2026-12-12): «si hay sobretensión en barra, solo desactiva el banco, corre el flujo y ve si cumple;
    ahí se cierra sin rehacer nada». CHI201 tenía 1,063 p.u. con su cabecera a 1,027 y subía su escalera en cada
    corrida desde las 04:43 sin bajarla."""
    u_min, u_max, carga = estado.get('tension_minima'), estado.get('tension_maxima'), estado.get('cargabilidad_maxima')
    alta = bool(u_max and u_max[0] is not None and float(u_max[0]) > tension_max_pu)
    baja = bool(u_min and u_min[0] is not None and float(u_min[0]) < tension_min_pu)
    sobre = bool(carga and carga[0] is not None and float(carga[0]) > cargabilidad_max_pct)
    return alta and not baja and not sobre


def fuera_de_norma_tras_bloque(estados: Mapping[str, Mapping[str, Any]], tension_min_pu: float,
                               tension_max_pu: float, cargabilidad_max_pct: float,
                               tolerancia_fuente_pu: float = 0.005) -> dict[str, str]:
    """042:RF-154: de lo que midió el guion en «Con proyecto» tras el bloque (por alimentador, la tensión mínima y la
    máxima de media con su barra y la mayor cargabilidad de líneas y transformadores con su elemento), qué alimentadores
    quedan fuera de los límites de la norma y por qué.

    Nasca (2026-12-07): con el libro nuevo, NA205 ya tenía obras y «Con proyecto» convergía, así que solo se verificó
    (RF-153) y quedó con una sobrecarga del 248 %. Un alimentador que converge pero no cumple la norma no está resuelto:
    su escalera sigue desde sus obras."""
    out: dict[str, str] = {}
    for alim, e in estados.items():
        motivos = []
        u_min, u_max, carga = e.get('tension_minima'), e.get('tension_maxima'), e.get('cargabilidad_maxima')
        if u_min and u_min[0] is not None and float(u_min[0]) < tension_min_pu:
            motivos.append(f'tensión {float(u_min[0]):.3f} p.u. en {u_min[1]} (mínimo {tension_min_pu:g})')
        fuente = e.get('tension_fuente')
        # 042:RF-175 (091:RF-58): la tensión alta que no pasa de la de su cabecera viene de la barra de la SET, medida en la
        # máxima: es informativa. PU203 (Nasca, 2026-12-12): 1,063 p.u. con su SET por encima de 1,05 subía la escalera.
        de_la_fuente = (fuente is not None and float(fuente) > tension_max_pu and u_max and u_max[0] is not None
                        and float(u_max[0]) <= float(fuente) + tolerancia_fuente_pu)
        if u_max and u_max[0] is not None and float(u_max[0]) > tension_max_pu and not de_la_fuente:
            motivos.append(f'tensión {float(u_max[0]):.3f} p.u. en {u_max[1]} (máximo {tension_max_pu:g})')
        if carga and carga[0] is not None and float(carga[0]) > cargabilidad_max_pct:
            motivos.append(f'{carga[1]} al {float(carga[0]):.0f} % (límite {cargabilidad_max_pct:g} %)')
        if motivos:
            out[str(alim)] = '; '.join(motivos)
    return out
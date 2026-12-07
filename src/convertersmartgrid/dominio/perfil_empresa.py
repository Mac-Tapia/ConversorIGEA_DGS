"""Perfil de empresa: las convenciones de una distribuidora, fuera del código (spec 002).

El conversor es universal (constitución P13). Hasta la spec 002, tres convenciones de
una distribuidora real iban como valores por defecto: el CRS de Ica (UTM 18S), la exclusión
de las SED cuyo código empieza por ``M`` (sus «trafomix») y la escala del diagrama de
NA295. En otra empresa la primera desplazaba la red cientos de kilómetros sin aviso, y la
segunda borraba SED reales que se llamaran ``M…``.

Ahora cada una sale de un perfil (RF-31):

- ``config/perfil_empresa.json``, local y fuera de git, es el perfil activo. Puede dar los
  valores él mismo o heredar los de un perfil con nombre con ``"perfil": "<nombre>"``.
- ``config/perfiles/<nombre>.json`` son perfiles con nombre, en git, con convenciones y
  nunca datos de la red. ``electro_dunas.json`` es uno más (RF-35), pero no se entrega: el
  paquete solo lleva ``plantilla.json``, ``ficticia.json`` y ``referencia.json``, el genérico
  con los criterios que antes traía el código, cada uno con su origen (086:RF-32, RF-174).

El esquema con cada clave y lo que afecta si falta está en ``perfil_esquema.py`` (086:RF-30).

Sin perfil, nada se supone: sin CRS no se convierte con georreferenciación hasta que el
usuario lo elija (RF-32), y sin patrón no se excluye ninguna SED por su nombre (RF-33).
"""
from __future__ import annotations

import json
import math
import re
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

#: Clave con la que el perfil activo hereda de un perfil con nombre.
CLAVE_BASE = 'perfil'
#: Claves de convención que este módulo valida; el resto (carpeta de DIgSILENT, límites
#: de los estudios) las leen sus módulos, del mismo fichero.
CLAVES = ('crs_origen', 'patron_sed_medicion', 'escala_diagrama', 'forma_alimentador',
          'patron_libro_clientes')
_NOMBRE_VALIDO = re.compile(r'^[a-z0-9_]+$')


class PerfilError(ValueError):
    """El perfil de empresa no se puede leer o trae un valor imposible."""


@dataclass(frozen=True)
class PerfilEmpresa:
    """Convenciones de una empresa. Un campo en None es «no se supone nada»."""

    nombre: str = ''
    crs_origen: str | None = None
    #: Expresión regular del código de las SED que son medición en MT y no SED reales.
    patron_sed_medicion: str | None = None
    #: Unidades de diagrama por metro; None deja la escala del motor.
    escala_diagrama: float | None = None
    #: Expresión regular que deben cumplir los nombres de alimentador; solo avisa.
    forma_alimentador: str | None = None
    #: Expresión regular con grupos «mes» y «anio» para los libros de clientes, o varias
    #: (025:RF-6b): la empresa que cambia la forma del nombre de un año a otro.
    patron_libro_clientes: str | tuple[str, ...] | list[str] | None = None

    def __post_init__(self) -> None:
        if isinstance(self.patron_libro_clientes, list):
            # Del JSON llega una lista; la dataclass es inmutable y se guarda como tupla.
            object.__setattr__(self, 'patron_libro_clientes', tuple(self.patron_libro_clientes))
        for clave in ('patron_sed_medicion', 'forma_alimentador', 'patron_libro_clientes'):
            valor = getattr(self, clave)
            if valor is None:
                continue
            patrones = valor if clave == 'patron_libro_clientes' and isinstance(valor, tuple) else (valor,)
            if not patrones:
                raise PerfilError(f'{clave} no puede ser una lista vacía.')
            for patron in patrones:
                if not isinstance(patron, str) or not patron.strip():
                    raise PerfilError(f'{clave} tiene que ser una expresión regular, no {patron!r}.')
                try:
                    compilado = re.compile(patron)
                except re.error as exc:
                    raise PerfilError(f'{clave} no es una expresión regular válida ({exc}): {patron!r}.') from exc
                if clave == 'patron_libro_clientes':
                    faltan = {'mes', 'anio'} - set(compilado.groupindex)
                    if faltan:
                        raise PerfilError(
                            f'{clave} debe tener grupos nombrados «mes» y «anio» '
                            f'(faltan: {", ".join(sorted(faltan))}): {patron!r}.')
        if self.crs_origen is not None and (not isinstance(self.crs_origen, str)
                                            or not self.crs_origen.strip()):
            raise PerfilError(f'crs_origen tiene que ser un código como «EPSG:xxxxx», no {self.crs_origen!r}.')
        if self.escala_diagrama is not None:
            if isinstance(self.escala_diagrama, bool) or not isinstance(self.escala_diagrama, (int, float)):
                raise PerfilError(f'escala_diagrama tiene que ser un número, no {self.escala_diagrama!r}.')
            if not self.escala_diagrama > 0:
                raise PerfilError(f'escala_diagrama tiene que ser mayor que 0: {self.escala_diagrama}.')

    def valores(self) -> dict[str, Any]:
        """El perfil tal como se registra en el manifiesto del lote (RF-37)."""
        return asdict(self)

    def nombre_fuera_de_forma(self, nombres: list[str]) -> list[str]:
        """Nombres de alimentador que no cumplen ``forma_alimentador`` (vacío sin forma)."""
        if not self.forma_alimentador:
            return []
        forma = re.compile(self.forma_alimentador)
        return [n for n in nombres if not forma.fullmatch(n)]


#: Sin perfil: ninguna convención supuesta.
SIN_PERFIL = PerfilEmpresa()


def _raiz() -> Path:
    from .runtime_paths import raiz_programa

    return raiz_programa()


#: Variable de entorno con otra ruta del perfil activo. Las pruebas la apuntan a un
#: fichero que no existe: si leyeran el perfil de la máquina, darían otro resultado en
#: cada equipo.
VARIABLE_RUTA = 'CSG_PERFIL_EMPRESA'


def ruta_perfil_activo() -> Path:
    import os

    otra = os.environ.get(VARIABLE_RUTA, '').strip()
    if otra:
        return Path(otra)
    from .runtime_paths import raiz_local

    return raiz_local(_raiz()) / 'config' / 'perfil_empresa.json'


def carpeta_perfiles() -> Path:
    return _raiz() / 'config' / 'perfiles'


#: 020:RF-63: el catálogo de fichas de transformadores de SED que trae el conversor.
CATALOGO_FICHAS_SED = Path('config') / 'fichas' / 'transformadores_sed.json'


def seccion_transformadores_sed(datos: Mapping[str, Any] | None = None) -> dict[str, Any] | None:
    """020:RF-63: las fichas de transformadores de SED del perfil; si el perfil no las trae, las del conversor.

    Usuario (2026-11-11): «las fichas deben ser parte del conversor». El programa instalado sin perfil no pudo cambiar
    SE20701 (1 506 kVA de cliente en 50 kVA) y CA191 no quedó válido. Las del perfil de la empresa mandan; las del conversor
    (NTP 370.400, norma técnica nacional) llevan ``origen: conversor`` para que el informe diga de dónde salen.
    """
    datos = datos_perfil() if datos is None else datos
    propia = (datos.get('calibracion') or {}).get('transformadores_sed')
    if propia:
        return dict(propia)
    ruta = _raiz() / CATALOGO_FICHAS_SED
    try:
        catalogo = json.loads(ruta.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    return {k: v for k, v in catalogo.items() if not k.startswith('_')}


def perfiles_disponibles(carpeta: Path | None = None) -> list[str]:
    """Nombres de los perfiles de ``config/perfiles``, ordenados."""
    carpeta = carpeta_perfiles() if carpeta is None else Path(carpeta)
    if not carpeta.is_dir():
        return []
    return sorted(p.stem for p in carpeta.glob('*.json') if _NOMBRE_VALIDO.match(p.stem))


def _leer_json(ruta: Path) -> dict[str, Any]:
    try:
        datos = json.loads(ruta.read_text(encoding='utf-8'))
    except (OSError, ValueError) as exc:
        raise PerfilError(f'No se pudo leer el perfil de empresa {ruta.name}: {exc}') from exc
    if not isinstance(datos, dict):
        raise PerfilError(f'El perfil de empresa {ruta.name} debe ser un objeto JSON.')
    return datos


def _construir(nombre: str, datos: dict[str, Any], origen: str) -> PerfilEmpresa:
    try:
        return PerfilEmpresa(nombre=nombre, **{k: datos[k] for k in CLAVES if k in datos})
    except PerfilError as exc:
        raise PerfilError(f'{exc} (perfil {origen})') from exc


def perfil_con_nombre(nombre: str, carpeta: Path | None = None) -> PerfilEmpresa:
    """El perfil ``config/perfiles/<nombre>.json``."""
    if not isinstance(nombre, str) or not _NOMBRE_VALIDO.match(nombre):
        raise PerfilError(f'Nombre de perfil no válido: {nombre!r} (minúsculas, cifras y «_»).')
    carpeta = carpeta_perfiles() if carpeta is None else Path(carpeta)
    ruta = carpeta / f'{nombre}.json'
    if not ruta.is_file():
        disponibles = ', '.join(perfiles_disponibles(carpeta)) or 'ninguno'
        raise PerfilError(f'No existe el perfil de empresa «{nombre}» (disponibles: {disponibles}).')
    return _construir(nombre, _leer_json(ruta), ruta.name)


def crs_o_perfil(crs: str | None) -> str | None:
    """``crs`` si se indicó; si no, el del perfil activo; None si ninguno lo da."""
    return crs or cargar_perfil().crs_origen


def cargar_perfil(ruta: Path | None = None, *, carpeta: Path | None = None) -> PerfilEmpresa:
    """El perfil activo: ``config/perfil_empresa.json`` sobre el perfil del que hereda.

    Sin fichero, :data:`SIN_PERFIL`. Una clave del perfil activo pisa la heredada; una
    clave puesta a ``null`` la anula, para no heredar una convención que no aplica.
    """
    ruta = ruta_perfil_activo() if ruta is None else Path(ruta)
    if not ruta.is_file():
        return SIN_PERFIL
    datos = _leer_json(ruta)
    base = datos.get(CLAVE_BASE)
    if base is None:
        return _construir('', datos, ruta.name)
    heredado = perfil_con_nombre(base, carpeta)
    valores = {k: v for k, v in heredado.valores().items() if k in CLAVES}
    valores.update({k: datos[k] for k in CLAVES if k in datos})
    return _construir(heredado.nombre, valores, ruta.name)


def moneda_informes(datos: dict[str, Any]) -> str | None:
    """El rótulo de la moneda de informes y pantallas (086:RF-28), o None si el perfil no lo da.

    Los dos informes escribían una moneda fija: la de otra empresa o país habría ido mal rotulada sin
    avisar. Sin clave no se supone ninguna.
    """
    valor = (datos.get('informes') or {}).get('moneda')
    if valor is None:
        return None
    if not isinstance(valor, str) or not valor.strip():
        raise PerfilError(f'informes.moneda tiene que ser un texto como el símbolo de la moneda, no {valor!r}.')
    return valor.strip()


def factor_potencia_cargas(datos: dict[str, Any],
                           clave: str = 'factor_potencia_cargas') -> float | None:
    """Un factor de potencia de la sección ``calibracion`` del perfil (015:RF-57), o None.

    ``factor_potencia_cargas``: el de las SED escaladas (RF-54); ``factor_potencia_minimo_fijas``:
    el mínimo de los clientes fijos, compensados por su banco propio (RF-62). una distribuidora real
    pide 0,98 en los dos (2026-10-15). Sin la clave no se supone nada (RF-55).
    """
    valor = (datos.get('calibracion') or {}).get(clave)
    if valor is None:
        return None
    if isinstance(valor, bool) or not isinstance(valor, (int, float)) or not 0 < valor <= 1:
        raise PerfilError(f'calibracion.{clave} tiene que estar entre 0 (sin incluirlo) y 1, '
                          f'no {valor!r}.')
    return float(valor)


#: 042:RF-39, 086:RF-174: los parámetros del método de la escalera (cuántos sorteos, con qué tolerancia, cuántas variantes y
#: con qué probabilidad de cumplir se da una obra por buena). Son del conversor, no de una empresa ni de una norma: el
#: perfil puede cambiarlos, y sin él se dicen como supuesto. Los criterios de la empresa que vivían aquí (horizonte y
#: márgenes de la SET nueva, su umbral de potencia y su radio) pasaron al perfil de referencia, y lo normativo (banda de
#: tensión, cargabilidad, tasa y vida útil) sale del esquema con su norma citada.
PLANEAMIENTO_DE_REFERENCIA: dict[str, dict[str, Any]] = {
    'escalera': {'cumplimiento': 0.95, 'sorteos': 200, 'tolerancia_pu': 0.005, 'tolerancia_carga_pct': 1.0, 'max_variantes': 150},
    # Sin libro no hay hoja que leer: la SET se dimensiona con su transformador normalizado (042:RF-33).
    'planificacion': {'modulos_pit': {'hoja': '', 'fila_cabecera_contiene': '', 'columnas': {}}},
}
#: 086:RF-174: el perfil con nombre que reúne los criterios que el código traía fijos hasta el 2026-12-05.
PERFIL_DE_REFERENCIA = 'referencia'
#: Clave interna del perfil completado: las rutas cuyo valor puso la norma y no la empresa (086:RF-176).
DE_LA_NORMA = '_de_la_norma'
#: Secciones que el perfil activo completa clave a clave sobre el heredado (063:RF-41, 086:RF-181).
SECCIONES_POR_CLAVE = ('informes', 'estudios', 'calibracion', 'escalera', 'planificacion')


class PerfilClaveFaltante(PerfilError):
    """086:RF-177: un criterio de empresa que el flujo necesita y el perfil no da; nunca se supone."""

    def __init__(self, clave: str):
        self.clave = clave
        seccion = clave.split('.')[0]
        super().__init__(
            f'Falta «{clave}» en el perfil de la empresa y no es un valor de norma: el programa no lo supone. '
            f'Póngalo en «Perfil de la empresa» de la web o en config/perfil_empresa.json (sección «{seccion}»), '
            f'o herede el perfil de referencia con {{"perfil": "{PERFIL_DE_REFERENCIA}"}}.')


def _hojas_del_esquema(nodo: Mapping[str, Any], prefijo: str = '') -> list[tuple[str, Mapping[str, Any]]]:
    salida = []
    for clave, sub in (nodo.get('properties') or {}).items():
        salida.append((f'{prefijo}{clave}', sub))
        salida += _hojas_del_esquema(sub, f'{prefijo}{clave}.')
    return salida


def criterios_del_esquema() -> dict[str, dict[str, Any]]:
    """086:RF-175: los criterios que el código no fija (``x-criterio`` del esquema), con su norma si la tienen.

    ``norma`` es el valor de la norma, o None si el dato es solo de la empresa; ``cita``, la norma que lo fija.
    """
    ruta = Path(__file__).resolve().parents[1] / 'schemas' / 'perfil_empresa_v1.schema.json'
    esquema = json.loads(ruta.read_text(encoding='utf-8'))
    return {clave: {'funcion': nodo.get('x-funcion', ''), 'origen': nodo.get('x-origen', ''),
                    'norma': (nodo.get('x-norma') or {}).get('valor'), 'cita': (nodo.get('x-norma') or {}).get('cita', '')}
            for clave, nodo in _hojas_del_esquema(esquema) if nodo.get('x-criterio')}


def _en_ruta(datos: Mapping[str, Any] | None, ruta: str) -> Any:
    actual: Any = datos
    for parte in ruta.split('.'):
        if not isinstance(actual, Mapping):
            return None
        actual = actual.get(parte)
    return actual


def exigir_del_perfil(datos: Mapping[str, Any] | None, ruta: str) -> Any:
    """086:RF-176, RF-177: el valor de ``ruta`` en el perfil; si falta, el de su norma o el error que nombra la clave."""
    valor = _en_ruta(datos, ruta)
    if valor is not None:
        return valor
    norma = criterios_del_esquema().get(ruta, {}).get('norma')
    if norma is None:
        raise PerfilClaveFaltante(ruta)
    return norma


def es_de_la_norma(perfil: Mapping[str, Any], ruta: str) -> bool:
    """086:RF-176: si el valor de ``ruta`` del perfil completado lo puso la norma y no la empresa."""
    return ruta in (perfil.get(DE_LA_NORMA) or ())


def perfil_de_referencia(carpeta: Path | None = None) -> dict[str, Any]:
    """086:RF-180: el perfil de referencia, para enseñar en la web el valor que propone junto a cada criterio."""
    carpeta = carpeta_perfiles() if carpeta is None else Path(carpeta)
    ruta = carpeta / f'{PERFIL_DE_REFERENCIA}.json'
    return _leer_json(ruta) if ruta.is_file() else {}


def completar_planeamiento(datos: dict[str, Any] | None, tipo_cambio: float | None = None) -> tuple[dict[str, Any], list[str]]:
    """042:RF-39, 086:RF-176: el perfil con lo normativo y los parámetros del método que le faltan; lo suyo no se pisa.

    Lo normativo sale de la norma que cita el esquema, y el aviso la nombra. Los criterios de la empresa no se completan:
    quien los necesita los pide con :func:`exigir_del_perfil`, que detiene el flujo con la clave (086:RF-177).
    """
    perfil = dict(datos or {})
    supuestos = []
    normas: list[str] = []
    de_la_norma: list[str] = []
    for ruta, criterio in criterios_del_esquema().items():
        if criterio['norma'] is None or _en_ruta(perfil, ruta) is not None:
            continue
        seccion, clave = ruta.split('.', 1)
        perfil[seccion] = {**(perfil.get(seccion) or {}), clave: criterio['norma']}
        de_la_norma.append(ruta)
        normas.append(f'{ruta} = {criterio["norma"]} ({criterio["cita"]})')
    perfil[DE_LA_NORMA] = de_la_norma
    for seccion, referencia in PLANEAMIENTO_DE_REFERENCIA.items():
        propio = dict(perfil.get(seccion) or {})
        for clave, valor in referencia.items():
            if propio.get(clave) is None:
                propio[clave] = valor
                if clave != 'modulos_pit':
                    supuestos.append(f'{seccion}.{clave} = {valor}')
        perfil[seccion] = propio
    esc = perfil['escalera']
    if (esc.get('moneda_precios_perdidas') or esc.get('moneda')) != esc.get('moneda') and not tipo_cambio:
        # Sin tipo de cambio no se valoran las pérdidas, pero las obras se proponen igual.
        esc['precio_perdidas_kwh'] = esc['precio_perdidas_kw_mes'] = None
        supuestos.append('pérdidas sin valorar: falta el tipo de cambio')
    avisos = [f"Supuestos técnicos de referencia, el perfil no los da: {'; '.join(supuestos)}."] if supuestos else []
    if normas:
        avisos.append(f"Valores de la norma, el perfil no los da: {'; '.join(normas)}.")
    return perfil, avisos


def bancos_kvar_por_tension(datos: dict[str, Any]) -> dict[float, float] | None:
    """El tamaño de banco por tensión de ``calibracion.bancos_kvar_por_tension`` (021:RF-65).

    Cada empresa da los suyos; el perfil de referencia trae los de la empresa con que se desarrolló el conversor
    (086:RF-174). Sin la clave, ``None``: no se supone ninguno (P13).
    """
    valor = (datos.get('calibracion') or {}).get('bancos_kvar_por_tension')
    if valor is None:
        return None
    if not isinstance(valor, dict) or not valor:
        raise PerfilError('calibracion.bancos_kvar_por_tension tiene que ser {"kV": kvar, ...}.')
    out = {}
    for kv, kvar in valor.items():
        try:
            tension = float(str(kv).replace(',', '.'))
        except ValueError as exc:
            raise PerfilError(f'calibracion.bancos_kvar_por_tension: {kv!r} no es una tensión en kV.') from exc
        try:
            capacidad = float(kvar) if _positivo(kvar) else None
        except OverflowError:
            capacidad = None
        if (not math.isfinite(tension) or tension <= 0 or capacidad is None
                or not math.isfinite(capacidad)):
            raise PerfilError(f'calibracion.bancos_kvar_por_tension: {kv!r} → {kvar!r} tiene que '
                              'ser finito y positivo.')
        out[tension] = capacidad
    return out


def bancos_del_perfil_activo() -> dict[float, float] | None:
    """086:RF-179: el tamaño de banco por tensión del perfil activo, con el que la conversión completa un banco sin capacidad."""
    return bancos_kvar_por_tension(datos_perfil())


def _positivo(v: Any) -> bool:
    return not isinstance(v, bool) and isinstance(v, (int, float)) and v > 0


def transformadores_sed(datos: dict[str, Any]) -> dict[str, Any] | None:
    """Las fichas de transformadores de ``calibracion.transformadores_sed`` (020:RF-29 a RF-31).

    Con ellas se proponen transformadores nuevos para las SED fijas sobrecargadas. En PA297
    (2026-10-16) SE30940 pedía 3818 kVA sobre 400 kVA y hubo que buscar a mano la ficha de
    la NTP 370.400; la norma es de Perú, así que va en el perfil y no en el código (P13).
    Devuelve ``None`` sin la sección; si no, el umbral, las tablas válidas (``fichas`` por
    kVA, ``(po_w, pc_w, io_pct, uk_pct)``) y un aviso por cada fila o tabla descartada.
    """
    seccion = (datos.get('calibracion') or {}).get('transformadores_sed')
    if seccion is None:
        return None
    umbral = seccion.get('umbral_carga_pct')
    if not _positivo(umbral) or umbral > 100:
        raise PerfilError('calibracion.transformadores_sed.umbral_carga_pct tiene que estar '
                          f'entre 0 (sin incluirlo) y 100, no {umbral!r}.')
    perfil = datos.get(CLAVE_BASE) or 'activo'
    tablas, avisos = [], []
    for n, tabla in enumerate(seccion.get('tablas') or [], 1):
        norma = str(tabla.get('norma') or f'tabla {n}')
        kv_min, kv_max = tabla.get('kv_min'), tabla.get('kv_max')
        if (isinstance(kv_min, bool) or not isinstance(kv_min, (int, float)) or kv_min < 0
                or not _positivo(kv_max) or kv_max <= kv_min):
            avisos.append(f'perfil {perfil}: la tabla «{norma}» no tiene un rango de tensión '
                          f'primaria válido ({kv_min!r} a {kv_max!r} kV); no se usa.')
            continue
        fichas = {}
        for kva, fila in (tabla.get('fichas') or {}).items():
            try:
                potencia = float(kva)
            except (TypeError, ValueError):
                potencia = None
            if (potencia is None or potencia <= 0 or not isinstance(fila, list)
                    or len(fila) != 4 or not all(_positivo(v) for v in fila)):
                avisos.append(f'perfil {perfil}: la fila {kva!r} de la tabla «{norma}» tiene que '
                              f'ser [Po W, Pc W, Io %, uk %] positivos, no {fila!r}; no se usa.')
                continue
            fichas[int(potencia) if potencia.is_integer() else potencia] = tuple(fila)
        if not fichas:
            avisos.append(f'perfil {perfil}: la tabla «{norma}» no tiene ninguna fila válida; '
                          'no se usa.')
            continue
        tablas.append({'norma': norma, 'codigo': str(tabla.get('codigo') or ''),
                       'kv_min': kv_min, 'kv_max': kv_max, 'fichas': dict(sorted(fichas.items()))})
    return {'umbral_carga_pct': umbral, 'tablas': tablas, 'avisos': avisos}


#: Medidores de una central térmica en un tramo de un alimentador (021:RF-25, RF-27).
CAMPOS_CENTRAL = ('generacion', 'llegada', 'salida')


def centrales_termicas(datos: dict[str, Any]) -> dict[str, dict[str, str]]:
    """La sección ``centrales_termicas`` del perfil: ``{alimentador: {generacion, llegada,
    salida, nodo}}`` (021:RF-27), o vacía.

    NA295 tiene en su troncal la central de Nasca, y el libro de medidores la trae como
    tres «alimentadores» que no son de la red (CTBarra, CTLADOSET, CTLADOCARGA). Es un
    dato de la red de la empresa, no una convención: va en el perfil local. ``nodo`` es
    optativo: el nombre de la barra en DIgSILENT cambia con cada proyecto importado.
    """
    seccion = datos.get('centrales_termicas')
    if seccion is None:
        return {}
    if not isinstance(seccion, dict):
        raise PerfilError('centrales_termicas tiene que ser un objeto {alimentador: {generacion, '
                          f'llegada, salida, nodo}}, no {seccion!r}.')
    out = {}
    for alimentador, central in seccion.items():
        if not isinstance(central, dict):
            raise PerfilError(f'centrales_termicas.{alimentador} tiene que ser un objeto, no {central!r}.')
        faltan = [c for c in CAMPOS_CENTRAL if not str(central.get(c) or '').strip()]
        if faltan:
            raise PerfilError(f'centrales_termicas.{alimentador}: falta el medidor de '
                              f'{", ".join(faltan)}.')
        out[str(alimentador).strip()] = {
            **{c: str(central[c]).strip() for c in CAMPOS_CENTRAL},
            'nodo': str(central.get('nodo') or '').strip(),
        }
    return out


#: 042:RF-111: el coloreado nativo de DIgSILENT con que se ven las obras; el número es el «normal» de
#: ``SetColscheme.SetColouring`` (referencia de Python de PowerFactory 2024, tabla 5.5.6).
MODOS_COLOREADO_OBRAS = {'variaciones': 8, 'etapa_de_registro': 24, 'ubicacion_original': 30}

#: 042:RF-109 a RF-112: cómo se ven las obras nuevas en los diagramas si el perfil no dice otra cosa. Rojo, el color
#: con que los planos de planeamiento marcan lo nuevo, puesto a cada variación ``Obra_*`` y mostrado con el coloreado
#: «Modificaciones en variaciones» en datos básicos (101) y en el flujo de carga (102), que es la página que queda tras
#: el flujo de «Con proyecto». ``grafico`` y ``conector`` son atributos de los ``IntGrf`` e ``IntGrfcon`` de lo que la
#: obra añade (el achurado o el trazo de su símbolo); vacíos, solo el coloreado nativo, que vuelve solo al retirar la obra.
#: El color es un índice de la paleta de DIgSILENT, como ``icolor`` de la variación e ``iCol`` del símbolo: la sonda de
#: NA203_NA205 (2026-11-25), el proyecto que el usuario dio de modelo, los tiene así (1 y 4), y los símbolos de sus obras
#: llevan los mismos atributos que los demás; lo que las distingue es el color de su variación. 2 es el rojo.
#: 042:RF-111: el color 1 de la paleta, el de las variaciones de obra de NA203_NA205. El 2026-11-29 la T70 leyó las
#: 49 obras de NA203_NA205 con el color 1 y las que ponía el conversor con el 2; el usuario: «usa el color 1 como en
#: NA203_NA205».
#: 042:RF-121: el usuario (2026-11-30, LL202): «debe haber un código general donde se achure con diferentes colores
#: cada obra seleccionada o alternativa en el caso con proyecto … para identificar las propuestas de dónde a dónde».
#: Todas las variaciones del proyecto (obras, cargas nuevas, fichas de conductores y SED) estaban en el color 1 y la
#: obra no se distinguía de las 211 fichas. Cada obra toma en orden un color de ``colores_obras``, las cargas nuevas
#: ``color_cargas_nuevas`` y las variaciones del conversor que no son obra ni carga quedan en ``color_indice``.
#: 042:RF-150: el usuario (2026-12-07, Pisco): «las nuevas cargas deben ser de color azul para distinguir en DIgSILENT
#: dónde se ha dibujado» y «no deben ser del mismo color del feeder». La sonda de la paleta de Pisco (DecodeColour,
#: 2026-12-07) da el 4 como azul puro (0, 0, 255) y el 3 como verde puro; el 4 sale de las obras para que el azul solo
#: sea de las cargas nuevas.
#: 042:RF-151: «los feeders deben ser de diferentes colores para identificar; color oscuro debe ser». La misma sonda
#: leyó 18 de los 30 alimentadores de Pisco con el mismo rojo oscuro (el 11) y dos con un azul. Cada alimentador toma
#: en orden de nombre un RGB de ``colores_alimentadores``, todos oscuros y sin tonos azules; DIgSILENT los guarda
#: codificados (``Application.EncodeColour``), como los que ya traía el proyecto.
ESTILO_OBRAS_GRAFICAS: dict[str, Any] = {
    'color_indice': 1,
    'colores_obras': [2, 3, 5, 6, 7, 8, 9, 10],
    'color_cargas_nuevas': 4,
    'colores_alimentadores': [[128, 0, 0], [0, 100, 0], [139, 69, 19], [85, 107, 47], [128, 0, 128],
                              [0, 128, 128], [178, 34, 34], [47, 79, 79], [184, 134, 11], [139, 0, 139],
                              [0, 0, 0], [165, 42, 42], [34, 139, 34], [128, 128, 0], [199, 21, 133],
                              [105, 105, 105]],
    'coloreado': 'variaciones',
    'paginas': [101, 102],
    'grafico': {},
    'conector': {},
    'normal': {},
}


def _atributos_graficos(seccion: str, valor: Any) -> dict[str, Any]:
    if not isinstance(valor, Mapping):
        raise PerfilError(f'obras_graficas.{seccion} tiene que ser {{"atributo": valor, ...}}, no {valor!r}.')
    out = {}
    for atributo, v in valor.items():
        if not isinstance(atributo, str) or not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*', atributo):
            raise PerfilError(f'obras_graficas.{seccion}: {atributo!r} no es un nombre de atributo de DIgSILENT.')
        if not (v == 'color' or (isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v))):
            raise PerfilError(f'obras_graficas.{seccion}.{atributo} tiene que ser un número o «color», no {v!r}.')
        out[atributo] = v
    return out


def calendario_feriados(datos: Mapping[str, Any], raiz: Path | None = None) -> Path | None:
    """089:RF-125: la carpeta del calendario de feriados del país que declara el perfil (``calendario_feriados``).

    El 2026-11-29 el pronóstico de cabecera entrenó en Colab sin calendario ni clima y sus modelos no superaban al perfil
    semanal en la máxima: sin feriados no ven los días que cambian la punta. Sin la clave no se supone ningún país (P13).
    """
    codigo = datos.get('calendario_feriados')
    if codigo in (None, ''):
        return None
    if not isinstance(codigo, str) or not re.fullmatch(r'[A-Z]{2}', codigo):
        raise PerfilError(f'calendario_feriados tiene que ser un código de país de dos letras, no {codigo!r}.')
    from .runtime_paths import raiz_programa
    carpeta = (raiz or raiz_programa()) / 'config' / 'calendarios' / codigo
    if not any(carpeta.glob('*.csv')):
        raise PerfilError(f'calendario_feriados: no hay calendario de {codigo} en {carpeta}.')
    return carpeta


def punto_de_clima(datos: Mapping[str, Any]) -> dict[str, Any] | None:
    """089:RF-126: el punto cuya temperatura horaria entra en el pronóstico (``clima`` del perfil); sin él, ninguno (P13)."""
    clima = datos.get('clima')
    if clima in (None, {}):
        return None
    if not isinstance(clima, Mapping):
        raise PerfilError('clima tiene que ser {"latitud": …, "longitud": …, "lugar": …, "desde": "AAAA-MM-DD"}.')
    try:
        lat, lon = float(clima['latitud']), float(clima['longitud'])
    except (KeyError, TypeError, ValueError):
        raise PerfilError('clima tiene que traer latitud y longitud en grados.') from None
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise PerfilError(f'clima: latitud {lat} o longitud {lon} imposibles.')
    desde = str(clima.get('desde') or '')
    if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', desde):
        raise PerfilError('clima.desde tiene que ser una fecha AAAA-MM-DD: el primer día de temperatura que se pide.')
    return {'latitud': lat, 'longitud': lon, 'lugar': str(clima.get('lugar') or ''), 'desde': desde}


def exogenas_anuales(datos: Mapping[str, Any], raiz: Path | None = None) -> tuple[Path, str] | None:
    """089:RF-127, 031:RF-19: el registro de PBI y población del perfil (``exogenas_anuales``) y su región.

    El 2026-11-29 la proyección anual del PIDE corría sin registro aunque la 031 lo admite, y el pronóstico de Colab con
    otras exógenas: el usuario pidió que el corto y el largo plazo usen las mismas. Sin la clave no se supone ninguna (P13).
    """
    anual = datos.get('exogenas_anuales')
    if anual in (None, {}):
        return None
    if not isinstance(anual, Mapping) or not str(anual.get('registro') or '').strip() or not str(anual.get('region') or '').strip():
        raise PerfilError('exogenas_anuales tiene que ser {"registro": "<carpeta de config/exogenas>", "region": "<región>"}.')
    nombre = str(anual['registro']).strip()
    if not re.fullmatch(r'[A-Za-z0-9_-]+', nombre):
        raise PerfilError(f'exogenas_anuales.registro tiene que ser el nombre de una carpeta, no {nombre!r}.')
    from .runtime_paths import raiz_programa
    ruta = (raiz or raiz_programa()) / 'config' / 'exogenas' / nombre / 'registro_anual.xlsx'
    if not ruta.is_file():
        raise PerfilError(f'exogenas_anuales: no está el registro {ruta}.')
    return ruta, str(anual['region']).strip()


def estilo_obras_graficas(datos: Mapping[str, Any]) -> dict[str, Any]:
    """El estilo de las obras nuevas en los diagramas de DIgSILENT, de ``obras_graficas`` del perfil (042:RF-111).

    Usuario (2026-11-25): «los achurados y coloreados deben ser como se hizo en NA205_NA203, esto debe ser universal
    para cualquier proyecto en DIgSILENT para identificar las nuevas obras». El estilo es de la empresa, no del
    código (P13): sin la clave, :data:`ESTILO_OBRAS_GRAFICAS`; cada subclave del perfil pisa solo la suya.
    """
    seccion = datos.get('obras_graficas')
    if seccion is None:
        seccion = {}
    if not isinstance(seccion, Mapping):
        raise PerfilError(f'obras_graficas tiene que ser un objeto, no {seccion!r}.')
    estilo = {**ESTILO_OBRAS_GRAFICAS, **{k: v for k, v in seccion.items() if not str(k).startswith('_')}}
    desconocidas = sorted(set(estilo) - set(ESTILO_OBRAS_GRAFICAS))
    if desconocidas:
        raise PerfilError(f'obras_graficas no tiene las claves {", ".join(desconocidas)}.')
    indice = estilo['color_indice']
    if not isinstance(indice, int) or isinstance(indice, bool) or not 0 <= indice <= 255:
        raise PerfilError(f'obras_graficas.color_indice tiene que ser un color de la paleta de DIgSILENT, de 0 a 255, '
                          f'no {indice!r}.')
    if estilo['coloreado'] is not None and estilo['coloreado'] not in MODOS_COLOREADO_OBRAS:
        raise PerfilError(f'obras_graficas.coloreado tiene que ser {", ".join(MODOS_COLOREADO_OBRAS)} o null, '
                          f'no {estilo["coloreado"]!r}.')
    paginas = estilo['paginas']
    if not isinstance(paginas, (list, tuple)) or not all(isinstance(p, int) and not isinstance(p, bool) and p > 0
                                                         for p in paginas):
        raise PerfilError(f'obras_graficas.paginas tiene que ser una lista de páginas de cálculo de DIgSILENT '
                          f'(101 datos básicos, 102 flujo de carga…), no {paginas!r}.')
    colores = estilo['colores_obras']
    if (not isinstance(colores, (list, tuple)) or not colores
            or not all(isinstance(c, int) and not isinstance(c, bool) and 0 <= c <= 255 for c in colores)):
        raise PerfilError(f'obras_graficas.colores_obras tiene que ser una lista de colores de la paleta de DIgSILENT '
                          f'(0 a 255), no {colores!r}.')
    cargas = estilo['color_cargas_nuevas']
    if not isinstance(cargas, int) or isinstance(cargas, bool) or not 0 <= cargas <= 255:
        raise PerfilError(f'obras_graficas.color_cargas_nuevas tiene que ser un color de la paleta de DIgSILENT, '
                          f'de 0 a 255, no {cargas!r}.')
    alims = estilo['colores_alimentadores']
    if (not isinstance(alims, (list, tuple)) or not alims
            or not all(isinstance(c, (list, tuple)) and len(c) == 3
                       and all(isinstance(x, int) and not isinstance(x, bool) and 0 <= x <= 255 for x in c)
                       for c in alims)):
        raise PerfilError(f'obras_graficas.colores_alimentadores tiene que ser una lista de colores [rojo, verde, azul] '
                          f'de 0 a 255, no {alims!r}.')
    salida = {'color_indice': indice, 'colores_obras': list(colores), 'color_cargas_nuevas': cargas,
              'colores_alimentadores': [list(c) for c in alims],
              'coloreado': estilo['coloreado'],
              'modo': MODOS_COLOREADO_OBRAS.get(estilo['coloreado']), 'paginas': list(paginas),
              **{s: _atributos_graficos(s, estilo[s]) for s in ('grafico', 'conector', 'normal')}}
    # Sin el valor normal, el símbolo de un tramo existente que una obra retirada cambió se quedaría marcado.
    sin_normal = sorted((set(salida['grafico']) | set(salida['conector'])) - set(salida['normal']))
    if sin_normal:
        raise PerfilError(f'obras_graficas.normal tiene que dar el valor sin obra de {", ".join(sin_normal)}.')
    return salida


def datos_perfil(ruta: Path | None = None, *, carpeta: Path | None = None) -> dict[str, Any]:
    """Todas las claves del perfil activo, con la herencia resuelta.

    :func:`cargar_perfil` solo valida las convenciones de la conversión; las secciones de
    otros módulos (``informes`` de la spec 017) también se heredan del perfil con nombre,
    para que las bandas de una distribuidora real no haya que copiarlas al perfil local. Una clave
    del perfil activo pisa la heredada entera.
    """
    ruta = ruta_perfil_activo() if ruta is None else Path(ruta)
    if not ruta.is_file():
        return {}
    datos = _leer_json(ruta)
    base = datos.get(CLAVE_BASE)
    if base is None:
        return datos
    perfil_con_nombre(base, carpeta)   # valida el nombre y que exista
    carpeta = carpeta_perfiles() if carpeta is None else Path(carpeta)
    heredados = _leer_json(carpeta / f'{base}.json')
    combinado = {**heredados, **datos}
    # 063:RF-41: ``informes`` es una sección: el perfil local que cambia un rótulo no pierde lo demás
    # (el local de una distribuidora real tapaba ``libro_perdidas`` y el botón del informe fallaba).
    # 086:RF-181: lo mismo en las secciones de los criterios: quien hereda el perfil de referencia y cambia desde la web
    # el crecimiento no pierde el resto de ``planificacion`` (sin esto, la SET nueva se detenía pidiendo su radio).
    for seccion in SECCIONES_POR_CLAVE:
        if isinstance(heredados.get(seccion), dict) and isinstance(datos.get(seccion), dict):
            combinado[seccion] = {**heredados[seccion], **datos[seccion]}
    return combinado


def estructura_empresa(ruta: Path | None = None, *, carpeta: Path | None = None):
    """La estructura zonal → SET → alimentadores del perfil activo, o ``None`` (022:RF-1, RF-6).

    El JSON aparte que nombra ``estructura`` se busca junto al perfil activo y, si no está,
    junto a los perfiles con nombre: el local de una distribuidora real solo dice
    ``{"perfil": "electro_dunas"}`` y la tabla va en ``config/perfiles``.
    """
    from .estructura import EstructuraError, estructura_de_perfil

    datos = datos_perfil(ruta, carpeta=carpeta)
    valor = datos.get('estructura')
    if valor is None:
        return None
    activo = ruta_perfil_activo() if ruta is None else Path(ruta)
    base = carpeta_perfiles() if carpeta is None else Path(carpeta)
    if isinstance(valor, str) and not (activo.parent / valor).is_file():
        activo = base / 'x.json'
    try:
        return estructura_de_perfil(datos, activo.parent)
    except EstructuraError as exc:
        raise PerfilError(str(exc)) from exc

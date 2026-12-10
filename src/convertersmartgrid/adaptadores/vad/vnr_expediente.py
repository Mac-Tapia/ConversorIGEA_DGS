"""El estudio VNR con el expediente VNR-GIS completo (spec 108, RF-71 a RF-74, RF-76 y RF-77).

Orden del usuario del 2026-12-06: «el estudio de VNR se debe hacer con las redes de VNR-GIS … con el expediente
completo». Cada elemento sale de su tabla del expediente (``connectors/expediente_vnr``), con su código VNR, su cantidad
y su unidad, y su traza a la tabla y a la fila del ``.bak``: la red MT y BT con sus neutros y su alumbrado, las SED, las
estructuras, los equipos, el alumbrado público y los suministros. Nada se toma del modelo que se arma para DIgSILENT.

El contrato que consume el VAD (tarjeta «vad», 2026-12-06) es :func:`inventario` → :class:`InventarioExpediente`, con
:meth:`InventarioExpediente.por_sistema`, y :func:`vnr_del_expediente` → ``EstudioVnr`` (el VNR con el SICODI).

Los códigos se reconocen con la base de parámetros del propio expediente (``admCodigosNorma``, con su subcomponente),
además del Anexo 2: así un código que el Anexo 2 describe sin material y sección que adaptar (el neutro subterráneo
N203506 del espacio de prueba) se valoriza con su código y se conserva; un código que no está en ninguno de los dos es
un hueco con su tabla y sus filas. La franja costera del ambiente corrosivo (art. 22.1) es un dato de la empresa: se lee
del perfil (``vnr.franja_costera``), nunca se supone.
"""
from __future__ import annotations

import hashlib
import json
import math
import unicodedata
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path

from ...aplicacion.vad.vnr_guia import (EQUIPO_POR_PREFIJO, SIN_CODIGO, AltasBajas, ItemMetrado, ResultadoVnr,
                                        SedZonificable, VnrGuiaError, Zonificacion, adaptar_equipo, altas_y_bajas,
                                        cargar_guia_tablas, codigo_de_equipo, es_corrosivo, formato_resumen,
                                        sector_de_la_guia, sector_en_tabla, sin_costo_propio, sumar_resultados,
                                        zonificar)
from ...dominio.registro_normativo import RegistroNormativo
from ..entrada.vnr.reglas_tramo import ESTADOS_VNR
from .vnr_estudio import POSTES, EstudioVnr, estudio_vnr

#: Dónde deja la carga el inventario del expediente para los módulos (estudio VNR, VAD).
EXPEDIENTE_VNR = Path('derivados') / 'vnr' / 'expediente.json'
ESQUEMA = 'expediente_vnr_v1'

#: Componentes de VNR-GIS (``cfgComponente``, iguales para toda concesionaria) en los que se busca el código de cada
#: elemento, y la palabra de la descripción del subcomponente que lo distingue dentro de su componente.
COMPONENTES: dict[str, tuple[set[str], tuple[str, ...], tuple[str, ...]]] = {
    #  elemento: (componentes, debe decir alguna de, no debe decir ninguna de)
    'tramo_mt': ({'101', '102'}, (), ('NEUTRO',)),
    'neutro_mt': ({'101', '102'}, ('NEUTRO',), ()),
    'estructura_mt': ({'104'}, (), ()),
    'equipo_mt': ({'103', '105'}, (), ()),
    'sed': ({'201', '202'}, (), ()),
    'tramo_bt': ({'301', '302'}, ('SERVICIO PARTICULAR',), ('NEUTRO', 'ESTRUCTURA', 'ALUMBRADO')),
    'neutro_bt': ({'301', '302'}, ('NEUTRO',), ()),
    'alumbrado_bt': ({'301', '302'}, ('ALUMBRADO',), ('EQUIPOS', 'ESTRUCTURAS')),
    'estructura_bt': ({'301', '302'}, ('ESTRUCTURAS',), ()),
    'luminaria': ({'301', '302'}, ('EQUIPOS DE ALUMBRADO',), ()),
    'control_ap': ({'301', '302'}, ('CONTROL',), ()),
    'suministro': ({'501'}, (), ('NO CONVENCIONAL',)),
    # 108:RF-96: el suministro no convencional (Anexo 3, 4 A2) y las subestaciones elevadoras o de seccionamiento
    # (2 B1 y 2 B2), que antes entraban como suministro convencional y como SED de distribución.
    'suministro_nc': ({'501', '502'}, ('NO CONVENCIONAL',), ()),
    'subestacion': ({'201', '202', '203'}, ('ELEVADORA', 'REDUCTORA', 'SECCIONAMIENTO'), ()),
}
SUBTERRANEOS = {'102', '302'}


@dataclass(frozen=True)
class ElementoVnr:
    """Un elemento del expediente: su sistema eléctrico, qué es, su código VNR, su tensión (letra de la Tabla 9 del
    Anexo 3), su cantidad y unidad, y su traza (tabla y fila del ``.bak``)."""

    sistema: str
    elemento: str
    codigo: str
    tension: str
    cantidad: float
    unidad: str
    tabla: str
    fila: str
    estado: str = ''
    salida_mt: str = ''
    sed: str = ''
    subterraneo: bool | None = None
    subcomponente: str = ''
    x: float | None = None
    y: float | None = None
    geometria: tuple = ()
    datos: dict = field(default_factory=dict, hash=False, compare=False)


@dataclass
class InventarioExpediente:
    huella: str
    via: str
    elementos: tuple[ElementoVnr, ...]
    huecos: list[str] = field(default_factory=list)
    tablas: dict[str, str] = field(default_factory=dict)
    no_leidas: dict[str, list[str]] = field(default_factory=dict)
    tablas_red: dict[str, int] = field(default_factory=dict)
    tablas_param: dict[str, int] = field(default_factory=dict)
    #: código VNR → filas de ``admCodigosNorma`` ({subcomponente, secundario, descripcion}).
    codigos: dict[str, list[dict]] = field(default_factory=dict)
    subcomponentes: dict[str, dict] = field(default_factory=dict)
    sistemas: dict[str, dict] = field(default_factory=dict)
    #: subcomponente → cantidad del metrado que consolidó el propio VNR-GIS (``vnrMetradoPreIE``), para cotejar.
    metrado_vnrgis: dict[str, float] = field(default_factory=dict)
    #: estado VNR → filas que no se valorizan (proyectadas o retiradas).
    excluidos: dict[str, int] = field(default_factory=dict)
    huella_bak: str = ''
    #: 108:RF-86: las SED de terceros ({codigo, sistema, x, y, md_kw}): no se valorizan (RF-79), pero su demanda está en
    #: la cuadrícula (art. 22.4) y el mapa de MT las considera (art. 22.8 num. 1).
    seds_terceros: list[dict] = field(default_factory=list)
    #: 108:RF-111: el año de la fijación del VNR (``empEmpresa.AnhoFijacion``) y, por SED, la máxima demanda de su
    #: diagrama de carga del año previo ({md_kw, dias, anio}); solo las SED con algún día completo de 96 lecturas.
    anio_fijacion: int | None = None
    md_diagrama: dict[str, dict] = field(default_factory=dict)
    #: 108:RF-120: las zonas históricas y monumentales ({codigo, nombre, poligono}) y las vías con su ancho declarado
    #: mayor que cero ({codigo, ancho_m, eje}); ``vias_sin_ancho``, cuántos tramos de vía no lo declaran.
    zonas_monumentales: list[dict] = field(default_factory=list)
    vias: list[dict] = field(default_factory=list)
    vias_sin_ancho: int = 0
    #: 108:RF-121: los suministros no convencionales ({codigo, sistema, codigo_vnr, region}) de la Tabla N° 52.
    suministros_nc: list[dict] = field(default_factory=list)
    #: 108:RF-96: lo que el expediente trae fuera de la red que se valoriza: la organización (empresa, centros de
    #: transformación, centrales, unidades de gestión y orgánicas, recursos humanos), las INE existentes (predios y
    #: equipos), la información catastral, las conexiones, la generación distribuida, los tramos en zona histórica o en
    #: calle angosta (arts. 43 y 44) y la validación del expediente (108:RF-97 a RF-99).
    anexos: dict = field(default_factory=dict)

    def por_sistema(self) -> dict[str, dict[str, list[dict]]]:
        """108:RF-76: sistema → elemento → [{codigo, tension, unidad, cantidad, filas, tabla}] (cantidad sumada; filas,
        cuántas filas del ``.bak`` la forman)."""
        suma: dict[tuple, list] = {}
        for e in self.elementos:
            k = (e.sistema, e.elemento, e.codigo, e.tension, e.unidad, e.tabla)
            v = suma.setdefault(k, [0.0, 0])
            v[0] += e.cantidad
            v[1] += 1
        salida: dict[str, dict[str, list[dict]]] = {}
        for (s, el, c, t, u, tabla), (cant, n) in sorted(suma.items()):
            salida.setdefault(s, {}).setdefault(el, []).append(
                {'codigo': c, 'tension': t, 'unidad': u, 'cantidad': round(cant, 6), 'filas': n, 'tabla': tabla})
        return salida

    def sectores(self) -> list[str]:
        return sorted({str(d.get('sector') or '') for d in self.sistemas.values() if d.get('sector')})


def _s(fila: Mapping, campo: str) -> str:
    v = fila.get(campo)
    return '' if v is None else str(v).strip()


def _f(fila: Mapping, campo: str) -> float | None:
    v = fila.get(campo)
    try:
        return None if v is None or v == '' else float(v)
    except (TypeError, ValueError):
        return None


def _valorizable(estado: str) -> bool:
    """Arts. 9.5 y 18: se valoriza lo construido (E, M, N); lo proyectado o retirado no. Sin estado, cuenta."""
    return not estado or ESTADOS_VNR.get(estado.upper()) == 'in_service'


#: 108:RF-79: la ``Propiedad`` de lo que no es de la distribuidora. Expediente real de la empresa de prueba (2026-12-07):
#: sin los tramos «T» el conversor y ``vnrMetradoPreIE`` dan lo mismo en 1101 (2 703,1 km), 1201, 1301 a 1304, 1401,
#: 2101 a 2501 y la red BT; con ellos, 1101 salía un 45,6 % por encima.
PROPIEDAD_DE_TERCEROS = 'T'


def _de_terceros(fila: Mapping) -> bool:
    return _s(fila, 'Propiedad').upper() == PROPIEDAD_DE_TERCEROS


def _largo(puntos) -> float:
    return sum(math.dist(a, b) for a, b in zip(puntos, puntos[1:]))


def _fechas(fila: Mapping) -> dict:
    """108:RF-96: la fecha de puesta en servicio y la de retiro (art. 9.5) de la fila, si su tabla las trae."""
    return {clave: _s(fila, campo) for clave, campo in (('fecha_ps', 'FecPuestaServicio'), ('fecha_retiro', 'FecRetiro'))
            if campo in fila}


def _codigos_de(anexo2: Mapping, grupo: str, subcomponente: str) -> set[str]:
    return {c['codigo'] for c in anexo2.get('codigos', ())
            if c['grupo'].split()[0] == grupo and c['subcomponente'].split()[0] == subcomponente}


def inventario(exp, anexo2: Mapping | None = None, *, guia: Mapping | None = None,
               registro: RegistroNormativo | None = None, validar: bool = True) -> InventarioExpediente:
    """108:RF-71, RF-76: el inventario completo del expediente (``ExpedienteVnr``), por elemento y con su traza.

    108:RF-96: con las fechas de cada elemento, el suministro no convencional (Anexo 3, 4 A2) aparte del convencional,
    las subestaciones elevadoras o de seccionamiento (2 B1 y 2 B2 del Anexo 2) aparte de las SED, la acometida y el
    punto de conexión de cada suministro, y en ``anexos`` la organización, las INE, el catastro y la validación."""
    from ...aplicacion.vad.vnr_guia import cargar_anexo2, cargar_guia_tablas

    anexo2 = anexo2 if anexo2 is not None else cargar_anexo2()
    guia = guia if guia is not None else cargar_guia_tablas()
    f, t = exp.filas, exp.tablas
    huecos: list[str] = []
    elevadoras, seccionamiento = _codigos_de(anexo2, '2', 'B1'), _codigos_de(anexo2, '2', 'B2')
    sis_de_salida = {_s(r, 'CodSalidaMT'): _s(r, 'CodSisElectrico') for r in f.get('salida_mt', [])}
    seds = {_s(r, 'CodSed'): r for r in f.get('sed', [])}
    sed_de_sbt = {_s(r, 'CodSalidaBT'): _s(r, 'CodSed') for r in f.get('salida_bt', [])}
    ten_de_sbt = {_s(r, 'CodSalidaBT'): _s(r, 'CodTenNomi3') for r in f.get('salida_bt', [])}
    tmt = {_s(r, 'CodTramoMT'): r for r in f.get('tramo_mt', [])}
    tbt = {_s(r, 'CodTramoBT'): r for r in f.get('tramo_bt', [])}
    vertices: dict[str, dict[str, list]] = {'vertice_mt': defaultdict(list), 'vertice_bt': defaultdict(list)}
    for concepto, clave in (('vertice_mt', 'CodTramoMT'), ('vertice_bt', 'CodTramoBT')):
        for v in f.get(concepto, []):
            x, y = _f(v, 'UTMEste'), _f(v, 'UTMNorte')
            if x is not None and y is not None:
                vertices[concepto][_s(v, clave)].append((_f(v, 'SecVertice') or 0.0, x, y))
    geo = {c: {k: tuple((x, y) for _, x, y in sorted(p)) for k, p in d.items()} for c, d in vertices.items()}

    def salida_de_sed(sed: str) -> str:
        return _s(seds.get(sed, {}), 'CodSalidaMT')

    def salida_de_sbt(sbt: str) -> str:
        return salida_de_sed(sed_de_sbt.get(sbt, ''))

    elementos: list[ElementoVnr] = []
    excluidos: Counter = Counter()
    sin_sistema: Counter = Counter()
    sin_largo: Counter = Counter()

    def agregar(elemento, codigo, tension, cantidad, unidad, concepto, fila, estado, salida='', sed='', sub=None,
                x=None, y=None, geometria=(), datos=None, terceros=False, fuente=None, sistema=None):
        if not _valorizable(estado):
            excluidos[estado.upper()] += 1
            return
        if terceros:                                                              # 108:RF-79
            excluidos[f'propiedad {PROPIEDAD_DE_TERCEROS}'] += 1
            return
        if fuente is not None:                                                    # 108:RF-96: art. 9.5
            datos = {**(datos or {}), **_fechas(fuente)}
        sistema = sistema if sistema is not None else sis_de_salida.get(salida, '')
        if not sistema:
            sin_sistema[t.get(concepto, concepto)] += 1
        elementos.append(ElementoVnr(sistema, elemento, codigo, tension, float(cantidad), unidad,
                                     t.get(concepto, concepto), fila, estado, salida, sed, sub, '', x, y,
                                     geometria, datos or {}))

    for cod, r in tmt.items():
        g = geo['vertice_mt'].get(cod, ())
        largo = _f(r, 'Longitud')
        largo = largo if largo is not None else (_largo(g) if len(g) >= 2 else None)
        if largo is None:
            sin_largo[t.get('tramo_mt', 'tramo_mt')] += 1
            continue
        sub = _s(r, 'CodTipoRed').upper() == 'S'
        salida, estado, ten = _s(r, 'CodSalidaMT'), _s(r, 'EstadoVnr'), _s(r, 'CodTenNomi')
        agregar('tramo_mt', _s(r, 'CodNorma'), ten, largo / 1000.0, 'km', 'tramo_mt', cod, estado, salida, '', sub,
                geometria=g, datos={'padre': _s(r, 'CodTramoMTPadre')} if _s(r, 'CodTramoMTPadre') else None,
                terceros=_de_terceros(r), fuente=r)
        if _s(r, 'CodNormaNeutro'):
            agregar('neutro_mt', _s(r, 'CodNormaNeutro'), ten, largo / 1000.0, 'km', 'tramo_mt', cod, estado, salida,
                    '', sub, terceros=_de_terceros(r))
    for cod, r in tbt.items():
        g = geo['vertice_bt'].get(cod, ())
        largo = _f(r, 'Longitud')
        largo = largo if largo is not None else (_largo(g) if len(g) >= 2 else None)
        if largo is None:
            sin_largo[t.get('tramo_bt', 'tramo_bt')] += 1
            continue
        sbt = _s(r, 'CodSalidaBT')
        sub = _s(r, 'CodTipoRed').upper() == 'S'
        sed, estado, ten = sed_de_sbt.get(sbt, ''), _s(r, 'EstadoVnr'), ten_de_sbt.get(sbt, '')
        salida = salida_de_sed(sed)
        agregar('tramo_bt', _s(r, 'CodNormaFase'), ten, largo / 1000.0, 'km', 'tramo_bt', cod, estado, salida, sed,
                sub, geometria=g, terceros=_de_terceros(r), fuente=r)
        for campo, elemento in (('CodNormaNeutro', 'neutro_bt'), ('CodNormaAP', 'alumbrado_bt')):
            if _s(r, campo):
                agregar(elemento, _s(r, campo), ten, largo / 1000.0, 'km', 'tramo_bt', cod, estado, salida, sed, sub,
                        terceros=_de_terceros(r))
    seds_terceros: list[dict] = []
    for cod, r in seds.items():
        x, y = _f(r, 'UTMEste'), _f(r, 'UTMNorte')
        if _de_terceros(r) and _valorizable(_s(r, 'EstadoVnr')) and x is not None and y is not None:  # 108:RF-86
            seds_terceros.append({'codigo': cod, 'sistema': sis_de_salida.get(_s(r, 'CodSalidaMT'), ''), 'x': x,
                                  'y': y, 'md_kw': _f(r, 'MaxDemTotal') or 0.0,
                                  'uso': _s(r, 'CodTipoUsoSED').upper(),              # 108:RF-112
                                  # 072:RF-182: la Tabla N° 3 del PIDE cuenta las SED de terceros con sus kVA y su
                                  # tipo de instalación, que dice su código VNR.
                                  'kva': _f(r, 'PotInstalada'), 'codigo_vnr': _s(r, 'CodNorma')})
        # 108:RF-96, RF-107: una subestación elevadora/reductora o de seccionamiento (Anexo 2, 2 B1 y 2 B2) no es una
        # SED de distribución: no se adapta como SED MT/BT y va a su fila del Formato N° 1.
        codigo_sed = _s(r, 'CodNorma')
        fila_b = 'B1' if codigo_sed in elevadoras else 'B2' if codigo_sed in seccionamiento else ''
        agregar('subestacion' if fila_b else 'sed', codigo_sed, _s(r, 'CodTenNomi1'), 1, 'unidad', 'sed', cod,
                _s(r, 'EstadoVnr'), _s(r, 'CodSalidaMT'), cod, None, _f(r, 'UTMEste'), _f(r, 'UTMNorte'),
                datos={'tension_bt': _s(r, 'CodTenNomi2'), 'kva': _f(r, 'PotInstalada'),
                       'md_kw': _f(r, 'MaxDemTotal'), 'md_sp': _f(r, 'MaxDemSP'), 'md_ap': _f(r, 'MaxDemAP'),
                       'uso': _s(r, 'CodTipoUsoSED').upper(), 'ug': _s(r, 'CodUnidadGestion'),
                       **({'fila_a1': f'2 {fila_b}'} if fila_b else {})},
                terceros=_de_terceros(r), fuente=r)
    for r in f.get('estructura', []):
        mt, bt = _s(r, 'CodTramoMT'), _s(r, 'CodTramoBT')
        if mt:
            tramo = tmt.get(mt, {})
            salida, sed, ten, nivel = _s(tramo, 'CodSalidaMT'), '', _s(tramo, 'CodTenNomi'), 'MT'
        else:
            tramo = tbt.get(bt, {})
            sbt = _s(tramo, 'CodSalidaBT')
            sed = sed_de_sbt.get(sbt, '')
            salida, ten, nivel = salida_de_sed(sed), ten_de_sbt.get(sbt, ''), 'BT'
        # 108:RF-118: la estructura de un tramo BT subterráneo es un poste exclusivo de la red subterránea de AP.
        # 108:RF-150: la de un tramo BT aéreo sin servicio particular (solo alumbrado) es de la red aérea de AP.
        agregar('estructura', _s(r, 'CodNorma'), ten, 1, 'unidad', 'estructura', _s(r, 'CodEstructura'),
                _s(r, 'EstadoVnr'), salida, sed, None, _f(r, 'UTMEste'), _f(r, 'UTMNorte'),
                datos={'nivel': nivel, 'material': _s(r, 'CodMaterial'),
                       'tramo_subterraneo': _s(tramo, 'CodTipoRed').upper() == 'S', 'tramo_mt': mt, 'tramo_bt': bt,
                       **({'solo_ap': True} if nivel == 'BT' and not _s(tramo, 'CodNormaFase')
                          and _s(tramo, 'CodNormaAP') else {})},
                terceros=_de_terceros(r), fuente=r)
    for r in f.get('equipo_mt', []):
        tramo_cod, sed = _s(r, 'CodTramoMT'), _s(r, 'CodSed')
        tramo = tmt.get(tramo_cod)
        if tramo is not None:
            salida, ten, sub = _s(tramo, 'CodSalidaMT'), _s(tramo, 'CodTenNomi'), _s(tramo, 'CodTipoRed').upper() == 'S'
        else:
            salida, ten, sub = salida_de_sed(sed), _s(seds.get(sed, {}), 'CodTenNomi1'), False
        agregar('equipo_mt', _s(r, 'CodNorma'), ten, 1, 'unidad', 'equipo_mt', _s(r, 'CodEqp'), _s(r, 'EstadoVnr'),
                salida, sed, sub, _f(r, 'UTMEste'), _f(r, 'UTMNorte'),
                datos={'prefijo': _s(r, 'CodTipoEquipoProteccion').upper(), 'tramo': tramo_cod,
                       'operacion': _s(r, 'CodEstadoOperacion').upper(), 'mando': _s(r, 'CodTipoMando').upper(),
                       'instalacion': _s(r, 'CodInstalacion').upper()},
                terceros=_de_terceros(r), fuente=r)
    for r in f.get('luminaria', []):
        tramo = tbt.get(_s(r, 'CodTramoBT'), {})
        sbt = _s(tramo, 'CodSalidaBT')
        agregar('luminaria', _s(r, 'CodNorma'), ten_de_sbt.get(sbt, ''), 1, 'unidad', 'luminaria',
                _s(r, 'CodLuminaria'), _s(r, 'EstadoVnr'), salida_de_sbt(sbt), sed_de_sbt.get(sbt, ''),
                _s(tramo, 'CodTipoRed').upper() == 'S' if tramo else None, _f(r, 'UTMEste'), _f(r, 'UTMNorte'),
                datos={'pastoral': _s(r, 'CodPastoral').upper(), 'tramo_via': _s(r, 'CodTramoVia'),
                       'tramo_bt': _s(r, 'CodTramoBT')},
                terceros=_de_terceros(r), fuente=r)
    for r in f.get('control_ap', []):
        sbt = _s(r, 'CodSalidaBT')
        red_ap = _s(r, 'CodTipoRed').upper()                                      # 108:RF-150
        agregar('control_ap', _s(r, 'CodNorma'), ten_de_sbt.get(sbt, ''), 1, 'unidad', 'control_ap',
                _s(r, 'CodEqpControlAP'), _s(r, 'EstadoVnr'), salida_de_sbt(sbt), sed_de_sbt.get(sbt, ''),
                red_ap == 'S' if red_ap in ('A', 'S') else None,
                _f(r, 'UTMEste'), _f(r, 'UTMNorte'), datos={'salida_bt': sbt}, terceros=_de_terceros(r), fuente=r)
    # 108:RF-79: el suministro no se filtra por su Propiedad: en el expediente real las 276 235 filas son «T» y
    # vnrMetradoPreIE no trae su subcomponente con que cotejarlo.
    # 108:RF-96: la acometida y el punto de conexión no tienen subcomponente propio en el Anexo 3 (Tabla N° 4: solo
    # el suministro convencional, por tipo de instalación, y el no convencional, por región): su costo va en la
    # conexión. Se leen para la conectividad (Anexo 1, 2.14 y 2.15) y para decir si la conexión es aérea o subterránea.
    acometida_de_pc = {_s(r, 'CodPtoConexion'): _s(r, 'CodAcometida') for r in f.get('punto_conexion', [])}
    instalacion = {_s(r, 'CodAcometida'): _s(r, 'CodTipoInstalacion').upper() for r in f.get('acometida', [])}
    for r in f.get('suministro', []):
        sed = _s(r, 'CodSed')
        aco = acometida_de_pc.get(_s(r, 'CodPtoConexion'), '')
        datos_sum = {'punto_conexion': _s(r, 'CodPtoConexion'), 'acometida': aco, 'instalacion': instalacion.get(aco, '')}
        agregar('suministro', _s(r, 'CodNorma'), _s(seds.get(sed, {}), 'CodTenNomi2'), 1, 'unidad', 'suministro',
                _s(r, 'CodSuministro'), _s(r, 'EstadoVnr'), salida_de_sed(sed), sed,
                datos={**{k: v for k, v in datos_sum.items() if v},
                       'conexion_multiple': _s(r, 'ConexionMultiple').upper(),
                       'comunicacion': _s(r, 'CodTipoComunicacion')}, fuente=r)
    # 108:RF-121: los suministros no convencionales de la Tabla N° 52; 108:RF-96: además se valorizan como conexión
    # (Anexo 3, 4 A2, por región: Tabla N° 29), de la misma lectura.
    suministros_nc = [{'codigo': _s(r, 'CodSumNoConvencional'), 'sistema': _s(r, 'CodSisElectrico'),
                       'codigo_vnr': _s(r, 'CodNorma'), 'region': _s(r, 'CodRegion').upper()}
                      for r in f.get('suministro_nc', []) if _valorizable(_s(r, 'EstadoVnr')) and not _de_terceros(r)]
    for r in f.get('suministro_nc', []):
        agregar('suministro_nc', _s(r, 'CodNorma'), '', 1, 'unidad', 'suministro_nc', _s(r, 'CodSumNoConvencional'),
                _s(r, 'EstadoVnr'), x=_f(r, 'UTMEste'), y=_f(r, 'UTMNorte'), datos={'region': _s(r, 'CodRegion')},
                terceros=_de_terceros(r), fuente=r, sistema=_s(r, 'CodSisElectrico'))
    # 108:RF-96: la generación distribuida se lee pero no entra en el VNR: el Anexo 3 no le da subcomponente.
    gd = [r for r in f.get('generacion_distribuida', []) if _valorizable(_s(r, 'EstadoVnr'))]
    if gd:
        excluidos['generación distribuida: sin subcomponente en el Anexo 3'] += len(gd)
    anio_fijacion, md_diagrama = _md_de_los_diagramas(f)
    monumentales, vias, sin_ancho = _especiales_del_expediente(f)

    codigos: dict[str, list[dict]] = defaultdict(list)
    for r in f.get('codigo_norma', []):
        codigos[_s(r, 'CodNorma')].append({'subcomponente': _s(r, 'CodSubComponente'),
                                           'secundario': _s(r, 'CodSecundario'), 'descripcion': _s(r, 'Descripcion')})
    subcomponentes = {_s(r, 'CodSubComponente'): {'componente': _s(r, 'CodComponente'),
                                                  'descripcion': _s(r, 'Descripcion'), 'unidad': _s(r, 'UndMetrado')}
                      for r in f.get('subcomponente', [])}
    if not codigos:
        huecos.append('sin la base de parámetros del expediente (admCodigosNorma): los códigos se reconocen solo con '
                      'el Anexo 2; cargue el .bak de parámetros junto al de la red')
    for tabla, n in sorted(sin_sistema.items()):
        huecos.append(f'{n} filas de {tabla} sin sistema eléctrico: no cuelgan de una salida MT del expediente')
    for tabla, n in sorted(sin_largo.items()):
        huecos.append(f'{n} filas de {tabla} sin longitud ni vértices: no se metran')
    metrado: dict[str, float] = defaultdict(float)
    for r in f.get('metrado_vnrgis', []):
        if _valorizable(_s(r, 'EstadoVnr')):
            metrado[_s(r, 'CodSubComponente')] += _f(r, 'Cantidad') or 0.0
    sistemas = {_s(r, 'CodSisElectrico'): {'nombre': _s(r, 'Nombre'), 'sector': _s(r, 'CodSectorTipico')}
                for r in f.get('sistema', [])}
    for r in f.get('sistema', []):
        if _f(r, 'MaxDemTotal') is not None and _s(r, 'CodSisElectrico') in sistemas:
            sistemas[_s(r, 'CodSisElectrico')]['md_kw'] = _f(r, 'MaxDemTotal')
    inv = InventarioExpediente('', getattr(exp, 'via', ''), tuple(elementos), huecos, dict(t), exp.no_leidas(),
                               dict(exp.tablas_red), dict(exp.tablas_param), dict(codigos), subcomponentes, sistemas,
                               dict(metrado), dict(excluidos), getattr(exp, 'huella_bak', ''),
                               seds_terceros=seds_terceros, anio_fijacion=anio_fijacion, md_diagrama=md_diagrama,
                               zonas_monumentales=monumentales, vias=vias, vias_sin_ancho=sin_ancho,
                               suministros_nc=suministros_nc)
    inv.elementos = tuple(_con_subcomponente(e, inv) for e in inv.elementos)
    inv.anexos = anexos_del_expediente(exp, guia, registro, monumentales=monumentales)
    if validar:  # 108:RF-97 a RF-99: la validación del expediente antes de calcular (art. 11.2)
        from .vnr_validacion import validar_expediente
        inv.anexos['validacion'] = validar_expediente(exp, guia, registro)
    # 108:RF-100: las altas y bajas del año de corte (art. 19.1: el anterior al de la fijación que declara la empresa)
    from .vnr_altas_bajas import altas_bajas_del_expediente
    if anio_fijacion:  # el mismo año de la fijación que lee 108:RF-111
        inv.anexos['altas_bajas'] = altas_bajas_del_expediente(
            f, int(anio_fijacion) - 1, tolerancia_m=float(guia['anexo1_puntos']['tolerancia_m']['valor']),
            registro=registro)
    else:
        inv.anexos['altas_bajas'] = {'huecos': ['la tabla de la empresa no declara su año de fijación (AnhoFijacion): '
                                                'no se sabe de qué año son las altas y bajas']}
    inv.huella = huella_de(inv)
    return inv


def _md_de_los_diagramas(f: Mapping[str, list[dict]]) -> tuple[int | None, dict[str, dict]]:
    """108:RF-111: (año de la fijación, {SED: {md_kw, dias, anio}}) con el diagrama de carga de cada SED
    (``DiagramaCargaSed``) en el año previo a la fijación (art. 22.4): la máxima de sus días completos (art. 25.2)."""
    anios = [int(v) for r in f.get('empresa', []) if (v := _f(r, 'AnhoFijacion'))]
    anio_fijacion = max(anios) if anios else None
    if anio_fijacion is None or not f.get('diagrama_sed'):
        return anio_fijacion, {}
    from ...aplicacion.vad.vnr_adaptacion import md_de_diagrama
    lecturas: dict[str, list] = defaultdict(list)
    for r in f['diagrama_sed']:
        lecturas[_s(r, 'CodSed')].append((r.get('FechaLectura'), r.get('HoraLectura'), _f(r, 'MaxDemRegistrada')))
    salida = {}
    for sed, filas in lecturas.items():
        md = md_de_diagrama(filas, anio_fijacion - 1)
        if md is not None:
            salida[sed] = {'md_kw': md[0], 'dias': md[1], 'anio': anio_fijacion - 1}
    return anio_fijacion, salida


def _poligonos(filas: Iterable[Mapping], clave: str) -> dict[str, list[list[float]]]:
    puntos: dict[str, list] = defaultdict(list)
    for v in filas:
        x, y = _f(v, 'UTMEste'), _f(v, 'UTMNorte')
        if x is not None and y is not None:
            puntos[_s(v, clave)].append((_f(v, 'SecVertice') or 0.0, x, y))
    return {k: [[x, y] for _, x, y in sorted(p)] for k, p in puntos.items()}


def _especiales_del_expediente(f: Mapping[str, list[dict]]) -> tuple[list[dict], list[dict], int]:
    """108:RF-120: las zonas monumentales con su polígono (art. 43) y las vías con su ancho declarado y su eje (art.
    44); las vías sin ancho (0 o vacío) solo se cuentan: no se supone su ancho."""
    poligonos = _poligonos(f.get('vertice_monumental', []), 'CodMonumental')
    monumentales = [{'codigo': _s(r, 'CodMonumental'), 'nombre': _s(r, 'Nombre'),
                     'poligono': poligonos[_s(r, 'CodMonumental')]}
                    for r in f.get('zona_monumental', []) if len(poligonos.get(_s(r, 'CodMonumental'), ())) >= 3]
    ejes = _poligonos(f.get('vertice_via', []), 'CodTramoVia')
    vias, sin_ancho = [], 0
    for r in f.get('tramo_via', []):
        ancho = _f(r, 'AnchoVia') or 0.0
        if ancho <= 0:
            sin_ancho += 1
            continue
        if len(ejes.get(_s(r, 'CodTramoVia'), ())) >= 2:
            vias.append({'codigo': _s(r, 'CodTramoVia'), 'ancho_m': ancho, 'eje': ejes[_s(r, 'CodTramoVia')]})
    return monumentales, vias, sin_ancho


def anexos_del_expediente(exp, guia: Mapping, registro: RegistroNormativo | None = None, *,
                          monumentales: Iterable[Mapping] = ()) -> dict:
    """108:RF-96: la organización (art. 5.4), las INE existentes (Anexo 4, num. 2), el catastro (Anexo 4, num. 3), las
    conexiones y la generación distribuida del expediente. Las zonas monumentales son las que el inventario ya leyó
    (``monumentales``, 108:RF-120): los tramos y SED en zona histórica o calle angosta los dice la adaptación (arts. 43 y
    44) con esas mismas zonas y vías. Lo que el expediente no trae queda vacío: nunca se inventa."""
    f = exp.filas
    empresa = next(iter(f.get('empresa', [])), None)
    org = {
        'empresa': None if empresa is None else {
            'codigo': _s(empresa, 'CodEmpresa'), 'nombre': _s(empresa, 'Nombre'), 'md_kw': _f(empresa, 'MaxDemTotal'),
            'md_ap_kw': _f(empresa, 'MaxDemAP'), 'datum': _s(empresa, 'Datum'), 'zona_utm': _s(empresa, 'ZonaUTM'),
            'anio_fijacion': _s(empresa, 'AnhoFijacion')},
        'centros_transformacion': {_s(r, 'CodSet'): {'nombre': _s(r, 'Nombre'), 'kva': _f(r, 'PotInstalada'),
                                                     'md_kw': _f(r, 'MaxDemTotal'), 'x': _f(r, 'UTMEste'),
                                                     'y': _f(r, 'UTMNorte'), 'estado': _s(r, 'EstadoVnr')}
                                   for r in f.get('centro_transformacion', [])},
        'centrales_generacion': {_s(r, 'CodCG'): {'nombre': _s(r, 'Nombre'), 'tipo': _s(r, 'CodTipoGeneracion'),
                                                  'kva': _f(r, 'PotInstalada'), 'x': _f(r, 'UTMEste'),
                                                  'y': _f(r, 'UTMNorte'), 'estado': _s(r, 'EstadoVnr')}
                                 for r in f.get('central_generacion', [])},
        'unidades_gestion': {_s(r, 'CodUnidadGestion'): {'nombre': _s(r, 'Nombre'),
                                                         'tipo': _s(r, 'CodTipoUnidadGestion').upper(),
                                                         'padre': _s(r, 'CodUnidadGestionPadre')}
                             for r in f.get('unidad_gestion', [])},
        'unidades_organicas': {_s(r, 'CodUnidadOrganica'): {'nombre': _s(r, 'Nombre'),
                                                            'tipo': _s(r, 'CodTipoUnidadOrganica').upper(),
                                                            'ug': _s(r, 'CodUnidadGestion'),
                                                            'padre': _s(r, 'CodUnidadOrganicaPadre')}
                               for r in f.get('unidad_organica', [])},
        'recursos_humanos': [{'cargo': _s(r, 'CodTipoCargo').upper(), 'cantidad': _f(r, 'CantidadEmpleados') or 0.0,
                              'unidad_organica': _s(r, 'CodUnidadOrganica')} for r in f.get('recurso_humano', [])],
    }
    geo_predio = _poligonos(f.get('vertice_predio', []), 'CodPredio')
    ine = {
        'predios': [{'codigo': _s(r, 'CodPredio'), 'ug': _s(r, 'CodUnidadGestion'), 'co': _s(r, 'ClasificadorCO'),
                     'sco': _s(r, 'ClasificadorSCO'), 'uso': _s(r, 'CodUsoINE'), 'superficie': _f(r, 'Superficie'),
                     'costo_unitario': _f(r, 'CostoUnitario'), 'estado': _s(r, 'EstadoVnr'),
                     'propiedad': _s(r, 'Propiedad'), 'geometria': geo_predio.get(_s(r, 'CodPredio'), [])} for r in f.get('predio', [])],
        'equipos': [{'codigo': _s(r, 'CodEquipo'), 'ug': _s(r, 'CodUnidadGestion'), 'co': _s(r, 'ClasificadorCO'),
                     'sco': _s(r, 'ClasificadorSCO'), 'tipo': _s(r, 'CodTipoEquipamientoINE'),
                     'descripcion': _s(r, 'Descripcion'), 'cantidad': _f(r, 'Cantidad'),
                     'costo_unitario': _f(r, 'CostoUnitario'), 'estado': _s(r, 'EstadoVnr'),
                     'propiedad': _s(r, 'Propiedad')} for r in f.get('equipo_ine', [])],
    }
    concesion = _poligonos(f.get('vertice_zona_concesion', []), 'CodConcesion')
    catastro = {
        'vias': len({_s(r, 'CodVia') for r in f.get('via', [])}),
        'tramos_via': len({_s(r, 'CodTramoVia') for r in f.get('tramo_via', [])}), 'parques': len({_s(r, 'CodParque') for r in f.get('parque', [])}),
        'manzanas': len({_s(r, 'CodManzana') for r in f.get('manzana', [])} | set(
            _s(v, 'CodManzana') for v in f.get('vertice_manzana', []))),
        'zonas_monumentales': {str(z['codigo']): z['poligono'] for z in monumentales},
        'zonas_concesion': concesion,
    }
    instalaciones = Counter(_s(r, 'CodTipoInstalacion').upper() or '?' for r in f.get('acometida', []))
    return {'organizacion': org, 'ine': ine, 'catastro': catastro,
            'conexiones': {'acometidas': sum(instalaciones.values()), 'por_instalacion': dict(instalaciones),
                           'puntos_conexion': len(f.get('punto_conexion', [])),
                           'nodos_enlace': len(f.get('nodo_enlace', []))},
            'generacion_distribuida': [{'codigo': _s(r, 'CodCGD'), 'tipo': _s(r, 'CodTipoGeneracionDistribuida'),
                                        'kw': _f(r, 'PotInstalada'), 'estado': _s(r, 'EstadoVnr'),
                                        'motivo': 'fuera del VNR: el Anexo 3 no le da subcomponente'}
                                       for r in f.get('generacion_distribuida', [])]}


def _clave_componente(e: ElementoVnr) -> str:
    if e.elemento == 'estructura':
        return 'estructura_mt' if e.datos.get('nivel') == 'MT' else 'estructura_bt'
    return e.elemento


def subcomponente_de(inv: InventarioExpediente, e: ElementoVnr) -> str:
    """El subcomponente de VNR-GIS del código de ``e``, por su componente y por la descripción del subcomponente; vacío
    si la base de parámetros no lo trae para ese elemento."""
    comps, si, no = COMPONENTES[_clave_componente(e)]
    cand = []
    for c in inv.codigos.get(e.codigo, []):
        sc = inv.subcomponentes.get(c['subcomponente'], {})
        desc = sc.get('descripcion', '').upper()
        if sc.get('componente') not in comps:
            continue
        if si and not any(p in desc for p in si):
            continue
        if any(p in desc for p in no):
            continue
        cand.append((c['subcomponente'], sc.get('componente'), desc))
    subterraneo = e.subterraneo
    if e.elemento == 'estructura' and e.datos.get('nivel') != 'MT':
        # 108:RF-150: como VNR-GIS, la estructura BT va por la red de su tramo (3106, 3107 o 3206).
        subterraneo = bool(e.datos.get('tramo_subterraneo'))
    if subterraneo is not None and len({x for x, _, _ in cand}) > 1:
        cand = [x for x in cand if (x[1] in SUBTERRANEOS) == subterraneo] or cand
    if e.elemento == 'estructura' and len({x for x, _, _ in cand}) > 1:
        palabra = 'ALUMBRADO' if e.datos.get('solo_ap') else 'SERVICIO PARTICULAR'
        cand = [x for x in cand if palabra in x[2]] or cand
    return min(x for x, _, _ in cand) if cand else ''


def _con_subcomponente(e: ElementoVnr, inv: InventarioExpediente) -> ElementoVnr:
    sub = subcomponente_de(inv, e)
    if not sub:
        return e
    return ElementoVnr(e.sistema, e.elemento, e.codigo, e.tension, e.cantidad, e.unidad, e.tabla, e.fila, e.estado,
                       e.salida_mt, e.sed, e.subterraneo, sub, e.x, e.y, e.geometria, e.datos)


def huella_de(inv: InventarioExpediente) -> str:
    """La huella del inventario: de cada elemento, su traza, su código, su tensión y su cantidad."""
    h = hashlib.sha256()
    for e in sorted(inv.elementos, key=lambda e: (e.tabla, e.fila, e.elemento)):
        h.update(f'{e.tabla}|{e.fila}|{e.elemento}|{e.sistema}|{e.codigo}|{e.tension}|{e.cantidad:.6f}\n'
                 .encode('utf-8'))
    return h.hexdigest()


def cotejo_metrado(inv: InventarioExpediente) -> dict[str, dict]:
    """108:RF-73: lo que suma el conversor por subcomponente frente al metrado que consolidó VNR-GIS
    (``vnrMetradoPreIE``): la prueba de que se lee el expediente entero, sin repetir el cálculo de VNR-GIS."""
    nuestro: dict[str, float] = defaultdict(float)
    for e in inv.elementos:
        if e.subcomponente:
            nuestro[e.subcomponente] += e.cantidad
    salida = {}
    for sub in sorted(set(nuestro) | set(inv.metrado_vnrgis)):
        a, b = nuestro.get(sub, 0.0), inv.metrado_vnrgis.get(sub)
        salida[sub] = {'conversor': round(a, 6), 'vnrgis': None if b is None else round(b, 6),
                       'diferencia_pct': None if not b else round(100.0 * (a - b) / b, 3)}
    return salida


# ------------------------------------------------------------------------------------------- el estudio (RF-74)
def _kv(anexo2: Mapping, letra: str) -> float | None:
    texto = (anexo2.get('tensiones') or {}).get(letra)
    if not texto:
        return None
    valor = float(texto.split('/')[0].replace(',', '.').replace(' kV', '').replace(' V', ''))
    return valor / 1000.0 if texto.endswith(' V') else valor


def modelo_del_expediente(elementos: Iterable[ElementoVnr], anexo2: Mapping, md: Mapping[str, float] | None = None):
    """El modelo que recorre el estudio (``estudio_vnr``): los tramos MT y BT con su código y su geometría, y las SED
    con su punto, sus tensiones y su máxima demanda, todo del expediente. ``md`` es la máxima demanda sustentada de
    cada SED (108:RF-111: la de su diagrama de carga); sin ella, la ``MaxDemTotal`` del expediente."""
    md = md or {}
    from ..entrada.vnr.models import CanonicalModel, Load, LowVoltageSection, Node, Section, Transformer

    m = CanonicalModel()
    for e in elementos:
        if e.elemento == 'tramo_mt':
            m.sections.append(Section(e.fila, '', '', conductor_code=e.codigo + e.tension, nominal_kv=_kv(anexo2, e.tension),
                                      length_m=e.cantidad * 1000.0, geometry=[list(p) for p in e.geometria] or None,
                                      feeder_id=e.salida_mt, overhead=None if e.subterraneo is None else not e.subterraneo,
                                      source_layer=e.tabla, source_id=e.fila))
        elif e.elemento == 'tramo_bt':
            m.sections_bt.append(LowVoltageSection(e.fila, sed_id=e.sed, feeder_id=e.salida_mt,
                                                   conductor_code=e.codigo + e.tension, length_m=e.cantidad * 1000.0,
                                                   geometry=[list(p) for p in e.geometria] or None,
                                                   overhead=None if e.subterraneo is None else not e.subterraneo,
                                                   source_layer=e.tabla, source_id=e.fila))
        elif e.elemento == 'sed':
            nodo = f'SED:{e.fila}'
            m.nodes.append(Node(nodo, e.x, e.y, _kv(anexo2, e.tension), source_layer=e.tabla, source_id=e.fila))
            m.transformers.append(Transformer(e.fila, nodo, _kv(anexo2, e.tension),
                                              _kv(anexo2, e.datos.get('tension_bt') or ''), e.datos.get('kva'),
                                              source_layer=e.tabla, source_id=e.fila))
            kw = md.get(e.fila) or e.datos.get('md_kw')
            if kw:
                m.loads.append(Load(e.fila, nodo, kw=float(kw), feeder_id=e.salida_mt,
                                    connected_kva=e.datos.get('kva'), source_layer=e.tabla, source_id=e.fila))
    return m


def _sin_prefijo(texto: str) -> str:
    return texto.split(' ', 1)[1] if ' ' in texto else texto


def _norm_sub(texto: str) -> str:
    t = unicodedata.normalize('NFKD', texto.upper())
    t = ''.join(ch for ch in t if not unicodedata.combining(ch))
    return ' '.join('DE' if p == 'DEL' else p for p in t.split())


def entrada_anexo2(anexo2: Mapping, inv: InventarioExpediente, codigo: str, subcomponente: str) -> dict | None:
    """La fila del Anexo 2 de un código. 108:RF-150: un código que el Anexo 2 pone en varias filas (PX0801 en 1 D1,
    3 A6.1, 3 A6.2 y 3 B6; FC001 en 3 A5 y 3 B5) va a la de su subcomponente de VNR-GIS: el grupo y el componente salen
    de ``CodComponente`` (301 → 3 A, 302 → 3 B) y, si quedan varias, la descripción. Caso real (estudio por la web,
    2026-12-09): se tomaba la primera, y 131 651 estructuras BT salían en la fila D1 de MT y las A6.1 y A6.2 en cero."""
    entradas = [c for c in anexo2.get('codigos', []) if c['codigo'] == codigo]
    comp = (inv.subcomponentes.get(subcomponente, {}) if subcomponente else {}).get('componente', '')
    if entradas and len(comp) == 3 and comp.isdigit() and int(comp[1:]) > 0:
        grupo, letra = comp[0], chr(ord('A') + int(comp[1:]) - 1)
        propias = [c for c in entradas
                   if c['grupo'].split()[0] == grupo and c['subcomponente'].split()[0].startswith(letra)]
        if len(propias) > 1:
            desc = _norm_sub(inv.subcomponentes[subcomponente].get('descripcion', ''))
            propias = [c for c in propias if _norm_sub(_sin_prefijo(c['subcomponente'])) == desc] or propias
        if propias:
            return propias[0]
    return entradas[0] if entradas else None


def item_anexo2(anexo2: Mapping, inv: InventarioExpediente, codigo: str, subcomponente: str) -> str:
    """El ítem del formato (A5, B5, A6.1…) que fija la fila cuando dos filas del Anexo 2 comparten subfamilia."""
    c = entrada_anexo2(anexo2, inv, codigo, subcomponente) if subcomponente else None
    return c['subcomponente'].split()[0] if c else ''


def _subfamilia(anexo2: Mapping, inv: InventarioExpediente, codigo: str, subcomponente: str) -> str:
    c = entrada_anexo2(anexo2, inv, codigo, subcomponente)
    if c:
        return _sin_prefijo(c['subcomponente'])
    return inv.subcomponentes.get(subcomponente, {}).get('descripcion', '')


def _conocido(anexo2: Mapping, inv: InventarioExpediente, codigo: str) -> bool:
    return codigo in inv.codigos or any(c['codigo'] == codigo for c in anexo2.get('codigos', []))


def conservables(inv: InventarioExpediente, anexo2: Mapping) -> dict[str, dict]:
    """108:RF-72: los códigos de tramo que el expediente reconoce (en ``admCodigosNorma`` o en el Anexo 2): si el Anexo 2
    no da material y sección que adaptar, el tramo se conserva y se valoriza con su código, en vez de quedar sin VNR."""
    salida = {}
    for e in inv.elementos:
        if e.elemento in ('tramo_mt', 'tramo_bt') and e.codigo not in salida and _conocido(anexo2, inv, e.codigo):
            desc = next((c['descripcion'] for c in inv.codigos.get(e.codigo, [])), '')
            salida[e.codigo] = {'subfamilia': _subfamilia(anexo2, inv, e.codigo, e.subcomponente), 'descripcion': desc}
    return salida


def _descripcion(inv: InventarioExpediente, anexo2: Mapping, codigo: str) -> str:
    """La descripción de un código: la de ``admCodigosNorma`` del expediente o, sin ella, la del Anexo 2."""
    desc = next((c['descripcion'] for c in inv.codigos.get(codigo, []) if c.get('descripcion')), '')
    if desc:
        return desc
    indice = _INDICE_ANEXO2.get(id(anexo2))
    if indice is None:
        indice = _INDICE_ANEXO2[id(anexo2)] = {}
        for c in anexo2.get('codigos', []):
            indice.setdefault(c['codigo'], c['descripcion'])
    return indice.get(codigo, '')


_INDICE_ANEXO2: dict[int, dict[str, str]] = {}


def _nombres(filas: list[str], tope: int = 10) -> str:
    return ', '.join(filas[:tope]) + ('…' if len(filas) > tope else '')


def demandas_de_las_sed(inv: InventarioExpediente, registro: RegistroNormativo, anexo2: Mapping | None = None,
                        fecha: str | None = None) -> tuple[dict[str, dict], list[str]]:
    """108:RF-110 a RF-112: la demanda de cada SED del área de concesión para la zonificación (art. 22), con su origen:
    {SED: {md_kw, alumbrado_kw, origen, industrial, tercero, x, y}} y los huecos.

    - Con diagrama de carga del año previo a la fijación (art. 22.4), su máxima (medida en la SED: el servicio
      particular y el alumbrado juntos).
    - Sin él, la del servicio particular (``MaxDemSP``) más el alumbrado de la SED (art. 22.3): la potencia de sus
      lámparas por la descripción de su código y, sin luminarias, el ``MaxDemAP`` del expediente.
    - Sin ninguna de las dos, la ``MaxDemTotal`` del expediente, que ya incluye el alumbrado.

    La SED de uso industrial (``CodTipoUsoSED`` IN) queda marcada: no entra en el mapa de BT (art. 22.8)."""
    from ...aplicacion.vad.vnr_adaptacion import demanda_ap_kw, luminaria_de_descripcion
    from ...aplicacion.vad.vnr_guia import cargar_anexo2
    anexo2 = anexo2 if anexo2 is not None else cargar_anexo2()
    huecos: list[str] = []
    potencia: dict[str, float] = defaultdict(float)
    sin_potencia: dict[str, list[str]] = defaultdict(list)
    leidas: dict[str, object] = {}
    for e in inv.elementos:
        if e.elemento != 'luminaria' or not e.sed:
            continue
        if e.codigo not in leidas:
            leidas[e.codigo] = luminaria_de_descripcion(_descripcion(inv, anexo2, e.codigo))
        lum = leidas[e.codigo]
        if lum is None:
            sin_potencia[e.codigo].append(e.fila)
        else:
            potencia[e.sed] += lum.total_w * e.cantidad
    for codigo, filas in sorted(sin_potencia.items()):
        huecos.append(f'{len(filas)} luminarias con el código {codigo or "vacío"} ({_nombres(filas)}): su descripción '
                      'no dice la potencia de la lámpara; su alumbrado no se suma a su SED (art. 22.3)')
    salida: dict[str, dict] = {}
    for e in inv.elementos:
        if e.elemento != 'sed' or e.x is None or e.y is None:
            continue
        d, diag = e.datos, inv.md_diagrama.get(e.fila)
        if diag:
            md, ap = float(diag['md_kw']), 0.0
            origen = f'diagrama de carga {diag["anio"]} ({diag["dias"]} días completos)'
        elif d.get('md_sp') is not None:
            md = float(d['md_sp'])
            ap = demanda_ap_kw(potencia[e.fila], registro, fecha) if potencia.get(e.fila) else float(d.get('md_ap') or 0)
            origen = 'MaxDemSP y alumbrado de la SED, sin diagrama de carga'
        else:
            md, ap, origen = float(d.get('md_kw') or 0.0), 0.0, 'MaxDemTotal del expediente, sin diagrama de carga'
        salida[e.fila] = {'md_kw': md, 'alumbrado_kw': ap, 'origen': origen, 'industrial': d.get('uso') == 'IN',
                          'tercero': False, 'x': e.x, 'y': e.y}
    for s in inv.seds_terceros:
        salida[str(s['codigo'])] = {'md_kw': float(s.get('md_kw') or 0.0), 'alumbrado_kw': 0.0,
                                    'origen': 'MaxDemTotal de la SED de terceros',
                                    'industrial': str(s.get('uso') or '') == 'IN', 'tercero': True,
                                    'x': float(s['x']), 'y': float(s['y'])}
    return salida, huecos


def _troncales_del_inventario(inv: InventarioExpediente) -> set[str] | None:
    from ...aplicacion.vad.vnr_adaptacion import troncales
    tramos = {e.fila: (str(e.datos.get('padre') or ''), e.cantidad * 1000.0) for e in inv.elementos
              if e.elemento == 'tramo_mt'}
    if not any(p for p, _ in tramos.values()):
        return None   # el expediente no trae CodTramoMTPadre: la troncal no se distingue
    return troncales(tramos)


def _equipos_reconocidos(inv: InventarioExpediente, lista: list[ElementoVnr], sector: str,
                         registro: RegistroNormativo, perfil: Mapping, huecos: list[str], anexo4: dict,
                         equipos: list[dict], fecha: str | None) -> list[ElementoVnr]:
    """108:RF-119: cada equipo de la MT con su función en la red y su criterio de calidad (arts. 24.2, 29.2, 34.2 y
    39.2); no se reconoce el que no se sabe dónde está, el de la red subterránea que no está alojado en una SED o
    instalación interior (arts. 24.4 y 29.4) ni el pararrayos fuera de sierra y selva con nivel isoceráunico alto (arts.
    29.5, 34.4 y 39.4). Lo no reconocido no se valoriza y se nombra."""
    from ...aplicacion.vad import vnr_adaptacion as va
    criterio = registro.regla(f'vnr.adaptacion.{sector}.proteccion', fecha)
    valor, cita = criterio.regla.valor, f'{criterio.norma.acto}, {criterio.regla.articulo_o_anexo}'
    troncal = _troncales_del_inventario(inv)
    tramos = {e.fila for e in inv.elementos if e.elemento == 'tramo_mt'}
    terceros = {str(s['codigo']) for s in inv.seds_terceros}
    regiones = ((perfil or {}).get('vnr') or {}).get('regiones') or {}
    quedan, fuera, dudas = [], defaultdict(list), defaultdict(list)
    if troncal is None and lista:
        huecos.append('el expediente no trae el tramo padre de cada tramo MT (CodTramoMTPadre): la función troncal o '
                      f'lateral de los equipos no se distingue y se conservan los reportados ({cita})')
    for e in lista:
        d = e.datos
        prefijo = str(d.get('prefijo') or '').upper()
        funcion = va.funcion_de_equipo(tramo=str(d.get('tramo') or ''), sed=e.sed, operacion=str(d.get('operacion') or ''),
                                       troncal=troncal or set(), tramos=tramos, seds_terceros=terceros)
        if troncal is None and not funcion and d.get('tramo') in tramos:
            funcion = 'troncal o lateral'
        motivo, reconocido = '', True
        if not funcion:
            reconocido, motivo = False, 'sin tramo ni SED: no se sabe su función en la red'
        elif e.subterraneo and 'subterranea' in valor and not va.equipo_subterraneo_alojado(e.sed, d.get('instalacion')):
            reconocido, motivo = False, 'protege la red subterránea sin estar alojado en una SED u otra instalación'
        elif prefijo == 'PA':
            ok, motivo = va.pararrayos_reconocido(valor, regiones.get(e.sistema))
            if ok is None:
                dudas[motivo].append(e.fila)
            reconocido = ok is not False
        equipos.append({'equipo': e.fila, 'prefijo': prefijo, 'sistema': e.sistema,
                        'funcion': funcion, 'funcion_texto': va.FUNCIONES.get(funcion, funcion),
                        'calidad': va.criterio_de_calidad(prefijo, str(d.get('mando') or '')),
                        'reconocido': reconocido, 'motivo': motivo})
        if reconocido:
            quedan.append(e)
            anexo4['tabla_45'].append({'equipo': e.fila, 'tension': e.tension,
                                       'instalacion': str(d.get('instalacion') or ''),
                                       'mando': str(d.get('mando') or '')})
        else:
            fuera[motivo].append(e.fila)
    for motivo, filas in sorted(fuera.items()):
        huecos.append(f'{len(filas)} equipos de la MT no reconocidos, no se valorizan ({cita}): {motivo}: '
                      f'{_nombres(filas, 20)}')
    for motivo, filas in sorted(dudas.items()):
        huecos.append(f'{len(filas)} pararrayos se conservan como reportados, {motivo} ({cita}): {_nombres(filas, 20)}')
    return quedan


def _estructuras_adaptadas(lista: list[ElementoVnr], alumbrado: list[ElementoVnr], anexo2: Mapping, sector: str,
                           registro: RegistroNormativo, criterios: list[str], anexo4: dict, fecha: str | None
                           ) -> list[ElementoVnr]:
    """108:RF-116, RF-118: las estructuras de la red aérea con el material de su sector (Tabla N° 11 del Anexo 3) y los
    postes exclusivos de la red subterránea de AP de cada SED ajustados a su longitud (arts. 27.6 y 32.6)."""
    from dataclasses import replace

    from ...aplicacion.vad import vnr_adaptacion as va
    letras, citas = {}, {}
    for nivel in ('MT', 'BT'):
        letras[nivel], citas[nivel] = va.letra_de_postes(registro, sector, nivel, anexo2, fecha=fecha)
    nombres = anexo2.get('estructuras') or {}
    regla_ap = registro.regla(f'vnr.adaptacion.{sector}.ap', fecha)
    ap, cita_ap = regla_ap.regla.valor, f'{regla_ap.norma.acto}, {regla_ap.regla.articulo_o_anexo}'
    vano = float(ap.get('vano_postes_ap_m') or 0)
    salida, cambios, postes_ap = [], defaultdict(int), defaultdict(int)
    for e in lista:
        nivel = 'MT' if e.datos.get('nivel') == 'MT' else 'BT'
        if vano and nivel == 'BT' and e.datos.get('tramo_subterraneo'):
            postes_ap[e.sed] += 1          # se reemplazan por los de la longitud de la red subterránea de AP
            continue
        material = str(e.datos.get('material') or '').upper()
        if material and material != letras[nivel]:
            cambios[(nivel, material)] += 1
        salida.append(replace(e, datos={**e.datos, 'secundario': letras[nivel]}))
    for (nivel, material), n in sorted(cambios.items()):
        criterios.append(f'{n} estructura{"s" if n != 1 else ""} de la red {nivel} de '
                         f'{nombres.get(material, material).lower()} pasa{"n" if n != 1 else ""} a postes de '
                         f'{nombres.get(letras[nivel], letras[nivel]).lower()} ({citas[nivel]})')
    if vano:
        largo: dict[str, float] = defaultdict(float)
        plantilla: dict[str, ElementoVnr] = {}
        for e in alumbrado:
            if e.subterraneo and e.sed:
                largo[e.sed] += e.cantidad * 1000.0
                plantilla.setdefault(e.sed, e)
        alto = int(ap.get('poste_ap_m') or 0)
        codigo = f'PX{alto:02d}01'
        subfam = next((c['subcomponente'].split(' ', 1)[1] for c in anexo2.get('codigos', [])
                       if c['codigo'] == codigo and c['subcomponente'].startswith('B6')), '')
        for sed in sorted({*postes_ap, *largo}):
            n = va.postes_de_ap(largo.get(sed, 0.0), vano)
            criterios.append(f'SED {sed}: {postes_ap.get(sed, 0)} postes exclusivos de la red subterránea de AP '
                             f'reportados, {n} por sus {largo.get(sed, 0.0):.0f} m entre vanos de {vano:g} m, de '
                             f'concreto de {alto} m ({cita_ap})')
            anexo4['tabla_50'].append({'sed': sed, 'material': letras['BT'], 'cantidad': n})
            p = plantilla.get(sed)
            if n and p is not None:
                salida.append(ElementoVnr(p.sistema, 'estructura', codigo, p.tension, float(n), 'unidad', 'Estructura',
                                          f'postes AP {sed}', '', p.salida_mt, sed, False, '',
                                          datos={'nivel': 'BT', 'secundario': letras['BT'], 'subfamilia': subfam}))
    return salida


def _alumbrado_adaptado(inv: InventarioExpediente, elementos: list[ElementoVnr], anexo2: Mapping, anexo6: Mapping,
                        sector: str, registro: RegistroNormativo, perfil: Mapping, huecos: list[str],
                        criterios: list[str], anexo4: dict, fecha: str | None) -> list[ElementoVnr]:
    """108:RF-117, RF-118: cada luminaria con la tecnología y la potencia de la tabla del Anexo 6 de su sector y el
    código del Anexo 2 de la misma forma, y su pastoral adaptado; las de túneles y pasos a desnivel que la empresa
    declara (``vnr.tuneles`` del perfil) se mantienen (arts. 26.6 y 27.7). El control del AP se reparte por SED según
    su red de alumbrado (arts. 27.5 y 32.5)."""
    from dataclasses import replace

    from ...aplicacion.vad import vnr_adaptacion as va
    tuneles = ((perfil or {}).get('vnr') or {}).get('tuneles') or {}
    en_tunel = {str(x) for x in tuneles.get('luminarias') or []}
    lums = [e for e in elementos if e.elemento == 'luminaria']
    if lums and not tuneles:
        huecos.append('sin los túneles y pasos a desnivel de la empresa («vnr.tuneles» del perfil): ninguna luminaria '
                      'ni red de AP se mantiene como especial (arts. 26.6 y 27.7)')
    adaptadas: dict[str, object] = {}
    conservadas, sin_pastoral, pastoral_mal = defaultdict(list), [], defaultdict(list)
    cambiadas, pastorales = 0, 0
    salida = []
    for e in elementos:
        if e.elemento != 'luminaria':
            salida.append(e)
            continue
        codigo, datos = e.codigo, dict(e.datos)
        if e.fila in en_tunel:
            datos['secundario'] = datos.get('pastoral') or ''
            criterios.append(f'luminaria {e.fila} en túnel o paso a desnivel: se mantiene lo reportado (art. 27.7)')
        else:
            if codigo not in adaptadas:
                try:
                    adaptadas[codigo] = va.adaptar_luminaria_del_expediente(_descripcion(inv, anexo2, codigo), sector,
                                                                            registro, anexo6, anexo2, fecha=fecha)
                except VnrGuiaError as exc:
                    adaptadas[codigo] = exc
            a = adaptadas[codigo]
            if isinstance(a, VnrGuiaError):
                conservadas[(codigo, str(a))].append(e.fila)
            elif a.codigo != codigo:
                datos['adaptada_de'] = codigo
                codigo, cambiadas = a.codigo, cambiadas + 1
            letra = str(datos.get('pastoral') or '')
            if not letra:
                sin_pastoral.append(e.fila)
            else:
                try:
                    nueva, _, nota = va.pastoral_adaptado(letra, sector, registro, anexo2, fecha=fecha)
                    pastorales += bool(nota)
                    datos['secundario'] = nueva
                except VnrGuiaError as exc:
                    pastoral_mal[str(exc)].append(e.fila)
                    datos['secundario'] = letra
        anexo4['tabla_48'].append({'luminaria': e.fila, 'red': 'S' if e.subterraneo else 'A',
                                   'pastoral': datos.get('secundario') or ''})
        salida.append(replace(e, codigo=codigo, datos=datos))
    for (codigo, motivo), filas in sorted(conservadas.items()):
        huecos.append(f'{len(filas)} luminarias {codigo} se conservan con su código (art. 23.6): {motivo}')
    for motivo, filas in sorted(pastoral_mal.items()):
        huecos.append(f'{len(filas)} luminarias conservan su pastoral: {motivo} ({_nombres(filas)})')
    if sin_pastoral:
        huecos.append(f'{len(sin_pastoral)} luminarias sin pastoral en el expediente (Tabla N° 12 del Anexo 3): se '
                      f'valorizan sin él ({_nombres(sin_pastoral)})')
    if cambiadas:
        criterios.append(f'{cambiadas} luminarias pasan a sodio o LED por la tabla de equivalencias del Anexo 6, num. 3')
    if pastorales:
        criterios.append(f'{pastorales} pastorales de concreto pasan a metálicos (arts. 27.3 y 32.3)')
    # arts. 27.5 y 32.5: el control del AP, por SED según su red de alumbrado
    controles = sorted((e for e in salida if e.elemento == 'control_ap'), key=lambda e: e.fila)
    if controles:
        largo: dict[str, float] = defaultdict(float)
        for e in salida:
            if e.elemento == 'alumbrado_bt' and e.sed:
                largo[e.sed] += e.cantidad * 1000.0
        reparto = va.repartir_control(int(round(sum(e.cantidad for e in controles))), largo)
        asignadas = [s for s, n in reparto.items() for _ in range(n)]
        for i, e in enumerate(controles):
            anexo4['tabla_49'].append({'equipo': e.fila, 'red': 'S' if e.subterraneo else 'A', 'codigo': e.codigo,
                                       'sed': asignadas[i] if i < len(asignadas) else e.sed})
        if reparto:
            criterios.append(f'{len(controles)} equipos de control del AP repartidos por SED según su red de '
                             f'alumbrado (arts. 27.5 y 32.5): {", ".join(f"{s} {n}" for s, n in reparto.items())}')
        else:
            huecos.append(f'{len(controles)} equipos de control del AP sin red de alumbrado en sus SED: se quedan en '
                          'la SED de su salida (arts. 27.5 y 32.5)')
    return salida


#: 108:RF-153: los elementos del expediente que son conexiones (Anexo 2, «4 CONEXIONES»: el suministro convencional y
#: el no convencional; la acometida y el punto de conexión no tienen fila propia, 108:RF-96).
ELEMENTOS_CONEXION = frozenset({'suministro', 'suministro_nc'})


def partidas_del_expediente(inv: InventarioExpediente, elementos: Iterable[ElementoVnr], anexo2: Mapping, sector: str,
                            registro: RegistroNormativo, huecos: list[str], fecha: str | None = None, *,
                            anexo6: Mapping | None = None, perfil: Mapping | None = None,
                            criterios: list[str] | None = None, anexo4: dict | None = None,
                            equipos: list[dict] | None = None) -> list[ItemMetrado]:
    """108:RF-74: las partidas que el estudio no adapta por la red: neutros y alumbrado de los tramos, estructuras,
    equipos, luminarias, control del alumbrado y suministros, cada una con el código VNR de su fila. Los equipos con
    regla de adaptación (art. 29) se adaptan; sin regla para su sector o sin código adaptado en el Anexo 2, se conservan
    con su código (art. 23.6), como los tramos. Un código que ni el Anexo 2 ni ``admCodigosNorma`` tienen queda como
    hueco con su tabla y sus filas.

    108:RF-116 a RF-119: con ``anexo6``, además, las estructuras con el material de su sector y los postes de la red
    subterránea de AP, las luminarias y sus pastorales adaptados, el control del AP por SED y los equipos reconocidos
    por su función; ``criterios`` y ``anexo4`` reciben lo aplicado, y ``equipos`` cada equipo con su función.

    108:RF-107: lo que el Anexo 3 mide sin costo propio (estructuras, subestaciones elevadoras o de seccionamiento)
    entra con su metrado y sin valor, para no contarlo dos veces."""

    elementos = list(elementos)
    criterios = [] if criterios is None else criterios
    anexo4 = {f'tabla_{n}': [] for n in range(44, 53)} if anexo4 is None else anexo4
    equipos = [] if equipos is None else equipos
    if anexo6 is not None:
        otros = [e for e in elementos if e.elemento not in ('estructura', 'equipo_mt')]
        otros = _alumbrado_adaptado(inv, otros, anexo2, anexo6, sector, registro, perfil or {}, huecos, criterios,
                                    anexo4, fecha)
        estructuras = _estructuras_adaptadas([e for e in elementos if e.elemento == 'estructura'],
                                             [e for e in elementos if e.elemento == 'alumbrado_bt'], anexo2, sector,
                                             registro, criterios, anexo4, fecha)
        eqs = _equipos_reconocidos(inv, [e for e in elementos if e.elemento == 'equipo_mt'], sector, registro,
                                   perfil or {}, huecos, anexo4, equipos, fecha)
        for e in otros:
            if e.elemento == 'suministro':
                anexo4['tabla_51'].append({'suministro': e.fila, 'codigo': e.codigo,
                                           'conexion_multiple': str(e.datos.get('conexion_multiple') or ''),
                                           'comunicacion': str(e.datos.get('comunicacion') or '')})
        elementos = [*otros, *estructuras, *eqs]
    guia = cargar_guia_tablas()
    grupos: dict[tuple, list[ElementoVnr]] = defaultdict(list)
    for e in elementos:
        if e.elemento in ('tramo_mt', 'tramo_bt', 'sed'):
            continue
        aereo = not e.subterraneo
        sec = e.datos.get('secundario') or (POSTES[sector] if aereo else 'X')
        grupos[(e.elemento, e.codigo, e.tension, sec, e.subcomponente, e.datos.get('prefijo', ''), bool(e.subterraneo),
                e.tabla, e.datos.get('subfamilia', ''))].append(e)
    items: list[ItemMetrado] = []
    for (elemento, codigo, tension, sec, sub, prefijo, subterraneo, tabla, subfam), lista in sorted(grupos.items()):
        cantidad = sum(e.cantidad for e in lista)
        nombre = f'{len(lista)} filas de {tabla} ({elemento})'
        conexion = elemento in ELEMENTOS_CONEXION      # 108:RF-153: fuera del VNR del VAD, medida y con su motivo
        if not codigo:
            if not conexion:
                huecos.append(f'{nombre} sin código VNR: no se valorizan')
            items.append(ItemMetrado(f'{SIN_CODIGO}{elemento}', cantidad, tension, sec, f'{nombre} sin código VNR',
                                     conexion=conexion))
            continue
        if elemento == 'equipo_mt' and prefijo in EQUIPO_POR_PREFIJO:
            try:
                adaptado, _ = adaptar_equipo(EQUIPO_POR_PREFIJO[prefijo], subterraneo, sector, registro, fecha=fecha)
                cod_adapt, _ = codigo_de_equipo(anexo2, prefijo, _kv(anexo2, tension), adaptado)
                items.append(ItemMetrado(cod_adapt, cantidad, tension, sec, f'{nombre}: adaptado (art. 29)',
                                         _subfamilia(anexo2, inv, cod_adapt, '')))
                continue
            except VnrGuiaError as exc:
                motivo = f'{exc}; se conserva lo instalado con su código (art. 23.6)'
        elif any(e.datos.get('adaptada_de') for e in lista):                      # 108:RF-117
            motivo = 'adaptada por la tabla de equivalencias del Anexo 6, num. 3'
        elif any(e.datos.get('subfamilia') for e in lista):                       # 108:RF-118
            motivo = 'postes exclusivos de la red subterránea de AP por su longitud (arts. 27.6 y 32.6)'
        else:
            motivo = 'se conserva con su código del expediente'
        if not _conocido(anexo2, inv, codigo):
            if not conexion:
                huecos.append(f'{nombre} con el código {codigo}: ni el Anexo 2 ni admCodigosNorma lo tienen; no se '
                              'valorizan')
            items.append(ItemMetrado(f'{SIN_CODIGO}{codigo}', cantidad, tension, sec, f'{nombre}: código {codigo} '
                                     'desconocido', conexion=conexion))
            continue
        subfamilia = subfam or _subfamilia(anexo2, inv, codigo, sub)
        items.append(ItemMetrado(codigo, cantidad, tension, sec, f'{nombre}: {motivo}', subfamilia,
                                 sin_costo_propio(codigo, anexo2, subfamilia, guia),   # 108:RF-107
                                 '' if subfam else item_anexo2(anexo2, inv, codigo, sub),  # 108:RF-150
                                 conexion=conexion))
    return items


def vnr_existente(inv: InventarioExpediente, *, sector: str, sector_sicodi: str, tabla_costos, registro: RegistroNormativo,
                  anexo2: Mapping, fecha: str | None = None, elementos: Iterable[ElementoVnr] | None = None
                  ) -> ResultadoVnr:
    """108:RF-101, art. 12.2 y Anexo 5 («Tipo de metrado: existente»): el VNR de lo instalado tal como está, cada
    elemento con su propio código y el mismo SICODI que el adaptado. Sin adaptar nada; lo que no tiene costo propio en
    el Anexo 3 se mide sin valor y un código desconocido queda como hueco."""
    from ...aplicacion.vad.vnr_guia import calcular_vnr

    guia = cargar_guia_tablas()
    grupos: dict[tuple, float] = defaultdict(float)
    filas: Counter = Counter()
    for e in (inv.elementos if elementos is None else elementos):
        sec = POSTES[sector] if not e.subterraneo else 'X'
        clave = (e.elemento, e.codigo, e.tension, sec, _subfamilia(anexo2, inv, e.codigo, e.subcomponente), e.tabla,
                 item_anexo2(anexo2, inv, e.codigo, e.subcomponente))                     # 108:RF-150
        grupos[clave] += e.cantidad
        filas[clave] += 1
    items = []
    for clave, cantidad in sorted(grupos.items()):
        elemento, codigo, tension, sec, subfamilia, tabla, item = clave
        nombre = f'{filas[clave]} filas de {tabla} ({elemento}), metrado existente'
        conexion = elemento in ELEMENTOS_CONEXION      # 108:RF-153
        if not codigo or not _conocido(anexo2, inv, codigo):
            items.append(ItemMetrado(f'{SIN_CODIGO}{codigo or elemento}', cantidad, tension, sec,
                                     f'{nombre}: código {codigo or "vacío"} sin fila en el Anexo 2 ni en admCodigosNorma',
                                     conexion=conexion))
            continue
        items.append(ItemMetrado(codigo, cantidad, tension, sec, nombre, subfamilia,
                                 sin_costo_propio(codigo, anexo2, subfamilia, guia), item, conexion=conexion))
    return calcular_vnr(items, tabla_costos, sector_sicodi, registro, fecha=fecha, exigir_partidas=True)


def corrosivo_del_perfil(datos: Mapping | None, registro: RegistroNormativo, anexo6: Mapping, *,
                         fecha: str | None = None) -> Callable[[float, float], bool] | None:
    """108:RF-77: la función del ambiente corrosivo (art. 22.1) con la línea de costa que la empresa declara en su perfil
    (``vnr.franja_costera``: ``linea_costa`` en el CRS de trabajo, y ``departamento`` y ``provincia`` para la Tabla
    N.° 14 del Anexo 6). Sin ese dato, ``None``: el estudio lo dice como hueco y no supone ninguna costa."""
    franja = ((datos or {}).get('vnr') or {}).get('franja_costera') or {}
    linea = [tuple(map(float, p)) for p in franja.get('linea_costa') or []]
    if len(linea) < 2:
        return None
    dep, prov = str(franja.get('departamento') or ''), str(franja.get('provincia') or '')

    def distancia_km(x: float, y: float) -> float:
        mejor = math.inf
        for (ax, ay), (bx, by) in zip(linea, linea[1:]):
            dx, dy = bx - ax, by - ay
            largo2 = dx * dx + dy * dy
            u = 0.0 if largo2 == 0 else max(0.0, min(1.0, ((x - ax) * dx + (y - ay) * dy) / largo2))
            mejor = min(mejor, math.hypot(x - ax - u * dx, y - ay - u * dy))
        return mejor / 1000.0

    return lambda x, y: es_corrosivo(distancia_km(x, y), registro, anexo6, departamento=dep, provincia=prov,
                                     fecha=fecha)


def zonificacion_del_inventario(inv: InventarioExpediente, registro: RegistroNormativo, *,
                                fecha: str | None = None, anexo2: Mapping | None = None
                                ) -> tuple[Zonificacion, Zonificacion]:
    """108:RF-86: los mapas de densidad de MT y de BT del área de concesión (art. 22): todas las SED del expediente, de
    todos sus sistemas, y las de terceros con su máxima demanda (art. 22.4). Una SED sin punto no entra.

    108:RF-110 a RF-112: cada SED con la demanda de :func:`demandas_de_las_sed` (diagrama de carga, o servicio
    particular más su alumbrado), y las de uso industrial fuera del mapa de BT."""
    demandas, _ = demandas_de_las_sed(inv, registro, anexo2, fecha)
    seds = [SedZonificable(c, d['x'], d['y'], d['md_kw'], industrial=d['industrial'], tercero=d['tercero'],
                           alumbrado_kw=d['alumbrado_kw']) for c, d in demandas.items()]
    return (zonificar(seds, registro, mapa='MT', fecha=fecha), zonificar(seds, registro, mapa='BT', fecha=fecha))


def _info_de_las_sed(inv: InventarioExpediente, elementos: list[ElementoVnr], anexo2: Mapping, huecos: list[str]
                     ) -> tuple[dict[str, dict], dict[str, float]]:
    """108:RF-111, RF-114: de cada SED, su tipo y sus fases por la descripción de su código y su máxima demanda
    sustentada (la de su diagrama de carga del año previo a la fijación; sin él, la del expediente, «sin sustento»)."""
    from ...aplicacion.vad.vnr_adaptacion import sed_subterranea, tipo_y_fases_de_sed
    info, md, sin_tipo, sin_diagrama = {}, {}, [], []
    for e in elementos:
        if e.elemento != 'sed':
            continue
        desc = _descripcion(inv, anexo2, e.codigo)
        tf = tipo_y_fases_de_sed(desc)
        if tf is None:
            sin_tipo.append(e.fila)
        diag = inv.md_diagrama.get(e.fila)
        if diag:
            md[e.fila] = float(diag['md_kw'])
            origen = f'diagrama de carga {diag["anio"]} ({diag["dias"]} días completos)'
        else:
            sin_diagrama.append(e.fila)
            origen = 'MaxDemTotal del expediente (sin sustento: sin diagrama de carga)'
        info[e.fila] = {'tipo': tf[0] if tf else '', 'fases': tf[1] if tf else None, 'md_origen': origen,
                        'subterranea': bool(tf) and sed_subterranea(tf[0], desc)}
    if sin_tipo:
        huecos.append(f'{len(sin_tipo)} SED cuyo código no dice su tipo y sus fases: se adaptan con la tabla de «todas '
                      f'las SE» y tres fases (arts. 25.4 a 40.4): {_nombres(sin_tipo)}')
    if sin_diagrama:
        anio = f'del año {inv.anio_fijacion - 1}' if inv.anio_fijacion else 'sin el año de la fijación del expediente'
        huecos.append(f'{len(sin_diagrama)} SED sin diagrama de carga {anio} con días completos de 96 lecturas: su '
                      f'máxima demanda es la del expediente, sin sustento (art. 25.2): {_nombres(sin_diagrama)}')
    return info, md


def _especiales(inv: InventarioExpediente, registro: RegistroNormativo, fecha: str | None, huecos: list[str]):
    """108:RF-120: la función que dice si un punto está en zona histórica (art. 43) o en calle angosta (art. 44).
    108:RF-147: en una calle angosta, solo si no cumple la distancia mínima de seguridad del CNE-Suministro (art. 44.1);
    sin esa regla en el registro se dice y la calle angosta cuenta sin comprobarla."""
    from ...aplicacion.vad.vnr_adaptacion import Especiales, ancho_de_calle_angosta, distancia_minima_de_seguridad
    from ...dominio.registro_normativo import RegistroError
    ancho, cita = ancho_de_calle_angosta(registro, fecha)
    try:
        dms, _ = distancia_minima_de_seguridad(registro, fecha)
    except RegistroError as exc:
        dms = None
        if inv.vias:
            huecos.append(f'sin la distancia mínima de seguridad del CNE-Suministro en el registro ({exc}): las '
                          f'instalaciones en calles de {ancho:g} m o menos se adaptan con el art. 44 sin comprobar si '
                          'la cumplen (art. 44.1)')
    esp = Especiales([[tuple(p) for p in z['poligono']] for z in inv.zonas_monumentales],
                     [(float(v['ancho_m']), [tuple(p) for p in v['eje']]) for v in inv.vias], ancho,
                     distancia_minima_m=dms)
    if not inv.zonas_monumentales:
        huecos.append('el expediente no trae zonas históricas ni monumentales (catZonaMonumental con sus vértices): '
                      'ningún tramo ni SED se adapta con el art. 43')
    if inv.vias_sin_ancho:
        huecos.append(f'{inv.vias_sin_ancho} tramos de vía sin ancho declarado (catTramoVia.AnchoVia): no se sabe si '
                      f'son calles angostas de {ancho:g} m o menos ({cita}); se adaptan como calles normales')
    return esp if esp else None


def vnr_del_expediente(inv: InventarioExpediente, *, sector: str, sector_sicodi: str, tabla_costos,
                       registro: RegistroNormativo, anexo2: Mapping, anexo6: Mapping,
                       corrosivo: Callable[[float, float], bool] | None = None, fecha: str | None = None,
                       sistemas: Iterable[str] | None = None,
                       zonificacion: tuple[Zonificacion, Zonificacion] | None = None,
                       huecos_del_inventario: bool = True, perfil: Mapping | None = None) -> EstudioVnr:
    """108:RF-74, RF-76: el VNR con el SICODI (``tabla_costos``) de todo el expediente o de ``sistemas``: la red MT y BT
    y las SED adaptadas por la Guía, y las demás partidas del expediente con su código. La zonificación es la del área
    de concesión entera, también cuando se piden algunos sistemas (108:RF-86).

    108:RF-110 a RF-121: con el tipo, las fases y la demanda sustentada de cada SED, las zonas históricas y las calles
    angostas, el alumbrado, las estructuras y los equipos adaptados, y las tablas del Anexo 4, num. 4. ``perfil`` es
    el de la empresa: de él salen las regiones de sus sistemas y sus túneles (``vnr.regiones``, ``vnr.tuneles``)."""
    filtro = None if sistemas is None else set(sistemas)
    elegidos = [e for e in inv.elementos if filtro is None or e.sistema in filtro]
    huecos: list[str] = []
    criterios: list[str] = []
    anexo4: dict[str, list[dict]] = {f'tabla_{n}': [] for n in range(44, 53)}
    equipos: list[dict] = []
    adicionales = partidas_del_expediente(inv, elegidos, anexo2, sector, registro, huecos, fecha, anexo6=anexo6,
                                          perfil=perfil, criterios=criterios, anexo4=anexo4, equipos=equipos)
    info_sed, md_sed = _info_de_las_sed(inv, elegidos, anexo2, huecos)
    especial = _especiales(inv, registro, fecha, huecos)
    estudio = estudio_vnr(modelo_del_expediente(elegidos, anexo2, md_sed), sector=sector, sector_sicodi=sector_sicodi,
                          tabla_costos=tabla_costos, registro=registro, anexo2=anexo2, anexo6=anexo6,
                          corrosivo=corrosivo, fecha=fecha, conservar=conservables(inv, anexo2),
                          adicionales=adicionales,
                          zonificacion=zonificacion or zonificacion_del_inventario(inv, registro, fecha=fecha,
                                                                                    anexo2=anexo2),
                          info_sed=info_sed, especial=especial)
    estudio.huecos[:0] = [*(inv.huecos if huecos_del_inventario else ()), *huecos]
    if especial is not None and especial.distancia_minima_m is not None and especial.cumplen:
        from ...aplicacion.vad.vnr_adaptacion import ancho_de_calle_angosta, distancia_minima_de_seguridad
        dms, cita_dms = distancia_minima_de_seguridad(registro, fecha)
        ancho, cita_44 = ancho_de_calle_angosta(registro, fecha)
        criterios.append(f'{especial.cumplen} instalaciones en calles de {ancho:g} m o menos cumplen la distancia '
                         f'mínima de seguridad de {dms:g} m hasta la fachada ({cita_dms}): se adaptan como en '
                         f'cualquier calle ({cita_44}.1)')
    estudio.criterios[:0] = criterios
    estudio.equipos.extend(equipos)
    for clave, filas in anexo4.items():
        estudio.anexo4.setdefault(clave, []).extend(filas)
    ap = {e.fila: e.codigo for e in elegidos if e.elemento == 'alumbrado_bt'}
    for fila in estudio.anexo4.get('tabla_47', []):
        fila['codigo_ap'] = ap.get(fila['tramo'], '')
    estudio.anexo4['tabla_52'] = [{'suministro': s['codigo'], 'codigo': s['codigo_vnr'], 'region': s['region']}
                                  for s in inv.suministros_nc if filtro is None or s['sistema'] in filtro]
    for it in adicionales:
        estudio.partidas[f'{it.origen.split(":")[0]} {it.codigo}/{it.tension}'] = it
    return estudio


# ------------------------------------------------------------------------------------------- por sistema (RF-83 a RF-85)
@dataclass
class EstudioSistema:
    """108:RF-83: el estudio de un sistema eléctrico con su sector típico declarado, el del SICODI y el capítulo de la
    Guía que le corresponde (con la cita de la norma de sectores típicos)."""

    sistema: str
    nombre: str
    sector_tipico: str
    sector_sicodi: str
    sector_guia: str
    cita_sector: str
    estudio: EstudioVnr


@dataclass
class EstudioPorSistemas:
    """108:RF-83 a RF-85: el VNR de la empresa como suma de sus sistemas, cada uno con lo suyo. ``excluidos`` son los
    sistemas que no se valorizan (sin sector, con uno que el SICODI no trae o que la norma no describe): mientras
    haya alguno, el VNR de la empresa no está entero y no tiene total."""

    sistemas: list[EstudioSistema]
    huecos: list[str]
    excluidos: dict[str, str]
    mapa_mt: Zonificacion
    mapa_bt: Zonificacion

    @property
    def resultado(self) -> ResultadoVnr:
        return sumar_resultados(s.estudio.resultado for s in self.sistemas)

    @property
    def completo(self) -> bool:
        return not self.excluidos and self.resultado.completo

    @property
    def total(self) -> float | None:
        return self.resultado.total if self.completo else None

    @property
    def total_declarado(self) -> float | None:
        """108:RF-158: el VNR de la empresa con las partidas sin costo en el SICODI vigente declaradas; sin él si falta
        un sistema o queda otro hueco."""
        return None if self.excluidos else self.resultado.total_declarado

    def por_sector(self) -> dict[str, list[EstudioSistema]]:
        salida: dict[str, list[EstudioSistema]] = {}
        for s in self.sistemas:
            salida.setdefault(s.sector_tipico, []).append(s)
        return dict(sorted(salida.items()))


def vnr_por_sistema(inv: InventarioExpediente, *, tabla_costos, registro: RegistroNormativo,
                    registro_sectores: RegistroNormativo, anexo2: Mapping, anexo6: Mapping,
                    corrosivo: Callable[[float, float], bool] | None = None,
                    fecha: str | None = None, perfil: Mapping | None = None) -> EstudioPorSistemas:
    """108:RF-83, RF-84: cada sistema eléctrico del expediente adaptado con los criterios de la Guía de su sector típico
    (``empSistemaElectrico.CodSectorTipico``) y valorizado con ese sector del SICODI; el tope de red subterránea de los
    arts. 28.7 y 31.3 se mide así en cada sistema. ``registro_sectores`` trae la norma de sectores típicos vigente
    (``vad.sectores_tipicos``) que dice qué capítulo de la Guía corresponde a cada código.

    Revisión de la Guía del 2026-12-08: la web pedía un solo sector para todo el inventario y el tope se medía sobre la
    empresa entera; un sistema con toda su red subterránea quedaba tapado por la red aérea de los demás."""
    zonas = zonificacion_del_inventario(inv, registro, fecha=fecha, anexo2=anexo2)
    huecos: list[str] = [*inv.huecos, *demandas_de_las_sed(inv, registro, anexo2, fecha)[1]]   # 108:RF-110
    excluidos: dict[str, str] = {}
    estudios: list[EstudioSistema] = []
    for codigo in sorted({e.sistema for e in inv.elementos if e.sistema}):
        datos = inv.sistemas.get(codigo) or {}
        nombre, declarado = str(datos.get('nombre') or ''), str(datos.get('sector') or '').strip()
        rotulo = f'sistema {codigo}' + (f' ({nombre})' if nombre else '')
        if not declarado:
            excluidos[codigo] = f'{rotulo}: el expediente no declara su sector típico; no se adapta ni se valoriza'
            continue
        sicodi = sector_en_tabla(declarado, tabla_costos)
        if sicodi is None:
            excluidos[codigo] = (f'{rotulo}: su sector típico {declarado} no está en el SICODI; no se adapta ni se '
                                 'valoriza')
            continue
        try:
            guia, cita = sector_de_la_guia(declarado, registro_sectores, fecha)
        except VnrGuiaError as exc:
            excluidos[codigo] = f'{rotulo}: {exc}; no se adapta ni se valoriza'
            continue
        est = vnr_del_expediente(inv, sector=guia, sector_sicodi=sicodi, tabla_costos=tabla_costos, registro=registro,
                                 anexo2=anexo2, anexo6=anexo6, corrosivo=corrosivo, fecha=fecha, sistemas=[codigo],
                                 zonificacion=zonas, huecos_del_inventario=False, perfil=perfil)
        estudios.append(EstudioSistema(codigo, nombre, declarado, sicodi, guia, cita, est))
        huecos.extend(est.huecos)
    huecos.extend(excluidos.values())
    return EstudioPorSistemas(estudios, list(dict.fromkeys(huecos)), excluidos, *zonas)


def altas_y_bajas_por_sistema(anterior: EstudioPorSistemas, actual: EstudioPorSistemas, tabla_costos,
                              registro: RegistroNormativo, *, fecha: str | None = None
                              ) -> tuple[AltasBajas, dict[str, ItemMetrado], dict[str, ItemMetrado]]:
    """108:RF-83 con la 108:RF-65 (art. 18): las altas y bajas de cada sistema con el sector del SICODI de ese sistema
    (el del estudio actual; si el sistema ya no está, el del anterior), sumadas para la empresa. Devuelve también las
    partidas de los dos estudios, para el libro."""
    previos = {s.sistema: s for s in anterior.sistemas}
    actuales = {s.sistema: s for s in actual.sistemas}
    partes, p0, p1 = [], {}, {}
    for codigo in sorted(set(previos) | set(actuales)):
        a0, a1 = previos.get(codigo), actuales.get(codigo)
        sector = (a1 or a0).sector_sicodi
        d0, d1 = (a0.estudio.partidas if a0 else {}), (a1.estudio.partidas if a1 else {})
        partes.append(altas_y_bajas(d0, d1, tabla_costos, sector, registro, fecha=fecha))
        p0.update(d0)
        p1.update(d1)

    def unir(campo):
        return tuple(x for ab in partes for x in getattr(ab, campo))

    def sumar(campo):
        return sumar_resultados(getattr(ab, campo) for ab in partes)
    total = AltasBajas(unir('altas'), unir('bajas'), unir('modificadas'), sumar('vnr_altas'), sumar('vnr_bajas'),
                       sumar('vnr_modificadas_antes'), sumar('vnr_modificadas_despues'))
    return total, p0, p1


def cabecera_del_inventario(inv: InventarioExpediente | None) -> dict:
    """108:RF-102: la cabecera del Anexo 5 con lo que trae la tabla de la empresa (Tabla N° 1 del Anexo 4): código,
    nombre y máximas demandas. Lo que no trae queda vacío."""
    e = ((getattr(inv, 'anexos', None) or {}).get('organizacion') or {}).get('empresa') or {}
    return {'codigo_empresa': e.get('codigo') or '', 'nombre_empresa': e.get('nombre') or '', 'md_kw': e.get('md_kw'),
            'md_ap_kw': e.get('md_ap_kw')}


def formatos_por_sistema(est: EstudioPorSistemas, anexo2: Mapping, anexo5: Mapping, *, moneda: str = '',
                         inv: InventarioExpediente | None = None, ine: Iterable = ()) -> list:
    """108:RF-85: el A1 de la empresa, un B1 por sector típico con lo de sus sistemas y un C1 por sistema eléctrico con
    lo suyo (art. 20.2 y Anexo 5). Antes salía un B1 con el sector elegido y un C1 igual al A1.

    108:RF-102: cada uno con la cabecera del Anexo 5 (la empresa, y el sector o el sistema con su máxima demanda) y el
    A1 con el grupo 4 de las INE de los D1 de ``ine``."""
    cab = cabecera_del_inventario(inv)
    md = {k: v.get('md_kw') for k, v in (getattr(inv, 'sistemas', None) or {}).items()}
    salida = [formato_resumen(est.resultado, anexo2, anexo5, codigo='A1', ambito='empresa', moneda=moneda,
                              cabecera=cab, ine=list(ine))]
    for sector, lista in est.por_sector().items():
        ambito = (f'sector típico {sector} ({lista[0].sector_guia}): sistemas '
                  f'{", ".join(s.sistema for s in lista)}')
        salida.append(formato_resumen(sumar_resultados((s.estudio.resultado for s in lista), lista[0].sector_sicodi),
                                      anexo2, anexo5, codigo='B1', ambito=ambito, moneda=moneda, clave=sector,
                                      cabecera={**cab, 'extra': (('Sector típico', sector),)}))
    for s in est.sistemas:
        ambito = (f'sistema eléctrico {s.sistema}' + (f' {s.nombre}' if s.nombre else '')
                  + f', sector típico {s.sector_tipico}')
        m = md.get(s.sistema)
        extra = (('Código del sistema eléctrico', s.sistema), ('Nombre del sistema eléctrico', s.nombre or ''),
                 ('Máxima demanda del sistema (kW)', '' if m is None else f'{float(m):.2f}'))
        salida.append(formato_resumen(s.estudio.resultado, anexo2, anexo5, codigo='C1', ambito=ambito, moneda=moneda,
                                      clave=s.sistema, cabecera={**cab, 'extra': extra}))
    return salida


def ine_del_inventario(inv: InventarioExpediente, anexo5: Mapping, *, moneda: str = '',
                       guia: Mapping | None = None) -> dict | None:
    """108:RF-103 a RF-106: con las INE que trae el expediente, el D1 de cada unidad de gestión, las partidas del VNR de
    las INE adaptadas, sus huecos y las Tablas N° 53 y 54. ``None`` si el expediente no trae ninguna INE."""
    from ...aplicacion.vad import vnr_ine

    anexos = getattr(inv, 'anexos', None) or {}
    ine = anexos.get('ine') or {}
    if not (ine.get('predios') or ine.get('equipos')):
        return None
    guia = guia if guia is not None else cargar_guia_tablas()
    unidades = vnr_ine.ine_de_la_empresa(anexos, inv.elementos, guia)
    partidas, huecos = vnr_ine.partidas_ine(unidades)
    return {'formatos': [vnr_ine.formato_d1_por_ug(u, anexo5, moneda=moneda) for _, u in sorted(unidades.items())],
            'partidas': partidas, 'huecos': huecos, 'vnr': sum(q * c for _, q, c in partidas),
            'tablas_53_54': vnr_ine.tablas_53_54(unidades, ine),
            'unidades': {k: {'tipo': u.tipo, 'clientes': u.clientes, 'trabajadores': u.trabajadores,
                             'dimensionado': u.dimensionado, 'adaptado': u.adaptado, 'notas': u.notas}
                         for k, u in unidades.items()}}


# ------------------------------------------------------------------------------------------- en el espacio
def a_dict(inv: InventarioExpediente) -> dict:
    campos = ('sistema', 'elemento', 'codigo', 'tension', 'cantidad', 'unidad', 'tabla', 'fila', 'estado', 'salida_mt',
              'sed', 'subterraneo', 'subcomponente', 'x', 'y', 'geometria', 'datos')
    return {'esquema': ESQUEMA, 'huella': inv.huella, 'via': inv.via, 'huella_bak': inv.huella_bak,
            'huecos': inv.huecos, 'tablas': inv.tablas, 'no_leidas': inv.no_leidas, 'tablas_red': inv.tablas_red,
            'tablas_param': inv.tablas_param, 'codigos': inv.codigos, 'subcomponentes': inv.subcomponentes,
            'sistemas': inv.sistemas, 'metrado_vnrgis': inv.metrado_vnrgis, 'excluidos': inv.excluidos,
            'seds_terceros': inv.seds_terceros, 'anio_fijacion': inv.anio_fijacion, 'md_diagrama': inv.md_diagrama,
            'zonas_monumentales': inv.zonas_monumentales, 'vias': inv.vias, 'vias_sin_ancho': inv.vias_sin_ancho,
            'suministros_nc': inv.suministros_nc, 'anexos': inv.anexos, 'campos': list(campos),
            'elementos': [[getattr(e, c) if c != 'geometria' else [list(p) for p in e.geometria] for c in campos]
                          for e in inv.elementos]}


def de_dict(d: Mapping) -> InventarioExpediente:
    if d.get('esquema') != ESQUEMA:
        raise ValueError(f'el inventario del expediente no es {ESQUEMA}')
    campos = d['campos']
    elementos = []
    for fila in d['elementos']:
        v = dict(zip(campos, fila))
        v['geometria'] = tuple(tuple(p) for p in v.get('geometria') or ())
        elementos.append(ElementoVnr(**v))
    return InventarioExpediente(d['huella'], d.get('via', ''), tuple(elementos), list(d.get('huecos') or []),
                                d.get('tablas') or {}, d.get('no_leidas') or {}, d.get('tablas_red') or {},
                                d.get('tablas_param') or {}, d.get('codigos') or {}, d.get('subcomponentes') or {},
                                d.get('sistemas') or {}, d.get('metrado_vnrgis') or {}, d.get('excluidos') or {},
                                d.get('huella_bak', ''), seds_terceros=list(d.get('seds_terceros') or []),
                                anio_fijacion=d.get('anio_fijacion'), md_diagrama=dict(d.get('md_diagrama') or {}),
                                zonas_monumentales=list(d.get('zonas_monumentales') or []),
                                vias=list(d.get('vias') or []), vias_sin_ancho=int(d.get('vias_sin_ancho') or 0),
                                suministros_nc=list(d.get('suministros_nc') or []),
                                anexos=dict(d.get('anexos') or {}))


def guardar_en_espacio(raiz: Path | str, inv: InventarioExpediente) -> Path:
    """108:RF-71: el inventario del expediente queda en el espacio para el estudio VNR y el VAD."""
    from ...dominio.util import publicar_duradero

    from ...aplicacion import fuentes_empresa
    from ...dominio.util import write_json_atomic

    ruta = Path(raiz) / EXPEDIENTE_VNR
    publicar_duradero(ruta, json.dumps(a_dict(inv), ensure_ascii=False))
    # La pestaña no abre un inventario de cientos de MB: lo que necesita del expediente va al índice de la red.
    red = fuentes_empresa.red_del_espacio(raiz) or {'fuente': 'vnr', 'empresa': '', 'alimentadores': []}
    red['expediente'] = {'ruta': EXPEDIENTE_VNR.as_posix(), 'huella': inv.huella, 'via': inv.via,
                         'elementos': len(inv.elementos)}
    red['sectores'] = sorted(set(red.get('sectores') or []) | set(inv.sectores()))
    write_json_atomic(Path(raiz) / fuentes_empresa.RED_DEL_ESPACIO, red)
    return ruta


#: 108:RF-78: donde el VAD lee el inventario (``aplicacion.vad.procedimiento.INVENTARIO_VNR``, contrato
#: ``inventario_vnr_v1``).
INVENTARIO_PARA_VAD = Path('derivados') / 'vnr' / 'inventario_vnr.json'
CONTRATO_VAD = 'inventario_vnr_v1'


def _traza(e: ElementoVnr) -> dict | None:
    if len(e.geometria) >= 2:
        return {'tipo': 'LineString', 'coordenadas': [[float(p[0]), float(p[1])] for p in e.geometria]}
    if e.x is not None and e.y is not None:
        return {'tipo': 'Point', 'coordenadas': [float(e.x), float(e.y)]}
    return None


#: 108:RF-152: el nivel del VAD de cada grupo del Anexo 2 (TdR 8.2 a 8.4: MT, SED y BT; las conexiones van aparte).
NIVEL_DEL_GRUPO = {'1': 'MT', '2': 'SED', '3': 'BT', '4': 'conexiones'}


def vnr_por_nivel(resultado: ResultadoVnr, anexo2: Mapping) -> dict[str, float]:
    """108:RF-152: el VNR valorado de un resultado por nivel del VAD (MT, SED, BT y conexiones), con el grupo del
    Anexo 2 de cada partida, el mismo con que se arma su fila del formato (108:RF-150). Solo suma lo que tiene costo:
    con huecos, el resultado no tiene total y el VAD no lo toma."""
    from ...aplicacion.vad.vnr_guia import fila_del_anexo2

    grupos: dict[tuple[str, str, str], str] = {}
    salida: dict[str, float] = {}
    for x in resultado.lineas:
        if x.subtotal is None:
            continue
        clave = (x.item.fila_como or x.item.codigo, x.item.subfamilia, x.item.item)    # 108:RF-156
        if clave not in grupos:
            fila = fila_del_anexo2(clave[0], anexo2, clave[1], clave[2])
            grupos[clave] = NIVEL_DEL_GRUPO.get(fila[0], f'grupo {fila[0]}') if fila else 'sin grupo'
        salida[grupos[clave]] = salida.get(grupos[clave], 0.0) + x.subtotal
    return dict(sorted(salida.items()))


def inventario_para_vad(inv: InventarioExpediente, *, vnr_total: float, moneda: str,
                        por_nivel: Mapping[str, Mapping[str, float]] | None = None,
                        sin_costo_sicodi: list[dict] | None = None) -> dict:
    """108:RF-78: el inventario del expediente en el contrato que lee el VAD (``inventario_vnr_v1``, 108:RF-47).

    La tarjeta del VNR guardaba ``expediente_vnr_v1`` y la del VAD leía ``inventario_vnr_v1``: escritas a la vez el
    2026-12-06, ninguna escribía lo que la otra leía, y el VAD nunca veía el expediente. Cada elemento va con su sistema,
    su sector típico, su código VNR, su cantidad, su unidad y su traza (los tramos con su LineString real); el VNR de
    referencia es el del estudio. Un tramo sin traza no se inventa: queda fuera y se cuenta en ``huecos``; tampoco un
    elemento sin código VNR (108:RF-160).
    """
    por_sistema: dict[str, list[dict]] = {}
    sin_traza: dict[str, int] = {}
    sin_codigo: dict[str, int] = {}
    for e in inv.elementos:
        if not str(e.codigo or '').strip():
            # 108:RF-160: sin código VNR no hay costo, y el VAD no lo inventa. Web de prueba, 2026-12-09: 9 147 tramos
            # BT sin código pasaban con «codigo_vnr» vacío y el VAD no se armaba.
            sin_codigo[e.sistema] = sin_codigo.get(e.sistema, 0) + 1
            continue
        traza = _traza(e)
        if e.elemento in ('tramo_mt', 'tramo_bt') and (traza is None or traza['tipo'] != 'LineString'):
            sin_traza[e.sistema] = sin_traza.get(e.sistema, 0) + 1
            continue
        fila = {'elemento': e.elemento, 'codigo_vnr': e.codigo, 'cantidad': float(e.cantidad), 'unidad': e.unidad,
                'tension': e.tension, 'origen': {'tabla': e.tabla, 'fila': e.fila}}
        if traza is not None:
            fila['traza'] = traza
        por_sistema.setdefault(e.sistema, []).append(fila)
    sistemas = []
    huecos = list(inv.huecos)
    for codigo in sorted(por_sistema):
        sector = str((inv.sistemas.get(codigo) or {}).get('sector') or '')
        if not sector:
            huecos.append(f'{codigo}: el expediente no le da sector típico; no pasa al VAD')
            continue
        sistemas.append({'sistema': codigo, 'nombre': str((inv.sistemas.get(codigo) or {}).get('nombre') or ''),
                         'sector_tipico': sector, 'elementos': por_sistema[codigo]})
    huecos += [f'{s}: {n} tramos sin traza no pasan al VAD' for s, n in sorted(sin_traza.items())]
    huecos += [f'{s}: {n} elementos sin código VNR en el expediente no pasan al VAD (108:RF-160)'
               for s, n in sorted(sin_codigo.items())]
    vnr: dict = {'total': float(vnr_total), 'moneda': moneda}
    if por_nivel:        # 108:RF-152: el VNR de cada sistema (su total, 108:RF-47) y por nivel, el que el VAD anualiza
        vnr['por_sistema'] = {str(s): float(sum(d.values())) for s, d in sorted(por_nivel.items())}
        vnr['por_nivel'] = {str(s): {k: float(v) for k, v in d.items()} for s, d in sorted(por_nivel.items())}
    if sin_costo_sicodi:  # 108:RF-158: el VNR lleva partidas sin costo en el SICODI vigente, medidas y declaradas
        vnr['sin_costo_sicodi'] = list(sin_costo_sicodi)
    return {'contrato': CONTRATO_VAD, 'expediente': {'huella': inv.huella, 'via': inv.via},
            'sistemas': sistemas, 'vnr': vnr, 'huecos': huecos}


def guardar_para_vad(raiz: Path | str, inv: InventarioExpediente, *, vnr_total: float, moneda: str,
                     por_nivel: Mapping[str, Mapping[str, float]] | None = None,
                     sin_costo_sicodi: list[dict] | None = None) -> Path:
    """108:RF-78, RF-152: deja en el espacio el inventario que lee el VAD, con el VNR de cada sistema por nivel y, si
    las hay, las partidas sin costo en el SICODI vigente que su VNR declara (108:RF-158)."""
    from ...dominio.util import publicar_duradero

    ruta = Path(raiz) / INVENTARIO_PARA_VAD
    publicar_duradero(ruta, json.dumps(inventario_para_vad(inv, vnr_total=vnr_total, moneda=moneda,
                                                           por_nivel=por_nivel, sin_costo_sicodi=sin_costo_sicodi),
                                       ensure_ascii=False))
    return ruta


def del_espacio(raiz: Path | str) -> InventarioExpediente | None:
    ruta = Path(raiz) / EXPEDIENTE_VNR
    if not ruta.is_file():
        return None
    return de_dict(json.loads(ruta.read_text(encoding='utf-8')))

"""Armado del expediente del PIT de punta a punta, también desde la web (107-P10c; RF-1 a RF-9, RF-13, RF-14).

Une lo que ya existe, en este orden:
1. el ámbito del área (``ambito.reunir``) y su red (``red_area``);
2. el diagnóstico (``diagnostico``);
3. las alternativas, si las hay, con sus costos (``alternativas.evaluar``) y el programa de la elegida (``programa``);
4. los cuadros (``cuadros``);
5. F-001 a F-003 desde la red (``llenado`` y ``formatos_red``); la demanda F-101 a F-124 (``demanda_expediente``,
   107:RF-82), el F-208 de la estadística de fallas del área (107:RF-76) y el unifilar F-212 (107:RF-75);
6. el libro de Información General, el «F-000» (``expediente.escribir_informacion_general``), y los demás libros
   oficiales con su versión impresa y su enlace (``libros.escribir_libros``, 107:RF-110, RF-111);
7. la emisión (``expediente.emitir``) y, con ``organizacion``, la versión impresa por volúmenes y foliada
   (``imprimible.imprimir_expediente``, 107:RF-112).
No inventa ningún dato que falte: lo nombra.

**Alternativas** (aclaración de 107:RF-5): un JSON del espacio de trabajo,
``{"alternativas": [{"nombre": str, "cambios": [cambio, …]}, …]}``. Cada cambio lleva:

- ``accion``: ``alta`` o ``baja``;
- ``elemento``: en un alta, el elemento nuevo como en el libro de la red (objeto con ``id`` y ``tipo``); en una baja,
  el ``id`` del que sale;
- ``costo`` (solo en un alta): ``codigo``, ``cantidad`` (número > 0) y ``unidad`` del módulo estándar;
- ``anio`` (entero), ``titular``, ``instalacion`` y ``descripcion`` (texto).

Del mismo JSON sale el programa de la alternativa elegida, sin un segundo fichero. Un JSON mal formado es un error que
nombra el campo (``alternativas[0].cambios[1].costo.cantidad``).

**Costos** (``pit.costos`` del perfil): por ámbito (``transmision``), una lista de fuentes con su vigencia, según la regla
de los ficheros reemplazables por periodo, nunca con una versión fija. Cada fuente lleva:

- ``lector``: ``modulos_transmision`` o ``sicodi``;
- ``fichero``: ruta relativa al espacio de trabajo;
- ``sha256``, ``vigencia_desde`` y, si la tiene, ``vigencia_hasta``;
- ``resolucion``, ``anio``, ``moneda``, ``url`` y ``fecha_descarga``;
- para los módulos, ``columnas`` y, si hace falta, ``hoja`` y ``unidad``.

Vale la vigente en la fecha de apertura. Sin una vigente, la comparación queda como hueco nombrado.

**Sin alternativas** (o sin costos), el expediente es de diagnóstico: ``emitir`` lo rotula «DE DIAGNÓSTICO, no
presentable a Osinergmin» y nunca lo da por completo.
"""
from __future__ import annotations

import hashlib
import json
import os
import threading
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict
from pathlib import Path
from typing import Any

from ...aplicacion.costos_fuentes import CostosError, TablaCostos, leer_modulos_transmision, leer_sicodi
from ...aplicacion.modulos_estandar import catalogo_desde_perfil
from ...dominio.pit.reserva import evaluar_reserva
from ...dominio.registro_normativo import RegistroError, RegistroNormativo
from ...dominio.util import publicar_duradero
from ...dominio.pit import PitError
from .alternativas import evaluar, factores_de_carga, inversion_de_cambios
from .capacidad_set import leer_f202
from .carga_sets import alimentadores_declarados, carga_de_las_sets, criterio_no_coincidente, transformadores_excedidos
from .demanda_expediente import fuentes_de_demanda
from .demanda_norma import obras_fuera_de_concesion
from .formatos_obras import fuente_ser
from ...dominio.pit.f208 import CODIGO as F208
from ...dominio.pit.norma import factor_potencia, q_con_factor
from ...dominio.pit.ambito import areas_del_perfil, reunir
from .comparacion_planes import cambios_del_programa, comparacion_de_planes
from .cuadros import celdas_de_cuadros, definiciones, formatos_aplicables
from .diagnostico import agregar_demanda, anotar_no_coincidente, diagnosticar, limites_de_tension, limites_del_estudio
from .expediente import F000, SIN_ALTERNATIVAS, abrir, emitir, escribir_informacion_general, filas_del_programa
from .estudio_tarifas import estudiar_tarifas
from .formatos_inversion import fuente_inversion
from .formatos_tarifas import FUENTE as FUENTE_TARIFAS
from .imprimible import imprimir_expediente, organizacion_propuesta
from .libros import aplicar_decimales, escribir_libros
from .llenado import formatos_en_blanco, llenar_formatos, llenar_formatos_de_tarifas
from .motores import RepartoN1, procesos_del_n1
from .planeamiento import capacidad_optima_set, seccion_optima, validar_modulo_minimo
from .vinculos_formatos import vinculos_del_expediente
from .plantillas import cargar_mapeo
from .precios_barra import precios_del_estudio
from ...aplicacion.pit.sitio_set import leer_carga_ubicada
from .reserva_transformadores import calcular_reserva, tablas_calculadas
from .red_partida import pendientes_de as pendientes_de_partida, preparar as preparar_partida
from ...dominio.pit.programa import programar
from ...aplicacion.pit.red_area import desde_ambito, leer_libro_red

__all__ = ['LECTORES_DE_COSTOS', 'VARIABLE_FUENTES_NORMATIVAS', 'armar_expediente', 'carpeta_de_fuentes',
           'fallas_del_area', 'leer_alternativas', 'tablas_de_costos', 'tablas_declaradas', 'unifilar_del_expediente']
#: El formato que se entrega como dibujo (DXF y PDF), no por su plantilla.
FORMATO_UNIFILAR = 'F-212'

#: Lectores de una fuente de costos de ``pit.costos``.
LECTORES_DE_COSTOS = ('modulos_transmision', 'sicodi')
_ACCIONES = ('alta', 'baja')
#: La carpeta de fuentes normativas de la máquina (los libros oficiales con su SHA256SUMS.txt): la lee la web y la
#: comprueba el doctor. No va en el perfil, que es de la empresa; fijarla desde la web es de 107-P10d.
VARIABLE_FUENTES_NORMATIVAS = 'CSG_FUENTES_NORMATIVAS'
#: La lectura de la resolución de Precios en Barra que usa el estudio (107:RF-83), en la carpeta del expediente.
PRECIOS_EN_BARRA = 'precios_en_barra.json'


def carpeta_de_fuentes(entorno: Mapping[str, str] | None = None) -> Path | None:
    """La carpeta de ``CSG_FUENTES_NORMATIVAS``, o ``None`` si no está puesta."""
    valor = str((os.environ if entorno is None else entorno).get(VARIABLE_FUENTES_NORMATIVAS) or '').strip()
    return Path(valor) if valor else None


def _texto(c: Mapping[str, Any], campo: str, donde: str) -> str:
    v = c.get(campo)
    if not isinstance(v, str) or not v.strip():
        raise PitError(f'{donde}.{campo}: falta o no es un texto')
    return v


def leer_alternativas(datos: Any) -> list[dict[str, Any]]:
    """Las alternativas del JSON del espacio, validadas campo a campo; la primera falta es un error que la nombra."""
    lista = datos.get('alternativas') if isinstance(datos, Mapping) else None
    if not isinstance(lista, list) or not lista:
        raise PitError('alternativas: falta la lista «alternativas» (al menos una)')
    nombres, salida = set(), []
    for i, a in enumerate(lista):
        donde = f'alternativas[{i}]'
        if not isinstance(a, Mapping):
            raise PitError(f'{donde}: tiene que ser un objeto')
        nombre = _texto(a, 'nombre', donde)
        if nombre in nombres:
            raise PitError(f'{donde}.nombre: «{nombre}» está repetido')
        nombres.add(nombre)
        cambios = a.get('cambios')
        if not isinstance(cambios, list) or not cambios:
            raise PitError(f'{donde}.cambios: falta la lista de cambios (al menos uno)')
        validos = []
        for j, c in enumerate(cambios):
            dc = f'{donde}.cambios[{j}]'
            if not isinstance(c, Mapping):
                raise PitError(f'{dc}: tiene que ser un objeto')
            accion = c.get('accion')
            if accion not in _ACCIONES:
                raise PitError(f'{dc}.accion: tiene que ser una de {list(_ACCIONES)}, no {accion!r}')
            elemento = c.get('elemento')
            if accion == 'alta':
                if not isinstance(elemento, Mapping):
                    raise PitError(f'{dc}.elemento: un alta trae el elemento nuevo (objeto con «id» y «tipo»)')
                _texto(elemento, 'id', f'{dc}.elemento')
                _texto(elemento, 'tipo', f'{dc}.elemento')
                costo = c.get('costo')
                if not isinstance(costo, Mapping):
                    raise PitError(f'{dc}.costo: un alta trae su costo (código, cantidad y unidad)')
                _texto(costo, 'codigo', f'{dc}.costo')
                _texto(costo, 'unidad', f'{dc}.costo')
                cantidad = costo.get('cantidad')
                if isinstance(cantidad, bool) or not isinstance(cantidad, (int, float)) or cantidad <= 0:
                    raise PitError(f'{dc}.costo.cantidad: tiene que ser un número mayor que cero')
            elif not isinstance(elemento, str) or not elemento.strip():
                raise PitError(f'{dc}.elemento: una baja trae el «id» del elemento que sale')
            anio = c.get('anio')
            if isinstance(anio, bool) or not isinstance(anio, int):
                raise PitError(f'{dc}.anio: tiene que ser un año entero')
            for campo in ('titular', 'instalacion', 'descripcion'):
                _texto(c, campo, dc)
            validos.append(dict(c))
        salida.append({'nombre': nombre, 'cambios': validos})
    return salida


def _vigente(fuente: Mapping[str, Any], fecha: str) -> bool:
    desde, hasta = str(fuente.get('vigencia_desde') or ''), fuente.get('vigencia_hasta')
    return bool(desde) and desde <= fecha and (not hasta or fecha <= str(hasta))


def fuente_vigente(fuentes: Any, fecha: str) -> Mapping[str, Any] | None:
    """La fuente de costos de un ámbito vigente en ``fecha``: la de vigencia más reciente; ninguna si no hay. La usan
    ``tablas_declaradas`` y las hojas de la fuente de módulos del expediente (107:RF-199)."""
    vigentes = [f for f in (fuentes or ()) if isinstance(f, Mapping) and _vigente(f, fecha)]
    return max(vigentes, key=lambda x: str(x.get('vigencia_desde'))) if vigentes else None


def tablas_de_costos(perfil: Mapping[str, Any], raiz: Path, fecha: str) -> tuple[dict[str, TablaCostos], list[str]]:
    """Las tablas de costos vigentes en ``fecha`` (``pit.costos``), cada fichero comprobado por su sha256 antes de
    leerlo, y lo que falta como pendiente nombrado."""
    declaradas = ((perfil.get('pit') or {}).get('costos') or {}) if isinstance(perfil, Mapping) else {}
    if not declaradas:
        return {}, ['sin pit.costos en el perfil: no hay costos con que comparar las alternativas']
    return tablas_declaradas(declaradas, raiz, fecha, donde='pit.costos')


def tablas_declaradas(declaradas: Mapping[str, Any], raiz: Path, fecha: str, *, donde: str
                      ) -> tuple[dict[str, TablaCostos], list[str]]:
    """Las tablas vigentes en ``fecha`` de una declaración de fuentes de costo por ámbito, con la forma de ``pit.costos``
    (lector, fichero del espacio, sha256, vigencia, resolución, año, moneda, URL y fecha de descarga). La usan el PIT y
    los costos oficiales de la escalera (``escalera.costos``, 072:RF-46): un solo lector, por huella y vigencia."""
    tablas, pendientes = {}, []
    for ambito, fuentes in sorted(declaradas.items()):
        f = fuente_vigente(fuentes, fecha)
        if f is None:
            pendientes.append(f'{donde}.{ambito}: ninguna fuente vigente el {fecha}')
            continue
        aqui = f'{donde}.{ambito}'
        if f.get('lector') not in LECTORES_DE_COSTOS:
            raise PitError(f'{aqui}.lector: tiene que ser uno de {list(LECTORES_DE_COSTOS)}')
        ruta = (Path(raiz) / str(f.get('fichero') or '')).resolve()
        if not f.get('fichero') or not ruta.is_relative_to(Path(raiz).resolve()) or not ruta.is_file():
            raise PitError(f'{aqui}.fichero: {f.get("fichero")!r} no es un fichero del espacio de trabajo')
        real = hashlib.sha256(ruta.read_bytes()).hexdigest()
        if real != str(f.get('sha256') or '').lower():
            raise PitError(f'{aqui}: {ruta.name} tiene sha256 {real} y el perfil declara {f.get("sha256")!r}; '
                           'no se lee')
        comunes = {k: f.get(k) for k in ('resolucion', 'anio', 'moneda', 'url', 'fecha_descarga')}
        try:
            if f['lector'] == 'sicodi':
                tablas[ambito] = leer_sicodi(ruta, **comunes)
            else:
                tablas[ambito] = leer_modulos_transmision(ruta, columnas=f.get('columnas') or {}, hoja=f.get('hoja'),
                                                          unidad=f.get('unidad'), **comunes)
        except (CostosError, TypeError) as exc:
            raise PitError(f'{aqui}: {exc}') from exc
    return tablas, pendientes


def _para_programa(c: Mapping[str, Any]) -> dict[str, Any]:
    e = c['elemento']
    return {'accion': c['accion'], 'elemento': e['id'] if isinstance(e, Mapping) else e,
            'tipo': e.get('tipo', '') if isinstance(e, Mapping) else '', 'anio': c['anio'], 'titular': c['titular'],
            'instalacion': c['instalacion'], 'descripcion': c['descripcion']}


def _energia_proyectada(area: Any, filas: Sequence[Mapping[str, Any]]) -> dict[int, float] | None:
    """MWh por año de los alimentadores del área, si las filas de la proyección traen ``energia_kwh``: con ella el
    factor de carga sale de la proyección (art. 21.3). Un año con alguna fila sin energía no se suma a medias."""
    alims = {a for lista in area.set_alimentadores.values() for a in lista}
    por_anio: dict[int, float | None] = {}
    for f in filas:
        if str(f.get('alimentador')) not in alims:
            continue
        anio = int(f['anio_calendario'])
        e = f.get('energia_kwh')
        actual = por_anio.get(anio, 0.0)
        por_anio[anio] = None if e in (None, '') or actual is None else actual + float(e) / 1000
    completos = {a: v for a, v in por_anio.items() if v is not None}
    return completos or None


def _energia_del_f119(raiz: Path) -> dict[int, float] | None:
    """107:RF-295: con la demanda del F-100, su energía es la del F-119 del mismo libro (art. 21.3)."""
    from .procedimiento import energia_del_f100, libro_f100

    libro = libro_f100(raiz)
    return (energia_del_f100(libro['ruta']) or None) if libro and not libro.get('error') else None


def fallas_del_area(raiz: Path, perfil: Mapping[str, Any], area: str) -> dict[str, Any] | None:
    """La estadística de fallas del área para el F-208 (107:RF-76): el JSON del espacio que declara
    ``pit.areas[].fallas`` (``interrupciones``, ``indices`` y ``barras``, como ``f208.celdas_f208``), con su huella; o
    ``None`` si el área no la declara."""
    cruda = next((a for a in ((perfil.get('pit') or {}).get('areas') or ())
                  if isinstance(a, Mapping) and str(a.get('codigo')) == area), {})
    valor = cruda.get('fallas')
    if not valor:
        return None
    ruta = (Path(raiz) / str(valor)).resolve()
    if not ruta.is_relative_to(Path(raiz).resolve()) or not ruta.is_file():
        raise PitError(f'pit.areas[{area}].fallas: {valor!r} no es un fichero del espacio de trabajo')
    try:
        datos = json.loads(ruta.read_text(encoding='utf-8'))
    except (OSError, json.JSONDecodeError) as exc:
        raise PitError(f'pit.areas[{area}].fallas: {ruta.name} no es un JSON ({exc})') from None
    if not isinstance(datos, Mapping):
        raise PitError(f'pit.areas[{area}].fallas: {ruta.name} tiene que traer interrupciones, indices y barras')
    return {**{k: list(datos.get(k) or ()) for k in ('interrupciones', 'indices', 'barras')},
            'fuente': {'nombre': ruta.name, 'huella': hashlib.sha256(ruta.read_bytes()).hexdigest()}}


def _json_del_area(raiz: Path, perfil: Mapping[str, Any], area: str, clave: str) -> tuple[Any, Path] | None:
    """El JSON del espacio que declara ``pit.areas[].<clave>`` con su ruta, o ``None`` si el área no lo declara. Un
    fichero fuera del espacio o que no es JSON es un ``PitError`` que nombra la clave."""
    cruda = next((a for a in ((perfil.get('pit') or {}).get('areas') or ())
                  if isinstance(a, Mapping) and str(a.get('codigo')) == area), {})
    valor = cruda.get(clave)
    if not valor:
        return None
    ruta = (Path(raiz) / str(valor)).resolve()
    if not ruta.is_relative_to(Path(raiz).resolve()) or not ruta.is_file():
        raise PitError(f'pit.areas[{area}].{clave}: {valor!r} no es un fichero del espacio de trabajo')
    try:
        return json.loads(ruta.read_text(encoding='utf-8')), ruta
    except (OSError, json.JSONDecodeError) as exc:
        raise PitError(f'pit.areas[{area}].{clave}: {ruta.name} no es un JSON ({exc})') from None


def _programa_de(registro: RegistroNormativo, perfil: Mapping[str, Any], raiz: Path, area: Any, elegida: Mapping[str, Any],
                 comparacion: Any, tablas: Mapping[str, Any], fecha: str) -> tuple[Any, list[dict[str, Any]], list[str]]:
    """(programa, celdas de los cuadros, pendientes) de la alternativa elegida, del operador o del estudio por años."""
    cambios = cambios_del_programa(elegida['cambios'])
    # 107:RF-89 (num. 6.2.7): una obra fuera del área de concesión necesita el documento de la entidad que la promueve; sin
    # él se nombra como no admisible.
    cruda = next((a for a in (perfil.get('pit') or {}).get('areas') or () if str(a.get('codigo')) == str(area.codigo)), {})
    conc = obras_fuera_de_concesion(registro, cambios, cruda.get('concesion'), raiz, fecha)
    pendientes = [f'concesión: {conc["hueco"]}'] if conc['hueco'] else []
    pendientes += [f'concesión: {o["id"]} {o["motivo"]}' for o in conc['no_admisibles']]
    if conc['sin_coordenadas']:
        pendientes.append(f'concesión: sin coordenadas, no se ubican {conc["sin_coordenadas"]}')
    programa = programar(area, [_para_programa(c) for c in cambios])
    pendientes += _modulo_minimo(registro, cambios, tablas, fecha)
    return (programa, celdas_de_cuadros(definiciones(registro), filas_del_programa(programa, comparacion, str(elegida['nombre']))),
            pendientes)


def _modulo_minimo(registro: RegistroNormativo, cambios: Sequence[Mapping[str, Any]], tablas: Mapping[str, Any],
                   fecha: str) -> list[str]:
    """107:RF-152 (num. 11.6): las altas de la elegida que no son al menos un Módulo Estándar de la tabla vigente,
    como pendientes del armado. Antes el programa admitía cualquier código y el componente menor que un módulo llegaba
    al expediente sin que nadie lo dijera."""
    codigos = sorted(set().union(*(t.modulos() for t in tablas.values() if hasattr(t, 'modulos'))))
    con_codigo = [{**c, 'codigo_modulo': c.get('codigo_modulo') or (c.get('costo') or {}).get('codigo')}
                  for c in cambios]
    try:
        v = validar_modulo_minimo(registro, con_codigo, codigos, fecha)
    except PitError as exc:
        return [f'módulo mínimo: {exc}']
    return [f'módulo mínimo: {r["id"]}: {r["motivo"]}' for r in v['rechazados']]


def _dimensionamiento(registro: RegistroNormativo, declarados: Mapping[str, Any] | None, fecha: str
                      ) -> tuple[dict[str, Any] | None, list[str]]:
    """107:RF-154, RF-155 (num. 12.1.8.b y e): el F-201 (capacidad óptima de la SET urbana por zona) y el F-207
    (sección óptima de la línea) calculados con ``planeamiento`` desde los datos que el área declara en
    ``dimensionamiento`` de su JSON ``ser``, cuando no trae ya el resultado. Sin esos datos, el formato sigue saliendo
    con su causa: no se supone ningún módulo ni ninguna demanda."""
    if not declarados:
        return declarados, []
    salida, pendientes = dict(declarados), []
    datos = declarados.get('dimensionamiento') or {}
    if salida.get('F-201') is None:
        zonas = datos.get('F-201') or {}
        try:
            optimas = {z: capacidad_optima_set(registro, d['modulos'], {int(a): float(m) for a, m in
                                                                         d['demanda_mva'].items()}, fecha)
                       for z, d in sorted(zonas.items())}
        except (PitError, KeyError, TypeError, ValueError) as exc:
            optimas = {}
            pendientes.append(f'F-201: la capacidad óptima de la SET no se calcula ({exc})')
        if optimas:
            salida['F-201'] = {'optimas': optimas, 'criterios': (datos.get('F-201_criterios') or {}),
                               'metodologia': datos.get('metodologia')}
        elif not zonas:
            pendientes.append('F-201: el área no declara los módulos de transformación ni la demanda de la SET '
                              '(dimensionamiento.F-201): sale con su causa')
    if salida.get('F-207') is None:
        linea = datos.get('F-207')
        if not linea:
            pendientes.append('F-207: el área no declara los módulos, la demanda ni la longitud de la línea '
                              '(dimensionamiento.F-207): sale con su causa')
        else:
            try:
                sec = seccion_optima(registro, linea['modulos'], [float(x) for x in linea['demanda_mw']],
                                     float(linea['longitud_km']), float(linea['kv']), float(linea['precio_energia']),
                                     float(linea['factor_carga']), fp=linea.get('fp'), fecha=fecha)
                salida['F-207'] = {'proyecto': linea.get('proyecto'), 'seccion': sec}
            except (PitError, KeyError, TypeError, ValueError) as exc:
                pendientes.append(f'F-207: la sección óptima no se calcula ({exc})')
    return salida, pendientes


def _carga_de_las_sets(registro: RegistroNormativo, red: Any, declarados: Mapping[str, Any] | None,
                       demanda: Sequence[Mapping[str, Any]], *, anio_0: int, aprobadas: Sequence[Mapping[str, Any]],
                       plan: Sequence[Mapping[str, Any]], hasta: int, fecha: str) -> tuple[dict[str, Any] | None, list[str]]:
    """107:RF-354 a RF-363: el F-202 (la red con lo ya aprobado), el F-203 (además, las obras del plan elegido) y el F-204
    (con los alimentadores que el área declara), cuando el área no trae ya su resultado."""
    salida, pendientes = dict(declarados or {}), []
    if not demanda:
        return declarados, ['F-202, F-203 y F-204: sin la demanda no coincidente por barra (F-120) no se calcula la carga de '
                            'cada SET']
    for codigo, cambios in (('F-202', aprobadas), ('F-203', [*aprobadas, *plan])):
        if salida.get(codigo) is None:
            try:
                salida[codigo] = carga_de_las_sets(registro, red, demanda, anio_0=anio_0, cambios=cambios, fecha=fecha)
            except PitError as exc:
                pendientes.append(f'{codigo}: {exc}')
    # 107:RF-361: el flujo del estudio lleva la demanda coincidente; los transformadores se juzgan con la no coincidente.
    pendientes += [f'{x["set"]}: {x["trafo"]} llega a {x["factor"]:.2f} de su potencia con la demanda no coincidente en '
                   f'{", ".join(map(str, x["anios"]))}: el plan elegido no lo resuelve (num. 11.5 y 12.1.6)'
                   for x in transformadores_excedidos(registro, (salida.get('F-203') or {}).get('cargabilidad') or (), anio_0,
                                                      hasta, fecha)]
    if salida.get('F-204') is None:
        if not salida.get('alimentadores'):
            pendientes.append('F-204: el área no declara los alimentadores de media tensión de cada SET ni su capacidad '
                              '(«alimentadores» de su JSON «ser»: set, kv, capacidad_mw y existentes)')
        else:
            try:
                salida['F-204'] = alimentadores_declarados(registro, demanda, salida['alimentadores'], fecha)
            except PitError as exc:
                pendientes.append(f'F-204: {exc}')
    return salida, pendientes


#: 107:RF-16: lo que la evaluación de la reserva deja en la carpeta del expediente.
RESERVA = 'reserva.json'
TABLAS_RESERVA = 'tablas_reserva.xlsx'


def _tablas_de_la_reserva(destino: Path, registro: RegistroNormativo, fecha: str, declaradas: Mapping[str, Any],
                          evaluacion: Mapping[str, Any]) -> tuple[Path, list[str]]:
    """Las Tablas 1 a 3 del procedimiento de la reserva, con las columnas del registro (``pit.reserva.formato``), las
    filas que declara el área y una hoja con la evaluación de cada ubicación. Lo que el área no declara sale vacío y
    se nombra; sin la regla del formato, la tabla no se escribe y se dice."""
    from openpyxl import Workbook
    from openpyxl.styles import Font

    libro, pendientes = Workbook(), []
    libro.remove(libro.active)
    for n in (1, 2, 3):
        clave = f'pit.reserva.formato.tabla_{n}'
        try:
            forma = registro.regla(clave, fecha).regla.valor
        except RegistroError:
            pendientes.append(f'reserva: falta la regla {clave} en el registro normativo: la Tabla {n} no se escribe')
            continue
        hoja = libro.create_sheet(f'Tabla {n}')
        filas = declaradas.get(f'tabla_{n}')
        if n == 3:
            hoja.append(['Ítem', 'Opciones', 'Selección'])
            for it in forma.get('items') or ():
                hoja.append([it.get('item'), ', '.join(map(str, it.get('opciones') or ())),
                             (filas or {}).get(it.get('item')) if isinstance(filas, Mapping) else None])
        else:
            columnas = list(forma.get('columnas') or ())
            hoja.append(columnas)
            for f in filas or ():
                hoja.append([f.get(c) for c in columnas] if isinstance(f, Mapping) else [])
        if not filas:
            pendientes.append(f'reserva: el área no declara las filas de la Tabla {n} (tablas.tabla_{n}): sale vacía')
        for celda in hoja[1]:
            celda.font = Font(bold=True)
    hoja = libro.create_sheet('Evaluación')
    columnas = ('subestacion', 'titular', 'capacidad_mva', 'inversion_usd', 'beneficio_vp_usd', 'bc', 'viable',
                'excluida', 'motivo')
    hoja.append(list(columnas))
    for c in evaluacion['candidatos']:
        hoja.append([c.get(k) for k in columnas])
    hoja.append([])
    elegidas = evaluacion.get('elegidas') or ([evaluacion['elegida']] if evaluacion.get('elegida') else [])
    for e in elegidas or [{}]:
        hoja.append(['elegida', e.get('subestacion') or 'ninguna', '; '.join(e.get('atiende') or ())])
    for celda in hoja[1]:
        celda.font = Font(bold=True)
    temporal = destino.with_name(destino.name + '.tmp')
    libro.save(temporal)
    temporal.replace(destino)
    return destino, pendientes


def _reserva_sobre_el_plan(area: Any, registro: RegistroNormativo, estudio: Mapping[str, Any], proyeccion: Sequence[Mapping[str, Any]],
                           energia_mwh: Any, perfil: Mapping[str, Any], raiz: Path, fecha: str, cancel: threading.Event | None,
                           ) -> Callable[[Mapping[str, Any]], dict[str, Any]]:
    """107:RF-313: el cálculo de la reserva con la red de cada año del plan elegido y el factor de carga del área."""
    def calcular(declarado: Mapping[str, Any]) -> dict[str, Any]:
        redes, demanda = estudio['plan']
        tablas = tablas_de_costos(perfil, raiz, fecha)[0]
        if not redes:
            raise PitError('reserva: el estudio por años no trae la red de ningún año')
        fc, aviso, falta = factores_de_carga(list(range(min(redes), max(redes) + 1)), demanda, area.factor_carga, energia_mwh)
        if falta:
            raise PitError(f'reserva: {falta}')
        with RepartoN1(procesos_del_n1(next(iter(redes.values()))), cancel) as reparto:
            r = calcular_reserva(declarado, area=area.codigo, redes=redes, demanda=demanda, factor_carga=fc,
                                 catalogo=catalogo_desde_perfil(perfil, tablas, 'pit'), tablas=tablas, registro=registro,
                                 fecha=fecha, repartir=reparto.repartir)
        r['avisos'] += [*([aviso] if aviso else []), *reparto.avisos]
        return r
    return calcular


def _reserva_del_expediente(carpeta: Path, raiz: Path, perfil: Mapping[str, Any], registro: RegistroNormativo,
                            area: str, red: Any, huella_red: str, anios: Sequence[int], fecha: str,
                            calcular: Callable[[Mapping[str, Any]], dict[str, Any]] | None = None) -> dict[str, Any]:
    """107:RF-16 (T24): la reserva compartida de transformadores del área (``reserva.evaluar_reserva``) dentro del
    expediente, con ``reserva.json`` y las Tablas 1 a 3 en su libro, los dos en la relación de sustento.

    La ENS evitada de cada ubicación posible es del modelo de confiabilidad y entra por el JSON que el área declara en
    ``pit.areas[].reserva`` (``fuente``, ``costo_racionamiento_usd_mwh``, ``tasa``, ``candidatos`` y ``tablas``); el
    área, los años y la huella de la red los pone el armado, para que la evaluación compruebe que la ENS evitada es de
    esta misma red. Con ``parametros`` y sin ``candidatos``, la calcula el conversor sobre la red del plan (``calcular``,
    107:RF-313 a RF-317). Un área sin transformadores no tiene reserva que evaluar; sin el JSON, se nombra lo que falta."""
    elementos = getattr(red, 'elementos', {}) or {}
    if not (elementos.get('trafo2') or elementos.get('trafo3')):
        return {'sustento': {}, 'pendientes': [], 'salidas': {}}
    try:
        leido = _json_del_area(raiz, perfil, area, 'reserva')
        if leido is None and (raiz / RESERVA_DECLARADA).is_file():
            leido = json.loads((raiz / RESERVA_DECLARADA).read_text(encoding='utf-8')), raiz / RESERVA_DECLARADA
    except (PitError, OSError, ValueError) as exc:
        return {'sustento': {}, 'pendientes': [f'reserva: {exc}'], 'salidas': {}}
    if leido is None:
        return {'sustento': {}, 'salidas': {}, 'pendientes': [
            f'pit.areas[{area}].reserva: el área no declara la ENS evitada de las ubicaciones posibles de la reserva '
            '(modelo de confiabilidad) ni los parámetros para calcularla: no se evalúa la reserva compartida']}
    datos, ruta = leido
    if not isinstance(datos, Mapping):
        return {'sustento': {}, 'salidas': {}, 'pendientes': [
            f'pit.areas[{area}].reserva: {ruta.name} tiene que traer fuente, candidatos y costo de racionamiento']}
    entrada = {**datos, 'nombre': area, 'red': {'area': area, 'anios': [int(a) for a in anios], 'huella': huella_red}}
    try:
        if datos.get('parametros') and not datos.get('candidatos'):
            if calcular is None:
                raise PitError('reserva: el expediente no trae el estudio por años; sin la red del plan no se calcula la PNS')
            evaluacion = calcular(datos)
            datos = {**datos, 'tablas': {**tablas_calculadas(evaluacion), **(datos.get('tablas') or {})}}
        else:
            evaluacion = evaluar_reserva(registro, entrada, fecha)
    except PitError as exc:
        return {'sustento': {}, 'pendientes': [str(exc)], 'salidas': {}}
    destino = carpeta / RESERVA
    publicar_duradero(destino, json.dumps({**evaluacion, 'entrada': {'nombre': ruta.name, 'huella': hashlib.sha256(
        ruta.read_bytes()).hexdigest()}}, ensure_ascii=False, indent=1, sort_keys=True, default=str) + '\n')
    libro, pendientes = _tablas_de_la_reserva(carpeta / TABLAS_RESERVA, registro, fecha, datos.get('tablas') or {},
                                             evaluacion)
    pendientes += [f'reserva: {a}' for a in evaluacion['avisos']]
    uso = 'reserva compartida de transformadores del área (procedimiento de la reserva, Tablas 1 a 3)'
    return {'pendientes': pendientes, 'salidas': {'reserva': destino, 'tablas_reserva': libro},
            'sustento': {RESERVA: {'descripcion': 'Evaluación de las ubicaciones posibles de la reserva: beneficio, '
                                                  'B/C y la elegida, con la huella de la ENS evitada', 'uso': uso},
                         TABLAS_RESERVA: {'descripcion': 'Tablas 1 a 3 de la reserva y la evaluación', 'uso': uso}}}


def unifilar_del_expediente(carpeta: Path, red: Any, alternativas: Sequence[Mapping[str, Any]], comparacion: Any,
                            demanda: Mapping[int, Mapping[str, tuple]], *, programa_de: str | None, anio_1: int,
                            area: str, perfil: Mapping[str, Any], motor: str,
                            partida: Sequence[Mapping[str, Any]] = (),
                            largo_plazo: Sequence[Mapping[str, Any]] = ()) -> dict[str, Any]:
    """El F-212 del expediente (107:RF-75): una hoja por alternativa completa en el año 10 y, de la elegida, los años 1,
    5, 10, 15, 20, 25 y 30, cada una con su flujo y las obras que ya entraron; un año sin demanda proyectada no se
    dibuja y se nombra. ``partida``: las obras ya aprobadas que entran después del año base, como en el estudio por años
    (107:RF-325). ``largo_plazo``: las obras indicativas de la elegida después del plan (107:RF-327). Devuelve el sustento de los ficheros y los pendientes."""
    from .alternativas import aplicar
    from .motores import ejecutar
    from .escalera import red_con_vinculantes
    from .unifilar import Hoja, anios_f212, generar, ingresos_de

    completas = {a.nombre for a in comparacion.alternativas if a.completa}
    hojas, pendientes = [], []
    for alt in alternativas:
        nombre = str(alt['nombre'])
        if nombre not in completas:
            continue
        todos = [*alt['cambios'], *(largo_plazo if nombre == programa_de else ())]
        ingresos, avisos = ingresos_de(todos)
        pendientes += [f'F-212 {nombre}: {a}' for a in avisos]
        for anio in anios_f212(anio_1, seleccionada=nombre == programa_de):
            cargas = demanda.get(anio)
            if not cargas:
                pendientes.append(f'F-212 {nombre}, año {anio}: sin demanda proyectada no hay flujo que dibujar')
                continue
            cambios = [c for c in todos if c.get('anio') is None or int(c['anio']) <= anio]
            red_anio = aplicar(red_con_vinculantes(red, partida, anio), cambios)
            flujo = ejecutar('flujo', red_anio, cargas, motor=motor)['resultado']
            hojas.append(Hoja(nombre, anio, red_anio, flujo, cargas,
                              {e: a for e, a in ingresos.items() if a <= anio}))
    if not hojas:
        return {'sustento': {}, 'pendientes': [*pendientes, 'F-212: ninguna alternativa completa con demanda en sus '
                                                            'años: no hay unifilar']}
    res = generar(carpeta, hojas, area=area, sistema=area, perfil=perfil)
    return {'sustento': dict(res.sustento), 'pendientes': [*pendientes, *(f'F-212: {a}' for a in res.avisos)]}


#: 107 T64: lo que el estudio por años deja en la carpeta del expediente.
ESTUDIO_POR_ANIOS = 'estudio_por_anios.json'
#: 107:RF-270: las obras de la red de partida y su contraste con el F-202.
RED_PARTIDA = 'red_partida.json'
#: 107:RF-286: las SED y las SET del área con su punto, que deja ``tools/pit_carga_ubicada.py`` en el espacio.
CARGA_UBICADA = Path('entradas_pit') / 'carga_ubicada.json'
#: 107:RF-314: la de la reserva, si el área no nombra otra en ``pit.areas[].reserva``.
RESERVA_DECLARADA = Path('entradas_pit') / 'reserva.json'
#: 107:RF-308: la declaración del plan vigente, si el área no nombra otra en ``pit.areas[].plan_vigente``.
PLAN_VIGENTE = Path('entradas_pit') / 'plan_vigente.json'
OBRAS_POR_ANIO = 'obras_por_anio.xlsx'
_COLUMNAS_OBRAS = ('obra', 'anio_entrada', 'caso', 'escenario', 'carpeta', 'retirada', 'definitiva')


def _libro_de_obras(destino: Path, filas: Sequence[Mapping[str, Any]], anios: Sequence[Mapping[str, Any]]) -> Path:
    """El libro de la tabla obra → año → caso y escenario, y una hoja con lo que cumple cada caso de cada año."""
    from openpyxl import Workbook
    from openpyxl.styles import Font

    libro = Workbook()
    hoja = libro.active
    hoja.title = 'Obras por año'
    hoja.append(list(_COLUMNAS_OBRAS))
    for f in filas:
        hoja.append([f.get(c) for c in _COLUMNAS_OBRAS])
    casos = libro.create_sheet('Casos por año')
    casos.append(['anio', 'carpeta', 'caso', 'obras', 'converge', 'cumple', 'demanda_mw'])
    for a in anios:
        for c in (a.get('casos') or {}).values():
            casos.append([a['anio'], a['carpeta'], c['caso'], ', '.join(c['obras']), c['converge'], c['cumple'],
                          c['demanda_mw']])
    for h in (hoja, casos):
        for celda in h[1]:
            celda.font = Font(bold=True)
        h.freeze_panes = 'A2'
    temporal = destino.with_name(destino.name + '.tmp')
    libro.save(temporal)
    temporal.replace(destino)
    return destino


def estudio_por_anios_del_expediente(carpeta: Path, area: Any, red: Any, proyeccion: Sequence[Mapping[str, Any]],
                                     anios: Sequence[int], limites: Mapping[str, Any], registro: RegistroNormativo,
                                     alternativas: Sequence[Mapping[str, Any]], tablas: Mapping[str, Any], *,
                                     cargas_nuevas: Sequence[Mapping[str, Any]] = (), tension: Any = None,
                                     fecha: str | None = None, motor: str = 'abierto', ubicacion: str = '',
                                     cancel: threading.Event | None = None, catalogo: Any = None,
                                     plan_aprobado: Mapping[str, Any] | None = None,
                                     bajas: Sequence[Mapping[str, Any]] = (),
                                     partida: Sequence[Mapping[str, Any]] = (),
                                     carga_ubicada: Mapping[str, Any] | None = None,
                                     on_progress: Callable[[str, int, int, int], None] | None = None,
                                     valoracion: Mapping[str, Any] | None = None,
                                     plan_vigente: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """107:RF-44 a RF-50 (107 T64): el PIT año a año dentro del expediente, con su resultado en
    ``estudio_por_anios.json`` y la tabla de obras en su libro, los dos en la relación de sustento. ``catalogo``,
    ``plan_aprobado`` y ``bajas`` van a ``por_anio.estudiar_por_anios`` (la escalera, las vinculantes y las bajas)."""
    from .planes import estudiar_planes, valorar_plan
    from .por_anio import estado_del_plan, estudiar_por_anios, obras_del_largo_plazo
    from .unifilar import anios_f212

    hechos: dict[str, Any] = {}
    demanda = agregar_demanda(area, red, proyeccion, factor_potencia=factor_potencia(registro))

    def valorar(e: Any, detalle: bool = False) -> dict[str, Any]:
        return valorar_plan(e, red, demanda, registro, tablas, fecha=fecha, ubicacion=ubicacion, valoracion=valoracion,
                            detalle=detalle)

    with RepartoN1(procesos_del_n1(red), cancel) as n1:
        def estudiar(estrategia: str | None, avance: Any, **otros: Any) -> Any:
            return estudiar_por_anios(area, red, proyeccion, anios, limites, registro, alternativas, tablas,
                                      cargas_nuevas=cargas_nuevas, tension=tension, fecha=fecha, motor=motor,
                                      ubicacion=ubicacion, cancel=cancel, catalogo=catalogo,
                                      plan_aprobado=plan_aprobado, bajas=bajas, partida=partida, n1=n1,
                                      carga_ubicada=carga_ubicada, on_progress=avance, valoracion=valoracion,
                                      estrategia=estrategia, hechos=hechos, valorar=valorar, **otros)

        if alternativas or catalogo is None or not catalogo.modulos:
            estudio = estudiar(None, on_progress and (lambda i, n, a: on_progress('', i, n, a)))
        else:
            # 107:RF-296: sin alternativas del operador se comparan planes enteros, no la obra de cada año.
            vigente = None
            if plan_vigente is not None:
                from .plan_vigente import armar

                vigente = armar(red, plan_vigente, catalogo, partida)
                costo, _detalle, falta = inversion_de_cambios(vigente['aparte'], tablas)
                vigente['avisos'] += [f'plan vigente: sus transformadores de reserva van aparte ({v:,.0f} {m})'
                                      for m, v in costo.items()] + [f'plan vigente, reserva: {x}' for x in falta]
            abiertas = [e for e in red.de_tipo('linea') if e.get('abierto_en')]
            estudio = estudiar_planes(estudiar, lambda e: valorar(e, True), on_progress, vigente, abiertas)
    # 107:RF-327: los años del F-212 posteriores al plan, con las obras indicativas que su demanda pide.
    con_demanda = {int(f['anio_calendario']) for f in proyeccion}
    largo = obras_del_largo_plazo(
        lambda pedidos, **otros: estudiar_por_anios(
            area, red, proyeccion, pedidos, limites, registro, (), tablas, cargas_nuevas=cargas_nuevas, tension=tension,
            fecha=fecha, motor=motor, ubicacion=ubicacion, cancel=cancel, catalogo=catalogo, plan_aprobado=plan_aprobado,
            bajas=bajas, partida=partida, carga_ubicada=carga_ubicada, valoracion=valoracion,
            on_progress=on_progress and (lambda i, n, a: on_progress('largo plazo', i, n, a)), **otros),
        estudio, [a for a in anios_f212(min(anios), seleccionada=True)
                  if a in con_demanda and estudio.anios and a > estudio.anios[-1]['anio']], int(min(anios)), cancel)
    estudio.avisos += n1.avisos
    comparacion, comparadas, elegida = comparacion_de_planes(estudio.planes, demanda, red, registro, motor=motor, fecha=fecha)
    datos = {**estudio.como_dict(), 'largo_plazo': largo}
    ruta = carpeta / ESTUDIO_POR_ANIOS
    publicar_duradero(ruta, json.dumps(datos, ensure_ascii=False, indent=1, sort_keys=True, default=str) + '\n')
    libro = _libro_de_obras(carpeta / OBRAS_POR_ANIO, datos['tabla_de_obras'], datos['anios'])
    pendientes = [f'estudio por años: el «Con proyecto» de {a} no cumple' for a in estudio.no_cumplen]
    pendientes += dict.fromkeys(x for p in estudio.planes if p.get('referencia') for x in p['pendientes'])
    if estudio.cancelado or largo.get('cancelado'):
        pendientes.append('estudio por años: cancelado a medias')
    pendientes += [f'F-212, año {a}: las obras indicativas del largo plazo no bastan para cumplir'
                   for a in largo.get('no_cumplen', ())]
    sustento = {
        ESTUDIO_POR_ANIOS: {'descripcion': 'Estudio del PIT año a año: los casos «Sin proyecto», «Cargas nuevas» y «Con '
                                           'proyecto» de cada año, con las obras heredadas y su año de entrada',
                            'uso': 'programa de obras por año de puesta en servicio (art. 5.9.4)'},
        OBRAS_POR_ANIO: {'descripcion': 'Tabla obra → año de entrada → caso y escenario del «Con proyecto»',
                         'uso': 'programa de obras por año de puesta en servicio (art. 5.9.4)'}}
    plan = estado_del_plan(area, red, estudio.obras, [a['anio'] for a in estudio.anios], proyeccion, cargas_nuevas, partida,
                           factor_potencia(registro))
    return {'estudio': datos, 'pendientes': pendientes, 'sustento': sustento, 'plan': plan,
            # 107:RF-323: con un estudio cancelado no hay planes que comparar ni programa.
            'comparacion': None if estudio.cancelado else comparacion, 'alternativas': comparadas, 'elegida': elegida,
            'salidas': {'estudio_por_anios': ruta, 'obras_por_anio': libro}}


def _hojas_de_trabajo(carpeta: Path, raiz: Path, perfil: Mapping[str, Any], registro: RegistroNormativo, area: Any,
                      red: Any, anio_0: int, demanda: Mapping[str, Any], comparacion: Any,
                      elegidas: Sequence[Mapping[str, Any]], elegida: str | None, precios: Mapping[str, Any] | None,
                      fecha: str) -> dict[str, Any]:
    """107:RF-201: las hojas de trabajo del expediente vigente (``hojas_vigente``) con lo que el armado ya calculó: la
    demanda, la comparación, la regla del COyM y la fuente de costos de transmisión vigente (su tabla y su libro)."""
    from .alternativas import regla_vigente
    from .hojas_vigente import hojas_del_expediente

    pendientes: list[str] = []
    tabla = ruta_modulos = None
    declaradas = ((perfil.get('pit') or {}).get('costos') or {}).get('transmision')
    f = fuente_vigente(declaradas, fecha)
    if f is not None:
        try:
            tablas, faltan = tablas_declaradas({'transmision': declaradas}, raiz, fecha, donde='pit.costos')
            tabla, ruta_modulos = tablas.get('transmision'), (Path(raiz) / str(f.get('fichero'))).resolve()
            pendientes += faltan
        except PitError as exc:
            pendientes.append(f'módulos: {exc}')
    comp = comparacion.como_dict() if comparacion is not None else None
    coym = (comp or {}).get('reglas', {}).get('pit.coym_pct') or regla_vigente(registro, 'pit.coym_pct', fecha)
    hecho = hojas_del_expediente(
        carpeta, area=area.codigo, anio_0=anio_0, red=red, fuentes=demanda['fuentes'],
        registros=demanda.get('registros'), resumen=demanda.get('resumen'),
        demandas_nuevas=demanda.get('demandas_nuevas'), comparacion=comp, alternativas=elegidas,
        elegida=next((a for a in elegidas if a['nombre'] == elegida), None), precios=precios, coym=coym,
        publicado=demanda.get('publicada'), tabla_modulos=tabla, fuente_modulos=ruta_modulos, titular=(area.titulares or (None,))[0])
    return {**hecho, 'pendientes': [*pendientes, *hecho['pendientes']]}


def _con_tarifas(llenado: Mapping[str, Any], llenado_t: Mapping[str, Any] | None) -> dict[str, Any]:
    """Lo llenado del plan y, si lo hay, lo del Estudio de Tarifas, como una sola entrega para los libros."""
    if not llenado_t:
        return dict(llenado)
    propios = {f['codigo'] for f in llenado_t['formatos']}
    return {**llenado, 'formatos': [*(f for f in llenado['formatos'] if f['codigo'] not in propios),
                                    *llenado_t['formatos']],
            'celdas': [*llenado['celdas'], *llenado_t['celdas']],
            'resultados': {**llenado['resultados'], **llenado_t['resultados']}}


def armar_expediente(raiz: Path | str, perfil: Mapping[str, Any], registro: RegistroNormativo, *, area: str,
                     periodo: str, anios: Sequence[int], libro_red: Path | str, proyeccion: Sequence[Mapping[str, Any]],
                     fecha_apertura: str, alternativas: Any = None, alternativa_elegida: str | None = None,
                     fuentes: Path | str | None = None, motor: str = 'abierto', ejecutar: Any = None,
                     mapeo: Mapping[str, Any] | None = None, tarifas: Mapping[str, Any] | None = None,
                     presentacion: Mapping[str, Any] | None = None,
                     organizacion: Mapping[str, Any] | None = None,
                     vinculos: Sequence[Mapping[str, str]] = (),
                     por_anios: bool = False, cargas_nuevas: Sequence[Mapping[str, Any]] = (),
                     plan_aprobado: Mapping[str, Any] | None = None,
                     red_partida: Mapping[str, Any] | None = None, f200: Path | str | None = None,
                     cancel: threading.Event | None = None,
                     on_progress: Callable[[int, int, str], None] | None = None) -> dict[str, Any]:
    """Arma y emite el expediente del área en ``raiz`` (el espacio de trabajo) y devuelve lo que salió.

    ``alternativas`` es el contenido del JSON de alternativas; sin él, el expediente es de diagnóstico. ``fuentes``
    es la carpeta de fuentes normativas: sin ella no sale el libro F-000 y se dice por qué. ``ejecutar`` sustituye
    a Excel en las pruebas, y ``mapeo`` al de ``config/pit_mapeo_formatos.json``. ``presentacion`` va a
    ``expediente.emitir`` (propuesta del plan y KMZ); ``vinculos``, las celdas que salen de otro formato (30.2);
    ``organizacion`` (volúmenes y documentos) imprime el expediente y emite su relación con los folios impresos.
    Con ``por_anios`` (107 T64) el estudio año a año de ``por_anio`` (con ``cargas_nuevas``) queda en el expediente:
    ``estudio_por_anios.json`` y su tabla obra → año → caso y escenario en ``obras_por_anio.xlsx``; sin alternativas,
    las obras las propone la escalera con los módulos de ``pit.modulos_obra``, y ``plan_aprobado`` (el F-305 del PIT
    vigente, de ``obras_aprobadas.leer_obras_del_plan``) entra como obras vinculantes desde su año. ``red_partida`` (de
    ``red_partida.leer_red_partida``) completa la red con las obras ya aprobadas y ``f200`` la contrasta (107:RF-267).
    """
    raiz = Path(raiz)
    pasos = 6
    avance = on_progress or (lambda i, n, texto: None)
    datos_area = areas_del_perfil(perfil, area)[0]
    cfg = (perfil.get('pit') or {}).get('libro_red')
    if not cfg:
        raise PitError('pit.libro_red: el perfil no describe el libro de la red')
    elegidas = leer_alternativas(alternativas) if alternativas is not None else None
    if elegidas is not None and alternativa_elegida not in {a['nombre'] for a in elegidas}:
        raise PitError(f'alternativa_elegida: {alternativa_elegida!r} no está en las alternativas '
                       f'({[a["nombre"] for a in elegidas]})')
    avance(1, pasos, 'red del área')
    libro_red = Path(libro_red)
    elementos = leer_libro_red(libro_red, cfg)
    red = desde_ambito(reunir(datos_area, elementos))
    red.avisos.extend(elementos.avisos)
    partida_futura: list[dict[str, Any]] = []
    informe_partida = None
    if red_partida is not None:
        red, partida_futura, informe_partida = preparar_partida(
            red, red_partida, int(min(anios)), leer_f202(f200)['sets'] if f200 else ())
    avance(2, pasos, 'diagnóstico')
    # La tensión, por barra desde la norma (107 T7, PIT-TEN); pit.limites del perfil queda como respaldo explícito.
    limites = limites_del_estudio(registro, perfil)
    tension = limites_de_tension(red, datos_area, registro, perfil)
    with RepartoN1(procesos_del_n1(red)) as n1:                                             # 107:RF-272
        diag = diagnosticar(datos_area, red, proyeccion, anios, limites, motor=motor,
                            cancel=cancel, tension=tension, registro=registro, n1=n1)
    diag.avisos += n1.avisos
    pendientes: list[str] = []
    comparacion = programa = None
    largo_plazo: Sequence[Mapping[str, Any]] = ()
    celdas: list[dict[str, Any]] = []
    carpeta = abrir(raiz, datos_area.codigo, periodo, registro, fecha_apertura=fecha_apertura)
    # 107:RF-82: la demanda del área (F-101 a F-124) entra en el expediente con los cálculos de la demanda; lo que el
    # área no declara se nombra y su formato sale como plantilla.
    anio_0 = int(min(anios)) - 1
    # 107:RF-83: los precios de la Barra de Referencia y las demandas nuevas reconocidas salen de la resolución de
    # Precios en Barra vigente que carga el operador, con su página; sin ella, lo del perfil con su motivo.
    barra = precios_del_estudio(raiz, perfil, datos_area.codigo, datos_area.precios_barra_referencia, fecha_apertura)
    pendientes += barra['pendientes']
    sustento: dict[str, Any] = {}
    if informe_partida is not None:
        publicar_duradero(carpeta / RED_PARTIDA, json.dumps(informe_partida, ensure_ascii=False, indent=1,
                                                            sort_keys=True, default=str) + '\n')
        sustento[RED_PARTIDA] = {
            'descripcion': 'Red de partida: las obras ya aprobadas, con el documento de cada una, y la potencia instalada '
                           'de cada SET frente a la del F-202',
            'uso': 'instalaciones existentes y aprobadas hasta el año de la fijación (num. 5.7.2)'}
        pendientes += pendientes_de_partida(informe_partida)
    if barra['lectura'].get('resolucion'):
        publicar_duradero(carpeta / PRECIOS_EN_BARRA, json.dumps(
            {'lectura': barra['lectura'], 'precios': barra['precios'], 'demandas_reconocidas': barra['demandas']},
            ensure_ascii=False, indent=1, sort_keys=True, default=str) + '\n')
        sustento[PRECIOS_EN_BARRA] = {
            'descripcion': f'Precios de la Barra de Referencia y demandas nuevas reconocidas de '
                           f'{barra["lectura"]["resolucion"]}, con su página y la huella de la resolución',
            'uso': 'valorización de las pérdidas (art. 11.3) y demandas nuevas (num. 8.1.2.c)'}
    demanda = fuentes_de_demanda(raiz, perfil, registro, datos_area, red, carpeta, anio_0=anio_0,
                                 reconocidas=barra['demandas'], proyeccion=proyeccion)
    pendientes += demanda['pendientes']
    sustento.update(demanda['sustento'])
    # 107:RF-363: desde aquí todo el estudio juzga los transformadores también con la demanda no coincidente de su SET.
    f120 = ((demanda.get('resumen') or {}).get('filas') or {}).get('F-120') or ()
    if f120:
        limites['no_coincidente'] = criterio_no_coincidente(registro, f120, anio_0, fecha_apertura)
        anotar_no_coincidente(diag, limites, red, registro)
    else:
        diag.avisos.append('sin la demanda no coincidente por barra (F-120), los transformadores se juzgan solo con la del flujo; '
                           'el num. 11.5 pide la no coincidente')
    fp = factor_potencia(registro)
    # 107:RF-74: la demanda coincidente con la máxima del SEIN (F-122) por barra, con la Q del factor de la norma.
    demanda_sein = {a: {b: (p, q_con_factor(p, fp) if fp is not None else 0.0) for b, p in por.items()}
                    for a, por in demanda['demanda_sein'].items()} if fp is not None else {}
    avance(3, pasos, 'alternativas')
    demanda_alt: Mapping[int, Mapping[str, tuple]] = {}
    tablas: Mapping[str, Any] = {}
    if elegidas is None:
        if not por_anios:
            pendientes.append(SIN_ALTERNATIVAS)
    else:
        tablas, faltan = tablas_de_costos(perfil, raiz, fecha_apertura)
        pendientes += faltan
        if tablas:
            demanda_alt = agregar_demanda(datos_area, red, proyeccion, factor_potencia=fp)
            comparacion = evaluar(red, elegidas, demanda_alt,
                                  [a.anio for a in diag.anios] or anios, registro,
                                  tablas, fecha=fecha_apertura, motor=motor, cancel=cancel,
                                  ubicacion=datos_area.ubicacion,
                                  precios_barra=barra['precios'],
                                  factor_carga=datos_area.factor_carga,
                                  energia_mwh=_energia_proyectada(datos_area, proyeccion),
                                  limites=limites, tension=tension, demanda_perdidas=demanda_sein or None)
            evaluada = next(a for a in comparacion.alternativas if a.nombre == alternativa_elegida)
            if evaluada.completa and evaluada.cumple is False:
                pendientes.append(f'la alternativa elegida {alternativa_elegida!r} no cumple las normas en todo el '
                                  f'horizonte (art. 5.9.3): {sorted({v["anio"] for v in evaluada.violaciones})}')
            elif evaluada.completa:
                elegida = next(a for a in elegidas if a['nombre'] == alternativa_elegida)
                programa, celdas, faltan = _programa_de(registro, perfil, raiz, datos_area, elegida, comparacion, tablas,
                                                        fecha_apertura)
                pendientes += faltan
            else:
                # Sin la elegida completa no hay programa: el expediente sigue de diagnóstico y dice por qué.
                pendientes.append(f'la alternativa elegida {alternativa_elegida!r} está incompleta: '
                                  f'{"; ".join(evaluada.motivos)}')
    estudio_anios = None
    if por_anios:
        # 114:RF-78: la escalera necesita las tablas y el catálogo aunque no haya alternativas del operador; antes, sin
        # ellas, el estudio por años no recibía costos y ningún año sin cumplir llegaba a tener obra.
        try:
            tablas_anios = tablas_de_costos(perfil, raiz, fecha_apertura)[0]
        except PitError as exc:
            tablas_anios = {}
            pendientes.append(f'estudio por años: {exc}')
        catalogo = catalogo_desde_perfil(perfil, tablas_anios, 'pit')
        pendientes += [f'módulos de obra del PIT: {a}' for a in catalogo.avisos]
        # 107:RF-151 (num. 11.7): las bajas del Procedimiento de Altas y Bajas que el área declara.
        try:
            leidas = _json_del_area(raiz, perfil, datos_area.codigo, 'bajas')
        except PitError as exc:
            leidas = None
            pendientes.append(f'bajas: {exc}')
        bajas = list((leidas[0] or {}).get('bajas') or ()) if leidas and isinstance(leidas[0], Mapping) else []
        # 107:RF-308: el plan aprobado del periodo que se estudia, para compararlo; no es vinculante.
        vigente = None
        try:
            dicho = _json_del_area(raiz, perfil, datos_area.codigo, 'plan_vigente')
            if dicho is None and (raiz / PLAN_VIGENTE).is_file():
                dicho = (json.loads((raiz / PLAN_VIGENTE).read_text(encoding='utf-8')), raiz / PLAN_VIGENTE)
            if dicho is not None:
                from .plan_vigente import leer_plan_vigente

                vigente = leer_plan_vigente(dicho[0], raiz)
        except (PitError, OSError, ValueError) as exc:
            pendientes.append(f'plan vigente: {exc}; el estudio va sin esa referencia')
        estudio_anios = estudio_por_anios_del_expediente(
            carpeta, datos_area, red, proyeccion, anios, limites, registro,
            list((alternativas or {}).get('alternativas') or ()) if elegidas is not None else [],
            tablas_anios, cargas_nuevas=cargas_nuevas, tension=tension, fecha=fecha_apertura, motor=motor,
            ubicacion=datos_area.ubicacion, cancel=cancel, catalogo=catalogo, plan_aprobado=plan_aprobado,
            bajas=bajas, partida=partida_futura, plan_vigente=vigente,
            carga_ubicada=leer_carga_ubicada(ubicada) if (ubicada := raiz / CARGA_UBICADA).is_file() else None,
            on_progress=lambda plan, i, n, anio: avance(
                3, pasos, f'estudio por años{f", {plan}" if plan else ""}: {anio} ({i} de {n})'),
            # 107:RF-294: la obra de cada año se elige también por sus pérdidas (art. 11.3).
            valoracion={'precios_barra': barra['precios'], 'factor_carga': datos_area.factor_carga,
                        'energia_mwh': _energia_proyectada(datos_area, proyeccion) or _energia_del_f119(raiz)})
        sustento.update(estudio_anios['sustento'])
        pendientes += estudio_anios['pendientes']
        if elegidas is None and estudio_anios['comparacion'] is None:
            pendientes.append(SIN_ALTERNATIVAS)
        elif elegidas is None:
            # 107:RF-323: los planes del estudio son las alternativas del expediente; el elegido da el programa.
            comparacion, elegidas, tablas = estudio_anios['comparacion'], estudio_anios['alternativas'], tablas_anios
            demanda_alt = agregar_demanda(datos_area, red, proyeccion, factor_potencia=fp)
            nombre = estudio_anios['elegida']
            evaluada = next(a for a in comparacion.alternativas if a.nombre == nombre)
            if evaluada.completa and evaluada.cumple:
                alternativa_elegida, elegida = nombre, next(a for a in elegidas if a['nombre'] == nombre)
                largo_plazo = estudio_anios['estudio']['largo_plazo'].get('cambios', ())
                programa, celdas, faltan = _programa_de(registro, perfil, raiz, datos_area, elegida, comparacion, tablas,
                                                        fecha_apertura)
                pendientes += faltan
            else:
                pendientes.append(f'el plan {nombre!r} no se programa: ' + ('; '.join(evaluada.motivos) or 'no cumple las normas en '
                                  + ', '.join(str(v['anio']) for v in evaluada.violaciones)))
    avance(4, pasos, 'formatos de información general')
    huella = hashlib.sha256(libro_red.read_bytes()).hexdigest()
    frecuencia = (perfil.get('pit') or {}).get('frecuencia_hz')
    fuentes_formatos: dict[str, Any] = {'red': {'fuente': {'nombre': libro_red.name, 'huella': huella}, 'red': red,
                                                'frecuencia_hz': frecuencia}}
    if comparacion is not None:
        # 107:RF-72: el F-205 sale de la comparación, con la huella del JSON de alternativas que la produjo.
        huella_alt = hashlib.sha256(json.dumps(alternativas or elegidas, sort_keys=True, default=str).encode('utf-8')).hexdigest()
        fuentes_formatos['comparacion'] = {'fuente': {'nombre': 'alternativas', 'huella': huella_alt},
                                           'comparacion': comparacion.como_dict(), 'area': datos_area.codigo,
                                           'alternativas': elegidas}
    fuentes_formatos.update(demanda['fuentes'])
    if programa is not None:
        # 107:RF-158: el Sistema Eléctrico a Remunerar (F-201 a F-211) desde el programa de la elegida y la red; los
        # cálculos del planeamiento que el área declara (``pit.areas[].ser``), con su huella.
        cruda = next((a for a in (perfil.get('pit') or {}).get('areas') or ()
                      if str(a.get('codigo')) == str(datos_area.codigo)), {})
        declarados, nombre_ser = None, 'alternativas'
        if cruda.get('ser'):
            ruta_ser = (raiz / str(cruda['ser'])).resolve()
            if not ruta_ser.is_relative_to(raiz.resolve()) or not ruta_ser.is_file():
                pendientes.append(f'pit.areas[{datos_area.codigo}].ser: {cruda["ser"]!r} no es un fichero del espacio')
            else:
                declarados, nombre_ser = json.loads(ruta_ser.read_text(encoding='utf-8')), ruta_ser.name
        # 107:RF-154, RF-155: el F-201 y el F-207 se calculan con el planeamiento desde los datos que el área declara,
        # en vez de esperar su resultado ya hecho; lo que falta se nombra.
        declarados, faltan_dim = _dimensionamiento(registro, declarados, fecha_apertura)
        pendientes += faltan_dim
        declarados, faltan_sets = _carga_de_las_sets(
            registro, red, declarados, ((demanda.get('resumen') or {}).get('filas') or {}).get('F-120') or (), anio_0=anio_0,
            aprobadas=[{**c, 'anio': v['anio']} for v in partida_futura for c in v['cambios']],
            plan=[*elegida['cambios'], *largo_plazo], hasta=int(max(anios)) - anio_0, fecha=fecha_apertura)
        pendientes += faltan_sets
        fuentes_formatos['ser'] = fuente_ser(
            red, elegida['cambios'], anio_1=int(min(anios)), area=datos_area.codigo, declarados=declarados,
            fuente={'nombre': nombre_ser, 'huella': hashlib.sha256(json.dumps(
                [elegida, declarados], sort_keys=True, default=str).encode('utf-8')).hexdigest()})
    # 107:RF-16: la reserva compartida de transformadores, con la ENS evitada que el área declara sobre esta red.
    reserva = _reserva_del_expediente(carpeta, raiz, perfil, registro, datos_area.codigo, red, huella,
                                      [a.anio for a in diag.anios] or anios, fecha_apertura,
                                      _reserva_sobre_el_plan(datos_area, registro, estudio_anios, proyeccion, _energia_proyectada(
                                          datos_area, proyeccion) or _energia_del_f119(raiz), perfil, raiz, fecha_apertura, cancel)
                                      if estudio_anios is not None else None)
    sustento.update(reserva['sustento'])
    pendientes += reserva['pendientes']
    # 107:RF-201: las hojas de trabajo que el expediente vigente trae junto a sus formatos (registros, tasas, variantes
    # por SET, factibilidades, detalle de alternativas, evaluación de mínimo costo, COyM, módulos y la plantilla de la
    # reserva), desde lo ya calculado; antes solo había los formatos y la matriz de entregables las daba por huecos.
    hojas = _hojas_de_trabajo(carpeta, raiz, perfil, registro, datos_area, red, anio_0, demanda, comparacion,
                              elegidas or (), alternativa_elegida if programa is not None else None, barra['precios'],
                              fecha_apertura)
    sustento.update(hojas['sustento'])
    pendientes += [f'hojas del expediente vigente: {p}' for p in hojas['pendientes']]
    try:
        f208 = fallas_del_area(raiz, perfil, datos_area.codigo)
    except PitError as exc:
        f208 = None
        pendientes.append(f'F-208: {exc}')
    if f208 is not None:
        fuentes_formatos[F208] = f208
    else:
        pendientes.append(f'pit.areas[{datos_area.codigo}].fallas: el área no declara su estadística de fallas: el '
                          'F-208 sale como plantilla')
    if programa is not None and tarifas is None:
        # 107:RF-348: F-301 a F-306 y F-401 salen de la alternativa elegida; con el Estudio de Tarifas, de su entrada.
        try:
            fuentes_formatos[FUENTE_TARIFAS] = fuente_inversion(
                elegida, asdict(next(a for a in comparacion.alternativas if a.nombre == elegida['nombre'])), red,
                tablas.get('transmision'), registro,
                area=datos_area.codigo, fecha=fecha_apertura, anios=anios, ubicacion=datos_area.ubicacion or '',
                demanda_por_set=((demanda.get('resumen') or {}).get('filas') or {}).get('F-120') or ())
        except PitError as exc:
            pendientes.append(f'F-301 a F-306 y F-401: {exc}')
    llenado = llenar_formatos(registro, fuentes_formatos)
    if comparacion is not None:
        # 107:RF-75: el F-212, del flujo de cada alternativa en su año 10 y de la elegida en los años 1, 5…30.
        unif = unifilar_del_expediente(carpeta, red, elegidas or (), comparacion, demanda_alt,
                                       programa_de=str(alternativa_elegida) if programa is not None else None,
                                       anio_1=int(min(anios)), area=datos_area.codigo, perfil=perfil, motor=motor,
                                       partida=partida_futura, largo_plazo=largo_plazo)
        sustento.update(unif['sustento'])
        pendientes += unif['pendientes']
    # Art. 29.2: los decimales de cada concepto, antes de escribir ningún libro ni cuadro (107:RF-118).
    aplicar_decimales(llenado, registro, fecha_apertura)
    estudio_t = llenado_t = None
    if tarifas is not None:
        estudio_t = estudiar_tarifas(tarifas, registro, fecha_apertura)
        huella_t = hashlib.sha256(json.dumps(tarifas, sort_keys=True, default=str).encode('utf-8')).hexdigest()
        llenado_t = llenar_formatos_de_tarifas(registro, {'fuente': {'nombre': 'estudio_tarifas', 'huella': huella_t},
                                                          'estudio': estudio_t, 'entrada': tarifas}, fecha_apertura)
        aplicar_decimales(llenado_t, registro, fecha_apertura)
    # 107:RF-127: los libros de la entrega llevan también los formatos del Estudio de Tarifas (F-301 a F-306, F-401 y
    # F-501 a F-523) cuando llega su entrada; antes solo iban a los cuadros y sus libros salían como plantilla.
    entrega = _con_tarifas(llenado, llenado_t)
    avance(5, pasos, 'libro F-000')
    mapeo = cargar_mapeo() if mapeo is None else mapeo
    grupo = (mapeo.get('alias') or {}).get(F000, {}).get('equivale_a') or ()
    resultados = [llenado['resultados'][c] for c in grupo if c in llenado['resultados']]
    if fuentes is None:
        libro = {'libro': None, 'motivo': 'falta la carpeta de fuentes normativas (CSG_FUENTES_NORMATIVAS): sin la '
                                          'plantilla oficial no se escribe el libro F-000'}
    else:
        libro = escribir_informacion_general(carpeta, resultados, Path(fuentes), ejecutar=ejecutar, mapeo=mapeo)
    # 107:RF-128: las celdas que salen de otro formato (Gráfico 2 del art. 30.2), deducidas de lo llenado, más las que
    # declare quien llama.
    derivados = vinculos_del_expediente(entrega, registro, fecha_apertura)
    pendientes += [f'{s["celda"]}: sin vínculo con {s["origen"]["formato"]} ({s["causa"]})'
                   for s in derivados['sin_vinculo']]
    libros = escribir_libros(carpeta, registro, entrega, fuentes, ejecutar=ejecutar, mapeo=mapeo,
                             vinculos=[*derivados['vinculos'], *vinculos], fecha=fecha_apertura,
                             publicado=demanda['publicada'])
    # El F-212 es un plano: se entrega como dibujo y no por su plantilla.
    en_blanco = formatos_en_blanco(entrega['formatos'], libros['manifiesto']['libros'], entrega['resultados'], salvo=(FORMATO_UNIFILAR,))
    avance(6, pasos, 'emisión')

    def _emitir(volumenes: Mapping[str, Any] | None) -> dict[str, Path]:
        return emitir(carpeta, registro, celdas=[*celdas, *llenado['celdas'], *((llenado_t or {}).get('celdas') or ())], diagnostico=diag,
                      comparacion=comparacion, programa=programa,
                      alternativa_elegida=alternativa_elegida if programa is not None else None,
                      formatos=formatos_aplicables(registro), sustento={**sustento, **libros['sustento']} or None,
                      presentacion=presentacion, volumenes=volumenes, en_blanco=en_blanco)

    salidas = _emitir(None)
    impreso = None
    if organizacion is None:
        # 107:RF-324: sin una organización dada, la propone el conversor con lo que el expediente tiene.
        organizacion = organizacion_propuesta(carpeta)
    if organizacion['volumenes']:
        # Num. 5.5: los folios salen de imprimir; la relación se vuelve a emitir con ellos y, como la relación
        # también se imprime, se repite hasta que los folios no cambian (dos o tres vueltas).
        for _ in range(4):
            impreso = imprimir_expediente(carpeta, organizacion, registro, rotulo=f'PIT {datos_area.codigo} {periodo}')
            antes = impreso['volumenes']
            salidas = _emitir(antes)
            impreso = imprimir_expediente(carpeta, organizacion, registro, rotulo=f'PIT {datos_area.codigo} {periodo}')
            if impreso['volumenes'] == antes:
                break
        else:
            raise PitError('los folios de la versión impresa no se estabilizan: revise la organización por volúmenes')
    resumen = json.loads(salidas['resumen'].read_text(encoding='utf-8'))
    if estudio_anios is not None:
        salidas = {**salidas, **estudio_anios['salidas']}
    salidas = {**salidas, **reserva['salidas'], **hojas['salidas']}
    return {'carpeta': str(carpeta), 'salidas': {k: str(v) for k, v in sorted(salidas.items())},
            'por_anios': None if estudio_anios is None else estudio_anios['estudio'],
            'tipo': resumen['tipo'], 'estado': resumen['estado'], 'pendientes': resumen['pendientes'],
            'pendientes_del_armado': pendientes, 'avisos': list(diag.avisos),
            'libros': libros['manifiesto'], 'impreso': impreso, 'hojas_vigente': hojas['hojas'],
            'libro_f000': {'nombre': libro.get('nombre'), 'libro': str(libro['libro']) if libro.get('libro') else None,
                           'motivo': libro.get('motivo', '')},
            'tarifas': None if llenado_t is None else {
                'formatos': {f['codigo']: len(f['huecos']) for f in llenado_t['formatos']},
                'huecos_del_estudio': list(estudio_t['huecos']), 'peajes': estudio_t['peajes']}}

"""La información de la empresa que piden los numerales 4.1.1 y 5 de los TdR del VAD (108:RF-123 a RF-125, T76).

Por qué existe. Hasta el 2026-12-08 el conversor validaba los formatos A del Anexo 2, pero no lo demás que el numeral 5
pide a la empresa: el organigrama y su plantilla (5.2), los contratos de terceros (5.3), las compras con su sustento y
en el formato del SICODI (5.4), el costo hora-hombre del personal externo (5.7), los costos comerciales (5.8), el
alumbrado público (5.9), las zonas históricas o monumentales (5.10), los SER existentes (4.1.1.15), los procedimientos
de regulación que generan costos (4.1.1.18), el año previo completo (5) y la consolidación de los formatos II a IV con
el desglose directo, supervisión directa e indirecto (5.15). Cada rubro se recibe aquí con sus columnas, se valida y se
resume; el que no llega es un hueco con su numeral. Los datos son de la empresa (P13): ninguno vive en el código.
"""
from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Mapping
from datetime import date
from typing import Any

from ...dominio.registro_normativo import RegistroNormativo
from . import VadError
from .complementos import Parte, filas, huellas, numero, reglas, texto

#: Rubro → (unidades de los TdR, columnas, columnas numéricas). Las columnas son las que el numeral enumera.
RUBROS: dict[str, tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]]] = {
    'personal': (('vad.tdr.4.1.1.i02', 'vad.tdr.5.2'),
                 ('area', 'cargo', 'funciones', 'plantilla', 'costo_anual'), ('plantilla', 'costo_anual')),
    'terceros': (('vad.tdr.4.1.1.i03', 'vad.tdr.5.3'),
                 ('contrato', 'objeto', 'contratista', 'actividad', 'monto', 'sustento'), ('monto',)),
    'tecnico_comercial': (('vad.tdr.4.1.1.i05',),
                          ('sistema', 'opcion_tarifaria', 'clientes', 'energia_mwh'), ('clientes', 'energia_mwh')),
    'comerciales': (('vad.tdr.4.1.1.i09', 'vad.tdr.5.8'),
                    ('actividad', 'cantidad', 'costo', 'sustento'), ('cantidad', 'costo')),
    'alumbrado': (('vad.tdr.4.1.1.i10', 'vad.tdr.5.9'),
                  ('via', 'tipo_via', 'tipo_alumbrado', 'perfil', 'longitud_km', 'luminarias'),
                  ('longitud_km', 'luminarias')),
    'restricciones': (('vad.tdr.4.1.1.i11', 'vad.tdr.5.10'),
                      ('zona', 'tipo', 'norma', 'efecto', 'area_km2'), ('area_km2',)),
    'ser_existentes': (('vad.tdr.4.1.1.i17',),
                       ('ser', 'regimen_inversion', 'factor_potencia', 'suministros', 'fuente'),
                       ('factor_potencia', 'suministros')),
    'procedimientos': (('vad.tdr.4.1.1.i18',),
                       ('procedimiento', 'norma', 'actividad', 'costo_anual'), ('costo_anual',)),
}
#: Los tipos de zona del 5.10 que imponen tratamiento especial en la red adaptada.
TIPOS_RESTRICCION = ('historica', 'monumental')
#: El desglose obligatorio de los formatos II a IV (5.15).
DESGLOSE = ('directo', 'supervision_directa', 'indirecto')
FORMATOS_CONSOLIDADOS = ('II', 'III', 'IV')
R_EXCLUSIONES = 'vad.req.6_13.gestion_comercial_y_exclusiones'
R_MODALIDAD = 'vad.estudio.modalidad'
TOLERANCIA = 1e-6


def _anio_previo(periodo: str) -> int:
    try:
        return int(str(periodo)[:4]) - 1
    except ValueError:
        raise VadError(f'el periodo del estudio tiene que empezar por su año, no {periodo!r}') from None


def _organigrama(datos: Mapping[str, Any], areas: set[str]) -> dict[str, Any]:
    """5.2: el organigrama es un árbol (una sola raíz, sin ciclos) y tiene todas las áreas de la plantilla."""
    org = datos.get('organigrama')
    if not isinstance(org, list) or not org:
        raise VadError('«organigrama» tiene que ser la lista de áreas con «area» y «depende_de» (vacío en la raíz)')
    padre = {}
    for i, n in enumerate(org, 1):
        a = texto(n.get('area') if isinstance(n, Mapping) else None, f'organigrama, fila {i}, area')
        padre[a] = str(n.get('depende_de') or '').strip()
    raices = [a for a, p in padre.items() if not p]
    if len(raices) != 1:
        raise VadError(f'el organigrama tiene que tener una sola raíz, tiene {len(raices)}: {", ".join(raices)}')
    for a in padre:
        visto, x = set(), a
        while padre.get(x):
            if x in visto or padre[x] not in padre:
                raise VadError(f'el organigrama no es un árbol: el área {a} sube a {padre[x]!r}, que no está o cierra '
                               'un ciclo')
            visto.add(x)
            x = padre[x]
    sin = sorted(areas - set(padre))
    if sin:
        raise VadError(f'áreas de la plantilla que el organigrama no tiene: {", ".join(sin)}')
    return {'raiz': raices[0], 'areas': len(padre)}


def informacion_empresa(registro: RegistroNormativo, datos: Mapping[str, Any], *, periodo: str,
                        fecha: str | None = None) -> Parte:
    """108:RF-123: cada rubro del numeral 5 con sus columnas, validado y resumido; el año de los datos, el previo al
    periodo; el inventario, al 31-12 de ese año; los costos comerciales excluidos del VAD, fuera de su total; la
    consolidación de los formatos II a IV y su desglose, si la empresa tiene estudio propio."""
    unidades = ('vad.tdr.4.1.1', 'vad.tdr.5', 'vad.tdr.5.15',
                *(u for us, _, _ in RUBROS.values() for u in us))
    leidas, falta = reglas(registro, (R_EXCLUSIONES, R_MODALIDAD), fecha)
    if falta:
        return Parte('informacion_empresa', unidades, False, falta)
    anio = _anio_previo(periodo)
    resumen: dict[str, Any] = {}
    huecos = []
    for rubro, (us, columnas, numericas) in RUBROS.items():
        if rubro not in datos:
            huecos.append(f'{rubro} (numeral {us[-1].removeprefix("vad.tdr.")})')
            continue
        bloque = datos[rubro]
        if not isinstance(bloque, Mapping):
            raise VadError(f'«{rubro}» tiene que ser un objeto con «fuente», «anio» y «filas»')
        texto(bloque.get('fuente'), f'{rubro}: fuente')
        if bloque.get('anio') != anio:
            raise VadError(f'{rubro}: los datos son del año {bloque.get("anio")!r} y el numeral 5 pide el año previo '
                           f'completo al estudio, {anio}')
        lista = filas(bloque, 'filas', columnas, numericas=numericas, donde=rubro)
        r: dict[str, Any] = {'filas': len(lista)}
        if rubro == 'personal':
            r['plantilla'] = math.fsum(f['plantilla'] for f in lista)
            r['costo_anual'] = math.fsum(f['costo_anual'] for f in lista)
            r['organigrama'] = _organigrama(bloque, {f['area'] for f in lista})
        elif rubro == 'comerciales':
            excluye = [x.lower() for x in leidas[R_EXCLUSIONES].valor['excluye']]
            fuera = [f for f in lista if any(x in f['actividad'].lower() or f['actividad'].lower() in x
                                             for x in excluye)]
            r['excluidos_del_vad'] = sorted({f['actividad'] for f in fuera})
            r['costo_en_vad'] = math.fsum(f['costo'] for f in lista if f not in fuera)
            r['costo_excluido'] = math.fsum(f['costo'] for f in fuera)
        elif rubro == 'restricciones':
            r['zonas_especiales'] = sorted(f['zona'] for f in lista if f['tipo'] in TIPOS_RESTRICCION)
            r['area_km2'] = math.fsum(f['area_km2'] for f in lista)
        elif rubro == 'ser_existentes':
            malos = [f['ser'] for f in lista if f['factor_potencia'] > 1]
            if malos:
                raise VadError(f'ser_existentes: factor de potencia mayor que 1 en {", ".join(malos)}')
            r['suministros'] = math.fsum(f['suministros'] for f in lista)
        elif rubro == 'alumbrado':
            r['longitud_km'] = math.fsum(f['longitud_km'] for f in lista)
            convenios = bloque.get('convenios') or []
            r['convenios'] = len(filas({'c': convenios}, 'c', ('municipalidad', 'objeto', 'vigencia'),
                                       donde='alumbrado.convenios')) if convenios else 0
        elif rubro in ('terceros', 'procedimientos'):
            r['total'] = math.fsum(f['monto' if rubro == 'terceros' else 'costo_anual'] for f in lista)
        elif rubro == 'tecnico_comercial':
            por = defaultdict(float)
            for f in lista:
                por[f['opcion_tarifaria']] += f['clientes']
            r['clientes_por_opcion'] = dict(sorted(por.items()))
        resumen[rubro] = r
    inventario = datos.get('inventario_corte')
    corte = f'{anio}-12-31'
    if inventario is not None and str(inventario)[:10] != corte:
        raise VadError(f'el inventario es al {inventario} y el numeral 5 lo pide al {corte}')
    resumen['inventario_corte'] = corte if inventario else None
    if inventario is None:
        huecos.append('la fecha de corte del inventario (numeral 5: al 31 de diciembre del año previo)')
    resumen['consolidacion'] = _consolidacion(leidas[R_MODALIDAD].valor, datos)
    avisos = tuple(f'falta el rubro {h}' for h in huecos)
    return Parte('informacion_empresa', unidades, not huecos, '; '.join(avisos), resumen, (), huellas(leidas))


def _consolidacion(modalidad: Mapping[str, Any], datos: Mapping[str, Any]) -> dict[str, Any]:
    """5.15: con más suministros que el umbral (estudio propio), los formatos II a IV de cada sistema suman el
    consolidado de la empresa y cada fila trae su desglose directo, supervisión directa e indirecto que suma su total."""
    suministros = datos.get('suministros')
    if suministros is None:
        return {'aplica': None, 'motivo': 'la empresa no declara su número de suministros'}
    umbral = numero(modalidad['umbral_suministros'], 'el umbral de suministros del registro')
    if numero(suministros, 'suministros') <= umbral:
        return {'aplica': False, 'motivo': f'{suministros:g} suministros: estudio por sector típico, sin consolidar'}
    formatos = datos.get('formatos_costos')
    if not isinstance(formatos, Mapping) or sorted(formatos) != sorted(FORMATOS_CONSOLIDADOS):
        raise VadError(f'con {suministros:g} suministros el numeral 5.15 pide consolidar los formatos '
                       f'{", ".join(FORMATOS_CONSOLIDADOS)}: «formatos_costos» los tiene que traer todos')
    salida = {}
    for f in FORMATOS_CONSOLIDADOS:
        sistemas = formatos[f].get('sistemas') if isinstance(formatos[f], Mapping) else None
        consolidado = formatos[f].get('empresa') if isinstance(formatos[f], Mapping) else None
        if not isinstance(sistemas, Mapping) or not sistemas or not isinstance(consolidado, Mapping):
            raise VadError(f'formato {f}: trae «sistemas» (rubro → desglose por sistema) y «empresa»')
        suma: dict[str, float] = defaultdict(float)
        for sistema, rubros in sistemas.items():
            for rubro, d in rubros.items():
                partes = [numero(d.get(k), f'formato {f}, {sistema}, {rubro}, {k}') for k in DESGLOSE]
                total = numero(d.get('total'), f'formato {f}, {sistema}, {rubro}, total')
                if abs(math.fsum(partes) - total) > TOLERANCIA * max(1.0, total):
                    raise VadError(f'formato {f}, {sistema}, {rubro}: directo + supervisión directa + indirecto = '
                                   f'{math.fsum(partes):g} y el total es {total:g}')
                suma[rubro] += total
        for rubro, v in consolidado.items():
            if abs(suma.get(rubro, 0.0) - numero(v, f'formato {f}, empresa, {rubro}')) > TOLERANCIA * max(1.0, v):
                raise VadError(f'formato {f}, {rubro}: la empresa declara {v:g} y sus sistemas suman '
                               f'{suma.get(rubro, 0.0):g}')
        salida[f] = {'sistemas': len(sistemas), 'rubros': len(consolidado)}
    return {'aplica': True, 'formatos': salida}


# ---------------------------------------------------------------------------------------- compras (5.4, RF-124)
COLUMNAS_COMPRA = ('codigo_sicodi', 'descripcion', 'tipo', 'fecha', 'cantidad', 'precio_unitario', 'documento',
                   'proveedor')
TIPOS_COMPRA = ('electrico', 'no_electrico')


def compras(registro: RegistroNormativo, datos: Mapping[str, Any], *, periodo: str,
            fecha: str | None = None) -> Parte:
    """108:RF-124: las compras del año previo, eléctricas y no eléctricas (5.4.a), reportadas en el formato del SICODI
    por código con su precio medio ponderado (5.4.b), completas mes a mes (5.4.c) y cada costo unitario con los
    documentos que lo sustentan (5.4.d)."""
    unidades = ('vad.tdr.5.4.a', 'vad.tdr.5.4.b', 'vad.tdr.5.4.c', 'vad.tdr.5.4.d')
    anio = _anio_previo(periodo)
    lista = filas(datos, 'filas', COLUMNAS_COMPRA, numericas=('cantidad', 'precio_unitario'), donde='compras')
    por_codigo: dict[str, dict[str, Any]] = {}
    meses = set()
    for i, f in enumerate(lista, 1):
        if f['tipo'] not in TIPOS_COMPRA:
            raise VadError(f'compras, fila {i}: el tipo es «electrico» o «no_electrico» (5.4.a), no {f["tipo"]!r}')
        try:
            dia = date.fromisoformat(str(f['fecha'])[:10])
        except ValueError:
            raise VadError(f'compras, fila {i}: la fecha {f["fecha"]!r} no es AAAA-MM-DD') from None
        if dia.year != anio:
            raise VadError(f'compras, fila {i}: es del {dia.year} y el periodo exigido es el año {anio}')
        meses.add(dia.month)
        c = por_codigo.setdefault(f['codigo_sicodi'], {'descripcion': f['descripcion'], 'tipo': f['tipo'],
                                                       'cantidad': 0.0, 'importe': 0.0, 'documentos': []})
        if c['tipo'] != f['tipo']:
            raise VadError(f'compras: el código {f["codigo_sicodi"]} figura como eléctrico y como no eléctrico')
        c['cantidad'] += f['cantidad']
        c['importe'] += f['cantidad'] * f['precio_unitario']
        c['documentos'].append(f['documento'])
    sicodi = {k: {'descripcion': v['descripcion'], 'tipo': v['tipo'], 'cantidad': v['cantidad'],
                  'costo_unitario': v['importe'] / v['cantidad'] if v['cantidad'] else None,
                  'sustento': sorted(set(v['documentos']))} for k, v in sorted(por_codigo.items())}
    faltan = sorted(set(range(1, 13)) - meses)
    completo = not faltan
    resultado = {'anio': anio, 'formato_sicodi': sicodi,
                 'importe': {t: math.fsum(v['importe'] for v in por_codigo.values() if v['tipo'] == t)
                             for t in TIPOS_COMPRA},
                 'meses_sin_compras': faltan, 'completo': completo}
    motivo = '' if completo else (f'las compras del año {anio} no traen los meses {", ".join(map(str, faltan))}: '
                                  'el numeral 5.4.c pide el periodo completo')
    return Parte('compras', unidades, completo, motivo, resultado)


# ------------------------------------------------------------------------- hora-hombre externa (5.7, RF-125)
def hora_hombre(registro: RegistroNormativo, datos: Mapping[str, Any], *, periodo: str,
                fecha: str | None = None) -> Parte:
    """108:RF-125: el costo hora-hombre del personal externo desde cada contrato (5.7.a: monto / horas de su cuadrilla
    por el rendimiento) y desde el reporte salarial del contratista con su copia de sustento (5.7.b); el costo que se
    reconoce por categoría es el menor de los dos (el más eficiente, 6.14), y la hora-máquina de cada equipo (Anexo 7.17).
    """
    unidades = ('vad.tdr.4.1.1.i08', 'vad.tdr.5.7', 'vad.tdr.5.7.a', 'vad.tdr.5.7.b', 'vad.tdr.anexo7.17')
    contratos = filas(datos, 'contratos', ('contrato', 'actividad', 'monto', 'cantidad', 'rendimiento',
                                           'horas_jornada', 'cuadrilla'),
                      numericas=('monto', 'cantidad', 'rendimiento', 'horas_jornada'), donde='contratos')
    salarial = filas(datos, 'reporte_salarial', ('contrato', 'categoria', 'salario_anual', 'horas_anuales',
                                                 'sustento'),
                     numericas=('salario_anual', 'horas_anuales'), donde='reporte_salarial')
    por_contrato: dict[str, Any] = {}
    hh_contrato: dict[str, float] = {}
    for c in contratos:
        cuadrilla = c['cuadrilla']
        if not isinstance(cuadrilla, Mapping) or not cuadrilla:
            raise VadError(f'contrato {c["contrato"]}: la cuadrilla es {{categoría: personas}}')
        personas = math.fsum(numero(v, f'contrato {c["contrato"]}, cuadrilla {k}', positivo=True)
                             for k, v in cuadrilla.items())
        rend = numero(c['rendimiento'], f'contrato {c["contrato"]}, rendimiento', positivo=True)
        horas = c['cantidad'] / rend * c['horas_jornada'] * personas
        if horas <= 0:
            raise VadError(f'contrato {c["contrato"]}: sin horas-hombre (cantidad o jornada en cero)')
        hh_contrato[c['contrato']] = c['monto'] / horas
        por_contrato[c['contrato']] = {'actividad': c['actividad'], 'horas_hombre': horas,
                                       'costo_hh': c['monto'] / horas, 'categorias': sorted(cuadrilla)}
    sal: dict[str, dict[str, float]] = defaultdict(dict)
    for s in salarial:
        if s['contrato'] not in por_contrato:
            raise VadError(f'reporte salarial del contrato {s["contrato"]}, que no está en «contratos»')
        sal[s['contrato']][s['categoria']] = s['salario_anual'] / numero(
            s['horas_anuales'], f'reporte salarial {s["contrato"]}, horas_anuales', positivo=True)
    avisos = []
    for k, v in por_contrato.items():
        sin = sorted(set(v['categorias']) - set(sal.get(k, {})))
        if sin:
            avisos.append(f'contrato {k}: el reporte salarial no trae {", ".join(sin)} (5.7.b)')
        v['costo_hh_salarial'] = dict(sorted(sal.get(k, {}).items()))
        cuadrilla = next(c['cuadrilla'] for c in contratos if c['contrato'] == k)
        if not sin:
            ponderado = math.fsum(sal[k][cat] * float(n) for cat, n in cuadrilla.items()) / math.fsum(
                float(n) for n in cuadrilla.values())
            v['costo_hh_reconocido'] = min(v['costo_hh'], ponderado)
    maquinas = {}
    for m in datos.get('maquinas') or []:
        nombre = texto(m.get('equipo'), 'maquinas: equipo')
        maquinas[nombre] = numero(m.get('costo_anual'), f'máquina {nombre}, costo_anual') / numero(
            m.get('horas_uso'), f'máquina {nombre}, horas_uso', positivo=True)
    return Parte('hora_hombre', unidades, not avisos, '; '.join(avisos),
                 {'contratos': por_contrato, 'hora_maquina': maquinas})

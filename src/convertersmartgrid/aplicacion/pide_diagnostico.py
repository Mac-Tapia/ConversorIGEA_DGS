"""Diagnóstico de los sistemas existentes del PIDE, unidad por unidad (072:RF-131 a RF-139).

Norma Criterios y Metodología de Planificación para la Elaboración del PIDE (prepublicada), Anexo, art. 8 y Formatos
N° 02 a 06. Hasta el 08-12 ``pide.diagnosticar`` juzgaba la tensión, la cargabilidad y las pérdidas técnicas de potencia
del flujo en máxima; el Formato N° 02 daba solo los km de tramo por código, el N° 05 una fila de pérdidas «MT y SED» y el
N° 06 dejaba N y D siempre vacíos. Este módulo añade lo que el art. 8 pide además: la descripción de cada sistema y la
Tabla N° 3, su estado, la contingencia, el perfil de P y Q, las pérdidas técnicas y no técnicas por nivel (Tabla N° 4),
los enlaces y la reconfiguración, las opciones de maniobra con la coordinación de la 049, los indicadores N y D (Tabla
N° 5) y el escenario base.

Lo que la fuente no trae (postes, red de baja, alumbrado, propietario de la SED, año de instalación) queda vacío con su
motivo, nunca en cero: un cero en la Tabla N° 3 diría que el sistema no tiene postes. Puro: no lee DIgSILENT.
"""
from __future__ import annotations

import datetime as _dt
import heapq
import math
import re
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from typing import Any

from .pide import Problema, ampacidad_a_temperatura

HORAS_ANIO = 8760
NOTA_MAXIMA = 'Nota: Los datos corresponden al escenario de máxima demanda.'
NOTA_F04 = NOTA_MAXIMA + ' Para la longitud se consignará la longitud total de todos los circuitos.'

#: Clases de elemento de la Tabla N° 3 y lo que dice su ausencia.
CLASES = {
    'tramo_mt': 'tramos de media tensión', 'epys': 'equipos de protección y seccionamiento', 'poste_mt': 'postes de MT',
    'sed': 'subestaciones de distribución', 'tramo_bt_sp': 'redes de servicio particular', 'poste_bt_sp': 'postes SP',
    'tramo_bt_ap': 'redes de alumbrado público', 'poste_bt_ap': 'postes AP', 'lampara': 'equipos de alumbrado público',
}
INSTALACIONES = ('aerea', 'subterranea')
PROPIETARIOS = ('empresa', 'terceros')
MATERIALES = ('concreto', 'madera', 'otros')
LAMPARAS = ('sodio', 'mercurio', 'otros')


def _num(x: Any) -> float | None:
    if isinstance(x, bool) or x is None:
        return None
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def _material(v: Any) -> str:
    t = str(v or '').lower()
    return 'concreto' if 'concreto' in t or t.startswith('cac') else 'madera' if 'madera' in t else 'otros'


def _lampara(v: Any) -> str:
    t = str(v or '').lower()
    return 'sodio' if 'sodio' in t or 'vsap' in t else 'mercurio' if 'mercurio' in t else 'otros'


# ------------------------------------------------------------------ 072:RF-131 (art. 8.2, Tabla N° 3, Formato N° 02)
def _columnas_tabla_3() -> list[str]:
    cols = [f'MT Redes {i} km' for i in ('Aéreas', 'Subterráneas', 'Total')]
    cols += [f'MT EPyS {i} cantidad' for i in ('En Redes Aéreas', 'En Redes Subterráneas', 'Total')]
    cols += [f'MT Postes {m} cantidad' for m in ('Concreto', 'Madera', 'Otros', 'Total')]
    for inst in ('Aéreas', 'Subterráneas', 'Total'):
        for prop in ('Empresa', 'Terceros', 'Total'):
            cols += [f'SED {inst} {prop} cantidad', f'SED {inst} {prop} kVA']
    for red in ('SP', 'AP'):
        cols += [f'BT Redes {red} {i} km' for i in ('Aéreas', 'Subterráneas', 'Total')]
        cols += [f'BT Postes {red} {m} cantidad' for m in ('Concreto', 'Madera', 'Otros', 'Total')]
    cols += [f'BT Equipos AP {lam} cantidad' for lam in ('Vapor de Sodio', 'Vapor de Mercurio', 'Otros', 'Total')]
    return cols


COLUMNAS_TABLA_3 = tuple(_columnas_tabla_3())
_INST = {'aerea': 'Aéreas', 'subterranea': 'Subterráneas'}
_MAT = {'concreto': 'Concreto', 'madera': 'Madera', 'otros': 'Otros'}
_LAM = {'sodio': 'Vapor de Sodio', 'mercurio': 'Vapor de Mercurio', 'otros': 'Otros'}
_PROP = {'empresa': 'Empresa', 'terceros': 'Terceros'}


def _columnas_de_clase(clase: str) -> list[str]:
    prefijos = {'tramo_mt': 'MT Redes ', 'epys': 'MT EPyS ', 'poste_mt': 'MT Postes ', 'sed': 'SED ',
                'tramo_bt_sp': 'BT Redes SP ', 'poste_bt_sp': 'BT Postes SP ', 'tramo_bt_ap': 'BT Redes AP ',
                'poste_bt_ap': 'BT Postes AP ', 'lampara': 'BT Equipos AP '}
    return [c for c in COLUMNAS_TABLA_3 if c.startswith(prefijos[clase])]


def metrados_tabla_3(elementos: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """La Tabla N° 3 por sistema y para la empresa, con las columnas del Anexo (art. 8.2).

    Cada elemento: ``sistema``, ``clase`` (una de ``CLASES``) y, según su clase, ``instalacion`` (aerea o
    subterranea), ``propietario`` (empresa o terceros), ``material``, ``tipo``, ``km``, ``kva`` y ``cantidad`` (1 si
    no la trae). Una clase que la fuente no trae en un sistema deja sus columnas vacías con su motivo; un elemento sin
    instalación o sin propietario no se cuenta en ninguna columna y se dice cuántos son.
    """
    por_sistema: dict[str, dict[str, float]] = {}
    presentes: dict[str, set[str]] = defaultdict(set)
    sin_dato: Counter = Counter()
    for e in elementos:
        s, clase = str(e.get('sistema') or 'sin sistema'), e.get('clase')
        if clase not in CLASES:
            continue
        fila = por_sistema.setdefault(s, {c: 0.0 for c in COLUMNAS_TABLA_3})
        presentes[s].add(clase)
        cantidad = _num(e.get('cantidad')) or 1.0
        inst = e.get('instalacion')
        if clase in ('tramo_mt', 'tramo_bt_sp', 'tramo_bt_ap', 'epys', 'sed') and inst not in INSTALACIONES:
            sin_dato[(s, clase, 'instalación')] += 1
            continue
        if clase in ('tramo_mt', 'tramo_bt_sp', 'tramo_bt_ap'):
            red = {'tramo_mt': 'MT Redes', 'tramo_bt_sp': 'BT Redes SP', 'tramo_bt_ap': 'BT Redes AP'}[clase]
            km = _num(e.get('km')) or 0.0
            fila[f'{red} {_INST[inst]} km'] += km
            fila[f'{red} Total km'] += km
        elif clase == 'epys':
            fila[f'MT EPyS En Redes {_INST[inst]} cantidad'] += cantidad
            fila['MT EPyS Total cantidad'] += cantidad
        elif clase in ('poste_mt', 'poste_bt_sp', 'poste_bt_ap'):
            red = {'poste_mt': 'MT Postes', 'poste_bt_sp': 'BT Postes SP', 'poste_bt_ap': 'BT Postes AP'}[clase]
            fila[f'{red} {_MAT[_material(e.get("material"))]} cantidad'] += cantidad
            fila[f'{red} Total cantidad'] += cantidad
        elif clase == 'lampara':
            fila[f'BT Equipos AP {_LAM[_lampara(e.get("tipo"))]} cantidad'] += cantidad
            fila['BT Equipos AP Total cantidad'] += cantidad
        elif clase == 'sed':
            prop = e.get('propietario')
            if prop not in PROPIETARIOS:
                sin_dato[(s, clase, 'propietario (empresa o terceros)')] += 1
                continue
            kva = _num(e.get('kva')) or 0.0
            for i in (_INST[inst], 'Total'):
                for p in (_PROP[prop], 'Total'):
                    fila[f'SED {i} {p} cantidad'] += cantidad
                    fila[f'SED {i} {p} kVA'] += kva
    huecos = []
    for s, fila in por_sistema.items():
        for clase, texto in CLASES.items():
            if clase not in presentes[s]:
                for c in _columnas_de_clase(clase):
                    fila[c] = None
                huecos.append({'sistema': s, 'clase': clase, 'motivo': f'la fuente no trae {texto}'})
    for (s, clase, campo), n in sorted(sin_dato.items()):
        huecos.append({'sistema': s, 'clase': clase, 'elementos': n,
                       'motivo': f'{n} {CLASES[clase]} sin {campo}: fuera de la tabla'})
    empresa = {c: (None if any(f[c] is None for f in por_sistema.values()) else sum(f[c] for f in por_sistema.values()))
               for c in COLUMNAS_TABLA_3} if por_sistema else {}
    return {'columnas': list(COLUMNAS_TABLA_3), 'por_sistema': dict(sorted(por_sistema.items())), 'empresa': empresa,
            'huecos': huecos}


def tabla_3(metrados: Mapping[str, Any]) -> list[list[Any]]:
    """La Tabla N° 3 (resumen de la empresa) como filas de hoja: cada columna del Anexo con su valor."""
    return [['Concepto', 'Empresa']] + [[c, metrados['empresa'].get(c)] for c in metrados['columnas']]


def formato_02(metrados: Mapping[str, Any], empresa: str | None,
               sistemas: Mapping[str, Mapping[str, Any]] | None = None) -> list[list[Any]]:
    """El Formato N° 02: una columna por sistema (código, nombre y sector arriba) y una fila por concepto del Anexo."""
    sistemas = sistemas or {}
    codigos = list(metrados['por_sistema'])
    filas: list[list[Any]] = [['Empresa', 'Nombre:', empresa],
                              ['Código', *codigos],
                              ['Nombre', *[(sistemas.get(c) or {}).get('nombre') for c in codigos]],
                              ['Sector', *[(sistemas.get(c) or {}).get('sector') for c in codigos]]]
    for col in metrados['columnas']:
        filas.append([col, *[metrados['por_sistema'][c][col] for c in codigos]])
    return filas


def _topologia(ramas: Iterable[tuple[str, str, bool]]) -> dict[str, Any]:
    """Anillo si las ramas cerradas forman un camino cerrado; radial si no. Los enlaces abiertos se cuentan aparte."""
    padre: dict[str, str] = {}

    def raiz(n: str) -> str:
        while padre.setdefault(n, n) != n:
            padre[n] = padre[padre[n]]
            n = padre[n]
        return n

    anillos = abiertas = 0
    for a, b, cerrada in ramas:
        if not cerrada:
            abiertas += 1
            continue
        ra, rb = raiz(a), raiz(b)
        if ra == rb:
            anillos += 1
        else:
            padre[ra] = rb
    return {'topologia': 'anillo' if anillos else 'radial', 'caminos_cerrados': anillos, 'enlaces_abiertos': abiertas}


def caracteristicas_por_sistema(elementos: Iterable[Mapping[str, Any]], *,
                                sistemas: Mapping[str, Mapping[str, Any]] | None = None,
                                ramas: Mapping[str, Iterable[tuple[str, str, bool]]] | None = None) -> dict[str, Any]:
    """La descripción de cada sistema del art. 8.2: tipo de sistema por su neutro, topología, niveles de tensión y la
    tecnología de conductores, postes, transformadores, lámparas y equipos de protección y seccionamiento.

    ``sistemas``: por código, ``neutro`` («aislado» o «a_tierra»). ``ramas``: por sistema, ``(desde, hasta,
    cerrada)``. Lo que no se da queda en ``None`` con su hueco.
    """
    sistemas, ramas = sistemas or {}, ramas or {}
    tec: dict[str, dict[str, Counter]] = defaultdict(lambda: defaultdict(Counter))
    kv: dict[str, set[float]] = defaultdict(set)
    for e in elementos:
        s, clase = str(e.get('sistema') or 'sin sistema'), e.get('clase')
        if _num(e.get('kv')):
            kv[s].add(float(e['kv']))
        etiqueta = {'tramo_mt': 'conductores_mt', 'tramo_bt_sp': 'conductores_bt', 'tramo_bt_ap': 'conductores_bt',
                    'poste_mt': 'postes', 'poste_bt_sp': 'postes', 'poste_bt_ap': 'postes', 'sed': 'transformadores',
                    'lampara': 'lamparas', 'epys': 'equipos_proteccion_seccionamiento'}.get(clase)
        if etiqueta:
            tipo = (_material(e.get('material')) if etiqueta == 'postes' else str(e.get('tipo') or 'sin tipo'))
            tec[s][etiqueta][tipo] += _num(e.get('cantidad')) or 1
    out: dict[str, Any] = {}
    huecos = []
    for s in sorted(set(tec) | set(sistemas) | set(ramas)):
        neutro = str((sistemas.get(s) or {}).get('neutro') or '').lower()
        tipo = ('delta neutro aislado' if 'aislad' in neutro else 'estrella neutro a tierra' if 'tierra' in neutro
                else None)
        if tipo is None:
            huecos.append({'sistema': s, 'campo': 'tipo de sistema', 'motivo': 'la estructura no dice el neutro'})
        topo = _topologia(ramas[s]) if s in ramas else None
        if topo is None:
            huecos.append({'sistema': s, 'campo': 'topología', 'motivo': 'sin la red del sistema'})
        tecnologia = {k: dict(v) for k, v in sorted(tec[s].items())}
        for etiqueta in ('conductores_mt', 'conductores_bt', 'postes', 'transformadores', 'lamparas',
                         'equipos_proteccion_seccionamiento'):
            if etiqueta not in tecnologia:
                huecos.append({'sistema': s, 'campo': etiqueta, 'motivo': 'la fuente no trae estos elementos'})
        out[s] = {'tipo_de_sistema': tipo, 'topologia': topo, 'niveles_kv': sorted(kv[s]), 'tecnologia': tecnologia}
    return {'sistemas': out, 'huecos': huecos}


def elementos_del_modelo(model: Any, sistema: str | None) -> tuple[list[dict[str, Any]], list[tuple[str, str, bool]]]:
    """Los elementos y las ramas de un alimentador convertido, para la Tabla N° 3 y la topología.

    El modelo trae los tramos de MT (aéreos o no), sus maniobras y sus SED; no trae postes, red de baja, alumbrado ni el
    propietario de la SED, que quedan como hueco en ``metrados_tabla_3``. El tipo de instalación de una maniobra es el
    del tramo en que está.
    """
    tramos = {l.section_id: l for l in model.lines}
    abiertos = {d.section_id for d in model.devices if int(getattr(d, 'on_off', 1) or 0) == 0}
    elementos: list[dict[str, Any]] = []
    ramas: list[tuple[str, str, bool]] = []
    for l in model.lines:
        elementos.append({'sistema': sistema, 'clase': 'tramo_mt', 'km': l.length_m / 1000,
                          'instalacion': 'aerea' if l.overhead else 'subterranea', 'tipo': l.source_type_code,
                          'kv': model.nominal_kv})
        ramas.append((l.from_node, l.to_node, l.section_id not in abiertos))
    for d in model.devices:
        tramo = tramos.get(d.section_id)
        elementos.append({'sistema': sistema, 'clase': 'epys', 'tipo': d.kind,
                          'instalacion': None if tramo is None else 'aerea' if tramo.overhead else 'subterranea'})
    for c in getattr(model, 'couplers', ()) or ():
        ramas.append((c.node_a, c.node_b, int(c.on_off or 0) == 1))
    for sed in model.seds:
        tramo = tramos.get(sed.section_id)
        elementos.append({'sistema': sistema, 'clase': 'sed', 'kva': sed.design_kva, 'tipo': f'{sed.design_kva:g} kVA',
                          'instalacion': None if tramo is None else 'aerea' if tramo.overhead else 'subterranea',
                          'propietario': None})
    return elementos, ramas


# ------------------------------------------------------------------ 072:RF-132 (arts. 8.3 y 8.4.g)
def estado_por_sistema(instalaciones: Iterable[Mapping[str, Any]], *, anio_00: int | None,
                       vida_util_anios: int | None) -> dict[str, Any]:
    """Antigüedad, conservación, estandarización y seguridad de las instalaciones de cada sistema (art. 8.3).

    Cada instalación: ``sistema``, ``anio_instalacion``, ``estado`` (bueno, regular, malo…), ``estandar`` (True si
    sigue la norma de la empresa) y ``distancias_seguridad`` (cumple o no_cumple). Lo que no trae se cuenta como «sin
    dato», no como bueno.
    """
    por: dict[str, dict[str, Any]] = {}
    for i in instalaciones:
        s = str(i.get('sistema') or 'sin sistema')
        r = por.setdefault(s, {'instalaciones': 0, 'edades': [], 'pasan_vida_util': 0, 'sin_antiguedad': 0,
                               'conservacion': Counter(), 'estandarizacion': Counter(), 'seguridad': Counter()})
        r['instalaciones'] += 1
        anio = i.get('anio_instalacion')
        tope = i.get('anio_instalacion_max')
        if isinstance(anio, int) and not isinstance(anio, bool) and anio_00 is not None:
            edad = anio_00 - anio
            r['edades'].append(edad)
            if vida_util_anios is not None and edad >= vida_util_anios:
                r['pasan_vida_util'] += 1
        elif isinstance(tope, int) and not isinstance(tope, bool) and anio_00 is not None:
            # 072:RF-183: la fuente solo acota el año (instalada a más tardar en ``tope``): la edad es una mínima y
            # pasa la vida útil solo si esa mínima ya la pasa.
            r.setdefault('edades_minimas', []).append(anio_00 - tope)
            if vida_util_anios is not None and anio_00 - tope >= vida_util_anios:
                r['pasan_vida_util'] += 1
        else:
            r['sin_antiguedad'] += 1
        r['conservacion'][str(i.get('estado') or 'sin dato').lower()] += 1
        est = i.get('estandar')
        r['estandarizacion']['estandar' if est is True else 'fuera de estándar' if est is False else 'sin dato'] += 1
        r['seguridad'][str(i.get('distancias_seguridad') or 'sin dato').lower()] += 1
    out = {}
    for s, r in sorted(por.items()):
        edades = r.pop('edades')
        minimas = r.pop('edades_minimas', [])
        out[s] = {**{k: dict(v) if isinstance(v, Counter) else v for k, v in r.items()},
                  'edad_media_anios': sum(edades) / len(edades) if edades else None,
                  'edad_maxima_anios': max(edades) if edades else None,
                  'con_edad_minima': len(minimas),
                  'edad_minima_media_anios': sum(minimas) / len(minimas) if minimas else None}
    avisos = [] if anio_00 is not None else ['sin el año 00 del estudio no se calcula la antigüedad']
    return {'sistemas': out, 'avisos': avisos}


def remodelacion_por_fallas(fallas: Mapping[str, Mapping[str, Any]], *, anios_periodo: float,
                            umbral_fallas_anio: float | None, primer_anio: int) -> tuple[list[dict[str, Any]], list[str]]:
    """Remodelación del elemento con fallas frecuentes (art. 8.4.g): las fallas del histórico de interrupciones de cada
    elemento (``fallas[elemento] = {'alimentador', 'fallas'}``) entre los años del periodo, frente al umbral anual del
    perfil. Sin umbral no se juzga: cualquier número inventado decidiría qué se remodela."""
    from .pide_rubros import alternativa as _alternativa   # la misma forma de alternativa que los demás rubros (072:RF-118)

    if umbral_fallas_anio is None:
        return [], ['el perfil no da el umbral de fallas por año: la remodelación por fallas frecuentes no se juzga']
    if not anios_periodo or anios_periodo <= 0:
        return [], ['el histórico de interrupciones no dice su periodo: las fallas por año no se calculan']
    out = []
    for elemento, f in sorted(fallas.items()):
        n = _num(f.get('fallas')) or 0.0
        tasa = n / anios_periodo
        if tasa >= umbral_fallas_anio:
            motivo = f'fallas frecuentes: {tasa:.2f} por año (umbral {umbral_fallas_anio:g})'
            out.append(_alternativa('remodelacion', f.get('alimentador'), elemento, 'fallas_frecuentes',
                                    [f'{elemento}: {motivo}'], anio=primer_anio, motivo=motivo))
    return out, []


# ------------------------------------------------------------------ 072:RF-133 (arts. 8.1 y 8.4)
def diagnostico_en_contingencia(contingencias: Iterable[Mapping[str, Any]], *, tension_min_pu: float | None,
                                cargabilidad_max_pct: float | None,
                                kw_sin_servir_max: float | None) -> dict[str, Any]:
    """Cada contingencia simulada frente a los límites de emergencia del perfil (art. 8.4).

    Cada contingencia: ``elemento`` (lo que sale de servicio), ``alimentador``, ``vm_min_pu``,
    ``cargabilidad_max_pct``, ``kw_sin_servir`` y ``recuperada_por`` (la maniobra de respaldo, si hubo). Un límite que
    el perfil no da no se juzga y se dice.
    """
    resultados, sin_limite = [], set()
    for c in contingencias:
        violaciones = []
        for campo, limite, comparar, texto in (
                ('vm_min_pu', tension_min_pu, lambda v, l: v < l, 'tensión bajo el límite de emergencia'),
                ('cargabilidad_max_pct', cargabilidad_max_pct, lambda v, l: v > l, 'cargabilidad sobre el límite'),
                ('kw_sin_servir', kw_sin_servir_max, lambda v, l: v > l, 'carga sin servir')):
            v = _num(c.get(campo))
            if limite is None:
                sin_limite.add(campo)
            elif v is not None and comparar(v, limite):
                violaciones.append({'campo': campo, 'valor': v, 'limite': limite, 'detalle': texto})
        resultados.append({'elemento': c.get('elemento'), 'alimentador': c.get('alimentador'),
                           'recuperada_por': c.get('recuperada_por'), 'cumple': not violaciones,
                           'violaciones': violaciones})
    avisos = [f'el perfil no da el límite de emergencia de {campo}: no se juzga' for campo in sorted(sin_limite)]
    return {'contingencias': resultados, 'cumplen': sum(r['cumple'] for r in resultados),
            'no_cumplen': sum(not r['cumple'] for r in resultados), 'avisos': avisos}


def perdidas_de_energia(perdidas_kw: float | None, factor_perdidas: float | None) -> dict[str, Any]:
    """Las pérdidas de energía del año base = pérdidas de potencia en máxima × 8 760 h × factor de pérdidas (art.
    8.4). El factor de pérdidas lo da el perfil: sin él, la energía queda vacía con su motivo."""
    if perdidas_kw is None:
        return {'mwh': None, 'motivo': 'el flujo no dio las pérdidas de potencia'}
    if factor_perdidas is None:
        return {'mwh': None, 'motivo': 'el perfil no da el factor de pérdidas'}
    return {'mwh': perdidas_kw * HORAS_ANIO * factor_perdidas / 1000, 'motivo': None}


# ------------------------------------------------------------------ 072:RF-134 (art. 8.4.b)
def perfiles_pq(tramos: Iterable[Mapping[str, Any]], *, cargabilidad_max_pct: float,
                fp_objetivo: float | None) -> dict[str, Any]:
    """El perfil de P y Q a lo largo de cada alimentador en máxima, desde la cabecera (art. 8.4.b).

    Cada tramo: ``alimentador``, ``tramo``, ``distancia_km`` (desde la cabecera), ``p_kw``, ``q_kvar`` y
    ``cargabilidad_pct``. La compensación que falta es la Q de cabecera por encima de la que deja el factor de potencia
    objetivo del perfil: Q − P·tan(acos fp).
    """
    por: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for t in tramos:
        por[str(t.get('alimentador'))].append(t)
    out = {}
    for alim, lista in sorted(por.items()):
        lista = sorted(lista, key=lambda t: _num(t.get('distancia_km')) or 0.0)
        perfil = []
        for t in lista:
            p, q = _num(t.get('p_kw')), _num(t.get('q_kvar'))
            s = math.hypot(p, q) if p is not None and q is not None else None
            perfil.append({'tramo': t.get('tramo'), 'distancia_km': _num(t.get('distancia_km')), 'p_kw': p, 'q_kvar': q,
                           'fp': abs(p) / s if s else None, 'cargabilidad_pct': _num(t.get('cargabilidad_pct'))})
        cab = perfil[0]
        faltan_kvar = None
        if fp_objetivo and cab['p_kw'] is not None and cab['q_kvar'] is not None:
            faltan_kvar = max(0.0, cab['q_kvar'] - abs(cab['p_kw']) * math.tan(math.acos(fp_objetivo)))
        out[alim] = {'perfil': perfil, 'fp_cabecera': cab['fp'], 'kvar_para_fp_objetivo': faltan_kvar,
                     'sobre_cargabilidad': [x['tramo'] for x in perfil
                                            if x['cargabilidad_pct'] is not None
                                            and x['cargabilidad_pct'] > cargabilidad_max_pct],
                     'cargabilidad_max_pct': max((x['cargabilidad_pct'] for x in perfil
                                                  if x['cargabilidad_pct'] is not None), default=None)}
    return {'alimentadores': out,
            'avisos': [] if fp_objetivo else ['el perfil no da el factor de potencia objetivo: la compensación que '
                                              'falta no se calcula']}


# ------------------------------------------------------------------ 072:RF-135 (art. 8.4.c, Tabla N° 4, Formato N° 05)
COMPONENTES_TECNICAS = ('SED', 'redes_SP', 'redes_AP')
COLUMNAS_TABLA_4 = ('Nivel', *[f'Energía {c}' for c in ('Técnicas SED', 'Redes SP', 'Redes AP', 'No Técnicas', 'Total')],
                    *[f'Potencia {c}' for c in ('Técnicas SED', 'Redes SP', 'Redes AP', 'No Técnicas', 'Total')])


def _porcentajes(n: Mapping[str, Any], magnitud: str) -> tuple[list[float | None], str | None]:
    """Técnicas por componente, no técnicas y total, en % del ingreso al nivel."""
    ingreso = _num(n.get(f'ingreso_{magnitud}'))
    total = _num(n.get(f'total_{magnitud}'))
    tecnicas = n.get(f'tecnicas_{magnitud}') or {}
    if not ingreso:
        return [None] * 5, f'sin el ingreso de {magnitud} al nivel'
    comp = [_num(tecnicas.get(c)) for c in COMPONENTES_TECNICAS]
    pct = [None if v is None else 100 * v / ingreso for v in comp]
    motivo = None
    if total is None:
        motivo = f'sin las pérdidas totales de {magnitud} (ingreso menos ventas)'
        no_tec = None
    elif any(v is None for v in comp):
        motivo = 'falta una componente técnica: las no técnicas no se deducen'
        no_tec = None
    else:
        no_tec = 100 * (total - sum(comp)) / ingreso
    return [*pct, no_tec, None if total is None else 100 * total / ingreso], motivo


def balance_de_perdidas(sistemas: Mapping[str, Mapping[str, Mapping[str, Any]]], *,
                        reconocidas: Mapping[str, Mapping[str, float]] | None = None) -> dict[str, Any]:
    """Las pérdidas de energía y potencia, técnicas y no técnicas, por nivel, frente a las reconocidas (art. 8.4.c).

    ``sistemas[codigo][nivel]`` (nivel MT o BT): ``ingreso_mwh``, ``ingreso_kw``, ``total_mwh`` y ``total_kw`` (las
    pérdidas totales: ingreso menos ventas) y ``tecnicas_mwh`` / ``tecnicas_kw`` por componente (SED, redes_SP,
    redes_AP). No técnicas = total − técnicas. La empresa suma los sistemas en valor absoluto antes de dividir.
    ``reconocidas[nivel]``: ``energia_pct`` y ``potencia_pct`` del VAD.
    """
    huecos, f05, frente = [], [], []
    acumulado: dict[str, dict[str, Any]] = {}
    for codigo, niveles in sorted(sistemas.items()):
        for nivel in ('MT', 'BT'):
            n = niveles.get(nivel)
            if not n:
                huecos.append({'sistema': codigo, 'nivel': nivel, 'motivo': 'sin el balance de este nivel'})
                continue
            e, me = _porcentajes(n, 'mwh')
            p, mp = _porcentajes(n, 'kw')
            for m in {me, mp} - {None}:
                huecos.append({'sistema': codigo, 'nivel': nivel, 'motivo': m})
            f05.append([codigo, nivel, *e, *p])
            a = acumulado.setdefault(nivel, {'ingreso_mwh': 0.0, 'ingreso_kw': 0.0, 'total_mwh': 0.0, 'total_kw': 0.0,
                                             'tecnicas_mwh': defaultdict(float), 'tecnicas_kw': defaultdict(float),
                                             'incompleto': set()})
            for mag in ('mwh', 'kw'):
                for k in (f'ingreso_{mag}', f'total_{mag}'):
                    v = _num(n.get(k))
                    if v is None:
                        a['incompleto'].add(k)
                    else:
                        a[k] += v
                for c in COMPONENTES_TECNICAS:
                    v = _num((n.get(f'tecnicas_{mag}') or {}).get(c))
                    if v is None:
                        a['incompleto'].add(f'{c}_{mag}')
                    else:
                        a[f'tecnicas_{mag}'][c] += v
    tabla = []
    for nivel in ('MT', 'BT'):
        a = acumulado.get(nivel)
        if a is None:
            tabla.append([nivel, *[None] * 10])
            continue
        agregado = {k: (None if k in a['incompleto'] else v) for k, v in a.items() if k.startswith(('ingreso', 'total'))}
        for mag in ('mwh', 'kw'):
            agregado[f'tecnicas_{mag}'] = {c: (None if f'{c}_{mag}' in a['incompleto'] else a[f'tecnicas_{mag}'][c])
                                           for c in COMPONENTES_TECNICAS}
        e, _ = _porcentajes(agregado, 'mwh')
        p, _ = _porcentajes(agregado, 'kw')
        tabla.append([nivel, *e, *p])
        r = (reconocidas or {}).get(nivel) or {}
        for magnitud, total, clave in (('energía', e[4], 'energia_pct'), ('potencia', p[4], 'potencia_pct')):
            if total is not None and r.get(clave) is not None:
                frente.append({'nivel': nivel, 'magnitud': magnitud, 'pct': total, 'reconocidas_pct': r[clave],
                               'exceso_pct': total - r[clave]})
    return {'tabla_4': [list(COLUMNAS_TABLA_4), *tabla],
            'f05': [['Sistema', *COLUMNAS_TABLA_4], *f05], 'frente_al_vad': frente, 'huecos': huecos,
            'nota': 'Los porcentajes serán referidos al ingreso en cada nivel de tensión.'}


# ------------------------------------------------------------------ 072:RF-136 (arts. 8.4.d y 8.4.e)
#: Equipos que maniobran con carga; un seccionador solo transfiere con el tramo desenergizado.
BAJO_CARGA = ('interruptor', 'reconectador', 'seccionador_bajo_carga')
TRANSFERIBLES = (*BAJO_CARGA, 'seccionador')


def enlaces_y_reconfiguracion(enlaces: Iterable[Mapping[str, Any]], alimentadores: Mapping[str, Mapping[str, Any]], *,
                              cargabilidad_max_pct: float) -> dict[str, Any]:
    """Los enlaces entre alimentadores de una misma SET y con otra SET, con su equipo (art. 8.4.e), y la
    reconfiguración que equilibra la cargabilidad de los dos alimentadores enlazados (art. 8.4.d).

    ``enlaces``: ``punto``, ``a``, ``b`` y ``equipo`` (tipo). ``alimentadores``: por nombre, ``set``, ``kw`` y
    ``cargabilidad_pct`` de cabecera. La carga que se transfiere es la que deja a los dos con la misma cargabilidad:
    x = (P_a·C_b − P_b·C_a) / (C_a + C_b), con C = P / cargabilidad. Se propone solo si el donante pasa su límite, el
    equipo permite la transferencia y el receptor queda bajo el límite; la sección exacta que se pasa la decide la
    escalera de obras (098), que mide el flujo.
    """
    tabla, propuestas = [], []
    for e in enlaces:
        a, b = alimentadores.get(e.get('a')) or {}, alimentadores.get(e.get('b')) or {}
        equipo = str(e.get('equipo') or '').lower()
        sa, sb = a.get('set'), b.get('set')
        tabla.append({'punto': e.get('punto'), 'a': e.get('a'), 'b': e.get('b'), 'equipo': equipo or None,
                      'ambito': None if not sa or not sb else 'misma SET' if sa == sb else 'otra SET',
                      'transferible': equipo in TRANSFERIBLES, 'bajo_carga': equipo in BAJO_CARGA})
        pa, pb, ca_pct, cb_pct = (_num(a.get('kw')), _num(b.get('kw')), _num(a.get('cargabilidad_pct')),
                                  _num(b.get('cargabilidad_pct')))
        if equipo not in TRANSFERIBLES or None in (pa, pb, ca_pct, cb_pct) or not ca_pct or not cb_pct:
            continue
        cap_a, cap_b = pa * 100 / ca_pct, pb * 100 / cb_pct
        x = (pa * cap_b - pb * cap_a) / (cap_a + cap_b)
        donante, receptor, kw = (e['a'], e['b'], x) if x > 0 else (e['b'], e['a'], -x)
        d_pct = alimentadores[donante]['cargabilidad_pct']
        cap_r = cap_b if receptor == e['b'] else cap_a
        r_despues = 100 * (alimentadores[receptor]['kw'] + kw) / cap_r
        if d_pct > cargabilidad_max_pct and r_despues <= cargabilidad_max_pct:
            propuestas.append({'punto': e.get('punto'), 'donante': donante, 'receptor': receptor, 'kw': kw,
                               'cargabilidad_despues_pct': r_despues, 'equipo': equipo,
                               'maniobra': 'bajo carga' if equipo in BAJO_CARGA else 'con el tramo desenergizado'})
    return {'enlaces': tabla, 'reconfiguraciones': propuestas,
            'resumen': Counter(t['ambito'] or 'sin SET' for t in tabla)}


# ------------------------------------------------------------------ 072:RF-137 (art. 8.4.f)
def maniobra_y_coordinacion(equipos: Iterable[Mapping[str, Any]], carga_kw: Mapping[str, float], *,
                            coordinacion: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Las opciones de maniobra de cada alimentador y su eficiencia, con la coordinación de la 049 (art. 8.4.f).

    ``equipos``: ``codigo``, ``alimentador``, ``tipo`` y ``kw_aguas_abajo`` (la carga que separa). La flexibilidad es
    la mayor carga que un equipo separa frente a la del alimentador; lo que queda entre la cabecera y ese equipo no se
    puede seccionar sin cortar todo el alimentador. ``coordinacion``: lo que devolvió
    ``protecciones.evaluar_coordinacion``; sin ella, la selectividad no se juzga y se dice.
    """
    por: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for e in equipos:
        por[str(e.get('alimentador'))].append(e)
    violaciones = (coordinacion or {}).get('violaciones') or []
    out = {}
    for alim in sorted(set(por) | set(carga_kw)):
        lista = por.get(alim, [])
        total = _num(carga_kw.get(alim))
        separa = [v for e in lista if (v := _num(e.get('kw_aguas_abajo'))) is not None]
        mayor = max(separa, default=None)
        codigos = {str(e.get('codigo')) for e in lista}
        out[alim] = {'opciones': len(lista), 'por_tipo': dict(Counter(str(e.get('tipo')) for e in lista)),
                     'kw_mayor_separable': mayor,
                     'kw_no_seccionable': None if total is None or mayor is None else max(0.0, total - mayor),
                     'flexibilidad_pct': None if not total or mayor is None else 100 * mayor / total,
                     'coordinacion': None if coordinacion is None else {
                         'estado': coordinacion.get('estado'),
                         'violaciones': [v for v in violaciones if str(v.get('dispositivo')) in codigos]}}
    return {'alimentadores': out,
            'avisos': [] if coordinacion is not None else [
                'sin el estudio de protecciones: la coordinación y la selectividad no se juzgan']}  # spec 049


# ------------------------------------------------------------------ 072:RF-138 (arts. 8.4.i y 8.5)
def _anio_de(v: Any) -> int | None:
    if isinstance(v, (_dt.date, _dt.datetime)):
        return v.year
    try:
        return _dt.date.fromisoformat(str(v)[:10]).year
    except ValueError:
        return None


def indicadores_de_continuidad(interrupciones: Iterable[Mapping[str, Any]], *, anio: int,
                               clientes_por_sed: Mapping[str, int], alimentador_de_sed: Mapping[str, str],
                               duracion_minima_h: float | None = None) -> dict[str, Any]:
    """SAIFI, SAIDI, N y D de cada alimentador en el periodo anual (art. 8.4.i).

    Cada interrupción: ``alimentador``, ``inicio`` (fecha), ``duracion_h`` y, si el registro lo dice, ``seds``
    afectadas. SAIFI = Σ clientes afectados / clientes; SAIDI = Σ clientes afectados × horas / clientes. N y D son los
    del cliente más afectado: con las SED de cada interrupción, el de la SED con más interrupciones y más horas; sin
    ellas, el registro no dice a qué clientes tocó y se toma que a todos (cota superior), y así se anota.
    """
    clientes_alim: dict[str, int] = defaultdict(int)
    seds_de: dict[str, list[str]] = defaultdict(list)
    for sed, alim in alimentador_de_sed.items():
        clientes_alim[alim] += int(clientes_por_sed.get(sed) or 0)
        seds_de[alim].append(sed)
    n_sed: dict[str, int] = defaultdict(int)
    d_sed: dict[str, float] = defaultdict(float)
    sumas: dict[str, list[float]] = defaultdict(lambda: [0.0, 0.0])
    cota_superior: set[str] = set()
    excluidas = Counter()
    for i in interrupciones:
        alim, h = str(i.get('alimentador')), _num(i.get('duracion_h'))
        if _anio_de(i.get('inicio')) != anio:
            excluidas['fuera del año'] += 1
            continue
        if h is None:
            excluidas['sin duración'] += 1
            continue
        if duracion_minima_h is not None and h < duracion_minima_h:
            excluidas['más corta que la duración mínima del perfil'] += 1
            continue
        if alim not in seds_de:
            excluidas['alimentador sin SED con clientes'] += 1
            continue
        seds = [s for s in (i.get('seds') or ()) if s in clientes_por_sed] or None
        if seds is None:
            cota_superior.add(alim)
        afectadas = seds or seds_de[alim]
        clientes = sum(int(clientes_por_sed.get(s) or 0) for s in afectadas)
        sumas[alim][0] += clientes
        sumas[alim][1] += clientes * h
        for s in afectadas:
            n_sed[s] += 1
            d_sed[s] += h
    out = {}
    for alim in sorted(seds_de):
        total = clientes_alim[alim]
        out[alim] = {'clientes': total,
                     'saifi': sumas[alim][0] / total if total else None,
                     'saidi': sumas[alim][1] / total if total else None,
                     'n': max((n_sed[s] for s in seds_de[alim]), default=0),
                     'd': max((d_sed[s] for s in seds_de[alim]), default=0.0),
                     'n_d_cota_superior': alim in cota_superior}
    return {'anio': anio, 'alimentadores': out, 'excluidas': dict(excluidas),
            'nota': ('N y D del cliente más afectado; marcados como cota superior donde el registro no dice qué SED '
                     'tocó cada interrupción.')}


def interrupciones_del_historico(titulos: Sequence[Any], filas: Sequence[Sequence[Any]],
                                 alimentadores: Sequence[str] = ()) -> list[dict[str, Any]]:
    """Las interrupciones del libro histórico de la empresa con las mismas columnas que reconoce la spec 012, para que
    el PIDE y la confiabilidad lean el libro del mismo modo (programadas incluidas: la NTCSE las cuenta)."""
    from . import historico_interrupciones as H

    c = H.reconocer_columnas(titulos, filas, alimentadores)
    if 'fecha_inicio' not in c or 'alimentador' not in c:
        return []
    factores = {k: H.factor_horas(titulos[c[k]]) for k in ('duracion', 'duracion_total') if k in c}
    out = []
    for fila in filas:
        ini = H.momento(H.celda(fila, c['fecha_inicio']), H.celda(fila, c.get('hora_inicio', -1)))
        if ini is None:
            continue
        h1 = H.duracion_h(c, fila, ini, 'fecha_fin', 'hora_fin', 'duracion', factores)
        ht = H.duracion_h(c, fila, ini, 'fecha_fin_total', 'hora_fin_total', 'duracion_total', factores)
        textos = [H.celda(fila, c[k]) for k in ('subcausa', 'causa') if k in c]
        # 072:RF-184: la clase del elemento que falló sale de la causa, con la misma regla de la spec 012; lo programado y
        # lo que nace fuera de la red de la empresa no es una falla de sus instalaciones (art. 8.4.g).
        out.append({'alimentador': H.clave_alimentador(H.celda(fila, c['alimentador'])), 'inicio': ini,
                    'duracion_h': ht if ht is not None and (h1 is None or ht >= h1) else h1,
                    'clase': H.clase_de_causa(textos) if textos else None,
                    'programada': H.es_programada(H.celda(fila, c['programada'])) if 'programada' in c else None,
                    'fuera_de_la_red': H.fuera_de_la_red(textos) if textos else None})
    return out


def tabla_5(continuidad: Mapping[str, Any], sistema_de: Mapping[str, str],
            centro_de: Mapping[str, str] | None = None) -> dict[str, list[list[Any]]]:
    """La Tabla N° 5 (por sistema: SAIFI y SAIDI del conjunto, N y D del cliente más afectado) y el Formato N° 06 (por
    alimentador, con su centro de transformación)."""
    centro_de = centro_de or {}
    por_sis: dict[str, list[float]] = defaultdict(lambda: [0.0, 0.0, 0.0, 0.0, 0.0])
    f06 = [['Sistema', 'Centro de transformación', 'Alimentador', 'SAIFI interrupciones/año', 'SAIDI horas/año',
            'N interrupciones/año', 'D horas/año', 'N y D cota superior']]
    for alim, r in sorted(continuidad['alimentadores'].items()):
        s = sistema_de.get(alim)
        f06.append([s, centro_de.get(alim), alim, r['saifi'], r['saidi'], r['n'], r['d'], r['n_d_cota_superior']])
        a = por_sis[s or 'sin sistema']
        a[0] += r['clientes']
        a[1] += (r['saifi'] or 0.0) * r['clientes']
        a[2] += (r['saidi'] or 0.0) * r['clientes']
        a[3], a[4] = max(a[3], r['n']), max(a[4], r['d'])
    t5 = [['Sistema', 'SAIFI interrupciones/año', 'SAIDI horas/año', 'N interrupciones/año', 'D horas/año']]
    for s, (cl, fr, du, n, d) in sorted(por_sis.items()):
        t5.append([s, fr / cl if cl else None, du / cl if cl else None, n, d])
    return {'tabla_5': t5, 'f06': f06}


def confiabilidad_inadecuada(continuidad: Mapping[str, Any], tolerancia: Mapping[str, float] | None) -> list[Problema]:
    """Aclaración de RF-138 (art. 8.5): el alimentador con SAIFI, SAIDI, N o D sobre su tolerancia del perfil."""
    out = []
    for alim, r in sorted(continuidad['alimentadores'].items()):
        for campo in ('saifi', 'saidi', 'n', 'd'):
            limite = (tolerancia or {}).get(campo)
            v = r.get(campo)
            if limite is not None and v is not None and v > limite:
                out.append(Problema('confiabilidad', alim, float(v), float(limite), 'confiabilidad_fuera_de_tolerancia',
                                    f'{campo.upper()} {v:.2f} sobre la tolerancia {limite:g}'))
    return out


def escenario_base(caracteristicas: Mapping[str, Any], estado: Mapping[str, Any], problemas: Iterable[Problema],
                   sistema_de: Callable[[str], str | None] | Mapping[str, str]) -> dict[str, Any]:
    """El punto de partida del art. 8.5: por sistema, sus características, su estado y sus condiciones inadecuadas
    por cargabilidad, tensión y confiabilidad, con su causa."""
    ubicar = sistema_de.get if isinstance(sistema_de, Mapping) else sistema_de
    sistemas = set(caracteristicas.get('sistemas') or {}) | set(estado.get('sistemas') or {})
    base = {s: {'caracteristicas': (caracteristicas.get('sistemas') or {}).get(s),
                'estado': (estado.get('sistemas') or {}).get(s),
                'condiciones_inadecuadas': {'cargabilidad': [], 'tension': [], 'confiabilidad': [], 'otras': []}}
            for s in sistemas}
    for p in problemas:
        s = ubicar(p.elemento) or 'sin sistema'
        grupo = ('cargabilidad' if p.tipo in ('cargabilidad', 'transformador') else
                 p.tipo if p.tipo in ('tension', 'confiabilidad') else 'otras')
        base.setdefault(s, {'caracteristicas': None, 'estado': None,
                            'condiciones_inadecuadas': {'cargabilidad': [], 'tension': [], 'confiabilidad': [],
                                                        'otras': []}})
        base[s]['condiciones_inadecuadas'][grupo].append(
            {'elemento': p.elemento, 'valor': p.valor, 'limite': p.limite, 'causa': p.causa, 'evidencia': p.evidencia})
    return {'sistemas': dict(sorted(base.items()))}


# ------------------------------------------------------------------ 072:RF-139 (art. 8.4.a, Formatos N° 03 y 04)
def formatos_03_04(empresa: str | None, sistemas: Mapping[str, Mapping[str, Any]], *, f03: Sequence[Sequence[Any]],
                   f04: Sequence[Sequence[Any]], sistema_de: Mapping[str, str],
                   sed_pq: Mapping[str, Mapping[str, float]] | None = None,
                   red_bt: Mapping[str, Mapping[str, Any]] | None = None) -> dict[str, list[list[Any]]]:
    """Los Formatos N° 03 y 04 por sistema con la cabecera del Anexo y su nota (art. 8.4.a).

    ``f03`` y ``f04``: las filas de ``formatos_pide.filas_de_obras`` y ``filas_de_baja`` (el alimentador en la segunda
    columna). En el N° 04, la demanda máxima y el factor de potencia de la SED salen de ``sed_pq`` (``p_kw`` y
    ``q_kvar`` del flujo); sin ellos quedan vacíos. Con ``red_bt`` (072:RF-185, de :func:`caida_y_perdidas_bt`), la
    longitud de todos sus circuitos y la caída máxima: la de la barra de baja más la de su red hasta el extremo.
    """
    sed_pq = sed_pq or {}
    red_bt = red_bt or {}

    def bloque(filas, cabecera, nota, completar=None):
        por: dict[str | None, list[list[Any]]] = defaultdict(list)
        for f in filas:
            f = list(f)
            if completar:
                completar(f)
            por[sistema_de.get(f[1])].append(f)
        hoja: list[list[Any]] = []
        for s, lista in sorted(por.items(), key=lambda x: str(x[0])):
            info = sistemas.get(s) or {}
            hoja += [['Empresa', 'Nombre:', empresa],
                     ['Sistema Eléctrico', 'Código:', s, 'Nombre:', info.get('nombre'), 'Sector:', info.get('sector')],
                     list(cabecera), *lista, [nota], []]
        return hoja

    def con_pq(f: list[Any]) -> None:
        pq = sed_pq.get(f[2]) or {}
        p, q = _num(pq.get('p_kw')), _num(pq.get('q_kvar'))
        if p is not None:
            f[4] = p / 1000
            if q is not None and math.hypot(p, q):
                f[5] = abs(p) / math.hypot(p, q)
        bt = red_bt.get(f[2]) or {}
        if _num(bt.get('km')) is not None:
            f[7] = bt['km']
        if _num(bt.get('caida_pct')) is not None and _num(f[8]) is not None:
            f[8] = round(float(f[8]) + bt['caida_pct'], 2)

    cab03 = ('Centro de Transformación', 'Código de Alimentador', 'Nivel de Tensión kV', 'Demanda Máxima MW',
             'Factor de Potencia (fp)', 'Factor de Carga (fc)', 'Longitud km', 'Caída de Tensión Máxima (%)')
    cab04 = ('Centro de Transformación', 'Código de Alimentador', 'Código de SED', 'Nivel de Tensión en Baja Tensión kV',
             'Demanda Máxima SED MW', 'Factor de Potencia SED (fp)', 'Factor de Carga SED (fc)', 'Longitud km',
             'Caída de Tensión Máxima (%)')
    return {'F03': bloque(f03, cab03, NOTA_MAXIMA), 'F04': bloque(f04, cab04, NOTA_F04, con_pq)}


# ------------------------------------------------------------------ 072:RF-182 (art. 8.2, Tabla N° 3, Formato N° 02)
#: Lo que dice que una SED es de caseta o subterránea, o de poste, en la descripción de su código VNR.
_SUBTERRANEA = ('SUBTERR', 'CASETA', 'COMPACTA', 'PEDESTAL', 'CONVENCIONAL')
_AEREA = ('AEREA', 'AÉREA', 'MONOPOSTE', 'BIPOSTE', 'POSTE', 'TRIPOSTE')


def _instalacion_de_texto(texto: str) -> str | None:
    t = (texto or '').upper()
    if any(p in t for p in _SUBTERRANEA):
        return 'subterranea'
    if any(p in t for p in _AEREA):
        return 'aerea'
    return None


def _material_de(e: Any, texto: str) -> str:
    """El material de un poste: el de su descripción VNR («POSTE DE CONCRETO …») y, sin ella, el de ``CodMaterial``."""
    return texto or str((getattr(e, 'datos', None) or {}).get('material') or '')


def elementos_del_expediente(elementos: Iterable[Any], *, descripcion: Callable[[str], str] | None = None,
                             seds_terceros: Iterable[Mapping[str, Any]] = ()) -> tuple[list[dict[str, Any]],
                                                                                       list[dict[str, Any]]]:
    """Los elementos de la Tabla N° 3 desde el inventario del expediente VNR-GIS (``vnr_expediente.inventario``).

    El modelo convertido para DIgSILENT no trae postes, red de baja, alumbrado ni el propietario de la SED; el expediente
    VNR-GIS de la empresa sí, con su tabla y su fila: las estructuras de MT y de BT son los postes (las de un tramo BT
    subterráneo son los postes exclusivos de la red subterránea de AP, RCD 232-2017, arts. 27.6 y 32.6), los tramos BT de
    servicio particular y de alumbrado son las redes SP y AP, las luminarias son los equipos de AP, y las SED de
    propiedad «T» son las de terceros. ``descripcion``: el texto de cada código VNR (``admCodigosNorma`` o el Anexo 2),
    con el material del poste, el tipo de la lámpara y la forma de la SED. Lo que el código no dice queda fuera de su
    columna y se cuenta en los huecos de ``metrados_tabla_3``.
    """
    texto = descripcion or (lambda _c: '')
    out: list[dict[str, Any]] = []
    huecos: list[dict[str, Any]] = []

    def inst(e: Any) -> str | None:
        sub = getattr(e, 'subterraneo', None)
        return None if sub is None else 'subterranea' if sub else 'aerea'

    for e in elementos:
        el, s = getattr(e, 'elemento', ''), getattr(e, 'sistema', '') or None
        datos = getattr(e, 'datos', None) or {}
        base = {'sistema': s, 'tipo': getattr(e, 'codigo', ''), 'origen': 'expediente VNR-GIS'}
        if el == 'tramo_mt':
            out.append({**base, 'clase': 'tramo_mt', 'km': e.cantidad, 'instalacion': inst(e)})
        elif el == 'equipo_mt':
            out.append({**base, 'clase': 'epys', 'instalacion': inst(e)})
        elif el == 'estructura':
            nivel = str(datos.get('nivel') or '').upper()
            clase = ('poste_mt' if nivel == 'MT' else 'poste_bt_ap' if datos.get('tramo_subterraneo') else 'poste_bt_sp')
            out.append({**base, 'clase': clase, 'material': _material_de(e, texto(e.codigo)), 'cantidad': e.cantidad})
        elif el == 'sed':
            out.append({**base, 'clase': 'sed', 'propietario': 'empresa', 'kva': datos.get('kva'),
                        'instalacion': _instalacion_de_texto(texto(e.codigo)), 'kv': None})
        elif el == 'tramo_bt':
            out.append({**base, 'clase': 'tramo_bt_sp', 'km': e.cantidad, 'instalacion': inst(e)})
        elif el == 'alumbrado_bt':
            out.append({**base, 'clase': 'tramo_bt_ap', 'km': e.cantidad, 'instalacion': inst(e)})
        elif el == 'luminaria':
            out.append({**base, 'clase': 'lampara', 'tipo': texto(e.codigo) or e.codigo, 'cantidad': e.cantidad})
    sin_kva = 0
    for t in seds_terceros:
        kva = _num(t.get('kva'))
        sin_kva += kva is None
        out.append({'sistema': t.get('sistema') or None, 'clase': 'sed', 'propietario': 'terceros', 'kva': kva,
                    'instalacion': _instalacion_de_texto(texto(str(t.get('codigo_vnr') or ''))),
                    'tipo': t.get('codigo_vnr'), 'origen': 'expediente VNR-GIS'})
    if sin_kva:
        huecos.append({'sistema': None, 'clase': 'sed', 'motivo': f'{sin_kva} SED de terceros sin potencia instalada en '
                                                                   'el expediente: cuentan en cantidad, no en kVA'})
    return out, huecos


def neutro_por_sistema(elementos: Iterable[Any]) -> dict[str, dict[str, Any]]:
    """El neutro de cada sistema deducido de su red MT en el expediente (art. 8.2, tipo de sistema).

    Regla (deducida, se anota): un sistema cuyos tramos MT llevan conductor neutro (``CodNormaNeutro`` en VNR-GIS) es
    estrella con el neutro a tierra; uno con tramos MT y ninguno con neutro opera en delta con el neutro aislado. La
    estructura de la empresa, si lo declara, manda sobre esta deducción.
    """
    km: dict[str, list[float]] = defaultdict(lambda: [0.0, 0.0])
    for e in elementos:
        el, s = getattr(e, 'elemento', ''), getattr(e, 'sistema', '')
        if not s:
            continue
        if el == 'tramo_mt':
            km[s][0] += float(e.cantidad or 0)
        elif el == 'neutro_mt':
            km[s][1] += float(e.cantidad or 0)
    return {s: {'neutro': 'a_tierra' if n > 0 else 'aislado', 'km_mt': t, 'km_neutro': n,
                'origen': 'deducido del conductor neutro de los tramos MT del expediente VNR-GIS'}
            for s, (t, n) in sorted(km.items()) if t > 0}


# ------------------------------------------------------------------ 072:RF-183 (art. 8.3, arts. 9.3.c y 12.4.c)
#: Ley de Concesiones Eléctricas (D.L. 25844), art. 77: el VNR se actualiza cada cuatro años.
PERIODO_VNR_ANIOS = 4


def instalaciones_del_expediente(elementos: Iterable[Any], *, anio_fijacion: int | None,
                                 conocido: Callable[[str], bool] | None = None,
                                 alimentador_de: Mapping[str, str] | None = None,
                                 clases: Iterable[str] = ('tramo_mt', 'sed', 'tramo_bt', 'equipo_mt')
                                 ) -> tuple[list[dict[str, Any]], list[str]]:
    """El estado de cada instalación del expediente VNR-GIS para el art. 8.3 y el rubro de remodelación (art. 12.4.c).

    VNR-GIS no guarda el año de instalación; sí su estado en el VNR (leyenda ESTADO_VNR: E existente, M modificado, N
    nuevo) y el año de la fijación (``AnhoFijacion``). Como el VNR se actualiza cada cuatro años (LCE, art. 77), lo
    «existente» o «modificado» ya estaba en la fijación anterior: se instaló a más tardar en ``anio_fijacion − 4``; lo
    «nuevo», a más tardar en ``anio_fijacion``. Es una cota del año (``anio_instalacion_max``), no el año: da la edad
    mínima con que se juzga la vida útil (deducido, se anota en ``origen_antiguedad``). La estandarización es si el
    código VNR del elemento es uno de la base de códigos de la norma (``conocido``); sin esa base, sin dato.
    ``alimentador_de``: la salida MT de VNR-GIS → el alimentador del proyecto.
    """
    alimentador_de = alimentador_de or {}
    avisos = []
    if anio_fijacion is None:
        avisos.append('el expediente no trae el año de la fijación (AnhoFijacion): la antigüedad no se acota')
    if conocido is None:
        avisos.append('sin la base de códigos de la norma del expediente: la estandarización queda sin dato')
    clases = set(clases)
    out = []
    for e in elementos:
        if getattr(e, 'elemento', '') not in clases:
            continue
        estado = str(getattr(e, 'estado', '') or '').upper()
        tope = None
        origen = None
        if anio_fijacion is not None:
            if estado == 'N':
                tope, origen = int(anio_fijacion), f'nuevo en la fijación VNR {anio_fijacion}'
            else:
                tope = int(anio_fijacion) - PERIODO_VNR_ANIOS
                origen = (f'{"modificado" if estado == "M" else "existente"} en la fijación VNR {anio_fijacion}: ya '
                          f'estaba en la de {tope} (LCE, art. 77)')
        salida = getattr(e, 'salida_mt', '') or ''
        out.append({'sistema': getattr(e, 'sistema', '') or None, 'elemento': f'{e.elemento} {e.fila}',
                    'alimentador': alimentador_de.get(salida, salida or None),
                    'anio_instalacion_max': tope, 'origen_antiguedad': origen,
                    'estandar': None if conocido is None else bool(conocido(e.codigo)),
                    'km': e.cantidad if getattr(e, 'unidad', '') == 'km' else None})
    return out, avisos


# ------------------------------------------------------------------ 072:RF-184 (art. 8.4.g)
def fallas_por_elemento(interrupciones: Iterable[Mapping[str, Any]]) -> tuple[dict[str, dict[str, Any]], float | None]:
    """Las fallas de cada elemento del histórico de interrupciones para ``remodelacion_por_fallas`` (art. 8.4.g).

    El histórico de la empresa nombra el alimentador y la causa, no el código del elemento: el elemento es la clase que
    dice la causa (línea, cable, transformador, fusible…) en ese alimentador, con la regla de la spec 012
    (``historico_interrupciones.clase_de_causa``). Solo cuentan las no programadas que nacen en la red de la empresa; una
    sin clase reconocible no se atribuye. Devuelve las fallas y el periodo en años (del primer al último registro).
    """
    fallas: dict[str, dict[str, Any]] = {}
    fechas = []
    for i in interrupciones:
        ini = i.get('inicio')
        if isinstance(ini, (_dt.date, _dt.datetime)):
            fechas.append(ini if isinstance(ini, _dt.datetime) else _dt.datetime.combine(ini, _dt.time()))
        if i.get('programada') is True or i.get('fuera_de_la_red') or not i.get('clase'):
            continue
        clave = f"{i['alimentador']} · {i['clase']}"
        f = fallas.setdefault(clave, {'alimentador': i['alimentador'], 'clase': i['clase'], 'fallas': 0})
        f['fallas'] += 1
    anios = None
    if len(fechas) >= 2:
        anios = max(1.0, (max(fechas) - min(fechas)).days / 365.25)
    elif fechas:
        anios = 1.0
    return dict(sorted(fallas.items())), anios


def fallas_del_historico(historico: Mapping[str, Any] | None) -> tuple[dict[str, dict[str, Any]], float | None]:
    """Las mismas fallas por alimentador y clase desde el histórico ya leído por la spec 012 (``base.conteos``: no
    programadas de MT de la red de la empresa, por clase de causa), con su periodo en años. Cuentan las sostenidas: una
    momentánea es un recierre que despeja, no una instalación que falla."""
    base = (historico or {}).get('base') or {}
    if not (historico or {}).get('reconocido') or not base.get('conteos'):
        return {}, None
    fallas = {}
    for alim, por_clase in sorted(base['conteos'].items()):
        for clase, (sostenidas, _momentaneas, _horas) in sorted(por_clase.items()):
            if sostenidas:
                fallas[f'{alim} · {clase}'] = {'alimentador': alim, 'clase': clase, 'fallas': sostenidas}
    return fallas, _num(base.get('anios'))


# ------------------------------------------------------------------ 072:RF-185 (arts. 8.4.a y 8.4.c, F04 y F05)
#: Resistividad a 20 °C de los conductores (IEC 60228): Ω·mm²/km.
RESISTIVIDAD = {'cobre': 17.241, 'aluminio': 28.264}


def resistencia_de_texto(texto: str) -> tuple[float | None, str | None]:
    """R (Ω/km) de la fase de un conductor por su descripción («3x35+1x25 mm² Al», «CU 16 MM2»): ρ / sección.

    La sección es la primera que el texto da por fase; el material, cobre si lo dice, aluminio si no (las redes de baja
    autoportantes son de aluminio). Sin sección no se calcula.
    """
    t = (texto or '').upper()
    m = re.search(r'\d\s*[X×]\s*(\d+(?:[.,]\d+)?)', t) or re.search(r'(\d+(?:[.,]\d+)?)\s*MM', t)
    if not m:
        return None, None
    seccion = float(m.group(1).replace(',', '.'))
    if seccion <= 0:
        return None, None
    material = 'cobre' if re.search(r'\bCU\b|COBRE|NYY|N2XOH|NLT', t) else 'aluminio'
    return RESISTIVIDAD[material] / seccion, material


def red_bt_por_sed(elementos: Iterable[Any], *, descripcion: Callable[[str], str] | None = None) -> dict[str, dict]:
    """La red de baja de cada SED del expediente VNR-GIS: km de SP y de AP, el circuito más largo y su resistencia.

    El circuito más largo es la mayor distancia por la red desde la SED (Dijkstra sobre los vértices de sus tramos BT,
    unidos donde coinciden); sin trazado, la distancia en línea recta al vértice más lejano. La resistencia es la media de
    los tramos SP ponderada por su longitud (:func:`resistencia_de_texto` con la descripción de su código).
    """
    texto = descripcion or (lambda _c: '')
    punto: dict[str, tuple[float, float]] = {}
    por: dict[str, dict[str, Any]] = {}
    for e in elementos:
        el = getattr(e, 'elemento', '')
        if el == 'sed' and getattr(e, 'x', None) is not None and getattr(e, 'y', None) is not None:
            punto[e.sed or e.fila] = (float(e.x), float(e.y))
        if el not in ('tramo_bt', 'alumbrado_bt') or not getattr(e, 'sed', ''):
            continue
        r = por.setdefault(e.sed, {'km_sp': 0.0, 'km_ap': 0.0, 'tramos': [], 'r_km': 0.0, 'km_con_r': 0.0})
        km = float(e.cantidad or 0)
        if el == 'tramo_bt':
            r['km_sp'] += km
            r['tramos'].append(tuple(tuple(map(float, p)) for p in (getattr(e, 'geometria', ()) or ())))
            ohm, _ = resistencia_de_texto(texto(e.codigo))
            if ohm is not None:
                r['r_km'] += ohm * km
                r['km_con_r'] += km
        else:
            r['km_ap'] += km
    out = {}
    for sed, r in sorted(por.items()):
        origen = punto.get(sed)
        km_max = None
        if origen is not None:
            nodos: dict[tuple, list] = defaultdict(list)
            todos = set()
            for g in r['tramos']:
                for a, b in zip(g, g[1:]):
                    ka, kb = (round(a[0], 1), round(a[1], 1)), (round(b[0], 1), round(b[1], 1))
                    d = math.dist(a, b) / 1000
                    nodos[ka].append((kb, d))
                    nodos[kb].append((ka, d))
                    todos |= {ka, kb}
            if todos:
                inicio = min(todos, key=lambda n: math.dist(n, origen))
                dist = {inicio: math.dist(inicio, origen) / 1000}
                pendientes = [(dist[inicio], inicio)]
                while pendientes:
                    d, n = heapq.heappop(pendientes)
                    if d > dist.get(n, math.inf):
                        continue
                    for m, w in nodos[n]:
                        if d + w < dist.get(m, math.inf):
                            dist[m] = d + w
                            heapq.heappush(pendientes, (d + w, m))
                km_max = max(dist.values())
        out[sed] = {'km_sp': r['km_sp'], 'km_ap': r['km_ap'], 'km': r['km_sp'] + r['km_ap'],
                    'km_max': km_max if km_max is not None else None,
                    'r_ohm_km': r['r_km'] / r['km_con_r'] if r['km_con_r'] else None}
    return out


def caida_y_perdidas_bt(red_bt: Mapping[str, Mapping[str, Any]], sed_pq: Mapping[str, Mapping[str, Any]], *,
                        v_kv: Mapping[str, float] | float, ap_kw: Mapping[str, float] | None = None
                        ) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]]]:
    """La caída de tensión al extremo de la red de baja y sus pérdidas técnicas SP y AP (deducidas, arts. 8.4.a y c).

    La red de baja no está en el modelo de DIgSILENT; con su longitud y su conductor (:func:`red_bt_por_sed`) y la P y
    la Q de la SED en máxima del flujo, se deduce con la carga repartida uniformemente a lo largo de los circuitos:

    * el circuito más largo (``km_max``) lleva la parte de la carga de su longitud: P_c = P·km_max/km_sp;
    * la caída en su extremo es la de esa carga concentrada en la mitad: ΔV % = 100·P_c·R·km_max / (2·V²);
    * las pérdidas de una carga repartida son un tercio de las de la carga al final; con km_sp/km_max circuitos
      iguales, ΔP = I²·R·km_max²/km_sp, con I = S/(√3·V). Las de AP, igual con su potencia (``ap_kw``) y su red.

    Lo deducido se marca con su origen; una SED sin P, sin conductor o sin red queda fuera y se nombra.
    """
    ap_kw = ap_kw or {}
    out, huecos = {}, []
    for sed, r in sorted(red_bt.items()):
        pq = sed_pq.get(sed) or {}
        p, q = _num(pq.get('p_kw')), _num(pq.get('q_kvar'))
        v = _num(v_kv.get(sed) if isinstance(v_kv, Mapping) else v_kv)
        ohm, km_sp, km_max = _num(r.get('r_ohm_km')), _num(r.get('km_sp')), _num(r.get('km_max'))
        fila = {'km': r.get('km'), 'caida_pct': None, 'perdidas_sp_kw': None, 'perdidas_ap_kw': None,
                'origen': 'deducido: carga repartida en la red BT del expediente VNR-GIS'}
        falta = [n for n, x in (('la P de la SED del flujo', p), ('la tensión de baja', v),
                                ('la sección del conductor', ohm), ('la red SP', km_sp or None),
                                ('el circuito más largo', km_max)) if x is None]
        if falta:
            huecos.append({'sistema': None, 'clase': f'SED {sed}', 'motivo': 'sin ' + ', '.join(falta)})
            out[sed] = fila
            continue
        km_max = min(km_max, km_sp)
        v_v = v * 1000.0
        p_c = p * km_max / km_sp
        fila['caida_pct'] = 100 * p_c * 1000.0 * ohm * km_max / (2 * v_v ** 2)
        s_kva = math.hypot(p, q or 0.0)
        i = s_kva * 1000.0 / (math.sqrt(3) * v_v)
        fila['perdidas_sp_kw'] = i ** 2 * ohm * km_max ** 2 / km_sp / 1000.0
        km_ap, pap = _num(r.get('km_ap')), _num(ap_kw.get(sed))
        if km_ap and pap is not None:
            i_ap = pap * 1000.0 / (math.sqrt(3) * v_v)
            fila['perdidas_ap_kw'] = i_ap ** 2 * ohm * km_ap / 3 / 1000.0
        elif km_ap:
            huecos.append({'sistema': None, 'clase': f'SED {sed}', 'motivo': 'sin la potencia de su alumbrado: sus '
                                                                             'pérdidas AP no se deducen'})
        out[sed] = fila
    return out, huecos


def tecnicas_bt_por_sistema(red: Mapping[str, Any], bt: Mapping[str, Mapping[str, Any]], *,
                            sistema_de: Mapping[str, str], factor_perdidas: float | None
                            ) -> dict[str, dict[str, dict[str, Any]]]:
    """Las pérdidas técnicas del nivel BT de cada sistema para la Tabla N° 4 (art. 8.4.c): las de los transformadores de
    distribución que da DIgSILENT (``red_anio_00['trafos']``) y las de las redes SP y AP deducidas
    (:func:`caida_y_perdidas_bt`); la energía, con el factor de pérdidas del perfil (:func:`perdidas_de_energia`). El
    ingreso al nivel es la P de las SED. Lo que falta deja su componente en None y ``balance_de_perdidas`` lo dice.
    """
    por: dict[str, dict[str, Any]] = {}

    def nivel(alim: str) -> dict[str, Any]:
        s = sistema_de.get(alim) or alim
        return por.setdefault(s, {'BT': {'ingreso_kw': 0.0, 'tecnicas_kw': {'SED': 0.0, 'redes_SP': 0.0,
                                                                            'redes_AP': 0.0}}})['BT']

    for t in (red.get('trafos') or {}).values():
        n = nivel(t.get('alimentador'))
        kw = _num(t.get('perdidas_kw'))
        n['tecnicas_kw']['SED'] = None if kw is None or n['tecnicas_kw']['SED'] is None else n['tecnicas_kw']['SED'] + kw
    for sed, s in (red.get('sed') or {}).items():
        n = nivel(s.get('alimentador'))
        p = _num(s.get('p_kw'))
        n['ingreso_kw'] = None if p is None or n['ingreso_kw'] is None else n['ingreso_kw'] + p
        b = bt.get(sed)
        for clave, comp in (('perdidas_sp_kw', 'redes_SP'), ('perdidas_ap_kw', 'redes_AP')):
            v = None if b is None else _num(b.get(clave))
            actual = n['tecnicas_kw'][comp]
            n['tecnicas_kw'][comp] = None if v is None or actual is None else actual + v
    for s in por.values():
        n = s['BT']
        n['tecnicas_mwh'] = {c: (perdidas_de_energia(v, factor_perdidas)['mwh'] if v is not None else None)
                             for c, v in n['tecnicas_kw'].items()}
        n['ingreso_mwh'] = None
    return por


# 002:RF-3 (09-12): vivía en pide.py y la confiabilidad la traía de aquí: un ciclo entre los dos módulos.
def problemas_tecnicos(*, anio: int, lineas: Iterable[Mapping[str, Any]] = (), equipos: Iterable[Mapping[str, Any]] = (),
                       transformadores: Iterable[Mapping[str, Any]] = (), t_ambiente_c: float | None = None,
                       vida_util_por_tipo: Mapping[str, float] | None = None, transformador_max_pct: float | None = None,
                       continuidad: Mapping[str, Any] | None = None, tolerancia: Mapping[str, float] | None = None
                       ) -> tuple[list[Problema], list[str]]:
    """042:RF-158: los problemas técnicos que el flujo no dice, además de la tensión y la sobrecarga de
    :func:`pide.diagnosticar`:

    - ``ampacidad``: un conductor (``lineas``: ``nombre``, ``corriente_a``, ``inom_a`` y, de su ficha o del perfil,
      ``t_max_c`` y ``t_ref_c``) que lleva más que su admisible a ``t_ambiente_c``;
    - ``vida_util``: un equipo (``equipos``: ``nombre``, ``tipo``, ``anio_fabricacion``) con más años que la vida útil
      de su tipo (``vida_util_por_tipo``, de la norma o del perfil);
    - ``capacidad``: un transformador o una SED (``nombre``, ``carga_kva``, ``kva``) sobre ``transformador_max_pct``;
    - ``confiabilidad``: un alimentador con SAIFI, SAIDI, N o D del histórico (``continuidad``, de
      :func:`indicadores_de_continuidad`) sobre su ``tolerancia``.

    Lo que falta para juzgar (la temperatura, la vida útil de un tipo) no se supone: se anota en los avisos.

    042:RF-158 (T111b): un tramo o un transformador medido por DIgSILENT trae su carga en % de la nominal
    (``cargabilidad_pct``, el ``c:loading``) y no su corriente: la ampacidad se juzga igual, con la nominal como 100 %, y
    la capacidad con ese porcentaje."""
    problemas: list[Problema] = []
    avisos: list[str] = []
    for ln in lineas:
        nombre = str(ln.get('nombre'))
        en_pct = ln.get('cargabilidad_pct') is not None and ln.get('corriente_a') is None
        i = ln.get('cargabilidad_pct') if en_pct else ln.get('corriente_a')
        inom = 100.0 if en_pct else ln.get('inom_a')
        faltan = [k for k, v in (('inom_a', inom), ('t_max_c', ln.get('t_max_c')), ('t_ref_c', ln.get('t_ref_c')))
                  if v is None]
        if t_ambiente_c is None or faltan:
            avisos.append(f'{nombre}: sin {", ".join(faltan or ["la temperatura ambiente"])}; la ampacidad no se '
                          'corrige por temperatura')
            continue
        admisible = ampacidad_a_temperatura(float(inom), t_conductor_max_c=float(ln['t_max_c']),
                                            t_ambiente_ref_c=float(ln['t_ref_c']), t_ambiente_c=float(t_ambiente_c))
        if i is not None and float(i) > admisible:
            unidad = '%' if en_pct else 'A'
            problemas.append(Problema('ampacidad', nombre, round(float(i), 3), round(admisible, 3),
                                      'ampacidad_por_temperatura',
                                      f'{float(i):.0f} {unidad} sobre {admisible:.0f} {unidad} admisibles a '
                                      f'{t_ambiente_c:g} °C'))
    for e in equipos:
        nombre, tipo, fab = str(e.get('nombre')), str(e.get('tipo') or ''), e.get('anio_fabricacion')
        vida = (vida_util_por_tipo or {}).get(tipo)
        if fab is None or vida is None:
            avisos.append(f'{nombre}: sin {"año de fabricación" if fab is None else f"vida útil del tipo {tipo!r}"}')
            continue
        edad = int(anio) - int(fab)
        if edad > float(vida):
            problemas.append(Problema('vida_util', nombre, float(edad), float(vida), 'vida_util_cumplida',
                                      f'{tipo} de {int(fab)}: {edad} años, su vida útil es {float(vida):g}'))
    for t in transformadores:
        kva, carga = t.get('kva'), t.get('carga_kva')
        if transformador_max_pct is None:
            continue
        if t.get('cargabilidad_pct') is not None and carga is None:
            pct, evidencia = float(t['cargabilidad_pct']), f"{float(t['cargabilidad_pct']):.0f} % de su potencia nominal"
        elif kva and carga is not None:
            pct, evidencia = 100.0 * float(carga) / float(kva), f'{float(carga):.0f} kVA en {float(kva):.0f} kVA'
        else:
            continue
        if pct > transformador_max_pct:
            problemas.append(Problema('capacidad', str(t.get('nombre')), round(pct, 3), float(transformador_max_pct),
                                      'transformador_sobrecargado', evidencia))
    if continuidad is not None:
        problemas += confiabilidad_inadecuada(continuidad, tolerancia)
    return problemas, avisos


#: 042:RF-158: los cuatro tipos de problema técnico que el flujo no juzga por sí solo (los de :func:`problemas_tecnicos`).
TIPOS_TECNICOS = ('ampacidad', 'vida_util', 'capacidad', 'confiabilidad')


def equipos_de_instalaciones(instalaciones: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """042:RF-158 (T111b): los equipos de :func:`problemas_tecnicos` desde las instalaciones de
    :func:`instalaciones_del_expediente`: el nombre es el elemento («tramo_mt 12»), el tipo su clase (la clave de
    ``planificacion.vida_util_por_tipo``) y el año, la cota de su instalación. Las filas sin antigüedad (las de las fallas
    frecuentes) no son equipos que juzgar por su edad y se dejan fuera.

    Hasta el 09-12 el diagnóstico del PIDE leía ``nombre``, ``tipo`` y ``anio_instalacion``, que esas filas no traen:
    toda instalación salía «sin año de fabricación» y la vida útil nunca se juzgaba."""
    out = []
    for i in instalaciones:
        anio = i.get('anio_instalacion', i.get('anio_instalacion_max'))
        if anio is None and 'anio_instalacion_max' not in i:
            continue
        elemento = str(i.get('elemento') or i.get('nombre') or i.get('codigo') or '')
        out.append({'nombre': elemento, 'tipo': i.get('tipo') or i.get('clase') or elemento.split(' ', 1)[0],
                    'anio_fabricacion': anio, 'alimentador': i.get('alimentador')})
    return out


def continuidad_del_historico(historico: Mapping[str, Any] | None) -> dict[str, Any] | None:
    """042:RF-158 (T111b): SAIFI, SAIDI, N y D de cada alimentador por año desde el histórico de interrupciones que ya
    leyó la spec 012 (``base.conteos``: por alimentador y clase, sostenidas, momentáneas y horas; ``base.anios``: el
    periodo). El conteo no dice a qué clientes tocó cada interrupción: se toma que a todos los del alimentador, la cota
    superior de :func:`indicadores_de_continuidad`, y así se marca. Sin histórico reconocido o sin periodo, None."""
    base = (historico or {}).get('base') or {}
    anios = _num(base.get('anios'))
    if not (historico or {}).get('reconocido') or not base.get('conteos') or not anios or anios <= 0:
        return None
    out = {}
    for alim, por_clase in sorted(base['conteos'].items()):
        n = sum(float(v[0] or 0) for v in por_clase.values())
        h = sum(float(v[2] or 0) for v in por_clase.values())
        out[str(alim)] = {'clientes': None, 'saifi': n / anios, 'saidi': h / anios, 'n': n / anios, 'd': h / anios,
                          'n_d_cota_superior': True}
    return {'anio': None, 'alimentadores': out, 'excluidas': {},
            'nota': (f'Por año, con las interrupciones sostenidas del histórico de {anios:g} años; sin las SED de cada '
                     'interrupción se toma que tocó a todos los clientes del alimentador (cota superior).')}


def problemas_de_la_red(*, anio: int, limites: Mapping[str, Any], plan: Mapping[str, Any] | None = None,
                        u: Mapping[str, float] | None = None, carga_lineas: Mapping[str, float] | None = None,
                        carga_transformadores: Mapping[str, float] | None = None,
                        equipos: Iterable[Mapping[str, Any]] = (), continuidad: Mapping[str, Any] | None = None
                        ) -> tuple[list[Problema], list[str]]:
    """042:RF-158 (T111b): todos los problemas de una red medida, con una sola medida para el diagnóstico de «Con
    proyecto» y para la mejora de cada alternativa de la escalera: la tensión y la cargabilidad de :func:`pide.diagnosticar`
    (``limites``: ``tension_min_pu``, ``tension_max_pu``, ``cargabilidad_max_pct``) y los cuatro de
    :func:`problemas_tecnicos` con lo del perfil (``plan``, la clave ``planificacion``: ``t_ambiente_c``, ``conductor``
    con ``t_max_c`` y ``t_ref_c``, ``vida_util_por_tipo``, ``transformador_max_pct`` y ``tolerancia_continuidad``).

    ``u`` es la tensión de cada barra en p.u.; ``carga_lineas`` y ``carga_transformadores``, la carga de cada uno en % de
    su nominal. La capacidad de los transformadores la juzga solo :func:`problemas_tecnicos` (tipo ``capacidad``), con el
    límite del perfil o, sin él, el de cargabilidad de los estudios: el flujo no la cuenta dos veces."""
    from .pide import diagnosticar

    plan = plan or {}
    lectura = {'flujo': {'tensiones': {'valores': dict(u or {})},
                         'cargabilidad': {'valores': {'lineas': {k: float(v) for k, v in (carga_lineas or {}).items()
                                                                 if v is not None}}}}}
    problemas = diagnosticar(lectura, tension_min_pu=float(limites['tension_min_pu']),
                             tension_max_pu=float(limites['tension_max_pu']),
                             cargabilidad_max_pct=float(limites['cargabilidad_max_pct']), transformador_max_pct=None)
    conductor = plan.get('conductor') or {}
    t_max = plan.get('transformador_max_pct', limites.get('transformador_max_pct', limites.get('cargabilidad_max_pct')))
    tecnicos, avisos = problemas_tecnicos(
        anio=int(anio),
        lineas=[{'nombre': n, 'cargabilidad_pct': c, 't_max_c': conductor.get('t_max_c'),
                 't_ref_c': conductor.get('t_ref_c')} for n, c in sorted((carga_lineas or {}).items()) if c is not None],
        equipos=equipos,
        transformadores=[{'nombre': n, 'cargabilidad_pct': c} for n, c in sorted((carga_transformadores or {}).items())
                         if c is not None],
        t_ambiente_c=plan.get('t_ambiente_c'), vida_util_por_tipo=plan.get('vida_util_por_tipo'),
        transformador_max_pct=t_max, continuidad=continuidad, tolerancia=plan.get('tolerancia_continuidad'))
    return problemas + tecnicos, avisos


def avisos_por_motivo(avisos: Iterable[str]) -> dict[str, int]:
    """Los avisos de :func:`problemas_tecnicos` son uno por elemento (miles en una red real): se cuentan por motivo."""
    return dict(sorted(Counter(str(a).split(': ', 1)[-1] for a in avisos).items()))


def problemas_de_la_escalera(alimentador: str, datos: Mapping[str, Any], *, anio: int, planificacion: Mapping[str, Any],
                             tension_min_pu: float, cargabilidad_max_pct: float, transformador_max_pct: float | None = None,
                             seds: Iterable[Mapping[str, Any]] = (), confiabilidad: Mapping[str, Any] | None = None
                             ) -> tuple[list[Problema], list[str]]:
    """042:RF-158 (T111b): todos los problemas técnicos de un alimentador antes de su escalera de «Con proyecto».

    ``datos`` es lo que leyó DIgSILENT (tramos con su corriente, barras bajo el límite, sobrecargas); ``seds``, la carga
    y los kVA de cada SED de su calibración; ``confiabilidad``, su fila del último estudio de la 012. La tensión y la
    cargabilidad van por alimentador, con su peor valor: es lo que DIgSILENT devuelve de cada variante, y así se comparan."""
    conductor = planificacion.get('conductor') or {}
    tramos = {str(t.get('nombre')): t for t in [*(datos.get('troncal') or []), *(datos.get('sobrecargados') or []),
                                                *(x for c in (datos.get('caminos') or {}).values() for x in c)]
              if t.get('corriente_a') is not None and t.get('inom_a')}
    problemas, avisos = problemas_tecnicos(
        anio=anio,
        lineas=[{'nombre': n, 'corriente_a': t['corriente_a'], 'inom_a': t['inom_a'], 't_max_c': conductor.get('t_max_c'),
                 't_ref_c': conductor.get('t_ref_c')} for n, t in sorted(tramos.items())],
        equipos=[{'nombre': n, 'tipo': 'conductor_aereo', 'anio_fabricacion': t.get('anio_instalacion')}
                 for n, t in sorted(tramos.items())],
        transformadores=seds, t_ambiente_c=planificacion.get('t_ambiente_c'),
        vida_util_por_tipo=planificacion.get('vida_util_por_tipo'), transformador_max_pct=transformador_max_pct,
        continuidad={'alimentadores': {alimentador: dict(confiabilidad)}} if confiabilidad else None,
        tolerancia=planificacion.get('tolerancia_continuidad'))
    bajas = [float(b['u']) for b in datos.get('bajas') or [] if b.get('u') is not None]
    if bajas and min(bajas) < tension_min_pu:
        problemas.append(Problema('tension', alimentador, min(bajas), tension_min_pu, 'caida_de_tension',
                                  f'{len(bajas)} barras de media bajo el límite'))
    cargas = [float(t['carga_pct']) for t in datos.get('sobrecargados') or [] if t.get('carga_pct') is not None]
    if cargas and max(cargas) > cargabilidad_max_pct:
        problemas.append(Problema('cargabilidad', alimentador, max(cargas), cargabilidad_max_pct, 'conductor_insuficiente',
                                  f'{len(cargas)} tramos sobre su capacidad'))
    # Los avisos por elemento serían uno por tramo: se dice una vez por motivo.
    return problemas, sorted({a.split(': ', 1)[-1] for a in avisos})


def problemas_con_la_variante(antes: Iterable[Problema], alimentador: str, medida: Mapping[str, Any],
                              obras: Iterable[Mapping[str, Any]], *, planificacion: Mapping[str, Any], tension_min_pu: float,
                              cargabilidad_max_pct: float) -> list[Problema] | None:
    """042:RF-158: los problemas que quedan con una variante ya medida en DIgSILENT; ``None`` si no se midió entera.

    La tensión y la carga son las que midió. La ampacidad de un tramo solo se da por resuelta si la obra lo cambia o si el
    tramo más cargado de todos cabe en su admisible a esa temperatura; la vida útil, si la obra lo cambia. Las
    interrupciones no cambian con una obra de capacidad."""
    u, carga = medida.get('u_min_mt'), medida.get('carga_max_pct')
    if medida.get('error') or medida.get('no_aplicada') or u is None or carga is None:
        return None
    nuevos = {str(t) for o in obras if o.get('clase') == 'seccion' for t in o.get('tramos') or []}
    trafos = {str(o.get('transformador')) for o in obras if o.get('transformador')}
    conductor = planificacion.get('conductor') or {}
    datos = (planificacion.get('t_ambiente_c'), conductor.get('t_max_c'), conductor.get('t_ref_c'))
    cabe = None not in datos and float(carga) <= ampacidad_a_temperatura(
        100.0, t_ambiente_c=float(datos[0]), t_conductor_max_c=float(datos[1]), t_ambiente_ref_c=float(datos[2]))
    quedan = [p for p in antes if p.tipo not in ('tension', 'cargabilidad') and not (
        (p.tipo in ('ampacidad', 'vida_util') and p.elemento in nuevos) or (p.tipo == 'ampacidad' and cabe)
        or (p.tipo == 'capacidad' and p.elemento in trafos))]
    if float(u) < tension_min_pu:
        quedan.append(Problema('tension', alimentador, float(u), tension_min_pu, 'caida_de_tension', 'medida en DIgSILENT'))
    if float(carga) > cargabilidad_max_pct:
        quedan.append(Problema('cargabilidad', alimentador, float(carga), cargabilidad_max_pct, 'conductor_insuficiente',
                               'medida en DIgSILENT'))
    return quedan

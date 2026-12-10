"""Los factores del numeral 8 y la caracterización de la carga del Anexo 4 de los TdR del VAD (108:RF-130 a RF-133).

Por qué existe. Hasta el 2026-12-08 las pérdidas estándar entraban solo en el balance (A-VI), el FEE se evaluaba con
proporciones fija y variable dadas a mano, la fórmula de reajuste quedaba como estructura sin incidencias y el Anexo 4
solo calculaba los factores básicos: faltaban los factores de expansión de pérdidas por etapa como resultado propio
(8.5), la simulación que da Pfc y Pvc (8.6), las incidencias por parámetro y sector típico con sus índices base al
31-12 (8.7) y la muestra, la validación histórica, el perfil neto BT5B, el alumbrado y las horas de uso del Anexo 4.
Las fórmulas y los números salen del registro; los datos los declara el estudio.
"""
from __future__ import annotations

import math
import re
from collections import defaultdict
from collections.abc import Mapping, Sequence
from typing import Any

from ...dominio.registro_normativo import RegistroNormativo
from . import VadError
from .complementos import Parte, filas, huellas, numero, reglas, texto
from .resultados_vad import calcular_fee


# --------------------------------------------------------------- factores de expansión de pérdidas (8.5, RF-130)
def expansion_perdidas(registro: RegistroNormativo, datos: Mapping[str, Any], *, periodo: str,
                       fecha: str | None = None) -> Parte:
    """108:RF-130: el factor de expansión de pérdidas de cada etapa (redes MT, SED, redes BT, acometidas y medidores),
    en potencia y en energía, = entrada / (entrada − pérdida) = 1/(1 − p), por sistema, y el de la empresa ponderado
    por la máxima demanda de cada sistema (8.5); son un componente propio del resultado del VAD (numeral 4)."""
    unidades = ('vad.tdr.8.5', 'vad.tdr.4')
    leidas, falta = reglas(registro, ('vad.perdidas.expansion',), fecha)
    if falta:
        return Parte('expansion_perdidas', unidades, False, falta)
    etapas = leidas['vad.perdidas.expansion'].valor['etapas']
    sistemas = filas(datos, 'sistemas', ('sistema', 'maxima_demanda_mw', 'etapas'), numericas=('maxima_demanda_mw',))
    por_sistema: dict[str, Any] = {}
    for s in sistemas:
        e = s['etapas']
        faltan = [x for x in etapas if x not in e]
        if faltan:
            raise VadError(f'sistema {s["sistema"]}: faltan las etapas {", ".join(faltan)} (8.5)')
        f: dict[str, dict[str, float]] = {}
        for x in etapas:
            f[x] = {}
            for mag, (ent, per) in (('energia', ('entrada_mwh', 'perdida_mwh')), ('potencia', ('entrada_mw', 'perdida_mw'))):
                a = numero(e[x].get(ent), f'{s["sistema"]}, {x}, {ent}', positivo=True)
                p = numero(e[x].get(per), f'{s["sistema"]}, {x}, {per}')
                if p >= a:
                    raise VadError(f'{s["sistema"]}, {x}: la pérdida ({p:g}) no es menor que la entrada ({a:g})')
                f[x][mag] = a / (a - p)
        por_sistema[s['sistema']] = f
    peso = math.fsum(s['maxima_demanda_mw'] for s in sistemas)
    if peso <= 0:
        raise VadError('la máxima demanda de los sistemas suma cero: no se ponderan los factores')
    empresa = {x: {m: math.fsum(por_sistema[s['sistema']][x][m] * s['maxima_demanda_mw'] for s in sistemas) / peso
                   for m in ('energia', 'potencia')} for x in etapas}
    return Parte('expansion_perdidas', unidades, True, '', {'por_sistema': por_sistema, 'empresa': empresa},
                 (), huellas(leidas))


# ---------------------------------------------------------------------- Pfc y Pvc del FEE (8.6, RF-131)
#: Categoría de costo → fija o variable, según el numeral 8.6 (``vad.fee.proporciones``).
CATEGORIAS_FEE = {'crecimiento_vertical': 'fija', 'crecimiento_horizontal': 'variable',
                  'potencia_y_acometidas': 'variable', 'oym_directo': 'variable', 'oym_indirecto': 'fija',
                  'comercial_directo': 'variable', 'comercial_indirecto': 'fija'}


def proporciones_fee(registro: RegistroNormativo, datos: Mapping[str, Any], *, periodo: str,
                     fecha: str | None = None) -> Parte:
    """108:RF-131: la simulación de costos fijos y variables del numeral 8.6: cada costo de un concepto (VAD de cada
    nivel, cargo fijo) clasificado con las reglas del numeral da Pfc y Pvc; con ellas, el FEE de la fórmula registrada
    para cada tasa de crecimiento de la sensibilidad, por concepto (Anexo 3.10, 9.2.i15)."""
    unidades = ('vad.tdr.8.6', 'vad.tdr.9.2.i15', 'vad.tdr.anexo3.10')
    leidas, falta = reglas(registro, ('vad.fee.proporciones', 'vad.formula.FEE'), fecha)
    if falta:
        return Parte('proporciones_fee', unidades, False, falta)
    conceptos = datos.get('conceptos')
    tasas = datos.get('tasas')
    if not isinstance(conceptos, Mapping) or not conceptos:
        raise VadError('«conceptos» es {concepto: [{monto, categoria}]} (VADMT, VADSED, VADBT, CF…)')
    if not isinstance(tasas, list) or not tasas:
        raise VadError('«tasas» es la lista de tasas de crecimiento de la sensibilidad (8.6)')
    salida: dict[str, Any] = {}
    for concepto, items in conceptos.items():
        fijo = variable = 0.0
        for i, it in enumerate(items or [], 1):
            cat = it.get('categoria')
            if cat not in CATEGORIAS_FEE:
                raise VadError(f'{concepto}, costo {i}: la categoría {cat!r} no es una del numeral 8.6 '
                               f'({", ".join(CATEGORIAS_FEE)})')
            m = numero(it.get('monto'), f'{concepto}, costo {i}, monto')
            if CATEGORIAS_FEE[cat] == 'fija':
                fijo += m
            else:
                variable += m
        total = fijo + variable
        if total <= 0:
            raise VadError(f'{concepto}: sin costos no hay proporciones')
        pfc, pvc = fijo / total, variable / total
        sens = {}
        for t in tasas:
            v = calcular_fee(registro, concepto, proporcion_fija=pfc, proporcion_variable=pvc, crecimiento=t,
                             fecha=fecha)
            sens[str(t)] = v.valor
        salida[concepto] = {'Pfc': pfc, 'Pvc': pvc, 'sensibilidad': sens}
    return Parte('proporciones_fee', unidades, True, '', {'conceptos': salida}, (), huellas(leidas))


# ------------------------------------------------------------- incidencias de la fórmula de reajuste (8.7, RF-132)
def incidencias_reajuste(registro: RegistroNormativo, datos: Mapping[str, Any], *, periodo: str,
                         fecha: str | None = None) -> Parte:
    """108:RF-132: la incidencia de cada parámetro (mano de obra, productos nacionales, importados, cobre y aluminio)
    en cada factor y sector típico = su fracción del costo del concepto en la estructura de costos (8.7.a a d); el índice
    propuesto de cada parámetro con su fuente y su valor base al 31-12 del año anterior; y la fórmula propuesta por la
    empresa, polinomial (Σ incidencia × índice / índice base, como la única fórmula del Anexo 7.14), con su valor si se
    dan los índices actuales (9.2.i16, Anexo 3.11)."""
    unidades = ('vad.tdr.8.7', 'vad.tdr.8.7.a', 'vad.tdr.8.7.b', 'vad.tdr.8.7.c', 'vad.tdr.8.7.d',
                'vad.tdr.9.2.i16', 'vad.tdr.anexo3.11')
    leidas, falta = reglas(registro, ('vad.reajuste.incidencias', 'vad.reajuste.parametros'), fecha)
    if falta:
        return Parte('incidencias_reajuste', unidades, False, falta)
    parametros = list(leidas['vad.reajuste.parametros'].valor)
    anio = int(str(periodo)[:4]) - 1
    estructura = datos.get('estructura')
    if not isinstance(estructura, Mapping) or not estructura:
        raise VadError('«estructura» es {sector típico: {factor: [{monto, parametro}]}} (8.7)')
    incid: dict[str, dict[str, dict[str, float]]] = {}
    for sector, factores in estructura.items():
        for factor, items in factores.items():
            suma: dict[str, float] = defaultdict(float)
            for i, it in enumerate(items or [], 1):
                p = it.get('parametro')
                if p not in parametros:
                    raise VadError(f'{sector}, {factor}, costo {i}: el parámetro {p!r} no es uno de '
                                   f'{", ".join(parametros)}')
                suma[p] += numero(it.get('monto'), f'{sector}, {factor}, costo {i}, monto')
            total = math.fsum(suma.values())
            if total <= 0:
                raise VadError(f'{sector}, {factor}: sin costos no hay incidencias')
            incid.setdefault(sector, {})[factor] = {p: suma.get(p, 0.0) / total for p in parametros}
    indices = datos.get('indices') or {}
    for p in parametros:
        d = indices.get(p)
        if not isinstance(d, Mapping):
            raise VadError(f'falta el índice propuesto de {p} (8.7: publicación oficial, fuente y valor base)')
        texto(d.get('indice'), f'índice de {p}')
        texto(d.get('fuente'), f'fuente del índice de {p}')
        if str(d.get('fecha_base') or '')[:10] != f'{anio}-12-31':
            raise VadError(f'el valor base del índice de {p} es del {d.get("fecha_base")!r} y el numeral 8.7 lo pide '
                           f'al {anio}-12-31')
        numero(d.get('valor_base'), f'valor base de {p}', positivo=True)
    valores = {}
    if all('valor_actual' in indices[p] for p in parametros):
        for sector, factores in incid.items():
            for factor, a in factores.items():
                valores[f'{sector}/{factor}'] = math.fsum(
                    a[p] * numero(indices[p]['valor_actual'], f'valor actual de {p}') / float(indices[p]['valor_base'])
                    for p in parametros)
    return Parte('incidencias_reajuste', unidades, True, '',
                 {'incidencias': incid, 'indices': {p: dict(indices[p]) for p in parametros},
                  'formula_propuesta': 'FA = Σ a_k · I_k / I0_k', 'valores': valores}, (), huellas(leidas))


# ------------------------------------------------------------------- caracterización de la carga (Anexo 4, RF-133)
R_ANEXO4 = ('vad.anexo4.tamano_muestra', 'vad.anexo4.validacion_historica', 'vad.anexo4.perfil_neto_bt5b',
            'vad.anexo4.alumbrado_publico', 'vad.anexo4.nhubtpre', 'vad.anexo4.nhubtpp_fp_bt5a',
            'vad.anexo4.nhubt_bt5f', 'vad.anexo4.diagramas_agrupados')


def tamano_muestra(n_pob: float, e: float, z: float, *, s: float | None = None, p: float | None = None) -> int:
    """Anexo 4: caso 1 (variable continua, desviación S) o caso 2 (proporción p), redondeado hacia arriba."""
    if s is not None:
        n = n_pob * z ** 2 * s ** 2 / ((n_pob - 1) * e ** 2 + z ** 2 * s ** 2)
    elif p is not None:
        n = n_pob * z ** 2 * p * (1 - p) / (e ** 2 * (n_pob - 1) + z ** 2 * p * (1 - p))
    else:
        raise VadError('el tamaño de muestra pide la desviación S (caso 1) o la proporción p (caso 2)')
    return int(math.ceil(round(n, 9)))


def seleccion_sistematica(ids: Sequence[str], n: int) -> list[str]:
    """La muestra de la etapa III: selección sistemática sobre la población ordenada (determinista, reproducible)."""
    orden = sorted(ids)
    if n >= len(orden):
        return orden
    paso = len(orden) / n
    return [orden[int(k * paso)] for k in range(n)]


def _kmedias(perfiles: Mapping[str, Sequence[float]], k: int) -> dict[str, int]:
    """Cluster Analysis con la distancia euclídea del Anexo 4 (Lloyd, semillas por el punto más lejano)."""
    ids = sorted(perfiles)
    pts = {i: [float(x) for x in perfiles[i]] for i in ids}
    dist = lambda a, b: math.sqrt(math.fsum((x - y) ** 2 for x, y in zip(a, b)))  # noqa: E731
    centros = [pts[ids[0]]]
    while len(centros) < k:
        centros.append(pts[max(ids, key=lambda i: min(dist(pts[i], c) for c in centros))])
    grupo = {}
    for _ in range(100):
        nuevo = {i: min(range(k), key=lambda j: dist(pts[i], centros[j])) for i in ids}
        if nuevo == grupo:
            break
        grupo = nuevo
        for j in range(k):
            miembros = [pts[i] for i in ids if grupo[i] == j]
            if miembros:
                centros[j] = [math.fsum(c) / len(miembros) for c in zip(*miembros)]
    return grupo


def caracterizacion(registro: RegistroNormativo, datos: Mapping[str, Any], *, periodo: str,
                    fecha: str | None = None) -> Parte:
    """108:RF-133: el tamaño de muestra por estrato (casos 1 y 2, Z registrado; e mayor que el recomendado, aviso) y su
    selección; los clientes libres, propios y de terceros, todos sin muestreo; la validación con la energía histórica de
    12 meses (tolerancia registrada); los diagramas agrupados por Cluster Analysis con su indicador de eficiencia; el
    perfil neto BT5B solo en SED con el mínimo de usuarios; el perfil del alumbrado = consumo mensual / NHUAP; y las
    horas de uso NHUBTPRE, NHUBTPP/FP (BT5A) y NHUBTPPF/NHUBTF (BT5F)."""
    unidades = ('vad.tdr.anexo.4', 'vad.tdr.anexo4.2', 'vad.tdr.anexo4.3', 'vad.tdr.anexo4.4')
    leidas, falta = reglas(registro, R_ANEXO4, fecha)
    if falta:
        return Parte('caracterizacion', unidades, False, falta)
    v = {k.removeprefix('vad.anexo4.'): r.valor for k, r in leidas.items()}
    avisos = []
    tm = v['tamano_muestra']
    z, emax = float(tm['Z']), float(tm['e_recomendado_max'])
    muestras = {}
    for est in filas(datos, 'estratos', ('estrato', 'poblacion', 'e'), numericas=('poblacion', 'e')):
        if est['e'] > emax:
            avisos.append(f'estrato {est["estrato"]}: e = {est["e"]:g} mayor que el recomendado {emax:g}')
        n = tamano_muestra(est['poblacion'], est['e'], z, s=est.get('S'), p=est.get('p'))
        ids = est.get('ids') or []
        muestras[est['estrato']] = {'n': n, 'seleccion': seleccion_sistematica(ids, n) if ids else []}
    libres = {k: sorted(datos.get('libres', {}).get(k) or []) for k in ('propios', 'terceros')}
    tol = float(v['validacion_historica']['tolerancia'])
    validacion = {}
    for k, par in (datos.get('validacion') or {}).items():
        est_e = numero(par.get('estudio'), f'validación {k}, estudio')
        hist = numero(par.get('historica_12_meses'), f'validación {k}, histórica', positivo=True)
        dif = est_e / hist - 1
        validacion[k] = {'diferencia': dif, 'cumple': abs(dif) <= tol}
    grupos = {}
    perfiles = datos.get('perfiles') or {}
    if perfiles:
        k = int(numero(datos.get('grupos'), 'número de grupos del Cluster Analysis', positivo=True))
        g = _kmedias(perfiles, k)
        media = [math.fsum(c) / len(perfiles) for c in zip(*perfiles.values())]
        entre = math.fsum(sum(1 for i in g if g[i] == j) * math.fsum(
            (math.fsum(perfiles[i][t] for i in g if g[i] == j) / max(1, sum(1 for i in g if g[i] == j)) - media[t]) ** 2
            for t in range(len(media))) for j in range(k))
        dentro = math.fsum(math.fsum((perfiles[i][t] - math.fsum(perfiles[x][t] for x in g if g[x] == g[i]) /
                                      sum(1 for x in g if g[x] == g[i])) ** 2 for t in range(len(media))) for i in g)
        grupos = {'asignacion': g, 'indicador_eficiencia': entre / dentro if dentro else None}
    # «con 5 o más usuarios BT5B»: el mínimo sale del texto de la regla, no del código.
    minimo = int(re.search(r'\d+', str(v['perfil_neto_bt5b']['sed_validas'])).group())
    neto = {}
    for sed in datos.get('sed_bt5b') or []:
        if numero(sed.get('usuarios_bt5b'), f'SED {sed.get("sed")}, usuarios BT5B') < minimo:
            continue
        serie = [a - b - c - d for a, b, c, d in zip(sed['p_sed'], sed['p_libres'], sed['p_binomios'], sed['p_ap'])]
        neto[str(sed['sed'])] = serie
    nhuap = float(v['alumbrado_publico']['NHUAP'])
    ap = {k: numero(x, f'consumo AP {k}') / nhuap for k, x in (datos.get('alumbrado_mensual') or {}).items()}
    horas = {}
    h = datos.get('horas_uso') or {}
    for nombre, (e, p) in (('NHUBTPRE', ('E_BT7', 'P_BT7')), ('NHUBTPP', ('EPP_BT5A', 'PPP_BT5A')),
                           ('NHUBTFP', ('EFP_BT5A', 'PFP_BT5A')), ('NHUBTPPF', ('EPP_BT5F', 'PPP_BT5F')),
                           ('NHUBTF', ('EFP_BT5F', 'PFP_BT5F'))):
        if e in h and p in h:
            horas[nombre] = numero(h[e], e) / numero(h[p], p, positivo=True)
    sin_horas = [n for n in ('NHUBTPRE', 'NHUBTPP', 'NHUBTFP', 'NHUBTPPF', 'NHUBTF') if n not in horas]
    return Parte('caracterizacion', unidades, not sin_horas,
                 f'faltan las energías y potencias de {", ".join(sin_horas)}' if sin_horas else '',
                 {'muestras': muestras, 'libres_sin_muestreo': libres, 'validacion_historica': validacion,
                  'diagramas_agrupados': grupos, 'perfil_neto_bt5b': neto, 'perfil_ap': ap, 'horas_uso': horas,
                  'minimo_usuarios_bt5b': minimo}, tuple(avisos), huellas(leidas))

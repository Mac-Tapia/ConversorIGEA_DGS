"""Costos unitarios elaborados, COyM por procesos y actividades y los cuadros de resultados del COyM (108:RF-126 a
RF-129, T76 y T77).

Por qué existe. Hasta el 2026-12-08 el conversor tomaba el costo unitario ya hecho del SICODI y costeaba la explotación
por rubro: los TdR piden, además, elaborar los costos unitarios desde los armados normalizados y el análisis por
componente (6.7), dimensionar el COyM proceso a proceso y actividad a actividad con su frecuencia, rendimiento y
recursos (Anexo 7), y presentar los Cuadros N° 24 a 29 (6.13 a 6.16). Las listas cerradas (procesos, naturalezas,
clases de costo, tareas, economías de escala) y los números de la norma (tasa del capital de trabajo, decimales,
asignación de indirectos) salen del registro con su cita; las cantidades, precios y rendimientos los declara el estudio.
"""
from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Mapping
from typing import Any

from ...dominio.registro_normativo import RegistroNormativo
from . import VadError
from .complementos import Parte, filas, huellas, numero, reglas, texto

# ------------------------------------------------------------------------------- costos unitarios (6.7, RF-126)
R_COMPONENTES_6_7 = ('materiales', 'mano_de_obra', 'transporte', 'gastos_generales', 'utilidad')


def costos_unitarios(registro: RegistroNormativo, datos: Mapping[str, Any], *, periodo: str,
                     fecha: str | None = None) -> Parte:
    """108:RF-126: cada armado normalizado con sus materiales (6.7.i01); su análisis por componente: materiales y
    equipos, mano de obra, transporte, gastos generales y utilidad (6.7.i02), los dos últimos sobre el costo directo; y
    el costo estándar de cada instalación por su unidad desde sus armados, contrastado con el SICODI si se da
    (6.7.i03). Sin el precio de un material o el costo de la hora-hombre, ese armado no se costea y se nombra."""
    unidades = ('vad.tdr.6.7', 'vad.tdr.6.7.i01', 'vad.tdr.6.7.i02', 'vad.tdr.6.7.i03', 'vad.tdr.9.2.c')
    precios = datos.get('precios_materiales')
    if not isinstance(precios, Mapping) or not precios:
        raise VadError('«precios_materiales» tiene que ser {material: precio unitario} (de las compras, 5.4.b)')
    costo_hh = numero(datos.get('costo_hh'), 'costo_hh (de la hora-hombre, 5.7)', positivo=True)
    gg = numero(datos.get('gastos_generales'), 'gastos_generales (fracción del costo directo)', maximo=1)
    ut = numero(datos.get('utilidad'), 'utilidad (fracción del costo directo)', maximo=1)
    armados = filas(datos, 'armados', ('codigo', 'descripcion', 'materiales', 'hh', 'transporte'),
                    numericas=('hh', 'transporte'), donde='armados')
    analisis: dict[str, Any] = {}
    sin_precio: dict[str, list[str]] = {}
    for a in armados:
        mats = a['materiales']
        if not isinstance(mats, list) or not mats:
            raise VadError(f'armado {a["codigo"]}: «materiales» es la lista [{{material, cantidad}}] (6.7.i01)')
        faltan = sorted({str(m.get('material')) for m in mats if m.get('material') not in precios})
        if faltan:
            sin_precio[a['codigo']] = faltan
            continue
        m = math.fsum(numero(x.get('cantidad'), f'armado {a["codigo"]}, {x.get("material")}') *
                      numero(precios[x['material']], f'precio de {x["material"]}') for x in mats)
        mo = a['hh'] * costo_hh
        directo = m + mo + a['transporte']
        analisis[a['codigo']] = {'materiales': m, 'mano_de_obra': mo, 'transporte': a['transporte'],
                                 'gastos_generales': directo * gg, 'utilidad': directo * ut,
                                 'total': directo * (1 + gg + ut)}
    instalaciones = {}
    for i in datos.get('instalaciones') or []:
        nombre = texto(i.get('instalacion'), 'instalaciones: instalacion')
        partes = i.get('armados') or []
        falta = [p.get('armado') for p in partes if p.get('armado') not in analisis]
        if falta or not partes:
            instalaciones[nombre] = {'costo': None, 'motivo': f'sin costo de los armados {", ".join(map(str, falta))}'
                                     if falta else 'sin armados'}
            continue
        costo = math.fsum(numero(p.get('cantidad'), f'{nombre}, {p["armado"]}') * analisis[p['armado']]['total']
                          for p in partes)
        fila: dict[str, Any] = {'unidad': texto(i.get('unidad'), f'{nombre}: unidad'), 'costo': costo}
        if i.get('sicodi') is not None:
            s = numero(i['sicodi'], f'{nombre}: costo del SICODI', positivo=True)
            fila['sicodi'], fila['desviacion'] = s, costo / s - 1
        instalaciones[nombre] = fila
    motivo = '; '.join(f'armado {k}: faltan los precios de {", ".join(v)}' for k, v in sin_precio.items())
    return Parte('costos_unitarios', unidades, not sin_precio, motivo,
                 {'armados': analisis, 'instalaciones': instalaciones, 'componentes': list(R_COMPONENTES_6_7)})


# ---------------------------------------------------------------------- COyM por actividades (Anexo 7, RF-127)
R_ANEXO7 = ('vad.anexo7.presentacion_resultados', 'vad.anexo7.clasificacion_costos', 'vad.anexo7.etapas_om',
            'vad.anexo7.economias_de_escala', 'vad.anexo7.indexacion', 'vad.anexo7.criterios_dimensionamiento',
            'vad.anexo7.sustento_y_referencias', 'vad.anexo7.informacion_sustento', 'vad.anexo7.etapas',
            'vad.anexo7.procesos_basicos', 'vad.anexo7.procesos_campo', 'vad.anexo7.componentes_de_costo')
COLUMNAS_ACTIVIDAD = ('proceso', 'actividad', 'clase', 'destino', 'tarea', 'naturaleza', 'frecuencia', 'cantidad',
                      'rendimiento', 'hh', 'hm', 'costo_hh', 'costo_hm', 'materiales', 'referencia')
NUM_ACTIVIDAD = ('frecuencia', 'cantidad', 'rendimiento', 'hh', 'hm', 'costo_hh', 'costo_hm', 'materiales')
CLASES_INDIRECTAS = ('E_indirectos',)
#: 9.2.i10: las clases de la gestión comercial y de la reducción de pérdidas no técnicas (Anexo 7.9).
CLASES_COMERCIAL_PNT = ('B_directos_perdidas_no_tecnicas', 'D_directos_operacion_comercial')


def _norm(x: str) -> str:
    return ' '.join(str(x).lower().split())


def coym_actividades(registro: RegistroNormativo, datos: Mapping[str, Any], *, periodo: str,
                     fecha: str | None = None) -> Parte:
    """108:RF-127: cada actividad de un proceso del Anexo 7 con su frecuencia, cantidad, rendimiento y recursos
    (hora-hombre, hora-máquina, materiales) da su costo anual = intervenciones / rendimiento × (hh × costo_hh +
    hm × costo_hm) + intervenciones × materiales (7.4, 7.7, 7.8); su clase directa o indirecta (7.9); sin referencia que
    la sustente no entra (7.15); tercerizada sin contrato, tampoco (7.16); el correctivo, con su tasa de averías
    objetivo, y la holgura, solo por indivisibilidad (7.5); las economías de escala, repartidas por sistema (7.12); la
    fórmula polinomial única de indexación, con un ponderador por naturaleza (7.14); y los resultados por proceso, por
    naturaleza y por destino (7.18)."""
    unidades = ('vad.tdr.anexo.7', 'vad.tdr.anexo7.4', 'vad.tdr.anexo7.5', 'vad.tdr.anexo7.7', 'vad.tdr.anexo7.8',
                'vad.tdr.anexo7.9', 'vad.tdr.anexo7.12', 'vad.tdr.anexo7.14', 'vad.tdr.anexo7.15',
                'vad.tdr.anexo7.16', 'vad.tdr.anexo7.18', 'vad.tdr.9.2.i10')
    leidas, falta = reglas(registro, R_ANEXO7, fecha)
    if falta:
        return Parte('coym_actividades', unidades, False, falta)
    pres = leidas['vad.anexo7.presentacion_resultados'].valor
    procesos = {_norm(p) for p in (*pres['procesos'], *leidas['vad.anexo7.procesos_basicos'].valor)}
    naturalezas = {_norm(n) for n in pres['naturaleza']}
    clases = set(leidas['vad.anexo7.clasificacion_costos'].valor)
    tareas = {_norm(t) for t in leidas['vad.anexo7.etapas_om'].valor['tareas']}
    acts = filas(datos, 'actividades', COLUMNAS_ACTIVIDAD, numericas=NUM_ACTIVIDAD, donde='actividades')
    costos, rechazadas = [], []
    for i, a in enumerate(acts, 1):
        nombre = f'{a["proceso"]} / {a["actividad"]}'
        if _norm(a['proceso']) not in procesos:
            raise VadError(f'actividad {nombre}: el proceso no es uno del Anexo 7 (7.7 y 7.18)')
        if a['clase'] not in clases:
            raise VadError(f'actividad {nombre}: la clase {a["clase"]!r} no es una de {", ".join(sorted(clases))}')
        if _norm(a['tarea']) not in tareas:
            raise VadError(f'actividad {nombre}: la tarea {a["tarea"]!r} no es una del Anexo 7.8')
        if _norm(a['naturaleza']) not in naturalezas:
            raise VadError(f'actividad {nombre}: la naturaleza {a["naturaleza"]!r} no es una del Anexo 7.18')
        if a.get('tercerizada') and not str(a.get('contrato') or '').strip():
            rechazadas.append(f'{nombre}: tercerizada sin contrato (7.16)')
            continue
        if a.get('correctivo') and a.get('tasa_averia_objetivo') is None:
            rechazadas.append(f'{nombre}: correctivo sin tasa de averías objetivo (7.5)')
            continue
        rend = numero(a['rendimiento'], f'actividad {nombre}, rendimiento', positivo=True)
        interv = a['frecuencia'] * a['cantidad']
        costo = interv / rend * (a['hh'] * a['costo_hh'] + a['hm'] * a['costo_hm']) + interv * a['materiales']
        costos.append({**{k: a[k] for k in ('proceso', 'actividad', 'clase', 'destino', 'naturaleza')},
                       'intervenciones': interv, 'jornadas': interv / rend, 'costo': costo,
                       'cargo': a.get('cargo'), 'sistema': a.get('sistema')})
    holguras = []
    for h in datos.get('holguras') or []:
        motivo = texto(h.get('motivo'), 'holguras: motivo')
        if 'indivisib' not in motivo.lower():
            raise VadError(f'la holgura de {h.get("recurso")!r} no se justifica por indivisibilidad técnica o '
                           'económica (Anexo 7.5)')
        holguras.append(h.get('recurso'))
    economias = {}
    for e in datos.get('economias') or []:
        rubro = texto(e.get('rubro'), 'economias: rubro')
        if _norm(rubro) not in {_norm(x) for x in leidas['vad.anexo7.economias_de_escala'].valor}:
            raise VadError(f'economía de escala {rubro!r}: no es una de las del Anexo 7.12')
        reparto = e.get('reparto') or {}
        base = math.fsum(numero(v, f'economía {rubro}, reparto') for v in reparto.values())
        if base <= 0:
            raise VadError(f'economía de escala {rubro}: el reparto por sistema no tiene base')
        c = numero(e.get('costo'), f'economía {rubro}, costo')
        economias[rubro] = {s: c * numero(v, '') / base for s, v in reparto.items()}
    total = math.fsum(c['costo'] for c in costos)
    def suma(por: str) -> dict[str, float]:
        out: dict[str, float] = defaultdict(float)
        for c in costos:
            out[c[por]] += c['costo']
        return dict(sorted(out.items()))
    por_naturaleza = suma('naturaleza')
    indicadores = (datos.get('indexacion') or {}).get('indicadores') or {}
    sin_indicador = sorted(n for n in por_naturaleza if not isinstance(indicadores.get(n), Mapping)
                           or not str(indicadores[n].get('indice') or '').strip()
                           or not str(indicadores[n].get('fuente') or '').strip())
    indexacion = {'formula': 'FI = Σ a_k · I_k / I0_k', 'base': leidas['vad.anexo7.indexacion'].valor['base'],
                  'ponderadores': {n: v / total for n, v in por_naturaleza.items()} if total else {},
                  'indicadores': {n: dict(indicadores[n]) for n in por_naturaleza if n not in sin_indicador}}
    resultado = {
        'actividades': costos, 'total': total, 'por_proceso': suma('proceso'), 'por_naturaleza': por_naturaleza,
        'por_destino': suma('destino'), 'por_clase': suma('clase'),
        'directos': math.fsum(c['costo'] for c in costos if c['clase'] not in CLASES_INDIRECTAS),
        'indirectos': math.fsum(c['costo'] for c in costos if c['clase'] in CLASES_INDIRECTAS),
        'comercial_y_perdidas_no_tecnicas': {k: math.fsum(c['costo'] for c in costos if c['clase'] == k)
                                             for k in CLASES_COMERCIAL_PNT},
        'economias_de_escala': economias, 'holguras': holguras, 'indexacion': indexacion, 'rechazadas': rechazadas}
    avisos = tuple(rechazadas) + tuple(f'la naturaleza {n} no tiene índice con su fuente (7.14)'
                                       for n in sin_indicador)
    motivo = '' if not sin_indicador else 'la fórmula de indexación queda sin índice de ' + ', '.join(sin_indicador)
    return Parte('coym_actividades', unidades, not sin_indicador, motivo, resultado, avisos, huellas(leidas))


# -------------------------------------------------------------------- Cuadros N° 28 y 29 (6.16, RF-128)
COLUMNAS_28 = ('Distribución MT', 'Distribución BT', 'SED', 'Servicio Particular', 'Alumbrado Público',
               'Gestión Comercial', 'Operación Comercial', 'Costo asociado al Usuario', 'Otros')
CARGOS_29 = ('CFE', 'CFS', 'CFH', 'CFEAP', 'CCSP', 'CFHC')


def cuadros_28_29(coym: Mapping[str, Any], clientes_por_cargo: Mapping[str, Any]) -> Parte:
    """108:RF-128: el Cuadro N° 28 con los costos directos de cada destino y los indirectos asignados en proporción a
    los directos (6.16, base de 6.14), y el Cuadro N° 29 con el costo anual y el unitario por cliente-mes de cada cargo
    de los costos asociados al usuario (9.2.i14: el gasto de operación comercial por tipo de cliente)."""
    unidades = ('vad.tdr.6.16', 'vad.tdr.9.2.i14')
    acts = coym.get('actividades') or []
    malos = sorted({a['destino'] for a in acts if a['destino'] not in COLUMNAS_28})
    if malos:
        raise VadError(f'destinos que no son columnas del Cuadro N° 28: {", ".join(malos)}')
    directos = {c: math.fsum(a['costo'] for a in acts if a['destino'] == c and a['clase'] not in CLASES_INDIRECTAS)
                for c in COLUMNAS_28}
    base = math.fsum(directos.values())
    indirecto = math.fsum(a['costo'] for a in acts if a['clase'] in CLASES_INDIRECTAS)
    if base <= 0:
        raise VadError('sin costos directos no se asignan los indirectos del Cuadro N° 28')
    asignado = {c: indirecto * v / base for c, v in directos.items()}
    cuadro_28 = {'Costos Directos': directos, 'Costos Indirectos (Actividades de Apoyo)': asignado,
                 'Costos Totales de OyM': {c: directos[c] + asignado[c] for c in COLUMNAS_28}}
    cuadro_29 = {}
    for cargo in CARGOS_29:
        costo = math.fsum(a['costo'] for a in acts if a['destino'] == 'Costo asociado al Usuario'
                          and a.get('cargo') == cargo)
        n = clientes_por_cargo.get(cargo)
        if not costo and n is None:
            continue
        if n is None or numero(n, f'clientes del cargo {cargo}') == 0:
            cuadro_29[cargo] = {'costo_anual': costo, 'clientes': n, 'unitario_mes': None,
                                'motivo': 'sin el número de clientes del cargo'}
        else:
            cuadro_29[cargo] = {'costo_anual': costo, 'clientes': n, 'unitario_mes': costo / (float(n) * 12)}
    falta = [c for c, v in cuadro_29.items() if v['unitario_mes'] is None]
    return Parte('cuadros_28_29', unidades, not falta,
                 '; '.join(f'cargo {c}: sin clientes' for c in falta), {'cuadro_28': cuadro_28, 'cuadro_29': cuadro_29})


# --------------------------------------------------------- organización y costos adicionales (6.13 a 6.15, RF-129)
R_ORG = ('vad.req.6_13.cuadro_24', 'vad.req.6_13.cuadro_25', 'vad.req.6_13.moneda_y_decimales',
         'vad.req.6_13.indicadores_estandar', 'vad.req.6_14.cuadro_26', 'vad.req.6_14.costos_unitarios_personal',
         'vad.req.6_14.exclusiones_y_funcionamiento', 'vad.req.6_14.asignacion_indirectos',
         'vad.req.6_15.cuadro_27', 'vad.req.6_15.capital_de_trabajo', 'vad.req.6_15.componentes')
DIAS_ANIO = 365


def organizacion(registro: RegistroNormativo, datos: Mapping[str, Any], *, periodo: str,
                 fecha: str | None = None) -> Parte:
    """108:RF-129: el Cuadro N° 24 (participación de cada modalidad de cobranza), el N° 25 (lectura, facturación,
    reparto y cobranza por cargo) con los indicadores por usuario a los decimales y al tipo de cambio del 31-12 del
    año anterior (6.13); la organización óptima con el costo de cada categoría, el más eficiente entre el costo total y
    la encuesta, sin PTU ni horas extra, y el Cuadro N° 26 con los indirectos repartidos sobre costos directos más
    supervisión directa (6.14); y el Cuadro N° 27 con los aportes, el capital de trabajo (interés diario sobre los
    saldos negativos a la tasa registrada, promedio de los años registrados) y los otros costos (6.15)."""
    unidades = ('vad.tdr.6.13', 'vad.tdr.6.14', 'vad.tdr.6.15', 'vad.tdr.9.2.i')
    leidas, falta = reglas(registro, R_ORG, fecha)
    if falta:
        return Parte('organizacion', unidades, False, falta)
    mon = leidas['vad.req.6_13.moneda_y_decimales'].valor
    dec = int(mon['decimales'])
    anio = int(str(periodo)[:4]) - 1
    tc = datos.get('tipo_cambio') or {}
    if str(tc.get('fecha') or '')[:10] != f'{anio}-12-31':
        raise VadError(f'el tipo de cambio es el de venta SBS del {anio}-12-31 (6.13), no del {tc.get("fecha")!r}')
    cambio = numero(tc.get('valor'), 'tipo de cambio', positivo=True)
    # Cuadro 24
    cob = filas(datos, 'cobranza', ('modalidad', 'costo', 'transacciones'), numericas=('costo', 'transacciones'))
    n = math.fsum(c['transacciones'] for c in cob)
    if n <= 0:
        raise VadError('el Cuadro N° 24 no tiene transacciones')
    c24 = {c['modalidad']: {'costo': c['costo'], 'transacciones': c['transacciones'],
                            'participacion': c['transacciones'] / n} for c in cob}
    # Cuadro 25 e indicadores
    procesos25 = [f[0] for f in leidas['vad.req.6_13.cuadro_25'].valor['filas'] if f[0] != 'Costos Totales']
    cargos25 = [c.split(':')[-1].strip() for c in leidas['vad.req.6_13.cuadro_25'].valor['columnas']
                if c != 'Costos Totales']
    com = datos.get('comercial') or {}
    faltan = [p for p in procesos25 if p not in com]
    if faltan:
        raise VadError(f'el Cuadro N° 25 pide {", ".join(faltan)} por cargo («comercial»)')
    c25 = {p: {c: numero(com[p].get(c, 0), f'{p}, {c}') for c in cargos25} for p in procesos25}
    totales25 = {c: math.fsum(c25[p][c] for p in procesos25) for c in cargos25}
    usuarios = datos.get('usuarios_por_cargo') or {}
    indicadores = {}
    for c, v in totales25.items():
        u = usuarios.get(c)
        if u:
            mes = v / (numero(u, f'usuarios de {c}', positivo=True) * 12)
            indicadores[c] = {'US$/usuario-mes': round(mes, dec), 'S//usuario-mes': round(mes * cambio, dec)}
    # Organización óptima y Cuadro 26
    excl = [x.lower() for x in leidas['vad.req.6_14.exclusiones_y_funcionamiento'].valor['excluye']]
    personal = filas(datos, 'personal', ('area', 'categoria', 'personas', 'costo_unitario_total', 'costo_encuesta'),
                     numericas=('personas', 'costo_unitario_total', 'costo_encuesta'), donde='personal')
    for p in personal:
        for k in p.get('conceptos') or ():
            if str(k).lower() in excl:
                raise VadError(f'personal {p["area"]}/{p["categoria"]}: incluye {k}, que el numeral 6.14 excluye')
    costo_personal = math.fsum(p['personas'] * min(p['costo_unitario_total'], p['costo_encuesta']) for p in personal)
    funcionamiento = numero(datos.get('funcionamiento', 0), 'costos de funcionamiento de la estructura')
    indirecto = costo_personal + funcionamiento
    bases = datos.get('bases_indirectos') or {}
    filas26 = [f.strip() for f in leidas['vad.req.6_14.cuadro_26'].valor['filas']]
    raras = sorted(set(bases) - set(filas26))
    if raras or not bases:
        raise VadError(f'las bases de asignación son filas del Cuadro N° 26 (costos directos + supervisión directa); '
                       f'no son filas: {", ".join(raras) or "ninguna base"}')
    total_base = math.fsum(numero(v, f'base de {k}') for k, v in bases.items())
    c26 = {k: {'miles': indirecto * float(v) / total_base / 1000, 'pct': float(v) / total_base}
           for k, v in bases.items()}
    # Cuadro 27
    ct = leidas['vad.req.6_15.capital_de_trabajo'].valor
    flujos = datos.get('flujo_diario') or {}
    capital = {}
    tasa_dia = (1 + float(ct['tasa_anual'])) ** (1 / DIAS_ANIO) - 1
    for nivel, serie in flujos.items():
        if not isinstance(serie, list) or len(serie) != int(ct['horizonte_anios']) * DIAS_ANIO:
            raise VadError(f'el flujo diario de {nivel} trae {len(serie) if isinstance(serie, list) else 0} días y '
                           f'el capital de trabajo pide {int(ct["horizonte_anios"])} años de {DIAS_ANIO}')
        saldo, intereses = 0.0, [0.0] * int(ct['horizonte_anios'])
        for d, x in enumerate(serie):
            saldo += float(x)
            if saldo < 0:
                interes = -saldo * tasa_dia
                intereses[d // DIAS_ANIO] += interes
                saldo -= interes
        capital[nivel] = math.fsum(intereses) / len(intereses)
    aportes = {k: numero(v, f'aporte {k}') for k, v in (datos.get('aportes') or {}).items()}
    otros = {k: numero(v, f'otros costos {k}') for k, v in (datos.get('otros_costos') or {}).items()}
    c27 = {'Costos Aportes': {**aportes, 'Total': math.fsum(aportes.values())},
           'Costos del Capital de Trabajo': {**capital, 'Total': math.fsum(capital.values())},
           'Otros Costos': {**otros, 'Total': math.fsum(otros.values())}}
    faltan27 = [b for b, v in (('aportes', aportes), ('capital de trabajo', capital)) if not v]
    return Parte('organizacion', unidades, not faltan27,
                 '; '.join(f'el Cuadro N° 27 no trae {b}' for b in faltan27),
                 {'cuadro_24': c24, 'cuadro_25': c25, 'totales_25': totales25, 'indicadores': indicadores,
                  'costo_personal': costo_personal, 'indirectos': indirecto, 'cuadro_26': c26, 'cuadro_27': c27,
                  'tasa_diaria': tasa_dia, 'tipo_cambio': {'fecha': f'{anio}-12-31', 'valor': cambio}},
                 (), huellas(leidas))

"""El detalle de cada alternativa del PIDE: metrado, costos por componente, pérdidas, confiabilidad y su encaje con la
empresa modelo (072:RF-140 a RF-152, RF-159).

Norma Criterios y Metodología de Planificación para la Elaboración del PIDE (prepublicada), Anexo, arts. 5, 9, 11 a 15:
cada alternativa se formula «de forma detallada» (metrados, usuarios, kVA), se evalúa técnicamente (caída de tensión,
confiabilidad y cargabilidad) y económicamente (inversión por componente y por armados con el criterio del VNR, OyM por
actividades con el del VAD, pérdidas de energía y potencia) y se prioriza según los recursos disponibles. El 08-12 el
conversor daba un solo total del CAPEX por alternativa, el costo de pérdidas vacío en todas y ningún tope de recursos.

Lo que el perfil o el diagnóstico no dan no se inventa: queda vacío con su motivo, nunca 0 (un 0 haría de la alternativa
sin dato la más barata). Puro: no lee DIgSILENT ni ficheros; recibe lo que ya midieron el flujo y la spec 012.
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from ..dominio.util import finite_or_none

# ------------------------------------------------------------------ 072:RF-143: componentes del art. 14.2
#: Los nueve componentes del costo de inversión (art. 14.2 a) a i)), con el rótulo de los Formatos N° 13 y 15.
COMPONENTES = ('LP', 'RP', 'Reforzamiento', 'EPyS', 'SED', 'Red SP', 'Red AP', 'Equipos AP', 'Conexiones')
NOMBRE_COMPONENTE = {'LP': 'Línea primaria', 'RP': 'Red primaria', 'Reforzamiento': 'Reforzamiento de LP y/o RP',
                     'EPyS': 'Equipamiento de protección y seccionamiento', 'SED': 'Subestaciones de distribución',
                     'Red SP': 'Red secundaria de servicio particular', 'Red AP': 'Red secundaria de alumbrado público',
                     'Equipos AP': 'Equipos de alumbrado público', 'Conexiones': 'Conexiones eléctricas (solo SER)'}
#: El componente que construye cada alternativa del conversor. Una obra de flujo es de un solo componente: el cambio de
#: sección y la terna refuerzan la red primaria existente (14.2 c), el banco y el regulador son equipos de la red
#: primaria, el reconectador es EPyS, la SED nueva es SED. La nueva SET y los proyectos que propone la empresa no se
#: atribuyen: la SET es de transmisión y el proyecto de la empresa trae su propio desglose o ninguno.
COMPONENTE_DE_ALTERNATIVA = {
    'cambio_seccion': 'Reforzamiento', 'nueva_terna': 'Reforzamiento', 'refuerzo_red': 'Reforzamiento',
    'nuevo_alimentador': 'RP', 'bancos': 'RP', 'reguladores': 'RP', 'enlace_alimentadores': 'RP',
    'seguridad_electrica': 'RP', 'nueva_sed': 'SED', 'reconectador': 'EPyS', 'seccionalizador': 'EPyS',
    'seccionador_bajo_carga': 'EPyS',
}
SIN_COMPONENTE = {
    'nueva_set': 'la SET nueva es de transmisión: su costo no se reparte en los componentes de distribución del art. 14.2',
    'remodelacion': 'la remodelación sigue a la instalación que remodela: su componente lo da el levantamiento',
}


def desglose_por_componente(obra: Mapping[str, Any], *, sistema_ser: bool | None = None) -> dict[str, Any]:
    """072:RF-143: el costo de inversión de la obra en los nueve componentes del art. 14.2 y el total como su suma.

    Si la obra trae su propio ``desglose`` (de su valoración por armados o del proyecto de la empresa), manda ese; si no,
    todo el costo va al componente que construye y los demás valen 0, porque la obra no los tiene. Las conexiones
    eléctricas solo existen en los SER (14.2 i): fuera de ellos se rechazan.
    """
    ci = finite_or_none(obra.get('ci'))
    propio = obra.get('desglose')
    if isinstance(propio, Mapping) and propio:
        valores = {c: finite_or_none(propio.get(c)) if c in propio else 0.0 for c in COMPONENTES}
        if any(v is None for v in valores.values()):
            return {'componentes': {c: None for c in COMPONENTES}, 'total': None,
                    'motivo': 'el desglose de la obra tiene componentes sin valor'}
    else:
        comp = COMPONENTE_DE_ALTERNATIVA.get(str(obra.get('alternativa')))
        if ci is None:
            return {'componentes': {c: None for c in COMPONENTES}, 'total': None,
                    'motivo': 'sin costo de inversión de la obra (libro CAPEX o costo oficial)'}
        if comp is None:
            motivo = SIN_COMPONENTE.get(str(obra.get('alternativa')),
                                        'la obra no trae su desglose por componentes ni es de un solo componente')
            return {'componentes': {c: None for c in COMPONENTES}, 'total': ci, 'motivo': motivo}
        valores = {c: (ci if c == comp else 0.0) for c in COMPONENTES}
    if valores.get('Conexiones') and sistema_ser is False:
        return {'componentes': {c: None for c in COMPONENTES}, 'total': None,
                'motivo': 'conexiones eléctricas fuera de un SER: el art. 14.2 i) solo las admite en los SER'}
    return {'componentes': valores, 'total': sum(valores.values()), 'motivo': None}


# ------------------------------------------------------------------ 072:RF-144: ítems A a I del Formato N° 15
ITEMS_DIRECTOS = (('A', 'Materiales', 'materiales'), ('B', 'Stock', 'stock'), ('C', 'Mano de obra', 'mano_de_obra'),
                  ('D', 'Transporte y equipos', 'transporte_equipos'))
ITEMS_INDIRECTOS = (('F', 'Ingeniería del proyecto', 'ingenieria'), ('G', 'Gastos generales', 'gastos_generales'),
                    ('H', 'Interés intercalario', 'interes_intercalario'))
SIN_ESTRUCTURA = ('el perfil no da la estructura de costos del VNR («planificacion.estructura_costos»: % de materiales, '
                  'stock, mano de obra y transporte del costo directo, y de ingeniería, gastos generales e interés '
                  'intercalario sobre él)')


def items_del_costo(costo: float | None, estructura: Mapping[str, Any] | None) -> dict[str, Any]:
    """072:RF-144: el costo de un componente en los ítems A a I del Formato N° 15, con el criterio del VNR (art. 14.1 a).

    El costo indirecto (F + G + H) se carga sobre el directo (E = A + B + C + D), como en la valoración del VNR: si
    ``costo`` es el total, E = costo / (1 + f + g + h). Las partes del directo deben sumar el 100 %; si no, no se reparte.
    """
    if costo is None:
        return {'items': None, 'motivo': 'sin costo del componente'}
    e = dict(estructura or {})
    directos = [finite_or_none(e.get(k)) for _l, _n, k in ITEMS_DIRECTOS]
    indirectos = [finite_or_none(e.get(k)) for _l, _n, k in ITEMS_INDIRECTOS]
    if not e or any(v is None for v in directos + indirectos):
        return {'items': None, 'motivo': SIN_ESTRUCTURA}
    if abs(sum(directos) - 100.0) > 0.01:
        return {'items': None, 'motivo': f'las partes del costo directo suman {sum(directos):g} % y no 100 %'}
    directo = costo / (1 + sum(indirectos) / 100)
    items = {f'{letra} {nombre}': directo * p / 100 for (letra, nombre, _k), p in zip(ITEMS_DIRECTOS, directos)}
    items['E Costo directo'] = directo
    items.update({f'{letra} {nombre}': directo * p / 100 for (letra, nombre, _k), p in zip(ITEMS_INDIRECTOS, indirectos)})
    items['I Costo indirecto'] = costo - directo
    items['Total'] = costo
    return {'items': items, 'motivo': None}


# ------------------------------------------------------------------ 072:RF-145: COyM por actividades
SIN_ACTIVIDADES = ('el perfil no da las actividades de operación y mantenimiento del VAD con su parte del COyM '
                   '(«planificacion.actividades_coym»)')


def coym_por_actividades(coym: float | None, actividades: Mapping[str, Any] | None) -> dict[str, Any]:
    """072:RF-145: el COyM anual de la alternativa por actividad de OyM (art. 14.1 b), con el reparto del VAD del perfil.

    Las partes deben sumar el 100 %: un reparto incompleto dejaría parte del COyM sin actividad."""
    if coym is None:
        return {'actividades': None, 'motivo': 'sin COyM de la alternativa'}
    partes = {k: finite_or_none(v) for k, v in (actividades or {}).items()}
    if not partes or any(v is None for v in partes.values()):
        return {'actividades': None, 'motivo': SIN_ACTIVIDADES}
    if abs(sum(partes.values()) - 100.0) > 0.01:
        return {'actividades': None, 'motivo': f'las actividades de OyM suman {sum(partes.values()):g} % y no 100 %'}
    return {'actividades': {k: coym * v / 100 for k, v in partes.items()}, 'motivo': None}


# ------------------------------------------------------------------ 072:RF-140: costo de pérdidas por alternativa
#: Alternativas que no cambian el flujo de la red: con ellas el alimentador pierde lo mismo que sin ellas.
NO_CAMBIAN_EL_FLUJO = ('reconectador', 'seccionalizador', 'seccionador_bajo_carga', 'enlace_alimentadores',
                       'seguridad_electrica')


def perdidas_con_la_obra(obra: Mapping[str, Any], anios: Sequence[Mapping[str, Any]],
                         medidas: Mapping[str, Mapping[str, Any]] | None = None) -> tuple[float | None, str]:
    """072:RF-140: las pérdidas (kW en la máxima) del alimentador con la alternativa, y de dónde salen.

    ``medidas``: por alimentador y alternativa, lo medido con ella (escalera, valle u oráculo). Las alternativas que no
    cambian el flujo pierden lo que el alimentador sin obra en su año. Sin medida, ``None`` con el motivo.
    """
    alim, alt = obra.get('alimentador'), str(obra.get('alternativa'))
    medida = finite_or_none(((medidas or {}).get(alim) or {}).get(alt, {}).get('perdidas_kw')
                            if isinstance(((medidas or {}).get(alim) or {}).get(alt), Mapping) else None)
    if medida is not None:
        return medida, 'medida con la alternativa'
    if alt in NO_CAMBIAN_EL_FLUJO:
        del_anio = next((a for a in sorted(anios, key=lambda a: a['anio']) if a['anio'] >= int(obra.get('anio', 0))),
                        None)
        kw = finite_or_none(((del_anio or {}).get('por_alimentador') or {}).get(alim, {}).get('perdidas_kw'))
        if kw is not None:
            return kw, 'la alternativa no cambia el flujo: las del alimentador sin obra en su año'
        return None, 'el diagnóstico no dio las pérdidas del alimentador en el año de la obra'
    return None, 'las pérdidas con la alternativa no se midieron: falta su flujo con la obra'


def costo_de_perdidas(kw: float | None, *, factor_carga: float | None, precio_energia_kwh: float | None,
                      precio_potencia_kw_mes: float | None) -> dict[str, Any]:
    """072:RF-140: el costo anual de las pérdidas técnicas de energía y de potencia (art. 14.1 c), como en el VAD.

    La energía perdida sale del factor de pérdidas de Buller y Woodrow (0,3·fc + 0,7·fc²), la misma fórmula que valora
    el ahorro de la cartera, a su precio de energía; la potencia perdida en la máxima, a su precio mensual. Sin alguno
    de los tres datos no hay costo: el costo anual queda incompleto y dice qué falta."""
    falta = [n for n, v in (('las pérdidas con la alternativa', kw), ('el factor de carga', factor_carga),
                            ('el precio de la energía', precio_energia_kwh),
                            ('el precio de la potencia', precio_potencia_kw_mes)) if v is None]
    if falta:
        return {'cp': None, 'energia': None, 'potencia': None, 'motivo': 'falta ' + ', '.join(falta)}
    fp = 0.3 * factor_carga + 0.7 * factor_carga ** 2
    energia = kw * 8760 * fp * precio_energia_kwh
    potencia = kw * 12 * precio_potencia_kw_mes
    return {'cp': energia + potencia, 'energia': energia, 'potencia': potencia, 'motivo': None}


# ------------------------------------------------------------------ 072:RF-142: metrado de la alternativa
METRADOS = ('usuarios', 'km', 'kva_sed', 'km_bt')
MOTIVO_METRADO = {'usuarios': 'el alimentador de la obra no tiene clientes leídos en la red cargada',
                  'km': 'la obra no cambia tramos de media tensión medidos, o no se sabe el largo de todos',
                  'kva_sed': 'la obra no cambia ni añade SED con potencia conocida',
                  'km_bt': 'el modelo no lleva la red de baja tensión'}


def metrado_de(obra: Mapping[str, Any], grupo: Sequence[Mapping[str, Any]],
               usuarios_por_alimentador: Mapping[str, int] | None) -> dict[str, Any]:
    """072:RF-142: usuarios, km MT, kVA de SED y km BT de la alternativa (art. 11.6 a), con el motivo de lo que falta.

    Los km MT son los de los tramos que cambia (sección, terna o alimentador nuevo); los kVA, los de las SED que cambia o
    añade; los usuarios, los del alimentador que atiende. Un dato que falte en uno de los tramos deja el total vacío: una
    suma parcial pasaría por el metrado entero."""
    alt = str(obra.get('alternativa'))
    out: dict[str, Any] = {}
    out['usuarios'] = (usuarios_por_alimentador or {}).get(obra.get('alimentador'))
    largos = [finite_or_none(p.get('km')) for p in grupo]
    out['km'] = (sum(largos) if alt in ('cambio_seccion', 'nueva_terna', 'nuevo_alimentador', 'refuerzo_red')
                 and largos and all(x is not None for x in largos) else finite_or_none(obra.get('km')))
    kvas = [finite_or_none(p.get('kva')) for p in grupo]
    out['kva_sed'] = (sum(kvas) if alt == 'nueva_sed' and kvas and all(x is not None for x in kvas)
                      else finite_or_none(obra.get('kva_sed')))
    out['km_bt'] = finite_or_none(obra.get('km_bt'))
    out['motivos'] = {k: MOTIVO_METRADO[k] for k in METRADOS if out[k] is None}
    return out


# ------------------------------------------------------------------ 072:RF-146: indicadores de proyectos ejecutados
def comparar_con_ejecutados(alternativa: str, indicadores: Mapping[str, float | None],
                            referencias: Mapping[str, Mapping[str, Any]] | None,
                            tolerancia_pct: float | None) -> dict[str, Any]:
    """072:RF-146: los indicadores de costo de la alternativa frente a los de proyectos ejecutados y en operación de su
    mismo tipo (art. 14.3). Uno por encima de su referencia más la tolerancia la descarta por «elevados costos» (la
    evaluación económica inicial del art. 11.6 b). Sin referencia de ese tipo, no se juzga y se dice."""
    ref = (referencias or {}).get(alternativa)
    if not ref:
        return {'comparada': False, 'excede': [], 'motivo': f'sin indicadores de proyectos ejecutados de «{alternativa}»'}
    tol = 1 + float(tolerancia_pct or 0) / 100
    excede = []
    for clave, valor in indicadores.items():
        r = finite_or_none(ref.get(clave))
        if valor is not None and r is not None and valor > r * tol:
            excede.append({'indicador': clave, 'valor': valor, 'referencia': r})
    return {'comparada': True, 'excede': excede, 'motivo': None}


# ------------------------------------------------------------------ 072:RF-147: recursos disponibles
def con_recursos(obras: Sequence[dict[str, Any]], recursos_por_anio: Mapping[Any, Any] | None) -> list[str]:
    """072:RF-147: corta la selección de cada año en los recursos económicos disponibles (art. 15.1).

    Recorre las obras seleccionadas en su orden de prioridad y acumula su inversión por año; la que no cabe queda fuera
    con «sin recursos en el año NN» y su motivo. Una obra sin costo no se puede contar contra el tope y se avisa. Sin
    recursos declarados para un año, ese año no se corta. Devuelve los avisos."""
    if not recursos_por_anio:
        return ['el perfil no da los recursos disponibles por año («planificacion.recursos_por_anio»): la selección '
                'no se corta por presupuesto']
    tope = {int(k): finite_or_none(v) for k, v in recursos_por_anio.items()}
    usado: dict[int, float] = {}
    avisos = []
    for o in sorted(obras, key=lambda o: o.get('prioridad') or 0):
        if o.get('descartada') or o.get('sobredimensionada'):
            continue
        anio = int(o['anio'])
        if tope.get(anio) is None:
            continue
        ci = finite_or_none(o.get('ci'))
        if ci is None:
            avisos.append(f"{o['codigo']}: sin costo, no se cuenta contra los recursos del año {anio:02d}")
            continue
        if usado.get(anio, 0.0) + ci > tope[anio]:
            o['descartada'] = f'sin recursos en el año {anio:02d}'
            o['fuera_de_presupuesto'] = {'recursos': tope[anio], 'usado': usado.get(anio, 0.0), 'inversion': ci}
            continue
        usado[anio] = usado.get(anio, 0.0) + ci
    return avisos


# ------------------------------------------------------------------ 072:RF-148: criterios del art. 15.3
CRITERIOS_ART_15_3 = ('crecimiento_demanda', 'incremento_ventas', 'subsanacion_calidad', 'calidad_suministro',
                      'renovacion_vida_util', 'remodelacion_estado')


def criterios_de(obra: Mapping[str, Any]) -> dict[str, float]:
    """072:RF-148: los seis criterios del art. 15.3, de 0 a 1, de lo que la obra ya trae: el crecimiento de la demanda y
    el incremento de ventas (kW y kWh nuevos), la calidad de producto o de suministro que subsana (su causa) y la
    renovación por vida útil o la remodelación por estado (el motivo de la remodelación)."""
    causa = str(obra.get('causa') or '')
    motivo = str(obra.get('motivo') or '').lower()
    return {'crecimiento_demanda': 1.0 if (obra.get('kw_nuevos') or 0) > 0 else 0.0,
            'incremento_ventas': 1.0 if (obra.get('energia_kwh') or 0) > 0 else 0.0,
            'subsanacion_calidad': 1.0 if causa in ('caida_de_tension', 'factor_de_potencia', 'sobretension') else 0.0,
            'calidad_suministro': 1.0 if causa in ('calidad_de_suministro', 'carga_sin_atender_en_contingencia') else 0.0,
            'renovacion_vida_util': 1.0 if obra.get('alternativa') == 'remodelacion' and 'vida' in motivo else 0.0,
            'remodelacion_estado': 1.0 if obra.get('alternativa') == 'remodelacion' and 'estado' in motivo else 0.0}


# ------------------------------------------------------------------ 072:RF-149: confiabilidad de cada alternativa
#: Alternativas que cambian la topología o la protección: su confiabilidad con la obra pide otro estudio de la 012.
CAMBIAN_LA_TOPOLOGIA = ('nuevo_alimentador', 'nueva_set', 'remodelacion')
ANIOS_DEL_ESTUDIO = (4, 8, 12, 16, 20)


def _indices(fila: Mapping[str, Any]) -> dict[str, float | None]:
    return {k: finite_or_none(fila.get(k)) for k in ('saifi', 'saidi', 'ens_kwh')}


def confiabilidad_con_la_obra(obra: Mapping[str, Any], fila: Mapping[str, Any] | None,
                              medida: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """072:RF-149: SAIFI, SAIDI y ENS del alimentador sin y con la alternativa (arts. 13.1 y 5.3.1).

    Sin la obra, la fila de la spec 012. Con ella: la ENS menos la que evita (equipos de suministro y enlaces); las obras
    de flujo que no cambian la topología ni la protección dejan los índices como están; las que la cambian quedan sin
    medir con su motivo, porque suponerlos sería inventarlos.

    072:RF-164: ``medida`` es la fila de la spec 012 del alimentador que DIgSILENT calculó con la obra sola de la
    alternativa (``tools/pide_pf.py``, RF-163); si es fiable, es la confiabilidad con la obra, también para las que
    cambian la topología, y lo dice ``medida``."""
    if medida and medida.get('fiable') is not False and any(
            finite_or_none(medida.get(k)) is not None for k in ('saifi', 'saidi', 'ens_kwh')):
        sin = _indices(fila) if fila and fila.get('fiable') is not False else None
        return {'sin': sin, 'con': _indices(medida), 'medida': True,
                'motivo': None if sin else 'sin la confiabilidad de la spec 012 del alimentador sin la obra'}
    if not fila or fila.get('fiable') is False:
        return {'sin': None, 'con': None, 'motivo': 'la confiabilidad de la spec 012 no dio índices fiables del '
                                                     'alimentador'}
    sin = {k: finite_or_none(fila.get(k)) for k in ('saifi', 'saidi', 'ens_kwh')}
    evitada = finite_or_none(obra.get('ens_evitada_kwh'))
    if evitada is not None and sin['ens_kwh'] is not None:
        return {'sin': sin, 'con': {'saifi': None, 'saidi': None, 'ens_kwh': max(0.0, sin['ens_kwh'] - evitada)},
                'motivo': 'SAIFI y SAIDI con la obra los da otra corrida de la confiabilidad; la ENS, la que evita'}
    if obra.get('alternativa') in CAMBIAN_LA_TOPOLOGIA or obra.get('causa') in (
            'calidad_de_suministro', 'carga_sin_atender_en_contingencia'):
        return {'sin': sin, 'con': None, 'motivo': 'la obra cambia la topología o la protección: su confiabilidad '
                                                   'con ella pide otra corrida de la spec 012'}
    return {'sin': sin, 'con': dict(sin), 'motivo': None}


def evaluacion_tecnica(obras: Sequence[Mapping[str, Any]], anios: Sequence[Mapping[str, Any]],
                       confiabilidad: Mapping[str, Mapping[str, Any]] | None) -> list[dict[str, Any]]:
    """072:RF-149: por alternativa y por año del estudio (04, 08, 12, 16 y 20, art. 10 b), la tensión mínima y la
    cargabilidad máxima del alimentador con las obras de ese año (o sin ellas si no se midió «Con proyecto»), y su
    confiabilidad sin y con la obra. Una alternativa que no cumple queda marcada como no factible técnicamente."""
    por_anio = {int(a['anio']): a for a in anios}
    filas = []
    for o in obras:
        alim = o.get('alimentador')
        conf = confiabilidad_con_la_obra(o, (confiabilidad or {}).get(alim))
        for t in ANIOS_DEL_ESTUDIO:
            a = por_anio.get(t)
            if a is None or t < int(o['anio']):
                continue
            # 072:RF-164: con la alternativa medida sola en DIgSILENT en ese año (RF-163), sus resultados mandan: la red
            # con su obra y nada más, y su confiabilidad con la obra.
            medida = (a.get('alternativas') or {}).get(str(o['codigo']))
            if medida and medida.get('converge') is not None:
                filas.append(_fila_medida(o, alim, t, medida, (confiabilidad or {}).get(alim)))
                continue
            caso = a.get('con_proyecto') or a
            red = (caso.get('por_alimentador') or a.get('por_alimentador') or {}).get(alim) or {}
            problemas = [p for p in (caso.get('problemas') or []) if isinstance(p, Mapping)
                         and p.get('alimentador') == alim]
            filas.append({'codigo': o['codigo'], 'alternativa': o['alternativa'], 'alimentador': alim, 'anio': t,
                          'con_obras': bool(a.get('con_proyecto')), 'vm_min': finite_or_none(red.get('vm_min')),
                          'cargabilidad_max_pct': finite_or_none(red.get('cargabilidad_max_pct')),
                          'factible': not problemas if a.get('con_proyecto') else None,
                          'confiabilidad': conf})
    return filas


def _fila_medida(o: Mapping[str, Any], alim: Any, t: int, medida: Mapping[str, Any],
                 fila_012: Mapping[str, Any] | None) -> dict[str, Any]:
    """072:RF-164: la fila de la evaluación técnica de una alternativa medida con su obra sola en el año ``t``."""
    cargas = medida.get('cargabilidad') or {}
    valores = [finite_or_none(v) for grupo in cargas.values() if isinstance(grupo, Mapping) for v in grupo.values()]
    valores = [v for v in valores if v is not None]
    red_012 = (((medida.get('estudios') or {}).get('confiabilidad') or {}).get('red') or {}).get(alim)
    problemas = [p for p in medida.get('problemas') or [] if isinstance(p, Mapping)]
    converge = bool(medida.get('converge'))
    return {'codigo': o['codigo'], 'alternativa': o['alternativa'], 'alimentador': alim, 'anio': t,
            'con_obras': True, 'medida': True, 'variaciones': list(medida.get('variaciones') or []),
            'vm_min': finite_or_none(medida.get('vm_min')) if converge else None,
            'cargabilidad_max_pct': max(valores) if converge and valores else None,
            'problemas': len(problemas), 'factible': (not problemas) if converge else False,
            'motivo': None if converge else (medida.get('motivo') or 'el flujo con la obra no converge'),
            'confiabilidad': confiabilidad_con_la_obra(o, fila_012, red_012)}


def resultados_por_alternativa(anios: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """072:RF-164: los resultados por barra (tensión) y por elemento (cargabilidad) de cada alternativa medida con su
    obra sola, en cada año del estudio: el anexo de simulaciones de las alternativas (art. 17 c.3). Antes el anexo solo
    llevaba el peor valor de cada alimentador."""
    filas = []
    for a in sorted(anios, key=lambda x: int(x['anio'])):
        for codigo, m in sorted((a.get('alternativas') or {}).items()):
            for barra, u in sorted((m.get('tensiones') or {}).items()):
                filas.append({'codigo': codigo, 'anio': int(a['anio']), 'clase': 'barra', 'elemento': barra,
                              'valor': finite_or_none(u), 'unidad': 'p.u.'})
            for grupo, valores in sorted((m.get('cargabilidad') or {}).items()):
                for elemento, v in sorted((valores or {}).items()):
                    filas.append({'codigo': codigo, 'anio': int(a['anio']), 'clase': grupo, 'elemento': elemento,
                                  'valor': finite_or_none(v), 'unidad': '%'})
    return filas


# ------------------------------------------------------------------ 072:RF-169: estudios de cada año en el informe
def estudios_del_diagnostico(anios: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """072:RF-169: lo que dejaron en cada año los estudios de DIgSILENT (RF-160 a RF-162), por tema: la operación en
    contingencia (art. 8.4 y 10 b.10), la protección y el seccionamiento (arts. 8.4 y 10 b.08) y la confiabilidad
    (art. 13), en filas para el informe y su anexo de diagnóstico. Un estudio que no se corrió en un año dice por qué."""
    contingencia, proteccion, confiabilidad, motivos = [], [], [], []
    for a in sorted(anios, key=lambda x: int(x['anio'])):
        t = int(a['anio'])
        for caso, est in (('sin', a.get('estudios')), ('con', (a.get('con_proyecto') or {}).get('estudios'))):
            for nombre, r in sorted((est or {}).items()):
                if r.get('motivo'):
                    motivos.append({'anio': t, 'caso': caso, 'estudio': nombre, 'motivo': r['motivo']})
            for c in ((est or {}).get('contingencias') or {}).get('contingencias') or []:
                contingencia.append({'anio': t, 'caso': caso, **{k: c.get(k) for k in (
                    'alimentador', 'elemento', 'converge', 'kw_sin_atender', 'vm_min', 'cargabilidad_max', 'motivo')}})
            for f in ((est or {}).get('protecciones') or {}).get('fallas') or []:
                disp = [d for d in f.get('dispositivos') or [] if isinstance(d, Mapping)]
                proteccion.append({'anio': t, 'caso': caso, 'falla': f.get('id'), 'tipo': f.get('tipo'),
                                   'ubicacion': f.get('ubicacion'), 'estado': f.get('estado'),
                                   'disparan': sorted(str(d['id']) for d in disp if d.get('estado') == 'disparo'),
                                   'no_arrancan': sorted(str(d['id']) for d in disp if d.get('estado') == 'no_arranco'),
                                   'motivo': f.get('motivo')})
            for alim, r in sorted((((est or {}).get('confiabilidad') or {}).get('red') or {}).items()):
                confiabilidad.append({'anio': t, 'caso': caso, 'alimentador': alim, 'fiable': r.get('fiable'),
                                      **_indices(r), 'motivo': r.get('motivo') or None})
    return {'contingencia': contingencia, 'proteccion': proteccion, 'confiabilidad': confiabilidad,
            'motivos': motivos}


def contingencias_del_diagnostico(informe: Mapping[str, Any] | None) -> dict[str, list[dict[str, Any]]]:
    """072:RF-169: las contingencias del primer año con N-1 de DIgSILENT (el 00 del diagnóstico), con la forma que lee
    :func:`contingencias_para_pide`. Antes el PIDE buscaba ``contingencias`` en la raíz del informe, donde nunca hubo."""
    for a in sorted((informe or {}).get('anios') or [], key=lambda x: int(x['anio'])):
        lista = (((a.get('estudios') or {}).get('contingencias') or {}).get('contingencias')) or []
        if lista:
            return {'contingencias': [{**c, 'anio': int(a['anio'])} for c in lista]}
    return {'contingencias': []}


# ------------------------------------------------------------------ 072:RF-150: coherencia con la empresa modelo
SIN_EMPRESA_MODELO = ('el perfil no da las características técnicas de la empresa modelo del último estudio de costos '
                      'del VAD («planificacion.empresa_modelo»)')


def coherencia_con_empresa_modelo(obra: Mapping[str, Any], modelo: Mapping[str, Any] | None) -> dict[str, Any]:
    """072:RF-150: si la alternativa usa la tensión, el tipo de red y el conductor de las instalaciones optimizadas de la
    empresa modelo del último estudio de costos del VAD (arts. 9.1, 12.2 y 12.4 e). Lo que la obra no dice no se
    juzga; lo que no coincide se avisa con su motivo, sin descartarla: la coherencia la revisa el ingeniero."""
    if not modelo:
        return {'coherente': None, 'diferencias': [], 'motivo': SIN_EMPRESA_MODELO}
    diferencias, juzgadas = [], 0
    for clave, lista, rotulo in (('kv', 'tensiones_kv', 'tensión'), ('tipo_red', 'tipos_de_red', 'tipo de red'),
                                 ('conductor', 'conductores', 'conductor')):
        valor, admitidos = obra.get(clave), modelo.get(lista)
        if valor is None or not admitidos:
            continue
        juzgadas += 1
        norma = [str(x).lower() for x in admitidos]
        if str(valor).lower() not in norma and not (isinstance(valor, (int, float)) and any(
                abs(float(valor) - float(x)) < 0.05 for x in admitidos if isinstance(x, (int, float)))):
            diferencias.append(f'{rotulo} {valor} no es de la empresa modelo ({", ".join(map(str, admitidos))})')
    if not juzgadas:
        return {'coherente': None, 'diferencias': [], 'motivo': 'la alternativa no dice su tensión, tipo de red ni '
                                                                'conductor'}
    return {'coherente': not diferencias, 'diferencias': diferencias, 'motivo': None}


# ------------------------------------------------------------------ 072:RF-151: densidad de carga y características
def densidad_por_anio(puntos: Iterable[tuple[float, float, float, bool]], *, lado_m: int, tasa: float,
                      anios: Sequence[int] = (4, 5, 6, 7)) -> dict[int, dict[tuple[int, int], dict]]:
    """072:RF-151: las cuadrículas de densidad (Tabla N.° 2) de cada año de evaluación (art. 12.3: 04 a 07), con la
    demanda del año 00 de cada punto (este, norte, kW, concentrada) crecida a la tasa del estudio."""
    from .pide import cuadriculas

    base = list(puntos)
    return {t: cuadriculas([(x, y, kw * (1 + tasa) ** t, conc) for x, y, kw, conc in base], lado_m) for t in anios}


def tasa_de_las_cabeceras(anios: Sequence[Mapping[str, Any]]) -> float | None:
    """La tasa anual equivalente de la demanda del estudio, de la suma de las cabeceras del año 00 al último año
    proyectado; sin los dos, ``None`` (no se supone un crecimiento)."""
    sumas = {int(a['anio']): sum(float(v) for v in (a.get('cabeceras_kw') or {}).values() if v is not None)
             for a in anios if a.get('cabeceras_kw')}
    ultimo = max((t for t in sumas if t > 0), default=None)
    if ultimo is None or not sumas.get(0):
        return None
    return (sumas[ultimo] / sumas[0]) ** (1 / ultimo) - 1


def densidad_del_estudio(puntos: Iterable[tuple[float, float, float, bool]], anios: Sequence[Mapping[str, Any]], *,
                         lado_m: int, crs: str | None) -> dict[str, Any]:
    """072:RF-151: la densidad del estudio para la web: las cuadrículas de los años 04 a 07 con la tasa de las cabeceras,
    su resumen por zona y su GeoJSON (solo con el CRS de la red: unas cuadrículas sin CRS no se pueden ubicar)."""
    from collections import Counter

    base = list(puntos)
    tasa = tasa_de_las_cabeceras(anios)
    if not base or tasa is None:
        return {'celdas': {}, 'lado_m': lado_m, 'resumen': [], 'geojson': {}, 'tasa': tasa,
                'motivo': 'sin suministros ubicados' if not base else 'sin la demanda del año 00 y de un año '
                                                                     'proyectado en las cabeceras'}
    celdas = densidad_por_anio(base, lado_m=lado_m, tasa=tasa)
    resumen = [{'anio': t, 'zona': z, 'n': n} for t, c in sorted(celdas.items())
               for z, n in sorted(Counter(x['zona'] for x in c.values()).items())]
    geojson = {t: geojson_de_densidad(c, lado_m=lado_m, anio=t, crs=crs) for t, c in celdas.items()} if crs else {}
    return {'celdas': celdas, 'lado_m': lado_m, 'resumen': resumen, 'geojson': geojson, 'tasa': tasa,
            'motivo': None if crs else 'sin el CRS de la red en el perfil: las cuadrículas no se escriben en GeoJSON'}


def zona_de_la_obra(obra: Mapping[str, Any], celdas: Mapping[tuple[int, int], Mapping[str, Any]],
                    lado_m: int) -> str | None:
    """072:RF-151: la zona de densidad de la cuadrícula donde cae la obra (``utm``: este y norte de su elemento)."""
    import math

    utm = obra.get('utm')
    if not utm or len(utm) < 2:
        return None
    clave = (math.floor(float(utm[0]) / lado_m) * lado_m, math.floor(float(utm[1]) / lado_m) * lado_m)
    return (celdas.get(clave) or {}).get('zona')


def caracteristicas_por_densidad(obra: Mapping[str, Any], zona: str | None,
                                 por_zona: Mapping[str, Mapping[str, Any]] | None) -> dict[str, Any]:
    """072:RF-151: el tipo de sistema, la topología, la tensión, el tipo de red y la protección de la alternativa según la
    zona de densidad de su cuadrícula urbana (art. 12.3), con la tabla del perfil (del sector típico del VAD)."""
    if zona is None:
        return {'caracteristicas': None, 'motivo': 'la obra no trae su ubicación o no cae en una cuadrícula con carga'}
    if not por_zona or zona not in por_zona:
        return {'caracteristicas': None, 'motivo': f'el perfil no da las características de la zona «{zona}» '
                                                   '(«planificacion.caracteristicas_por_zona»)'}
    return {'caracteristicas': dict(por_zona[zona]), 'zona': zona, 'motivo': None}


def geojson_de_densidad(celdas: Mapping[tuple[int, int], Mapping[str, Any]], *, lado_m: int, anio: int,
                        crs: str) -> dict[str, Any]:
    """072:RF-151: las cuadrículas de un año en GeoJSON (art. 10.c.03), cada una con su densidad y su zona, en el CRS de
    la red (el del perfil; sin él, quien llama no escribe el fichero)."""
    feats = []
    for (x0, y0), c in sorted(celdas.items()):
        feats.append({'type': 'Feature', 'properties': {'anio': anio, 'mw': c.get('mw'),
                                                        'mw_km2': c.get('densidad_mw_km2'), 'zona': c.get('zona'),
                                                        'color': c.get('color')},
                      'geometry': {'type': 'Polygon', 'coordinates': [[[x0, y0], [x0 + lado_m, y0],
                                                                       [x0 + lado_m, y0 + lado_m], [x0, y0 + lado_m],
                                                                       [x0, y0]]]}})
    return {'type': 'FeatureCollection', 'crs': {'type': 'name', 'properties': {'name': crs}}, 'features': feats}


# ------------------------------------------------------------------ 072:RF-152: ámbito del sistema
LEYES = ('LCE', 'LGER')
ZONAS = ('concesion', 'ZRT')


def ambito_del_sistema(sistema: str | None, ambitos: Mapping[str, Mapping[str, Any]] | None) -> dict[str, Any]:
    """072:RF-152: si el sistema eléctrico es de la LCE o de la LGER (SER) y si está en la zona de concesión o en la ZRT
    (art. 11.5), del perfil. Un sistema fuera de ese ámbito no entra en el PIDE; sin el dato, no se supone."""
    fila = (ambitos or {}).get(sistema or '')
    if not fila:
        return {'ley': None, 'zona': None, 'ser': None, 'dentro': None,
                'motivo': f'el perfil no da el ámbito del sistema «{sistema}» («planificacion.ambito_sistemas»)'}
    ley, zona = fila.get('ley'), fila.get('zona')
    if ley not in LEYES or zona not in ZONAS:
        return {'ley': ley, 'zona': zona, 'ser': None, 'dentro': False,
                'motivo': f'ámbito fuera del art. 11.5: ley {ley!r} (LCE o LGER) y zona {zona!r} (concesión o ZRT)'}
    return {'ley': ley, 'zona': zona, 'ser': ley == 'LGER', 'dentro': True, 'motivo': None,
            **{k: fila.get(k) for k in ('codigo', 'nombre', 'sector', 'ubicacion') if fila.get(k) is not None}}


def completar_obras(obras: Sequence[dict[str, Any]], *, plan: Mapping[str, Any],
                    sistema_de: Mapping[str, str] | None = None,
                    densidad: Mapping[str, Any] | None = None) -> list[str]:
    """072:RF-143 a RF-145, RF-150 a RF-152: a cada obra de la propuesta, su ámbito, su desglose por componente con los
    ítems A a I de cada uno, su COyM por actividades, su coherencia con la empresa modelo y las características que
    pide la densidad de su cuadrícula. Todo con los datos del perfil (``planificacion``); devuelve los avisos.

    ``densidad``: ``{'lado_m': …, 'celdas': {año: cuadrículas}}`` de :func:`densidad_por_anio`."""
    avisos: list[str] = []
    ambitos = plan.get('ambito_sistemas')
    celdas = (densidad or {}).get('celdas') or {}
    lado = (densidad or {}).get('lado_m')
    for o in obras:
        sistema = (sistema_de or {}).get(o.get('alimentador'))
        o['sistema'] = sistema
        o['ambito'] = ambito_del_sistema(sistema, ambitos)
        if o['ambito']['dentro'] is False:
            o['descartada'] = o.get('descartada') or f"fuera del ámbito del PIDE: {o['ambito']['motivo']}"
        o['desglose'] = desglose_por_componente(o, sistema_ser=o['ambito']['ser'])
        comps = o['desglose']['componentes']
        o['items_por_componente'] = {c: items_del_costo(v, plan.get('estructura_costos'))
                                     for c, v in comps.items() if v}
        coym = (o.get('regulada') or {}).get('coym') if o.get('ci') else None
        o['coym_por_actividades'] = coym_por_actividades(coym, plan.get('actividades_coym'))
        o['empresa_modelo'] = coherencia_con_empresa_modelo(o, plan.get('empresa_modelo'))
        for d in o['empresa_modelo']['diferencias']:
            avisos.append(f"{o['codigo']}: {d} (art. 12.2)")
        anio_celdas = celdas.get(int(o['anio'])) or celdas.get(str(o['anio']))
        zona = zona_de_la_obra(o, anio_celdas, int(lado)) if anio_celdas and lado else None
        o['densidad'] = caracteristicas_por_densidad(o, zona, plan.get('caracteristicas_por_zona'))
    return avisos


# ------------------------------------------------------------------ 072:RF-158: la 012 y las contingencias en el PIDE
def confiabilidad_para_pide(red: Mapping[str, Any] | None,
                            reconectadores: Mapping[str, Any] | None) -> dict[str, dict[str, Any]]:
    """072:RF-158: por alimentador, la fila del último estudio de confiabilidad de la spec 012 (SAIFI, SAIDI, ENS,
    fiable) con los equipos que propuso su optimización de reconectadores y la ENS que evitan, como la pide
    :func:`pide_rubros.alternativas_de_suministro`.

    La optimización da la mejora del conjunto: solo se atribuye a un alimentador si fue de uno solo; si no, queda sin
    ENS evitada y la alternativa lo dice."""
    out = {a: dict(f) for a, f in (red or {}).items() if isinstance(f, Mapping)}
    prop = ((reconectadores or {}).get('propuesta') or {}).get('por_alimentador') or {}
    mejora = finite_or_none(((reconectadores or {}).get('mejora') or {}).get('reduccion_kwh'))
    for alim, lista in prop.items():
        fila = out.setdefault(alim, {})
        fila['reconectadores'] = [{**e, 'equipo': e.get('equipo') or 'reconectador',
                                   'elemento': e.get('elemento') or e.get('tramo') or e.get('nombre')}
                                  for e in lista or () if isinstance(e, Mapping)]
        fila['mejora_kwh'] = mejora if len(prop) == 1 else None
    return out


def contingencias_para_pide(*fuentes: Mapping[str, Any] | None) -> list[dict[str, Any]]:
    """072:RF-158: las contingencias con carga sin atender del diagnóstico del PIDE y del último estudio guardado, sin
    repetir el mismo elemento de un alimentador (manda la primera fuente, la del diagnóstico del año)."""
    vistas, out = set(), []
    for f in fuentes:
        for c in (f or {}).get('contingencias') or ():
            if not isinstance(c, Mapping) or finite_or_none(c.get('kw_sin_atender')) is None:
                continue
            clave = (c.get('alimentador'), c.get('elemento'))
            if clave not in vistas:
                vistas.add(clave)
                out.append(dict(c))
    return out


# ------------------------------------------------------------------ 072:RF-159: interrupciones por causa (art. 8.4 h)
#: La mejora que reduce las interrupciones de cada clase de elemento que el histórico atribuye por su causa.
MEJORA_POR_CLASE = {'linea': 'reconectadores y seccionalizadores que acoten la zona afectada; remodelación del tramo',
                    'cable': 'remodelación del cable y seccionadores bajo carga para transferir',
                    'transformador': 'remodelación o cambio de la SED; protección de la SED',
                    'barra': 'remodelación de la barra y su protección',
                    'interruptor': 'mantenimiento o cambio del interruptor',
                    'reconectador': 'mantenimiento o cambio del reconectador',
                    'fusible': 'coordinación de fusibles y cambio por seccionador-fusible reconectador'}


def interrupciones_por_causa(historico: Mapping[str, Any] | None) -> dict[str, Any]:
    """072:RF-159: las interrupciones del histórico de la spec 012 por alimentador y por la clase de elemento que da su
    causa, por año, con la mejora que las reduce (art. 8.4 h). Sin histórico reconocido, nada y su motivo."""
    base = (historico or {}).get('base') or {}
    conteos, anios = base.get('conteos'), finite_or_none(base.get('anios'))
    if not (historico or {}).get('reconocido') or not conteos or not anios:
        return {'filas': [], 'motivo': 'sin histórico de interrupciones reconocido'}  # spec 012
    filas = []
    for alim, por_clase in sorted(conteos.items()):
        for clase, (sostenidas, momentaneas, horas) in sorted(por_clase.items()):
            filas.append({'alimentador': alim, 'clase': clase, 'sostenidas_por_anio': sostenidas / anios,
                          'momentaneas_por_anio': momentaneas / anios, 'horas_por_anio': horas / anios,
                          'mejora': MEJORA_POR_CLASE.get(clase, 'revisar la causa con la empresa')})
    filas.sort(key=lambda f: -f['horas_por_anio'])
    return {'filas': filas, 'motivo': None}

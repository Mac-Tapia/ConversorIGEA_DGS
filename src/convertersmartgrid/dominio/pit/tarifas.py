"""Tarifas y Compensaciones de los SST y SCT: el cálculo de la Norma Tarifas, Título III (107:RF-90 a RF-106).

Por qué (usuario, 2026-12-08): «el PIT debe cumplir la Norma Tarifas al 100 %, cada artículo con sus numerales». El
PIT ya elegía la alternativa de mínimo costo, pero no decía a quién se asigna el pago de cada elemento, ni su CMA, ni
el peaje que lo recupera. Aquí está cada cálculo, en funciones puras: el tipo de sistema (art. 4), el SER (13), la
asignación de pago (14), los costos (15 y 16), el COyM (17 y 18), los Factores de Pérdidas Medias (19 a 21), el
Ingreso Tarifario (22), la energía y su valor presente (23), el CMA (24), el peaje (25 y 26), la compensación (27) y
las fórmulas de actualización (28).

Ningún número de la norma está en el código: cada uno sale de su regla del registro (``config/normativa/
rcd_217_2013_tarifas.json`` y las del PIT), y lo que no trae la fuente (precios en barra, tipo de cambio, índices,
FAXC, porcentajes del Procedimiento de Asignación) se pide y, si falta, queda como hueco con su causa: nunca un 0.
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from ..registro_normativo import RegistroNormativo
from ..util import frc
from . import PitError
from . import norma as norma_pit

__all__ = [
    'PARTES', 'TIPOS', 'SER', 'SET_KV', 'EXCLUSION_AREA', 'ASIGNACION', 'DOBLE_TERNA', 'COYM', 'AGRUPACION',
    'EXCLUSION_FPMD', 'HORIZONTE_PEAJE', 'MESES_CM', 'FORMULA', 'regla', 'clasificar', 'es_set', 'conformar_ser',
    'asignar_pago', 'elegir_modulo', 'valor_nuevo', 'inversion_incremental', 'con_faxc', 'factor_doble_terna',
    'prorratear', 'desagregar', 'comparar_subterranea', 'coym_del_elemento', 'sumar', 'parte_de_transformador',
    'retiros', 'energia_por_parte', 'incluido_en_fpmd', 'fpmdp', 'fpmde', 'ponderar', 'barra_de_referencia',
    'ingreso_tarifario', 'factores_estacionales', 'mensualizar', 'tasa_mensual', 'vp_mensual', 'vp_anual', 'cma',
    'a_soles', 'actualizar', 'cma_del_titular', 'cma_del_area', 'peaje_unitario', 'peaje_acumulado',
    'compensacion_mensual', 'asignar_compensacion', 'coeficientes', 'factor_actualizacion', 'NIVELES_TENSION',
    'nivel_de_tension']

#: Las partes del sistema eléctrico equivalente (19.3, 19.5), en el sentido del flujo de la energía (26.1).
PARTES = ('MAT', 'MAT/AT', 'AT', 'AT/MT')

TIPOS = 'pit.tarifas.tipos_sistema'
SER = 'pit.tarifas.ser_por_tipo'
SET_KV = 'pit.tarifas.set_tension_min_kv'
EXCLUSION_AREA = 'pit.tarifas.exclusion_area'
ASIGNACION = 'pit.tarifas.asignacion_pago'
DOBLE_TERNA = 'pit.tarifas.factor_doble_terna'
COYM = 'pit.tarifas.coym_procedencia'
AGRUPACION = 'pit.tarifas.agrupacion_transformacion'
EXCLUSION_FPMD = 'pit.tarifas.exclusion_fpmd'
HORIZONTE_PEAJE = 'pit.tarifas.peaje_horizonte_anios'
MESES_CM = 'pit.tarifas.compensacion_meses'
FORMULA = 'pit.tarifas.formula_actualizacion'
NIVELES_TENSION = norma_pit.NIVELES_29_2
#: Los cuatro componentes del costo estándar (16.2) y su letra en la fórmula de actualización (28.3).
COMPONENTES = ('MN', 'ME', 'Al', 'Cu')


def regla(registro: RegistroNormativo | None, clave: str, fecha: str | None = None) -> Any:
    """El valor vigente de ``clave``; sin él, un error que la nombra: un cálculo de la norma no se hace sin su regla."""
    v = norma_pit.valor(registro, clave, fecha)
    if v is None:
        raise PitError(f'falta la regla {clave} en el registro normativo: no se supone')
    return v


# --------------------------------------------------------------------------- art. 4: tipo de sistema (107:RF-90)
def clasificar(elementos: Iterable[Mapping[str, Any]], tipos: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Cada elemento con su ``tipo_sistema`` del art. 4, su grupo (SST, SCT o ST059) y a quién se asigna su pago.

    Un tipo fuera de la lista del registro es un error que nombra el elemento y la lista; un elemento sin tipo, un
    hueco (``tipo_sistema`` None con su causa): no se supone. El SSTL queda como SSTD (4.1.4: «forman parte de los
    SSTD») y conserva su tipo de origen."""
    salida = []
    for e in elementos:
        t = str(e.get('tipo_sistema') or '').strip().upper()
        fila = dict(e)
        if not t:
            fila.update(tipo_sistema=None, causa_tipo='el elemento no declara su tipo de sistema (art. 4): no se supone')
            salida.append(fila)
            continue
        if t not in tipos:
            raise PitError(f'{e.get("id")}: tipo de sistema «{t}» fuera del art. 4 de la Norma Tarifas '
                           f'({", ".join(tipos)})')
        d = tipos[t]
        efectivo = str(d.get('forma_parte_de') or t)
        fila.update(tipo_sistema=efectivo, tipo_origen=t, grupo=d['grupo'], pago_tipo=d['pago'])
        salida.append(fila)
    return salida


# --------------------------------------------------------------------------- arts. 3.2, 3.27, 3.28 y 13 (107:RF-91, RF-92)
def es_set(kv_mayor: float | None, umbral_kv: float) -> bool | None:
    """SET si la mayor tensión es igual o superior al umbral (3.27); SED si es menor (3.28); sin tensión, ``None``."""
    if kv_mayor is None:
        return None
    return float(kv_mayor) >= float(umbral_kv)


def _origen_ser(e: Mapping[str, Any], criterio: Mapping[str, Any]) -> tuple[str | None, str]:
    """(origen del elemento en el SER, causa si no entra) según cómo conforma el SER su tipo (13.1)."""
    como = criterio['conforma']
    if e.get('ser_segun') and e.get('tipo_sistema') == 'ST059':
        como = str(e['ser_segun'])  # 13.1: el contrato del ST059 lo permite y lo declara el elemento
    if como == 'existentes_al':
        alta = str(e.get('fecha_alta') or '')
        if not alta:
            return None, 'SSTD sin fecha de alta: no se sabe si existía al ' + str(criterio['fecha'])
        if alta > str(criterio['fecha']):
            return None, f'SSTD con alta {alta}, posterior al {criterio["fecha"]} (13.1)'
        if e.get('baja') and criterio.get('menos_bajas'):
            return None, 'SSTD dado de baja (13.1: menos las instalaciones que se den de baja)'
        return f'SST existente al {criterio["fecha"]}', ''
    banderas = {'SEA': ('en_sea', 'Sistema Económicamente Adaptado (SEA)'),
                'plan_transmision': ('plan_transmision', 'Plan de Transmisión'),
                'plan_inversiones': ('plan_inversiones', 'Plan de Inversiones aprobado'),
                'contrato': ('contrato', 'contrato de concesión')}
    if como not in banderas:
        return None, f'el SER del tipo se conforma por «{como}», que el conversor no conoce'
    campo, nombre = banderas[como]
    if not e.get(campo):
        return None, f'{e["tipo_sistema"]}: el SER es el {nombre} (13.1) y el elemento no está en él («{campo}»)'
    return nombre, ''


def conformar_ser(elementos: Iterable[Mapping[str, Any]], criterios: Mapping[str, Any], umbral_set_kv: float,
                  exclusion: Mapping[str, Any]) -> dict[str, Any]:
    """El SER del Área de Demanda (3.25, 13.3) como unión de los SER de cada tipo (13.1), cada elemento con su origen.

    Fuera quedan, con su causa: lo usado o pagado en exclusiva por su Titular o por Usuarios Libres (3.2), las
    subestaciones que no son SET (3.27, 3.28) y lo que su tipo no lleva al SER. ``sin_criterios_10_12`` lista los
    elementos de SSTD y SCTPT, a cuyo SER no se aplican los arts. 10 a 12 (13.2): su SER no sale de comparar
    alternativas."""
    excluyentes = set(exclusion.get('uso_o_pago_exclusivo') or ())
    por_tipo: dict[str, list[str]] = {}
    area, fuera, sin_criterios, huecos = [], [], [], []
    for e in elementos:
        eid = str(e.get('id'))
        t = e.get('tipo_sistema')
        if t is None:
            huecos.append({'elemento': eid, 'causa': e.get('causa_tipo') or 'sin tipo de sistema'})
            continue
        if e.get('uso_exclusivo') in excluyentes:
            fuera.append({'elemento': eid, 'causa': f'usado o pagado en exclusiva por {e["uso_exclusivo"]} (3.2)'})
            continue
        if e.get('tipo') == 'set':
            set_ok = es_set(e.get('kv_mayor'), umbral_set_kv)
            if set_ok is None:
                huecos.append({'elemento': eid, 'causa': 'subestación sin su mayor tensión: no se sabe si es SET (3.27)'})
                continue
            if not set_ok:
                fuera.append({'elemento': eid, 'causa': f'SED: su mayor tensión {e["kv_mayor"]} kV es menor que '
                                                        f'{umbral_set_kv} kV (3.28)'})
                continue
        criterio = criterios.get(t)
        if criterio is None:
            huecos.append({'elemento': eid, 'causa': f'el registro no dice cómo se conforma el SER de {t} (13.1)'})
            continue
        origen, causa = _origen_ser(e, criterio)
        if origen is None:
            fuera.append({'elemento': eid, 'causa': causa})
            continue
        por_tipo.setdefault(t, []).append(eid)
        area.append({'elemento': eid, 'tipo_sistema': t, 'origen': origen})
        if not criterio.get('criterios_10_12', True):
            sin_criterios.append(eid)
    return {'por_tipo': por_tipo, 'area': area, 'fuera': fuera, 'sin_criterios_10_12': sin_criterios,
            'huecos': huecos, 'tipos_en_el_area': sorted(por_tipo)}


# --------------------------------------------------------------------------- art. 14: asignación de pago (107:RF-93)
def _par(demanda: float, regla_: str) -> dict[str, Any]:
    return {'demanda_pct': float(demanda), 'generacion_pct': 100.0 - float(demanda), 'regla': regla_}


def _es_acoplamiento(e: Mapping[str, Any]) -> bool:
    return e.get('tipo') == 'celda' and str(e.get('funcion') or '').strip().lower() == 'acoplamiento'


def asignar_pago(elementos: Sequence[Mapping[str, Any]], asignacion: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    """El porcentaje de pago a la demanda y a la generación de cada elemento a implementarse (14.1).

    En este orden: las celdas de acoplamiento (14.5.1, 14.5.2 y 14.5.4, esta con la proporción de las demás celdas de
    su SET), el SCTPI de uso exclusivo (14.3.1 y 14.3.2), el tipo cuyo pago es fijo (SSTD, SSTG: art. 4), el SCT
    asignado por entero a una parte y, en lo demás, el porcentaje que declara el estudio. Sin él, hueco con su causa."""
    fijo = {'demanda': 100.0, 'generacion': 0.0}
    salida: dict[str, dict[str, Any]] = {}
    pendientes = []
    for e in elementos:
        eid, t = str(e.get('id')), e.get('tipo_sistema')
        if _es_acoplamiento(e):
            if t == 'SCTPI':
                salida[eid] = _par(asignacion['acoplamiento_SCTPI']['demanda'], '14.5.1')
            elif str(e.get('requerida_por') or '') == 'generacion' or t == 'SCTG':
                salida[eid] = _par(100.0 - asignacion['acoplamiento_generacion']['generacion'], '14.5.2')
            else:
                pendientes.append(e)
            continue
        excl = str(e.get('uso_exclusivo_de') or '')
        if t == 'SCTPI' and excl == 'demanda':
            salida[eid] = _par(asignacion['SCTPI_exclusivo_demanda']['demanda'], '14.3.1')
        elif t == 'SCTPI' and excl == 'generacion':
            salida[eid] = _par(100.0 - asignacion['SCTPI_exclusivo_generacion']['generacion'], '14.3.2')
        elif e.get('pago_tipo') in fijo:
            salida[eid] = _par(fijo[e['pago_tipo']], f'art. 4 ({t})')
        elif str(e.get('asignado') or '') in fijo:
            salida[eid] = _par(fijo[str(e['asignado'])], f'14.1 (SCT asignado a la {e["asignado"]})')
        elif e.get('pct_demanda') is not None:
            salida[eid] = _par(float(e['pct_demanda']), '14.1 (porcentaje del estudio)')
        else:
            salida[eid] = {'demanda_pct': None, 'generacion_pct': None, 'regla': '14.1',
                           'causa': f'{t or "sin tipo"} compartido sin el porcentaje de asignación del estudio: no se '
                                    'supone'}
    for e in pendientes:  # 14.5.4: la proporción de las demás celdas de la misma SET
        eid = str(e.get('id'))
        otras = [salida[str(o['id'])] for o in elementos if o.get('set') == e.get('set') and o is not e
                 and o.get('tipo') == 'celda' and not _es_acoplamiento(o)
                 and salida.get(str(o['id']), {}).get('demanda_pct') is not None]
        if not otras:
            salida[eid] = {'demanda_pct': None, 'generacion_pct': None, 'regla': '14.5.4',
                           'causa': f'celda de acoplamiento de la SET {e.get("set")} sin otras celdas con asignación'}
            continue
        demanda = sum(o['demanda_pct'] for o in otras) / len(otras)
        salida[eid] = _par(demanda, '14.5.4 (proporción de las demás celdas de la SET)')
    return salida


# --------------------------------------------------------------------------- arts. 15 y 16: costos (107:RF-94 a RF-96)
def elegir_modulo(elemento: Mapping[str, Any], candidatos: Iterable[Mapping[str, Any]],
                  atributos: Sequence[str] = ('clima', 'altitud', 'terreno', 'espacio', 'zona')
                  ) -> tuple[dict[str, Any] | None, str]:
    """El Módulo Estándar eficiente del elemento (15.4): de los candidatos cuyas características (clima, altitud, tipo
    de terreno, disponibilidad de espacio y zona urbana o rural) coinciden con las del elemento, el de menor costo.
    Un atributo que el elemento no declara, o ningún candidato que coincida, es la causa de no elegir."""
    faltan = [a for a in atributos if elemento.get(a) in (None, '')]
    if faltan:
        return None, f'{elemento.get("id")}: no declara {faltan} (15.4): el módulo eficiente no se elige a ciegas'
    validos = [m for m in candidatos if all(str(m.get(a)) == str(elemento[a]) for a in atributos)]
    if not validos:
        return None, f'{elemento.get("id")}: ningún módulo coincide con {[elemento[a] for a in atributos]} (15.4)'
    return dict(min(validos, key=lambda m: (float(m['costo']), str(m.get('codigo'))))), ''


def valor_nuevo(costo_modulo: float, cantidad: float = 1.0, factor: float = 1.0) -> dict[str, float]:
    """El costo del elemento como instalación nueva (15.5): módulo × cantidad × factor (16.5), sin depreciación."""
    return {'costo': float(costo_modulo) * float(cantidad) * float(factor), 'depreciacion': 0.0}


def inversion_incremental(nuevo: float, anterior: float, tipo: str) -> tuple[float | None, str]:
    """La inversión incremental de un componente sustituido por otro de más capacidad (15.6): el módulo nuevo menos el
    anterior. Un transformador de potencia queda fuera de la regla (se valora entero) y una diferencia negativa no es
    un incremento de capacidad."""
    if tipo in ('trafo2', 'trafo3'):
        return float(nuevo), 'transformador de potencia: fuera del 15.6, se valora el módulo entero'
    d = float(nuevo) - float(anterior)
    if d < 0:
        return None, f'el módulo nuevo ({nuevo}) cuesta menos que el anterior ({anterior}): no incrementa capacidad'
    return d, '15.6: módulo con el incremento menos el módulo anterior'


def con_faxc(valor_maximo: float, elemento: Mapping[str, Any], que: str) -> tuple[float | None, str]:
    """El costo de inversión (15.7), el COyM (17.5) o el CMA (24.11) de un SCT reasignado por el DS 018-2021-EM: el
    valor máximo aprobado por el factor de ajuste por competencia (FAXC) de su proceso. Sin FAXC, hueco."""
    if not elemento.get('reasignada_ds_018_2021'):
        return float(valor_maximo), ''
    faxc = elemento.get('faxc')
    if faxc in (None, ''):
        return None, (f'{elemento.get("id")}: SCT reasignado por el DS 018-2021-EM sin el FAXC de su proceso: el {que} '
                      'no se calcula')
    return float(valor_maximo) * float(faxc), f'{que} = valor máximo × FAXC {float(faxc):g}'


def factor_doble_terna(codigo_modulo: str, preparada: bool, circuitos: int,
                       factores: Mapping[str, float]) -> tuple[float | None, str]:
    """El factor del 16.5: 1 salvo la línea aérea preparada para doble terna con un solo circuito, que toma el de la
    familia de su módulo. Una familia que el cuadro no trae es un hueco."""
    if not preparada or int(circuitos) >= 2:
        return 1.0, ''
    familia = next((k for k in sorted(factores, key=len, reverse=True) if str(codigo_modulo).startswith(k)), None)
    if familia is None:
        return None, f'el módulo {codigo_modulo} no es de una familia del cuadro del 16.5 ({sorted(factores)})'
    return float(factores[familia]), f'16.5: doble terna con un circuito, familia {familia}'


def prorratear(elementos: Sequence[Mapping[str, Any]], comunes: Mapping[str, Mapping[str, float]],
               incrementales: Mapping[str, Mapping[str, float]] | None = None) -> dict[str, Any]:
    """El prorrateo de las obras comunes y servicios auxiliares (16.1.1) y del centro de control y telecomunicaciones
    incremental (16.1.3) entre los elementos nuevos de cada SET nueva que entran el mismo año, en proporción a su
    costo. La celda de acoplamiento no se prorratea y queda como un elemento más (16.1.2); en una SET existente no se
    prorratea nada.

    ``comunes``: (set, año) como «set|año» → monto; ``incrementales``: «set|año» → {'centro_control', 'telecom'}.
    Devuelve el costo y las alícuotas de cada elemento y los montos que no se repartieron, con su causa."""
    incrementales = incrementales or {}
    filas = {str(e['id']): {'elemento': str(e['id']), 'costo_basico': float(e['costo']), 'comunes': 0.0,
                            'centro_control': 0.0, 'telecom': 0.0} for e in elementos}
    sin_repartir = []
    grupos: dict[str, list[Mapping[str, Any]]] = {}
    for e in elementos:
        grupos.setdefault(f'{e.get("set")}|{e.get("anio")}', []).append(e)
    for clave in sorted(set(comunes) | set(incrementales)):
        miembros = grupos.get(clave, [])
        nueva = bool(miembros) and all(e.get('set_nueva') for e in miembros)
        reparten = [e for e in miembros if not _es_acoplamiento(e)]
        montos = {'comunes': float(sum((comunes.get(clave) or {}).values())),
                  **{k: float(v) for k, v in (incrementales.get(clave) or {}).items()}}
        if not nueva or not reparten:
            causa = ('SET existente: no aplica el prorrateo (16.1.1, 16.1.3)' if miembros
                     else 'ningún elemento nuevo de esa SET entra ese año')
            sin_repartir += [{'grupo': clave, 'concepto': k, 'monto': v, 'causa': causa} for k, v in montos.items() if v]
            continue
        base = sum(float(e['costo']) for e in reparten)
        for e in reparten:
            for k, v in montos.items():
                filas[str(e['id'])][k] += v * float(e['costo']) / base
    for f in filas.values():
        f['costo_total'] = f['costo_basico'] + f['comunes'] + f['centro_control'] + f['telecom']
    return {'elementos': filas, 'sin_repartir': sin_repartir}


def desagregar(componentes_modulo: Mapping[str, float] | None, factor: float = 1.0) -> tuple[dict[str, float] | None,
                                                                                             str]:
    """El costo del elemento en procedencia nacional, extranjera, aluminio y cobre (16.2), desde los cuatro
    componentes de su Costo Estándar. Un módulo sin los cuatro no se desagrega a ojo."""
    if not componentes_modulo or any(componentes_modulo.get(c) is None for c in COMPONENTES):
        return None, f'el Costo Estándar no trae los componentes {list(COMPONENTES)} (16.2)'
    return {c: float(componentes_modulo[c]) * float(factor) for c in COMPONENTES}, ''


def comparar_subterranea(ci_juntos: float, ci_primero: float, ci_segundo: float, anios_desfase: int,
                         tasa: float) -> dict[str, Any]:
    """Los dos circuitos subterráneos de la misma ruta (16.6): a la vez, o desfasados como circuitos independientes;
    la conveniencia, por valor presente con la tasa del art. 79 de la LCE."""
    vp_juntos = float(ci_juntos)
    vp_desfasados = float(ci_primero) + float(ci_segundo) / (1 + tasa) ** int(anios_desfase)
    elegida = 'a_la_vez' if vp_juntos <= vp_desfasados else 'desfasados'
    return {'vp_a_la_vez': vp_juntos, 'vp_desfasados': vp_desfasados, 'elegida': elegida,
            'circuitos_independientes': elegida == 'desfasados'}


# --------------------------------------------------------------------------- arts. 17 y 18: COyM (107:RF-97)
def coym_del_elemento(ci: float, pct: float | None, tipo_sistema: str | None,
                      regla_coym: Mapping[str, Any]) -> dict[str, Any]:
    """El COyM del elemento: su CI por el porcentaje vigente (17.2, 17.3), nada para el SSTD (17.1) y todo de
    procedencia nacional (17.4)."""
    if tipo_sistema in (regla_coym.get('sin_coym') or ()):
        return {'coym': None, 'procedencia': None, 'causa': f'{tipo_sistema}: el COyM forma parte de su CMA (17.1)'}
    if pct is None:
        return {'coym': None, 'procedencia': None, 'causa': 'sin porcentaje de COyM vigente'}
    return {'coym': float(ci) * float(pct) / 100, 'procedencia': str(regla_coym['procedencia']), 'causa': ''}


def sumar(filas: Iterable[Mapping[str, Any]], por: Sequence[str], campo: str) -> dict[tuple, float]:
    """La suma de ``campo`` por las claves ``por`` (18.3: por responsable de pago, titular, nivel y año; 16.4)."""
    total: dict[tuple, float] = {}
    for f in filas:
        if f.get(campo) is None:
            continue
        k = tuple(f.get(p) for p in por)
        total[k] = total.get(k, 0.0) + float(f[campo])
    return total


# --------------------------------------------------------------------------- arts. 19 a 21: FPMd (107:RF-98, RF-99)
def nivel_de_tension(kv: float | None, rangos: Mapping[str, Mapping[str, Any]]) -> str | None:
    """El nivel (MAT, AT, MT o BT) de una tensión con la definición «Nivel de Tensión» del 29.2: MAT las de su lista;
    AT desde 30 kV y por debajo de 138; MT por encima de 1 kV y por debajo de 30; BT hasta 1 kV. Por qué no la lista del
    12.1.1: esa es la de las tensiones con que se diseña; una red existente de 66 o 69 kV es AT y sin esta definición
    sus elementos se quedaban sin parte del sistema equivalente. Una tensión por encima de la lista de MAT que no está
    en ella devuelve ``None``."""
    return norma_pit.nivel_29_2(kv, rangos)
    kv = float(kv)
    if any(abs(kv - float(v)) <= 1e-3 * float(v) for v in (rangos.get('MAT') or {}).get('kv') or ()):
        return 'MAT'
    at, mt, bt = rangos.get('AT') or {}, rangos.get('MT') or {}, rangos.get('BT') or {}
    if at and float(at['desde_kv']) <= kv < float(at['hasta_kv']):
        return 'AT'
    if mt and float(mt['mayor_que_kv']) < kv < float(mt['hasta_kv']):
        return 'MT'
    if bt and kv <= float(bt['hasta_kv']):
        return 'BT'
    return None


def parte_de_transformador(niveles: Sequence[str], agrupacion: Mapping[str, Sequence[Sequence[str]]]) -> str | None:
    """La parte (MAT/AT o AT/MT) de un transformador por los niveles de sus devanados, de mayor a menor (19.6). Dos devanados en el
    mismo nivel (60/22,9/10 kV) son la misma relación que uno: sin esto, la inversión de esos transformadores no sumaba en ninguna
    parte (107:RF-350)."""
    orden = {'MAT': 0, 'AT': 1, 'MT': 2}
    clave = sorted(niveles, key=lambda n: orden.get(n, 9))
    for buscada in (clave, list(dict.fromkeys(clave))):
        for parte, relaciones in agrupacion.items():
            if any(list(r) == buscada for r in relaciones):
                return parte
    return None


def retiros(demandas: Mapping[str, float], perdidas: Mapping[str, float],
            inyecciones: Mapping[str, float] | None = None) -> dict[str, float]:
    """La potencia (o energía) que se retira de cada parte del sistema equivalente (19.5):
    AT/MT = DMT; AT = AT/MT + DAT B + p AT/MT; MAT/AT = AT + DAT A + p AT; MAT = MAT/AT + DMAT B + p MAT/AT.
    Las inyecciones de generación aguas abajo con régimen anual se descuentan del retiro de su parte."""
    d = {k: float(demandas.get(k) or 0.0) for k in ('DMT', 'DAT_A', 'DAT_B', 'DMAT_A', 'DMAT_B')}
    iny = {p: float((inyecciones or {}).get(p) or 0.0) for p in PARTES}
    r: dict[str, float] = {}
    r['AT/MT'] = d['DMT'] - iny['AT/MT']
    r['AT'] = r['AT/MT'] + d['DAT_B'] + float(perdidas.get('AT/MT') or 0.0) - iny['AT']
    r['MAT/AT'] = r['AT'] + d['DAT_A'] + float(perdidas.get('AT') or 0.0) - iny['MAT/AT']
    r['MAT'] = r['MAT/AT'] + d['DMAT_B'] + float(perdidas.get('MAT/AT') or 0.0) - iny['MAT']
    return r


def energia_por_parte(demandas: Mapping[str, float]) -> dict[str, float]:
    """La demanda que pasa por cada parte (25.2, con las demandas del 19.5): la que se usa en el peaje unitario."""
    d = {k: float(demandas.get(k) or 0.0) for k in ('DMT', 'DAT_A', 'DAT_B', 'DMAT_B')}
    return {'MAT': d['DMAT_B'] + d['DAT_A'] + d['DAT_B'] + d['DMT'], 'MAT/AT': d['DAT_A'] + d['DAT_B'] + d['DMT'],
            'AT': d['DAT_B'] + d['DMT'], 'AT/MT': d['DMT']}


def incluido_en_fpmd(e: Mapping[str, Any], exclusion: Mapping[str, Any],
                     asignacion: Mapping[str, Any] | None = None) -> tuple[bool, str]:
    """Si el elemento entra en el cálculo de los FPMd: solo los asignados a la demanda (19.2), y no los conectados
    directamente entre dos barras con Precios en Barra ni los SSTG o SCTG (19.8)."""
    t = 'SCTG' if e.get('tipo_sistema') in ('SCTPT', 'SCTPI', 'SCTLN') and e.get('asignado') == 'generacion' \
        else e.get('tipo_sistema')
    if t in (exclusion.get('tipos') or ()):
        return False, f'{t}: excluido de los FPMd (19.8)'
    if exclusion.get('entre_barras_con_precio') and e.get('entre_barras_con_precio'):
        return False, 'conectado entre dos barras con Precios en Barra (19.8)'
    if asignacion is not None and not (asignacion.get('demanda_pct') or 0) > 0:
        return False, 'sin pago asignado a la demanda (19.2)'
    return True, ''


def fpmdp(perdidas: float, retirada: float) -> float:
    """FPMdP = 1 + p/P (20.3): p, pérdidas de potencia de la parte; P, potencia que se retira de ella."""
    if retirada <= 0:
        raise PitError(f'potencia retirada {retirada}: sin ella no hay FPMdP (20.3)')
    return 1 + float(perdidas) / float(retirada)


def fpmde(p_pu: float, fcarga: float, coeficientes: Mapping[str, float]) -> float:
    """FPMdE = 1 + p(p.u.)·fperd/fcarga (21.2), con fperd = a·fcarga + b·fcarga² de la regla ``pit.factor_perdidas``."""
    if fcarga <= 0:
        raise PitError(f'factor de carga {fcarga}: sin él no hay FPMdE (21.2)')
    return 1 + float(p_pu) * norma_pit.factor_de_perdidas(fcarga, coeficientes) / fcarga


def ponderar(valores: Mapping[Any, float], pesos: Mapping[Any, float]) -> float:
    """El promedio de ``valores`` ponderado por ``pesos``: los FPMd de los sistemas por su demanda (19.7) y de los
    cuatro años por su energía (19.4, nota (1) del F-510)."""
    total = sum(float(pesos[k]) for k in valores)
    if total <= 0:
        raise PitError('sin demanda con que ponderar los FPMd (19.4, 19.7)')
    return sum(float(valores[k]) * float(pesos[k]) for k in valores) / total


def barra_de_referencia(barras: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """La Barra de Referencia de Generación desde la que se expanden los precios (19.1, 3.4): una barra con Precio en
    Barra de energía fijado; si hay varias, la que da el menor precio reflejado."""
    con_precio = [b for b in barras if b.get('precio_reflejado') is not None]
    if not con_precio:
        raise PitError('ninguna Barra de Referencia de Generación con su precio (3.4): no se expanden los precios')
    return dict(min(con_precio, key=lambda b: (float(b['precio_reflejado']), str(b.get('id')))))


# --------------------------------------------------------------------------- art. 22: Ingreso Tarifario (107:RF-100)
def ingreso_tarifario(e: Mapping[str, Any], meses: Sequence[Mapping[str, float]], tasa_anual: float,
                      asignacion: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """El IT mensual por potencia y por energía de un elemento (22.1; F-511, F-512): lo retirado en la barra 2 por su
    precio menos lo inyectado en la barra 1 por el suyo, y su total anualizado a fin de año con la tasa mensual (nota
    (2) del F-511). Solo para elementos de MAT o MAT/MAT, asignados total o parcialmente a la demanda y conectados
    entre dos barras con Precios en Barra; los demás no tienen IT y se dice por qué."""
    if e.get('parte') not in ('MAT',) and e.get('niveles') != ['MAT', 'MAT']:
        return {'aplica': False, 'causa': 'no es de MAT ni MAT/MAT (22.1)'}
    if not e.get('entre_barras_con_precio'):
        return {'aplica': False, 'causa': 'no está conectado entre dos barras con Precios en Barra (22.1)'}
    if asignacion is not None and not (asignacion.get('demanda_pct') or 0) > 0:
        return {'aplica': False, 'causa': 'no está asignado a la demanda (22.1)'}
    tm = tasa_mensual(tasa_anual)
    potencia, energia = [], []
    for m in meses:
        potencia.append(float(m['p2_mw']) * float(m['precio_potencia2']) - float(m['p1_mw']) * float(m['precio_potencia1']))
        energia.append(float(m['e2_mwh']) * float(m['precio_energia2']) - float(m['e1_mwh']) * float(m['precio_energia1']))
    n = len(meses)
    anualizar = lambda xs: sum(x * (1 + tm) ** (n - j) for j, x in enumerate(xs, start=1))  # noqa: E731
    return {'aplica': True, 'it_potencia': potencia, 'it_energia': energia,
            'anualizado_potencia': anualizar(potencia), 'anualizado_energia': anualizar(energia)}


# --------------------------------------------------------------------------- art. 23: energía (107:RF-101)
def factores_estacionales(mensual: Sequence[float | None]) -> tuple[list[float], list[str]]:
    """Los Feei = Ei/Eanual del Año Representativo (23.2). Un mes sin valor toma el del mes siguiente (y el último, el
    primero del año siguiente, que es el del mismo año: enero); la suma tiene que dar 1,00."""
    if len(mensual) != 12:
        raise PitError(f'el Año Representativo trae {len(mensual)} meses: el 23.2 pide 12')
    valores = list(mensual)
    avisos = []
    if all(v is None for v in valores):
        raise PitError('el Año Representativo no trae ningún mes de energía (23.2)')
    for i in reversed(range(12)):
        if valores[i] is None:
            j = (i + 1) % 12
            while valores[j] is None:
                j = (j + 1) % 12
            valores[i] = valores[j]
            avisos.append(f'el mes {i + 1} sin energía toma el valor del mes {j + 1} (23.2)')
    total = sum(float(v) for v in valores)
    fee = [float(v) / total for v in valores]
    if abs(sum(fee) - 1.0) > 1e-9:
        raise PitError(f'los Feei suman {sum(fee)} y el 23.2 exige 1,00')
    return fee, avisos


def mensualizar(energia_anual: Mapping[int, float], fee: Sequence[float]) -> list[tuple[int, int, float]]:
    """La energía anual de cada año del Periodo Tarifario en valores mensuales con los Feei (23.1, 23.2)."""
    return [(a, m, float(energia_anual[a]) * fee[m - 1]) for a in sorted(energia_anual) for m in range(1, 13)]


def tasa_mensual(tasa_anual: float) -> float:
    """La Tasa Mensual de actualización (25.1): (1 + tasa anual)^(1/12) − 1."""
    return (1 + float(tasa_anual)) ** (1 / 12) - 1


def vp_mensual(valores: Sequence[float], tasa_anual: float) -> float:
    """El valor presente de una serie mensual a fin de mes con la tasa mensual (23.3, 25.1)."""
    tm = tasa_mensual(tasa_anual)
    return sum(float(v) / (1 + tm) ** j for j, v in enumerate(valores, start=1))


def vp_anual(valores: Sequence[float], tasa_anual: float) -> float:
    """El valor presente de una serie anual a fin de año con la tasa anual (25.1)."""
    return sum(float(v) / (1 + float(tasa_anual)) ** i for i, v in enumerate(valores, start=1))


# --------------------------------------------------------------------------- art. 24: CMA (107:RF-102, RF-103)
def cma(ci: float, coym: float | None, tasa: float, vida: float, tipo_sistema: str | None = None) -> dict[str, Any]:
    """CMA = @CI + COyM (24.2): la anualidad del CI a fin de año con la vida útil y la tasa del registro (la única
    fórmula del FRC, ``util.frc``) más el COyM. El SSTD tiene su CMA equivalente fijado por única vez (24.1): no se
    recalcula."""
    if tipo_sistema == 'SSTD':
        return {'cma': None, 'causa': 'SSTD: su CMA equivalente se fijó por única vez (24.1); se actualiza, no se '
                                      'recalcula'}
    anualidad = float(ci) * frc(float(tasa), float(vida))
    if coym is None:
        return {'cma': None, 'anualidad': anualidad, 'causa': 'sin COyM: el CMA no se completa'}
    return {'cma': anualidad + float(coym), 'anualidad': anualidad, 'coym': float(coym), 'causa': ''}


def a_soles(monto_usd: float, tipo_cambio: float | None) -> tuple[float | None, str]:
    """El CMA en moneda nacional con el tipo de cambio venta SBS del último día hábil de marzo (24.6); sin él, hueco."""
    if tipo_cambio in (None, '') or float(tipo_cambio) <= 0:
        return None, 'sin el tipo de cambio venta SBS del último día hábil de marzo (24.6): no se convierte'
    return float(monto_usd) * float(tipo_cambio), ''


def actualizar(monto: float, factor: float | None) -> tuple[float | None, str]:
    """Un CMA actualizado con el Factor de Actualización de su fórmula (24.3, 24.5, 28.3); sin factor, hueco."""
    if factor is None:
        return None, 'sin el Factor de Actualización de su fórmula (24.3): no se actualiza'
    return float(monto) * float(factor), ''


def cma_del_titular(altas: Iterable[Mapping[str, Any]], bajas: Iterable[Mapping[str, Any]],
                    fa_sstd: float | None) -> dict[str, Any]:
    """El CMA de un titular: el de sus instalaciones y altas, menos el de las bajas actualizado (24.4), cada baja con
    la fórmula del CMA inicial del SSTD (24.1.7)."""
    total = sum(float(a['cma']) for a in altas)
    deducido, huecos = 0.0, []
    for b in bajas:
        v, causa = actualizar(float(b['cma']), fa_sstd)
        if v is None:
            huecos.append({'elemento': b.get('id'), 'causa': causa})
            continue
        deducido += v
    return {'cma': total - deducido if not huecos else None, 'deducido_por_bajas': deducido, 'huecos': huecos}


def cma_del_area(cma_sstd: float, elementos: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """El CMA para el peaje del área (24.8): el de los SSTD más el de cada elemento de los SCT existentes, con solo las
    altas y bajas validadas en la Liquidación Anual de Ingresos; y las del plan anterior ya en servicio y no
    liquidadas (24.10). Lo no validado se lista y no entra."""
    dentro, fuera = [], []
    for e in elementos:
        if e.get('validada_liquidacion') or (e.get('del_plan_anterior') and e.get('en_servicio')
                                             and not e.get('liquidada')):
            dentro.append(e)
        else:
            fuera.append({'elemento': e.get('id'), 'causa': 'alta o baja sin validar en la Liquidación Anual (24.8)'})
    signo = lambda e: -1.0 if e.get('baja') else 1.0  # noqa: E731
    total = float(cma_sstd) + sum(signo(e) * float(e['cma']) for e in dentro)
    return {'cma': total, 'incluidos': [e.get('id') for e in dentro], 'fuera': fuera}


# --------------------------------------------------------------------------- arts. 25 y 26: peaje (107:RF-104)
def peaje_unitario(cma_menos_it: Sequence[float], demanda_gwh_mensual: Sequence[float], tasa_anual: float,
                   horizonte_anios: int) -> dict[str, float]:
    """PU = VP(CMA − IT anuales) / VP(demandas mensuales) en el horizonte del 25.1, en ctm S/./kWh: CMA en miles de
    S/. y demanda en GWh (miles S/. / GWh = 0,1 ctm S/./kWh)."""
    if len(cma_menos_it) != horizonte_anios or len(demanda_gwh_mensual) != 12 * horizonte_anios:
        raise PitError(f'el peaje pide {horizonte_anios} años de CMA − IT y {12 * horizonte_anios} meses de demanda '
                       f'(25.1); llegan {len(cma_menos_it)} y {len(demanda_gwh_mensual)}')
    vp_c = vp_anual(cma_menos_it, tasa_anual)
    vp_e = vp_mensual(demanda_gwh_mensual, tasa_anual)
    if vp_e <= 0:
        raise PitError('sin demanda de energía: no hay peaje unitario (25.1)')
    return {'vp_cma_it': vp_c, 'vp_energia': vp_e, 'pu': vp_c / vp_e * 0.1}


def peaje_acumulado(pu: Mapping[str, float]) -> dict[str, float]:
    """El peaje acumulado en el sentido del flujo (26.1): MAT; AT = MAT + MAT/AT + AT; MT = AT + AT/MT."""
    mat = float(pu.get('MAT') or 0.0)
    at = mat + float(pu.get('MAT/AT') or 0.0) + float(pu.get('AT') or 0.0)
    return {'MAT': mat, 'AT': at, 'MT': at + float(pu.get('AT/MT') or 0.0)}


# --------------------------------------------------------------------------- art. 27: compensación (107:RF-105)
def compensacion_mensual(cma_generacion: float, tasa_anual: float, meses: int) -> float:
    """CM = CMA × tm / (1 − (1 + tm)^−meses): los pagos uniformes de 12 meses de la parte del CMA asignada a los
    generadores (27.3). tm / (1 − (1 + tm)^−n) es el FRC a la tasa mensual en n meses: sale de ``util.frc``, la única
    fórmula del FRC (107:RF-11, 108:RF-13)."""
    tm = tasa_mensual(tasa_anual)
    return float(cma_generacion) * frc(tm, int(meses))


def asignar_compensacion(grupos: Mapping[str, Mapping[str, Any]], tasa_anual: float, meses: int) -> dict[str, Any]:
    """Un único monto por grupo de instalaciones asignadas al mismo grupo de generadores (27.1), repartido a cada
    generador con los porcentajes del Procedimiento de Asignación de Responsabilidad de Pago (27.2), que llegan con el
    grupo y tienen que sumar 100."""
    salida = {}
    for g, d in grupos.items():
        cm = compensacion_mensual(sum(float(x) for x in d['cma_generacion']), tasa_anual, meses)
        pcts = d.get('porcentajes') or {}
        if not pcts:
            salida[g] = {'cm': cm, 'asignacion': None, 'causa': 'sin los porcentajes del Procedimiento de Asignación '
                                                                '(27.2): no se reparte'}
            continue
        if abs(sum(float(v) for v in pcts.values()) - 100) > 1e-6:
            raise PitError(f'grupo {g}: los porcentajes de asignación suman {sum(pcts.values())}, no 100 (27.2)')
        salida[g] = {'cm': cm, 'asignacion': {k: cm * float(v) / 100 for k, v in pcts.items()}, 'causa': ''}
    return salida


# --------------------------------------------------------------------------- art. 28: actualización (107:RF-106)
def coeficientes(componentes: Mapping[str, float], formula: Mapping[str, str]) -> dict[str, float]:
    """Los coeficientes a, b, c y d (28.4): cada componente (extranjera, nacional, cobre, aluminio) entre el total."""
    letra = {'a': 'ME', 'b': 'MN', 'c': 'Cu', 'd': 'Al'}
    total = sum(float(componentes.get(c) or 0.0) for c in COMPONENTES)
    if total <= 0:
        raise PitError('sin costos desagregados no hay coeficientes de la fórmula de actualización (28.2, 28.4)')
    return {k: float(componentes.get(letra[k]) or 0.0) / total for k in formula}


def factor_actualizacion(coef: Mapping[str, float], indices: Mapping[str, tuple[float, float] | None],
                         formula: Mapping[str, str]) -> tuple[float | None, list[str]]:
    """FA = a·TC/TCo + b·IPM/IPMo + c·Pc/Pco + d·Pal/Palo (28.3). Un índice que falta, con coeficiente no nulo, deja
    el FA sin calcular y se nombra."""
    faltan, fa = [], 0.0
    for letra, indice in formula.items():
        if not coef.get(letra):
            continue
        par = indices.get(indice)
        if not par or not par[1]:
            faltan.append(indice)
            continue
        fa += coef[letra] * float(par[0]) / float(par[1])
    return (None, faltan) if faltan else (fa, [])

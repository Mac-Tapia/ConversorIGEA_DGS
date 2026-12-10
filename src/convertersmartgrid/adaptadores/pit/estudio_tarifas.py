"""El Estudio de Tarifas y Compensaciones de los SST y SCT (num. 5.10 y 5.11 de la Norma Tarifas; 107:RF-107, RF-108).

Por qué (usuario, 2026-12-08): «el PIT debe cumplir la Norma Tarifas al 100 %». El conversor preparaba el estudio del
Plan de Inversiones (5.7) pero no el de Tarifas y Compensaciones que la misma norma pide al titular: la asignación de
pago, los costos de inversión y de operación y mantenimiento de cada elemento, los Factores de Pérdidas Medias, el
Ingreso Tarifario, el CMA, los peajes, las compensaciones y las fórmulas de actualización. Este módulo los encadena en
el orden del Gráfico 2 (5.11.1 a 5.11.5) con los cálculos de ``dominio.pit.tarifas`` y deja el contenido de cada
formato del Título IV (F-301 a F-306, F-401 y F-501 a F-523) como tabla, con la regla que lo exige.

Lo que no trae la entrada (precios en barra, tipo de cambio SBS, índices, FAXC, porcentajes del Procedimiento de
Asignación, flujos) no se supone: el paso que lo necesita queda con su hueco nombrado y los demás siguen.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from ...dominio.pit import PitError
from ...dominio.pit import norma as norma_pit
from ...dominio.pit import tarifas as T
from ...dominio.registro_normativo import RegistroNormativo
from .alternativas import kv_del_elemento as _kv_del_elemento, pct_del_elemento as _pct_del_elemento

__all__ = ['ESTUDIO', 'FORMATOS_TARIFAS', 'estudiar_tarifas', 'nivel_del_elemento', 'perdidas_por_parte',
           'parte_del_elemento']

ESTUDIO = 'pit.estudio_tarifas'
#: Los formatos del Título IV que este estudio llena, con el artículo que los pide.
FORMATOS_TARIFAS = {
    'F-301': '16.3', 'F-302': '16.3', 'F-303': '16.1.3', 'F-304': '16.1.3', 'F-305': '13.1, 16.1 y 18.2',
    'F-306': '16.4', 'F-401': '18.3', 'F-501': '23.2', 'F-502': '23.2', 'F-503': '23.1', 'F-504': '20.1 y 21.1',
    'F-505': '21.2', 'F-506': '19.5 y 20.1', 'F-507': '20.1', 'F-508': '19.5', 'F-509': '21.2', 'F-510': '19.4',
    'F-511': '22.1', 'F-512': '22.1', 'F-513': '22.1', 'F-514': '24.2 y 25.1', 'F-515': '25.1 y 26.1',
    'F-516': '27.3', 'F-517': '27.2', 'F-518': '28.2', 'F-519': '28.2', 'F-520': '28.2', 'F-521': '28.2',
    'F-522': '28.4', 'F-523': '28.4'}
_TRAFOS = ('trafo2', 'trafo3')


class _SinBarras:
    """La red mínima que pide ``alternativas._pct_del_elemento``: el elemento trae su tensión y no hace falta su barra."""

    @staticmethod
    def de_tipo(_tipo: str) -> list:
        return []


def nivel_del_elemento(e: Mapping[str, Any], niveles: Mapping[str, Any], red: Any = None) -> str | None:
    """El nivel de tensión del elemento (29.2): el del devanado de mayor tensión en un transformador; en los demás, el
    de su tensión o el de su barra."""
    if e.get('tipo') in _TRAFOS:
        kvs = [float(e[k]) for k in ('vn_hv_kv', 'vn_mv_kv', 'vn_lv_kv') if e.get(k) not in (None, '')]
        return T.nivel_de_tension(max(kvs), niveles) if kvs else None
    return T.nivel_de_tension(_kv_del_elemento(e, red if red is not None else _SinBarras())[0], niveles)


def parte_del_elemento(e: Mapping[str, Any], niveles: Mapping[str, Any],
                       agrupacion: Mapping[str, Any], red: Any = None) -> tuple[str | None, str]:
    """La parte del sistema equivalente del elemento (19.5, 19.6), con los niveles de la definición del 29.2
    (``pit.diagnostico.niveles_tension_rangos_kv``): el transformador por los niveles de sus devanados; la línea por su tensión, o la
    de su barra si la línea no la trae (la red del motor abierto no la copia en cada tramo); la celda de MT con la
    transformación AT/MT (nota (3) del F-205)."""
    if e.get('tipo') in _TRAFOS:
        kvs = [float(e[k]) for k in ('vn_hv_kv', 'vn_mv_kv', 'vn_lv_kv') if e.get(k) not in (None, '')]
        nivs = [T.nivel_de_tension(k, niveles) for k in kvs]
        if None in nivs or not nivs:
            return None, f'devanados {kvs} kV sin nivel de tensión del 29.2'
        parte = T.parte_de_transformador(nivs, agrupacion)
        return (parte, '') if parte else (None, f'relación {nivs} sin parte del 19.6')
    kv = _kv_del_elemento(e, red if red is not None else _SinBarras())[0]
    nivel = T.nivel_de_tension(kv, niveles)
    if nivel == 'MT' and e.get('tipo') == 'celda':
        return 'AT/MT', ''
    if nivel in ('MAT', 'AT'):
        return nivel, ''
    return None, f'{kv} kV es {nivel or "una tensión sin nivel"}: no es MAT ni AT (29.2)'


def perdidas_por_parte(perdidas_elemento: Mapping[str, float], partes: Mapping[str, str | None]) -> dict[str, float]:
    """Las pérdidas totales de cada parte del sistema equivalente (20.1) desde las de cada elemento del flujo; un
    elemento sin parte no se suma a ninguna."""
    total = {p: 0.0 for p in T.PARTES}
    for eid, p in perdidas_elemento.items():
        parte = partes.get(eid)
        if parte in total:
            total[parte] += float(p)
    return total


def _reglas(registro: RegistroNormativo, fecha: str | None) -> dict[str, Any]:
    claves = {'tipos': T.TIPOS, 'ser': T.SER, 'set_kv': T.SET_KV, 'exclusion_area': T.EXCLUSION_AREA,
              'asignacion': T.ASIGNACION, 'doble_terna': T.DOBLE_TERNA, 'coym': T.COYM, 'agrupacion': T.AGRUPACION,
              'exclusion_fpmd': T.EXCLUSION_FPMD, 'horizonte': T.HORIZONTE_PEAJE, 'meses': T.MESES_CM,
              'formula': T.FORMULA, 'tasa': 'pit.tasa_actualizacion', 'vida': 'pit.vida_util_anios',
              'fperd': norma_pit.FACTOR_PERDIDAS, 'niveles': T.NIVELES_TENSION}
    return {k: T.regla(registro, c, fecha) for k, c in claves.items()}


def _costos(elementos: list[dict[str, Any]], entrada: Mapping[str, Any], r: Mapping[str, Any],
            huecos: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """El costo de inversión de cada elemento (art. 15 y 16): módulo eficiente, a nuevo, incremental, doble terna,
    FAXC y desagregación; luego el prorrateo de comunes, centro de control y telecomunicaciones."""
    costos: dict[str, dict[str, Any]] = {}
    candidatos = entrada.get('candidatos_modulo') or {}
    for e in elementos:
        eid = str(e['id'])
        if e.get('accion') == 'baja':
            continue
        if e.get('accion') == 'existente' and not e.get('acta_alta_validada'):
            huecos.append({'paso': '5.11.2', 'elemento': eid,
                           'causa': 'existente sin Acta de Alta validada en la Liquidación Anual: no se costea'})
            continue
        modulo = e.get('modulo')
        if eid in candidatos:
            modulo, causa = T.elegir_modulo(e, candidatos[eid])
            if modulo is None:
                huecos.append({'paso': '15.4', 'elemento': eid, 'causa': causa})
                continue
        if not modulo:
            huecos.append({'paso': '5.10.3', 'elemento': eid, 'causa': 'sin Módulo Estándar ni costo'})
            continue
        factor, nota_terna = T.factor_doble_terna(str(modulo.get('codigo') or ''), bool(e.get('preparada_doble_terna')),
                                             int(e.get('circuitos') or 1), r['doble_terna'])
        if factor is None:
            huecos.append({'paso': '16.5', 'elemento': eid, 'causa': nota_terna})
            continue
        cantidad = float(e.get('cantidad') or 1)
        base = T.valor_nuevo(float(modulo['costo']), cantidad, factor)
        costo, nota = base['costo'], ''
        if e.get('accion') == 'reemplazo':
            anterior = float((e.get('modulo_anterior') or {}).get('costo') or 0) * cantidad * factor
            costo, nota = T.inversion_incremental(costo, anterior, str(e.get('tipo')))
            if costo is None:
                huecos.append({'paso': '15.6', 'elemento': eid, 'causa': nota})
                continue
        maximo = costo
        costo, nota_faxc = T.con_faxc(costo, e, 'costo de inversión')
        if costo is None:
            huecos.append({'paso': '15.7', 'elemento': eid, 'causa': nota_faxc})
            continue
        escala = costo / (float(modulo['costo']) * cantidad * factor) if modulo['costo'] else 0.0
        comp, causa = T.desagregar(modulo.get('componentes'), cantidad * factor * escala)
        if comp is None:
            huecos.append({'paso': '16.2', 'elemento': eid, 'causa': causa})
        costos[eid] = {'elemento': eid, 'modulo': modulo.get('codigo'), 'costo_unitario': modulo.get('componentes'),
                       'costo': costo, 'factor': factor, 'componentes': comp, 'depreciacion': base['depreciacion'],
                       'componentes_basico': dict(comp) if comp else None, 'cantidad': cantidad,
                       'faxc': costo / maximo if maximo else 1.0,
                       'notas': [n for n in (nota_terna, nota, nota_faxc) if n]}
    nuevos = [{**e, 'costo': costos[str(e['id'])]['costo']} for e in elementos if str(e['id']) in costos
              and e.get('accion') in ('alta', 'reemplazo', None)]
    pr = T.prorratear(nuevos, entrada.get('comunes') or {}, entrada.get('incrementales') or {})
    for eid, f in pr['elementos'].items():
        costos[eid].update(alicuotas={k: f[k] for k in ('comunes', 'centro_control', 'telecom')},
                           costo_total=f['costo_total'])
        if costos[eid]['componentes'] and f['costo_basico']:
            k = f['costo_total'] / f['costo_basico']
            costos[eid]['componentes'] = {c: v * k for c, v in costos[eid]['componentes'].items()}
    for eid, c in costos.items():
        c.setdefault('alicuotas', {'comunes': 0.0, 'centro_control': 0.0, 'telecom': 0.0})
        c.setdefault('costo_total', c['costo'])
    huecos += [{'paso': '16.1', 'elemento': s['grupo'], 'causa': f'{s["concepto"]} {s["monto"]:g}: {s["causa"]}'}
               for s in pr['sin_repartir']]
    return costos


def _coym(elementos, costos, entrada, r, registro, fecha, huecos):
    """El COyM de cada elemento (17), con el porcentaje del registro vigente por su ubicación y nivel."""
    pct_regla = norma_pit.valor(registro, 'pit.coym_pct', fecha)
    salida = {}
    for e in elementos:
        eid = str(e['id'])
        if eid not in costos:
            continue
        pct, causa = e.get('coym_pct'), ''
        if pct is None and pct_regla is not None:
            pct, _detalle, causa, _aviso = _pct_del_elemento(pct_regla, e, _SinBarras(), str(entrada.get('ubicacion')
                                                                                              or ''))
        # 17.5: el COyM máximo (el del CI antes del FAXC) por el FAXC; sin reasignación, el factor es 1.
        c0 = costos[eid]
        maximo = c0['costo_total'] - c0['costo'] + c0['costo'] / (c0.get('faxc') or 1.0)
        c = T.coym_del_elemento(maximo, pct, e.get('tipo_sistema'), r['coym'])
        if c['coym'] is not None:
            v, nota = T.con_faxc(c['coym'], e, 'COyM')
            if v is None:
                c = {'coym': None, 'procedencia': None, 'causa': nota}
            else:
                c['coym'] = v
        if c['coym'] is None:
            huecos.append({'paso': '17', 'elemento': eid, 'causa': c['causa'] or causa})
        salida[eid] = {**c, 'pct': pct}
    return salida


def _fpmd(entrada, r, partes, asignacion, elementos, huecos):
    """Los FPMdP y FPMdE de cada sistema, año y parte (20, 21), y el valor único del Área (19.4, 19.7)."""
    incluidos = {str(e['id']) for e in elementos
                 if T.incluido_en_fpmd(e, r['exclusion_fpmd'], asignacion.get(str(e['id'])))[0]}
    por_sistema: dict[str, Any] = {}
    for sistema, d in (entrada.get('sistemas') or {}).items():
        anios = {}
        for anio, x in sorted((d.get('anios') or {}).items()):
            anio = int(anio)
            fila: dict[str, Any] = {}
            for caso in ('coincidente', 'maxima'):
                por_el = x.get(f'perdidas_elemento_{caso}')
                if por_el is not None:  # 20.1 desde el flujo; 19.2 y 19.8: solo los elementos que entran
                    perdidas = perdidas_por_parte({k: v for k, v in por_el.items() if k in incluidos}, partes)
                else:
                    perdidas = {p: float((x.get(f'perdidas_{caso}') or {}).get(p) or 0.0) for p in T.PARTES}
                fila[f'perdidas_{caso}'] = perdidas
                fila[f'retiros_{caso}'] = T.retiros(x.get(f'demandas_{caso}') or {}, perdidas, x.get('inyecciones'))
            fila['fpmdp'] = {p: T.fpmdp(fila['perdidas_coincidente'][p], fila['retiros_coincidente'][p])
                             for p in T.PARTES if fila['retiros_coincidente'][p] > 0}
            try:
                fc = norma_pit.factor_de_carga(float(x['energia_mwh']) - float(x.get('energia_inyectada_mwh') or 0),
                                               float(x['pmax_mw']) - float(x.get('pmax_inyectada_mw') or 0), anio)
            except (KeyError, ValueError) as exc:
                huecos.append({'paso': '21.3', 'elemento': f'{sistema} {anio}', 'causa': str(exc)})
                fc = None
            fila['factor_carga'] = fc
            fila['fpmde'] = {} if fc is None else {
                p: T.fpmde(fila['perdidas_maxima'][p] / fila['retiros_maxima'][p], fc, r['fperd'])
                for p in T.PARTES if fila['retiros_maxima'][p] > 0}
            horas = norma_pit.horas_del_anio(anio)
            fperd = None if fc is None else norma_pit.factor_de_perdidas(fc, r['fperd'])
            fila['perdidas_energia_mwh'] = {} if fperd is None else {
                p: fila['perdidas_maxima'][p] * fperd * horas for p in T.PARTES}
            fila['energia_retirada_mwh'] = {} if fc is None else {
                p: fila['retiros_maxima'][p] * fc * horas for p in T.PARTES}
            anios[anio] = fila
        unico = {}
        for clave, peso in (('fpmdp', 'retiros_coincidente'), ('fpmde', 'energia_retirada_mwh')):
            unico[clave] = {}
            for p in T.PARTES:
                vals = {a: f[clave][p] for a, f in anios.items() if p in f[clave]}
                pesos = {a: anios[a][peso].get(p, 0.0) for a in vals}
                if vals and sum(pesos.values()) > 0:
                    unico[clave][p] = T.ponderar(vals, pesos)
        por_sistema[sistema] = {'anios': anios, 'unico': unico,
                                'demanda': sum(float(f['retiros_coincidente']['MAT']) for f in anios.values())}
    area = {}
    for clave in ('fpmdp', 'fpmde'):
        area[clave] = {}
        for p in T.PARTES:
            vals = {s: d['unico'][clave][p] for s, d in por_sistema.items() if p in d['unico'][clave]}
            if vals:
                area[clave][p] = T.ponderar(vals, {s: max(por_sistema[s]['demanda'], 1e-12) for s in vals})
    return {'sistemas': por_sistema, 'area': area}


def _energia(entrada, r, huecos):
    """Los Feei del Año Representativo (23.2), la energía mensual del periodo por parte (23.1) y su VP (23.3)."""
    rep = entrada.get('energia_representativa')
    anual = entrada.get('energia_anual') or {}
    if not rep or not anual:
        huecos.append({'paso': '23', 'elemento': entrada.get('area'),
                       'causa': 'sin la energía mensual del Año Representativo o la anual proyectada'})
        return None
    fee, avisos = T.factores_estacionales(rep)
    por_parte_anual = {int(a): T.energia_por_parte(d) for a, d in anual.items()}
    mensual = {p: [v for _a, _m, v in T.mensualizar({a: x[p] for a, x in por_parte_anual.items()}, fee)]
               for p in T.PARTES}
    return {'fee': fee, 'avisos': avisos, 'anual': por_parte_anual, 'mensual_mwh': mensual,
            'vp_mwh': {p: T.vp_mensual(v, r['tasa']) for p, v in mensual.items()}}


def estudiar_tarifas(entrada: Mapping[str, Any], registro: RegistroNormativo, fecha: str | None = None
                     ) -> dict[str, Any]:
    """El estudio de Tarifas y Compensaciones de un Área de Demanda, en el orden del Gráfico 2 (5.11), con lo que pide
    el 5.10: resumen ejecutivo, asignación de pago, costos de inversión, COyM, FPMd e IT, CMA, peajes, compensaciones
    y fórmulas de actualización, y el contenido de cada formato del Título IV.

    ``entrada``: ``area``, ``elementos`` (con su ``tipo_sistema``, titular, año, acción, módulo con sus componentes
    MN/ME/Al/Cu…), y lo que haya de ``sistemas`` (flujos por año), ``energia_representativa``, ``energia_anual``,
    ``barras_referencia``, ``it_meses``, ``tipo_cambio``, ``indices``, ``cma_sstd``, ``fa_sstd``, ``existentes`` y
    ``grupos_generacion``. Lo que falta deja su paso con el hueco nombrado."""
    r = _reglas(registro, fecha)
    huecos: list[dict[str, Any]] = []
    avisos: list[str] = []
    elementos = T.clasificar(entrada.get('elementos') or (), r['tipos'])
    partes: dict[str, str | None] = {}
    for e in elementos:
        p, causa = parte_del_elemento(e, r['niveles'], r['agrupacion'])
        e['parte'] = partes[str(e['id'])] = p
        e['nivel'] = nivel_del_elemento(e, r['niveles'])
        if p is None and e.get('tipo') != 'set':
            huecos.append({'paso': '19.5', 'elemento': e['id'], 'causa': causa})
    ser = T.conformar_ser(elementos, r['ser'], r['set_kv'], r['exclusion_area'])
    huecos += [{'paso': '13.1', **h} for h in ser['huecos']]
    en_ser = {x['elemento'] for x in ser['area']}
    del_estudio = [e for e in elementos if str(e['id']) in en_ser]
    # 5.11.1 — asignación de responsabilidad de pago (art. 14)
    asignacion = T.asignar_pago(del_estudio, r['asignacion'])
    huecos += [{'paso': '14', 'elemento': k, 'causa': v['causa']} for k, v in asignacion.items() if v.get('causa')]
    # 5.11.2 — costos de inversión (arts. 15 y 16)
    costos = _costos(del_estudio, entrada, r, huecos)
    subterraneas = [{**s, **T.comparar_subterranea(s['ci_a_la_vez'], s['ci_primero'], s['ci_segundo'],
                                                   int(s['anios_desfase']), r['tasa'])}
                    for s in entrada.get('subterraneas') or ()]
    # 5.11.3 — COyM (arts. 17 y 18)
    coym = _coym(del_estudio, costos, entrada, r, registro, fecha, huecos)
    # 5.11.4 — FPMd e IT (arts. 19 a 22)
    try:
        referencia = T.barra_de_referencia(entrada.get('barras_referencia') or ())
    except PitError as exc:
        referencia = None
        huecos.append({'paso': '19.1', 'elemento': entrada.get('area'), 'causa': str(exc)})
    fpmd = _fpmd(entrada, r, partes, asignacion, del_estudio, huecos)
    it = {}
    for eid, meses in (entrada.get('it_meses') or {}).items():
        e = next((x for x in del_estudio if str(x['id']) == str(eid)), None)
        if e is not None:
            it[str(eid)] = T.ingreso_tarifario(e, meses, r['tasa'], asignacion.get(str(eid)))
    energia = _energia(entrada, r, huecos)
    # 5.11.5 — CMA, peajes, compensaciones y fórmulas de actualización (arts. 24 a 28)
    cma: dict[str, dict[str, Any]] = {}
    for e in del_estudio:
        eid = str(e['id'])
        if eid not in costos:
            continue
        c = T.cma(costos[eid]['costo_total'], (coym.get(eid) or {}).get('coym'), r['tasa'], r['vida'],
                  e.get('tipo_sistema'))
        if c['cma'] is not None and e.get('reasignada_ds_018_2021'):
            # 24.11: el CMA máximo por el FAXC es @(CI máximo · FAXC) + COyM máximo · FAXC: el que ya sale de 15.7 y
            # 17.5, sin aplicar el FAXC otra vez.
            c['nota'] = f'24.11: CMA = CMA máximo × FAXC {costos[eid]["faxc"]:g}'
        if c['cma'] is None:
            huecos.append({'paso': '24.2', 'elemento': eid, 'causa': c['causa']})
        c['preliminar'] = e.get('accion') in ('alta', 'reemplazo')  # 24.9: definitivo con su Acta
        c['soles'], causa = (None, '') if c['cma'] is None else T.a_soles(c['cma'], entrada.get('tipo_cambio'))
        if causa:
            c['causa_soles'] = causa
        comp = costos[eid]['componentes']
        c['coeficientes'] = T.coeficientes(comp, r['formula']) if comp else None
        cma[eid] = c
    if entrada.get('tipo_cambio') in (None, ''):
        huecos.append({'paso': '24.6', 'elemento': entrada.get('area'),
                       'causa': 'sin el tipo de cambio venta SBS del último día hábil de marzo: el CMA queda en US$'})
    titulares = {}
    for t in sorted({str(e.get('titular')) for e in del_estudio}):
        altas = [{'cma': cma[str(e['id'])]['cma']} for e in del_estudio if e.get('titular') == t
                 and str(e['id']) in cma and cma[str(e['id'])]['cma'] is not None]
        bajas = [e for e in entrada.get('bajas') or () if e.get('titular') == t]
        titulares[t] = T.cma_del_titular(altas, bajas, entrada.get('fa_sstd'))
    area_cma = T.cma_del_area(float(entrada.get('cma_sstd') or 0.0), entrada.get('existentes') or ())
    peajes = _peajes(del_estudio, cma, it, energia, asignacion, entrada, r, huecos)
    grupos = {g: {**d, 'cma_generacion': [cma[i]['cma'] * (asignacion[i]['generacion_pct'] or 0) / 100
                                         for i in d['instalaciones'] if i in cma and cma[i]['cma'] is not None]}
              for g, d in (entrada.get('grupos_generacion') or {}).items()}
    compensaciones = T.asignar_compensacion(grupos, r['tasa'], int(r['meses']))
    formulas = _formulas(del_estudio, costos, cma, entrada, r, huecos)
    resultado = {
        'estudio': ESTUDIO, 'area': entrada.get('area'), 'fecha': fecha,
        'secuencia': ['5.11.1 asignación de responsabilidad de pago', '5.11.2 costos de inversión',
                      '5.11.3 costos de operación y mantenimiento', '5.11.4 factores de pérdidas e ingreso tarifario',
                      '5.11.5 CMA, peajes, compensaciones y fórmulas de actualización'],
        'clasificacion': [{k: e.get(k) for k in ('id', 'tipo_sistema', 'tipo_origen', 'grupo', 'pago_tipo', 'parte')}
                          for e in elementos],
        'ser': ser, 'asignacion': asignacion, 'costos': costos, 'subterraneas': subterraneas, 'coym': coym,
        'barra_referencia': referencia, 'fpmd': fpmd, 'it': it, 'energia': energia, 'cma': cma,
        'cma_titulares': titulares, 'cma_area': area_cma, 'peajes': peajes, 'compensaciones': compensaciones,
        'formulas': formulas, 'huecos': huecos, 'avisos': avisos,
        # Lo que necesitan los mapeadores de los formatos (formatos_tarifas): los elementos del SER con su nivel y su
        # parte, los años del periodo de los peajes y las reglas con que se calculó.
        'elementos': del_estudio,
        'anios_peaje': (list(range(int(entrada['anio_inicio_peajes']), int(entrada['anio_inicio_peajes'])
                                   + int(r['horizonte']))) if entrada.get('anio_inicio_peajes') is not None else None),
        'reglas': {k: r[k] for k in ('tasa', 'vida', 'horizonte', 'formula')}}
    resultado['formatos'] = _formatos(resultado, del_estudio, entrada, r)
    resultado['resumen_ejecutivo'] = _resumen(resultado)
    return resultado


def _peajes(elementos, cma, it, energia, asignacion, entrada, r, huecos):
    """El PU de cada parte por titular y del Área (25.1, 25.2) y el acumulado (26.1)."""
    n = int(r['horizonte'])
    inicio = entrada.get('anio_inicio_peajes')
    if energia is None or inicio is None:
        huecos.append({'paso': '25', 'elemento': entrada.get('area'),
                       'causa': 'sin energía del periodo o sin el año de inicio de los peajes: no hay PU'})
        return None
    tc = entrada.get('tipo_cambio')
    if tc in (None, ''):
        huecos.append({'paso': '25.1', 'elemento': entrada.get('area'),
                       'causa': 'el PU va en moneda nacional: sin tipo de cambio no se calcula'})
        return None
    anios = list(range(int(inicio), int(inicio) + n))
    if any(a not in energia['anual'] for a in anios):
        huecos.append({'paso': '25.1', 'elemento': entrada.get('area'),
                       'causa': f'la energía proyectada no cubre los años {anios} del peaje'})
        return None
    mensual = {p: [v / 1000 for (_a, _m, v) in T.mensualizar({a: energia['anual'][a][p] for a in anios},
                                                             energia['fee'])] for p in T.PARTES}  # MWh → GWh
    por_id = {str(e['id']): e for e in elementos}
    _pct = lambda e: asignacion.get(str(e['id']), {}).get('demanda_pct') or 0.0  # noqa: E731
    salida: dict[str, Any] = {}
    titulares = sorted({str(e.get('titular')) for e in elementos}) + ['AREA']
    for t in titulares:
        pu = {}
        for p in T.PARTES:
            flujo = []
            for a in anios:
                # 25.1: la parte del CMA asignada a los Usuarios, de los elementos en servicio ese año.
                c = sum(cma[str(e['id'])]['cma'] * float(_pct(e)) / 100 for e in elementos
                        if str(e['id']) in cma and cma[str(e['id'])]['cma'] is not None and e.get('parte') == p
                        and int(e.get('anio') or 0) <= a and (t == 'AREA' or str(e.get('titular')) == t))
                its = sum(x.get('anualizado_potencia', 0.0) + x.get('anualizado_energia', 0.0)
                          for i, x in it.items() if x.get('aplica') and por_id[i].get('parte') == p
                          and (t == 'AREA' or por_id[i].get('titular') == t))
                flujo.append((c - its) * float(tc) / 1000)  # US$ → miles de S/.
            pu[p] = T.peaje_unitario(flujo, mensual[p], r['tasa'], n)
        salida[t] = {'pu': pu, 'acumulado': T.peaje_acumulado({p: v['pu'] for p, v in pu.items()})}
    return salida


def _formulas(elementos, costos, cma, entrada, r, huecos):
    """Una fórmula de actualización por Área para los SSTD, una por elemento SCT y una por generador para los SSTG
    (28.1), con los coeficientes de su CMA desagregado (28.2, 28.4) y su FA con los índices que lleguen (28.3)."""
    indices = entrada.get('indices') or {}
    salida = {'SSTD_area': None, 'SCT': {}, 'SSTG': {}}
    if entrada.get('coeficientes_sstd'):
        salida['SSTD_area'] = {'coeficientes': entrada['coeficientes_sstd']}
    sstg: dict[str, dict[str, float]] = {}
    for e in elementos:
        eid = str(e['id'])
        comp = (costos.get(eid) or {}).get('componentes')
        if e.get('reasignada_ds_018_2021'):
            f = entrada.get('formulas_reasignadas', {}).get(eid)
            if f is None:
                huecos.append({'paso': '28.6', 'elemento': eid, 'causa': 'SCT reasignado: su fórmula es la del DS '
                                                                         '018-2021-EM y no llegó'})
            salida['SCT'][eid] = f
            continue
        if not comp:
            continue
        if e.get('grupo') == 'SCT':
            coef = T.coeficientes(comp, r['formula'])
            fa, faltan = T.factor_actualizacion(coef, indices, r['formula'])
            salida['SCT'][eid] = {'coeficientes': coef, 'fa': fa, 'faltan_indices': faltan}
        elif e.get('tipo_sistema') == 'SSTG':
            g = sstg.setdefault(str(e.get('generador') or e.get('titular')), {c: 0.0 for c in T.COMPONENTES})
            for c in T.COMPONENTES:
                g[c] += comp[c]
    for g, comp in sstg.items():
        coef = T.coeficientes(comp, r['formula'])
        fa, faltan = T.factor_actualizacion(coef, indices, r['formula'])
        salida['SSTG'][g] = {'coeficientes': coef, 'fa': fa, 'faltan_indices': faltan}
    return salida


def _formatos(res: Mapping[str, Any], elementos: list[dict[str, Any]], entrada: Mapping[str, Any],
              r: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    """El contenido de cada formato del Título IV como tabla (filas con las columnas de su plantilla), con el
    artículo que lo pide."""
    por_id = {str(e['id']): e for e in elementos}
    f: dict[str, list[dict[str, Any]]] = {c: [] for c in FORMATOS_TARIFAS}
    for eid, c in res['costos'].items():
        e = por_id[eid]
        a = res['asignacion'].get(eid) or {}
        co = res['coym'].get(eid) or {}
        comp = c.get('componentes') or {}
        base = {'anio': e.get('anio'), 'titular': e.get('titular'), 'codigo': eid, 'modulo': c.get('modulo')}
        if e.get('tipo') == 'linea':
            f['F-301'].append({**base, 'se_inicio': e.get('desde'), 'se_llegada': e.get('hasta'),
                               'tension_kv': e.get('kv'), 'ternas': e.get('circuitos'), 'longitud_km': e.get('cantidad'),
                               'costo_unitario': c.get('costo_unitario'), 'valorizacion': comp,
                               'factor': c['factor'], 'total_usd': c['costo_total']})
        else:
            f['F-302'].append({**base, 'set': e.get('set'), 'descripcion': e.get('tipo'), 'tension_kv': e.get('kv'),
                               'basico': c['costo'], 'comunes': c['alicuotas']['comunes'], 'total': c['costo_total']})
        for fmt, k in (('F-303', 'centro_control'), ('F-304', 'telecom')):
            if c['alicuotas'][k]:
                f[fmt].append({'subestacion': e.get('set'), 'elemento': eid, 'costo_elemento': c['costo_total'],
                               'alicuota': c['alicuotas'][k]})
        f['F-305'].append({**base, 'nombre': e.get('nombre') or eid, 'tipo_elemento': e.get('tipo'),
                           'kv': e.get('kv') or e.get('vn_hv_kv'), 'parte': e.get('parte'),
                           'region': e.get('ubicacion') or entrada.get('ubicacion'), 'costo': comp,
                           'alicuota_centro_control': c['alicuotas']['centro_control'],
                           'alicuota_telecom': c['alicuotas']['telecom'], 'costo_total': c['costo_total'],
                           'coym': co.get('coym'), 'coym_procedencia': co.get('procedencia'),
                           'cma': (res['cma'].get(eid) or {}).get('cma'), 'area': entrada.get('area'),
                           'pct_demanda': a.get('demanda_pct'), 'pct_generacion': a.get('generacion_pct')})
    filas_inv = [{'titular': por_id[i].get('titular'), 'parte': por_id[i].get('parte'), 'anio': por_id[i].get('anio'),
                  'inversion': c['costo_total'], 'coym': (res['coym'].get(i) or {}).get('coym')}
                 for i, c in res['costos'].items()]
    for fmt, campo in (('F-306', 'inversion'), ('F-401', 'coym')):
        sumas = T.sumar(filas_inv, ('titular', 'parte', 'anio'), campo)
        f[fmt] = [{'titular': t, 'parte': p, 'anio': a, campo: v} for (t, p, a), v in sorted(sumas.items(),
                                                                                              key=str)]
    en = res['energia']
    if en:
        rep = entrada.get('energia_representativa') or []
        f['F-501'] = [{'mes': m + 1, 'energia_mwh': rep[m]} for m in range(12)]
        f['F-502'] = [{'mes': m + 1, 'feei': round(v, 2)} for m, v in enumerate(en['fee'])]
        f['F-503'] = [{'parte': p, 'mes': j + 1, 'energia_mwh': v} for p, vs in en['mensual_mwh'].items()
                      for j, v in enumerate(vs)]
    for s, d in res['fpmd']['sistemas'].items():
        for a, x in d['anios'].items():
            for p in T.PARTES:
                f['F-504'].append({'sistema': s, 'anio': a, 'parte': p, 'max_mw': x['perdidas_maxima'][p],
                                   'coincidente_mw': x['perdidas_coincidente'][p]})
                f['F-506'].append({'sistema': s, 'anio': a, 'parte': p, 'retirada_mw': x['retiros_coincidente'][p]})
                if x['retiros_coincidente'][p]:
                    f['F-507'].append({'sistema': s, 'anio': a, 'parte': p,
                                       'pct': 100 * x['perdidas_coincidente'][p] / x['retiros_coincidente'][p]})
                if x['perdidas_energia_mwh']:
                    f['F-505'].append({'sistema': s, 'anio': a, 'parte': p, 'mwh': x['perdidas_energia_mwh'][p]})
                    f['F-508'].append({'sistema': s, 'anio': a, 'parte': p, 'mwh': x['energia_retirada_mwh'][p]})
                    if x['energia_retirada_mwh'][p]:
                        f['F-509'].append({'sistema': s, 'anio': a, 'parte': p, 'pct': 100 * x['perdidas_energia_mwh'][p]
                                           / x['energia_retirada_mwh'][p]})
        for p in T.PARTES:
            f['F-510'].append({'sistema': s, 'parte': p, 'fpmdp': _r4(d['unico']['fpmdp'].get(p)),
                               'fpmde': _r4(d['unico']['fpmde'].get(p))})
    for p in T.PARTES:
        f['F-510'].append({'sistema': 'AREA', 'parte': p, 'fpmdp': _r4(res['fpmd']['area']['fpmdp'].get(p)),
                           'fpmde': _r4(res['fpmd']['area']['fpmde'].get(p))})
    for eid, x in res['it'].items():
        if not x.get('aplica'):
            continue
        e = por_id[eid]
        f['F-511'].append({'elemento': eid, 'titular': e.get('titular'), 'parte': e.get('parte'),
                           'meses': x['it_potencia'], 'total_anualizado': x['anualizado_potencia']})
        f['F-512'].append({'elemento': eid, 'titular': e.get('titular'), 'parte': e.get('parte'),
                           'meses': x['it_energia'], 'total_anualizado': x['anualizado_energia']})
        f['F-513'].append({'titular': e.get('titular'), 'parte': e.get('parte'),
                           'it_potencia': x['anualizado_potencia'], 'it_energia': x['anualizado_energia']})
    for eid, c in res['cma'].items():
        e = por_id[eid]
        f['F-514'].append({'titular': e.get('titular'), 'parte': e.get('parte'), 'anio': e.get('anio'),
                           'cma': c.get('cma'), 'it': sum((res['it'].get(eid) or {}).get(k, 0.0)
                                                         for k in ('anualizado_potencia', 'anualizado_energia'))})
        comp = (res['costos'].get(eid) or {}).get('componentes')
        if comp:
            cuadro = 'SSTD' if e.get('tipo_sistema') == 'SSTD' else 'demas'
            for fmt, k in (('F-518', 'MN'), ('F-519', 'ME'), ('F-520', 'Al'), ('F-521', 'Cu')):
                f[fmt].append({'elemento': eid, 'sistema': cuadro, 'costo': comp[k]})
    if res['peajes']:
        for t, d in res['peajes'].items():
            for p, v in d['pu'].items():
                f['F-515'].append({'titular': t, 'parte': p, 'vp_cma_it': v['vp_cma_it'],
                                   'vp_energia': v['vp_energia'], 'pu': v['pu'],
                                   'pu_acumulado': d['acumulado'].get({'MAT': 'MAT', 'MAT/AT': 'AT', 'AT': 'AT',
                                                                       'AT/MT': 'MT'}[p])})
    for g, d in res['compensaciones'].items():
        f['F-516'].append({'grupo': g, 'cm': d['cm']})
        for gen, monto in (d.get('asignacion') or {}).items():
            f['F-517'].append({'grupo': g, 'responsable': gen, 'compensacion': monto})
    for eid, d in res['formulas']['SCT'].items():
        if d and d.get('coeficientes'):
            f['F-522'].append({'elemento': eid, **d['coeficientes']})
    for g, d in res['formulas']['SSTG'].items():
        f['F-523'].append({'generador': g, **d['coeficientes']})
    return {c: {'articulo': FORMATOS_TARIFAS[c], 'filas': filas,
                'causa': '' if filas else 'sin datos de origen para este formato en la entrada'}
            for c, filas in f.items()}


def _r4(v: float | None) -> float | None:
    """Cuatro decimales, como pide el F-510."""
    return None if v is None else round(v, 4)


def _resumen(res: Mapping[str, Any]) -> list[str]:
    """El resumen ejecutivo del estudio (5.10.1): lo calculado y lo que falta, sin cifras inventadas."""
    lineas = [f'Área de Demanda {res["area"]}: {len(res["ser"]["area"])} elementos en el SER '
              f'({", ".join(res["ser"]["tipos_en_el_area"]) or "ningún tipo"}); {len(res["ser"]["fuera"])} fuera.',
              f'Asignación de pago de {sum(1 for a in res["asignacion"].values() if a.get("demanda_pct") is not None)} '
              f'de {len(res["asignacion"])} elementos.',
              f'Costos de inversión de {len(res["costos"])} elementos y COyM de '
              f'{sum(1 for c in res["coym"].values() if c.get("coym") is not None)}.',
              f'CMA de {sum(1 for c in res["cma"].values() if c.get("cma") is not None)} elementos.']
    if res['peajes']:
        pu = res['peajes']['AREA']['acumulado']
        lineas.append('Peaje acumulado del Área (céntimos de moneda nacional por kWh): '
                      + ', '.join(f'{k} {v:.4f}' for k, v in pu.items()))
    if res['huecos']:
        lineas.append(f'{len(res["huecos"])} datos que faltan, cada uno con su paso y su causa.')
    return lineas

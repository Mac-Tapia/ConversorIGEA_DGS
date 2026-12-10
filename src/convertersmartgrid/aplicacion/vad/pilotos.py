"""Los pilotos y proyectos aprobados antes, el seguimiento de la calidad, el contenido del plan SMI y las tablas de los
proyectos adicionales (108:RF-134 a RF-138, T75).

Por qué existe. El 2026-12-08 entraron los cargos adicionales de la etapa III (108:RF-88 a RF-95), pero la matriz de
cobertura dejó sin código: la acreditación de los proyectos piloto de SMI y de innovación aprobados en el proceso
anterior con sus seis documentos (7.4) y sus resultados con el Cuadro N° 9 (5.14 y 4.1.1.15); el seguimiento del factor
de reajuste por calidad desde el tercer año y la devolución con la tasa del art. 79 si no se cumple (7.3); el mercado
objetivo por opción tarifaria, la memoria de los equipos, las tecnologías y la comunicación del plan SMI, sustentado
con los pilotos, y la caracterización de cada zona (Cuadros N° 2 y 3, 7.2 y Anexo 8); la tabla del Anexo 3.12 con el
ajuste anual del VAD por el plan de inversiones del FONAFE y las del Anexo 3.8 del SMI y de la calidad; y la evaluación
técnica y económica de las nuevas tecnologías en el COyM de la empresa modelo (Anexo 7.6).
"""
from __future__ import annotations

import calendar
import math
import re
from collections import defaultdict
from collections.abc import Mapping
from typing import Any

from ...dominio.registro_normativo import RegistroNormativo
from ...dominio.util import frc
from . import VadError
from .complementos import Parte, filas, huellas, numero, reglas, texto
from .formulas import evaluar

_MES = re.compile(r'^(\d{4})-(\d{2})$')


# ------------------------------------------------------------------------ acreditación de los pilotos (RF-134)
def acreditacion(registro: RegistroNormativo, datos: Mapping[str, Any], *, periodo: str,
                 fecha: str | None = None) -> Parte:
    """108:RF-134: cada proyecto aprobado antes acredita sus documentos (innovación: informe técnico, acta de puesta en
    servicio e ingresos recaudados; piloto SMI: memoria, inventario con costos, funcionalidades, acreditación de los
    medidores, su registro por suministro y opción tarifaria e ingresos mensuales, 7.4); presenta los ocho resultados
    del 5.14 con su facturación mensual consolidada por año; y, si es SMI, el Cuadro N° 9 por suministro con sus
    registros de 15 minutos de todo el año previo. El que no, queda «no acreditado» con lo que le falta."""
    unidades = ('vad.tdr.7', 'vad.tdr.7.4', 'vad.tdr.7.4.i01', 'vad.tdr.7.4.i02', 'vad.tdr.7.4.i03',
                'vad.tdr.7.4.i04', 'vad.tdr.7.4.i05', 'vad.tdr.7.4.i06', 'vad.tdr.5.14', 'vad.tdr.4.1.1.i15')
    leidas, falta = reglas(registro, ('vad.pilotos.acreditacion', 'vad.pilotos.resultados'), fecha)
    if falta:
        return Parte('acreditacion', unidades, False, falta)
    acr, res = leidas['vad.pilotos.acreditacion'].valor, leidas['vad.pilotos.resultados'].valor
    anio = int(str(periodo)[:4]) - 1
    registros_anio = (366 if calendar.isleap(anio) else 365) * 24 * 60 // int(res['registros_minutos'])
    proyectos = datos.get('proyectos')
    if not isinstance(proyectos, list) or not proyectos:
        raise VadError('«proyectos» es la lista de los proyectos aprobados en las fijaciones anteriores (5.14)')
    salida = {}
    for p in proyectos:
        pid = texto(p.get('id') if isinstance(p, Mapping) else None, 'proyecto: id')
        tipo = p.get('tipo')
        faltan: list[str] = []
        if tipo in ('innovacion', 'smi'):
            docs = p.get('documentos') or {}
            faltan += [f'documento {d}' for d in acr[tipo] if not str(docs.get(d) or '').strip()]
        elif tipo != 'calidad':
            raise VadError(f'proyecto {pid}: el tipo es «innovacion», «smi» o «calidad», no {tipo!r}')
        r = p.get('resultados') or {}
        faltan += [f'resultado {c}' for c in res['campos'] if r.get(c) in (None, '', [], {})]
        por_anio: dict[str, float] = defaultdict(float)
        for mes, monto in (r.get('facturacion_mensual') or {}).items():
            if not _MES.match(str(mes)):
                raise VadError(f'proyecto {pid}: la facturación mensual va por «AAAA-MM», no {mes!r}')
            por_anio[str(mes)[:4]] += numero(monto, f'proyecto {pid}, facturación {mes}')
        fila: dict[str, Any] = {'tipo': tipo, 'facturacion_anual': dict(sorted(por_anio.items()))}
        if tipo == 'smi':
            sumi = p.get('suministros') or []
            if not sumi:
                faltan.append('el Cuadro N° 9 (suministros del piloto)')
            for s in sumi:
                sin = [c for c in res['cuadro_9'] if s.get(c) in (None, '')]
                if sin:
                    faltan.append(f'suministro {s.get("codigo_suministro")}: Cuadro N° 9 sin {", ".join(sin)}')
                n = len(s.get('registros') or [])
                if n != registros_anio:
                    faltan.append(f'suministro {s.get("codigo_suministro")}: {n} registros de '
                                  f'{res["registros_minutos"]} min y el año {anio} tiene {registros_anio}')
            fila['suministros'] = len(sumi)
        fila.update(acreditado=not faltan, falta=faltan)
        salida[pid] = fila
    no = [k for k, v in salida.items() if not v['acreditado']]
    return Parte('acreditacion', unidades, not no,
                 '; '.join(f'{k} no acreditado: {", ".join(salida[k]["falta"])}' for k in no),
                 {'proyectos': salida}, (), huellas(leidas))


# ----------------------------------------------------- seguimiento y devolución del factor de calidad (RF-135)
def seguimiento_calidad(registro: RegistroNormativo, datos: Mapping[str, Any], *, periodo: str,
                        fecha: str | None = None) -> Parte:
    """108:RF-135: desde el año registrado del periodo (el tercero), el SAIFI y el SAIDI reales de cada sistema contra
    sus objetivos; si alguno no se cumple, la devolución de los costos otorgados al sistema, capitalizados con la tasa
    del art. 79 de la LCE hasta el inicio de la siguiente fijación (7.3)."""
    unidades = ('vad.tdr.7.3',)
    leidas, falta = reglas(registro, ('vad.cargos.calidad.seguimiento', 'vad.cargos.tasa'), fecha)
    if falta:
        return Parte('seguimiento_calidad', unidades, False, falta)
    desde = int(leidas['vad.cargos.calidad.seguimiento'].valor['desde_anio'])
    tasa = numero(leidas['vad.cargos.tasa'].valor, 'la tasa del registro')
    sistemas = filas(datos, 'sistemas', ('sistema', 'otorgado', 'objetivos', 'reales'))
    salida = {}
    for s in sistemas:
        otorgado = [numero(x, f'{s["sistema"]}, otorgado') for x in s['otorgado']]
        n = len(otorgado)
        if len(s['objetivos']) != n:
            raise VadError(f'{s["sistema"]}: {len(s["objetivos"])} objetivos para {n} años otorgados')
        incumple = []
        for k, real in enumerate(s['reales'], 1):
            if k < desde:
                continue
            obj = s['objetivos'][k - 1]
            for ind in ('saifi', 'saidi'):
                if numero(real.get(ind), f'{s["sistema"]}, año {k}, {ind} real') > numero(
                        obj.get(ind), f'{s["sistema"]}, año {k}, {ind} objetivo'):
                    incumple.append(f'año {k}: {ind.upper()} real {real[ind]:g} > objetivo {obj[ind]:g}')
        evaluados = max(0, len(s['reales']) - desde + 1)
        dev = math.fsum(c * (1 + tasa) ** (n - k) for k, c in enumerate(otorgado, 1)) if incumple else 0.0
        salida[s['sistema']] = {'anios_evaluados': evaluados, 'incumplimientos': incumple, 'devolucion': dev,
                                'estado': 'sin evaluar' if not evaluados else ('incumple' if incumple else 'cumple')}
    return Parte('seguimiento_calidad', unidades, True, '',
                 {'desde_anio': desde, 'tasa': tasa, 'sistemas': salida}, (), huellas(leidas))


# ------------------------------------------------------------------------- contenido del plan SMI (RF-136)
def plan_smi(registro: RegistroNormativo, datos: Mapping[str, Any], *, periodo: str,
             fecha: str | None = None, acreditados: Mapping[str, Any] | None = None) -> Parte:
    """108:RF-136: el plan SMI trae su contenido mínimo (mercado objetivo por opción tarifaria con suministros, SED y
    zonas; esquema; memoria de los equipos por opción tarifaria, medidores, concentradores, comunicación y gestión;
    tecnologías evaluadas; acciones de comunicación a los usuarios; resultados de los pilotos; cronograma); cada zona,
    su Cuadro N° 2 por variable y año y su caracterización inicial (Cuadro N° 3); la conveniencia por opción tarifaria
    (B/C ≥ 1 de cada una); y se sustenta en pilotos acreditados (7.4)."""
    unidades = ('vad.tdr.7.2', 'vad.tdr.4.1.3.b', 'vad.tdr.anexo.8', 'vad.tdr.anexo8.2', 'vad.tdr.anexo8.3',
                'vad.tdr.anexo8.4')
    leidas, falta = reglas(registro, ('vad.smi.plan_contenido', 'vad.cargos.smi.despliegue'), fecha)
    if falta:
        return Parte('plan_smi', unidades, False, falta)
    contenido = list(leidas['vad.smi.plan_contenido'].valor)
    faltan = [c for c in contenido if datos.get(c) in (None, '', [], {})]
    mercado = datos.get('mercado_objetivo') or {}
    for opcion, m in (mercado.items() if isinstance(mercado, Mapping) else ()):
        for c in ('suministros', 'sed', 'zonas'):
            if not m.get(c):
                faltan.append(f'mercado objetivo {opcion}: {c}')
    memoria = datos.get('memoria_equipos') or {}
    for opcion in mercado:
        eq = memoria.get(opcion) or {}
        sin = [c for c in ('medidor', 'concentrador', 'comunicacion', 'gestion') if not eq.get(c)]
        if sin:
            faltan.append(f'memoria de equipos de {opcion}: {", ".join(sin)}')
    zonas = datos.get('zonas') or []
    for z in zonas:
        cod = z.get('codigo')
        if not z.get('cuadro_2'):
            faltan.append(f'zona {cod}: Cuadro N° 2 por variable y año')
        c3 = z.get('cuadro_3') or []
        if not c3 or any(not all(str(i.get(k) or '').strip() for k in ('indicador', 'unidad', 'periodo'))
                         or i.get('valor') is None for i in c3):
            faltan.append(f'zona {cod}: caracterización inicial (Cuadro N° 3) con indicador, unidad, periodo y valor')
    bc = {}
    for opcion, v in (datos.get('beneficio_costo_por_opcion') or {}).items():
        bc[opcion] = {'b_c': numero(v, f'B/C de {opcion}'), 'conveniente': float(v) >= 1}
    sin_bc = sorted(set(mercado) - set(bc))
    if sin_bc:
        faltan.append(f'B/C de las opciones tarifarias {", ".join(sin_bc)}')
    pilotos = [p for p in (datos.get('resultados_pilotos') or [])]
    acred = {k for k, v in ((acreditados or {}).get('proyectos') or {}).items()
             if v.get('acreditado') and v.get('tipo') == 'smi'}
    no_acred = [p for p in pilotos if p not in acred]
    if pilotos and no_acred:
        faltan.append(f'pilotos sin acreditar que sustentan el plan: {", ".join(map(str, no_acred))}')
    return Parte('plan_smi', unidades, not faltan, '; '.join(faltan),
                 {'opciones': bc, 'zonas': [z.get('codigo') for z in zonas], 'pilotos': pilotos},
                 (), huellas(leidas))


# ---------------------------------------- Anexo 3.12, Anexo 3.8 y capítulos del Informe Definitivo (RF-137)
def tablas_adicionales(registro: RegistroNormativo, datos: Mapping[str, Any], *, periodo: str,
                       fecha: str | None = None, cargos: Mapping[str, Any] | None = None) -> Parte:
    """108:RF-137: el cuadro del VAD adicional por proyectos (valor presente de inversión más COyM, periodo, potencia
    máxima adicional y VAD por nivel) y, para el FONAFE, el ajuste anual del VAD de MT y BT año a año: VNR(n−1) = VNR
    del año base más la inversión de los años anteriores, Inv(n), COyM(n−1), COyM(n), PDM y VAD(n) = (aVNR + COyM) /
    PDM con la fórmula registrada del VAD y el FRC de la tasa y la vida útil (Anexo 3.12); y las tablas de costos y
    beneficios por año del SMI y de la mejora de la calidad (Anexo 3.8)."""
    unidades = ('vad.tdr.anexo3.12', 'vad.tdr.anexo3.8')
    leidas, falta = reglas(registro, ('vad.formula.VADMT', 'vad.formula.VADBT', 'vad.tasa_actualizacion',
                                      'vad.vida_util_anios'), fecha)
    if falta:
        return Parte('tablas_adicionales', unidades, False, falta)
    factor = frc(numero(leidas['vad.tasa_actualizacion'].valor, 'tasa'),
                 numero(leidas['vad.vida_util_anios'].valor, 'vida útil', positivo=True))
    adicional = {}
    for nivel, d in (datos.get('vad_adicional') or {}).items():
        vp, pot = numero(d.get('valor_presente'), f'{nivel}, valor presente'), numero(
            d.get('potencia_adicional'), f'{nivel}, potencia adicional', positivo=True)
        adicional[nivel] = {'valor_presente': vp, 'periodo': texto(d.get('periodo'), f'{nivel}, periodo'),
                            'potencia_adicional': pot, 'vad': vp / pot}
    ajuste: dict[str, list] = {}
    for nivel, clave_f, nombres in (('MT', 'vad.formula.VADMT', ('aVNRMT', 'OyMMT', 'MWMT')),
                                    ('BT', 'vad.formula.VADBT', ('aVNRBT', 'OyMBT', 'MWBT'))):
        d = (datos.get('fonafe') or {}).get(nivel)
        if not d:
            continue
        inv, coym, pdm = d.get('inversion') or [], d.get('coym') or [], d.get('pdm') or []
        if not (len(inv) == len(coym) == len(pdm)) or not inv:
            raise VadError(f'FONAFE {nivel}: inversión, COyM y PDM van año a año y del mismo largo')
        vnr_prev = numero(d.get('vnr_base'), f'FONAFE {nivel}, VNR del año base')
        coym_prev = numero(d.get('coym_base'), f'FONAFE {nivel}, COyM del año base')
        filas_n = []
        for n, (i, c, p) in enumerate(zip(inv, coym, pdm), 1):
            i, c, p = (numero(i, f'FONAFE {nivel}, Inv({n})'), numero(c, f'FONAFE {nivel}, COyM({n})'),
                       numero(p, f'FONAFE {nivel}, PDM({n})', positivo=True))
            vad = evaluar(str(leidas[clave_f].valor), dict(zip(nombres, ((vnr_prev + i) * factor, c, p))))
            filas_n.append({'anio': n, 'vnr_anterior': vnr_prev, 'inversion': i, 'coym_anterior': coym_prev,
                            'coym': c, 'pdm': p, 'vad': vad})
            vnr_prev, coym_prev = vnr_prev + i, c
        ajuste[nivel] = filas_n
    anexo38 = {}
    cargos = cargos or {}
    smi = (cargos.get('smi') or {}).get('resultado') or {}
    if smi.get('zonas'):
        anexo38['smi'] = {z: {k: v.get(k) for k in ('costos', 'beneficios') if k in v}
                          for z, v in smi['zonas'].items() if isinstance(v, Mapping)}
    cal = (cargos.get('reajuste_calidad') or {}).get('resultado') or {}
    if cal.get('sistemas'):
        anexo38['calidad'] = {s: {k: v.get(k) for k in ('inversion', 'coym', 'costo_anual') if k in v}
                              for s, v in cal['sistemas'].items() if isinstance(v, Mapping)}
    huecos = [x for x, ok in (('el VAD adicional por proyectos', adicional), ('las tablas del SMI o de la calidad',
                                                                                anexo38)) if not ok]
    return Parte('tablas_adicionales', unidades, not huecos, '; '.join(f'sin {h}' for h in huecos),
                 {'vad_adicional': adicional, 'ajuste_fonafe': ajuste, 'anexo_3_8': anexo38, 'frc': factor},
                 (), huellas(leidas))


# ----------------------------------------------------------------- nuevas tecnologías en el COyM (RF-138)
def nuevas_tecnologias(registro: RegistroNormativo, datos: Mapping[str, Any], *, periodo: str,
                       fecha: str | None = None) -> Parte:
    """108:RF-138: cada nueva tecnología propuesta para el COyM se evalúa técnica y económicamente: su norma (nacional
    vigente o, sin ella, el estándar internacional citado en la nacional), el VAN de su ahorro de COyM y de su mejora de
    calidad frente a su inversión con la tasa del art. 79, a la vida que declara; entra si cumple la norma y su VAN no
    es negativo (Anexo 7.6)."""
    unidades = ('vad.tdr.anexo7.6',)
    leidas, falta = reglas(registro, ('vad.anexo7.nuevas_tecnologias', 'vad.cargos.tasa'), fecha)
    if falta:
        return Parte('nuevas_tecnologias', unidades, False, falta)
    tasa = numero(leidas['vad.cargos.tasa'].valor, 'tasa')
    techs = filas(datos, 'tecnologias', ('tecnologia', 'norma', 'tipo_norma', 'inversion', 'ahorro_anual',
                                         'vida_anios'), numericas=('inversion', 'ahorro_anual', 'vida_anios'))
    salida = {}
    for t in techs:
        if t['tipo_norma'] not in ('nacional', 'internacional_citada'):
            raise VadError(f'{t["tecnologia"]}: la norma es «nacional» o «internacional_citada» (Anexo 7.6), no '
                           f'{t["tipo_norma"]!r}')
        vida = int(numero(t['vida_anios'], f'{t["tecnologia"]}, vida', positivo=True))
        beneficio = t['ahorro_anual'] + numero(t.get('mejora_calidad_anual', 0), f'{t["tecnologia"]}, calidad')
        van = math.fsum(beneficio / (1 + tasa) ** k for k in range(1, vida + 1)) - t['inversion']
        salida[t['tecnologia']] = {'van': van, 'norma': t['norma'], 'incorporada': van >= 0}
    return Parte('nuevas_tecnologias', unidades, True, '', {'tecnologias': salida}, (), huellas(leidas))

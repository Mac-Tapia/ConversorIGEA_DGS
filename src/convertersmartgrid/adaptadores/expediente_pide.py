"""El expediente del Estudio de Planeamiento de Largo Plazo y del PIDE como lo pide la norma (072:RF-154 a RF-157).

Norma Criterios y Metodología de Planificación para la Elaboración del PIDE (prepublicada), Anexo, arts. 10, 16, 17,
19 y 20: cada entregable es un resumen ejecutivo, un informe con los epígrafes de su artículo y la información de sustento
(formatos, anexos de mercado, diagnóstico, alternativas y costos, planos A3 con el unifilar georreferenciado de cada
proyecto y su cronograma Gantt); los informes van foliados, con sello y firma de sus responsables, y en un PDF con sus
anexos integrados; y se entregan en el plazo del cronograma de Osinergmin. El 08-12 el conversor dejaba módulos .docx
sueltos y el libro de formatos: sin resumen, sin objetivo ni antecedentes, sin sustento ni planos, sin foliar.

Nada se presenta que no esté calculado: cada epígrafe sin dato lo dice con su motivo, y la lista de chequeo del art.
19.5 dice qué le falta al expediente antes de entregarlo (sin ella, Osinergmin lo daría por no presentado).
"""
from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

from ..aplicacion.pide_anexo import NOMBRE_RUBRO
from ..dominio.util import publicar_duradero

LARGO_PLAZO, PIDE = 'largo_plazo', 'pide'
#: Art. 10 b): los quince epígrafes del informe del Estudio de Planeamiento Eléctrico de Largo Plazo.
EPIGRAFES = {
    LARGO_PLAZO: (('10.b.01', 'Objetivo'), ('10.b.02', 'Antecedentes'), ('10.b.03', 'Criterios y metodologías'),
                  ('10.b.04', 'Análisis del mercado eléctrico'), ('10.b.05', 'Evolución del mercado eléctrico'),
                  ('10.b.06', 'Proyección del mercado eléctrico'), ('10.b.07', 'Distribución geográfica de la carga'),
                  ('10.b.08', 'Diagnóstico de los sistemas de distribución eléctrica existentes'),
                  ('10.b.09', 'Características técnicas y estado'), ('10.b.10', 'Condiciones de operación'),
                  ('10.b.11', 'Identificación de condiciones inadecuadas de operación'),
                  ('10.b.12', 'Formulación de alternativas de inversión'), ('10.b.13', 'Formulación'),
                  ('10.b.14', 'Evaluación técnica'), ('10.b.15', 'Evaluación económica preliminar')),
    #: Art. 17 b): los diecisiete epígrafes del informe del PIDE.
    PIDE: (('17.b.01', 'Objetivo'), ('17.b.02', 'Antecedentes'), ('17.b.03', 'Criterios y metodologías'),
           ('17.b.04', 'Formulación de alternativas de inversión'), ('17.b.05', 'Formulación años 04, 05, 06 y 07'),
           ('17.b.06', 'Evaluación técnica'),
           ('17.b.07', 'Análisis de caída de tensión, confiabilidad de suministro y cargabilidad de las instalaciones '
                       'eléctricas'),
           ('17.b.08', 'Evaluación económica'),
           ('17.b.09', 'Evaluación de costos de inversión, costos de operación y mantenimiento, y costos de pérdidas'),
           ('17.b.10', 'Evaluación de rentabilidad'), ('17.b.11', 'Priorización y selección'),
           ('17.b.12', 'Criterios de justificación'), ('17.b.13', 'Priorización y selección'),
           ('17.b.14', 'Propuesta del PIDE'), ('17.b.15', 'Descripción de la propuesta'),
           ('17.b.16', 'Propuesta por empresa, año y rubro de proyectos'), ('17.b.17', 'Formato N° 10')),
}
TITULO = {LARGO_PLAZO: 'Estudio de Planeamiento Eléctrico de Largo Plazo',
          PIDE: 'Plan de Inversión en Distribución Eléctrica (PIDE)'}
#: Arts. 10 c) y 17 c): la información de sustento de cada entregable, con el anexo que la contiene.
SUSTENTO = {
    LARGO_PLAZO: (('10.c.01', 'Formatos N° 01 al N° 07', 'formatos'),
                  ('10.c.02', 'Información comercial histórica y proyectada', 'mercado'),
                  ('10.c.03', 'Distribución geográfica de la carga y mapas de densidad', 'densidad'),
                  ('10.c.04', 'Diagnóstico de las instalaciones existentes', 'diagnostico'),
                  ('10.c.05', 'Información y estudios de las alternativas de inversión', 'alternativas')),
    PIDE: (('17.c.01', 'Formatos N° 08 al N° 15', 'formatos'),
           ('17.c.02', 'Formulación de las alternativas de inversión por año', 'alternativas'),
           ('17.c.03', 'Simulaciones y análisis técnicos de las alternativas', 'evaluacion_tecnica'),
           ('17.c.04', 'Costos de inversión por armados', 'costos_inversion'),
           ('17.c.05', 'Costos de operación y mantenimiento por actividades', 'costos_oym'),
           ('17.c.06', 'Planos A3 con el unifilar georreferenciado de cada proyecto', 'planos'),
           ('17.c.07', 'Cronograma de ejecución de cada proyecto (Gantt)', 'gantt')),
}
#: Art. 7.13 de la norma: las escalas de los planos A3.
ESCALAS = (25_000, 50_000, 100_000)
A3_MM = (420.0, 297.0)
MARGEN_MM = 10.0
ROTULO_MM = 40.0


@dataclass
class DatosExpediente:
    """Lo ya calculado del estudio: la propuesta del PIDE, el diagnóstico año a año y los formatos; ``plan`` es la
    ``planificacion`` del perfil con los límites del estudio (criterios, responsables, plazo, cronograma)."""

    entregable: str
    empresa: str | None
    anio_presentacion: int | None
    anio_base: int | None
    obras: Sequence[Mapping[str, Any]] = ()
    anios: Sequence[Mapping[str, Any]] = ()
    formatos: Mapping[str, Sequence[Sequence[Any]]] = field(default_factory=dict)
    propuesta: Mapping[str, Any] = field(default_factory=dict)
    plan: Mapping[str, Any] = field(default_factory=dict)
    metodo_proyeccion: str | None = None
    sistemas: Sequence[str] = ()
    densidad: Mapping[str, Any] | None = None
    interrupciones: Mapping[str, Any] | None = None
    #: 072:RF-169: la contingencia, la protección y la confiabilidad de cada año (``estudios_del_diagnostico``).
    estudios: Mapping[str, Any] | None = None
    #: 072:RF-164: los resultados por barra y por elemento de cada alternativa medida (``resultados_por_alternativa``).
    resultados_alternativas: Sequence[Mapping[str, Any]] = ()
    #: 072:RF-165: el mercado de la red cargada (``pide_datos_empresa.mercado_de_la_red``).
    mercado: Mapping[str, Any] | None = None
    #: 072:RF-166: el estado y la antigüedad de las instalaciones (``pide_datos_empresa.instalaciones_de_la_red``).
    instalaciones: Mapping[str, Any] | None = None
    #: 072:RF-168: el costeo por armados de cada alternativa (``pide_costeo.costeo_por_armados``) o su motivo.
    costeo_armados: Sequence[Mapping[str, Any]] = ()
    motivo_costeo: str | None = None


# ------------------------------------------------------------------ contenido (puro)
def _f(v: Any) -> str:
    if v is None or v == '':
        return ''
    return f'{v:,.2f}' if isinstance(v, float) else str(v)


def _cartera(d: DatosExpediente, hasta: int | None = None) -> list[Mapping[str, Any]]:
    return [o for o in d.obras if not (o.get('descartada') or o.get('sobredimensionada'))
            and (hasta is None or int(o['anio']) <= hasta)]


def inversion_por_anio_y_rubro(obras: Sequence[Mapping[str, Any]]) -> dict[int, dict[str, float | None]]:
    """La inversión de la cartera por año y rubro (los cinco, también vacíos); con una obra sin costo, vacía."""
    from ..aplicacion.pide import RUBROS

    out: dict[int, dict[str, float | None]] = {}
    for o in obras:
        out.setdefault(int(o['anio']), {r: 0.0 for r in RUBROS})
    for o in obras:
        fila = out[int(o['anio'])]
        r = o.get('rubro')
        fila[r] = None if fila.get(r) is None or o.get('ci') is None else fila[r] + float(o['ci'])
    return dict(sorted(out.items()))


def resumen_ejecutivo(d: DatosExpediente) -> list[tuple[str, list[str], list[list[str]] | None]]:
    """072:RF-154: el resumen ejecutivo (arts. 10 a y 17 a): demanda proyectada, condiciones inadecuadas, alternativas e
    inversión por año y rubro, y los proyectos priorizados con sus indicadores."""
    secciones: list[tuple[str, list[str], list[list[str]] | None]] = []
    f01 = list(d.formatos.get('F01 Proyección') or [])
    if f01:
        secciones.append(('Demanda proyectada', [f'Método de proyección: {d.metodo_proyeccion or "no declarado"}.'],
                          [['Sistema', 'Año', 'Energía MW.h', 'Demanda MW']] +
                          [[_f(x) for x in f[:4]] for f in f01 if d.anio_base is None or f[1] >= d.anio_base][:40]))
    else:
        secciones.append(('Demanda proyectada', ['Sin datos: el estudio no trae el Formato N° 01 de la empresa.'], None))
    problemas = [(a['anio'], len(a.get('problemas') or []) if not isinstance(a.get('problemas'), int)
                  else a['problemas']) for a in d.anios]
    secciones.append(('Condiciones inadecuadas de operación',
                      [f'Años con problemas: {sum(1 for _a, n in problemas if n)} de {len(problemas)}.'],
                      [['Año', 'Problemas']] + [[f'{a:02d}', str(n)] for a, n in problemas]))
    hasta = 7 if d.entregable == PIDE else None
    por = inversion_por_anio_y_rubro(_cartera(d, hasta))
    secciones.append(('Inversión por año y rubro', [f'Alternativas formuladas: {len(d.obras)}; en la cartera: '
                                                     f'{len(_cartera(d, hasta))}.'],
                      [['Año', *NOMBRE_RUBRO.values()]] +
                      [[f'{a:02d}', *[_f(v) if v is not None else 'sin costo' for v in fila.values()]]
                       for a, fila in por.items()]))
    top = sorted(_cartera(d, hasta), key=lambda o: o.get('prioridad') or 0)[:15]
    secciones.append(('Proyectos priorizados', [] if top else ['Ninguna obra quedó en la cartera.'],
                      [['Prioridad', 'Código', 'Alternativa', 'Año', 'Inversión US$', 'US$/kW', 'Costo anual US$']] +
                      [[str(o.get('prioridad') or ''), str(o['codigo']), str(o['alternativa']), f"{int(o['anio']):02d}",
                        _f(o.get('ci')), _f((o.get('indicadores') or {}).get('costo_kw')),
                        _f((o.get('regulada') or {}).get('costo_anual'))] for o in top] if top else None))
    return secciones


def _criterios(d: DatosExpediente) -> list[list[str]]:
    p = d.plan
    lim = p.get('limites') or {}
    filas = [('Horizonte (años)', p.get('horizonte_anios')), ('Vida útil (años)', p.get('vida_util_anios')),
             ('Tasa del art. 79 de la LCE', p.get('tasa_regulada')), ('Tasa privada', p.get('tasa_privada')),
             ('Factor de carga', p.get('factor_carga')), ('Precio de la energía (por kW.h)', p.get('precio_compra_kwh')),
             ('Precio de la potencia (por kW-mes)', p.get('precio_potencia_kw_mes')),
             ('Tensión mínima (p.u.)', lim.get('tension_min_pu')), ('Tensión máxima (p.u.)', lim.get('tension_max_pu')),
             ('Cargabilidad máxima de líneas (%)', lim.get('cargabilidad_max_pct')),
             ('Cargabilidad máxima de transformadores (%)', lim.get('transformador_max_pct')),
             ('Método de proyección', d.metodo_proyeccion)]
    return [['Criterio', 'Valor']] + [[k, _f(v) if v is not None else 'no declarado en el perfil'] for k, v in filas]


def _antecedentes(d: DatosExpediente) -> tuple[list[str], list[list[str]] | None]:
    vinc = d.propuesta.get('vinculantes') or []
    texto = [f'Año de presentación: {d.anio_presentacion}. Año base (00): {d.anio_base}.']
    if not vinc:
        texto.append('Sin obras del PIDE aprobado vigente registradas en los antecedentes (spec 116).')
        return texto, None
    texto.append(f'Obras vinculantes del PIDE aprobado vigente: {len(vinc)}.')
    return texto, [['Código', 'Obra', 'Año']] + [[str(v.get('codigo') or ''), str(v.get('nombre') or v.get('obra') or ''),
                                                 _f(v.get('anio'))] for v in vinc[:60]]


def _tabla_problemas(d: DatosExpediente) -> list[list[str]] | None:
    primero: dict[tuple, Mapping[str, Any]] = {}
    for a in sorted(d.anios, key=lambda a: a['anio']):
        for p in a.get('problemas') or [] if not isinstance(a.get('problemas'), int) else []:
            primero.setdefault((p.get('causa'), p.get('elemento')), {**p, 'anio': a['anio']})
    if not primero:
        return None
    return [['Elemento', 'Alimentador', 'Valor', 'Límite', 'Causa', 'Primer año']] + [
        [str(p.get('elemento')), str(p.get('alimentador') or ''), _f(p.get('valor')), _f(p.get('limite')),
         str(p.get('causa')), f"{int(p['anio']):02d}"] for p in list(primero.values())[:80]]


def _evaluacion_tecnica(d: DatosExpediente, hasta: int | None) -> list[list[str]] | None:
    filas = [f for f in d.propuesta.get('evaluacion_tecnica') or [] if hasta is None or f['anio'] <= max(hasta, 4)]
    if not filas:
        return None

    def conf(f: Mapping[str, Any], cual: str) -> str:
        c = (f.get('confiabilidad') or {}).get(cual) or {}
        return _f(c.get('ens_kwh')) if c else (f.get('confiabilidad') or {}).get('motivo') or ''
    return [['Código', 'Alternativa', 'Año', 'Tensión mínima p.u.', 'Cargabilidad máx. %', 'Factible', 'ENS sin kW.h',
             'ENS con kW.h']] + [[f['codigo'], f['alternativa'], f"{f['anio']:02d}", _f(f.get('vm_min')),
                                  _f(f.get('cargabilidad_max_pct')),
                                  {True: 'sí', False: 'no', None: 'sin «Con proyecto»'}[f.get('factible')],
                                  conf(f, 'sin'), conf(f, 'con')] for f in filas[:80]]


def _costos(d: DatosExpediente, hasta: int | None) -> list[list[str]]:
    filas = [['Código', 'CI US$', 'Anualidad US$', 'COyM US$', 'CP US$', 'Costo anual US$', 'VAN US$ (tasa art. 79)',
              'TIR', 'Falta']]
    for o in [o for o in d.obras if hasta is None or int(o['anio']) <= hasta]:
        r = o.get('regulada') or {}
        van = r.get('van_beneficio') if r.get('van_beneficio') is not None else r.get('van_tasa_regulada')
        tir = r.get('tir_beneficio') if r.get('van_beneficio') is not None else r.get('tir')
        falta = ', '.join(r.get('falta') or []) or ((o.get('perdidas') or {}).get('motivo') or '')
        filas.append([o['codigo'], _f(o.get('ci')), _f(r.get('anualidad')), _f(r.get('coym')), _f(r.get('cp')),
                      _f(r.get('costo_anual')), _f(van), f'{tir:.2%}' if isinstance(tir, float) else '', falta])
    return filas


def _pct(v: Any) -> str:
    return f'{v:.1f} %' if isinstance(v, (int, float)) else ''


def _mercado(m: Mapping[str, Any]) -> tuple[list[str], list[list[str]]]:
    """072:RF-165: el texto y la tabla del análisis del mercado con la red cargada."""
    texto = [f"Usuarios de la red cargada: {m.get('usuarios')} en {m.get('suministros')} suministros (año "
             f"{m.get('anio_base')})."]
    nivel = m.get('por_nivel') or {}
    texto.append('Ingreso a baja tensión: ' + (f"{_f(m.get('ingreso_bt_mwh_anio'))} MW.h al año, "
                                                 if m.get('ingreso_bt_mwh_anio') is not None else '')
                 + f"{_pct((nivel.get('BT') or {}).get('participacion_pct'))} de las ventas.")
    if m.get('tasa_usuarios') is not None:
        texto.append(f"Crecimiento de usuarios por sus altas: {m['tasa_usuarios']:.2%} al año.")
    fc = {a: v for a, v in (m.get('factor_carga') or {}).items() if v is not None}
    if fc:
        texto.append('Factor de carga de las ventas: ' + ', '.join(f'{a} {v:.2f}' for a, v in sorted(fc.items())) + '.')
    perd = {a: v for a, v in (m.get('perdidas_potencia_pct') or {}).items() if v is not None}
    if perd:
        texto.append('Pérdidas de potencia en la máxima: ' + ', '.join(f'{a} {_pct(v)}' for a, v in
                                                                         sorted(perd.items())) + '.')
    gc = m.get('grandes_consumidores') or []
    texto.append(f'Grandes consumidores: {len(gc)}.' + (' ' + '; '.join(
        f"{g.get('suministro')} ({g.get('alimentador')}, {_f(g.get('kw'))} kW)" for g in gc[:10]) if gc else ''))
    texto += [f"Deducido — {x['campo']}: {x['regla']}." for x in m.get('deducidos') or []]
    texto += [f'Falta: {x}.' for x in m.get('motivos') or []]
    tabla = [['Sector u opción', 'Usuarios', 'Suministros', 'Ventas MW.h/año', 'Participación']]
    for grupo in ('por_sector', 'por_opcion_tarifaria'):
        for k, v in (m.get(grupo) or {}).items():
            tabla.append([k, str(v['usuarios']), str(v['suministros']), _f(v.get('ventas_mwh_anio')),
                          _pct(v.get('participacion_pct'))])
    return texto, tabla


def _proteccion(e: Mapping[str, Any] | None) -> tuple[list[str], list[list[str]] | None]:
    """072:RF-169: la protección y el seccionamiento de cada año, o por qué no se estudió."""
    filas = list((e or {}).get('proteccion') or [])
    motivos = [m for m in (e or {}).get('motivos') or [] if m['estudio'] == 'protecciones']
    if not filas:
        return ([f"Protección y seccionamiento: sin estudio ({motivos[0]['motivo']})."] if motivos else
                ['Protección y seccionamiento: el diagnóstico no trae la traza de cortocircuito de ningún año.']), None
    sin_disparo = [f for f in filas if f['estado'] == 'evaluada' and not f['disparan']]
    texto = [f'Protección y seccionamiento: {len(filas)} fallas evaluadas en DIgSILENT; {len(sin_disparo)} sin ningún '
             'dispositivo que dispare.']
    return texto, [['Año', 'Caso', 'Falla', 'Ubicación', 'Estado', 'Disparan', 'No arrancan']] + [
        [f"{f['anio']:02d}", f['caso'], str(f['falla']), str(f['ubicacion']), str(f['estado']),
         ', '.join(f['disparan']), ', '.join(f['no_arrancan']) or (f.get('motivo') or '')] for f in filas[:120]]


def _contingencia(e: Mapping[str, Any] | None) -> tuple[list[str], list[list[str]] | None]:
    """072:RF-169: la operación en contingencia de cada año, o por qué no se estudió."""
    filas = list((e or {}).get('contingencia') or [])
    motivos = [m for m in (e or {}).get('motivos') or [] if m['estudio'] == 'contingencias']
    if not filas:
        return ([f"Operación en contingencia: sin estudio ({motivos[0]['motivo']})."] if motivos else
                ['Operación en contingencia: el diagnóstico no trae el N-1 de ningún año.']), None
    con_carga = [f for f in filas if (f.get('kw_sin_atender') or 0) > 0]
    texto = [f'Operación en contingencia (N-1 de la troncal): {len(filas)} contingencias; {len(con_carga)} dejan carga '
             'sin atender.']
    return texto, [['Año', 'Caso', 'Alimentador', 'Elemento', 'Converge', 'kW sin atender', 'Tensión mín. p.u.']] + [
        [f"{f['anio']:02d}", f['caso'], str(f['alimentador']), str(f['elemento']), 'sí' if f.get('converge') else 'no',
         _f(f.get('kw_sin_atender')) if f.get('kw_sin_atender') is not None else (f.get('motivo') or ''),
         _f(f.get('vm_min'))] for f in filas[:120]]


def _estado(i: Mapping[str, Any] | None) -> tuple[list[str], list[list[str]] | None]:
    """072:RF-166: el estado y la antigüedad por sistema, con lo deducido dicho."""
    if not i:
        return [], None
    texto = [f"Estado y antigüedad: {i.get('de_la_fuente', 0)} instalaciones con dato de la fuente y "
             f"{i.get('deducidas', 0)} deducidas."] + [f'Regla: {r}.' for r in i.get('reglas') or []] + \
            [f'Falta: {m}.' for m in i.get('motivos') or []]
    tabla = [['Sistema', 'Bueno', 'Regular', 'Malo', 'Sin dato']] + [
        [s, str(r.get('bueno', 0)), str(r.get('regular', 0)), str(r.get('malo', 0)), str(r.get('sin_dato', 0))]
        for s, r in (i.get('resumen_por_sistema') or {}).items()]
    return texto, tabla


def _costeo(d: DatosExpediente) -> list[str]:
    """072:RF-168: el costeo por armados con el SICODI, o por qué no se hizo."""
    if not d.costeo_armados:
        return [f'Costeo por armados: {d.motivo_costeo or "no se hizo"}.']
    completas = [c for c in d.costeo_armados if c.get('completo')]
    return [f'Costeo por armados con los costos estándar del SICODI: {len(completas)} de {len(d.costeo_armados)} '
            'alternativas con todas sus partidas valoradas (ver el anexo de costos de inversión por armados).']


def contenido_informe(d: DatosExpediente) -> list[tuple[str, str, list[str], list[list[str]] | None]]:
    """072:RF-154: cada epígrafe del informe (art. 10 b o 17 b), en su orden, con su texto y su tabla, o con el motivo
    de lo que falta. Puro: lo prueba sin Word."""
    pide = d.entregable == PIDE
    hasta = 7 if pide else None
    est = 'del PIDE para los años 04 a 07' if pide else 'de planeamiento de largo plazo con horizonte de 20 años'
    sistemas = ', '.join(d.sistemas) or 'los sistemas del proyecto'
    por_rubro = d.propuesta.get('por_rubro') or []
    out: list[tuple[str, str, list[str], list[list[str]] | None]] = []
    for clave, titulo in EPIGRAFES[d.entregable]:
        texto: list[str] = []
        tabla: list[list[str]] | None = None
        n = clave.split('.')[-1]
        if n == '01':
            texto = [f'Elaborar el estudio {est} de {d.empresa or "la empresa"} en {sistemas}, presentado en '
                     f'{d.anio_presentacion} con año base {d.anio_base}, según la Norma Criterios y Metodología de '
                     'Planificación para la Elaboración del PIDE (prepublicada), Anexo.']
        elif n == '02':
            texto, tabla = _antecedentes(d)
        elif n == '03':
            tabla = _criterios(d)
        elif not pide and n in ('04', '05', '06'):
            f01 = list(d.formatos.get('F01 Proyección') or [])
            filas = [f for f in f01 if d.anio_base is None or (f[1] < d.anio_base if n == '05' else f[1] >= d.anio_base
                                                               if n == '06' else True)]
            tabla = ([['Sistema', 'Año', 'Energía MT MW.h', 'Demanda MT MW', 'Tasa %']] +
                     [[_f(x) for x in f[:5]] for f in filas[:80]]) if filas else None
            if not filas:
                texto = ['Sin datos: el estudio no trae la serie del Formato N° 01 de la empresa para este epígrafe.']
            if n == '04' and d.mercado:
                # 072:RF-165: el análisis por sector, del ingreso a BT, del factor de carga, de las pérdidas y de los
                # grandes consumidores, con la red cargada (art. 7.3).
                texto, tabla_m = _mercado(d.mercado)
                tabla = tabla_m if tabla is None else tabla + [[]] + tabla_m
        elif not pide and n == '07':
            res = (d.densidad or {}).get('resumen') or []
            tabla = [['Año', 'Zona', 'Cuadrículas']] + [[f"{r['anio']:02d}", r['zona'], str(r['n'])] for r in res] if res \
                else None
            texto = [] if res else ['Sin datos: no se calcularon las cuadrículas de densidad (falta la ubicación de los '
                                    'suministros).']
        elif not pide and n == '08':
            tabla = [['Año', 'Converge', 'Tensión mínima p.u.', 'Problemas', 'Pérdidas kW']] + [
                [f"{a['anio']:02d}", 'sí' if a.get('converge') else 'no', _f(a.get('vm_min')),
                 str(a['problemas'] if isinstance(a.get('problemas'), int) else len(a.get('problemas') or [])),
                 _f(a.get('perdidas_kw'))] for a in d.anios] if d.anios else None
            ints = (d.interrupciones or {}).get('filas') or []
            if ints:
                texto = ['Interrupciones por causa y mejoras que las reducen (art. 8.4 h): ' + '; '.join(
                    f"{i['alimentador']} {i['clase']}: {i['horas_por_anio']:.1f} h/año → {i['mejora']}" for i in ints[:10])]
            # 072:RF-169: la protección y el seccionamiento de cada año (art. 8.4), de la traza de cortocircuito.
            t_prot, tabla_prot = _proteccion(d.estudios)
            texto += t_prot
            if tabla_prot:
                tabla = (tabla or []) + [[]] + tabla_prot
        elif not pide and n == '09':
            f02 = list(d.formatos.get('F02 Metrados') or [])
            tabla = [['Sistema', 'Nivel', 'Elemento', 'Unidad', 'Cantidad']] + [[_f(x) for x in f] for f in f02[:80]] \
                if f02 else None
            sin_estado = d.propuesta.get('sin_dato_de_estado') or []
            texto = [f'Instalaciones sin dato de estado o antigüedad: {len(sin_estado)}.'] if sin_estado else []
            # 072:RF-166: el estado y la antigüedad de cada instalación, de la fuente o deducidos con su regla.
            t_est, tabla_est = _estado(d.instalaciones)
            texto += t_est
            if tabla_est:
                tabla = (tabla or []) + [[]] + tabla_est
        elif not pide and n == '10':
            filas = []
            for a in d.anios:
                for alim, r in sorted((a.get('por_alimentador') or {}).items()):
                    filas.append([f"{a['anio']:02d}", alim, _f(r.get('vm_min')), _f(r.get('cargabilidad_max_pct')),
                                  _f(r.get('perdidas_kw'))])
            tabla = [['Año', 'Alimentador', 'Tensión mínima p.u.', 'Cargabilidad máx. %', 'Pérdidas kW']] + filas[:120] \
                if filas else None
            # 072:RF-169: la operación en contingencia de cada año (N-1 de la troncal en DIgSILENT).
            t_con, tabla_con = _contingencia(d.estudios)
            texto += t_con
            if tabla_con:
                tabla = (tabla or []) + [[]] + tabla_con
        elif not pide and n == '11':
            tabla = _tabla_problemas(d)
        elif (not pide and n in ('12', '13')) or (pide and n in ('04', '05')):
            obras = [o for o in d.obras if hasta is None or int(o['anio']) <= hasta]
            tabla = [['Año', 'Código', 'Alternativa', 'Rubro', 'Alimentador', 'Usuarios', 'km MT', 'kVA SED']] + [
                [f"{int(o['anio']):02d}", o['codigo'], o['alternativa'], NOMBRE_RUBRO.get(o.get('rubro'), ''),
                 str(o.get('alimentador') or ''), _f(o.get('usuarios')), _f(o.get('km')), _f(o.get('kva_sed'))]
                for o in obras[:80]] if obras else None
        elif (not pide and n == '14') or (pide and n in ('06', '07')):
            tabla = _evaluacion_tecnica(d, hasta)
        elif not pide and n == '15':
            tabla = [['Código', 'Costo US$', 'US$/kW', 'US$/kW.h', 'US$/usuario', 'US$/km']] + [
                [o['codigo'], _f(o.get('ci')), *[_f((o.get('indicadores') or {}).get(k)) for k in
                                                ('costo_kw', 'costo_kwh', 'costo_usuario', 'costo_km')]]
                for o in d.obras[:80]] if d.obras else None
        elif pide and n in ('08', '09'):
            tabla = _costos(d, hasta)
            if n == '09':
                texto = _costeo(d)                                                      # 072:RF-168
        elif pide and n == '10':
            tabla = _costos(d, hasta)
            texto = ['VAN a la tasa del art. 79 de la LCE y costo anual = anualidad del CI + COyM + CP (art. 14.4).']
        elif pide and n in ('11', '12'):
            crit = ((d.propuesta.get('normativa') or {}).get('criterios')) or []
            tabla = [['Criterio', 'Artículo', 'Peso']] + [[c['criterio'], c['articulo'], _f(c.get('peso'))]
                                                          for c in crit] if crit else None
        elif pide and n == '13':
            obras = [o for o in d.obras if int(o['anio']) <= 7]
            tabla = [['Prioridad', 'Código', 'Situación']] + [
                [str(o.get('prioridad') or ''), o['codigo'], o.get('descartada') or (
                    'sobredimensionada' if o.get('sobredimensionada') else 'seleccionada')]
                for o in sorted(obras, key=lambda x: x.get('prioridad') or 0)] if obras else None
        elif pide and n in ('14', '15'):
            cartera = _cartera(d, 7)
            texto = [f'El PIDE propone {len(cartera)} proyectos en los años 04 a 07.'] + [
                f"{NOMBRE_RUBRO.get(r['rubro'], r['rubro'])}: {r['obras']} obras, inversión "
                f"{_f(r['inversion']) if r.get('inversion') is not None else 'sin costo'}"
                + (f" ({r['motivo']})" if r.get('motivo') else '') + '.' for r in por_rubro]
        elif pide and n in ('16', '17'):
            por = inversion_por_anio_y_rubro(_cartera(d, 7))
            tabla = [['Año', *NOMBRE_RUBRO.values(), 'Total']] + [
                [f'Año {i:02d} ({a:02d})', *[_f(v) if v is not None else 'sin costo' for v in fila.values()],
                 _f(sum(fila.values())) if all(v is not None for v in fila.values()) else '']
                for i, (a, fila) in enumerate(por.items(), start=1)] if por else None
        if not texto and tabla is None:
            texto = ['Sin datos en este estudio para este epígrafe.']
        out.append((clave, titulo, texto, tabla))
    return out


# ------------------------------------------------------------------ Word: foliado, sello y firma (072:RF-156)
def _campo(run, instruccion: str) -> None:
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    for tipo, texto in (('begin', None), (None, instruccion), ('end', None)):
        if tipo:
            el = OxmlElement('w:fldChar')
            el.set(qn('w:fldCharType'), tipo)
        else:
            el = OxmlElement('w:instrText')
            el.set(qn('xml:space'), 'preserve')
            el.text = texto
        run._r.append(el)


def foliar(documento, *, desde: int = 1) -> None:
    """072:RF-156: el folio de cada página en el pie (art. 19.2), con el campo PAGE de Word y su primer número."""
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    for seccion in documento.sections:
        pie = seccion.footer.paragraphs[0] if seccion.footer.paragraphs else seccion.footer.add_paragraph()
        pie.text = ''
        pie.add_run('Folio ')
        _campo(pie.add_run(), 'PAGE')
        tipo = OxmlElement('w:pgNumType')
        tipo.set(qn('w:start'), str(desde))
        seccion._sectPr.append(tipo)


def bloque_de_firma(documento, responsables: Sequence[Mapping[str, Any]]) -> list[str]:
    """072:RF-156: el sello y la firma de cada responsable de la elaboración (art. 19.2). Sin responsables en el perfil,
    el hueco queda dicho en el documento y en lo que devuelve."""
    documento.add_paragraph('Sello y firma de los responsables de la elaboración')
    if not responsables:
        documento.add_paragraph('Falta: el perfil no da los responsables («planificacion.responsables»).')
        return ['sin responsables para el sello y la firma']
    tabla = documento.add_table(rows=3, cols=len(responsables))
    for i, r in enumerate(responsables):
        tabla.cell(0, i).text = '\n\n\n______________________________'
        tabla.cell(1, i).text = f"{r.get('nombre') or ''}\n{r.get('cargo') or ''}"
        tabla.cell(2, i).text = f"Reg. {r.get('colegiatura')}" if r.get('colegiatura') else 'Sello'
    return []


def _doc_apaisado():
    import docx
    from docx.enum.section import WD_ORIENT

    documento = docx.Document()
    s = documento.sections[0]
    s.orientation = WD_ORIENT.LANDSCAPE
    s.page_width, s.page_height = s.page_height, s.page_width
    return documento


def _tabla(documento, filas: Sequence[Sequence[str]]) -> None:
    t = documento.add_table(rows=len(filas), cols=max(len(f) for f in filas))
    t.style = 'Table Grid'
    for i, fila in enumerate(filas):
        for j, v in enumerate(fila):
            t.cell(i, j).text = str(v)


def escribir_documento(destino: Path, d: DatosExpediente, *, resumen: bool,
                       parrafo: Callable[[str], str] | None = None) -> list[str]:
    """072:RF-154, RF-156: el resumen ejecutivo o el informe de un entregable, foliado y con sello y firma.

    072:RF-187: `parrafo` redacta cada párrafo de texto con el modelo de redacción en uso (las tablas no); sin él, el
    texto de la plantilla."""
    parrafo = parrafo or (lambda t: t)
    documento = _doc_apaisado()
    documento.add_heading(('Resumen ejecutivo — ' if resumen else 'Informe — ') + TITULO[d.entregable], level=1)
    if resumen:
        for titulo, texto, tabla in resumen_ejecutivo(d):
            documento.add_heading(titulo, level=2)
            for t in texto:
                documento.add_paragraph(parrafo(t))
            if tabla:
                _tabla(documento, tabla)
    else:
        for clave, titulo, texto, tabla in contenido_informe(d):
            documento.add_heading(f"{clave.split('.')[-1]}. {titulo}", level=2)
            for t in texto:
                documento.add_paragraph(parrafo(t))
            if tabla:
                _tabla(documento, tabla)
    huecos = bloque_de_firma(documento, d.plan.get('responsables') or [])
    foliar(documento)
    destino.parent.mkdir(parents=True, exist_ok=True)
    documento.save(destino)
    return huecos


# ------------------------------------------------------------------ planos A3 y Gantt (072:RF-155)
def escala_para(extension_m: tuple[float, float]) -> int | None:
    """La menor escala del art. 7.13 (1:25 000, 1:50 000, 1:100 000) con la que el trazo cabe en el A3 apaisado."""
    ancho = A3_MM[0] - 2 * MARGEN_MM
    alto = A3_MM[1] - 2 * MARGEN_MM - ROTULO_MM
    for e in ESCALAS:
        if extension_m[0] * 1000 / e <= ancho and extension_m[1] * 1000 / e <= alto:
            return e
    return None


def plano_a3(destino: Path, obra: Mapping[str, Any], *, empresa: str | None, crs: str | None) -> dict[str, Any]:
    """072:RF-155: el plano de ubicación A3 de un proyecto con su unifilar georreferenciado (arts. 16.2 c y 17.c.06), en
    DXF: marco A3, el trazo de la obra en coordenadas de la red a la escala del art. 7.13, el unifilar (barra de su
    alimentador, la obra y su elemento) y el rótulo. Sin coordenadas o sin CRS no hay plano, y se dice."""
    import ezdxf

    puntos = [tuple(map(float, p[:2])) for p in (obra.get('trazo') or ([obra['utm']] if obra.get('utm') else []))]
    if not puntos:
        return {'plano': None, 'motivo': 'la obra no trae la ubicación de su elemento'}
    if not crs:
        return {'plano': None, 'motivo': 'el perfil no da el CRS de la red'}
    xs, ys = [p[0] for p in puntos], [p[1] for p in puntos]
    escala = escala_para((max(xs) - min(xs), max(ys) - min(ys)))
    if escala is None:
        return {'plano': None, 'motivo': 'el trazo no cabe en A3 ni a 1:100 000'}
    doc = ezdxf.new('R2018', units=4)
    msp = doc.modelspace()
    f = 1000 / escala                                  # mm de papel por metro de terreno
    cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
    ox, oy = A3_MM[0] / 2, MARGEN_MM + ROTULO_MM + (A3_MM[1] - 2 * MARGEN_MM - ROTULO_MM) / 2

    def papel(p: tuple[float, float]) -> tuple[float, float]:
        return ox + (p[0] - cx) * f, oy + (p[1] - cy) * f
    msp.add_lwpolyline([(0, 0), (A3_MM[0], 0), A3_MM, (0, A3_MM[1])], close=True, dxfattribs={'layer': 'MARCO'})
    msp.add_lwpolyline([(MARGEN_MM, MARGEN_MM), (A3_MM[0] - MARGEN_MM, MARGEN_MM),
                        (A3_MM[0] - MARGEN_MM, A3_MM[1] - MARGEN_MM), (MARGEN_MM, A3_MM[1] - MARGEN_MM)], close=True,
                       dxfattribs={'layer': 'MARCO'})
    if len(puntos) > 1:
        msp.add_lwpolyline([papel(p) for p in puntos], dxfattribs={'layer': 'OBRA', 'color': 1})
    else:
        msp.add_circle(papel(puntos[0]), 2.0, dxfattribs={'layer': 'OBRA', 'color': 1})
    # Unifilar: barra del alimentador → obra → elemento, en el rótulo, con las coordenadas de su primer punto.
    y0 = MARGEN_MM + ROTULO_MM / 2
    msp.add_line((MARGEN_MM + 10, y0 + 8), (MARGEN_MM + 10, y0 - 8), dxfattribs={'layer': 'UNIFILAR'})
    msp.add_line((MARGEN_MM + 10, y0), (MARGEN_MM + 60, y0), dxfattribs={'layer': 'UNIFILAR'})
    msp.add_lwpolyline([(MARGEN_MM + 60, y0 - 4), (MARGEN_MM + 70, y0 - 4), (MARGEN_MM + 70, y0 + 4),
                        (MARGEN_MM + 60, y0 + 4)], close=True, dxfattribs={'layer': 'UNIFILAR'})
    textos = [f"{obra.get('alimentador') or ''}", f"{obra['alternativa']} en {obra.get('elemento') or ''}",
              f"Proyecto {obra.get('codigo_proyecto') or obra['codigo']} — {empresa or ''}",
              f'Escala 1:{escala:,} — A3 — {crs}', f'Origen: E {puntos[0][0]:.1f}, N {puntos[0][1]:.1f}']
    for i, t in enumerate(textos):
        msp.add_text(t, dxfattribs={'layer': 'ROTULO', 'height': 3.0}).set_placement(
            (MARGEN_MM + 80, MARGEN_MM + ROTULO_MM - 6 - 7 * i))
    destino.parent.mkdir(parents=True, exist_ok=True)
    doc.saveas(destino)
    return {'plano': destino, 'escala': escala, 'motivo': None}


def plano_pdf(dxf: Path) -> tuple[Path | None, str]:
    """El plano A3 en PDF, a tamaño A3, para integrarlo en el PDF del expediente (art. 19.4): el DXF va aparte como
    fichero electrónico (19.3), pero el PDF integrado debe llevar sus anexos."""
    try:
        import ezdxf
        from ezdxf.addons.drawing import matplotlib as dibujo
    except ImportError as exc:
        return None, f'sin el dibujo de ezdxf ({exc})'
    destino = Path(dxf).with_suffix('.pdf')
    try:
        dibujo.qsave(ezdxf.readfile(dxf).modelspace(), str(destino), size_inches=(A3_MM[0] / 25.4, A3_MM[1] / 25.4),
                     bg='#FFFFFF')
    except Exception as exc:  # noqa: BLE001 - un plano que no se dibuja no tumba el expediente: queda en la lista
        return None, f'{Path(dxf).name}: {exc}'
    return destino, ''


SIN_ACTIVIDADES_GANTT = ('el perfil no da las actividades del cronograma («planificacion.cronograma_actividades»): '
                         'la obra se muestra con su ejecución completa en el año')


def actividades_del_cronograma(actividades: Sequence[Mapping[str, Any]] | None) -> tuple[list[tuple[str, int, int]], str | None]:
    """072:RF-155: las actividades (nombre, mes de inicio, meses) dentro de un año, una tras otra; la obra se ejecuta
    completa en su año (art. 11.6 a), así que no pueden pasar de 12 meses."""
    if not actividades:
        return [('Ejecución completa de la obra', 1, 12)], SIN_ACTIVIDADES_GANTT
    out, mes = [], 1
    for a in actividades:
        meses = int(a.get('meses') or 0)
        if meses <= 0:
            return [('Ejecución completa de la obra', 1, 12)], f"la actividad «{a.get('actividad')}» no tiene meses"
        out.append((str(a.get('actividad')), mes, meses))
        mes += meses
    if mes - 1 > 12:
        return [('Ejecución completa de la obra', 1, 12)], (f'las actividades suman {mes - 1} meses: la obra debe '
                                                            'ejecutarse completa en su año (art. 11.6 a)')
    return out, None


def escribir_gantt(destino: Path, obras: Sequence[Mapping[str, Any]], *, anio_00: int | None,
                   actividades: Sequence[Mapping[str, Any]] | None) -> dict[str, Any]:
    """072:RF-155: el cronograma Gantt de cada proyecto (arts. 16.2 d y 17.c.07), una fila por actividad con sus meses
    marcados en las columnas de su año calendario."""
    from openpyxl import Workbook
    from openpyxl.styles import PatternFill

    acts, motivo = actividades_del_cronograma(actividades)
    libro = Workbook()
    hoja = libro.active
    hoja.title = 'Gantt'
    anios = sorted({int(o['anio']) for o in obras})
    meses = [(a, m) for a in anios for m in range(1, 13)]
    hoja.append(['Proyecto', 'Actividad', 'Año', 'Inicio (mes)', 'Meses',
                 *[f"{(anio_00 + a) if anio_00 is not None else a}-{m:02d}" for a, m in meses]])
    relleno = PatternFill('solid', fgColor='4F81BD')
    for o in obras:
        for nombre, inicio, n in acts:
            fila = [o.get('codigo_proyecto') or o['codigo'], nombre, int(o['anio']), inicio, n]
            fila += ['■' if a == int(o['anio']) and inicio <= m < inicio + n else '' for a, m in meses]
            hoja.append(fila)
            for celda in hoja[hoja.max_row][5:]:
                if celda.value:
                    celda.fill = relleno
    if motivo:
        hoja.append([])
        hoja.append([f'Nota: {motivo}.'])
    destino.parent.mkdir(parents=True, exist_ok=True)
    libro.save(destino)
    return {'gantt': destino, 'motivo': motivo}


# ------------------------------------------------------------------ PDF integrado, índice y chequeo (RF-156, RF-157)
def pdf_integrado(destino: Path, documentos: Sequence[Path], anexos_pdf: Sequence[Path] = (), *,
                  convertir: Callable[[Path], tuple[Path | None, str]] | None = None) -> dict[str, Any]:
    """072:RF-156: un solo PDF con los informes y sus anexos integrados (art. 19.4), en el orden dado. Cada Word se
    convierte con Word (063:RF-42); uno que no se convierta queda fuera y el PDF no se da por completo."""
    from pypdf import PdfWriter

    from .informe_docx import exportar_pdf

    convertir = convertir or exportar_pdf
    escritor, faltan = PdfWriter(), []
    for doc in documentos:
        pdf, motivo = convertir(Path(doc))
        if pdf is None:
            faltan.append(f'{Path(doc).name}: {motivo}')
            continue
        escritor.append(str(pdf))
    for anexo in anexos_pdf:
        escritor.append(str(anexo))
    if not escritor.pages:
        return {'pdf': None, 'paginas': 0, 'faltan': faltan or ['sin documentos que integrar']}
    destino.parent.mkdir(parents=True, exist_ok=True)
    with destino.open('wb') as fh:
        escritor.write(fh)
    return {'pdf': destino, 'paginas': len(escritor.pages), 'faltan': faltan}


def _sha(ruta: Path) -> str:
    return hashlib.sha256(Path(ruta).read_bytes()).hexdigest()


def indice_de_sustento(carpeta: Path, entregable: str, anexos: Mapping[str, Sequence[Path]]) -> dict[str, Any]:
    """072:RF-156: la relación de la información de sustento (arts. 10 c y 17 c): por literal, sus ficheros con su
    huella; un literal sin fichero queda con «falta»."""
    filas = []
    for numeral, titulo, clave in SUSTENTO[entregable]:
        ficheros = [Path(p) for p in anexos.get(clave) or [] if Path(p).is_file()]
        filas.append({'numeral': numeral, 'titulo': titulo,
                      'ficheros': [{'fichero': p.relative_to(carpeta).as_posix() if p.is_relative_to(carpeta)
                                    else p.name, 'sha256': _sha(p)} for p in ficheros],
                      'falta': not ficheros})
    indice = {'entregable': entregable, 'sustento': filas}
    # 001:RF-5: todo JSON se publica de forma atómica (un expediente a medio escribir no debe parecer completo).
    publicar_duradero(carpeta / f'indice_sustento_{entregable}.json', json.dumps(indice, ensure_ascii=False, indent=1))
    return indice


def plazo_de_entrega(plazo: Mapping[str, Any] | None, hoy: date) -> dict[str, Any]:
    """072:RF-157: la fecha de entrega del cronograma de Osinergmin (art. 20.1) con su fuente, los días que quedan y si
    está vencida. Sin la fecha, no se supone: se dice de dónde debe venir."""
    if not plazo or not plazo.get('fecha'):
        return {'fecha': None, 'vencido': None, 'dias': None,
                'motivo': 'sin la fecha de entrega del cronograma de Osinergmin («planificacion.plazo_entrega»: fecha '
                          'y fuente)'}
    fecha = date.fromisoformat(str(plazo['fecha']))
    dias = (fecha - hoy).days
    return {'fecha': fecha.isoformat(), 'fuente': plazo.get('fuente'), 'dias': dias, 'vencido': dias < 0,
            'motivo': None}


def comprobar_expediente(entregable: str, hechos: Mapping[str, Any], indice: Mapping[str, Any],
                         plazo: Mapping[str, Any]) -> list[dict[str, Any]]:
    """072:RF-157: la lista de chequeo de los arts. 10 (o 17), 19 y 20 antes de entregar (art. 19.5: lo que no se
    presente como se indica se da por no presentado). Cada punto, con «cumple» y lo que falta."""
    letra = '10' if entregable == LARGO_PLAZO else '17'
    puntos = [(f'{letra}.a', 'Resumen ejecutivo', bool(hechos.get('resumen')), 'no se generó'),
              (f'{letra}.b', 'Informe con todos los epígrafes', bool(hechos.get('informe')), 'no se generó'),
              ('19.2', 'Informes foliados', bool(hechos.get('foliado')), 'sin foliar'),
              ('19.2', 'Sello y firma de los responsables', not hechos.get('sin_firma'),
               'faltan los responsables en el perfil'),
              ('19.3', 'Formatos en hoja de cálculo', bool(hechos.get('formatos')), 'sin el libro de formatos'),
              ('19.4', 'PDF con los anexos integrados', bool(hechos.get('pdf')) and not hechos.get('pdf_faltan'),
               '; '.join(hechos.get('pdf_faltan') or ['no se generó el PDF'])),
              ('20.1', 'Dentro del plazo de Osinergmin', plazo.get('vencido') is False,
               plazo.get('motivo') or ('plazo vencido' if plazo.get('vencido') else ''))]
    puntos += [(s['numeral'], s['titulo'], not s['falta'], 'sin fichero de sustento') for s in indice['sustento']]
    return [{'numeral': n, 'punto': t, 'cumple': c, 'falta': None if c else m} for n, t, c, m in puntos]


def _anexos_calculados(carpeta: Path, d: DatosExpediente, sufijo: str) -> dict[str, list[Path]]:
    """Arts. 10 c) y 17 c): los anexos de sustento que ya están calculados en el estudio, cada uno en su fichero. Sin
    contenido no se escribe el fichero: el índice lo da entonces por faltante (antes el sustento era solo el libro de
    formatos y el JSON del informe, y nada decía qué anexo faltaba)."""
    carpeta = carpeta / 'sustento'
    hasta = 7 if d.entregable == PIDE else None
    obras = [o for o in d.obras if hasta is None or int(o['anio']) <= hasta]
    claves_obra = ('codigo', 'codigo_proyecto', 'anio', 'alimentador', 'sistema', 'elemento', 'alternativa', 'rubro',
                   'causa', 'motivo', 'usuarios', 'km', 'kva_sed', 'km_bt', 'metrado_motivos', 'kw_nuevos', 'ci',
                   'indicadores', 'densidad', 'ambito', 'empresa_modelo', 'descartada')
    contenido: dict[str, Any] = {
        'alternativas': [{k: o.get(k) for k in claves_obra} for o in obras],
        'evaluacion_tecnica': [f for f in d.propuesta.get('evaluacion_tecnica') or []
                               if hasta is None or f['anio'] <= max(hasta, 4)],
        # El desglose por componente con los ítems A a I es la estructura del VNR, no el costeo por armados del 17.c.04
        # (pide el metrado por armado de cada obra): va como anexo aparte para que el índice no dé el 17.c.04 por hecho.
        'desglose_costos': [{'codigo': o['codigo'], 'desglose': o.get('desglose'),
                              'items_por_componente': o.get('items_por_componente')} for o in obras
                             if o.get('items_por_componente')],
        'costos_oym': [{'codigo': o['codigo'], **(o.get('coym_por_actividades') or {})} for o in obras
                       if (o.get('coym_por_actividades') or {}).get('actividades')],
        # 072:RF-166, RF-169: con los estudios de cada año (contingencia, protección y confiabilidad) y el estado y la
        # antigüedad de las instalaciones.
        'diagnostico': {'anios': list(d.anios), 'interrupciones': d.interrupciones, 'estudios': d.estudios,
                        'instalaciones': d.instalaciones} if d.anios else None,
        'mercado': list(d.formatos.get('F01 Proyección') or []),
    }
    # 072:RF-164, RF-165, RF-168: cada uno, otro fichero del mismo anexo: los resultados por barra y por elemento de las
    # alternativas (17 c.3), la información comercial de la red cargada (10 c.2) y el costeo por armados (17 c.4).
    otros = {'evaluacion_tecnica': ('resultados_por_barra', list(d.resultados_alternativas)),
             'mercado': ('informacion_comercial', {k: v for k, v in (d.mercado or {}).items() if k != 'registros'}
                         if d.mercado else None),
             # Solo con alguna obra metrada por armados: una lista de alternativas todas sin partidas no es el costeo
             # del 17 c.4 y el índice debe seguir diciendo que falta.
             'costos_inversion': ('costeo_por_armados', list(d.costeo_armados)
                                  if d.entregable == PIDE and any(c.get('partidas') for c in d.costeo_armados)
                                  else None)}
    out: dict[str, list[Path]] = {}
    for clave, valor in contenido.items():
        if not valor:
            continue
        ruta = carpeta / f'{clave}_{sufijo}.json'
        ruta.parent.mkdir(parents=True, exist_ok=True)
        publicar_duradero(ruta, json.dumps(valor, ensure_ascii=False, indent=1, default=str))
        out[clave] = [ruta]
    for clave, (nombre, valor) in otros.items():
        if not valor:
            continue
        ruta = carpeta / f'{nombre}_{sufijo}.json'
        ruta.parent.mkdir(parents=True, exist_ok=True)
        publicar_duradero(ruta, json.dumps(valor, ensure_ascii=False, indent=1, default=str))
        out.setdefault(clave, []).append(ruta)
    # 10.c.03: las cuadrículas de densidad de cada año en GeoJSON, ya calculadas por quien llama (072:RF-151).
    for anio, gj in sorted(((d.densidad or {}).get('geojson') or {}).items()):
        ruta = carpeta / f'densidad_anio_{int(anio):02d}_{sufijo}.geojson'
        ruta.parent.mkdir(parents=True, exist_ok=True)
        publicar_duradero(ruta, json.dumps(gj, ensure_ascii=False))
        out.setdefault('densidad', []).append(ruta)
    return out


def _redaccion(redactor: Callable[[str], str | None] | None, redactado_por: Mapping[str, Any] | None
               ) -> dict[str, Any]:
    """072:RF-187, RF-188: el redactor de párrafos del expediente y su traza: qué modelo redactó, cuántos párrafos
    redactó y cuántos quedaron con la plantilla y por qué. Sin redactor, la plantilla y la traza que lo dice."""
    traza: dict[str, Any] = {**dict(redactado_por or {}), 'redactados': 0, 'plantilla': 0, 'motivos': {}}
    if redactor is None:
        traza.setdefault('modelo', None)
        return {'parrafo': None, 'traza': traza}
    from ..aplicacion.asistente.lenguaje_en_uso import redactar_parrafo

    def parrafo(texto: str) -> str:
        try:
            salida, motivo = redactar_parrafo(texto, redactor)
        except (OSError, ValueError) as exc:          # un fallo del modelo no tumba el expediente: queda la plantilla
            salida, motivo = texto, f'el modelo falló: {exc}'
        if motivo is None:
            traza['redactados'] += 1
        else:
            traza['plantilla'] += 1
            traza['motivos'][motivo] = traza['motivos'].get(motivo, 0) + 1
        return salida
    return {'parrafo': parrafo, 'traza': traza}


def emitir_expediente(carpeta: Path, d: DatosExpediente, *, sufijo: str, crs: str | None = None,
                      libro_formatos: Path | None = None, anexos: Mapping[str, Sequence[Path]] | None = None,
                      hoy: date | None = None, convertir: Callable[[Path], tuple[Path | None, str]] | None = None,
                      redactor: Callable[[str], str | None] | None = None, redactado_por: Mapping[str, Any] | None = None
                      ) -> dict[str, Any]:
    """072:RF-154 a RF-157: el expediente de un entregable en ``carpeta``: resumen ejecutivo e informe foliados y
    firmados, planos A3 y Gantt de cada proyecto, el índice de sustento, el PDF integrado y su lista de chequeo."""
    carpeta = Path(carpeta)
    carpeta.mkdir(parents=True, exist_ok=True)
    anexos = {k: list(v) for k, v in (anexos or {}).items()}
    for clave, rutas in _anexos_calculados(carpeta, d, sufijo).items():
        anexos.setdefault(clave, []).extend(rutas)
    resumen = carpeta / f'resumen_ejecutivo_{d.entregable}_{sufijo}.docx'
    informe = carpeta / f'informe_{d.entregable}_{sufijo}.docx'
    redaccion = _redaccion(redactor, redactado_por)
    huecos = (escribir_documento(resumen, d, resumen=True, parrafo=redaccion['parrafo'])
              + escribir_documento(informe, d, resumen=False, parrafo=redaccion['parrafo']))
    avisos: list[str] = []
    if libro_formatos is not None:
        anexos.setdefault('formatos', []).append(libro_formatos)
    proyectos = _cartera(d, 7 if d.entregable == PIDE else None)
    if d.entregable == PIDE:
        for o in proyectos:
            r = plano_a3(carpeta / 'planos' / f"plano_{o.get('codigo_proyecto') or o['codigo']}.dxf", o,
                         empresa=d.empresa, crs=crs)
            if r['plano'] is not None:
                anexos.setdefault('planos', []).append(r['plano'])
            else:
                avisos.append(f"{o['codigo']}: sin plano A3 ({r['motivo']})")
        if proyectos:
            g = escribir_gantt(carpeta / f'gantt_{sufijo}.xlsx', proyectos, anio_00=d.anio_base,
                               actividades=d.plan.get('cronograma_actividades'))
            anexos.setdefault('gantt', []).append(g['gantt'])
            if g['motivo']:
                avisos.append(f"Gantt: {g['motivo']}")
    indice = indice_de_sustento(carpeta, d.entregable, anexos)
    anexos_pdf = []
    for dxf in anexos.get('planos') or []:
        pdf_plano, motivo = plano_pdf(Path(dxf))
        if pdf_plano is None:
            avisos.append(f'Plano en PDF: {motivo}')
        else:
            anexos_pdf.append(pdf_plano)
    pdf = pdf_integrado(carpeta / f'expediente_{d.entregable}_{sufijo}.pdf', [resumen, informe], anexos_pdf,
                        convertir=convertir)
    plazo = plazo_de_entrega(d.plan.get('plazo_entrega'), hoy or date.today())
    chequeo = comprobar_expediente(d.entregable, {'resumen': resumen.is_file(), 'informe': informe.is_file(),
                                                  'foliado': True, 'sin_firma': bool(huecos),
                                                  'formatos': libro_formatos is not None, 'pdf': pdf['pdf'],
                                                  'pdf_faltan': pdf['faltan']}, indice, plazo)
    publicar_duradero(carpeta / f'chequeo_{d.entregable}_{sufijo}.json', json.dumps(chequeo, ensure_ascii=False, indent=1))
    return {'resumen': resumen.name, 'informe': informe.name, 'pdf': pdf['pdf'].name if pdf['pdf'] else None,
            'indice': indice, 'plazo': plazo, 'chequeo': chequeo, 'avisos': avisos + huecos,
            'completo': all(c['cumple'] for c in chequeo), 'redaccion': redaccion['traza']}

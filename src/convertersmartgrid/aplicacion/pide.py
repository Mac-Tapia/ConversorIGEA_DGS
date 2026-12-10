"""Metodología del PIDE sobre la red calibrada (spec 024, T13; RF-49 a RF-53, RF-60 a RF-63).

Sigue la «Norma Criterios y Metodología de Planificación para la Elaboración del Plan de
Inversión en Distribución Eléctrica (PIDE)», prepublicada con la RM 428-2017-MEM/DM, en su
orden: análisis del mercado (art. 7), diagnóstico de lo existente (art. 8), formulación de
alternativas (art. 9 y 12) y resultados en sus formatos (art. 18). La evaluación económica
y la priorización (art. 14 y 15) están en ``pide_economia``.

Puro: recibe la lectura del flujo de DIgSILENT (la de ``tools/digital_twin_snapshot_pf.py``)
y los parámetros del perfil; no supone ninguna tasa ni tolerancia que el perfil no dé.
"""
from __future__ import annotations

from ..dominio.runtime_paths import staging_publicacion

import math
import hashlib
import json
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

#: Tabla N.º 2 de la norma: zona por densidad de carga (MW/km²), de mayor a menor.
RANGOS_DENSIDAD = (('Muy Alta', 4.00, 'Rojo'), ('Alta 1', 2.50, 'Anaranjado'),
                   ('Alta 2', 1.50, 'Azul'), ('Media', 0.25, 'Verde'), ('Baja', 0.0, 'Amarillo'))

#: Color de la Tabla N.º 2 → color del dibujo (RGB) y color AutoCAD (índice ACI).
COLORES = {'Rojo': ('#d62728', 1), 'Anaranjado': ('#ff7f0e', 30), 'Azul': ('#1f77b4', 5), 'Verde': ('#2ca02c', 3),
           'Amarillo': ('#ffdd57', 2)}

#: Lados de cuadrícula del art. 7.11, en metros.
LADOS_CUADRICULA = (1000, 500, 250)

#: Rubros del art. 9.3 y 12.4.
RUBROS = ('ampliacion_reforzamiento', 'mejoramiento', 'remodelacion', 'innovacion_eficiencia',
          'seguridad')

#: Alternativa del PIDE → rubro (art. 12.4: bancos y reguladores son mejoramiento de la
#: calidad de producto; el resto amplía o refuerza la red).
RUBRO_DE_ALTERNATIVA = {'bancos': 'mejoramiento', 'reguladores': 'mejoramiento',
                        'cambio_seccion': 'ampliacion_reforzamiento',
                        'nueva_terna': 'ampliacion_reforzamiento',
                        'refuerzo_red': 'ampliacion_reforzamiento',
                        'nueva_sed': 'ampliacion_reforzamiento',
                        'nuevo_alimentador': 'ampliacion_reforzamiento',
                        'nueva_set': 'ampliacion_reforzamiento',
                        # 072:RF-116 a RF-119: los rubros b) a e) del art. 12.4 de la Norma Criterios y Metodología …
                        # del PIDE (prepublicada), Anexo, que el diagnóstico de flujo no genera (pide_rubros).
                        'reconectador': 'mejoramiento', 'seccionalizador': 'mejoramiento',
                        'seccionador_bajo_carga': 'mejoramiento',
                        'enlace_alimentadores': 'seguridad', 'seguridad_electrica': 'seguridad',
                        'remodelacion': 'remodelacion',
                        'ahorro_energetico': 'innovacion_eficiencia', 'innovacion_tecnologica': 'innovacion_eficiencia',
                        'eficiencia': 'innovacion_eficiencia'}

#: Carácter de cada alternativa (art. 12): general, lo pequeño o repetitivo; específico, lo
#: de gran envergadura como el reforzamiento de alimentadores.
CARACTER_DE_ALTERNATIVA = {'bancos': 'general', 'reguladores': 'general', 'nueva_sed': 'general',
                           'cambio_seccion': 'especifico', 'nueva_terna': 'especifico',
                           'refuerzo_red': 'especifico', 'nuevo_alimentador': 'especifico',
                           'nueva_set': 'especifico',
                           # Los equipos de protección y maniobra se repiten por alimentador; un enlace, una remodelación
                           # o un proyecto de la empresa se formula uno a uno.
                           'reconectador': 'general', 'seccionalizador': 'general', 'seccionador_bajo_carga': 'general',
                           'seguridad_electrica': 'general', 'enlace_alimentadores': 'especifico',
                           'remodelacion': 'especifico', 'ahorro_energetico': 'especifico',
                           'innovacion_tecnologica': 'especifico', 'eficiencia': 'especifico'}

#: Causa del diagnóstico → alternativas que la resuelven, de menor a mayor intervención.
ALTERNATIVAS_POR_CAUSA = {
    'caida_de_tension': ('bancos', 'reguladores', 'cambio_seccion', 'nueva_terna', 'nuevo_alimentador'),
    'factor_de_potencia': ('bancos',),
    'conductor_insuficiente': ('cambio_seccion', 'nueva_terna', 'nuevo_alimentador'),
    'transformador_sobrecargado': ('nueva_sed',),
    'isla_sin_fuente': ('refuerzo_red',),
    'perdidas_sobre_reconocidas': ('bancos', 'cambio_seccion'),
    'sobretension': ('reguladores',),
    'cabecera_sobrecargada': ('nuevo_alimentador', 'nueva_set'),
}


class PideError(ValueError):
    """Falta un dato que la norma pide y el perfil no da: se dice cuál, no se supone."""


def leer_json_con_huella(referencia: Mapping[str, Any], nombre: str) -> dict:
    """072:RF-24/28 — lee el mismo artefacto que se aceptó, nunca un JSON cambiado."""
    try:
        ruta = Path(referencia['ruta'])
        raw = ruta.read_bytes()
        if not re.fullmatch('[0-9a-f]{64}', referencia['sha256']) or hashlib.sha256(raw).hexdigest() != referencia['sha256']:
            raise PideError(f'{nombre}: la huella no coincide con el archivo')
        resultado = json.loads(raw)
        if not isinstance(resultado, dict):
            raise PideError(f'{nombre}: se espera un objeto JSON')
        return resultado
    except (KeyError, OSError, TypeError, ValueError) as exc:
        raise PideError(f'{nombre}: {exc}') from exc


def leer_proyeccion_anual(plan: Mapping[str, Any]) -> dict:
    """072:RF-24 — materialización anual aceptada, sin extrapolar el horizonte de 089.

    La evaluación externa identifica modelo, dataset y horizonte anual. Este
    consumidor comprueba su identidad; no decide ni inventa la aceptación científica.
    P/Q son demandas absolutas por carga, en kW/kvar, para su escenario anual.
    """
    try:
        corto, fin = plan['corto_plazo']['anio'], plan['anio_fin']
        if type(corto) is not int or type(fin) is not int or corto < 4 or fin <= corto:
            raise PideError('el horizonte anual debe continuar el corto plazo desde el año cuatro o posterior')
        datos = leer_json_con_huella(plan['proyeccion_anual'], 'proyección anual')
        evaluacion = leer_json_con_huella(datos['evaluacion'], 'evaluación anual')
        if evaluacion.get('estado') != 'aceptado' or evaluacion.get('uso') != 'planeamiento_anual':
            raise PideError('falta una evaluación aceptada para planeamiento anual')
        if datos['proyecto'] != plan['project'] or not isinstance(datos['modelo'], str) or not datos['modelo'].strip():
            raise PideError('la proyección no identifica este proyecto y modelo')
        if evaluacion.get('modelo') != datos['modelo'] or evaluacion.get('dataset_sha256') != datos['dataset_sha256']:
            raise PideError('modelo o dataset distinto del evaluado')
        if not re.fullmatch('[0-9a-f]{64}', datos['dataset_sha256']):
            raise PideError('falta la huella del dataset de la proyección')
        if type(evaluacion.get('horizonte_anios')) is not int or evaluacion['horizonte_anios'] < fin:
            raise PideError('la evaluación no cubre el horizonte anual solicitado')
        if type(datos.get('anio_base')) is not int or datos['anio_base'] < 1:
            raise PideError('falta el año base calendario de la proyección')
        if datos['anio_base'] != plan['corto_plazo']['anio_base'] or evaluacion.get('anio_base') != datos['anio_base']:
            raise PideError('el año base no coincide con el corto plazo y la evaluación anual')
        por_anio = {a: {} for a in range(corto + 1, fin + 1)}
        for fila in datos['filas']:
            anio, carga = fila['anio'], fila['carga']
            if type(anio) is not int or anio not in por_anio or not str(carga).strip() or carga in por_anio[anio]:
                raise PideError('año, identidad de carga o fila anual duplicada no válidos')
            if fila['alimentador'] not in plan['feeders'] or fila['clase'] not in ('cliente', 'escaladas') or not str(fila['objetivo']).strip():
                raise PideError('la fila anual no identifica alimentador, clase y objetivo de 089/031')
            if any(type(fila[k]) not in (int, float) or not math.isfinite(fila[k]) for k in ('p_kw', 'q_kvar')) or fila['p_kw'] < 0:
                raise PideError(f'demanda anual no finita o negativa en {carga}')
            if 'fases' in fila:
                fases = fila['fases']
                if not isinstance(fases, dict) or set(fases) != set('rst'):
                    raise PideError(f'falta P/Q explícita de cada fase r/s/t en {carga}')
                if any(type(fases[f][k]) not in (int, float) or not math.isfinite(fases[f][k])
                       or (k == 'p_kw' and fases[f][k] < 0) for f in 'rst' for k in ('p_kw', 'q_kvar')):
                    raise PideError(f'demanda por fase no finita o negativa en {carga}')
                if any(not math.isclose(sum(fases[f][k] for f in 'rst'), fila[k], abs_tol=1e-6, rel_tol=1e-6)
                       for k in ('p_kw', 'q_kvar')):
                    raise PideError(f'la suma por fase no coincide con P/Q total en {carga}')
            por_anio[anio][carga] = dict(fila)
        if any(not filas for filas in por_anio.values()):
            raise PideError('falta demanda para algún año del horizonte')
        return {**datos, 'por_anio': por_anio}
    except (KeyError, TypeError) as exc:
        raise PideError(f'falta un dato del contrato anual: {exc}') from exc


# ------------------------------------------------------------------ mercado (art. 7)
def tasa_de_crecimiento(historico: Sequence[float]) -> float:
    """Tasa media anual compuesta de una serie histórica (art. 7.3), sin años nulos."""
    serie = [float(x) for x in historico if x is not None and float(x) > 0]
    if len(serie) < 2:
        raise PideError('hacen falta al menos dos años con demanda para estimar el crecimiento')
    return (serie[-1] / serie[0]) ** (1 / (len(serie) - 1)) - 1


def proyectar(base: float, tasa: float, horizonte: int = 20) -> list[float]:
    """Valor del año 00 al ``horizonte`` con la tasa anual compuesta (art. 7.4, 7.8)."""
    return [base * (1 + tasa) ** t for t in range(horizonte + 1)]


def zona_de_densidad(mw_km2: float) -> tuple[str, str]:
    """Zona y color de la Tabla N.º 2."""
    for zona, minimo, color in RANGOS_DENSIDAD:
        if mw_km2 >= minimo:
            return zona, color
    return RANGOS_DENSIDAD[-1][0], RANGOS_DENSIDAD[-1][2]


def cuadriculas(puntos: Iterable[tuple[float, float, float, bool]], lado_m: int) -> dict[tuple[int, int], dict]:
    """Densidad de carga por cuadrícula UTM alineada a múltiplos del lado (art. 7.9 a 7.11).

    ``puntos``: (este, norte, kW, concentrada). Cada celda da la demanda total y la de
    cargas concentradas en MW, su densidad y su zona.
    """
    if lado_m not in LADOS_CUADRICULA:
        raise PideError(f'la norma usa cuadrículas de {LADOS_CUADRICULA} m, no de {lado_m}')
    celdas: dict[tuple[int, int], dict] = {}
    area_km2 = (lado_m / 1000) ** 2
    for este, norte, kw, concentrada in puntos:
        clave = (math.floor(este / lado_m) * lado_m, math.floor(norte / lado_m) * lado_m)
        c = celdas.setdefault(clave, {'mw': 0.0, 'mw_concentradas': 0.0})
        c['mw'] += kw / 1000
        if concentrada:
            c['mw_concentradas'] += kw / 1000
    for c in celdas.values():
        c['densidad_mw_km2'] = c['mw'] / area_km2
        c['zona'], c['color'] = zona_de_densidad(c['densidad_mw_km2'])
    return celdas


# ------------------------------------------------------------------ diagnóstico (art. 8)
@dataclass(frozen=True)
class Problema:
    """Una condición inadecuada de operación (art. 8.5), con su ubicación y su causa."""

    tipo: str            # tension | cargabilidad | transformador | isla | perdidas
    elemento: str
    valor: float | None
    limite: float | None
    causa: str
    evidencia: str
    anio: int = 0        # primer año del horizonte en que incumple (RF-51)


def _nombre(ident: str, barras: Mapping[str, Mapping]) -> str:
    return str((barras.get(ident) or {}).get('nombre') or ident.rsplit('\\', 1)[-1])


def diagnosticar(lectura: Mapping[str, Any], *, tension_min_pu: float, tension_max_pu: float,
                 cargabilidad_max_pct: float, transformador_max_pct: float | None,
                 perdidas_reconocidas_pct: float | None = None,
                 fp_minimo: float | None = None) -> list[Problema]:
    """Diagnóstico de la red con lo que dio el flujo (RF-49, RF-50, RF-61).

    La causa sale de la evidencia del flujo: una barra de media tensión baja con el
    factor de potencia de cabecera bajo es compensación reactiva; sin eso, caída de
    tensión en el alimentador; una de baja tensión con su transformador sobre el umbral,
    el transformador; una línea sobre su capacidad, el conductor.
    """
    flujo = lectura.get('flujo') or {}
    topo = lectura.get('topologia') or {}
    barras = topo.get('barras') or {}
    tensiones = (flujo.get('tensiones') or {}).get('valores') or {}
    carga = (flujo.get('cargabilidad') or {}).get('valores') or {}
    fp_cab = (flujo.get('balance') or {}).get('fp_cabeceras') or {}
    fp_bajo = fp_minimo is not None and any(v is not None and v < fp_minimo for v in fp_cab.values())
    trafos_sobre = {k for k, v in (carga.get('transformadores') or {}).items()
                    if transformador_max_pct is not None and v > transformador_max_pct}
    problemas: list[Problema] = []
    for ident, v in sorted(tensiones.items()):
        kv = (barras.get(ident) or {}).get('kv')
        if kv is not None and kv < 1.0:
            # 042:RF-155: la tensión se juzga solo en las barras de media; la de baja de una SED no es problema ni pide
            # obra (usuario, 2026-12-10). Su transformador sobrecargado ya sale aparte, por su cargabilidad.
            continue
        nombre = _nombre(ident, barras)
        if v < tension_min_pu:
            if fp_bajo:
                causa, evidencia = 'factor_de_potencia', f'FP de cabecera bajo: {fp_cab}'
            else:
                causa, evidencia = 'caida_de_tension', 'caída a lo largo del alimentador'
            problemas.append(Problema('tension', nombre, v, tension_min_pu, causa, evidencia))
        elif v > tension_max_pu:
            problemas.append(Problema('tension', nombre, v, tension_max_pu, 'sobretension',
                                      'tensión sobre la banda de la norma'))
    for ident, pct in sorted((carga.get('lineas') or {}).items()):
        if pct > cargabilidad_max_pct:
            problemas.append(Problema('cargabilidad', ident.rsplit('\\', 1)[-1], pct,
                                      cargabilidad_max_pct, 'conductor_insuficiente',
                                      'corriente sobre la capacidad del conductor'))
    for ident in sorted(trafos_sobre):
        pct = carga['transformadores'][ident]
        problemas.append(Problema('transformador', ident.rsplit('\\', 1)[-1], pct,
                                  transformador_max_pct, 'transformador_sobrecargado',
                                  'máxima sobre el umbral de la NTP 370.400'))
    sin = (flujo.get('tensiones') or {}).get('sin_tension') or []
    if sin:
        problemas.append(Problema('isla', f'{len(sin)} barras', 0.0, None, 'isla_sin_fuente',
                                  'barras sin tensión: islas sin fuente'))
    perdidas = (flujo.get('perdidas') or {}).get('valores') or {}
    cabeceras = ((flujo.get('balance') or {}).get('valores') or {}).get('cabeceras') or {}
    entrada = sum(v for v in cabeceras.values() if v is not None)
    if perdidas_reconocidas_pct is not None and entrada > 0 and perdidas.get('total') is not None:
        pct = 100 * perdidas['total'] / entrada
        if pct > perdidas_reconocidas_pct:
            problemas.append(Problema('perdidas', 'red', pct, perdidas_reconocidas_pct,
                                      'perdidas_sobre_reconocidas',
                                      'pérdidas técnicas sobre las reconocidas en el VAD'))
    return problemas


def ampacidad_a_temperatura(inom_a: float, *, t_conductor_max_c: float, t_ambiente_ref_c: float,
                            t_ambiente_c: float) -> float:
    """042:RF-158: la corriente admisible de un conductor a otra temperatura ambiente. La ficha da ``inom_a`` con
    ``t_ambiente_ref_c`` y el conductor llega a ``t_conductor_max_c``; con el calor que se disipa proporcional a la
    diferencia de temperaturas (I²R = h·ΔT), I(Ta) = I_ref · √((Tmax − Ta) / (Tmax − Ta_ref))."""
    if not t_conductor_max_c > t_ambiente_ref_c:
        raise PideError(f'la temperatura máxima del conductor ({t_conductor_max_c} °C) tiene que pasar la ambiente de '
                        f'referencia ({t_ambiente_ref_c} °C)')
    if t_ambiente_c >= t_conductor_max_c:
        return 0.0
    return float(inom_a) * math.sqrt((t_conductor_max_c - t_ambiente_c) / (t_conductor_max_c - t_ambiente_ref_c))


#: 042:RF-158: el sentido de cada indicador: en la tensión baja, cuanto más alto mejor; en lo demás, más bajo.
_MAYOR_ES_MEJOR = {'tension'}


def mejora_por_alternativa(sin: Iterable[Problema], con: Iterable[Problema]) -> dict[str, Any]:
    """042:RF-158: qué problemas resuelve una alternativa (los que estaban sin ella y ya no con ella), cuáles quedan,
    cuáles aparecen, y por tipo el peor valor antes y después con la mejora en su sentido (positiva, mejor)."""
    def clave(p):
        return (p.tipo, p.elemento, p.causa)

    antes, despues = {clave(p): p for p in sin}, {clave(p): p for p in con}
    indicadores = {}
    for tipo in sorted({p.tipo for p in [*antes.values(), *despues.values()]}):
        a = [p.valor for p in antes.values() if p.tipo == tipo and p.valor is not None]
        d = [p.valor for p in despues.values() if p.tipo == tipo and p.valor is not None]
        peor = max if tipo not in _MAYOR_ES_MEJOR else min
        va, vd = (peor(a) if a else None), (peor(d) if d else None)
        mejora = None
        if va is not None:
            # Resuelto del todo: la mejora es hasta el límite del peor de antes.
            ref = vd if vd is not None else next(p.limite for p in antes.values() if p.tipo == tipo and p.valor == va)
            if ref is not None:
                mejora = round((ref - va) if tipo in _MAYOR_ES_MEJOR else (va - ref), 6)
        indicadores[tipo] = {'antes': va, 'despues': vd, 'mejora': mejora}
    fmt = lambda k: f'{k[0]} en {k[1]}'  # noqa: E731
    return {'resuelve': [fmt(k) for k in sorted(set(antes) - set(despues))],
            'quedan': [fmt(k) for k in sorted(set(antes) & set(despues))],
            'nuevos': [fmt(k) for k in sorted(set(despues) - set(antes))], 'indicadores': indicadores}


def anio_de_incumplimiento(valor: float, limite: float, tipo: str, tasa: float,
                           horizonte: int = 20) -> int | None:
    """Primer año en que incumple con la demanda creciendo a ``tasa`` (RF-51).

    Aproximación de planificación: la caída de tensión (1 − V) y la cargabilidad crecen
    con la carga. Cada año candidato se confirma en DIgSILENT (RF-53, ``tools/pide_pf.py``).
    """
    for t in range(horizonte + 1):
        f = (1 + tasa) ** t
        if tipo == 'tension':
            if 1 - (1 - valor) * f < limite:
                return t
        elif valor * f > limite:
            return t
    return None


def problemas_futuros(lectura: Mapping[str, Any], *, tasa: float, horizonte: int,
                      tension_min_pu: float, cargabilidad_max_pct: float,
                      transformador_max_pct: float | None) -> list[Problema]:
    """Lo que hoy cumple y deja de cumplir dentro del horizonte, con su año (RF-51)."""
    flujo = lectura.get('flujo') or {}
    barras = (lectura.get('topologia') or {}).get('barras') or {}
    out = []
    for ident, v in sorted(((flujo.get('tensiones') or {}).get('valores') or {}).items()):
        if v >= tension_min_pu:
            t = anio_de_incumplimiento(v, tension_min_pu, 'tension', tasa, horizonte)
            if t is not None:
                out.append(Problema('tension', _nombre(ident, barras), v, tension_min_pu,
                                    'caida_de_tension', f'deja de cumplir en el año {t:02d}', t))
    carga = (flujo.get('cargabilidad') or {}).get('valores') or {}
    for grupo, limite, tipo, causa in (('lineas', cargabilidad_max_pct, 'cargabilidad', 'conductor_insuficiente'),
                                       ('transformadores', transformador_max_pct, 'transformador',
                                        'transformador_sobrecargado')):
        if limite is None:
            continue
        for ident, pct in sorted((carga.get(grupo) or {}).items()):
            if pct <= limite:
                t = anio_de_incumplimiento(pct, limite, 'carga', tasa, horizonte)
                if t is not None:
                    out.append(Problema(tipo, ident.rsplit('\\', 1)[-1], pct, limite, causa,
                                        f'deja de cumplir en el año {t:02d}', t))
    return out


# ------------------------------------------------------------------ plan por etapas (RF-52)
@dataclass
class ObraPropuesta:
    anio: int
    alternativa: str
    rubro: str
    elemento: str
    causa: str
    problemas: list[str] = field(default_factory=list)


def plan_por_etapas(problemas: Iterable[Problema], *, anios_pide: Sequence[int],
                    costo_relativo: Mapping[str, float] | None = None,
                    vetadas: Iterable[str] = ()) -> list[ObraPropuesta]:
    """Una obra por causa y elemento, en el año en que hace falta (RF-52).

    Entre las alternativas que resuelven la causa se toma la de menor costo relativo
    (del libro CAPEX, ``pide_economia``) y, sin costos, la de menor intervención. Una obra
    no se adelanta: va en el año de su primer incumplimiento; uno anterior al periodo de
    fijación entra en su primer año (las de hoy, en el año 04). Las caídas de tensión del
    mismo alimentador se resuelven con una sola obra.

    ``vetadas``: alternativas que no valen aquí, como el banco que el valle no admite (073:RF-28);
    si la causa no tiene otra, se queda con la suya, para que quien llama la descarte con su motivo.
    """
    obras: dict[tuple[str, str], ObraPropuesta] = {}
    primero = min(anios_pide) if anios_pide else 0
    vetadas = set(vetadas)
    for p in sorted(problemas, key=lambda x: (x.anio, x.causa, x.elemento)):
        candidatas = ALTERNATIVAS_POR_CAUSA.get(p.causa)
        if not candidatas:
            continue
        candidatas = tuple(a for a in candidatas if a not in vetadas) or candidatas
        if costo_relativo:
            alternativa = min(candidatas, key=lambda a: (costo_relativo.get(a, math.inf), candidatas.index(a)))
        else:
            alternativa = candidatas[0]
        clave = (p.causa, p.elemento if p.tipo != 'tension' else alternativa)
        anio = max(p.anio, primero)
        if clave in obras:
            obras[clave].anio = min(obras[clave].anio, anio)
            obras[clave].problemas.append(f'{p.elemento}: {p.evidencia}')
            continue
        obras[clave] = ObraPropuesta(anio, alternativa, RUBRO_DE_ALTERNATIVA[alternativa],
                                     p.elemento, p.causa, [f'{p.elemento}: {p.evidencia}'])
    return sorted(obras.values(), key=lambda o: (o.anio, o.rubro, o.alternativa, o.elemento))


# ------------------------------------------------------------------ formatos (art. 18)
#: Encabezados de los formatos del anexo de la norma (RF-63).
FORMATOS: dict[str, tuple[str, ...]] = {
    'F01 Proyección': ('Sistema', 'Año', 'Energía MT MW.h', 'Demanda MT MW', 'Tasa %'),
    'F02 Metrados': ('Sistema', 'Nivel', 'Elemento', 'Unidad', 'Cantidad'),
    'F03 Tensión MT': ('Centro de transformación', 'Alimentador', 'Nivel kV', 'Demanda MW',
                       'FP', 'FC', 'Longitud km', 'Caída máxima %'),
    'F04 Tensión BT': ('Centro de transformación', 'Alimentador', 'SED', 'Nivel kV', 'Demanda MW',
                       'FP', 'FC', 'Longitud km', 'Caída máxima %'),
    'F05 Pérdidas': ('Sistema', 'Nivel', 'Tipo', 'Componente', '%'),
    'F06 Calidad suministro': ('Centro de transformación', 'Alimentador', 'SAIFI', 'SAIDI', 'N', 'D'),
    'F07 Alternativas estudio': ('Año', 'Rubro', 'Código', 'Alternativa', 'Costo US$', 'US$/kW',
                                 'US$/kW.h', 'US$/usuario', 'US$/km'),
    'F08 Alternativas PIDE': ('Año', 'Rubro', 'Código', 'Alternativa', 'Usuarios', 'Demanda kW',
                              'Energía kW.h', 'km MT', 'kVA SED', 'km BT'),
    'F09 Evaluación económica': ('Año', 'Rubro', 'Código', 'Alternativa', 'Costo US$', 'US$/kW',
                                 'US$/kW.h', 'US$/usuario', 'US$/km', 'VAN US$', 'Costo anual US$', 'TIR'),
    'F10 Propuesta empresa': ('Año', 'Rubro', 'Usuarios', 'Demanda kW', 'Energía kW.h', 'Inversión US$',
                              'Anualidad US$', 'COyM US$', 'Costo anual US$'),
    'F11 Propuesta sistema': ('Sistema', 'Año', 'Rubro', 'Inversión US$', 'Anualidad US$', 'COyM US$',
                              'Costo anual US$'),
    'F12 Propuesta proyecto': ('Sistema', 'Año', 'Rubro', 'Código', 'Proyecto', 'Inversión US$',
                               'Anualidad US$', 'COyM US$', 'Costo anual US$'),
    'F13 Detalle de costos': ('Sistema', 'Año', 'Rubro', 'Código', 'Proyecto', 'LP', 'RP', 'Reforzamiento',
                              'EPyS', 'SED', 'Red SP', 'Red AP', 'Equipos AP', 'Conexiones', 'Total'),
    'F14 Ficha técnica': ('Código', 'Proyecto', 'Ubicación', 'Objetivo', 'Alcance',
                          'Especificaciones técnicas', 'Usuarios', 'Demanda kW', 'Energía kW.h'),
    'F15 Ficha económica': ('Código', 'Proyecto', 'Ítem', 'Costo US$'),
}


def escribir_formatos(ruta: Path, filas: Mapping[str, Sequence[Sequence[Any]]],
                      huecos: Sequence[Mapping[str, Any]] = (),
                      normativa: Mapping[str, Any] | None = None) -> Path:
    """Los formatos 01 a 15 en un libro, una hoja por formato, con lo que haya (RF-63).

    Un formato sin filas queda con su encabezado y la nota de qué falta, para que se vea
    el hueco en vez de una hoja que parece completa. Con ``huecos`` (072:RF-16), la nota es
    su motivo y una hoja más los reúne todos. Con ``normativa`` (072:RF-47, la de
    ``pide_economia.traza_normativa_pide``), la hoja «Base normativa» da cada peso y criterio
    del ranking con su norma, su estado legal, su leyenda y su motivo.
    """
    motivos = {h['formato']: h['motivo'] for h in huecos if h.get('campo') is None}
    from openpyxl import Workbook

    libro = Workbook()
    libro.remove(libro.active)
    for nombre, cabecera in FORMATOS.items():
        hoja = libro.create_sheet(nombre[:31])
        hoja.append(list(cabecera))
        datos = filas.get(nombre) or []
        for fila in datos:
            hoja.append(list(fila))
        if not datos:
            hoja.append([motivos.get(nombre, 'sin datos en esta ejecución')])
    if huecos:
        hoja = libro.create_sheet('Huecos')
        hoja.append(['Formato', 'Campo', 'Filas sin dato', 'Motivo'])
        for h in huecos:
            hoja.append([h['formato'], h.get('campo') or '(todo el formato)', h.get('filas'), h['motivo']])
    if normativa:
        hoja = libro.create_sheet('Base normativa')
        hoja.append(['Criterio', 'Artículo', 'Peso', 'Norma', 'Estado legal', 'Leyenda', 'Motivo'])
        for c in normativa.get('criterios') or ():
            hoja.append([c['criterio'], c['articulo'], c.get('peso'), c['norma'], c['estado'], c['leyenda'],
                         c['motivo']])
        hoja.append([])
        hoja.append(['Cita', normativa.get('cita')])
        hoja.append(['Vigencia', normativa.get('vigencia_motivo')])
    ruta.parent.mkdir(parents=True, exist_ok=True)
    with staging_publicacion(ruta) as tmp:
        libro.save(tmp)
        tmp.replace(ruta)
    return ruta

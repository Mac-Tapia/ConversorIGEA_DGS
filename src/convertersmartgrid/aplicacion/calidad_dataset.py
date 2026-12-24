"""La etapa de calidad del dataset regulatorio antes de que entre a los agentes y a Colab (116:RF-49 a RF-52).

Usuario, 2026-12-17: «esa base de datos debe ser adecuada para que los MADRL, el RAG y las familias la usen en el
entrenamiento […]; además debe pasar la normalización, limpieza y calidad de datos antes de ingresar a los MADRL y al
equipo». Los expedientes de quince años de procesos traen de todo: una tensión escrita en voltios en un libro y en
kilovoltios en otro, metrados en metros, costos negativos de una fila de ajuste, años «2104» por un dedo, y páginas de
OCR que son solo signos. Un agente que aprende con eso aprende el error. Por eso, antes de exportar:

- :func:`limpiar` deja cada fila que cumple el esquema y su rango físico, y aparta las demás en cuarentena con su
  causa (nunca se corrigen a ojo ni se borran: quedan en la base, fuera del entrenamiento);
- :func:`estadisticas` calcula media, desviación, mínimo y máximo de cada característica numérica SOLO con la
  partición de entrenamiento (con la de validación o la de prueba, la normalización ya conocería el examen), y se
  guardan con la versión para que la carga de los agentes aplique las mismas (:func:`normalizar`);
- :func:`informe` dice la cobertura, los nulos, la cuarentena y la deriva respecto de la versión anterior, y su
  ``puerta``: con la calidad en rojo el paquete de Colab no sale.
"""
from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

#: Los rangos físicos de cada característica, en las unidades del conversor (kV, km, USD, años, UIT, fracción).
#: Fuera de ellos la fila es un error de lectura o de digitación, no un dato: el 2026-12-17 un libro inventado de la
#: prueba con «22900» kV mostró que una tensión en voltios sin convertir pasaba como 22 900 kV.
RANGOS: dict[str, tuple[float, float]] = {
    'nivel_tension_kv': (0.1, 500.0), 'metrado': (0.0, 50_000.0), 'costo': (0.0, 5e9), 'costo_total': (0.0, 5e9),
    'costo_primera_etapa': (0.0, 5e9), 'anio_entrada': (1990, 2100), 'anio_previsto': (1990, 2100),
    'anio_real': (1990, 2100), 'anio': (1990, 2100), 'cumplimiento': (0.0, 1.0), 'previstos': (0, 100_000),
    'en_servicio': (0, 100_000), 'pendientes': (0, 100_000), 'concluido_sin_acta': (0, 100_000),
    'sancion_uit': (0.0, 100_000.0), 'multa_uit': (0.0, 100_000.0), 'retraso_meses': (-600, 600),
    'meses_vencido': (-1200, 1200), 'recompensa': (-1.0, 1.0), 'paso': (0, 1000), 'hecho': (0, 1), 'parte': (0, 1_000_000), 'orden': (0, 10_000_000), 'partes': (0, 1_000_000)}
#: Las unidades que admite el conversor en cada campo de unidad o moneda (las demás se normalizan antes, en
#: ``expedientes_corpus.normalizar_obra``).
UNIDADES = frozenset({'km', 'u', None})
MONEDAS = frozenset({'USD', 'PEN', None})
#: Un texto de OCR con menos de esta fracción de letras y cifras no es texto: es ruido de un escaneo.
LETRAS_MINIMAS = 0.5
SEUDONIMO = re.compile(r'^EMP_[0-9a-f]{10}$')
PARTICIONES = ('entrenamiento', 'validacion', 'prueba')
#: La puerta (116:RF-52): una tabla con más de esta fracción en cuarentena, o que pierde más de esta fracción de sus
#: filas respecto de la versión anterior, pone la calidad en rojo. Solo cuentan tablas con un mínimo de filas: con
#: tres filas, una en cuarentena no dice nada del lector.
UMBRALES = {'cuarentena_max': 0.2, 'caida_max': 0.5, 'filas_minimas': 20}


def _numero(v: Any) -> float | None:
    if v is None or isinstance(v, bool):
        return None
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) else None


def causa(tabla: str, fila: Mapping[str, Any], campos: Iterable[str]) -> str | None:
    """Por qué una fila no puede entrar al entrenamiento, o ``None`` si puede (116:RF-50)."""
    campos = set(campos)
    ajenos = sorted(set(fila) - campos - {'particion', 'origen'})
    if ajenos:
        return f'campos fuera del esquema: {", ".join(ajenos)}'
    if not SEUDONIMO.match(str(fila.get('empresa') or '')):
        return 'empresa sin seudónimo'
    if fila.get('particion') not in PARTICIONES:
        return f'partición {fila.get("particion")!r} desconocida'
    for c, (lo, hi) in RANGOS.items():
        if c not in fila or fila[c] is None:
            continue
        x = _numero(fila[c])
        if x is None:
            return f'{c} no es un número: {fila[c]!r}'
        if not lo <= x <= hi:
            return f'{c} fuera de rango físico ({x:g}; admite {lo:g} a {hi:g})'
    if 'unidad' in fila and fila['unidad'] not in UNIDADES:
        return f'unidad {fila["unidad"]!r} no normalizada'
    if 'moneda' in fila and fila['moneda'] not in MONEDAS:
        return f'moneda {fila["moneda"]!r} no normalizada'
    if fila.get('previstos') is not None and fila.get('en_servicio') is not None \
            and _numero(fila['en_servicio']) > _numero(fila['previstos']):
        return 'más obras en servicio que previstas'
    texto = fila.get('texto')
    if isinstance(texto, str) and texto.strip():
        sin_espacios = re.sub(r'\s', '', texto)
        utiles = sum(ch.isalnum() for ch in sin_espacios)
        if '�' in texto or utiles < LETRAS_MINIMAS * len(sin_espacios):
            return 'texto roto (OCR o codificación)'
    return None


def limpiar(tablas: Mapping[str, Sequence[Mapping[str, Any]]], campos: Mapping[str, Iterable[str]]
            ) -> tuple[dict[str, list[dict]], list[dict]]:
    """Las filas que pasan y la cuarentena (``{tabla, particion, origen, causa, clave}``), sin tocar ninguna fila."""
    limpias: dict[str, list[dict]] = {}
    cuarentena: list[dict] = []
    for tabla, filas in tablas.items():
        limpias[tabla] = []
        for f in filas:
            motivo = causa(tabla, f, campos.get(tabla, ()))
            if motivo is None:
                limpias[tabla].append(dict(f))
            else:
                clave = '|'.join(str(f.get(c)) for c in ('empresa', 'periodo', 'obra', 'documento', 'parte', 'corte',
                                                           'elemento') if f.get(c) is not None)
                cuarentena.append({'tabla': tabla, 'particion': f.get('particion') or 'prueba',
                                   'origen': f.get('origen') or 'regulador', 'causa': motivo, 'clave': clave})
    return limpias, cuarentena


def estadisticas(tablas: Mapping[str, Sequence[Mapping[str, Any]]], *, particion: str = 'entrenamiento'
                 ) -> dict[str, dict[str, dict[str, float]]]:
    """116:RF-51: ``{tabla: {característica: {n, media, desviacion, minimo, maximo}}}`` con las filas de
    ``particion`` (la de entrenamiento: nunca la de validación ni la de prueba)."""
    out: dict[str, dict[str, dict[str, float]]] = {}
    for tabla, filas in tablas.items():
        de_p = [f for f in filas if f.get('particion') == particion]
        por: dict[str, dict[str, float]] = {}
        for c in sorted(RANGOS):
            xs = [x for x in (_numero(f.get(c)) for f in de_p) if x is not None]
            if not xs:
                continue
            media = sum(xs) / len(xs)
            desv = math.sqrt(sum((x - media) ** 2 for x in xs) / len(xs))
            por[c] = {'n': len(xs), 'media': media, 'desviacion': desv, 'minimo': min(xs), 'maximo': max(xs)}
        if por:
            out[tabla] = por
    return out


def normalizar(fila: Mapping[str, Any], tabla: str, stats: Mapping[str, Mapping[str, Mapping[str, float]]]
               ) -> dict[str, Any]:
    """La fila con cada característica numérica en z (``(x - media) / desviación``) según las estadísticas de su
    versión; la que no tiene estadística o tiene desviación nula se deja como está."""
    out = dict(fila)
    for c, s in (stats.get(tabla) or {}).items():
        x = _numero(fila.get(c))
        if x is not None and s.get('desviacion'):
            out[c] = (x - s['media']) / s['desviacion']
    return out


def informe(tablas: Mapping[str, Sequence[Mapping[str, Any]]], cuarentena: Sequence[Mapping[str, Any]], *,
            anterior: Mapping[str, int] | None = None, stats_anterior: Mapping | None = None,
            stats: Mapping | None = None, umbrales: Mapping[str, float] = UMBRALES) -> dict[str, Any]:
    """116:RF-52: cobertura, nulos, cuarentena, deriva y puerta (``verde`` o ``rojo`` con sus motivos)."""
    filas = {t: len(f) for t, f in tablas.items()}
    por_tabla_cuarentena = Counter(q['tabla'] for q in cuarentena)
    nulos = {t: {c: n for c, n in sorted(Counter(c for f in fs for c, v in f.items() if v in (None, '')).items())}
             for t, fs in tablas.items()}
    cobertura = {t: dict(sorted(Counter(f.get('particion') for f in fs).items())) for t, fs in tablas.items()}
    deriva: dict[str, Any] = {'filas': {}, 'medias': {}}
    for t, n in filas.items():
        antes = int((anterior or {}).get(t) or 0)
        if antes:
            deriva['filas'][t] = round((n - antes) / antes, 4)
    for t, por in (stats or {}).items():
        for c, s in por.items():
            a = ((stats_anterior or {}).get(t) or {}).get(c)
            if a and a.get('desviacion'):
                deriva['medias'][f'{t}.{c}'] = round((s['media'] - a['media']) / a['desviacion'], 4)
    motivos = []
    for t in sorted(set(filas) | set(por_tabla_cuarentena)):
        total = filas.get(t, 0) + por_tabla_cuarentena.get(t, 0)
        if total >= umbrales['filas_minimas'] and por_tabla_cuarentena.get(t, 0) / total > umbrales['cuarentena_max']:
            motivos.append(f'{t}: {por_tabla_cuarentena[t]} de {total} filas en cuarentena')
        caida = deriva['filas'].get(t)
        if caida is not None and int((anterior or {}).get(t) or 0) >= umbrales['filas_minimas'] \
                and caida < -umbrales['caida_max']:
            motivos.append(f'{t}: pierde el {-caida:.0%} de sus filas respecto de la versión anterior')
    return {'filas': filas, 'cobertura': cobertura, 'nulos': nulos,
            'cuarentena': {'filas': len(cuarentena), 'por_tabla': dict(sorted(por_tabla_cuarentena.items())),
                           'por_causa': dict(Counter(q['causa'].split(' (')[0].split(':')[0]
                                                     for q in cuarentena).most_common())},
            'deriva': deriva, 'umbrales': dict(umbrales),
            'puerta': 'rojo' if motivos else 'verde', 'motivos': motivos}

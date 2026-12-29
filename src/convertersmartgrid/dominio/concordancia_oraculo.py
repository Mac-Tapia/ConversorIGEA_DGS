"""Concordancia del veredicto del oráculo de obras con DIgSILENT (spec 082, RF-17 y RF-18).

El error medio de tensión no dice si el oráculo acierta en lo que decide: «esta variante cumple». Chiguano y Bosso
(Electricity 2026, doi 10.3390/electricity7040141) miden la decisión de factibilidad y los falsos factibles aparte del
error de tensión: un falso factible es una variante que el oráculo aprueba y DIgSILENT rechaza, y es la que cuesta una
corrida de 800 a 1 300 s por alimentador (Pisco, 2026-12-03).

Lee las filas que deja 087:RF-17 (``variantes_medidas.jsonl``: ``sistema``, ``grupo`` = alimentador, ``rasgos.oraculo_cumple``
y ``cumple`` de DIgSILENT). El conjunto se congela (se ordena, se quitan duplicados y se le saca su huella) para que la
prueba mida siempre lo mismo.
"""
from __future__ import annotations

import hashlib
import json
import math
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from . import reglas_conversor
from .medicion_obras import aprobada_sin_ver_el_regulador

#: 082:RF-18: el límite inferior de Wilson al 95 % que debe alcanzar la concordancia.
CONCORDANCIA_MINIMA = 0.95
Z_95 = 1.959963984540054
#: 082:RF-18, 114:RF-122: el conjunto congelado que deja la escalera junto a sus ``variantes_medidas.jsonl``; lo lee la
#: puerta de control al instalar una política de los agentes.
FICHERO_CONGELADO = 'concordancia_congelada.json'
#: 082:RF-112: la versión de las filas medidas antes de que guardaran con qué oráculo se juzgaron.
SIN_VERSION = 'sin versión'
#: 082:RF-124, 087:RF-63: las variantes que DIgSILENT rechazó sin juzgar la obra («no aplicada», «carga nueva sin
#: tensión»). Aparte de ``variantes_medidas.jsonl``: el modelo de obras y los agentes las aprenderían como «no cumple».
FICHERO_SIN_JUICIO = 'variantes_sin_juicio.jsonl'
#: 082:RF-147: lo ya medido en DIgSILENT y juzgado otra vez con el oráculo vigente. Aparte, y se rehace entero cada vez: son
#: medidas que ya enseñaron al modelo de obras y no deben enseñarle dos veces.
FICHERO_REJUZGADAS = 'variantes_rejuzgadas.jsonl'
#: 082:RF-118: las filas que necesita la versión vigente del oráculo para que su concordancia decida. Con 200 aciertos de
#: 200 la cota de Wilson es 0,981, y con 5 desacuerdos todavía 0,943: menos filas no distinguen un oráculo bueno de uno
#: con suerte.
FILAS_MINIMAS_VIGENTE = 200


def wilson_inferior(aciertos: int, n: int, z: float = Z_95) -> float:
    """El límite inferior del intervalo de Wilson de una proporción; 0 sin observaciones."""
    if n <= 0:
        return 0.0
    p = aciertos / n
    centro = p + z * z / (2 * n)
    margen = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (centro - margen) / (1 + z * z / n)


def fila(f: Mapping[str, Any]) -> dict[str, Any] | None:
    """Una fila de 087:RF-17 en la forma del conjunto; ``None`` si no trae los dos veredictos."""
    rasgos = f.get('rasgos') or {}
    medida = f.get('medida') if isinstance(f.get('medida'), Mapping) else None
    if 'oraculo_cumple' not in rasgos or ('cumple' not in f and medida is None):
        return None
    # 082:RF-124 (Pisco, 12-12: de 563, 57 no aplicadas y 18 sin tensión que nadie contaba): «no aplicada» y «carga nueva
    # sin tensión» son rechazos de DIgSILENT; un error al crear la obra no juzga a nadie y la fila no entra.
    clase = f.get('clase') or (reglas_conversor.clase_de_medida(medida) if medida is not None else None)
    if clase is not None and clase != 'cumple' and clase not in reglas_conversor.CLASES_NEGATIVAS_DEL_ORACULO:
        return None
    digsilent = bool(f['cumple']) if clase is None else clase == 'cumple'
    out = {'sistema': str(f.get('sistema') or ''), 'alimentador': str(f.get('grupo') or ''),
           'oraculo': bool(float(rasgos['oraculo_cumple'])), 'digsilent': digsilent,
           'rasgos': {k: float(v) for k, v in sorted(rasgos.items())}}
    if clase is not None:
        out['clase'] = str(clase)
    # 082:RF-112: la versión del oráculo que juzgó, si la fila la trae; las de antes quedan como estaban (y su huella).
    if f.get('version_oraculo'):
        out['version_oraculo'] = str(f['version_oraculo'])
    # 082:RF-135: la que el oráculo dejó a DIgSILENT por su error no es un acierto ni un fallo suyo.
    if (f.get('oraculo') or {}).get('dudosa'):
        out['dudosa'] = True
    return out


def congelar(filas: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """El conjunto congelado: sin duplicados, en orden y con su huella."""
    vistas = {json.dumps(x, sort_keys=True) for f in filas if (x := fila(f)) is not None}
    ordenadas = sorted(vistas)
    return {'huella': hashlib.sha256('\n'.join(ordenadas).encode('utf-8')).hexdigest(),
            'filas': [json.loads(x) for x in ordenadas]}


def cargar(ruta: Path | str) -> dict[str, Any]:
    """El conjunto de un fichero congelado (``.json``) o de las ``variantes_medidas.jsonl`` de una carpeta."""
    ruta = Path(ruta)
    if ruta.is_file() and ruta.suffix == '.json':
        return json.loads(ruta.read_text(encoding='utf-8'))
    return congelar(leer_medidas(ruta))


def leer_medidas(ruta: Path | str) -> list[dict[str, Any]]:
    """Las filas de ``variantes_medidas.jsonl`` (un fichero o los de una carpeta) tal como se midieron, sin repetir.

    118:RF-1: la cuenta por versión y por motivo sale de aquí. Las congeladas no guardan el motivo y llaman de otra forma
    a los dos veredictos: contada sobre ellas salía siempre vacía, y el registro no decía nunca cómo iba la versión
    vigente (2026-12-19)."""
    ruta = Path(ruta)
    # 082:RF-147: el fichero pedido puede no estar todavía y sí lo rejuzgado a su lado.
    ficheros = [ruta] if ruta.is_file() or ruta.suffix == '.jsonl' else sorted(ruta.rglob('variantes_medidas.jsonl'))
    # 082:RF-124: junto a lo medido, lo que DIgSILENT rechazó sin juzgar la obra; solo lo lee la concordancia.
    juntos = [f.with_name(n) for f in ficheros if f.name == 'variantes_medidas.jsonl'
              for n in (FICHERO_SIN_JUICIO, FICHERO_REJUZGADAS)]
    if ruta.is_dir():
        juntos += [*sorted(ruta.rglob(FICHERO_SIN_JUICIO)), *sorted(ruta.rglob(FICHERO_REJUZGADAS))]
    ficheros = [f for f in dict.fromkeys([*ficheros, *juntos]) if f.is_file()]
    unicas: dict[str, dict[str, Any]] = {}
    for f in ficheros:
        for linea in f.read_text(encoding='utf-8').splitlines():
            if linea.strip():
                medida = json.loads(linea)
                if aprobada_sin_ver_el_regulador(medida):                                 # 082:RF-148
                    continue
                unicas.setdefault(json.dumps(fila(medida), sort_keys=True), medida)
    return list(unicas.values())


def concordancia(filas: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """082:RF-17: aciertos, límite de Wilson y falsos factibles, en total y por alimentador."""
    grupos: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    todas = list(filas)
    for f in todas:
        grupos[f"{f['sistema']}/{f['alimentador']}"].append(f)

    def medir(fs: list[Mapping[str, Any]]) -> dict[str, Any]:
        # 082:RF-135: las dudosas las decide DIgSILENT: se cuentan aparte y no entran en la concordancia.
        dudosas = sum(bool(f.get('dudosa')) for f in fs)
        fs = [f for f in fs if not f.get('dudosa')]
        n = len(fs)
        aciertos = sum(f['oraculo'] == f['digsilent'] for f in fs)
        falsos_factibles = sum(f['oraculo'] and not f['digsilent'] for f in fs)
        rechazadas = sum(not f['digsilent'] for f in fs)
        return {'n': n, 'aciertos': aciertos, 'concordancia': aciertos / n if n else None,
                'wilson_inferior': wilson_inferior(aciertos, n), 'falsos_factibles': falsos_factibles,
                'falsos_infactibles': sum(f['digsilent'] and not f['oraculo'] for f in fs),
                'tasa_falsos_factibles': falsos_factibles / rechazadas if rechazadas else None,
                'dudosas': dudosas, 'tasa_dudosas': dudosas / (n + dudosas) if n + dudosas else None}

    versiones: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for f in todas:
        versiones[str(f.get('version_oraculo') or SIN_VERSION)].append(f)
    por_clase = dict(sorted(Counter(str(f['clase']) for f in todas if f.get('clase')).items()))        # 082:RF-124
    # 082:RF-112: por versión del oráculo, para ver si una corrección sube la concordancia sin mezclarla con lo de antes.
    return {**medir(todas), 'por_alimentador': {g: medir(fs) for g, fs in sorted(grupos.items())},
            'por_version': {v: medir(fs) for v, fs in sorted(versiones.items())},
            **({'por_clase': por_clase} if por_clase else {})}


#: 118:RF-1: la clase que se cuenta cuando DIgSILENT rechazó sin decir por qué (filas de antes de 087:RF-64).
SIN_MOTIVO = 'sin motivo'


def por_version_y_motivo(filas: Iterable[Mapping[str, Any]]) -> dict[str, dict[str, Any]]:
    """118:RF-1: la concordancia por versión del oráculo, con los motivos de DIgSILENT de sus falsos factibles.

    ``filas`` son las de ``variantes_medidas.jsonl`` (``modelo_obras.fila_medida``); las que no traen los dos veredictos
    no cuentan. Por versión: ``n``, ``aciertos``, ``concordancia``, ``wilson_inferior``, ``falsos_factibles``,
    ``falsos_infactibles`` y ``motivos_falsos_factibles`` (clase → cuántos; una fila con dos clases cuenta en las dos).

    El 2026-12-15, de 842 variantes medidas el oráculo acertó el 65 %, y en la versión 09-12.5 casi dos tercios de sus
    falsos factibles los rechazó DIgSILENT por sus sorteos y no por la tensión: sin el motivo, una corrección de la
    tensión (118:RF-3) parecería la solución de todo.
    """
    versiones: dict[str, list[tuple[dict[str, Any], Mapping[str, Any]]]] = defaultdict(list)
    for f in filas:
        x = fila(f)
        if x is not None:
            versiones[str(f.get('version_oraculo') or SIN_VERSION)].append((x, f))
    out: dict[str, dict[str, Any]] = {}
    for version, pares in sorted(versiones.items()):
        n = len(pares)
        aciertos = sum(x['oraculo'] == x['digsilent'] for x, _ in pares)
        motivos: dict[str, int] = defaultdict(int)
        falsos_factibles = 0
        for x, f in pares:
            if x['oraculo'] and not x['digsilent']:
                falsos_factibles += 1
                for clase in (f.get('motivo_digsilent') or [SIN_MOTIVO]):
                    motivos[str(clase)] += 1
        out[version] = {'n': n, 'aciertos': aciertos, 'concordancia': aciertos / n if n else None,
                        'wilson_inferior': wilson_inferior(aciertos, n), 'falsos_factibles': falsos_factibles,
                        'falsos_infactibles': sum(x['digsilent'] and not x['oraculo'] for x, _ in pares),
                        'motivos_falsos_factibles': dict(sorted(motivos.items(), key=lambda kv: (-kv[1], kv[0])))}
    return out


def juicio_vigente(resultado: Mapping[str, Any], version: str, minimo: int = FILAS_MINIMAS_VIGENTE,
                   cota: float = CONCORDANCIA_MINIMA) -> dict[str, Any]:
    """082:RF-118: la concordancia de RF-18 decidida por la versión vigente del oráculo (``por_version`` de
    :func:`concordancia`). Las demás versiones y las «sin versión» se devuelven en ``otras``, sin decidir.

    El 2026-12-09 la puerta caía con 0,604 en 396 filas, todas juzgadas por oráculos anteriores a las correcciones de
    RF-110 a RF-117: lo que medía era el oráculo de antes, no el que se integra.
    """
    por_version = resultado.get('por_version') or {}
    propia = por_version.get(version) or {'n': 0, 'aciertos': 0, 'concordancia': None, 'wilson_inferior': 0.0,
                                          'falsos_factibles': 0, 'falsos_infactibles': 0}
    n = int(propia['n'])
    faltan = max(0, minimo - n)
    if faltan:
        motivo = (f"la versión {version} del oráculo tiene {n} filas medidas en DIgSILENT: "
                  f"falta{'' if faltan == 1 else 'n'} {faltan} fila{'' if faltan == 1 else 's'} para las {minimo}")
    elif propia['wilson_inferior'] < cota:
        motivo = (f"la versión {version} del oráculo: concordancia {propia['concordancia']:.3f} (Wilson "
                  f"{propia['wilson_inferior']:.3f} < {cota}) en {n} filas; falsos factibles {propia['falsos_factibles']}")
    else:
        motivo = (f"la versión {version} del oráculo: concordancia {propia['concordancia']:.3f} (Wilson "
                  f"{propia['wilson_inferior']:.3f}) en {n} filas")
    return {'version': version, **propia, 'faltan': faltan, 'pasa': not faltan and propia['wilson_inferior'] >= cota,
            'motivo': motivo, 'otras': {v: m for v, m in por_version.items() if v != version}}

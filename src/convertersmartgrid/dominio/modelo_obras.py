"""Modelo aprendido para decidir en qué orden se miden las variantes (spec 087, RF-17 a RF-20).

Un clasificador de árboles que predice qué variante cumplirá en DIgSILENT. No decide nada: DIgSILENT confirma toda obra, y ninguna se
descarta por él. Tampoco se usa hasta demostrar que acierta en un sistema que no ha visto: validar por variante daría una
mejora falsa, porque las variantes de un alimentador se parecen entre sí.

Los rasgos son números: ningún nombre de cliente ni de barra entra en el fichero.
"""
from __future__ import annotations

import json
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

RASGOS = ('n_obras', 'bancos', 'km_seccion', 'km_terna', 'reguladores', 'costo_anual', 'perdidas_kw', 'v_min', 'oraculo_cumple',
          'v_min_juzgadas')
#: La fracción de mediciones que debe ahorrar el modelo frente al orden por costo para usarlo (087:RF-19).
MEJORA_MINIMA = 0.10
SEMILLA = 2026
#: 087:RF-62, RF-65: qué dice ``cumple`` en cada fila. Antes del 2026-12-03 las filas no la traían y ``cumple`` era «fue la
#: elegida»: con dos factibles en una tanda, el modelo aprendía que la otra no cumplía. Solo entrenan las de esta etiqueta.
ETIQUETA = 'factible'

#: 087:RF-64: las clases del motivo de un rechazo, sin nombres. Los motivos de ``escalera_optima.cumple`` y de
#: ``escalera_optima.elegir`` nombran barras y tramos, y en el fichero no entra ningún nombre (087:RF-17).
CLASES_DE_MOTIVO = (('no converge', 'no_converge'), ('aislad', 'aisladas'), ('la carga nueva en', 'tension_carga_nueva'),
                    ('sale de los límites', 'tension_fuera'), ('baja más', 'tension_baja_mas'),
                    ('sube más', 'tension_sube_mas'), (' pasa al ', 'cargabilidad'), ('se carga más', 'cargabilidad'),
                    ('en valle no', 'valle'), ('de los sorteos', 'sorteos'), ('sin costo', 'sin_costo'),
                    ('no se sorteó', 'sin_sortear'),
                    # 082:RF-111: lo que el oráculo no pudo aplicar como DIgSILENT.
                    ('no puede modelar', 'no_modelada'))

#: 082:RF-112: lo que se guarda de la medida de DIgSILENT junto a su veredicto, para reevaluar el oráculo sin volver a
#: medir: si cumplió con la máxima, la carga máxima, la tensión mínima y máxima de media y la fracción de los sorteos.
MEDIDO_DE_DIGSILENT = ('maxima', 'carga_max_pct', 'u_min_mt', 'u_max_mt', 'fraccion')


def clases_de_motivo(motivos: Any) -> list[str]:
    """087:RF-64: las clases de un motivo (texto o lista de textos), ordenadas y sin repetir; ``'otro'`` si no se reconoce."""
    textos = [motivos] if isinstance(motivos, str) else list(motivos or [])
    clases: set[str] = set()
    for t in (str(x) for x in textos if x):
        de_este = {clase for clave, clase in CLASES_DE_MOTIVO if clave in t}
        clases |= de_este or {'otro'}
    return sorted(clases)


def rasgos_de(variante: Any, oraculo: Mapping[str, Any] | None) -> dict[str, float]:
    """087:RF-17: lo que se sabe de una variante antes de medirla; sin dato del oráculo, 0.

    087:RF-69: ``v_min`` es la de todo el sistema y ``v_min_juzgadas`` la de las barras que juzga el criterio, la que
    decide el rechazo; sin ella (tablas de antes), la del sistema."""
    o = oraculo or {}
    c = getattr(variante, 'cantidades', {}) or {}
    v_min = float(o.get('v_min') or 0.0)
    return {'n_obras': float(len(getattr(variante, 'obras', ()) or ())), 'bancos': float(c.get('bancos') or 0.0),
            'km_seccion': float(c.get('seccion') or 0.0), 'km_terna': float(c.get('terna') or 0.0),
            'reguladores': float(c.get('regulador') or 0.0), 'costo_anual': float(o.get('costo_anual') or 0.0),
            'perdidas_kw': float(o.get('perdidas_kw') or 0.0), 'v_min': v_min,
            'oraculo_cumple': 1.0 if o.get('cumple') else 0.0,
            'v_min_juzgadas': float(o['v_min_juzgadas']) if o.get('v_min_juzgadas') is not None else v_min}


def _numero(x: Any, decimales: int) -> float | bool | None:
    if x is None or isinstance(x, bool):
        return x
    try:
        return round(float(x), decimales)
    except (TypeError, ValueError):
        return None


def fila_medida(sistema: str, grupo: str, rasgos: Mapping[str, float], cumple: bool, *, elegida: bool = False,
                motivo_oraculo: Any = (), motivo_digsilent: Any = (), medido: Mapping[str, Any] | None = None,
                version_oraculo: str | None = None, fecha: str | None = None) -> dict[str, Any]:
    """087:RF-17: una variante medida en DIgSILENT: ``grupo`` es su alimentador dentro de esa evaluación.

    087:RF-62, RF-64: ``cumple`` es si DIgSILENT la dio por factible (``etiqueta``); ``elegida``, si fue la que se
    eligió; los motivos del oráculo y de DIgSILENT, en clases sin nombres.

    082:RF-112: ``medido`` (lo de :data:`MEDIDO_DE_DIGSILENT`), la versión del oráculo que juzgó y la fecha. Hasta el
    2026-12-09 la fila no decía con qué oráculo ni qué midió DIgSILENT, y la concordancia de 0,604 de las 466 variantes no
    se podía separar por versión ni reevaluar. Sin ellos (filas de antes), la fila es la de siempre."""
    fila = {'sistema': str(sistema), 'grupo': str(grupo), 'rasgos': {k: float(rasgos[k]) for k in RASGOS}, 'cumple': bool(cumple),
            'etiqueta': ETIQUETA, 'elegida': bool(elegida), 'motivo_oraculo': clases_de_motivo(motivo_oraculo),
            'motivo_digsilent': clases_de_motivo(motivo_digsilent)}
    if medido is not None:
        fila['digsilent'] = {k: (_numero(medido.get(k), 1) if k == 'carga_max_pct' else
                                 bool(medido[k]) if k == 'maxima' and medido.get(k) is not None else
                                 _numero(medido.get(k), 4)) for k in MEDIDO_DE_DIGSILENT}
    if version_oraculo:
        fila['version_oraculo'] = str(version_oraculo)
    if fecha:
        fila['fecha'] = str(fecha)
    return fila


def anadir(ruta: Path | str, filas: Iterable[Mapping[str, Any]]) -> None:
    """Añade las filas; medir no puede hacer fallar el trabajo."""
    try:
        with open(ruta, 'a', encoding='utf-8') as f:
            for fila in filas:
                f.write(json.dumps(fila, ensure_ascii=False) + '\n')
    except OSError:
        pass


# Auditoría D.2 (2026-11-24): una sola copia de esta función, en convertersmartgrid.dominio.medicion_obras; este nombre queda por quien lo llama aquí.
from convertersmartgrid.dominio.medicion_obras import leer  # noqa: E402


def _matriz(filas: Sequence[Mapping[str, Any]]) -> list[list[float]]:
    return [[float(f['rasgos'][k]) for k in RASGOS] for f in filas]


def _clasificador():
    from sklearn.ensemble import GradientBoostingClassifier

    return GradientBoostingClassifier(n_estimators=60, max_depth=3, random_state=SEMILLA)


def _mediciones_hasta_cumplir(filas: Sequence[Mapping[str, Any]], orden: Sequence[int]) -> int:
    """Cuántas variantes hay que medir, en ese orden, hasta la primera que cumple."""
    return next((i + 1 for i, j in enumerate(orden) if filas[j]['cumple']), len(orden))


def entrenar(filas: Sequence[Mapping[str, Any]], min_sistemas: int = 3) -> dict[str, Any]:
    """087:RF-18, RF-19: valida dejando fuera un sistema entero y, si supera al orden por costo, entrena con todo.

    087:RF-65: solo con las filas de la etiqueta buena (``ETIQUETA``); las de antes no cuentan y el motivo lo dice."""
    antiguas = sum(1 for f in filas if f.get('etiqueta') != ETIQUETA)
    filas = [f for f in filas if f.get('etiqueta') == ETIQUETA]
    sistemas = sorted({f['sistema'] for f in filas})
    base = {'sistemas': len(sistemas), 'filas': len(filas), 'antiguas': antiguas, 'pasa': False, 'modelo': None}
    if len(sistemas) < max(2, int(min_sistemas)):
        motivo = f'hay {len(sistemas)} sistemas y hacen falta {min_sistemas}'
        if antiguas:
            motivo += (f'; {antiguas} filas tienen la etiqueta antigua (la elegida, no la factible) y no cuentan hasta '
                       f'reentrenar con mediciones nuevas')
        return {**base, 'motivo': motivo}
    if len({f['cumple'] for f in filas}) < 2:
        return {**base, 'motivo': 'solo hay una clase de resultado'}
    total_modelo = total_costo = 0
    for fuera in sistemas:
        entreno = [f for f in filas if f['sistema'] != fuera]
        if len({f['cumple'] for f in entreno}) < 2:
            continue
        clf = _clasificador().fit(_matriz(entreno), [f['cumple'] for f in entreno])
        grupos: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
        for f in filas:
            if f['sistema'] == fuera:
                grupos[f['grupo']].append(f)
        for fs in grupos.values():
            prob = clf.predict_proba(_matriz(fs))[:, list(clf.classes_).index(True)]
            total_modelo += _mediciones_hasta_cumplir(fs, sorted(range(len(fs)), key=lambda i: (-prob[i], i)))
            total_costo += _mediciones_hasta_cumplir(fs, sorted(range(len(fs)), key=lambda i: (fs[i]['rasgos']['costo_anual'], i)))
    pasa = bool(total_costo) and (total_costo - total_modelo) / total_costo >= MEJORA_MINIMA
    return {**base, 'pasa': pasa, 'mediciones_modelo': total_modelo, 'mediciones_costo': total_costo,
            'motivo': 'supera al orden por costo' if pasa else 'no supera al orden por costo en otro sistema',
            'modelo': _clasificador().fit(_matriz(filas), [f['cumple'] for f in filas]) if pasa else None}


def ordenar(modelo: Any, variantes: Sequence[Any], oraculo: Mapping[str, Mapping[str, Any]]) -> list[Any]:
    """087:RF-20: las mismas variantes, de más a menos probable; sin descartar ninguna, y sin modelo en su orden."""
    if modelo is None or not variantes:
        return list(variantes)
    filas = [{'rasgos': rasgos_de(v, oraculo.get(v.nombre))} for v in variantes]
    prob = modelo.predict_proba(_matriz(filas))[:, list(modelo.classes_).index(True)]
    return [variantes[i] for i in sorted(range(len(variantes)), key=lambda i: (-prob[i], i))]

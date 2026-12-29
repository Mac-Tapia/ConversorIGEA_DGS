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

from .medicion_obras import MIDE_REGULADORES, leer  # noqa: F401 (leer: por quien lo llama desde aquí)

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
#: 118:RF-3: ``u_min_juzgadas``, la mínima en las barras de las cargas nuevas, las que juzga el oráculo; 118:RF-2: la
#: certeza de sus sorteos (087:RF-9).
MEDIDO_DE_DIGSILENT = ('maxima', 'carga_max_pct', 'u_min_mt', 'u_max_mt', 'fraccion', 'u_min_juzgadas', 'certeza',
                       'sorteos_usados', MIDE_REGULADORES)
#: Lo medido que solo va en la fila si DIgSILENT lo dio: las filas de antes y las no sorteadas no lo traen.
SOLO_SI_HAY = frozenset({'u_min_juzgadas', 'certeza', 'sorteos_usados', MIDE_REGULADORES})
#: 118:RF-2: lo que el oráculo sabe de sus sorteos y se guarda con la variante, si lo da.
SORTEO_DEL_ORACULO = ('fraccion', 'sorteos_usados', 'sorteos_total', 'semilla', 'secuencia', 'factor', 'clases_fallidas')


def medido_en_digsilent(t: Mapping[str, Any]) -> dict[str, Any]:
    """118:RF-2, RF-3: lo medido de una variante (una fila de la tabla de ``obras_pf.py``) en la forma de
    :data:`MEDIDO_DE_DIGSILENT`: la mínima de las barras que juzga el criterio y la certeza de sus sorteos, en números.
    Una barra sin tensión no da mínima: la de las demás no es la de las barras juzgadas."""
    us = list((t.get('u_cargas') or {}).values())
    certeza = t.get('certeza') or {}
    return {**{k: t.get(k) for k in MEDIDO_DE_DIGSILENT},
            'u_min_juzgadas': min(float(u) for u in us) if us and all(u is not None for u in us) else None,
            'certeza': certeza.get('probabilidad'), 'sorteos_usados': certeza.get('sorteos_usados')}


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


#: 087:RF-102: cuántos antecedentes parecidos, de otros alimentadores, hacen falta para no medir un escalón en el que
#: ninguno cumplió en DIgSILENT; y qué es «parecido»: el margen de demanda sin obras a no más de esta diferencia, y las
#: cargas nuevas entre la mitad y el doble.
SIMILARES_MINIMOS = 5
ALIMENTADORES_MINIMOS = 2
DIFERENCIA_DE_MARGEN = 0.10


def problema_de(eleccion: Mapping[str, Any] | None, kw_nuevas: float) -> dict[str, float] | None:
    """087:RF-102: el problema de un alimentador en números, sin nombres: su margen de demanda sin obras según el oráculo
    (negativo, cuánto le falta) y los kW de sus cargas nuevas; ``None`` sin margen."""
    margen = (eleccion or {}).get('margen')
    if not isinstance(margen, (int, float)):
        return None
    return {'margen': round(float(margen), 4), 'kw_nuevas': round(float(kw_nuevas or 0.0), 1)}


def _parecido(a: Mapping[str, Any], b: Mapping[str, Any]) -> bool:
    kw_a, kw_b = float(a.get('kw_nuevas') or 0.0), float(b.get('kw_nuevas') or 0.0)
    if kw_a <= 0.0 or kw_b <= 0.0:
        return False
    return abs(float(a['margen']) - float(b['margen'])) <= DIFERENCIA_DE_MARGEN and 0.5 <= kw_a / kw_b <= 2.0


def antecedentes(filas: Iterable[Mapping[str, Any]], escalon: int, problema: Mapping[str, Any] | None,
                 grupo: str) -> dict[str, int]:
    """087:RF-102: las variantes de ese escalón medidas en DIgSILENT en otros alimentadores con un problema parecido, y
    cuántas cumplieron. Las filas sin problema ni escalón (de antes del 2026-12-13) no cuentan."""
    similares = cumplen = 0
    grupos: set[str] = set()
    if not problema:
        return {'similares': 0, 'cumplen': 0, 'alimentadores': 0}
    for f in filas:
        if (f.get('etiqueta') != ETIQUETA or f.get('escalon') != escalon or f.get('grupo') == grupo
                or not f.get('problema') or not _parecido(problema, f['problema'])):
            continue
        similares += 1
        cumplen += 1 if f.get('cumple') else 0
        grupos.add(str(f.get('grupo')))
    return {'similares': similares, 'cumplen': cumplen, 'alimentadores': len(grupos)}


def sin_exito_en_similares(filas: Iterable[Mapping[str, Any]], escalon: int, problema: Mapping[str, Any] | None,
                           grupo: str) -> int | None:
    """087:RF-102: cuántos antecedentes parecidos fallaron todos en ese escalón, si son bastantes; ``None`` si no hay
    bastantes o alguno cumplió (entonces el escalón se mide).

    El búfer es uno por máquina, para todo alimentador, sistema y empresa, en un proyecto existente o en uno convertido
    desde cero (usuario, 2026-12-13): los antecedentes deben venir de al menos dos alimentadores, para que las variantes
    de uno solo no decidan por los demás."""
    a = antecedentes(filas, escalon, problema, grupo)
    bastan = a['similares'] >= SIMILARES_MINIMOS and a['alimentadores'] >= ALIMENTADORES_MINIMOS
    return a['similares'] if bastan and not a['cumplen'] else None


def fila_medida(sistema: str, grupo: str, rasgos: Mapping[str, float], cumple: bool, *, elegida: bool = False,
                motivo_oraculo: Any = (), motivo_digsilent: Any = (), medido: Mapping[str, Any] | None = None,
                version_oraculo: str | None = None, fecha: str | None = None, escalon: int | None = None,
                problema: Mapping[str, float] | None = None,
                oraculo: Mapping[str, Any] | None = None) -> dict[str, Any]:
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
                                 bool(medido[k]) if k in ('maxima', MIDE_REGULADORES) and medido.get(k) is not None else
                                 _numero(medido.get(k), 4)) for k in MEDIDO_DE_DIGSILENT
                             if k not in SOLO_SI_HAY or medido.get(k) is not None}
    if version_oraculo:
        fila['version_oraculo'] = str(version_oraculo)
    if fecha:
        fila['fecha'] = str(fecha)
    # 087:RF-102: el escalón de la variante y el problema de su alimentador, para que la escalera de otro alimentador
    # con un problema parecido no mida lo que aquí no sirvió.
    if escalon is not None:
        fila['escalon'] = int(escalon)
    if problema:
        fila['problema'] = {k: float(v) for k, v in problema.items()}
    # 082:RF-135: si el oráculo la dio por dudosa y su carga máxima, aparte de los rasgos: los rasgos son la entrada del
    # modelo de obras (087:RF-17) y una columna nueva cambiaría la de los modelos ya entrenados.
    if oraculo is not None:
        fila['oraculo'] = {'dudosa': bool(oraculo.get('dudosa')),
                           'carga_max_pct': _numero(oraculo.get('carga_max_pct'), 1),
                           **{k: oraculo[k] for k in SORTEO_DEL_ORACULO if oraculo.get(k) is not None}}   # 118:RF-2
    return fila


#: 042:RF-190: las dos formas del alimentador nuevo (expreso) de una zona.
FORMAS_DE_EXPRESO = ('troncal_unica', 'ramas_partidas', 'troncal_a_las_cargas')   # 118:RF-27
#: 042:RF-190: el fichero, por máquina, de los expresos medidos en DIgSILENT (junto a ``variantes_medidas.jsonl``).
EXPRESOS_MEDIDOS = 'expresos_medidos.jsonl'


def problema_de_zona(zona: Iterable[Mapping[str, Any]]) -> dict[str, float] | None:
    """042:RF-190: el problema de una zona en números, sin nombres: los kW de sus cargas nuevas y cuántas son."""
    kws = [float(c.get('kw') or 0.0) for c in zona]
    total = sum(kws)
    return {'kw_nuevas': round(total, 1), 'cargas': float(len(kws))} if total > 0 else None


def fila_expreso(sistema: str, grupo: str, forma: str, problema: Mapping[str, float] | None, cumple: bool, *,
                 fecha: str | None = None, seccion_mm2: float | None = None) -> dict[str, Any]:
    """042:RF-190: un expreso medido en DIgSILENT: su forma, el problema de su zona y si la dejó en norma.
    042:RF-199: con la sección del conductor con que se midió."""
    if forma not in FORMAS_DE_EXPRESO:
        raise ValueError(f'forma de expreso desconocida: {forma}')
    fila = {'sistema': str(sistema), 'grupo': str(grupo), 'forma': forma, 'cumple': bool(cumple),
            'problema': {k: float(v) for k, v in (problema or {}).items()}}
    if seccion_mm2:
        fila['seccion_mm2'] = float(seccion_mm2)
    if fecha:
        fila['fecha'] = str(fecha)
    return fila


def expreso_sin_exito_en_similares(filas: Iterable[Mapping[str, Any]], forma: str, problema: Mapping[str, Any] | None,
                                   grupo: str, *, seccion_mm2: float | None = None) -> dict[str, int] | None:
    """042:RF-190: si esa forma de expreso falló en todas las zonas parecidas de otros alimentadores (de cualquier sistema
    o empresa, en esta máquina) y son bastantes, ``{'similares', 'alimentadores'}``; si no, ``None`` y se prueba.

    Ica (2026-12-13): la troncal única de SM218 para 4,8 MW a unos 17 km se construyó, se verificó y se midió (unos 15 min)
    para dejar la carga más lejana a 0,87 p.u.; las ramas partidas sí cumplieron. Lo aprendido en un sistema sirve en los demás
    (usuario: «los arreglos que se hacen en un sistema, para todos»). Como en RF-102 de la 087, nunca decide uno solo:
    hacen falta dos alimentadores distintos y ninguno que haya cumplido.

    042:RF-199 (usuario, Chincha, 2026-12-15: «¿por qué va a SET nueva? Ha planeado troncal nueva con su propia celda y
    ternas de 240 mm²»): con ``seccion_mm2``, solo cuenta lo que falló con un conductor de esa sección o mayor; lo que no
    cumplió con 120 mm² no dice nada de 240. Una fila sin sección (medida antes de guardarla) no cuenta entonces: la zona
    1 de Chincha probó la troncal con AA12003D, saltó la de 240 por las zonas parecidas y acabó en la SET nueva."""
    if not problema or float(problema.get('kw_nuevas') or 0.0) <= 0.0:
        return None
    kw = float(problema['kw_nuevas'])
    similares, grupos = 0, set()
    for f in filas:
        p = f.get('problema') or {}
        kw_f = float(p.get('kw_nuevas') or 0.0)
        if f.get('forma') != forma or f.get('grupo') == grupo or kw_f <= 0.0 or not 0.5 <= kw / kw_f <= 2.0:
            continue
        if f.get('cumple'):
            return None
        # Solo el fallo se filtra por la sección: lo que cumplió con cualquier conductor sigue diciendo que se pruebe
        # (RF-190), y antes iba primero el filtro y una zona que cumplió sin sección guardada dejaba saltar la troncal.
        if seccion_mm2 and float(f.get('seccion_mm2') or 0.0) < float(seccion_mm2):
            continue
        similares += 1
        grupos.add(str(f.get('grupo')))
    if similares >= ALIMENTADORES_MINIMOS and len(grupos) >= ALIMENTADORES_MINIMOS:
        return {'similares': similares, 'alimentadores': len(grupos)}
    return None


def anadir(ruta: Path | str, filas: Iterable[Mapping[str, Any]]) -> None:
    """Añade las filas; medir no puede hacer fallar el trabajo."""
    try:
        with open(ruta, 'a', encoding='utf-8') as f:
            for fila in filas:
                f.write(json.dumps(fila, ensure_ascii=False) + '\n')
    except OSError:
        pass


# Auditoría D.2 (2026-11-24): una sola copia de «leer», en convertersmartgrid.dominio.medicion_obras; este nombre queda por
# quien lo llama aquí.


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

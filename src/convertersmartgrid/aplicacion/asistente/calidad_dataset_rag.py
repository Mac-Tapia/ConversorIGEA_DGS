"""Calidad del dataset del RAG antes de salir a la H100 de Colab: métricas, fugas y matrices (spec 072).

Usuario, 2026-12-06: «el dataset debe tener todas las pruebas métricas, la limpieza, el procesamiento listo para
entrenamiento normalizado; debe hacerse tratamiento de dataset, matrices de correlación y otros». La base es la
biblioteca de normas de PIDE, PIT, VAD y VNR; encima, CAPEX, SICODI, PIT y PIDE elaborados, obras propuestas y módulos
del PIT. Un entrenamiento en la H100 con un dataset sin medir no se puede defender: aquí se mide y la puerta del paquete
lo exige.

Solo mide: la limpieza y las particiones las hace quien arma el paquete. Todo es local y en la CPU (numpy, pandas,
scikit-learn y matplotlib del entorno); nada sale a internet.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import unicodedata
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

import numpy as np
from ...dominio.util import write_json_atomic

#: Las normas que el dataset debe cubrir (orden del usuario del 2026-12-06).
NORMAS = ('PIDE', 'PIT', 'VAD', 'VNR')
#: Jaccard de n-gramas de caracteres desde el que dos textos son casi duplicados. 0,85 deja fuera una plantilla con
#: otra frase, y dentro el mismo párrafo con una cifra o un numeral cambiado: ese par, en particiones distintas,
#: hace que la prueba mida memoria y no metodología.
UMBRAL_CASI_DUPLICADO = 0.85
N_GRAMA = 5
#: MinHash por bandas: con 32 bandas de 4 filas, un par con Jaccard 0,85 es candidato con probabilidad
#: 1 − (1 − 0,85⁴)³² ≈ 1,0, y uno con 0,3 con ~0,23; cada candidato se comprueba con su Jaccard exacto.
PERMUTACIONES, BANDAS = 128, 32
_PRIMO = (1 << 61) - 1
_CIFRA = re.compile(r'\d+(?:[.,]\d+)*')
_PALABRA = re.compile(r'\w+', re.UNICODE)

#: Un seudónimo ‹clase-código›. Se quita antes de buscar nombres: «Proyecto» está dentro de «‹proyecto-…›» y no es una
#: fuga (corrida real del 2026-12-06).
SEUDONIMO = re.compile(r'‹[^›\n]*›')
#: Una ficha de texto: letras y cifras, unidas por guion, punto o barra («SBE-S07», «LT-138»), nunca por «_»: en
#: «Obra_seccion_AL105» la ficha es «AL105».
#: La coma entre dos cifras también une (072:RF-197): «28,767.25» es un número, no el alimentador «28».
FICHA = re.compile(r'[^\W_]+(?:(?:[-./]|(?<=\d),(?=\d))[^\W_]+)*')


def forma_plana(texto: str) -> str:
    """Sin mayúsculas ni tildes, con la misma longitud que el texto cuando no hay ligaduras («Jaén» → «jaen»)."""
    sin = unicodedata.normalize('NFKD', str(texto).casefold())
    return ''.join(c for c in sin if not unicodedata.combining(c))


def ficha_con_nombre(ficha: str, nombre_plano: str) -> bool:
    """072:RF-92: si la ficha es el nombre o un código que lo lleva dentro.

    Cuenta cuando lo que sobra no tiene minúsculas y lleva una cifra, el nombre la lleva o es una sola letra:
    «TAS011» (otro alimentador que el catálogo no traía) lleva «TAS01», «BAGUA010» y «Quanda1» llevan la sede y
    «TarapotoN» la ciudad; «técnica» no lleva «Ica», ni «proyectos» «Proyecto», ni «ELÉCTRICA» «ICA».
    """
    plano = forma_plana(ficha)
    i = plano.find(nombre_plano)
    if i < 0 or not nombre_plano:
        return False
    if nombre_plano.isdigit() and not any(c.isalpha() for c in plano):
        return plano == nombre_plano                       # 072:RF-197: el alimentador «45» no está en «45.1234» ni en «2,450»
    if len(plano) == len(ficha):
        resto = ficha[:i] + ficha[i + len(nombre_plano):]
    else:
        resto = plano[:i] + plano[i + len(nombre_plano):]
        if any(c.isalpha() for c in resto):
            return False
    if not resto:
        return True
    if any(c.islower() for c in resto):
        return False
    return any(c.isdigit() for c in resto + nombre_plano) or len(resto.strip('-./')) <= 1


def nombres_visibles(texto: str, nombres: Iterable[str]) -> list[str]:
    """072:RF-92: los nombres que siguen en el texto, fuera de los seudónimos: como palabras enteras (sin distinguir
    mayúsculas, tildes ni espacios) o dentro de un código (:func:`ficha_con_nombre`)."""
    limpio = SEUDONIMO.sub(' ', texto)
    plano_texto = None
    fichas: dict[str, str] | None = None
    juntas = ''
    out = []
    for nombre in nombres:
        np_ = ' '.join(forma_plana(nombre).split())
        if not np_:
            continue
        if ' ' in np_:
            plano_texto = forma_plana(limpio) if plano_texto is None else plano_texto
            patron = r'(?<![^\W_])' + r'\s+'.join(re.escape(x) for x in np_.split()) + r'(?![^\W_])'
            if re.search(patron, plano_texto):
                out.append(nombre)
            continue
        if fichas is None:
            fichas = {f: forma_plana(f) for f in set(FICHA.findall(limpio))}
            juntas = '\n'.join(fichas.values())
        if np_ in juntas and any(np_ in pf and ficha_con_nombre(f, np_) for f, pf in fichas.items()):
            out.append(nombre)
    return out


def _texto(e: Mapping[str, Any]) -> str:
    return f"{e.get('entrada') or ''}\n{e.get('salida') or ''}".strip()


def _tejas(texto: str, n: int = N_GRAMA) -> set[int]:
    t = ' '.join(texto.lower().split())
    if len(t) <= n:
        return {_hash(t)} if t else set()
    return {_hash(t[i:i + n]) for i in range(len(t) - n + 1)}


def _hash(s: str) -> int:
    return int.from_bytes(hashlib.blake2b(s.encode('utf-8'), digest_size=8).digest(), 'little')


def _jaccard(a: set[int], b: set[int]) -> float:
    if not a and not b:
        return 1.0
    return len(a & b) / len(a | b)


def _firmas(tejas: Sequence[set[int]]) -> np.ndarray:
    rng = np.random.default_rng(20261206)
    a = rng.integers(1, _PRIMO, PERMUTACIONES, dtype=np.uint64)
    b = rng.integers(0, _PRIMO, PERMUTACIONES, dtype=np.uint64)
    firmas = np.full((len(tejas), PERMUTACIONES), np.iinfo(np.uint64).max, dtype=np.uint64)
    for i, t in enumerate(tejas):
        if not t:
            continue
        x = np.fromiter(t, dtype=np.uint64) % np.uint64(_PRIMO)
        # (a·x + b) mod p con enteros de Python sería lento; en uint64 se desborda de forma determinista, que basta
        # para repartir las tejas: el par se confirma después con su Jaccard exacto.
        firmas[i] = ((np.outer(x, a) + b) % np.uint64(_PRIMO)).min(axis=0)
    return firmas


def casi_duplicados(textos: Sequence[str], umbral: float = UMBRAL_CASI_DUPLICADO,
                    n: int = N_GRAMA) -> list[tuple[int, int, float]]:
    """Los pares ``(i, j, jaccard)`` con ``i < j`` y Jaccard de n-gramas de caracteres ≥ ``umbral``.

    Los candidatos salen de MinHash por bandas (lineal en el número de textos, no cuadrático: el dataset completo
    tiene miles de ejemplos) y cada uno se confirma con el Jaccard exacto."""
    tejas = [_tejas(t, n) for t in textos]
    if len(tejas) < 2:
        return []
    firmas = _firmas(tejas)
    filas = PERMUTACIONES // BANDAS
    candidatos: set[tuple[int, int]] = set()
    for banda in range(BANDAS):
        cubos: dict[bytes, list[int]] = {}
        for i in range(len(tejas)):
            cubos.setdefault(firmas[i, banda * filas:(banda + 1) * filas].tobytes(), []).append(i)
        for grupo in cubos.values():
            for x in range(len(grupo)):
                for y in range(x + 1, len(grupo)):
                    candidatos.add((grupo[x], grupo[y]))
    salida = []
    for i, j in sorted(candidatos):
        s = _jaccard(tejas[i], tejas[j])
        if s >= umbral:
            salida.append((i, j, s))
    return salida


def fuga_entre_particiones(ejemplos: Sequence[Mapping[str, Any]], particiones: Mapping[str, Sequence[int]],
                           umbral: float = UMBRAL_CASI_DUPLICADO) -> list[dict[str, Any]]:
    """Los casi duplicados que caen en particiones distintas: con uno, la prueba mide memoria."""
    de = {i: p for p, idx in particiones.items() for i in idx}
    orden = sorted(de)
    pares = casi_duplicados([_texto(ejemplos[i]) for i in orden], umbral)
    fugas = []
    for x, y, s in pares:
        i, j = orden[x], orden[y]
        if de[i] != de[j]:
            fugas.append({'i': i, 'j': j, 'a': de[i], 'b': de[j], 'jaccard': round(s, 4)})
    return fugas


def _percentiles(valores: Iterable[float]) -> dict[str, float]:
    v = np.asarray(list(valores), dtype=float)
    if not v.size:
        return {'n': 0, 'p5': 0.0, 'p50': 0.0, 'p95': 0.0, 'max': 0.0, 'media': 0.0}
    return {'n': int(v.size), 'p5': float(np.percentile(v, 5)), 'p50': float(np.percentile(v, 50)),
            'p95': float(np.percentile(v, 95)), 'max': float(v.max()), 'media': float(v.mean())}


def _rasgos(ejemplos: Sequence[Mapping[str, Any]], fuentes: Sequence[str]):
    import pandas as pd

    filas = []
    for e in ejemplos:
        fila = {'caracteres_entrada': len(str(e.get('entrada') or '')),
                'caracteres_salida': len(str(e.get('salida') or '')),
                'tokens': float(e.get('tokens') or 0),
                'cifras': len(_CIFRA.findall(_texto(e))),
                'citas': len(e.get('citas') or [])}
        for f in fuentes:
            fila[f'fuente_{f}'] = 1.0 if e.get('fuente') == f else 0.0
        filas.append(fila)
    return pd.DataFrame(filas)


def _correlacion(tabla) -> tuple[Any, list[str]]:
    """Pearson entre los rasgos. Un rasgo constante no tiene correlación definida: va con 0 fuera de la diagonal y se
    dice, en vez de un NaN que rompa el CSV y el mapa."""
    constantes = [c for c in tabla.columns if tabla[c].nunique(dropna=False) <= 1]
    corr = tabla.corr(method='pearson').fillna(0.0)
    for c in constantes:
        corr.loc[c, c] = 1.0
    return corr, constantes


def _similitud_por_grupo(textos: Sequence[str], grupos: Sequence[str], orden: Sequence[str]):
    """Coseno medio de TF-IDF de n-gramas de caracteres entre los centroides de cada grupo, en la CPU."""
    import pandas as pd
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.preprocessing import normalize

    if not textos:
        return pd.DataFrame(0.0, index=list(orden), columns=list(orden))
    x = TfidfVectorizer(analyzer='char_wb', ngram_range=(3, 5), min_df=1, sublinear_tf=True).fit_transform(textos)
    centroides = []
    for g in orden:
        filas = [i for i, h in enumerate(grupos) if h == g]
        centroides.append(np.asarray(x[filas].mean(axis=0)).ravel() if filas else np.zeros(x.shape[1]))
    c = normalize(np.vstack(centroides))
    s = np.clip(c @ c.T, 0.0, 1.0)
    for k, g in enumerate(orden):
        s[k, k] = 1.0 if any(h == g for h in grupos) else 0.0
    return pd.DataFrame(s, index=list(orden), columns=list(orden))


def _mapa(df, titulo: str, ruta: Path, vmin: float) -> None:
    import matplotlib

    matplotlib.use('Agg')
    import matplotlib.pyplot as plt

    n = len(df.columns)
    fig, ax = plt.subplots(figsize=(1.0 + 0.7 * n, 0.8 + 0.6 * n), dpi=110)
    im = ax.imshow(df.to_numpy(dtype=float), vmin=vmin, vmax=1.0, cmap='RdBu_r' if vmin < 0 else 'viridis')
    ax.set_xticks(range(n), labels=list(df.columns), rotation=60, ha='right', fontsize=7)
    ax.set_yticks(range(len(df.index)), labels=list(df.index), fontsize=7)
    for i in range(len(df.index)):
        for j in range(n):
            ax.text(j, i, f'{df.iat[i, j]:.2f}', ha='center', va='center', fontsize=6, color='white')
    ax.set_title(titulo, fontsize=9)
    fig.colorbar(im, ax=ax, shrink=0.8)
    fig.tight_layout()
    fig.savefig(ruta)
    plt.close(fig)


def _entropia_normalizada(cuentas: Sequence[int]) -> float:
    total = sum(cuentas)
    if total == 0 or len(cuentas) < 2:
        return 0.0
    h = -sum(c / total * math.log(c / total) for c in cuentas if c)
    return h / math.log(len(cuentas))


def informe_de_calidad(ejemplos: Sequence[Mapping[str, Any]], particiones: Mapping[str, Sequence[int]],
                       destino: Path | str, *, fuentes_obligatorias: Sequence[str],
                       normas_obligatorias: Sequence[str] = NORMAS,
                       numerales: Mapping[str, set[str]] | None = None,
                       umbral: float = UMBRAL_CASI_DUPLICADO,
                       fuentes_opcionales: Sequence[str] = ()) -> dict[str, Any]:
    """El informe de calidad del dataset y su veredicto, con sus ficheros en ``destino``.

    No pasa si falta una fuente o una norma obligatoria, si un casi duplicado cruza particiones o si queda a la vista
    un nombre real que debía ir con seudónimo. Escribe ``calidad.json``, ``calidad.md`` y las matrices de correlación
    de rasgos y de similitud entre fuentes y entre particiones, en CSV y PNG.

    113:RF-134: ``fuentes_opcionales`` están declaradas (no son ajenas) y no son obligatorias; las que tienen ejemplos
    entran en los rasgos y en las matrices como las demás."""
    destino = Path(destino)
    destino.mkdir(parents=True, exist_ok=True)
    obligatorias = list(fuentes_obligatorias)
    motivos: list[str] = []

    por_fuente = Counter(str(e.get('fuente')) for e in ejemplos)
    fuentes = obligatorias + [f for f in fuentes_opcionales if por_fuente.get(f) and f not in obligatorias]
    por_norma = Counter(str(e['norma']) for e in ejemplos if e.get('norma'))
    for f in obligatorias:
        if not por_fuente.get(f):
            motivos.append(f'falta la fuente obligatoria {f}')
    for n in normas_obligatorias:
        if not por_norma.get(n):
            motivos.append(f'falta la norma obligatoria {n} en la biblioteca del dataset')
    ajenas = sorted(set(por_fuente) - set(obligatorias) - set(fuentes_opcionales))
    if ajenas:
        motivos.append(f'fuentes no declaradas: {", ".join(ajenas)}')

    textos = [_texto(e) for e in ejemplos]
    palabras = [w.lower() for t in textos for w in _PALABRA.findall(t)]
    bigramas = list(zip(palabras, palabras[1:]))
    diversidad = {'palabras': len(palabras), 'vocabulario': len(set(palabras)),
                  'type_token': (len(set(palabras)) / len(palabras)) if palabras else 0.0,
                  'bigramas_distintos': (len(set(bigramas)) / len(bigramas)) if bigramas else 0.0}

    citadas: dict[str, set[str]] = {}
    for e in ejemplos:
        for c in e.get('citas') or []:
            citadas.setdefault(str(c).split(':', 1)[0], set()).add(str(c))
    cobertura = {n: (len(citadas.get(n, set()) & set(v)) / len(v) if v else 0.0) for n, v in (numerales or {}).items()}

    a_la_vista = []
    for i, e in enumerate(ejemplos):
        for nombre in nombres_visibles(textos[i], e.get('nombres_reales') or []):
            if nombre:
                a_la_vista.append({'ejemplo': i, 'nombre_huella': hashlib.sha256(nombre.encode()).hexdigest()[:12]})
    if a_la_vista:
        motivos.append(f'{len(a_la_vista)} nombre real a la vista sin seudónimo')

    internos = casi_duplicados(textos, umbral)
    fugas = fuga_entre_particiones(ejemplos, particiones, umbral)
    if fugas:
        motivos.append(f'fuga: {len(fugas)} casi duplicados entre particiones')
    asignados = [i for idx in particiones.values() for i in idx]
    if len(asignados) != len(set(asignados)):
        motivos.append('fuga: un ejemplo está en dos particiones')

    tabla = _rasgos(ejemplos, fuentes)
    corr, constantes = _correlacion(tabla)
    corr.to_csv(destino / 'correlacion_rasgos.csv', float_format='%.6f')
    _mapa(corr, 'Correlación de Pearson entre rasgos', destino / 'correlacion_rasgos.png', -1.0)
    sim_f = _similitud_por_grupo(textos, [str(e.get('fuente')) for e in ejemplos], fuentes)
    sim_f.to_csv(destino / 'similitud_fuentes.csv', float_format='%.6f')
    _mapa(sim_f, 'Similitud TF-IDF entre fuentes', destino / 'similitud_fuentes.png', 0.0)
    de = {i: p for p, idx in particiones.items() for i in idx}
    orden_p = list(particiones)
    sim_p = _similitud_por_grupo([textos[i] for i in sorted(de)], [de[i] for i in sorted(de)], orden_p)
    sim_p.to_csv(destino / 'similitud_particiones.csv', float_format='%.6f')
    _mapa(sim_p, 'Similitud TF-IDF entre particiones', destino / 'similitud_particiones.png', 0.0)

    cuentas = [por_fuente.get(f, 0) for f in fuentes]
    informe = {
        'pasa': not motivos, 'motivos': motivos, 'ejemplos': len(ejemplos),
        'recuento': {'por_fuente': {f: por_fuente.get(f, 0) for f in fuentes}, 'por_norma': dict(sorted(por_norma.items())),
                     'por_particion': {p: len(idx) for p, idx in particiones.items()},
                     'por_particion_y_fuente': {p: dict(Counter(str(ejemplos[i].get('fuente')) for i in idx))
                                                for p, idx in particiones.items()}},
        'longitudes': {'caracteres': _percentiles(len(t) for t in textos),
                       'tokens': _percentiles(float(e.get('tokens') or 0) for e in ejemplos)},
        'diversidad': diversidad,
        'cobertura_numerales': cobertura,
        'balance': {'entropia_normalizada': _entropia_normalizada(cuentas),
                    'mayor_entre_menor': (max(cuentas) / min(cuentas)) if cuentas and min(cuentas) else None},
        'seudonimos': {'nombres_a_la_vista': len(a_la_vista), 'detalle': a_la_vista},
        'duplicados': {'casi_duplicados_internos': len(internos), 'umbral_jaccard': umbral, 'n_grama': N_GRAMA,
                       'fugas': fugas},
        'correlacion': {'rasgos': list(corr.columns), 'constantes': constantes},
        'ficheros': ['correlacion_rasgos.csv', 'correlacion_rasgos.png', 'similitud_fuentes.csv',
                     'similitud_fuentes.png', 'similitud_particiones.csv', 'similitud_particiones.png'],
    }
    write_json_atomic(destino / 'calidad.json', informe)                # 001:RF-5
    (destino / 'calidad.md').write_text(_resumen(informe), encoding='utf-8')
    return informe


def _resumen(r: Mapping[str, Any]) -> str:
    lineas = ['# Calidad del dataset del RAG', '',
              f"Veredicto: {'pasa' if r['pasa'] else 'no pasa'} · {r['ejemplos']} ejemplos", '']
    if r['motivos']:
        lineas += ['## Motivos', *[f'- {m}' for m in r['motivos']], '']
    lineas += ['## Por fuente', '| Fuente | Ejemplos |', '| --- | --- |',
               *[f'| {f} | {n} |' for f, n in r['recuento']['por_fuente'].items()], '',
               '## Por norma', '| Norma | Ejemplos |', '| --- | --- |',
               *[f'| {f} | {n} |' for f, n in r['recuento']['por_norma'].items()], '',
               '## Longitudes', '| Medida | p5 | p50 | p95 | máx |', '| --- | --- | --- | --- | --- |',
               *[f"| {k} | {v['p5']:.0f} | {v['p50']:.0f} | {v['p95']:.0f} | {v['max']:.0f} |"
                 for k, v in r['longitudes'].items()], '',
               f"Diversidad: type-token {r['diversidad']['type_token']:.3f}, bigramas distintos "
               f"{r['diversidad']['bigramas_distintos']:.3f}. Balance (entropía normalizada): "
               f"{r['balance']['entropia_normalizada']:.3f}. Casi duplicados internos: "
               f"{r['duplicados']['casi_duplicados_internos']}; fugas entre particiones: {len(r['duplicados']['fugas'])}.",
               '', 'Matrices: ' + ', '.join(r['ficheros']) + '.', '']
    return '\n'.join(lineas)

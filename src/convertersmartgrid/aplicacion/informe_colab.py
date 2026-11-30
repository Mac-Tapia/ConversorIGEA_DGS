"""Estudio completo de cada corrida en Colab, por familia y en conjunto (spec 113, RF-35 a RF-50).

El 2026-11-28 el usuario pidió que en el cuaderno estén «todos los modelos de pronósticos, las pruebas estadísticas
descriptivas e inferenciales, todas las métricas, gráficas, el benchmark y todo lo necesario para precisión, y las
pruebas comerciales y validaciones». Este módulo es ese estudio, y es el mismo en Colab y en el equipo (113:RF-36): el
cuaderno lo llama al terminar la cola y el equipo lo vuelve a calcular con los candidatos traídos y sus paquetes.

No entrena ni mide de nuevo: lee lo que dejó la orden de ``tools/`` de cada familia (la competición de la 089 con sus
pares de prueba, la selección del intérprete con lo que predijo cada fila, el resultado de obras con su curva, el
informe de la PINN, el manifiesto del QLoRA) y le añade la estadística: descriptiva de cada dataset, intervalos por
bootstrap, Diebold–Mariano, McNemar y Wilson con los contrastes de ``dominio/evaluacion_harness/estadistica.py``, las
gráficas, una tabla de benchmark por familia y el veredicto de uso comercial con las puertas del equipo. El veredicto
informa: lo que activa un modelo sigue siendo la puerta local de su familia (113:RF-11, RF-48).

Qué estudio toca a un candidato se decide por lo que hay en su carpeta y no por el nombre de la familia: así una familia
nueva de ``FAMILIAS`` con la misma orden de ``tools/`` entra sola en su estudio.
"""
from __future__ import annotations

import base64
import html
import json
import math
import textwrap
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np

from ..dominio.evaluacion_harness.estadistica import (
    ajustar_holm,
    bootstrap_agrupado,
    bootstrap_agrupado_varios,
    diebold_mariano,
    intervalo_wilson,
    mcnemar_exacta,
    wilcoxon_pareado,
)
from ..dominio.metricas_pronostico import metricas_completas
from ..dominio.puerta_obras import puerta_del_aprendizaje
from ..dominio.util import finite_or_none, write_json_atomic

SCHEMA_INFORME = 'csg-informe-colab-v1'
INFORME_JSON, INFORME_HTML, CARPETA_GRAFICAS = 'informe_colab.json', 'informe_colab.html', 'graficas'
#: 113:RF-39: semilla fija del bootstrap; con la misma, Colab y el equipo dan los mismos intervalos (113:RF-36).
SEMILLA = 20261128
REMUESTRAS = 1000
ALFA = 0.05
#: 113:RF-40: Diebold–Mariano sobre el error absoluto diario con h = 7: la autocorrelación que deja la semana.
HORIZONTE_DM_DIAS = 7
#: 113:RF-41: tramos del error de calibración esperado (Guo et al., ICML 2017).
TRAMOS_CALIBRACION = 10
#: 113:RF-37: Tukey (1977): atípico lo que queda a más de 1,5 rangos intercuartílicos de los cuartiles.
TUKEY = 1.5
#: 113:RF-46: el modelo en uso, si el paquete lo trae, en este fichero de su carpeta ``datos``.
EN_USO = 'en_uso.json'
MEDIDAS_IC = ('mae', 'rmse', 'wape', 'smape', 'sesgo', 'r2', 'mejora_sobre_referencia')
PERFILES = ('semanal', 'perfil_calendario', 'perfil_anclado')
INGENUO = 'ingenuo_estacional'
_NO_SON_CAMPOS = {'texto', 'text', 'prompt', 'respuesta', 'salida'}


# ------------------------------------------------------------------------------------------------- utilidades

def _limpio(valor: Any) -> Any:
    """Lo que va al JSON: sin NaN ni infinitos (``null``) y sin tipos de numpy."""
    if isinstance(valor, Mapping):
        return {str(k): _limpio(v) for k, v in valor.items()}
    if isinstance(valor, (list, tuple)):
        return [_limpio(v) for v in valor]
    if isinstance(valor, np.ndarray):
        return _limpio(valor.tolist())
    if isinstance(valor, (np.bool_, bool)):
        return bool(valor)
    if isinstance(valor, (np.integer,)):
        return int(valor)
    if isinstance(valor, (float, np.floating)):
        return float(valor) if math.isfinite(float(valor)) else None
    return valor


def _leer_json(ruta: Path) -> Any:
    try:
        return json.loads(ruta.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None


#: La cifra finita o None: la utilidad común del proyecto, no una copia (test_util, 2026-11-28).
_num = finite_or_none


# ------------------------------------------------------------------------------------------- descriptiva (RF-37)

def resumen_numerico(valores: Iterable[Any]) -> dict[str, Any]:
    """Tamaño, faltantes, media, desvío, cuantiles y atípicos de Tukey de una columna numérica (113:RF-37)."""
    crudos = list(valores)
    x = np.array([v for v in (_num(c) for c in crudos) if v is not None], dtype=float)
    salida: dict[str, Any] = {'n': len(crudos), 'faltantes': len(crudos) - int(x.size)}
    if not x.size:
        return salida
    q = np.percentile(x, [5, 25, 50, 75, 95])
    riq = q[3] - q[1]
    bajo, alto = q[1] - TUKEY * riq, q[3] + TUKEY * riq
    salida.update(media=float(x.mean()), desvio=float(x.std(ddof=1)) if x.size > 1 else 0.0, minimo=float(x.min()),
                  p05=float(q[0]), p25=float(q[1]), mediana=float(q[2]), p75=float(q[3]), p95=float(q[4]),
                  maximo=float(x.max()), atipicos=int(((x < bajo) | (x > alto)).sum()),
                  limites_atipicos=[float(bajo), float(alto)])
    return salida


def descriptiva_de_filas(filas: Sequence[Mapping[str, Any]], *, maximo_categorias: int = 12) -> dict[str, Any]:
    """Cada campo de una tabla de filas: numéricos con :func:`resumen_numerico`, categóricos con su reparto (113:RF-37).

    El texto libre no se reparte (solo se cuenta su largo): el estudio no repite frases del corpus.
    """
    nombres = list(dict.fromkeys(k for f in filas for k in f))
    campos = {k: [f.get(k) for f in filas] for k in nombres}
    salida: dict[str, Any] = {'filas': len(filas), 'campos': {}}
    for k, vals in sorted(campos.items()):
        presentes = [v for v in vals if v is not None and v != '']
        if k.lower() in _NO_SON_CAMPOS:
            salida['campos'][k] = {'tipo': 'texto', 'faltantes': len(vals) - len(presentes),
                                   'largo': resumen_numerico(len(str(v)) for v in presentes)}
        elif presentes and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in presentes):
            salida['campos'][k] = {'tipo': 'numerico', **resumen_numerico(vals)}
        elif presentes and all(isinstance(v, (str, bool)) for v in presentes):
            reparto = Counter(str(v) for v in presentes)
            fila = {'tipo': 'categorico', 'faltantes': len(vals) - len(presentes), 'distintos': len(reparto)}
            if len(reparto) <= maximo_categorias:
                fila['reparto'] = dict(sorted(reparto.items()))
            salida['campos'][k] = fila
        else:
            salida['campos'][k] = {'tipo': 'compuesto', 'faltantes': len(vals) - len(presentes)}
    return salida


def autocorrelacion(x: np.ndarray, retardo: int) -> float | None:
    """Autocorrelación de una serie a un retardo, sobre los pares con los dos valores (113:RF-37)."""
    x = np.asarray(x, dtype=float)
    if retardo <= 0 or len(x) <= retardo + 2:
        return None
    a, b = x[:-retardo], x[retardo:]
    ok = np.isfinite(a) & np.isfinite(b)
    if ok.sum() < 3 or np.std(a[ok]) == 0 or np.std(b[ok]) == 0:
        return None
    return float(np.corrcoef(a[ok], b[ok])[0, 1])


def estacionalidad(reales: np.ndarray, paso_min: int = 15) -> dict[str, Any]:
    """La fuerza de la estacionalidad diaria y semanal: autocorrelación a 1 y a 7 días, serie a serie (113:RF-37)."""
    por_dia = round(24 * 60 / paso_min)
    dia = [autocorrelacion(s, por_dia) for s in reales]
    semana = [autocorrelacion(s, 7 * por_dia) for s in reales]
    return {'series': len(reales), 'acf_1d': resumen_numerico(dia), 'acf_7d': resumen_numerico(semana)}


def descriptiva_del_paquete(datos: Path | None) -> dict[str, Any]:
    """La descriptiva del dataset que se entrenó, leída de la carpeta ``datos`` de su paquete (113:RF-37)."""
    if datos is None or not Path(datos).is_dir():
        return {'disponible': False, 'motivo': 'el paquete no está junto a los candidatos'}
    datos = Path(datos)
    ficheros = sorted(p for p in datos.rglob('*') if p.is_file())
    salida: dict[str, Any] = {'disponible': True, 'ficheros': len(ficheros),
                              'bytes': sum(p.stat().st_size for p in ficheros)}
    perfil = _leer_json(datos / 'perfil.json')
    if isinstance(perfil, dict):                                            # pronóstico: el perfil de la 104:RF-24
        series = perfil.get('por_serie') or []
        salida['series'] = {
            'objetivos': perfil.get('objetivos'), 'registros': perfil.get('registros'),
            'por_clase': perfil.get('por_clase'),
            **{k: resumen_numerico(s.get(k) for s in series)
               for k in ('dias', 'cobertura_pct', 'nan_pct', 'cero_pct', 'negativos_pct', 'huecos', 'cv',
                         'max_sobre_p95')},
            'atipicos_limpiados': resumen_numerico((s.get('limpieza') or {}).get('atipico') for s in series)}
    corpus = _leer_json(datos / 'corpus.json')
    if isinstance(corpus, list) and corpus and isinstance(corpus[0], dict):    # intérprete
        salida['corpus'] = descriptiva_corpus(corpus)
    grafo = _leer_json(datos / 'grafo.json')
    if isinstance(grafo, dict):                                             # obras
        salida['grafo'] = {k: descriptiva_de_filas(list(v.values()) if isinstance(v, dict) else v)
                           for k, v in grafo.items() if _tabla(v)}
    for ruta in ficheros:
        if ruta.suffix.lower() == '.jsonl':
            filas = []
            with ruta.open(encoding='utf-8', errors='replace') as f:
                for linea in f:
                    if linea.strip() and len(filas) < 50000:
                        try:
                            fila = json.loads(linea)
                        except ValueError:
                            continue
                        if isinstance(fila, dict):
                            filas.append(fila)
            salida.setdefault('jsonl', {})[ruta.relative_to(datos).as_posix()] = descriptiva_de_filas(filas)
    return salida


def _tabla(v: Any) -> bool:
    filas = list(v.values()) if isinstance(v, dict) else v
    return isinstance(filas, list) and bool(filas) and all(isinstance(f, dict) for f in filas)


def descriptiva_corpus(filas: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Particiones, reparto por clase y partición, calidad, largo de las frases y filas sin datos (113:RF-37)."""
    por_parte = Counter(str(r.get('particion')) for r in filas)
    por_clase: dict[str, Counter] = defaultdict(Counter)
    for r in filas:
        por_clase[str(r.get('tarea'))][str(r.get('particion'))] += 1
    datos_por_tipo = Counter(str(d[2]) for r in filas for d in (r.get('datos') or ()) if len(d) >= 3)
    return {'filas': len(filas), 'particiones': dict(sorted(por_parte.items())),
            'por_clase': {k: dict(sorted(v.items())) for k, v in sorted(por_clase.items())},
            'calidad': dict(sorted(Counter(str(r.get('quality')) for r in filas).items())),
            'del_maestro': sum(1 for r in filas if r.get('del_maestro')),
            'largo_frase': resumen_numerico(len(str(r.get('texto') or '')) for r in filas),
            'sin_datos': sum(1 for r in filas if not r.get('datos')),
            'datos_por_tipo': dict(sorted(datos_por_tipo.items()))}


# ---------------------------------------------------------------------------------------------- gráficas (RF-45)

class Graficas:
    """Las figuras del estudio en PNG; sin matplotlib, el estudio sigue con sus cifras y lo dice (113:RF-45)."""

    #: Paleta categórica en orden fijo, la de referencia validada para daltonismo (azul, naranja, aguamarina…).
    COLORES = ('#257de0', '#f47230', '#00b894', '#f2a600', '#ee7fac', '#008a17', '#6a4ce2', '#ec4647')
    GRIS = '#9c9c9c'

    def __init__(self, carpeta: Path | None):
        self.carpeta, self.hechas, self.aviso = carpeta, [], None
        self._plt = None
        if carpeta is None:
            self.aviso = 'sin carpeta de gráficas'
            return
        try:
            import matplotlib
            matplotlib.use('Agg')
            import matplotlib.pyplot as plt
        except ImportError:
            self.aviso = 'matplotlib no está instalado: el estudio va sin gráficas'
            return
        self._plt = plt
        Path(carpeta).mkdir(parents=True, exist_ok=True)

    @property
    def activas(self) -> bool:
        return self._plt is not None

    def nueva(self, ancho: float = 6.4, alto: float = 3.6):
        fig, ax = self._plt.subplots(figsize=(ancho, alto), dpi=110)
        for lado in ('top', 'right'):
            ax.spines[lado].set_visible(False)
        ax.grid(True, color='#e6e6e6', linewidth=0.6)
        ax.set_axisbelow(True)
        return fig, ax

    def guardar(self, fig, nombre: str, titulo: str, *, grupo: str) -> None:
        nombre = ''.join(c if c.isalnum() or c in '-_' else '_' for c in nombre)
        ruta = Path(self.carpeta) / f'{nombre}.png'
        # El nombre del candidato es largo: el título se parte al ancho de la figura para que no se corte.
        fig.suptitle(textwrap.fill(titulo, width=max(30, int(fig.get_figwidth() * 11))), fontsize=9)
        fig.tight_layout()
        fig.savefig(ruta)
        self._plt.close(fig)
        self.hechas.append({'fichero': f'{CARPETA_GRAFICAS}/{ruta.name}', 'titulo': titulo, 'grupo': grupo})

    def color(self, i: int) -> str:
        return self.COLORES[i % len(self.COLORES)]


# ---------------------------------------------------------------------------------------------- pronóstico

def leer_pares(ruta: Path) -> dict[str, Any]:
    """Los pares de prueba de 089:RF-122: series, origen, lo ocurrido y lo pronosticado por método."""
    with np.load(ruta, allow_pickle=False) as z:
        return {'series': [str(s) for s in z['series']], 'origen': str(z['origen']), 'paso_min': int(z['paso_min']),
                'reales': z['reales'].astype(float),
                'modelos': {k[2:]: z[k].astype(float) for k in z.files if k.startswith('m:')}}


def intervalos_bootstrap(reales: np.ndarray, pron: np.ndarray, referencia: np.ndarray | None, *,
                         remuestras: int = REMUESTRAS, semilla: int = SEMILLA) -> dict[str, Any]:
    """113:RF-39: el IC 95 % de cada medida de 089:RF-120 remuestreando series enteras, con la misma ``metricas_completas``."""
    indices = list(range(len(reales)))

    def medidas(idx: Sequence[float]) -> dict[str, float | None]:
        k = [int(i) for i in idx]
        m = metricas_completas([(reales[i], pron[i]) for i in k],
                               referencia=None if referencia is None else [(reales[i], referencia[i]) for i in k])
        return {n: m.get(n) for n in MEDIDAS_IC if n in m}

    return bootstrap_agrupado_varios([float(i) for i in indices], indices, estadistico=medidas,
                                     remuestras=remuestras, semilla=semilla)


def perdidas_diarias(reales: np.ndarray, a: np.ndarray, b: np.ndarray, paso_min: int = 15
                     ) -> tuple[list[float], list[float]]:
    """El error absoluto medio de cada día en todas las series, en los mismos instantes para A y para B (113:RF-40)."""
    por_dia = round(24 * 60 / paso_min)
    ok = np.isfinite(reales) & np.isfinite(a) & np.isfinite(b)
    ea, eb = np.where(ok, np.abs(a - reales), np.nan), np.where(ok, np.abs(b - reales), np.nan)
    la, lb = [], []
    for d in range(math.ceil(reales.shape[1] / por_dia)):
        sa, sb = ea[:, d * por_dia:(d + 1) * por_dia], eb[:, d * por_dia:(d + 1) * por_dia]
        if np.isfinite(sa).any():
            la.append(float(np.nanmean(sa)))
            lb.append(float(np.nanmean(sb)))
    return la, lb


def contraste_dm(reales: np.ndarray, a: np.ndarray, b: np.ndarray, *, alternativa: str, paso_min: int = 15
                 ) -> dict[str, Any]:
    """113:RF-40: Diebold–Mariano con HLN sobre el error absoluto diario; ``menor`` contrasta que A yerra menos."""
    la, lb = perdidas_diarias(reales, a, b, paso_min)
    h = min(HORIZONTE_DM_DIAS, len(la) - 1)
    if h < 1 or len(la) < 3:
        return {'status': 'BLOQUEADO_POR_DATOS', 'dias': len(la)}
    try:
        return {**diebold_mariano(la, lb, horizonte=h, alternativa=alternativa), 'dias': len(la)}
    except ValueError as exc:
        return {'status': 'BLOQUEADO_POR_DATOS', 'dias': len(la), 'motivo': str(exc)}


def _con_holm(contrastes: dict[str, dict]) -> dict[str, dict]:
    validos = {k: v['p'] for k, v in contrastes.items() if v.get('status') == 'OK'}
    ajustados = ajustar_holm(validos) if validos else {}
    for k, v in contrastes.items():
        if k in ajustados:
            v['p_holm'] = ajustados[k]
            v['significativo'] = ajustados[k] < ALFA
    return contrastes


def estudio_pronostico(carpeta: Path, graficas: Graficas, etiqueta: str, *, remuestras: int = REMUESTRAS,
                       semilla: int = SEMILLA) -> dict[str, Any]:
    """La competición de la 089 de un candidato con su estadística (113:RF-38 a RF-40, RF-45, RF-47)."""
    comp = _leer_json(carpeta / 'competicion.json') or {}
    horizonte = f"{comp.get('horizonte_dias')}d"
    filas = []
    for clase, grupo in (('modelo', comp.get('modelos') or {}), ('perfil', comp.get('perfiles') or {}),
                         ('referencia', comp.get('referencias') or {})):
        for nombre, e in sorted(grupo.items()):
            metricas = e.get('metricas') or {}
            # 089:RF-129: el combinado con el perfil es un conjunto más, con sus pesos por tramo del horizonte.
            filas.append({'metodo': nombre, 'clase': 'conjunto' if nombre in ('conjunto', 'combinado') else clase,
                          'status': e.get('status', 'EVALUADO'), 'motivo': e.get('motivo'),
                          'wape_prueba': e.get('wape_prueba'), 'wape_eleccion': e.get('wape_eleccion'),
                          'error_maxima': e.get('error_maxima'), 'cobertura': e.get('cobertura'),
                          'puerta': e.get('puerta'), 'supera_puerta': e.get('supera_puerta'),
                          'metricas': metricas.get(horizonte) or (metricas[max(metricas)] if metricas else {}),
                          'metricas_por_horizonte': metricas, 'wape_por_horizonte': e.get('wape_por_horizonte'),
                          'tiempos': e.get('tiempos'), 'miembros': e.get('miembros'),
                          'pesos_por_tramo': e.get('pesos_por_tramo')})
    perfil = comp.get('mejor_perfil')
    salida: dict[str, Any] = {'tipo': 'pronostico', 'status': comp.get('status'), 'ganador': comp.get('ganador'),
                              'motivo': comp.get('motivo'), 'mejor_perfil': perfil, 'origenes': comp.get('origenes'),
                              'particiones': {'eleccion': (comp.get('origenes') or [])[:-1],
                                              'prueba': (comp.get('origenes') or [])[-1:]},
                              'objetivos': comp.get('objetivos'), 'horizonte': horizonte, 'metodos': filas}
    ruta = carpeta / ((comp.get('pares_prueba') or {}).get('fichero') or 'competicion_pares.npz')
    if not ruta.is_file():
        salida['inferencial'] = {'disponible': False,
                                 'motivo': 'la competición no dejó sus pares de prueba'}
        return salida
    pares = leer_pares(ruta)
    reales, modelos, paso = pares['reales'], pares['modelos'], pares['paso_min']
    salida['estacionalidad'] = estacionalidad(reales, paso)
    salida['reales'] = resumen_numerico(reales[np.isfinite(reales)].tolist())
    ref = modelos.get(perfil)
    salida['intervalos'] = {n: intervalos_bootstrap(reales, p, ref, remuestras=remuestras, semilla=semilla)
                            for n, p in sorted(modelos.items())}
    aprendidos = sorted(n for n in modelos if n not in PERFILES and n != INGENUO)
    frente_perfil = _con_holm({n: contraste_dm(reales, modelos[n], ref, alternativa='menor', paso_min=paso)
                               for n in aprendidos if ref is not None})
    frente_ingenuo = _con_holm({n: contraste_dm(reales, modelos[n], modelos[INGENUO], alternativa='menor',
                                                paso_min=paso) for n in aprendidos if INGENUO in modelos})
    entre = _con_holm({f'{a}|{b}': contraste_dm(reales, modelos[a], modelos[b], alternativa='dos_colas',
                                                paso_min=paso)
                       for i, a in enumerate(aprendidos) for b in aprendidos[i + 1:]})
    salida['inferencial'] = {'disponible': True, 'origen_prueba': pares['origen'], 'series': len(pares['series']),
                             'diebold_mariano': {'frente_al_perfil': frente_perfil, 'frente_al_ingenuo': frente_ingenuo,
                                                 'entre_modelos': entre}}
    evaluados = {f['metodo']: f['wape_prueba'] for f in filas if f['wape_prueba'] is not None and f['metodo'] in modelos}
    mejor = comp.get('ganador') or (min((n for n in evaluados if n in aprendidos), key=evaluados.get, default=None))
    if mejor:
        e = (modelos[mejor] - reales)[np.isfinite(reales) & np.isfinite(modelos[mejor])]
        salida['residuos'] = {'metodo': mejor, **resumen_numerico(e.tolist())}
        salida['residuos']['por_hora'] = _residuo_por_hora(reales, modelos[mejor], paso)
    if graficas.activas:
        _graficas_pronostico(graficas, etiqueta, salida, pares, mejor, perfil)
    return salida


def _residuo_por_hora(reales: np.ndarray, pron: np.ndarray, paso: int) -> list[float | None]:
    por_hora = round(60 / paso)
    e = pron - reales
    salida = []
    for h in range(24):
        cols = [c for c in range(reales.shape[1]) if (c // por_hora) % 24 == h]
        v = e[:, cols]
        salida.append(float(np.nanmean(v)) if np.isfinite(v).any() else None)
    return salida


def _graficas_pronostico(g: Graficas, etiqueta: str, est: dict, pares: dict, mejor: str | None,
                         perfil: str | None) -> None:
    reales, modelos = pares['reales'], pares['modelos']
    ic = est['intervalos']
    nombres = sorted(ic, key=lambda n: (ic[n]['medidas'].get('wape') or {}).get('valor') or math.inf)
    fig, ax = g.nueva(6.4, 0.35 * len(nombres) + 1.2)
    for i, n in enumerate(nombres):
        m = ic[n]['medidas'].get('wape') or {}
        if m.get('valor') is None:
            continue
        color = g.GRIS if n in PERFILES or n == INGENUO else g.color(0)
        ax.barh(i, m['valor'], color=color, height=0.6)
        if m.get('ic95'):
            ax.plot(m['ic95'], [i, i], color='#191919', linewidth=1.2)
    ax.set_yticks(range(len(nombres)), nombres, fontsize=8)
    ax.set_xlabel('WAPE en la prueba (IC 95 % por bootstrap de series)')
    g.guardar(fig, f'{etiqueta}_wape', f'{etiqueta}: WAPE por método', grupo=etiqueta)
    if mejor:
        ok = np.isfinite(reales) & np.isfinite(modelos[mejor])
        y, p = reales[ok], modelos[mejor][ok]
        paso = max(1, len(y) // 5000)
        fig, ax = g.nueva(4.6, 4.2)
        ax.scatter(y[::paso], p[::paso], s=4, alpha=0.4, color=g.color(0))
        lim = [float(min(y.min(), p.min())), float(max(y.max(), p.max()))]
        ax.plot(lim, lim, color='#666666', linewidth=1)
        ax.set_xlabel('real')
        ax.set_ylabel(f'pronóstico de {mejor}')
        g.guardar(fig, f'{etiqueta}_predicho_real', f'{etiqueta}: predicho frente a real ({mejor})', grupo=etiqueta)
        fig, ax = g.nueva()
        ax.hist(p - y, bins=60, color=g.color(0))
        ax.set_xlabel('residuo (pronóstico − real)')
        g.guardar(fig, f'{etiqueta}_residuos', f'{etiqueta}: residuos de {mejor}', grupo=etiqueta)
        fig, ax = g.nueva()
        for i, n in enumerate([mejor, perfil]):
            if n in modelos:
                v = _residuo_por_hora(reales, modelos[n], pares['paso_min'])
                ax.plot(range(24), [np.nan if x is None else x for x in v], color=g.color(i) if i == 0 else g.GRIS,
                        linewidth=2, label=n)
        ax.axhline(0, color='#666666', linewidth=0.8)
        ax.set_xlabel('hora del día')
        ax.set_ylabel('residuo medio')
        ax.legend(fontsize=8, frameon=False)
        g.guardar(fig, f'{etiqueta}_residuo_hora', f'{etiqueta}: sesgo por hora del día', grupo=etiqueta)
        semana = min(reales.shape[1], 7 * round(24 * 60 / pares['paso_min']))
        fig, ax = g.nueva(7.2, 3.2)
        ax.plot(reales[0, :semana], color='#191919', linewidth=1.4, label='real')
        for i, n in enumerate([mejor, perfil]):
            if n in modelos:
                ax.plot(modelos[n][0, :semana], color=g.color(i) if i == 0 else g.GRIS, linewidth=1.2, label=n)
        ax.set_xlabel(f"instantes de {pares['paso_min']} min desde el origen de prueba")
        ax.legend(fontsize=8, frameon=False)
        g.guardar(fig, f'{etiqueta}_serie', f"{etiqueta}: primera semana de la serie {pares['series'][0]}",
                  grupo=etiqueta)


# ---------------------------------------------------------------------------------------------- intérprete

def clasificacion(predicciones: Sequence[Mapping[str, Any]], *, ninguna: str = 'ninguna') -> dict[str, Any]:
    """113:RF-41: exactitud con Wilson, P/R/F1 por clase, macro-F1, matriz de confusión, abstención y calibración."""
    n = len(predicciones)
    reales = [str(p['real']) for p in predicciones]
    vistas = [str(p['predicha']) for p in predicciones]
    clases = sorted(set(reales) | set(vistas))
    aciertos = sum(r == v for r, v in zip(reales, vistas))
    por_clase = {}
    for c in clases:
        vp = sum(r == c and v == c for r, v in zip(reales, vistas))
        fp = sum(r != c and v == c for r, v in zip(reales, vistas))
        fn = sum(r == c and v != c for r, v in zip(reales, vistas))
        precision = vp / (vp + fp) if vp + fp else None
        exhaustividad = vp / (vp + fn) if vp + fn else None
        f1 = 2 * vp / (2 * vp + fp + fn) if vp + fp + fn else None
        por_clase[c] = {'soporte': vp + fn, 'precision': precision, 'exhaustividad': exhaustividad, 'f1': f1}
    con_soporte = [v['f1'] for v in por_clase.values() if v['soporte'] and v['f1'] is not None]
    indice = {c: i for i, c in enumerate(clases)}
    matriz = [[0] * len(clases) for _ in clases]
    for r, v in zip(reales, vistas):
        matriz[indice[r]][indice[v]] += 1
    abst = sum(v == ninguna for v in vistas)
    ordenes = [(r, v) for r, v in zip(reales, vistas) if r != ninguna]
    conf = np.array([float(p.get('confianza') or 0.0) for p in predicciones])
    acierto = np.array([r == v for r, v in zip(reales, vistas)], dtype=float)
    return {'n': n, 'exactitud': aciertos / n if n else None, 'exactitud_ic95': list(intervalo_wilson(aciertos, n)),
            'macro_f1': float(np.mean(con_soporte)) if con_soporte else None, 'por_clase': por_clase,
            'matriz_confusion': {'clases': clases, 'filas_real_columnas_predicha': matriz},
            'abstencion': {'predicha_ninguna': abst / n if n else None,
                           'ordenes_tragadas': (sum(v == ninguna for _r, v in ordenes) / len(ordenes)
                                                if ordenes else None),
                           'exhaustividad_ninguna': (por_clase.get(ninguna) or {}).get('exhaustividad')},
            'calibracion': calibracion(conf, acierto)}


def calibracion(confianza: np.ndarray, acierto: np.ndarray, tramos: int = TRAMOS_CALIBRACION) -> dict[str, Any]:
    """113:RF-41: error de calibración esperado en tramos iguales de confianza y Brier de la clase predicha."""
    n = len(confianza)
    if not n:
        return {'ece': None, 'brier': None, 'tramos': []}
    filas, ece = [], 0.0
    for k in range(tramos):
        bajo, alto = k / tramos, (k + 1) / tramos
        dentro = (confianza > bajo) & (confianza <= alto) if k else (confianza >= bajo) & (confianza <= alto)
        m = int(dentro.sum())
        if m:
            c, a = float(confianza[dentro].mean()), float(acierto[dentro].mean())
            ece += m / n * abs(a - c)
            filas.append({'desde': bajo, 'hasta': alto, 'n': m, 'confianza_media': c, 'exactitud': a})
    return {'ece': ece, 'brier': float(np.mean((confianza - acierto) ** 2)), 'tramos': filas}


def selectiva(predicciones: Sequence[Mapping[str, Any]], umbrales: Sequence[float]) -> dict[str, dict]:
    """113:RF-47: por umbral de confianza, la cobertura y el acierto de lo que se ejecutaría solo, con su Wilson."""
    n = len(predicciones)
    salida = {}
    for u in umbrales:
        cubiertas = [p for p in predicciones if float(p.get('confianza') or 0) >= u]
        aciertos = sum(str(p['real']) == str(p['predicha']) for p in cubiertas)
        salida[str(u)] = {'cobertura': len(cubiertas) / n if n else None, 'cubiertas': len(cubiertas),
                          'acierto': aciertos / len(cubiertas) if cubiertas else None,
                          'limite_inferior': intervalo_wilson(aciertos, len(cubiertas))[0]}
    return salida


def estudio_interprete(carpeta: Path, graficas: Graficas, etiqueta: str, *, remuestras: int = REMUESTRAS,
                       semilla: int = SEMILLA) -> dict[str, Any]:
    """La selección del intérprete de un candidato con su estadística (113:RF-41, RF-42, RF-45, RF-47)."""
    from .asistente.destilacion_integral import (
        ACIERTO_DEL_UMBRAL,
        CARPETA_PREDICCIONES,
        COBERTURA_MINIMA,
        UMBRALES,
    )
    from .asistente.maestro_real import NINGUNA

    base = carpeta / 'interprete' if (carpeta / 'interprete').is_dir() else carpeta
    seleccion = _leer_json(base / 'seleccion.json') or []
    elegido = _leer_json(base / 'ganador_seleccion.json') or {}
    nombre_elegido = f"{elegido.get('metodo')}-{elegido.get('semilla')}"
    candidatos, preds = [], {}
    for c in seleccion:
        nombre = f"{c.get('metodo')}-{c.get('semilla')}"
        p = _leer_json(base / CARPETA_PREDICCIONES / f'{nombre}.json')
        fila = {'candidato': nombre, 'metodo': c.get('metodo'), 'semilla': c.get('semilla'),
                'elegido': nombre == nombre_elegido,
                **{k: (c.get('seleccion') or {}).get(k) for k in ('acierto_tarea', 'f1_datos', 'macro_tarea')}}
        if isinstance(p, list) and p:
            preds[nombre] = p
            fila['clasificacion'] = clasificacion(p, ninguna=NINGUNA)
            fila['selectiva'] = selectiva(p, UMBRALES)
            acierto = [float(str(x['real']) == str(x['predicha'])) for x in p]

            def medidas(idx: Sequence[float], _p=p) -> dict[str, float | None]:
                sub = [_p[int(i)] for i in idx]
                m = clasificacion(sub, ninguna=NINGUNA)
                return {'exactitud': m['exactitud'], 'macro_f1': m['macro_f1']}

            fila['intervalos'] = bootstrap_agrupado_varios([float(i) for i in range(len(p))],
                                                           [x.get('id') or i for i, x in enumerate(p)],
                                                           estadistico=medidas, remuestras=remuestras,
                                                           semilla=semilla)
            fila['aciertos'] = int(sum(acierto))
        candidatos.append(fila)
    mcnemar = {}
    if nombre_elegido in preds:
        ref = {x.get('id'): str(x['real']) == str(x['predicha']) for x in preds[nombre_elegido]}
        for nombre, p in preds.items():
            if nombre == nombre_elegido:
                continue
            otro = {x.get('id'): str(x['real']) == str(x['predicha']) for x in p}
            comunes = [k for k in ref if k in otro]
            b = sum(ref[k] and not otro[k] for k in comunes)
            c = sum(otro[k] and not ref[k] for k in comunes)
            mcnemar[nombre] = {'status': 'OK', 'prueba': 'mcnemar_exacta', 'n': len(comunes),
                               'solo_elegido': b, 'solo_otro': c, 'p': mcnemar_exacta(b, c)}
        _con_holm(mcnemar)
    salida = {'tipo': 'interprete', 'elegido': nombre_elegido, 'candidatos': candidatos,
              'inferencial': {'mcnemar_frente_al_elegido': mcnemar},
              'puertas_equipo': {'acierto_del_umbral': ACIERTO_DEL_UMBRAL, 'cobertura_minima': COBERTURA_MINIMA,
                                 'umbrales': list(UMBRALES)}}
    validacion = _leer_json(base / 'validacion_colab.json')
    if isinstance(validacion, dict):
        salida['validacion_cruzada'] = validacion.get('informe')
    if graficas.activas and nombre_elegido in preds:
        _graficas_interprete(graficas, etiqueta, next(f for f in candidatos if f['candidato'] == nombre_elegido),
                             candidatos)
    return salida


def _graficas_interprete(g: Graficas, etiqueta: str, elegido: dict, candidatos: list[dict]) -> None:
    cl = elegido['clasificacion']
    clases, m = cl['matriz_confusion']['clases'], np.array(cl['matriz_confusion']['filas_real_columnas_predicha'])
    lado = 0.32 * len(clases) + 2.4
    fig, ax = g.nueva(lado + 1.0, lado)
    ax.grid(False)
    filas = m.sum(axis=1, keepdims=True)
    im = ax.imshow(np.divide(m, filas, out=np.zeros_like(m, dtype=float), where=filas > 0), cmap='Blues', vmin=0,
                   vmax=1)
    ax.set_xticks(range(len(clases)), clases, rotation=90, fontsize=6)
    ax.set_yticks(range(len(clases)), clases, fontsize=6)
    ax.set_xlabel('predicha')
    ax.set_ylabel('real')
    fig.colorbar(im, ax=ax, fraction=0.04)
    g.guardar(fig, f'{etiqueta}_confusion', f"{etiqueta}: matriz de confusión de {elegido['candidato']} (por fila)",
              grupo=etiqueta)
    fig, ax = g.nueva(4.6, 4.2)
    tramos = cl['calibracion']['tramos']
    ax.plot([0, 1], [0, 1], color='#666666', linewidth=1)
    ax.plot([t['confianza_media'] for t in tramos], [t['exactitud'] for t in tramos], marker='o', markersize=5,
            color=g.color(0), linewidth=2)
    ax.set_xlabel('confianza')
    ax.set_ylabel('exactitud')
    g.guardar(fig, f'{etiqueta}_fiabilidad', f"{etiqueta}: fiabilidad (ECE {cl['calibracion']['ece']:.3f})",
              grupo=etiqueta)
    f1 = sorted(((c, v['f1']) for c, v in cl['por_clase'].items() if v['soporte'] and v['f1'] is not None),
                key=lambda x: x[1])
    fig, ax = g.nueva(6.4, 0.22 * len(f1) + 1.2)
    ax.barh(range(len(f1)), [x[1] for x in f1], color=g.color(0), height=0.6)
    ax.set_yticks(range(len(f1)), [x[0] for x in f1], fontsize=6)
    ax.set_xlim(0, 1)
    ax.set_xlabel('F1')
    g.guardar(fig, f'{etiqueta}_f1', f'{etiqueta}: F1 por clase', grupo=etiqueta)
    con = [c for c in candidatos if c.get('clasificacion')]
    fig, ax = g.nueva(6.4, 0.35 * len(con) + 1.2)
    for i, c in enumerate(con):
        ic = (c['intervalos']['medidas'].get('exactitud') or {}).get('ic95')
        ax.barh(i, c['clasificacion']['exactitud'], color=g.color(0) if c['elegido'] else g.GRIS, height=0.6)
        if ic:
            ax.plot(ic, [i, i], color='#191919', linewidth=1.2)
    ax.set_yticks(range(len(con)), [c['candidato'] for c in con], fontsize=8)
    ax.set_xlabel('exactitud en la selección (IC 95 %)')
    g.guardar(fig, f'{etiqueta}_candidatos', f'{etiqueta}: candidatos por método y semilla', grupo=etiqueta)


# ---------------------------------------------------------------------------------------------- obras, PINN, QLoRA

APRENDIDOS_OBRAS = ('gatv2', 'maskable_ppo', 'masac')


def _resultado_de_obras(carpeta: Path) -> tuple[Path, dict] | None:
    for ruta in sorted(carpeta.rglob('*.json')):
        if ruta.name == 'candidato.json':
            continue
        d = _leer_json(ruta)
        if isinstance(d, dict) and isinstance(d.get('escalera'), dict) and isinstance(d.get('nsga2'), dict):
            return ruta, d
    return None


def estudio_obras(carpeta: Path, graficas: Graficas, etiqueta: str) -> dict[str, Any]:
    """113:RF-43: cada control de obras con su norma, costo, tensión mínima, retorno y curva; y la puerta de la 074."""
    hallado = _resultado_de_obras(carpeta)
    if hallado is None:
        return {'tipo': 'obras', 'status': 'SIN_RESULTADO'}
    _ruta, d = hallado
    controles = {}
    for k, c in d.items():
        if isinstance(c, dict) and 'costo' in c and ('en_norma' in c or 'error' in c):
            controles[k] = {'en_norma': c.get('en_norma'), 'costo': c.get('costo'), 'vm_min': c.get('vm_min'),
                            'obras': len(c['obras']) if isinstance(c.get('obras'), list) else c.get('obras'),
                            'retorno': c.get('retorno'), 'costo_maniobras': c.get('costo_maniobras'),
                            'alimentadores_en_norma': c.get('alimentadores_en_norma'),
                            'alimentadores': c.get('alimentadores'), 'segundos': c.get('segundos'),
                            'error': c.get('error')}
    aprendido = next((k for k in APRENDIDOS_OBRAS if k in controles), None)
    curva = (d.get(aprendido) or {}).get('curva') if aprendido else None
    salida: dict[str, Any] = {'tipo': 'obras', 'aprendido': aprendido, 'controles': controles}
    if curva:
        x = [float(v) for v in curva]
        salida['curva'] = {'iteraciones': len(x), 'inicial': x[0], 'final': x[-1], 'maximo': max(x),
                           'mejora': x[-1] - x[0], 'valores': x}
    if aprendido and controles[aprendido].get('error') is None:
        salida['puerta'] = {ref: puerta_del_aprendizaje([d[aprendido]], [d[ref]])
                            for ref in ('nsga2', 'escalera') if isinstance(d.get(ref), dict)}
    if 'masac_supera_al_azar' in d:
        salida['supera_al_azar'] = bool(d['masac_supera_al_azar'])
    if graficas.activas:
        if curva:
            fig, ax = graficas.nueva()
            ax.plot(range(1, len(curva) + 1), curva, color=graficas.color(0), linewidth=2)
            ax.set_xlabel('iteración')
            ax.set_ylabel('retorno medio')
            graficas.guardar(fig, f'{etiqueta}_curva', f'{etiqueta}: curva de aprendizaje de {aprendido}',
                             grupo=etiqueta)
        nombres = [k for k, c in controles.items() if c.get('costo') is not None]
        fig, ax = graficas.nueva(6.4, 0.35 * len(nombres) + 1.2)
        for i, k in enumerate(nombres):
            ax.barh(i, controles[k]['costo'], height=0.6,
                    color=graficas.color(0) if k == aprendido else graficas.GRIS)
        ax.set_yticks(range(len(nombres)), nombres, fontsize=8)
        ax.set_xlabel('costo de obras')
        graficas.guardar(fig, f'{etiqueta}_costos', f'{etiqueta}: costo de obras por control', grupo=etiqueta)
    return salida


def _informe_pinn(carpeta: Path) -> dict | None:
    for ruta in sorted(carpeta.rglob('*.json')):
        d = _leer_json(ruta)
        if isinstance(d, dict) and isinstance((d.get('metricas') or {}).get('global'), dict) \
                and 'mae_v' in d['metricas']['global']:
            return d
    return None


def estudio_pinn(carpeta: Path, graficas: Graficas, etiqueta: str) -> dict[str, Any]:
    """113:RF-44: los errores de tensión y residuo frente a DIgSILENT, como los da la puerta de la PINN."""
    d = _informe_pinn(carpeta) or {}
    metricas = d.get('metricas') or {}
    familias = {k: v for k, v in metricas.items() if k != 'global' and isinstance(v, dict)}
    salida = {'tipo': 'pinn', 'global': metricas.get('global'), 'por_familia': familias,
              'unidades': d.get('unidades'), 'fallos': d.get('fallos'), 'promovido': d.get('promovido')}
    if graficas.activas and familias:
        nombres = sorted(familias)
        fig, ax = graficas.nueva(6.4, 3.6)
        ancho = 0.27
        for j, (clave, texto) in enumerate((('mae_v', 'candidato'), ('mae_fisica', 'física'),
                                            ('mae_activo', 'en uso'))):
            ax.bar([i + (j - 1) * ancho for i in range(len(nombres))],
                   [familias[n].get(clave) or 0 for n in nombres], width=ancho, label=texto,
                   color=graficas.color(j) if j == 0 else (graficas.GRIS if j == 1 else graficas.color(1)))
        ax.set_xticks(range(len(nombres)), nombres, rotation=30, fontsize=7)
        ax.set_ylabel('MAE de tensión (p.u.)')
        ax.legend(fontsize=8, frameon=False)
        graficas.guardar(fig, f'{etiqueta}_familias', f'{etiqueta}: error de tensión por familia', grupo=etiqueta)
    return salida


def estudio_redaccion(carpeta: Path, graficas: Graficas, etiqueta: str) -> dict[str, Any]:
    """113:RF-44: la curva de pérdida del QLoRA por época; su puerta (pérdida frente a la base) es local."""
    m = _leer_json(carpeta / 'training_manifest.json') or {}
    perdidas = [_num(c.get('loss_media')) for c in m.get('checkpoints') or []]
    salida = {'tipo': 'redaccion', 'status': m.get('status'), 'curva': perdidas}
    if graficas.activas and any(p is not None for p in perdidas):
        fig, ax = graficas.nueva()
        ax.plot(range(1, len(perdidas) + 1), [np.nan if p is None else p for p in perdidas], marker='o',
                markersize=6, color=graficas.color(0), linewidth=2)
        ax.set_xlabel('época')
        ax.set_ylabel('pérdida media')
        graficas.guardar(fig, f'{etiqueta}_perdida', f'{etiqueta}: curva de pérdida', grupo=etiqueta)
    return salida


def tipo_de_estudio(carpeta: Path) -> str:
    """Qué estudio toca a un candidato, por lo que dejó su orden de ``tools/`` (no por el nombre de la familia)."""
    carpeta = Path(carpeta)
    if (carpeta / 'competicion.json').is_file():
        return 'pronostico'
    if (carpeta / 'interprete' / 'seleccion.json').is_file() or (carpeta / 'seleccion.json').is_file():
        return 'interprete'
    if (carpeta / 'training_manifest.json').is_file():
        return 'redaccion'
    if _resultado_de_obras(carpeta) is not None:
        return 'obras'
    if _informe_pinn(carpeta) is not None:
        return 'pinn'
    return 'sin_estudio'


# ---------------------------------------------------------------------------------------------- veredicto (RF-47)

def veredicto(estudio: Mapping[str, Any]) -> dict[str, Any]:
    """113:RF-47, RF-48: las puertas del equipo de la familia sobre lo medido en Colab; informa y no activa nada."""
    tipo = estudio.get('tipo')
    puertas: list[dict[str, Any]] = []
    solo_en_equipo: list[str] = []
    if tipo == 'pronostico':
        ganador = estudio.get('ganador')
        puertas.append({'puerta': 'precision_minima', 'regla': '089:RF-63 a RF-65: WAPE 2 % mejor que el perfil, '
                        'máxima no peor y cobertura q05–q95 entre 0,85 y 0,95', 'pasa': ganador is not None,
                        'detalle': estudio.get('motivo')})
        dm = (((estudio.get('inferencial') or {}).get('diebold_mariano') or {}).get('frente_al_perfil') or {})
        if ganador and ganador in dm:
            puertas.append({'puerta': 'significancia', 'regla': 'Diebold–Mariano frente al perfil, Holm, α = 0,05',
                            'pasa': bool(dm[ganador].get('significativo')), 'informa': True})
        solo_en_equipo.append('la puerta local vuelve a medir con la misma orden y el mismo dataset (089)')
    elif tipo == 'interprete':
        elegido = next((c for c in estudio.get('candidatos') or [] if c.get('elegido')), None)
        pe = estudio.get('puertas_equipo') or {}
        sel = (elegido or {}).get('selectiva') or {}
        cumple = [u for u, s in sel.items() if s['cubiertas'] and s['limite_inferior'] >= pe.get('acierto_del_umbral', 1)
                  and (s['cobertura'] or 0) >= pe.get('cobertura_minima', 1)]
        puertas.append({'puerta': 'precision_minima', 'regla': '069:RF-35: con algún umbral, acierto con Wilson ≥ '
                        f"{pe.get('acierto_del_umbral')} y cobertura ≥ {pe.get('cobertura_minima')} (en la selección, "
                        'sin calibrar)', 'pasa': bool(cumple), 'detalle': {'umbrales_que_cumplen': cumple}})
        solo_en_equipo += ['calibración del umbral', 'pruebas selladas', 'rechazo de los mensajes reservados',
                           'no regresión con McNemar frente al modelo en uso sobre las órdenes humanas (069:RF-38)']
    elif tipo == 'obras':
        p = (estudio.get('puerta') or {}).get('nsga2')
        puertas.append({'puerta': 'precision_minima', 'regla': '074:RF-6: 100 % en norma y costo no peor que NSGA-II '
                        '(aquí, en la red de entrenamiento)', 'pasa': bool(p and p.get('sigue')),
                        'detalle': (p or {}).get('motivo')})
        if 'supera_al_azar' in estudio:
            puertas.append({'puerta': 'supera_al_azar', 'regla': '114: el retorno de MASAC supera al del azar',
                            'pasa': estudio['supera_al_azar']})
        solo_en_equipo.append('redes no vistas con la separación sellada (tools/madrl_puerta.py aplicar) y '
                              'confirmación en DIgSILENT en un proyecto de prueba')
    elif tipo == 'pinn':
        fallos = estudio.get('fallos')
        puertas.append({'puerta': 'precision_minima', 'regla': '045:RF-16: las puertas del informe de la PINN',
                        'pasa': fallos is not None and not fallos, 'detalle': fallos})
    elif tipo == 'redaccion':
        solo_en_equipo.append('pérdida frente a la base, salidas limpias e intérprete (asistente_qlora.py evaluar)')
    decisivas = [p for p in puertas if not p.get('informa')]
    return {'pasa': bool(decisivas) and all(p['pasa'] for p in decisivas), 'puertas': puertas,
            'solo_en_equipo': solo_en_equipo, 'informativo': True,
            'nota': 'informativo: la puerta que activa es la local de su familia'}


# ---------------------------------------------------------------------------------------------- candidato y corrida

def estudiar_candidato(carpeta: Path | str, graficas: Graficas, *, remuestras: int = REMUESTRAS,
                       semilla: int = SEMILLA) -> dict[str, Any]:
    """El estudio de un candidato, con su manifiesto, su estudio por tipo y su veredicto."""
    carpeta = Path(carpeta)
    m = _leer_json(carpeta / 'candidato.json') or {}
    etiqueta = carpeta.name
    tipo = tipo_de_estudio(carpeta)
    if tipo == 'pronostico':
        est = estudio_pronostico(carpeta, graficas, etiqueta, remuestras=remuestras, semilla=semilla)
    elif tipo == 'interprete':
        est = estudio_interprete(carpeta, graficas, etiqueta, remuestras=remuestras, semilla=semilla)
    elif tipo == 'obras':
        est = estudio_obras(carpeta, graficas, etiqueta)
    elif tipo == 'pinn':
        est = estudio_pinn(carpeta, graficas, etiqueta)
    elif tipo == 'redaccion':
        est = estudio_redaccion(carpeta, graficas, etiqueta)
    else:
        est = {'tipo': tipo, 'motivo': 'la orden de su familia no dejó un informe que este estudio conozca'}
    return {'candidato': etiqueta, 'familia': m.get('familia'), 'semilla': m.get('semilla'),
            'paquete': m.get('paquete'), 'revision': m.get('revision'), 'entorno': m.get('entorno'),
            'hiperparametros': m.get('hiperparametros'), 'estudio': est, 'veredicto': veredicto(est)}


def _clave_benchmark(est: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Las filas de benchmark de un candidato: cada método o control con su medida principal (113:RF-46)."""
    tipo = est.get('tipo')
    if tipo == 'pronostico':
        ic = est.get('intervalos') or {}
        return [{'metodo': f['metodo'], 'clase': f['clase'], 'wape_prueba': f.get('wape_prueba'),
                 'wape_ic95': ((ic.get(f['metodo']) or {}).get('medidas', {}).get('wape') or {}).get('ic95'),
                 'mae': (f.get('metricas') or {}).get('mae'), 'rmse': (f.get('metricas') or {}).get('rmse'),
                 'r2': (f.get('metricas') or {}).get('r2'), 'error_maxima': f.get('error_maxima'),
                 'cobertura': f.get('cobertura'), 'supera_puerta': f.get('supera_puerta'),
                 'prediccion_s_por_objetivo': (f.get('tiempos') or {}).get('prediccion_s_por_objetivo')}
                for f in est.get('metodos') or []]
    if tipo == 'interprete':
        return [{'metodo': c['candidato'], 'clase': 'elegido' if c['elegido'] else 'candidato',
                 'exactitud': (c.get('clasificacion') or {}).get('exactitud', c.get('acierto_tarea')),
                 'exactitud_ic95': (c.get('clasificacion') or {}).get('exactitud_ic95'),
                 'macro_f1': (c.get('clasificacion') or {}).get('macro_f1'), 'f1_datos': c.get('f1_datos'),
                 'ece': ((c.get('clasificacion') or {}).get('calibracion') or {}).get('ece')}
                for c in est.get('candidatos') or []]
    if tipo == 'obras':
        return [{'metodo': k, 'clase': 'aprendido' if k == est.get('aprendido') else 'referencia', **c}
                for k, c in (est.get('controles') or {}).items()]
    if tipo == 'pinn':
        g = est.get('global') or {}
        return [{'metodo': n, 'clase': c, 'mae_v': g.get(k)}
                for n, c, k in (('candidato', 'aprendido', 'mae_v'), ('física', 'referencia', 'mae_fisica'),
                                ('en uso', 'en_uso', 'mae_activo'))]
    if tipo == 'redaccion':
        curva = [p for p in est.get('curva') or [] if p is not None]
        return [{'metodo': 'qlora', 'clase': 'aprendido', 'perdida_final': curva[-1] if curva else None}]
    return []


def _robustez(candidatos: Sequence[Mapping[str, Any]], *, semilla: int = SEMILLA) -> dict[str, Any]:
    """113:RF-47: entre semillas, cuántas pasan la puerta de su familia y la dispersión de su medida principal."""
    pasan = [bool(c['veredicto']['pasa']) for c in candidatos]
    salida: dict[str, Any] = {'semillas': [c.get('semilla') for c in candidatos], 'pasan': sum(pasan),
                              'robusto': bool(pasan) and all(pasan), 'regla': 'todas las semillas pasan la puerta'}
    tipo = candidatos[0]['estudio'].get('tipo') if candidatos else None
    valores, grupos = [], []
    if tipo == 'pronostico':
        ganadores = [c['estudio'].get('ganador') for c in candidatos]
        salida['ganadores'] = ganadores
        salida['mismo_ganador'] = len(set(ganadores)) == 1
        for c in candidatos:
            g = c['estudio'].get('ganador')
            w = next((f['wape_prueba'] for f in c['estudio'].get('metodos') or [] if f['metodo'] == g), None)
            if w is not None:
                valores.append(w)
                grupos.append(c.get('semilla'))
        salida['medida'] = 'wape_prueba del ganador'
    elif tipo == 'obras':
        costos, referencia = [], []
        for c in candidatos:
            ctl = c['estudio'].get('controles') or {}
            a = ctl.get(c['estudio'].get('aprendido')) or {}
            if a.get('costo') is not None:
                valores.append(a['costo'])
                grupos.append(c.get('semilla'))
                costos.append(a['costo'])
                referencia.append((ctl.get('nsga2') or {}).get('costo'))
        salida['medida'] = 'costo de obras del aprendido'
        if len(costos) >= 2 and all(r is not None for r in referencia):
            salida['wilcoxon_frente_a_nsga2'] = wilcoxon_pareado(costos, referencia)
    elif tipo == 'interprete':
        for c in candidatos:
            e = next((x for x in c['estudio'].get('candidatos') or [] if x.get('elegido')), None)
            ex = ((e or {}).get('clasificacion') or {}).get('exactitud')
            if ex is not None:
                valores.append(ex)
                grupos.append(c.get('semilla'))
        salida['medida'] = 'exactitud del elegido'
    if valores:
        salida['resumen'] = resumen_numerico(valores)
        salida['media_ic95'] = bootstrap_agrupado(valores, grupos, remuestras=REMUESTRAS, semilla=semilla)
    return salida


def paquetes_en(carpeta: Path | str) -> dict[str, Path]:
    """Las carpetas de los paquetes por su huella: de ``paquetes`` en Drive o de donde el equipo los guarde."""
    carpeta = Path(carpeta)
    salida = {}
    for m in sorted(carpeta.rglob('manifiesto.json')) if carpeta.is_dir() else []:
        d = _leer_json(m)
        if isinstance(d, dict) and d.get('huella'):
            salida[d['huella']] = m.parent
    return salida


def candidatos_en(carpeta: Path | str) -> list[Path]:
    """Las carpetas con ``candidato.json``: en Drive, ``candidatos/<carpeta>``; en el equipo, ``<familia>/<carpeta>``."""
    carpeta = Path(carpeta)
    return sorted(p.parent for p in carpeta.rglob('candidato.json')) if carpeta.is_dir() else []


def estudio_de_corrida(candidatos: Iterable[Path | str], paquetes: Mapping[str, Path], *, graficas: Graficas,
                       revision_codigo: str = '', remuestras: int = REMUESTRAS, semilla: int = SEMILLA,
                       ahora=datetime.now) -> dict[str, Any]:
    """113:RF-35 a RF-48: el estudio de los candidatos dados, por familia y en conjunto."""
    estudios = [estudiar_candidato(c, graficas, remuestras=remuestras, semilla=semilla) for c in candidatos]
    familias: dict[str, dict[str, Any]] = {}
    for e in estudios:
        f = familias.setdefault(str(e['familia']), {'familia': e['familia'], 'candidatos': [], 'paquetes': {}})
        f['candidatos'].append(e)
        huella = e.get('paquete')
        if huella and huella not in f['paquetes']:
            carpeta = paquetes.get(huella)
            manifiesto = _leer_json(carpeta / 'manifiesto.json') if carpeta else None
            en_uso = _leer_json(carpeta / 'datos' / EN_USO) if carpeta else None
            f['paquetes'][huella] = {'carpeta': carpeta.name if carpeta else None,
                                     'revision': (manifiesto or {}).get('revision'),
                                     'anonimizacion': (manifiesto or {}).get('anonimizacion'),
                                     'descriptiva': descriptiva_del_paquete(carpeta / 'datos' if carpeta else None),
                                     'en_uso': en_uso}
    for f in familias.values():
        filas = []
        for c in f['candidatos']:
            filas += [{'candidato': c['candidato'], 'semilla': c.get('semilla'), **r}
                      for r in _clave_benchmark(c['estudio'])]
        for p in f['paquetes'].values():                                       # 113:RF-46: frente al modelo en uso
            if isinstance(p.get('en_uso'), dict):
                filas.append({'candidato': 'en uso', 'semilla': None, 'clase': 'en_uso',
                              'metodo': p['en_uso'].get('nombre') or p['en_uso'].get('modelo'),
                              **(p['en_uso'].get('metricas') or {})})
        f['benchmark'] = filas
        f['en_uso'] = ('frente al modelo en uso del paquete' if any(isinstance(p.get('en_uso'), dict)
                                                                     for p in f['paquetes'].values())
                       else f'el paquete no trae el modelo en uso ({EN_USO})')
        f['robustez'] = _robustez(f['candidatos'], semilla=semilla)
        f['veredicto'] = {'pasan': sum(bool(c['veredicto']['pasa']) for c in f['candidatos']),
                          'candidatos': len(f['candidatos']), 'robusto': f['robustez']['robusto'],
                          'informativo': True}
    return _limpio({
        'schema': SCHEMA_INFORME, 'creado': ahora().isoformat(timespec='seconds'), 'revision_codigo': revision_codigo,
        'semilla': semilla, 'remuestras': remuestras, 'alfa': ALFA, 'graficas': graficas.hechas,
        'aviso_graficas': graficas.aviso, 'familias': familias,
        'conjunto': [{'familia': k, 'candidatos': v['veredicto']['candidatos'], 'pasan': v['veredicto']['pasan'],
                      'robusto': v['veredicto']['robusto']} for k, v in sorted(familias.items())],
        'nota': 'veredicto informativo: activar un modelo sigue siendo la puerta local de su familia'})


def informe_de_carpeta(candidatos: Path | str, paquetes: Path | str, destino: Path | str, *,
                       solo_paquetes: Iterable[str] = (), revision_codigo: str = '', remuestras: int = REMUESTRAS,
                       semilla: int = SEMILLA) -> dict[str, Path]:
    """113:RF-35, RF-36, RF-49: el estudio de una carpeta de candidatos y otra de paquetes, escrito en ``destino``.

    Con ``solo_paquetes`` (los nombres de carpeta de la cola del cuaderno), solo los candidatos de esos paquetes.
    Lo llaman la celda final del cuaderno y ``tools/entrenamiento_remoto.py informe`` en el equipo.
    """
    destino = Path(destino)
    por_huella = paquetes_en(paquetes)
    nombres = set(solo_paquetes)
    huellas = {h for h, c in por_huella.items() if c.name in nombres}
    lista = [c for c in candidatos_en(candidatos)
             if not nombres or (_leer_json(c / 'candidato.json') or {}).get('paquete') in huellas]
    graficas = Graficas(destino / CARPETA_GRAFICAS)
    estudio = estudio_de_corrida(lista, por_huella, graficas=graficas, revision_codigo=revision_codigo,
                                 remuestras=remuestras, semilla=semilla)
    return escribir_informe(estudio, destino)


# ---------------------------------------------------------------------------------------------- HTML y JSON (RF-35)

def escribir_informe(estudio: Mapping[str, Any], destino: Path | str) -> dict[str, Path]:
    """Deja ``informe_colab.json`` (las cifras) e ``informe_colab.html`` (legible, con las gráficas dentro)."""
    destino = Path(destino)
    destino.mkdir(parents=True, exist_ok=True)
    write_json_atomic(destino / INFORME_JSON, dict(estudio))
    texto = html_del_informe(estudio, destino)
    temporal = destino / f'.{INFORME_HTML}.tmp'
    temporal.write_text(texto, encoding='utf-8')
    temporal.replace(destino / INFORME_HTML)
    return {'json': destino / INFORME_JSON, 'html': destino / INFORME_HTML}


def _fmt(v: Any) -> str:
    if v is None:
        return '—'
    if isinstance(v, bool):
        return 'sí' if v else 'no'
    if isinstance(v, float):
        return f'{v:.4g}'
    if isinstance(v, list) and len(v) == 2 and all(isinstance(x, (int, float)) for x in v):
        return f'[{v[0]:.4g}, {v[1]:.4g}]'
    if isinstance(v, (dict, list)):
        return html.escape(json.dumps(v, ensure_ascii=False)[:160])
    return html.escape(str(v))


def _tabla_html(filas: Sequence[Mapping[str, Any]], columnas: Sequence[str] | None = None) -> str:
    if not filas:
        return '<p class="vacio">Sin filas.</p>'
    columnas = list(columnas or dict.fromkeys(k for f in filas for k in f))
    cab = ''.join(f'<th>{html.escape(c)}</th>' for c in columnas)
    cuerpo = ''.join('<tr>' + ''.join(f'<td>{_fmt(f.get(c))}</td>' for c in columnas) + '</tr>' for f in filas)
    return f'<div class="tabla"><table><thead><tr>{cab}</tr></thead><tbody>{cuerpo}</tbody></table></div>'


def _imagen(destino: Path, g: Mapping[str, Any]) -> str:
    ruta = destino / g['fichero']
    if not ruta.is_file():
        return ''
    datos = base64.b64encode(ruta.read_bytes()).decode('ascii')
    return (f'<figure><img alt="{html.escape(g["titulo"])}" src="data:image/png;base64,{datos}">'
            f'<figcaption>{html.escape(g["titulo"])}</figcaption></figure>')


def _seccion_candidato(c: Mapping[str, Any], destino: Path, graficas: Sequence[Mapping[str, Any]]) -> str:
    est, v = c['estudio'], c['veredicto']
    partes = [(f'<h3>{html.escape(c["candidato"])} <span class="et">{html.escape(str(est.get("tipo")))}, semilla '
              f'{_fmt(c.get("semilla"))}</span></h3>'),
              (f'<p class="veredicto {"pasa" if v["pasa"] else "no"}">Veredicto informativo: '
              f'{"pasa" if v["pasa"] else "no pasa"} las puertas medibles en Colab.</p>'),
              _tabla_html([{'puerta': p['puerta'], 'regla': p['regla'], 'pasa': p['pasa']} for p in v['puertas']])]
    if v['solo_en_equipo']:
        partes.append('<p>Solo en el equipo: ' + html.escape('; '.join(v['solo_en_equipo'])) + '.</p>')
    tipo = est.get('tipo')
    if tipo == 'pronostico':
        partes.append('<h4>Métricas en la prueba (089:RF-120) y tiempos (089:RF-121)</h4>')
        filas = [{'método': f['metodo'], 'clase': f['clase'], 'estado': f['status'],
                  **{k: (f.get('metricas') or {}).get(k) for k in
                     ('mae', 'rmse', 'wape', 'smape', 'rmse_relativo', 'sesgo', 'sesgo_pct', 'r2',
                      'error_maxima_mediana', 'desfase_maxima_h_mediana', 'mejora_sobre_referencia', 'cobertura',
                      'ancho_banda_relativo', 'pinball_q05', 'pinball_q95')},
                  'aprende s': (f.get('tiempos') or {}).get('ajuste_s_mediana'),
                  'pronostica s': (f.get('tiempos') or {}).get('prediccion_s_mediana'),
                  'puerta': f.get('supera_puerta')} for f in est.get('metodos') or []]
        partes.append(_tabla_html(filas))
        if est.get('intervalos'):
            partes.append('<h4>Intervalos al 95 % por bootstrap de series</h4>')
            partes.append(_tabla_html([{'método': n, **{k: (ic['medidas'].get(k) or {}).get('ic95') for k in
                                                        MEDIDAS_IC}} for n, ic in est['intervalos'].items()]))
        dm = (est.get('inferencial') or {}).get('diebold_mariano') or {}
        for clave, texto in (('frente_al_perfil', 'frente al perfil elegido'),
                             ('frente_al_ingenuo', 'frente al ingenuo estacional'),
                             ('entre_modelos', 'entre modelos (dos colas)')):
            if dm.get(clave):
                partes.append(f'<h4>Diebold–Mariano {texto}</h4>')
                partes.append(_tabla_html([{'contraste': k, **{x: r.get(x) for x in
                                                              ('status', 'dias', 'estadistico', 'p', 'p_holm',
                                                               'significativo')}} for k, r in dm[clave].items()]))
        if est.get('estacionalidad'):
            e = est['estacionalidad']
            partes.append(_tabla_html([{'retardo': k, **{x: e[k].get(x) for x in ('n', 'mediana', 'p25', 'p75')}}
                                       for k in ('acf_1d', 'acf_7d')]))
        if est.get('residuos'):
            r = est['residuos']
            partes.append('<h4>Residuos</h4>' + _tabla_html([{k: r.get(k) for k in
                                                            ('metodo', 'n', 'media', 'desvio', 'p05', 'mediana',
                                                             'p95', 'atipicos')}]))
    elif tipo == 'interprete':
        partes.append('<h4>Selección: exactitud, F1, abstención y calibración</h4>')
        partes.append(_tabla_html([{'candidato': x['candidato'], 'elegido': x['elegido'],
                                    'exactitud': (x.get('clasificacion') or {}).get('exactitud'),
                                    'IC Wilson': (x.get('clasificacion') or {}).get('exactitud_ic95'),
                                    'macro-F1': (x.get('clasificacion') or {}).get('macro_f1'),
                                    'F1 datos': x.get('f1_datos'),
                                    'abstención': ((x.get('clasificacion') or {}).get('abstencion') or {})
                                    .get('predicha_ninguna'),
                                    'ECE': ((x.get('clasificacion') or {}).get('calibracion') or {}).get('ece')}
                                   for x in est.get('candidatos') or []]))
        mc = (est.get('inferencial') or {}).get('mcnemar_frente_al_elegido') or {}
        if mc:
            partes.append('<h4>McNemar exacto frente al elegido</h4>' + _tabla_html(
                [{'candidato': k, **{x: r.get(x) for x in ('n', 'solo_elegido', 'solo_otro', 'p', 'p_holm',
                                                          'significativo')}} for k, r in mc.items()]))
        el = next((x for x in est.get('candidatos') or [] if x.get('elegido') and x.get('clasificacion')), None)
        if el:
            partes.append('<h4>Por clase del elegido</h4>' + _tabla_html(
                [{'clase': k, **v} for k, v in el['clasificacion']['por_clase'].items()]))
    elif tipo == 'obras':
        partes.append('<h4>Controles</h4>' + _tabla_html([{'control': k, **c}
                                                         for k, c in (est.get('controles') or {}).items()]))
        if est.get('curva'):
            partes.append(_tabla_html([{k: est['curva'][k] for k in ('iteraciones', 'inicial', 'final', 'maximo',
                                                                      'mejora')}]))
    elif tipo == 'pinn':
        partes.append('<h4>Error frente a DIgSILENT</h4>' + _tabla_html(
            [{'conjunto': 'global', **(est.get('global') or {})}] +
            [{'conjunto': k, **v} for k, v in (est.get('por_familia') or {}).items()]))
    elif tipo == 'redaccion':
        partes.append(_tabla_html([{'época': i + 1, 'pérdida media': p} for i, p in enumerate(est.get('curva') or [])]))
    else:
        partes.append(f'<p>{html.escape(str(est.get("motivo")))}</p>')
    partes += [_imagen(destino, g) for g in graficas if g['grupo'] == c['candidato']]
    return '<section class="candidato">' + ''.join(partes) + '</section>'


def _seccion_descriptiva(p: Mapping[str, Any]) -> str:
    d = p.get('descriptiva') or {}
    if not d.get('disponible'):
        return f'<p>{html.escape(str(d.get("motivo")))}</p>'
    partes = [(f'<p>{d["ficheros"]} ficheros, {d["bytes"]:,} bytes; revisión {_fmt((p.get("revision") or "")[:8])}; '
              f'anonimización: {_fmt((p.get("anonimizacion") or {}).get("detalle"))}.</p>')]
    if d.get('series'):
        s = d['series']
        partes.append(_tabla_html([{'campo': k, **{x: s[k].get(x) for x in ('n', 'faltantes', 'media', 'mediana',
                                                                             'minimo', 'maximo', 'atipicos')}}
                                   for k in s if isinstance(s[k], dict) and 'n' in s[k]]))
        if s.get('por_clase'):
            partes.append(_tabla_html(s['por_clase']))
    if d.get('corpus'):
        c = d['corpus']
        partes.append(_tabla_html([{'filas': c['filas'], 'particiones': c['particiones'], 'calidad': c['calidad'],
                                    'del maestro': c['del_maestro'], 'sin datos': c['sin_datos']}]))
        partes.append(_tabla_html([{'clase': k, **v} for k, v in c['por_clase'].items()]))
    for nombre, t in (d.get('grafo') or {}).items():
        partes.append(f'<h4>Grafo: {html.escape(nombre)} ({t["filas"]} filas)</h4>')
        partes.append(_tabla_html([{'campo': k, **{x: v.get(x) for x in ('tipo', 'faltantes', 'media', 'mediana',
                                                                          'minimo', 'maximo', 'atipicos',
                                                                          'distintos')}}
                                   for k, v in t['campos'].items()]))
    return ''.join(partes)


ESTILO = """
:root{--fondo:#ffffff;--texto:#191919;--suave:#666666;--borde:#e6e6e6;--pasa:#008a17;--no:#ec4647}
@media (prefers-color-scheme:dark){:root{--fondo:#191919;--texto:#efefef;--suave:#9c9c9c;--borde:#383838}}
body{background:var(--fondo);color:var(--texto);font:14px/1.45 system-ui,sans-serif;margin:0 auto;max-width:1100px;
padding:16px}
h1{font-size:22px}h2{font-size:18px;border-bottom:1px solid var(--borde);padding-bottom:4px;margin-top:32px}
h3{font-size:15px}h4{font-size:13px;color:var(--suave)}.et{font-weight:normal;color:var(--suave)}
.tabla{overflow-x:auto}table{border-collapse:collapse;font-size:12px;margin:6px 0}
th,td{border-bottom:1px solid var(--borde);padding:3px 8px;text-align:left;white-space:nowrap}
.veredicto.pasa::before{content:"✔ ";color:var(--pasa)}.veredicto.no::before{content:"✖ ";color:var(--no)}
figure{margin:12px 0}img{max-width:100%;background:#fff}figcaption{font-size:12px;color:var(--suave)}
.candidato{border-left:3px solid var(--borde);padding-left:12px;margin:16px 0}
"""


def html_del_informe(estudio: Mapping[str, Any], destino: Path) -> str:
    """113:RF-35: el informe legible: conjunto, y por familia la descriptiva, el benchmark, la robustez y cada candidato."""
    partes = ['<!doctype html><html lang="es"><head><meta charset="utf-8">',
              '<meta name="viewport" content="width=device-width,initial-scale=1">',
              f'<title>Estudio de Colab</title><style>{ESTILO}</style></head><body>',
              '<h1>Estudio de la corrida en Colab</h1>',
              (f'<p>Calculado {html.escape(str(estudio.get("creado")))} con el código en '
              f'{_fmt(str(estudio.get("revision_codigo") or "")[:12])}; bootstrap con semilla {estudio.get("semilla")} '
              f'y {estudio.get("remuestras")} remuestras; α = {estudio.get("alfa")}.</p>'),
              f'<p><strong>{html.escape(str(estudio.get("nota")))}</strong></p>']
    if estudio.get('aviso_graficas'):
        partes.append(f'<p>{html.escape(estudio["aviso_graficas"])}.</p>')
    partes.append('<h2 id="conjunto">Conjunto</h2>' + _tabla_html(estudio.get('conjunto') or []))
    graficas = estudio.get('graficas') or []
    for nombre, f in (estudio.get('familias') or {}).items():
        partes.append(f'<h2 id="{html.escape(nombre)}">Familia {html.escape(nombre)}</h2>')
        partes.append('<h3>Estadística descriptiva del dataset</h3>')
        partes += [_seccion_descriptiva(p) for p in (f.get('paquetes') or {}).values()]
        partes.append(f'<h3>Benchmark</h3><p>{html.escape(str(f.get("en_uso")))}.</p>' +
                      _tabla_html(f.get('benchmark') or []))
        r = f.get('robustez') or {}
        partes.append('<h3>Robustez entre semillas</h3>' + _tabla_html([{
            'semillas': r.get('semillas'), 'pasan': r.get('pasan'), 'robusto': r.get('robusto'),
            'medida': r.get('medida'), 'media': (r.get('resumen') or {}).get('media'),
            'IC 95 % de la media': (r.get('media_ic95') or {}).get('ic95'), 'ganadores': r.get('ganadores')}]))
        partes += [_seccion_candidato(c, destino, graficas) for c in f.get('candidatos') or []]
    partes.append('</body></html>')
    return '\n'.join(partes)

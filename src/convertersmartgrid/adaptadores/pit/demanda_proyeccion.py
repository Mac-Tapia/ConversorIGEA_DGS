"""Proyección de las ventas de energía de los usuarios regulados del PIT (107:RF-77 a RF-81; Norma Tarifas, arts. 3.1,
5.9.2, 6.1, 6.2 y 8.1.2.a, formatos F-104 a F-107).

Por qué existe (revisión de cobertura de la Norma Tarifas, 2026-12-08): la cadena de la demanda (F-108 a F-112)
recibía las ventas «ya proyectadas» y F-106/F-107 escribían modelos «tal como los dio la proyección»; el conversor no
proyectaba nada. La norma pide proyectar las ventas sin pérdidas (6.1) durante 30 años desde el año de vigencia (5.9.2,
6.2.1), con modelos tendenciales por sistema eléctrico y econométricos con combinaciones de variables explicativas
(8.1.2.a), con su ecuación, su coeficiente de determinación y sus pruebas t y F (F-106), más autocorrelación,
normalidad de los residuos y heterocedasticidad en el econométrico (F-107), y desagregar por nivel con las proporciones
del Año Representativo (6.2.4). Aquí se hace eso, con mínimos cuadrados ordinarios:

- **Tendencias** (por sistema eléctrico; ``t`` = año − primer año de la historia + 1): lineal ``y = a + b·t``,
  exponencial ``y = a·e^(b·t)``, logarítmico ``y = a + b·ln t`` y potencial ``y = a·t^b``; las dos últimas y la
  exponencial se ajustan sobre su forma lineal (ln), y su R², t y F son los de esa regresión.
- **Econométrico** (del área): ``ln y = a + Σ b_i·ln x_i`` con cada combinación no vacía de las variables explicativas
  que trae la historia (PBI, población, clientes y otra), hasta cuatro (las columnas del F-107). Se informan
  Durbin-Watson (autocorrelación), Jarque-Bera (normalidad) y Breusch-Pagan (heterocedasticidad).
- **Atípicos** (8.1.2.a: «sobre la base del conocimiento de sucesos o situaciones particulares»): solo se excluye del
  ajuste un año que la historia declara atípico con su causa; uno sin causa no se excluye y se avisa. El conversor no
  decide qué dato es atípico: lo sabe la empresa.
- **Elección**: el modelo que declare el estudio; sin él, el de mayor R² ajustado entre los válidos (F y t
  significativos y, en el econométrico, sin rechazar la normalidad ni la homocedasticidad), al nivel de significación
  del estudio o, sin él, 0,05 con su aviso: la norma no fija ese nivel.
- **Serie**: los años 0 a horizonte (``pit.horizonte_demanda_anios``), con el año 0 el anterior al de vigencia; un año
  que ya está en la historia lleva su venta medida, no la del modelo.

Nada se inventa: lo que no se puede ajustar o proyectar queda vacío con su motivo.
"""
from __future__ import annotations

import itertools
import math
from collections.abc import Mapping, Sequence
from datetime import date
from typing import Any

from ...dominio.pit import PitError
from ...dominio.registro_normativo import RegistroError, RegistroNormativo
from .plantillas import horizonte_de_la_norma

__all__ = ['ANIO_REPRESENTATIVO', 'NIVELES', 'SIGNIFICACION_CONVENCIONAL', 'TENDENCIAS', 'VARIABLES', 'anio_representativo',
           'ajustar_econometricos', 'ajustar_tendencias', 'historia_para_formatos', 'proyectar_ventas']

#: La definición del Año Representativo en el registro (art. 3.1 de la Norma Tarifas).
ANIO_REPRESENTATIVO = 'pit.norma_tarifas.3.1'
NIVELES = ('at', 'mt', 'bt')
#: Variables explicativas que reconoce la historia (las de F-104), en su orden.
VARIABLES = ('pbi', 'poblacion', 'clientes', 'otras')
TENDENCIAS = ('lineal', 'exponencial', 'logaritmico', 'potencial')
#: Nivel de significación cuando el estudio no declara el suyo: el convencional, y se avisa (la norma no lo fija).
SIGNIFICACION_CONVENCIONAL = 0.05
_MAX_VARIABLES = 4


def anio_representativo(registro: RegistroNormativo, fecha_presentacion: str, declarado: int | None = None,
                        fecha: str | None = None) -> tuple[int, dict[str, Any]]:
    """El Año Representativo (art. 3.1: «Año anterior (enero a diciembre) al año que corresponde la presentación del
    estudio») y su cita. SI el estudio declara otro, ENTONCES es un error que nombra los dos (107:RF-77)."""
    try:
        rv = registro.regla(ANIO_REPRESENTATIVO, fecha)
    except RegistroError as exc:
        raise PitError(f'falta la regla {ANIO_REPRESENTATIVO} (art. 3.1) en el registro: sin ella no se fija el Año '
                       f'Representativo ({exc})') from exc
    try:
        presentacion = date.fromisoformat(str(fecha_presentacion)[:10])
    except ValueError as exc:
        raise PitError(f'fecha de presentación {fecha_presentacion!r}: tiene que ser AAAA-MM-DD') from exc
    anio = presentacion.year - 1
    cita = {'regla': ANIO_REPRESENTATIVO, 'norma': rv.norma.acto, 'pagina': rv.regla.pagina, 'lineas': rv.regla.lineas,
            'cita_literal': rv.regla.cita_literal, 'fecha_presentacion': presentacion.isoformat()}
    if declarado is not None and int(declarado) != anio:
        raise PitError(f'el Año Representativo declarado ({int(declarado)}) no es el anterior al de la presentación del '
                       f'estudio ({presentacion.isoformat()} → {anio}), como define el art. 3.1 de {rv.norma.acto}')
    return anio, cita


# --------------------------------------------------------------------------- estadística


def distribuciones():
    try:
        from scipy import stats
    except ModuleNotFoundError as exc:  # scipy va con el extra de IA; sin él, las probabilidades no se calculan
        raise PitError('falta scipy: sin él no se calculan las probabilidades de las pruebas t, F y Breusch-Pagan de '
                       'la proyección de la demanda (pip install scipy)') from exc
    return stats


def mco(X: Sequence[Sequence[float]], y: Sequence[float]) -> dict[str, Any]:
    """Mínimos cuadrados ordinarios con constante en la primera columna de ``X``: coeficientes, sus t y sus
    probabilidades (bilaterales), R², R² ajustado, F y su probabilidad, y los residuos."""
    import numpy as np

    stats = distribuciones()
    Xa, ya = np.asarray(X, dtype=float), np.asarray(y, dtype=float)
    n, k = Xa.shape
    gl = n - k
    if gl <= 0:
        raise PitError(f'{n} años para {k} coeficientes: sin grados de libertad no hay ajuste')
    beta, *_ = np.linalg.lstsq(Xa, ya, rcond=None)
    ajustado = Xa @ beta
    e = ya - ajustado
    sce = float(e @ e)
    sct = float(((ya - ya.mean()) ** 2).sum())
    r2 = 1 - sce / sct if sct > 0 else 1.0
    r2a = 1 - (1 - r2) * (n - 1) / gl
    s2 = sce / gl
    cov = s2 * np.linalg.pinv(Xa.T @ Xa)
    se = np.sqrt(np.clip(np.diag(cov), 0, None))
    t = [float(b / s) if s > 0 else math.inf for b, s in zip(beta, se)]
    pt = [float(2 * stats.t.sf(abs(x), gl)) if math.isfinite(x) else 0.0 for x in t]
    if k > 1 and r2 < 1:
        f = (r2 / (k - 1)) / ((1 - r2) / gl)
        pf = float(stats.f.sf(f, k - 1, gl))
    else:
        f, pf = (math.inf, 0.0) if k > 1 else (None, None)
    return {'coeficientes': [float(b) for b in beta], 't': t, 't_prob': pt, 'r2': float(r2), 'r2_ajustado': float(r2a),
            'f': None if f is None else float(f), 'f_prob': pf, 'residuos': [float(x) for x in e], 'n': n, 'gl': gl}


def pruebas_de_validacion(X: Sequence[Sequence[float]], residuos: Sequence[float]) -> dict[str, Any]:
    """Autocorrelación (Durbin-Watson), normalidad de los residuos (Jarque-Bera, con su probabilidad χ² de 2 grados,
    exp(−JB/2)) y heterocedasticidad (Breusch-Pagan: n·R² de los residuos al cuadrado sobre las explicativas, χ² de
    k − 1 grados)."""
    import numpy as np

    stats = distribuciones()
    e = np.asarray(residuos, dtype=float)
    n = len(e)
    dw = float(((e[1:] - e[:-1]) ** 2).sum() / (e @ e)) if float(e @ e) > 0 else None
    m2 = float((e ** 2).mean())
    if m2 > 0:
        s = float((e ** 3).mean() / m2 ** 1.5)
        c = float((e ** 4).mean() / m2 ** 2)
        jb = n / 6 * (s ** 2 + (c - 3) ** 2 / 4)
        jb_p = math.exp(-jb / 2)
    else:
        jb = jb_p = None
    Xa = np.asarray(X, dtype=float)
    bp = bp_p = None
    if Xa.shape[1] > 1 and m2 > 0:
        u = e ** 2
        beta, *_ = np.linalg.lstsq(Xa, u, rcond=None)
        r = u - Xa @ beta
        sct = float(((u - u.mean()) ** 2).sum())
        r2 = 1 - float(r @ r) / sct if sct > 0 else 0.0
        bp = n * r2
        bp_p = float(stats.chi2.sf(bp, Xa.shape[1] - 1))
    return {'durbin_watson': dw, 'jarque_bera': {'estadistico': jb, 'prob': jb_p},
            'breusch_pagan': {'estadistico': bp, 'prob': bp_p}}


# --------------------------------------------------------------------------- modelos


def _forma(nombre: str, t: float) -> tuple[float, bool]:
    """(regresor de la forma lineal, si la variable dependiente va en ln)."""
    if nombre == 'lineal':
        return t, False
    if nombre == 'exponencial':
        return t, True
    if nombre == 'logaritmico':
        return math.log(t), False
    return math.log(t), True


def _ecuacion(nombre: str, a: float, b: float) -> str:
    if nombre == 'lineal':
        return f'y = {a:.6g} + {b:.6g}·t'
    if nombre == 'exponencial':
        return f'y = {math.exp(a):.6g}·e^({b:.6g}·t)'
    if nombre == 'logaritmico':
        return f'y = {a:.6g} + {b:.6g}·ln(t)'
    return f'y = {math.exp(a):.6g}·t^({b:.6g})'


def _excluidos(atipicos: Sequence[Mapping[str, Any]], sistema: str | None) -> tuple[dict[int, str], list[str]]:
    """Años que se excluyen del ajuste (con su causa) y avisos de los declarados sin causa."""
    fuera, avisos = {}, []
    for a in atipicos or ():
        donde = a.get('sistema')
        if donde not in (None, '', sistema):
            continue
        anio = int(a['anio'])
        causa = str(a.get('causa') or '').strip()
        if not causa:
            avisos.append(f'año {anio}{f" del sistema {sistema}" if sistema else ""} declarado atípico sin su causa: no '
                          'se excluye del ajuste (art. 8.1.2.a: la eliminación se basa en sucesos conocidos)')
            continue
        fuera[anio] = causa
    return fuera, avisos


def _serie_historica(ventas: Mapping[Any, Any]) -> dict[int, float]:
    """Año → total (AT + MT + BT) de las ventas históricas de un sistema; un año con un nivel sin dato no entra."""
    out = {}
    for a, v in ventas.items():
        if isinstance(v, Mapping):
            vals = [v.get(n) for n in NIVELES]
            if all(isinstance(x, (int, float)) for x in vals):
                out[int(a)] = float(sum(vals))
        elif isinstance(v, (int, float)):
            out[int(a)] = float(v)
    return out


def ajustar_tendencias(serie: Mapping[int, float], anios: Sequence[int], *, atipicos: Sequence[Mapping[str, Any]] = (),
                       sistema: str | None = None) -> tuple[list[dict[str, Any]], list[str]]:
    """Los cuatro modelos tendenciales sobre la historia de un sistema eléctrico, cada uno con su proyección a ``anios``
    (calendario), y los avisos."""
    excluidos, avisos = _excluidos(atipicos, sistema)
    usados = sorted(a for a, v in serie.items() if a not in excluidos and v > 0)
    modelos = []
    if not usados:
        return [], [*avisos, f'el sistema {sistema} no tiene historia de ventas con que ajustar tendencias']
    primero = min(serie)
    for nombre in TENDENCIAS:
        m: dict[str, Any] = {'nombre': f'Tendencia {nombre}', 'metodo': 'tendencias', 'forma': nombre,
                             'anios_ajuste': usados, 'excluidos': [{'anio': a, 'causa': c} for a, c in
                                                                   sorted(excluidos.items())],
                             'origen_t': primero}
        try:
            X = [[1.0, _forma(nombre, a - primero + 1)[0]] for a in usados]
            ln = _forma(nombre, 1)[1]
            y = [math.log(serie[a]) if ln else serie[a] for a in usados]
            r = mco(X, y)
        except PitError as exc:
            m.update(valido=False, motivo=str(exc), proyeccion=[None] * len(anios))
            modelos.append(m)
            continue
        a_, b_ = r['coeficientes']
        proy = []
        for a in anios:
            x = _forma(nombre, a - primero + 1)[0]
            v = a_ + b_ * x
            proy.append(math.exp(v) if ln else v)
        m.update(ecuacion=_ecuacion(nombre, a_, b_), coeficientes={'a': a_, 'b': b_}, r2=round(r['r2'], 4),
                 r2_ajustado=r['r2_ajustado'], f=r['f'], f_prob=r['f_prob'],
                 t={'valor': r['t'][1], 'prob': r['t_prob'][1]}, n=r['n'], proyeccion=proy,
                 variable_dependiente='ln(ventas)' if ln else 'ventas')
        modelos.append(m)
    return modelos, avisos


def ajustar_econometricos(serie: Mapping[int, float], exogenas: Mapping[int, Mapping[str, Any]], anios: Sequence[int],
                          *, atipicos: Sequence[Mapping[str, Any]] = ()) -> tuple[list[dict[str, Any]], list[str]]:
    """``ln(ventas) = a + Σ b·ln(x)`` con cada combinación de las variables explicativas que la historia trae completas
    en los años del ajuste (hasta cuatro), con sus pruebas de validación y su proyección a ``anios``."""
    excluidos, avisos = _excluidos(atipicos, None)
    usados = sorted(a for a, v in serie.items() if a not in excluidos and v > 0)
    presentes = [v for v in VARIABLES
                 if usados and all(isinstance((exogenas.get(a) or {}).get(v), (int, float))
                                   and (exogenas.get(a) or {}).get(v) > 0 for a in usados)]
    if not presentes:
        return [], [*avisos, 'la historia no trae ninguna variable explicativa completa (PBI, población, clientes u '
                             'otra) en los años del ajuste: no hay modelo econométrico']
    modelos = []
    for k in range(1, min(len(presentes), _MAX_VARIABLES) + 1):
        for combo in itertools.combinations(presentes, k):
            m: dict[str, Any] = {'nombre': 'Econométrico ' + '+'.join(combo), 'metodo': 'econometrico',
                                 'variables': list(combo), 'anios_ajuste': usados,
                                 'excluidos': [{'anio': a, 'causa': c} for a, c in sorted(excluidos.items())]}
            X = [[1.0, *(math.log(float(exogenas[a][v])) for v in combo)] for a in usados]
            try:
                r = mco(X, [math.log(serie[a]) for a in usados])
            except PitError as exc:
                m.update(valido=False, motivo=str(exc), proyeccion=[None] * len(anios))
                modelos.append(m)
                continue
            coef = r['coeficientes']
            proy, faltan = [], []
            for a in anios:
                x = exogenas.get(a) or {}
                if all(isinstance(x.get(v), (int, float)) and x.get(v) > 0 for v in combo):
                    proy.append(math.exp(coef[0] + sum(b * math.log(float(x[v])) for b, v in zip(coef[1:], combo))))
                else:
                    proy.append(None)
                    faltan.append(a)
            m.update(ecuacion='ln(y) = ' + f'{coef[0]:.6g}' + ''.join(f' + {b:.6g}·ln({v})' for b, v in
                                                                      zip(coef[1:], combo)),
                     coeficientes={'constante': coef[0], **dict(zip(combo, coef[1:]))}, r2=round(r['r2'], 4),
                     r2_ajustado=r['r2_ajustado'], f=r['f'], f_prob=r['f_prob'],
                     t={v: (r['t'][i + 1], r['t_prob'][i + 1]) for i, v in enumerate(combo)}, n=r['n'],
                     pruebas=pruebas_de_validacion(X, r['residuos']), proyeccion=proy)
            if faltan:
                m['motivo_proyeccion'] = (f'sin {", ".join(combo)} proyectados para {faltan[0]}–{faltan[-1]}: esos años '
                                          'no se proyectan')
            modelos.append(m)
    return modelos, avisos


def _valido(m: Mapping[str, Any], alfa: float) -> tuple[bool, str]:
    if m.get('motivo'):
        return False, m['motivo']
    if m.get('f_prob') is None or m['f_prob'] > alfa:
        return False, f'F no significativo al {alfa:g}'
    ts = [m['t']] if 'valor' in (m.get('t') or {}) else [{'valor': v, 'prob': p} for v, p in (m.get('t') or {}).values()]
    malos = [t for t in ts if t['prob'] is None or t['prob'] > alfa]
    if malos:
        return False, f't no significativo al {alfa:g}'
    pr = m.get('pruebas') or {}
    for prueba, texto in (('jarque_bera', 'normalidad de los residuos rechazada'),
                          ('breusch_pagan', 'heterocedasticidad')):
        p = (pr.get(prueba) or {}).get('prob')
        if p is not None and p <= alfa:
            return False, f'{texto} (prob. {p:.4f} ≤ {alfa:g})'
    if any(v is None for v in m.get('proyeccion') or ()):
        return False, m.get('motivo_proyeccion') or 'proyección incompleta'
    return True, ''


def _elegir(modelos: list[dict[str, Any]], nombre: str | None, alfa: float, donde: str
            ) -> tuple[dict[str, Any] | None, list[str]]:
    for m in modelos:
        m['valido'], m['motivo_validez'] = _valido(m, alfa)
    if nombre:
        elegido = next((m for m in modelos if m['nombre'] == nombre), None)
        if elegido is None:
            raise PitError(f'{donde}: el modelo elegido {nombre!r} no está entre los ajustados '
                           f'({[m["nombre"] for m in modelos]})')
        avisos = [] if elegido['valido'] else [f'{donde}: el modelo elegido «{nombre}» no pasa la validación '
                                               f'({elegido["motivo_validez"]}); se usa porque lo declara el estudio']
        return elegido, avisos
    validos = [m for m in modelos if m['valido']]
    if not validos:
        return None, [f'{donde}: ningún modelo pasa la validación al nivel {alfa:g} '
                      f'({"; ".join(sorted({m["motivo_validez"] for m in modelos}))}): sin modelo elegido no se proyecta']
    return max(validos, key=lambda m: (m['r2_ajustado'], m['nombre'])), []


def _participaciones(ventas_sistema: Mapping[Any, Any], anio: int) -> dict[str, float] | None:
    v = ventas_sistema.get(anio) or ventas_sistema.get(str(anio))
    if not isinstance(v, Mapping):
        return None
    vals = {n: v.get(n) for n in NIVELES}
    if not all(isinstance(x, (int, float)) for x in vals.values()) or not sum(vals.values()):
        return None
    total = float(sum(vals.values()))
    return {n: float(x) / total for n, x in vals.items()}


def _historia(ventas: Mapping[str, Mapping[Any, Any]]) -> dict[str, dict[int, Any]]:
    return {str(s): {int(a): v for a, v in (por or {}).items()} for s, por in (ventas or {}).items()}


def proyectar_ventas(registro: RegistroNormativo, historia: Mapping[str, Any], *, anio_0: int,
                     fecha: str | None = None) -> dict[str, Any]:
    """Las ventas de los usuarios regulados por sistema y nivel, años 0 a horizonte, desde la historia del área.

    ``historia``: ``anio_representativo``; ``ventas`` (sistema → año → ``at``, ``mt``, ``bt`` en MWh, sin pérdidas);
    ``exogenas`` (año → ``pbi``, ``poblacion``, ``clientes``, ``otras``), con los años futuros si hay econométrico;
    ``atipicos`` (``anio``, ``sistema`` opcional y ``causa``); ``significacion``; y ``eleccion``: ``metodo``
    (``tendencias`` por sistema, por defecto, o ``econometrico`` del área), ``modelos`` (sistema → nombre) y
    ``modelo_area`` (nombre)."""
    horizonte = horizonte_de_la_norma(registro, fecha)
    anios = [anio_0 + i for i in range(horizonte + 1)]
    rep = int(historia['anio_representativo'])
    ventas = _historia(historia.get('ventas') or {})
    if not ventas:
        raise PitError('la historia no trae las ventas de ningún sistema eléctrico (ventas → sistema → año → at, mt, '
                       'bt): sin ellas no se proyecta')
    exogenas = {int(a): dict(v or {}) for a, v in (historia.get('exogenas') or {}).items()}
    atipicos = list(historia.get('atipicos') or ())
    avisos: list[str] = []
    alfa = historia.get('significacion')
    if alfa is None:
        alfa = SIGNIFICACION_CONVENCIONAL
        avisos.append(f'nivel de significación {alfa:g} convencional: la Norma Tarifas no lo fija y el estudio no '
                      'declara el suyo («significacion»)')
    alfa = float(alfa)
    eleccion = dict(historia.get('eleccion') or {})
    metodo = eleccion.get('metodo') or 'tendencias'
    if metodo not in ('tendencias', 'econometrico'):
        raise PitError(f'eleccion.metodo: {metodo!r}; tiene que ser «tendencias» o «econometrico»')
    if not eleccion.get('metodo'):
        avisos.append('el estudio no declara el método elegido (eleccion.metodo): se proyecta por tendencias de cada '
                      'sistema eléctrico')
    tendencias: dict[str, list[dict[str, Any]]] = {}
    elegidos: dict[str, str | None] = {}
    totales: dict[str, list[float | None]] = {}
    for s in sorted(ventas):
        serie = _serie_historica(ventas[s])
        modelos, av = ajustar_tendencias(serie, anios, atipicos=atipicos, sistema=s)
        avisos += av
        tendencias[s] = modelos
        if metodo == 'tendencias':
            elegido, av = _elegir(modelos, (eleccion.get('modelos') or {}).get(s), alfa, f'sistema {s}')
            avisos += av
            elegidos[s] = elegido['nombre'] if elegido else None
            totales[s] = list(elegido['proyeccion']) if elegido else [None] * len(anios)
        else:
            _elegir(modelos, None, alfa, f'sistema {s}')
    area_serie: dict[int, float] = {}
    for a in sorted({a for s in ventas for a in _serie_historica(ventas[s])}):
        vals = [_serie_historica(ventas[s]).get(a) for s in ventas]
        if all(v is not None for v in vals):
            area_serie[a] = float(sum(vals))
    econometricos, av = ajustar_econometricos(area_serie, exogenas, anios, atipicos=atipicos)
    avisos += av
    if metodo == 'econometrico':
        elegido, av = _elegir(econometricos, eleccion.get('modelo_area'), alfa, 'área')
        avisos += av
        elegidos['area'] = elegido['nombre'] if elegido else None
        # 6.2.4: el total del área se reparte con las proporciones del Año Representativo.
        total_rep = area_serie.get(rep)
        for s in ventas:
            part = _serie_historica(ventas[s]).get(rep)
            if elegido is None or not total_rep or part is None:
                totales[s] = [None] * len(anios)
                continue
            totales[s] = [None if v is None else v * part / total_rep for v in elegido['proyeccion']]
    else:
        _elegir(econometricos, None, alfa, 'área')
    salida_ventas: dict[str, dict[str, list[float | None]]] = {}
    huecos: list[dict[str, Any]] = []
    for s in sorted(ventas):
        partes = _participaciones(ventas[s], rep)
        if partes is None:
            huecos.append({'sistema': s, 'causa': f'sin ventas por nivel del Año Representativo {rep}: no se '
                                                  'desagrega por nivel (art. 6.2.4)'})
        por_nivel: dict[str, list[float | None]] = {n: [] for n in NIVELES}
        for i, a in enumerate(anios):
            medido = ventas[s].get(a)
            if isinstance(medido, Mapping) and all(isinstance(medido.get(n), (int, float)) for n in NIVELES):
                for n in NIVELES:
                    por_nivel[n].append(float(medido[n]))
                continue
            total = totales[s][i]
            for n in NIVELES:
                por_nivel[n].append(None if total is None or partes is None else total * partes[n])
        salida_ventas[s] = por_nivel
    return {'horizonte': horizonte, 'anio_0': anio_0, 'anios': anios, 'anio_representativo': rep,
            'significacion': alfa, 'metodo': metodo, 'tendencias': tendencias, 'econometricos': econometricos,
            'elegidos': elegidos, 'ventas': salida_ventas, 'huecos': huecos, 'avisos': avisos,
            'atipicos': [dict(a) for a in atipicos]}


def historia_para_formatos(historia: Mapping[str, Any]) -> dict[str, Any]:
    """La historia con la forma de ``demanda_resumen.celdas_historia`` (F-104 y F-105): las ventas del área por nivel
    son la suma de las de sus sistemas; un año con algún sistema sin dato no se suma a medias."""
    ventas = _historia(historia.get('ventas') or {})
    area: dict[int, dict[str, float | None]] = {}
    for a in sorted({a for por in ventas.values() for a in por}):
        fila = {}
        for n in NIVELES:
            vals = [(por.get(a) or {}).get(n) if isinstance(por.get(a), Mapping) else None for por in ventas.values()]
            fila[n] = float(sum(vals)) if all(isinstance(v, (int, float)) for v in vals) else None
        area[a] = fila
    return {'area': historia.get('area'), 'anio_representativo': int(historia['anio_representativo']),
            'exogenas': {int(a): dict(v or {}) for a, v in (historia.get('exogenas') or {}).items()},
            'nombre_otras': historia.get('nombre_otras'), 'ventas': area, 'motivos': dict(historia.get('motivos') or {})}

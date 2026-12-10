"""La calibración a la máxima de cabecera con el motor abierto, cuando no hay DIgSILENT (117:RF-12).

La calibración de DIgSILENT (``tools/ajuste_cabecera_pf.py``) escala la demanda de cada alimentador hasta que su
cabecera (las cargas más las pérdidas de sus ramas) da la máxima medida, todos en el mismo flujo (021:RF-54 a RF-58,
calibración por proyecto), y deja por alimentador un informe con ``status``, ``cuadrado``, ``cabecera``, ``perdidas`` y
``desvio``. Aquí se hace lo mismo con el flujo del motor abierto: un factor de P y otro de Q por alimentador, con la
secante de cada uno sobre su medida en el flujo común, y el informe con las mismas claves, más el motor que calculó.

Las cargas con ``fija`` en el nodo (los clientes fijos, a escala 1 como en DIgSILENT, spec 035) no escalan: si con
ellas y las pérdidas la cabecera ya pasa la máxima, el alimentador no puede cuadrar y se dice su causa (086:RF-124).
"""
from __future__ import annotations

import copy
import time
from collections.abc import Mapping
from typing import Any

from ...dominio.motor_estudios import ResultadoEstudio
from .caso import demanda_de, poner_demanda
from .red import EstudioAbiertoError, alimentadores, huella, resolver, version_de

#: Los flujos que se gastan como mucho, como ``ajuste_cabecera.MAX_FLUJOS``.
MAX_FLUJOS = 30


def _medida(g: Mapping[str, Any], f, zonas: Mapping[str, list[str]]) -> dict[str, tuple[float, float]]:
    """La cabecera de cada alimentador en kW y kvar: sus cargas más las pérdidas de sus ramas (``FlujoOraculo``)."""
    nodos = g.get('nodos') or {}
    salida = {}
    for a, barras in zonas.items():
        zona = set(barras)
        kw = kvar = 0.0
        for n in barras:
            p, q = demanda_de(nodos[n])
            kw += p * 1000.0
            kvar += (q - float(nodos[n].get('banco_q_mvar') or 0.0)) * 1000.0
        ramas = {str(r.get('id')) for r in g.get('ramas') or [] if r.get('desde') in zona and r.get('hasta') in zona}
        kw += sum(f.perdidas_rama_kw.get(r, 0.0) for r in ramas)
        salida[a] = (kw, kvar)
    return salida


def _factor_inicial(base: Mapping[str, Any], barras: list[str], maxima: Mapping[str, Any],
                    con_q: bool) -> tuple[float, float]:
    """La escala de partida de un alimentador: lo que falta hasta su máxima (sin pérdidas) sobre su demanda escalable.

    La secante corrige después las pérdidas. Sin demanda escalable, o si las fijas ya pasan la máxima, la escala 1;
    en Q, sin su máxima o sin Q escalable, la misma que en P."""
    esc_p = esc_q = fija_p = fija_q = banco = 0.0
    for n in barras:
        p, q = demanda_de(base[n])
        banco += float(base[n].get('banco_q_mvar') or 0.0)
        if base[n].get('fija'):
            fija_p, fija_q = fija_p + p, fija_q + q
        else:
            esc_p, esc_q = esc_p + p, esc_q + q
    obj_p = float(maxima['kw']) / 1000.0
    fp = (obj_p - fija_p) / esc_p if esc_p > 0 and obj_p > fija_p else 1.0
    fq = fp
    if con_q and maxima.get('kvar') is not None and esc_q > 0:
        q = (float(maxima['kvar']) / 1000.0 - fija_q + banco) / esc_q
        fq = q if q > 0 else fp
    return fp, fq


def _no_convergen_solos(g: Mapping[str, Any], zonas: Mapping[str, list[str]], motor: str | None) -> list[str]:
    """Los alimentadores cuya red, sola (sus barras con lo que no es de ningún alimentador: la SET y las fuentes), no
    converge."""
    de_alguno = {n for barras in zonas.values() for n in barras}
    comunes = {n for n in g.get('nodos') or {} if n not in de_alguno}
    malos = []
    for a, barras in zonas.items():
        permitidos = set(barras) | comunes
        ramas = [r for r in g.get('ramas') or [] if r.get('desde') in permitidos and r.get('hasta') in permitidos]
        # Solo lo conectado a sus barras: lo común de otro alimentador (su fuente, sus barras sin máxima) quedaría
        # como una isla sin fuente, y el flujo no convergería por ella (Pisco, 2026-12-09: AL104 y otros cinco).
        vecinos: dict[str, set[str]] = {}
        for r in ramas:
            vecinos.setdefault(r['desde'], set()).add(r['hasta'])
            vecinos.setdefault(r['hasta'], set()).add(r['desde'])
        nodos, pila = set(barras), list(barras)
        while pila:
            for v in vecinos.get(pila.pop(), ()):
                if v not in nodos:
                    nodos.add(v)
                    pila.append(v)
        ramas = [r for r in ramas if r['desde'] in nodos and r['hasta'] in nodos]
        sub = {**g, 'nodos': {n: g['nodos'][n] for n in nodos}, 'ramas': ramas}
        if not resolver(sub, motor=motor).converge:
            malos.append(a)
    return malos


def _escalar(g: dict[str, Any], base: Mapping[str, Any], zonas: Mapping[str, list[str]],
             factores: Mapping[str, tuple[float, float]]) -> None:
    for a, barras in zonas.items():
        fp, fq = factores[a]
        for n in barras:
            d = base[n]
            if d.get('fija'):
                continue
            p, q = demanda_de(d)
            g['nodos'][n] = poner_demanda(d, p * fp, q * fq)


def calibrar(grafo: Mapping[str, Any], maximas: Mapping[str, Mapping[str, Any]], *, tolerancia: float = 0.01,
             motor: str | None = None, max_flujos: int = MAX_FLUJOS, con_q: bool = True) -> ResultadoEstudio:
    """117:RF-12: cada alimentador de ``maximas`` (``kw``, ``kvar``, ``medidor``, ``fecha``) a su máxima de cabecera.

    El resultado lleva en ``evidencia['informes']`` el informe de cada alimentador con la forma del de DIgSILENT y en
    ``evidencia['demanda_calibrada']`` la P y Q brutas de cada barra (MW, Mvar), la entrada de «Sin proyecto» en
    ``caso.caso_abierto``."""
    t0 = time.perf_counter()
    todas = alimentadores(grafo)
    sin_zona = sorted(set(maximas) - set(todas))
    if sin_zona:
        raise EstudioAbiertoError(f'la máxima trae alimentadores que no están en la red: {", ".join(sin_zona[:5])}')
    zonas = {a: todas[a] for a in sorted(maximas)}
    for a, m in maximas.items():
        if not m.get('kw') or float(m['kw']) <= 0:
            raise EstudioAbiertoError(f'{a}: falta la máxima de cabecera en kW')
    base = copy.deepcopy(dict(grafo.get('nodos') or {}))
    g = copy.deepcopy(dict(grafo))
    # 117 T13 (Pisco, 2026-12-09): se parte de la escala de la máxima sobre la demanda escalable de cada alimentador, no
    # de 1. PA109 traía 34 veces su máxima en la demanda convertida: a escala 1 el flujo común no convergía y se quedaban
    # sin calibrar los 19 alimentadores; la máxima medida sí es un punto de la red que converge.
    factores = {a: _factor_inicial(base, zonas[a], maximas[a], con_q) for a in zonas}
    historial: list[dict[str, Any]] = []
    excluidos: dict[str, str] = {}
    f = medida = None
    flujos = 0
    while flujos < max_flujos:
        _escalar(g, base, zonas, factores)
        f = resolver(g, motor=motor)
        flujos += 1
        if not f.converge:
            # 117 T13: el flujo es común; un alimentador cuya red no converge ni sola no frena a los demás. Se busca
            # cuál es, se deja sin carga mientras se calibran los otros y su informe lo dice (NO_CONVERGE).
            culpables = [a for a in _no_convergen_solos(g, zonas, motor) if a not in excluidos]
            if not culpables:
                break
            for a in culpables:
                excluidos[a] = (f'su red no converge sola con {factores[a][0]:.3g} veces su demanda convertida: '
                                'revise su conversión (cargas, tramos y transformadores)')
                factores[a] = (0.0, 0.0)
            continue
        medida = _medida(g, f, zonas)
        historial.append({a: {'factor_p': factores[a][0], 'factor_q': factores[a][1], 'kw': medida[a][0],
                              'kvar': medida[a][1]} for a in zonas})
        listos = True
        nuevos = {}
        for a, (kw, kvar) in medida.items():
            if a in excluidos:
                nuevos[a] = factores[a]
                continue
            obj_kw, obj_kvar = float(maximas[a]['kw']), maximas[a].get('kvar')
            fp, fq = factores[a]
            escalable = sum(demanda_de(base[n])[0] for n in zonas[a] if not base[n].get('fija')) * 1000.0
            fijo = kw - escalable * fp
            ok_p = abs(kw - obj_kw) <= tolerancia * obj_kw
            # La parte que escala lleva lo que falta: las fijas y las pérdidas se quedan (secante sobre la medida).
            fp_n = max((obj_kw - fijo) / escalable, 0.0) if escalable > 0 else fp
            fq_n = fq
            ok_q = True
            if con_q and obj_kvar is not None:
                q_esc = sum(demanda_de(base[n])[1] for n in zonas[a] if not base[n].get('fija')) * 1000.0
                ok_q = abs(kvar - float(obj_kvar)) <= tolerancia * max(abs(float(obj_kvar)), 1e-9) or not q_esc
                if q_esc:
                    fq_n = (float(obj_kvar) - (kvar - q_esc * fq)) / q_esc
            listos &= ok_p and ok_q
            nuevos[a] = (fp_n, fq_n)
        if listos:
            break
        factores = nuevos
    informes = {}
    for a in zonas:
        objetivo = maximas[a]
        inf: dict[str, Any] = {'feeder': a, 'motor': 'abierto', 'modo': 'aplicar', 'cancelado': False, 'avisos': [],
                               'criterio_cuadre': 'KW_Y_KVAR' if con_q and objetivo.get('kvar') is not None
                               else 'KW_ONLY',
                               'objetivo': {k: objetivo.get(k) for k in ('kw', 'kvar', 'medidor', 'fecha')},
                               'factor': {'p': factores[a][0], 'q': factores[a][1]}}
        if a in excluidos:
            inf.update(status='NO_CONVERGE', cuadrado=False, motivo=excluidos[a])
        elif f is None or not f.converge or medida is None:
            inf.update(status='NO_CONVERGE', cuadrado=False,
                       motivo='; '.join((f.avisos if f else []) or ['el flujo del motor abierto no converge']))
        else:
            kw, kvar = medida[a]
            cargas_kw = sum(demanda_de(g['nodos'][n])[0] for n in zonas[a]) * 1000.0
            dkw = (kw - float(objetivo['kw'])) / float(objetivo['kw'])
            dq = ((kvar - float(objetivo['kvar'])) / abs(float(objetivo['kvar']))
                  if objetivo.get('kvar') not in (None, 0) else None)
            cuadra_p = abs(dkw) <= tolerancia
            cuadra_q = dq is None or abs(dq) <= tolerancia or not con_q
            inf.update(cabecera={'kw': kw, 'kvar': kvar}, perdidas={'kw': kw - cargas_kw, 'kvar': None},
                       desvio={'kw': dkw, 'kvar': dq}, cuadrado=cuadra_p,
                       status='OK' if cuadra_p and cuadra_q else 'AVISO_KVAR' if cuadra_p else 'VIOLACION_FISICA')
            if not cuadra_p and factores[a][0] <= 1e-9:
                inf['motivo'] = 'sus fijas y sus pérdidas ya pasan la máxima: no puede cuadrar'
            elif not cuadra_p:
                inf['motivo'] = f'no cuadra en {flujos} flujos'
        informes[a] = inf
    # El excluido vuelve a su demanda convertida: sin calibrar, pero no sin carga.
    demanda = {n: demanda_de(base[n] if a in excluidos else g['nodos'][n]) for a, bs in zonas.items() for n in bs}
    cuadrados = [a for a, i in informes.items() if i.get('cuadrado')]
    return ResultadoEstudio(
        estudio='calibracion', motor=f.motor if f is not None else 'oraculo', converge=bool(f and f.converge),
        version=version_de(f.motor if f is not None else 'oraculo'),
        diagnosticos=[f'{a}: {i["motivo"]}' for a, i in informes.items() if i.get('motivo')],
        resumen={'alimentadores': len(informes), 'cuadrados': len(cuadrados), 'flujos': flujos,
                 'tolerancia': tolerancia},
        evidencia={'huella_modelo': huella(grafo), 'informes': informes, 'demanda_calibrada': demanda,
                   'historial': historial},
        tiempo_s=time.perf_counter() - t0)

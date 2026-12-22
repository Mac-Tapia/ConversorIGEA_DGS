"""El flujo del motor abierto sobre el grafo del gemelo y su resultado por barra, rama y fase (117:RF-13, RF-25, RF-27).

Un solo punto resuelve el flujo de todos los estudios abiertos: el equilibrado con el Z-bus y Newton del oráculo (083),
power-grid-model, OpenDSS o pandapower; el desequilibrado con ``flujo_fases.resolver_red`` (082:RF-21), que es el de la
escalera de obras. Lo que sale es un :class:`Flujo` con nombres de barra y de rama, no índices, para que los estudios,
la comparación con DIgSILENT (117:RF-6) y los agentes lean lo mismo.
"""
from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from ...dominio.motor_estudios import ResultadoEstudio
from ..digital_twin.motores_flujo import resolver_con, rutas_de_dependencias
from ..digital_twin.muestra_radial import S_BASE, Muestra, muestra, sistema_de
from ..madrl_obras import (
    cargas_de_rama,
    tension_de_fases_presentes,
    zonas_por_alimentador,
)

#: El motor de la capacidad (``motor_estudios.CAPACIDADES``) que corresponde a cada motor de flujo.
MOTOR_DE = {'zbus': 'oraculo', 'newton': 'oraculo', 'anderson': 'oraculo', 'pgm': 'pgm', 'dss': 'opendss',
            'pandapower': 'pandapower'}
#: El paquete de cada motor, para su versión (117:RF-25).
PAQUETE = {'pgm': 'power-grid-model', 'opendss': 'dss-python', 'pandapower': 'pandapower', 'oraculo': 'lightsim2grid'}
FASES = 'ABC'


class EstudioAbiertoError(ValueError):
    """Un pedido que el motor abierto no puede plantear con la red dada; el mensaje es para el operador."""


def version_de(motor: str) -> str:
    """117:RF-25: la versión instalada del motor; el cálculo propio lleva la del conversor."""
    from importlib import metadata

    if motor not in PAQUETE:
        try:
            return metadata.version('convertersmartgrid')
        except metadata.PackageNotFoundError:
            return ''
    rutas_de_dependencias()
    try:
        return metadata.version(PAQUETE.get(motor, motor))
    except metadata.PackageNotFoundError:
        return ''


def huella(obj: Any) -> str:
    """117:RF-25: la huella de un grafo o de un caso: la misma entrada da la misma huella, en cualquier orden de claves."""
    texto = json.dumps(obj, sort_keys=True, ensure_ascii=False, default=str, separators=(',', ':'))
    return hashlib.sha256(texto.encode('utf-8')).hexdigest()


def kv_de(grafo: Mapping[str, Any], nodo: str) -> float:
    return float(((grafo.get('nodos') or {}).get(nodo) or {}).get('kv') or 1.0)


def alimentadores(grafo: Mapping[str, Any]) -> dict[str, list[str]]:
    """Las barras de cada alimentador por su nombre (la rama de cabecera con ``alimentador``, o su identificador)."""
    nombre = {str(r.get('id')): str(r.get('alimentador') or r.get('id')) for r in grafo.get('ramas') or []}
    return {nombre.get(z, z): n for z, n in zonas_por_alimentador(grafo).items()}


@dataclass
class Flujo:
    """Un flujo resuelto, por nombre de barra y de rama. ``v_fases`` y ``carga_fases`` llevan 0 en la fase que el
    elemento no tiene (117:RF-27); ``None`` si el flujo fue equilibrado."""

    converge: bool
    motor: str                     # el de ``CAPACIDADES``: oraculo, pgm, opendss o pandapower
    motor_flujo: str               # el que decidió (zbus, newton, pgm, dss, pandapower)
    por_fases: bool
    v: dict[str, float] = field(default_factory=dict)
    angulo: dict[str, float] = field(default_factory=dict)
    v_fases: dict[str, tuple[float, float, float]] | None = None
    carga: dict[str, float] = field(default_factory=dict)
    carga_fases: dict[str, tuple[float, float, float]] | None = None
    i_ka: dict[str, float] = field(default_factory=dict)
    i_ka_fases: dict[str, tuple[float, float, float]] | None = None
    perdidas_rama_kw: dict[str, float] = field(default_factory=dict)
    perdidas_kw: float = float('nan')
    perdidas_kvar: float = float('nan')
    cabecera_kw: float = float('nan')
    cabecera_kvar: float = float('nan')
    avisos: list[str] = field(default_factory=list)
    clase: dict[str, str] = field(default_factory=dict)
    kv: dict[str, float] = field(default_factory=dict)   # 042:RF-155: la nominal de cada barra, para juzgar solo media
    m: Muestra | None = None
    sol: Any = None

    def vm_extremos(self) -> tuple[tuple[float, str], tuple[float, str]]:
        """(mínima, barra) y (máxima, barra) de las barras alimentadas, por la peor de sus fases presentes."""
        vivas = [(x, n) for n, x in self.v.items() if x > 0]
        if not vivas:
            return (float('nan'), ''), (float('nan'), '')
        altas = vivas
        if self.v_fases:
            altas = [(max(t), n) for n, t in self.v_fases.items() if max(t) > 0]
        return min(vivas), max(altas)


def cargas_por_fase(m: Muestra, sol, inom_ka: Mapping[str, float]) -> tuple[dict, dict]:
    """La carga (%) y la corriente (kA) de cada fase de cada rama: la mayor de sus dos aristas, 0 en la fase que la rama
    no tiene (``DatosFases.ramas``)."""
    i3 = getattr(sol, 'i_ramas_fases', None)
    if i3 is None:
        return {}, {}
    i3 = np.asarray(i3, dtype=float)
    tiene = getattr(m.fases, 'ramas', None)
    kv = 10 ** m.x[:, 0]
    carga: dict[str, list[float]] = {}
    corriente: dict[str, list[float]] = {}
    for k, rama in enumerate(m.ramas):
        if k >= len(i3) or not np.all(np.isfinite(i3[k])):
            continue
        fila = np.where(tiene[k], i3[k], 0.0) if tiene is not None and k < len(tiene) else i3[k]
        i_base_ka = S_BASE / (math.sqrt(3.0) * kv[int(m.aristas[0, k])])
        c = carga.setdefault(rama, [0.0, 0.0, 0.0])
        a = corriente.setdefault(rama, [0.0, 0.0, 0.0])
        for f in range(3):
            a[f] = max(a[f], float(fila[f]) * i_base_ka)
            if m.inom[k] > 0:
                c[f] = max(c[f], 100.0 * float(fila[f]) / float(m.inom[k]))
    sin_inom = {r for r in carga if not inom_ka.get(r)}
    return ({r: tuple(c) for r, c in carga.items() if r not in sin_inom},
            {r: tuple(a) for r, a in corriente.items()})


def _perdidas_por_rama(m: Muestra, vc: np.ndarray) -> dict[str, complex]:
    """Las pérdidas serie de cada rama (kW + j kvar): |I|²·Z con la corriente de su caída, como el residuo de la
    muestra."""
    salida: dict[str, complex] = {}
    for k in range(0, m.aristas.shape[1], 2):
        a, b = int(m.aristas[0, k]), int(m.aristas[1, k])
        i = (vc[a] / m.ru[k] - vc[b] / m.rw[k]) / m.z[k]
        salida[m.ramas[k]] = salida.get(m.ramas[k], 0j) + complex(abs(i) ** 2 * m.z[k]) * S_BASE * 1000.0
    return salida


def _flujo_pandapower(grafo: Mapping[str, Any]) -> Flujo:
    import pandapower as pp

    from ..oraculo import sin_avisos_numericos
    from .red_pandapower import red_de_grafo

    net, barra, elemento = red_de_grafo(grafo)
    try:
        with sin_avisos_numericos():
            pp.runpp(net, algorithm='nr', init='auto', max_iteration=30, numba=False)
    except Exception as exc:  # noqa: BLE001 - pandapower avisa la divergencia con su excepción
        return Flujo(False, 'pandapower', 'pandapower', False, avisos=[f'pandapower no converge: {exc}'])
    f = Flujo(True, 'pandapower', 'pandapower', False)
    for n, i in barra.items():
        vm = net.res_bus.vm_pu.at[i]
        f.v[n] = float(vm) if np.isfinite(vm) else 0.0
        f.angulo[n] = math.radians(float(net.res_bus.va_degree.at[i])) if np.isfinite(vm) else 0.0
    for ident, (tabla, i) in elemento.items():
        if tabla == 'switch':
            continue
        res = net.res_line if tabla == 'line' else net.res_trafo
        f.clase[ident] = 'ElmLne' if tabla == 'line' else 'ElmTr2'
        if not getattr(net, tabla).in_service.at[i]:
            continue
        f.carga[ident] = float(res.loading_percent.at[i])
        f.i_ka[ident] = float(res.i_ka.at[i] if tabla == 'line' else res.i_hv_ka.at[i])
        f.perdidas_rama_kw[ident] = float(res.pl_mw.at[i]) * 1000.0
    f.perdidas_kw = float(net.res_line.pl_mw.sum() + net.res_trafo.pl_mw.sum()) * 1000.0
    f.perdidas_kvar = float(net.res_line.ql_mvar.sum() + net.res_trafo.ql_mvar.sum()) * 1000.0
    f.cabecera_kw = float(net.res_ext_grid.p_mw.sum()) * 1000.0
    f.cabecera_kvar = float(net.res_ext_grid.q_mvar.sum()) * 1000.0
    f.kv = {n: kv_de(grafo, n) for n in f.v}
    return f


def resolver(grafo: Mapping[str, Any], *, por_fases: bool = False, motor: str | None = None) -> Flujo:
    """117:RF-13: el flujo del grafo con el motor abierto.

    ``por_fases``: el desequilibrado de ``resolver_red`` (power-grid-model u OpenDSS, ``motor`` ``pgm``, ``dss`` o
    ``auto``); sin fases en la red o sin motor por fases, el equilibrado y ``por_fases`` en falso, con su aviso
    (117:RF-28). Sin ``por_fases``, el equilibrado con ``motor``: ``auto`` (Z-bus y Newton), ``zbus``, ``newton``,
    ``pgm``, ``dss`` u ``opendss``, o ``pandapower``."""
    pedido = (motor or 'auto').strip().lower()
    pedido = 'dss' if pedido == 'opendss' else pedido
    if not por_fases and pedido == 'pandapower':
        return _flujo_pandapower(grafo)
    m = muestra(grafo)
    sis = sistema_de(m)
    avisos: list[str] = []
    if por_fases:
        from ..digital_twin.flujo_fases import resolver_red

        if pedido not in ('pgm', 'dss', 'auto'):
            raise EstudioAbiertoError(f'el flujo por fases lo resuelven power-grid-model u OpenDSS, no «{pedido}»')
        sol = resolver_red(sis, m.s_carga, motor=pedido)
        decidio = sol.motor or 'zbus'
        avisos += list(sol.avisos)
        if m.fases is None:
            avisos.append(m.aviso_fases or 'la red no trae las letras de sus fases: flujo equilibrado')
    else:
        sol, decidio = resolver_con(sis, m.s_carga, pedido)
    fases = por_fases and sol.v_fases is not None and sol.convergio
    f = Flujo(bool(sol.convergio), MOTOR_DE.get(decidio, 'oraculo'), decidio, fases, avisos=avisos, m=m, sol=sol)
    ramas = {str(r.get('id')): r for r in grafo.get('ramas') or []}
    f.clase = {k: str(r.get('clase') or 'ElmLne') for k, r in ramas.items()}
    if not sol.convergio:
        return f
    v, th = np.asarray(sol.v, dtype=float), np.asarray(sol.theta, dtype=float)
    f.v = {n: float(v[i]) for i, n in enumerate(m.ids)}
    f.kv = {n: kv_de(grafo, n) for n in f.v}
    f.angulo = {n: float(th[i]) for i, n in enumerate(m.ids)}
    inom = {k: float(r.get('inom_ka') or 0.0) for k, r in ramas.items()}
    f.carga = {k: c for k, c in cargas_de_rama(m, v, th).items() if inom.get(k)}
    f.i_ka = {k: c / 100.0 * inom[k] for k, c in f.carga.items()}
    if fases:
        vf = tension_de_fases_presentes(m, sol.v_fases)
        f.v_fases = {n: (float(vf[i, 0]), float(vf[i, 1]), float(vf[i, 2])) for i, n in enumerate(m.ids)}
        cf, ia = cargas_por_fase(m, sol, inom)
        f.carga_fases, f.i_ka_fases = cf, ia
        f.carga.update({k: max(c) for k, c in cf.items()})
        f.i_ka.update({k: max(a) for k, a in ia.items()})
    vc = v * np.exp(1j * th)
    perdidas = _perdidas_por_rama(m, vc)
    f.perdidas_rama_kw = {k: x.real for k, x in perdidas.items()}
    f.perdidas_kvar = sum(x.imag for x in perdidas.values())
    f.perdidas_kw = float(sol.perdidas_pu) * S_BASE * 1000.0
    s = complex(np.sum(sol.s_fuentes)) * S_BASE * 1000.0
    f.cabecera_kw, f.cabecera_kvar = s.real, s.imag
    return f


def violaciones_de_flujo(f: Flujo, limites: Mapping[str, float] | None) -> list[dict[str, Any]]:
    """Las barras y ramas fuera de sus límites, con su valor, su límite y su margen (negativo: fuera) (117:RF-29)."""
    if not limites or not f.converge:
        return []
    salida = []
    lo, hi = limites.get('tension_min_pu'), limites.get('tension_max_pu')
    tope = limites.get('cargabilidad_max_pct')
    tensiones = ({n: [(FASES[k], x) for k, x in enumerate(t) if x > 0] for n, t in f.v_fases.items()}
                 if f.v_fases else {n: [('ABC', x)] for n, x in f.v.items() if x > 0})
    for n, por in sorted(tensiones.items()):
        # 042:RF-155: la tensión se juzga solo en las barras de media; las de baja de las SED no son violación (usuario,
        # 2026-12-10: «no le deben importar al conversor las violaciones en baja tensión»).
        if f.kv.get(n, 1.0) < 1.0:
            continue
        for fase, x in por:
            if lo is not None and x < lo:
                salida.append({'tipo': 'subtension', 'elemento': n, 'fase': fase, 'valor': x, 'limite': lo,
                               'margen': x - lo})
            if hi is not None and x > hi:
                salida.append({'tipo': 'sobretension', 'elemento': n, 'fase': fase, 'valor': x, 'limite': hi,
                               'margen': hi - x})
    if tope is not None:
        cargas = ({r: [(FASES[k], c) for k, c in enumerate(t) if c > 0] for r, t in f.carga_fases.items()}
                  if f.carga_fases else {})
        for r, c in f.carga.items():
            cargas.setdefault(r, [('ABC', c)])
        for r, por in sorted(cargas.items()):
            for fase, c in por:
                if c > tope:
                    salida.append({'tipo': 'sobrecarga', 'elemento': r, 'fase': fase, 'valor': c, 'limite': tope,
                                   'margen': tope - c, 'clase': f.clase.get(r, '')})
    return salida


def resumen_de(f: Flujo, grafo: Mapping[str, Any] | None = None,
               limites: Mapping[str, float] | None = None) -> dict[str, Any]:
    """Las cifras del flujo en las columnas de los estudios de DIgSILENT (``estudios_pf.COLUMNAS_RESULTADOS``) y, con el
    grafo, por alimentador (117:RF-13)."""
    (vmin, bmin), (vmax, bmax) = f.vm_extremos()
    mas = max(f.carga.items(), key=lambda kv: (kv[1], kv[0]), default=('', float('nan')))
    resumen: dict[str, Any] = {
        'converge': f.converge, 'vm_min': vmin, 'vm_min_barra': bmin, 'vm_max': vmax, 'vm_max_barra': bmax,
        'mas_cargado': mas[0], 'cargabilidad_max': mas[1], 'cabecera_kw': f.cabecera_kw,
        'cabecera_kvar': f.cabecera_kvar, 'perdidas_kw': f.perdidas_kw, 'perdidas_kvar': f.perdidas_kvar,
        'violaciones': len(violaciones_de_flujo(f, limites)),
        # 091:RF-60: la tensión de la cabecera por alimentador la lee el guion de DIgSILENT; el resumen de la red entera
        # no tiene una sola cabecera, y sin dato el diagnóstico usa la medida en la calibración.
        'fuente_pu': None}
    if grafo is not None and f.converge:
        por: dict[str, Any] = {}
        ramas = grafo.get('ramas') or []
        for nombre, barras in sorted(alimentadores(grafo).items()):
            zona = set(barras)
            propias = [str(r.get('id')) for r in ramas if r.get('desde') in zona or r.get('hasta') in zona]
            v = [f.v[n] for n in barras if f.v.get(n, 0) > 0]
            c = [f.carga[r] for r in propias if r in f.carga]
            por[nombre] = {'vm_min': min(v) if v else None, 'vm_max': max(v) if v else None,
                           'cargabilidad_max': max(c) if c else None,
                           'perdidas_kw': sum(f.perdidas_rama_kw.get(r, 0.0) for r in set(propias))}
        resumen['por_alimentador'] = por
    return resumen


def filas_de(f: Flujo) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Las barras y las ramas del resultado, por fase (las fases presentes) o ``ABC`` si fue equilibrado."""
    barras, ramas = [], []
    for n in sorted(f.v):
        if f.v_fases:
            for k, x in enumerate(f.v_fases[n]):
                if x > 0:
                    barras.append({'id': n, 'fase': FASES[k], 'v_pu': x})
        elif f.v[n] > 0:
            barras.append({'id': n, 'fase': 'ABC', 'v_pu': f.v[n], 'angulo': f.angulo.get(n)})
    for r in sorted(set(f.carga) | set(f.i_ka)):
        if f.carga_fases and r in f.carga_fases:
            for k, c in enumerate(f.carga_fases[r]):
                if c > 0:
                    ramas.append({'id': r, 'fase': FASES[k], 'carga_pct': c, 'clase': f.clase.get(r, '')})
        else:
            ramas.append({'id': r, 'fase': 'ABC', 'carga_pct': f.carga.get(r), 'i_ka': f.i_ka.get(r),
                          'perdidas_kw': f.perdidas_rama_kw.get(r), 'clase': f.clase.get(r, '')})
    return barras, ramas


def resultado(estudio: str, f: Flujo, grafo: Mapping[str, Any], *, limites: Mapping[str, float] | None = None,
              resumen: Mapping[str, Any] | None = None, evidencia: Mapping[str, Any] | None = None,
              tiempo_s: float | None = None) -> ResultadoEstudio:
    """El ``ResultadoEstudio`` de un estudio hecho sobre el flujo ``f``, con su evidencia (117:RF-25)."""
    barras, ramas = filas_de(f)
    ev = {'huella_modelo': huella(grafo), 'motor_flujo': f.motor_flujo, 'por_fases': f.por_fases,
          'avisos': list(f.avisos), **dict(evidencia or {})}
    return ResultadoEstudio(estudio=estudio, motor=f.motor, converge=f.converge, version=version_de(f.motor),
                            diagnosticos=list(f.avisos) + ([] if f.converge else ['el flujo no converge']),
                            barras=barras, ramas=ramas,
                            resumen={**resumen_de(f, grafo, limites), **dict(resumen or {})}, evidencia=ev,
                            tiempo_s=tiempo_s)


def medida_para_informe(r: ResultadoEstudio) -> dict[str, Any]:
    """117:RF-24: la medida de un flujo del motor abierto con las claves que lee ``informes.Caso.desde_medida``, como
    la que guardan los estudios de DIgSILENT, más el motor y su versión para la nota de cada tabla."""
    res = r.resumen
    medida: dict[str, Any] = {k: res.get(k) for k in ('cabecera_kw', 'cabecera_kvar', 'perdidas_kw', 'perdidas_kvar',
                                                     'vm_min', 'vm_min_barra', 'vm_max', 'vm_max_barra',
                                                     'cargabilidad_max', 'mas_cargado')}
    medida.update(converge=r.converge, motor=r.motor, version=r.version)
    por_fase: dict[str, tuple[float, str]] = {}
    barras: dict[str, float] = {}
    for b in r.barras:
        x = float(b.get('v_pu') or 0.0)
        if x <= 0:
            continue
        barras[b['id']] = min(x, barras.get(b['id'], x))
        if b.get('fase') in FASES and (b['fase'] not in por_fase or x < por_fase[b['fase']][0]):
            por_fase[b['fase']] = (x, b['id'])
    if set(por_fase) == set(FASES):
        medida['vm_min_fases'] = por_fase
    medida['barras'] = sorted(barras.items())
    elementos: dict[str, tuple[str, str, float]] = {}
    for x in r.ramas:
        c = x.get('carga_pct')
        if c is None:
            continue
        if x['id'] not in elementos or c > elementos[x['id']][2]:
            elementos[x['id']] = (x['id'], str(x.get('clase') or 'ElmLne'), float(c))
    medida['elementos'] = sorted(elementos.values())
    return medida

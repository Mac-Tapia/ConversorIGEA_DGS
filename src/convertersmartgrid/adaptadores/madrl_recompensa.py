"""La recompensa vectorial del episodio por años con la cadena de costos de la escalera (spec 114, T50, RF-116).

``dominio.recompensa_vectorial`` calculaba los cuatro componentes (obras, pérdidas, ENS y violaciones), su valor
presente y el frente de Pareto, pero ningún entorno la usaba: el de obras por años (``madrl_anios.EntornoAnios``) seguía
sumando el ``costo`` de cada acción en un solo número, y una obra sin costo entraba como cero. Aquí el episodio jugado se
traduce a esa recompensa:

- cada obra que puso el agente (no las vinculantes, que no paga: 114:RF-130) se costea con
  ``recompensa_vectorial.obra_de_la_escalera`` sobre la salida de ``escalera_optima.costos_de_alternativas`` (libro
  CAPEX vigente, SICODI, perfil y lo que la escalera deduce, por confirmar): la misma cadena que la escalera, por su
  alternativa (``escalera_optima.ALTERNATIVA``) y con su cantidad (módulos del banco, km de la sección o la terna, una
  unidad del regulador);
- cada año del episodio da su operación: las pérdidas de su flujo (MW) por las horas equivalentes de pérdidas que da
  quien llama, la ENS que se haya medido fuera (este entorno no simula fallas) y la violación que dejó el año;
- todo lo que falte (un costo, el COyM, las horas, un año del horizonte sin flujo) se reúne en una sola
  :class:`recompensa_vectorial.CostoFaltante`: el entorno dice cuál falta y no lo inventa.

El frente de Pareto de las alternativas se guarda junto a la política (``frente_pareto.json``) con su huella.
"""
from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

from ..aplicacion.escalera_optima import ALTERNATIVA
from ..dominio import recompensa_vectorial as rv
from ..dominio.util import write_json_atomic

__all__ = ['FICHERO_FRENTE', 'cantidad_de', 'guardar_frente', 'leer_frente', 'recompensa_del_episodio']

#: El nombre del frente de Pareto dentro de la carpeta de la política.
FICHERO_FRENTE = 'frente_pareto.json'


def cantidad_de(heredada: Any) -> float:
    """Las unidades con que se costea la obra: módulos del banco, km de la sección o de la terna, un regulador."""
    accion = heredada.accion
    if accion.tipo == 'banco':
        return float(heredada.modulos)
    if accion.tipo in ('seccion', 'terna'):
        return float(accion.km or 0.0)
    return 1.0


def recompensa_del_episodio(entorno: Any, costos: Mapping[str, Mapping[str, Any]], precios: rv.Precios, *,
                            tasa: float, coym_pct: float | None, horas_perdidas: float | None,
                            horizonte_anios: int | None = None, ens_mwh: Mapping[int, float] | None = None,
                            admitir_por_confirmar: bool = False) -> tuple[rv.Recompensa, list[str]]:
    """La recompensa vectorial de un episodio ya jugado de ``EntornoAnios`` y sus avisos.

    ``horizonte_anios``: por defecto, los años del episodio (del base al último); el valor presente «a 10 años» de la
    norma pide un episodio de esos años o, si no, la recompensa dice qué años no tienen flujo."""
    if not entorno.por_anio:
        raise rv.RecompensaError('el episodio no se jugó: no hay años cerrados')
    faltan: list[str] = []
    avisos: list[str] = []
    obras: list[rv.ObraCosteada] = []
    for h in entorno.heredadas:
        if not h.es_obra or h.vinculante:
            continue
        nombre = f'{h.agente} {h.accion.tipo} {h.accion.elemento}'
        alternativa = ALTERNATIVA.get(h.accion.escalon)
        cantidad = cantidad_de(h)
        if alternativa is None:
            faltan.append(f'la alternativa de la escalera del escalón «{h.accion.escalon}» ({nombre})')
            continue
        if cantidad <= 0:
            faltan.append(f'los km de la obra «{nombre}»: el grafo no los trae')
            continue
        try:
            obras.append(rv.obra_de_la_escalera(nombre, alternativa, cantidad, costos, h.anio_entrada, coym_pct,
                                                moneda=precios.moneda, admitir_por_confirmar=admitir_por_confirmar))
        except rv.CostoFaltante as exc:
            faltan += [f for f in exc.faltan if f not in faltan]
    operacion = []
    for r in entorno.por_anio:
        res = r.get('resultado') or {}
        perdidas_mw = float(res.get('perdidas_mw') or 0.0)
        if perdidas_mw and horas_perdidas is None:
            faltan.append(f'las horas equivalentes de pérdidas del año {r["anio"]} (para pasar MW a MWh)')
            perdidas_mwh = 0.0
        else:
            perdidas_mwh = perdidas_mw * float(horas_perdidas or 0.0)
        operacion.append(rv.OperacionAnual(int(r['anio']), perdidas_mwh,
                                           float((ens_mwh or {}).get(int(r['anio']), 0.0)),
                                           float(res.get('violacion') or 0.0)))
    if ens_mwh is None:
        avisos.append('la ENS no se midió en este entorno (no simula fallas): entra en cero; la da el N-1 del motor '
                      'abierto')                                                   # 114:RF-119
    anio_base = int(entorno.anio_base)
    horizonte = int(horizonte_anios) if horizonte_anios is not None else int(entorno.anios[-1]) - anio_base
    try:
        resultado = rv.recompensa(obras, operacion, precios, fuente_costos='escalera', tasa=float(tasa),
                                  anio_base=anio_base, horizonte_anios=max(horizonte, 1))
    except rv.CostoFaltante as exc:
        faltan += [f for f in exc.faltan if f not in faltan]
        raise rv.CostoFaltante(faltan) from None
    if faltan:
        raise rv.CostoFaltante(faltan)
    avisos += [f'costo por confirmar: {c}' for c in resultado.costos_por_confirmar]
    return resultado, avisos


def guardar_frente(carpeta_politica: Path | str, candidatos: Mapping[str, rv.Recompensa]) -> dict[str, Any]:
    """114:RF-116 (T50): el frente de Pareto de ``candidatos`` junto a la política, escrito de una vez."""
    carpeta = Path(carpeta_politica)
    if not carpeta.is_dir():
        raise FileNotFoundError(f'no existe la carpeta de la política: {carpeta}')
    frente = rv.frente_para_la_politica(candidatos)
    write_json_atomic(carpeta / FICHERO_FRENTE, frente)
    return frente


def leer_frente(carpeta_politica: Path | str) -> dict[str, Any] | None:
    """El frente guardado con la política, o ``None`` si no hay."""
    import json

    ruta = Path(carpeta_politica) / FICHERO_FRENTE
    try:
        datos = json.loads(ruta.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    return datos if isinstance(datos, dict) else None

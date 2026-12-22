"""Oráculo PINN/GNN del estado eléctrico (spec 024, T11).

Aprende de los episodios del búfer la relación entre topología, inyecciones y tensiones
(RF-13 a RF-19), con una red de grafos que pasa mensajes por las ramas: los mismos pesos
sirven para cualquier red, de 10 o de 2 500 nodos (RF-44). Es una PINN porque su pérdida
suma al error frente a DIgSILENT el residuo del balance de potencia de cada nodo calculado
con las impedancias reales de la red (contrato físico de la spec, sección D).

La incertidumbre sale de un conjunto de modelos con semillas distintas (RF-15); una red
fuera de lo aprendido no se extrapola y pide el cálculo a DIgSILENT (RF-19). Cada modelo
entrenado queda registrado con la consulta y los episodios que usó (RF-13) y se promueve
solo si supera las puertas sin empeorar los casos dorados (RF-16, RF-42); el anterior se
conserva para volver a él. DIgSILENT sigue siendo la referencia (principio 1).

PyTorch es el extra opcional ``ml``: sin él, ``ModeloRadial`` (barrido físico) cumple el
mismo contrato (RF-38) y el resto del conversor funciona.
"""
from __future__ import annotations

from ...dominio.util import publicar_duradero, cuenta as _cuenta

import hashlib
import json
import math
import random
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Protocol

import numpy as np

from ...aplicacion.evaluacion_modelos import PoliticaDeError, alcance_de, evaluar_candidato, particionar_registros
from .buffer import BuferEpisodios, Consulta
from .contratos_fisicos import VERSION_GRAFO, VERSIONES_GRAFO, Z_ACOPLADOR_PU, validar_alcance_fisico, version_compatible
from ...dominio.digital_twin.episode import Clase, Episodio
from .escenarios import Escenario, familia, particion, reparto_del_sistema
from .subred import cortes, cortes_serializados, muestras_por_alimentador, subred
# La muestra y su física viven en ``muestra_radial`` (002:RF-4): aquí se exponen con los mismos nombres de siempre.
from .muestra_radial import (ARQUITECTURA_FASES, CLAVE_CORTES, EPS_CONFORME, ESCALAS_DE_CORRECCION, FISICAS,
                             PISO_DESVIACION_OBJETIVO, S_BASE, ModeloMallado, ModeloRadial, Muestra, barras_electricas,
                             cargabilidad_de_flujo, escalar_nodo, fraccion_fuera_de_rango,
                             grafo_de_muestra, imponer_fronteras, media_por_grafo, muestra, nodos_fuera_de_rango,
                             perdidas_fisicas, residuo, sistema_de, torch_ml)
from .rasgos import DIM_NODO_CSG, DIM_RAMA_CSG, RASGOS_NODO_CSG2, RASGOS_RAMA_CSG2, rasgos_csg2
from ...dominio.runtime_paths import raiz_programa
# La GPU del gemelo y del asistente es una sola regla, en el coordinador de entrenamientos: el
# asistente (aplicación) la pedía importando este adaptador (002:RF-2). Aquí siguen sus nombres.
from ...aplicacion.training_coordinator import SinGPU, dispositivo
from ...dominio.contratos_aprendizaje import CicloBloqueado

_torch = torch_ml
_media_por_grafo = media_por_grafo
_nodos_fuera_de_rango = nodos_fuera_de_rango

#: Clases que enseñan tensiones (RF-14: las violaciones y rechazos, no como objetivo).
CLASES_OBJETIVO = (Clase.ACCEPTED.value, Clase.COUNTERFACTUAL.value)
#: Miembros del conjunto: la desviación entre ellos es la incertidumbre (RF-15).
MIEMBROS = 3


class Modelo(Protocol):
    """Contrato de un oráculo: el de la PINN y el de cualquier otro modelo (RF-38)."""

    nombre: str

    def predecir(self, grafo: Mapping[str, Any]) -> dict[str, Any]: ...




def por_que_no_ensena(e: Episodio) -> str | None:
    """Por qué un episodio no entra en el entrenamiento; ``None`` si entra (045:RF-2, RF-4)."""
    grafo = (e.topologia or {}).get('grafo')
    if not grafo or not (e.flujo.get('tensiones') or {}).get('valores'):
        return 'sin grafo o sin tensiones'
    if grafo.get('version') not in VERSIONES_GRAFO:                       # 082:RF-85: la 3 sigue enseñando
        return f"grafo de la versión {grafo.get('version')}, anterior a la {min(VERSIONES_GRAFO)}"
    bloqueos = validar_alcance_fisico(grafo)
    return f'física no representada: {bloqueos[0]}' if bloqueos else None


def muestra_de_episodio(e: Episodio) -> Muestra | None:
    """La muestra de un episodio que puede enseñar; ``None`` si no (``por_que_no_ensena``)."""
    if por_que_no_ensena(e) is not None:
        return None
    m = muestra(e.topologia['grafo'], e.flujo['tensiones']['valores'],
                familia({'nativo': e.nativo, 'accion': e.accion, 'topologia': e.topologia}))
    # 045:RF-13: el proyecto viaja con la muestra. Solo lo ponía ``_muestras``, y ``reproducir`` sin
    # particiones guardadas repartía por huella un modelo entrenado con la red de prueba declarada aparte.
    m.proyecto = str((e.nativo or {}).get('project') or '')
    # 082:RF-61: los alimentadores salen de las clases de las ramas, que el grafo rehecho de la muestra ya no trae: sin
    # ellos, un modelo por alimentador no podría predecir la prueba, que se mide con ese grafo rehecho.
    m.cortes = cortes_serializados(e.topologia['grafo'])
    m.cargabilidad = cargabilidad_de_flujo(e.flujo)                     # 082:RF-49
    return m




# ------------------------------------------------------------------ red de grafos




def _parametros(cfg: Entrenamiento) -> int:
    """Parámetros de un miembro de ``_red`` sin construirla (sin GPU), para la auditoría
    (027:RF-33): 309 506 con 64 ocultas y 8 pasos, lo mismo que cuenta PyTorch."""
    h, k = cfg.ocultas, cfg.pasos
    if cfg.arquitectura == ARQUITECTURA_FASES:
        from . import pinn_fases
        return pinn_fases.parametros(cfg)
    if cfg.arquitectura == 'powerflownet':
        return h * h + 19 * h + (k - 1) * (4 * h * h + h) + 8 * h + 2
    dn, de = _dimensiones(cfg.arquitectura)
    entrada = (dn * h + h) + (h * h + h)
    por_paso = ((2 * h + de) * h + h) + (h * h + h) + (6 * h * h + 6 * h)   # mensaje y GRUCell
    salida = (h * h + h) + (2 * h + 2)
    return entrada + k * por_paso + salida


#: Nombre de la arquitectura propia antes de la spec 058, en los manifiestos ya guardados.
ARQUITECTURA_ANTERIOR = {'igea': 'csg'}  # legado-058
#: 082:RF-39, RF-40: ``csg2`` es la misma red con los rasgos eléctricos de ``rasgos.py``; ``csg`` se queda como estaba.
ARQUITECTURAS = ('csg', 'csg2', 'powerflownet', ARQUITECTURA_FASES)
#: 082:RF-56: la unidad de muestra del entrenamiento; la primera es la de siempre.
MUESTRAS = ('sistema', 'alimentador')


def _dimensiones(arquitectura: str) -> tuple[int, int]:
    """Entradas por nodo y por rama de la red propia: 7 y 3 en ``csg``; 17 y 11 en ``csg2``."""
    if ARQUITECTURA_ANTERIOR.get(arquitectura, arquitectura) == 'csg2':
        return len(RASGOS_NODO_CSG2), len(RASGOS_RAMA_CSG2)
    return DIM_NODO_CSG, DIM_RAMA_CSG


def _red(ocultas: int = 64, pasos: int = 8, arquitectura: str = 'csg'):
    """GNN: codifica nodos, pasa mensajes ``pasos`` veces por las ramas y da (ΔV, θ)."""
    if arquitectura == 'powerflownet':
        from .adaptador_pyg import crear_red_powerflownet
        return crear_red_powerflownet(ocultas, pasos)
    if arquitectura == ARQUITECTURA_FASES:
        from . import pinn_fases
        return pinn_fases.crear_red(ocultas, pasos)
    if ARQUITECTURA_ANTERIOR.get(arquitectura, arquitectura) not in ('csg', 'csg2'):
        raise ValueError(f'arquitectura de gemelo no soportada: {arquitectura}')
    torch = _torch()
    nn = torch.nn
    por_nodo, por_rama = _dimensiones(arquitectura)

    class Red(nn.Module):
        def __init__(self):
            super().__init__()
            self.entrada = nn.Sequential(nn.Linear(por_nodo, ocultas), nn.SiLU(), nn.Linear(ocultas, ocultas))
            self.mensaje = nn.ModuleList(nn.Sequential(nn.Linear(2 * ocultas + por_rama, ocultas), nn.SiLU(),
                                                       nn.Linear(ocultas, ocultas)) for _ in range(pasos))
            self.actualiza = nn.ModuleList(nn.GRUCell(ocultas, ocultas) for _ in range(pasos))
            self.salida = nn.Sequential(nn.Linear(ocultas, ocultas), nn.SiLU(), nn.Linear(ocultas, 2))
            # 045:RF-15: la corrección empieza en cero y el híbrido, en la física. Con la capa final al azar,
            # la primera época ya se apartaba hasta 0,05 p.u. (pérdida 1,4·10⁻² frente a 3,8·10⁻⁵ de los datos) y la
            # ablación del 2026-11-21 dejó el híbrido en 5,25·10⁻⁴ p.u. frente a 2,07·10⁻⁴ de la física sola.
            # Es la inicialización a cero de la rama residual (Bachlechner et al., 2021, ReZero).
            nn.init.zeros_(self.salida[-1].weight)
            nn.init.zeros_(self.salida[-1].bias)

        def forward(self, x, aristas, e):
            h = self.entrada(x)
            a, b = aristas
            for msg, upd in zip(self.mensaje, self.actualiza, strict=True):
                m = msg(torch.cat([h[a], h[b], e], dim=1))
                agg = torch.zeros_like(h).index_add_(0, b, m)
                h = upd(agg, h)
            out = self.salida(h)
            # Híbrido: la tensión del barrido físico (columnas 5 y 6) más la corrección que la
            # red aprende de DIgSILENT. Solo con mensajes, la consigna de la fuente no llegaba a
            # los nodos a cientos de tramos (IN191–TA295: error de 0,035 p.u., 2026-10-22).
            v = x[:, 5] + 0.1 * torch.tanh(out[:, 0])
            th = x[:, 6] + 0.2 * torch.tanh(out[:, 1])
            # En la fuente tensión y ángulo son dato, no predicción (045:RF-5): el ángulo flotaba.
            es_fuente = x[:, 3] > 0.5
            return torch.where(es_fuente, x[:, 4], v), torch.where(es_fuente, x[:, 6], th)

    return Red()


def _con_base(m: Muestra, exponente: float = 0.0, fisica: str = 'mallado') -> np.ndarray:
    """Las entradas del nodo con la tensión y el ángulo de la física, calculados una vez."""
    if m.base is None or m.base_clave != (fisica, exponente):
        modelo = FISICAS[fisica](exponente=exponente)
        p = modelo.predecir_muestra(m) if fisica == 'mallado' else modelo.predecir(_grafo_de_muestra(m))
        m.base = np.stack([p['v'], p['theta']], axis=1)
        m.base_clave = (fisica, exponente)
    return np.concatenate([m.x, m.base], axis=1)


def _tensores(m: Muestra, disp, exponente: float = 0.0, fisica: str = 'mallado', arquitectura: str = 'csg',
              fichas: Mapping[str, Any] | None = None):
    """Entradas de la red: las 7 por nodo y 3 por rama de ``csg``, o las 17 y 11 de ``csg2`` (082:RF-39, RF-40) con
    las fichas de SED del modelo, nunca las del perfil de este equipo (RF-44)."""
    torch = _torch()
    x = _con_base(m, exponente, fisica)
    if ARQUITECTURA_ANTERIOR.get(arquitectura, arquitectura) == 'csg2':
        nodo, e = rasgos_csg2(m, residuo(m, m.base[:, 0], m.base[:, 1], exponente), fichas)
        x = np.concatenate([x, nodo], axis=1)
    else:
        e = np.stack([np.log10(np.abs(m.z) + 1e-9), np.angle(m.z), np.log10(m.inom + 1e-6)], axis=1)
    return (torch.tensor(x, dtype=torch.float32, device=disp),
            torch.tensor(m.aristas, dtype=torch.long, device=disp),
            torch.tensor(e, dtype=torch.float32, device=disp))


def _tensores_de(m: Muestra, disp, cfg: Entrenamiento):
    """``_tensores`` con lo que fija la configuración del modelo: física, modelo de carga, arquitectura y fichas."""
    if cfg.arquitectura == ARQUITECTURA_FASES:
        from . import pinn_fases
        return pinn_fases.tensores(m, disp, cfg)                  # 082:RF-69, RF-70
    return _tensores(m, disp, cfg.exponente_carga, cfg.fisica, cfg.arquitectura, cfg.fichas_sed)


def _fisica(m: Muestra, disp, exponente: float = 0.0, dtype=None) -> dict:
    """Tensores fijos de la pérdida física de una muestra, creados una sola vez.

    Crearlos en cada paso agotó la memoria con IN191–TA295 (2470 nodos, 2026-10-22: «CUDA
    error: Memory allocation failure» con 1,3 GB de RAM libre) y tumbó la web.
    """
    torch = _torch()
    dtype = dtype or torch.float32
    grupo, real, exigir, n = barras_electricas(m)
    z = m.z[real]
    return {'a': torch.tensor(m.aristas[0][real], device=disp), 'b': torch.tensor(m.aristas[1][real], device=disp),
            'zr': torch.tensor(z.real, dtype=dtype, device=disp),
            'zi': torch.tensor(z.imag, dtype=dtype, device=disp),
            'ru': torch.tensor(m.ru[real], dtype=dtype, device=disp),
            'rw': torch.tensor(m.rw[real], dtype=dtype, device=disp),
            'sp': torch.tensor(m.s_carga.real, dtype=dtype, device=disp),
            'sq': torch.tensor(m.s_carga.imag, dtype=dtype, device=disp),
            # 082:RF-32: el shunt entero, como ``residuo``: su parte activa son las pérdidas del banco y la rama a tierra
            # (``pfe`` del TypTr2). Hasta el 2026-12-06 solo iba ``bq`` y la PINN aprendía contra otra física.
            'bp': torch.tensor(m.s_shunt.real, dtype=dtype, device=disp),
            'bq': torch.tensor(m.s_shunt.imag, dtype=dtype, device=disp),
            'grupo': torch.tensor(grupo, dtype=torch.long, device=disp), 'n': n,
            'exigir': torch.tensor(exigir, device=disp), 'exponente': exponente,
            # 045:RF-6: lo que es dato, para medir el error de fronteras aparte.
            'fuente': torch.tensor(m.fuente, device=disp),
            'consigna': torch.tensor(m.x[:, 4], dtype=dtype, device=disp),
            'alimentado': torch.tensor(m.alimentado, device=disp),
            'cuenta': torch.tensor(np.bincount(grupo, minlength=n), dtype=dtype, device=disp)}


def _residuo_torch(f: dict, v, theta):
    """El balance de cada barra eléctrica (``barras_electricas``), al cuadrado."""
    pb, qb = _balance_torch(f, v, theta)
    return (pb ** 2 + qb ** 2)[f['exigir']]


def _residuo_medio_torch(f: dict, v, theta) -> float:
    """La media por nodo de ``residuo`` (p.u.), la que miran las puertas de 044, sin gradiente (045:RF-15)."""
    if f.get('fases3'):
        from . import pinn_fases
        return pinn_fases.residuo_medio(f, v, theta)              # 082:RF-71
    torch = _torch()
    with torch.no_grad():
        pb, qb = _balance_torch(f, v, theta)
        por_barra = torch.sqrt(pb ** 2 + qb ** 2) * f['exigir'].to(pb.dtype)
        return float(por_barra[f['grupo']].mean()) if f['grupo'].numel() else 0.0


def _balance_torch(f: dict, v, theta):
    """Desbalance activo y reactivo de cada barra eléctrica, con gradiente."""
    torch = _torch()
    a, b, zr, zi = f['a'], f['b'], f['zr'], f['zi']
    vr, vi = v * torch.cos(theta), v * torch.sin(theta)
    ru, rw = f['ru'], f['rw']
    dr, di = vr[a] / ru - vr[b] / rw, vi[a] / ru - vi[b] / rw
    den = (zr * zr + zi * zi) * ru
    ir, ii = (dr * zr + di * zi) / den, (di * zr - dr * zi) / den
    i_r = torch.zeros_like(v).index_add_(0, a, ir)
    i_i = torch.zeros_like(v).index_add_(0, a, ii)
    e = v.abs() ** f['exponente']
    p = vr * i_r + vi * i_i + f['sp'] * e + f['bp'] * v * v
    q = vi * i_r - vr * i_i + f['sq'] * e + f['bq'] * v * v
    pb = torch.zeros(f['n'], dtype=v.dtype, device=v.device).index_add_(0, f['grupo'], p)
    qb = torch.zeros(f['n'], dtype=v.dtype, device=v.device).index_add_(0, f['grupo'], q)
    return pb, qb


def _fronteras_torch(f: dict, v, theta):
    """``error_de_fronteras`` con gradiente: mismos términos, en PyTorch."""
    torch = _torch()
    fuente, vivo, grupo, cuenta = f['fuente'], f['alimentado'], f['grupo'], f['cuenta']
    suma = torch.zeros(f['n'], dtype=v.dtype, device=v.device).index_add_(0, grupo, v)
    media = suma / cuenta.clamp(min=1)
    errores = [v[fuente] - f['consigna'][fuente], theta[fuente], v[~vivo], theta[~vivo],
               (v - media[grupo])[(cuenta[grupo] > 1) & vivo]]
    todos = torch.cat(errores)
    # Una red sin fuentes no llega a entrenar; aquí un NaN se llevaría todos los pesos.
    return (todos ** 2).mean() if todos.numel() else torch.zeros((), dtype=v.dtype, device=v.device)


def _terminos_torch(f: dict, v, theta, objetivo, mascara) -> dict:
    """Los tres términos de la pérdida, sin sumar (045:RF-6)."""
    if f.get('fases3'):
        from . import pinn_fases
        return pinn_fases.terminos(f, v, theta, objetivo, mascara)          # 082:RF-71
    balance = _residuo_torch(f, v, theta)
    # Sin barras libres no hay balance que medir: 0, como ``perdidas_fisicas``. La media de nada era NaN y la pérdida de
    # la época salía «nan» (ciclo del 2026-11-12, cinco episodios de TM192).
    fisica = balance.mean() if balance.numel() else balance.sum()
    return {'datos': ((v - objetivo)[mascara] ** 2).mean(), 'fisica': fisica,
            'fronteras': _fronteras_torch(f, v, theta)}


def juntar_lote(items: Sequence[tuple]) -> tuple:
    """Une los grafos de un lote en uno solo, sin ramas entre ellos (082:RF-33), como el ``Batch`` de PyG.

    Cada elemento es lo que ``_entrenar_en`` prepara de una muestra: ``(física, x, aristas, rasgos de rama, objetivo,
    máscara)``. Los índices de nodo (``a``, ``b`` y las aristas) se desplazan por los nodos de los grafos anteriores y los
    de barra (``grupo``) por sus barras; los demás tensores de la física se concatenan tal cual, también los que añada
    ``_fisica`` más adelante. ``grafo_nodo`` y ``grafo_barra`` dicen de qué grafo es cada nodo y cada barra.
    """
    torch = _torch()
    fisicas = [it[0] for it in items]
    nodos = [int(it[1].shape[0]) for it in items]
    barras = [int(f['n']) for f in fisicas]
    off_n = np.concatenate([[0], np.cumsum(nodos)[:-1]]).astype(int)
    off_b = np.concatenate([[0], np.cumsum(barras)[:-1]]).astype(int)
    f: dict = {}
    for clave, primero in fisicas[0].items():
        if clave == 'n':
            f[clave] = sum(barras)
        elif not torch.is_tensor(primero):
            f[clave] = primero                         # el exponente de la carga: el mismo en todo el modelo
        elif clave in ('a', 'b'):
            f[clave] = torch.cat([g[clave] + int(o) for g, o in zip(fisicas, off_n, strict=True)])
        elif clave == 'grupo':
            f[clave] = torch.cat([g[clave] + int(o) for g, o in zip(fisicas, off_b, strict=True)])
        else:
            f[clave] = torch.cat([g[clave] for g in fisicas])
    disp = items[0][1].device
    f['grafos'] = len(items)
    f['grafo_nodo'] = torch.cat([torch.full((k,), i, dtype=torch.long, device=disp) for i, k in enumerate(nodos)])
    f['grafo_barra'] = torch.cat([torch.full((k,), i, dtype=torch.long, device=disp) for i, k in enumerate(barras)])
    x = torch.cat([it[1] for it in items])
    aristas = torch.cat([it[2] + int(o) for it, o in zip(items, off_n, strict=True)], dim=1)
    return f, x, aristas, torch.cat([it[3] for it in items]), torch.cat([it[4] for it in items]), \
        torch.cat([it[5] for it in items])




def terminos_por_grafo(f: dict, v, theta, objetivo, mascara) -> dict:
    """Los términos de ``_terminos_torch`` de cada grafo de un lote de ``juntar_lote`` (082:RF-33), con gradiente."""
    if f.get('fases3'):
        from . import pinn_fases
        return pinn_fases.terminos_por_grafo(f, v, theta, objetivo, mascara)  # 082:RF-71
    torch = _torch()
    grafos, nodo, barra = f['grafos'], f['grafo_nodo'], f['grafo_barra']
    datos, cuenta_datos = _media_por_grafo(((v - objetivo) ** 2)[mascara], nodo[mascara], grafos)
    pb, qb = _balance_torch(f, v, theta)
    fisica, _ = _media_por_grafo((pb ** 2 + qb ** 2)[f['exigir']], barra[f['exigir']], grafos)
    # ``_fronteras_torch`` por grafo: cada fuente aporta dos errores (tensión y ángulo), cada nodo sin alimentar otros dos
    # y cada nodo vivo de una barra de varios su distancia a la media de la barra.
    fuente, vivo, grupo, cuenta = f['fuente'], f['alimentado'], f['grupo'], f['cuenta']
    media = torch.zeros(f['n'], dtype=v.dtype, device=v.device).index_add_(0, grupo, v) / cuenta.clamp(min=1)
    cero = torch.zeros_like(v)
    en_barra = (cuenta[grupo] > 1) & vivo
    suma = (torch.where(fuente, (v - f['consigna']) ** 2 + theta ** 2, cero)
            + torch.where(~vivo, v ** 2 + theta ** 2, cero)
            + torch.where(en_barra, (v - media[grupo]) ** 2, cero))
    errores = 2 * fuente.to(v.dtype) + 2 * (~vivo).to(v.dtype) + en_barra.to(v.dtype)
    s = torch.zeros(grafos, dtype=v.dtype, device=v.device).index_add_(0, nodo, suma)
    k = torch.zeros(grafos, dtype=v.dtype, device=v.device).index_add_(0, nodo, errores)
    fronteras = torch.where(k > 0, s / k.clamp(min=1), torch.zeros_like(s))
    return {'datos': datos, 'fisica': fisica, 'fronteras': fronteras, 'con_datos': cuenta_datos > 0}


def terminos_del_lote(f: dict, v, theta, objetivo, mascara) -> dict:
    """La media por grafo de cada término (082:RF-33): un grafo grande no pesa más que uno pequeño. El de datos, en los
    grafos que tienen alguna barra medida."""
    t = terminos_por_grafo(f, v, theta, objetivo, mascara)
    con = t.pop('con_datos')
    datos = t['datos'][con].mean() if bool(con.any()) else t['datos'].sum() * 0.0
    return {'datos': datos, 'fisica': t['fisica'].mean(), 'fronteras': t['fronteras'].mean()}




def normalizacion_objetivo(muestras: Sequence[Muestra], exponente: float = 0.0,
                           fisica: str = 'mallado') -> tuple[float, float]:
    """Media y desviación de V_DIgSILENT − V_física en las barras medidas del entrenamiento (082:RF-34)."""
    diferencias = [(m.v - _con_base(m, exponente, fisica)[:, 5])[m.mascara] for m in muestras
                   if m.v is not None and m.mascara is not None]
    todas = np.concatenate(diferencias) if diferencias else np.zeros(0)
    if not todas.size:
        return 0.0, PISO_DESVIACION_OBJETIVO
    return float(todas.mean()), max(float(todas.std()), PISO_DESVIACION_OBJETIVO)


def escala_de_datos(cfg: Entrenamiento) -> float:
    """Factor del término de datos (082:RF-34): 1/σ² con el objetivo normalizado; 1 sin él.

    ((v − base − μ)/σ − (V − base − μ)/σ)² = (v − V)²/σ²: la media se cancela y la red sigue dando física + corrección.
    """
    if not cfg.normalizar_objetivo or not cfg.objetivo_desviacion:
        return 1.0
    return 1.0 / max(float(cfg.objetivo_desviacion), PISO_DESVIACION_OBJETIVO) ** 2


def peso_adaptativo(red, datos, fisica, anterior: float, alfa: float = 0.9) -> float:
    """El peso de la física por el algoritmo 1 de Wang, Teng y Perdikaris (2021, «Understanding and mitigating gradient
    flow pathologies in physics-informed neural networks», SIAM J. Sci. Comput. 43(5), A3055–A3081) (082:RF-36).

    λ̂ = max|∇θ L_datos| / media|∇θ L_física| sobre todos los pesos y λ ← (1 − α)·λ + α·λ̂. El término de datos es el
    que no se pondera, como el residuo en el artículo. Los gradientes se piden con ``torch.autograd.grad``, sin dejar
    nada en ``.grad`` para el paso del optimizador. Sin gradiente de la física no hay cociente: queda ``anterior``.
    """
    torch = _torch()
    pesos = [p for p in red.parameters() if p.requires_grad]

    def gradiente(termino):
        if not termino.requires_grad:
            return torch.zeros(sum(p.numel() for p in pesos), dtype=torch.float64)
        g = torch.autograd.grad(termino, pesos, retain_graph=True, allow_unused=True)
        return torch.cat([(gi if gi is not None else torch.zeros_like(p)).flatten() for gi, p in zip(g, pesos,
                                                                                                    strict=True)])

    g_datos, g_fisica = gradiente(datos).abs(), gradiente(fisica).abs()
    media = float(g_fisica.mean()) if g_fisica.numel() else 0.0
    if not math.isfinite(media) or media <= 0.0:
        return anterior
    nuevo = float(g_datos.max()) / media
    return (1.0 - alfa) * anterior + alfa * nuevo if math.isfinite(nuevo) else anterior


def completar_configuracion(cfg: Entrenamiento, muestras: Sequence[Muestra]) -> Entrenamiento:
    """Lo que la configuración saca de los datos antes de entrenar: la normalización del objetivo si se pide (082:RF-34,
    RF-35) y las fichas de SED de ``csg2`` si no las trae (RF-44). Sin pedirlo, la configuración queda como estaba."""
    cambios: dict[str, Any] = {}
    if cfg.normalizar_objetivo and cfg.arquitectura == ARQUITECTURA_FASES:
        from . import pinn_fases
        media, desviacion = pinn_fases.normalizacion(muestras, cfg.exponente_carga)       # 082:RF-71
        cambios.update(objetivo_media=media, objetivo_desviacion=desviacion)
    elif cfg.normalizar_objetivo:
        media, desviacion = normalizacion_objetivo(muestras, cfg.exponente_carga, cfg.fisica)
        cambios.update(objetivo_media=media, objetivo_desviacion=desviacion)
    if cfg.arquitectura == 'csg2' and cfg.fichas_sed is None:
        from . import rasgos
        cambios['fichas_sed'] = rasgos.fichas_del_perfil()
    return Entrenamiento(**{**cfg.__dict__, **cambios}) if cambios else cfg


@dataclass
class Entrenamiento:
    epocas: int = 300
    lr: float = 3e-3
    peso_fisico: float = 1e-4
    """La física de la base no tiene la capacidad de las líneas ni las tomas: con peso 1 la red
    se quedaba en ella (0,0032 p.u. en IN191–TA295); con 10⁻⁴ aprende lo que le falta de
    DIgSILENT (0,00046 p.u. en escenarios no vistos, residuo 0,011; 2026-10-24)."""
    ocultas: int = 64
    pasos: int = 8
    semilla: int = 0
    exponente_carga: float = 0.0
    """Modelo de carga de la física, elegido con los datos (``elegir_exponente``)."""
    fisica: str = 'mallado'
    """Física de la base (``FISICAS``): los pesos solo valen sobre la base con que se entrenaron."""
    paciencia: int = 60
    """Épocas sin mejorar el error de validación antes de parar (027:RF-5): con 300 épocas fijas
    el miembro seguía hasta el final aunque la validación ya no bajara."""
    cada: int = 5
    """Cada cuántas épocas se mide la validación."""
    lr_min: float = 1e-5
    """Tasa final del coseno (027:RF-6)."""
    recorte: float = 1.0
    """Norma máxima del gradiente (027:RF-6): con cargas grandes, el residuo físico daba saltos."""
    cobertura: float = 0.9
    """Cobertura del intervalo conforme de tensión por barra (027:RF-12)."""
    arquitectura: str = 'csg'
    peso_fronteras: float = 0.0
    """Peso del error de fronteras (045:RF-6). Se mide siempre y por defecto no se optimiza: la red ya
    impone la fuente, y un peso nuevo cambiaría el objetivo sin una medida que lo justifique."""
    residuo_tope: float = 0.05
    """Residuo físico medio (p.u.) que no puede superar una época elegida en validación ni una predicción
    (045:RF-15, RF-16): el de ``Puertas.residuo_max``, que el entrenamiento copia de sus puertas."""
    # 082:RF-33 a RF-37 (investigación del 2026-12-06, P4): el modelo en uso no aprendía de los datos (término de datos
    # 2,488·10⁻⁵ p.u.² en la época 0 y 2,493·10⁻⁵ en la última) con un grafo por paso, sin normalizar y con el peso
    # físico fijo frente a un término físico de 0,31 a 0,95 p.u.². Por defecto, lo de antes: un ``modelo.json`` sin
    # estos campos se abre y se reentrena como se entrenó (RF-37).
    lote: int = 1
    """Grafos por paso del optimizador (RF-33): su unión disjunta, con la media de los términos de cada grafo."""
    normalizar_objetivo: bool = False
    """Término de datos dividido por la varianza de V_DIgSILENT − V_física del entrenamiento (RF-34)."""
    objetivo_media: float | None = None
    """Media de V_DIgSILENT − V_física (RF-35); en el cuadrado de una diferencia se cancela y se guarda para leerla."""
    objetivo_desviacion: float | None = None
    """Desviación de V_DIgSILENT − V_física (RF-35), nunca menor que ``PISO_DESVIACION_OBJETIVO``."""
    peso_adaptativo: bool = False
    """Peso de la física por el algoritmo 1 de Wang, Teng y Perdikaris (2021) en vez de ``peso_fisico`` fijo (RF-36)."""
    alfa_peso: float = 0.9
    """α del promedio móvil del peso adaptativo: el de Wang, Teng y Perdikaris (2021)."""
    cada_peso: int = 10
    """Cada cuántos pasos se recalcula el peso adaptativo: dos gradientes más por paso duplicarían el tiempo."""
    fichas_sed: dict | None = None
    """Las fichas de SED con que se calcularon los rasgos de ``csg2`` (082:RF-44): ``{'perfil': [...], 'conversor':
    [...]}``. Viajan con el modelo porque Colab y otro equipo no tienen el perfil de la empresa."""
    muestra: str = 'sistema'
    """082:RF-56, RF-62: de qué aprende cada paso, ``sistema`` (el episodio entero, lo de antes) o ``alimentador`` (cada
    subred cortada en la barra de su SET). Un ``modelo.json`` sin el campo se abre por sistema, como se entrenó."""

    def __post_init__(self):
        # Los modelos entrenados antes de la spec 058 guardan el nombre anterior.
        object.__setattr__(self, 'arquitectura',
                           ARQUITECTURA_ANTERIOR.get(self.arquitectura, self.arquitectura))
        if self.muestra not in MUESTRAS:
            raise ValueError(f"muestra del gemelo no soportada: {self.muestra} (se admiten {', '.join(MUESTRAS)})")


def entrenar_miembro(muestras: Sequence[Muestra], cfg: Entrenamiento, inicial: dict | None = None,
                     log: Callable[[str], None] = lambda _m: None, validacion: Sequence[Muestra] = (),
                     historial: list | None = None, al_validar: Callable[[int, float], None] | None = None,
                     terminos: list | None = None):
    """Un miembro del conjunto: error frente a DIgSILENT + residuo físico (PINN).

    Con ``validacion``, para tras ``cfg.paciencia`` épocas sin mejorar y devuelve los pesos de
    la mejor época (027:RF-5); ``historial`` recibe ``(época, mae de validación)`` y
    ``al_validar`` se llama con los dos tras cada medida (la poda de la búsqueda, RF-7).
    ``terminos`` recibe, por época, la media de datos, física y fronteras (045:RF-6).
    """
    torch = _torch()
    try:
        return _entrenar_en(muestras, cfg, inicial, log, dispositivo(), validacion,
                            historial if historial is not None else [], al_validar, terminos)
    finally:
        torch.cuda.empty_cache()     # cada miembro devuelve la memoria de la GPU


def _item(m: Muestra, disp, cfg: Entrenamiento) -> tuple:
    """``(física, x, aristas, rasgos de rama, objetivo, máscara)`` de una muestra, lo que ``_entrenar_en`` ajusta y
    ``juntar_lote`` une. En ``csg3f`` el objetivo y la máscara son de cada fase (082:RF-71)."""
    if cfg.arquitectura == ARQUITECTURA_FASES:
        from . import pinn_fases
        return pinn_fases.item(m, disp, cfg)
    torch = _torch()
    return (_fisica(m, disp, cfg.exponente_carga), *_tensores_de(m, disp, cfg),
            torch.tensor(m.v, dtype=torch.float32, device=disp), torch.tensor(m.mascara, device=disp))


def _entrenar_en(muestras: Sequence[Muestra], cfg: Entrenamiento, inicial: dict | None,
                 log: Callable[[str], None], disp, validacion: Sequence[Muestra] = (),
                 historial: list | None = None, al_validar: Callable[[int, float], None] | None = None,
                 terminos: list | None = None):
    torch = _torch()
    # 027:RF-9: mismo manifiesto, misma GPU, mismo modelo. ``index_add_`` en CUDA no tiene
    # versión determinista: se avisa en vez de fallar y la prueba mide la diferencia.
    torch.use_deterministic_algorithms(True, warn_only=True)
    torch.backends.cudnn.benchmark = False
    torch.manual_seed(cfg.semilla)
    random.seed(cfg.semilla)
    red = _red(cfg.ocultas, cfg.pasos, cfg.arquitectura).to(disp)
    if inicial:
        red.load_state_dict(inicial)
    opt = torch.optim.Adam(red.parameters(), lr=cfg.lr)
    plan = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=max(cfg.epocas, 1), eta_min=cfg.lr_min)
    datos = [_item(m, disp, cfg) for m in muestras]
    val = [(*it[1:], it[0]) for it in (_item(m, disp, cfg) for m in validacion)]
    historial = historial if historial is not None else []

    def medir_validacion() -> tuple[float, float]:
        """Error medio de tensión y el peor residuo físico medio de las redes de validación."""
        red.eval()
        with torch.no_grad():
            errores, residuos = [], []
            for x, ar, e, v, mask, f in val:
                vp, th = red(x, ar, e)
                errores.append(float((vp - v)[mask].abs().mean()))
                residuos.append(_residuo_medio_torch(f, vp, th))
        red.train()
        return float(np.mean(errores)), float(max(residuos))

    mejor, mejor_estado, mejor_epoca, tope = math.inf, None, -1, cfg.residuo_tope
    respaldo: tuple[float, dict] | None = None     # la de menor error, por si ninguna cabe en el tope
    nula = _estado_sin_correccion(red) if val else None
    if nula is not None:
        # 045:RF-15: la física (corrección nula) es la época de partida que hay que mejorar en validación. En la
        # ablación del 2026-11-21 la mejor época de un miembro fue la 0 (2,79·10⁻³ p.u.): ninguna mejoraba, y aun así
        # el miembro se quedaba con pesos que en la prueba empeoraban la física. Si nadie la mejora, queda la física.
        propio = {k: w.detach().clone() for k, w in red.state_dict().items()}
        red.load_state_dict(nula)
        mejor, residuo_fisica = medir_validacion()
        red.load_state_dict(propio)
        mejor_estado = nula
        historial.append((-1, mejor))
        # Una física que no converge ya pasa del tope: la corrección no puede empeorarla, pero tampoco se le exige más.
        tope = max(tope, residuo_fisica)
    # 082:RF-33, RF-34, RF-36: con ``lote`` > 1 cada paso es la unión de sus grafos; el término de datos va escalado
    # por 1/σ² con el objetivo normalizado, y el peso de la física se recalcula cada ``cada_peso`` pasos. Con lo de
    # antes (lote 1, sin normalizar, peso fijo) el bucle es el mismo, paso a paso (RF-37).
    lote = max(int(cfg.lote or 1), 1)
    escala = escala_de_datos(cfg)
    peso, pasos_dados = cfg.peso_fisico, 0
    for epoca in range(cfg.epocas):
        random.shuffle(datos)
        total = 0.0
        suma = {'datos': 0.0, 'fisica': 0.0, 'fronteras': 0.0}
        grupos = [datos[i:i + lote] for i in range(0, len(datos), lote)]
        for grupo in grupos:
            if lote == 1:
                f, x, ar, e, v, mask = grupo[0]
                vp, th = red(x, ar, e)
                t = _terminos_torch(f, vp, th, v, mask)
            else:
                f, x, ar, e, v, mask = juntar_lote(grupo)
                vp, th = red(x, ar, e)
                t = terminos_del_lote(f, vp, th, v, mask)
            if cfg.peso_adaptativo and pasos_dados % max(int(cfg.cada_peso), 1) == 0:
                peso = peso_adaptativo(red, escala * t['datos'], t['fisica'], peso, cfg.alfa_peso)
            pasos_dados += 1
            perdida = escala * t['datos'] + peso * t['fisica'] + cfg.peso_fronteras * t['fronteras']
            for clave in suma:
                suma[clave] += float(t[clave].detach())
            opt.zero_grad()
            perdida.backward()
            torch.nn.utils.clip_grad_norm_(red.parameters(), cfg.recorte)
            opt.step()
            total += float(perdida.detach())
        plan.step()
        if terminos is not None:
            fila = {'epoca': epoca, **{k: w / max(len(grupos), 1) for k, w in suma.items()}}
            if cfg.peso_adaptativo:
                fila['peso_fisico'] = peso          # 082:RF-36: el peso con que acabó la época
            terminos.append(fila)
        if epoca % 100 == 0:
            log(f'  época {epoca}: pérdida {total / max(len(grupos), 1):.3e}')
        if val and (epoca % cfg.cada == 0 or epoca == cfg.epocas - 1):
            err, residuo_val = medir_validacion()
            historial.append((epoca, err))
            if al_validar is not None:
                al_validar(epoca, err)
            if nula is None and (respaldo is None or err < respaldo[0] - 1e-9):
                respaldo = (err, {k: v.detach().clone() for k, v in red.state_dict().items()})
            if mejora_admisible(err, residuo_val, mejor, tope):
                mejor, mejor_epoca = err, epoca
                mejor_estado = {k: v.detach().clone() for k, v in red.state_dict().items()}
            elif epoca - mejor_epoca >= cfg.paciencia:
                log(f'  parada temprana en la época {epoca}: la mejor fue la {mejor_epoca} ({mejor:.3e} p.u.)')
                break
    if nula is not None and mejor_epoca < 0:
        log(f'  ninguna época mejoró a la física en validación ({mejor:.3e} p.u.): el miembro queda en la física')
    if mejor_estado is None and respaldo is not None:
        # Sin la física como partida (otra arquitectura) y sin época en el tope: la de menor error, y la guarda de la
        # predicción (RF-16) acota su residuo. PowerFlowNet devolvía la última («la mejor fue la −1 (inf p.u.)», T6).
        log(f'  ninguna época cabe en el tope de residuo: queda la de menor error ({respaldo[0]:.3e} p.u.)')
        mejor_estado = elegir_respaldo(None, None, respaldo)[1]
    final = mejor_estado if mejor_estado is not None else red.state_dict()
    return {k: v.detach().cpu() for k, v in final.items()}


def mejora_admisible(error: float, residuo_val: float, mejor: float, tope: float) -> bool:
    """Si una época sustituye a la elegida (045:RF-15): menor error de tensión en validación sin que su residuo
    físico pase del tope de las puertas de 044. Elegir solo por el error dejaba pasar épocas con residuo 0,073 p.u.
    en la prueba (tope 0,05), en cuatro de las cinco familias de la ablación del 2026-11-21."""
    return error < mejor - 1e-9 and residuo_val <= tope


def elegir_respaldo(admisible: tuple[float, Any] | None, nula: tuple[float, Any] | None,
                    menor_error: tuple[float, Any] | None) -> tuple[float, Any] | None:
    """El estado con que se queda un miembro (045:RF-15): la época admisible; si no, la física (corrección nula); si
    tampoco la hay, la de menor error de validación. Nunca la última época por ser la última."""
    return admisible or nula or menor_error


def _estado_sin_correccion(red) -> dict | None:
    """Los pesos de ``red`` con la última capa a cero: el híbrido que da exactamente la física (045:RF-15).

    Solo en la arquitectura propia, que corrige con ``salida``; de otra no se sabe qué capa anula la corrección.
    """
    salida = getattr(red, 'salida', None)
    if salida is None:
        return None
    torch = _torch()
    ultima = {id(p) for p in salida[-1].parameters()}
    estado = {k: w.detach().clone() for k, w in red.state_dict().items()}
    for nombre, parametro in red.named_parameters():
        if id(parametro) in ultima:
            estado[nombre] = torch.zeros_like(parametro.detach())
    return estado



def motivos_de_dominio(m: Muestra, dominio: Mapping[str, Any]) -> list[str]:
    """Por qué esta red está fuera de lo que un modelo aprendió (RF-19, 045:RF-4, RF-9)."""
    motivos = list(m.bloqueos)
    # 045:RF-2: los pesos aprendieron con la física de su grafo; un modelo anterior no dice cuál fue.
    if not version_compatible(dominio.get('version_grafo'), m.version, m.volt_var):      # 082:RF-86
        motivos.append(f"modelo entrenado con el grafo versión {dominio.get('version_grafo')}, esta red es "
                       f'versión {m.version}')
    fuera = _nodos_fuera_de_rango(m, dominio)
    if fuera.any():
        motivos.append(f'{_cuenta(int(fuera.sum()), "nodo", "nodos")} con datos fuera de lo aprendido')
    n_min, n_max = dominio['nodos']
    if not 0.5 * n_min <= len(m.ids) <= 2 * n_max:
        motivos.append(f'{len(m.ids)} nodos frente a {n_min}–{n_max} aprendidos')
    # 071:RF-2: rangos y tamaño no dicen de qué red se trata: un modelo con 0,0024 p.u. en su red
    # dio 0,308 p.u. en otra (2026-10-28). Sin redes declaradas, tampoco se sabe: decide la física.
    redes = dominio.get('redes')
    if not redes:
        motivos.append('el modelo no declara en qué redes se probó')
    elif red_de(m) not in redes:
        motivos.append('red distinta de aquellas en las que se probó el modelo')
    return motivos


@dataclass
class OraculoPINN:
    """Conjunto de GNN con su dominio (RF-15, RF-19)."""

    estados: list[dict]
    cfg: Entrenamiento
    dominio: dict[str, Any]
    nombre: str = 'pinn_gnn'
    version: str = ''
    cuantil: float | None = None
    """Cuantil conforme de |error| / (dispersión + ε) en calibración (027:RF-12, 044:RF-4)."""
    cobertura_justificada: bool = False
    """Si hay familias de calibración para afirmar la cobertura pedida (044:RF-8)."""
    cuantil_familia: float | None = None
    """Cuantil conforme de la puntuación por familia, el que sostiene la cobertura publicada (082:RF-52, RF-54)."""

    def _redes(self):
        disp = dispositivo()
        out = []
        for s in self.estados:
            red = _red(self.cfg.ocultas, self.cfg.pasos, self.cfg.arquitectura).to(disp)
            red.load_state_dict(s)
            red.eval()
            out.append(red)
        return out, disp

    def fuera_de_dominio(self, m: Muestra) -> list[str]:
        """Motivos por los que esta red está fuera de lo aprendido (RF-19)."""
        return motivos_de_dominio(m, self.dominio)

    def predecir(self, grafo: Mapping[str, Any], respaldo_fisico: bool = True) -> dict[str, Any]:
        """Tensión, ángulo, incertidumbre y residuo de la red. Fuera de su dominio devuelve la física (045:RF-9,
        RF-16) y lo marca; ``respaldo_fisico=False`` da la predicción cruda, para medir lo que la red habría dicho.

        082:RF-61: un modelo entrenado por alimentador predice cada alimentador en su subred (``_predecir_por_alimentador``).
        """
        if self.cfg.arquitectura == ARQUITECTURA_FASES:
            from . import pinn_fases
            return pinn_fases.predecir(self, grafo, respaldo_fisico)       # 082:RF-72: la fase mínima
        m = muestra(grafo)
        if self.cfg.muestra == 'alimentador':
            return self._predecir_por_alimentador(grafo, m, respaldo_fisico)
        return self._predecir_muestra(m, respaldo_fisico)

    def _predecir_por_alimentador(self, grafo: Mapping[str, Any], m: Muestra, respaldo_fisico: bool) -> dict[str, Any]:
        """082:RF-61: la red entera, alimentador por alimentador.

        El modelo aprendió subredes con la tensión de DIgSILENT en su SET; al predecir no hay DIgSILENT, y la fuente
        equivalente lleva la tensión de la física en esa barra, la misma con que la física sola daría ese alimentador
        (082:RF-64). Las barras que no son de ningún alimentador (la SET, la transmisión) se quedan con la física: el
        modelo no las vio nunca. Con la red entera como una muestra, un sistema de 4 583 barras quedaba fuera del dominio
        de nodos de un modelo que aprendió alimentadores de 2 a 836.
        """
        cortes_ = cortes(grafo)
        if not cortes_:
            return self._predecir_muestra(m, respaldo_fisico)
        _con_base(m, self.cfg.exponente_carga, self.cfg.fisica)
        v, th = imponer_fronteras(m, m.base[:, 0].copy(), m.base[:, 1].copy())
        pos = {n: i for i, n in enumerate(m.ids)}
        sigma = np.zeros(len(m.ids))
        motivos: list[str] = []
        fuera = respaldo = False
        escala, fuera_nodos = 1.0, 0.0
        for c in cortes_:
            b = pos.get(c.barra)
            if b is None:
                continue
            ms = muestra(subred(grafo, c, float(v[b])))
            ms.red = red_de(m)
            p = self._predecir_muestra(ms, respaldo_fisico)
            for j, n in enumerate(p['ids']):
                i = pos.get(n)
                if i is None or n == c.barra:
                    continue
                v[i], th[i], sigma[i] = p['v'][j], p['theta'][j] + th[b], p['incertidumbre'][j]
            fuera, respaldo = fuera or p['fuera_de_dominio'], respaldo or p['respaldo_fisico']
            escala = min(escala, p['escala_correccion'])
            fuera_nodos += p['fraccion_fuera_de_dominio'] * len(ms.ids)
            motivos += [x for x in p['motivos'] if x not in motivos]
        semiancho = None if self.cuantil is None else self.cuantil * (sigma + EPS_CONFORME)
        return {'ids': m.ids, 'v': v, 'theta': th, 'incertidumbre': sigma, 'intervalo_pu': semiancho,
                'cobertura': self.cfg.cobertura if semiancho is not None and self.cobertura_justificada else None,
                'residuo': residuo(m, v, th, self.cfg.exponente_carga), 'fuera_de_dominio': fuera,
                'escala_correccion': escala, 'respaldo_fisico': respaldo,
                'fraccion_fuera_de_dominio': fuera_nodos / max(sum(len(c.nodos) + 1 for c in cortes_), 1),
                'motivos': motivos, 'modelo': self.nombre, 'version': self.version}

    def _predecir_muestra(self, m: Muestra, respaldo_fisico: bool = True) -> dict[str, Any]:
        """Lo de :meth:`predecir` para una muestra: la red entera de un modelo por sistema o una subred (082:RF-61)."""
        torch = _torch()
        redes, disp = self._redes()
        x, ar, e = _tensores_de(m, disp, self.cfg)
        with torch.no_grad():
            salidas = [red(x, ar, e) for red in redes]
        vs = np.stack([s[0].cpu().numpy() for s in salidas])
        ths = np.stack([s[1].cpu().numpy() for s in salidas])
        v, th = imponer_fronteras(m, vs.mean(axis=0), ths.mean(axis=0))     # 045:RF-5
        # 045:RF-16: la corrección nunca deja el residuo físico sobre el tope; ``_tensores`` ya calculó la base.
        v, th, escala, r = acotar_correccion(m, v, th, m.base, self.cfg.residuo_tope, self.cfg.exponente_carga)
        motivos = self.fuera_de_dominio(m)
        respaldo = bool(motivos) and respaldo_fisico and m.base is not None
        if respaldo:
            # Lo mismo que hacen los consumidores con la marca: en la T6 (2026-11-21) la red de prueba, de 30 nodos, estaba
            # fuera del dominio de los cinco candidatos (169–5 147 aprendidos) y se medía una corrección que nadie usaría.
            v, th = imponer_fronteras(m, m.base[:, 0], m.base[:, 1])
            r, escala = residuo(m, v, th, self.cfg.exponente_carga), 0.0
        # La dispersión es la de los miembros antes de la guarda: recortar la corrección no quita el desacuerdo. Al
        # multiplicarla por la fracción usada, el aprendizaje activo de la T6 (2026-11-21) daba f(30) = 1,0 < f(1).
        sigma = vs.std(axis=0)
        # 027:RF-12, 082:RF-54: semiancho del intervalo con la cobertura pedida.
        semiancho, cobertura = semiancho_conforme(self, sigma)
        return {'ids': m.ids, 'v': v, 'theta': th, 'incertidumbre': sigma,
                'intervalo_pu': semiancho, 'cobertura': cobertura,
                'residuo': r, 'fuera_de_dominio': bool(motivos), 'escala_correccion': escala,
                'respaldo_fisico': respaldo, 'fraccion_fuera_de_dominio': fraccion_fuera_de_rango(m, self.dominio),
                'motivos': motivos,
                'modelo': self.nombre, 'version': self.version}




def acotar_correccion(m: Muestra, v: np.ndarray, theta: np.ndarray, base: np.ndarray | None, tope: float,
                      exponente: float = 0.0) -> tuple[np.ndarray, np.ndarray, float, np.ndarray]:
    """La predicción con la mayor fracción de la corrección cuyo residuo físico medio no pasa del tope (045:RF-16).

    Es una búsqueda lineal hacia atrás sobre el desbalance de potencia, la que usa PIGNN-Attn-LS (Kim et al., 2025,
    arXiv:2509.22458) para que la física siga mandando al inferir: el término físico de la pérdida no obliga nada en la
    predicción. Si la física ya pasa del tope (no converge), el listón es el suyo: la corrección nunca la empeora.
    Devuelve tensión, ángulo, la fracción usada y el residuo por nodo.
    """
    r = residuo(m, v, theta, exponente)
    if base is None or float(np.mean(r)) <= tope:
        return v, theta, 1.0, r
    v_base, th_base = imponer_fronteras(m, base[:, 0], base[:, 1])
    r_base = residuo(m, v_base, th_base, exponente)
    limite = max(tope, float(np.mean(r_base)))
    for escala in ESCALAS_DE_CORRECCION[1:-1]:
        va, tha = imponer_fronteras(m, v_base + escala * (v - v_base), th_base + escala * (theta - th_base))
        ra = residuo(m, va, tha, exponente)
        if float(np.mean(ra)) <= limite:
            return va, tha, escala, ra
    return v_base, th_base, 0.0, r_base


#: 082:RF-55: versión del informe conforme. La 2 añade la puntuación por familia (RF-52) y publica con ella (RF-53).
ESQUEMA_CONFORME = 2


def cuantil_conforme(puntuaciones: Sequence[float], cobertura: float) -> float:
    """El cuantil de predicción conforme partida (Lei et al., 2018; Angelopoulos y Bates, 2023):
    el ⌈(n+1)·cobertura⌉-ésimo de las puntuaciones de calibración, que da cobertura ≥ la pedida
    con datos intercambiables (027:RF-12)."""
    s = np.sort(np.asarray(puntuaciones, dtype=float))
    if not len(s):
        raise ValueError('sin puntuaciones de calibración')
    k = int(np.ceil((len(s) + 1) * cobertura)) - 1
    return float(s[min(max(k, 0), len(s) - 1)])


def calibrar_conforme(oraculo: OraculoPINN, calibracion: Sequence[Muestra]) -> float | None:
    """Puntuaciones |v − v_DIgSILENT| / (σ + ε) por barra en ``calibracion`` y su cuantil."""
    puntuaciones = []
    for m in calibracion:
        p = oraculo.predecir(_grafo_de_muestra(m))
        err = np.abs(np.asarray(p['v']) - m.v)[m.mascara]
        puntuaciones.extend((err / (np.asarray(p['incertidumbre'])[m.mascara] + EPS_CONFORME)).tolist())
    return cuantil_conforme(puntuaciones, oraculo.cfg.cobertura) if puntuaciones else None


def puntuaciones_por_familia(oraculo, calibracion: Sequence[Muestra]) -> dict[tuple[str, str], float]:
    """082:RF-52: la puntuación de cada familia de calibración, el máximo de |v − v_DIgSILENT| / (σ + ε) de sus barras.

    Las barras de un episodio y los episodios de una familia están correlacionados; la unidad intercambiable es la
    familia (red y topología, ``escenarios.familia``). Con su peor barra como puntuación, el cuantil de las g familias
    cubre a la vez todas las barras de una familia nueva con la probabilidad pedida (Dunn, Wasserman y Ramdas,
    «Distribution-free prediction sets for two-layer hierarchical models», JASA, 2023, el caso de grupos con su máximo).
    """
    salida: dict[tuple[str, str], float] = {}
    for m in calibracion:
        p = oraculo.predecir(_grafo_de_muestra(m))
        err = np.abs(np.asarray(p['v']) - m.v)[m.mascara]
        if not err.size:
            continue
        s = float(np.max(err / (np.asarray(p['incertidumbre'])[m.mascara] + EPS_CONFORME)))
        clave = (red_de(m), m.familia or '')
        salida[clave] = max(salida.get(clave, s), s)
    return salida


def semiancho_conforme(oraculo, sigma: np.ndarray) -> tuple[np.ndarray | None, float | None]:
    """El semiancho del intervalo y la cobertura que se puede afirmar con él (027:RF-12, 044:RF-8, 082:RF-54).

    Con la cobertura sostenida por familias, el intervalo es el de su cuantil: el de las barras no tiene garantía, y
    afirmar un 90 % con él era afirmar lo que nadie demostró. Sin ella, el de las barras sigue sirviendo para negar una
    predicción demasiado ancha (027:RF-13), sin cobertura. Un modelo de antes (esquema 1, sin ``cuantil_familia``)
    sigue como estaba: su cuantil de barras y la cobertura que se le reconoció (082:RF-55).
    """
    por_familia = getattr(oraculo, 'cuantil_familia', None)
    justificada = bool(getattr(oraculo, 'cobertura_justificada', False))
    cuantil = por_familia if justificada and por_familia is not None else oraculo.cuantil
    if cuantil is None:
        return None, None
    return cuantil * (np.asarray(sigma, dtype=float) + EPS_CONFORME), oraculo.cfg.cobertura if justificada else None


def leer_conforme(meta: Mapping[str, Any]) -> dict[str, Any]:
    """082:RF-55: el informe conforme guardado con un modelo, de la versión 1 o de la 2.

    El de la versión 1 (antes del 2026-12-06) no tenía versión ni cuantil por familia: se lee con su cuantil de barras y
    la publicabilidad que se le reconoció, para que el modelo en uso prediga igual que antes.
    """
    conforme = dict(meta.get('conforme') or {})
    version = conforme.get('schema_version', 1)
    if version not in (1, ESQUEMA_CONFORME):
        raise ValueError(f'informe conforme de la versión {version}: este conversor lee la 1 y la {ESQUEMA_CONFORME}')
    return {**conforme, 'schema_version': version, 'cuantil': conforme.get('cuantil'),
            'cuantil_familia': conforme.get('cuantil_familia') if version >= 2 else None,
            'publicable': conforme.get('publicable') is True}


def confiable(prediccion: Mapping[str, Any], limites=None) -> tuple[bool, str | None]:
    """SI el intervalo de una barra es más ancho que la banda de la norma, no se usa para
    decidir (027:RF-13). Sin intervalo o sin límites, no se puede negar."""
    semi = prediccion.get('intervalo_pu')
    if semi is None or limites is None:
        return True, None
    banda = float(limites.tension_max_pu) - float(limites.tension_min_pu)
    ancho = 2 * np.asarray(semi, dtype=float)
    if len(ancho) and float(ancho.max()) > banda:
        k = int(np.argmax(ancho))
        return False, (f'intervalo de {ancho[k]:.3f} p.u. en {prediccion["ids"][k]}, más ancho que la banda '
                       f'{banda:.3f} p.u. de {limites.norma}')
    return True, None


def estado_electrico(prediccion: Mapping[str, Any], grafo: Mapping[str, Any], limites=None) -> dict[str, Any]:
    """Tensiones, flujos, pérdidas y cargabilidad de una predicción (RF-18).

    Fuera de dominio no se da como verdad: se pide el cálculo a DIgSILENT (RF-19); tampoco con
    un intervalo más ancho que la banda de la norma (027:RF-13).
    """
    if prediccion.get('fuera_de_dominio'):
        return {'requiere_pf': True, 'motivos': prediccion.get('motivos') or []}
    ok, motivo = confiable(prediccion, limites)
    if not ok:
        return {'requiere_pf': True, 'no_confiable': True, 'motivos': [motivo]}
    m = muestra(grafo)
    vc = np.asarray(prediccion['v']) * np.exp(1j * np.asarray(prediccion['theta']))
    a, b = m.aristas
    i = (vc[a] / m.ru - vc[b] / m.rw) / m.z
    perdidas = float(np.sum(np.abs(i) ** 2 * m.z.real) / 2 * S_BASE)
    carga = {}
    for k, rama in enumerate(m.ramas):
        if m.inom[k] > 0:
            carga[rama] = max(carga.get(rama, 0.0), 100 * abs(i[k]) / m.ru[k] / m.inom[k])
    return {'requiere_pf': False, 'tensiones': dict(zip(m.ids, map(float, prediccion['v']), strict=True)),
            'incertidumbre': dict(zip(m.ids, map(float, prediccion['incertidumbre']), strict=True)),
            'perdidas_mw': perdidas, 'cargabilidad_pct': carga,
            'residuo_max_pu': float(np.max(prediccion['residuo'])) if len(m.ids) else 0.0}


# ------------------------------------------------------------------ registro y puertas
def _raiz_modelos(bufer: BuferEpisodios) -> Path:
    """065:RF-29: ``modelos/gemelo`` con el búfer de la web; dentro del búfer si es otro (una prueba, ``--raiz``)."""
    from ...dominio.runtime_paths import ruta_vecina

    return ruta_vecina(bufer.raiz, ('_digital_twin',), ('_digital_twin', 'modelos'))


# ------------------------------------------------------------------ ranuras del modelo en uso (082:RF-106 a RF-109)
#: 082:RF-106: cada familia de la PINN tiene su ranura: su nombre en el registro común, su puntero y su historial. Hasta el
#: 09-12 la equilibrada (``csg``, ``csg2``, ``powerflownet``) y la por fases (``csg3f``) se anotaban las dos como «pinn» y
#: compartían ``promovido.json``: la última que se promovía sustituía a la otra, y la web buscaba un registro
#: «pinn_fases» que nadie escribía.
RANURA_EQUILIBRADA = 'pinn'
RANURA_FASES = 'pinn_fases'
RANURAS = (RANURA_EQUILIBRADA, RANURA_FASES)
_PUNTERO_DE_RANURA = {RANURA_EQUILIBRADA: 'promovido.json', RANURA_FASES: 'promovido_fases.json'}
_HISTORIAL_DE_RANURA = {RANURA_EQUILIBRADA: 'historial.jsonl', RANURA_FASES: 'historial_fases.jsonl'}


def puntero_de_ranura(ranura: str) -> str:
    """082:RF-109: el fichero del puntero de la ``ranura``. La web fecha con él la PINN en uso; antes leía el diccionario
    privado del oráculo y la guarda de capas (002:RF-5) lo marcaba como acceso privado entre módulos."""
    return _PUNTERO_DE_RANURA[ranura]


def ranura_de(arquitectura: str | None) -> str:
    """082:RF-106: la ranura de una arquitectura: ``csg3f`` la suya; las demás (y la de antes, sin dato), la equilibrada."""
    return RANURA_FASES if arquitectura == ARQUITECTURA_FASES else RANURA_EQUILIBRADA


def _exigir_ranura(ranura: str) -> None:
    if ranura not in RANURAS:
        raise ValueError(f'ranura de la PINN desconocida: {ranura} (se admiten {", ".join(RANURAS)})')


def _leer_fila(ruta: Path) -> dict | None:
    if not ruta.is_file():
        return None
    fila = json.loads(ruta.read_text(encoding='utf-8'))
    return fila if isinstance(fila, dict) and fila.get('version') else None


def _arquitectura_de_version(raiz: Path, version: str) -> str | None:
    """La arquitectura con que se guardó una versión; ``None`` si su carpeta no está (se toma por equilibrada)."""
    try:
        meta = json.loads((raiz / version / 'modelo.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    return (meta.get('cfg') or {}).get('arquitectura')


def _filas_en_uso(raiz: Path) -> dict[str, dict | None]:
    """082:RF-107: el puntero en uso de cada ranura, sin escribir nada.

    Lo promovido antes del 09-12 está en ``promovido.json`` sea cual sea su arquitectura. Si ahí hay una PINN por fases,
    es la de la ranura por fases mientras esta no tenga puntero propio, y la equilibrada es la última equilibrada de la
    cadena de anteriores del historial (la que la por fases había pisado); sin ninguna, la equilibrada no tiene modelo.
    """
    filas = {r: _leer_fila(raiz / _PUNTERO_DE_RANURA[r]) for r in RANURAS}
    comun = filas[RANURA_EQUILIBRADA]
    if comun is None or ranura_de(_arquitectura_de_version(raiz, comun['version'])) == RANURA_EQUILIBRADA:
        return filas
    if filas[RANURA_FASES] is None:
        filas[RANURA_FASES] = comun
    previas: dict[str, dict] = {}
    historial = raiz / _HISTORIAL_DE_RANURA[RANURA_EQUILIBRADA]
    if historial.is_file():
        for linea in historial.read_text(encoding='utf-8').splitlines():
            try:
                f = json.loads(linea)
            except ValueError:
                continue
            if isinstance(f, dict) and f.get('version'):
                previas[f['version']] = f
    filas[RANURA_EQUILIBRADA] = None
    vistas, fila = {comun['version']}, comun
    while fila.get('anterior') and fila['anterior'] not in vistas:
        version = fila['anterior']
        vistas.add(version)
        fila = previas.get(version) or {'version': version, 'motivo': 'anterior en el historial'}
        if ranura_de(_arquitectura_de_version(raiz, version)) == RANURA_EQUILIBRADA:
            filas[RANURA_EQUILIBRADA] = fila
            break
    return filas


def fila_en_uso(raiz: Path | str, ranura: str = RANURA_EQUILIBRADA) -> dict | None:
    """082:RF-107: la fila del puntero de la ranura (versión, motivo, fecha), o ``None``; para la web, que solo lee."""
    _exigir_ranura(ranura)
    return _filas_en_uso(Path(raiz))[ranura]


def _anotar_historial(raiz: Path, ranura: str, fila: Mapping[str, Any]) -> None:
    with open(raiz / _HISTORIAL_DE_RANURA[ranura], 'a', encoding='utf-8') as f:
        f.write(json.dumps(dict(fila), ensure_ascii=False) + '\n')


def _materializar_ranuras(raiz: Path) -> None:
    """082:RF-107: antes de escribir un puntero, lo deducido por ``_filas_en_uso`` queda escrito en cada ranura.

    Así una promoción o una retirada de una ranura no arrastra el modelo de la otra que seguía en el puntero común."""
    comun = _leer_fila(raiz / _PUNTERO_DE_RANURA[RANURA_EQUILIBRADA])
    if comun is None or ranura_de(_arquitectura_de_version(raiz, comun['version'])) == RANURA_EQUILIBRADA:
        return
    filas = _filas_en_uso(raiz)
    fecha = time.strftime('%Y-%m-%dT%H:%M:%S')
    if _leer_fila(raiz / _PUNTERO_DE_RANURA[RANURA_FASES]) is None:
        fases = {**comun, 'motivo': f"{comun.get('motivo') or ''}; separada del puntero común".lstrip('; ')}
        publicar_duradero(raiz / _PUNTERO_DE_RANURA[RANURA_FASES], json.dumps(fases, ensure_ascii=False))
        _anotar_historial(raiz, RANURA_FASES, fases)
    equilibrada = filas[RANURA_EQUILIBRADA]
    if equilibrada is None:
        (raiz / _PUNTERO_DE_RANURA[RANURA_EQUILIBRADA]).unlink()
        _anotar_historial(raiz, RANURA_EQUILIBRADA, {'version': None, 'anterior': comun['version'], 'fecha': fecha,
                                                     'motivo': 'la PINN por fases pasa a su propio puntero'})
        return
    publicar_duradero(raiz / _PUNTERO_DE_RANURA[RANURA_EQUILIBRADA], json.dumps(equilibrada, ensure_ascii=False))
    _anotar_historial(raiz, RANURA_EQUILIBRADA, {**equilibrada, 'fecha': fecha,
                                                 'motivo': 'vuelve la equilibrada: la PINN por fases pasa a su puntero'})


def _arquitectura_de_miembro(miembro: Mapping[str, Any]) -> str | None:
    return ((((miembro.get('detalle') or {}).get('model_manifest') or {}).get('cfg')) or {}).get('arquitectura')


def mae(modelo: Modelo, muestras: Iterable[Muestra]) -> float | None:
    """Error medio absoluto de tensión frente a DIgSILENT en las muestras."""
    errores = []
    for m in muestras:
        grafo = _grafo_de_muestra(m)
        p = modelo.predecir(grafo)
        errores.extend(np.abs(np.asarray(p['v'])[m.mascara] - m.v[m.mascara]).tolist())
    return float(np.mean(errores)) if errores else None


def _grafo_de_muestra(m: Muestra) -> dict:
    """Reconstruye el grafo de una muestra (para evaluar con el contrato ``predecir``), con sus fases."""
    grafo = grafo_de_muestra(m)
    if m.fases is not None:
        # 082:RF-79: las fases viajan con el grafo rehecho para que ``csg3f`` lo evalúe con la misma base; ``muestra``
        # no las lee, así que ``csg`` y ``csg2`` lo siguen calculando equilibrado, como antes.
        from . import pinn_fases
        grafo['fases_muestra'] = pinn_fases.fases_de_muestra(m)
    return grafo


def guardar(oraculo: OraculoPINN, bufer: BuferEpisodios, meta: dict) -> Path:
    """Registra un modelo con lo que lo hizo (RF-13): consulta, episodios, semilla, métricas."""
    torch = _torch()
    version = time.strftime('%Y%m%d-%H%M%S') + f'-{random.getrandbits(16):04x}'
    carpeta = _raiz_modelos(bufer) / version
    carpeta.mkdir(parents=True)
    for i, s in enumerate(oraculo.estados):
        torch.save(s, carpeta / f'miembro_{i}.pt')
    (carpeta / 'modelo.json').write_text(json.dumps({
        **meta, 'version': version, 'cfg': oraculo.cfg.__dict__, 'dominio': oraculo.dominio,
        'miembros': len(oraculo.estados), 'torch': torch.__version__}, indent=2, ensure_ascii=False),
        encoding='utf-8')
    oraculo.version = version
    return carpeta


def cargar(bufer: BuferEpisodios, version: str | None = None, *, ranura: str = RANURA_EQUILIBRADA) -> OraculoPINN | None:
    """El modelo promovido de la ``ranura`` (o la versión pedida), o ``None`` si no hay.

    082:RF-106: el conjunto de la 050 publica la familia «pinn»; su miembro solo vale en la ranura de su arquitectura.
    Con un conjunto activo, la ranura equilibrada es la suya (los punteros sueltos se ignoran, 050:RF-7); la por fases,
    que el conjunto no publica, sigue en su puntero salvo que el miembro del conjunto sea por fases.
    """
    raiz = _raiz_modelos(bufer)
    if version is None:
        _exigir_ranura(ranura)
        from ...aplicacion.conjuntos_aprendizaje import miembro_en_uso
        miembro = miembro_en_uso('pinn')
        if miembro is not None and ranura_de(_arquitectura_de_miembro(miembro)) != ranura:
            if ranura == RANURA_EQUILIBRADA:
                return None
            miembro = None
        if miembro is not None:
            from ...aplicacion.model_registry import materializar_artefactos
            carpeta = raiz / miembro['candidate_id']
            materializar_artefactos(miembro['detalle'], carpeta)
            modelo = _abrir_carpeta(carpeta)
            modelo.version = miembro['candidate_id']
            modelo.carpeta_modelo = carpeta
            modelo.candidate_id = miembro['candidate_id']
            modelo.conjunto_id = miembro['conjunto_id']
            return modelo
        fila = _filas_en_uso(raiz)[ranura]
        if fila is None:
            return None
        version = fila['version']
    return _abrir_carpeta(raiz / version)


def cargar_para(bufer: BuferEpisodios, grafo: Mapping[str, Any] | None) -> OraculoPINN | None:
    """082:RF-108: el modelo en uso que corresponde a la red: el por fases si es desequilibrada (barras o cargas de una
    o dos fases), el equilibrado si no; si la ranura que toca está vacía, la otra (la por fases aprende también los
    episodios equilibrados, 082:RF-73; la equilibrada era la única que había antes del 09-12)."""
    from .flujo_fases import tiene_letras

    desequilibrada = bool(grafo) and tiene_letras(grafo)
    orden = (RANURA_FASES, RANURA_EQUILIBRADA) if desequilibrada else (RANURA_EQUILIBRADA, RANURA_FASES)
    for ranura in orden:
        modelo = _cargar_ranura(bufer, ranura)
        if modelo is not None:
            return modelo
    return None


def _cargar_ranura(bufer: BuferEpisodios, ranura: str) -> OraculoPINN | None:
    """``cargar`` de la ranura; la equilibrada con la llamada de siempre, ``cargar(bufer)``, que es la que sustituyen los
    dobles de las pruebas y los consumidores de antes del 09-12."""
    return cargar(bufer) if ranura == RANURA_EQUILIBRADA else cargar(bufer, ranura=ranura)


def _metadatos_en_uso(bufer: BuferEpisodios, modelo: OraculoPINN) -> dict:
    carpeta = getattr(modelo, 'carpeta_modelo', _raiz_modelos(bufer) / modelo.version)
    return json.loads((carpeta / 'modelo.json').read_text(encoding='utf-8'))


def _abrir_carpeta(carpeta: Path) -> OraculoPINN:
    meta = json.loads((carpeta / 'modelo.json').read_text(encoding='utf-8'))
    torch = _torch()
    estados = [torch.load(carpeta / f'miembro_{i}.pt', weights_only=True) for i in range(meta['miembros'])]
    # Los modelos de antes del 2026-10-24 se entrenaron sobre el barrido radial.
    cfg = Entrenamiento(**{'fisica': 'radial', **meta['cfg']})
    conforme = leer_conforme(meta)                                       # 082:RF-55
    return OraculoPINN(estados, cfg, meta['dominio'], version=carpeta.name, cuantil=conforme['cuantil'],
                       cobertura_justificada=conforme['publicable'], cuantil_familia=conforme['cuantil_familia'])


def verificar_reapertura(carpeta: Path | str) -> dict[str, Any]:
    """043:RF-5: el candidato reabierto da lo mismo que al guardarlo; se llama en un proceso nuevo,
    porque en el que entrena los pesos siguen en memoria y un fichero roto no se notaría."""
    carpeta = Path(carpeta)
    prueba = json.loads((carpeta / 'readback.json').read_text(encoding='utf-8'))
    obtenido = np.asarray(_abrir_carpeta(carpeta).predecir(prueba['grafo'])['v'], dtype=float)
    esperado = np.asarray(prueba['v'], dtype=float)
    if obtenido.shape != esperado.shape or not obtenido.size:
        return {'ok': False, 'motivo': 'la predicción reabierta no tiene la forma de la guardada', 'proceso_nuevo': True}
    error = float(np.max(np.abs(obtenido - esperado)))
    return {'ok': error <= TOLERANCIA_REPRODUCCION, 'error_max_pu': error, 'nodos': int(obtenido.size),
            'proceso_nuevo': True}


def _reabrir_en_otro_proceso(carpeta: Path) -> dict[str, Any]:
    """043:RF-5: en un hijo, con el turno de GPU de quien entrena; sin el token la encontraría ocupada."""
    import sys

    from ...aplicacion.model_registry import reabrir_en_subproceso
    from ...aplicacion.trabajadores_ml import entorno_hijo_gpu

    herramienta = raiz_programa() / 'tools' / 'digital_twin_entrenar.py'
    return reabrir_en_subproceso([sys.executable, str(herramienta), '--reabrir-candidato', str(carpeta)],
                                 timeout_s=600.0, env=entorno_hijo_gpu())


def _decidir_promocion(bufer: BuferEpisodios, carpeta: Path, meta: Mapping[str, Any], fallos: list[str], motivo: str, *,
                       reabrir: Callable[[Path], dict[str, Any]] | None = None, registro=None,
                       publicar_individual: bool = True) -> dict[str, Any]:
    """043:RF-1, RF-5: reapertura en otro proceso, decisión en el registro común y, si se aprueba, puntero.

    La PINN se promovía con solo sus puertas: un fichero roto se habría puesto en uso y su decisión no
    constaba en el registro de las demás familias. ``promovido.json`` sigue siendo lo único que la pone en
    uso (071:RF-5), de modo que no hay un segundo puntero que se quede atrás al volver al anterior.
    """
    from ...aplicacion.model_registry import EstadoModelo

    if not publicar_individual and registro is None:
        raise ValueError('el ciclo conjunto requiere un registro de candidatos')
    smoke: dict[str, Any] = {'ok': False, 'motivo': 'no se reabre: no pasó sus puertas'}
    if not fallos:
        smoke = (reabrir or _reabrir_en_otro_proceso)(carpeta)
        if smoke.get('ok') is not True:
            # El hijo deja su motivo en la última línea (``payload``). Sin leerlo, con la GPU en manos de
            # otro proceso el operador veía «falló la reapertura en un proceso nuevo: 2» (2026-11-03).
            hijo = smoke.get('payload') if isinstance(smoke.get('payload'), Mapping) else {}
            fallos.append('falló la reapertura en un proceso nuevo: '
                          f"{smoke.get('error') or smoke.get('motivo') or hijo.get('error') or hijo.get('motivo') or smoke.get('stderr') or smoke.get('returncode')}")
    candidate_id = None
    ranura = ranura_de((meta.get('cfg') or {}).get('arquitectura'))      # 082:RF-106: el registro de su familia
    if registro is not None:
        estado = EstadoModelo.RECHAZADO if fallos else EstadoModelo.PROMOVIDO
        artefactos = sorted(p for p in carpeta.iterdir() if p.is_file())
        try:
            candidate_id = registro.registrar_candidato(
                ranura, model_manifest={'algorithm': 'pinn_gnn', 'version': carpeta.name, 'cfg': meta.get('cfg'),
                                        'manifiesto': meta.get('manifiesto')},
                dataset_manifest={'particiones': meta.get('particiones'), 'particiones_ids': meta.get('particiones_ids'),
                                  'politica_hash': (meta.get('evaluacion') or {}).get('politica_hash')},
                metrics={**{k: meta.get(k) for k in ('mae_v', 'residuo_medio', 'mae_dorados')},
                         'evaluacion': meta.get('evaluacion'), 'conforme': meta.get('conforme')},
                decision={'status': estado.value, 'gates': {'approved': not fallos}, 'fallos': list(fallos)},
                smoke_reload=smoke, artifacts=artefactos)['candidate_id']
        except (OSError, ValueError) as exc:
            # Sin decisión anotada no hay promoción: un valor no finito cae aquí, no en el puntero.
            fallos.append(f'no se pudo anotar en el registro de modelos: {exc}')
    if not fallos and publicar_individual:
        promover(bufer, carpeta.name, motivo)
    return {'promovido': not fallos and publicar_individual, 'candidato_aprobado': not fallos,
            'publicacion_pendiente': not fallos and not publicar_individual,
            'gates': {'approved': not fallos}, 'candidate_id': candidate_id, 'smoke_reload': smoke}


def guardar_y_reabrir(oraculo: OraculoPINN, bufer: BuferEpisodios, meta: dict, sonda: Muestra,
                      reabrir: Callable[[Path], dict[str, Any]] | None = None) -> dict[str, Any]:
    """Guarda un candidato sin promoverlo y lo reabre en otro proceso (045:RF-8, 043:RF-5).

    Una ablación se mide con lo que queda en disco: en memoria, un fichero roto no se notaría.
    """
    carpeta = guardar(oraculo, bufer, meta)
    grafo = _grafo_de_muestra(sonda)
    (carpeta / 'readback.json').write_text(json.dumps(
        {'grafo': grafo, 'v': oraculo.predecir(grafo)['v'].tolist()}, ensure_ascii=False, default=float), encoding='utf-8')
    return {**(reabrir or _reabrir_en_otro_proceso)(carpeta), 'version': carpeta.name}


def promover(bufer: BuferEpisodios, version: str, motivo: str, *, ranura: str | None = None) -> None:
    """Pasa a ser el modelo en uso de su ranura; el historial de la ranura guarda cada cambio (RF-42).

    082:RF-106: la ranura sale de la arquitectura de la versión: una PINN por fases ya no sustituye a la equilibrada.
    Solo la equilibrada la publica el conjunto de la 050; la por fases se promueve aunque haya uno activo.
    """
    raiz = _raiz_modelos(bufer)
    propia = ranura_de(_arquitectura_de_version(raiz, version))
    ranura = ranura or propia
    _exigir_ranura(ranura)
    if ranura != propia:
        raise ValueError(f'la versión {version} es de la ranura {propia}, no de {ranura}')
    if ranura == RANURA_EQUILIBRADA:
        from ...aplicacion.conjuntos_aprendizaje import exigir_sin_conjunto
        exigir_sin_conjunto()
    _materializar_ranuras(raiz)
    actual = _filas_en_uso(raiz)[ranura]
    fila = {'version': version, 'anterior': actual['version'] if actual else None, 'motivo': motivo,
            'fecha': time.strftime('%Y-%m-%dT%H:%M:%S')}
    publicar_duradero(raiz / _PUNTERO_DE_RANURA[ranura], json.dumps(fila, ensure_ascii=False))   # 001:RF-5
    _anotar_historial(raiz, ranura, fila)


def en_uso_peor_que_fisica(error_en_uso: float | None, error_fisica: float | None, residuo_en_uso: float | None,
                           puertas: Puertas) -> list[str]:
    """Por qué el modelo en uso ya no debe opinar frente al flujo físico (045:RF-17); vacío si sigue valiendo.

    Lo mismo que se exige para promover (071:RF-3 y la puerta de residuo): si el modelo en uso no mejora a la física
    en las redes de prueba de su dominio, o deja el residuo sobre el tope, decide la física.
    """
    motivos = []
    if error_en_uso is not None and error_fisica is not None and error_en_uso >= error_fisica:
        motivos.append(f'el modelo en uso no mejora al flujo físico: {error_en_uso:.4g} frente a {error_fisica:.4g} p.u.')
    if residuo_en_uso is not None and residuo_en_uso > puertas.residuo_max:
        motivos.append(f'el modelo en uso deja un residuo físico de {residuo_en_uso:.3g} sobre {puertas.residuo_max}')
    return motivos


def retirar_si_peor_que_fisica(bufer: BuferEpisodios, actual: OraculoPINN, prueba: Sequence[Muestra], fisica: Modelo,
                               puertas: Puertas, log: Callable[[str], None] = lambda _m: None) -> dict[str, Any] | None:
    """Tras un candidato no promovido, retira el modelo en uso si en la misma prueba es peor que la física (045:RF-17).

    Sin esto, un modelo promovido antes seguía decidiendo aunque la última medida lo dejara por debajo del flujo
    físico: la elección caía a la física solo cuando no había ninguno. Solo cuentan las redes de su dominio, las
    únicas en que opina (045:RF-9). Con un conjunto activo, la retirada se decide sobre el conjunto (050:RF-7).
    """
    dentro = [m for m in prueba if not actual.fuera_de_dominio(m)]
    if not dentro:
        return None
    residuo_en_uso = float(np.mean([float(np.mean(actual.predecir(_grafo_de_muestra(m))['residuo'])) for m in dentro]))
    motivos = en_uso_peor_que_fisica(mae(actual, dentro), mae(fisica, dentro), residuo_en_uso, puertas)
    if not motivos:
        return None
    motivo = '; '.join(motivos)
    try:
        # 082:RF-106: la ranura del modelo retirado; uno sin configuración (los de antes) es el equilibrado.
        retirar_a_fisica(bufer, motivo, ranura=ranura_de(getattr(getattr(actual, 'cfg', None), 'arquitectura', None)))
    except CicloBloqueado as exc:
        log(f'Gemelo: {motivo}; no se retira aquí: {exc}')
        return {'retirado': False, 'motivos': motivos, 'pendiente': str(exc)}
    log(f'Gemelo: {motivo}: se retira {actual.version} y decide el flujo físico')
    return {'retirado': True, 'version': actual.version, 'motivos': motivos}


def retirar_a_fisica(bufer: BuferEpisodios, motivo: str, *, ranura: str = RANURA_EQUILIBRADA) -> str | None:
    """Quita el puntero del modelo en uso de la ``ranura``: sin modelo, el oráculo es el flujo físico (045:RF-17, RF-42).

    El historial guarda la retirada con el anterior, para volver a él con ``promover`` si se quiere. 082:RF-106: la otra
    ranura sigue con su modelo.
    """
    _exigir_ranura(ranura)
    if ranura == RANURA_EQUILIBRADA:
        from ...aplicacion.conjuntos_aprendizaje import exigir_sin_conjunto
        exigir_sin_conjunto()
    raiz = _raiz_modelos(bufer)
    _materializar_ranuras(raiz)
    puntero = raiz / _PUNTERO_DE_RANURA[ranura]
    actual = _leer_fila(puntero)
    if actual is None:
        return None
    fila = {'version': None, 'anterior': actual['version'], 'motivo': f'retirado: {motivo}',
            'fecha': time.strftime('%Y-%m-%dT%H:%M:%S')}
    _anotar_historial(raiz, ranura, fila)
    puntero.unlink()
    return actual['version']


def volver_al_anterior(bufer: BuferEpisodios, *, ranura: str = RANURA_EQUILIBRADA) -> str | None:
    """Vuelve al modelo promovido antes del actual en la ``ranura`` (RF-42; 082:RF-106)."""
    _exigir_ranura(ranura)
    raiz = _raiz_modelos(bufer)
    actual = _filas_en_uso(raiz)[ranura]
    if actual is None:
        return None
    anterior = actual.get('anterior')
    # Lo separado del puntero común puede tener por anterior un modelo de la otra ranura: ese no vuelve aquí.
    if not anterior or ranura_de(_arquitectura_de_version(raiz, anterior)) != ranura:
        return None
    promover(bufer, anterior, 'vuelta al anterior', ranura=ranura)
    return anterior


@dataclass
class Puertas:
    """Umbrales de promoción (RF-16): el error de tensión, la décima parte de la banda."""

    mae_v_max: float = 0.005
    residuo_max: float = 0.05
    tolerancia_dorados: float = 1.05


def _muestras(bufer: BuferEpisodios, consulta: Consulta,
              excluidos: dict[str, int] | None = None, arquitectura: str = 'csg') -> tuple[list[Muestra], list[str]]:
    """Las muestras de la consulta; ``excluidos`` recibe, por motivo, los episodios que no enseñan.

    045:RF-2: sin ese recuento, un búfer entero de grafos anteriores parecía un búfer sin episodios.
    082:RF-73: con ``csg3f`` enseñan también los desequilibrados con sus fases; las demás arquitecturas, como antes.
    """
    motivo_de, muestra_de = por_que_no_ensena, muestra_de_episodio
    if arquitectura == ARQUITECTURA_FASES:
        from . import pinn_fases
        motivo_de, muestra_de = pinn_fases.por_que_no_ensena, pinn_fases.muestra_de_episodio
    muestras, ids = [], []
    # 082:RF-143: de uno en uno; la lista entera agotaba la memoria. Una lectura que no sabe iterar (la congelada del
    # productor, los dobles) da su lista.
    for e in (bufer.iterar if hasattr(bufer, 'iterar') else bufer.consultar)(consulta):
        if e.clase.value not in CLASES_OBJETIVO:
            continue
        motivo = motivo_de(e)
        if motivo is not None:
            if excluidos is not None:
                excluidos[motivo] = excluidos.get(motivo, 0) + 1
            continue
        muestras.append(muestra_de(e))
        ids.append(e.episode_id)
    return muestras, ids


#: Episodios de prueba de otra red sin los que no se promueve (027:RF-3; usuario, 2026-10-28).
MIN_EPISODIOS_PRUEBA = 10


def fallos_de_comparacion(error: float | None, error_fisica: float | None, error_actual: float | None,
                          puertas: Puertas) -> list[str]:
    """Lo que impide promover frente al flujo físico y al modelo en uso (071:RF-3, RF-4).

    Sin esta comparación, una PINN peor que el flujo que ya tiene el conversor pasaba solo por
    no superar 0,005 p.u. Sin una medida de la física no se puede demostrar que la mejore.
    """
    fallos = []
    if error is None or error_fisica is None:
        fallos.append('sin medida en la prueba para comparar con el flujo físico')
    elif error >= error_fisica:
        fallos.append(f'no mejora al flujo físico: {error:.4g} frente a {error_fisica:.4g} p.u.')
    if error is not None and error_actual is not None and error > puertas.tolerancia_dorados * error_actual + 1e-6:
        fallos.append(f'empeora al modelo en uso: {error:.4g} frente a {error_actual:.4g} p.u.')
    return fallos


#: 081:RF-96 (A10 del §10.7): veces sobre la corriente de la física (o sobre su nominal, si es mayor) desde las que la
#: corriente de una rama del candidato es imposible. Una sobrecarga real ya la da la física; el doble de ella no.
FACTOR_CORRIENTE_IMPOSIBLE = 2.0


def corrientes_de_aristas(m: Muestra, v: np.ndarray, theta: np.ndarray) -> np.ndarray:
    """081:RF-96: |I| (p.u.) de cada arista con las tensiones dadas, la misma rama que usa :func:`residuo`."""
    vc = np.asarray(v, dtype=float) * np.exp(1j * np.asarray(theta, dtype=float))
    a, b = m.aristas
    with np.errstate(divide='ignore', invalid='ignore'):
        return np.abs((vc[a] / m.ru - vc[b] / m.rw) / (m.z * m.ru))


def fallos_de_corriente(modelo: Modelo, muestras: Iterable[Muestra], fisica: Modelo) -> list[str]:
    """081:RF-96: el fallo de un candidato que da en alguna rama una corriente imposible, con la peor rama.

    Las puertas miden el error de tensión y el residuo medio. Un candidato que acierta |V| y yerra los ángulos tiene un
    error de tensión bajo y corrientes que la red no puede llevar; sus cargabilidades y pérdidas serían falsas.

    082:RF-31: un acoplador (|z| bajo ``Z_ACOPLADOR`` del flujo, el mismo umbral con que :func:`barras_electricas` une
    sus dos barras) no se juzga por su corriente: con z≈0 su corriente no sale de la diferencia de tensión, y el ruido de
    la física daba topes de 0,00018 p.u. Los tres candidatos de la PINN traídos de Colab el 06-12 quedaron rechazados por
    un ElmCoup «con 2,7 p.u.». Un error grande en sus barras sigue cayendo en las ramas que no son acopladores.
    """
    from .flujo import Z_ACOPLADOR

    malas, peor = 0, None
    for m in muestras:
        grafo = _grafo_de_muestra(m)
        rehecha = muestra(grafo)
        p, f = modelo.predecir(grafo), fisica.predecir(grafo)
        if 'corrientes_fase' in p:
            # 082:RF-72: un modelo por fases se juzga por la corriente de su fase más cargada frente a la de su base por
            # fases; con la secuencia positiva, un ramal monofásico con toda su carga en una fase parecía imposible.
            candidata, referencia = np.asarray(p['corrientes_fase']), np.asarray(p['corrientes_fase_base'])
        else:
            candidata = corrientes_de_aristas(rehecha, p['v'], p['theta'])
            referencia = corrientes_de_aristas(rehecha, f['v'], f['theta'])
        tope = FACTOR_CORRIENTE_IMPOSIBLE * np.maximum(referencia, rehecha.inom)
        real = np.abs(rehecha.z) >= Z_ACOPLADOR
        imposibles = np.flatnonzero(real & (~np.isfinite(candidata) | ((tope > 0) & (candidata > tope))))
        malas += len({rehecha.ramas[k] for k in imposibles})
        for k in imposibles:
            exceso = float(candidata[k] / tope[k]) if np.isfinite(candidata[k]) and tope[k] > 0 else math.inf
            if peor is None or exceso > peor[0]:
                peor = (exceso, rehecha.ramas[k], float(candidata[k]), float(tope[k]))
    if peor is None:
        return []
    return [f'corriente imposible en {_cuenta(malas, "rama", "ramas")} de la prueba con error de tensión aparte: {peor[1]} da '
            f'{peor[2]:.4g} p.u. sobre un tope de {peor[3]:.4g} p.u. ({FACTOR_CORRIENTE_IMPOSIBLE:g} veces la física '
            'o su nominal)']


def red_de(m: Muestra) -> str:
    """La red de una muestra por sus nodos: los escenarios de una misma red comparten huella.

    082:RF-60: la subred de un alimentador es de su sistema: con la huella de sus propios nodos, el reparto «un sistema
    fuera» habría podido dejar alimentadores de un mismo sistema en entrenamiento y en prueba.
    """
    # Un objeto con los campos de la muestra de antes de la 082:RF-60 (las pruebas de la 060 y del reparto) no trae
    # ``red``: su red sigue siendo la de sus nodos, como antes.
    return getattr(m, 'red', '') or hashlib.sha256('\n'.join(m.ids).encode('utf-8')).hexdigest()


def proyectos_de_prueba() -> set[str]:
    """045:RF-13: los proyectos que el perfil declara, antes de medir, como red de prueba."""
    from ...dominio.perfil_empresa import datos_perfil

    return {str(p) for p in (datos_perfil().get('gemelo') or {}).get('proyectos_de_prueba') or ()}


def redes_declaradas(redes: Sequence[str], prefijos: Sequence[str]) -> set[str]:
    """Las redes que declara un contrato como prueba, por el prefijo de su huella (045:RF-18).

    Una declaración que no se puede cumplir no cae en silencio al reparto por huella: un prefijo de ninguna red o de
    varias, o todas las redes a prueba, se rechazan con su motivo.
    """
    elegidas: set[str] = set()
    for prefijo in prefijos:
        coinciden = [r for r in redes if r.startswith(str(prefijo))]
        if not coinciden:
            raise ValueError(f'la red de prueba declarada {str(prefijo)[:16]}… no es de ninguna red del búfer')
        if len(coinciden) > 1:
            raise ValueError(f'la red de prueba declarada «{str(prefijo)[:16]}» coincide con varias redes: alárguese el prefijo')
        elegidas.add(coinciden[0])
    if elegidas == set(redes):
        raise ValueError('las redes de prueba declaradas son todas las redes: no queda ninguna para ajustar')
    return elegidas


def particionar(muestras: Sequence[Muestra], declarados: set[str] | None = None,
                redes_de_prueba: Sequence[str] | None = None) -> dict[str, list[Muestra]]:
    """«Un sistema fuera» (027:RF-2): cada red entera a prueba o a entrenamiento; con dos o
    más redes, al menos una a prueba (la de huella menor si el reparto fijo no da ninguna) y
    nunca todas. La validación sale de los escenarios de las redes de entrenamiento.

    045:RF-13: el reparto por huella dejó de prueba a TM192, de 30 nodos, frente a redes de 5 147
    (2026-11-08): con una red declarada en el perfil, esa es la de prueba. Si no está entre las
    muestras se ignora, porque una declaración de otra empresa no debe vaciar la prueba.
    """
    redes = sorted({red_de(m) for m in muestras})
    if redes_de_prueba is not None:
        # 045:RF-18: el contrato de una ablación declara su prueba sin tocar el perfil de la empresa. En la T6 del
        # 2026-11-21 la red de prueba del perfil (30 nodos) estaba fuera del dominio de todos los candidatos.
        de_prueba = redes_declaradas(redes, redes_de_prueba)
    else:
        declarados = proyectos_de_prueba() if declarados is None else declarados
        de_prueba = {red_de(m) for m in muestras if m.proyecto in declarados} if declarados else set()
        if not de_prueba or de_prueba == set(redes):
            de_prueba = {r for r in redes if particion(r) == 'prueba'}
        if len(redes) >= 2 and (not de_prueba or de_prueba == set(redes)):
            de_prueba = {redes[0]}
        if len(redes) < 2:
            de_prueba = set()
    grupos: dict[str, list[Muestra]] = {'entrenamiento': [], 'validacion': [], 'prueba': []}
    for m in muestras:
        if red_de(m) in de_prueba:
            grupos['prueba'].append(m)
        elif particion(hashlib.sha256((m.familia or 'x').encode('utf-8')).hexdigest()) == 'validacion':
            grupos['validacion'].append(m)
        else:
            grupos['entrenamiento'].append(m)
    return grupos


def _grupos(muestras: Sequence[Muestra], ids: Sequence[str], sistema: str | None,
            redes_de_prueba: Sequence[str] | None = None) -> dict[str, list[Muestra]]:
    """«Un sistema fuera» (RF-2) o, con ``sistema``, su propio reparto por la huella de cada
    episodio (RF-68, el de ``curva.reparto_del_sistema``)."""
    if sistema and redes_de_prueba is not None:
        raise ValueError('con un sistema solo, la prueba sale de sus propios episodios: no se declaran redes de prueba')
    if not sistema:
        return particionar(muestras, redes_de_prueba=redes_de_prueba)
    return {k: [muestras[i] for i in v]
            for k, v in reparto_del_sistema(ids, [m.familia for m in muestras]).items()}


def politica_pinn(puertas: Puertas, cfg: Entrenamiento, sistema: str | None) -> PoliticaDeError:
    """Lo que se exige a la PINN, escrito antes de ajustar nada (044:RF-3, RF-5): las puertas de
    siempre, ahora también por familia. El modo dice qué se puede afirmar del resultado (027:RF-68)."""
    return PoliticaDeError(modo='por_sistema' if sistema else 'generalizacion',
                           cobertura_objetivo=cfg.cobertura,
                           semillas=tuple(cfg.semilla + k for k in range(MIEMBROS)),
                           topes=(('mae_v', puertas.mae_v_max), ('residuo', puertas.residuo_max)),
                           tolerancia_regresion=puertas.tolerancia_dorados,
                           # 082:RF-50: la cola de cada familia, frente a las mismas referencias y con la misma
                           # tolerancia que el error medio; endurece la puerta, no cambia ninguna de las de antes.
                           comparaciones=(('p95_v', 'p95_fisica', True), ('p95_v', 'p95_activo', False)))


def fallos_de_custodia(grupos: Mapping[str, Sequence[Muestra]], identidades: Mapping[int, str],
                       politica: PoliticaDeError) -> list[str]:
    """044:RF-1, RF-2: las cuatro particiones pasan por el particionador común, con su familia como
    grupo de custodia y su red como sistema; si no, cada familia de modelos tendría su criterio."""
    nombres = {'entrenamiento': 'entrenamiento', 'validacion': 'seleccion',
               'calibracion': 'calibracion', 'prueba': 'prueba'}
    registros = [{'record_id': identidades[id(m)], 'group_id': f'{red_de(m)}:{m.familia}',
                  'particion': nombres[parte], 'sistema': red_de(m)}
                 for parte, ms in grupos.items() for m in ms]
    try:
        particionar_registros(registros, politica)
    except ValueError as exc:
        return [f'{exc}']
    return []


def fallos_de_particion(grupos: Mapping[str, Sequence[Muestra]]) -> list[str]:
    """Lo que impide promover por el reparto (027:RF-3)."""
    if not grupos['prueba']:
        return ['sin una red de prueba distinta de las de entrenamiento: hace falta otro sistema '
                '']
    if len(grupos['prueba']) < MIN_EPISODIOS_PRUEBA:
        return [f"{len(grupos['prueba'])} episodios de prueba de otra red, menos de "
                f'{MIN_EPISODIOS_PRUEBA}']
    return []


def muestras_y_particiones(bufer: BuferEpisodios, consulta: Consulta):
    """050:RF-2: API común al entrenamiento y a su productor congelado, sin copiar repartos."""
    muestras, ids = _muestras(bufer, consulta)
    return muestras, ids, separar_calibracion(_grupos(muestras, ids, None))


def separar_calibracion(grupos: Mapping[str, Sequence[Muestra]]) -> dict[str, list[Muestra]]:
    """060:RF-2: reserva familias completas de validación antes de cualquier ajuste."""
    salida = {k: list(v) for k, v in grupos.items()}
    familias = sorted({(red_de(m), m.familia or '') for m in grupos['validacion']})
    reservadas = set(familias[::2])
    salida['calibracion'] = [m for m in grupos['validacion'] if (red_de(m), m.familia or '') in reservadas]
    salida['validacion'] = [m for m in grupos['validacion'] if (red_de(m), m.familia or '') not in reservadas]
    return salida


def herencia_independiente(previas: Mapping | None, actuales: Mapping) -> bool:
    """060:RF-3: pesos sin genealogía demostrada no transfieren una prueba independiente."""
    if not previas or not previas.get('entrenamiento') or not previas.get('validacion'):
        return False
    vistas = set(previas['entrenamiento']) | set(previas['validacion'])
    reservadas = set(actuales['calibracion']) | set(actuales['prueba'])
    return not bool(vistas & reservadas)


def elegir_exponente(muestras: Sequence[Muestra], candidatos: Sequence[float] = (0.0, 1.0, 2.0),
                     fisica: str = 'mallado') -> float:
    """El modelo de carga que mejor reproduce a DIgSILENT con la física de la base.

    No se fija en el código porque otra empresa o versión puede modelar las cargas de otro
    modo. Con el barrido radial salía impedancia constante (0,019 p.u. frente a 0,050), pero
    era el barrido el que fallaba: con el flujo mallado gana la potencia constante, con
    0,0032 p.u. frente a 0,016 (IN191–TA295, 2026-10-24).
    """
    def error(x: float) -> float:
        errores = []
        for m in muestras[:8]:
            modelo = FISICAS[fisica](exponente=x)
            p = modelo.predecir_muestra(m) if fisica == 'mallado' else modelo.predecir(_grafo_de_muestra(m))
            errores.append(float(np.mean(np.abs(p['v'][m.mascara] - m.v[m.mascara]))))
        return float(np.mean(errores)) if errores else 0.0
    return min(candidatos, key=error)


#: Con qué se agrupa al apartar y al contar: las variantes de demanda de una maniobra no son independientes.
AGRUPACION_DE_CUSTODIA = 'red y familia topológica: cada familia entera en una sola partición'


def _denominador(muestras: Sequence[Muestra]) -> dict[str, int]:
    """044:RF-8: una media sin saber de cuántos sale no se puede juzgar ni repetir."""
    return {'ejemplos': len(muestras),
            'grupos': len({(red_de(m), m.familia) for m in muestras}),
            'barras': sum(int(np.count_nonzero(m.mascara)) for m in muestras)}


#: 082:RF-51: versión de la evaluación guardada con el modelo. La 2 añade la cola, la tensión mínima y la cargabilidad.
ESQUEMA_EVALUACION = 2
#: 082:RF-47 a RF-49: lo que se mide de cada modelo además del error medio, con su unidad. ``carga`` va en puntos
#: porcentuales de cargabilidad; las demás, en p.u. de tensión.
METRICAS_EXTENDIDAS = {'p95': 'p.u.', 'max': 'p.u.', 'vmin': 'p.u.', 'carga': '%'}
#: El sufijo de cada modelo en las métricas, el mismo de ``mae_v``, ``mae_fisica`` y ``mae_activo``.
SUFIJOS_DE_MODELO = ('v', 'fisica', 'activo')


def _errores_de_episodio(modelo: Modelo, m: Muestra) -> tuple[np.ndarray, float | None, np.ndarray]:
    """|ΔV| de las barras medidas, el error de la tensión mínima y |Δcargabilidad| de las ramas con dato de un episodio.

    La tensión mínima es la que decide la norma (la mínima de DIgSILENT frente a la del modelo, cada una en su barra):
    un modelo con buen error medio y la cola de la red mal cambia el veredicto de tensión. La cargabilidad se calcula
    como en ``estado_electrico`` (el máximo de las aristas de cada rama) y solo donde DIgSILENT la dio (082:RF-49).
    """
    p = modelo.predecir(_grafo_de_muestra(m))
    v = np.asarray(p['v'], dtype=float)
    mascara = np.asarray(m.mascara, dtype=bool)
    absoluto = np.abs(v[mascara] - m.v[mascara])
    vmin = float(abs(v[mascara].min() - m.v[mascara].min())) if absoluto.size else None
    carga = np.empty(0)
    if m.cargabilidad and p.get('theta') is not None:
        with np.errstate(divide='ignore', invalid='ignore'):
            pct = 100 * corrientes_de_aristas(m, v, np.asarray(p['theta'], dtype=float)) / m.inom
        propia: dict[str, float] = {}
        for k, rama in enumerate(m.ramas):
            if m.inom[k] > 0 and math.isfinite(pct[k]):
                propia[rama] = max(propia.get(rama, 0.0), float(pct[k]))
        carga = np.array([abs(propia[r] - c) for r, c in m.cargabilidad.items() if r in propia])
    return absoluto, vmin, carga


def _resumir_errores(errores: Sequence[tuple[np.ndarray, float | None, np.ndarray]]) -> dict[str, float | None]:
    absolutos = np.concatenate([e[0] for e in errores]) if errores else np.empty(0)
    vmins = [e[1] for e in errores if e[1] is not None]
    cargas = np.concatenate([e[2] for e in errores]) if errores else np.empty(0)
    return {'p95': float(np.percentile(absolutos, 95)) if absolutos.size else None,
            'max': float(absolutos.max()) if absolutos.size else None,
            'vmin': float(np.mean(vmins)) if vmins else None,
            'carga': float(np.mean(cargas)) if cargas.size else None}


def metricas_extendidas(modelos: Mapping[str, Modelo | None], evaluacion: Sequence[Muestra]) -> dict[str, Any]:
    """082:RF-47 a RF-49: percentil 95 y máximo de |ΔV|, error de la tensión mínima y de la cargabilidad, en el conjunto
    y por familia, de cada modelo (``modelos`` va del sufijo al modelo; ``None`` si no lo hay, y queda «sin medir»).

    Cada modelo predice una vez cada episodio; la familia y el conjunto salen de los mismos errores.
    """
    por_familia: dict[str, list[int]] = {}
    for i, m in enumerate(evaluacion):
        por_familia.setdefault(m.familia or '—', []).append(i)
    vacio = dict.fromkeys(METRICAS_EXTENDIDAS)
    salida: dict[str, Any] = {'global': {}, 'familias': {f: {} for f in por_familia}}
    for sufijo, modelo in modelos.items():
        errores = [_errores_de_episodio(modelo, m) for m in evaluacion] if modelo is not None else None
        grupos = [('global', range(len(evaluacion)))] + list(por_familia.items())
        for nombre, indices in grupos:
            resumen = _resumir_errores([errores[i] for i in indices]) if errores is not None else vacio
            destino = salida['global'] if nombre == 'global' else salida['familias'][nombre]
            destino.update({f'{k}_{sufijo}': valor for k, valor in resumen.items()})
    return salida


def metricas_por_familia(candidato: Modelo, evaluacion: Sequence[Muestra], residuos: Sequence[float],
                         fisica: Modelo, actual: Modelo | None,
                         extendidas: Mapping[str, Any] | None = None) -> dict[str, dict[str, Any]]:
    """Error del candidato, de la física y del modelo en uso en cada familia de la prueba (044:RF-5), con su cola, su
    tensión mínima y su cargabilidad (082:RF-47 a RF-49); ``extendidas``, si ya se midieron para el conjunto."""
    if extendidas is None:
        extendidas = metricas_extendidas(dict(zip(SUFIJOS_DE_MODELO, (candidato, fisica, actual), strict=True)),
                                         evaluacion)
    por_familia: dict[str, list[int]] = {}
    for i, m in enumerate(evaluacion):
        por_familia.setdefault(m.familia or '—', []).append(i)
    salida = {}
    for familia, indices in sorted(por_familia.items()):
        ms = [evaluacion[i] for i in indices]
        salida[familia] = {**_denominador(ms), 'mae_v': mae(candidato, ms),
                           'residuo': float(np.mean([residuos[i] for i in indices])),
                           'mae_fisica': mae(fisica, ms),
                           'mae_activo': mae(actual, ms) if actual is not None else None,
                           **extendidas['familias'][familia]}
    return salida


def leer_evaluacion(meta: Mapping[str, Any]) -> dict[str, Any] | None:
    """082:RF-51: la evaluación guardada con un modelo, de la versión 1 o de la 2; ``None`` si no la tiene.

    La de la versión 1 (antes del 2026-12-06) solo traía el error medio: se lee con la cola, la tensión mínima y la
    cargabilidad «sin medir» (``None``), no a cero, para que nadie la compare como si las hubiera pasado.
    """
    evaluacion = meta.get('evaluacion')
    if evaluacion is None:
        return None
    version = evaluacion.get('schema_version', 1)
    if version not in (1, ESQUEMA_EVALUACION):
        raise ValueError(f'evaluación de la versión {version}: este conversor lee la 1 y la {ESQUEMA_EVALUACION}')
    if version == ESQUEMA_EVALUACION:
        return dict(evaluacion)
    sin_medir = {f'{k}_{s}': None for k in METRICAS_EXTENDIDAS for s in SUFIJOS_DE_MODELO}
    veredicto = dict(evaluacion.get('veredicto') or {})
    if isinstance(veredicto.get('global'), Mapping):
        veredicto['global'] = {**sin_medir, **veredicto['global']}
    veredicto['familias'] = {f: {**sin_medir, **v} for f, v in (veredicto.get('familias') or {}).items()}
    return {**evaluacion, 'schema_version': 1, 'veredicto': veredicto}


def metricas_de_prueba(modelo: Modelo, prueba: Sequence[Muestra], fisica: Modelo) -> tuple[dict[str, Any], float]:
    """Las métricas que juzga ``evaluar_candidato`` y la latencia media (s por red) de un modelo sin uso previo."""
    inicio = time.perf_counter()
    residuos = [float(np.mean(modelo.predecir(_grafo_de_muestra(m))['residuo'])) for m in prueba]
    latencia = (time.perf_counter() - inicio) / max(len(prueba), 1)
    extendidas = metricas_extendidas({'v': modelo, 'fisica': fisica, 'activo': None}, prueba)   # 082:RF-47
    return ({'global': {**_denominador(prueba), 'mae_v': mae(modelo, prueba), 'residuo': float(np.mean(residuos)),
                        'mae_fisica': mae(fisica, prueba), 'mae_activo': None, **extendidas['global']},
             'familias': metricas_por_familia(modelo, prueba, residuos, fisica, None, extendidas)}, latencia)


def denominadores(grupos: Mapping[str, Sequence[Muestra]]) -> dict[str, dict[str, int]]:
    """044:RF-8: de cuántos ejemplos, familias y barras sale cada partición."""
    return {k: _denominador(v) for k, v in grupos.items()}


def particiones_del_bufer(bufer: BuferEpisodios, consulta: Consulta | None = None, *,
                          sistema: str | None = None, puertas: Puertas | None = None,
                          redes_de_prueba: Sequence[str] | None = None):
    """Las particiones de custodia de los episodios vigentes, las mismas que usa ``entrenar`` (045:RF-8); con
    ``redes_de_prueba``, las que declara el contrato de una ablación (045:RF-18)."""
    muestras, ids = _muestras(bufer, consulta or Consulta())
    if not muestras:
        raise ValueError('BLOQUEADO_POR_DATOS: no hay episodios vigentes con que comparar')
    grupos = separar_calibracion(_grupos(muestras, ids, sistema, redes_de_prueba))
    identidades = {id(m): i for m, i in zip(muestras, ids, strict=True)}
    nombres = {'entrenamiento': 'entrenamiento', 'validacion': 'seleccion', 'calibracion': 'calibracion', 'prueba': 'prueba'}
    registros = [{'record_id': identidades[id(m)], 'group_id': f'{red_de(m)}:{m.familia}', 'particion': nombres[parte],
                  'sistema': red_de(m)} for parte, ms in grupos.items() for m in ms]
    return particionar_registros(registros, politica_pinn(puertas or Puertas(), Entrenamiento(), sistema))


def informe_conforme(oraculo: OraculoPINN, calibracion: Sequence[Muestra], prueba: Sequence[Muestra]) -> dict[str, Any]:
    """Lo que se puede decir del intervalo, con sus denominadores (044:RF-4, RF-8).

    El cuantil de las barras no basta: las barras de un episodio y los episodios de una familia están
    correlacionados: el recuento que cuenta para la cobertura pedida es el de familias, no el de barras. Con
    pocas, ⌈(g+1)·cobertura⌉ no cabe en g y no se afirma la cobertura: el intervalo sigue sirviendo para negar
    una predicción demasiado ancha (027:RF-13), pero no se publica como un 90 % que nadie ha demostrado.

    082:RF-52, RF-53: la cobertura que se publica es la de la puntuación por familia (el máximo de |e|/(σ+ε) de sus
    barras), con el cuantil conforme de las g familias de calibración; solo con ⌈(g+1)·cobertura⌉ ≤ g (g ≥ 9 para el
    90 %), sin bajar ese umbral. El cuantil por barras se sigue dando para negar (027:RF-13), sin cobertura.

    Jackknife+ y la validación cruzada conforme (Barber, Candès, Ramdas y Tibshirani, «Predictive inference with the
    jackknife+», Ann. Statist. 49(1), 2021) sacarían las puntuaciones de las familias del ajuste, y con ellas g pasaría
    de 4 a decenas; pero exigen reajustar la red sin cada familia o pliegue, un entrenamiento por pliegue que se hace en
    Colab (spec 113) y no en la puerta. Con un modelo ya ajustado, lo válido es la partición: la de una de cada dos
    familias de validación (060:RF-2), aquí puntuada por familia.
    """
    objetivo = oraculo.cfg.cobertura
    grupos = _denominador(calibracion)['grupos']
    puntuaciones = puntuaciones_por_familia(oraculo, calibracion) if oraculo.cuantil is not None else {}
    cuantil_familia = cuantil_conforme(list(puntuaciones.values()), objetivo) if puntuaciones else None
    motivo = None
    if oraculo.cuantil is None or not math.isfinite(oraculo.cuantil):
        motivo = 'sin cuantil calibrado'
    elif math.ceil((grupos + 1) * objetivo) > grupos:
        motivo = f'{_cuenta(grupos, "familia de calibración no basta", "familias de calibración no bastan")} para afirmar una cobertura de {objetivo:g}'
    elif cuantil_familia is None or not math.isfinite(cuantil_familia):
        motivo = 'sin puntuaciones de familia en la calibración'
    cubiertas = barras = 0
    familias_prueba: dict[tuple[str, str], bool] = {}
    if oraculo.cuantil is not None and math.isfinite(oraculo.cuantil):
        for m in prueba:
            p = oraculo.predecir(_grafo_de_muestra(m))
            error = np.abs(np.asarray(p['v']) - m.v)[m.mascara]
            sigma = np.asarray(p['incertidumbre'])[m.mascara] + EPS_CONFORME
            cubiertas += int(np.count_nonzero(error <= oraculo.cuantil * sigma))
            barras += int(error.size)
            if cuantil_familia is not None and error.size:
                # 082:RF-54: una familia queda cubierta si todas sus barras, en todos sus episodios, caen dentro.
                clave = (red_de(m), m.familia or '')
                familias_prueba[clave] = familias_prueba.get(clave, True) and bool(np.all(error <= cuantil_familia * sigma))
    empirica = cubiertas / barras if barras else None
    empirica_familias = sum(familias_prueba.values()) / len(familias_prueba) if familias_prueba else None
    if motivo is None and empirica_familias is None:
        motivo = 'sin barras de prueba donde medir la cobertura'
    return {'schema_version': ESQUEMA_CONFORME, 'cuantil': oraculo.cuantil, 'cuantil_familia': cuantil_familia,
            'cobertura': objetivo if motivo is None else None,
            'cobertura_objetivo': objetivo, 'cobertura_empirica': empirica,
            'cobertura_empirica_familias': empirica_familias, 'calibracion': len(calibracion),
            'denominadores': {'calibracion': _denominador(calibracion), 'prueba': _denominador(prueba)},
            'metodo': 'conforme partida por familias', 'puntuacion': 'máximo de |e|/(σ+ε) de cada familia',
            'metodo_negacion': 'conforme partida por barra (027:RF-13), sin cobertura afirmada',
            'agrupacion': AGRUPACION_DE_CUSTODIA,
            'garantia': ('por familia, si las familias son intercambiables: las barras y los episodios de una familia '
                         'están correlacionados y no cuentan por separado'),
            'publicable': motivo is None, 'motivo': motivo}


def _commit() -> str | None:
    """El commit del código con que se entrena (027:RF-8), o ``None`` fuera de git."""
    import subprocess

    try:
        r = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=Path(__file__).resolve().parent,
                           capture_output=True, text=True, timeout=10, check=False)
    except (OSError, subprocess.SubprocessError):
        return None
    return (r.stdout.strip() or None) if r.returncode == 0 else None


def manifiesto(cfg: Entrenamiento, ids: Sequence[str], grupos: Mapping[str, Sequence[Muestra]],
               candidato: OraculoPINN, parte_de: str | None) -> dict[str, Any]:
    """Lo que hace falta para reproducir el modelo (027:RF-8): episodios (su id es la huella
    de su contenido), commit, configuración, semillas, dispositivo, de qué modelo parte y el
    error por familia de la partición de evaluación."""
    torch = _torch()
    evaluacion = grupos.get('prueba') or []
    por_familia: dict[str, list[Muestra]] = {}
    for m in evaluacion:
        por_familia.setdefault(m.familia or '—', []).append(m)
    return {'episodios': list(ids), 'commit': _commit(), 'cfg': dict(cfg.__dict__),
            'semillas': [cfg.semilla + k for k in range(MIEMBROS)],
            'dispositivo': torch.cuda.get_device_name(0) if torch.cuda.is_available() else None,
            'torch': torch.__version__, 'cuda': torch.version.cuda, 'parte_de': parte_de,
            'particiones': {k: len(v) for k, v in grupos.items()},
            'mae_por_familia': {f: mae(candidato, ms) for f, ms in sorted(por_familia.items())}}


#: Diferencia de MAE de tensión que se acepta al reproducir (027:RF-9).
TOLERANCIA_REPRODUCCION = 1e-5


def reproducir(bufer: BuferEpisodios, version: str, log: Callable[[str], None] = lambda _m: None
               ) -> dict[str, Any]:
    """Vuelve a entrenar un modelo con su manifiesto y compara su error (027:RF-9)."""
    torch = _torch()
    carpeta = _raiz_modelos(bufer) / version
    meta = json.loads((carpeta / 'modelo.json').read_text(encoding='utf-8'))
    man = meta.get('manifiesto')
    if not man:
        raise ValueError(f'el modelo {version} no tiene manifiesto: es de una versión anterior del registro')
    pares = [(m, i) for i in man['episodios'] if (m := muestra_de_episodio(bufer.leer(i))) is not None]
    muestras = [m for m, _i in pares]
    cfg = Entrenamiento(**man['cfg'])
    if meta.get('particiones_ids'):
        por_id = {i: m for m, i in pares}
        grupos = {k: [por_id[i] for i in v] for k, v in meta['particiones_ids'].items()}
    else:
        grupos = _grupos(muestras, [i for _m, i in pares], man.get('sistema'))
    if not all(grupos.get(k) for k in ('entrenamiento', 'validacion', 'prueba')):
        raise ValueError('no se reproduce ajustando con particiones de respaldo')
    if cfg.muestra == 'alimentador':                                      # 082:RF-60: cortado como se entrenó
        bloqueo, prep = _por_alimentador(bufer, {'grupos': grupos, 'identidades': {id(m): i for m, i in pares}}, log)
        if bloqueo is not None:
            raise ValueError(bloqueo['motivo'])
        grupos = prep['grupos']
    inicial = cargar(bufer, man['parte_de']) if man.get('parte_de') else None
    estados = [entrenar_miembro(grupos['entrenamiento'], Entrenamiento(**{**cfg.__dict__, 'semilla': s}),
                                inicial.estados[k] if inicial and k < len(inicial.estados) else None,
                                log, validacion=grupos['validacion'])
               for k, s in enumerate(man['semillas'])]
    candidato = OraculoPINN(estados, cfg, meta['dominio'])
    evaluacion = grupos['prueba']
    error = mae(candidato, evaluacion)
    diferencia = abs((error or 0.0) - (meta.get('mae_v') or 0.0))
    gpu = torch.cuda.get_device_name(0) if torch.cuda.is_available() else None
    return {'version': version, 'mae_original': meta.get('mae_v'), 'mae_reproducido': error,
            'diferencia': diferencia, 'reproducible': diferencia < TOLERANCIA_REPRODUCCION,
            'mismo_commit': man.get('commit') == _commit(), 'misma_gpu': man.get('dispositivo') == gpu}


def _preparar_ajuste(bufer: BuferEpisodios, consulta: Consulta, cfg: Entrenamiento | None, puertas: Puertas,
                     sistema: str | None, log: Callable[[str], None],
                     arquitectura: str | None = None) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    """Muestras, auditoría y particiones de custodia: lo común a entrenar aquí y a preparar o examinar lo de Colab.

    Devuelve ``(bloqueo, contexto)``: con un bloqueo, el resultado que ``entrenar`` devolvía antes sin ajustar nada.
    ``arquitectura`` (082:RF-73), la de ``cfg`` si no se da: con ``csg3f`` entran los episodios desequilibrados.
    """
    excluidos: dict[str, int] = {}
    muestras, ids = _muestras(bufer, consulta, excluidos, arquitectura or (cfg.arquitectura if cfg else 'csg'))
    for motivo, cuantos in sorted(excluidos.items()):
        log(f'Gemelo: {_cuenta(cuantos, "episodio no enseña", "episodios no enseñan")}: {motivo}')
    if sistema:
        # 027:RF-68: solo los episodios de ese sistema (su red, por la huella de sus nodos).
        elegidos = [i for i, m in enumerate(muestras) if red_de(m).startswith(sistema)]
        muestras, ids = [muestras[i] for i in elegidos], [ids[i] for i in elegidos]
    if not muestras:
        detalle = ''.join(f'; {cuantos} con {motivo}' for motivo, cuantos in sorted(excluidos.items()))
        return {'entrenado': False, 'motivo': f'no hay episodios con grafo y tensiones{detalle}',
                'excluidos': excluidos}, {}
    # 027:RF-29, RF-30: el dataset se audita antes; con valores no finitos no se entrena.
    from .auditoria import auditar_muestras

    actual_cfg = (cfg or Entrenamiento())
    auditoria = auditar_muestras(muestras, ids, parametros=MIEMBROS * _parametros(actual_cfg))
    for aviso in auditoria['avisos']:
        log(f'Gemelo: {aviso}')
    if not auditoria['apto']:
        return {'entrenado': False, 'auditoria': auditoria,
                'motivo': 'dataset con valores no finitos: ' + ', '.join(
                    f"{x['episodio']} ({x['campo']})" for x in auditoria['no_finitos'][:10])}, {}
    grupos = separar_calibracion(_grupos(muestras, ids, sistema))
    fallos = fallos_de_particion(grupos)
    for parte in ('entrenamiento', 'validacion', 'calibracion'):
        if not grupos[parte]:
            fallos.append(f'sin partición independiente de {parte} (060:RF-1)')
    asignadas = [id(m) for ms in grupos.values() for m in ms]
    if len(asignadas) != len(set(asignadas)):
        fallos.append('muestras compartidas entre particiones (060:RF-2)')
    familias_asignadas: dict[tuple[str, str], str] = {}
    for parte, ms in grupos.items():
        for m in ms:
            clave = (red_de(m), m.familia or '')
            if clave in familias_asignadas and familias_asignadas[clave] != parte:
                fallos.append('familia compartida entre particiones (060:RF-2)')
                break
            familias_asignadas[clave] = parte
    identidades = {id(m): i for m, i in zip(muestras, ids, strict=True)}
    if not fallos:
        fallos += fallos_de_custodia(grupos, identidades, politica_pinn(puertas, actual_cfg, sistema))
    if fallos:
        return {'entrenado': False, 'promovido': False, 'status': 'BLOQUEADO_POR_DATOS',
                'fallos': fallos, 'motivo': '; '.join(fallos),
                'particiones': {k: len(v) for k, v in grupos.items()}}, {}
    return None, {'consulta': consulta, 'excluidos': excluidos, 'muestras': muestras, 'ids': ids, 'grupos': grupos,
                  **_ids_de_particiones(grupos, identidades)}


def _ids_de_particiones(grupos: Mapping[str, Sequence[Muestra]], identidades: Mapping[int, str]) -> dict[str, Any]:
    return {'identidades': identidades,
            'particiones_ids': {k: [identidades[id(m)] for m in ms] for k, ms in grupos.items()},
            'particiones_familias': {k: sorted({red_de(m) + ':' + (m.familia or '') for m in ms})
                                     for k, ms in grupos.items()}}


def _expandir(grupos: Mapping[str, Sequence[Muestra]], episodio: Callable[[Muestra], tuple[Mapping, Mapping]],
              log: Callable[[str], None]) -> tuple[dict[str, Any] | None, dict[str, list[Muestra]], dict[str, int]]:
    """082:RF-56, RF-58, RF-60: cada episodio de ajuste en sus alimentadores, cada uno en la partición de su episodio.

    El reparto ya está hecho por episodio (y su prueba, por sistema): se corta después, para que los alimentadores de un
    mismo episodio no caigan nunca en particiones distintas. Repartir por alimentador habría dejado, en un sistema con su
    propia prueba (027:RF-68), un alimentador en entrenamiento y otro del mismo flujo de DIgSILENT en prueba. La prueba se
    queda entera: se mide sobre el sistema, como el modelo en uso y la física, y el candidato la predice por alimentador.
    """
    nuevos: dict[str, list[Muestra]] = {'prueba': list(grupos.get('prueba') or [])}
    motivos: dict[str, int] = {}
    for parte in PARTICIONES_COLAB:
        nuevos[parte] = []
        for m in grupos.get(parte) or []:
            grafo, tensiones = episodio(m)
            subs, fuera = muestras_por_alimentador(grafo, tensiones, m.familia, proyecto=m.proyecto, red=red_de(m))
            nuevos[parte] += subs
            for motivo in fuera.values():
                generico = motivo.split(' (')[0]
                motivos[generico] = motivos.get(generico, 0) + 1
    for motivo, cuantos in sorted(motivos.items()):
        log(f'Gemelo: {_cuenta(cuantos, "alimentador no entra", "alimentadores no entran")}: {motivo}')
    log('Gemelo: por alimentador, ' + ', '.join(f'{len(nuevos[p])} de {p}' for p in PARTICIONES_COLAB))
    vacias = [p for p in PARTICIONES_COLAB if not nuevos[p]]
    if vacias:
        detalle = '; '.join(f'{cuantos} {motivo}' for motivo, cuantos in sorted(motivos.items()))
        motivo = f"sin alimentadores de {', '.join(vacias)} que enseñen" + (f': {detalle}' if detalle else '')
        return {'entrenado': False, 'promovido': False, 'status': 'BLOQUEADO_POR_DATOS', 'motivo': motivo,
                'fallos': [motivo], 'sin_alimentador': motivos}, nuevos, motivos
    return None, nuevos, motivos


def _por_alimentador(bufer: BuferEpisodios, prep: Mapping[str, Any],
                     log: Callable[[str], None]) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    """082:RF-60: ``_expandir`` con los episodios del búfer, leídos uno a uno como en ``preparar_colab``."""
    identidades = prep['identidades']

    def episodio(m: Muestra) -> tuple[Mapping, Mapping]:
        e = bufer.leer(identidades[id(m)])
        return e.topologia['grafo'], e.flujo['tensiones']['valores']

    bloqueo, grupos, motivos = _expandir(prep['grupos'], episodio, log)
    return bloqueo, {**prep, 'grupos': grupos, 'unidad': 'alimentador', 'sin_alimentador': motivos}


def _configurar(bufer: BuferEpisodios, cfg: Entrenamiento | None, puertas: Puertas, prep: Mapping[str, Any],
                sistema: str | None, log: Callable[[str], None], *, elegir: bool = True) -> dict[str, Any]:
    """El modelo en uso, la configuración del candidato y si hereda sus pesos (RF-17, RF-43).

    Con ``elegir=False`` la configuración es la del candidato tal cual: un candidato ya ajustado (el de Colab, 113:RF-61)
    no cambia de física ni de modelo de carga al examinarlo.
    """
    grupos = prep['grupos']
    # 082:RF-106: el modelo en uso con que se compara y del que hereda es el de la ranura del candidato.
    actual = _cargar_ranura(bufer, ranura_de(cfg.arquitectura if cfg else None))
    if elegir:
        # Sin configuración, la del modelo en uso; sus pesos solo valen con la misma arquitectura.
        cfg = cfg or (actual.cfg if actual else Entrenamiento())
        # Un modelo en uso sobre el barrido radial no fija la física del candidato: la mallada lo sustituye.
        # 045:RF-15, RF-16: la selección por validación y la predicción respetan el mismo tope de residuo que la puerta.
        cfg = Entrenamiento(**{**cfg.__dict__, 'fisica': 'mallado', 'residuo_tope': puertas.residuo_max})
        # 082:RF-56: la muestra es la de las particiones ya cortadas, no la del modelo en uso.
        cfg = Entrenamiento(**{**cfg.__dict__, 'muestra': prep.get('unidad', 'sistema')})
        cfg = Entrenamiento(**{**cfg.__dict__,
                               'exponente_carga': elegir_exponente(grupos['entrenamiento'], fisica=cfg.fisica)})
        # 082:RF-34, RF-44: la normalización con la física ya elegida y las fichas de csg2, antes de sellar la política.
        cfg = completar_configuracion(cfg, grupos['entrenamiento'])
    log(f'Gemelo: física {cfg.fisica}, modelo de carga S0·|V|^{cfg.exponente_carga:g}')
    politica = politica_pinn(puertas, cfg, sistema)                      # 044:RF-3: sellada antes de ajustar.
    compatible = actual is not None and (actual.cfg.ocultas, actual.cfg.pasos, actual.cfg.fisica, actual.cfg.arquitectura) == \
        (cfg.ocultas, cfg.pasos, cfg.fisica, cfg.arquitectura)
    previas = previas_familias = None
    if actual is not None:
        anterior = _metadatos_en_uso(bufer, actual)
        # También conserva el linaje acumulado: no basta mirar la última época.
        previas = anterior.get('ajuste_acumulado_ids')
        previas_familias = anterior.get('ajuste_acumulado_familias')
    independiente = (herencia_independiente(previas, prep['particiones_ids'])
                     and herencia_independiente(previas_familias, prep['particiones_familias']))
    compatible = compatible and independiente
    if actual is not None and not compatible:
        log('Gemelo: ajuste desde cero; arquitectura o genealogía no acreditan herencia independiente')
    return {'actual': actual, 'cfg': cfg, 'politica': politica, 'compatible': compatible,
            'independiente': independiente, 'previas': previas, 'previas_familias': previas_familias}


def _dominio(grupos: Mapping[str, Sequence[Muestra]]) -> dict[str, Any]:
    x_all = np.concatenate([m.x for m in grupos['entrenamiento']])
    dominio = {'x_min': x_all.min(axis=0).tolist(), 'x_max': x_all.max(axis=0).tolist(),
               'nodos': [min(len(m.ids) for m in grupos['entrenamiento']),
                         max(len(m.ids) for m in grupos['entrenamiento'])],
               # 071:RF-1: la de prueba cuenta porque en ella se demuestra el error que abre la puerta.
               'redes': sorted({red_de(m) for ms in grupos.values() for m in ms})}
    dominio['version_grafo'] = VERSION_GRAFO                              # 045:RF-2
    return dominio


def _ajustar_miembros(grupos: Mapping[str, Sequence[Muestra]], cfg: Entrenamiento, actual: OraculoPINN | None,
                      compatible: bool, log: Callable[[str], None]) -> tuple[list[dict], list[list], list[list]]:
    """Los ``MIEMBROS`` del conjunto, cada uno con su semilla y su parada temprana en validación (027:RF-5)."""
    estados, curvas, terminos = [], [], []
    for k in range(MIEMBROS):
        inicial = actual.estados[k] if compatible and actual is not None and k < len(actual.estados) else None
        log(f'Gemelo: entrenando el miembro {k + 1} de {MIEMBROS} en {dispositivo()}…')
        curvas.append([])
        terminos.append([])
        estados.append(entrenar_miembro(grupos['entrenamiento'],
                                        Entrenamiento(**{**cfg.__dict__, 'semilla': cfg.semilla + k}),
                                        inicial, log, validacion=grupos['validacion'],
                                        historial=curvas[-1], terminos=terminos[-1]))
    return estados, curvas, terminos


def entrenar(bufer: BuferEpisodios, *, consulta: Consulta | None = None, cfg: Entrenamiento | None = None,
             puertas: Puertas | None = None, dorados: Sequence[str] = (),
             log: Callable[[str], None] = lambda _m: None, sistema: str | None = None,
             reabrir: Callable[[Path], dict[str, Any]] | None = None, registro=None,
             publicar_individual: bool = True, retirar_peor_que_fisica: bool = False) -> dict[str, Any]:
    """Entrena un candidato con una consulta fija del búfer, lo evalúa por particiones de
    familia y lo promueve si supera las puertas sin empeorar los dorados (RF-12, RF-13,
    RF-16, RF-17, RF-42). Si ya hay modelo, parte de sus pesos y repite el histórico entero
    (RF-17, RF-43): ajuste fino, no desde cero."""
    consulta = consulta or Consulta()
    puertas = puertas or Puertas()
    bloqueo, prep = _preparar_ajuste(bufer, consulta, cfg, puertas, sistema, log)
    if bloqueo is not None:
        return bloqueo
    if (cfg or Entrenamiento()).muestra == 'alimentador':                 # 082:RF-56, RF-60
        bloqueo, prep = _por_alimentador(bufer, prep, log)
        if bloqueo is not None:
            return bloqueo
    conf = _configurar(bufer, cfg, puertas, prep, sistema, log)
    estados, curvas, terminos = _ajustar_miembros(prep['grupos'], conf['cfg'], conf['actual'], conf['compatible'], log)
    candidato = OraculoPINN(estados, conf['cfg'], _dominio(prep['grupos']))
    return examinar_candidato(bufer, candidato, prep, conf, curvas=curvas, terminos=terminos, puertas=puertas,
                              dorados=dorados, sistema=sistema, reabrir=reabrir, registro=registro,
                              publicar_individual=publicar_individual,
                              retirar_peor_que_fisica=retirar_peor_que_fisica, log=log)


def examinar_candidato(bufer: BuferEpisodios, candidato: OraculoPINN, prep: Mapping[str, Any], conf: Mapping[str, Any], *,
                       curvas: Sequence[Sequence], terminos: Sequence[Sequence], puertas: Puertas,
                       dorados: Sequence[str] = (), sistema: str | None = None,
                       reabrir: Callable[[Path], dict[str, Any]] | None = None, registro=None,
                       publicar_individual: bool = True, retirar_peor_que_fisica: bool = False,
                       log: Callable[[str], None] = lambda _m: None) -> dict[str, Any]:
    """045:RF-19: las puertas de promoción de un candidato ya ajustado, aquí o en Colab (113:RF-61).

    Calibra el intervalo conforme con la calibración, mide la prueba frente a la física y al modelo en uso, por familia
    (044:RF-5), lo guarda con su manifiesto, lo reabre en otro proceso y decide la promoción en el registro común. Es lo
    que ``entrenar`` hacía tras ajustar los miembros, sacado a una función para que lo traído de Colab pase por lo mismo.
    """
    consulta, excluidos, muestras, ids, grupos = (prep[k] for k in ('consulta', 'excluidos', 'muestras', 'ids', 'grupos'))
    particiones_ids, particiones_familias = prep['particiones_ids'], prep['particiones_familias']
    cfg, actual, compatible, politica = conf['cfg'], conf['actual'], conf['compatible'], conf['politica']
    previas, previas_familias = conf['previas'], conf['previas_familias']
    # 060:RF-2: calibración apartada también de la selección por parada temprana.
    calibracion = grupos['calibracion']
    candidato.cuantil = calibrar_conforme(candidato, calibracion)
    evaluacion = grupos['prueba']
    error = mae(candidato, evaluacion)
    man = manifiesto(cfg, ids, grupos, candidato, actual.version if compatible else None)   # 027:RF-8
    man['sistema'] = sistema
    man['particiones_ids'] = particiones_ids
    man['particiones_familias'] = particiones_familias
    residuos = [float(np.mean(candidato.predecir(_grafo_de_muestra(m))['residuo'])) for m in evaluacion]
    dorados_m = [m for m, i in zip(muestras, ids, strict=True) if i in set(dorados)]
    error_dorados = mae(candidato, dorados_m) if dorados_m else None
    error_dorados_actual = mae(actual, dorados_m) if actual and dorados_m else None
    meta = {'consulta': consulta.__dict__, 'episodios': ids, 'mae_v': error, 'excluidos': excluidos,
            'terminos_por_epoca': terminos,                               # 045:RF-6
            'particiones_ids': particiones_ids,
            'ajuste_acumulado_ids': {k: sorted(set(particiones_ids[k]) | (set(previas[k]) if compatible else set()))
                                    for k in ('entrenamiento', 'validacion')},
            'ajuste_acumulado_familias': {k: sorted(set(particiones_familias[k]) |
                (set(previas_familias[k]) if compatible else set())) for k in ('entrenamiento', 'validacion')},
            'herencia': {'usada': compatible, 'independencia_acreditada': conf['independiente']},
            'residuo_medio': float(np.mean(residuos)), 'mae_dorados': error_dorados,
            'particiones': {k: len(v) for k, v in grupos.items()},
            # 027:RF-5: la mejor época de cada miembro y su curva de validación.
            'validacion': [{'mejor_epoca': min(c, key=lambda x: x[1])[0] if c else None,
                            'epocas': c[-1][0] + 1 if c else None, 'curva': c} for c in curvas],
            'manifiesto': man,
            'conforme': informe_conforme(candidato, calibracion, evaluacion)}
    if prep.get('origen'):
        meta['origen'] = prep['origen']                                   # 113:RF-61: de dónde vino el ajuste
    candidato.cobertura_justificada = meta['conforme']['publicable']
    candidato.cuantil_familia = meta['conforme']['cuantil_familia']      # 082:RF-54
    fallos = fallos_de_particion(grupos)                                 # 027:RF-3
    if error is None or error > puertas.mae_v_max:
        fallos.append(f'error de tensión {error} p.u. sobre {puertas.mae_v_max}')
    if meta['residuo_medio'] > puertas.residuo_max:
        fallos.append(f"residuo físico {meta['residuo_medio']:.3g} sobre {puertas.residuo_max}")
    # 071:RF-3, RF-4: en la misma prueba, frente al flujo físico y al modelo en uso.
    error_fisica = mae(ModeloMallado(exponente=cfg.exponente_carga), evaluacion)
    error_actual = mae(actual, evaluacion) if actual is not None else None
    fallos += fallos_de_comparacion(error, error_fisica, error_actual, puertas)
    fallos += fallos_de_corriente(candidato, evaluacion, ModeloMallado(exponente=cfg.exponente_carga))   # 081:RF-96
    if error_dorados_actual is not None and error_dorados is not None and \
            error_dorados > puertas.tolerancia_dorados * error_dorados_actual + 1e-6:
        fallos.append('empeora los casos dorados')
    # 044:RF-5: las de arriba miran la media; una familia pequeña que empeora no se ve en ella.
    # 082:RF-47 a RF-50: y la cola de cada familia, su tensión mínima y su cargabilidad, con una predicción por modelo.
    fisica = ModeloMallado(exponente=cfg.exponente_carga)
    extendidas = metricas_extendidas({'v': candidato, 'fisica': fisica, 'activo': actual}, evaluacion)
    metricas = {'global': {**_denominador(evaluacion), 'mae_v': error, 'residuo': meta['residuo_medio'],
                           'mae_fisica': error_fisica, 'mae_activo': error_actual, **extendidas['global']},
                'familias': metricas_por_familia(candidato, evaluacion, residuos, fisica, actual, extendidas)}
    veredicto = evaluar_candidato(metricas, politica)
    fallos += [b for b in veredicto['bloqueos'] if not b.startswith('global:')]
    # 044:RF-8: con esto, el manifiesto y los identificadores de cada partición se puede repetir la evaluación.
    meta['evaluacion'] = {
        'schema_version': ESQUEMA_EVALUACION, 'politica': asdict(politica), 'politica_hash': politica.hash,   # 082:RF-51
        'alcance': alcance_de(politica), 'veredicto': veredicto,
        'unidades': {'mae_v': 'p.u.', 'residuo': 'p.u.', 'mae_fisica': 'p.u.', 'mae_activo': 'p.u.',
                     **{f'{k}_{s}': u for k, u in METRICAS_EXTENDIDAS.items() for s in SUFIJOS_DE_MODELO}},
        'agrupacion': AGRUPACION_DE_CUSTODIA,
        'denominadores': {k: _denominador(v) for k, v in grupos.items()}}
    carpeta = guardar(candidato, bufer, meta)
    # 043:RF-5: lo que se comprueba al reabrir; ``guardar`` ya dejó los pesos.
    if evaluacion:
        sonda = _grafo_de_muestra(evaluacion[0])
        publicar_duradero(carpeta / 'readback.json', json.dumps(   # 001:RF-5
            {'grafo': sonda, 'v': candidato.predecir(sonda)['v'].tolist()}, ensure_ascii=False, default=float))
    decidido = _decidir_promocion(bufer, carpeta, {**meta, 'cfg': cfg.__dict__}, fallos,
                                  f'mae {error:.4g}' if error is not None else '', reabrir=reabrir,
                                  registro=registro, publicar_individual=publicar_individual)
    estado = ('promovido' if decidido['promovido'] else 'aprobado; publicación conjunta pendiente'
              if decidido['publicacion_pendiente'] else 'no promovido: ' + '; '.join(fallos))
    log(f'Gemelo: candidato {candidato.version}: {estado}')
    retiro = None
    # 045:RF-17: el ciclo continuo (``entrenar_si_toca``) lo pide; una prueba o un ajuste manual no tocan el puntero.
    if retirar_peor_que_fisica and actual is not None and not decidido['promovido']             and not decidido['publicacion_pendiente']:
        retiro = retirar_si_peor_que_fisica(bufer, actual, evaluacion, ModeloMallado(exponente=actual.cfg.exponente_carga),
                                            puertas, log=log)
    return {'entrenado': True, 'version': candidato.version, 'carpeta': str(carpeta), **decidido, 'retiro_en_uso': retiro,
            'modelo_registro': ranura_de(cfg.arquitectura), 'fallos': fallos, 'mae_fisica': error_fisica, 'mae_en_uso': error_actual,
            'evaluacion': meta['evaluacion'], 'conforme': meta['conforme'],
            **{k: meta[k] for k in ('mae_v', 'residuo_medio', 'particiones')}}


# ------------------------------------------------------------------ Colab (113:RF-59 a RF-61)
#: Las particiones que salen a Colab, cada una en su JSONL; la prueba nunca (113:RF-6, RF-59).
PARTICIONES_COLAB = ('entrenamiento', 'validacion', 'calibracion')
SCHEMA_COLAB = 'csg-pinn-colab-v1'


def preparar_colab(bufer: BuferEpisodios, destino: Path | str, *, seudonimo: Callable[[Any], Any],
                   consulta: Consulta | None = None, cfg: Entrenamiento | None = None, puertas: Puertas | None = None,
                   log: Callable[[str], None] = lambda _m: None) -> dict[str, Any]:
    """113:RF-59: los episodios de entrenamiento, validación y calibración del reparto de siempre, para Colab.

    Cada episodio va con su grafo y sus tensiones pasados por ``seudonimo`` (las rutas de objeto de DIgSILENT por el
    seudónimo estable de 113:RF-23, con la sal que no sale) y con su familia cambiada por un seudónimo; la prueba, el
    proyecto y el reparto completo se quedan aquí. Su configuración es la que tomaría el entrenamiento local, sin
    heredar pesos: Colab ajusta desde cero. No usa la GPU.
    """
    destino = Path(destino)
    if destino.exists() and any(destino.iterdir()):
        raise ValueError(f'{destino}: la carpeta para Colab debe estar vacía')
    puertas = puertas or Puertas()
    bloqueo, prep = _preparar_ajuste(bufer, consulta or Consulta(), cfg, puertas, None, log)
    if bloqueo is not None:
        return {'preparado': False, **bloqueo}
    grupos, identidades = prep['grupos'], prep['identidades']
    # La configuración sin la herencia: la del modelo en uso o la de siempre, con la física y el tope de las puertas.
    actual = cargar(bufer)
    base = cfg or (actual.cfg if actual else Entrenamiento())
    base = Entrenamiento(**{**base.__dict__, 'fisica': 'mallado', 'residuo_tope': puertas.residuo_max})
    if base.fichas_sed is None:
        # 082:RF-44: Colab no tiene el perfil de la empresa; si allí se pide csg2, sus rasgos salen de las fichas de aquí.
        from . import rasgos
        base = Entrenamiento(**{**base.__dict__, 'fichas_sed': rasgos.fichas_del_perfil()})
    destino.mkdir(parents=True, exist_ok=True)
    filas = {}
    for parte in PARTICIONES_COLAB:
        n = 0
        with (destino / f'{parte}.jsonl').open('w', encoding='utf-8', newline='\n') as f:
            for m in grupos[parte]:
                e = bufer.leer(identidades[id(m)])        # uno a uno: un búfer grande no cabe entero
                # 082:RF-78: las tensiones de cada fase, con los mismos seudónimos que sus barras, si la lectura las trae.
                por_fase = e.flujo['tensiones'].get('fases')
                fila = seudonimo({'grafo': e.topologia['grafo'], 'tensiones': e.flujo['tensiones']['valores'],
                                  **({'tensiones_fases': por_fase} if por_fase else {})})
                fila.update(id=e.episode_id, familia=seudonimo_familia(m.familia, seudonimo))
                f.write(json.dumps(fila, ensure_ascii=False, sort_keys=True, default=float) + '\n')
                n += 1
        filas[parte] = n
    publicar_duradero(destino / 'cfg.json', json.dumps(base.__dict__, ensure_ascii=False, sort_keys=True))
    resumen = {'schema': SCHEMA_COLAB, 'preparado': True, 'filas': filas,
               'prueba_en_el_equipo': len(grupos['prueba']), 'particiones_ids': prep['particiones_ids']}
    log(f"Gemelo: para Colab {filas['entrenamiento']}/{filas['validacion']}/{filas['calibracion']} episodios "
        f"(entrenamiento/validación/calibración); {len(grupos['prueba'])} de prueba se quedan aquí.")
    return resumen


def seudonimo_familia(familia_: str, seudonimo: Callable[[Any], Any]) -> str:
    """La familia con un seudónimo estable: agrupa igual sin decir de qué proyecto y alimentadores sale (113:RF-59)."""
    clave = seudonimo({'f': f'IntFamilia:{familia_ or "-"}'})['f']
    return clave.split(':', 1)[1]


def leer_paquete_colab(datos: Path | str) -> tuple[dict[str, list[Muestra]], dict[str, list[str]], Entrenamiento]:
    """113:RF-60: las particiones del paquete y su configuración; un paquete con prueba se rechaza antes de entrenar."""
    datos = Path(datos)
    sobrantes = sorted(p.name for p in datos.glob('*.jsonl') if p.stem not in PARTICIONES_COLAB)
    if sobrantes:
        raise ValueError(f'el paquete trae particiones que no salen del equipo: {", ".join(sobrantes)}')
    grupos: dict[str, list[Muestra]] = {}
    ids: dict[str, list[str]] = {}
    cfg = Entrenamiento(**json.loads((datos / 'cfg.json').read_text(encoding='utf-8')))
    de_fila = lambda fila: muestra(fila['grafo'], fila['tensiones'], fila.get('familia') or '')  # noqa: E731
    if cfg.arquitectura == ARQUITECTURA_FASES:
        from . import pinn_fases
        de_fila = pinn_fases.muestra_de_fila                     # 082:RF-78: con las tensiones de cada fase
    for parte in PARTICIONES_COLAB:
        grupos[parte], ids[parte] = [], []
        for fila in _filas_colab(datos, parte):
            grupos[parte].append(de_fila(fila))
            ids[parte].append(fila['id'])
        if not grupos[parte]:
            raise ValueError(f'el paquete no trae episodios de {parte}')
    return grupos, ids, cfg


def _filas_colab(datos: Path, parte: str):
    """Las filas de una partición del paquete de Colab, una a una."""
    with (datos / f'{parte}.jsonl').open(encoding='utf-8') as f:
        for linea in f:
            if linea.strip():
                yield json.loads(linea)


#: 082:RF-38: lo que la GPU grande puede cambiar de la configuración del paquete, además de la semilla y las épocas.
AJUSTES_COLAB = ('lote', 'normalizar_objetivo', 'peso_adaptativo', 'arquitectura', 'muestra')   # 082:RF-63: la muestra


def entrenar_colab(datos: Path | str, salida: Path | str, *, semilla: int | None = None, epocas: int | None = None,
                   log: Callable[[str], None] = lambda _m: None,
                   ajustes: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """113:RF-60: ajusta los miembros en Colab con el código de siempre y deja el candidato en ``salida``.

    Sin prueba, sin registro y sin promover nada: la puerta es la local (``examinar_colab``). El modelo de carga se elige
    con el entrenamiento, como aquí; la calibración conforme se mide para el informe y la vuelve a hacer la puerta.
    ``ajustes`` (082:RF-38) son los de ``AJUSTES_COLAB`` que pide la GPU grande; la normalización y las fichas se
    completan después, con la física y el modelo de carga ya elegidos, y quedan en el ``modelo.json``.
    """
    ajustes = dict(ajustes or {})
    otros = sorted(set(ajustes) - set(AJUSTES_COLAB))
    if otros:
        raise ValueError(f'ajustes de Colab que no existen: {", ".join(otros)}')
    if 'arquitectura' in ajustes and ajustes['arquitectura'] not in ARQUITECTURAS:
        raise ValueError(f"arquitectura de gemelo no soportada: {ajustes['arquitectura']} "
                         f"(se admiten {', '.join(ARQUITECTURAS)})")
    if 'arquitectura' in ajustes:
        from . import pinn_fases
        # 082:RF-78: antes de leer ni entrenar nada, el paquete y la arquitectura pedida tienen que ser de la misma física.
        pinn_fases.comprobar_paquete(Entrenamiento(**json.loads((Path(datos) / 'cfg.json').read_text(
            encoding='utf-8'))).arquitectura, ajustes['arquitectura'])
    torch = _torch()
    grupos, ids, cfg = leer_paquete_colab(datos)
    cambios = {k: v for k, v in (('semilla', semilla), ('epocas', epocas)) if v is not None}
    cfg = Entrenamiento(**{**cfg.__dict__, **cambios, **ajustes})
    if cfg.muestra == 'alimentador':
        # 082:RF-60, RF-63: cada episodio del paquete en sus alimentadores, en la partición de su episodio, antes de
        # elegir el modelo de carga y la normalización, que son de lo que se entrena.
        filas = {id(m): (f['grafo'], f['tensiones']) for parte in PARTICIONES_COLAB
                 for m, f in zip(grupos[parte], _filas_colab(Path(datos), parte), strict=True)}
        bloqueo, grupos, _motivos = _expandir(grupos, lambda m: filas[id(m)], log)
        if bloqueo is not None:
            raise ValueError(bloqueo['motivo'])
    cfg = Entrenamiento(**{**cfg.__dict__,
                           'exponente_carga': elegir_exponente(grupos['entrenamiento'], fisica=cfg.fisica)})
    cfg = completar_configuracion(cfg, grupos['entrenamiento'])
    log(f'Gemelo (Colab): física {cfg.fisica}, modelo de carga S0·|V|^{cfg.exponente_carga:g}')
    estados, curvas, terminos = _ajustar_miembros(grupos, cfg, None, False, log)
    candidato = OraculoPINN(estados, cfg, _dominio(grupos))
    cuantil = calibrar_conforme(candidato, grupos['calibracion'])
    salida = Path(salida)
    salida.mkdir(parents=True, exist_ok=True)
    for i, s in enumerate(estados):
        torch.save(s, salida / f'miembro_{i}.pt')
    meta = {'schema': SCHEMA_COLAB, 'origen': 'colab', 'cfg': cfg.__dict__, 'miembros': len(estados),
            'particiones_ids': ids, 'particiones': {k: len(v) for k, v in ids.items()},
            'validacion': [{'mejor_epoca': min(c, key=lambda x: x[1])[0] if c else None,
                            'epocas': c[-1][0] + 1 if c else None, 'curva': c} for c in curvas],
            'terminos_por_epoca': terminos, 'cuantil_colab': cuantil,
            'dispositivo': torch.cuda.get_device_name(0) if torch.cuda.is_available() else None,
            'torch': torch.__version__}
    publicar_duradero(salida / 'modelo.json', json.dumps(meta, ensure_ascii=False, indent=2, default=float))
    log(f"Gemelo (Colab): candidato con {len(estados)} miembros en {salida}; la puerta es la del equipo.")
    return {k: meta[k] for k in ('origen', 'particiones', 'cuantil_colab', 'dispositivo', 'validacion')}


def examinar_colab(bufer: BuferEpisodios, carpeta: Path | str, *, puertas: Puertas | None = None,
                   dorados: Sequence[str] = (), log: Callable[[str], None] = lambda _m: None,
                   reabrir: Callable[[Path], dict[str, Any]] | None = None, registro=None,
                   publicar_individual: bool = True) -> dict[str, Any]:
    """113:RF-61: la puerta local de una PINN ajustada en Colab, con la prueba del búfer de aquí y sus nombres reales.

    Cada episodio que vio Colab tiene que seguir aquí en la misma partición; el búfer puede haber crecido (los
    episodios nuevos de prueba también miden). Luego, las mismas puertas que un candidato de aquí (045:RF-19).
    """
    torch = _torch()
    carpeta = Path(carpeta)
    # 113:RF-79: «traer» da la carpeta del candidato y el modelo está en su ``modelo``. El 2026-11-29 la puerta, con
    # la carpeta del candidato, solo dijo «FileNotFoundError» sin nombrar el fichero.
    if not (carpeta / 'modelo.json').is_file() and (carpeta / 'modelo' / 'modelo.json').is_file():
        carpeta = carpeta / 'modelo'
    if not (carpeta / 'modelo.json').is_file():
        raise FileNotFoundError(f'{carpeta}: no está el modelo.json de la PINN traída de Colab')
    meta = json.loads((carpeta / 'modelo.json').read_text(encoding='utf-8'))
    if meta.get('schema') != SCHEMA_COLAB:
        raise ValueError(f'{carpeta}: no es una PINN ajustada en Colab ({meta.get("schema")})')
    puertas = puertas or Puertas()
    # 082:RF-73: la prueba de aquí, con los episodios que la arquitectura del candidato sabe calcular.
    bloqueo, prep = _preparar_ajuste(bufer, Consulta(), None, puertas, None, log,
                                     arquitectura=(meta.get('cfg') or {}).get('arquitectura'))
    if bloqueo is not None:
        return bloqueo
    vistos = meta['particiones_ids']
    local = {k: set(v) for k, v in prep['particiones_ids'].items()}
    fallos = []
    for parte in PARTICIONES_COLAB:
        if parte not in vistos:
            fallos.append(f'el candidato no dice qué episodios de {parte} vio')
            continue
        fuera = [i for i in vistos[parte] if i not in local.get(parte, set())]
        en_prueba = [i for i in fuera if i in local['prueba']]
        if en_prueba:
            fallos.append(f'{_cuenta(len(en_prueba), "episodio", "episodios")} de {parte} de Colab son aquí de prueba')
        if len(fuera) > len(en_prueba):
            fallos.append(f'{_cuenta(len(fuera) - len(en_prueba), "episodio", "episodios")} de {parte} de Colab no '
                          f'están aquí en {parte}')
    if fallos:
        log('Gemelo: candidato de Colab rechazado: ' + '; '.join(fallos))
        return {'entrenado': False, 'promovido': False, 'status': 'RECHAZADO', 'fallos': fallos,
                'motivo': '; '.join(fallos)}
    # Las particiones con que se ajustó, y la prueba entera de aquí; los nombres son los reales.
    por_id = {i: m for m, i in zip(prep['muestras'], prep['ids'], strict=True)}
    grupos = {parte: [por_id[i] for i in vistos[parte]] for parte in PARTICIONES_COLAB}
    grupos['prueba'] = list(prep['grupos']['prueba'])
    prep = {**prep, 'grupos': grupos, **_ids_de_particiones(grupos, prep['identidades']), 'origen': 'colab'}
    cfg = Entrenamiento(**meta['cfg'])
    if cfg.muestra == 'alimentador':
        # 082:RF-60: los episodios que vio Colab, cortados aquí igual que allí; el dominio sale de sus alimentadores.
        bloqueo, prep = _por_alimentador(bufer, prep, log)
        if bloqueo is not None:
            return bloqueo
        grupos = prep['grupos']
    conf = {**_configurar(bufer, cfg, puertas, prep, None, log, elegir=False), 'compatible': False}
    estados = [torch.load(carpeta / f'miembro_{i}.pt', weights_only=True) for i in range(int(meta['miembros']))]
    candidato = OraculoPINN(estados, cfg, _dominio(grupos))
    return examinar_candidato(bufer, candidato, prep, conf, curvas=[v['curva'] for v in meta.get('validacion') or []],
                              terminos=meta.get('terminos_por_epoca') or [], puertas=puertas, dorados=dorados,
                              reabrir=reabrir, registro=registro, publicar_individual=publicar_individual, log=log)


def evaluar(bufer: BuferEpisodios, consulta: Consulta | None = None) -> dict[str, Any]:
    """Si el oráculo aprendió: cuánto se apartan de DIgSILENT el modelo promovido y la física
    sola en cada episodio entrenable, y la media por partición (RF-74). Lo que importa es la
    partición de prueba, con familias que el modelo no vio al entrenar (RF-12).

    044:RF-8: las particiones son las que guardó el modelo. Calcularlas de nuevo daba por «prueba» y
    «validación» lo que el modelo con ``sistema`` usó de otro modo, y por validación su calibración.
    """
    muestras, ids = _muestras(bufer, consulta or Consulta())
    actual = cargar(bufer) if muestras else None
    fisica = ModeloMallado(exponente=actual.cfg.exponente_carga if actual else 0.0)
    filas = []
    meta = (_metadatos_en_uso(bufer, actual)
            if actual is not None else {})
    guardadas = meta.get('particiones_ids')
    if guardadas:
        parte_de_id = {i: p for p, lista in guardadas.items() for i in lista}
        parte_de = {id(m): parte_de_id.get(i, 'sin_asignar') for m, i in zip(muestras, ids, strict=True)}
    else:
        parte_de = {id(m): p for p, ms in particionar(muestras).items() for m in ms}     # 027:RF-2
    for m, i in zip(muestras, ids, strict=True):
        fila = {'episodio': i, 'particion': parte_de[id(m)], 'nodos': len(m.ids),
                'mae_fisica': mae(fisica, [m])}
        if actual is not None:
            fila['mae_modelo'] = mae(actual, [m])
        filas.append(fila)
    resumen: dict[str, dict[str, float]] = {}
    for parte in ('entrenamiento', 'validacion', 'calibracion', 'prueba', 'sin_asignar'):
        sel = [f for f in filas if f['particion'] == parte]
        if sel:
            resumen[parte] = {'episodios': len(sel), 'mae_fisica': float(np.mean([f['mae_fisica'] for f in sel]))}
            if actual is not None:
                resumen[parte]['mae_modelo'] = float(np.mean([f['mae_modelo'] for f in sel]))
    return {'modelo': actual.version if actual else None, 'por_particion': resumen, 'episodios': filas,
            'unidades': {'mae_fisica': 'p.u.', 'mae_modelo': 'p.u.'},
            'reparto': 'guardado con el modelo' if guardadas else 'calculado ahora: el modelo no guardó el suyo',
            'politica_hash': (leer_evaluacion(meta) or {}).get('politica_hash')}


def deriva(bufer: BuferEpisodios, nuevos: Sequence[str], puertas: Puertas | None = None) -> bool:
    """El modelo en uso ya no reproduce lo nuevo: error al doble del umbral (RF-43)."""
    puertas = puertas or Puertas()
    actual = cargar(bufer)
    if actual is None:
        return False
    muestras = [m for e in (bufer.leer(i) for i in nuevos) if (m := muestra_de_episodio(e)) is not None]
    error = mae(actual, muestras)
    return error is not None and error > 2 * puertas.mae_v_max


def deriva_por_familia(bufer: BuferEpisodios, *, minimo: int = 10, fraccion: float = 0.2) -> dict[str, Any]:
    """Por familia, los episodios que el modelo en uso no vio y cuántos están fuera de su
    dominio (027:RF-22); propone reentrenar si una familia sale del dominio, trae al menos
    ``minimo`` episodios nuevos o un ``fraccion`` más que los suyos de entrenamiento (RF-23)."""
    muestras, ids = _muestras(bufer, Consulta())
    actual = cargar(bufer)
    vistos: set[str] = set()
    if actual is not None:
        meta = _metadatos_en_uso(bufer, actual)
        vistos = set(meta.get('episodios') or [])
    familias: dict[str, dict[str, int]] = {}
    for m, i in zip(muestras, ids, strict=True):
        f = familias.setdefault(m.familia or '—', {'entrenamiento': 0, 'nuevos': 0, 'fuera_de_dominio': 0})
        if i in vistos:
            f['entrenamiento'] += 1
            continue
        f['nuevos'] += 1
        if actual is not None and actual.fuera_de_dominio(m):
            f['fuera_de_dominio'] += 1
    motivos = []
    for nombre, f in sorted(familias.items()):
        if f['fuera_de_dominio']:
            motivos.append(f"{nombre}: {_cuenta(f['fuera_de_dominio'], 'episodio', 'episodios')} fuera del dominio del modelo")
        elif f['nuevos'] >= minimo:
            motivos.append(f"{nombre}: {f['nuevos']} episodios nuevos")
        elif f['nuevos'] and f['entrenamiento'] and f['nuevos'] >= fraccion * f['entrenamiento']:
            motivos.append(f"{nombre}: {f['nuevos']} nuevos, más del {fraccion:.0%} de sus {f['entrenamiento']}")
    return {'modelo': actual.version if actual else None, 'familias': familias,
            'proponer_reentrenar': bool(motivos), 'motivos': motivos}


def entrenar_si_toca(bufer: BuferEpisodios, *, minimo: int = 10,
                     log: Callable[[str], None] = lambda _m: None, registro=None,
                     publicar_individual: bool = True) -> dict[str, Any]:
    """Reentrena solo cuando hay episodios nuevos que el modelo en uso no vio (RF-39), o
    antes si los nuevos muestran deriva (RF-43)."""
    _muestras_todas, ids = _muestras(bufer, Consulta())
    vistos: set[str] = set()
    raiz = _raiz_modelos(bufer)
    en_uso = _filas_en_uso(raiz)[RANURA_EQUILIBRADA]                    # 082:RF-106: el ciclo local es el equilibrado
    if en_uso is not None:
        version = en_uso['version']
        vistos = set(json.loads((raiz / version / 'modelo.json').read_text(encoding='utf-8'))['episodios'])
    nuevos = [i for i in ids if i not in vistos]
    if not nuevos:
        return {'entrenado': False, 'motivo': 'sin episodios nuevos'}
    if len(nuevos) < minimo and not deriva(bufer, nuevos):
        return {'entrenado': False, 'motivo': f'{_cuenta(len(nuevos), "episodio nuevo", "episodios nuevos")}, se espera a {minimo}'}
    return entrenar(bufer, log=log, registro=registro, publicar_individual=publicar_individual,
                    retirar_peor_que_fisica=publicar_individual)


# ------------------------------------------------------------------ uso del oráculo
def perturbar(grafo: Mapping[str, Any], escenario: Escenario) -> dict:
    """El grafo con la demanda escalada y los tramos del escenario abiertos."""
    nodos = {n: escalar_nodo(d, escenario.factor_carga) for n, d in (grafo.get('nodos') or {}).items()}
    abiertos = set(escenario.tramos_abiertos)
    ramas = [{**r, 'cerrada': r.get('cerrada', True) and not any(
        str(r.get('id', '')).endswith(f'\\{t}.ElmLne') or str(r.get('id')) == t for t in abiertos)}
        for r in grafo.get('ramas') or []]
    return {**grafo, 'nodos': nodos, 'ramas': ramas}


def incertidumbre_de_escenarios(grafo: Mapping[str, Any], bufer: BuferEpisodios | None = None):
    """La función de incertidumbre del modelo en uso para el aprendizaje activo (RF-40), o
    ``None`` si aún no hay modelo."""
    bufer = bufer or BuferEpisodios()
    oraculo = cargar(bufer)
    if oraculo is None or not grafo:
        return None

    def incertidumbre(e: Escenario) -> float:
        p = oraculo.predecir(perturbar(grafo, e))
        # 045:RF-16: fuera de dominio, cuánto se sale; dentro, lo que la guarda tuvo que recortar: las dos son no saber.
        if p['fuera_de_dominio']:
            extra = 1.0 + float(p.get('fraccion_fuera_de_dominio') or 0.0)
        else:
            extra = 1.0 - float(p.get('escala_correccion', 1.0))
        return float(np.mean(p['incertidumbre'])) + extra

    return incertidumbre


def ordenar_candidatos(modelo: Modelo, grafo: Mapping[str, Any], candidatos: Sequence[Mapping[str, Any]],
                       tension_min_pu: float) -> list[dict[str, Any]]:
    """Ordena obras candidatas con el oráculo antes de confirmarlas en DIgSILENT (RF-23,
    RF-35, RF-36): primero las que dejan menos barras bajo la norma, luego la mayor mínima
    y la menor incertidumbre. Ninguna se escribe en el proyecto aquí.

    Un candidato: ``{'codigo', 'nodo', 'q_mvar'}`` (banco) o ``{'codigo', 'rama', 'factor_z'}``
    (cambio de sección o terna: la impedancia de la rama por ese factor).
    """
    out = []
    for c in candidatos:
        g = {**grafo, 'nodos': {n: dict(d) for n, d in (grafo.get('nodos') or {}).items()},
             'ramas': [dict(r) for r in grafo.get('ramas') or []]}
        if c.get('nodo') in g['nodos']:
            nodo = g['nodos'][c['nodo']]
            nodo['q_mvar'] = (nodo.get('q_mvar') or 0) - float(c.get('q_mvar') or 0)
            if 'banco_q_mvar' in nodo:                                    # 045:RF-3: es un banco, no una carga
                nodo['banco_q_mvar'] = float(nodo['banco_q_mvar'] or 0) + float(c.get('q_mvar') or 0)
        for r in g['ramas']:
            if c.get('rama') and r.get('id') == c['rama']:
                r['r_ohm'] = r['r_ohm'] * float(c.get('factor_z') or 1)
                r['x_ohm'] = r['x_ohm'] * float(c.get('factor_z') or 1)
        p = modelo.predecir(g)
        v = np.asarray(p['v'])
        energizados = v > 0
        out.append({**c, 'bajo_norma': int(np.sum(energizados & (v < tension_min_pu))),
                    'v_min': float(v[energizados].min()) if energizados.any() else 0.0,
                    'incertidumbre': float(np.mean(p['incertidumbre'])),
                    'fuera_de_dominio': bool(p['fuera_de_dominio']), 'confirmar_en_pf': True})
    return sorted(out, key=lambda c: (c['fuera_de_dominio'], c['bajo_norma'], -c['v_min'], c['incertidumbre']))

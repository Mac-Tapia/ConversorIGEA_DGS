"""Política con atención del piloto MADRL: GATv2 compartida entre agentes y crítico central (spec 074, T7).

Cada agente puntúa sus obras con la incrustación de la barra donde caen, de modo que la misma política vale para
alimentadores de cualquier tamaño, también los que no vio. El crítico ve toda la red: los agentes cooperan y la
recompensa es común. El aprendizaje es PPO con recorte, sin bibliotecas aparte; MaskablePPO es el control.

No escribe en DIgSILENT ni promueve modelos: lo que elige pasa por la puerta y por la spec 011 (074:RF-6, RF-10).
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np

from .digital_twin.oraculo import ModeloRadial, muestra
from .madrl_obras import EntornoPlano, resultado

#: Rasgos de cada barra: log10 kV, P, Q, fuente, consigna (del oráculo) y la tensión que da la física ahora.
RASGOS = 6


def observacion_grafo(plano: EntornoPlano) -> dict[str, Any]:
    """La red tal como está tras las obras hechas, y dónde cae cada obra posible."""
    g = plano.e.grafo
    m = muestra(g)
    v = np.asarray(ModeloRadial().predecir(g)['v'])
    x = np.concatenate([m.x, v[:, None]], axis=1).astype(np.float32)
    pos = {n: i for i, n in enumerate(m.ids)}
    rama_desde = {str(r['id']): r['desde'] for r in g.get('ramas') or []}
    sitio, tipo = [], []
    for agente, i in plano.todas:
        accion = plano.e.acciones[agente][i - 1]
        nodo = accion.elemento if accion.tipo == 'banco' else rama_desde[accion.elemento]
        sitio.append(pos[nodo])
        tipo.append(0 if accion.tipo == 'banco' else 1)
    hechas = [float(i - 1 in plano.e.hechas[a]) for a, i in plano.todas]
    return {'x': x, 'aristas': m.aristas, 'sitio': np.array(sitio, dtype=np.int64),
            'tipo': np.array(tipo, dtype=np.int64), 'hechas': np.array(hechas, dtype=np.float32),
            'mascara': plano.mascara()}


def crear_politica(ocultas: int = 32, cabezas: int = 2):
    """La red: dos capas GATv2, un actor por obra y un crítico central sobre toda la red."""
    import torch
    from torch import nn
    from torch_geometric.nn import GATv2Conv

    class Politica(nn.Module):
        def __init__(self) -> None:
            super().__init__()
            self.g1 = GATv2Conv(RASGOS, ocultas, heads=cabezas, concat=False)
            self.g2 = GATv2Conv(ocultas, ocultas, heads=cabezas, concat=False)
            self.actor = nn.Sequential(nn.Linear(ocultas + 3, ocultas), nn.Tanh(), nn.Linear(ocultas, 1))
            self.nada = nn.Sequential(nn.Linear(ocultas, ocultas), nn.Tanh(), nn.Linear(ocultas, 1))
            self.critico = nn.Sequential(nn.Linear(2 * ocultas, ocultas), nn.Tanh(), nn.Linear(ocultas, 1))

        def forward(self, o: dict[str, Any]):
            d = next(self.parameters()).device
            x = torch.as_tensor(o['x'], device=d)
            ei = torch.as_tensor(o['aristas'], device=d)
            h = torch.relu(self.g1(x, ei))
            h = torch.relu(self.g2(h, ei))
            red = torch.cat([h.mean(0), h.max(0).values])
            tipo = torch.as_tensor(o['tipo'], device=d).float()
            rasgos = torch.stack([tipo, 1 - tipo, torch.as_tensor(o['hechas'], device=d)], dim=1)
            obras = self.actor(torch.cat([h[torch.as_tensor(o['sitio'], device=d)], rasgos], dim=1)).squeeze(1)
            logits = torch.cat([self.nada(h.mean(0)), obras])
            logits = logits.masked_fill(~torch.as_tensor(o['mascara'], device=d), -1e9)
            return logits, self.critico(red).squeeze(0)

    return Politica()


@dataclass(frozen=True)
class Entrenamiento:
    iteraciones: int = 40
    episodios_por_iteracion: int = 8
    epocas: int = 4
    recorte: float = 0.2
    descuento: float = 0.99
    tasa: float = 3e-3
    semilla: int = 1
    #: 074:RF-16: λ de la ventaja generalizada (GAE); 1, el retorno de Monte Carlo de siempre.
    gae_lambda: float = 1.0
    #: 074:RF-16: norma máxima del gradiente (MAPPO ``max_grad_norm``); 0, sin recortar.
    recorte_gradiente: float = 0.0
    #: 074:RF-17: cada cuántas iteraciones se evalúa sin azar y se guarda la mejor; 0, solo la última.
    evaluar_cada: int = 0
    #: 074:RF-17: evaluaciones seguidas sin mejorar tras las que se para; 0, hasta el techo de iteraciones.
    paciencia: int = 0


def _episodio(plano: EntornoPlano, politica, *, muestrear: bool):
    import torch

    pasos, fin = [], False
    plano.reiniciar()
    while not fin:
        o = observacion_grafo(plano)
        with torch.no_grad():
            logits, valor = politica(o)
        dist = torch.distributions.Categorical(logits=logits)
        accion = int(dist.sample()) if muestrear else int(torch.argmax(logits))
        _obs, recompensa, fin = plano.paso(accion)
        pasos.append({'o': o, 'a': accion, 'logp': float(dist.log_prob(torch.tensor(accion, device=logits.device))),
                      'v': float(valor),
                      'r': float(recompensa)})
    return pasos


def entrenar_ppo(plano: EntornoPlano, cfg: Entrenamiento | None = None, politica=None,
                 dispositivo: str = 'cpu') -> tuple[Any, list[float]]:
    """PPO con recorte, retorno descontado y ventaja contra el crítico central. Devuelve (política, retorno medio)."""
    import torch

    cfg = cfg or Entrenamiento()

    torch.manual_seed(cfg.semilla)
    politica = (politica or crear_politica()).to(dispositivo)
    opt = torch.optim.Adam(politica.parameters(), lr=cfg.tasa)
    curva: list[float] = []
    mejor, sin_mejora = None, 0
    for it in range(cfg.iteraciones):
        lote, retornos_ep = [], []
        for _e in range(cfg.episodios_por_iteracion):
            pasos = _episodio(plano, politica, muestrear=True)
            # 074:RF-16: la ventaja con GAE (Schulman et al., 2016; MAPPO y Stable-Baselines3 usan λ = 0,95); con λ = 1
            # es el retorno de Monte Carlo menos el valor, lo de siempre. El objetivo del crítico es ventaja más valor.
            g, ventaja, valor_siguiente = 0.0, 0.0, 0.0
            for p in reversed(pasos):
                g = p['r'] + cfg.descuento * g
                delta = p['r'] + cfg.descuento * valor_siguiente - p['v']
                ventaja = delta + cfg.descuento * cfg.gae_lambda * ventaja
                p['adv'], p['g'], p['retorno'] = ventaja, ventaja + p['v'], g
                valor_siguiente = p['v']
            retornos_ep.append(pasos[0]['retorno'])
            lote += pasos
        curva.append(float(np.mean(retornos_ep)))
        ventajas = torch.tensor([p['adv'] for p in lote], device=dispositivo)
        if len(lote) > 1:
            ventajas = (ventajas - ventajas.mean()) / (ventajas.std() + 1e-8)
        for _ep in range(cfg.epocas):
            perdida = torch.zeros((), device=dispositivo)
            for p, adv in zip(lote, ventajas, strict=True):
                logits, valor = politica(p['o'])
                dist = torch.distributions.Categorical(logits=logits)
                razon = torch.exp(dist.log_prob(torch.tensor(p['a'], device=dispositivo)) - p['logp'])
                actor = -torch.min(razon * adv, torch.clamp(razon, 1 - cfg.recorte, 1 + cfg.recorte) * adv)
                perdida = perdida + actor + 0.5 * (valor - p['g']) ** 2 - 0.01 * dist.entropy()
            opt.zero_grad()
            (perdida / len(lote)).backward()
            if cfg.recorte_gradiente:
                torch.nn.utils.clip_grad_norm_(politica.parameters(), cfg.recorte_gradiente)
            opt.step()
        # 074:RF-17: un techo de iteraciones no es un objetivo: se evalúa cada tanto, se guarda la mejor y se para cuando
        # deja de mejorar (usuario, 2026-11-29: «si ya convergió no es necesario poner muchos episodios»).
        if cfg.evaluar_cada and ((it + 1) % cfg.evaluar_cada == 0 or it + 1 == cfg.iteraciones):
            r = evaluar_politica(plano, politica)
            clave = (bool(r['en_norma']), -float(r['costo']))
            if mejor is None or clave > mejor[0]:
                mejor = (clave, it + 1, {k: v.detach().cpu().clone() for k, v in politica.state_dict().items()}, r)
                sin_mejora = 0
            else:
                sin_mejora += 1
                if cfg.paciencia and sin_mejora >= cfg.paciencia:
                    break
    if mejor is not None:
        politica.load_state_dict(mejor[2])
        politica.mejor = {'iteracion': mejor[1], 'iteraciones_hechas': len(curva), 'en_norma': mejor[3]['en_norma'],
                          'costo': mejor[3]['costo']}
    return politica, curva


def evaluar_politica(plano: EntornoPlano, politica) -> dict[str, Any]:
    """La política sin azar, una vez: lo que se compara en la puerta (074:RF-6)."""
    pasos = _episodio(plano, politica, muestrear=False)
    return resultado(plano.e, 'gatv2', len(pasos))


def evaluar_en(planos: Sequence[EntornoPlano], politica) -> list[dict[str, Any]]:
    """La misma política en alimentadores que no vio: así se pide a la puerta."""
    return [evaluar_politica(p, politica) for p in planos]

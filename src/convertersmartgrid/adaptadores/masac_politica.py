"""MASAC con CTDE para el agente de obras: un actor compartido y un crítico central por nivel (spec 114, T3).

El usuario pidió el 2026-11-26 que el MADRL de la 074 «se expanda y sea MASAC», con Dec-POMDP y CTDE. Es SAC discreto
multiagente (Christodoulou, 2019, en su forma multiagente de BenchMARL): cada nivel (alimentador, SET, sistema) tiene un
actor que comparten todos sus agentes y que decide solo con su observación, y dos críticos centrales que, al entrenar,
ven además el estado global (114:RF-2). La temperatura de la entropía se ajusta sola hacia una fracción de la máxima de
cada máscara.

BenchMARL no se usa: su 1.5.2 fija ``torchrl<0.12`` y no importa con la TorchRL 0.14.1 que pide torch 2.14.1; la misma
formulación va escrita aquí en PyTorch, que ya está en el ``.venv`` (114:RF-14). Así entrena e infiere sin las
dependencias aparte, y la inferencia va siempre en CPU (requisito no funcional: sin GPU con la política ya entrenada).
Entrenar en Colab va en CUDA (114:RF-25): las redes y los lotes van a la GPU; el entorno, en la CPU, como siempre.

No escribe en DIgSILENT ni en la red: propone sobre el entorno de ``masac_entorno``, que trabaja sobre copias.
"""
from __future__ import annotations

import json
import math
import random
from collections import deque
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import numpy as np

from .madrl_obras import ORDEN_LAGRANGE
from .masac_entorno import NADA, EntornoAgente, jugar

#: 090:RF-27: el nombre del agente y de su método, como los de ``madrl_politica`` para MAPPO-GAT: el catálogo generado
#: y el C4 nombran cada agente MADRL por estas dos constantes, no por una lista escrita a mano.
FAMILIA = 'masac'
NOMBRE_METODO = 'MASAC con CTDE'

#: Lo que dice cada modelo guardado de cómo se entrenó (114:RF-14).
IMPLEMENTACION = 'masac_pytorch_propio (formulación de BenchMARL; BenchMARL 1.5.2 no admite torchrl 0.14.1), v2'


@dataclass(frozen=True)
class ConfigMASAC:
    episodios: int = 150
    lote: int = 64
    descuento: float = 0.9
    tasa_actor: float = 3e-3
    tasa_critico: float = 3e-3
    tasa_alfa: float = 3e-3
    tau: float = 0.05
    #: Fracción de la entropía máxima de cada máscara a la que tiende la temperatura.
    entropia_objetivo: float = 0.3
    #: 114:RF-172: la temperatura con que empieza. La recompensa va dividida por el presupuesto: dejar la red fuera de
    #: norma cuesta de 1 a 2 en todo el episodio. Con 1, cada paso de más daba hasta 1,3 por su entropía y el agente
    #: aprendía a alargar el episodio sin arreglar nada; 0,02 por 13 pasos y 1,5 de entropía es 0,4.
    alfa_inicial: float = 0.02
    ocultas: int = 64
    #: 114:RF-65: 10⁵ transiciones. Con los pocos pasos de cada episodio, una de 10⁶ no se llena nunca y guarda hasta el
    #: final las del azar del principio (corridas bdb72a42 y b3f3d3aa de Colab, 2026-12-03, con la curva casi plana).
    memoria: int = 100000
    actualizaciones_por_paso: int = 4
    #: 114:RF-180: cada cuántos pasos del entorno se actualiza. En las obras cada paso es un flujo de carga y es lo caro;
    #: en la operación un paso dura 3 ms y una actualización 30, así que se aprende con pocas y de lote grande.
    pasos_por_actualizacion: int = 1
    inicio: int = 64
    #: 114:RF-180: actualizaciones con solo las transiciones previas antes de explorar: los críticos aprenden su valor y
    #: el actor las imita. Sin esto el actor seguía a un crítico al azar y olvidaba los casos poco frecuentes.
    calentamiento: int = 0
    #: 114:RF-180: la parte de cada lote que sale siempre de las transiciones previas (Ball et al., 2023: la mitad), y
    #: cuánto pesa imitarlas mientras explora, solo donde el crítico las ve mejores que el actor (Nair et al., 2018). Sin
    #: esto, al empezar a explorar el retorno caía de 0,62 a −6 en una de las semillas (2026-12-30).
    parte_previas: float = 0.0
    peso_imitacion: float = 0.0
    semilla: int = 1
    #: 114:RF-30: cada cuántos episodios se evalúa la política sin azar y se guarda la mejor; 0, solo la última.
    evaluar_cada: int = 0
    #: 114:RF-31: norma máxima del gradiente de cada red (BenchMARL ``clip_grad_val: 5``); 0, sin recortar.
    recorte_gradiente: float = 0.0
    #: 114:RF-32: evaluaciones seguidas sin mejorar tras las que se para; 0, hasta el techo de episodios.
    paciencia: int = 0
    #: 114:RF-37: lo que tiene que mejorar una evaluación (retorno en norma, o violación fuera de ella) para contar como
    #: mejora; con 0, cualquier décima reiniciaba la paciencia y la corrida del 2026-12-01 no paraba.
    mejora_minima: float = 0.0
    #: 114:RF-63: la recompensa que aprenden los críticos, dividida por el presupuesto de obras del episodio. Sin escalar
    #: las tres semillas de Pisco acabaron en −16 000, −465 831 y −16 000 (2026-12-01), y el crítico no se asentaba.
    escalar_recompensa: bool = True


def _torch():
    import torch

    return torch


def _redes(tam_obs: int, tam_estado: int, n_acciones: int, ocultas: int, alfa: float = 1.0):
    torch = _torch()
    from torch import nn

    class Escala(nn.Module):
        """114:RF-170: ``signo·log(1+|x|)`` de cada entrada. El costo de una terna entraba como 909 y una tensión fuera de
        norma se distingue en 0,02: la red solo veía los costos y la entropía caía a 0 en tres episodios."""

        def forward(self, x):
            return torch.sign(x) * torch.log1p(torch.abs(x))

    def mlp(entrada: int, *, norma: bool = False):
        # 114:RF-170: con LayerNorm en los críticos (Ball et al., 2023, arXiv 2302.02948) no extrapolan valores que
        # ningún retorno da; la última capa empieza casi en cero: la primera política es la uniforme.
        def capa(a: int, b: int):
            return [nn.Linear(a, b), *([nn.LayerNorm(b)] if norma else []), nn.ReLU()]

        ultima = nn.Linear(ocultas, n_acciones)
        with torch.no_grad():
            ultima.weight.mul_(0.01)
            ultima.bias.zero_()
        return nn.Sequential(Escala(), *capa(entrada, ocultas), *capa(ocultas, ocultas), ultima)

    class Nivel(nn.Module):
        """Actor local (solo su observación) y dos críticos centrales (estado global + su observación)."""

        def __init__(self) -> None:
            super().__init__()
            self.actor = mlp(tam_obs)
            entrada = tam_estado + tam_obs
            self.q1, self.q2 = mlp(entrada, norma=True), mlp(entrada, norma=True)
            self.q1_obj, self.q2_obj = mlp(entrada, norma=True), mlp(entrada, norma=True)
            self.q1_obj.load_state_dict(self.q1.state_dict())
            self.q2_obj.load_state_dict(self.q2.state_dict())
            self.log_alfa = nn.Parameter(torch.full((), math.log(alfa)))

        def logits(self, obs, mascara):
            return self.actor(obs).masked_fill(~mascara, -1e9)

    return Nivel()


class MASAC:
    """Los tres niveles con sus redes; ``actuar`` es la inferencia local, en CPU."""

    def __init__(self, dims: Mapping[str, tuple[int, int]], tam_estado: int, cfg: ConfigMASAC | None = None,
                 dispositivo: str = 'cpu') -> None:
        torch = _torch()
        self.cfg = cfg or ConfigMASAC()
        self.dims = {n: tuple(d) for n, d in dims.items()}
        self.tam_estado = tam_estado
        self.dispositivo = torch.device(dispositivo)
        torch.manual_seed(self.cfg.semilla)
        self.niveles = {n: _redes(o, tam_estado, a, self.cfg.ocultas, self.cfg.alfa_inicial).to(self.dispositivo)
                        for n, (o, a) in self.dims.items()}
        self.opt_actor = {n: torch.optim.Adam(r.actor.parameters(), lr=self.cfg.tasa_actor) for n, r in self.niveles.items()}
        self.opt_critico = {n: torch.optim.Adam([*r.q1.parameters(), *r.q2.parameters()], lr=self.cfg.tasa_critico)
                            for n, r in self.niveles.items()}
        self.opt_alfa = {n: torch.optim.Adam([r.log_alfa], lr=self.cfg.tasa_alfa) for n, r in self.niveles.items()}

    @classmethod
    def para(cls, entorno: EntornoAgente, cfg: ConfigMASAC | None = None, dispositivo: str = 'cpu') -> MASAC:
        return cls(entorno.dimensiones(), entorno.tam_estado, cfg, dispositivo)

    def actuar(self, nivel: str, obs: np.ndarray, mascara: np.ndarray, *, deterministico: bool,
               rng: np.random.Generator | None = None) -> int:
        """La acción de un agente con solo su observación: así decide en producción (114:RF-2)."""
        torch = _torch()
        d = self.dispositivo
        with torch.no_grad():
            logits = self.niveles[nivel].logits(torch.as_tensor(obs, dtype=torch.float32, device=d)[None],
                                                torch.as_tensor(np.asarray(mascara, dtype=bool), device=d)[None])[0].cpu()
        if deterministico:
            return int(torch.argmax(logits))
        p = torch.softmax(logits, 0).numpy().astype(float)
        p /= p.sum()
        return int((rng or np.random.default_rng()).choice(len(p), p=p))

    def explicar(self, nivel: str, obs: np.ndarray, mascara: np.ndarray, estado: np.ndarray) -> list[dict[str, float]]:
        """Por qué elige: la probabilidad del actor y el valor del crítico de cada acción permitida, de mejor a peor."""
        torch = _torch()
        r, d = self.niveles[nivel], self.dispositivo
        o = torch.as_tensor(obs, dtype=torch.float32, device=d)[None]
        m = torch.as_tensor(np.asarray(mascara, dtype=bool), device=d)[None]
        x = torch.cat([torch.as_tensor(estado, dtype=torch.float32, device=d)[None], o], 1)
        with torch.no_grad():
            prob = torch.softmax(r.logits(o, m), 1)[0].cpu()
            q = torch.min(r.q1(x), r.q2(x))[0].cpu()
        filas = [{'accion': int(i), 'probabilidad': float(prob[i]), 'valor': float(q[i])}
                 for i in np.flatnonzero(np.asarray(mascara))]
        return sorted(filas, key=lambda f: (-f['probabilidad'], f['accion']))

    def actualizar(self, nivel: str, lote: Sequence[Mapping[str, Any]], *, imitar: bool = False) -> dict[str, float]:
        """Un paso de SAC discreto en un nivel: críticos con el objetivo blando, actor y temperatura. Con ``imitar``, el
        actor aprende la acción del lote en lugar de seguir al crítico, y la temperatura no cambia."""
        torch = _torch()
        import torch.nn.functional as F

        r, cfg = self.niveles[nivel], self.cfg

        d = self.dispositivo

        def tensor(clave, dtype=torch.float32):
            return torch.as_tensor(np.stack([t[clave] for t in lote]), dtype=dtype, device=d)

        o, m, s = tensor('obs'), tensor('mascara', torch.bool), tensor('estado')
        o2, m2, s2 = tensor('obs2'), tensor('mascara2', torch.bool), tensor('estado2')
        a = torch.as_tensor([t['accion'] for t in lote], dtype=torch.long, device=d)
        rec = torch.as_tensor([t['recompensa'] for t in lote], dtype=torch.float32, device=d)
        fin = torch.as_tensor([float(t['fin']) for t in lote], dtype=torch.float32, device=d)
        # 114:RF-171: los pasos que van de esta decisión a la siguiente del mismo agente.
        gamma = torch.as_tensor([cfg.descuento ** int(t.get('pasos', 1)) for t in lote], dtype=torch.float32, device=d)
        alfa = r.log_alfa.exp().detach()

        with torch.no_grad():
            logp2 = F.log_softmax(r.logits(o2, m2), 1)
            p2 = logp2.exp()
            x2 = torch.cat([s2, o2], 1)
            q_obj = torch.min(r.q1_obj(x2), r.q2_obj(x2))
            # Las acciones fuera de la máscara tienen probabilidad cero: no suman ni su valor ni su entropía.
            v2 = (p2 * (q_obj - alfa * logp2.masked_fill(~m2, 0.0))).masked_fill(~m2, 0.0).sum(1)
            y = rec + gamma * (1 - fin) * v2
        x = torch.cat([s, o], 1)
        q1 = r.q1(x).gather(1, a[:, None])[:, 0]
        q2 = r.q2(x).gather(1, a[:, None])[:, 0]
        perdida_q = F.mse_loss(q1, y) + F.mse_loss(q2, y)
        self.opt_critico[nivel].zero_grad()
        perdida_q.backward()
        if self.cfg.recorte_gradiente:
            torch.nn.utils.clip_grad_norm_([*r.q1.parameters(), *r.q2.parameters()], self.cfg.recorte_gradiente)
        self.opt_critico[nivel].step()

        logp = F.log_softmax(r.logits(o, m), 1)
        p = logp.exp()
        with torch.no_grad():
            q = torch.min(r.q1(x), r.q2(x))
        logp0 = logp.masked_fill(~m, 0.0)
        perdida_pi = (F.nll_loss(logp, a) if imitar else
                      (p * (alfa * logp0 - q)).masked_fill(~m, 0.0).sum(1).mean())
        if cfg.peso_imitacion and not imitar:
            previa = torch.as_tensor([bool(t.get('previa')) for t in lote], device=d)
            with torch.no_grad():
                mejor = q.gather(1, a[:, None])[:, 0] >= (p * q).masked_fill(~m, 0.0).sum(1)
            perdida_pi = perdida_pi + cfg.peso_imitacion * (
                F.nll_loss(logp, a, reduction='none') * (previa & mejor)).mean()
        self.opt_actor[nivel].zero_grad()
        perdida_pi.backward()
        if self.cfg.recorte_gradiente:
            torch.nn.utils.clip_grad_norm_(r.actor.parameters(), self.cfg.recorte_gradiente)
        self.opt_actor[nivel].step()

        validas = m.sum(1).float()
        objetivo = cfg.entropia_objetivo * torch.log(validas.clamp(min=1.0))
        menos_entropia = (p * logp0).masked_fill(~m, 0.0).sum(1).detach()
        if not imitar:
            perdida_alfa = -(r.log_alfa * (menos_entropia + objetivo)).mean()
            self.opt_alfa[nivel].zero_grad()
            perdida_alfa.backward()
            self.opt_alfa[nivel].step()

        with torch.no_grad():
            for red, obj in ((r.q1, r.q1_obj), (r.q2, r.q2_obj)):
                for w, w_obj in zip(red.parameters(), obj.parameters(), strict=True):
                    w_obj.mul_(1 - cfg.tau).add_(cfg.tau * w)
        return {'critico': perdida_q.item(), 'actor': perdida_pi.item(), 'alfa': alfa.item(),
                'entropia': float(-menos_entropia.mean())}

    def estado(self) -> dict[str, Any]:
        return {n: {k: v.detach().cpu() for k, v in r.state_dict().items()} for n, r in self.niveles.items()}


def clave_politica(r: Mapping[str, Any]) -> tuple[float, float, float]:
    """114:RF-37: la que deja la red en norma con más retorno; fuera de norma, la que menos incumple y luego la más barata.

    La clave anterior, ``(en norma, −costo, retorno)``, prefería fuera de norma la más barata: en la red real del
    2026-12-01, «no hacer nada» (costo 0, retorno −2 871) ganaba a un banco que corregía la máxima (−1 915).
    """
    if r.get('en_norma'):
        return (1.0, float(r['retorno']), 0.0)
    return (0.0, -float(r.get('violacion') or 0.0), -float(r.get('costo') or 0.0))


def mejora_sobre(nueva: Mapping[str, Any], mejor: Mapping[str, Any], *, minima: float) -> bool:
    """114:RF-37: si ``nueva`` mejora a ``mejor`` en más que ``minima`` (pasar a cumplir siempre mejora)."""
    a, b = clave_politica(nueva), clave_politica(mejor)
    if a[0] != b[0]:
        return a[0] > b[0]
    if a[1] > b[1] + minima:
        return True
    return abs(a[1] - b[1]) <= minima and a[2] > b[2] + minima


def transiciones(ep, entorno: EntornoAgente, escala: float = 1.0, descuento: float = 0.99) -> list[tuple[str, dict[str, Any]]]:
    """Lo jugado en un episodio, por agente: lo que guarda la memoria y lo que va al registro de experiencia.

    114:RF-38: sin las de un agente que solo podía elegir «nada»: en la red real del 2026-12-01 eran cerca del 90 % y el
    crítico apenas veía a los dos alimentadores que importaban. 114:RF-63: la recompensa, dividida por ``escala``.

    114:RF-171: cada transición va de una decisión del agente a su siguiente decisión, o al final del episodio, con lo
    ganado entre las dos descontado (semi-Markov). Al dejar fuera los pasos sin elección, el crítico tomaba el valor de
    un estado en que nunca aprendía: el alimentador ya arreglado, que solo puede «nada» hasta que acaben los demás.

    114:RF-173: la recompensa es la que pone el agente (sus obras y la penalidad de su zona), no la del equipo.
    """
    def ganado(paso, agente: str) -> float:
        return float(paso.get('info', {}).get(agente, {}).get('propia', paso['recompensa']))

    salida = []
    for t, paso in enumerate(ep.pasos):
        for agente, accion in paso['acciones'].items():
            o = paso['obs'][agente]
            if int(np.asarray(o['action_mask']).sum()) <= 1 or not o['action_mask'][accion]:
                continue        # sin elección, o una demostración que espera cuando «nada» ya no se ofrece (RF-176)
            recompensa, u = ganado(paso, agente), t
            while not ep.pasos[u]['fin'] and u + 1 < len(ep.pasos) and agente in ep.pasos[u + 1]['acciones'] and int(
                    np.asarray(ep.pasos[u + 1]['obs'][agente]['action_mask']).sum()) <= 1:
                u += 1
                recompensa += descuento ** (u - t) * ganado(ep.pasos[u], agente)
            hasta = ep.pasos[u]
            o2 = hasta['siguiente'][agente]
            salida.append((entorno.estructura[agente].nivel, {
                'obs': o['observation'], 'mascara': o['action_mask'].astype(bool), 'accion': int(accion),
                'recompensa': recompensa / escala, 'pasos': u - t + 1, 'obs2': o2['observation'],
                'mascara2': o2['action_mask'].astype(bool),
                'estado': paso['estado'], 'estado2': hasta['siguiente_estado'], 'fin': bool(hasta['fin'])}))
    return salida


#: 114:RF-66: las columnas de ``metricas.csv``, una fila por episodio; las pérdidas, α y la entropía son la media de
#: las actualizaciones del episodio en todos los niveles (vacías si aún no se actualiza).
COLUMNAS_METRICAS = ('episodio', 'retorno', 'retorno_escalado', 'en_norma', 'transiciones', 'actualizaciones',
                     'perdida_critico', 'perdida_actor', 'alfa', 'entropia',
                     *(f'lagrange_{k}' for k in ORDEN_LAGRANGE))


def comprobar_compatibles(entornos: Sequence[EntornoAgente]) -> None:
    """114:RF-123: un mismo MASAC solo entrena en redes con la misma observación y acciones por nivel y el mismo estado
    global (los fija ``ParametrosAgente``, no el tamaño de la red, RF-13); si no, error con la red que no encaja."""
    base = (entornos[0].dimensiones(), entornos[0].tam_estado)
    for i, e in enumerate(entornos[1:], 1):
        if (e.dimensiones(), e.tam_estado) != base:
            raise ValueError(f'la red {i + 1} tiene otras dimensiones que la primera ({e.dimensiones()} frente a '
                             f'{base[0]}): sus parámetros no son compatibles')


def entrenar_masac(entorno: EntornoAgente, cfg: ConfigMASAC | None = None,
                   al_episodio: Callable[[int, int], None] | None = None,
                   dispositivo: str = 'cpu', metricas: Path | None = None, *,
                   entornos: Sequence[EntornoAgente] = (),
                   previas: Sequence[tuple[str, Mapping[str, Any]]] = (),
                   agente: MASAC | None = None,
                   evaluar: Callable[[MASAC], Mapping[str, Any]] | None = None) -> tuple[MASAC, list[float]]:
    """Entrena sobre el entorno; devuelve la política y el retorno de cada episodio, sin escalar.

    ``al_episodio(hechos, total)`` tras cada episodio: la web avanza su barra y cancela entre episodios. Las redes van
    en ``dispositivo``: la CPU en el equipo y en la web, CUDA en Colab (114:RF-25); el entorno, siempre en la CPU.
    ``metricas``: el CSV de 114:RF-66, que en las corridas de Colab del 2026-12-03 faltaba para saber por qué no aprendía.

    114:RF-123: con ``entornos`` (las redes de los demás sistemas del paquete), cada episodio juega una red elegida con la
    semilla y la mejor política es la que deja todas en norma. 114:RF-56 (auditoría del 2026-12-08): ``previas`` son
    transiciones que entran en la memoria antes del primer episodio (las de la escalera,
    :func:`transiciones_de_demostraciones`). ``agente``, uno ya preentrenado (:func:`preentrenar_coordinador_masac`).
    114:RF-180: ``evaluar`` mide la política en lugar de jugar una vez cada red: el agente de operación se mide en muchos
    casos sorteados, porque uno solo no dice nada.
    """
    from .madrl_politica import RegistroMetricas
    from .sistemas_paquete import EleccionDeRed

    torch = _torch()
    cfg = cfg or ConfigMASAC()
    random.seed(cfg.semilla)
    np.random.seed(cfg.semilla)
    torch.manual_seed(cfg.semilla)
    todos = [entorno, *[e for e in entornos if e is not entorno]]
    comprobar_compatibles(todos)
    eleccion = EleccionDeRed(len(todos), cfg.semilla)
    agente = agente or MASAC.para(entorno, cfg, dispositivo)
    rng = np.random.default_rng(cfg.semilla)
    memoria = {n: deque(maxlen=cfg.memoria) for n in agente.dims}      # 114:RF-180: los niveles de su entorno
    de_previas: dict[str, list[Mapping[str, Any]]] = {n: [] for n in agente.dims}
    for nivel, t in previas:
        memoria[nivel].append(t)
        de_previas[nivel].append({**t, 'previa': True})

    def lote_de(nivel: str) -> list[Mapping[str, Any]]:
        mem, fijas = memoria[nivel], de_previas[nivel]
        n = min(cfg.lote, len(mem))
        k = round(n * cfg.parte_previas) if fijas else 0
        return [*(mem[i] for i in rng.integers(0, len(mem), n - k)), *(fijas[i] for i in rng.integers(0, len(fijas), k))]

    for _ in range(cfg.calentamiento):
        for nivel, mem in memoria.items():
            if mem:
                agente.actualizar(nivel, lote_de(nivel), imitar=True)
    registro = RegistroMetricas(metricas, COLUMNAS_METRICAS)
    curva: list[float] = []
    mejor: tuple | None = None
    sin_mejora = actualizaciones = pendientes_de_actualizar = 0
    for ep_i in range(cfg.episodios):
        entorno = todos[eleccion.siguiente()]
        ep = jugar(entorno, lambda a, o, m, e=entorno: agente.actuar(e.estructura[a].nivel, o, m, deterministico=False,
                                                                     rng=rng),
                   semilla=cfg.semilla + ep_i)
        curva.append(float(sum(p['recompensa'] for p in ep.pasos)))
        if al_episodio is not None:
            al_episodio(ep_i + 1, cfg.episodios)
        # 114:RF-63: el presupuesto de obras del episodio (cambia con el escenario sorteado).
        escala = float(entorno.presupuesto) if cfg.escalar_recompensa else 1.0
        nuevas = transiciones(ep, entorno, escala, cfg.descuento)
        for nivel, t in nuevas:
            memoria[nivel].append(t)
        hechas: list[dict[str, float]] = []
        pendientes_de_actualizar += len(ep.pasos)
        tandas, pendientes_de_actualizar = divmod(pendientes_de_actualizar, cfg.pasos_por_actualizacion)
        for _ in range(cfg.actualizaciones_por_paso * tandas):
            for nivel, mem in memoria.items():
                if len(mem) >= max(cfg.inicio, 1):          # 114:RF-38: antes, el menor de inicio y el lote
                    hechas.append(agente.actualizar(nivel, lote_de(nivel)))
        actualizaciones += len(hechas)
        registro.escribir({'episodio': ep_i + 1, 'retorno': curva[-1], 'retorno_escalado': curva[-1] / escala,
                           'en_norma': int(bool(ep.resultado.get('en_norma'))), 'transiciones': len(nuevas),
                           'actualizaciones': len(hechas),
                           **{c: float(np.mean([h[k] for h in hechas])) if hechas else ''
                              for c, k in (('perdida_critico', 'critico'), ('perdida_actor', 'actor'), ('alfa', 'alfa'),
                                           ('entropia', 'entropia'))},
                           **{f'lagrange_{k}': entorno.lagrange.multiplicadores.get(k, 0.0) for k in ORDEN_LAGRANGE}})
        # 114:RF-30: la política del último episodio no es la mejor: con 1000 episodios en Colab puede oscilar. Se
        # evalúa sin azar cada tanto y se queda la que deja la red en norma con menos obras y más retorno.
        if cfg.evaluar_cada and ((ep_i + 1) % cfg.evaluar_cada == 0 or ep_i + 1 == cfg.episodios):
            r = evaluar(agente) if evaluar is not None else evaluar_en_todos(todos, agente)
            if mejor is None or mejora_sobre(r, mejor[3], minima=cfg.mejora_minima):     # 114:RF-37
                mejor = (clave_politica(r), ep_i + 1, agente.estado(), r)
                sin_mejora = 0
            elif actualizaciones:
                # 114:RF-165: solo cuentan las evaluaciones de una política que ya aprende. Con ``inicio`` en 1000 y seis
                # decisiones por episodio, la paciencia se gastaba antes de las primeras actualizaciones.
                sin_mejora += 1
                # 114:RF-32: ya convergió: seguir hasta el techo solo gasta la GPU (usuario, 2026-11-29).
                if cfg.paciencia and sin_mejora >= cfg.paciencia:
                    break
    if mejor is not None:
        for n, red in agente.niveles.items():
            red.load_state_dict(mejor[2][n])
        agente.mejor = {'episodio': mejor[1], 'episodios_hechos': len(curva),
                        **{k: mejor[3][k] for k in ('en_norma', 'costo', 'retorno') if k in mejor[3]}}
    agente.episodios_por_red = list(eleccion.veces)
    agente.actualizaciones = actualizaciones
    return agente, curva


def evaluar_en_todos(entornos: Sequence[EntornoAgente], agente: MASAC) -> dict[str, Any]:
    """114:RF-30 con varias redes (RF-123): en norma si deja todas en norma; retorno, costo y violación sumados."""
    if len(entornos) == 1:
        return evaluar_masac(entornos[0], agente)
    rs = [evaluar_masac(e, agente) for e in entornos]
    return {'en_norma': all(bool(r.get('en_norma')) for r in rs),
            **{k: float(sum(float(r.get(k) or 0.0) for r in rs)) for k in ('retorno', 'costo', 'violacion')},
            'redes': rs}


def transiciones_de_demostraciones(entorno: EntornoAgente, demostraciones: Sequence[Sequence[tuple[str, str]]], *,
                                   escalar: bool = True, descuento: float = 0.99) -> tuple[list[tuple[str, dict[str, Any]]], dict[str, int]]:
    """114:RF-56 en MASAC (auditoría del 2026-12-08): las obras que eligió la escalera y midió DIgSILENT
    (``madrl_politica.demostraciones_de``), jugadas en el entorno como acciones de sus alimentadores, dan transiciones
    para la memoria de SAC antes de explorar. Hasta hoy MASAC empezaba con la memoria vacía y el paquete no le llevaba
    los episodios. Una obra que el entorno no ofrece en ningún momento (no está en los huecos o la máscara no la deja) no
    se juega y se cuenta en ``fuera``."""
    from .madrl_politica import obra_casa_con

    salida: list[tuple[str, dict[str, Any]]] = []
    cuenta = {'demostraciones': 0, 'jugadas': 0, 'fuera': 0, 'transiciones': 0}
    # Jugar las demostraciones no debe mover los multiplicadores con que luego explora (como la imitación de MAPPO).
    multiplicadores = dict(entorno.lagrange.multiplicadores)
    for demo in demostraciones:
        cuenta['demostraciones'] += 1
        pendientes = [tuple(o) for o in demo]
        hechas = [0]

        def elegir(a: str, _o, m, pendientes=pendientes, hechas=hechas) -> int:
            if entorno.estructura[a].nivel != 'alimentador':
                return NADA
            for j, obra in enumerate(pendientes):
                for i, x in enumerate(entorno.huecos[a]):
                    # 114:RF-148: la terna o la sección casan por un tramo de su camino, como en MAPPO-GAT.
                    if x is not None and m[i] and obra_casa_con(obra, x.tipo, x.elemento, getattr(x, 'ramas', ())):
                        pendientes.pop(j)
                        hechas[0] += 1
                        return i
            return NADA

        ep = jugar(entorno, elegir, semilla=1)
        cuenta['fuera'] += len(pendientes)
        if hechas[0]:
            cuenta['jugadas'] += 1
            nuevas = transiciones(ep, entorno, float(entorno.presupuesto) if escalar else 1.0, descuento)
            salida += nuevas
            cuenta['transiciones'] += len(nuevas)
    entorno.lagrange.multiplicadores = multiplicadores
    return salida, cuenta


def preentrenar_coordinador_masac(agente: MASAC, entornos: Sequence[EntornoAgente], reparto: Mapping[str, float], *,
                                  epocas: int = 30, semilla: int = 1) -> dict[str, Any]:
    """114:RF-124 en MASAC: el actor de los alimentadores acerca, en el estado inicial de cada red, la probabilidad que da
    a cada tipo de obra (banco, sección, terna, regulador) al reparto de las carteras de PIDE, entre los tipos que su
    máscara deja. Es la clase de obra, no el elemento: los alimentadores de las carteras son de otras empresas."""
    torch = _torch()
    import torch.nn.functional as F

    red, d = agente.niveles['alimentador'], agente.dispositivo
    casos = []
    for e in entornos:
        obs, _info = e.reset(seed=semilla)
        for a in e.agents:
            if e.estructura[a].nivel != 'alimentador':
                continue
            m = np.asarray(obs[a]['action_mask'], dtype=bool)
            indices: dict[str, list[int]] = {}
            for i, x in enumerate(e.huecos[a]):
                if x is not None and x.tipo in reparto and m[i]:
                    indices.setdefault(x.tipo, []).append(i)
            total = sum(reparto[t] for t in indices)
            if total > 0:
                casos.append((obs[a]['observation'], m, [(ks, reparto[t] / total) for t, ks in indices.items()]))
    perdidas: list[float] = []
    if casos:
        o = torch.as_tensor(np.stack([c[0] for c in casos]), dtype=torch.float32, device=d)
        m = torch.as_tensor(np.stack([c[1] for c in casos]), device=d)
        for _ in range(epocas):
            logp = F.log_softmax(red.logits(o, m), 1)
            perdida = torch.zeros((), device=d)
            for j, (_o, _m, objetivo) in enumerate(casos):
                for ks, peso in objetivo:
                    perdida = perdida - peso * torch.logsumexp(logp[j, ks], 0)
            perdida = perdida / len(casos)
            agente.opt_actor['alimentador'].zero_grad()
            perdida.backward()
            agente.opt_actor['alimentador'].step()
            perdidas.append(perdida.item())
    return {'reparto': dict(reparto), 'agentes': len(casos),
            'perdida_inicial': perdidas[0] if perdidas else None, 'perdida_final': perdidas[-1] if perdidas else None}


def evaluar_masac(entorno: EntornoAgente, agente: MASAC) -> dict[str, Any]:
    """La política sin azar, una vez: lo que se compara con el azar, la escalera, NSGA-II y la PPO de la 074."""
    ep = jugar(entorno, lambda a, o, m: agente.actuar(entorno.estructura[a].nivel, o, m, deterministico=True))
    return {**entorno.resultado(FAMILIA), 'retorno': float(sum(p['recompensa'] for p in ep.pasos))}


def evaluar_azar(entorno: EntornoAgente, episodios: int, semilla: int) -> dict[str, Any]:
    """La referencia más baja: cada agente elige al azar entre lo que su máscara permite."""
    rng = np.random.default_rng(semilla)
    retornos, en_norma, costos = [], [], []
    for i in range(episodios):
        ep = jugar(entorno, lambda _a, _o, m: int(rng.choice(np.flatnonzero(m))), semilla=semilla + i)
        retornos.append(float(sum(p['recompensa'] for p in ep.pasos)))
        en_norma.append(bool(ep.resultado['en_norma']))
        costos.append(float(ep.resultado['costo']))
    return {'control': 'azar', 'episodios': episodios, 'retorno': float(np.mean(retornos)),
            'retorno_mejor': float(np.max(retornos)), 'en_norma': float(np.mean(en_norma)), 'costo': float(np.mean(costos))}


def guardar_masac(carpeta: Path, agente: MASAC, **extra) -> dict[str, Any]:
    """Pesos y manifiesto: dimensiones, configuración y cómo se entrenó (114:RF-14)."""
    torch = _torch()
    carpeta.mkdir(parents=True, exist_ok=True)
    torch.save(agente.estado(), carpeta / 'masac.pt')
    from ..dominio import reglas_conversor

    # 114:RF-113: la huella del registro de reglas con que aprendió; al volver de Colab, con otra no se usa.
    manifiesto = {'politica': FAMILIA, 'implementacion': IMPLEMENTACION, 'dims': {n: list(d) for n, d in agente.dims.items()},
                  'tam_estado': agente.tam_estado, 'config': asdict(agente.cfg),
                  'dispositivo_entrenamiento': agente.dispositivo.type, 'reglas': reglas_conversor.huella(), **extra}
    from ..dominio.util import write_json_atomic

    write_json_atomic(carpeta / 'modelo.json', manifiesto)          # 001:RF-5
    return manifiesto


def cargar_masac(carpeta: Path) -> MASAC:
    """La política guardada, siempre en CPU: la inferencia no pide GPU."""
    torch = _torch()
    manifiesto = json.loads((carpeta / 'modelo.json').read_text(encoding='utf-8'))
    if manifiesto.get('implementacion') not in (None, IMPLEMENTACION):
        raise ValueError(f"La política se entrenó con otra implementación ({manifiesto['implementacion']}): "
                         'vuelva a entrenarla.')                      # 114:RF-170: otras redes, otros pesos
    agente = MASAC({n: tuple(d) for n, d in manifiesto['dims'].items()}, int(manifiesto['tam_estado']),
                   ConfigMASAC(**manifiesto['config']))
    agente.fases = bool(manifiesto.get('por_fases'))                # 114:RF-167: con qué flujo aprendió
    pesos = torch.load(carpeta / 'masac.pt', map_location='cpu', weights_only=True)
    for n, r in agente.niveles.items():
        r.load_state_dict(pesos[n])
        r.eval()
    return agente

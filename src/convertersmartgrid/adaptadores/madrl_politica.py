"""Política con atención del piloto MADRL: GATv2 compartida entre agentes y crítico central (spec 074, T7).

Cada agente puntúa sus obras con la incrustación de la barra donde caen, de modo que la misma política vale para
alimentadores de cualquier tamaño, también los que no vio. El crítico ve toda la red: los agentes cooperan y la
recompensa es común. El aprendizaje es PPO con recorte, sin bibliotecas aparte; MaskablePPO es el control.

Desde el 2026-12-03 es la política que propone las obras de la escalera en sombra (114:RF-55): en Colab, en la red de
Pisco, MAPPO-GAT dejó la red en norma en 3 de 3 semillas con un banco (corrida b3f3d3aa), como la escalera, y MASAC en
0 de 3. Se preentrena por imitación de lo que eligió la escalera y confirmó DIgSILENT (114:RF-56) y se afina con PPO.

No escribe en DIgSILENT ni promueve modelos: lo que elige pasa por la puerta y por la spec 011 (074:RF-6, RF-10).
"""
from __future__ import annotations

import csv
import json
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from .digital_twin.oraculo import ModeloRadial, muestra
from .madrl_obras import ORDEN_LAGRANGE, EntornoPlano, resultado

#: Rasgos de cada barra: log10 kV, P, Q, fuente, consigna (del oráculo) y la tensión que da la física ahora.
RASGOS = 6
#: 074:RF-32: lo que ve la política de cada obra: si es banco o terna, si ya se hizo y los tres multiplicadores.
RASGOS_OBRA = 3 + len(ORDEN_LAGRANGE)
#: La observación con que se entrena; un modelo guardado con otra no se abre (114:RF-57). La anterior, sin los
#: multiplicadores ni la normalización del valor, es la de los candidatos de Colab hasta el 2026-12-03.
OBSERVACION = 'gatv2-lagrange-v2'
#: El nombre del método en los manifiestos y en el contrato de versiones (074:RF-22).
FAMILIA = 'mappo_gat'
NOMBRE_METODO = 'MAPPO-GAT lagrangiano'
PESOS, MANIFIESTO = 'politica.pt', 'modelo.json'
#: 074:RF-29: la media móvil del valor de MAPPO (``ValueNorm``, onpolicy/utils/valuenorm.py: β 0,99999 con corrección
#: del sesgo, varianza al menos 0,01).
BETA_VALOR = 0.99999
#: 074:RF-33: las columnas de ``metricas.csv``, una fila por iteración.
COLUMNAS_METRICAS = ('iteracion', 'retorno', 'retorno_escalado', 'en_norma', 'perdida_actor', 'perdida_valor',
                     'entropia', 'kl', 'actualizaciones', *(f'lagrange_{k}' for k in ORDEN_LAGRANGE),
                     'valor_media', 'valor_desviacion')
#: 114:RF-56: la acción del entorno que corresponde a cada clase de obra de la escalera (042), y dónde va.
CLASE_DE_OBRA = {'condensador': ('banco', 'barra'), 'terna': ('terna', 'tramo')}


class PoliticaError(ValueError):
    """Una política MAPPO-GAT guardada que no se puede abrir o usar aquí."""


def observacion_grafo(plano: EntornoPlano) -> dict[str, Any]:
    """La red tal como está tras las obras hechas, dónde cae cada obra posible y los multiplicadores (074:RF-32)."""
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
            'lagrange': np.asarray(plano.e.lagrange.vector(), dtype=np.float32), 'mascara': plano.mascara()}


def crear_politica(ocultas: int = 32, cabezas: int = 2):
    """La red: dos capas GATv2, un actor por obra y un crítico central sobre toda la red.

    074:RF-31: 32 de dimensión y 2 cabezas son las de la CPU de la web, que solo infiere; en Colab, 128 y 4
    (``AJUSTES_GPU_GRANDE``). Las dos ven los multiplicadores (RF-32) y guardan la norma del valor (RF-29).
    """
    import torch
    from torch import nn
    from torch_geometric.nn import GATv2Conv

    lagrange = len(ORDEN_LAGRANGE)

    class Politica(nn.Module):
        familia = FAMILIA

        def __init__(self) -> None:
            super().__init__()
            self.g1 = GATv2Conv(RASGOS, ocultas, heads=cabezas, concat=False)
            self.g2 = GATv2Conv(ocultas, ocultas, heads=cabezas, concat=False)
            self.actor = nn.Sequential(nn.Linear(ocultas + RASGOS_OBRA, ocultas), nn.Tanh(), nn.Linear(ocultas, 1))
            self.nada = nn.Sequential(nn.Linear(ocultas + lagrange, ocultas), nn.Tanh(), nn.Linear(ocultas, 1))
            self.critico = nn.Sequential(nn.Linear(2 * ocultas + lagrange, ocultas), nn.Tanh(), nn.Linear(ocultas, 1))
            # 074:RF-29: el crítico da el valor normalizado; su media y su desviación móviles van con los pesos.
            self.register_buffer('valor_media', torch.zeros(()))
            self.register_buffer('valor_cuadrado', torch.zeros(()))
            self.register_buffer('valor_sesgo', torch.zeros(()))

        def forward(self, o: dict[str, Any]):
            d = next(self.parameters()).device
            x = torch.as_tensor(o['x'], device=d)
            ei = torch.as_tensor(o['aristas'], device=d)
            lag = torch.as_tensor(o['lagrange'], device=d).float()
            h = torch.relu(self.g1(x, ei))
            h = torch.relu(self.g2(h, ei))
            red = torch.cat([h.mean(0), h.max(0).values, lag])
            tipo = torch.as_tensor(o['tipo'], device=d).float()
            rasgos = torch.stack([tipo, 1 - tipo, torch.as_tensor(o['hechas'], device=d)], dim=1)
            rasgos = torch.cat([rasgos, lag.expand(len(tipo), lagrange)], dim=1)
            obras = self.actor(torch.cat([h[torch.as_tensor(o['sitio'], device=d)], rasgos], dim=1)).squeeze(1)
            logits = torch.cat([self.nada(torch.cat([h.mean(0), lag])), obras])
            logits = logits.masked_fill(~torch.as_tensor(o['mascara'], device=d), -1e9)
            return logits, self.critico(red).squeeze(0)

    return Politica()


# ------------------------------------------------------------------ la norma del valor (074:RF-29)
def norma_del_valor(politica) -> tuple[float, float]:
    """Media y desviación móviles del objetivo del crítico, con la corrección del sesgo de MAPPO; (0, 1) sin datos."""
    sesgo = float(politica.valor_sesgo)
    if sesgo <= 0:
        return 0.0, 1.0
    sesgo = max(sesgo, 1e-5)
    media = float(politica.valor_media) / sesgo
    return media, float(np.sqrt(max(float(politica.valor_cuadrado) / sesgo - media ** 2, 1e-2)))


def actualizar_norma(politica, valores, beta: float = BETA_VALOR) -> None:
    """Mueve la media y el cuadrado medio hacia los del lote, como ``ValueNorm.update`` de MAPPO."""
    import torch

    with torch.no_grad():
        politica.valor_media.mul_(beta).add_((1 - beta) * valores.mean())
        politica.valor_cuadrado.mul_(beta).add_((1 - beta) * (valores ** 2).mean())
        politica.valor_sesgo.mul_(beta).add_(1 - beta)


def valor_real(politica, normalizado: float) -> float:
    """El valor del crítico en las unidades de la recompensa escalada."""
    media, desviacion = norma_del_valor(politica)
    return float(normalizado) * desviacion + media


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
    #: 074:RF-28: minilotes por época (MAPPO ``num_mini_batch``). Antes, un solo paso con todo el lote por época: con 10
    #: épocas, 10 pasos de gradiente por iteración.
    minilotes: int = 4
    #: 074:RF-29: el crítico aprende el valor normalizado con su media y desviación móviles (MAPPO ``use_valuenorm``).
    normalizar_valor: bool = True
    #: 074:RF-30: la recompensa dividida por el presupuesto de obras de la red: sin escalar llegaba a los miles.
    escalar_recompensa: bool = True
    #: Peso de la entropía en la pérdida (MAPPO ``entropy_coef``).
    coef_entropia: float = 0.01


def _episodio(plano: EntornoPlano, politica, *, muestrear: bool, escala: float = 1.0):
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
                      'v': valor_real(politica, float(valor)), 'r': float(recompensa) / escala,
                      'r_entorno': float(recompensa)})
    return pasos


class RegistroMetricas:
    """074:RF-33: una fila por iteración, añadida al momento: una corrida cortada en Colab deja lo que hizo."""

    def __init__(self, ruta: Path | None, columnas: Sequence[str]) -> None:
        self.ruta, self.columnas = ruta, tuple(columnas)
        if ruta is not None:
            ruta.parent.mkdir(parents=True, exist_ok=True)
            with ruta.open('w', encoding='utf-8', newline='') as f:
                csv.writer(f).writerow(self.columnas)

    def escribir(self, fila: Mapping[str, Any]) -> None:
        if self.ruta is None:
            return
        with self.ruta.open('a', encoding='utf-8', newline='') as f:
            csv.writer(f).writerow([_celda(fila.get(c)) for c in self.columnas])


def _celda(x: Any) -> Any:
    return round(float(x), 6) if isinstance(x, (float, np.floating)) else x


def entrenar_ppo(plano: EntornoPlano, cfg: Entrenamiento | None = None, politica=None,
                 dispositivo: str = 'cpu', metricas: Path | None = None) -> tuple[Any, list[float]]:
    """PPO con recorte, minilotes y ventaja contra el crítico central. Devuelve (política, retorno medio).

    El retorno de la curva es el del entorno, sin escalar, para compararlo con las corridas de antes; ``metricas``
    (074:RF-33) guarda además el escalado, las pérdidas, la entropía, la KL y los multiplicadores de cada iteración.
    """
    import torch

    cfg = cfg or Entrenamiento()

    torch.manual_seed(cfg.semilla)
    politica = (politica or crear_politica()).to(dispositivo)
    opt = torch.optim.Adam(politica.parameters(), lr=cfg.tasa)
    # 074:RF-30: el presupuesto de obras de la red; la penalidad por quedar fuera de norma es un múltiplo de él.
    escala = float(plano.e.presupuesto) if cfg.escalar_recompensa else 1.0
    generador = torch.Generator().manual_seed(cfg.semilla)
    registro = RegistroMetricas(metricas, COLUMNAS_METRICAS)
    curva: list[float] = []
    mejor, sin_mejora = None, 0
    for it in range(cfg.iteraciones):
        lote, retornos_ep, escalados, en_norma = [], [], [], []
        for _e in range(cfg.episodios_por_iteracion):
            pasos = _episodio(plano, politica, muestrear=True, escala=escala)
            en_norma.append(bool(plano.e.estado.en_norma))
            # 074:RF-16: la ventaja con GAE (Schulman et al., 2016; MAPPO y Stable-Baselines3 usan λ = 0,95); con λ = 1
            # es el retorno de Monte Carlo menos el valor, lo de siempre. El objetivo del crítico es ventaja más valor.
            g, g_entorno, ventaja, valor_siguiente = 0.0, 0.0, 0.0, 0.0
            for p in reversed(pasos):
                g = p['r'] + cfg.descuento * g
                g_entorno = p['r_entorno'] + cfg.descuento * g_entorno
                delta = p['r'] + cfg.descuento * valor_siguiente - p['v']
                ventaja = delta + cfg.descuento * cfg.gae_lambda * ventaja
                p['adv'], p['g'] = ventaja, ventaja + p['v']
                valor_siguiente = p['v']
            retornos_ep.append(g_entorno)
            escalados.append(g)
            lote += pasos
        curva.append(float(np.mean(retornos_ep)))
        ventajas = torch.tensor([p['adv'] for p in lote], device=dispositivo)
        if len(lote) > 1:
            ventajas = (ventajas - ventajas.mean()) / (ventajas.std() + 1e-8)
        objetivos = torch.tensor([p['g'] for p in lote], device=dispositivo)
        if cfg.normalizar_valor:
            actualizar_norma(politica, objetivos)
            media, desviacion = norma_del_valor(politica)
            objetivos = (objetivos - media) / desviacion
        suma = {'actor': 0.0, 'valor': 0.0, 'entropia': 0.0, 'kl': 0.0}
        actualizaciones = 0
        for _ep in range(cfg.epocas):
            # 074:RF-28: el lote barajado en minilotes, un paso de gradiente por cada uno.
            orden = torch.randperm(len(lote), generator=generador).tolist()
            for trozo in np.array_split(orden, max(1, min(cfg.minilotes, len(lote)))):
                actor = valor_p = entropia = kl = torch.zeros((), device=dispositivo)
                for j in trozo:
                    p = lote[int(j)]
                    logits, valor = politica(p['o'])
                    dist = torch.distributions.Categorical(logits=logits)
                    logp = dist.log_prob(torch.tensor(p['a'], device=dispositivo))
                    razon = torch.exp(logp - p['logp'])
                    adv = ventajas[int(j)]
                    actor = actor - torch.min(razon * adv, torch.clamp(razon, 1 - cfg.recorte, 1 + cfg.recorte) * adv)
                    valor_p = valor_p + (valor - objetivos[int(j)]) ** 2
                    entropia = entropia + dist.entropy()
                    kl = kl + (p['logp'] - logp.detach())
                n = len(trozo)
                perdida = (actor + 0.5 * valor_p - cfg.coef_entropia * entropia) / n
                opt.zero_grad()
                perdida.backward()
                if cfg.recorte_gradiente:
                    torch.nn.utils.clip_grad_norm_(politica.parameters(), cfg.recorte_gradiente)
                opt.step()
                actualizaciones += 1
                for clave, x in (('actor', actor), ('valor', valor_p), ('entropia', entropia), ('kl', kl)):
                    suma[clave] += float(x) / n
        media, desviacion = norma_del_valor(politica)
        registro.escribir({'iteracion': it + 1, 'retorno': curva[-1], 'retorno_escalado': float(np.mean(escalados)),
                           'en_norma': float(np.mean(en_norma)), 'perdida_actor': suma['actor'] / actualizaciones,
                           'perdida_valor': suma['valor'] / actualizaciones,
                           'entropia': suma['entropia'] / actualizaciones, 'kl': suma['kl'] / actualizaciones,
                           'actualizaciones': actualizaciones, 'valor_media': media, 'valor_desviacion': desviacion,
                           **{f'lagrange_{k}': plano.e.lagrange.multiplicadores.get(k, 0.0) for k in ORDEN_LAGRANGE}})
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


# ------------------------------------------------------------------ imitación de la escalera (114:RF-56)
def demostracion_de_episodio(episodio: Mapping[str, Any]) -> tuple[list[tuple[str, str]], list[str]]:
    """Las obras que eligió la escalera en un episodio (114:RF-45), como acciones del entorno: bancos primero.

    Devuelve también las que no tienen acción en el entorno (regulador, sección, SET nueva…): se cuentan, no se imitan.
    """
    obras, fuera = [], []
    for o in ((episodio.get('elegida') or {}).get('obras') or []):
        tipo, campo = CLASE_DE_OBRA.get(str(o.get('clase')), (None, None))
        elemento = str(o.get(campo) or '') if campo else ''
        if tipo and elemento:
            obras.append((tipo, elemento))
        else:
            fuera.append(f"{o.get('clase')}:{o.get('barra') or o.get('tramo') or ''}")
    obras.sort(key=lambda x: x[0] != 'banco')                    # la escalera: primero los bancos (074:RF-2)
    return obras, fuera


def demostraciones_de(episodios: Iterable[Mapping[str, Any]]) -> tuple[list[list[tuple[str, str]]], list[str]]:
    """114:RF-56: las demostraciones de los episodios con obra verificados por DIgSILENT; lo demás se dice."""
    demos, avisos = [], []
    for ep in episodios:
        if ep.get('tipo') != 'obras' or ep.get('resultado') != 'con_obra':
            continue
        nombre = f"{ep.get('proyecto')}/{ep.get('alimentador')}"
        if (ep.get('procedencia') or {}).get('etiqueta') != 'motor_nativo':
            avisos.append(f'{nombre}: sin la medida de DIgSILENT, no se imita')
            continue
        obras, fuera = demostracion_de_episodio(ep)
        if fuera:
            avisos.append(f"{nombre}: {len(fuera)} {'obra' if len(fuera) == 1 else 'obras'} sin acción en el entorno "
                          f"({', '.join(fuera)})")
        if obras:
            demos.append(obras)
    return demos, avisos


def preentrenar_por_imitacion(plano: EntornoPlano, demostraciones: Sequence[Sequence[tuple[str, str]]], politica=None,
                              *, epocas: int = 50, tasa: float = 3e-3, semilla: int = 1,
                              dispositivo: str = 'cpu') -> tuple[Any, dict[str, Any]]:
    """114:RF-56: la política aprende a elegir, paso a paso, las obras de la escalera, antes de afinarse con PPO.

    Cada demostración se juega en el entorno: en cada paso, la observación y la obra que eligió la escalera; al acabar
    sin llegar a norma, «nada» (la escalera paró ahí). Una obra que no está entre las acciones o que la máscara no
    permite no se imita y se cuenta en ``fuera``. Los multiplicadores del entorno quedan como estaban.
    """
    import torch

    torch.manual_seed(semilla)
    politica = (politica or crear_politica()).to(dispositivo)
    indice = {(plano.e.acciones[a][i - 1].tipo, plano.e.acciones[a][i - 1].elemento): k + 1
              for k, (a, i) in enumerate(plano.todas)}
    pares: list[tuple[dict[str, Any], int]] = []
    fuera = 0
    multiplicadores = dict(plano.e.lagrange.multiplicadores)
    for demo in demostraciones:
        plano.reiniciar()
        fin, completa = False, True
        for obra in demo:
            k = indice.get(tuple(obra))
            if fin or k is None or not plano.mascara()[k]:
                fuera += 1
                completa = False
                continue
            pares.append((observacion_grafo(plano), k))
            _o, _r, fin = plano.paso(k)
        # «Nada» solo si se jugó entera: con una obra fuera, la red ya no es la que dejó la escalera al parar.
        if not fin and completa:
            pares.append((observacion_grafo(plano), 0))
    plano.e.lagrange.multiplicadores = multiplicadores
    plano.reiniciar()
    perdidas: list[float] = []
    if pares:
        opt = torch.optim.Adam(politica.parameters(), lr=tasa)
        for _ in range(epocas):
            perdida = torch.zeros((), device=dispositivo)
            for o, k in pares:
                logits, _valor = politica(o)
                perdida = perdida - torch.log_softmax(logits, 0)[k]
            perdida = perdida / len(pares)
            opt.zero_grad()
            perdida.backward()
            opt.step()
            perdidas.append(perdida.item())
    return politica, {'demostraciones': len(demostraciones), 'pasos': len(pares), 'fuera': fuera,
                      'perdida_inicial': perdidas[0] if perdidas else None,
                      'perdida_final': perdidas[-1] if perdidas else None}


# ------------------------------------------------------------------ guardar y abrir (074:RF-13, 114:RF-57)
def guardar_mappo(carpeta: Path, politica, parametros, redes: Sequence[tuple[str, Mapping[str, Any]]],
                  **extra) -> dict[str, Any]:
    """Pesos y manifiesto: método, observación, dimensiones, con qué redes, límites y costos se entrenó y la huella de
    los pesos, lo que la puerta necesita (074:RF-13, RF-31)."""
    import torch

    from ..dominio.util import write_json_atomic
    from .madrl_puerta import huella_fichero, manifiesto_modelo, red_declarada

    carpeta = Path(carpeta)
    carpeta.mkdir(parents=True, exist_ok=True)
    pesos = carpeta / PESOS
    torch.save({k: v.detach().cpu() for k, v in politica.state_dict().items()}, pesos)
    manifiesto = manifiesto_modelo(politica='gatv2', ocultas=politica.g1.out_channels, cabezas=politica.g1.heads,
                                   parametros=parametros, entrenamiento=[red_declarada(n, g) for n, g in redes],
                                   huella_pesos=huella_fichero(pesos), metodo=NOMBRE_METODO, familia=FAMILIA,
                                   observacion=OBSERVACION, **extra)
    write_json_atomic(carpeta / MANIFIESTO, manifiesto)            # 001:RF-5
    return manifiesto


def cargar_mappo(carpeta: Path, manifiesto: Mapping[str, Any] | None = None, dispositivo: str = 'cpu'):
    """La política guardada, solo si es GATv2, de esta observación y con los pesos de su manifiesto.

    Las comprobaciones van antes de cargar la biblioteca: un modelo ajeno se rechaza sin ella. La inferencia de la web
    va en la CPU.
    """
    from .madrl_puerta import huella_fichero

    carpeta = Path(carpeta)
    if manifiesto is None:
        if not (carpeta / MANIFIESTO).is_file():
            raise PoliticaError(f'{carpeta}: no hay una política {NOMBRE_METODO} guardada')
        manifiesto = json.loads((carpeta / MANIFIESTO).read_text(encoding='utf-8'))
    if manifiesto.get('politica') != 'gatv2':
        raise PoliticaError('Solo la política GATv2 se aplica a redes no vistas: la de MaskablePPO tiene el espacio de '
                            'acciones de su red de entrenamiento.')
    if manifiesto.get('observacion') != OBSERVACION:
        raise PoliticaError(f'La política de {carpeta} se entrenó con otra observación '
                            f"({manifiesto.get('observacion') or 'sin los multiplicadores'}): vuelva a entrenarla.")
    pesos = carpeta / PESOS
    if not pesos.is_file() or huella_fichero(pesos) != manifiesto.get('huella_pesos'):
        raise PoliticaError(f'{pesos}: los pesos no son los del manifiesto del modelo.')
    import torch

    politica = crear_politica(int(manifiesto['ocultas']), int(manifiesto['cabezas']))
    politica.load_state_dict(torch.load(pesos, map_location=dispositivo, weights_only=True))
    politica.manifiesto = dict(manifiesto)
    return politica.to(dispositivo).eval()


def explicar(politica, o: Mapping[str, Any]) -> tuple[list[dict[str, float]], float]:
    """Por qué elige: la probabilidad de cada acción permitida, de mayor a menor, y el valor del crítico de la red."""
    import torch

    with torch.no_grad():
        logits, valor = politica(dict(o))
        prob = torch.softmax(logits, 0).cpu().numpy()
    filas = [{'accion': int(i), 'probabilidad': float(prob[i])} for i in np.flatnonzero(np.asarray(o['mascara']))]
    return sorted(filas, key=lambda f: (-f['probabilidad'], f['accion'])), valor_real(politica, float(valor))

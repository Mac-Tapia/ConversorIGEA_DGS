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

from ..aplicacion.escalera_optima import ESCALONES
from .digital_twin.oraculo import ModeloRadial, muestra
from .madrl_obras import (
    ORDEN_LAGRANGE,
    TIPO_DE_ESCALON,
    Accion,
    EntornoPlano,
    carga_por_fase,
    cargas_de_rama,
    con_reguladores,
    flujo_por_fases,
    manifiesto_modelo,
    motivo_de_reglas,
    red_declarada,
    resultado,
    tension_de_fases_presentes,
)

#: Rasgos de cada barra: log10 kV, P, Q, fuente, consigna (del oráculo) y la tensión que da la física ahora.
RASGOS = 6
#: 114:RF-104: el tipo de cada obra, en one-hot, con un tipo por escalón de la escalera (``escalera_optima.ESCALONES``)
#: en su orden, aunque la red no los ofrezca todos: así la dimensión no depende de la red. Hasta el 2026-12-06 era 0 si
#: banco y 1 si cualquier otra cosa, y una sección y una terna del mismo camino llegaban al actor con el mismo logit.
TIPOS_OBRA = tuple(TIPO_DE_ESCALON[e] for e in ESCALONES)
#: 114:RF-105: las magnitudes de cada obra, de la obra y no del flujo que da después: el costo en módulos de banco, los
#: Mvar del módulo de banco, los km y los tramos de una obra de línea, la capacidad nueva frente a la de sus tramos y los
#: módulos ya puestos en su barra (sobre ``max_bancos``). En logaritmo: una terna de 18 km vale 90 bancos.
MAGNITUDES_OBRA = ('costo', 'q_mvar', 'km', 'tramos', 'capacidad', 'modulos')
#: 074:RF-32, 114:RF-106: lo que ve la política de cada obra: su escalón, si ya se hizo, sus magnitudes y los tres
#: multiplicadores.
RASGOS_OBRA = len(TIPOS_OBRA) + 1 + len(MAGNITUDES_OBRA) + len(ORDEN_LAGRANGE)
#: La observación con que se entrena; un modelo guardado con otra no se abre (114:RF-57, RF-107). La
#: ``gatv2-lagrange-v2`` (hasta el 2026-12-06) marcaba cada obra con 0 si banco y 1 si no; la anterior, sin los
#: multiplicadores ni la normalización del valor, es la de los candidatos de Colab hasta el 2026-12-03.
OBSERVACION = 'gatv2-escalera-v3'
#: 114:RF-114: los rasgos que añade a cada barra la observación por fases: la tensión de las fases A, B y C (0 en la que
#: la barra no tiene), la carga (sobre 100 %) de la fase más cargada de las ramas que la tocan y si salieron del flujo
#: por fases (1) o son la equilibrada (0).
RASGOS_FASES = 5
#: 114:RF-114: la observación por fases, con su versión propia: la política que la ve tiene otra entrada en su primera
#: capa y no se abre con la de ``OBSERVACION`` ni al revés. Un ramal monofásico cargado en una fase no se veía con una
#: tensión por barra. La ``-v1`` (solo en el árbol de trabajo del 2026-12-07, nunca publicada) no llevaba la carga.
OBSERVACION_FASES = 'gatv2-escalera-fases-v2'
#: Las observaciones que se abren aquí.
OBSERVACIONES = (OBSERVACION, OBSERVACION_FASES)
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
#: 114:RF-56, RF-148: la acción del entorno ``escalera-v1`` que corresponde a cada clase de obra de la escalera (042),
#: y los campos con su elemento. La terna y la sección de la escalera nombran su camino en ``tramos`` (``escalera_optima``,
#: ``madrl_puerta``); hasta el 2026-12-15 aquí solo se leía ``tramo`` y sección y regulador no tenían acción, así que de
#: las 131 obras de los episodios de los cuatro sistemas solo las de condensador llegaban a la imitación.
CLASE_DE_OBRA = {'condensador': ('banco', ('barra',)), 'terna': ('terna', ('tramos', 'tramo')),
                 'seccion': ('seccion', ('tramos', 'tramo')), 'regulador': ('regulador', ('tramo',))}


def elementos_de_obra(obra: Mapping[str, Any]) -> tuple[str | None, str | None, list[str]]:
    """114:RF-148: la acción del entorno de una obra de la escalera, el campo de donde salen sus elementos y esos
    elementos (la barra del banco, el tramo del regulador, los tramos del camino de la terna o la sección).
    ``(None, None, [])`` para una clase sin acción en el entorno (transformador, enlace, migración…)."""
    tipo, campos = CLASE_DE_OBRA.get(str(obra.get('clase')), (None, ()))
    for campo in campos:
        valor = obra.get(campo)
        elementos = [str(v) for v in (valor if isinstance(valor, (list, tuple)) else [valor]) if v]
        if elementos:
            return tipo, campo, elementos
    return tipo, (campos[0] if campos else None), []


def obra_casa_con(obra: Sequence[Any], tipo: str, elemento: str, ramas: Sequence[str] | None = ()) -> bool:
    """114:RF-148: si la obra de una demostración, ``(tipo, elemento)`` o ``(tipo, elemento, tramos)``, es la acción
    del entorno ``tipo``/``elemento``/``ramas``. La terna y la sección del entorno nombran su camino por el último tramo
    y la escalera agrupa los suyos por conductor, en otro orden: casan si comparten algún tramo del camino."""
    if not obra or obra[0] != tipo:
        return False
    if obra[1] == elemento:
        return True
    propios = set(obra[2]) if len(obra) > 2 else {obra[1]}
    return bool(propios & ({elemento} | set(ramas or ())))


class PoliticaError(ValueError):
    """Una política MAPPO-GAT guardada que no se puede abrir o usar aquí."""


def tipo_de_obra(accion: Accion) -> np.ndarray:
    """114:RF-104: el escalón de la obra en one-hot sobre :data:`TIPOS_OBRA`; un tipo que la escalera no tiene, error."""
    if accion.tipo not in TIPOS_OBRA:
        raise PoliticaError(f'obra {accion.tipo} fuera de los escalones de la escalera ({", ".join(TIPOS_OBRA)})')
    fila = np.zeros(len(TIPOS_OBRA), dtype=np.float32)
    fila[TIPOS_OBRA.index(accion.tipo)] = 1.0
    return fila


def magnitudes_de_obra(accion: Accion, *, escala: float, inom_ka: Mapping[str, float], modulos: int = 0,
                       max_bancos: int = 1) -> np.ndarray:
    """114:RF-105: las magnitudes de :data:`MAGNITUDES_OBRA`, de la obra y de la red de partida (``inom_ka``, la
    capacidad de cada tramo antes de las obras), nunca del flujo que da después: eso sería ver el resultado.

    La capacidad es el logaritmo de la nueva sobre la de sus tramos: la terna, un circuito igual en paralelo, la duplica
    (log 2); la sección, la del conductor nuevo sobre la media de los tramos que cambia; el banco y el regulador, 0."""
    capacidad = 0.0
    if accion.tipo == 'terna':
        capacidad = float(np.log(2.0))
    elif accion.tipo == 'seccion' and accion.conductor:
        antes = [float(inom_ka.get(r) or 0.0) for r in (accion.ramas or (accion.elemento,))]
        antes = [x for x in antes if x > 0]
        if antes:
            capacidad = max(float(np.log(float(accion.conductor[3]) / float(np.mean(antes)))), 0.0)
    banco = accion.tipo == 'banco'
    valores = {'costo': np.log1p(max(float(accion.costo), 0.0) / max(float(escala), 1e-9)),
               'q_mvar': float(accion.q_mvar or 0.0) if banco else 0.0,
               'km': np.log1p(max(float(accion.km or 0.0), 0.0)),
               'tramos': np.log1p(len(accion.ramas)) if accion.ramas else 0.0,
               'capacidad': capacidad,
               'modulos': modulos / max(int(max_bancos), 1) if banco else 0.0}
    return np.array([valores[k] for k in MAGNITUDES_OBRA], dtype=np.float32)


def rasgos_de_fases(m, v_equilibrada: np.ndarray, th_equilibrada: np.ndarray,
                    grafo: Mapping[str, Any] | None = None) -> np.ndarray:
    """114:RF-114: los rasgos de fases de cada barra (:data:`RASGOS_FASES`): la tensión de A, B y C del flujo por fases
    del gemelo (0 en la fase que la barra no tiene), la carga de la fase más cargada de las ramas que tocan la barra
    (:func:`madrl_obras.carga_por_fase`; la equilibrada en la rama que no la tiene, como un transformador) y un 1; sin
    flujo por fases (red sin letras, sin motor o sin converger), la tensión y la carga equilibradas y un 0, para que la
    política sepa que no vio las fases.

    Con solo la tensión, un ramal monofásico al 140 % en su fase con su barra aún sobre 0,95 p.u. no se distinguía de
    uno descargado, aunque el entorno sí lo medía como sobrecarga."""
    v = np.asarray(v_equilibrada, dtype=float)
    cargas = cargas_de_rama(m, v, np.asarray(th_equilibrada, dtype=float))
    sol = flujo_por_fases(m)
    if sol is not None and sol.v_fases is not None:
        tensiones, marca = tension_de_fases_presentes(m, sol.v_fases), 1.0
        if grafo is not None:
            # 114:RF-98, RF-114 (revisión del 07-12): aguas abajo de un regulador, las fases suben con el mismo factor
            # que con_reguladores da a su barra, como en el entorno MASAC (masac_entorno._fases_reguladas).
            crudo = np.asarray(sol.v, dtype=float)
            regulado = con_reguladores(grafo, m, crudo)
            factor = np.divide(regulado, crudo, out=np.ones(len(crudo)), where=crudo > 0)
            tensiones = tensiones * factor[:len(tensiones), None]
        cargas = {**cargas, **carga_por_fase(m, sol.i_ramas)}
    else:
        tensiones, marca = np.repeat(v[:, None], 3, axis=1), 0.0
    # La carga de una barra es la de las ramas que la tocan; en una red radial la mayor es la que la alimenta.
    carga = np.zeros(len(v))
    for k in range(m.aristas.shape[1]):
        c = cargas.get(m.ramas[k])
        if c is not None:
            for j in (int(m.aristas[0, k]), int(m.aristas[1, k])):
                carga[j] = max(carga[j], float(c) / 100.0)
    return np.concatenate([tensiones, carga[:, None], np.full((len(v), 1), marca)], axis=1)


#: 114:RF-168: cuántas redes vistas guarda cada entorno (unos 400 kB cada una con cinco mil barras).
VISTAS_MAX = 512


def observacion_grafo(plano: EntornoPlano, fases: bool | None = None) -> dict[str, Any]:
    """La red tal como está tras las obras hechas, dónde cae cada obra posible, su escalón y sus magnitudes, y los
    multiplicadores (074:RF-32, 114:RF-104, RF-105).

    Con ``fases`` (114:RF-114; sin decirlo, si el entorno mide por fases, ``EntornoObras.por_fases``) cada barra lleva
    además la tensión de cada fase y la carga de su fase más cargada (:func:`rasgos_de_fases`): es la observación
    :data:`OBSERVACION_FASES`."""
    if fases is None:
        fases = bool(getattr(plano.e, 'por_fases', False))
    g = plano.e.grafo
    # 114:RF-168: la red tras las mismas obras se ve igual; sin guardarla, cada paso repetía el flujo que ya midió el
    # entorno. Las barras y las aristas son grandes: se guardan menos que las medidas.
    clave = (plano.e.clave_estado(), fases)
    if clave not in plano.e.vistas:
        if len(plano.e.vistas) >= VISTAS_MAX:
            plano.e.vistas.pop(next(iter(plano.e.vistas)))
        m = muestra(g)
        radial = ModeloRadial().predecir(g)
        v = np.asarray(radial['v'])
        columnas = [m.x, v[:, None]] + ([rasgos_de_fases(m, v, np.asarray(radial['theta']), g)] if fases else [])
        plano.e.vistas[clave] = (np.concatenate(columnas, axis=1).astype(np.float32), m.aristas,
                                 {n: i for i, n in enumerate(m.ids)})
    x, aristas, pos = plano.e.vistas[clave]
    rama_desde = {str(r['id']): r['desde'] for r in g.get('ramas') or []}
    # La capacidad de la red de partida: la sección ya hecha no cambia lo que la obra ofrecía (sin fuga, RF-105).
    inom_ka = {str(r['id']): float(r.get('inom_ka') or 0.0) for r in plano.e.original.get('ramas') or []}
    sitio, tipo, magnitudes = [], [], []
    for agente, i in plano.todas:
        accion = plano.e.acciones[agente][i - 1]
        nodo = accion.elemento if accion.tipo == 'banco' else rama_desde[accion.elemento]
        sitio.append(pos[nodo])
        tipo.append(tipo_de_obra(accion))
        magnitudes.append(magnitudes_de_obra(accion, escala=plano.e.escala, inom_ka=inom_ka,
                                             modulos=plano.e.modulos[agente].get(accion.elemento, 0),
                                             max_bancos=plano.e.p.max_bancos))
    hechas = [float(i - 1 in plano.e.hechas[a]) for a, i in plano.todas]
    n = len(plano.todas)
    return {'x': x, 'aristas': aristas, 'sitio': np.array(sitio, dtype=np.int64),
            'tipo': np.array(tipo, dtype=np.float32).reshape(n, len(TIPOS_OBRA)),
            'magnitudes': np.array(magnitudes, dtype=np.float32).reshape(n, len(MAGNITUDES_OBRA)),
            'hechas': np.array(hechas, dtype=np.float32),
            'lagrange': np.asarray(plano.e.lagrange.vector(), dtype=np.float32), 'mascara': plano.mascara(),
            'observacion': OBSERVACION_FASES if fases else OBSERVACION}


def crear_politica(ocultas: int = 32, cabezas: int = 2, fases: bool = False):
    """La red: dos capas GATv2, un actor por obra y un crítico central sobre toda la red.

    074:RF-31: 32 de dimensión y 2 cabezas son las de la CPU de la web, que solo infiere; en Colab, 128 y 4
    (``AJUSTES_GPU_GRANDE``). Las dos ven los multiplicadores (RF-32) y guardan la norma del valor (RF-29). Con
    ``fases`` (114:RF-114) su primera capa recibe además la tensión de cada fase de cada barra y la carga de su fase más
    cargada (:data:`OBSERVACION_FASES`).
    """
    import torch
    from torch import nn
    from torch_geometric.nn import GATv2Conv

    lagrange = len(ORDEN_LAGRANGE)

    class Politica(nn.Module):
        familia = FAMILIA
        #: 114:RF-114: la observación que espera; va al manifiesto y se exige al abrirla.
        observacion = OBSERVACION_FASES if fases else OBSERVACION

        def __init__(self) -> None:
            super().__init__()
            self.fases = bool(fases)
            self.g1 = GATv2Conv(RASGOS + (RASGOS_FASES if fases else 0), ocultas, heads=cabezas, concat=False)
            self.g2 = GATv2Conv(ocultas, ocultas, heads=cabezas, concat=False)
            self.actor = nn.Sequential(nn.Linear(ocultas + RASGOS_OBRA, ocultas), nn.Tanh(), nn.Linear(ocultas, 1))
            self.nada = nn.Sequential(nn.Linear(ocultas + lagrange, ocultas), nn.Tanh(), nn.Linear(ocultas, 1))
            self.critico = nn.Sequential(nn.Linear(2 * ocultas + lagrange, ocultas), nn.Tanh(), nn.Linear(ocultas, 1))
            # 074:RF-29: el crítico da el valor normalizado; su media y su desviación móviles van con los pesos.
            self.register_buffer('valor_media', torch.zeros(()))
            self.register_buffer('valor_cuadrado', torch.zeros(()))
            self.register_buffer('valor_sesgo', torch.zeros(()))

        def forward(self, o: dict[str, Any]):
            if o.get('observacion', self.observacion) != self.observacion:
                # 114:RF-114: con la otra observación la primera capa fallaría por su dimensión sin decir por qué.
                raise PoliticaError(f'La política espera la observación {self.observacion} y recibe '
                                    f"{o.get('observacion')}: con fases, cada barra lleva la tensión de sus tres fases y su carga.")
            d = next(self.parameters()).device
            x = torch.as_tensor(o['x'], device=d)
            ei = torch.as_tensor(o['aristas'], device=d)
            lag = torch.as_tensor(o['lagrange'], device=d).float()
            h = torch.relu(self.g1(x, ei))
            h = torch.relu(self.g2(h, ei))
            red = torch.cat([h.mean(0), h.max(0).values, lag])
            # 114:RF-106: el escalón en one-hot, si ya se hizo, sus magnitudes y los multiplicadores.
            tipo = torch.as_tensor(o['tipo'], device=d).float().reshape(-1, len(TIPOS_OBRA))
            hechas = torch.as_tensor(o['hechas'], device=d).float().reshape(-1, 1)
            magnitudes = torch.as_tensor(o['magnitudes'], device=d).float().reshape(-1, len(MAGNITUDES_OBRA))
            rasgos = torch.cat([tipo, hechas, magnitudes, lag.expand(len(tipo), lagrange)], dim=1)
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


class PlanosPorEpisodio:
    """114:RF-123: varias redes con la interfaz de :class:`EntornoPlano`; cada ``reiniciar`` elige la red del episodio
    con la semilla (``sistemas_paquete.EleccionDeRed``) y lo demás va a la red de ese episodio. La política GATv2 no
    depende del tamaño de la red (074:RF-13): con las redes de todos los sistemas aprende de todas."""

    def __init__(self, planos: Sequence[EntornoPlano], semilla: int) -> None:
        from .sistemas_paquete import EleccionDeRed

        self.planos = list(planos)
        self.eleccion = EleccionDeRed(len(self.planos), semilla)
        self.actual = self.planos[0]

    def reiniciar(self):
        self.actual = self.planos[self.eleccion.siguiente()]
        return self.actual.reiniciar()

    def __getattr__(self, nombre: str):
        if nombre in ('planos', 'eleccion', 'actual'):
            raise AttributeError(nombre)
        return getattr(self.actual, nombre)


def _episodio(plano: EntornoPlano, politica, *, muestrear: bool, escala: float | None = 1.0):
    import torch

    pasos, fin = [], False
    plano.reiniciar()
    if escala is None:
        # 074:RF-30 con varias redes (114:RF-123): el presupuesto de obras de la red de este episodio, no el de la primera.
        escala = float(plano.e.presupuesto)
    while not fin:
        o = observacion_grafo(plano, fases=getattr(politica, 'fases', False))     # 114:RF-114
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
    politica = (politica or crear_politica(fases=bool(getattr(plano.e, 'por_fases', False)))).to(dispositivo)
    opt = torch.optim.Adam(politica.parameters(), lr=cfg.tasa)
    # 074:RF-30: el presupuesto de obras de la red; la penalidad por quedar fuera de norma es un múltiplo de él. Con
    # varias redes (114:RF-123), el de la red de cada episodio (``_episodio`` con ``escala=None``).
    escala = None if cfg.escalar_recompensa else 1.0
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
            r = evaluar_en_todas(plano, politica)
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


def evaluar_en_todas(plano, politica) -> dict[str, Any]:
    """074:RF-17 con varias redes (114:RF-123): la mejor política es la que deja en norma todas las redes, con el menor
    costo sumado. Elegirla por la red que tocara al azar en la evaluación premiaba la suerte del sorteo."""
    planos = getattr(plano, 'planos', None)
    if not planos:
        return evaluar_politica(plano, politica)
    rs = evaluar_en(planos, politica)
    return {'en_norma': all(bool(r['en_norma']) for r in rs), 'costo': float(sum(float(r['costo']) for r in rs)),
            'redes': rs}


# ------------------------------------------------------------------ imitación de la escalera (114:RF-56)
def demostracion_de_episodio(episodio: Mapping[str, Any]) -> tuple[list[tuple[str, str]], list[str]]:
    """Las obras que eligió la escalera en un episodio (114:RF-45), como acciones del entorno: bancos primero.

    Devuelve también las que no tienen acción en el entorno (transformador, enlace, SET nueva…): se cuentan, no se
    imitan. 114:RF-148: una terna o sección de varios tramos va como ``(tipo, último tramo, tramos)``.
    """
    obras, fuera = [], []
    for o in ((episodio.get('elegida') or {}).get('obras') or []):
        tipo, _campo, elementos = elementos_de_obra(o)
        if tipo and elementos:
            obras.append((tipo, elementos[-1]) if len(elementos) == 1 else (tipo, elementos[-1], tuple(elementos)))
        else:
            fuera.append(f"{o.get('clase')}:{o.get('barra') or o.get('tramo') or ''}")
    obras.sort(key=lambda x: x[0] != 'banco')                    # la escalera: primero los bancos (074:RF-2)
    return obras, fuera


def demostraciones_de(episodios: Iterable[Mapping[str, Any]]) -> tuple[list[list[tuple[str, str]]], list[str]]:
    """114:RF-56: las demostraciones de los episodios con obra verificados por DIgSILENT; lo demás se dice.

    114:RF-110, RF-127: lo que el conversor no da por bueno (no cuadra, «Con proyecto» sin diagnóstico, obra en una
    recalibración) tampoco se imita. Hasta el 2026-12-07 solo filtraba el paquete de Colab; ``madrl_entrenar.py
    --episodios`` imitaba aquí cualquier episodio de la carpeta de la web."""
    from ..dominio import reglas_conversor

    demos, avisos = [], []
    for ep in episodios:
        if ep.get('tipo') != 'obras' or ep.get('resultado') != 'con_obra':
            continue
        nombre = f"{ep.get('proyecto')}/{ep.get('alimentador')}"
        if (ep.get('procedencia') or {}).get('etiqueta') != 'motor_nativo':
            avisos.append(f'{nombre}: sin la medida de DIgSILENT, no se imita')
            continue
        admitido, motivos = reglas_conversor.episodio_admitido(ep)
        if not admitido:
            avisos.append(f"{nombre}: no se imita: {'; '.join(motivos)}")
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
    politica = (politica or crear_politica(fases=bool(getattr(plano.e, 'por_fases', False)))).to(dispositivo)
    indice = {(plano.e.acciones[a][i - 1].tipo, plano.e.acciones[a][i - 1].elemento): k + 1
              for k, (a, i) in enumerate(plano.todas)}
    pares: list[tuple[dict[str, Any], int]] = []
    fuera = 0
    multiplicadores = dict(plano.e.lagrange.multiplicadores)
    for demo in demostraciones:
        plano.reiniciar()
        fin, completa = False, True
        for obra in demo:
            k = indice.get(tuple(obra[:2]))
            if k is None or not plano.mascara()[k]:
                # 114:RF-148: la terna o la sección por un tramo de su camino, entre las que la máscara deja.
                mascara = plano.mascara()
                k = next((j + 1 for j, (a, i) in enumerate(plano.todas) if mascara[j + 1]
                          and obra_casa_con(obra, plano.e.acciones[a][i - 1].tipo, plano.e.acciones[a][i - 1].elemento,
                                            plano.e.acciones[a][i - 1].ramas)), k)
            if fin or k is None or not plano.mascara()[k]:
                fuera += 1
                completa = False
                continue
            pares.append((observacion_grafo(plano, fases=getattr(politica, 'fases', False)), k))
            _o, _r, fin = plano.paso(k)
        # «Nada» solo si se jugó entera: con una obra fuera, la red ya no es la que dejó la escalera al parar.
        if not fin and completa:
            pares.append((observacion_grafo(plano, fases=getattr(politica, 'fases', False)), 0))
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


def preentrenar_coordinador(planos: Sequence[EntornoPlano], reparto: Mapping[str, float], politica=None, *,
                            epocas: int = 30, tasa: float = 1e-3, semilla: int = 1,
                            dispositivo: str = 'cpu') -> tuple[Any, dict[str, Any]]:
    """114:RF-124: el coordinador aprende de las carteras de PIDE qué clase de obra elegir, no cuál.

    ``reparto`` es la fracción de cada tipo de acción en las carteras (``madrl_pide.prior_de_tipos``). En el estado
    inicial de cada red, la probabilidad que la política da a cada tipo (la suma de sus obras permitidas) se acerca al
    reparto de las carteras, restringido a los tipos que esa red ofrece. Los alimentadores de las carteras son de otras
    empresas: imitar sus obras una a una no tiene sentido (RF-56 imita las de la escalera de cada red). Va antes de esa
    imitación y de PPO, que deciden el elemento."""
    import torch

    torch.manual_seed(semilla)
    politica = (politica or crear_politica(fases=bool(getattr(planos[0].e, 'por_fases', False)))).to(dispositivo)
    casos = []
    for plano in planos:
        plano.reiniciar()
        o = observacion_grafo(plano, fases=getattr(politica, 'fases', False))
        mascara = np.asarray(o['mascara'], dtype=bool)
        tipos = [None] + [plano.e.acciones[a][i - 1].tipo for a, i in plano.todas]
        indices: dict[str, list[int]] = {}
        for k, t in enumerate(tipos):
            if t in reparto and k < len(mascara) and mascara[k]:
                indices.setdefault(t, []).append(k)
        total = sum(reparto[t] for t in indices)
        if total > 0:
            casos.append((o, mascara, {t: (ks, reparto[t] / total) for t, ks in indices.items()}))
    perdidas: list[float] = []
    if casos:
        opt = torch.optim.Adam(politica.parameters(), lr=tasa)
        for _ in range(epocas):
            perdida = torch.zeros((), device=dispositivo)
            for o, mascara, objetivo in casos:
                logits, _valor = politica(o)
                logits = logits.masked_fill(~torch.as_tensor(mascara, device=logits.device), -1e9)
                logp = torch.log_softmax(logits, 0)
                for ks, peso in objetivo.values():
                    perdida = perdida - peso * torch.logsumexp(logp[ks], 0)
            perdida = perdida / len(casos)
            opt.zero_grad()
            perdida.backward()
            opt.step()
            perdidas.append(perdida.item())
    for plano in planos:
        plano.reiniciar()
    return politica, {'reparto': dict(reparto), 'redes': len(casos), 'redes_sin_tipo': len(planos) - len(casos),
                      'perdida_inicial': perdidas[0] if perdidas else None,
                      'perdida_final': perdidas[-1] if perdidas else None}


# ------------------------------------------------------------------ guardar y abrir (074:RF-13, 114:RF-57)
def guardar_mappo(carpeta: Path, politica, parametros, redes: Sequence[tuple[str, Mapping[str, Any]]],
                  **extra) -> dict[str, Any]:
    """Pesos y manifiesto: método, observación, dimensiones, con qué redes, límites y costos se entrenó y la huella de
    los pesos, lo que la puerta necesita (074:RF-13, RF-31)."""
    import torch

    from ..dominio.util import sha256_file as huella_fichero
    from ..dominio.util import write_json_atomic

    carpeta = Path(carpeta)
    carpeta.mkdir(parents=True, exist_ok=True)
    pesos = carpeta / PESOS
    torch.save({k: v.detach().cpu() for k, v in politica.state_dict().items()}, pesos)
    manifiesto = manifiesto_modelo(politica='gatv2', ocultas=politica.g1.out_channels, cabezas=politica.g1.heads,
                                   parametros=parametros, entrenamiento=[red_declarada(n, g) for n, g in redes],
                                   huella_pesos=huella_fichero(pesos), metodo=NOMBRE_METODO, familia=FAMILIA,
                                   observacion=getattr(politica, 'observacion', OBSERVACION), tipos_obra=list(TIPOS_OBRA),
                                   magnitudes_obra=list(MAGNITUDES_OBRA), **extra)
    write_json_atomic(carpeta / MANIFIESTO, manifiesto)            # 001:RF-5
    return manifiesto


def cargar_mappo(carpeta: Path, manifiesto: Mapping[str, Any] | None = None, dispositivo: str = 'cpu'):
    """La política guardada, solo si es GATv2, de esta observación y con los pesos de su manifiesto.

    Las comprobaciones van antes de cargar la biblioteca: un modelo ajeno se rechaza sin ella. La inferencia de la web
    va en la CPU.
    """
    from ..dominio.util import sha256_file as huella_fichero

    carpeta = Path(carpeta)
    if manifiesto is None:
        if not (carpeta / MANIFIESTO).is_file():
            raise PoliticaError(f'{carpeta}: no hay una política {NOMBRE_METODO} guardada')
        manifiesto = json.loads((carpeta / MANIFIESTO).read_text(encoding='utf-8'))
    if manifiesto.get('politica') != 'gatv2':
        raise PoliticaError('Solo la política GATv2 se aplica a redes no vistas: la de MaskablePPO tiene el espacio de '
                            'acciones de su red de entrenamiento.')
    if manifiesto.get('observacion') not in OBSERVACIONES:
        # 114:RF-107: la de antes no cabe en este actor (``load_state_dict`` fallaría por su dimensión, sin decir por
        # qué) y, con la misma dimensión, puntuaría las obras con rasgos de otro orden: no se abre ni se adapta.
        raise PoliticaError(f'La política de {carpeta} se entrenó con otra observación '
                            f"({manifiesto.get('observacion') or 'sin los multiplicadores'}) y la de ahora "
                            f'({OBSERVACION}) da el escalón de la escalera de cada obra y sus magnitudes: '
                            'vuelva a entrenarla.')
    if (list(manifiesto.get('tipos_obra') or []) != list(TIPOS_OBRA)
            or list(manifiesto.get('magnitudes_obra') or []) != list(MAGNITUDES_OBRA)):
        raise PoliticaError(f"La política de {carpeta} ve las obras como {manifiesto.get('tipos_obra')} con "
                            f"{manifiesto.get('magnitudes_obra')}, y la escalera de ahora las da como "
                            f'{list(TIPOS_OBRA)} con {list(MAGNITUDES_OBRA)}: vuelva a entrenarla.')
    # 114:RF-113: la que vuelve de Colab entrenada con otras reglas del conversor no se abre (puerta y web).
    motivo = motivo_de_reglas(manifiesto, f'La política de {carpeta}')
    if motivo:
        raise PoliticaError(motivo)
    pesos = carpeta / PESOS
    if not pesos.is_file() or huella_fichero(pesos) != manifiesto.get('huella_pesos'):
        raise PoliticaError(f'{pesos}: los pesos no son los del manifiesto del modelo.')
    import torch

    politica = crear_politica(int(manifiesto['ocultas']), int(manifiesto['cabezas']),
                              fases=manifiesto['observacion'] == OBSERVACION_FASES)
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

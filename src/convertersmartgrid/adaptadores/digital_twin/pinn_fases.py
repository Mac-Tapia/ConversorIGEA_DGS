"""La PINN del gemelo por fases: la arquitectura ``csg3f`` (spec 082, RF-69 a RF-79).

La física de ``csg`` y ``csg2`` es equilibrada de secuencia positiva (``contratos_fisicos.REPRESENTACION``): un episodio
de flujo desequilibrado (``iopt_net``) se bloqueaba y las redes con ramas de una y dos fases no enseñaban a la PINN. En
Pisco hay 1 057 ramas así y DIgSILENT, desequilibrado, da unas dos veces la caída del flujo equilibrado (082, ampliación
del 2026-12-03). ``csg3f`` es opcional y no toca a las otras dos:

- su base es el flujo por fases del gemelo (``flujo_fases.resolver_red``, power-grid-model con ``symmetric=False``), el
  mismo con que el oráculo de obras mide las variantes (082:RF-21);
- da tres tensiones y tres ángulos por barra y solo corrige las fases que la barra tiene: el resto queda en su base;
- su pérdida mide los datos en cada fase medida y el balance de potencia de cada fase de cada barra, con la impedancia
  propia y mutua de cada rama a partir de sus secuencias positiva y cero, Zs = (Z0 + 2·Z1)/3 y Zm = (Z0 − Z1)/3
  (Kersting, *Distribution System Modeling and Analysis*, cap. 4 y 6, doi 10.1201/9781315120782), que es lo que resuelve
  power-grid-model con ``r0``/``x0``;
- se juzga por la fase mínima de cada barra y la fase más cargada de cada rama (082:RF-22), así que ``v`` sigue siendo una
  tensión por barra y todas las puertas de siempre (045, 071, 044 por familia, 081:RF-96) valen sin cambiar.

La red es la MPNN de ``csg`` con una capa más de rasgos por fase y seis salidas. Es la línea de PowerFlowMultiNet (Ghamizi
et al., arXiv:2403.00892, una capa del multigrafo por fase) y de la estimación trifásica con la Y multifase de Wu,
Scaglione et al. (PowerUp 2026): aquí la Y multifase entra en la pérdida y la base, no en el mensaje.
"""
from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Any

import numpy as np

from . import muestra_radial as mr
from .contratos_fisicos import VERSIONES_GRAFO, validar_alcance_fisico
from .escenarios import familia
from .flujo_fases import Z0_ABIERTA, DatosFases, resolver_red, tiene_letras

#: Nombre de la arquitectura (082:RF-69): ``oraculo.ARQUITECTURAS`` la incluye.
ARQUITECTURA = mr.ARQUITECTURA_FASES
#: Desfase de cada fase en secuencia directa: la red aprende ángulos relativos a su fase, todos cerca de los de A.
DESFASE = np.array([0.0, -2.0 * math.pi / 3.0, 2.0 * math.pi / 3.0])
#: El motivo de ``contratos_fisicos`` que ``csg3f`` deja de aplicar cuando el grafo trae sus fases (082:RF-73).
MOTIVO_DESEQUILIBRADO = 'flujo desequilibrado (iopt_net)'
SIN_TENSIONES_POR_FASE = ('flujo desequilibrado sin las tensiones de cada fase (m:u:A/B/C): la tensión de una barra '
                          'de una o dos fases no dice cuál es su fase mínima')
CALCULADA_EQUILIBRADA = ('red con ramas de una o dos fases calculada equilibrada (iopt_net = 0): DIgSILENT no calcula '
                         'sus SED monofásicas y sus tensiones no enseñan el flujo por fases')
RASGOS_NODO = ('log10_kv', 'p_pu', 'q_pu', 'fuente', 'consigna',
               'v_base_a', 'v_base_b', 'v_base_c', 'theta_base_a', 'theta_base_b', 'theta_base_c',
               'fase_a', 'fase_b', 'fase_c', 'p_a', 'p_b', 'p_c', 'q_a', 'q_b', 'q_c')
RASGOS_RAMA = ('log10_z1', 'angulo_z1', 'log10_inom', 'log10_z0', 'angulo_z0', 'pasa_secuencia_cero')
SALIDAS = 6


def es_por_fases(arquitectura: str | None) -> bool:
    """Si la arquitectura es la de la PINN por fases."""
    return arquitectura == ARQUITECTURA


def declara_fases(grafo: Mapping[str, Any]) -> bool:
    """Si el grafo trae las letras de fase de sus barras (082:RF-19) o, rehecho de una muestra, sus fases (RF-79)."""
    return 'fases_muestra' in grafo or any('letras' in d for d in (grafo.get('nodos') or {}).values())


def bloqueos(grafo: Mapping[str, Any]) -> tuple[str, ...]:
    """Lo que ``csg3f`` no sabe calcular de este grafo: lo de ``validar_alcance_fisico`` salvo el flujo desequilibrado,
    si el grafo trae sus fases (082:RF-73). Un grafo rehecho trae ya los motivos de su original."""
    motivos = validar_alcance_fisico(grafo)
    if 'bloqueos_heredados' in grafo or not declara_fases(grafo):
        return motivos
    return tuple(x for x in motivos if not x.startswith(MOTIVO_DESEQUILIBRADO))


def _iopt_net(grafo: Mapping[str, Any]) -> Any:
    return ((grafo.get('controles') or {}).get('comldf') or {}).get('iopt_net')


def equilibrados(m: mr.Muestra) -> DatosFases:
    """Los ``DatosFases`` de una red sin letras: tres fases en cada barra, la carga por igual y Z0 = Z1 (082:RF-20)."""
    n, e = len(m.ids), int(m.aristas.shape[1])
    tercio = np.full((n, 3), 1.0 / 3.0)
    return DatosFases(np.ones((n, 3), dtype=bool), tercio, tercio.copy(), np.full(e, complex('nan')),
                      np.ones(e, dtype=bool), np.zeros(n, dtype=complex))


def datos_de(m: mr.Muestra) -> DatosFases:
    """Las fases de la muestra; las de una red equilibrada si su grafo no las trae."""
    return m.fases if m.fases is not None else equilibrados(m)


def fases_de_muestra(m: mr.Muestra) -> dict[str, Any] | None:
    """Las fases de la muestra para el grafo que se rehace de ella (082:RF-79), por nodo y por rama, en JSON."""
    d = m.fases
    if d is None:
        return None
    nodos = {n: {'presentes': [bool(x) for x in d.presentes[i]], 'patron_p': [float(x) for x in d.patron_p[i]],
                 'patron_q': [float(x) for x in d.patron_q[i]], 'y0': [float(d.y0_tierra[i].real),
                                                                      float(d.y0_tierra[i].imag)]}
             for i, n in enumerate(m.ids)}
    ramas: dict[str, Any] = {}
    for k, rama in enumerate(m.ramas):
        z0 = d.z0[k]
        ramas.setdefault(rama, {'z0': [float(z0.real), float(z0.imag)] if np.isfinite(z0) else None,
                                'paso': bool(d.paso_cero[k])})
    return {'nodos': nodos, 'ramas': ramas}


def _restaurar(m: mr.Muestra, serie: Mapping[str, Any]) -> DatosFases:
    nodos, ramas = serie['nodos'], serie['ramas']
    presentes = np.array([nodos[n]['presentes'] for n in m.ids], dtype=bool)
    patron_p = np.array([nodos[n]['patron_p'] for n in m.ids], dtype=float)
    patron_q = np.array([nodos[n]['patron_q'] for n in m.ids], dtype=float)
    y0 = np.array([complex(*nodos[n]['y0']) for n in m.ids], dtype=complex)
    z0 = np.array([complex(*ramas[r]['z0']) if (ramas.get(r) or {}).get('z0') is not None else complex('nan')
                   for r in m.ramas], dtype=complex)
    paso = np.array([bool((ramas.get(r) or {}).get('paso', True)) for r in m.ramas], dtype=bool)
    return DatosFases(presentes, patron_p, patron_q, z0, paso, y0)


def _valores_locales(valores: Any) -> list[float]:
    """Las tensiones de una barra en el orden de sus fases (``m:u:A``, ``m:u:B``, ``m:u:C`` de DIgSILENT): la primera es
    la de su primera fase, también en una barra de una o dos fases (054:RF-3)."""
    if isinstance(valores, Mapping):
        valores = [valores.get(x) for x in 'ABC']
    return [float(u) for u in valores or [] if u is not None and math.isfinite(float(u)) and float(u) > 0]


def _etiquetas(m: mr.Muestra, datos: DatosFases, tensiones: Mapping[str, float],
               tensiones_fases: Mapping[str, Any] | None) -> np.ndarray:
    """La tensión medida de cada fase (barras × 3, ``nan`` sin medida). Sin las de cada fase, la de la barra en todas
    sus fases: solo vale para una red equilibrada (``por_que_no_ensena`` lo exige)."""
    v3 = np.full((len(m.ids), 3), np.nan)
    for i, nombre in enumerate(m.ids):
        presentes = np.flatnonzero(datos.presentes[i])
        if tensiones_fases is not None:
            for k, u in zip(presentes, _valores_locales(tensiones_fases.get(nombre)), strict=False):
                v3[i, k] = u
        elif float(tensiones.get(nombre) or 0.0) > 0:
            v3[i, presentes] = float(tensiones[nombre])
    v3[~m.alimentado] = np.nan                       # 045:RF-5: una barra sin fuente no enseña
    return v3


def muestra_por_fases(grafo: Mapping[str, Any], tensiones: Mapping[str, float] | None = None, familia_: str = '',
                      tensiones_fases: Mapping[str, Any] | None = None) -> mr.Muestra:
    """La ``Muestra`` de ``csg3f``: la de siempre, con los bloqueos de ``bloqueos``, las fases del grafo rehecho y las
    etiquetas de cada fase. La etiqueta de la barra es la mínima de sus fases (082:RF-72), y solo si están todas."""
    m = mr.muestra(grafo, tensiones, familia_)
    m.bloqueos = bloqueos(grafo)
    if m.fases is None and grafo.get('fases_muestra'):
        m.fases = _restaurar(m, grafo['fases_muestra'])
    if tensiones is not None:
        datos = datos_de(m)
        v3 = _etiquetas(m, datos, tensiones, tensiones_fases)
        medidas = np.isfinite(v3)
        completas = (medidas | ~datos.presentes).all(axis=1) & medidas.any(axis=1)
        minima = np.where(medidas, v3, np.inf).min(axis=1)
        m.v_fases = v3
        m.v = np.where(completas, minima, 0.0)
        m.mascara = completas & m.alimentado
    return m


def por_que_no_ensena(e) -> str | None:
    """Por qué un episodio no enseña a ``csg3f``; ``None`` si enseña (082:RF-73 a RF-75)."""
    grafo = (e.topologia or {}).get('grafo')
    tensiones = e.flujo.get('tensiones') or {}
    if not grafo or not tensiones.get('valores'):
        return 'sin grafo o sin tensiones'
    # 082:RF-85: la campaña del 06-12 se capturó con el grafo de la versión 3, antes de las tomas efectivas (versión 4);
    # sus muestras desequilibradas siguen enseñando a `csg3f`, como a los demás modelos.
    if grafo.get('version') not in VERSIONES_GRAFO:
        return f"grafo de la versión {grafo.get('version')}, anterior a la {min(VERSIONES_GRAFO)}"
    motivos = bloqueos(grafo)
    if motivos:
        return f'física no representada: {motivos[0]}'
    if tiene_letras(grafo):
        if not _iopt_net(grafo):
            return CALCULADA_EQUILIBRADA
        if not tensiones.get('fases'):
            return SIN_TENSIONES_POR_FASE
    return None


def muestra_de_episodio(e) -> mr.Muestra | None:
    """La muestra de ``csg3f`` de un episodio que enseña; ``None`` si no (``por_que_no_ensena``)."""
    if por_que_no_ensena(e) is not None:
        return None
    tensiones = e.flujo['tensiones']
    m = muestra_por_fases(e.topologia['grafo'], tensiones['valores'],
                          familia({'nativo': e.nativo, 'accion': e.accion, 'topologia': e.topologia}),
                          tensiones.get('fases'))
    m.proyecto = str((e.nativo or {}).get('project') or '')
    return m


def muestra_de_fila(fila: Mapping[str, Any]) -> mr.Muestra:
    """La muestra de una fila del paquete de Colab (082:RF-78), con las tensiones de cada fase si las trae."""
    return muestra_por_fases(fila['grafo'], fila['tensiones'], fila.get('familia') or '', fila.get('tensiones_fases'))


def comprobar_paquete(del_paquete: str, pedida: str) -> None:
    """082:RF-78: un paquete preparado para ``csg3f`` lleva episodios desequilibrados y las tensiones de cada fase, que
    ``csg`` y ``csg2`` no saben leer; uno de otra arquitectura no los lleva. Se rechaza antes de entrenar."""
    if es_por_fases(del_paquete) != es_por_fases(pedida):
        raise ValueError(f'el paquete se preparó para {del_paquete} y se pide {pedida}: un paquete {ARQUITECTURA} lleva '
                         'los episodios desequilibrados y las tensiones de cada fase, y los de otra arquitectura no; '
                         f'prepárelo de nuevo con --arquitectura {pedida}')


# ------------------------------------------------------------------ la base y la física por fases
def _envolver(angulo: np.ndarray) -> np.ndarray:
    return np.angle(np.exp(1j * angulo))


def base_por_fases(m: mr.Muestra, exponente: float = 0.0) -> tuple[np.ndarray, np.ndarray]:
    """La tensión y el ángulo de cada fase de la base (barras × 3), calculados una vez (082:RF-69).

    El ángulo es relativo a su fase (``DESFASE``). Sin fases, o sin power-grid-model, ``resolver_red`` da el equilibrado y
    las tres fases son la misma. Si el flujo no converge, la física de ``ModeloMallado`` (que cae al barrido radial,
    045:RF-14), nunca ceros.
    """
    clave = float(exponente)
    if m.base_fases is not None and m.base_fases[0] == clave:
        return m.base_fases[1], m.base_fases[2]
    sol = resolver_red(mr.sistema_de(m), m.s_carga, exponente=exponente)
    if sol.convergio and sol.v_fases is not None and sol.theta_fases is not None:
        v3 = np.asarray(sol.v_fases, dtype=float)
        th3 = np.where(m.alimentado[:, None], _envolver(np.asarray(sol.theta_fases) - DESFASE), 0.0)
    else:
        if sol.convergio:
            v, th = sol.v, sol.theta
        else:
            p = mr.ModeloMallado(exponente=exponente).predecir_muestra(m)
            v, th = p['v'], p['theta']
        v3 = np.repeat(np.asarray(v, dtype=float)[:, None], 3, axis=1)
        th3 = np.repeat(np.asarray(th, dtype=float)[:, None], 3, axis=1)
    m.base_fases = (clave, v3, th3)
    return v3, th3


def _constantes(m: mr.Muestra) -> dict[str, Any]:
    """Lo fijo del balance por fases: las ramas que no son acopladores ni unen dos nodos de una misma barra eléctrica
    (las que ``flujo_fases`` pone en power-grid-model), su admitancia de secuencia positiva y cero, la carga de cada fase
    y lo que va a tierra en cada barra."""
    datos = datos_de(m)
    grupo, real, exigir, n = mr.barras_electricas(m)
    a, b = m.aristas
    with np.errstate(divide='ignore', invalid='ignore'):
        y1 = 1.0 / m.z
        z0 = np.where(np.isfinite(datos.z0), datos.z0, m.z)
        # power-grid-model: la secuencia cero de la rama, Z0·ru·rw, sin el π de la relación; si no pasa, abierta.
        y0 = np.where(datos.paso_cero, 1.0 / (z0 * m.ru * m.rw), 2.0 / Z0_ABIERTA)
    return {'datos': datos, 'grupo': grupo, 'exigir': exigir, 'n': n, 'usar': real & (grupo[a] != grupo[b]),
            'y1': y1, 'y0': y0, 's3': datos.por_fase(m.s_carga), 'sh1': np.conj(m.s_shunt), 'sh0': datos.y0_tierra}


def _complejas(v3: np.ndarray, th3: np.ndarray) -> np.ndarray:
    return np.asarray(v3, dtype=float) * np.exp(1j * (np.asarray(th3, dtype=float) + DESFASE))


def _corrientes(c: Mapping[str, Any], m: mr.Muestra, V: np.ndarray) -> np.ndarray:
    """La corriente de cada fase que sale del origen de cada arista (aristas × 3, p.u.).

    Y_abc = y1·I + (y0 − y1)/3·J: la secuencia positiva con el π exacto de la relación (como ``oraculo.residuo``) y la
    componente cero cambiada por la de la secuencia cero de la rama.
    """
    a, b = m.aristas
    ru, rw = m.ru[:, None], m.rw[:, None]
    with np.errstate(divide='ignore', invalid='ignore', over='ignore'):
        d = (V[a] / ru - V[b] / rw) / ru
        cero = c['y0'] * (V[a].mean(axis=1) - V[b].mean(axis=1)) - c['y1'] * d.mean(axis=1)
        return c['y1'][:, None] * d + cero[:, None]


def residuo_fases(m: mr.Muestra, v3: np.ndarray, th3: np.ndarray, exponente: float = 0.0) -> np.ndarray:
    """|ΔS| de cada fase de la barra eléctrica de cada nodo (nodos × 3, p.u. de potencia trifásica); 0 en las fuentes.

    Con las tres fases iguales es ``oraculo.residuo``: la potencia de cada fase va multiplicada por tres.
    """
    c = _constantes(m)
    V = _complejas(v3, th3)
    i = _corrientes(c, m, V)
    corriente = np.zeros((len(m.ids), 3), dtype=complex)
    np.add.at(corriente, m.aristas[0][c['usar']], i[c['usar']])
    i_tierra = c['sh1'][:, None] * V + ((c['sh0'] - c['sh1']) * V.mean(axis=1))[:, None]
    s = V * np.conj(corriente + i_tierra) + 3.0 * c['s3'] * np.abs(v3) ** exponente
    s_barra = np.zeros((c['n'], 3), dtype=complex)
    np.add.at(s_barra, c['grupo'], s)
    return np.where(c['exigir'][:, None], np.abs(s_barra), 0.0)[c['grupo']]


def corrientes_fase(m: mr.Muestra, v3: np.ndarray, th3: np.ndarray) -> np.ndarray:
    """|I| de la fase más cargada de cada arista (p.u. de la corriente base, como ``inom``) (082:RF-22, RF-72)."""
    return np.abs(_corrientes(_constantes(m), m, _complejas(v3, th3))).max(axis=1)


def v_minima(m: mr.Muestra, v3: np.ndarray) -> np.ndarray:
    """La tensión de cada barra: la mínima de sus fases; 0 sin fuente (082:RF-22)."""
    minima = np.where(datos_de(m).presentes, v3, np.inf).min(axis=1)
    return np.where(m.alimentado & np.isfinite(minima), minima, 0.0)


# ------------------------------------------------------------------ la red y sus entradas
def parametros(cfg) -> int:
    """Parámetros de un miembro de ``crear_red`` sin construirla (027:RF-33), como ``oraculo._parametros``."""
    h, k = cfg.ocultas, cfg.pasos
    dn, de = len(RASGOS_NODO), len(RASGOS_RAMA)
    entrada = (dn * h + h) + (h * h + h)
    por_paso = ((2 * h + de) * h + h) + (h * h + h) + (6 * h * h + 6 * h)
    salida = (h * h + h) + (SALIDAS * h + SALIDAS)
    return entrada + k * por_paso + salida


def crear_red(ocultas: int = 64, pasos: int = 8):
    """La MPNN de ``csg`` con los rasgos por fase y seis salidas: tres tensiones y tres ángulos (082:RF-70)."""
    torch = mr.torch_ml()
    nn = torch.nn
    por_nodo, por_rama = len(RASGOS_NODO), len(RASGOS_RAMA)

    class RedFases(nn.Module):
        def __init__(self):
            super().__init__()
            self.entrada = nn.Sequential(nn.Linear(por_nodo, ocultas), nn.SiLU(), nn.Linear(ocultas, ocultas))
            self.mensaje = nn.ModuleList(nn.Sequential(nn.Linear(2 * ocultas + por_rama, ocultas), nn.SiLU(),
                                                       nn.Linear(ocultas, ocultas)) for _ in range(pasos))
            self.actualiza = nn.ModuleList(nn.GRUCell(ocultas, ocultas) for _ in range(pasos))
            self.salida = nn.Sequential(nn.Linear(ocultas, ocultas), nn.SiLU(), nn.Linear(ocultas, SALIDAS))
            # 045:RF-15: la corrección empieza en cero y el híbrido, en la física (ReZero, como ``csg``).
            nn.init.zeros_(self.salida[-1].weight)
            nn.init.zeros_(self.salida[-1].bias)

        def forward(self, x, aristas, e):
            h = self.entrada(x)
            a, b = aristas
            for msg, upd in zip(self.mensaje, self.actualiza, strict=True):
                m = msg(torch.cat([h[a], h[b], e], dim=1))
                h = upd(torch.zeros_like(h).index_add_(0, b, m), h)
            out = self.salida(h)
            # Híbrido como ``csg``, fase a fase; una fase que la barra no tiene no se corrige (082:RF-70).
            base_v, base_th, presentes = x[:, 5:8], x[:, 8:11], x[:, 11:14]
            v = base_v + 0.1 * torch.tanh(out[:, :3]) * presentes
            th = base_th + 0.2 * torch.tanh(out[:, 3:]) * presentes
            es_fuente = (x[:, 3] > 0.5)[:, None]
            return torch.where(es_fuente, x[:, 4:5].expand_as(v), v), torch.where(es_fuente, base_th, th)

    return RedFases()


def entradas(m: mr.Muestra, exponente: float = 0.0) -> tuple[np.ndarray, np.ndarray]:
    """Los rasgos de ``RASGOS_NODO`` y ``RASGOS_RAMA`` en NumPy."""
    v3, th3 = base_por_fases(m, exponente)
    datos = datos_de(m)
    s3 = 3.0 * datos.por_fase(m.s_carga)
    x = np.concatenate([m.x, v3, th3, datos.presentes.astype(float), s3.real, s3.imag], axis=1)
    z0 = np.where(np.isfinite(datos.z0), datos.z0, m.z)
    e = np.stack([np.log10(np.abs(m.z) + 1e-9), np.angle(m.z), np.log10(m.inom + 1e-6),
                  np.log10(np.abs(z0) + 1e-9), np.angle(z0), datos.paso_cero.astype(float)], axis=1)
    return x, e.reshape(-1, len(RASGOS_RAMA))


def tensores(m: mr.Muestra, disp, cfg):
    """``oraculo._tensores_de`` para ``csg3f``."""
    torch = mr.torch_ml()
    x, e = entradas(m, cfg.exponente_carga)
    return (torch.tensor(x, dtype=torch.float32, device=disp),
            torch.tensor(m.aristas, dtype=torch.long, device=disp),
            torch.tensor(e, dtype=torch.float32, device=disp))


def objetivo_y_mascara(m: mr.Muestra) -> tuple[np.ndarray, np.ndarray]:
    """Las tensiones de cada fase que enseñan (barras × 3) y en qué fases las hay (082:RF-71)."""
    datos = datos_de(m)
    if m.v_fases is not None:
        objetivo = np.array(m.v_fases, dtype=float)
    elif m.v is not None and m.mascara is not None:
        objetivo = np.where(m.mascara[:, None], np.repeat(m.v[:, None], 3, axis=1), np.nan)
    else:
        objetivo = np.full((len(m.ids), 3), np.nan)
    mascara = np.isfinite(objetivo) & datos.presentes & m.alimentado[:, None]
    return np.nan_to_num(objetivo), mascara


def fisica(m: mr.Muestra, disp, exponente: float = 0.0, dtype=None) -> dict:
    """``oraculo._fisica`` por fases: los tensores fijos del balance de cada fase, creados una vez. Las claves de índice
    (``a``, ``b``, ``grupo``) y las demás por nodo, barra o arista son las que ``oraculo.juntar_lote`` sabe desplazar."""
    torch = mr.torch_ml()
    dtype = dtype or torch.float32
    complejo = torch.complex128 if dtype == torch.float64 else torch.complex64
    c = _constantes(m)
    usar = c['usar']

    def t(x, d=dtype):
        return torch.tensor(np.asarray(x), dtype=d, device=disp)

    return {'fases3': True, 'a': t(m.aristas[0][usar], torch.long), 'b': t(m.aristas[1][usar], torch.long),
            'y1': t(c['y1'][usar], complejo), 'y0': t(c['y0'][usar], complejo),
            'ru': t(m.ru[usar]), 'rw': t(m.rw[usar]),
            's3': t(c['s3'], complejo), 'sh1': t(c['sh1'], complejo), 'sh0': t(c['sh0'], complejo),
            'grupo': t(c['grupo'], torch.long), 'n': c['n'], 'exigir': t(c['exigir'], torch.bool),
            'exponente': exponente, 'fuente': t(m.fuente, torch.bool), 'consigna': t(m.x[:, 4]),
            'alimentado': t(m.alimentado, torch.bool),
            'cuenta': t(np.bincount(c['grupo'], minlength=c['n']))}


def item(m: mr.Muestra, disp, cfg) -> tuple:
    """Lo que ``oraculo._entrenar_en`` prepara de una muestra ``csg3f``: física, entradas, objetivo y máscara (n × 3)."""
    torch = mr.torch_ml()
    objetivo, mascara = objetivo_y_mascara(m)
    return (fisica(m, disp, cfg.exponente_carga), *tensores(m, disp, cfg),
            torch.tensor(objetivo, dtype=torch.float32, device=disp), torch.tensor(mascara, device=disp))


def _balance(f: dict, v, th):
    """ΔS de cada fase de cada barra eléctrica (barras × 3, complejo), con gradiente: ``residuo_fases`` en PyTorch."""
    torch = mr.torch_ml()
    desfase = torch.tensor(DESFASE, dtype=v.dtype, device=v.device)
    V = torch.polar(v, th + desfase)
    a, b = f['a'], f['b']
    ru, rw = f['ru'][:, None], f['rw'][:, None]
    d = (V[a] / ru - V[b] / rw) / ru
    i = f['y1'][:, None] * d + (f['y0'] * (V[a].mean(dim=1) - V[b].mean(dim=1)) - f['y1'] * d.mean(dim=1))[:, None]
    corriente = torch.zeros_like(V).index_add_(0, a, i.to(V.dtype))
    i_tierra = f['sh1'][:, None] * V + ((f['sh0'] - f['sh1']) * V.mean(dim=1))[:, None]
    s = V * (corriente + i_tierra).conj() + 3.0 * f['s3'] * (v.abs() ** f['exponente'])
    return torch.zeros((f['n'], 3), dtype=s.dtype, device=v.device).index_add_(0, f['grupo'], s)


def _fronteras_por_nodo(f: dict, v, th):
    """La suma de los errores de frontera de cada nodo y cuántos son (045:RF-5, RF-6), en cada fase."""
    torch = mr.torch_ml()
    fuente, vivo, grupo, cuenta = f['fuente'], f['alimentado'], f['grupo'], f['cuenta']
    media = torch.zeros((f['n'], 3), dtype=v.dtype, device=v.device).index_add_(0, grupo, v) \
        / cuenta.clamp(min=1)[:, None]
    en_barra = (cuenta[grupo] > 1) & vivo
    cero = torch.zeros(v.shape[0], dtype=v.dtype, device=v.device)
    suma = (torch.where(fuente, ((v - f['consigna'][:, None]) ** 2 + th ** 2).sum(dim=1), cero)
            + torch.where(~vivo, (v ** 2 + th ** 2).sum(dim=1), cero)
            + torch.where(en_barra, ((v - media[grupo]) ** 2).sum(dim=1), cero))
    errores = 6 * fuente.to(v.dtype) + 6 * (~vivo).to(v.dtype) + 3 * en_barra.to(v.dtype)
    return suma, errores


def terminos(f: dict, v, th, objetivo, mascara) -> dict:
    """``oraculo._terminos_torch`` por fases: datos en cada fase medida, balance de cada fase y fronteras (082:RF-71)."""
    torch = mr.torch_ml()
    s = _balance(f, v, th)
    cuadrado = (s.real ** 2 + s.imag ** 2)[f['exigir']]
    suma, errores = _fronteras_por_nodo(f, v, th)
    k = errores.sum()
    return {'datos': ((v - objetivo)[mascara] ** 2).mean(),
            'fisica': cuadrado.mean() if cuadrado.numel() else cuadrado.sum(),
            'fronteras': suma.sum() / k if float(k) > 0 else torch.zeros((), dtype=v.dtype, device=v.device)}


def terminos_por_grafo(f: dict, v, th, objetivo, mascara) -> dict:
    """``oraculo.terminos_por_grafo`` por fases: los términos de cada grafo de un lote (082:RF-33, RF-71)."""
    torch = mr.torch_ml()
    grafos, nodo, barra = f['grafos'], f['grafo_nodo'], f['grafo_barra']
    por_fase = nodo[:, None].expand_as(mascara)
    datos, cuenta_datos = mr.media_por_grafo(((v - objetivo) ** 2)[mascara], por_fase[mascara], grafos)
    s = _balance(f, v, th)
    exigir = f['exigir']
    cuadrado = (s.real ** 2 + s.imag ** 2)[exigir].reshape(-1)
    fisica_, _ = mr.media_por_grafo(cuadrado, barra[exigir].repeat_interleave(3), grafos)
    suma, errores = _fronteras_por_nodo(f, v, th)
    sg = torch.zeros(grafos, dtype=v.dtype, device=v.device).index_add_(0, nodo, suma)
    kg = torch.zeros(grafos, dtype=v.dtype, device=v.device).index_add_(0, nodo, errores)
    fronteras = torch.where(kg > 0, sg / kg.clamp(min=1), torch.zeros_like(sg))
    return {'datos': datos, 'fisica': fisica_, 'fronteras': fronteras, 'con_datos': cuenta_datos > 0}


def residuo_medio(f: dict, v, th) -> float:
    """La media por nodo del residuo de su peor fase (p.u.), la de la puerta (``residuo_fases``), sin gradiente."""
    torch = mr.torch_ml()
    with torch.no_grad():
        s = _balance(f, v, th).abs() * f['exigir'].to(v.dtype)[:, None]
        return float(s.max(dim=1).values[f['grupo']].mean()) if f['grupo'].numel() else 0.0


def normalizacion(muestras: Sequence[mr.Muestra], exponente: float = 0.0) -> tuple[float, float]:
    """``oraculo.normalizacion_objetivo`` por fases (082:RF-34): V_DIgSILENT − V_base en cada fase medida."""
    diferencias = []
    for m in muestras:
        objetivo, mascara = objetivo_y_mascara(m)
        diferencias.append((objetivo - base_por_fases(m, exponente)[0])[mascara])
    todas = np.concatenate(diferencias) if diferencias else np.zeros(0)
    if not todas.size:
        return 0.0, mr.PISO_DESVIACION_OBJETIVO
    return float(todas.mean()), max(float(todas.std()), mr.PISO_DESVIACION_OBJETIVO)


# ------------------------------------------------------------------ la predicción
def _imponer(m: mr.Muestra, v3: np.ndarray, th3: np.ndarray, base: tuple[np.ndarray, np.ndarray]):
    """``oraculo.imponer_fronteras`` por fases: las fases que la barra no tiene, en su base; la consigna y el ángulo 0 en
    las barras de una fuente; 0 sin fuente."""
    presentes = datos_de(m).presentes
    v3 = np.where(presentes, v3, base[0])
    th3 = np.where(presentes, th3, base[1])
    sis = mr.sistema_de(m)
    fijas = sis.fuente[sis.indice]
    v3[fijas] = np.real(sis.consigna[sis.indice][fijas])[:, None]
    th3[fijas] = 0.0
    v3[~m.alimentado], th3[~m.alimentado] = 0.0, 0.0
    return v3, th3


def acotar(m: mr.Muestra, v3, th3, base, tope: float, exponente: float = 0.0):
    """``oraculo.acotar_correccion`` por fases (045:RF-16): la mayor fracción de la corrección cuyo residuo medio de la
    peor fase no pasa del tope; si la base ya pasa, su residuo es el listón."""
    r = residuo_fases(m, v3, th3, exponente).max(axis=1)
    if float(np.mean(r)) <= tope:
        return v3, th3, 1.0, r
    vb, tb = _imponer(m, base[0].copy(), base[1].copy(), base)
    r_base = residuo_fases(m, vb, tb, exponente).max(axis=1)
    limite = max(tope, float(np.mean(r_base)))
    for escala in mr.ESCALAS_DE_CORRECCION[1:-1]:
        va, ta = _imponer(m, vb + escala * (v3 - vb), tb + escala * (th3 - tb), base)
        ra = residuo_fases(m, va, ta, exponente).max(axis=1)
        if float(np.mean(ra)) <= limite:
            return va, ta, escala, ra
    return vb, tb, 0.0, r_base


def predecir(oraculo, grafo: Mapping[str, Any], respaldo_fisico: bool = True) -> dict[str, Any]:
    """``OraculoPINN.predecir`` de ``csg3f`` (082:RF-72): ``v`` es la mínima de las fases de cada barra y ``theta`` el
    ángulo de su fase A, como ``flujo_fases``; ``v_fases``, ``theta_fases`` y la corriente de la fase más cargada de cada
    arista (``corrientes_fase``, y la de la base en ``corrientes_fase_base``) van aparte."""
    torch = mr.torch_ml()
    cfg = oraculo.cfg
    m = muestra_por_fases(grafo)
    redes, disp = oraculo._redes()
    x, ar, e = tensores(m, disp, cfg)
    with torch.no_grad():
        salidas = [red(x, ar, e) for red in redes]
    vs = np.stack([s[0].cpu().numpy().astype(float) for s in salidas])
    ths = np.stack([s[1].cpu().numpy().astype(float) for s in salidas])
    base = base_por_fases(m, cfg.exponente_carga)
    v3, th3 = _imponer(m, vs.mean(axis=0), ths.mean(axis=0), base)
    v3, th3, escala, r = acotar(m, v3, th3, base, cfg.residuo_tope, cfg.exponente_carga)
    motivos = oraculo.fuera_de_dominio(m)
    respaldo = bool(motivos) and respaldo_fisico
    if respaldo:
        v3, th3 = _imponer(m, base[0].copy(), base[1].copy(), base)
        r, escala = residuo_fases(m, v3, th3, cfg.exponente_carga).max(axis=1), 0.0
    sigma = np.stack([v_minima(m, vk) for vk in vs]).std(axis=0)
    semiancho = None if oraculo.cuantil is None else oraculo.cuantil * (sigma + mr.EPS_CONFORME)
    vb, tb = _imponer(m, base[0].copy(), base[1].copy(), base)
    return {'ids': m.ids, 'v': v_minima(m, v3), 'theta': th3[:, 0], 'incertidumbre': sigma, 'intervalo_pu': semiancho,
            'cobertura': cfg.cobertura if semiancho is not None and oraculo.cobertura_justificada else None,
            'residuo': r, 'fuera_de_dominio': bool(motivos), 'escala_correccion': escala, 'respaldo_fisico': respaldo,
            'fraccion_fuera_de_dominio': mr.fraccion_fuera_de_rango(m, oraculo.dominio), 'motivos': motivos,
            'modelo': oraculo.nombre, 'version': oraculo.version,
            'v_fases': v3, 'theta_fases': np.where(m.alimentado[:, None], th3 + DESFASE, 0.0),
            'fases_presentes': datos_de(m).presentes, 'corrientes_fase': corrientes_fase(m, v3, th3),
            'corrientes_fase_base': corrientes_fase(m, vb, tb)}


_POR_FASES: dict[str, Any] = {}


def hay_episodios_por_fases() -> bool:
    """113:RF-149: si el búfer del gemelo tiene un episodio desequilibrado con la tensión de cada fase, que enseña a la
    PINN por fases; se recuerda mientras el índice del búfer no cambie, para no releer el búfer en cada vista.
    Vive en el gemelo (002:RF-3, 09-12) para que la web lo consulte sin un ciclo entre sus módulos.

    113:RF-172: lo que dio cada episodio, que no cambia nunca, se recuerda también entre reinicios de la web."""
    from ...dominio.util import MemoPorFichero
    from .buffer import BuferEpisodios
    try:
        bufer = BuferEpisodios()
        marca = f'{bufer.indice}:{bufer.indice.stat().st_mtime_ns if bufer.indice.exists() else 0}'
        if _POR_FASES.get('marca') != marca:
            memo = _POR_FASES.setdefault('memo', MemoPorFichero('episodios_por_fases'))
            _POR_FASES.update(marca=marca, hay=bufer.alguno(
                lambda e: por_que_no_ensena(e) is None
                and tiene_letras((e.topologia or {}).get('grafo') or {}), memo=memo))
        return bool(_POR_FASES['hay'])
    except (OSError, ValueError) as exc:          # un búfer ilegible no tumba el panel: la fila dice qué falta
        import logging
        logging.getLogger(__name__).warning('búfer del gemelo ilegible: %s', exc)
        return False

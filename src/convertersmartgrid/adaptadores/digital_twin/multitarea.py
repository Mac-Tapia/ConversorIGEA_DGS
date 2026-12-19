"""Modelo profundo de varias tareas con metaaprendizaje: cada alimentador calibrado es una tarea (118:RF-93 a RF-102).

Con las cargas conocidas, el flujo físico del gemelo ya da lo de DIgSILENT (dos sistemas reales, 2026-12-18: de 0 a
0,004 p.u. de error medio por alimentador). Lo que no se sabe de un alimentador es cuánto lleva cada SED sin medición: hoy
se reparte por kVA. Por eso el modelo parte de ese reparto y de su flujo, y aprende la corrección:

- **varias tareas** (Caruana, 1997): un codificador de grafo común y cuatro salidas, la demanda de las SED sin medición, la
  tensión de las barras de media, la carga de los tramos y las pérdidas. Sus pesos relativos se aprenden con la
  incertidumbre de cada una (Kendall, Gal y Cipolla, 2018, doi 10.1109/CVPR.2018.00781);
- **metaaprendizaje** por contexto (CAVIA: Zintgraf et al., 2019, PMLR 97:7693): la red es la misma para todos y un vector
  corto por alimentador se ajusta en pocos pasos con sus propias SED medidas, escondiendo unas y prediciéndolas con otras.

La demanda solo se enseña y se examina con SED de distribución medidas: la de una SED repartida por kVA es el propio reparto,
y acertarla no probaría nada; la de un cliente fijo es de su negocio y no dice cómo consume una SED de barrio (con ellos el
ensayo del 2026-12-18 no mejoraba nada), así que un cliente es siempre un dato conocido.
De cada SED entran también su energía facturada y su número de clientes: en 651 SED medidas de 20 alimentadores, con solo
los kVA el margen de mejora era del 9 % y con ellos del 45 %. La tensión, la carga y las pérdidas parten del flujo físico con la demanda que da el propio modelo, y la
red solo corrige lo que quede. Las salidas empiezan en cero, así que sin entrenar el modelo es el reparto por kVA y su flujo.
Nada de lo que da se escribe: es una propuesta que confirma DIgSILENT (RF-100).
"""
from __future__ import annotations

import hashlib
import json
import math
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from ...dominio.util import write_json_atomic
from .flujo import SistemaMallado
from .muestra_radial import S_BASE, Muestra, cargabilidad_de_flujo, torch_ml

ESQUEMA = 'csg.multitarea.v3'
MAGNITUDES = ('demanda', 'tension', 'carga', 'perdidas')
#: RF-99, aprobado por el usuario el 2026-12-18.
MEJORA_MINIMA = 0.10
#: Con menos SED medidas no se puede esconder una parte y comprobarla con la otra: el alimentador va sin adaptar.
MEDIDAS_PARA_ADAPTAR = 4
#: RF-101: con más barras que esto fuera del rango aprendido decide la física.
FRACCION_FUERA_MAXIMA = 0.05
#: Por debajo de esta carga (p.u. de la nominal) el tramo no limita nada y no se examina.
CARGA_MINIMA = 0.02
#: Una referencia que ya es el flujo exacto no se puede mejorar: no entra en la razón.
REFERENCIA_EXACTA = 1e-5
#: Por debajo, la carga es el cero que la calibración escribe en DIgSILENT, no una medición.
KW_MINIMO = 0.01
#: Veces sus kVA que puede dar una SED: por encima, el dato malo es el de sus kVA.
USO_MAXIMO = 1.7
POR_NODO, POR_RAMA = 17, 4


#: Partes en que el ensayo entre alimentadores (``por='alimentador'``) los reparte.
PARTES = 4


class SinTareas(ValueError):
    """No hay alimentadores calibrados con que aprender o examinar."""


@dataclass
class Tarea:
    """Un alimentador calibrado y leído de DIgSILENT en un caso. ``id`` y ``sistema`` son huellas, nunca nombres (RF-102)."""

    id: str
    sistema: str
    empresa: str
    x: np.ndarray               # nodos × 5 de ``Muestra`` (log10 kV, P, Q, fuente, consigna); P y Q no se usan
    aristas: np.ndarray
    z: np.ndarray
    inom: np.ndarray
    ru: np.ndarray
    rw: np.ndarray
    s_carga: np.ndarray         # la carga de DIgSILENT, compleja, en p.u.
    s_shunt: np.ndarray
    fuente: np.ndarray
    alimentado: np.ndarray
    v: np.ndarray               # la tensión de DIgSILENT
    mascara: np.ndarray
    kva: np.ndarray             # nodos: kVA de la SED que carga en él; 0 si no es una SED
    medida: np.ndarray          # nodos: SED de distribución cuya carga es una medición, no un reparto
    cliente: np.ndarray         # nodos: cliente fijo, siempre conocido
    kwh: np.ndarray             # nodos: energía de un mes de la SED en la fuente; 0 sin dato
    usuarios: np.ndarray        # nodos: número de clientes de la SED en la fuente; 0 sin dato
    carga_tramo: np.ndarray     # aristas: cargabilidad de DIgSILENT en p.u.; nan sin dato
    perdidas: float             # p.u.; nan sin dato
    huella: str = ''

    def sistema_mallado(self) -> SistemaMallado:
        s = getattr(self, '_sistema', None)
        if s is None:
            s = SistemaMallado(self.aristas, self.z, self.fuente, self.x[:, 4], self.alimentado, self.ru, self.rw,
                               self.s_shunt)
            self._sistema = s
        return s


_ARREGLOS = ('x', 'aristas', 'z', 'inom', 'ru', 'rw', 's_carga', 's_shunt', 'fuente', 'alimentado', 'v', 'mascara', 'kva',
             'medida', 'cliente', 'kwh', 'usuarios', 'carga_tramo')


# ---------------------------------------------------------------------------------------------- las tareas (RF-93, RF-94)
def por_que_no_es_tarea(informe: Mapping[str, Any]) -> str | None:
    """RF-94: por qué una calibración no enseña, o ``None`` si vale."""
    if not informe.get('cuadrado'):
        return 'no cuadra'
    if informe.get('cancelado'):
        return 'cancelada'
    val = informe.get('validacion_posterior_nativa') or {}
    if not val.get('correcta'):
        return 'por revisar: ' + str(val.get('status') or 'sin validar en DIgSILENT')
    return None


def _huella(*partes: Any) -> str:
    return hashlib.sha256(json.dumps(partes, sort_keys=True, default=str).encode('utf-8')).hexdigest()[:16]


def tarea_de(m: Muestra, informe: Mapping[str, Any], nombres: Mapping[str, str], flujo: Mapping[str, Any], *,
             sistema: str, sal: str, empresa: str = '',
             energia: Mapping[str, tuple[float, float]] | None = None) -> Tarea | None:
    """La tarea de un alimentador: su muestra leída de DIgSILENT con lo que su calibración dice de cada SED.

    ``energia`` da los kWh y los clientes de cada SED en la fuente. ``nombres`` da el nombre de cada barra; ``sal`` es secreta y local, para que las huellas no se puedan deshacer.
    """
    if por_que_no_es_tarea(informe) or m.v is None or m.mascara is None:
        return None
    filas = {str(s['sed']).upper(): s for s in informe.get('sed') or [] if s.get('sed')}
    kva, kwh, usuarios = np.zeros(len(m.ids)), np.zeros(len(m.ids)), np.zeros(len(m.ids))
    medida, cliente = np.zeros(len(m.ids), dtype=bool), np.zeros(len(m.ids), dtype=bool)
    for i, n in enumerate(m.ids):
        s = filas.get(str(nombres.get(n) or '').upper().removesuffix('_BT'))
        # 0 kW con un cliente: otro transformador suyo, con toda su carga puesta en el primero. Ni se mide ni se reparte.
        if s is None or m.s_carga[i].real * S_BASE * 1000.0 < KW_MINIMO:
            continue
        propia = float(s.get('kva_grupo') or s.get('kva') or 0.0)     # con los demás transformadores del mismo cliente
        fija = s.get('origen') == 'cliente'
        if fija and not s.get('medida') and not s.get('clientes'):
            continue                                                  # puesta a mano: una carga conocida, no una medición
        if fija and m.s_carga[i].real * S_BASE * 1000.0 > USO_MAXIMO * propia:
            continue                                                  # sus kVA no son esos: su uso no enseña nada
        kva[i] = propia
        kwh[i], usuarios[i] = (energia or {}).get(str(s['sed']).upper(), (0.0, 0.0))
        medida[i], cliente[i] = fija and bool(s.get('medida')), fija and not s.get('medida')
    if not (kva > 0).any():
        return None
    pct = cargabilidad_de_flujo(flujo) or {}
    carga = np.array([float(pct.get(r, np.nan)) / 100.0 for r in m.ramas])
    kw = (informe.get('perdidas') or {}).get('kw')
    perdidas = float(kw) / 1000.0 / S_BASE if isinstance(kw, (int, float)) and kw > 0 else math.nan
    return Tarea(id=_huella(sal, sistema, informe.get('feeder')), sistema=_huella(sal, 'sistema', sistema),
                 empresa=_huella(sal, 'empresa', empresa), x=m.x.copy(), aristas=m.aristas, z=m.z, inom=m.inom, ru=m.ru,
                 rw=m.rw, s_carga=m.s_carga, s_shunt=m.s_shunt, fuente=m.fuente, alimentado=m.alimentado, v=m.v,
                 mascara=m.mascara, kva=kva, medida=medida, cliente=cliente, kwh=kwh, usuarios=usuarios, carga_tramo=carga, perdidas=perdidas,
                 huella=_huella(m.aristas.tolist(), [str(c) for c in np.round(m.s_carga, 7)]))


def guardar_tareas(tareas: Sequence[Tarea], destino: Path | str) -> dict[str, Any]:
    """RF-102: el conjunto en un ``.npz`` sin ningún nombre, y su manifiesto con las huellas."""
    destino = Path(destino)
    destino.mkdir(parents=True, exist_ok=True)
    datos, meta = {}, []
    for k, t in enumerate(tareas):
        datos.update({f'{k}:{a}': getattr(t, a) for a in _ARREGLOS})
        meta.append({'id': t.id, 'sistema': t.sistema, 'empresa': t.empresa, 'huella': t.huella,
                     'perdidas': None if math.isnan(t.perdidas) else t.perdidas, 'sed': int((t.kva > 0).sum()),
                     'medidas': int(t.medida.sum())})
    with (destino / 'tareas.npz').open('wb') as f:
        np.savez_compressed(f, **datos)
    man = {'esquema': ESQUEMA, 'tareas': meta, 'sha256': hashlib.sha256((destino / 'tareas.npz').read_bytes()).hexdigest()}
    write_json_atomic(destino / 'manifiesto.json', man)
    return man


def leer_tareas(origen: Path | str) -> list[Tarea]:
    """El conjunto guardado; si sus bytes no son los del manifiesto, no se usa."""
    origen = Path(origen)
    man = json.loads((origen / 'manifiesto.json').read_text(encoding='utf-8'))
    if man.get('esquema') != ESQUEMA:
        raise ValueError(f"{origen}: el conjunto es {man.get('esquema')} y hace falta {ESQUEMA}")
    if hashlib.sha256((origen / 'tareas.npz').read_bytes()).hexdigest() != man['sha256']:
        raise ValueError(f'{origen}: las tareas no son las del manifiesto')
    with np.load(origen / 'tareas.npz', allow_pickle=False) as d:
        return [Tarea(id=f['id'], sistema=f['sistema'], empresa=f['empresa'], huella=f['huella'],
                      perdidas=math.nan if f['perdidas'] is None else float(f['perdidas']),
                      **{a: d[f'{k}:{a}'] for a in _ARREGLOS}) for k, f in enumerate(man['tareas'])]


# ---------------------------------------------------------------------------------------------- lo que se sabe y la base
@dataclass
class Vista:
    """Lo que el modelo ve de una tarea con unas SED escondidas: el reparto por kVA de lo escondido y su flujo."""

    ocultas: np.ndarray         # nodos SED cuya carga no se conoce
    s: np.ndarray               # la carga supuesta
    v: np.ndarray
    theta: np.ndarray
    corriente: np.ndarray       # aristas: |I| / Inominal
    perdidas: float
    convergio: bool


def reparto_por_kva(t: Tarea, ocultas: np.ndarray) -> np.ndarray:
    """La referencia de hoy: lo que la cabecera deja a las SED sin medición, repartido por sus kVA."""
    s = t.s_carga.copy()
    if ocultas.any():
        s[ocultas] = s[ocultas].sum() * t.kva[ocultas] / t.kva[ocultas].sum()
    return s


def flujo_de(t: Tarea, s: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray, float, bool]:
    """Tensión, ángulo, corriente en p.u. de la nominal de cada arista, pérdidas y si convergió."""
    sol = t.sistema_mallado().resolver(s)
    vc = sol.v * np.exp(1j * sol.theta)
    a, b = t.aristas
    with np.errstate(divide='ignore', invalid='ignore'):
        i = np.abs((vc[a] / t.ru - vc[b] / t.rw) / (t.z * t.ru)) / t.inom
    return sol.v, sol.theta, np.where(t.inom > 0, i, np.nan), float(sol.perdidas_pu), bool(sol.convergio)


def vista(t: Tarea, escondidas: np.ndarray | None = None) -> Vista:
    """La tarea sin la carga de sus SED sin medición o, para entrenar y examinar, sin la de las medidas ``escondidas``.

    Nunca las dos a la vez: lo que lleva en DIgSILENT una SED sin medición es el reparto por kVA de su calibración, no una
    verdad. Con ellas también escondidas, el ensayo del 2026-12-18 daba por peor en los tramos (hasta un 54 %) al que
    acertaba más en las medidas (hasta un 48 %).
    """
    ocultas = (t.kva > 0) & ~t.medida & ~t.cliente if escondidas is None else escondidas & t.medida
    s = reparto_por_kva(t, ocultas)
    return Vista(ocultas, s, *flujo_de(t, s))


def sabidas(t: Tarea, w: Vista) -> np.ndarray:
    """Las SED cuya demanda se sabe de verdad: medidas o de un cliente, y sin esconder."""
    return (t.kva > 0) & (t.medida | t.cliente) & ~w.ocultas


def partir(t: Tarea, rng: np.random.Generator, fraccion: float = 0.5) -> np.ndarray:
    """Una parte sorteada de las SED medidas, para esconderla; al menos una se esconde y una queda."""
    n = np.flatnonzero(t.medida)
    salida = np.zeros(len(t.medida), dtype=bool)
    if len(n) >= 2:
        salida[rng.permutation(n)[:min(max(1, round(fraccion * len(n))), len(n) - 1)]] = True
    return salida


# ---------------------------------------------------------------------------------------------- la red
@dataclass
class Configuracion:
    ocultas: int = 48
    pasos: int = 6
    contexto: int = 8
    pasos_internos: int = 3
    paso_interno: float = 0.5
    lr: float = 2e-3
    epocas: int = 60
    semilla: int = 0
    paciencia: int = 12

    def __post_init__(self):
        if min(self.ocultas, self.pasos, self.contexto, self.epocas) < 1 or self.pasos_internos < 0:
            raise ValueError('La configuración del modelo de varias tareas pide tamaños positivos.')


def crear_red(cfg: Configuracion):
    torch = torch_ml()
    nn = torch.nn
    h = cfg.ocultas

    def salida(entra: int):
        red = nn.Sequential(nn.Linear(entra, h), nn.SiLU(), nn.Linear(h, 1))
        nn.init.zeros_(red[-1].weight)             # en cero: sin entrenar, la referencia
        nn.init.zeros_(red[-1].bias)
        return red

    class Red(nn.Module):
        def __init__(self):
            super().__init__()
            self.entrada = nn.Sequential(nn.Linear(POR_NODO + cfg.contexto, h), nn.SiLU(), nn.Linear(h, h))
            self.mensaje = nn.ModuleList(nn.Sequential(nn.Linear(2 * h + POR_RAMA, h), nn.SiLU(), nn.Linear(h, h))
                                         for _ in range(cfg.pasos))
            self.actualiza = nn.ModuleList(nn.GRUCell(h, h) for _ in range(cfg.pasos))
            self.sed, self.barra = salida(3 * h + cfg.contexto), salida(2 * h)
            self.tramo, self.total = salida(2 * h + POR_RAMA), salida(2 * h)
            self.log_var = nn.Parameter(torch.zeros(len(MAGNITUDES)))
            # Cuánto puede corregir la tensión: cinco veces el error de lo que hay en uso (``entrenar`` lo mide).
            self.register_buffer('tope_v', torch.tensor(0.05))

        def demanda(self, d, contexto):
            x, e, (a, b) = d['x'], d['e'], d['aristas']
            c = contexto.expand(x.shape[0], -1)
            n = self.entrada(torch.cat([x, c], dim=1))
            for msg, upd in zip(self.mensaje, self.actualiza, strict=True):
                n = upd(torch.zeros_like(n).index_add(0, b, msg(torch.cat([n[a], n[b], e], dim=1))), n)
            # El resumen del alimentador: una SED a cientos de tramos no ve a las medidas solo con mensajes.
            media, con, oc = n.mean(0, keepdim=True), d['conocidas'], d['ocultas']
            medidas = n[con].mean(0, keepdim=True) if bool(con.any()) else torch.zeros_like(media)
            k = int(oc.sum())
            # La demanda escondida: sus kVA por un factor aprendido, y vuelve a sumar lo que la cabecera deja.
            f = self.sed(torch.cat([n[oc], media.expand(k, -1), medidas.expand(k, -1), c[oc]], dim=1))[:, 0]
            peso = d['kva'][oc] * torch.exp(2.0 * torch.tanh(f))
            return peso / peso.sum().clamp(min=1e-12) * d['total_oculto'], (n, media, medidas)

        def resto(self, d, resumenes):
            e, (a, b), (n, media, medidas) = d['e'], d['aristas'], resumenes
            v = d['v'] + self.tope_v * torch.tanh(self.barra(torch.cat([n, media.expand(len(n), -1)], dim=1))[:, 0]) * d['libre']
            par = torch.cat([n[a] + n[b], (n[a] - n[b]).abs(), e], dim=1)
            carga = d['carga'] * torch.exp(0.3 * torch.tanh(self.tramo(par)[:, 0]))
            perdidas = d['perdidas'] * torch.exp(0.3 * torch.tanh(self.total(torch.cat([media, medidas], dim=1))[0, 0]))
            return {'tension': v, 'carga': carga, 'perdidas': perdidas}

    return Red()


def salidas(red, t: Tarea, w: Vista, d: Mapping[str, Any], contexto) -> dict[str, Any]:
    """RF-95: la demanda y, con el flujo físico que resulta de ella, la tensión, la carga de los tramos y las pérdidas."""
    torch = torch_ml()
    demanda, resumenes = red.demanda(d, contexto)
    s, kw = w.s.copy(), w.s.real[w.ocultas]
    s[w.ocultas] *= np.divide(demanda.detach().cpu().numpy(), kw, out=np.ones(len(kw)), where=kw != 0)
    v, _theta, corriente, perdidas, convergio = flujo_de(t, s)
    if convergio:
        d = {**d, 'v': torch.as_tensor(v, dtype=torch.float32, device=demanda.device),
             'carga': torch.as_tensor(np.nan_to_num(corriente), dtype=torch.float32, device=demanda.device),
             'perdidas': torch.tensor(perdidas, dtype=torch.float32, device=demanda.device)}
    return {'demanda': demanda, **red.resto(d, resumenes)}


def _entradas(t: Tarea, w: Vista) -> tuple[np.ndarray, np.ndarray]:
    sed = t.kva > 0
    conocida = sabidas(t, w)
    kva = t.kva / 1000.0 / S_BASE
    uso = np.divide(w.s.real, kva, out=np.zeros(len(kva)), where=sed)
    vecinas = conocida & ~t.cliente                                                   # las que se parecen a las escondidas
    con, oc, uno = kva[vecinas].sum(), kva[w.ocultas].sum(), np.ones(len(kva))
    # Lo que le tocaría a cada escondida si la cabecera se repartiera por energía y no por kVA, en p.u. de sus kVA.
    total, kwh = w.s.real[w.ocultas].sum(), t.kwh[w.ocultas].sum()
    por_kwh = np.where(w.ocultas & (kwh > 0), np.divide(total * t.kwh, max(kwh, 1e-9) * kva, out=np.zeros(len(kva)), where=sed), 0.0)
    nodo = np.stack([t.x[:, 0], t.fuente.astype(float), np.log10(t.kva + 1.0), w.ocultas.astype(float),
                     conocida.astype(float), np.where(conocida, uso, 0.0), np.where(w.ocultas, uso, 0.0),
                     10.0 * (w.v - 1.0), w.theta, uno * (w.s.real[vecinas].sum() / con if con > 0 else 0.0),
                     uno * con / max(con + oc, 1e-12), uno * math.log10(max(int(sed.sum()), 1)), t.cliente.astype(float),
                     np.log10(t.kwh + 1.0), np.log10(t.usuarios + 1.0), np.minimum(por_kwh, 3.0),
                     np.log10(np.divide(t.kwh, t.kva, out=np.zeros(len(kva)), where=sed) + 1.0)], axis=1)
    rama = np.stack([np.log10(np.abs(t.z) + 1e-9), np.angle(t.z), np.log10(np.maximum(t.inom, 0.0) + 1e-6),
                     np.nan_to_num(np.minimum(w.corriente, 5.0))], axis=1)
    return nodo, rama


def tensores(t: Tarea, w: Vista, disp: str = 'cpu') -> dict[str, Any]:
    torch = torch_ml()

    def f(z):
        return torch.tensor(np.asarray(z), dtype=torch.float32, device=disp)

    def b(z):
        return torch.tensor(np.asarray(z), dtype=torch.bool, device=disp)

    x, e = _entradas(t, w)
    mt = (t.x[:, 0] >= 0) & t.mascara & ~t.fuente                                     # solo media tensión: 1 kV o más
    tramo = np.isfinite(t.carga_tramo) & (np.nan_to_num(t.carga_tramo) >= CARGA_MINIMA) & np.isfinite(w.corriente)
    return {'x': f(x), 'e': f(e), 'aristas': torch.tensor(t.aristas, dtype=torch.long, device=disp), 'ocultas': b(w.ocultas),
            'conocidas': b(sabidas(t, w)), 'kva': f(t.kva), 'total_oculto': f(w.s.real[w.ocultas].sum()),
            'v': f(w.v), 'libre': f(~t.fuente), 'carga': f(np.nan_to_num(w.corriente)), 'perdidas': f(w.perdidas),
            'y_demanda': f(t.s_carga.real[w.ocultas]), 'm_demanda': b(t.medida[w.ocultas]),
            'escala_demanda': f(t.kva[w.ocultas] / 1000.0 / S_BASE), 'y_tension': f(np.nan_to_num(t.v)), 'm_tension': b(mt),
            'consumo': f(max(float(t.s_carga.real.sum()), 1e-6)), 'y_carga': f(np.nan_to_num(t.carga_tramo)), 'm_carga': b(tramo),
            'y_perdidas': f(np.nan_to_num(t.perdidas)), 'm_perdidas': bool(np.isfinite([t.perdidas, w.perdidas]).all())}


def _error_demanda(sal: Mapping[str, Any], d: Mapping[str, Any], cuales: Any):
    return ((sal['demanda'] - d['y_demanda'])[cuales].abs() / d['escala_demanda'][cuales]).mean()


def errores(sal: Mapping[str, Any], d: Mapping[str, Any]) -> dict[str, Any]:
    """El error medio absoluto de cada magnitud que la tarea puede juzgar: demanda en p.u. de sus kVA, tensión en p.u.,
    carga en p.u. de la nominal y pérdidas en p.u. de lo que consume el alimentador."""
    out = {}
    if bool(d['m_demanda'].any()):
        out['demanda'] = _error_demanda(sal, d, d['m_demanda'])
    if bool(d['m_tension'].any()):
        out['tension'] = (sal['tension'] - d['y_tension'])[d['m_tension']].abs().mean()
    if bool(d['m_carga'].any()):
        out['carga'] = (sal['carga'] - d['y_carga'])[d['m_carga']].abs().mean()
    if d['m_perdidas']:
        out['perdidas'] = (sal['perdidas'] - d['y_perdidas']).abs() / d['consumo']
    return out


def referencia(d: Mapping[str, Any]) -> dict[str, Any]:
    """Lo que hay en uso, con los mismos tensores: el reparto por kVA y el flujo físico con él."""
    k = d['kva'][d['ocultas']]
    return {'demanda': k / k.sum().clamp(min=1e-12) * d['total_oculto'], 'tension': d['v'], 'carga': d['carga'],
            'perdidas': d['perdidas']}


def _perdida(red, sal, d, escalas: Mapping[str, float]):
    """La suma ponderada por la incertidumbre de cada tarea (Kendall et al., 2018)."""
    torch = torch_ml()
    total = red.log_var.sum() * 0.0
    for k, e in errores(sal, d).items():
        s = red.log_var[MAGNITUDES.index(k)].clamp(-4.0, 4.0)
        total = total + torch.exp(-s) * e / escalas[k] + s
    return total


def adaptar(red, t: Tarea, conocidas: np.ndarray, cfg: Configuracion, rng: np.random.Generator, escalas: Mapping[str, float],
            *, disp: str = 'cpu', derivable: bool = False):
    """RF-96: el contexto del alimentador, ajustado solo con sus SED medidas ``conocidas``, y cuántas usó.

    Se parten en dos: con cada mitad se predice la otra. Lo escondido para examinar sigue escondido aquí.
    """
    torch = torch_ml()
    cero = torch.zeros(1, cfg.contexto, device=disp)
    n = np.flatnonzero(conocidas & t.medida)
    if len(n) < MEDIDAS_PARA_ADAPTAR or cfg.pasos_internos < 1:
        return cero, 0
    n, partes = rng.permutation(n), []
    for mitad in (n[::2], n[1::2]):
        juzga = np.zeros(len(t.medida), dtype=bool)
        juzga[mitad] = True
        w = vista(t, (t.medida & ~conocidas) | juzga)
        if not w.convergio:
            return cero, 0
        d = tensores(t, w, disp)
        partes.append((d, torch.tensor(juzga[w.ocultas], dtype=torch.bool, device=disp)))
    ctx = cero.requires_grad_(True)
    for _ in range(cfg.pasos_internos):
        e = sum(_error_demanda({'demanda': red.demanda(d, ctx)[0]}, d, m) for d, m in partes) / (2 * escalas['demanda'])
        g, = torch.autograd.grad(e, ctx, create_graph=derivable)
        ctx = ctx - cfg.paso_interno * g.clamp(-1.0, 1.0)
        if not derivable:
            ctx = ctx.detach().requires_grad_(True)
    return ctx, len(n)


# ---------------------------------------------------------------------------------------------- entrenamiento
@dataclass
class Modelo:
    red: Any
    cfg: Configuracion
    escalas: dict[str, float]
    rango: dict[str, list[float]]
    meta: dict[str, Any] = field(default_factory=dict)


def _escalas(tareas: Sequence[Tarea], rng: np.random.Generator) -> dict[str, float]:
    """El error de la referencia en cada magnitud: con él se normaliza, y 1 es «igual que hoy»."""
    suma: dict[str, list[float]] = {k: [] for k in MAGNITUDES}
    for t in tareas:
        w = vista(t, partir(t, rng))
        if w.convergio:
            d = tensores(t, w)
            for k, e in errores(referencia(d), d).items():
                suma[k].append(float(e))
    return {k: max(float(np.mean(v)), REFERENCIA_EXACTA) if v else 1.0 for k, v in suma.items()}


def _rango(tareas: Sequence[Tarea]) -> dict[str, list[float]]:
    # Con unas SED escondidas y sin ninguna: las dos cosas pasan al usarlo.
    rng = np.random.default_rng(0)
    x = np.concatenate([_entradas(t, vista(t, partir(t, rng, f) if f else None))[0] for t in tareas
                        for f in (0.0, 0.2, 0.5, 0.8)])
    return {'min': x.min(0).tolist(), 'max': x.max(0).tolist()}


def entrenar(tareas: Sequence[Tarea], cfg: Configuracion | None = None, *, disp: str = 'cpu',
             log: Callable[[str], None] = lambda _m: None, limite_s: float | None = None) -> Modelo:
    """Metaentrenamiento: en cada alimentador, adaptar con unas SED medidas y corregir la red con las otras.

    Un quinto de los alimentadores se aparta para elegir la época; ``tareas`` no trae nunca los del examen (RF-97).
    """
    torch = torch_ml()
    cfg = cfg or Configuracion()
    if not tareas:
        raise SinTareas('No hay alimentadores calibrados y confirmados en DIgSILENT con que entrenar.')
    torch.manual_seed(cfg.semilla)
    rng = np.random.default_rng(cfg.semilla)
    ids = sorted({t.id for t in tareas})
    fuera = set(rng.permutation(ids)[:max(1, len(ids) // 5)].tolist()) if len(ids) >= 5 else set()
    ajuste = [t for t in tareas if t.id not in fuera]
    val = [t for t in tareas if t.id in fuera] or ajuste
    escalas = _escalas(ajuste, np.random.default_rng(cfg.semilla + 1))
    red = crear_red(cfg).to(disp)
    red.tope_v.fill_(min(0.05, 5.0 * escalas['tension']))
    opt = torch.optim.AdamW(red.parameters(), lr=cfg.lr, weight_decay=1e-4)
    modelo = Modelo(red, cfg, escalas, _rango(ajuste))

    def medir() -> float:
        r = resumen(comparar(modelo, val, semilla=cfg.semilla + 7, disp=disp, repeticiones=1))['razon_media']
        return math.inf if r is None else r

    def copia():
        return {k: v.detach().clone() for k, v in red.state_dict().items()}

    t0 = time.monotonic()
    mejor, estado, sin_mejora = medir(), copia(), 0
    curva = [mejor]
    for epoca in range(cfg.epocas):
        red.train()
        for i in rng.permutation(len(ajuste)):
            t = ajuste[i]
            examen = partir(t, rng, float(rng.uniform(0.2, 0.8)))
            w = vista(t, examen)
            if not w.convergio:
                continue
            ctx, _n = adaptar(red, t, t.medida & ~examen, cfg, rng, escalas, disp=disp, derivable=True)
            d = tensores(t, w, disp)
            perdida = _perdida(red, salidas(red, t, w, d, ctx), d, escalas)
            if not bool(torch.isfinite(perdida)):
                continue
            opt.zero_grad()
            perdida.backward()
            torch.nn.utils.clip_grad_norm_(red.parameters(), 1.0)
            opt.step()
        e = medir()
        curva.append(e)
        if e < mejor - 1e-4:
            mejor, estado, sin_mejora = e, copia(), 0
        else:
            sin_mejora += 1
        log(f'época {epoca + 1}: error frente a lo que hay en uso {e:.3f} (mejor {mejor:.3f})')
        if sin_mejora >= cfg.paciencia or (limite_s is not None and time.monotonic() - t0 > limite_s):
            break
    red.load_state_dict(estado)
    modelo.meta = {'tareas': sorted([t.id, t.huella] for t in tareas), 'validacion': sorted(fuera), 'curva': curva,
                   'error_validacion': mejor, 'segundos': round(time.monotonic() - t0, 1)}
    return modelo


# ---------------------------------------------------------------------------------------------- predicción y examen
def fuera_de_lo_conocido(modelo: Modelo, t: Tarea, w: Vista) -> float:
    """RF-101: la fracción de barras con algún dato fuera del rango aprendido, con un 10 % de margen."""
    x = _entradas(t, w)[0]
    lo, hi = np.array(modelo.rango['min']), np.array(modelo.rango['max'])
    margen = 0.1 * np.maximum(hi - lo, 1e-6)
    return float(np.mean(((x < lo - margen) | (x > hi + margen)).any(axis=1)))


def _calcular(modelo: Modelo, t: Tarea, escondidas: np.ndarray | None, semilla: int, disp: str):
    """La salida, sus tensores, cuántas mediciones usó y por qué decidió la física (``None`` si decidió el modelo)."""
    torch = torch_ml()
    w = vista(t, escondidas)
    d = tensores(t, w, disp)
    if not w.convergio:
        return referencia(d), d, 0, 'el flujo físico no converge con el reparto por kVA'
    if (f := fuera_de_lo_conocido(modelo, t, w)) > FRACCION_FUERA_MAXIMA:
        return referencia(d), d, 0, f'el {100 * f:.0f} % de sus barras queda fuera de lo aprendido'
    modelo.red.eval()
    quedan = t.medida if escondidas is None else t.medida & ~escondidas
    ctx, usadas = adaptar(modelo.red, t, quedan, modelo.cfg, np.random.default_rng(semilla), modelo.escalas, disp=disp)
    with torch.no_grad():
        return salidas(modelo.red, t, w, d, ctx), d, usadas, None


def predecir(modelo: Modelo, t: Tarea, *, semilla: int = 0, disp: str = 'cpu') -> dict[str, Any]:
    """RF-95, RF-96, RF-100, RF-101: las cuatro magnitudes del alimentador, con cuántas mediciones se adaptó.

    Siempre es una propuesta: lleva ``confirmar_en_digsilent`` y este módulo no escribe en ningún proyecto.
    """
    sal, d, usadas, motivo = _calcular(modelo, t, None, semilla, disp)
    return {'nodos': np.flatnonzero(d['ocultas'].cpu().numpy()), 'demanda_kw': sal['demanda'].cpu().numpy() * S_BASE * 1000.0,
            'tension': sal['tension'].cpu().numpy(), 'carga': sal['carga'].cpu().numpy(),
            'perdidas_kw': float(sal['perdidas']) * S_BASE * 1000.0, 'mediciones_usadas': usadas,
            'calculo': 'fisica' if motivo else 'modelo', 'motivo': motivo, 'confirmar_en_digsilent': True}


def comparar(modelo: Modelo, tareas: Iterable[Tarea], *, semilla: int, disp: str = 'cpu', repeticiones: int = 3) -> list[dict]:
    """RF-98: el error del modelo y el de la referencia con las mismas SED escondidas, por alimentador."""
    out = []
    for t in tareas:
        rng = np.random.default_rng([semilla, int(t.id[:8], 16)])
        acum: dict[str, list[tuple[float, float]]] = {}
        seg, usadas, fisica = [], 0, 0
        veces = repeticiones if int(t.medida.sum()) >= 2 else 1
        for r in range(veces):
            t0 = time.perf_counter()
            sal, d, n, motivo = _calcular(modelo, t, partir(t, rng), semilla + r, disp)
            seg.append(time.perf_counter() - t0)
            usadas, fisica = max(usadas, n), fisica + (motivo is not None)
            mod, ref = errores(sal, d), errores(referencia(d), d)
            for k in mod:
                acum.setdefault(k, []).append((float(mod[k]), float(ref[k])))
        medias = {k: np.mean(v, axis=0) for k, v in acum.items()}
        out.append({'tarea': t.id, 'sistema': t.sistema, 'empresa': t.empresa, 'mediciones_usadas': usadas,
                    'con_fisica': fisica, 'veces': veces, 'segundos': float(np.median(seg)),
                    'modelo': {k: float(v[0]) for k, v in medias.items()},
                    'referencia': {k: float(v[1]) for k, v in medias.items()}})
    return out


def resumen(filas: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """El error medio de cada magnitud en unos alimentadores y su razón frente a la referencia (RF-98)."""
    out: dict[str, Any] = {'alimentadores': len({f['tarea'] for f in filas}), 'magnitudes': {}}
    for k in MAGNITUDES:
        v = [(f['modelo'][k], f['referencia'][k]) for f in filas if k in f['modelo']]
        if v:
            mod, ref = np.mean(v, axis=0)
            out['magnitudes'][k] = {'modelo': float(mod), 'referencia': float(ref), 'n': len(v),
                                    'razon': float(mod / ref) if ref > REFERENCIA_EXACTA else None}
    r = [m['razon'] for m in out['magnitudes'].values() if m['razon'] is not None]
    out['razon_media'] = float(np.mean(r)) if r else None
    out['segundos'] = float(np.median([f['segundos'] for f in filas])) if filas else None
    return out


def decidir(grupos: Mapping[str, Mapping[str, Any]]) -> dict[str, Any]:
    """RF-99: se usa solo si baja el error medio al menos un 10 % y no lo sube en ningún grupo apartado."""
    motivos = []
    razones = {g: r.get('razon_media') for g, r in grupos.items()}
    con = [x for x in razones.values() if x is not None]
    media = float(np.mean(con)) if con else None
    if len(grupos) < 2:
        motivos.append('hace falta más de un grupo para examinarlo apartando cada uno')
    if len(con) < len(grupos):
        motivos.append('algún grupo no se pudo examinar')
    if any('demanda' not in (r.get('magnitudes') or {}) for r in grupos.values()):
        motivos.append('algún grupo no trae SED medidas con que juzgar la demanda')
    if media is not None and media > 1.0 - MEJORA_MINIMA:
        motivos.append(f'su error medio es el {100 * media:.1f} % del de lo que hay en uso y hace falta el '
                       f'{100 * (1 - MEJORA_MINIMA):.0f} % o menos')
    if peores := sum(x > 1.0 for x in con):
        motivos.append(f'aumenta el error en {peores} de {len(grupos)} grupos apartados')
    return {'se_usa': not motivos, 'motivos': motivos, 'razon_media': media}


def examinar(tareas: Sequence[Tarea], cfg: Configuracion | None = None, *, por: str = 'sistema', disp: str = 'cpu',
             log: Callable[[str], None] = lambda _m: None, limite_s: float | None = None,
             modelos: Path | str | None = None) -> dict[str, Any]:
    """RF-97, RF-98, RF-99 y RF-103: entrena sin cada grupo (``sistema`` o ``empresa``) y lo examina en él.

    Con ``modelos`` guarda allí el modelo de cada grupo apartado: :func:`reexaminar` repite el examen sin entrenar."""
    cfg = cfg or Configuracion()
    tareas, grupo = _grupos(tareas, por)
    detalle, grupos = {}, {}
    for n, g in enumerate(sorted(set(grupo.values()))):
        fuera = [t for t in tareas if grupo[t.id] == g]
        ajenas = {t.huella for t in fuera}         # la misma red leída en otro proyecto no puede estar a los dos lados
        dentro = [t for t in tareas if grupo[t.id] != g and t.huella not in ajenas]
        m = entrenar(dentro, cfg, disp=disp, log=log, limite_s=limite_s)
        if modelos is not None:
            guardar(m, {'apartado': g, 'por': por}, Path(modelos) / f'apartado_{n}')
        detalle[g] = comparar(m, fuera, semilla=cfg.semilla + 101, disp=disp)
        grupos[g] = resumen(detalle[g])
        log(f'{por} {g}: su error es {grupos[g]["razon_media"]} veces el de lo que hay en uso')
    return {'esquema': ESQUEMA, 'por': por, 'configuracion': asdict(cfg), 'grupos': grupos, 'alimentadores': detalle,
            'decision': _decision(grupos, por)}


def _grupos(tareas: Sequence[Tarea], por: str) -> tuple[list[Tarea], dict[str, str]]:
    """Las tareas del examen y el grupo que se aparta con cada una."""
    if por not in ('sistema', 'empresa', 'alimentador'):
        raise ValueError('El examen aparta un sistema, una empresa o, como ensayo, una parte de los alimentadores.')
    tareas = list(tareas)
    if por == 'alimentador':
        tareas = [t for t in tareas if int(t.medida.sum()) >= MEDIDAS_PARA_ADAPTAR]
        ids = sorted({t.id for t in tareas})
        grupo = {t.id: f'parte {ids.index(t.id) % PARTES + 1}' for t in tareas}
    else:
        grupo = {t.id: getattr(t, por) for t in tareas}
    if (n := len(set(grupo.values()))) < 2:
        raise SinTareas(f'El examen aparta cada {por} y solo hay {n}.')
    return tareas, grupo


def _decision(grupos: Mapping[str, Mapping[str, Any]], por: str) -> dict[str, Any]:
    decision = decidir(grupos)
    if por != 'alimentador':
        return decision
    return {**decision, 'se_usa': False,
            'motivos': ['es un ensayo entre alimentadores: solo autoriza el examen con un sistema apartado',
                        *decision['motivos']]}


def reexaminar(modelos: Path | str, tareas: Sequence[Tarea], *, disp: str = 'cpu') -> dict[str, Any]:
    """RF-106, RF-107: el examen de una versión entrenada fuera, repetido aquí con los modelos de cada grupo apartado.

    No se fía del resultado que trae: mide otra vez con las tareas de este equipo y rechaza un modelo que entrenó con
    alguna de las del grupo en que se examina."""
    tareas, versiones = list(tareas), {}
    for c in sorted(Path(modelos).glob('apartado_*')):
        m = cargar(c, en_sombra=True)
        versiones[m.meta['examen']['apartado']] = m
    if not versiones:
        raise ValueError('La versión no trae los modelos de su examen.')
    if len({m.meta['examen']['por'] for m in versiones.values()}) != 1:
        raise ValueError('Los modelos del examen no son del mismo examen.')
    por = next(iter(versiones.values())).meta['examen']['por']
    tareas, grupo = _grupos(tareas, por)
    if set(versiones) != set(grupo.values()):
        raise ValueError(f'El examen no aparta cada {por} del conjunto de este equipo.')
    detalle = {}
    for g, m in sorted(versiones.items()):
        fuera = [t for t in tareas if grupo[t.id] == g]
        vistas = {x for par in m.meta['tareas'] for x in par}
        if vistas & {x for t in fuera for x in (t.id, t.huella)}:
            raise ValueError(f'El modelo examinado en {por} {g} entrenó con alimentadores de ese grupo.')
        detalle[g] = comparar(m, fuera, semilla=m.cfg.semilla + 101, disp=disp)
    grupos = {g: resumen(f) for g, f in detalle.items()}
    return {'esquema': ESQUEMA, 'por': por, 'grupos': grupos, 'alimentadores': detalle, 'decision': _decision(grupos, por)}


# ---------------------------------------------------------------------------------------------- versión guardada (RF-102)
def guardar(modelo: Modelo, examen: Mapping[str, Any], destino: Path | str) -> Path:
    """Una versión nueva, con sus tareas, sus huellas y su examen; nunca pisa otra."""
    destino = Path(destino)
    destino.mkdir(parents=True, exist_ok=False)
    torch_ml().save({k: v.cpu() for k, v in modelo.red.state_dict().items()}, destino / 'pesos.pt')
    write_json_atomic(destino / 'modelo.json', {
        'esquema': ESQUEMA, 'configuracion': asdict(modelo.cfg), 'escalas': modelo.escalas, 'rango': modelo.rango,
        'meta': modelo.meta, 'examen': examen, 'se_usa': bool((examen.get('decision') or {}).get('se_usa')),
        'sha256': hashlib.sha256((destino / 'pesos.pt').read_bytes()).hexdigest()})
    return destino


def cargar(origen: Path | str, *, en_sombra: bool = False) -> Modelo:
    """La versión guardada. La que no pasó su examen (RF-99) solo se abre ``en_sombra``."""
    origen = Path(origen)
    d = json.loads((origen / 'modelo.json').read_text(encoding='utf-8'))
    if d.get('esquema') != ESQUEMA or hashlib.sha256((origen / 'pesos.pt').read_bytes()).hexdigest() != d['sha256']:
        raise ValueError(f'{origen}: la versión no es la que se guardó')
    if not d['se_usa'] and not en_sombra:
        raise ValueError('Esta versión no pasó su examen: ' + '; '.join(d['examen']['decision']['motivos']))
    cfg = Configuracion(**d['configuracion'])
    red = crear_red(cfg)
    red.load_state_dict(torch_ml().load(origen / 'pesos.pt', map_location='cpu', weights_only=True))
    return Modelo(red.eval(), cfg, d['escalas'], d['rango'], {**d['meta'], 'examen': d['examen']})

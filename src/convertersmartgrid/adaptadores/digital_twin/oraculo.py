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
from .contratos_fisicos import VERSION_GRAFO, Z_ACOPLADOR_PU, validar_alcance_fisico
from ...dominio.digital_twin.episode import Clase, Episodio
from .escenarios import Escenario, familia, particion, reparto_del_sistema
from .flujo_fases import aviso_sin_letras, datos_de_fases, tiene_letras
from ...dominio.runtime_paths import raiz_programa
# La GPU del gemelo y del asistente es una sola regla, en el coordinador de entrenamientos: el
# asistente (aplicación) la pedía importando este adaptador (002:RF-2). Aquí siguen sus nombres.
from ...aplicacion.training_coordinator import SinGPU, dispositivo
from ...dominio.contratos_aprendizaje import CicloBloqueado

#: Potencia base del sistema por unidad (MVA).
S_BASE = 10.0
#: Clases que enseñan tensiones (RF-14: las violaciones y rechazos, no como objetivo).
CLASES_OBJETIVO = (Clase.ACCEPTED.value, Clase.COUNTERFACTUAL.value)
#: Miembros del conjunto: la desviación entre ellos es la incertidumbre (RF-15).
MIEMBROS = 3


class Modelo(Protocol):
    """Contrato de un oráculo: el de la PINN y el de cualquier otro modelo (RF-38)."""

    nombre: str

    def predecir(self, grafo: Mapping[str, Any]) -> dict[str, Any]: ...


# ------------------------------------------------------------------ grafo → tensores
@dataclass
class Muestra:
    ids: list[str]
    x: np.ndarray            # nodos × 5: log10 kV, P pu, Q pu, fuente, consigna de la fuente
    aristas: np.ndarray      # 2 × E (ambos sentidos)
    z: np.ndarray            # E: impedancia compleja en pu
    inom: np.ndarray         # E: corriente nominal en pu de la base del nodo de salida
    ramas: list[str]
    s_carga: np.ndarray      # nodos: carga compleja en pu (positiva consume)
    fuente: np.ndarray       # nodos: bool
    v: np.ndarray | None = None       # objetivo: magnitud en pu
    mascara: np.ndarray | None = None  # nodos con tensión medida
    familia: str = ''
    alimentado: np.ndarray | None = None  # nodos a los que llega una fuente
    base: np.ndarray | None = None        # V y θ de la física (``_con_base``)
    base_clave: tuple | None = None       # (física, exponente) con que se calculó ``base``
    sistema: Any = None                   # ``flujo.SistemaMallado`` factorizado, una vez
    ru: np.ndarray | None = None          # E: relación de cada arista en su origen (1 sin transformador)
    proyecto: str = ''                    # 045:RF-13: de qué proyecto viene, para declarar la red de prueba
    rw: np.ndarray | None = None          # E: relación de cada arista en su destino
    s_shunt: np.ndarray | None = None     # nodos: lo que consumen los bancos a 1 p.u.
    version: int | None = None            # versión del grafo de que sale
    bloqueos: tuple[str, ...] = ()        # por qué su física no vale (045:RF-4)
    etiquetas_sin_fuente: int = 0         # tensiones medidas en barras que el grafo deja sin fuente
    s_ramas: np.ndarray | None = None     # nodos: de ``s_shunt``, lo que va a tierra en las ramas (115:RF-7 a, b)
    fases: Any = None                     # 082:RF-21: ``flujo_fases.DatosFases`` si el grafo trae las letras de fase
    aviso_fases: str | None = None        # 082:RF-20: el grafo tiene ramas de menos de tres fases sin sus letras


def _factor_toma(toma: Mapping[str, Any] | None) -> tuple[float, int]:
    """Lo que multiplica la tensión nominal la toma, y en qué lado (0 alta, 1 baja)."""
    if not toma or not toma.get('paso_pct'):
        return 1.0, 0
    pasos = float(toma.get('posicion') or 0.0) - float(toma.get('neutra') or 0.0)
    return 1.0 + pasos * float(toma['paso_pct']) / 100.0, int(toma.get('lado') or 0)


def _relaciones(r: Mapping[str, Any], kv_a: float, kv_b: float) -> tuple[float, float, float]:
    """Relación en cada extremo de la rama e impedancia base de sus ohmios (045:RF-4).

    Los ohmios de un transformador están en la tensión nominal de su lado de alta, que no tiene
    por qué ser la de la barra. Un grafo hecho desde una muestra trae las relaciones ya calculadas.
    """
    if 'ru' in r:
        return float(r['ru']), float(r['rw']), kv_a ** 2 / S_BASE
    ua, ub = r.get('u_desde_kv'), r.get('u_hasta_kv')
    if not ua or not ub:
        return 1.0, 1.0, kv_a ** 2 / S_BASE
    t, lado = _factor_toma(r.get('toma'))
    return float(ua) / kv_a * (t if lado == 0 else 1.0), float(ub) / kv_b * (t if lado == 1 else 1.0), float(ua) ** 2 / S_BASE


def escalar_nodo(d: Mapping[str, Any], factor: float) -> dict[str, Any]:
    """El nodo con la demanda por ``factor``: la carga escala; la central y el banco, no.

    Con la potencia neta del grafo, escalar la demanda escalaba también lo que inyectan.
    """
    if 'carga_p_mw' not in d:
        return {**d, 'p_mw': (d.get('p_mw') or 0.0) * factor, 'q_mvar': (d.get('q_mvar') or 0.0) * factor}
    p, q = (d.get('carga_p_mw') or 0.0) * factor, (d.get('carga_q_mvar') or 0.0) * factor
    return {**d, 'carga_p_mw': p, 'carga_q_mvar': q, 'p_mw': p - (d.get('gen_p_mw') or 0.0),
            'q_mvar': q - (d.get('gen_q_mvar') or 0.0) - (d.get('banco_q_mvar') or 0.0)}


def muestra(grafo: Mapping[str, Any], tensiones: Mapping[str, float] | None = None,
            familia_: str = '') -> Muestra:
    """Pasa el grafo de ``tools/escenarios_pf.py`` a arrays por unidad."""
    nodos = grafo.get('nodos') or {}
    ids = sorted(nodos)
    pos = {n: i for i, n in enumerate(ids)}
    kv = np.array([float(nodos[n].get('kv') or 1.0) for n in ids])
    p = np.array([float(nodos[n].get('p_mw') or 0.0) for n in ids]) / S_BASE
    q = np.array([float(nodos[n].get('q_mvar') or 0.0) for n in ids]) / S_BASE
    # ``q_mvar`` es la neta, también en la entrada de la red; el banco en la física consume por |V|².
    banco = np.array([float(nodos[n].get('banco_q_mvar') or 0.0) for n in ids]) / S_BASE
    # 115:RF-7 (e): las pérdidas del banco (Bcap·tandc) y, con ``_grafo_de_muestra``, lo que va a tierra en las ramas.
    banco_p = np.array([float(nodos[n].get('banco_p_mw') or 0.0) for n in ids]) / S_BASE
    ramas_a_tierra = np.array([complex(*(nodos[n].get('ramas_a_tierra_mva') or (0.0, 0.0))) for n in ids]) / S_BASE
    fuente = np.array([bool(nodos[n].get('fuente')) for n in ids])
    # Consigna de la fuente: la del grafo o, en episodios anteriores, la tensión medida en ella.
    consigna = np.array([float(nodos[n].get('v_pu') or (tensiones or {}).get(n) or 1.0) if fuente[i] else 0.0
                         for i, n in enumerate(ids)])
    x = np.stack([np.log10(np.maximum(kv, 1e-3)), p, q, fuente.astype(float), consigna], axis=1)
    origen, destino, z, inom, ramas, ru, rw = [], [], [], [], [], [], []
    usadas = []                                          # 082:RF-21: lo de cada rama que pide el flujo por fases
    for r in grafo.get('ramas') or []:
        a, b = pos.get(r.get('desde')), pos.get(r.get('hasta'))
        if a is None or b is None or not r.get('cerrada', True):
            continue
        en_a, en_b, z_base = _relaciones(r, kv[a], kv[b])
        zz = complex(float(r.get('r_ohm') or 0.0), float(r.get('x_ohm') or 0.0)) / z_base
        if abs(zz) < Z_ACOPLADOR_PU:
            zz = complex(Z_ACOPLADOR_PU, Z_ACOPLADOR_PU)       # acoplador cerrado
        i_base = S_BASE / (math.sqrt(3) * kv[a])
        # 115:RF-7 (a, b): la admitancia en paralelo de cada extremo (media Y de la línea, o el lado de la rama
        # magnetizante del transformador en π), en siemens en la tensión de ``z_base``. Detrás de su relación es una
        # admitancia a tierra en la barra, S = |V|²·conj(Y), y entra como un banco: así la ven igual el Z-bus, los otros
        # motores, el barrido radial y el residuo de la PINN, sin cambiar su contrato.
        for nodo, campo, rel in ((a, 'y_desde_s', en_a), (b, 'y_hasta_s', en_b)):
            if r.get(campo):
                ramas_a_tierra[nodo] += np.conj(complex(*r[campo]) * z_base) / rel ** 2
        usadas.append((r, a, b, zz, en_a, en_b, z_base))
        for u, w, r_u, r_w in ((a, b, en_a, en_b), (b, a, en_b, en_a)):
            origen.append(u)
            destino.append(w)
            ru.append(r_u)
            rw.append(r_w)
            z.append(zz)
            inom.append(float(r.get('inom_ka') or 0.0) / i_base if i_base else 0.0)
            ramas.append(str(r.get('id')))
    # Una isla sin fuente no puede cumplir el balance: la física solo se exige donde llega
    # una fuente (IN191–TA295 tenía 392 barras sin tensión en un caso mal activado).
    alimentado = fuente.copy()
    vecinos: dict[int, list[int]] = {}
    for u, w in zip(origen, destino, strict=True):
        vecinos.setdefault(u, []).append(w)
    pila = list(np.flatnonzero(fuente))
    while pila:
        u = int(pila.pop())
        for w in vecinos.get(u, []):
            if not alimentado[w]:
                alimentado[w] = True
                pila.append(w)
    v = mascara = None
    sin_fuente = 0
    if tensiones is not None:
        v = np.array([float(tensiones.get(n, 0.0)) for n in ids])
        # 045:RF-5: una barra sin fuente no enseña «0 p.u.» ni una tensión que el grafo no explica.
        leida = np.array([n in tensiones and float(tensiones[n]) > 0 for n in ids])
        mascara = leida & alimentado
        sin_fuente = int(np.count_nonzero(leida & ~alimentado))
    return Muestra(ids, x, np.array([origen, destino], dtype=np.int64).reshape(2, -1),
                   np.array(z, dtype=complex), np.array(inom), ramas, p + 1j * (q + banco), fuente, v, mascara,
                   familia_, alimentado, ru=np.array(ru, dtype=float), rw=np.array(rw, dtype=float),
                   s_shunt=banco_p + ramas_a_tierra - 1j * banco, version=grafo.get('version'),
                   bloqueos=validar_alcance_fisico(grafo), etiquetas_sin_fuente=sin_fuente, s_ramas=ramas_a_tierra,
                   fases=datos_de_fases(grafo, ids, usadas) if tiene_letras(grafo) else None,
                   aviso_fases=aviso_sin_letras(grafo))


def por_que_no_ensena(e: Episodio) -> str | None:
    """Por qué un episodio no entra en el entrenamiento; ``None`` si entra (045:RF-2, RF-4)."""
    grafo = (e.topologia or {}).get('grafo')
    if not grafo or not (e.flujo.get('tensiones') or {}).get('valores'):
        return 'sin grafo o sin tensiones'
    if grafo.get('version') != VERSION_GRAFO:
        return f"grafo de la versión {grafo.get('version')}, anterior a la {VERSION_GRAFO}"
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
    return m


# ------------------------------------------------------------------ física
def barras_electricas(m: Muestra) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Barra eléctrica de cada nodo (los unidos por acopladores son una), las ramas que no
    son acopladores y qué barras eléctricas deben cumplir el balance.

    Un acoplador es una rama de 10⁻⁶ p.u.: en el balance por nodo, una diferencia de tensión
    mínima entre sus dos barras daba corrientes enormes. La PINN de IN191–TA295 (1221
    acopladores) empezaba con una pérdida de 1,7·10⁷ y acababa peor que la física sola
    (0,0072 p.u. frente a 0,0032, 2026-10-24).
    """
    from .flujo import Z_ACOPLADOR

    sis = sistema_de(m)
    exigir = np.zeros(sis.n, dtype=bool)
    exigir[sis.libres] = True
    return sis.indice, np.abs(m.z) >= Z_ACOPLADOR, exigir, sis.n


def residuo(m: Muestra, v: np.ndarray, theta: np.ndarray, exponente: float = 0.0) -> np.ndarray:
    """Desbalance de potencia (pu) de la barra eléctrica de cada nodo; 0 en las fuentes.

    Las cargas consumen S0·|V|^exponente: 0 potencia, 1 corriente, 2 impedancia constante.
    """
    grupo, real, exigir, n = barras_electricas(m)
    vc = v * np.exp(1j * theta)
    a, b = m.aristas[:, real]
    ru, rw = m.ru[real], m.rw[real]
    corriente = np.zeros(len(m.ids), dtype=complex)
    np.add.at(corriente, a, (vc[a] / ru - vc[b] / rw) / (m.z[real] * ru))
    # sale + carga + banco = 0
    s_nodo = vc * np.conj(corriente) + m.s_carga * np.abs(v) ** exponente + m.s_shunt * np.abs(v) ** 2
    s_barra = np.zeros(n, dtype=complex)
    np.add.at(s_barra, grupo, s_nodo)
    return np.where(exigir, np.abs(s_barra), 0.0)[grupo]


def error_de_fronteras(m: Muestra, v: np.ndarray, theta: np.ndarray) -> float:
    """Error cuadrático medio (p.u.²) de lo que no se predice: es dato (045:RF-5, RF-6).

    Magnitud y ángulo de referencia en cada fuente, una barra eléctrica a una sola tensión y las
    islas sin fuente a cero.
    """
    grupo, _real, _exigir, n = barras_electricas(m)
    errores = [v[m.fuente] - m.x[m.fuente, 4], theta[m.fuente], v[~m.alimentado], theta[~m.alimentado]]
    cuenta = np.bincount(grupo, minlength=n)
    media = np.bincount(grupo, weights=v, minlength=n) / np.maximum(cuenta, 1)
    errores.append((v - media[grupo])[(cuenta[grupo] > 1) & m.alimentado])
    todos = np.concatenate(errores)
    return float(np.mean(todos ** 2)) if todos.size else 0.0


def perdidas_fisicas(prediccion: Mapping[str, Any], m: Muestra, *, pesos: Mapping[str, float],
                     exponente: float = 0.0) -> dict[str, Any]:
    """Datos, residuo físico y fronteras por separado (045:RF-6), en p.u. al cuadrado.

    Sin barras medidas, ``datos`` es ``None`` y no 0: una ausencia no aparenta un ajuste perfecto.
    """
    faltan = [k for k in ('datos', 'fisica', 'fronteras') if k not in pesos]
    if faltan:
        raise ValueError(f'faltan los pesos de {", ".join(faltan)}')
    v, theta = np.asarray(prediccion['v'], dtype=float), np.asarray(prediccion['theta'], dtype=float)
    datos = None
    if m.mascara is not None and m.mascara.any():
        datos = float(np.mean((v - m.v)[m.mascara] ** 2))
    grupo, _real, exigir, _n = barras_electricas(m)
    balance = residuo(m, v, theta, exponente)
    # ``residuo`` da el desbalance de la barra eléctrica en cada nodo suyo: una vez por barra.
    primero = np.unique(grupo, return_index=True)[1]
    fisica = float(np.mean(balance[primero][exigir] ** 2)) if exigir.any() else 0.0
    fronteras = error_de_fronteras(m, v, theta)
    total = float(pesos['fisica']) * fisica + float(pesos['fronteras']) * fronteras
    if datos is not None:
        total += float(pesos['datos']) * datos
    return {'datos': datos, 'fisica': fisica, 'fronteras': fronteras, 'total': total,
            'pesos': {k: float(pesos[k]) for k in ('datos', 'fisica', 'fronteras')},
            'unidades': {'datos': 'p.u.²', 'fisica': 'p.u.²', 'fronteras': 'p.u.²'}}


def imponer_fronteras(m: Muestra, v: np.ndarray, theta: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """La predicción con lo que es dato: la consigna y el ángulo 0 de la referencia de cada isla
    energizada, que los acopladores comparten, y las barras sin fuente a 0 (045:RF-5).

    La física fija el ángulo de cada isla en sus fuentes; la red de la 024 lo dejaba flotar.
    """
    sis = sistema_de(m)
    v, theta = np.array(v, dtype=float), np.array(theta, dtype=float)
    fijas = sis.fuente[sis.indice]
    v[fijas], theta[fijas] = sis.consigna[sis.indice][fijas], 0.0
    v[~m.alimentado], theta[~m.alimentado] = 0.0, 0.0
    return v, theta


@dataclass
class ModeloRadial:
    """Barrido hacia atrás y adelante sobre el árbol de cada fuente (RF-38).

    Física pura, sin aprendizaje: sirve de oráculo de respaldo sin PyTorch y para generar
    datos de prueba. Vale para redes radiales (las de distribución en operación).
    """

    nombre: str = 'radial'
    iteraciones: int = 50
    exponente: float = 0.0
    """Modelo de carga: S0·|V|^exponente (el entrenamiento elige el que reproduce a DIgSILENT)."""

    def predecir(self, grafo: Mapping[str, Any]) -> dict[str, Any]:
        m = muestra(grafo)
        n = len(m.ids)
        vecinos: list[list[tuple[int, int]]] = [[] for _ in range(n)]
        for k in range(m.aristas.shape[1]):
            vecinos[m.aristas[0, k]].append((int(m.aristas[1, k]), k))
        padre, arista, orden = [-1] * n, [-1] * n, []
        visto = [False] * n
        for s in np.flatnonzero(m.fuente):
            pila = [int(s)]
            visto[s] = True
            while pila:
                u = pila.pop()
                orden.append(u)
                for w, k in vecinos[u]:
                    if not visto[w]:
                        visto[w], padre[w], arista[w] = True, u, k
                        pila.append(w)
        vc = np.where(m.fuente, m.x[:, 4], 1.0).astype(complex)   # las fuentes, en su consigna
        for _ in range(self.iteraciones):
            i_nodo = np.conj((m.s_carga * np.abs(vc) ** self.exponente + m.s_shunt * np.abs(vc) ** 2) / vc)
            i_rama = i_nodo.copy()
            for u in reversed(orden):
                if padre[u] >= 0:
                    k = arista[u]
                    i_rama[padre[u]] += i_rama[u] * m.rw[k] / m.ru[k]
            nuevo = vc.copy()
            for u in orden:
                if padre[u] >= 0:
                    k = arista[u]
                    nuevo[u] = m.rw[k] * (nuevo[padre[u]] / m.ru[k] - m.z[k] * m.rw[k] * i_rama[u])
            if np.max(np.abs(nuevo - vc)) < 1e-9:
                vc = nuevo
                break
            vc = nuevo
        v = np.where(visto, np.abs(vc), 0.0)
        return {'ids': m.ids, 'v': v, 'theta': np.where(visto, np.angle(vc), 0.0),
                'incertidumbre': np.zeros(n), 'residuo': residuo(m, v, np.angle(vc), self.exponente),
                'fuera_de_dominio': bool(m.bloqueos), 'motivos': list(m.bloqueos), 'modelo': self.nombre}


def sistema_de(m: Muestra):
    """La red de la muestra factorizada para el flujo mallado, construida una sola vez."""
    if m.sistema is None:
        from .flujo import SistemaMallado

        m.sistema = SistemaMallado(m.aristas, m.z, m.fuente, m.x[:, 4], m.alimentado, m.ru, m.rw, m.s_shunt)
        m.sistema.fases = m.fases                     # 082:RF-21: ``flujo_fases.resolver_red`` la resuelve por fases
    return m.sistema


@dataclass
class ModeloMallado:
    """Flujo de carga por matriz de admitancias, con los lazos de la red (RF-38, RF-64).

    Es la física de la PINN y el evaluador de los algoritmos evolutivos. A diferencia del
    barrido radial, respeta las ramas que cierran un lazo: IN191–TA295 tiene 3 y el barrido
    se apartaba 0,019 p.u. de DIgSILENT frente a 0,0032 de este (2026-10-24).
    """

    nombre: str = 'mallado'
    exponente: float = 0.0

    def predecir_muestra(self, m: Muestra) -> dict[str, Any]:
        sol = sistema_de(m).resolver(m.s_carga, exponente=self.exponente)
        if not sol.convergio:
            # 045:RF-14: sin solución mallada, la física base es el barrido radial, nunca ceros. Ciclo del 2026-11-08: la red
            # 9f53b98… (dos fuentes, barras a 0,54 p.u. en DIgSILENT) no convergía, la base salía a 0 p.u., la PINN aprendía
            # de ceros (pérdida nan) y su error medio era 0,354 p.u.; el radial se queda a 0,005 de DIgSILENT en esa red.
            radial = ModeloRadial(exponente=self.exponente).predecir(_grafo_de_muestra(m))
            # 024:RF-66 sigue: no es un resultado (fuera de dominio); solo la base de la que aprende la PINN.
            return {**radial, 'modelo': self.nombre, 'convergio': False, 'fuera_de_dominio': True,
                    'motivos': ['el flujo mallado no converge: física base del barrido radial', *radial.get('motivos', [])]}
        v, th = sol.v, sol.theta
        return {'ids': m.ids, 'v': v, 'theta': th, 'incertidumbre': np.zeros(len(m.ids)),
                'residuo': residuo(m, v, th, self.exponente),
                # 045:RF-4: converger sobre una red que la física no representa no es un resultado.
                'fuera_de_dominio': not sol.convergio or bool(m.bloqueos),
                'motivos': ([] if sol.convergio else ['el flujo físico no converge']) + list(m.bloqueos),
                'convergio': sol.convergio, 'perdidas_mw': sol.perdidas_pu * S_BASE, 'modelo': self.nombre}

    def predecir(self, grafo: Mapping[str, Any]) -> dict[str, Any]:
        return self.predecir_muestra(muestra(grafo))


#: Física de la base de la PINN, por nombre (se guarda con cada modelo entrenado).
FISICAS = {'mallado': ModeloMallado, 'radial': ModeloRadial}


# ------------------------------------------------------------------ red de grafos
def _torch():
    try:
        import torch
    except ImportError as exc:     # el extra «ml» no está instalado
        raise ImportError('PyTorch no está instalado (extra «ml»): el oráculo PINN no está '
                          'disponible; ModeloRadial cumple el mismo contrato') from exc
    return torch




def _parametros(cfg: Entrenamiento) -> int:
    """Parámetros de un miembro de ``_red`` sin construirla (sin GPU), para la auditoría
    (027:RF-33): 309 506 con 64 ocultas y 8 pasos, lo mismo que cuenta PyTorch."""
    h, k = cfg.ocultas, cfg.pasos
    if cfg.arquitectura == 'powerflownet':
        return h * h + 19 * h + (k - 1) * (4 * h * h + h) + 8 * h + 2
    entrada = (7 * h + h) + (h * h + h)
    por_paso = ((2 * h + 3) * h + h) + (h * h + h) + (6 * h * h + 6 * h)   # mensaje y GRUCell
    salida = (h * h + h) + (2 * h + 2)
    return entrada + k * por_paso + salida


#: Nombre de la arquitectura propia antes de la spec 058, en los manifiestos ya guardados.
ARQUITECTURA_ANTERIOR = {'igea': 'csg'}  # legado-058


def _red(ocultas: int = 64, pasos: int = 8, arquitectura: str = 'csg'):
    """GNN: codifica nodos, pasa mensajes ``pasos`` veces por las ramas y da (ΔV, θ)."""
    if arquitectura == 'powerflownet':
        from .adaptador_pyg import crear_red_powerflownet
        return crear_red_powerflownet(ocultas, pasos)
    if ARQUITECTURA_ANTERIOR.get(arquitectura, arquitectura) != 'csg':
        raise ValueError(f'arquitectura de gemelo no soportada: {arquitectura}')
    torch = _torch()
    nn = torch.nn

    class Red(nn.Module):
        def __init__(self):
            super().__init__()
            self.entrada = nn.Sequential(nn.Linear(7, ocultas), nn.SiLU(), nn.Linear(ocultas, ocultas))
            self.mensaje = nn.ModuleList(nn.Sequential(nn.Linear(2 * ocultas + 3, ocultas), nn.SiLU(),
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


def _tensores(m: Muestra, disp, exponente: float = 0.0, fisica: str = 'mallado'):
    torch = _torch()
    e = np.stack([np.log10(np.abs(m.z) + 1e-9), np.angle(m.z), np.log10(m.inom + 1e-6)], axis=1)
    return (torch.tensor(_con_base(m, exponente, fisica), dtype=torch.float32, device=disp),
            torch.tensor(m.aristas, dtype=torch.long, device=disp),
            torch.tensor(e, dtype=torch.float32, device=disp))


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
    p = vr * i_r + vi * i_i + f['sp'] * e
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
    balance = _residuo_torch(f, v, theta)
    # Sin barras libres no hay balance que medir: 0, como ``perdidas_fisicas``. La media de nada era NaN y la pérdida de
    # la época salía «nan» (ciclo del 2026-11-12, cinco episodios de TM192).
    fisica = balance.mean() if balance.numel() else balance.sum()
    return {'datos': ((v - objetivo)[mascara] ** 2).mean(), 'fisica': fisica,
            'fronteras': _fronteras_torch(f, v, theta)}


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

    def __post_init__(self):
        # Los modelos entrenados antes de la spec 058 guardan el nombre anterior.
        object.__setattr__(self, 'arquitectura',
                           ARQUITECTURA_ANTERIOR.get(self.arquitectura, self.arquitectura))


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
    datos = [(_fisica(m, disp, cfg.exponente_carga), *_tensores(m, disp, cfg.exponente_carga, cfg.fisica),
              torch.tensor(m.v, dtype=torch.float32, device=disp),
              torch.tensor(m.mascara, device=disp)) for m in muestras]
    val = [(*_tensores(m, disp, cfg.exponente_carga, cfg.fisica),
            torch.tensor(m.v, dtype=torch.float32, device=disp),
            torch.tensor(m.mascara, device=disp), _fisica(m, disp, cfg.exponente_carga)) for m in validacion]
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
    for epoca in range(cfg.epocas):
        random.shuffle(datos)
        total = 0.0
        suma = {'datos': 0.0, 'fisica': 0.0, 'fronteras': 0.0}
        for f, x, ar, e, v, mask in datos:
            vp, th = red(x, ar, e)
            t = _terminos_torch(f, vp, th, v, mask)
            perdida = t['datos'] + cfg.peso_fisico * t['fisica'] + cfg.peso_fronteras * t['fronteras']
            for clave in suma:
                suma[clave] += float(t[clave].detach())
            opt.zero_grad()
            perdida.backward()
            torch.nn.utils.clip_grad_norm_(red.parameters(), cfg.recorte)
            opt.step()
            total += float(perdida.detach())
        plan.step()
        if terminos is not None:
            terminos.append({'epoca': epoca, **{k: w / max(len(datos), 1) for k, w in suma.items()}})
        if epoca % 100 == 0:
            log(f'  época {epoca}: pérdida {total / max(len(datos), 1):.3e}')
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


def _nodos_fuera_de_rango(m: Muestra, dominio: Mapping[str, Any]) -> np.ndarray:
    """Qué nodos traen algún dato fuera del rango aprendido, con un margen del 10 % del rango."""
    lo, hi = np.array(dominio['x_min']), np.array(dominio['x_max'])
    margen = 0.1 * np.maximum(hi - lo, 1e-6)
    return ((m.x < lo - margen) | (m.x > hi + margen)).any(axis=1)


def fraccion_fuera_de_rango(m: Muestra, dominio: Mapping[str, Any]) -> float:
    """Cuánto se sale una red de lo aprendido, de 0 a 1: la fracción de sus nodos fuera de rango (045:RF-9, RF-16).

    Saber solo si está fuera dejaba igual una red con la carga del día y otra con treinta veces más, y el aprendizaje
    activo no las distinguía (T6 del 2026-11-21).
    """
    return float(np.mean(_nodos_fuera_de_rango(m, dominio))) if len(m.ids) else 0.0


def motivos_de_dominio(m: Muestra, dominio: Mapping[str, Any]) -> list[str]:
    """Por qué esta red está fuera de lo que un modelo aprendió (RF-19, 045:RF-4, RF-9)."""
    motivos = list(m.bloqueos)
    # 045:RF-2: los pesos aprendieron con la física de su grafo; un modelo anterior no dice cuál fue.
    if dominio.get('version_grafo') != m.version:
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
        RF-16) y lo marca; ``respaldo_fisico=False`` da la predicción cruda, para medir lo que la red habría dicho."""
        torch = _torch()
        m = muestra(grafo)
        redes, disp = self._redes()
        x, ar, e = _tensores(m, disp, self.cfg.exponente_carga, self.cfg.fisica)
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
        # 027:RF-12: semiancho del intervalo con la cobertura pedida.
        semiancho = None if self.cuantil is None else self.cuantil * (sigma + EPS_CONFORME)
        return {'ids': m.ids, 'v': v, 'theta': th, 'incertidumbre': sigma,
                'intervalo_pu': semiancho,
                'cobertura': self.cfg.cobertura if semiancho is not None and self.cobertura_justificada else None,
                'residuo': r, 'fuera_de_dominio': bool(motivos), 'escala_correccion': escala,
                'respaldo_fisico': respaldo, 'fraccion_fuera_de_dominio': fraccion_fuera_de_rango(m, self.dominio),
                'motivos': motivos,
                'modelo': self.nombre, 'version': self.version}


#: Fracciones de la corrección que se prueban, de mayor a menor; la última es la física sola.
ESCALAS_DE_CORRECCION = (1.0, 0.5, 0.25, 0.125, 0.0625, 0.0)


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


#: Suelo de la dispersión en el cociente conforme: con los tres miembros casi iguales en una
#: barra, |error|/σ se disparaba y el cuantil salía de una sola barra (027:RF-12).
EPS_CONFORME = 1e-4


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
    return bufer.raiz / 'modelos'


def mae(modelo: Modelo, muestras: Iterable[Muestra]) -> float | None:
    """Error medio absoluto de tensión frente a DIgSILENT en las muestras."""
    errores = []
    for m in muestras:
        grafo = _grafo_de_muestra(m)
        p = modelo.predecir(grafo)
        errores.extend(np.abs(np.asarray(p['v'])[m.mascara] - m.v[m.mascara]).tolist())
    return float(np.mean(errores)) if errores else None


def _grafo_de_muestra(m: Muestra) -> dict:
    """Reconstruye el grafo de una muestra (para evaluar con el contrato ``predecir``)."""
    nodos = {}
    # 115:RF-7: las ramas rehechas no llevan su Y; lo que va a tierra en ellas viaja aparte del banco, que entra
    # también en la Q neta del nodo, para que la muestra rehecha no lo cuente dos veces.
    ramas_a_tierra = m.s_ramas if m.s_ramas is not None else np.zeros(len(m.ids), dtype=complex)
    banco = m.s_shunt - ramas_a_tierra
    for i, n in enumerate(m.ids):
        nodos[n] = {'kv': 10 ** m.x[i, 0], 'p_mw': m.x[i, 1] * S_BASE, 'q_mvar': m.x[i, 2] * S_BASE,
                    'fuente': bool(m.fuente[i]), 'v_pu': float(m.x[i, 4]) if m.fuente[i] else None,
                    'banco_q_mvar': float(-banco[i].imag * S_BASE), 'banco_p_mw': float(banco[i].real * S_BASE),
                    'ramas_a_tierra_mva': [float(ramas_a_tierra[i].real * S_BASE),
                                           float(ramas_a_tierra[i].imag * S_BASE)]}
    ramas, vistos = [], set()
    kv = 10 ** m.x[:, 0]
    for k in range(m.aristas.shape[1]):
        a, b = int(m.aristas[0, k]), int(m.aristas[1, k])
        if (b, a) in vistos:
            continue
        vistos.add((a, b))
        z_base = kv[a] ** 2 / S_BASE
        i_base = S_BASE / (math.sqrt(3) * kv[a])
        ramas.append({'id': m.ramas[k], 'desde': m.ids[a], 'hasta': m.ids[b], 'cerrada': True,
                      'r_ohm': m.z[k].real * z_base, 'x_ohm': m.z[k].imag * z_base,
                      'inom_ka': m.inom[k] * i_base, 'ru': float(m.ru[k]), 'rw': float(m.rw[k])})
    # Sin versión ni motivos, lo evaluado parecería una red distinta de la que salió la muestra.
    return {'nodos': nodos, 'ramas': ramas, 'version': m.version, 'bloqueos_heredados': list(m.bloqueos)}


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


def cargar(bufer: BuferEpisodios, version: str | None = None) -> OraculoPINN | None:
    """El modelo promovido (o la versión pedida), o ``None`` si no hay."""
    raiz = _raiz_modelos(bufer)
    if version is None:
        from ...aplicacion.conjuntos_aprendizaje import miembro_en_uso
        miembro = miembro_en_uso('pinn')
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
        puntero = raiz / 'promovido.json'
        if not puntero.is_file():
            return None
        version = json.loads(puntero.read_text(encoding='utf-8'))['version']
    return _abrir_carpeta(raiz / version)


def _metadatos_en_uso(bufer: BuferEpisodios, modelo: OraculoPINN) -> dict:
    carpeta = getattr(modelo, 'carpeta_modelo', _raiz_modelos(bufer) / modelo.version)
    return json.loads((carpeta / 'modelo.json').read_text(encoding='utf-8'))


def _abrir_carpeta(carpeta: Path) -> OraculoPINN:
    meta = json.loads((carpeta / 'modelo.json').read_text(encoding='utf-8'))
    torch = _torch()
    estados = [torch.load(carpeta / f'miembro_{i}.pt', weights_only=True) for i in range(meta['miembros'])]
    # Los modelos de antes del 2026-10-24 se entrenaron sobre el barrido radial.
    cfg = Entrenamiento(**{'fisica': 'radial', **meta['cfg']})
    conforme = meta.get('conforme') or {}
    return OraculoPINN(estados, cfg, meta['dominio'], version=carpeta.name, cuantil=conforme.get('cuantil'),
                       cobertura_justificada=conforme.get('publicable') is True)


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
    if registro is not None:
        estado = EstadoModelo.RECHAZADO if fallos else EstadoModelo.PROMOVIDO
        artefactos = sorted(p for p in carpeta.iterdir() if p.is_file())
        try:
            candidate_id = registro.registrar_candidato(
                'pinn', model_manifest={'algorithm': 'pinn_gnn', 'version': carpeta.name, 'cfg': meta.get('cfg'),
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


def promover(bufer: BuferEpisodios, version: str, motivo: str) -> None:
    """Pasa a ser el modelo en uso; el historial guarda cada cambio (RF-42)."""
    from ...aplicacion.conjuntos_aprendizaje import exigir_sin_conjunto
    exigir_sin_conjunto()
    raiz = _raiz_modelos(bufer)
    anterior = None
    if (raiz / 'promovido.json').is_file():
        anterior = json.loads((raiz / 'promovido.json').read_text(encoding='utf-8'))['version']
    fila = {'version': version, 'anterior': anterior, 'motivo': motivo,
            'fecha': time.strftime('%Y-%m-%dT%H:%M:%S')}
    publicar_duradero(raiz / 'promovido.json', json.dumps(fila, ensure_ascii=False))   # 001:RF-5
    with open(raiz / 'historial.jsonl', 'a', encoding='utf-8') as f:
        f.write(json.dumps(fila, ensure_ascii=False) + '\n')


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
        retirar_a_fisica(bufer, motivo)
    except CicloBloqueado as exc:
        log(f'Gemelo: {motivo}; no se retira aquí: {exc}')
        return {'retirado': False, 'motivos': motivos, 'pendiente': str(exc)}
    log(f'Gemelo: {motivo}: se retira {actual.version} y decide el flujo físico')
    return {'retirado': True, 'version': actual.version, 'motivos': motivos}


def retirar_a_fisica(bufer: BuferEpisodios, motivo: str) -> str | None:
    """Quita el puntero del modelo en uso: sin modelo, el oráculo es el flujo físico (045:RF-17, RF-42).

    El historial guarda la retirada con el anterior, para volver a él con ``promover`` si se quiere.
    """
    from ...aplicacion.conjuntos_aprendizaje import exigir_sin_conjunto
    exigir_sin_conjunto()
    raiz = _raiz_modelos(bufer)
    puntero = raiz / 'promovido.json'
    if not puntero.is_file():
        return None
    anterior = json.loads(puntero.read_text(encoding='utf-8'))['version']
    fila = {'version': None, 'anterior': anterior, 'motivo': f'retirado: {motivo}',
            'fecha': time.strftime('%Y-%m-%dT%H:%M:%S')}
    with open(raiz / 'historial.jsonl', 'a', encoding='utf-8') as f:
        f.write(json.dumps(fila, ensure_ascii=False) + '\n')
    puntero.unlink()
    return anterior


def volver_al_anterior(bufer: BuferEpisodios) -> str | None:
    """Vuelve al modelo promovido antes del actual (RF-42)."""
    raiz = _raiz_modelos(bufer)
    if not (raiz / 'promovido.json').is_file():
        return None
    anterior = json.loads((raiz / 'promovido.json').read_text(encoding='utf-8')).get('anterior')
    if anterior:
        promover(bufer, anterior, 'vuelta al anterior')
    return anterior


@dataclass
class Puertas:
    """Umbrales de promoción (RF-16): el error de tensión, la décima parte de la banda."""

    mae_v_max: float = 0.005
    residuo_max: float = 0.05
    tolerancia_dorados: float = 1.05


def _muestras(bufer: BuferEpisodios, consulta: Consulta,
              excluidos: dict[str, int] | None = None) -> tuple[list[Muestra], list[str]]:
    """Las muestras de la consulta; ``excluidos`` recibe, por motivo, los episodios que no enseñan.

    045:RF-2: sin ese recuento, un búfer entero de grafos anteriores parecía un búfer sin episodios.
    """
    muestras, ids = [], []
    for e in bufer.consultar(consulta):
        if e.clase.value not in CLASES_OBJETIVO:
            continue
        motivo = por_que_no_ensena(e)
        if motivo is not None:
            if excluidos is not None:
                excluidos[motivo] = excluidos.get(motivo, 0) + 1
            continue
        muestras.append(muestra_de_episodio(e))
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
    """
    malas, peor = 0, None
    for m in muestras:
        grafo = _grafo_de_muestra(m)
        rehecha = muestra(grafo)
        p, f = modelo.predecir(grafo), fisica.predecir(grafo)
        candidata = corrientes_de_aristas(rehecha, p['v'], p['theta'])
        tope = FACTOR_CORRIENTE_IMPOSIBLE * np.maximum(corrientes_de_aristas(rehecha, f['v'], f['theta']), rehecha.inom)
        imposibles = np.flatnonzero(~np.isfinite(candidata) | ((tope > 0) & (candidata > tope)))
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
    """La red de una muestra por sus nodos: los escenarios de una misma red comparten huella."""
    return hashlib.sha256('\n'.join(m.ids).encode('utf-8')).hexdigest()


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
                           tolerancia_regresion=puertas.tolerancia_dorados)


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


def metricas_por_familia(candidato: Modelo, evaluacion: Sequence[Muestra], residuos: Sequence[float],
                         fisica: Modelo, actual: Modelo | None) -> dict[str, dict[str, Any]]:
    """Error del candidato, de la física y del modelo en uso en cada familia de la prueba (044:RF-5)."""
    por_familia: dict[str, list[int]] = {}
    for i, m in enumerate(evaluacion):
        por_familia.setdefault(m.familia or '—', []).append(i)
    salida = {}
    for familia, indices in sorted(por_familia.items()):
        ms = [evaluacion[i] for i in indices]
        salida[familia] = {**_denominador(ms), 'mae_v': mae(candidato, ms),
                           'residuo': float(np.mean([residuos[i] for i in indices])),
                           'mae_fisica': mae(fisica, ms),
                           'mae_activo': mae(actual, ms) if actual is not None else None}
    return salida


def metricas_de_prueba(modelo: Modelo, prueba: Sequence[Muestra], fisica: Modelo) -> tuple[dict[str, Any], float]:
    """Las métricas que juzga ``evaluar_candidato`` y la latencia media (s por red) de un modelo sin uso previo."""
    inicio = time.perf_counter()
    residuos = [float(np.mean(modelo.predecir(_grafo_de_muestra(m))['residuo'])) for m in prueba]
    latencia = (time.perf_counter() - inicio) / max(len(prueba), 1)
    return ({'global': {**_denominador(prueba), 'mae_v': mae(modelo, prueba), 'residuo': float(np.mean(residuos)),
                        'mae_fisica': mae(fisica, prueba), 'mae_activo': None},
             'familias': metricas_por_familia(modelo, prueba, residuos, fisica, None)}, latencia)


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

    El cuantil sale de las barras, pero las barras de un episodio y los episodios de una familia están
    correlacionados: el recuento que cuenta para la cobertura pedida es el de familias, no el de barras. Con
    pocas, ⌈(g+1)·cobertura⌉ no cabe en g y no se afirma la cobertura: el intervalo sigue sirviendo para negar
    una predicción demasiado ancha (027:RF-13), pero no se publica como un 90 % que nadie ha demostrado.
    """
    objetivo = oraculo.cfg.cobertura
    grupos = _denominador(calibracion)['grupos']
    motivo = None
    if oraculo.cuantil is None or not math.isfinite(oraculo.cuantil):
        motivo = 'sin cuantil calibrado'
    elif math.ceil((grupos + 1) * objetivo) > grupos:
        motivo = f'{_cuenta(grupos, "familia de calibración no basta", "familias de calibración no bastan")} para afirmar una cobertura de {objetivo:g}'
    cubiertas = barras = 0
    if oraculo.cuantil is not None and math.isfinite(oraculo.cuantil):
        for m in prueba:
            p = oraculo.predecir(_grafo_de_muestra(m))
            error = np.abs(np.asarray(p['v']) - m.v)[m.mascara]
            semi = oraculo.cuantil * (np.asarray(p['incertidumbre'])[m.mascara] + EPS_CONFORME)
            cubiertas += int(np.count_nonzero(error <= semi))
            barras += int(error.size)
    empirica = cubiertas / barras if barras else None
    if motivo is None and empirica is None:
        motivo = 'sin barras de prueba donde medir la cobertura'
    return {'cuantil': oraculo.cuantil, 'cobertura': objetivo if motivo is None else None,
            'cobertura_objetivo': objetivo, 'cobertura_empirica': empirica, 'calibracion': len(calibracion),
            'denominadores': {'calibracion': _denominador(calibracion), 'prueba': _denominador(prueba)},
            'metodo': 'conforme partida por barra', 'agrupacion': AGRUPACION_DE_CUSTODIA,
            'garantia': 'sin garantía de datos intercambiables: las barras y los episodios están correlacionados',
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
                     sistema: str | None, log: Callable[[str], None]) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    """Muestras, auditoría y particiones de custodia: lo común a entrenar aquí y a preparar o examinar lo de Colab.

    Devuelve ``(bloqueo, contexto)``: con un bloqueo, el resultado que ``entrenar`` devolvía antes sin ajustar nada.
    """
    excluidos: dict[str, int] = {}
    muestras, ids = _muestras(bufer, consulta, excluidos)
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


def _configurar(bufer: BuferEpisodios, cfg: Entrenamiento | None, puertas: Puertas, prep: Mapping[str, Any],
                sistema: str | None, log: Callable[[str], None], *, elegir: bool = True) -> dict[str, Any]:
    """El modelo en uso, la configuración del candidato y si hereda sus pesos (RF-17, RF-43).

    Con ``elegir=False`` la configuración es la del candidato tal cual: un candidato ya ajustado (el de Colab, 113:RF-61)
    no cambia de física ni de modelo de carga al examinarlo.
    """
    grupos = prep['grupos']
    actual = cargar(bufer)
    if elegir:
        # Sin configuración, la del modelo en uso; sus pesos solo valen con la misma arquitectura.
        cfg = cfg or (actual.cfg if actual else Entrenamiento())
        # Un modelo en uso sobre el barrido radial no fija la física del candidato: la mallada lo sustituye.
        # 045:RF-15, RF-16: la selección por validación y la predicción respetan el mismo tope de residuo que la puerta.
        cfg = Entrenamiento(**{**cfg.__dict__, 'fisica': 'mallado', 'residuo_tope': puertas.residuo_max})
        cfg = Entrenamiento(**{**cfg.__dict__,
                               'exponente_carga': elegir_exponente(grupos['entrenamiento'], fisica=cfg.fisica)})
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
    metricas = {'global': {**_denominador(evaluacion), 'mae_v': error, 'residuo': meta['residuo_medio'],
                           'mae_fisica': error_fisica, 'mae_activo': error_actual},
                'familias': metricas_por_familia(candidato, evaluacion, residuos,
                                                 ModeloMallado(exponente=cfg.exponente_carga), actual)}
    veredicto = evaluar_candidato(metricas, politica)
    fallos += [b for b in veredicto['bloqueos'] if not b.startswith('global:')]
    # 044:RF-8: con esto, el manifiesto y los identificadores de cada partición se puede repetir la evaluación.
    meta['evaluacion'] = {
        'schema_version': 1, 'politica': asdict(politica), 'politica_hash': politica.hash,
        'alcance': alcance_de(politica), 'veredicto': veredicto,
        'unidades': {'mae_v': 'p.u.', 'residuo': 'p.u.', 'mae_fisica': 'p.u.', 'mae_activo': 'p.u.'},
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
            'modelo_registro': 'pinn', 'fallos': fallos, 'mae_fisica': error_fisica, 'mae_en_uso': error_actual,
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
    destino.mkdir(parents=True, exist_ok=True)
    filas = {}
    for parte in PARTICIONES_COLAB:
        n = 0
        with (destino / f'{parte}.jsonl').open('w', encoding='utf-8', newline='\n') as f:
            for m in grupos[parte]:
                e = bufer.leer(identidades[id(m)])        # uno a uno: un búfer grande no cabe entero
                fila = seudonimo({'grafo': e.topologia['grafo'], 'tensiones': e.flujo['tensiones']['valores']})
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
    for parte in PARTICIONES_COLAB:
        grupos[parte], ids[parte] = [], []
        with (datos / f'{parte}.jsonl').open(encoding='utf-8') as f:
            for linea in f:
                if linea.strip():
                    fila = json.loads(linea)
                    grupos[parte].append(muestra(fila['grafo'], fila['tensiones'], fila.get('familia') or ''))
                    ids[parte].append(fila['id'])
        if not grupos[parte]:
            raise ValueError(f'el paquete no trae episodios de {parte}')
    cfg = Entrenamiento(**json.loads((datos / 'cfg.json').read_text(encoding='utf-8')))
    return grupos, ids, cfg


def entrenar_colab(datos: Path | str, salida: Path | str, *, semilla: int | None = None, epocas: int | None = None,
                   log: Callable[[str], None] = lambda _m: None) -> dict[str, Any]:
    """113:RF-60: ajusta los miembros en Colab con el código de siempre y deja el candidato en ``salida``.

    Sin prueba, sin registro y sin promover nada: la puerta es la local (``examinar_colab``). El modelo de carga se elige
    con el entrenamiento, como aquí; la calibración conforme se mide para el informe y la vuelve a hacer la puerta.
    """
    torch = _torch()
    grupos, ids, cfg = leer_paquete_colab(datos)
    cambios = {k: v for k, v in (('semilla', semilla), ('epocas', epocas)) if v is not None}
    cfg = Entrenamiento(**{**cfg.__dict__, **cambios})
    cfg = Entrenamiento(**{**cfg.__dict__,
                           'exponente_carga': elegir_exponente(grupos['entrenamiento'], fisica=cfg.fisica)})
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
    bloqueo, prep = _preparar_ajuste(bufer, Consulta(), None, puertas, None, log)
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
            'politica_hash': (meta.get('evaluacion') or {}).get('politica_hash')}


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
    if (raiz / 'promovido.json').is_file():
        version = json.loads((raiz / 'promovido.json').read_text(encoding='utf-8'))['version']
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

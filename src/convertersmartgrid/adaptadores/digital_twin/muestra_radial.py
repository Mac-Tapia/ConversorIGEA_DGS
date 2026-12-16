"""La muestra del gemelo y su física: el grafo en arrays por unidad, el balance y los flujos radial y mallado.

Es la base de la que dependen el oráculo, la PINN por fases, las subredes por alimentador, la matriz de familias y los
agentes de obras. Estaba dentro de ``oraculo.py`` y cada uno la importaba de allí, y el oráculo a su vez los importaba a
ellos: la guarda de capas (002:RF-4, 065:RF-16) encontró el 2026-12-06 once aristas en ciclo entre el oráculo,
``escenarios``, ``matriz_familias``, ``pinn_fases``, ``subred`` y ``madrl_obras``. Aquí no se importa ninguno de ellos;
``oraculo`` vuelve a exponer estos nombres, así que quien los leía de allí no cambia.
"""
from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

import numpy as np

from .contratos_fisicos import Z_ACOPLADOR_PU, controles_volt_var, posicion_de_toma, validar_alcance_fisico
from .flujo_fases import aviso_sin_letras, datos_de_fases, tiene_letras
from .rasgos import fases_y_susceptancia, trafo_de_sed

#: Clave del grafo con los cortes ya hechos: un grafo rehecho de una muestra no trae la clase de sus ramas (``subred``).
CLAVE_CORTES = 'alimentadores'


#: Potencia base del sistema por unidad (MVA).
S_BASE = 10.0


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
    cargabilidad: dict | None = None      # 082:RF-49: rama → % de DIgSILENT (``cargabilidad_de_flujo``); ``None`` sin dato
    etiquetas_sin_fuente: int = 0         # tensiones medidas en barras que el grafo deja sin fuente
    s_ramas: np.ndarray | None = None     # nodos: de ``s_shunt``, lo que va a tierra en las ramas (115:RF-7 a, b)
    fases: Any = None                     # 082:RF-21: ``flujo_fases.DatosFases`` si el grafo trae las letras de fase
    aviso_fases: str | None = None        # 082:RF-20: el grafo tiene ramas de menos de tres fases sin sus letras
    fases_rama: np.ndarray | None = None  # 082:RF-39: E, número de fases de cada arista; ``nan`` sin dato
    b_rama: np.ndarray | None = None      # 082:RF-39: E, susceptancia a tierra de la rama (p.u.); ``nan`` sin dato
    seds: dict | None = None              # 082:RF-40: nodo → transformadores de su SED (``rasgos.trafo_de_sed``)
    volt_var: int = 0                     # 082:RF-86: equipos con control Volt/VAR que la versión 3 no representaba
    red: str = ''                         # 082:RF-60: huella del sistema de una subred; vacía, la de sus propios nodos
    cortes: list | None = None            # 082:RF-61: los alimentadores del grafo leído (``subred.cortes_serializados``)
    alimentador: str = ''                 # 082:RF-56: la cabecera de la subred de la que sale la muestra
    v_fases: np.ndarray | None = None     # 082:RF-71: nodos × 3, la tensión medida de cada fase (``nan`` sin medida)
    base_fases: tuple | None = None       # 082:RF-69: (exponente, V y θ de cada fase de la base), de ``pinn_fases``
    equilibrado: bool = False             # 118:RF-29: el proyecto calcula equilibrado (``iopt_net`` = 0 en su ComLdf)


def _factor_toma(toma: Mapping[str, Any] | None) -> tuple[float, int]:
    """Lo que multiplica la tensión nominal la toma, y en qué lado (0 alta, 1 baja)."""
    if not toma or not toma.get('paso_pct'):
        return 1.0, 0
    pasos = posicion_de_toma(toma) - float(toma.get('neutra') or 0.0)       # 082:RF-83: la que dejó el flujo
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
    fases_rama, b_rama = [], []                          # 082:RF-39: rasgos de csg2
    # 082:RF-45: el grafo rehecho de una muestra ya no trae clases ni tipos de sus ramas: trae sus SED en el nodo.
    seds = {pos[n]: [list(t) for t in d['sed_trafos']] for n, d in nodos.items() if d.get('sed_trafos')}
    rehecho = bool(seds)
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
        fases_r, b_r = fases_y_susceptancia(r, z_base)
        sed = None if rehecho else trafo_de_sed(r, kv[a], kv[b])
        if sed is not None:
            seds.setdefault(b if sed[0] == 1 else a, []).append(sed[1])
        for u, w, r_u, r_w in ((a, b, en_a, en_b), (b, a, en_b, en_a)):
            fases_rama.append(fases_r)
            b_rama.append(b_r)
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
                   aviso_fases=aviso_sin_letras(grafo), fases_rama=np.array(fases_rama, dtype=float),
                   b_rama=np.array(b_rama, dtype=float), seds=seds,
                   volt_var=int(grafo['volt_var']) if 'volt_var' in grafo else controles_volt_var(grafo),
                   equilibrado=_calcula_equilibrado(grafo))


def _calcula_equilibrado(grafo: Mapping[str, Any]) -> bool:
    """Si el ComLdf del proyecto leído calcula equilibrado (118:RF-29). Solo un ``iopt_net`` leído y igual a 0 lo dice:
    sin el dato, el modo de siempre (por fases si el grafo trae sus letras). Por qué: el oráculo juzgaba por fases las
    redes con letras aunque el proyecto calculara equilibrado, y su veredicto no era el de DIgSILENT."""
    valor = ((grafo.get('controles') or {}).get('comldf') or {}).get('iopt_net')
    try:
        return valor is not None and int(valor) == 0
    except (TypeError, ValueError):
        return False


def cargabilidad_de_flujo(flujo: Mapping[str, Any] | None) -> dict[str, float] | None:
    """082:RF-49: la cargabilidad (%) de cada línea y transformador que leyó DIgSILENT, por la identidad de su rama.

    La lectura del flujo (``tools/digital_twin_snapshot_pf.resultados``) la agrupa en líneas y transformadores; un flujo
    sin corrientes la trae como ``ausente``. Sin dato se devuelve ``None``, no un cero: un cero sería un error medido.
    """
    valores = ((flujo or {}).get('cargabilidad') or {}).get('valores')
    if not isinstance(valores, Mapping):
        return None
    salida: dict[str, float] = {}
    pendientes = [valores]
    while pendientes:
        for clave, valor in pendientes.pop().items():
            if isinstance(valor, Mapping):
                pendientes.append(valor)
            elif type(valor) in (int, float) and math.isfinite(valor):
                salida[str(clave)] = float(valor)
    return salida or None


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
        # 082:RF-21: ``flujo_fases.resolver_red`` la resuelve por fases; 118:RF-29: solo si el proyecto calcula
        # desequilibrado, como DIgSILENT (con ``iopt_net`` = 0, el Z-bus equilibrado).
        m.sistema.fases = None if m.equilibrado else m.fases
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
            radial = ModeloRadial(exponente=self.exponente).predecir(grafo_de_muestra(m))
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


def torch_ml():
    try:
        import torch
    except ImportError as exc:     # el extra «ml» no está instalado
        raise ImportError('PyTorch no está instalado (extra «ml»): el oráculo PINN no está '
                          'disponible; ModeloRadial cumple el mismo contrato') from exc
    return torch


def media_por_grafo(valores, grafo, grafos: int):
    """La media de ``valores`` en cada grafo; 0 en el que no tiene ninguno, como ``_terminos_torch`` sin barras libres."""
    torch = torch_ml()
    suma = torch.zeros(grafos, dtype=valores.dtype, device=valores.device).index_add_(0, grafo, valores)
    cuenta = torch.zeros(grafos, dtype=valores.dtype, device=valores.device).index_add_(
        0, grafo, torch.ones_like(valores))
    return torch.where(cuenta > 0, suma / cuenta.clamp(min=1), torch.zeros_like(suma)), cuenta


#: 082:RF-69 a RF-72: ``csg3f`` es la PINN por fases de ``pinn_fases.py``; ``csg`` y ``csg2`` siguen equilibradas.
ARQUITECTURA_FASES = 'csg3f'


#: 082:RF-34: la desviación mínima del objetivo normalizado. Si la física ya da las etiquetas, dividir por su desviación
#: (0) haría infinito el término de datos. 10⁻⁶ p.u. es unas diez veces la resolución de float32 en 1 p.u. (1,2·10⁻⁷), con
#: que entrena la red: por debajo, la diferencia es ruido de redondeo. No 10⁻⁴: una red sintética con la carga a
#: corriente constante como etiqueta ya da 1,1·10⁻⁵, y el piso habría deshecho la normalización.
PISO_DESVIACION_OBJETIVO = 1e-6


def nodos_fuera_de_rango(m: Muestra, dominio: Mapping[str, Any]) -> np.ndarray:
    """Qué nodos traen algún dato fuera del rango aprendido, con un margen del 10 % del rango."""
    lo, hi = np.array(dominio['x_min']), np.array(dominio['x_max'])
    margen = 0.1 * np.maximum(hi - lo, 1e-6)
    return ((m.x < lo - margen) | (m.x > hi + margen)).any(axis=1)


def fraccion_fuera_de_rango(m: Muestra, dominio: Mapping[str, Any]) -> float:
    """Cuánto se sale una red de lo aprendido, de 0 a 1: la fracción de sus nodos fuera de rango (045:RF-9, RF-16).

    Saber solo si está fuera dejaba igual una red con la carga del día y otra con treinta veces más, y el aprendizaje
    activo no las distinguía (T6 del 2026-11-21).
    """
    return float(np.mean(nodos_fuera_de_rango(m, dominio))) if len(m.ids) else 0.0



#: Fracciones de la corrección que se prueban, de mayor a menor; la última es la física sola.
ESCALAS_DE_CORRECCION = (1.0, 0.5, 0.25, 0.125, 0.0625, 0.0)


#: Suelo de la dispersión en el cociente conforme: con los tres miembros casi iguales en una
#: barra, |error|/σ se disparaba y el cuantil salía de una sola barra (027:RF-12).
EPS_CONFORME = 1e-4


def grafo_de_muestra(m: Muestra) -> dict:
    """Reconstruye el grafo equilibrado de una muestra (para evaluar con el contrato ``predecir``).

    Sin las fases: ``oraculo._grafo_de_muestra`` las añade con ``pinn_fases``, que depende de este módulo.
    """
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
        if m.seds and i in m.seds:
            nodos[n]['sed_trafos'] = [list(t) for t in m.seds[i]]          # 082:RF-45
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
        # 082:RF-45: lo que csg2 ve de la rama y la rama rehecha ya no trae (su Y va como banco en la barra). Las fases van
        # en ``fases_rasgo`` y no en ``fases``: sin letras, ``aviso_sin_letras`` avisaría de un grafo por fases que no es.
        for campo, valores in (('fases_rasgo', m.fases_rama), ('b_pu', m.b_rama)):
            if valores is not None and np.isfinite(valores[k]):
                ramas[-1][campo] = float(valores[k])
    # Sin versión ni motivos, lo evaluado parecería una red distinta de la que salió la muestra.
    grafo = {'nodos': nodos, 'ramas': ramas, 'version': m.version, 'bloqueos_heredados': list(m.bloqueos),
             'volt_var': m.volt_var}
    if m.cortes is not None:
        grafo[CLAVE_CORTES] = [dict(c) for c in m.cortes]                 # 082:RF-61
    return grafo

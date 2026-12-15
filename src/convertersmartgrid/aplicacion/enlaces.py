"""Puntos de enlace y caminos cerrados de la red unida (spec 022, RF-26 a RF-31, RF-34).

La red de distribución se opera radial: cada barra se alimenta desde una sola SET por un
solo camino, y los alimentadores se enlazan con maniobras normalmente abiertas. El usuario,
el 2026-10-17: «lo que debe identificar son los puntos de enlace y abrirlos para ejecutar
el flujo de potencia; ahí debe trabajar el oráculo», y los anillos dentro de un mismo
alimentador «debe abrirlos» (IN191 trae tres en el TXT de referencia).

Los enlaces entre alimentadores ya salen de la unión (:class:`~convertersmartgrid.aplicacion.combine.TiePoint`,
abiertos). Aquí se buscan los caminos cerrados que queden —por tramos y maniobras
cerrados— entre dos SET, entre dos alimentadores o dentro de uno, y se abre en cada uno la
maniobra más lejana de su fuente o, si no tiene ninguna, el tramo más lejano.
"""
from __future__ import annotations

import heapq
from collections import defaultdict
from dataclasses import dataclass, replace

from ..dominio.model import FeederModel, SwitchingDevice

_RAIZ = '\x00raiz'


@dataclass(frozen=True)
class Apertura:
    """Lo que se abrió para que la red quede radial (022:RF-34)."""

    elemento: str
    clase: str              # 'acoplador' | 'maniobra' | 'tramo'
    motivo: str             # 'entre_set' | 'entre_alimentadores' | 'anillo'
    alimentadores: tuple[str, ...]
    sets: tuple[str, ...]

    def texto(self) -> str:
        que = {'entre_set': 'camino cerrado entre ' + ' y '.join(self.sets),
               'entre_alimentadores': 'camino cerrado entre ' + ' y '.join(self.alimentadores),
               'anillo': f'anillo de {self.alimentadores[0]}'}[self.motivo]
        return f'{self.clase} {self.elemento} abierto: {que}'


def enlaces(model: FeederModel) -> list[dict]:
    """Los puntos de enlace con sus dos alimentadores y sus dos SET (022:RF-26, RF-27)."""
    info = model.combined
    if info is None:
        return []
    set_de = {c.feeder: c.set_codigo for c in info.cabeceras}
    return [{'nombre': t.name, 'nodo': t.original_node, 'alimentadores': (t.feeder_a, t.feeder_b),
             'sets': (set_de.get(t.feeder_a, 'Sin SET'), set_de.get(t.feeder_b, 'Sin SET')),
             'kv': t.nominal_kv} for t in info.ties]


def fuentes_de(model: FeederModel) -> dict[str, str]:
    """Nodo fuente → alimentador o barra: las barras de SET y las cabeceras «Sin SET»."""
    info = model.combined
    if info is not None and info.barras_set:
        out = {b.node_id: b.set_codigo for b in info.barras_set}
        for f in info.feeders:
            if f.name in info.sin_set:
                out[f.source_node] = f.name
        return out
    if info is not None:
        return {f.source_node: f.name for f in info.feeders}
    return {model.source_node: model.name}


def _aristas(model: FeederModel):
    """(nombre, clase, a, b, largo, abierta) de tramos y acopladores. Un tramo con una
    maniobra abierta está abierto; con una cerrada, es «maniobra» (se abre ella)."""
    maniobras = defaultdict(list)
    for d in model.devices:
        if isinstance(d, SwitchingDevice) and d.section_id:
            maniobras[d.section_id].append(d)
    out = []
    for ln in model.lines:
        ds = maniobras.get(ln.section_id, [])
        abierta = any(int(d.on_off) == 0 for d in ds)
        out.append((ln.section_id, 'maniobra' if ds else 'tramo', ln.from_node, ln.to_node,
                    float(ln.length_m or 0.0), abierta))
    for c in model.couplers:
        out.append((c.name, 'acoplador', c.node_a, c.node_b, 0.0, int(c.on_off) == 0))
    return out


def _arbol(aristas, fuentes):
    vecinos = defaultdict(list)
    for i, (nombre, _cl, a, b, largo, abierta) in enumerate(aristas):
        if not abierta and a != b:
            vecinos[a].append((b, i))
            vecinos[b].append((a, i))
    for f in fuentes:
        vecinos[_RAIZ].append((f, -1))
    dist, padre, raiz_de = {}, {}, {}
    cola = [(0.0, '', _RAIZ, None, -1)]
    while cola:
        d, _n, u, de, i = heapq.heappop(cola)
        if u in dist:
            continue
        dist[u], padre[u] = d, (de, i)
        raiz_de[u] = u if de == _RAIZ else raiz_de.get(de)
        for v, j in sorted(vecinos.get(u, ()), key=lambda p: (aristas[p[1]][0] if p[1] >= 0 else '', p[0])):
            if v not in dist:
                largo = aristas[j][4] if j >= 0 else 0.0
                heapq.heappush(cola, (d + largo, aristas[j][0] if j >= 0 else v, v, u, j))
    en_arbol = {i for _de, i in padre.values() if i is not None and i >= 0}
    return dist, padre, raiz_de, en_arbol


def _camino(padre, nodo) -> list[int]:
    out = []
    while padre.get(nodo, (None, -1))[0] not in (None, _RAIZ):
        de, i = padre[nodo]
        out.append(i)
        nodo = de
    return out


def abrir_caminos_cerrados(model: FeederModel) -> list[Apertura]:
    """Abre lo necesario para que cada barra alimentada lo esté desde una sola fuente por
    un solo camino (022:RF-29 a RF-31). Modifica el modelo y devuelve las aperturas.

    Cada vuelta abre un elemento de un ciclo, que nunca deja barras sin alimentar; se
    recalcula hasta que no quede ninguno. Determinista: a igual distancia, el nombre.
    """
    fuentes = fuentes_de(model)
    info = model.combined
    alim_de_nodo = (info.feeder_of_node if info is not None else {})
    aperturas: list[Apertura] = []
    while True:
        aristas = _aristas(model)
        dist, padre, raiz_de, en_arbol = _arbol(aristas, sorted(fuentes))
        fuera = sorted((i for i, (_n, _c, a, b, _l, abierta) in enumerate(aristas)
                        if not abierta and a != b and a in dist and b in dist and i not in en_arbol),
                       key=lambda i: aristas[i][0])
        if not fuera:
            return aperturas
        k = fuera[0]
        _n, _c, a, b, _l, _ab = aristas[k]
        ca, cb = _camino(padre, a), _camino(padre, b)
        ciclo = (set(ca) ^ set(cb)) | {k}

        def lejania(i):
            x = aristas[i]
            return ((dist.get(x[2], 0.0) + dist.get(x[3], 0.0)) / 2, x[0])

        maniobras = [i for i in ciclo if aristas[i][1] in ('acoplador', 'maniobra')
                     and not (aristas[i][1] == 'acoplador' and aristas[i][0].startswith('CAB_'))]
        elegida = max(maniobras or [i for i in ciclo if aristas[i][1] == 'tramo'] or list(ciclo),
                      key=lejania)
        ra, rb = raiz_de.get(a), raiz_de.get(b)
        barras = {x.node_id for x in info.barras_set} if info is not None else set()
        # La barra de SET es de todos sus alimentadores: no dice de quién es el camino.
        alims = tuple(sorted({f for i in ciclo for n in aristas[i][2:4] if n not in barras
                              for f in alim_de_nodo.get(n, [])}))
        sets_ = tuple(sorted({fuentes[r] for r in (ra, rb) if r in barras}))
        if ra != rb and len(sets_) > 1:
            motivo = 'entre_set'
        elif len(alims) > 1:
            motivo = 'entre_alimentadores'
        else:
            motivo = 'anillo'
        nombre, clase = aristas[elegida][0], aristas[elegida][1]
        _abrir(model, nombre, clase, aristas[elegida], dist)
        aperturas.append(Apertura(nombre, clase, motivo, alims or (model.name,), sets_))


def _abrir(model: FeederModel, nombre: str, clase: str, arista, dist) -> None:
    if clase == 'acoplador':
        model.couplers[:] = [replace(c, on_off=0) if c.name == nombre else c for c in model.couplers]
        return
    if clase == 'maniobra':
        model.devices[:] = [replace(d, on_off=0) if isinstance(d, SwitchingDevice)
                            and d.section_id == nombre else d for d in model.devices]
        return
    # Un tramo sin maniobra: un punto abierto en su extremo más lejano de la fuente.
    _n, _c, a, b, _l, _ab = arista
    lejos, lado = (b, 1) if dist.get(b, 0.0) >= dist.get(a, 0.0) else (a, 0)
    linea = next(ln for ln in model.lines if ln.section_id == nombre)
    feeders = (model.combined.feeder_of_node.get(lejos, ['']) if model.combined else [model.name])
    model.devices.append(SwitchingDevice(
        kind='punto_abierto', section_id=nombre, location='', terminal_side=lado,
        node_id=lejos, eq_id=f'NA_{nombre}', eq_number=f'NA_{nombre}', phase=linea.phase,
        on_off=0, locked=0, eq_state=0, feeder=feeders[0] if feeders else ''))


#: Distancia máxima entre la red de un alimentador y la de otro para reconstruir el tramo
#: que falta (022:RF-57): TM196 quedaba a 78 m de TM194 y TM191 a 15 m de TM195.
DISTANCIA_MAX_M = 100.0
#: Prefijo del tramo que añade la reconstrucción: no viene de la entrada (completitud).
PREFIJO_RECONSTRUIDO = 'REC_'


@dataclass(frozen=True)
class Reconstruccion:
    """Un alimentador unido por medida a la red de otro (022:RF-57 a RF-60)."""

    alimentador: str
    donante: str
    nodo: str               # el del alimentador reconstruido
    nodo_donante: str
    distancia_m: float
    tramo: str              # el tramo nuevo
    abierto: str            # lo que se abrió: un elemento del donante o el tramo nuevo
    medida_kw: float
    medida_donante_kw: float
    kva_pasado: float
    kva_donante: float
    cargas_pasadas: int

    def texto(self) -> str:
        if not self.cargas_pasadas:
            return (f'{self.alimentador} reconstruido: tramo {self.tramo} de '
                    f'{self.distancia_m:.0f} m hasta {self.donante}, abierto; activado sin carga '
                    'pasada.')
        return (f'{self.alimentador} reconstruido: tramo {self.tramo} de {self.distancia_m:.0f} m '
                f'hasta la red de {self.donante}; abierto {self.abierto} y pasadas '
                f'{self.cargas_pasadas} cargas ({self.kva_pasado:,.0f} de '
                f'{self.kva_donante:,.0f} kVA), por sus medidas {self.medida_kw:,.0f} y '
                f'{self.medida_donante_kw:,.0f} kW.')


def _mas_cercano(model: FeederModel, receptor: str, distancia_max_m: float, solo: set[str] | frozenset[str] = frozenset(),
                 excluir: set[str] | frozenset[str] = frozenset()):
    """(distancia, nodo propio, nodo de otro) más cercanos de la misma tensión, o None; con ``solo``, el otro nodo es de
    uno de esos alimentadores (022:RF-141)."""
    import math

    info = model.combined
    # ``excluir``: las cabeceras de antes de esta orden. La de un donante partido (022:RF-143) pasa al heredero con otro
    # nombre de fuente y TM103 se unía a la de TM104, a 67 m junto a la SET, en lugar de a su final.
    barras = {b.node_id for b in info.barras_set} | {f.source_node for f in info.feeders} | set(excluir)
    # Solo los extremos de su red (un tramo): lo que falta está al final. Ni la barra de SET
    # ni las cabeceras, juntas en la SET; en Chincha (2026-10-18) un nodo de TM196 junto a la
    # SET quedaba a 7 m de TM194 y pasaba 2 000 de los 9 000 kVA que tocaban; su final está a 78 m.
    grado: dict[str, int] = defaultdict(int)
    for ln in model.lines:
        grado[ln.from_node] += 1
        grado[ln.to_node] += 1
    propios = sorted(n for n, fs in info.feeder_of_node.items() if receptor in fs
                     and n not in barras and grado[n] == 1)
    kv = next((info.node_kv.get(n) for n in propios if n in info.node_kv), None)

    def xy(nodo):
        p = model.nodes.get(nodo)
        if p is None or p.x is None or p.y is None or p.coord_inferida:
            return None
        return p.x, p.y

    otros = [(m, xy(m)) for m, fs in sorted(info.feeder_of_node.items())
             if receptor not in fs and m not in barras and info.node_kv.get(m) == kv
             and (not solo or any(f in solo for f in fs))]
    otros = [(m, p) for m, p in otros if p is not None]
    mejor = None
    for n in propios:
        a = xy(n)
        if a is None:
            continue
        for m, b in otros:
            clave = (math.hypot(a[0] - b[0], a[1] - b[1]), n, m)
            if clave[0] <= distancia_max_m and (mejor is None or clave < mejor):
                mejor = clave
    return mejor, propios, kv


def reconstruir_por_medida(model: FeederModel, pedidos: dict[str, float],
                           medidas_kw: dict[str, float], *,
                           distancia_max_m: float = DISTANCIA_MAX_M,
                           donantes: dict[str, list[str]] | None = None
                           ) -> tuple[list[Reconstruccion], list[str]]:
    """Une cada alimentador de ``pedidos`` (alimentador → su medida en kW) a la red de otro
    por el tramo que falta y le pasa la parte que le toca (022:RF-57 a RF-60).

    ``medidas_kw`` son las de los demás, para repartir con el donante. Va antes de
    :func:`abrir_caminos_cerrados`: el tramo nuevo y el punto abierto dejan la red radial.
    Devuelve las reconstrucciones y los avisos. Determinista: a igual distancia, el nombre.
    """
    info = model.combined
    if info is None:
        return [], ['La reconstrucción por medida necesita la red unida.']
    hechas: list[Reconstruccion] = []
    avisos: list[str] = []
    # 022:RF-143 (Chincha, 2026-12-13): TM103 y TM106 se unen a la misma rama del final de TM104; el primero se la
    # llevaba y el segundo quedaba sin ningún nodo de TM104 a menos de 100 m. Primero el que más mide, y el que viene
    # después puede unirse a la parte del donante que ya pasó a otro reconstruido de esta orden (su heredero), que
    # entonces reparte con él según sus medidas.
    orden = sorted(pedidos, key=lambda f: (-max(0.0, float(pedidos[f] or 0.0)), f))
    herederos: dict[str, set[str]] = defaultdict(set)
    cabeceras_de_antes = frozenset(f.source_node for f in info.feeders)
    for posicion, receptor in enumerate(orden):
        medida = max(0.0, float(pedidos[receptor] or 0.0))
        # 022:RF-141 (Chincha, 2026-12-13): el donante es el vecino que dio el plan (el que tiene clientes que miden lo
        # que falta), no el nodo más cercano: TM103 debía unirse a TM104 y se unió a TM105, se llevó sus SED (las de
        # Exalmar) y TM105 dejó de caber en su red; la orden siguiente pedía reconstruir TM105, en cascada.
        solo = frozenset((donantes or {}).get(receptor) or ())
        if solo:
            solo = solo | frozenset(h for d in solo for h in herederos.get(d, ()))
        mejor, propios, kv = _mas_cercano(model, receptor, distancia_max_m, solo, cabeceras_de_antes)
        if mejor is None:
            avisos.append(f"{receptor}: ningún nodo de {' o '.join(sorted(solo)) if solo else 'otro alimentador'} de su "
                          f'tensión a menos de {distancia_max_m:g} m; se convierte como está.'
                          if kv else f'{receptor}: no está en la red unida.')
            continue
        d, n, m = mejor
        donante = sorted(f for f in info.feeder_of_node[m] if f != receptor and (not solo or f in solo))[0]
        # El árbol antes del tramo nuevo, solo en la red del donante y desde su cabecera: con
        # toda la red, el nodo de unión de TM194 se alcanzaba por otro camino y el corte
        # dejaba 2 000 de los 9 000 kVA que tocaban (Chincha, 2026-10-18).
        # Sin la barra de SET: es de todos sus alimentadores y por ella el árbol del donante
        # seguía a la red de los demás.
        barras_set = {b.node_id for b in info.barras_set}
        nodos_donante = {x for x, fs in info.feeder_of_node.items()
                         if donante in fs and x not in barras_set}
        cabecera = next((f.source_node for f in info.feeders if f.name == donante), None)
        aristas = [x for x in _aristas(model)
                   if x[2] in nodos_donante and x[3] in nodos_donante]
        dist, padre, _raiz, _en = _arbol(aristas, [cabecera] if cabecera else [])
        hijos = defaultdict(list)
        for v, (u, _i) in padre.items():
            if u not in (None, _RAIZ):
                hijos[u].append(v)

        def aguas_abajo(v):
            out, pila = set(), [v]
            while pila:
                x = pila.pop()
                if x not in out:
                    out.add(x)
                    pila.extend(hijos.get(x, ()))
            return out

        kva_de = defaultdict(float)
        for s in model.seds:
            kva_de[s.node_id] += float(s.design_kva or 0.0)
        if not model.seds:
            for ld in model.loads:
                kva_de[ld.node_id] += float(ld.connected_kva or 0.0)
        kva_donante = sum(kva_de[x] for x, fs in info.feeder_of_node.items() if donante in fs)
        # El heredero de esta orden mide lo que pidió, no está en ``medidas_kw``.
        medida_donante = max(0.0, float(medidas_kw.get(donante, pedidos.get(donante)) or 0.0))
        # 022:RF-143 (Chincha, 2026-12-13): TM103 (1 601 kW) y TM106 (4 665 kW) tienen su red en TM104, que mide
        # 54 kW. Repartida solo contra los 54 kW, TM103 se llevó 78 de las 79 cargas y TM106 quedó sin ningún nodo de
        # TM104 cerca (a las 12:33, al revés). El primero separa del donante la parte de todos los que vienen después
        # con el mismo donante (8 130 de los 9 130 kVA de TM104); los siguientes la reparten con él como heredero.
        medida_grupo = medida + sum(max(0.0, float(pedidos[o] or 0.0)) for o in orden[posicion + 1:]
                                    if donante in ((donantes or {}).get(o) or ()))
        objetivo = (kva_donante * medida_grupo / (medida_grupo + medida_donante)
                    if medida > 0 and medida_grupo + medida_donante > 0 else 0.0)
        tramo_nuevo = f'{PREFIJO_RECONSTRUIDO}{receptor}_{m}'[:40]
        # Del mismo tipo que el tramo que llega al nodo propio: es el que se cortó en la base.
        plantilla = next(ln for ln in model.lines if n in (ln.from_node, ln.to_node))
        linea = replace(plantilla, section_id=tramo_nuevo, from_node=n, to_node=m,
                        length_m=round(d, 3), txt_length_m=None, length_source='georef')
        model.lines.append(linea)
        model.section_by_id[tramo_nuevo] = linea
        candidatos = []
        if objetivo > 0:
            for i in _camino(padre, m):
                nombre, clase, a, b, _l, _ab = aristas[i]
                if clase == 'acoplador' and nombre.startswith('CAB_'):
                    continue
                if nombre.startswith(PREFIJO_RECONSTRUIDO):
                    # 022:RF-143: el tramo nuevo del heredero es su única unión; abrirlo dejaba a TM106 sin red.
                    continue
                hijo = a if padre.get(a, (None,))[0] == b else b
                abajo = aguas_abajo(hijo)
                kva = sum(kva_de[x] for x in abajo)
                candidatos.append((abs(kva - objetivo), nombre, i, abajo, kva))
            cab = next((c for c in info.cabeceras if c.feeder == donante), None)
            if cab is not None and cabecera in dist:
                todo = aguas_abajo(cabecera)
                if medida_donante <= 0:
                    # Toda la red del donante, abriendo su cabecera: solo si no mide nada.
                    candidatos.append((abs(sum(kva_de[x] for x in todo) - objetivo),
                                       cab.coupler, None, todo,
                                       sum(kva_de[x] for x in todo)))
                else:
                    # RF-58b: el donante conserva las ramas de su cabecera más cercanas a su
                    # parte; el reconstruido, las demás. Cuando la unión cuelga de una rama de
                    # la cabecera, ningún corte del camino pasa más que esa rama (TM196 y
                    # TM194 en Chincha, 2026-10-18: TM194 mide 31 kW y no puede quedar fuera).
                    kva_receptor = sum(kva_de[x] for x, fs in info.feeder_of_node.items()
                                       if receptor in fs and x not in barras_set)
                    partida = _partir_cabecera(hijos, aguas_abajo, kva_de, cabecera, m,
                                               kva_donante - objetivo, dist,
                                               (kva_receptor, medida_grupo, kva_donante,
                                                medida_donante))
                    if partida is not None:
                        quedan, abajo = partida
                        kva = sum(kva_de[x] for x in abajo)
                        candidatos.append((abs(kva - objetivo), cab.coupler, ('partir', quedan),
                                           abajo, kva))
        if medida_donante > 0:
            # RF-58b: con medida, el donante conserva algo de su red.
            candidatos = [c for c in candidatos if c[4] < kva_donante - 1e-9]
        kva_propio = sum(kva_de[x] for x, fs in info.feeder_of_node.items()
                         if receptor in fs and x not in barras_set)

        def falta(c_kva):
            # Lo que queda sin poder darse en los dos lados, en kVA frente a kW (RF-143).
            return (max(0.0, medida_grupo - (kva_propio + c_kva))
                    + max(0.0, medida_donante - (kva_donante - c_kva)))

        if candidatos and all(falta(c[4]) > 0 for c in candidatos) and falta(0.0) < min(falta(c[4]) for c in candidatos):
            # 022:RF-143 (Chincha, 2026-12-13): TM103 se une al final del tronco que TM106 acababa de recibir de TM104;
            # el único corte le pasaba los 6 130 kVA del tronco y TM106 quedaba con 93 kW para sus 4 665. Si ningún
            # corte deja a los dos dar su medida y no cortar deja menos sin cubrir, no se corta: el que no cabe se
            # calibra con su máxima en la ventana en que le basta su red (RF-118).
            candidatos = []
        if not candidatos:
            # RF-59: sin medida que pasar, el tramo nuevo queda abierto del lado del donante.
            model.devices.append(SwitchingDevice(
                kind='punto_abierto', section_id=tramo_nuevo, location='', terminal_side=1,
                node_id=m, eq_id=f'NA_{tramo_nuevo}', eq_number=f'NA_{tramo_nuevo}',
                phase=linea.phase, on_off=0, locked=0, eq_state=0, feeder=receptor))
            hechas.append(Reconstruccion(receptor, donante, n, m, d, tramo_nuevo, tramo_nuevo,
                                         medida, medida_donante, 0.0, kva_donante, 0))
            continue

        def posible(c):
            # Los dos tienen que poder dar lo que miden: el kVA instalado no baja de su kW.
            return (kva_propio + c[4] >= medida_grupo and kva_donante - c[4] >= medida_donante)

        _err, nombre, i, abajo, kva = min(
            candidatos, key=lambda c: (not posible(c), c[0], c[1]))[:5]
        if i is None:
            _abrir(model, nombre, 'acoplador', None, dist)
        elif isinstance(i, tuple):
            nombre = _cabecera_partida(model, donante, cabecera, i[1], padre, aristas)
        else:
            _abrir(model, nombre, aristas[i][1], aristas[i], dist)
        red = next((f.network_id for f in info.feeders if f.name == receptor), '')
        for x in abajo:
            info.feeder_of_node[x] = [receptor if f == donante else f
                                      for f in info.feeder_of_node.get(x, [])] or [receptor]
        pasadas = 0
        for k, ld in enumerate(model.loads):
            if ld.node_id in abajo and ld.feeder == donante:
                model.loads[k] = replace(ld, feeder=receptor, network_id=red or ld.network_id)
                pasadas += 1
        for k, s in enumerate(model.seds):
            if s.node_id in abajo and s.feeder == donante:
                model.seds[k] = replace(s, feeder=receptor, network_id=red or s.network_id)
        hechas.append(Reconstruccion(receptor, donante, n, m, d, tramo_nuevo, nombre, medida,
                                     medida_donante, kva, kva_donante, pasadas))
        herederos[donante].add(receptor)                                     # 022:RF-143
    return hechas, avisos


#: Hasta dónde de la cabecera del donante se buscan ramas que conserve (RF-58b): sus
#: tramos se reenganchan a su interruptor, así que solo las que salen junto a la SET.
DISTANCIA_RAMAS_M = 100.0


def _partir_cabecera(hijos, aguas_abajo, kva_de, cabecera: str, union: str,
                     kva_que_queda: float, dist, medidas):
    """Ramas que conserva el donante (RF-58b) y nodos que pasan al otro.

    Las ramas salen de nodos a menos de :data:`DISTANCIA_RAMAS_M` de su cabecera y no llevan
    la unión; se reenganchan a su interruptor. Se elige el grupo de ramas sin solaparse que
    deja a los dos con kVA para lo que miden y, entre esos, el más cercano a
    ``kva_que_queda``. En TM194 (Chincha, 2026-10-18) las dos ramas de la cabecera daban
    7 394 y 2 015 kVA, y la buena era una de 1 015 kVA a 44 m. ``None`` sin ramas.
    """
    from itertools import combinations

    kva_receptor, medida, kva_donante, medida_donante = medidas
    ramas = []
    for v in sorted(n for n, d in dist.items() if d <= DISTANCIA_RAMAS_M and n in hijos):
        for c in sorted(hijos[v]):
            debajo = aguas_abajo(c)
            if union not in debajo:
                ramas.append(((v, c), debajo, sum(kva_de[x] for x in debajo)))
    if not ramas:
        return None
    ramas = sorted(ramas, key=lambda r: (-r[2], r[0]))[:14]

    def grupos():
        for k in range(1, min(len(ramas), 4) + 1):
            for g in combinations(ramas, k):
                vistos: set = set()
                if all(not (r[1] & vistos) and not vistos.update(r[1]) for r in g):
                    yield g

    def nota(g):
        queda = sum(r[2] for r in g)
        posible = (queda >= medida_donante
                   and kva_receptor + kva_donante - queda >= medida)
        return (not posible, abs(queda - kva_que_queda), [r[0] for r in g])

    elegido = min(grupos(), key=nota)
    conservados = set().union(*(r[1] for r in elegido))
    return tuple(r[0] for r in elegido), aguas_abajo(cabecera) - conservados


def _cabecera_partida(model: FeederModel, donante: str, cabecera: str, quedan, padre,
                      aristas) -> str:
    """Un nodo de cabecera nuevo para el donante, con su interruptor y sus ramas (RF-58b).

    La cabecera de siempre pasa al reconstruido con las demás ramas. Devuelve el nombre de
    la cabecera nueva.
    """
    info = model.combined
    nueva = f'{cabecera}_{donante}'[:60]
    model.nodes[nueva] = replace(model.nodes[cabecera], node_id=nueva)
    info.node_kv[nueva] = info.node_kv.get(cabecera)
    info.feeder_of_node[nueva] = [donante]
    for origen, rama in quedan:
        # El tramo que sale de ``origen`` (la cabecera o un nodo junto a ella) hacia la rama
        # se reengancha a la cabecera nueva del donante.
        _u, i = padre[rama]
        nombre, clase, *_ = aristas[i]
        if clase == 'acoplador':
            model.couplers[:] = [
                replace(c, node_a=nueva if c.node_a == origen else c.node_a,
                        node_b=nueva if c.node_b == origen else c.node_b)
                if c.name == nombre else c for c in model.couplers]
            continue
        for k, ln in enumerate(model.lines):
            if ln.section_id == nombre:
                ln = replace(ln, from_node=nueva if ln.from_node == origen else ln.from_node,
                             to_node=nueva if ln.to_node == origen else ln.to_node)
                model.lines[k] = ln
                model.section_by_id[nombre] = ln
        model.devices[:] = [
            replace(d, node_id=nueva) if getattr(d, 'section_id', '') == nombre
            and getattr(d, 'node_id', '') == origen else d for d in model.devices]
    cab = next(c for c in info.cabeceras if c.feeder == donante)
    model.couplers[:] = [replace(c, node_b=nueva) if c.name == cab.coupler else c
                         for c in model.couplers]
    info.cabeceras[:] = [replace(c, node_cabecera=nueva) if c.feeder == donante else c
                         for c in info.cabeceras]
    info.feeders[:] = [replace(f, source_node=nueva) if f.name == donante else f
                       for f in info.feeders]
    return f'cabecera de {donante} partida'

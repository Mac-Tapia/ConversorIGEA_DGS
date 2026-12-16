"""Diagnóstico de cada alimentador antes de buscar obras, y las familias de obra que le corresponden (spec 118).

118:RF-6, RF-7: hasta el 2026-12-15 la escalera probaba las mismas familias, en el mismo orden, en todos los
alimentadores (bancos, sección, terna, transferencia, nivel, regulador; 098:RF-45), y cuando el oráculo no bastaba
DIgSILENT medía variante a variante: tres alimentadores de un sistema llevaron horas. El usuario (2026-12-15): «debe
adaptarse de acuerdo al diagnóstico a los problemas que surgen en cada caso, lo que le corresponde». Aquí se lee el flujo
del oráculo de un alimentador y se dice qué le pasa; ``obras_por_diagnostico`` da solo las familias que atacan ese
problema, en el orden de la escalera y con la SET nueva siempre al final.

Puro (118:RF-23, constitución P13): no habla con DIgSILENT ni con la red, no importa las capas de aplicación ni de
adaptadores y no lleva nombres de alimentadores, sistemas ni empresas. Los umbrales son los del perfil, a través de
``escalera_optima.Parametros`` (``tension_min_pu``, ``tension_max_pu``, ``cargabilidad_max_pct``, ``linea_larga_km``,
``regulador_min_km``), leídos por sus atributos con :meth:`Limites.de_parametros`.

Lo que lo alimenta, sin cambiar esas estructuras:

- ``adaptadores.optimizacion_oraculo.Medida`` (``converge``, ``u`` por barra en nombre corto, ``carga`` de las líneas en
  % de su nominal, ``carga_trafos`` de los transformadores): :meth:`EntradaDiagnostico.desde_medida`.
- La lectura de «Con proyecto» de ``services._preparar_oraculo`` (``datos['alimentadores'][f]``): ``barras_media`` y los
  tramos de la ``troncal`` y de los ``caminos`` (``nombre``, ``desde``, ``hasta``, ``maniobra``), con
  :meth:`Tramo.de_lectura`.
- Los vecinos de ``obras_pf.py --vecinos`` (``alimentador``, ``u_min``, ``carga_max_pct``, ``distancia_m``), con
  :meth:`Vecino.de_lectura`, los mismos de ``obras_integrales.vecinos_con_margen`` (087:RF-32).
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

# --- Clases del diagnóstico (118:RF-6) ---------------------------------------------------------------------------
NO_CONVERGE = 'no_converge'
REACTIVO = 'reactivo'
CAIDA_TRONCAL = 'caida_troncal'
SOBRECARGA_TRAMO = 'sobrecarga_tramo'
SOBRECARGA_SED = 'sobrecarga_sed'
TRANSFERENCIA = 'transferencia'
CARGA_LEJANA = 'carga_lejana'
SIN_PROBLEMA = 'sin_problema'

#: 118:RF-6: de más a menos grave. Sin convergencia no hay tensiones que leer: va primero y sola. La carga lejana es un
#: problema de estructura que ninguna obra de la red existente resuelve sola. Después, lo que daña equipos (la
#: sobrecarga térmica de un tramo y luego la de una SED) y, al final, la tensión, cuyas obras son las más baratas. La
#: transferencia no es un defecto propio sino una salida: va tras los problemas que alivia.
ORDEN_GRAVEDAD = (NO_CONVERGE, CARGA_LEJANA, SOBRECARGA_TRAMO, SOBRECARGA_SED, CAIDA_TRONCAL, REACTIVO, TRANSFERENCIA,
                  SIN_PROBLEMA)

# --- Familias de obra, con los nombres de la escalera (``escalera_optima.ESCALONES`` y ``obras_integrales.ORDEN``) ---
REVISION_FISICA = 'revision_fisica'
BANCOS = 'bancos'
TRANSFORMADOR = 'transformador'
SECCION = 'seccion'
TERNA = 'terna'
FAMILIA_TRANSFERENCIA = 'transferencia'
REGULADOR = 'regulador'
EXPRESO = 'expreso'
SET_NUEVA = 'set_nueva'
#: 118:RF-46: usuario (2026-12-15): «por qué no está en la escalera la migración a 22,9 kV, el traslado de carga, los
#: alimentadores nuevos y las troncales nuevas». Ya existían como obras (``obras_pf.CLASES``) pero el diagnóstico no las
#: pedía y la búsqueda nunca las probaba. ``EXPRESO`` es el alimentador nuevo desde su celda; la troncal nueva es el mismo
#: expreso con otra tensión (un caso real del 2026-12-15: la troncal en 22,9 kV).
TRASLADO = 'traslado'
MIGRACION = 'migracion'
TRONCAL_NUEVA = 'troncal_nueva'

#: 118:RF-7: el orden en que se ofrecen las familias. La revisión física va antes que cualquier obra (087:RF-89, 118:RF-8).
#: El transformador de la ficha compite con los bancos en el primer escalón (087:RF-83, RF-85: ``ESCALON_DE`` lo pone en
#: el de los bancos). Sección, terna y transferencia como en 098:RF-45. El regulador, al final de lo de corto plazo
#: (025:RF-44). Usuario (2026-12-15): la SET nueva es el último recurso; antes, una terna o una troncal nueva (el
#: alimentador expreso) desde su celda de la SET existente (042:RF-130, RF-131).
ORDEN_FAMILIAS = (REVISION_FISICA, BANCOS, TRANSFORMADOR, SECCION, TERNA, FAMILIA_TRANSFERENCIA, TRASLADO, REGULADOR,
                  MIGRACION, EXPRESO, TRONCAL_NUEVA, SET_NUEVA)

#: 118:RF-7: la parte de la caída de tensión que, si la da la reactancia por la potencia reactiva (X·Q frente a R·P),
#: hace del reactivo el problema: con más de la mitad, compensar en el sitio (bancos) sube más la tensión que cambiar el
#: conductor, que sobre todo baja R. Es física del tramo, no un valor de una empresa.
FRACCION_REACTIVA_DOMINANTE = 0.5
#: 118:RF-7: los tramos «de mayor caída» son los que, de mayor a menor, juntan esta parte de la caída del camino hasta la
#: barra más baja. Es la mitad: cambiar sección o tender terna en menos tramos no puede devolver lo que falta, y en más
#: tramos se paga conductor que casi no cae. Se ordenan por su caída, así que basta con pocos tramos si la concentran.
FRACCION_CAIDA_TRAMOS = 0.5
#: 087:RF-32: margen que debe conservar un vecino sobre los límites para recibir carga; los mismos de
#: ``obras_integrales.MARGEN_TENSION_PU`` y ``MARGEN_CARGA_PCT``, que no se importan para no subir de capa.
MARGEN_VECINO_TENSION_PU = 0.01
MARGEN_VECINO_CARGA_PCT = 10.0


@dataclass(frozen=True)
class Limites:
    """Los umbrales del perfil con que se diagnostica (118:RF-23): nada fijo de una empresa.

    ``fp_objetivo``: el factor de potencia objetivo del perfil, si lo da; sin él el reactivo se juzga solo por la parte
    reactiva de la caída. ``linea_larga_km`` y ``regulador_min_km``: los de ``escalera`` del perfil (042:RF-35, RF-49).
    """
    tension_min_pu: float
    tension_max_pu: float
    cargabilidad_max_pct: float
    linea_larga_km: float | None = None
    regulador_min_km: float | None = None
    fp_objetivo: float | None = None
    margen_vecino_tension_pu: float = MARGEN_VECINO_TENSION_PU
    margen_vecino_carga_pct: float = MARGEN_VECINO_CARGA_PCT

    @classmethod
    def de_parametros(cls, p: Any, fp_objetivo: float | None = None) -> Limites:
        """Desde ``escalera_optima.Parametros`` (o cualquier objeto con sus atributos), sin importarlo: el dominio no
        sube a la capa de aplicación."""
        return cls(tension_min_pu=float(p.tension_min_pu), tension_max_pu=float(p.tension_max_pu),
                   cargabilidad_max_pct=float(p.cargabilidad_max_pct),
                   linea_larga_km=_o_none(getattr(p, 'linea_larga_km', None)),
                   regulador_min_km=_o_none(getattr(p, 'regulador_min_km', None)),
                   fp_objetivo=_o_none(fp_objetivo))


@dataclass(frozen=True)
class Tramo:
    """Un tramo de media del alimentador, orientado de la cabecera hacia aguas abajo (``desde`` → ``hasta``).

    ``maniobra``: el interruptor o seccionador que lo abre (098:RF-11); ``r_ohm`` y ``x_ohm``, su impedancia, para saber
    qué parte de la caída es reactiva; ``largo_km``, para el regulador (042:RF-49)."""
    nombre: str
    desde: str
    hasta: str
    troncal: bool = False
    maniobra: str | None = None
    r_ohm: float | None = None
    x_ohm: float | None = None
    largo_km: float | None = None

    @classmethod
    def de_lectura(cls, t: Mapping[str, Any], troncal: bool = False) -> Tramo:
        """Un tramo de ``troncal`` o de ``caminos`` de la lectura (``obras_integrales.con_maniobras``): ``maniobra`` o
        ``maniobra_previa`` es un dict con ``nombre`` o un texto. ``r_ohm``, ``x_ohm`` y ``largo_km`` si los trae."""
        m = t.get('maniobra') or t.get('maniobra_previa')
        if isinstance(m, Mapping):
            m = m.get('nombre')
        return cls(nombre=str(t.get('nombre')), desde=str(t.get('desde') or ''), hasta=str(t.get('hasta') or ''),
                   troncal=bool(troncal or t.get('troncal')), maniobra=str(m) if m else None,
                   r_ohm=_o_none(t.get('r_ohm')), x_ohm=_o_none(t.get('x_ohm')), largo_km=_o_none(t.get('largo_km')))


@dataclass(frozen=True)
class Vecino:
    """Un alimentador vecino con su flujo de «Con proyecto» (``obras_pf.py --vecinos``, 087:RF-32)."""
    alimentador: str
    u_min: float | None
    carga_max_pct: float | None
    distancia_m: float | None = None

    @classmethod
    def de_lectura(cls, v: Mapping[str, Any]) -> Vecino:
        return cls(alimentador=str(v.get('alimentador')), u_min=_o_none(v.get('u_min')),
                   carga_max_pct=_o_none(v.get('carga_max_pct')), distancia_m=_o_none(v.get('distancia_m')))


@dataclass(frozen=True)
class CargaNueva:
    """Una carga nueva del alimentador: su barra de conexión, el camino de la cabecera hasta ella y lo que le falta para
    llegar a la red de media existente (0 si cuelga de una barra que ya existe)."""
    nombre: str
    barra: str
    camino_km: float = 0.0
    distancia_red_km: float = 0.0


@dataclass(frozen=True)
class EntradaDiagnostico:
    """Lo mínimo que se necesita de un alimentador para diagnosticarlo (118:RF-6).

    ``u``: tensión por barra (nombre corto, p.u.), como ``Medida.u``; ``u_fases``: si la hay, la de cada fase por barra
    (082: el oráculo por fases), y se juzga la fase más baja. ``carga_tramos`` y ``carga_sed``: % de su nominal, como
    ``Medida.carga`` y ``Medida.carga_trafos``. ``barras_media``: las de media del alimentador (082:RF-116); solo en ellas
    se juzga la tensión. ``tramos`` y ``seds``: los del alimentador; si se dan, solo ellos se juzgan (el flujo del oráculo
    es del sistema entero). ``p_cabecera_mw`` y ``q_cabecera_mvar``: la potencia que entra por su cabecera.
    """
    alimentador: str
    converge: bool
    u: Mapping[str, float] = field(default_factory=dict)
    carga_tramos: Mapping[str, float] = field(default_factory=dict)
    carga_sed: Mapping[str, float] = field(default_factory=dict)
    barras_media: Sequence[str] = ()
    tramos: Sequence[Tramo] = ()
    seds: Sequence[str] = ()
    vecinos: Sequence[Vecino] = ()
    cargas_nuevas: Sequence[CargaNueva] = ()
    p_cabecera_mw: float | None = None
    q_cabecera_mvar: float | None = None
    u_fases: Mapping[str, Sequence[float]] = field(default_factory=dict)

    @classmethod
    def desde_medida(cls, alimentador: str, medida: Any, **datos: Any) -> EntradaDiagnostico:
        """Desde una ``Medida`` del oráculo (o su ``para_criterio()``, un dict): ``converge``, ``u``, ``carga`` y
        ``carga_trafos``; lo demás (barras de media, tramos, vecinos, cargas) va en ``datos``."""
        def leer(clave: str, defecto: Any) -> Any:
            if isinstance(medida, Mapping):
                return medida.get(clave, defecto)
            return getattr(medida, clave, defecto)
        return cls(alimentador=str(alimentador), converge=bool(leer('converge', False)), u=dict(leer('u', {}) or {}),
                   carga_tramos=dict(leer('carga', {}) or {}), carga_sed=dict(leer('carga_trafos', {}) or {}), **datos)


@dataclass(frozen=True)
class Hallazgo:
    """Una clase del diagnóstico con los elementos que la muestran (barras, tramos, SED, vecinos, cargas)."""
    clase: str
    gravedad: int
    detalle: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Diagnostico:
    alimentador: str
    hallazgos: tuple[Hallazgo, ...]
    avisos: tuple[str, ...] = ()

    @property
    def clases(self) -> tuple[str, ...]:
        return tuple(h.clase for h in self.hallazgos)

    def de(self, clase: str) -> Hallazgo | None:
        return next((h for h in self.hallazgos if h.clase == clase), None)


@dataclass(frozen=True)
class ObraPorDiagnostico:
    """Una familia de obra que corresponde al diagnóstico, con la clase que la pide y dónde va."""
    familia: str
    motivo: str
    elementos: tuple[str, ...] = ()


def diagnosticar(entrada: EntradaDiagnostico, limites: Limites) -> Diagnostico:
    """118:RF-6: las clases del alimentador con el flujo del oráculo, de más a menos grave; ``sin_problema`` si ninguna."""
    nombre = entrada.alimentador
    if not entrada.converge:
        # 118:RF-8, 087:RF-89: sin convergencia las tensiones y cargas no dicen nada; primero la revisión física y apartar
        # las cargas nuevas que no se quedan. Una red de partida que no convergía hacía medir a DIgSILENT variante a
        # variante (spec 118, contexto del 2026-12-15: «no converge ni sin las cargas nuevas»).
        return Diagnostico(nombre, (Hallazgo(NO_CONVERGE, _gravedad(NO_CONVERGE),
                                             {'cargas_nuevas': tuple(c.nombre for c in entrada.cargas_nuevas)}),))
    avisos: list[str] = []
    u = _tensiones_de_media(entrada, avisos)
    bajas = {b: x for b, x in u.items() if x < limites.tension_min_pu}
    altas = sorted(b for b, x in u.items() if x > limites.tension_max_pu)
    if altas:
        # Una sobretensión no es una de las clases de la 118: se dice para que el operador la vea, sin obras.
        avisos.append(f"{nombre}: {len(altas)} barras de media por encima de {limites.tension_max_pu:g} p.u. "
                      f"({', '.join(altas[:5])}{' …' if len(altas) > 5 else ''}); sin obra que la corrija aquí.")
    hallazgos: list[Hallazgo] = []
    por_tramo = {t.nombre: t for t in entrada.tramos}
    tramos_sobre = _sobre(entrada.carga_tramos, limites.cargabilidad_max_pct, set(por_tramo))
    if tramos_sobre:
        # 118:RF-7: la terna o la sección en el tramo sobrecargado (042:RF-117, con su margen al dimensionar).
        hallazgos.append(Hallazgo(SOBRECARGA_TRAMO, _gravedad(SOBRECARGA_TRAMO), {'tramos': tramos_sobre}))
    seds_sobre = _sobre(entrada.carga_sed, limites.cargabilidad_max_pct, set(entrada.seds))
    if seds_sobre:
        # 087:RF-83, RF-85: una SED sobrecargada se corrige con el transformador de su ficha, no con obras de línea.
        hallazgos.append(Hallazgo(SOBRECARGA_SED, _gravedad(SOBRECARGA_SED), {'seds': seds_sobre}))
    lejanas = _cargas_lejanas(entrada, bajas, limites)
    if lejanas:
        # 042:RF-130, RF-131: una carga lejos de la red no la arreglan bancos ni sección en la red existente; el usuario
        # (2026-12-15): terna o troncal nueva desde su celda antes que una SET nueva.
        hallazgos.append(Hallazgo(CARGA_LEJANA, _gravedad(CARGA_LEJANA), {'cargas': lejanas}))
    if bajas:
        hallazgos.extend(_tension_baja(entrada, u, bajas, por_tramo, limites, avisos))
    if bajas or tramos_sobre:
        h = _transferencia(entrada, limites, avisos)
        if h is not None:
            hallazgos.append(h)
    if not hallazgos:
        hallazgos.append(Hallazgo(SIN_PROBLEMA, _gravedad(SIN_PROBLEMA)))
    hallazgos.sort(key=lambda h: h.gravedad)
    return Diagnostico(nombre, tuple(hallazgos), tuple(avisos))


def obras_por_diagnostico(diagnostico: Diagnostico) -> tuple[ObraPorDiagnostico, ...]:
    """118:RF-7: las familias de obra que atacan lo diagnosticado, una vez cada una y en :data:`ORDEN_FAMILIAS`.

    ``no_converge`` solo pide la revisión física (118:RF-8); ``sin_problema``, ninguna obra. La SET nueva, si va, es la
    última (usuario, 2026-12-15)."""
    if NO_CONVERGE in diagnostico.clases:
        return (ObraPorDiagnostico(REVISION_FISICA, NO_CONVERGE,
                                   tuple(diagnostico.de(NO_CONVERGE).detalle.get('cargas_nuevas') or ())),)
    pedidas: dict[str, ObraPorDiagnostico] = {}

    def pedir(familia: str, h: Hallazgo, elementos: Sequence[str]) -> None:
        if familia not in pedidas:
            pedidas[familia] = ObraPorDiagnostico(familia, h.clase, tuple(elementos))
        else:
            previa = pedidas[familia]
            pedidas[familia] = ObraPorDiagnostico(familia, previa.motivo,
                                                  tuple(dict.fromkeys(previa.elementos + tuple(elementos))))
    for h in diagnostico.hallazgos:
        d = h.detalle
        if h.clase == REACTIVO:
            pedir(BANCOS, h, d.get('barras') or ())
        elif h.clase == CAIDA_TRONCAL:
            for familia in (SECCION, TERNA):
                pedir(familia, h, d.get('tramos') or ())
            if d.get('regulador'):
                pedir(REGULADOR, h, d.get('tramos') or ())
            # 118:RF-44: subir la tensión baja la corriente y la caída; la troncal o el alimentador nuevo parten la carga.
            # Son de largo plazo: entran como candidatas y la búsqueda las elige solo si lo barato no basta.
            for familia in (MIGRACION, EXPRESO, TRONCAL_NUEVA):
                pedir(familia, h, d.get('tramos') or ())
        elif h.clase == SOBRECARGA_TRAMO:
            for familia in (SECCION, TERNA, MIGRACION):
                pedir(familia, h, d.get('tramos') or ())
        elif h.clase == SOBRECARGA_SED:
            pedir(TRANSFORMADOR, h, d.get('seds') or ())
        elif h.clase == TRANSFERENCIA:
            # La transferencia mueve el punto de apertura; el traslado lleva cargas al vecino. Los dos solo en un punto de
            # maniobra (098:RF-11), y por eso salen del mismo hallazgo.
            for familia in (FAMILIA_TRANSFERENCIA, TRASLADO):
                pedir(familia, h, d.get('maniobras') or ())
        elif h.clase == CARGA_LEJANA:
            for familia in (TERNA, EXPRESO, TRONCAL_NUEVA, SET_NUEVA):
                pedir(familia, h, d.get('cargas') or ())
    return tuple(sorted(pedidas.values(), key=lambda o: ORDEN_FAMILIAS.index(o.familia)))


def obras_de_los_dos_casos(sin_cargas: Diagnostico | None,
                           con_cargas: Diagnostico | None) -> tuple[tuple[ObraPorDiagnostico, ...], dict[str, tuple[str, ...]]]:
    """118:RF-43: las familias que piden el caso sin las cargas nuevas y el caso con ellas, unidas y sin repetir.

    Devuelve las obras (elementos de los dos casos juntos, en :data:`ORDEN_FAMILIAS`) y, por familia, qué caso la pide
    (``'sin_cargas'``, ``'con_cargas'`` o los dos). Una familia que solo pide el caso con cargas la provocaron las cargas
    nuevas; una que ya pedía el caso sin ellas era previa. Un caso sin convergencia manda: solo la revisión física.
    """
    casos = (('sin_cargas', sin_cargas), ('con_cargas', con_cargas))
    por_caso = [(n, obras_por_diagnostico(d)) for n, d in casos if d is not None]
    for n, obras in por_caso:
        if obras and obras[0].familia == REVISION_FISICA:
            return obras, {REVISION_FISICA: (n,)}
    unidas: dict[str, ObraPorDiagnostico] = {}
    de_caso: dict[str, list[str]] = {}
    for n, obras in por_caso:
        for o in obras:
            previa = unidas.get(o.familia)
            unidas[o.familia] = o if previa is None else ObraPorDiagnostico(
                o.familia, previa.motivo, tuple(dict.fromkeys(previa.elementos + o.elementos)))
            de_caso.setdefault(o.familia, []).append(n)
    orden = tuple(sorted(unidas.values(), key=lambda o: ORDEN_FAMILIAS.index(o.familia)))
    return orden, {f: tuple(v) for f, v in de_caso.items()}


# --- Reglas -------------------------------------------------------------------------------------------------------

def _gravedad(clase: str) -> int:
    return ORDEN_GRAVEDAD.index(clase)


def _o_none(x: Any) -> float | None:
    return None if x is None else float(x)


def _tensiones_de_media(entrada: EntradaDiagnostico, avisos: list[str]) -> dict[str, float]:
    """Solo las barras de media del alimentador (usuario, 2026-12-10: la tensión de baja nunca entra en obras, oráculo ni
    diagnóstico; 082:RF-116). Con tensión por fase, la fase más baja: la que cae primero en un tramo desequilibrado."""
    media = [str(b) for b in entrada.barras_media]
    if not media:
        avisos.append(f'{entrada.alimentador}: sin sus barras de media no se juzga la tensión (nunca la de baja).')
        return {}
    out: dict[str, float] = {}
    for b in media:
        valores = [float(x) for x in (entrada.u_fases.get(b) or ()) if x is not None and float(x) > 0]
        if entrada.u.get(b) is not None and float(entrada.u[b]) > 0:
            valores.append(float(entrada.u[b]))
        if valores:
            out[b] = min(valores)
    return out


def _sobre(cargas: Mapping[str, float], limite: float, propios: set[str]) -> tuple[str, ...]:
    """Los elementos por encima de la cargabilidad del perfil, del más al menos cargado; solo los del alimentador si se
    conocen (el flujo del oráculo es del sistema entero)."""
    fuera = [(float(x), str(n)) for n, x in cargas.items()
             if x is not None and float(x) > limite and (not propios or str(n) in propios)]
    return tuple(n for _x, n in sorted(fuera, key=lambda par: (-par[0], par[1])))


def _camino(tramos: Mapping[str, Tramo], barra: str) -> list[Tramo]:
    """Los tramos de la cabecera a ``barra``, por el tramo que llega a cada barra; corta si encuentra un ciclo."""
    llega = {t.hasta: t for t in tramos.values()}
    out: list[Tramo] = []
    vistos: set[str] = set()
    b = barra
    while b in llega and b not in vistos:
        vistos.add(b)
        t = llega[b]
        out.append(t)
        b = t.desde
    return list(reversed(out))


def _cargas_lejanas(entrada: EntradaDiagnostico, bajas: Mapping[str, float], limites: Limites) -> tuple[str, ...]:
    """Las cargas nuevas que quedan fuera de límites y lejos: su camino más lo que les falta hasta la red llega a la
    línea larga del perfil (042:RF-35). Una carga sin tensión en el flujo tampoco está en la red. Sin el largo del perfil
    no se juzga: ninguna distancia se fija aquí."""
    if limites.linea_larga_km is None:
        return ()
    out = []
    for c in entrada.cargas_nuevas:
        fuera = c.barra in bajas or c.barra not in entrada.u
        if fuera and float(c.camino_km) + float(c.distancia_red_km) >= limites.linea_larga_km:
            out.append(c.nombre)
    return tuple(out)


def _tension_baja(entrada: EntradaDiagnostico, media: Mapping[str, float], bajas: Mapping[str, float],
                  por_tramo: Mapping[str, Tramo], limites: Limites, avisos: list[str]) -> list[Hallazgo]:
    """Reactivo y caída en la troncal (118:RF-6). La caída del camino a la barra más baja se reparte por tramos con las
    tensiones del flujo (las de media, por su fase más baja; la barra de la fuente, si no es de media del alimentador,
    con la del flujo); su parte reactiva sale de X·Q frente a R·P con la potencia de cabecera."""
    peor = min(bajas, key=lambda b: (bajas[b], b))
    camino = _camino(por_tramo, peor)
    u = {**{b: float(x) for b, x in entrada.u.items() if x is not None}, **media}
    caidas = {t.nombre: float(u[t.desde]) - float(u[t.hasta]) for t in camino if t.desde in u and t.hasta in u}
    fraccion = _fraccion_reactiva(camino, entrada.p_cabecera_mw, entrada.q_cabecera_mvar)
    fp = _factor_de_potencia(entrada.p_cabecera_mw, entrada.q_cabecera_mvar)
    fp_bajo = limites.fp_objetivo is not None and fp is not None and fp < limites.fp_objetivo
    hallazgos = []
    reactivo = fp_bajo or (fraccion is not None and fraccion >= FRACCION_REACTIVA_DOMINANTE)
    if fraccion is None and limites.fp_objetivo is None:
        avisos.append(f'{entrada.alimentador}: sin la impedancia del camino ni el factor de potencia objetivo no se sabe '
                      'si la tensión baja es por reactivo.')
    if reactivo:
        # 063:RF-21, 042:RF-128: los bancos van primero; dónde exactamente lo elige el oráculo entre las barras trifásicas
        # de la troncal y de los caminos (087:RF-93). Aquí, las barras bajas de la más baja a la menos, como pista.
        barras = tuple(sorted(bajas, key=lambda b: (bajas[b], b)))
        hallazgos.append(Hallazgo(REACTIVO, _gravedad(REACTIVO),
                                  {'barras': barras, 'fp_cabecera': fp, 'fraccion_reactiva': fraccion}))
    if not reactivo or fraccion is None or fraccion < FRACCION_REACTIVA_DOMINANTE:
        # 118:RF-7: sección o terna solo en los tramos que concentran la caída; la troncal primero a igual caída. Cuando
        # la caída es sobre todo reactiva, una terna casi no la mueve (cambia R, no Q): no se pide.
        orden = sorted(caidas, key=lambda n: (-caidas[n], not por_tramo[n].troncal, n))
        total = sum(max(x, 0.0) for x in caidas.values())
        tramos: list[str] = []
        juntos = 0.0
        for n in orden:
            if caidas[n] <= 0 or (total > 0 and juntos >= FRACCION_CAIDA_TRAMOS * total):
                break
            tramos.append(n)
            juntos += caidas[n]
        if not tramos:
            avisos.append(f'{entrada.alimentador}: tensión baja en {peor} sin el camino de sus tramos: no se sabe en qué '
                          'tramos cambiar sección o tender terna.')
        largo = sum(float(t.largo_km or 0.0) for t in camino)
        regulador = limites.regulador_min_km is not None and largo > limites.regulador_min_km      # 042:RF-49
        hallazgos.append(Hallazgo(CAIDA_TRONCAL, _gravedad(CAIDA_TRONCAL),
                                  {'barra': peor, 'tramos': tuple(tramos), 'en_troncal': all(
                                      por_tramo[n].troncal for n in tramos) if tramos else False,
                                   'largo_km': largo, 'regulador': regulador}))
    return hallazgos


def _fraccion_reactiva(camino: Sequence[Tramo], p_mw: float | None, q_mvar: float | None) -> float | None:
    """La parte reactiva de la caída del camino, X·Q / (R·P + X·Q), con las impedancias que se conocen."""
    if p_mw is None or q_mvar is None or not camino:
        return None
    if any(t.r_ohm is None or t.x_ohm is None for t in camino):
        return None
    r = sum(float(t.r_ohm) for t in camino)
    x = sum(float(t.x_ohm) for t in camino)
    activa, reactiva = r * abs(float(p_mw)), x * max(float(q_mvar), 0.0)
    if activa + reactiva <= 0:
        return None
    return reactiva / (activa + reactiva)


def _factor_de_potencia(p_mw: float | None, q_mvar: float | None) -> float | None:
    if p_mw is None or q_mvar is None:
        return None
    s = (float(p_mw) ** 2 + float(q_mvar) ** 2) ** 0.5
    return abs(float(p_mw)) / s if s > 0 else None


def _transferencia(entrada: EntradaDiagnostico, limites: Limites, avisos: list[str]) -> Hallazgo | None:
    """Sin margen propio y con un vecino holgado: transferir en un punto de maniobra (098:RF-11).

    El vecino conserva margen de tensión y de carga sobre los límites (087:RF-32). La transferencia solo se propone donde
    ya hay un interruptor o seccionador que abrir: una propuesta en una barra sin él obligaba a cortar el tramo en campo
    (098:RF-11, 2026-11-07). Sin maniobra se dice y no se propone."""
    holgados = sorted((v for v in entrada.vecinos
                       if v.u_min is not None
                       and v.u_min >= limites.tension_min_pu + limites.margen_vecino_tension_pu
                       and float(v.carga_max_pct or 0.0) <= limites.cargabilidad_max_pct - limites.margen_vecino_carga_pct),
                      key=lambda v: (v.distancia_m if v.distancia_m is not None else float('inf'), v.alimentador))
    if not holgados:
        return None
    con_maniobra = [t for t in entrada.tramos if t.maniobra]
    # 098:RF-11: la cola de la troncal se transfiere desde su maniobra; si no hay en la troncal, la de una rama (traslado).
    maniobras = tuple(dict.fromkeys(t.maniobra for t in sorted(con_maniobra, key=lambda t: not t.troncal)))
    if not maniobras:
        avisos.append(f"{entrada.alimentador}: {holgados[0].alimentador} tiene margen, pero ningún tramo tiene un "
                      'interruptor o seccionador que abrir: no se propone la transferencia.')   # 098:RF-11
        return None
    return Hallazgo(TRANSFERENCIA, _gravedad(TRANSFERENCIA),
                    {'vecinos': tuple(v.alimentador for v in holgados), 'maniobras': maniobras})


# --------------------------------------------------------------------------- 118:RF-26: la rama que se lleva el expreso
def _corto(ident: Any) -> str:
    """El nombre de un elemento sin la ruta ni la clase: ``ElmLne:...\\SEC_1.ElmLne`` → ``SEC_1``."""
    texto = str(ident).split('\\')[-1]
    if '\\' not in str(ident) and texto[:3] == 'Elm' and ':' in texto:
        texto = texto.split(':', 1)[1]
    base, _, clase = texto.rpartition('.')
    return base if base and clase[:3] in ('Elm', 'Sta') else texto


def refuerzo_de_rama_trasladada(ramas: Sequence[Mapping[str, Any]], nodo_expreso: str, barras_nuevas: Sequence[str],
                                r_ohm_km_troncal: float | None = None) -> list[str]:
    """118:RF-26: las líneas de la rama trasladada al expreso que van de su nodo a cada carga nueva de la zona y tienen
    más resistencia por kilómetro que el conductor de la troncal nueva, en el orden en que se recorren.

    Chincha (2026-12-15): el expreso de un alimentador (10,6 km de 240 mm² desde su celda) llegaba a la entrada de la rama, y
    desde ahí el predio de 1,75 MW, otra carga de 1 MW y una de 0,4 MW seguían colgando de unos 8 km de conductor de
    0,663 Ω/km (unos 5,3 Ω): el flujo no convergía ni con 120 ni con 240 mm² en el expreso, y la zona saltaba a la SET
    nueva. ``ramas`` son las del grafo leído (``desde``, ``hasta``, ``id``, ``clase``, ``cerrada``, ``km`` y ``r_ohm`` o
    ``tipo.rline``); los nombres se comparan sin ruta ni clase, como los da DIgSILENT en el informe. Sin
    ``r_ohm_km_troncal`` entran todas las líneas del camino. Solo líneas: un acoplador o un transformador no se cambia.
    """
    from collections import defaultdict, deque

    ady: dict[str, list[tuple[str, Mapping[str, Any]]]] = defaultdict(list)
    for r in ramas:
        if r.get('cerrada', True) is False:
            continue
        a, b = _corto(r.get('desde')), _corto(r.get('hasta'))
        ady[a].append((b, r))
        ady[b].append((a, r))
    origen = _corto(nodo_expreso)
    previo: dict[str, tuple[str, Mapping[str, Any]] | None] = {origen: None}
    cola = deque([origen])
    while cola:                                   # un recorrido basta para todas las cargas: es un árbol desde el nodo
        n = cola.popleft()
        for m, r in sorted(ady[n], key=lambda x: _corto(x[1].get('id'))):
            if m not in previo:
                previo[m] = (n, r)
                cola.append(m)
    elegidas: list[str] = []
    for barra in barras_nuevas:
        destino = _corto(barra)
        if destino not in previo:
            continue
        camino = []
        n = destino
        while previo[n] is not None:
            a, r = previo[n]
            camino.append(r)
            n = a
        for r in reversed(camino):
            if str(r.get('clase') or str(r.get('id', '')).split(':', 1)[0]) != 'ElmLne':
                continue
            km = float(r.get('km') or r.get('largo_km') or 0.0)
            por_km = (float((r.get('tipo') or {}).get('rline') or 0.0)
                      or (float(r.get('r_ohm') or 0.0) / km if km > 0 else 0.0))
            if r_ohm_km_troncal is not None and por_km <= float(r_ohm_km_troncal) * 1.0001:
                continue
            nombre = _corto(r.get('id'))
            if nombre not in elegidas:
                elegidas.append(nombre)
    return elegidas

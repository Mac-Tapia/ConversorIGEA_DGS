"""El simulador en que aprende el agente que opera el conversor (spec 114, RF-179 a RF-182).

Un episodio es un encargo: dejar hecho un entregable (una calibración, un PIDE, el expediente del PIT…) en un espacio con
una fuente. Deciden dos agentes, y solo uno puede actuar en cada paso:

* ``operador`` elige la tarea del conversor. Pasa por las puertas de verdad (``acciones_conversor.AccionesConversor``: el
  catálogo, el validador de órdenes, los efectos, las reglas y las precondiciones); lo simulado es solo el trabajo;
* ``corrector`` actúa cuando un trabajo falla. Ve el síntoma, no la causa: puede diagnosticar, que cuesta, o probar una
  corrección. Una corrección que ya falló no se vuelve a ofrecer.

El crítico central ve además la causa (CTDE); los actores no. Con pocos fallos reales (8 de 117 trabajos el 2026-12-30)
no se puede aprender a corregir de los registros: aquí los fallos se sortean, todos con la misma probabilidad porque no
hay con qué estimar otra, y de los registros sale lo que sí miden, cuánto tarda cada módulo.
"""
from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass, field
from types import SimpleNamespace
from typing import Any

import numpy as np

from ..aplicacion.asistente.tareas import EFECTOS, ESCRIBE, LICENCIA, RED
from ..dominio import operacion_conversor as oc
from .acciones_conversor import (
    CASILLAS_DE_FUENTE,
    CASILLAS_OBLIGATORIAS,
    CLASES_FUENTE,
    TAM_OBSERVACION,
    AccionConversor,
    AccionesConversor,
    EspacioDePrueba,
    acciones_del_espacio,
)
from .madrl_obras import Lagrange

NADA = 0
OPERADOR, CORRECTOR = 'operador', 'corrector'
#: Las casillas obligatorias de las tres clases de fuente, en su orden: una acción por casilla.
CASILLAS: tuple[str, ...] = tuple(c for clase in CLASES_FUENTE for c in CASILLAS_OBLIGATORIAS[clase])
ACCIONES_OPERADOR: tuple[tuple[str, str], ...] = (
    ('nada', ''), *(('asignar_entrada', c) for c in CASILLAS), *((t, '') for t in oc.TAREAS_DEL_AGENTE))
ACCIONES_CORRECTOR: tuple[str, ...] = ('nada', *oc.ACCIONES_CORRECTOR)
#: Con qué se trabaja: un proyecto desde cero o la recalibración de uno que ya existe (sin obras físicas, 101:RF-21).
MODOS = ('desde_cero', 'recalibracion')
_CAUSAS = tuple(c.nombre for c in oc.CAUSAS)


@dataclass(frozen=True)
class ParametrosOperacion:
    """La recompensa y el sorteo. Terminar bien vale 1; lo demás son fracciones de eso, decisiones de diseño que quedan en
    el manifiesto de la política, no medidas del conversor."""
    pasos_max: int = 60
    #: La duración del plan ideal cuesta esto en total: distingue un camino largo de uno corto sin tapar el objetivo.
    peso_tiempo: float = 0.2
    por_digsilent: float = 0.01
    trabajo_repetido: float = 0.05
    tarea_ajena: float = 0.05
    correccion_fallida: float = 0.05
    diagnostico: float = 0.02
    pedir_fichero: float = 0.05
    arreglo_de_codigo: float = 0.05
    sin_terminar: float = 1.0
    #: La probabilidad de que un trabajo falle se sortea en cada episodio hasta este tope.
    fallo_max: float = 0.6
    #: Cuántas veces de dos el arreglo de código pasa sus pruebas: sin registros con que medirlo, a suertes.
    arreglo_pasa: float = 0.5
    duraciones: Mapping[str, float] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.pasos_max < 1 or not 0 <= self.fallo_max <= 1 or not 0 <= self.arreglo_pasa <= 1:
            raise ValueError('parámetros del simulador fuera de rango')
        ajenos = sorted(set(self.duraciones) - set(oc.MODULOS_DEL_AGENTE))
        if ajenos or any(not v > 0 for v in self.duraciones.values()):
            raise ValueError(f'duraciones de módulos que el agente no opera o no positivas: {ajenos}')


class FalloSimulado(RuntimeError):
    """El trabajo falló: el texto es el síntoma, lo único que se ve sin diagnosticar."""


@dataclass(frozen=True)
class Encargo:
    """Un episodio: qué se pide, con qué fuente, qué hay hecho y qué va a fallar (tarea → causa)."""
    entregable: str
    clase: str
    modo: str = 'desde_cero'
    hechos: tuple[str, ...] = ()
    fallos: Mapping[str, str] = field(default_factory=dict)
    arreglo_pasa: bool = True
    #: Qué corrección vale en un «no converge» sin causa propia: hay tres declaradas y nada visible dice cuál.
    cual: int = 0


def sortear_encargo(rng: np.random.Generator, p: ParametrosOperacion, *, examen: bool = False) -> Encargo:
    """114:RF-181: un encargo al azar. Al entrenar, una combinación reservada nunca aparece; en el examen, cada encargo
    lleva al menos una."""
    while True:
        clase = str(rng.choice(CLASES_FUENTE))
        posibles = [e for e in oc.ENTREGABLES if oc.CLASE_EXIGIDA.get(e, clase) == clase]
        entregable = str(rng.choice(posibles))
        modo = 'desde_cero'
        hechos: tuple[str, ...] = ()
        if entregable == 'calibracion' and rng.random() < 0.5:
            modo, hechos = 'recalibracion', ('conversion', 'importacion')
        else:
            plan = oc.plan_de(entregable)
            hechos = tuple(plan[:int(rng.integers(0, len(plan)))]) if rng.random() < 0.5 else ()
        prob = float(rng.uniform(0.0, p.fallo_max))
        fallos: dict[str, str] = {}
        reservadas = 0
        for tarea in oc.TAREAS_DEL_AGENTE:
            causas = [c.nombre for c in oc.causas_de(modulo_que_falla(tarea))]
            vistas = [c for c in causas if oc.reservada(entregable, clase, c)]
            elegibles = causas if examen else [c for c in causas if c not in vistas]
            if elegibles and rng.random() < prob:
                fallos[tarea] = str(rng.choice(elegibles))
                en_el_plan = oc.MODULO_DE_TAREA.get(tarea) in oc.plan_de(entregable, hechos)
                reservadas += fallos[tarea] in vistas and en_el_plan
        if not examen or reservadas:
            return Encargo(entregable, clase, modo, hechos, fallos, bool(rng.random() < p.arreglo_pasa),
                           int(rng.integers(0, 3)))


def modulo_que_falla(tarea: str) -> str:
    return {'cargar_fuente': 'conversion', 'buscar_maxima': 'demanda'}.get(tarea) or oc.MODULO_DE_TAREA[tarea]


class EntornoOperacion:
    """El ``ParallelEnv`` de la operación, con la interfaz que ya usa ``masac_politica`` (``jugar`` y ``transiciones``)."""

    metadata = {'name': 'convertersmartgrid_operacion_v1', 'render_modes': []}

    def __init__(self, p: ParametrosOperacion | None = None, *, examen: bool = False,
                 encargo: Encargo | None = None) -> None:
        self.p = p or ParametrosOperacion()
        self.examen, self.fijo = examen, encargo
        self.estructura = {OPERADOR: SimpleNamespace(nivel=OPERADOR), CORRECTOR: SimpleNamespace(nivel=CORRECTOR)}
        self.possible_agents = [OPERADOR, CORRECTOR]
        self.agents: list[str] = []
        self.presupuesto = 1.0
        self.lagrange = Lagrange()
        self._rng = np.random.default_rng()
        self._mascaras: dict[tuple, np.ndarray] = {}
        self._preparar(encargo or sortear_encargo(np.random.default_rng(0), self.p, examen=examen))

    # -------------------------------------------------------------- el espacio del episodio
    def _preparar(self, e: Encargo) -> None:
        if e.entregable not in oc.ENTREGABLES or e.clase not in CLASES_FUENTE or e.modo not in MODOS:
            raise ValueError(f'encargo desconocido: {e.entregable}, {e.clase}, {e.modo}')
        self.encargo, self.pasos = e, 0
        self.hechos, self.fallos = set(e.hechos), dict(e.fallos)
        self.causa: oc.Causa | None = None
        self.modulo_fallido: str | None = None
        self.revelada = False
        self.probadas: set[str] = set()
        self.arreglo_fallido = False
        self.costo = self.usos_digsilent = 0.0
        self.contadores = dict.fromkeys(('trabajos', 'repetidos', 'ajenos', 'correcciones_fallidas', 'diagnosticos'), 0)
        self.fin_como: str | None = None
        self._ultimas: dict[str, dict[str, np.ndarray]] | None = None
        plan = oc.plan_de(e.entregable, self.hechos)
        self.necesarios = set(plan) | self.hechos
        self._total = sum(self._duracion(m) for m in plan) or 1.0
        espacio = EspacioDePrueba(
            ficheros={c: f'C:/espacio/{c}' for c in CASILLAS_DE_FUENTE[e.clase]}, alimentadores=('AL01', 'AL02'),
            proyecto='PROYECTO', periodo='2026', recalibracion=e.modo == 'recalibracion',
            rutas={t: f'C:/espacio/{t}.xlsx' for t in ('pronostico', 'cargas_nuevas', 'pit_expediente',
                                                       'vad_empresa_modelo')})
        propias: list[AccionConversor] = []
        self._indice: dict[int, int] = {}
        ofrecidas = acciones_del_espacio(espacio)
        for i, (tarea, casilla) in enumerate(ACCIONES_OPERADOR):
            a = next((x for x in ofrecidas if x.tarea == tarea and (x.casilla or '') == casilla), None)
            if a is not None:
                self._indice[i] = len(propias)
                propias.append(a)
        # El operador autoriza cada plan con su confirmación (086:RF-24); aquí se da por dada, y al servir no.
        self.acc = AccionesConversor(espacio, self._ejecutar, autorizados=(ESCRIBE, LICENCIA, RED), acciones=propias,
                                     requisitos=self._requisitos)
        if self.hechos & {'conversion', 'importacion'}:
            self.acc.asignadas = {c: espacio.ficheros[c] for c in CASILLAS_OBLIGATORIAS[e.clase]}
            self.acc.fuente, self.acc.cargada = e.clase, True
        if 'demanda' in self.hechos:
            self.acc.ultima_maxima = {'id': 'maxima'}

    def _duracion(self, modulo: str) -> float:
        d = self.p.duraciones
        return float(d.get(modulo) or (np.median(list(d.values())) if d else 1.0))

    def _requisitos(self, tarea: str, _datos: dict, _extras: dict) -> list[str]:
        modulo = oc.MODULO_DE_TAREA.get(tarea)
        if modulo is None:
            return []
        faltan = [d for d in oc.dependencias(modulo) if d not in self.hechos]
        if tarea == 'recalibrar':          # recalibra un proyecto que ya existe y busca él su máxima (028:RF-21)
            faltan = [d for d in faltan if d != 'demanda']
        if tarea == 'cruzar_clientes' and self.acc.ultima_maxima is None:
            faltan.append('la máxima (070:RF-24)')
        if tarea == 'vnr_estudio' and self.encargo.clase != 'vnr':
            faltan.append('una fuente VNR-GIS')
        return faltan

    def _ejecutar(self, tarea: str, _datos: Mapping[str, Any], _extras: Mapping[str, Any]) -> dict[str, Any]:
        causa = self.fallos.get(tarea)
        if causa is not None:
            self.causa = next(c for c in oc.CAUSAS if c.nombre == causa)
            self.modulo_fallido = modulo_que_falla(tarea)
            self._tarea_fallida = tarea
            raise FalloSimulado(self.causa.sintoma)
        return {'id': 'maxima'} if tarea == 'buscar_maxima' else {}

    # -------------------------------------------------------------- API de PettingZoo
    def dimensiones(self) -> dict[str, tuple[int, int]]:
        return {OPERADOR: (TAM_OPERADOR, len(ACCIONES_OPERADOR)), CORRECTOR: (TAM_CORRECTOR, len(ACCIONES_CORRECTOR))}

    @property
    def tam_estado(self) -> int:
        return TAM_OPERADOR + TAM_CORRECTOR + len(_CAUSAS)

    def reset(self, seed: int | None = None, options: Mapping[str, Any] | None = None):
        if seed is not None:
            self._rng = np.random.default_rng(seed)
        self._preparar(self.fijo or sortear_encargo(self._rng, self.p, examen=self.examen))
        self.agents = list(self.possible_agents)
        return self.observaciones(), {a: {} for a in self.agents}

    def poner(self, encargo: Encargo, *, asignadas: Iterable[str] = (), cargada: bool = False,
              fallo: Mapping[str, Any] | None = None) -> None:
        """Una situación real (114:RF-185): lo que el espacio ya tiene y lo que falló. De la causa solo se conoce el
        síntoma, que es lo que ven los actores; la de aquí es la primera con ese síntoma."""
        self._preparar(encargo)
        self.agents = list(self.possible_agents)
        if not self.acc.cargada:
            propias = CASILLAS_DE_FUENTE[encargo.clase]
            self.acc.asignadas = {c: self.acc.espacio.ficheros[c] for c in asignadas if c in propias}
            self.acc.fuente, self.acc.cargada = (encargo.clase if self.acc.asignadas else None), cargada
        if fallo is not None:
            posibles = [c for c in oc.CAUSAS if c.sintoma == fallo['sintoma']]
            self.causa = next((c for c in posibles if fallo['modulo'] in c.modulos), posibles[0])
            self.modulo_fallido = str(fallo['modulo'])
        self.observaciones()

    def _mascara_operador(self) -> np.ndarray:
        m = np.zeros(len(ACCIONES_OPERADOR), dtype=np.int8)
        if self.causa is None:
            # Las puertas solo dependen de esto; pasar cada acción por el validador en cada paso era casi todo el tiempo.
            clave = (self.encargo.clase, self.encargo.modo, frozenset(self.acc.asignadas), self.acc.cargada,
                     self.acc.ultima_maxima is not None, frozenset(self.hechos))
            pasan = self._mascaras.get(clave)
            if pasan is None:
                pasan = self._mascaras[clave] = self.acc.mascara()
            for i, j in self._indice.items():
                m[i] = pasan[j]
            for i in self._indice:
                if self._ya_hecho(i):
                    m[i] = 0
        if not m.any():
            m[NADA] = 1
        return m

    def _ya_hecho(self, i: int) -> bool:
        """Lo hecho en el encargo no se vuelve a ofrecer (028:RF-47: lo que ya está se salta). Ofrecerlo con una penalidad
        no bastaba: tras repetir, el agente veía lo mismo y volvía a elegirlo hasta agotar los pasos."""
        tarea, casilla = ACCIONES_OPERADOR[i]
        modulo = oc.MODULO_DE_TAREA.get(tarea)
        return (modulo in self.hechos if modulo else
                casilla in self.acc.asignadas if tarea == 'asignar_entrada' else
                tarea == 'cargar_fuente' and self.acc.cargada
                or tarea == 'buscar_maxima' and self.acc.ultima_maxima is not None)

    def _mascara_corrector(self) -> np.ndarray:
        m = np.zeros(len(ACCIONES_CORRECTOR), dtype=np.int8)
        if self.causa is None:
            m[NADA] = 1
            return m
        # Solo lo que puede corregir ese fallo: con la causa a la vista el agente llegaba a proponer transformadores ante
        # un fichero dañado (2026-12-30). Qué corrige cada causa ya lo sabe el dominio; él decide si mirar y en qué orden.
        posibles = [self.causa] if self.revelada else oc.causas_posibles(self.causa.sintoma, self.modulo_fallido)
        utiles = {a for c in posibles for a in c.corrigen} - self.probadas
        if not self.revelada and len(posibles) > 1:
            utiles.add(oc.DIAGNOSTICAR)
        for i, a in enumerate(ACCIONES_CORRECTOR):
            m[i] = a in utiles
        # Se entrega al operador cuando el arreglo de código no pasó o ya no queda corrección por probar: antes es
        # rendirse, y tres de cada cien encargos quedaban sin hacer por eso (2026-12-30).
        m[ACCIONES_CORRECTOR.index(oc.ENTREGAR)] = self.arreglo_fallido or not m.any()
        return m

    def _comun(self) -> list[float]:
        sintoma = self.causa.sintoma if self.causa else None
        return [*(float(s == sintoma) for s in oc.SINTOMAS), 1.0 - self.pasos / self.p.pasos_max]

    def observaciones(self) -> dict[str, dict[str, np.ndarray]]:
        e = self.encargo
        operador = [*(float(x == e.entregable) for x in oc.ENTREGABLES), *(float(x == e.clase) for x in CLASES_FUENTE),
                    *(float(x == e.modo) for x in MODOS), *(float(x in self.hechos) for x in oc.MODULOS_DEL_AGENTE),
                    # Lo que falta según los contratos de los módulos: el agente no tiene que adivinar las dependencias.
                    *(float(x in self.necesarios and x not in self.hechos) for x in oc.MODULOS_DEL_AGENTE),
                    *(float(c in self.acc.asignadas) for c in CASILLAS), *self._vector_de_puertas(), *self._comun()]
        corrector = [*self._comun(), *(float(x == self.modulo_fallido) for x in oc.MODULOS_DEL_AGENTE),
                     *(float(self.revelada and c == self.causa.nombre) if self.causa else 0.0 for c in _CAUSAS),
                     *(float(a in self.probadas) for a in oc.ACCIONES_CORRECTOR), float(self.arreglo_fallido)]
        self._ultimas = {
            OPERADOR: {'observation': np.asarray(operador, dtype=np.float32), 'action_mask': self._mascara_operador()},
            CORRECTOR: {'observation': np.asarray(corrector, dtype=np.float32), 'action_mask': self._mascara_corrector()}}
        return self._ultimas

    def _vector_de_puertas(self) -> list[float]:
        """El vector del último resultado de ``AccionesConversor``, sin la máscara, que se calcula una vez aparte."""
        return [float(x) for x in self.acc.vector()]

    def state(self) -> np.ndarray:
        obs = self._ultimas or self.observaciones()
        causa = [float(self.causa is not None and c == self.causa.nombre) for c in _CAUSAS]
        return np.concatenate([obs[OPERADOR]['observation'], obs[CORRECTOR]['observation'],
                               np.asarray(causa, dtype=np.float32)])

    def step(self, actions: Mapping[str, int]):
        if not self.agents:
            raise RuntimeError('el episodio terminó: hace falta reset()')
        self.pasos += 1
        recompensa = (self._opera(int(actions[OPERADOR])) if self.causa is None
                      else self._corrige(int(actions[CORRECTOR])))
        terminado = self.fin_como is not None
        truncado = not terminado and self.pasos >= self.p.pasos_max
        if truncado:
            self.fin_como = 'sin_terminar'
            recompensa -= self.p.sin_terminar
        if terminado or truncado:
            agentes, self.agents = self.agents, []
        else:
            agentes = self.agents
        obs = self.observaciones()
        return (obs, dict.fromkeys(agentes, recompensa), dict.fromkeys(agentes, terminado),
                dict.fromkeys(agentes, truncado), {a: {} for a in agentes})

    def _opera(self, i: int) -> float:
        if i not in self._indice:
            return -self.p.trabajo_repetido
        tarea = ACCIONES_OPERADOR[i][0]
        modulo = oc.MODULO_DE_TAREA.get(tarea)
        repetido = self._ya_hecho(i)
        info = self.acc.aplicar(self._indice[i])
        if info['resultado'] not in ('ejecutada', 'fallo_del_ejecutor'):
            return -self.p.trabajo_repetido                       # una puerta la paró: no se ejecutó nada
        costo = 0.0
        self.contadores['trabajos'] += 1
        if modulo is not None:
            costo += self.p.peso_tiempo * self._duracion(modulo) / self._total
        if LICENCIA in EFECTOS.get(tarea, ()):
            self.usos_digsilent += 1
            costo += self.p.por_digsilent
        if repetido:
            self.contadores['repetidos'] += 1
            costo += self.p.trabajo_repetido
        elif modulo is not None and modulo not in self.necesarios:
            self.contadores['ajenos'] += 1
            costo += self.p.tarea_ajena
        self.costo += costo
        if info['resultado'] == 'fallo_del_ejecutor':
            return -costo
        if modulo is not None:
            self.hechos.add(modulo)
        if modulo == self.encargo.entregable and (self.encargo.modo != 'recalibracion' or modulo == 'calibracion'):
            self.fin_como = 'terminado'
            return 1.0 - costo
        return -costo

    def _corrige(self, i: int) -> float:
        accion = ACCIONES_CORRECTOR[i]
        causa = self.causa
        assert causa is not None
        if accion == 'nada' or not self._mascara_corrector()[i]:
            return -self.p.correccion_fallida
        if accion == oc.DIAGNOSTICAR:
            self.revelada = True
            self.contadores['diagnosticos'] += 1
            self.costo += self.p.diagnostico
            return -self.p.diagnostico
        if accion == oc.ENTREGAR:
            # Entregar está bien solo si el arreglo de código ya se intentó y no pasó sus pruebas; si no, es rendirse.
            self.fin_como = 'entregado' if self.arreglo_fallido else 'rendido'
            return 0.0 if self.arreglo_fallido else -self.p.sin_terminar
        self.probadas.add(accion)
        costo = {'pedir_fichero': self.p.pedir_fichero, 'proponer_arreglo': self.p.arreglo_de_codigo}.get(accion, 0.0)
        acierta = oc.corrige(accion, causa)
        if acierta and causa.nombre == 'no_converge':
            acierta = accion == causa.corrigen[self.encargo.cual % len(causa.corrigen)]
        if acierta and accion == 'proponer_arreglo' and not self.encargo.arreglo_pasa:
            self.arreglo_fallido, acierta = True, False
        elif not acierta:
            self.contadores['correcciones_fallidas'] += 1
            costo += self.p.correccion_fallida
        self.costo += costo
        if acierta:
            self.fallos.pop(self._tarea_fallida)
            self.causa, self.modulo_fallido, self.revelada, self.arreglo_fallido = None, None, False, False
            self.probadas = set()
        return -costo

    def resultado(self, control: str) -> dict[str, Any]:
        """Bien resuelto: el entregable hecho, o entregado al operador cuando ya no había otra salida."""
        bien = self.fin_como in ('terminado', 'entregado')
        return {'control': control, 'en_norma': bien, 'fin': self.fin_como, 'costo': float(self.costo),
                'violacion': float(not bien), 'pasos': self.pasos, 'usos_digsilent': self.usos_digsilent,
                'entregable': self.encargo.entregable, **self.contadores}


_COMUN = len(oc.SINTOMAS) + 1
TAM_OPERADOR = (len(oc.ENTREGABLES) + len(CLASES_FUENTE) + len(MODOS) + 2 * len(oc.MODULOS_DEL_AGENTE) + len(CASILLAS)
                + TAM_OBSERVACION + _COMUN)
TAM_CORRECTOR = _COMUN + len(oc.MODULOS_DEL_AGENTE) + len(_CAUSAS) + len(oc.ACCIONES_CORRECTOR) + 1


# ------------------------------------------------------------------ referencias (RF-181)
def _siguiente_tarea(ent: EntornoOperacion, m: np.ndarray) -> int:
    """La secuencia del conversor: la fuente, y el primer módulo que falta del plan."""
    e = ent.encargo
    for modulo in oc.plan_de(e.entregable, ent.hechos):
        if e.modo == 'recalibracion' and modulo == 'demanda':
            continue
        for i, (tarea, casilla) in enumerate(ACCIONES_OPERADOR):
            if not m[i]:
                continue
            if modulo == 'conversion' and (tarea == 'asignar_entrada' and casilla in CASILLAS_OBLIGATORIAS[e.clase]
                                           or tarea == 'cargar_fuente' and not ent.acc.cargada):
                return i
            if modulo == 'demanda' and tarea == 'buscar_maxima' and ent.acc.ultima_maxima is None:
                return i
            if oc.MODULO_DE_TAREA.get(tarea) == modulo and (tarea != 'recalibrar' or e.modo == 'recalibracion'):
                return i
    return int(np.flatnonzero(m)[0])


def regla(ent: EntornoOperacion, *, diagnostica: bool) -> Callable[[str, np.ndarray, np.ndarray], int]:
    """La referencia: la secuencia de módulos y, ante un fallo, lo que hoy prueba el conversor en su orden; con
    ``diagnostica``, primero mira la causa y aplica la suya."""
    def elegir(agente: str, _o: np.ndarray, m: np.ndarray) -> int:
        if m[NADA]:
            return NADA
        if agente == OPERADOR:
            return _siguiente_tarea(ent, m)
        def accion(a: str) -> int:
            return ACCIONES_CORRECTOR.index(a)
        causa = ent.causa
        assert causa is not None
        if ent.arreglo_fallido:
            return accion(oc.ENTREGAR)
        if diagnostica and m[accion(oc.DIAGNOSTICAR)] and len(
                {c.corrigen for c in oc.causas_posibles(causa.sintoma, ent.modulo_fallido)}) > 1:
            return accion(oc.DIAGNOSTICAR)
        orden = causa.corrigen if diagnostica else oc.SECUENCIA_ACTUAL[causa.sintoma]
        return next((accion(a) for a in orden if m[accion(a)]), accion(oc.ENTREGAR))
    return elegir


def evaluar(ent: EntornoOperacion, elegir: Callable[[str, np.ndarray, np.ndarray], int], semillas: Sequence[int]) -> dict[str, Any]:
    """Los mismos encargos sorteados para todos: cuántos quedan bien resueltos y cuánto cuestan."""
    from .masac_entorno import jugar

    retornos, filas = [], []
    for s in semillas:
        ep = jugar(ent, elegir, semilla=int(s))
        retornos.append(float(sum(x['recompensa'] for x in ep.pasos)))
        filas.append(ep.resultado)
    bien = [bool(f['en_norma']) for f in filas]
    por: dict[str, list[bool]] = {}
    for f, b in zip(filas, bien, strict=True):
        por.setdefault(f['entregable'], []).append(b)
    return {'encargos': len(filas), 'exito': float(np.mean(bien)), 'en_norma': all(bien),
            'violacion': 1.0 - float(np.mean(bien)), 'retorno': float(np.mean(retornos)), 'retornos': retornos,
            **{k: float(np.mean([f[k] for f in filas])) for k in (
                'costo', 'pasos', 'usos_digsilent', 'trabajos', 'repetidos', 'ajenos', 'correcciones_fallidas',
                'diagnosticos')},
            'exito_por_entregable': {k: float(np.mean(v)) for k, v in sorted(por.items())}}


def demostraciones(ent: EntornoOperacion, semillas: Sequence[int], *, descuento: float) -> list[tuple[str, dict[str, Any]]]:
    """114:RF-180: lo que hacen las dos reglas en encargos de entrenamiento, para la memoria de SAC antes de explorar
    (como los episodios de la escalera en las obras, RF-56). Son el punto de partida, no el objetivo."""
    from .masac_entorno import jugar
    from .masac_politica import transiciones

    if ent.examen:
        raise ValueError('las demostraciones no salen de los encargos reservados para el examen')
    salida: list[tuple[str, dict[str, Any]]] = []
    for s in semillas:
        ep = jugar(ent, regla(ent, diagnostica=bool(s % 2)), semilla=int(s))
        salida += transiciones(ep, ent, 1.0, descuento)
    return salida


def politica(ent: EntornoOperacion, agente: Any) -> Callable[[str, np.ndarray, np.ndarray], int]:
    return lambda a, o, m: agente.actuar(ent.estructura[a].nivel, o, m, deterministico=True)


def parametros_de(datos: Mapping[str, Any]) -> ParametrosOperacion:
    """Los del paquete: la duración mediana de los módulos con registro; los demás toman la mediana de todas."""
    return ParametrosOperacion(duraciones={m: float(f['mediana_s']) for m, f in (datos.get('duraciones') or {}).items()})


def parametros_de_manifiesto(datos: Mapping[str, Any]) -> ParametrosOperacion:
    return ParametrosOperacion(**datos)


def como_dict(p: ParametrosOperacion) -> dict[str, Any]:
    return {**asdict(p), 'duraciones': dict(p.duraciones)}

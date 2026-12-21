"""El conversor entero como Dec-POMDP jerárquico con macroacciones y costos restringidos (114:RF-150 a RF-156).

Usuario, 2026-12-17: «la tupla debe ser el modelo matemático real del conversor: MADRL va a controlar todo el
conversor, va a hacer todos los módulos con el apoyo de las familias» y «tiene que aprender a controlar DIgSILENT,
corregir errores, corregir las convergencias, hacer obras, correr flujos en DIgSILENT, todo lo que hace el conversor con
los motores abiertos, el oráculo y DIgSILENT». La 114:RF-1 ya formulaba cada tarea como un Dec-POMDP por niveles de la
red (alimentador, SET, área); aquí la tupla es la del conversor, derivada del código y no escrita aparte:

    ⟨I, S, {A_i}, T, R, {C_k}, {Ω_i}, O, γ, h, b₀⟩      (Oliehoek y Amato, 2016; Gu et al., MACPO, 2021)

- I, en dos niveles (Amato y Konidaris, MacDec-POMDP, 2019; Xiao, Hoffman y Amato, 2020): los agentes de módulo son los
  módulos de ``contratos_modulos.MODULOS`` y sus macroacciones son los trabajos de la web (sus ``tipos``), que terminan
  cuando el trabajo termina, cada uno a su tiempo; los agentes de operación (DIgSILENT, el oráculo, el motor abierto y
  el corrector de convergencia) tienen acciones primitivas, las operaciones reales de los guiones ``tools/*_pf.py``, del
  oráculo, de los motores y de las correcciones.
- S se factoriza en el estado de cada módulo (lo que hay en sus salidas), el de la red en DIgSILENT (proyecto, caso,
  variaciones, hora de estudio, resultados del flujo) y los fallos observables (:data:`FALLOS`).
- T sigue la cadena real de dependencias: un módulo consume lo que deja otro (``Entrada.origen = modulo:<x>``), y el
  año o corte avanza al terminar el episodio de un año (114:RF-116).
- R es el vector de ``recompensa_vectorial.COMPONENTES`` (obras, pérdidas, ENS, violaciones) con los términos de
  convergencia y de eficiencia (:data:`TERMINOS`); la norma no se mezcla con el costo: son los costos restringidos C_k
  (:data:`RESTRICCIONES`) con sus multiplicadores de Lagrange (074:RF-32, MACPO). Un término que el código no tiene se
  declara pendiente, nunca con un peso inventado.
- Ω_i es lo que cada agente ve: las salidas declaradas de su módulo, y para DIgSILENT las lecturas de su API.

Puro: solo datos y reglas; lo que se extrae del código (los tipos de la web, las peticiones, las operaciones de los
guiones) lo da ``tools/generar_dec_pomdp.py``, que escribe ``docs/DEC_POMDP_CONVERSOR.md``.
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field

from .contratos_modulos import MODULOS, Modulo
from .recompensa_vectorial import COMPONENTES

ESQUEMA = 'csg-dec-pomdp-v1'
NIVELES = ('modulo', 'operacion')
#: γ del valor presente de la escalera y de la recompensa vectorial: la tasa de descuento del perfil (12 % en el VAD y el
#: PIT). Se declara como dato de la tarea, no como hiperparámetro.
GAMMA = 'tasa del perfil (recompensa_vectorial.valor_presente)'
#: h: el horizonte del PIDE o del PIT en años (``recompensa_vectorial.HORIZONTE_POR_DEFECTO`` si no se da).
HORIZONTE = 'años del horizonte del entregable (recompensa_vectorial.HORIZONTE_POR_DEFECTO)'
#: b₀: la creencia inicial es el «Caso base» verificado con su huella (086:RF-13) y las fuentes del espacio.
CREENCIA_INICIAL = 'Caso base verificado con su huella (086:RF-13) y las fuentes del espacio (fuentes/)'

# ----------------------------------------------------------------------------- agentes de operación (acciones primitivas)
#: Las clases de acción de la API de DIgSILENT. «observar» no cambia el estado: es una lectura (Ω de DIgSILENT).
CLASES_PF = ('activar', 'crear', 'modificar', 'borrar', 'ejecutar', 'persistir', 'observar')
#: Cada método de la API de DIgSILENT que usan los guiones, con su clase. Un método nuevo en un guion sin clase aquí hace
#: fallar ``tests/test_dec_pomdp_conversor.py``: la tupla no puede quedarse atrás del código.
VOCABULARIO_PF: dict[str, str] = {
    **dict.fromkeys(('Activate', 'Deactivate'), 'activar'),
    **dict.fromkeys(('CreateObject', 'AddCopy', 'PasteCopy', 'Move', 'NewStage', 'SplitLine', 'AddCubicle',
                     'CreateProject', 'AddRef'), 'crear'),
    **dict.fromkeys(('Delete', 'Clear'), 'borrar'),
    **dict.fromkeys(('SetAttribute', 'SetObjs', 'SetStudyTime', 'SetInputParameterInt', 'SetInputParameterDouble',
                     'SetInputParameterString', 'SetExternalObject', 'SetColouring'), 'modificar'),
    **dict.fromkeys(('Execute', 'ExecuteInitialStep', 'ExecuteNextStep', 'Process', 'CalcMaxHostedPower',
                     'TotalLossCost', 'StartTrace', 'ContinueTrace', 'StopTrace'), 'ejecutar'),
    'Save': 'persistir',
    **dict.fromkeys(('GetContents', 'GetActiveStudyCase', 'GetClassName', 'GetProjectFolder', 'GetCalcRelevantObjects',
                     'GetObjs', 'GetActiveNetworkVariations', 'GetParent', 'GetFullName', 'GetActiveScenario',
                     'GetRecordingStage', 'GetActiveProject', 'GetFromStudyCase', 'GetAttribute', 'HasResults',
                     'GetCurrentUser', 'GetConnectedElements', 'GetOutputWindow', 'GetAttributeUnit', 'HasAttribute',
                     'GetContent', 'IsLdfValid', 'GetLocalLibrary', 'IsEnergized', 'GetGlobalLibrary',
                     'GetAttributeLength', 'GetTrippedDevices', 'GetNode', 'GetTieOpenPoint', 'GetCompleteBbPath',
                     'GetTouchingStageObjects', 'GetDataFolder', 'GetAttributeDescription', 'GetVersion',
                     'GetNumberOfRows', 'GetNumberOfColumns', 'GetObject', 'GetValue', 'GetVariable', 'GetFaultType',
                     'GetDeviceTime', 'NextStepAvailable', 'GetStartedDevices', 'GetMaxFdetectCalcI',
                     'GetCurrentTimeStep', 'GetOperationValue', 'IsLastIterationFeasible', 'GetTransferCalcData'),
                    'observar'),
}
#: Llamadas con mayúscula de los guiones que no son de la API de DIgSILENT (de Python o del propio conversor).
NO_PF = frozenset({'ArgumentParser', 'TemporaryDirectory', 'RedDeLaFuente', 'Load'})
#: Los atributos que los guiones escriben directamente (``obj.iopt_at = 1``): la toma automática, la red, el tipo.
ATRIBUTOS_PF: dict[str, str] = {'iopt_at': 'ajustar tomas automáticas del flujo (118:RF-88)',
                                'iopt_net': 'modelo de red del flujo (equilibrado o desequilibrado)',
                                'iopt_typ': 'tipo de la línea o del elemento', 'iopt_allbus': 'todas las barras',
                                'iopt_fls': 'alcance del cálculo', 'loc_name': 'nombre del objeto creado'}
#: Los comandos de DIgSILENT que los guiones ejecutan: las acciones «correr» del agente de DIgSILENT.
COMANDOS_PF: dict[str, str] = {
    'ComLdf': 'flujo de carga', 'ComShc': 'cortocircuito', 'ComSimoutage': 'contingencias N-1',
    'ComOutage': 'contingencia', 'ComBbone': 'troncal', 'ComTececo': 'evaluación técnico-económica',
    'ComPfdexport': 'exportar .pfd', 'ComTransfer': 'transferencia de carga', 'ComShctrace': 'traza de falla'}

#: 087:RF-110, 098:RF-21: los tipos de obra que el oráculo calcula (``optimizacion_oraculo.MODELADAS``); los demás siguen
#: en DIgSILENT (``SIGUEN_EN_DIGSILENT``).
OPERACIONES_ORACULO: dict[str, str] = {
    'buscar_combinacion': 'búsqueda de la combinación de obras (087)',
    'frente_pareto': 'frente de Pareto costo-cumplimiento (087)',
    'transferencias_con_oraculo': 'transferencias de carga candidatas (098)',
    'refuerzo_hasta_cumplir': 'refuerzo hasta cumplir la norma (082)',
    'medir_demandas': 'flujo con varias demandas (sorteos)',
    'sorteos_como_digsilent': 'sorteos de las cargas como DIgSILENT (041)',
    'a_confirmar': 'tanda de variantes que confirma DIgSILENT (087:RF-48)',
    'revision_fisica': 'revisión física de la red antes de calibrar (083)'}
#: La corrección de lo que impide converger: los orígenes de ``correcciones_convergencia.ORIGENES`` y las tres de la 118.
CORRECCIONES: dict[str, str] = {
    'oraculo': 'el oráculo corrige antes de importar (057:RF-1)',
    'transformadores': 'cambiar el transformador que impide converger (101:RF-1)',
    'digsilent': 'lo que informa DIgSILENT en su historial (078:RF-7)',
    'regulador_invertido': 'el regulador conectado al revés se dice al escanear (118:RF-87)',
    'activar_tomas': 'activar el ajuste de tomas con un regulador en automático (118:RF-88)',
    'variaciones_y_hora': 'sumar las variaciones que faltan con una hora en que sus etapas se apliquen (118:RF-89)'}


@dataclass(frozen=True)
class Agente:
    nombre: str
    nivel: str
    titulo: str
    acciones: tuple[str, ...]
    observa: tuple[str, ...]
    recursos: tuple[str, ...] = ()
    consume_de: tuple[str, ...] = ()
    delega_en: tuple[str, ...] = ()


@dataclass(frozen=True)
class Fallo:
    """Un fallo es un estado observable; su corrección, una acción del corrector o de DIgSILENT."""
    nombre: str
    se_observa: str
    corrigen: tuple[str, ...]
    cita: str


@dataclass(frozen=True)
class Restriccion:
    """Un costo restringido C_k de la norma: su campo en ``escalera_optima.Parametros`` y su cita."""
    nombre: str
    campo: str
    sentido: str
    cita: str


@dataclass(frozen=True)
class Termino:
    """Un término de la recompensa; ``en_codigo`` es dónde lo calcula el conversor, o ``None`` si está pendiente."""
    nombre: str
    signo: int
    en_codigo: str | None
    cita: str


@dataclass(frozen=True)
class Familia:
    """Una familia de apoyo: una función que los agentes consultan, con sus entradas y sus salidas."""
    nombre: str
    entradas: str
    salidas: str
    consultan: tuple[str, ...]


FALLOS: tuple[Fallo, ...] = (
    Fallo('no_converge', 'el historial de DIgSILENT del flujo (estado NO_CONVERGE del informe)',
          ('corrector:digsilent', 'corrector:transformadores', 'corrector:oraculo'), '078:RF-7, 101:RF-1'),
    Fallo('transformador_impide_converger', 'el transformador saturado que señala la calibración',
          ('corrector:transformadores',), '101:RF-1'),
    Fallo('regulador_invertido', 'la potencia entra al regulador en automático por su lado de carga',
          ('corrector:regulador_invertido',), '118:RF-87'),
    Fallo('tomas_apagadas', 'un regulador en automático con el ajuste de tomas del flujo apagado',
          ('corrector:activar_tomas', 'digsilent:modificar'), '118:RF-88'),
    Fallo('variacion_inactiva', 'una variación del caso de origen que falta en el caso del año',
          ('corrector:variaciones_y_hora', 'digsilent:activar'), '118:RF-89'),
    Fallo('hora_anterior_a_la_etapa', 'la hora del caso anterior a la etapa de una obra: la obra no se aplica',
          ('corrector:variaciones_y_hora', 'digsilent:modificar'), '118:RF-89'),
    Fallo('tension_indefinida', 'tensión «?» en una barra de media tensión tras el flujo',
          ('corrector:digsilent',), 'auditar al primer síntoma (lecciones del 12-12)'),
    Fallo('barra_a_cero', 'barra a 0 p.u.: fuera de servicio o aislada',
          ('corrector:digsilent', 'digsilent:modificar'), 'lecciones del 12-12'),
    Fallo('red_no_convergida_al_importar', 'el oráculo no converge el «Caso base» antes de importar',
          ('corrector:oraculo',), '057:RF-1'),
)
RESTRICCIONES: tuple[Restriccion, ...] = (
    Restriccion('tension_minima', 'tension_min_pu', '≥', 'NTCSE; perfil de la escalera (042)'),
    Restriccion('tension_maxima', 'tension_max_pu', '≤', 'NTCSE; perfil de la escalera (042)'),
    Restriccion('cargabilidad', 'cargabilidad_max_pct', '≤', '042:RF-107'),
    Restriccion('cumplimiento_probabilistico', 'cumplimiento', '≥', 'fracción de sorteos que cumplen (041, 087)'),
)
TERMINOS: tuple[Termino, ...] = (
    *(Termino(c, -1, f'recompensa_vectorial.recompensa ({c})', '114:RF-116') for c in COMPONENTES),
    Termino('no_converge', -1, 'correcciones_convergencia.penalidad_no_convergencia', '114:RF-113'),
    Termino('n1', -1, 'n1_motor_abierto.penalidad_n1', '114 (escudo N-1)'),
    Termino('criterio_pide', 1, 'madrl_pide.recompensa_por_criterio_pide', '114:RF-126'),
    Termino('flujos_digsilent', -1, 'coordinacion_agentes.costo_de_medir (flujos_digsilent)',
            '087:RF-48: el oráculo filtra y DIgSILENT confirma'),
    Termino('medir_dos_veces', -1, 'coordinacion_agentes.costo_de_medir (medir_dos_veces)',
            '098:RF-32 reutiliza lo medido con la misma huella'),
    Termino('tiempo_digsilent', -1, 'coordinacion_agentes.costo_de_medir (tiempo_digsilent)',
            'segundos de DIgSILENT por alimentador frente al presupuesto del perfil (118:RF-21)'),
)
FAMILIAS: tuple[Familia, ...] = (
    Familia('oraculo_pinn', 'grafo de la red, cargas y obras candidatas', 'tensiones, cargas y factibilidad (045, 082)',
            ('obras', 'cargas_nuevas', 'calibracion', 'estudios', 'pit', 'pide')),
    Familia('pronostico', 'medición de cabecera y libros de demanda', 'demanda por año y alimentador (089, 031)',
            ('proyeccion', 'pide', 'pit', 'obras')),
    Familia('rag_llm', 'normas, antecedentes y expedientes (116)', 'criterio citado y propuesta de corrección (047, 077)',
            ('asistente', 'pit', 'pide', 'vad', 'vnr', 'informes')),
    Familia('gnn', 'grafo del alimentador', 'representación por nodo para la política GATv2 (074)', ('obras', 'agentes')),
)
#: Los agentes de operación y a qué recurso de los módulos responden.
OPERACION_DE_RECURSO = {'digsilent': ('digsilent', 'corrector')}
#: Los módulos que consultan el oráculo y el motor abierto antes de DIgSILENT (087:RF-48, 083).
CON_ORACULO = frozenset({'calibracion', 'cargas_nuevas', 'obras', 'estudios', 'pide', 'pit', 'corto_plazo', 'gemelo',
                         'agentes'})
#: Las tareas que la tupla debe cubrir enteras (usuario, 2026-12-17): el PIT, los estudios eléctricos y las
#: transferencias, con su módulo y su macroacción.
TAREAS_OBLIGATORIAS = {'pit': ('pit', 'pit_expediente'), 'estudio_electrico': ('estudios', 'estudios'),
                       'transferencia': ('obras', 'transferencia')}


#: Las fuentes del modelo y lo que el conversor toma de cada una (usuario, 2026-12-17: «busca artículos avanzados de
#: MADRL, tuplas, Dec-POMDP, MARLlib, entornos que tengan GitHub»). Lo que ya está en una spec se cita, no se repite.
FUENTES: tuple[tuple[str, str, str], ...] = (
    ('Oliehoek y Amato (2016), A Concise Introduction to Decentralized POMDPs, Springer',
     'https://www.khoury.northeastern.edu/home/camato/publications/OliehoekAmato16book.pdf',
     'la tupla ⟨I, S, {A_i}, T, R, {Ω_i}, O, h, b₀⟩ y la creencia inicial b₀'),
    ('Amato, Konidaris et al. (2019), Modeling and Planning with Macro-Actions in Decentralized POMDPs, JAIR 64',
     'https://lis.csail.mit.edu/pubs/amato-konidaris-jair19.pdf',
     'los agentes de módulo con macroacciones (un trabajo de la web) que terminan cada una a su tiempo'),
    ('Xiao, Hoffman y Amato (2020), Macro-Action-Based Deep Multi-Agent Reinforcement Learning, CoRL',
     'https://arxiv.org/abs/2004.08646',
     'aprender con macroacciones asíncronas: el paso del módulo dura lo que dura su trabajo'),
    ('Gu et al. (2021), Multi-Agent Constrained Policy Optimisation (MACPO, MAPPO-Lagrangiano)',
     'https://arxiv.org/abs/2110.02793',
     'la norma como costos restringidos C_k con multiplicadores de Lagrange (ya en 074:RF-4 y RF-32)'),
    ('Wang et al. (2021), Multi-Agent RL for Active Voltage Control on Power Distribution Networks (MAPDN), NeurIPS',
     'https://github.com/Future-Power-Networks/MAPDN',
     'el control de tensión en distribución como Dec-POMDP con observación parcial por zona'),
    ('RTE France, Grid2Op / L2RPN', 'https://github.com/rte-france/Grid2Op',
     'las acciones topológicas y de maniobra (transferencias en interruptor o seccionador, 098)'),
    ('NREL, PowerGridworld', 'https://github.com/NREL/PowerGridworld',
     'el flujo de un motor abierto dentro de la observación de un entorno multiagente'),
    ('Formanek et al., OG-MARL y «Putting Data at the Centre of Offline MARL» (arXiv 2409.12001)',
     'https://github.com/instadeepai/og-marl',
     'la base de episodios con su marca y su calidad, como dataset offline (116:RF-53 a RF-56)'),
    ('Bettini et al., BenchMARL (TorchRL); Hu et al., MARLlib (JMLR 2023)',
     'https://github.com/facebookresearch/BenchMARL',
     'entrenar y comparar en Colab (ya en 114:RF-3, RF-14, RF-40)'),
    ('Grid-Agent (arXiv 2508.05702)', 'https://arxiv.org/abs/2508.05702',
     'el RAG/LLM como familia de apoyo que propone la corrección que ejecuta el agente (047)'),
)


@dataclass(frozen=True)
class Tupla:
    agentes: tuple[Agente, ...]
    transiciones: tuple[tuple[str, str], ...]
    peticiones: Mapping[str, str]
    fallos: tuple[Fallo, ...] = FALLOS
    restricciones: tuple[Restriccion, ...] = RESTRICCIONES
    terminos: tuple[Termino, ...] = TERMINOS
    familias: tuple[Familia, ...] = FAMILIAS
    gamma: str = GAMMA
    horizonte: str = HORIZONTE
    creencia_inicial: str = CREENCIA_INICIAL
    extra: Mapping[str, object] = field(default_factory=dict)

    def agente(self, nombre: str) -> Agente:
        return next(a for a in self.agentes if a.nombre == nombre)


def _agente_de_modulo(m: Modulo) -> Agente:
    delega: list[str] = []
    for r in m.recursos:
        delega += OPERACION_DE_RECURSO.get(r, ())
    if m.nombre in CON_ORACULO:
        delega += ['oraculo', 'motor_abierto']
    return Agente(m.nombre, 'modulo', m.titulo, (*m.tipos, *(f'{p}*' for p in m.prefijos)),
                  tuple(s.ruta for s in m.salidas), m.recursos,
                  tuple(sorted({e.origen.split(':', 1)[1] for e in m.entradas if e.origen.startswith('modulo:')})),
                  tuple(dict.fromkeys(delega)))


def construir(*, metodos_pf: Iterable[str], clases_pf: Iterable[str], motores: Iterable[str],
              modeladas: Iterable[str], peticiones: Mapping[str, str], modulos: tuple[Modulo, ...] = MODULOS) -> Tupla:
    """La tupla desde lo extraído del código: los métodos y las clases de DIgSILENT de los guiones, los motores
    abiertos (``motores_flujo.MOTORES``), las obras que el oráculo calcula y cada petición de la API con el agente de
    módulo cuyo trabajo lanza (``operador`` si no lanza ninguno: configuración o consulta)."""
    metodos = sorted(set(metodos_pf) - NO_PF)
    acciones_pf = sorted({f'{VOCABULARIO_PF[m]}:{m}' for m in metodos if VOCABULARIO_PF.get(m, 'observar') != 'observar'
                          and m in VOCABULARIO_PF})
    comandos = sorted(f'ejecutar:{c}' for c in set(clases_pf) if c in COMANDOS_PF)
    lecturas = sorted(m for m in metodos if VOCABULARIO_PF.get(m) == 'observar')
    operacion = (
        Agente('digsilent', 'operacion', 'DIgSILENT por su API (pf_arnes, pf_servidor, tools/*_pf.py)',
               (*acciones_pf, *comandos, *(f'modificar:{a}' for a in sorted(ATRIBUTOS_PF))), tuple(lecturas),
               ('digsilent',)),
        Agente('oraculo', 'operacion', 'Oráculo de obras (optimizacion_oraculo)',
               (*(f'evaluar:{t}' for t in sorted(modeladas)), *sorted(OPERACIONES_ORACULO)),
               ('tensiones', 'cargas', 'factibilidad', 'error frente a DIgSILENT (082)')),
        Agente('motor_abierto', 'operacion', 'Motores de flujo abiertos (motores_flujo, n1_motor_abierto)',
               (*(f'flujo:{m}' for m in sorted(motores)), 'n1:estudio_n1'),
               ('tensiones', 'cargas', 'convergencia', 'contingencias')),
        Agente('corrector', 'operacion', 'Corrección de lo que impide converger (correcciones_convergencia, 101, 118)',
               tuple(f'corregir:{c}' for c in CORRECCIONES), tuple(f.nombre for f in FALLOS)),
    )
    agentes = tuple(_agente_de_modulo(m) for m in modulos) + operacion
    transiciones = tuple(sorted({(o, a.nombre) for a in agentes for o in a.consume_de}))
    return Tupla(agentes, transiciones, dict(sorted(peticiones.items())),
                 extra={'esquema': ESQUEMA, 'metodos_sin_clase': sorted(m for m in metodos if m not in VOCABULARIO_PF),
                        'clases_pf': sorted(set(clases_pf))})


def comprobar(t: Tupla, *, tipos_web: Iterable[str], peticiones_web: Iterable[str], motores: Iterable[str],
              modeladas: Iterable[str], origenes_correccion: Iterable[str], campos_norma: Iterable[str],
              funciones_oraculo: Iterable[str]) -> list[str]:
    """Lo que no casa entre la tupla y el código, una línea por problema; vacío si casan (114:RF-151)."""
    problemas = [f'método de DIgSILENT sin clase en la tupla: {m}' for m in t.extra.get('metodos_sin_clase', [])]
    macro = {a for ag in t.agentes if ag.nivel == 'modulo' for a in ag.acciones}
    prefijos = tuple(a[:-1] for a in macro if a.endswith('*'))
    tipos = set(tipos_web)
    problemas += [f'tipo de trabajo de la web sin macroacción: {k}' for k in sorted(tipos)
                  if k not in macro and not k.startswith(prefijos)]
    problemas += [f'macroacción sin tipo de trabajo en la web: {a}' for a in sorted(macro)
                  if not a.endswith('*') and a not in tipos]
    nombres = {a.nombre for a in t.agentes} | {'operador'}
    problemas += [f'petición de la API sin agente: {p}' for p in sorted(set(peticiones_web) - set(t.peticiones))]
    problemas += [f'petición de la API con un agente que no existe: {p} → {a}' for p, a in t.peticiones.items()
                  if a not in nombres]
    acciones = {a for ag in t.agentes for a in ag.acciones}
    problemas += [f'clase de comando de DIgSILENT sin acción: {c}' for c in t.extra.get('clases_pf', [])
                  if c.startswith('Com') and f'ejecutar:{c}' not in acciones]
    problemas += [f'motor abierto sin acción: {m}' for m in sorted(motores) if f'flujo:{m}' not in acciones]
    problemas += [f'obra del oráculo sin acción: {m}' for m in sorted(modeladas) if f'evaluar:{m}' not in acciones]
    problemas += [f'operación del oráculo que ya no existe: {f}' for f in sorted(set(OPERACIONES_ORACULO)
                                                                                - set(funciones_oraculo))]
    problemas += [f'origen de corrección sin acción: {o}' for o in sorted(origenes_correccion)
                  if f'corregir:{o}' not in acciones]
    problemas += [f'restricción con un campo que la escalera no tiene: {r.campo}' for r in t.restricciones
                  if r.campo not in set(campos_norma)]
    def existe(c: str) -> bool:
        # «corrector:x» es la acción «corregir:x» del corrector; «digsilent:clase», alguna acción de esa clase.
        agente, que = c.split(':', 1)
        de = t.agente(agente).acciones if agente in nombres - {'operador'} else ()
        return f'corregir:{que}' in de if agente == 'corrector' else any(a.startswith(que + ':') for a in de)

    for f in t.fallos:
        problemas += [f'fallo {f.nombre} corregido por una acción que no existe: {c}' for c in f.corrigen
                      if not existe(c)]
    for tarea, (mod, kind) in TAREAS_OBLIGATORIAS.items():
        if mod not in nombres or kind not in t.agente(mod).acciones:
            problemas.append(f'la tarea {tarea} no está en la tupla ({mod}: {kind})')
    return problemas

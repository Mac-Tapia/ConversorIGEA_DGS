# ADR-014 · El MADRL toma el control tras un escudo de reglas común y sobre el motor abierto

- Estado: pendiente
- Fecha: 2026-12-07
- Specs: spec 114, spec 082, spec 117, spec 091, spec 101, spec 072
- Elementos C4: agents, agtMasac, agtMappoGat, pzDirector, pzReglas, pzPideAgentes, pzEvaluadorFases, flowEngines, assistant, colab, agentEpisodeStore, madCorpus, madDirector, madAcciones, madCoordinador, madHappo, madHasac, madEscudo, madArnes, madPuertas, madControl, madEstudiosAbiertos
- Tareas: 114 T15, 114 T27, 114 T28
- Evidencia: `src/convertersmartgrid/dominio/reglas_conversor.py::REGLAS`, `src/convertersmartgrid/dominio/reglas_conversor.py::MODOS`, `src/convertersmartgrid/dominio/reglas_conversor.py::huella`, `src/convertersmartgrid/dominio/reglas_conversor.py::maniobra_admitida`, `src/convertersmartgrid/dominio/reglas_conversor.py::episodio_admitido`, `src/convertersmartgrid/adaptadores/masac_entorno.py::MotorAbiertoFases`, `src/convertersmartgrid/adaptadores/masac_entorno.py::TAM_FASES`, `src/convertersmartgrid/adaptadores/madrl_pide.py::demostraciones_de_coordinador`, `src/convertersmartgrid/adaptadores/madrl_pide.py::reproduccion_de_cartera`, `src/convertersmartgrid/adaptadores/madrl_pide.py::recompensa_por_criterio_pide`
- Consumidores: `tools/ajuste_cabecera_pf.py::obras_admitidas`, `src/convertersmartgrid/adaptadores/madrl_obras.py::obras_admitidas`, `src/convertersmartgrid/adaptadores/masac_entorno.py::maniobra_admitida`, `src/convertersmartgrid/adaptadores/masac_transferencias.py::maniobra_admitida`, `src/convertersmartgrid/adaptadores/coordinacion_agentes.py::episodio_admitido`
- Pendiente en: 114 T48 (el evaluador por fases en los agentes, rama `feat/madrl-fases-0712`), 114 T49 a T55 (sistemas y empresas, recompensa vectorial, acciones de operación, arnés de hilos, estudios como restricciones, módulos PIDE, PIT y VAD, director LLM), 114 T57 y T61 (el corpus de los cuatro sistemas y de las distribuidoras, y su entrenamiento en Colab) y 114 T56 (las puertas de toma de control); mientras tanto, los agentes siguen en sombra (114 T15, T27, T28)

## Contexto

Usuario (2026-12-07): «el MADRL debe aprender a controlar», «tienen que ser los MADRL los que hagan los módulos de
PIDE, VAD, VNR, PIT y todos los estudios eléctricos» y «operar el motor implementado OPEN SOURCE». Hasta ese día
MAPPO-GAT (obras) y MASAC (transferencias) proponían en sombra y no actuaban (114:RF-55, RF-59).

Tres huecos lo impedían:

- Las reglas que el conversor aprendió en las corridas reales vivían cada una en su sitio: la recalibración sin cambios
  físicos (101:RF-21) en el guion de la calibración, el bloque sin rehacer obras (042:RF-152) en `sistema_web.py`, el
  cuadre (091:RF-39, RF-42, RF-43) en el resumen de casos. Los agentes no conocían ninguna. MAPPO-GAT ofrecía obras sobre
  lo que puso el operador, MASAC trataba un fusible como maniobra, y la versión de sus reglas era un texto fijo
  (`coordinacion_agentes.APORTE_REGLA`) que no cambiaba al cambiar una regla.
- El evaluador de MASAC usaba el flujo equilibrado y observaba una sola tensión por barra: una SED monofásica que
  cargaba una fase no se veía, aunque el motor abierto ya resolvía por fases (082:RF-21).
- Los agentes solo aprendían de sus propios episodios. Las carteras de los PIDE de la empresa de referencia, con sus
  obras por alimentador y año, no les enseñaban nada.

## Decisión

La IA decide y lo normado calcula. Lo implementado el 2026-12-07 (en ramas sin integrar) y lo que queda, por separado.

Implementado:

1. Un escudo de reglas común (114:RF-108 a RF-113, rama `feat/ia-control-0712`). `dominio/reglas_conversor.REGLAS`
   reúne las ocho reglas, cada una con su id, el RF que la pide y su ámbito (modo, máscara, episodio o maniobra). La
   calibración (`tools/ajuste_cabecera_pf.py`), MAPPO-GAT (`madrl_obras.py`), MASAC (`masac_entorno.py`,
   `masac_transferencias.py`) y el director (`coordinacion_agentes.py`) leen de allí. Por eso:
   - en recalibración o en un bloque con obras hechas, la máscara solo deja «no hacer nada» (`MODOS`, 114:RF-109);
   - un episodio cuya cabecera no cuadra, un «Con proyecto» sin diagnóstico o uno con obras físicas en una
     recalibración no entrena ni va a Colab, y se cuenta aparte (`episodio_admitido`, `descartados_por_reglas`,
     114:RF-110);
   - un fusible nunca es maniobra (`maniobra_admitida`, 114:RF-111);
   - la versión de la regla en sombra es la `huella()` del registro: una política entrenada con otra huella no se
     usa (114:RF-113).
   Una regla nueva entra en el registro en el mismo cambio que la implementa, con su prueba.
2. Las funciones de lo que el PIDE enseña (114:RF-124 a RF-126, `adaptadores/madrl_pide.py`, 114 T58 a T60). Las
   obras de las carteras del catálogo de antecedentes (116:RF-15) salen como demostraciones con su peso: 1 la del PIDE
   aprobado vigente y 0,5 la de uno anterior; la de referencia (la alternativa descartada) no enseña. La reproducción de
   la cartera aprobada se mide con precisión, exhaustividad y F1 por alimentador y familia. El diagnóstico de los tres
   casos se etiqueta con `pide.diagnosticar`, y la recompensa de «Con proyecto» sale de `pide_economia.priorizar`, sin
   una fórmula propia. Aún no las llama ningún entorno: el coordinador que las usa es la 114 T49 y T61, y las puertas
   que miden la reproducción son la 114 T56.

En curso (rama `feat/madrl-fases-0712`, sin commit): `masac_entorno.MotorAbiertoFases` sobre
`flujo_fases.resolver_red` y un tramo opcional de fases en la observación (`TAM_FASES`) (114:RF-114). Sin motor por
fases instalado, cae al equilibrado y lo marca.

Arquitectura destino (spec 114, RF-115 a RF-123, sin código todavía):

- un director LLM que elige la tarea siguiente del catálogo del asistente y la explica, nunca las obras; un plan
  inválido se corrige una vez y, si no, sigue la secuencia determinista (114:RF-121);
- agentes jerárquicos heterogéneos con restricciones (HAPPO con lagrangiano para las obras, PID según la investigación,
  y HASAC para las transferencias; elegidos en la introducción de la sección de la 114), un coordinador por SET o área
  de demanda y uno por sistema, y el año del PIDE como paso (114:RF-115);
- recompensa vectorial con CAPEX y O&M del SICODI o de los módulos estándar sin mezclar, pérdidas valorizadas, energía no
  suministrada y violaciones, con su valor presente a 10 años; sin un costo, lo dice y no lo inventa (114:RF-116);
- N-1, cortocircuito y confiabilidad del motor abierto como restricciones (escudo y multiplicadores), no como acciones
  (114:RF-119), con la tolerancia de la spec 117 frente a DIgSILENT;
- arranque fuera de línea con las corridas reales y las demostraciones del PIDE, y entrenamiento en línea sobre el
  motor abierto en Colab (introducción de la sección de la 114 y 114 T61);
- sombra en el conversor y puertas: valor presente no peor que la escalera, 0 violaciones tras el escudo, concordancia
  de «factible» con DIgSILENT de al menos el 95 % y generalización a un sistema no visto (114:RF-122). Hasta pasarlas,
  ninguna política toma el control.

## Alternativa descartada

- Reglas copiadas en cada agente o en su recompensa: es como estaban, y por eso los agentes no supieron de la
  recalibración ni del cuadre. Cada copia se desfasa sola, y una penalización en la recompensa no impide la acción
  prohibida, solo la encarece. El escudo la quita de la máscara (Elsayed-Aly et al., 2021).
- Entrenar sobre DIgSILENT: tiene licencia, un solo turno para todos (spec 019, 064) y no corre en Colab. Se queda para
  la aceptación y para medir la concordancia de las puertas.
- Que el LLM decida las obras: un LLM no garantiza el cumplimiento de la norma ni reproduce sus cálculos. Elige la
  tarea y explica; las obras las proponen los agentes tras el escudo y las calculan los módulos normados.
- Una política plana (un solo agente o MAPPO homogéneo para todo el sistema): no escala a 10, 50 o 200 alimentadores
  sin tamaños fijos, y no separa el reparto del CAPEX entre alimentadores de una SET. HARL da agentes heterogéneos con
  mejora monótona (Zhong et al., 2024).
- Recompensa escalar con pesos fijos: esconde el compromiso entre CAPEX, pérdidas y confiabilidad, que el PIDE evalúa
  por separado (Hayes et al., 2022).

## Consecuencias

- Una lección nueva del conversor se aplica a la vez en la escalera y en los agentes, y su huella invalida las
  políticas entrenadas con las reglas anteriores: hay que reentrenarlas.
- Un episodio que no cumple las reglas no entra al entrenamiento: con pocas corridas que cuadran, el agente se queda en
  sombra (114:RF-7).
- El VNR solo recibe avisos de los agentes, nunca costos (114:RF-120).
- El entrenamiento depende de que el motor abierto haga los estudios de DIgSILENT (spec 117). Lo que el motor abierto no
  hace (el flujo armónico sin fuentes armónicas, la dinámica RMS, los transitorios EMT, la puesta a tierra y el arco
  eléctrico, 117:RF-21), o lo que aún no tiene implementado, le llega al agente con su estado y su motivo, y no cuenta
  como restricción cumplida (117:RF-30).

## Contratos afectados

El registro `REGLAS` y su `huella()` (la versión de la regla en el contrato de versiones de cada episodio y propuesta,
`APORTE_REGLA`, 114:RF-53, RF-113; el paquete de Colab no la lleva: solo descarta con `episodio_admitido` y cuenta
`descartados_por_reglas`, 114:RF-110), los
`MODOS` de cada alimentador del entorno, el esquema de las demostraciones del coordinador
(`convertersmartgrid-coordinador-pide-v1`) y la observación de MASAC con su tramo de fases.

## Vuelta atrás

Los agentes siguen en sombra hasta pasar las puertas: quitar la toma de control no toca la escalera ni el flujo del
conversor. El registro de reglas se puede dejar solo para la calibración; las políticas vuelven a leer
`APORTE_REGLA` como texto fijo, y se pierde la invalidación por huella.

## Referencias

- Zhong, Kuba et al., «Heterogeneous-Agent Reinforcement Learning», JMLR 25(32), 2024 (HAPPO).
- Liu et al., «Maximum Entropy Heterogeneous-Agent RL» (HASAC), ICLR 2024, arXiv 2306.10715.
- Gu, Kuba et al., «Multi-agent constrained policy optimisation» (MAPPO-Lagrangiano), Artificial Intelligence 2023,
  103905; arXiv 2110.02793.
- Stooke, Achiam y Abbeel, «Responsive Safety in RL by PID Lagrangian Methods», ICML 2020, PMLR 119.
- Elsayed-Aly et al., «Safe Multi-Agent RL via Shielding», AAMAS 2021, arXiv 2101.11196.
- Hayes et al., «A practical guide to multi-objective reinforcement learning and planning», AAMAS journal 36, 2022,
  DOI 10.1007/s10458-022-09552-y.
- Chen et al., «Reinforcement Learning for Selective Key Applications in Power Systems», IEEE TSG 13(4), 2022,
  DOI 10.1109/TSG.2022.3154718.
- Liu y Wu, MARL con restricciones sobre OpenDSS en una red desequilibrada, IEEE TSG 2021, DOI 10.1109/TSG.2021.3060027.
- Cao et al., MASAC sobre una red real con flujo Z-bus, IEEE TSG 2021, DOI 10.1109/TSG.2021.3072251.
- Lehna et al., Energy and AI 2023, DOI 10.1016/j.egyai.2023.100276 (la investigación lo cita para llevar los
  estudios de seguridad como compuertas del agente y no como acciones).
- Ding et al., planeamiento multietapa de la red de distribución con SDDIP, IEEE TPWRS 36(3), 2021,
  DOI 10.1109/TPWRS.2020.3032830 (línea base exacta para las puertas).
- Director LLM sobre agentes: L2M2, IJCAI 2025, DOI 10.24963/ijcai.2025/12; CCMA, e-Energy 2025,
  DOI 10.1145/3679240.3734602.
- Arranque fuera de línea: Cal-QL, NeurIPS 2023, arXiv 2303.05479; OMIGA, NeurIPS 2023, arXiv 2307.11620.

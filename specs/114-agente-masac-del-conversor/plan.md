# Plan 114 — Agente MASAC que aprende a operar el conversor

## Módulos

- `src/convertersmartgrid/adaptadores/masac_entorno.py` (RF-1, RF-4, RF-10, RF-13, RF-15 a RF-18, RF-20; T1): el
  `ParallelEnv` de obras con un agente por alimentador, por SET y por sistema, su observación parcial con la consigna del
  nivel superior, sus acciones (banco, terna, escalera, toma, transferencia y consigna de la fuente) y la recompensa común;
  los pasos los evalúa el motor abierto (`digital_twin/motores_flujo.py`, 083), el barrido del oráculo o el oráculo PINN.
  Va en `adaptadores/` y no en `aplicacion/agente/`: usa el oráculo, que es un adaptador, y la capa de aplicación no puede
  importarlo (`tests/test_capas.py`). Reutiliza de la 074 (`madrl_obras.py`) las zonas por alimentador, los candidatos,
  las obras, la medida de violaciones y las penalidades.
- `src/convertersmartgrid/aplicacion/agente/escenarios.py` (RF-5): escenarios desde VNR-GIS (080) con demanda generada.
- `src/convertersmartgrid/adaptadores/masac_politica.py` (RF-2, RF-3, RF-14; T3): MASAC propio en PyTorch con CTDE,
  entrenamiento en CPU para el juguete (Colab, 113, para lo grande) e inferencia local sin GPU; guarda y carga el modelo
  con su manifiesto. `tools/masac_agente.py juguete` lo compara con el azar y con la PPO GATv2 de la 074 en la misma red.
- `tools/agente_comparar_marllib.py` (RF-3): la comparación con MARLlib en su entorno aparte, por ficheros.
- `src/convertersmartgrid/adaptadores/masac_sombra.py` (RF-7, RF-9, RF-11, RF-19; T4): registro de experiencia en JSONL
  (decisiones y sus confirmaciones o deshechas, que vuelven a la recompensa por RF-10), modo sombra frente a la escalera
  de la 074 con la explicación de cada propuesta, y la guarda de dónde se puede escribir. Las puertas (RF-8) son de la T5.
- Web (RF-7, RF-9, RF-11, RF-21 a RF-23; T4): `presentacion/web/agente_sombra.py` y `agente_sombra_api.py` (la red del
  gemelo del proyecto, la primera política en CPU si no hay, la propuesta en el carril del asistente, su lectura con el
  marcador y la decisión del operador en el registro), y en `frontend/` el bloque `PropuestaAgente.tsx` junto a las obras
  automáticas, con sus textos en `textosAgente.ts`.
- La 074 se reescribe como fase 1 (obras) de este plan; su código PPO queda como base de comparación.

## Decisiones

- BenchMARL/TorchRL para MASAC (lo trae nativo con CTDE y corre en Python 3.12). MARLlib solo para comparar: fija Ray 1.8
  y Python ≤ 3.9 y no trae MASAC de serie.
- 2026-11-27 (RF-14): BenchMARL no se instala. Su 1.5.2 fija `torchrl<0.12` y no importa con la TorchRL 0.14.1 que pide
  torch 2.14.1 (falta `torchrl.collectors.SyncDataCollector`; evidencia en `D:/csg/PM_IMPL/114/deps_benchmarl.log`).
  Alternativa descartada: bajar TorchRL, que obliga a otro PyTorch. MASAC se escribe en PyTorch con la misma formulación,
  y así entrena e infiere también sin `madrl_deps`. PettingZoo 1.27.0 sí se instala aparte (`requirements-madrl.txt`):
  con él la herramienta pasa `parallel_api_test`; sin él, el entorno cumple la misma API (RF-15).
- Cada nivel tiene un número fijo de huecos de acción (los candidatos de la 074, las tomas, las transferencias y las
  consignas declarados), para que un actor valga para todos los agentes de su nivel; el crítico central ve el estado global
  agregado por nivel (media y máximo), así su tamaño no depende del número de alimentadores (RF-13).
- DIgSILENT fuera del bucle (caro y con licencia única); el oráculo y el motor abierto dan los pasos.
- Currículo y modo sombra antes de actuar: el riesgo de una política mal recompensada es alto.

## La norma y la metodología de cada entregable en los modelos; el PIT con el flujo de distribución (RF-68 a RF-90)

- Una sola fuente: el registro normativo (`RegistroNormativo.regla`) y las tablas de costos oficiales (`costos_fuentes`).
  `dominio/metodologia_entregables.py` arma, por entregable, la secuencia de pasos con la regla que da cada uno y los
  huecos sin norma; los límites por nivel de tensión y el factor de valor presente salen de ahí, nunca de una constante.
- Los módulos estándar por clase de obra los declara el perfil (`pit.modulos_obra` para transmisión,
  `escalera.modulos_obra` para distribución) y `aplicacion/modulos_estandar.py` los acepta solo si están en su tabla
  oficial; los agentes (`madrl_obras`, MAPPO-GAT, MASAC) reciben ese catálogo en `ParametrosObras.modulos` y una obra
  fuera de él es un error del entorno, no un costo inventado.
- El gemelo, el PINN y los optimizadores leen los límites y la tasa de la norma (`limites_de_la_norma`,
  `parametros_con_la_norma`); el asistente contesta la metodología con citas verificadas (`metodologia_de`).
- El PIT reutiliza la escalera de distribución: `adaptadores/pit/escalera.py` arma candidatas por escalón con su módulo,
  las valora con `alternativas.evaluar` (el valor presente de la 107) y elige con `escalera_optima.elegir` y los grupos
  económicos del PIT; los episodios se guardan con su tipo `obras_pit` y el origen (`pit_aprobado`, motor abierto o
  nativo).
- La demanda del PIT son las máximas por barra del F-100 publicado (F-121), una carga concentrada por barra de SET y sin
  red de MT (`demanda_f100.py`); el modelo oficial `.pfd` del área se registra por periodo (`aplicacion/pit/modelo_area.py`)
  y la sonda `tools/pit_modelo_area_pf.py` le pone esas cargas en el caso de cada año.
- Las obras del PIT aprobado (F-305 de su F-300/F-400) son vinculantes: entran en su año y su instalación y escalón no
  se vuelven a proponer (`obras_aprobadas.py`); su «RESUMEN MODULOS» es la tabla con que se comprueba el costo.
- Ficheros de la tarjeta de fases (solo lectura en esta entrega): `diagnostico.diagnosticar`, `optimizacion_oraculo.py`,
  `motores_flujo.py`; sus enganches quedan en la T42.

## Pruebas

- Entornos: espacios de observación y acción, recompensa con casos sintéticos sorteados, determinismo con semilla.
- Política: aprende un caso de juguete (un alimentador sintético) mejor que el azar; MASAC frente a PPO en el mismo caso.
- Modo sombra: registra y no aplica; las puertas impiden actuar sin superar al método actual.
- Real: fase 1 con redes VNR-GIS públicas y validación con un sistema real medido.

## Lote L14 (2026-12-05): subred, estudios de una red, escenarios y cambios de perfil

- `masac_entorno.EntornoAgente(por_subred=True)` (RF-41, RF-92; T14): el paso con solo obras de alimentador resuelve la
  subred de cada uno (`madrl_obras.subred`) antes y después y suma la diferencia a la última medida de la red entera; con
  toma, consigna o transferencia, y al terminar, la red entera. Alternativa descartada: medir la subred tal cual, que sin
  las cargas de los demás alimentadores de la SET deja su barra alta. `tools/masac_agente.py --por-subred`.
- `masac_transferencias.estudios_de_la_red` y `referencias_de_la_red` (RF-91; T28), y la orden `estudios`.
- `masac_escenarios.py` (RF-93 a RF-96; T2, T20): el patrón de las curvas propias, el escenario de una red sin medición
  y su validación con lo medido; las transferencias no declaradas por SET, que la SET ve con
  `EntornoAgente(cambios_perfil=...)` (dos valores más en su observación; sin ellos, el tamaño de siempre).
- Pruebas: `tests/test_masac_escenarios.py`, sintéticas sorteadas y la red real con `CSG_RED_SISTEMA`; nada entrena.

## Las reglas del conversor en los agentes (RF-108 a RF-113, 2026-12-07)

Por qué: el usuario pidió que lo aprendido por el conversor valga también para el MADRL, que tomará el control. Hasta el
07-12 cada regla vivía en su sitio y los agentes no las veían: MAPPO-GAT ofrecía obras sobre lo que puso el operador,
MASAC trataba un fusible como maniobra y la versión de sus reglas era un texto fijo en `coordinacion_agentes.APORTE_REGLA`.

- `src/convertersmartgrid/dominio/reglas_conversor.py` (RF-108; T47): el registro `REGLAS`, ocho reglas con su id, su
  cita y su ámbito (`AMBITOS`: modo, máscara, episodio, maniobra): la recalibración sin cambios físicos (101:RF-21), el
  bloque sin rehacer obras (042:RF-152, RF-153), obras solo si hay problemas, la escalera en orden, las obras del operador
  vinculantes, maniobras solo en interruptor o seccionador, el episodio que cuadra (091:RF-39, RF-42, RF-43) y el
  episodio con diagnóstico (091:RF-40). Va en `dominio/` y sin dependencias porque lo leen a la vez la escalera
  (aplicación y guiones) y los agentes (adaptadores). `tests/test_reglas_conversor.py` falla si una regla no tiene
  prueba que cite su id.
- Quién lo usa, comprobado en el código de la rama `feat/ia-control-0712`:
  - `tools/ajuste_cabecera_pf.sin_cambios_fisicos` decide con `modo_de_trabajo` y `obras_admitidas` (RF-109): la
    calibración del conversor y los agentes juzgan la recalibración con la misma función.
  - `adaptadores/madrl_obras.py` (MAPPO-GAT): el modo de cada alimentador en su máscara (RF-109) y fuera las obras que
    tocan lo del operador, con su cuenta en los motivos (RF-112).
  - `adaptadores/masac_entorno.py` y `masac_transferencias.py` (MASAC): `maniobra_admitida` para las transferencias
    (RF-111; un acoplador sin uso declarado entra diciendo que no consta) y el modo en la máscara (RF-109).
  - `adaptadores/coordinacion_agentes.py`: `episodio_admitido` antes de empaquetar para Colab, con
    `descartados_por_reglas` aparte (RF-110, 050:RF-68), y `APORTE_REGLA` con la `huella()` del registro (RF-113): una
    política entrenada con otra huella no se compara en sombra como si fuera la misma regla.
- Regla de trabajo: una regla nueva del conversor entra en `REGLAS` en el mismo cambio que la implementa, con su prueba
  en la escalera y en los agentes. Así la mejora continua del conversor y la de los agentes usan las mismas lecciones.

## Arquitectura destino: el MADRL toma el control (RF-114 a RF-126)

La IA decide y lo normado calcula. Un director LLM elige la tarea siguiente del catálogo del asistente y la explica;
debajo, agentes jerárquicos heterogéneos con restricciones (uno por alimentador, un coordinador por SET o área de
demanda y uno por sistema) eligen obras y maniobras; el escudo del registro de reglas filtra cada acción; los módulos
normados (escalera, PIDE, PIT, VAD) calculan las cifras. DIgSILENT queda fuera del bucle y solo confirma en la
aceptación. Lo que sigue es el orden de construcción; cada fase dice qué es código hecho y qué falta.

- F1. Escudo único. **Hecho** (T47, RF-108 a RF-113): el registro de arriba es la capa dura de las restricciones.
  Falta que el validador de órdenes del asistente lo lea para las acciones de operación (F6, RF-117).
- F2. Paridad del motor abierto y fases (RF-114, RF-119; T48, T53). **En curso, sin integrar**: en la rama
  `feat/madrl-fases-0712` (sin commit), `masac_entorno.MotorAbiertoFases` sobre `flujo_fases.resolver_red` (082:RF-21),
  `EstadoRed.tension_fases` y el tramo `TAM_FASES` de la observación del alimentador (la mínima de cada fase, el mayor
  desequilibrio y si el flujo fue por fases), con `tests/test_masac_fases.py`. Por qué: `MotorAbierto` resolvía el flujo
  equilibrado y el agente veía una tensión por barra; un ramal monofásico cargado en una fase no se veía. Sin motor por
  fases (power-grid-model u OpenDSS, en `requirements-motores.txt`, que `digital_twin/motores_flujo` añade a la ruta),
  `resolver_red` cae al equilibrado, lo dice en sus avisos y la observación lo marca. Falta: la carga por fase de cada tramo
  (RF-114; lo hecho solo trae tensiones), lo mismo en MAPPO-GAT y la observación de Pisco por fases con
  `CSG_RED_SISTEMA` (T48); y N-1, cortocircuito IEC 60909 y confiabilidad del motor abierto
  como escudo y multiplicadores, no como acciones, con su paridad frente a DIgSILENT en la tolerancia de la spec 117
  (T53; depende de la 117 T5 a T9).
- F3. Entorno multisistema y por año del PIDE (RF-115, RF-116; T49, T50). **Falta**: agentes y coordinadores para
  cualquier número de alimentadores, SET, sistemas y empresas sin tamaños fijos; el paso del episodio es un año del
  PIDE, con las obras heredadas con su año de entrada. La recompensa es un vector (CAPEX y O&M del SICODI o de los
  módulos estándar sin mezclar, pérdidas valorizadas, ENS y violaciones), con su valor presente a 10 años de la cadena
  de costos de la escalera y el frente de Pareto guardado con la política; un costo que falta se dice, no se inventa.
- F4. Aprender desde las corridas y las demostraciones del PIDE (RF-123 a RF-126; T57 a T61). **Hecho en parte**:
  `adaptadores/madrl_pide.py` en la rama `feat/ia-control-0712`, con `tests/test_madrl_pide.py`:
  - `demostraciones_de_coordinador` (RF-124; T58): las obras de las carteras del catálogo de antecedentes (116:RF-15)
    por alimentador y año, con su familia, inversión y causas; peso 1 el PIDE aprobado vigente y 0,5 uno anterior
    (`PESO_POR_ETIQUETA`); la alternativa descartada no enseña y lo que no tiene alimentador, año o familia se cuenta
    con su motivo. No son episodios medidos de la política por elemento (RF-56). Con los 255 episodios de antecedentes
    de la empresa de referencia: 220 demostraciones (103 del aprobado vigente, 117 del anterior), 28 de la alternativa
    descartada y 7 sin familia fuera.
  - `reproduccion_de_cartera` (RF-124): precisión, exhaustividad y F1 por alimentador y familia, y el año con su
    tolerancia; es una medida de las puertas (072 T34).
  - `lectura_del_flujo`, `ejemplo_de_diagnostico`, `etiquetas_de_diagnostico` y `exactitud_del_diagnostico` (RF-125;
    T59): la etiqueta de «Sin proyecto», «Cargas nuevas» y «Con proyecto» es la de `pide.diagnosticar` sobre el flujo de
    ese caso, con la exactitud por causa.
  - `recompensa_por_criterio_pide` (RF-126; T60): las obras de «Con proyecto» se ordenan con `pide_economia.priorizar`
    junto con las de la escalera; la elegida por la norma vale 1, otra que cumple su puntaje frente a ella (con aviso si
    queda sobredimensionada), y una que no cumple o una ampliación con VAN privado negativo, −1 con su motivo.
  Falta: el corpus de redes (T57) y el entrenamiento con todo ello en Colab (T61). El arranque fuera de línea usa los
  episodios que `coordinacion_agentes` ya filtra con el escudo (RF-110).
- F5. HAPPO con lagrangiano y HASAC (arquitectura elegida en el párrafo que abre la sección del 2026-12-07 de la spec,
  la de RF-114 a RF-122; sin RF ni tarea propios todavía). **Planeado**: las obras pasan de
  MAPPO-GAT a HAPPO con lagrangiano PID y las transferencias de MASAC a HASAC, con el codificador GAT común. Se entrena
  en línea sobre el motor abierto en Colab H100 (113), nunca en la GPU local. Sobre qué se escriben está por decidir: la
  investigación los ponía sobre BenchMARL/TorchRL, que la RF-14 dejó fuera para MASAC mientras no admita la TorchRL del
  conversor.
- F6. Director LLM y acciones de operación (RF-117, RF-121; T51, T55). **Falta**: las tareas del catálogo del asistente
  (cargar TXT, MDB o VNR-GIS, leer los libros, convertir, calibrar, correr un estudio o un módulo) como acciones, pasadas
  por el mismo validador de órdenes; una tarea fuera del catálogo o rechazada no se ejecuta y su motivo entra en la
  observación. El director elige la tarea siguiente y la explica, nunca las obras; coordina con el RAG de las normas y
  el asistente; un plan inválido se corrige una vez y si no, sigue la secuencia determinista. Puerta: ≥ 99 % de planes
  válidos (T55). El arnés de hilos (RF-118; T52) va aquí: cada entorno en su hilo, su registro de episodios (acciones,
  observación, recompensa, reglas aplicadas, motor y versión), cancelación por fichero y retoma, sin tomar DIgSILENT ni
  la GPU fuera de turno.
- F7. Módulos PIDE, PIT y VAD (RF-120; T54). **Falta**: los agentes proponen las carteras del PIDE y del PIT y las
  opciones de diseño del VAD; las cifras las recalculan y comprueban los módulos normados existentes (072, 107, 108). El
  VNR solo recibe avisos, nunca costos.
- F8. Sombra y toma de control (RF-122; T56). **Falta**: una política pasa a control solo con valor presente no peor
  que la escalera, 0 violaciones tras el escudo, concordancia de «factible» con DIgSILENT de al menos el 95 % y
  generalización a un sistema no visto; hasta entonces trabaja en sombra (`masac_sombra.py`, T4) y su motivo queda
  registrado.

## Con qué entrena el MADRL (RF-123)

- Los cuatro sistemas eléctricos de la empresa de referencia (Pisco, Nasca, Ica y Chincha): el grafo del gemelo de cada
  proyecto calibrado, con su huella. Solo cuentan los episodios que el escudo admite: el 07-12 el cuadre de Nasca da
  los doce alimentadores dentro del 1 % y NA205, el de la central, por zonas (+0,15 % y +0,89 %; 091:RF-42 a RF-44,
  rama `fix/cuadre-0712`; la corrida con los trece en los estudios queda para la 091 T13), así que sus episodios pueden
  pasar la regla `episodio_que_cuadra` (RF-110).
- Las redes enteras de otras distribuidoras convertidas desde su paquete VNR-GIS oficial (spec 080), una fuente por
  empresa y sin mezclarlas; cada paquete lo descarga el operador desde la web viendo antes su tamaño. El 07-12 está en
  curso la descarga de los paquetes de 25 distribuidoras, cada una en su propio espacio.
- Las carteras de PIDE del catálogo de antecedentes (116) como demostraciones del coordinador (F4).
- Lo que sale a Colab va con seudónimos (113:RF-23). El examen separa sistemas no vistos, que es la puerta de
  generalización de F8.

## Hecho y pendiente (2026-12-07)

| Tarea | RF | Estado | Dónde |
| --- | --- | --- | --- |
| T47 | RF-108 a RF-113 | hecha | `dominio/reglas_conversor.py`, rama `feat/ia-control-0712` |
| T48 | RF-114 | código en curso (MASAC, solo tensiones por fase) | `masac_entorno.MotorAbiertoFases`, rama `feat/madrl-fases-0712`, sin commit |
| T49 | RF-115 | pendiente | |
| T50 | RF-116 | pendiente | |
| T51 | RF-117 | pendiente | |
| T52 | RF-118 | pendiente | |
| T53 | RF-119 | pendiente (depende de la 117 T5 a T9) | |
| T54 | RF-120 | pendiente | |
| T55 | RF-121 | pendiente | |
| T56 | RF-122 | pendiente | |
| T57 | RF-123 | pendiente (descarga VNR-GIS en curso) | |
| T58 | RF-124 | hecha | `adaptadores/madrl_pide.py`, rama `feat/ia-control-0712` |
| T59 | RF-125 | hecha | `adaptadores/madrl_pide.py`, rama `feat/ia-control-0712` |
| T60 | RF-126 | hecha | `adaptadores/madrl_pide.py`, rama `feat/ia-control-0712` |
| T61 | RF-123 a RF-126 | pendiente (Colab) | |

RF-108 a RF-126 y T47 a T61 están en el `spec.md` y el `tasks.md` de la rama `feat/ia-control-0712` (e1e6f8b4 y
fa30d25e); la parte de MASAC de la T48, en `feat/madrl-fases-0712`, sin commit. Ni esas ramas ni `fix/cuadre-0712`,
que trae el cuadre de Nasca citado arriba, están integradas en `main` a esta fecha. El estado de cada tarea manda en
ese `tasks.md`, y este plan se integra con `feat/ia-control-0712` o después de ella.

## Decisiones de la toma de control, con sus fuentes

- Director LLM que elige la tarea y no las obras: L2M2 (IJCAI 2025, DOI 10.24963/ijcai.2025/12) y CCMA (e-Energy 2025,
  DOI 10.1145/3679240.3734602). Por qué: un LLM no garantiza la norma; sí puede ordenar las tareas y explicarlas, y el
  validador de órdenes ya existe para comprobarlas.
- Agentes heterogéneos con restricciones: HAPPO y la familia HARL (JMLR 25(32), 2024), MACPO y MAPPO-Lagrangiano
  (arXiv 2110.02793; Artificial Intelligence 2023, 103905) y HASAC (ICLR 2024, arXiv 2306.10715). Por qué: los
  alimentadores, las SET y los sistemas no son iguales y la norma es una restricción, no un término más de la recompensa.
- Escudo determinista antes del aprendizaje: Safe MARL via shielding (AAMAS 2021, arXiv 2101.11196). Es F1.
- Estudios como restricciones y no como acciones: Lehna et al. (Energy and AI 2023, DOI 10.1016/j.egyai.2023.100276) y
  Liu y Wu (IEEE TSG 2021, DOI 10.1109/TSG.2021.3060027, MACSAC, el SAC multiagente con restricciones, con OpenDSS en la red IEEE de 37 nudos
  desequilibrada).
- Motor por fases en el bucle: Liu y Wu (arriba), Zhang et al. (IEEE TSG 2021, DOI 10.1109/TSG.2020.3010130) y Cao et
  al. (IEEE TSG 2021, DOI 10.1109/TSG.2021.3072251, MASAC en una red real de 342 nudos).
- Arranque fuera de línea antes del entrenamiento en línea: OMIGA (NeurIPS 2023, arXiv 2307.11620) y Cal-QL (NeurIPS
  2023, arXiv 2303.05479).
- Recompensa multiobjetivo y Pareto: Hayes et al. (AAMAS journal 36, 2022, DOI 10.1007/s10458-022-09552-y).
- Las referencias que son preprints o talleres (MOMAland, SMALL, gridfm-datakit) orientan, no deciden.

## El agente de operación (RF-177 a RF-186)

- Dominio: `dominio/operacion_conversor.py` (tareas, causas y correcciones; las dependencias salen de
  `contratos_modulos.MODULOS` y los fallos de la red de `dec_pomdp_conversor.FALLOS`). Simulador:
  `adaptadores/operacion_entorno.py`, sobre `acciones_conversor.AccionesConversor`. Política, examen y propuesta:
  `adaptadores/operacion_politica.py`. Orden: `tools/agente_operacion.py`.
- Los fallos se sortean con la misma probabilidad: el registro de la web tenía 8 fallos en 117 trabajos el 2026-12-30 y
  ninguno de un módulo del agente, así que no hay con qué estimar otra. Los pesos de la recompensa son decisiones de
  diseño y quedan en el manifiesto. Descartado aprender del registro sin simulador, por esos mismos números.
- Las dos reglas de referencia resuelven todos los encargos del simulador: lo que la política puede aportar es costo
  (correcciones y diagnósticos de menos), y su acierto fuera del simulador solo lo dirá el marcador de la web (RF-185).
- El actor y los críticos parten de lo que hacen las dos reglas (`calentamiento`) y la máscara del corrector solo deja lo
  que puede resolver ese fallo. Sin eso, tres semillas de 3000 episodios no pasaban la puerta: con la causa a la vista
  probaban correcciones ajenas y olvidaban los síntomas poco frecuentes (2026-12-30).
- Mientras explora, la mitad de cada lote son demostraciones, que se imitan solo donde el crítico las ve mejores
  (`parte_previas`, `peso_imitacion`). Sin eso el retorno se hundía en una de cada dos semillas. Las obras no lo usan.
- Confirmado con tres semillas que no se usaron para elegir el ajuste (21, 22 y 23), 3000 episodios en CPU: las tres pasan
  la puerta; en los 300 encargos reservados ganan en retorno 0,10 a 0,12 a la secuencia y 0,03 a 0,06 a diagnosticar antes.
- El arreglo de código (RF-186) usa `asistente/mejoras.py`: rama en su worktree, y ni fusiona ni sube.

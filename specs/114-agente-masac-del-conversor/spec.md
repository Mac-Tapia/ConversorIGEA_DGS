# Spec 114 — Agente MASAC que aprende a operar el conversor

Estado: aprobada (por el usuario el 2026-11-27: «sí, apruebo la spec 114 de MASAC»; 2026-12-08: RF-130 y RF-131, el retraso de las obras aprobadas medido en la supervisión del PIT, T64, y RF-132 a RF-134, los entrenamientos con todo su paquete, T65; 2026-12-09: RF-135 a RF-137, la disposición de las
acciones con su huella, T66, y RF-138 a RF-140, el agente promovido en la escalera, T67; RF-141, la reproducción del PIT aprobado, T41; RF-142 a RF-147, los agentes en el flujo del PIT año a año, T68 a T70) · Fecha: 2026-11-26 · Origen: órdenes del usuario del 2026-11-26 («el MADRL debería expandirse y ser
MASAC»; «debería aprender a controlar el conversor, el RAG, los modelos, los algoritmos, DIgSILENT y el motor abierto»;
«debería aprender a hacer todos los estudios, todos los módulos»; «Dec-POMDP, CTDE, MARLlib»; «hay más de 20 empresas
distribuidoras con dataset en los archivos VNR»). Amplía la 074 (piloto MADRL en obras), que pasa a ser su fase 1.

## Contexto y objetivo

Un sistema multiagente que aprende, de las corridas reales y de miles de escenarios, a tomar las decisiones del
conversor: qué módulo y qué estudio toca, qué motor (oráculo, motor abierto, DIgSILENT), qué algoritmo y con qué
parámetros, qué consultar al RAG y las decisiones eléctricas (bancos, taps, transferencias, obras, calibración). El
asistente (LLM, 070) sigue siendo la interfaz; el agente propone y, solo donde lo haya demostrado, actúa.

## Requisitos funcionales (EARS)

- RF-1: EL SISTEMA formulará cada tarea como un Dec-POMDP con agentes en tres niveles de la red, como pidió el usuario
  el 2026-11-26 (el usuario pidió agentes de alimentador, de SET y de sistema eléctrico): uno por alimentador, uno por
  SET que coordina sus alimentadores y uno por sistema eléctrico que coordina sus SET, sus líneas de 60 kV y sus
  centrales; por encima, el director y uno por módulo. Cada agente tendrá su observación parcial, acciones continuas y
  discretas, y la recompensa será conjunta.
- RF-2: EL SISTEMA entrenará con CTDE: un crítico central por nivel (alimentador, SET, sistema) que ve el estado global al
  entrenar y actores locales que deciden solo con su observación; el agente de un nivel recibe del superior su consigna
  (límites de transferencia, tensión en barra) y le devuelve su estado.
- RF-13: EL SISTEMA formará los agentes desde la estructura de la propia fuente (055): un sistema con N SET y M
  alimentadores tendrá un agente de sistema, N de SET y M de alimentador, sin tamaños fijos (la red tiene 10, 50 o 200
  alimentadores).
- RF-3: EL SISTEMA usará MASAC (Soft Actor-Critic multiagente) como algoritmo principal, con BenchMARL sobre TorchRL; y
  podrá comparar en los mismos entornos con MAPPO y MADDPG de MARLlib en un entorno aparte (Python 3.9), sin que MARLlib
  entre en el `.venv` del conversor (Python 3.12).
- RF-4: EL SISTEMA ofrecerá cada módulo como entorno PettingZoo (`ParallelEnv`) cuyos pasos se evalúan con el oráculo
  PINN y el motor abierto; DIgSILENT quedará fuera del bucle de entrenamiento y solo confirmará propuestas finales.
- RF-5: EL SISTEMA construirá los escenarios desde los paquetes VNR-GIS públicos de las distribuidoras (080), cada red en
  su entorno sin mezclar fuentes ni empresas, con demanda generada desde las curvas medidas propias como patrón
  (crecimientos y cargas nuevas sorteados), y validará con los datos medidos reales.
- RF-6: EL SISTEMA aprenderá por currículo de módulos (fase 1 obras, luego calibración, cargas nuevas y factibilidad,
  estudios, modelos, RAG y por último el director), primero fuera de línea con las corridas registradas de la web.
- RF-7: MIENTRAS un módulo no haya pasado sus puertas, EL SISTEMA solo lo usará en modo sombra: propone junto a la regla
  actual, sin aplicar, y mide quién acierta.
- RF-8: CUANDO un módulo del agente iguale o mejore al método actual en los mismos casos (obras: NSGA-II con el oráculo) y
  DIgSILENT confirme su propuesta, EL SISTEMA podrá dejarlo actuar en ese módulo.
- RF-9: EL SISTEMA nunca dejará que el agente borre ni pise trabajo del operador; escribir en DIgSILENT solo en
  variaciones o proyectos de prueba, o en uno real con la confirmación del operador.
- RF-10: La recompensa incluirá: resultado válido (calibración, convergencia, norma CNE en máxima y valle), pérdidas,
  costo de obra, tiempo y uso de DIgSILENT, y una penalización fuerte por toda acción que el operador deshaga.
- RF-11: EL SISTEMA registrará cada decisión del agente con su observación, su acción, su recompensa y quién la
  confirmó, como experiencia para el siguiente entrenamiento.
- RF-12: EL SISTEMA entrenará por el circuito de la 113 (Colab, candidatos y puertas locales) y activará cada política con
  el gobierno de modelos (043), con vuelta atrás.

Añadido el 2026-11-27, al implementar la primera tanda (T1, T3 y T4), por lo que la spec no definía:

- RF-14: MIENTRAS BenchMARL no admita la versión de TorchRL que necesita el PyTorch del conversor, EL SISTEMA entrenará
  MASAC con su propia implementación en PyTorch, con la formulación de BenchMARL (SAC discreto con temperatura
  automática, actor compartido por nivel y crítico central por nivel), y cada modelo guardado lo dirá. (El 2026-11-27,
  BenchMARL 1.5.2, la última publicada, fija `torchrl<0.12`; esa TorchRL fija `tensordict<0.12` y no convive con la
  0.14 que pide torch 2.14.1, y con la 0.14 BenchMARL no importa porque falta `SyncDataCollector`.)
- RF-15: DONDE PettingZoo no esté instalado, EL SISTEMA ofrecerá el entorno con la misma API de `ParallelEnv` y los
  mismos espacios, para que proponer y probar no dependan de las bibliotecas del entrenamiento.
- RF-16: SI la fuente no trae la estructura de un alimentador, ENTONCES EL SISTEMA deducirá su SET de la red (las
  barras entre la fuente y su cabecera, unidas sin líneas) y su sistema eléctrico de la fuente que lo alimenta.
- RF-17: EL SISTEMA solo ofrecerá una transferencia en una maniobra abierta (interruptor o seccionador) entre dos
  alimentadores, abriendo a la vez otra maniobra cerrada del alimentador que cede, para que la red siga radial.
- RF-18: SI una toma no declara su paso y sus límites, o una fuente el paso de su consigna, ENTONCES EL SISTEMA no
  ofrecerá esa acción, sin suponerlos.
- Aclaración de RF-9: un elemento que el operador cambió (marcado como suyo en la red, o en la lista de protegidos)
  no se ofrece al agente como acción.
- RF-19: MIENTRAS un módulo esté en modo sombra, EL SISTEMA dará por acertada la propuesta que deja la red en norma en máxima y en valle; entre
  dos que lo hagan, la de menor costo; y a igual costo, la de menos pérdidas.
- RF-20: SI un agente recibe una acción fuera de su máscara, ENTONCES EL SISTEMA la tomará como «no hacer nada» y lo
  dirá en la información del paso.

Añadido el 2026-11-27, con la parte web de la T4 (orden del usuario: «haz también la parte web de MASAC»):

- RF-21: SI al pedir una propuesta desde la web no hay ninguna política guardada, o la guardada es de otros huecos de
  acción, ENTONCES EL SISTEMA entrenará una en CPU con la red del proyecto antes de proponer, y lo dirá en el trabajo.
- RF-22: CUANDO el operador confirme o deshaga una propuesta desde la web, EL SISTEMA lo anotará en el registro de
  experiencia, sin aplicar nada en DIgSILENT.
- RF-23: SI una propuesta ya está confirmada o deshecha, ENTONCES EL SISTEMA no la dejará decidir otra vez.

Añadido el 2026-11-28, con el entrenamiento por Colab (113:RF-58, RF-63; orden del usuario: «el entrenamiento tiene
que ser uno solo completo»):

- RF-24: EL SISTEMA entrenará la política MASAC de obras desde un grafo y sus parámetros guardados en ficheros, con su
  semilla, y dejará la política y su manifiesto en una carpeta de salida sin ponerla en uso.
- RF-25: DONDE se pida CUDA para entrenar MASAC, EL SISTEMA entrenará sus redes en la GPU con el turno común (043:RF-6),
  y SI no hay CUDA, ENTONCES lo dirá y no entrenará en la CPU; la política guardada se seguirá abriendo en la CPU.
- RF-26: CUANDO se examine una política MASAC traída de Colab, EL SISTEMA la medirá en sombra sobre la red del proyecto
  con sus nombres reales frente a la escalera y frente a NSGA-II, con la regla de RF-19 y sin anotar experiencia.
- RF-27: SI esa política iguala o mejora a la escalera y a NSGA-II, ENTONCES EL SISTEMA la dejará como la política del
  modo sombra de la web, de forma atómica y conservando la anterior; si no, dirá contra cuál pierde y por qué, y nada
  cambiará. Seguirá en sombra: actuar pide además la confirmación de DIgSILENT (RF-8).
- RF-28: CUANDO arme los parámetros de una red (modo sombra y paquete de Colab), EL SISTEMA medirá su factor de valle
  con la medición de cabecera de sus alimentadores, por el valle de la 073 frente a la máxima del mismo año, y SI no se
  puede medir, ENTONCES el agente verá solo la máxima y se dirá por qué. El 2026-11-29 el paquete salió sin valle.
- RF-29: EL SISTEMA tomará el costo del banco y del km de terna de los mismos sitios que la escalera (los costos del
  perfil y los oficiales de Osinergmin), con la maniobra y las pérdidas en sus mismos pesos en bancos; sin costo de
  terna no se ofrecerán ternas y se dirá.
- RF-30: CUANDO entrene, EL SISTEMA evaluará la política sin azar cada tanto y guardará la mejor (en norma, con menos
  obras y más retorno), no la del último episodio.
- RF-31: LA orden de entrenar admitirá cada hiperparámetro de MASAC, y con GPU grande llevará los de referencia de SAC,
  cada uno con su fuente: γ 0,99, tasas 3e-4, redes 2×256, lote 256, τ 0,005 y memoria de 10⁶ (Haarnoja et al., 2018;
  Christodoulou, 2019), entropía objetivo 0,2 y recorte del gradiente en 5 (BenchMARL). En la red de juguete de 12
  barras dejaron la red en norma en 3 de 3 semillas, frente a 1 de 3 con los anteriores (2026-11-29).
- RF-32: SI pasan las evaluaciones de su paciencia sin mejorar, ENTONCES EL SISTEMA parará el entrenamiento y se quedará
  con la mejor; los episodios son un techo. Orden del usuario del 2026-11-29.
- RF-33: EL nivel de alimentador de la fase 1 tendrá las obras, los escenarios y la separación de la 074 (RF-23 a
  RF-26): un solo proyecto de una sola fuente, sus alimentadores apartados para la puerta, todas las obras de la escalera
  de la 042 y los escenarios del PIDE y de las cargas nuevas ordenados por escalón. El 2026-12-01 el paquete de Pisco
  (VNR-GIS) entrenaba sus alimentadores solo con bancos y ternas, sobre una red que un banco deja en norma (usuario:
  «debería entrenarse con la escalera de obras»).

### Por qué no aprendió en Pisco y lo que se toma de los autores (usuario, 2026-12-01)

El 2026-12-01 las tres semillas de Pisco (VNR-GIS) quedaron fuera de norma (16 000, 465 831 y 16 000). La auditoría lo
reprodujo con los mismos datos: el entorno exige norma en máxima y en valle, un alimentador parte con sobretensión en
valle (2,95 p.u. sumados) y ninguna acción ofrecida la baja (los bancos la suben, la terna no la toca); con un banco en
el alimentador con subtensión el retorno es −1 915 y fuera de norma, y con los dos bancos que aprendió, −3 248, el de
Colab. Sin el valle, ese banco deja la red en norma. El usuario: «¿por qué no aprende MASAC? Debe haber algo: tal vez
el dataset no está completo, las observaciones no están bien definidas, las acciones, los agentes…»; «toma los
ajustes y campañas del entrenamiento del autor de MASAC»; «usa el artículo más actualizado como referencia y adécualo
a este proyecto»; «busca dónde podemos usar el control en este conversor».

Referencias (leídas el 2026-12-01):
- Implementación y campaña: BenchMARL (Bettini et al., Meta, MIT), `benchmarl/conf/algorithm/masac.yaml`,
  `conf/experiment/base_experiment.yaml`, `conf/model/layers/mlp.yaml` y `fine_tuned/vmas/conf/config.yaml`.
- Algoritmo más reciente: AC-MASAC, Liu, Dai, Zhang, Yin y Li, arXiv:2602.11735 (12-02-2026): atención en actor y
  crítico con máscara de agentes ausentes y currículo por etapas que se pasan por un criterio de competencia.
- Dominio: Xiong et al. (2025), Energy Conversion and Economics, doi:10.1049/enc2.70026: la red partida en subredes,
  un agente por subred, actor local y crítico global compartido, para el control de tensión. Pendiente de leer
  entero (la descarga automática da 403).

- RF-34: ANTES de preparar un paquete de obras para Colab (MASAC o el de la 074), EL SISTEMA medirá la red con la
  misma vara que el entorno (máxima y, si el entorno lo exige, valle) con la escalera y con NSGA-II sobre las mismas
  acciones, y SI ninguno de los dos llega a norma, ENTONCES no preparará el paquete y dirá qué violación queda sin
  ninguna acción que la corrija (alimentador, máxima o valle, subtensión, sobretensión o sobrecarga).
- RF-35: EL SISTEMA ofrecerá a cada alimentador, entre sus acciones, retirar un banco fijo existente o hacerlo
  automático (que no actúe en valle, spec 073), con su costo del perfil; y su máscara solo habilitará las obras que
  corrigen la violación que tiene: bancos y ternas con subtensión o sobrecarga, retirar o automatizar un banco con
  sobretensión en valle. **Retirado el 2026-12-06 por RF-98 a RF-103**: el banco automático no es un escalón de la
  escalera del conversor; la máscara por violación sigue, con los escalones de RF-102.
- RF-36: EL SISTEMA no creará un agente de SET ni de sistema que no tenga ninguna acción posible en esa red (tomas sin
  paso ni rango, ninguna maniobra abierta, consigna sin paso), y lo dirá en el informe; en Pisco eran 18 de 39.
- RF-37: EL SISTEMA guardará como la mejor la política en norma de mayor retorno, y entre las que no llegan, la de
  menor violación y luego menor costo; y la paciencia contará solo las mejoras mayores que un mínimo declarado. (La
  clave anterior prefería, fuera de norma, la más barata: «no hacer nada» ganaba a un banco que corrige la máxima.)
- RF-38: EL SISTEMA empezará a actualizar cuando la memoria tenga al menos ``inicio`` transiciones (no el menor de
  ``inicio`` y el lote), y no guardará las transiciones de un agente que solo podía elegir «nada».
- RF-39: LA observación de cada alimentador llevará el costo de cada candidata sobre la escala de costos, el costo
  acumulado y sus violaciones relativas a las de su inicio, no las sumas sin normalizar.
- RF-40: CON GPU grande, EL SISTEMA entrenará con la campaña y los ajustes de BenchMARL para MASAC, cada uno con su
  fuente: tasa 5e-5, Adam con ε 1e-6, recorte del gradiente en 5, τ 0,005, 1 000 actualizaciones de lote 128 por
  cada 6 000 pasos recogidos, memoria de 10⁶, entornos en paralelo, evaluación determinista cada 120 000 pasos con 10
  episodios, capas 2×256 con Tanh, dos redes Q con crítico compartido y temperatura automática con peso 0,2 sobre el
  logaritmo de las acciones válidas y α inicial 1; la campaña se mide en pasos (3 000 000, techo) y para por paciencia.
- RF-41: PARA que la campaña de pasos quepa, cada paso de un alimentador se medirá con el flujo de su subred con el
  camino a la fuente (como NSGA-II, 074:RF-12), y el sistema entero solo al terminar el episodio.
- RF-42: EL SISTEMA entrenará por currículo de etapas a la manera de AC-MASAC: las etapas son los escalones de la
  escalera (074:RF-26), se pasa de una a la siguiente cuando, en una ventana de 15 evaluaciones, la tasa de éxito
  (en norma) es al menos 0,9 y el coeficiente de variación del retorno no pasa de 0,3, y los actores se conservan al
  pasar de etapa.
- RF-43: EL actor y el crítico de cada nivel atenderán a los demás agentes de su nivel con atención multicabeza
  (4 cabezas, 128 de dimensión, como AC-MASAC) y una máscara para los agentes que no existen en esa red, de modo que
  la misma política sirva para 10, 50 o 200 alimentadores.

### Dónde se usa el control en el conversor (usuario, 2026-12-01)

Los artículos de MASAC en redes de distribución resuelven el control de tensión en operación (bancos conmutables,
tomas y consignas hora a hora), no la planificación de obras. En el conversor ese control ya tiene sitio:

- RF-44: EL SISTEMA ofrecerá el agente de control, en sombra (RF-7), en estos módulos, cada uno con su puerta frente al
  método actual: (a) la conmutación horaria de los bancos existentes y nuevos entre máxima y valle (073), frente a la
  regla de bancos limitados por valle; (b) las tomas de los transformadores de SET y las consignas de barra en la
  calibración (014, 025, 101), frente a lo que fija hoy la calibración; (c) las transferencias de carga por maniobras
  (098), frente a la escalera; y (d) el perfil de tensión de las 24 horas del día de máxima en «Sin proyecto» y «Con
  proyecto» (094), con pérdidas y violaciones por hora. Cada módulo entra cuando su entorno pase la factibilidad de
  RF-34 con sus propias acciones.

### Aprender de cada corrida y cooperar con los demás modelos (usuario, 2026-12-02)

«Lo que quiero es que vayan entrenando los MADRL al entrar en operación, de aprender cada vez más»; «MASAC y MAPPO deben
coordinar y cooperar con el LLM, el PINN y otros modelos de inteligencia artificial, así como con los modelos de
pronóstico». La escalera de obras se llevó 41 de los 56 min de DIgSILENT en Chincha (2026-12-02).

- RF-45: CUANDO una corrida de la web termina las obras de un alimentador, EL SISTEMA guardará un episodio con el estado
  de su red (grafo, demanda calibrada, pronóstico por año), las variantes que midió DIgSILENT con su resultado, la
  elegida con sus años y su costo, y las correcciones del operador, con la procedencia de la 050 (RF-2); es la etiqueta
  verificada con que aprenden MASAC y MAPPO-GAT (074), de todas las distribuidoras y fuentes por separado.
- RF-46: EL SISTEMA usará la política de obras, en sombra (RF-7) y después con su puerta, para ordenar las variantes de la
  escalera de cada alimentador: DIgSILENT confirma primero las que la política da por solución; la escalera (042:RF-135)
  sigue siendo la que decide y la referencia de la puerta, que mide cuántas variantes y minutos de DIgSILENT se ahorran
  sin cambiar la obra elegida.
- RF-47: LA observación de MASAC y de MAPPO-GAT llevará la demanda de cada año del periodo del modelo de pronóstico
  aceptado (089, 031), con su intervalo, y el crecimiento de los clientes fijos de cada alimentador (105); los escenarios
  de entrenamiento se sortearán de ese pronóstico y de su crecimiento (cambia RF-5 para las redes con demanda medida).
- RF-48: CADA paso del entorno se medirá con el oráculo físico del gemelo (PINN e híbrido de la 045, 082) cuando su puerta
  esté aprobada para esa red, con el flujo de la subred (RF-41) como respaldo, y lo que el oráculo da por bueno lo
  confirma DIgSILENT antes de aplicarse; las discrepancias entre el oráculo y DIgSILENT vuelven al PINN como datos (050).
- RF-49: EL asistente (LLM, 047, 070) explicará cada propuesta del agente con lo que la confirmó (valores del crítico,
  alternativas, oráculo y DIgSILENT), traducirá las órdenes del operador a la tarea del agente y registrará sus
  correcciones como episodios (RF-45); el LLM no decide obras ni sustituye una etiqueta física (050:RF-3).
- RF-50: EL director (T8) coordinará los agentes y los modelos como un equipo: el pronóstico da la demanda, el oráculo
  la mide, el agente propone, DIgSILENT confirma y el asistente lo explica; cada aporte quedará registrado por versión
  (050:RF-5) y una propuesta conjunta solo se publica con las puertas de cada modelo y la conjunta (050:RF-7).
- RF-51: EL SISTEMA ofrecerá al agente, con su puerta frente al método actual y en sombra, estas tareas además de las de
  RF-44, por orden: (a) las transferencias entre alimentadores de un sistema con las fallas del histórico (012) como
  escenarios N-1; (b) el crecimiento de los clientes fijos como generador de escenarios (con RF-47); (c) la detección de
  cambios de perfil entre alimentadores, como observación del agente de SET (una caída en uno y una subida en otro al
  mismo tiempo: una transferencia no declarada, 098); (d) el control horario de bancos, tomas y transferencias por
  perfil (RF-44 a, b, d); y (e) la reposición tras una falla, con su propia ampliación cuando haya maniobras registradas.
  El deslastre de carga queda fuera mientras la red no tenga cargas controlables modeladas.
- RF-52: EL SISTEMA no entrenará ni publicará solo (071): un ciclo nuevo lo abre la 050 (RF-4) con los episodios nuevos,
  entrena en Colab (113), y el candidato pasa la puerta local frente a la escalera y NSGA-II en alimentadores apartados,
  sin olvidar lo aprendido (050:RF-6); si la pierde, se diagnostica y se mejora; si la gana, entra en sombra y después
  en uso, y DIgSILENT sigue siendo el juez de cada obra.

### Conexiones coordinadas y sincronizadas (usuario, 2026-12-03)

«Actualizar las conexiones de los MADRL, el LLM, los algoritmos avanzados, los modelos de pronóstico, el PINN y otros;
deben estar coordinados y bien sincronizados.» El mapa del 2026-12-03 encontró que cada uno leía su versión por su
lado: el modo sombra abría la política de su propia carpeta sin huella, medía siempre con el motor abierto aunque
hubiera un PINN publicado en el conjunto de la 050, no veía la proyección aceptada (031) que usa la escalera ni el
crecimiento de los fijos (105), la proyección vigente podía haberse emitido con un ganador de pronóstico distinto del
que publica hoy el ciclo común, y ninguna propuesta decía con qué versiones se hizo.

- RF-53: EL SISTEMA dará a cada propuesta, episodio y examen de los agentes (MASAC y MAPPO-GAT) un contrato de versiones
  con el pronóstico, el crecimiento de los fijos, el oráculo que midió los pasos, la política, la regla con que se compara
  y el asistente que la explica, cada uno con su versión, su huella SHA-256 y de dónde se leyó.
- RF-54: SI dos aportes de una misma propuesta citan versiones distintas de una misma familia, o la proyección vigente se
  emitió con un ganador de pronóstico distinto del que publica el ciclo común (050), ENTONCES EL SISTEMA no la dará por
  publicable y dirá cuáles.
- Aclaración de RF-47: en MAPPO-GAT (074) el pronóstico entra por los rasgos P y Q de cada barra del grafo del año
  sorteado, sin cambiar la forma de su observación; en MASAC, por un tramo añadido a la observación del alimentador. Una
  política entrenada sin ese tramo sigue valiendo en sombra sin él, y se dice que no ve el pronóstico.
- Aclaración de RF-48: la puerta del PINN para una red es la del conjunto publicado (050) más su dominio: si la red queda
  fuera de lo que aprendió, el paso lo mide el flujo físico y se dice por qué. Mientras el flujo por subred (RF-41) siga
  abierto, el respaldo es el motor abierto de toda la red.

### Obras con MAPPO-GAT y MASAC para las transferencias (usuario, 2026-12-03)

En Colab, en la red de Pisco, MASAC dejó la red en norma en 0 de 3 semillas, con la curva casi plana (corridas
bdb72a42 y b3f3d3aa), y MAPPO-GAT (074) en 3 de 3 en b3f3d3aa, con un banco, como la escalera. La auditoría de las
corridas dio las causas en MASAC: acciones discretas y combinatorias, una recompensa escasa en los miles sin escalar,
39 agentes con recompensa común y un crítico que no ve las acciones de los demás, los multiplicadores de Lagrange fuera
del estado y ningún `metricas.csv`. El usuario: «has el cambio a MAPPO» para las obras; «MASAC podría hacer estudios
eléctricos en 2 o 3 alimentadores, transferencias de carga en dos alimentadores o sistemas eléctricos por SET».

- RF-55: EL SISTEMA propondrá las obras de la escalera en sombra con la política MAPPO-GAT lagrangiana de la 074, obra a
  obra, cada una con la probabilidad del actor, el valor del crítico y la siguiente opción, medida con la vara de RF-19
  frente a la regla actual y anotada en el registro de experiencia (RF-11) igual que la de MASAC.
- RF-56: EL SISTEMA preentrenará la política MAPPO-GAT por imitación de las obras que eligió la escalera en los
  episodios de RF-45 verificados por DIgSILENT (etiqueta del motor nativo, 050:RF-2), con los bancos antes que la terna,
  y la afinará después con PPO; las obras que no tienen acción en el entorno (regulador, sección, SET nueva) y los
  episodios sin la medida de DIgSILENT no se imitan y se dicen.
- RF-57: SI al pedir una propuesta de obras desde la web no hay una política MAPPO-GAT instalada, o la instalada es de
  otra observación, ENTONCES EL SISTEMA lo dirá antes de encolar, no entrenará en la web y no usará MASAC en su lugar
  (cambia RF-21 para las obras).
- RF-58: CUANDO una política MAPPO-GAT pase la puerta de la 074 (RF-6, RF-13) y se pida, EL SISTEMA la dejará como la
  política de obras del modo sombra de la web, de forma atómica y conservando la anterior (cambia RF-27 para las obras:
  la MASAC que pasa su puerta queda en la carpeta pedida, para comparar).
- RF-59: EL SISTEMA ofrecerá MASAC para los estudios de 2 o 3 alimentadores y las transferencias de carga entre
  alimentadores de un sistema o entre sistemas eléctricos por su SET, como entorno `ParallelEnv` sobre la red de esos
  alimentadores con su camino a la fuente, sin DIgSILENT en el bucle (RF-4).
- RF-60: LOS agentes de ese entorno serán los alimentadores, su SET y quien coordina las SET (su sistema, o uno común si
  son de sistemas distintos), y sus acciones las transferencias de RF-17; dos transferencias no compartirán maniobra,
  porque la segunda dejaría una parte de la red sin fuente.
- RF-61: SI se piden menos de 2 o más de 3 alimentadores, uno que la red no tiene o unos sin ninguna transferencia
  posible entre ellos, ENTONCES EL SISTEMA no formará el entorno y dirá qué falta.
- RF-62: EL SISTEMA medirá MASAC en ese entorno frente a la mejor combinación de transferencias, recorridas todas con la
  vara de RF-19 mientras no pasen de 256, y SI pasan, ENTONCES lo dirá en lugar de recortarlas.
- RF-63: MASAC aprenderá con la recompensa dividida por el presupuesto de obras de la red; la curva y las métricas
  guardarán también la del entorno.
- RF-64: EL estado del crítico de MASAC llevará los multiplicadores de Lagrange sobre su tope (074:RF-32), y SI una
  política guardada se entrenó sin ellos, ENTONCES no propondrá y se pedirá entrenarla de nuevo.
- RF-65: LA memoria de MASAC será de 10⁵ transiciones (cambia el 10⁶ de RF-31 y RF-40): con 1 000 episodios de pocos
  pasos, una de 10⁶ no se llena y guarda hasta el final las de la política al azar del principio.
- RF-66: CADA entrenamiento de MASAC dejará, si se pide, un `metricas.csv` con una fila por episodio: retorno del entorno y
  escalado, en norma, transiciones, actualizaciones, pérdidas del crítico y del actor, α, entropía y multiplicadores.
- RF-67: EN un estudio de 2 o 3 alimentadores, EL SISTEMA podrá ofrecer además de las transferencias las obras y las
  tomas de esos alimentadores y su SET, con la misma vara y la misma referencia de la escalera.

### Cada modelo conoce la metodología de su entregable; el PIT hace las obras como distribución (2026-12-03)

Origen: órdenes del usuario del 2026-12-03: «el LLM, los MADRL, los algoritmos avanzados, PINN y otros deben conocer su
propia normativa y metodología de cálculo de VAD, PIDE, PIT, VNR y cómo se hace la selección de módulos en PIT»; «cómo
hace las obras en PIT debería ser como lo hace en distribución»; «el PIT solo trabaja con máximas demandas en las barras,
y los alimentadores están modelados en DIgSILENT como carga concentrada, y esto debe estar vinculado con el formato 100»;
«para el PIT debes revisar los PIT vigentes ya hechos … en esos modelos de DIgSILENT [.pfd] está modelado el sistema de
transmisión»; y, de los libros del expediente, «revisa qué obras hay por módulos … deberían ser proyectos vinculantes».
Los RF van aquí y no en las specs de los módulos que tocan (024, 045, 048, 087 y 107, cumplidas: una spec cumplida no
crece). La metodología del PIT de la propuesta del AD08 (págs. 100, 101 y 144) se cita en los RF que la usan.

- RF-68: EL SISTEMA dará en un solo punto (`dominio/metodologia_entregables.metodologia`) la metodología de cada
  entregable (PIT, PIDE, VAD, VNR y estudios): cada aspecto (tasa, vida útil, horizonte, criterio de selección, fuente de
  costos, COyM, tolerancias de tensión, cargabilidad, N-1) con su valor, su norma, su artículo, si obliga y su cita
  `normativa:<acto>#<clave>`, siguiendo las remisiones `mismas_que`, y su secuencia de cálculo.
- RF-69: SI la biblioteca no trae la regla de un aspecto o es ambigua, ENTONCES EL SISTEMA lo dará como hueco nombrado y
  nunca con un valor del código.
- RF-70: EL SISTEMA dará los límites de una red por su nivel de tensión según la biblioteca: la tolerancia de la NTCSE
  en todos los niveles (la de la NTCSER en MT y BT de un SER, y ninguna en AT y MAT de un SER), el factor de utilización
  en AT y MAT, y en N-1 la sobrecarga admitida solo donde la biblioteca la da (Área 15); la cargabilidad de MT, que la
  biblioteca no trae, será un hueco que da el perfil.
- RF-71: EL SISTEMA traducirá cada clase de obra (banco, sección, terna, regulador, traslado, compensación, transformador,
  SET nueva) a su módulo estándar del catálogo declarado en el perfil (`pit.modulos_obra` o `escalera.modulos_obra`), con
  solo los módulos que están en su tabla vigente, y la costeará con `costos_fuentes.valorar_obra`, el mismo cálculo de la
  inversión de una alternativa del PIT.
- RF-72: SI una obra es de una clase sin módulo en el catálogo vigente, ENTONCES EL SISTEMA la rechazará con su motivo y
  no la costeará con un valor suelto.
- RF-73: CUANDO los agentes de obras (MAPPO-GAT y MASAC) se planteen con el catálogo y la metodología, EL SISTEMA solo
  ofrecerá y aplicará obras de módulos del catálogo, juzgará con los límites de RF-70 y costeará cada obra con la
  inversión de su módulo y su COyM en valor presente a la tasa y el horizonte del entregable; lo que la norma no da se
  quedará del perfil y se avisará.
- RF-74: EL resultado y el episodio de un agente planteado así guardarán el entregable, los límites, los módulos y las
  citas con que se midió.
- RF-75: CUANDO el gemelo o el PINN juzguen una red con el registro normativo y su tensión, EL SISTEMA tomará los límites
  de RF-70 con sus citas; SI la biblioteca no da la tolerancia, ENTONCES seguirán los del perfil como hasta aquí.
- RF-76: LOS optimizadores (la escalera y los métodos avanzados) podrán tomar la tasa, la vida útil y los límites de la
  metodología del entregable (`modulos_estandar.parametros_con_la_norma`) en lugar de los del perfil, con aviso de lo que
  la norma no da.
- RF-77: EL asistente tendrá una herramienta (`corpus_normativo.metodologia_de`) que contesta la metodología de cada
  entregable con citas que la biblioteca verifica, y en el PIT cómo se seleccionan los módulos estándar.
- RF-78: EL PIT hará las obras con el mismo flujo que distribución (`adaptadores/pit/escalera.escalera_pit`): el
  diagnóstico del PIT con las obras vinculantes; de cada violación, su escalón con el módulo del catálogo (transformador
  en paralelo, terna en paralelo por km, compensación en la barra con su reactiva declarada; la SET nueva y lo que
  propongan el operador o MAPPO-GAT, como propuestas), acumulados en el orden de la metodología de la propuesta del AD08
  (pág. 144: capacidad de transformación, líneas, tensión, N-1); el oráculo podrá preseleccionar; cada candidata se
  medirá con el mismo diagnóstico en todos los años, se valorará con `alternativas.evaluar` y se elegirá con
  `escalera_optima.elegir` agrupando por problema, de modo que dentro de un grupo mande el mínimo costo total (5.9.3 de
  la RCD 217-2013) entre las que cumplen todos los años.
- RF-79: LAS obras vinculantes (las del PIT aprobado y las del operador) entrarán en la red desde su año antes de
  proponer nada y nunca se recompetirán; SI con ellas la red sigue fuera de norma, ENTONCES la escalera propondrá lo
  adicional.
- RF-80: LA elegida de la escalera del PIT quedará como lista para confirmar en DIgSILENT (proyecto, caso de cada año,
  vinculantes y altas con su módulo), que solo verifica (052:RF-5).
- RF-81: CADA escalera del PIT dejará su episodio en el almacén de los agentes con el tipo `obras_pit`, su procedencia
  (`simulado_abierto`, `simulado_nativo` o `pit_aprobado`) y su norma; la misma medida no se repetirá.
- RF-82: EL PIT modelará cada alimentador como una carga concentrada en la barra de carga de su SET, con la máxima del
  año del F-100 (el F-121, coincidente con el sistema, para el flujo; el F-120, no coincidente, para la cargabilidad de los
  transformadores: propuesta del AD08, pág. 101), y la Q con el factor de potencia de la norma (12.1.8.c), con la traza de
  cada carga al libro, la hoja, la fila y la columna del año.
- RF-83: EL diagnóstico, la escalera, el oráculo y la confirmación del PIT leerán la demanda que escribe el F-100: SI
  cambia una celda del formato, ENTONCES cambiarán la carga y el diagnóstico.
- RF-84: NINGUNA red de MT entrará en el flujo del PIT: las filas del diagnóstico serán las cargas del F-100, no la suma de
  alimentadores convertidos.
- RF-85: LA escalera del PIT no volverá a proponer en una instalación la obra de un escalón que el PIT aprobado ya tiene en
  ella, aunque el motor abierto no tenga sus altas.
- RF-86: EL SISTEMA leerá del F-300_400 de un expediente (su F-305) las obras del plan por alternativa: año, titular,
  código e instalación del elemento, tipo, módulo estándar, tensión, nivel, longitud, costo y fila, y las agrupará por año
  e instalación como vinculantes con su origen.
- RF-87: EL costo de cada obra del plan, con el catálogo de la hoja «RESUMEN MODULOS» de su libro (su resolución, página
  y fecha declaradas), coincidirá con el de su F-305.
- RF-88: EL modelo oficial de DIgSILENT de cada Área de Demanda (su `.pfd`) se registrará en las fuentes de la empresa del
  espacio con su huella y el periodo `pit:<periodo>:<área>`; el nuevo del mismo periodo y área pasará a vigente y el
  anterior se conservará.
- RF-89: EL SISTEMA repartirá los casos de estudio del modelo por año y escenario (`2026_D`, `2026_P` …, «RED INICIAL»), y
  un caso que no es de un año quedará aparte, sin adivinar su año.
- RF-90: PARA cada año con caso del escenario pedido, EL SISTEMA dará el plan de la sonda de DIgSILENT con la P y la Q de
  cada carga concentrada del F-100 y su traza; la sonda (`tools/pit_modelo_area_pf.py`) las pondrá en una copia del
  proyecto, correrá el flujo y restituirá el estado (064).

### El código abierto de la 114: subred, estudios de una red, escenarios y cambios de perfil (lote L14, 2026-12-05)

Orden del usuario del 2026-12-05: «avanza lo que se pueda en paralelo; hay que terminar todo esto y publicarlo». Lo que
quedaba de código en las tareas T2, T14, T18, T20 y T28. Los RF-68 a RF-90 son los de la norma
de los agentes, de arriba; estos siguen después.

- RF-91: EL SISTEMA dará los estudios de transferencia que admite una red: los pares de alimentadores con una maniobra
  abierta entre ellos (de un mismo sistema eléctrico o de dos por su SET), cada uno con la referencia exhaustiva de
  RF-62 o el motivo de RF-61, sin entrenar; de ahí salen los estudios de la T28. El 2026-12-05 el grafo del gemelo del
  sistema real de la T13 no tenía ninguna: sus 21 `ElmCoup` son las cabeceras y ninguna de sus 22 líneas abiertas une
  dos alimentadores.
- RF-92: CUANDO se entrene por subred (RF-41) y en un paso solo actúen alimentadores con obras, EL SISTEMA medirá cada
  uno con el flujo de su subred antes y después de su obra y sumará la diferencia a la última medida de la red entera;
  el paso con una toma, una consigna o una transferencia, y el final del episodio, se medirán con la red entera. La
  subred sola no basta: sin las cargas de los demás alimentadores de su SET, su barra queda más alta que en la red y una
  obra insuficiente parecería bastar. La sombra, las puertas y las referencias miden siempre la red entera. En la red
  sintética de tres alimentadores la medida por diferencia quedó a menos de 0,002 p.u. de la red entera.
- RF-93: EL SISTEMA formará el patrón de demanda de RF-5 desde las curvas de cabecera medidas propias: las tasas de
  crecimiento de la máxima entre años consecutivos de cada alimentador, el valle (cuantil 5 % frente a la máxima del
  mismo año) y su origen; SI ningún alimentador tiene dos años consecutivos, ENTONCES no lo formará y lo dirá.
- RF-94: CUANDO se entrene en una red sin demanda medida, EL SISTEMA sorteará en cada episodio un año del periodo, una
  tasa del patrón por alimentador y, si se piden con sus potencias y su factor de potencia, cargas nuevas en barras con
  demanda de cada alimentador; el escenario anotará el origen del patrón y no se aplicará a otra red que la suya.
- RF-95: CUANDO una red tenga también máximas anuales medidas, EL SISTEMA dirá qué parte de sus crecimientos medidos cae
  dentro del intervalo P05–P95 que genera el patrón, y SI el patrón sale de esas mismas curvas, ENTONCES dirá que no es
  una validación.
- RF-96: CUANDO un alimentador baje y otro de su misma SET suba casi lo mismo a la vez y para quedarse (un cambio de
  nivel, no una punta), EL SISTEMA lo dará como una transferencia no declarada con su instante y su potencia, y el
  agente de esa SET verá en su observación cuántas hubo y la mayor frente a la máxima del que cede (RF-51 c). Los
  umbrales los da quien llama; sin cambios de perfil, la observación es la de antes.
- RF-97: CUANDO el operador pide la propuesta del agente en sombra desde la web y el perfil de la empresa no da el
  tamaño del banco para la tensión de la red, EL SISTEMA le dejará escribirlo en la misma tarjeta, en lugar de un error
  que pide un dato sin dónde ponerlo. (Hueco hallado por la e2e F14 de la L7: `agente_sombra.py:221` lo pide y
  `agenteSombraPedir` no envía `banco_kvar`.)

### Los agentes de obras eligen los escalones de la escalera del conversor (usuario, 2026-12-06)

«La tensión no necesariamente se corrige con bancos; para eso está la escalera de bancos… el MADRL debe trabajar con el
conversor ya implementado». MAPPO-GAT (`madrl_obras.py`) y MASAC (`masac_entorno.py`) tenían sus propias acciones (banco,
terna y banco automático, RF-35), sus propios costos y la norma absoluta en valle: Pisco (CAB_CHI201, 2,95 p.u. de
sobretensión de valle al empezar) salía `factible: False` aunque la escalera no corrige ni pide corregir esa sobretensión
(073:RF-26 solo la avisa). Desde aquí los agentes eligen entre las obras de la escalera con sus reglas y sus costos.

- RF-98: EL SISTEMA dará a cada agente de alimentador, como acciones, las obras de los escalones de
  `escalera_optima.ESCALONES` en su orden, con las reglas de la escalera: bancos en las `PUNTOS_DE_BANCO` barras de su
  troncal que más reducen las pérdidas (042:RF-128), sección y terna por camino (063:RF-32) con los conductores aptos y su
  margen (042:RF-117, RF-140), regulador en los puntos de `puntos_de_regulador` de un camino de más de
  `regulador_min_km` con la unidad del catálogo que lleva su corriente (042:RF-47, RF-49, RF-71); las transferencias, de
  la SET y del sistema (RF-17). La máscara abrirá un escalón solo cuando el anterior con obras se probó, y no habrá otra
  acción (ni banco automático ni sus costos).
- RF-99: EL SISTEMA costeará cada escalón con la misma cadena que la escalera (`costos_de_alternativas`: libro CAPEX
  vigente con la escala del perfil, oficiales de `escalera.costos_osinergmin`, `escalera.costos_unitarios` y lo que la
  escalera deduce o toma de referencia, por confirmar), con su origen; Y SI un escalón no tiene costo, conductores,
  unidad o datos en el grafo, ENTONCES no lo ofrecerá y dirá por qué (el cambio de nivel, siempre: pide la lectura de
  DIgSILENT, `escalera_optima._escalon_nivel`).
- RF-100: EL SISTEMA pondrá en cada banco el módulo de la tensión de su alimentador (`calibracion.bancos_kvar_por_tension`,
  073:RF-17), los módulos de un alimentador en una sola barra y hasta `escalera.modulos_max`; Y CUANDO un módulo más
  empeore el valle de su zona o no mejore su barra peor en máxima (073:RF-19, RF-20; 098:RF-41), ENTONCES lo quitará,
  fijará ahí el tope de esa barra y cerrará sus bancos. Toda variante se medirá en máxima y, con factor de valle, en
  valle.
- RF-101: EL SISTEMA juzgará la red con la vara de la escalera (`cumple` y `cumple_en_valle`): en máxima, la subtensión y
  la sobrecarga contra la norma, y la sobretensión que ya había solo si sube más que `escalera.tolerancia_pu`; en valle,
  nada peor que al empezar (con `tolerancia_pu` y `tolerancia_carga_pct`). La sobretensión de partida que ninguna obra
  empeora se avisará en la factibilidad, sin bloquear.
- RF-102: EL SISTEMA dará una violación por «sin acción» (RF-34) solo si ningún escalón de la escalera que la corrige
  (subtensión: todos; sobrecarga: sección, terna, transferencia y nivel) tiene obra para ese alimentador, con el motivo de
  cada escalón que falta.
- RF-103: EL SISTEMA guardará con cada política de obras (MASAC y MAPPO-GAT) la versión de su contrato de acciones y
  observación (`madrl_obras.CONTRATO_ACCIONES`), Y SI una política guardada trae otra o ninguna, ENTONCES la puerta, el
  examen y la web la rechazarán con un mensaje que pide volver a entrenarla.

### La política MAPPO-GAT ve el escalón y las magnitudes de cada obra (2026-12-06)

Con los escalones de RF-98, `madrl_politica.observacion_grafo` seguía marcando cada obra con 0 si era banco y 1 si era
cualquier otra cosa: una sección y una terna que acaban en el mismo tramo llegaban al actor con el mismo logit, y la
política no veía los Mvar del banco, el largo, la capacidad nueva ni el costo. MASAC no comparte esta observación: cada
escalón tiene sus huecos fijos en su actor y cada hueco lleva su costo (RF-39, RF-98).

- RF-104: EL SISTEMA dará en la observación de MAPPO-GAT el escalón de cada obra en one-hot, con un tipo por escalón de
  `escalera_optima.ESCALONES` en su orden (`madrl_politica.TIPOS_OBRA`), aunque la red no los ofrezca todos; Y SI una
  obra trae un tipo que la escalera no tiene, ENTONCES la rechazará con su nombre.
- RF-105: EL SISTEMA dará con cada obra sus magnitudes (`MAGNITUDES_OBRA`): el costo en módulos de banco y los km y los
  tramos de una obra de línea, en logaritmo; los Mvar del módulo de banco; la capacidad nueva (logaritmo de la del
  conductor de la sección sobre la de sus tramos en la red de partida, log 2 la terna); y los módulos ya puestos en su
  barra sobre `max_bancos`. Saldrán de la obra y de la red de partida, nunca del flujo tras aplicarla ni del resultado
  del episodio.
- RF-106: EL SISTEMA dará al actor de cada obra el one-hot, si ya se hizo, sus magnitudes y los multiplicadores
  (`RASGOS_OBRA`), con la máscara de siempre, en el PPO, la imitación de la escalera (RF-56) y la sombra (RF-55).
- RF-107: EL SISTEMA guardará con la política la versión de su observación (`gatv2-escalera-v3`), sus tipos y sus
  magnitudes, Y SI una política guardada trae otra versión (la `gatv2-lagrange-v2` del 0/1) u otros tipos o
  magnitudes, ENTONCES no la cargará y dirá cuál trae y cuál pide, con un mensaje que pide volver a entrenarla; su
  manifiesto se seguirá leyendo. El contrato de acciones (RF-103, `escalera-v1`) no cambia: las acciones son las mismas
  y las políticas MASAC no se reentrenan por esto.

### Las reglas del conversor, también en los agentes (2026-12-07)

Usuario (2026-12-07): «el conversor aplicará las lecciones aprendidas, la mejora continua; esto mismo debe ser aplicado
para el entrenamiento de MADRL, ya que tomará el control». Hasta entonces los agentes no conocían la recalibración sin
cambios físicos (101:RF-21), el bloque sin rehacer obras (042:RF-152), el cuadre (091:RF-39, RF-42, RF-43) ni el
diagnóstico (091:RF-40); MAPPO-GAT ofrecía obras sobre lo que puso el operador, MASAC trataba un fusible como maniobra y
la versión de sus reglas era un texto fijo.

- RF-108: EL SISTEMA tendrá las reglas del conversor que gobiernan a los agentes en un solo registro de dominio
  (`dominio/reglas_conversor.REGLAS`), cada una con su id, el RF que la pide y su ámbito (modo, máscara, episodio o
  maniobra); la escalera, MAPPO-GAT, MASAC y el empaquetado de Colab las leerán de allí, Y SI una regla del registro no
  tiene prueba que la cite por su id, ENTONCES la suite fallará.
- RF-109: EL SISTEMA dará a cada alimentador de un entorno de agentes su modo de trabajo (`MODOS`: calibración,
  recalibración, bloque con obras, desde cero), Y SI el modo es recalibración (sin «Partir de los transformadores del
  archivo») o bloque con obras ya hechas, ENTONCES su máscara solo dejará «no hacer nada», como la calibración del
  conversor (`ajuste_cabecera_pf.sin_cambios_fisicos`, que decide con el mismo registro).
- RF-110: EL SISTEMA no usará para entrenar (ni lo empaquetará para Colab) un episodio cuya cabecera no cuadra, un «Con
  proyecto» sin diagnóstico de la norma ni una obra física hecha en una recalibración, y contará los descartados aparte
  (`descartados_por_reglas`).
- RF-111: EL SISTEMA solo ofrecerá como maniobra de transferencia un acoplador que no sea fusible (por su `uso` o
  `aUsage`); uno sin uso declarado se admitirá diciendo que no consta.
- RF-112: EL SISTEMA no ofrecerá a MAPPO-GAT ninguna obra cuyo elemento o tramos puso o cambió el operador (`operador`
  en el grafo, o pedidos), y dirá en sus motivos cuántas quitó.
- RF-113: EL SISTEMA dará como versión de la regla con que se compara en sombra la huella del registro de RF-108, de modo
  que cambie al cambiar cualquier regla.

### El MADRL toma el control del conversor (2026-12-07)

Usuario (2026-12-07): «el MADRL debe aprender a controlar, a ejecutar códigos, a ordenar al equipo de modelos»; «debe dar
soluciones con obras de corto y largo plazo, multiobjetivo, conocer el CAPEX, el SICODI, coordinar con el RAG y el
asistente»; «tienen que ser los MADRL los que hagan los módulos de PIDE, VAD, VNR, PIT y todos los estudios eléctricos»;
«operar el motor implementado OPEN SOURCE»; «debe trabajar con sistemas en conjunto, empresas; debe ser poderoso, fuerte»;
«debe aprender a usar y cargar los archivos de entrada como los TXT, MDB, VNR-GIS, leer todos los archivos de libros que
se cargan; haz los hilos, implementa el harness engineering para los MADRL». Arquitectura elegida (fuentes revisadas):
un director LLM sobre agentes jerárquicos heterogéneos con restricciones (HAPPO con lagrangiano y HASAC), un coordinador
por SET o área de demanda, el escudo de RF-108, arranque fuera de línea con las corridas reales y entrenamiento en línea
sobre el motor abierto en Colab; la IA decide y lo normado calcula.

- RF-114: EL SISTEMA dará a los agentes un evaluador por fases sobre el motor abierto (`flujo_fases.resolver_red`,
  082:RF-21) y una observación con la tensión y la carga de cada fase, Y SI el motor por fases no está instalado,
  ENTONCES lo dirá y usará el equilibrado marcándolo en la observación.
- RF-115: EL SISTEMA formará el entorno de agentes con cualquier número de alimentadores, SET, sistemas eléctricos y
  empresas a la vez (un agente por alimentador, un coordinador por SET o área de demanda y uno por sistema), sin
  tamaños fijos, y el paso del episodio será un año del PIDE con las obras heredadas con su año de entrada.
- RF-116: EL SISTEMA dará a los agentes una recompensa vectorial (CAPEX y O&M del SICODI o de los módulos estándar sin
  mezclar, pérdidas valorizadas, energía no suministrada y violaciones de la norma), su valor presente a 10 años y el
  frente de Pareto, Y SI falta un costo, ENTONCES no lo inventará y dirá cuál falta.
- RF-117: EL SISTEMA dará a los agentes, como acciones de operación del conversor, las tareas del catálogo del asistente
  (cargar una fuente TXT, MDB o VNR-GIS, leer los libros cargados, convertir, calibrar, correr un estudio o un módulo),
  validadas por el mismo validador de órdenes (efectos y reglas de RF-108), Y SI una tarea no está en el catálogo o la
  rechaza el validador, ENTONCES no se ejecutará y el motivo entrará en su observación.
- RF-118: EL SISTEMA correrá cada entorno de agentes en su propio hilo de trabajo, con un arnés que registre cada
  episodio (acciones, observación, recompensa, reglas aplicadas, motor y versión), se cancele por su fichero y retome
  lo hecho, sin compartir DIgSILENT ni la GPU fuera de sus turnos.
- RF-119: EL SISTEMA hará con el motor abierto, para los agentes, los estudios que hoy hace con DIgSILENT (flujo por
  fases, N-1, cortocircuito IEC 60909, confiabilidad, capacidad y perfil), con la tolerancia de la spec 117 frente a
  DIgSILENT, y usará N-1, cortocircuito y confiabilidad como restricciones (escudo y lagrangiano), no como acciones.
- RF-120: EL SISTEMA dejará que los agentes propongan las carteras del PIDE, el PIT y las opciones de diseño del VAD,
  que se calcularán y comprobarán con los módulos normados existentes; el VNR solo recibirá avisos de los agentes,
  nunca costos.
- RF-121: EL SISTEMA dará al director LLM la elección de la tarea siguiente del catálogo y su explicación, nunca las
  obras, y coordinará con el RAG de las normas y el asistente; un plan inválido se corregirá una vez y si no, seguirá
  la secuencia determinista.
- RF-122: EL SISTEMA no pondrá una política en control sin pasar sus puertas: valor presente no peor que la escalera,
  0 violaciones tras el escudo, concordancia de «factible» con DIgSILENT de al menos el 95 % y generalización a un
  sistema no visto; hasta entonces trabajará en sombra.

### Con qué entrena el MADRL (2026-12-07)

Usuario (2026-12-07): «los MADRL deben entrenar con 4 sistemas eléctricos y si es posible con todo el sistema de
empresas distribuidoras»; «de las empresas, de todas tienes en Osinergmin el VNR-GIS ZIP de cada empresa»; «ya existen
muchas obras en los PIDE [de la empresa de referencia]; ahí busca e implementa para el entrenamiento de los MADRL»; «los MADRL también deberán
aprender a diagnosticar los casos sin proyecto, casos con carga, y en el caso con proyecto deberán proponer nuevas obras
según la fórmula de los criterios de selección de alternativas del PIDE».

- RF-123: EL SISTEMA entrenará y examinará a los agentes con las redes de los cuatro sistemas eléctricos de la empresa
  de prueba (Pisco, Nasca, Ica y Chincha: el grafo del gemelo de cada proyecto calibrado, con su huella) y con las
  redes enteras de las distribuidoras que se conviertan desde su paquete VNR-GIS oficial de Osinergmin (spec 080), una
  fuente por empresa y sin mezclarlas; cada paquete se descarga solo cuando el operador lo pide desde la web, viendo
  antes su tamaño. Lo que sale a Colab va con seudónimos (113:RF-23).
- RF-124: EL SISTEMA dará al coordinador de los agentes, como demostraciones de experto, las obras de las carteras de
  PIDE del catálogo de antecedentes (116:RF-15): por alimentador y año, las familias de obra elegidas, su inversión y las
  causas que resuelven, con peso 1 la del PIDE aprobado vigente y 0,5 la de uno anterior; la alternativa descartada no
  enseña, y lo que no tiene alimentador, año o familia se cuenta con su motivo. No serán episodios medidos de la
  política por elemento (RF-56). La reproducción de la cartera aprobada (precisión, exhaustividad y F1 por alimentador y
  familia, y el año con su tolerancia) será una medida de las puertas (072 T34).
- RF-125: EL SISTEMA enseñará a los agentes a diagnosticar cada caso («Sin proyecto», «Cargas nuevas» y «Con
  proyecto») con la etiqueta del diagnóstico del PIDE sobre el flujo de ese caso (``pide.diagnosticar``): cada problema
  con su causa y las alternativas que la resuelven; y medirá su exactitud por causa (F1 de los elementos y su media);
  una causa sin elementos en lo predicho ni en la etiqueta no cuenta en la media.
- RF-126: CUANDO un agente proponga obras para «Con proyecto», EL SISTEMA las ordenará con los criterios de selección de
  alternativas del PIDE (``pide_economia.priorizar`` sobre la evaluación del art. 14) junto con las de la escalera: la
  elegida por la norma valdrá 1; otra que cumple, su puntaje frente al de la elegida, con su aviso si queda
  sobredimensionada; una que no cumple la norma o una ampliación con VAN privado negativo, −1, con su motivo.

### Las reglas del registro en producción (revisión del 2026-12-07)

La revisión de la rama encontró que RF-109 a RF-112 solo actuaban en las pruebas: los episodios reales no llevaban lo que
mira el filtro, la sombra no daba modos ni protegidos, MAPPO-GAT y MASAC leían el modo con claves distintas y el gemelo no
guardaba el uso de los acopladores.

- RF-127: CUANDO la escalera de obras guarde el episodio de un alimentador, EL SISTEMA escribirá en él su caso («Con
  proyecto»), su diagnóstico frente a la norma (el que midió DIgSILENT en esa escalera; ninguno si no midió nada), el
  cuadre de su calibración vigente y su modo de trabajo, Y el registro reconocerá «Con proyecto» como lo escriba cada capa
  («Con proyecto», «Con proyecto 2026», ``con_proyecto``); la imitación de ``madrl_politica.demostraciones_de`` aplicará
  el mismo filtro que el paquete de Colab.
- RF-128: CUANDO la web proponga en sombra, EL SISTEMA dará a MAPPO-GAT, a MASAC y a la regla con que se les compara los
  mismos modos de trabajo (de la calibración vigente, las obras aplicadas y el bloque de cargas nuevas) y los mismos
  protegidos (las obras del operador, con su identidad en la red capturada), con el código del alimentador como clave en
  los dos entornos; una clave que no es ningún alimentador de la red será un error, Y la transferencia de un agente de SET
  o de sistema no se ofrecerá si cualquiera de los dos alimentadores está en un modo sin cambios físicos.
- RF-129: EL SISTEMA guardará en el grafo del gemelo el uso (``aUsage``) de cada acoplador leído de DIgSILENT, Y los
  entornos de MASAC, sus estudios de transferencias y la propuesta en sombra dirán qué maniobras ofrecieron sin uso que
  conste (RF-111).

### El retraso de las obras aprobadas, medido en la supervisión del PIT (orden del usuario del 2026-12-08)

Una obra aprobada (vinculante, RF-114) no siempre entra en su año: la supervisión mensual del PIT de Osinergmin registra,
por concesionaria, cuántas obras previstas para un año ya están en servicio y cuánto tiempo llevan vencidas las que no.
El dataset regulatorio de la 116 (RF-18, RF-19) trae esas cifras partidas por empresa; hasta hoy los agentes suponían que
toda obra aprobada entraba a tiempo.

- RF-130: CUANDO el entorno por años reciba obras aprobadas y una distribución de retraso, EL SISTEMA sorteará con la
  semilla del episodio el año en que cada una entra en la red (su año más el retraso sorteado, nunca antes de su año), la
  pondrá en la red desde ese año sin cobrarla a ningún agente, Y SIN distribución la pondrá en su año, igual en cada
  episodio. La distribución se aprende de la fracción en servicio por año de vencido, pesada por lo previsto, y SI una
  obra aprobada no es una que el entorno ofrece, ENTONCES será un error.
- RF-131: CUANDO el entrenamiento de MAPPO-GAT o de MASAC reciba el dataset regulatorio del paquete, EL SISTEMA aprenderá
  la distribución de retraso con las empresas de entrenamiento, la medirá con las de validación (distancia de
  Kolmogórov-Smirnov y error del retraso medio en años) y la dejará en el resultado y en el manifiesto del candidato; SI
  el paquete no lo trae, ENTONCES lo dirá y entrenará igual.

### Los entrenamientos usan todo su paquete (auditoría del 2026-12-08)

Desde el 2026-12-07 el paquete de las obras llevaba la red de cada sistema (RF-123) y las demostraciones del coordinador
(RF-124), pero `madrl_entrenar.py` y `masac_agente.py entrenar` solo leían `--grafo`: entrenaban con una red y nadie leía
lo demás. MASAC tampoco llevaba los episodios de la escalera.

- RF-132: CUANDO MAPPO-GAT o MASAC entrenen con un paquete de varios sistemas, EL SISTEMA jugará en cada episodio la red
  de un sistema elegida con la semilla, cada una con sus parámetros; la mejor política será la que deja en norma todas
  las redes con el menor costo sumado, todas quedarán como vistas en el manifiesto y el resultado dirá cuántos episodios
  jugó cada una y cómo quedó. SI una red no tiene fuente o, en MASAC, sus parámetros dan otras dimensiones al actor,
  ENTONCES no entrará y se dirá.
- RF-133: CUANDO reciban las demostraciones del coordinador, EL SISTEMA acercará, antes de imitar la escalera y de
  explorar, la probabilidad que la política da a cada clase de obra (banco, sección, terna, regulador) en el estado
  inicial de cada red al reparto de las carteras de PIDE, pesado por cartera y entre las clases que esa red ofrece; no
  imitará sus elementos, que son de otras empresas (RF-124), y contará las familias sin escalón en el entorno.
- RF-134: CUANDO MASAC reciba los episodios de la escalera, EL SISTEMA jugará en su entorno las obras de cada red
  medidas por DIgSILENT (las que imita MAPPO-GAT, RF-56) y pondrá sus transiciones en la memoria de SAC antes del primer
  episodio, sin mover sus multiplicadores; SI una obra no es una que el entorno ofrece, ENTONCES no se jugará y se
  contará.

### La disposición de las acciones y el agente promovido en la escalera (2026-12-09)

El candidato MASAC del 29-11 (revisión bdb72a42) se rechazó el 06-12 con «huecos de acción {'alimentador': (23, 8)…}
frente a (39, 11)»: se entrenó con la disposición de entonces (8 acciones por alimentador) y la puerta lo midió con el
código del 06-12 (11). La etiqueta `escalera-v1` del contrato (RF-103) se escribe a mano y no cambió con la disposición,
así que la puerta lo trató como si fallara en la red; y la 113 RF-155 impedía volver a empaquetar el mismo dataset para
entrenarlo otra vez con la disposición nueva. Además, una política MAPPO-GAT que pasa su puerta solo proponía en sombra:
la escalera nunca medía lo que proponía (decisión del 2026-12-09: entra en la escalera como una alternativa más).

- RF-135: EL SISTEMA guardará en el manifiesto de cada política MASAC, y en el `factibilidad` de su paquete, la huella de
  la disposición de sus acciones y observaciones, calculada del propio código (las dimensiones de cada nivel en una
  rejilla fija de parámetros, con sus escalones, sus puntos de banco y su vector global); una prueba permanente fija su
  valor, así que un cambio de la disposición sin cambiar esa huella falla en la suite.
- RF-136: CUANDO la puerta de MASAC examine una política cuya huella de disposición no es la del código, o cuyas
  acciones por nivel no son las de la red, EL SISTEMA no la medirá y dirá que se entrenó con otra disposición de acciones
  (no que no funciona en esa red), con la revisión con que se entrenó.
- RF-137: CUANDO se prepare un paquete con el mismo dataset que uno anterior pero con otra disposición de acciones,
  EL SISTEMA lo permitirá (113:RF-155 sigue para la misma disposición) y anotará la disposición en el registro de lo
  preparado.
- RF-138: CUANDO una política de obras pase su puerta y quede instalada, EL SISTEMA guardará junto a ella su familia, su
  versión y su origen; y CUANDO la escalera de «Con proyecto» prepare el oráculo con una política MAPPO-GAT promovida,
  EL SISTEMA añadirá lo que propone en esa red como una variante más de cada alimentador, que el oráculo evaluará como a
  las de la regla y que competirá por escalón, costo y valor presente; las tres mejores irán a DIgSILENT como siempre
  (042:RF-55). SI no hay política promovida o no puede proponer, ENTONCES la escalera seguirá con sus alternativas y se
  dirá por qué.
- RF-139: CUANDO DIgSILENT confirme y se aplique una variante del agente, EL SISTEMA trazará en la fila del alimentador y
  en la elección guardada con la obra la familia y la versión del modelo que la propuso.
- RF-140: CUANDO una variante del agente no pueda entrar en la escalera, no cumpla en el oráculo o DIgSILENT no la
  confirme, EL SISTEMA la descartará con su motivo, lo dirá en el Registro y la guardará como episodio
  `propuesta_agente` (con quién la descartó, sus obras y su modelo) para el reentreno; una que cumple pero sale más cara
  no se descarta: pierde por costo como cualquier otra.
- RF-141: (T41, 2026-12-09) CUANDO se reproduzca el PIT aprobado de un Área de Demanda con los libros de su expediente
  (el F-300_400 del plan y, por SET, el análisis de mínimo costo con su F-205 y los F-300_400 de sus alternativas), EL
  SISTEMA elegirá entre las alternativas de cada análisis con la elección de la escalera, por su costo total del F-205
  con la tasa y el horizonte que este declara; comprobará que la inversión del F-205 es el F-305 de cada alternativa
  llevado al año base; comparará la elegida con la seleccionada del F-205 y obra a obra con el F-305 del plan; dará cada
  diferencia con su causa deducida de los libros o «sin causa»; listará aparte las obras del plan sin análisis, como
  vinculantes; y guardará un episodio por análisis con origen `pit_aprobado`. Sin la red del área en el motor abierto,
  lo dirá entre sus limitaciones: la escalera elige entre las alternativas del expediente y no propone obras propias.

### Los agentes en el flujo del PIT, año a año (orden del usuario del 2026-12-09)

«Implementar el PIT con el conversor y la inteligencia artificial sin dejar nada pendiente ni abierto». Hasta hoy el
entorno por años (RF-130) existía, pero ninguno de los dos entrenamientos jugaba en él: MASAC y MAPPO-GAT aprendían en la
red de un año y el retraso de las aprobadas solo se medía. La escalera del PIT plantea una alternativa por escalón y no
decía cuando eran menos de tres; no planteaba aplazar la obra al año en que hace falta; y la propuesta del agente podía
llegar sin la familia y la versión de su modelo, o antes del diagnóstico del año.

- RF-142: CUANDO `masac_agente.py entrenar` reciba `--anios-pide` y `--rollouts-por-anios`, EL SISTEMA entrenará MASAC en
  el entorno por años (RF-130) con los factores de cada año y las obras aprobadas del fichero, sorteará su retraso en
  cada episodio con la distribución del paquete (RF-131), evaluará la política con las aprobadas en su año y dejará en
  el resultado y en el manifiesto los años, las aprobadas, los episodios con retraso y su evaluación. SI el fichero no
  tiene su esquema, sus años no crecen o una aprobada no es una obra que el entorno ofrece, ENTONCES será un error que
  lo nombre; una aprobada después del último año o un año sin factores se dirán como aviso.
- RF-143: CUANDO `madrl_entrenar.py` (MAPPO-GAT) reciba esas mismas opciones, EL SISTEMA jugará en cada episodio un año
  sorteado con la semilla, con la demanda de ese año y las obras aprobadas que, con su retraso sorteado, ya entraron, sin
  cobrarlas a ningún agente y con un solo juego de multiplicadores para todos los años; dirá cuántos episodios jugó cada
  año y con cuántas aprobadas llegadas tarde.
- RF-144: EL SISTEMA dará a los agentes, al asistente y a la web el flujo del PIT en su orden: F-100 con sus entradas en
  la web y el pronóstico hasta el F-121, copia del .pfd vigente, diagnóstico, alternativas (la escalera del oráculo con
  al menos tres, la propuesta de MADRL y el aplazamiento), variaciones por periodo, año y obra, el caso `20xx_P`
  confirmado en DIgSILENT, y el F-200/F-300 con el .pfd; con el estado de cada etapa leído del procedimiento (107:RF-58),
  de la escalera y de la confirmación, y la etapa en curso. Un expediente emitido sin la confirmación no contará como
  hecho.
- RF-145: CUANDO un agente MADRL proponga obras para la escalera del PIT, EL SISTEMA solo las admitirá con el F-100, la
  red y el diagnóstico hechos, sus escalones y sus cambios, y la familia y la versión del modelo; entrarán como una
  alternativa más (`origen: madrl`), medida y valorada como las otras, y su modelo llegará a la confirmación en
  DIgSILENT. SI no cumple, ENTONCES quedará fuera con su aviso y la escalera seguirá.
- RF-146: CUANDO la red con las vinculantes cumpla el primer año del horizonte e incumpla uno posterior, EL SISTEMA
  planteará cada alternativa que cumple todos los años también aplazada al primer año que incumple, con la inversión y el
  COyM diferidos a ese año con la tasa del PIT, y su año de entrada llegará a la confirmación en DIgSILENT; SI la red
  incumple desde el primer año, ENTONCES no habrá aplazamiento y se dirá.
- RF-147: CUANDO la escalera del PIT plantee menos de tres alternativas, EL SISTEMA dirá cuántas y de qué origen, y por
  qué no hay más (042:RF-157); no inventará alternativas para llegar a tres.
- RF-148: CUANDO un episodio de la escalera tenga obras de terna, sección o regulador, EL SISTEMA las llevará a la
  imitación de MAPPO-GAT y a la memoria de MASAC con la acción del entorno `escalera-v1` que les corresponde: la terna
  y la sección por los `tramos` de su camino, casando con la acción que comparte alguno, y el regulador por su tramo;
  una obra de una clase sin acción en el entorno se contará aparte, no como un elemento que falta en la red.
- RF-149: CUANDO una cartera de PIDE registrada (116:RF-15) traiga obras de una familia con escalón en `escalera-v1`,
  EL SISTEMA la usará en el reparto del coordinador: también la transferencia (`transferencia`) y el cambio de tensión
  (`nivel`); una familia sin escalón se contará por su nombre.

### El conversor entero como Dec-POMDP jerárquico (2026-12-17)

Usuario, 2026-12-17: «la tupla debe ser el modelo matemático real del conversor: MADRL va a controlar todo el
conversor, va a hacer todos los módulos con el apoyo de las familias» y «tiene que aprender a controlar DIgSILENT,
corregir errores, corregir las convergencias, hacer obras, correr flujos en DIgSILENT, todo lo que hace el conversor con
los motores abiertos, el oráculo y DIgSILENT». RF-1 formula cada tarea por niveles de la red; esto la amplía al
conversor, derivado del código (`dominio/dec_pomdp_conversor.py`, `tools/generar_dec_pomdp.py`).

- RF-150: EL SISTEMA declarará el conversor como la tupla ⟨I, S, {A_i}, T, R, {C_k}, {Ω_i}, O, γ, h, b₀⟩ en dos
  niveles: un agente de módulo por cada módulo de `contratos_modulos.MODULOS`, cuyas macroacciones son sus tipos de
  trabajo de la web (terminan cuando termina el trabajo), y agentes de operación (DIgSILENT, oráculo, motor abierto y
  corrector) con acciones primitivas; las transiciones serán las dependencias declaradas entre módulos.
- RF-151: EL SISTEMA comprobará la tupla contra el código: cada tipo de trabajo de la web, cada petición de su API,
  cada método de la API de DIgSILENT y cada comando que usan los guiones, cada motor abierto, cada obra y operación del
  oráculo, cada origen de corrección y cada campo de la norma; SI un guion gana una operación que la tupla no tiene,
  ENTONCES la comprobación fallará.
- RF-152: Los fallos (no converge, transformador que lo impide, regulador al revés, tomas apagadas, variación inactiva,
  hora anterior a la etapa, tensión indefinida, barra a 0 p.u.) serán estados observables, cada uno con las acciones que
  lo corrigen (101, 118:RF-87 a RF-89, `correcciones_convergencia`).
- RF-153: La norma serán costos restringidos C_k sobre los campos de `escalera_optima.Parametros` (con multiplicadores,
  074:RF-32), y la recompensa el vector de `recompensa_vectorial.COMPONENTES` con los términos de convergencia, N-1 y
  criterio del PIDE; un término que el código aún no calcula (flujos de DIgSILENT, medir dos veces, tiempo) quedará
  declarado pendiente, sin peso inventado.
- RF-154: Las familias de apoyo (oráculo/PINN, pronóstico, RAG/LLM, GNN) serán funciones que los agentes consultan, con
  sus entradas, sus salidas y quién las consulta.
- RF-155: La tupla cubrirá el PIT, los estudios eléctricos de la web y las transferencias de carga con su módulo y su
  macroacción.
- RF-156: `docs/DEC_POMDP_CONVERSOR.md` se generará desde la tupla con la notación, la correspondencia con el código y
  las fuentes (Oliehoek y Amato; MacDec-POMDP; MACPO; MAPDN; Grid2Op; PowerGridworld; OG-MARL; BenchMARL y MARLlib;
  Grid-Agent) con lo que toma de cada una; `--comprobar` fallará si el documento no es el que saldría del código.

### Aclaración de RF-69 y RF-70: los criterios del N-1 (T43, 2026-12-09)

La Norma Tarifas (RCD 217-2013-OS/CD) no da los rangos de tensión ni la sobrecarga en N-1: su num. 12.3.1 dice desde qué
demanda se exige la redundancia (`pit.n1_demanda_min_mw`) y su num. 12.3.2 remite a la RM 129-2009-MEM/DM en el Área 15
(`pit.area15.criterios_desempeno`). Fuera del Área 15, los límites del N-1 son los que el registro trae como referencia
rotulada (`pit.n1.criterios_desempeno_referencia`, de la propuesta del PIT de otra área, con la huella del documento):
se muestran con su rótulo, no obligan y, si la regla falta, son un hueco con nombre. Las lecciones de los Informes
Técnicos 595, 597, 599 y 601-2026-GRT son reglas `pit.leccion_osinergmin.*` con su página, sus líneas y su cita, que
tampoco obligan. `metodologia_entregables.criterios_n1` las reúne y el N-1 del motor abierto juzga cada contingencia
con ellas cuando están completas; sin ellas, mide con los límites declarados del caso y deja los huecos en su registro.

## Requisitos no funcionales

- Decisiones explicables: cada propuesta dice qué eligió, por qué (valores del crítico, alternativas) y qué la confirmó.
- Sin dependencia de MARLlib en producción; el agente funciona sin GPU con su política ya entrenada.

## Casos límite

- Pocas corridas reales de un módulo: se queda en modo sombra (RF-7).
- Recompensa que premia obras desproporcionadas: las puertas frente al método actual y la confirmación lo detectan.
- Red de una distribuidora sin demanda medida: escenarios generados, nunca como validación final.
- RF-157: (lecciones de Pisco del 2026-12-11 y 12) EL SISTEMA llevará al registro común de reglas, con su función y su
  prueba: partir de la última elección de obras sin repetirla, los bancos en módulos normalizados, todo costo con su
  moneda y qué es, la sobretensión de la fuente que no se cobra a la obra, la cadena detenida si la auditoría del bloque
  no cuadra, el margen solo en la cabecera, validar sin trabajo repetido, DIgSILENT solo por su arnés y el reentreno con
  datos nuevos en Colab.
- RF-158: (21-12: el paquete de MASAC cayó entero porque la red del proyecto elegido no llegaba a norma, aunque el otro
  sistema sí) SI la red del proyecto elegido no llega a norma con sus acciones y el paquete lleva otros sistemas, ENTONCES
  EL SISTEMA la apartará como a cualquier otro sistema (RF-34) y entrenará como principal la primera de las demás.
- RF-159: (30-12, usuario: «debe estar bien definido las acciones, recompensas, penalidades, observaciones, el entorno»)
  EL SISTEMA dará a cada episodio de obras los pasos que pide su escalera (módulos de banco, candidatas de sección, terna
  y regulador, y una transferencia) y no un número fijo: con cuatro, una red real que llega a norma en el quinto paso
  salía como imposible.
- RF-160: EL SISTEMA ofrecerá el escalón de sección con los conductores de la base de obras de la empresa cuya ficha es la
  de una línea aérea trifásica en uso en la red; llevará los caminos de sección y terna a cada ramal con subtensión o
  sobrecarga sin cubrir; repartirá las candidatas entre la mayor, la menor y las del medio de cada camino; y sumará los
  circuitos en paralelo cuando la terna y la sección caen en el mismo tramo.
- RF-161: EL SISTEMA medirá los reguladores igual en la red de partida, en la subred de un paso y en la red entera: por
  tomas hasta entrar en la banda, y los automáticos que la red ya tiene siguiendo la tensión que regulan en la red leída.
- RF-162: CUANDO una sección, una terna o un regulador cree una sobretensión, en máxima o en valle, o una transferencia
  saque de norma a un alimentador que la cumplía, EL SISTEMA la retirará sin cobrarla, la dará por probada y abrirá el
  escalón siguiente.
- RF-163: EL SISTEMA tomará como un mismo sistema, en el entorno del agente, las fuentes que une una maniobra aunque esté
  abierta, para ofrecer las transferencias entre SET distintas.
- RF-164: SI la red de un paquete de obras ya cumple la norma, ENTONCES EL SISTEMA la apartará y lo dirá: no enseña
  ninguna obra.
- RF-165: EL SISTEMA contará la paciencia de MASAC solo desde la primera actualización de la política, y empezará a
  actualizar con un lote de transiciones.
- RF-166: EL SISTEMA guardará en el modelo de obras el factor de valle con que aprendió y lo juzgará en la puerta, y lo
  usará en la escalera, con ese mismo factor.
- RF-167: EL SISTEMA medirá con el flujo por fases cada paso del entrenamiento de los agentes, la comprobación previa del
  paquete, los años del PIDE, la puerta y la propuesta: los paquetes medían equilibrado redes con hasta un tercio de sus
  tramos de una o dos fases.
- RF-168: EL SISTEMA guardará la medida de cada conjunto de obras en pie del entorno de MAPPO-GAT y no volverá a calcular
  su flujo, con el mismo resultado que midiéndolo.
- RF-169: MIENTRAS algún agente de MASAC tenga una acción posible y queden pasos, EL SISTEMA seguirá el episodio aunque
  ninguno actúe en un paso.
- RF-170: EL SISTEMA llevará a una misma escala las entradas de las redes de MASAC (costos, tensiones y cargas) y empezará
  con una política uniforme y críticos cercanos a cero.
- RF-171: EL SISTEMA formará cada transición de MASAC desde una decisión de un agente hasta su decisión siguiente o el
  final del episodio, con las recompensas de los pasos intermedios descontadas.
- RF-172: EL SISTEMA empezará el aprendizaje de MASAC con una temperatura con la que la entropía de un episodio entero
  valga menos que dejar la red fuera de norma.
- RF-173: EL SISTEMA enseñará a cada agente de MASAC con el costo de sus acciones y la penalidad de lo que incumple su
  zona, y medirá las políticas con la recompensa común del equipo.
- RF-174: CUANDO una transferencia aumente lo que incumple un alimentador que ya no cumplía la norma, EL SISTEMA la
  retirará como la que saca de norma al que cumplía (RF-162).
- RF-175: CUANDO la subred de un alimentador no traiga carga por fase, EL SISTEMA llevará a la carga por fase de la red
  la diferencia de su carga equilibrada, para que un tramo cambiado deje de verse sobrecargado.
- RF-176: CUANDO ningún agente de MASAC actúe en un paso, EL SISTEMA no ofrecerá «nada» en el siguiente al alimentador
  fuera de norma que tenga una obra posible.

### El agente que opera el conversor (usuario, 2026-12-30: «los agentes deben controlar, ejecutar código, corregir los fallos del conversor»; aprobado con sus límites)

- RF-177: EL SISTEMA dará al agente de operación las tareas del catálogo que dejan hecho un módulo del conversor (de la
  conversión al PIDE, el PIT, el VAD y el VNR), con las dependencias que declaran los contratos de los módulos.
- RF-178: EL SISTEMA ofrecerá al agente solo las correcciones que pueden resolver el fallo que ve, y no le ofrecerá
  entregar el caso al operador mientras quede una por probar, salvo que el arreglo de código no haya pasado sus pruebas.
- RF-179: EL SISTEMA enseñará al agente en un simulador en que cada tarea pasa por las puertas reales del conversor y solo
  el trabajo es simulado, sin DIgSILENT y sin escribir nada.
- RF-180: EL SISTEMA entrenará la operación con MASAC, con un agente que elige la tarea y otro que corrige, y elegirá la
  mejor política en encargos de entrenamiento distintos de los que la enseñaron, tras partir de lo que hacen las reglas.
- RF-181: EL SISTEMA reservará para el examen una de cada cinco combinaciones de entregable, fuente y causa del fallo, y
  no las usará al entrenar.
- RF-182: EL SISTEMA premiará al agente por dejar hecho lo pedido y le cobrará el tiempo de cada trabajo, el uso de
  DIgSILENT, las tareas ajenas al encargo y las correcciones que no resuelven.
- RF-183: EL SISTEMA tomará de los trabajos terminados de la web solo su módulo, su estado, su síntoma y su duración, sin
  textos de error, parámetros ni espacios.
- RF-184: SI la política resuelve menos encargos reservados que las reglas de referencia, no gana en retorno a la
  secuencia actual o pierde frente a diagnosticar siempre antes, ENTONCES EL SISTEMA no la pondrá en uso y dirá por qué.
- RF-185: MIENTRAS el agente de operación esté en prueba, EL SISTEMA mostrará el paso que propone junto al que haría hoy
  el conversor, lo dejará como plan que espera la confirmación del operador y contará cuántos pasos acertó en los
  trabajos reales.
- RF-186: CUANDO el operador pida el arreglo de un trabajo que falló por el código, EL SISTEMA lo escribirá con el modelo
  local en una rama aparte, con una prueba que falla sin el arreglo y pasa con él, sin fusionar ni subir nada.

## Fuera de alcance

Que el agente sustituya el criterio del ingeniero en lo que se entrega a Osinergmin o al cliente; actuar sin puertas.

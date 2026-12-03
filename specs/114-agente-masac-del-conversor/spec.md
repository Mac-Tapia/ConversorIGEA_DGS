# Spec 114 — Agente MASAC que aprende a operar el conversor

Estado: aprobada (por el usuario el 2026-11-27: «sí, apruebo la spec 114 de MASAC») · Fecha: 2026-11-26 · Origen: órdenes del usuario del 2026-11-26 («el MADRL debería expandirse y ser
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
  sobretensión en valle.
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

## Requisitos no funcionales

- Decisiones explicables: cada propuesta dice qué eligió, por qué (valores del crítico, alternativas) y qué la confirmó.
- Sin dependencia de MARLlib en producción; el agente funciona sin GPU con su política ya entrenada.

## Casos límite

- Pocas corridas reales de un módulo: se queda en modo sombra (RF-7).
- Recompensa que premia obras desproporcionadas: las puertas frente al método actual y la confirmación lo detectan.
- Red de una distribuidora sin demanda medida: escenarios generados, nunca como validación final.

## Fuera de alcance

Que el agente sustituya el criterio del ingeniero en lo que se entrega a Osinergmin o al cliente; actuar sin puertas.

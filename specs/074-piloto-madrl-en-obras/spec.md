# Spec 074 — Piloto multiagente en obras (MAPPO-GAT lagrangiano): medir antes de aprender

Estado: aprobada · Fecha: 2026-11-02 · Origen: petición del usuario

## Contexto y objetivo

El usuario, el 2026-11-02, pidió un marco de aprendizaje profundo multiagente con atención o híbrido, que reutilice GitHub y
aprenda políticas y penalidades, y recordó el mismo día que seguía pendiente. La revisión de ese día no halló MADRL público para
planificar obras, y podría no superar a NSGA-II ni a la escalera. Este piloto se limita a las obras de «Con proyecto» y a una
pregunta: ¿supera el aprendizaje a lo que ya existe, en alimentadores que no vio?

Por eso el orden es medir, y solo después aprender: un entorno que reproduzca a DIgSILENT, los controles sin aprendizaje y una
puerta que decida si el aprendizaje sigue.

## Requisitos funcionales

### Entorno

- RF-1: EL SISTEMA dará un entorno con un agente por zona de la red, deducida de sus fuentes, con pasos simultáneos, recompensa
  común y sin modificar el grafo de entrada.
- RF-2: EL SISTEMA limitará lo que puede elegir cada agente con una máscara: sin problemas en su zona, ninguna obra; con ellos,
  bancos antes que terna.
- RF-3: SI una obra no tiene metrado o costo declarado, ENTONCES EL SISTEMA no la ofrecerá, sin suponerlos.
- RF-4: EL SISTEMA calculará la recompensa con el costo y con penalidades por violación, cuyos multiplicadores de Lagrange se
  aprenden; el agente no aprenderá la función de recompensa. Terminar fuera de norma costará más que todas las obras, y se cobrará
  una vez, al terminar.

### Medida

- RF-5: EL SISTEMA medirá la escalera y NSGA-II sobre las mismas obras y la misma red que verá el aprendizaje.
- RF-6: EL SISTEMA solo dará por bueno el aprendizaje si, en alimentadores no vistos, deja el 100 % en norma con un costo no peor
  que NSGA-II; solo cuentan las redes que la referencia deja en norma (usuario, 2026-11-02).
- RF-7: SI el entorno no reproduce lo que midió DIgSILENT en una red, en tensión o en la peor rama, ENTONCES EL SISTEMA no la usará
  en el piloto.
- RF-8: EL SISTEMA capturará en el grafo las unidades en paralelo de cada transformador y el largo de cada tramo.

### Sistema eléctrico

- RF-11: EL SISTEMA tendrá un agente por cada alimentador de un sistema eléctrico, deducido de su cabecera en la red (usuario,
  2026-11-02: «NSGA-II debes ampliarlo para todos los alimentadores necesarios para un sistema eléctrico; para eso también se
  debe entrenar»).
- RF-12: EL SISTEMA optimizará con NSGA-II todos los alimentadores del sistema, cada uno con su camino a la fuente, y medirá lo
  elegido junto en el sistema entero.

### Aprendizaje

- RF-9: EL SISTEMA entrenará con TorchRL, PyTorch Geometric con GATv2 y crítico central, con MaskablePPO como control, por un turno
  de GPU y sin dependencias nuevas en el `.venv` que comparten las demás sesiones hasta verificarlas.
- RF-10: EL SISTEMA no aplicará por su cuenta ninguna obra aprendida: se confirma en DIgSILENT por la ruta de la spec 011.

### Puerta en alimentadores no vistos

- RF-13: ANTES de aplicar la puerta, EL SISTEMA declarará la separación entre las redes con que se entrenó el modelo y las no
  vistas, y la sellará con su huella; SI una red no vista es una de entrenamiento o comparte con ellas, o con otra no vista, un
  alimentador, o la separación sellada cambia después, ENTONCES EL SISTEMA no aplicará la puerta (bloque de GPU, 2026-11-21: nada
  aplicaba la puerta en redes no vistas).
- RF-14: CUANDO aplica la puerta, EL SISTEMA escribirá la medida de cada red no vista, la de NSGA-II y la del aprendizaje, con los
  límites y costos del entrenamiento, y la decisión: «pasa», con la orden de confirmación en DIgSILENT preparada solo para un
  proyecto de prueba, o «archivar», con su medida y sin integrarlo en el flujo.
- RF-15: CUANDO se prepare MADRL para Colab, EL SISTEMA dejará en el paquete los límites y costos del perfil y de la
  medición (los mismos que MASAC, 114:RF-28 y RF-29) y su orden los leerá de ese fichero; ningún límite irá escrito en
  la orden. El 2026-11-29 la orden llevaba 0,95, 1,05, 100 % y un banco de 0,3 Mvar a costo 1 para cualquier empresa.
- RF-16: EL SISTEMA entrenará la PPO con la ventaja generalizada (GAE) y el recorte del gradiente que la orden pida, y
  con GPU grande usará los valores de referencia leídos en el código de MAPPO (Yu et al., 2022) y de Stable-Baselines3:
  tasa 5e-4, 10 épocas, λ 0,95 y recorte del gradiente en 10; sin ellos, el retorno de Monte Carlo de siempre.
- RF-17: CUANDO entrene, EL SISTEMA evaluará la política sin azar cada tanto, se quedará con la mejor (en norma y con
  menos obras) y SI pasan las evaluaciones de su paciencia sin mejorar, ENTONCES parará; las iteraciones son un techo.
  Orden del usuario del 2026-11-29: «si ya convergió no es necesario poner muchos episodios».
- RF-18: EL SISTEMA medirá en el entorno lo mismo que la escalera de obras (042): la tensión de las barras de media y
  la carga de los tramos de media (ramas entre barras del mismo nivel); la sobrecarga de un transformador de SED no es
  una violación del entorno, porque ninguna obra suya la corrige (es de las specs 020 y 101). El 2026-11-30, en las seis
  redes de la puerta, las sobrecargas sin obra posible eran de transformadores de SED (en la de entrenamiento, cuatro, al
  644, 630, 101 y 101 %): ni NSGA-II ni la política podían llegar a la norma y las tres semillas daban lo mismo.
- RF-19: EL SISTEMA ofrecerá a cada alimentador como ternas candidatas primero sus tramos sobrecargados, de más a menos
  carga, y después los de mayor resistencia. El 2026-11-30 ninguno de los tramos sobrecargados de las cinco redes no
  vistas estaba entre las candidatas, que eran solo los de mayor resistencia.
- RF-20: SI el modelo se entrenó con seudónimos (el paquete de Colab, 113:RF-23), ENTONCES la puerta pedirá la red de
  entrenamiento local y comparará con ella las SED y los acopladores de cada red no vista por su nombre corto, y no
  aplicará la puerta si comparten alguno (amplía RF-13). El 2026-11-30 AL209 pasó por no vista y comparte SE20731-2 y
  SE20731-3 con la red de Pisco del entrenamiento: los seudónimos y las rutas de otro proyecto nunca coincidían.
- RF-21: EL SISTEMA tomará los acopladores como cabeceras de alimentador solo si entre la fuente y ellos no hay carga
  (las barras de la SET); si la hay, la fuente es la cabecera de su alimentador y los acopladores son sus seccionadores
  (amplía RF-11). El 2026-11-30 CA101_CHN102, de dos alimentadores, salía con 44: cada
  seccionador abría uno, las barras entre la fuente y el primero quedaban sin agente, y NSGA-II optimizaba cada trozo
  con otra física (1,048 p.u. en el trozo frente a 0,93 en la red) y no aplicaba nada.

### La escalera entera en un solo proyecto (usuario, 2026-12-01)

El 2026-12-01 las tres semillas entrenadas en Colab con el Sistema Pisco (VNR-GIS) dieron 8 000 con una obra: en esa red
la escalera ya lo resuelve todo con un banco, y el entorno solo ofrecía bancos y ternas. El usuario: «¿por qué está
entrenando con una obra? Debería entrenarse con la escalera de obras; ¿de qué sirve que aprenda una sola obra?». Y la
puerta lo examinaba en CA101_CHN102 y SM218, de otros proyectos y de otra fuente (TXT): «sí dije con Pisco, ¿por qué
lo has combinado con otro?».

- RF-22: EL SISTEMA nombrará el método aprendido por lo que es, «MAPPO-GAT lagrangiano» (un agente por alimentador
  con una política GATv2 compartida, crítico central, PPO multiagente y penalidades con multiplicadores de Lagrange),
  en los informes, los mensajes, la web y el cuaderno; «MADRL» es la familia (cualquier aprendizaje profundo
  multiagente) y queda solo en los identificadores internos (usuario, 2026-12-01: «ese no es su nombre; MADRL es
  general, puede ser cualquier multiagente»).
- RF-23: EL SISTEMA entrenará, separará y examinará con un solo proyecto de una sola fuente: las redes no vistas de la
  puerta serán alimentadores de ese mismo proyecto, apartados y sellados antes de entrenar, y SI una red de la puerta
  es de otro proyecto o de otra fuente, ENTONCES EL SISTEMA no aplicará la puerta (amplía RF-13 y RF-20).
- RF-24: EL SISTEMA ofrecerá a cada alimentador todas las obras de la escalera de la spec 042, en su orden: bancos,
  cambio de sección por tramos, terna, regulador de tensión y SET nueva, cada una con el costo y el metrado del
  perfil; la que no los tenga no se ofrecerá (RF-3) y se dirá cuál falta (amplía RF-2).
- RF-25: EL SISTEMA entrenará con escenarios del mismo proyecto en los que la escalera necesita varias obras
  distintas: la demanda de cada año del PIDE (specs 030 y 031) y las cargas nuevas del libro (spec 037), y medirá por
  escenario lo que elige la escalera y su costo, que será la referencia del aprendizaje junto con NSGA-II (amplía RF-5).
- RF-26: EL SISTEMA ordenará el entrenamiento por escalón: primero los escenarios que resuelven los bancos, después los
  que piden cambio de sección y al final los que piden terna, regulador o SET nueva; y SI ningún escenario pide un
  escalón, ENTONCES el informe lo dirá en lugar de darlo por aprendido.
- RF-27: ANTES de preparar su paquete para Colab, EL SISTEMA comprobará la factibilidad con la vara del entorno, como
  114:RF-34, y no lo preparará si ni la escalera ni NSGA-II llegan a norma; y la penalidad que se llama lagrangiana
  usará de verdad sus multiplicadores (RF-4), también en el entorno de MASAC, que el 2026-12-01 creaba el objeto y
  cobraba una penalidad fija.

### Los ajustes de MAPPO tras las corridas de Colab (usuario, 2026-12-03)

En la corrida bdb72a42 la política divergió: el multiplicador de sobrecarga llegó a 43,4 con tasa 0,05 y sin tope, cada
época era un solo paso de gradiente con todo el lote, la GAT era de 32 con 2 cabezas y no quedaba ningún
`metricas.csv` para saber por qué; en b3f3d3aa, con la misma red, dejó Pisco en norma en 3 de 3 semillas con un banco.
El usuario pidió «has el cambio a MAPPO» para las obras (114:RF-55). Se quedan los de referencia de MAPPO (Yu et al.,
2022, onpolicy/config.py) que ya se usaban: tasa 5e-4, recorte 0,2, GAE 0,95, entropía 0,01 y recorte del gradiente 10.

- RF-28: EL SISTEMA hará cada época de PPO en minilotes barajados, un paso de gradiente por minilote (4, MAPPO
  `num_mini_batch`), y en Colab recogerá 32 episodios por iteración.
- RF-29: EL crítico aprenderá el valor normalizado con su media y desviación móviles (MAPPO `ValueNorm`: β 0,99999,
  con corrección del sesgo), que se guardan con los pesos de la política.
- RF-30: PPO aprenderá con la recompensa dividida por el presupuesto de obras de la red; la curva seguirá en las
  unidades del entorno.
- RF-31: EN Colab la GATv2 será de 128 con 4 cabezas; en la CPU de la web, que solo infiere, la de 32 con 2 sigue siendo
  la de las pruebas y la de por defecto, y el manifiesto dice cuál es.
- RF-32: LOS multiplicadores de Lagrange subirán con tasa 0,01 y tope 10, y la política los verá en su observación,
  sobre su tope, en el actor y en el crítico; una política guardada con otra observación no se abrirá.
- RF-33: CADA entrenamiento dejará, si se pide, un `metricas.csv` con una fila por iteración: retorno del entorno y
  escalado, fracción en norma, pérdidas del actor y del valor, entropía, KL, actualizaciones, multiplicadores y la
  norma del valor; la orden de Colab lo pide siempre.
- RF-34: (2026-12-09) CUANDO el paquete de Colab aparte un sistema sin ver (113:RF-123), EL SISTEMA lo dejará en este
  equipo, fuera de lo que sale, sellado con la huella de su red antes de entrenar; y CUANDO vuelva de Colab un candidato
  MAPPO-GAT, su puerta local correrá sola en esas redes selladas (RF-13), con el turno de GPU, y SI el registro lo
  promueve ENTONCES quedará instalado como la política de obras de la web. Una red cuyo grafo ya no da la huella de su
  sello no se usará. Hasta el 2026-12-09 el sistema apartado se borraba y la puerta la lanzaba el operador a mano.
- RF-35: (2026-12-09) SI la puerta de MAPPO-GAT no puede correr (sin redes no vistas selladas, sin GPU o sin decisión),
  ENTONCES EL SISTEMA anotará el motivo junto al candidato, sin la marca de su puerta, y el ciclo siguiente lo volverá a
  examinar solo.

## Fuera de alcance

Todo el flujo del conversor: solo las obras de «Con proyecto». Sincronizar los modelos entre sí, que es de la spec 050.
La limitación de bancos por valle, de la 073; cuando exista, se añade a la máscara.

## Requisitos no funcionales

Universal: los límites y costos se declaran y las zonas salen de la red. Sin DIgSILENT ni GPU para medir los controles.

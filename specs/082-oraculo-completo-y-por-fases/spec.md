# Spec 082 — El oráculo calcula todo lo del modelo, y por fases

Estado: aprobada · Fecha: 2026-11-03 · Ampliada: 2026-12-13

## Contexto y objetivo

Órdenes del usuario, 2026-11-03: «el oráculo debe hacer también cálculo desequilibrado», «el oráculo
debe hacer todos los tramos y SED de todos los alimentadores, nada debe ser omitido», «no debe ignorar
el oráculo nada» y «todo esto debe incluirse en los spec y debe implementarse en el proyecto conversor,
esto debe aplicarse ya, es de mejora continua universal».

La spec 057 dejó el oráculo equilibrado por escrito, y con Empresa B lo que se corrigió fue
DIgSILENT (054:RF-7), no el oráculo. Medido con DIgSILENT el 2026-11-03, sobre los proyectos importados
de cada empresa:

| Alimentador | Oráculo equilibrado sin bancos | DIgSILENT desequilibrado | Efecto |
| --- | --- | --- | --- |
| TI09 de Empresa D | Vmin 0,802 p.u. | Vmin 0,790 p.u. | Se importó por debajo del umbral |
| C+æ02 de Empresa C, 3 bancos | Vmin 0,804 p.u. con 4,63 MW | Vmin 0,934 p.u. con 4,63 MW | Se le quitó el 57 % de su demanda sin motivo |

El oráculo por fases, con los bancos, queda a +0,00 y −0,34 puntos de media de DIgSILENT, con un
máximo de 2,5 y 1,3 puntos, frente a los 10 puntos de media de C+æ02 sin bancos. El flujo equilibrado de DIgSILENT deja sin calcular las SED
monofásicas (TI09: 5,09 MW en cabecera para 6,13 MW de carga), y por eso no sirve de comparación en
DIgSILENT, solo aquí.

La sesión que midió la entrega TXT (96 alimentadores, sin bancos) no halló pérdidas en lo que entra a
la red, y sí estas omisiones en el código: tramos sin tipo o sin impedancia, SED, cargas y maniobras
sin barra, y todos los bancos.

## Usuarios / actores

- El operador, que importa una red sin que el oráculo le cambie la demanda por lo que no calculó.
- Quien trae otra distribuidora: TXT, MDB o VNR-GIS, sin ningún ajuste por empresa.

## Historias de usuario

- Como operador, quiero que el oráculo diga la misma tensión que DIgSILENT dirá, para no importar una
  red que está por debajo del umbral ni reducir una que no lo necesita.
- Como revisor, quiero ver por clase cuántos elementos del modelo entraron en la red calculada.

## Requisitos funcionales (EARS)

- RF-1: SI un tramo no tiene tipo o su impedancia es nula o negativa, ENTONCES EL SISTEMA lo calculará como una conexión y mantendrá el hallazgo de error que lo nombra.
- RF-2: EL SISTEMA calculará todo elemento citado por el modelo, también el que cuelgue de un nodo sin definir o la maniobra que no apunte a un extremo de su tramo, y lo anotará.
- RF-3: EL SISTEMA informará, por clase de elemento, cuántos hay en el modelo y cuántos entraron en la red calculada.
- RF-4: EL SISTEMA calculará cada banco de condensadores con la potencia que escribe el DGS y en el estado de servicio que trae el modelo.
- RF-5: DONDE un alimentador tenga tramos o cargas de menos de tres fases, EL SISTEMA sacará el veredicto del flujo desequilibrado.
- RF-6: MIENTRAS calcule por fases, EL SISTEMA pondrá cada carga en sus fases y conservará el transformador de cada SED, sea cual sea su número de fases.
- RF-7: MIENTRAS calcule por fases, EL SISTEMA informará la tensión mínima de cada fase, medida solo en las barras que tienen esa fase.
- RF-8: DONDE el veredicto salga del flujo desequilibrado, EL SISTEMA informará también lo que da el flujo equilibrado.
- RF-9: SI el flujo declara convergencia y alguna barra alimentada queda sin tensión, ENTONCES EL SISTEMA lo tratará como no convergido.
- RF-10: DONDE una red unida tenga tramos o cargas de menos de tres fases, EL SISTEMA calculará sus islas con el flujo desequilibrado.
- RF-11: CUANDO corrija la demanda antes de importar (spec 057, 080:RF-45), EL SISTEMA medirá cada factor con el mismo flujo y los mismos bancos del veredicto.
- RF-12: EL SISTEMA aplicará estas reglas a cualquier fuente y distribuidora, sin ningún dato ni condición de una empresa.
- RF-13: EL SISTEMA dejará una comprobación permanente que falle si una clase de elemento del modelo no entra en la red calculada.
- RF-14: EL SISTEMA quedará contrastado con el flujo desequilibrado de DIgSILENT en un alimentador con fases de cada empresa que se contraste, con un error medio de tensión de 0,5 puntos o menos.
- RF-15: EL SISTEMA calculará cada regulador cerrado con la impedancia serie que le da DIgSILENT, en vez de como un interruptor.

### Ampliación del 2026-12-03: el gemelo también por fases

Orden del usuario, 2026-12-03: «hazlo; las fases deben ser aplicadas para PIT, VAD, PIDE y estudios». RF-1 a RF-15 dejaron
por fases el oráculo de la conversión; el del gemelo, con el que la escalera de obras elige qué medir en DIgSILENT (052,
087), seguía equilibrado y sin letras de fase en su grafo (083:RF-32 lo admitía como aproximación). Medido en Pisco
(2026-12-03): 1 057 ramas de una o dos fases, DIgSILENT da unas dos veces la caída del oráculo y cada alimentador tarda de
800 a 1 300 s en confirmarse, porque el oráculo aprueba variantes que DIgSILENT rechaza. Se amplía esta spec y no se abre
otra porque es la que dice cómo se calcula por fases; vuelve a «aprobada» hasta cerrar sus tareas nuevas.

- RF-16: EL SISTEMA contará, en la selección de obras de cada alimentador, los flujos que resuelve el oráculo y los segundos de cada etapa, y los dejará en el resultado de ese alimentador.
- RF-17: DONDE haya variantes medidas en DIgSILENT con el veredicto del oráculo (087:RF-17), EL SISTEMA calculará la concordancia de los dos veredictos por alimentador y en total, con el límite inferior de Wilson al 95 %, y contará aparte los falsos factibles (el oráculo aprueba y DIgSILENT rechaza).
- RF-18: SI el límite inferior de Wilson de la concordancia en el conjunto congelado de variantes medidas es menor que 0,95, ENTONCES la comprobación fallará con la concordancia y los falsos factibles medidos.
- RF-19: CUANDO lea un proyecto para el gemelo, EL SISTEMA dejará en el grafo las letras de fase de cada barra y de cada rama, la impedancia de secuencia cero de cada línea, la conexión de cada transformador y la potencia de cada fase de las cargas.
- RF-20: SI el grafo trae ramas de menos de tres fases sin sus letras, ENTONCES EL SISTEMA lo calculará equilibrado y avisará que es una aproximación.
- RF-21: DONDE el grafo traiga barras o cargas que no son trifásicas equilibradas, EL SISTEMA resolverá el flujo del gemelo desequilibrado, con cada carga en sus fases y la secuencia cero de cada rama.
- RF-22: MIENTRAS calcule el gemelo por fases, EL SISTEMA juzgará cada barra por la tensión mínima de las fases que tiene y cada rama por la corriente de su fase más cargada.
- RF-23: EL SISTEMA quedará contrastado con OpenDSS en una red con ramas de una y dos fases, con una diferencia de tensión de 0,005 p.u. o menos en cada fase.
- RF-24: CUANDO evalúe las variantes de un alimentador, EL SISTEMA resolverá solo su subred, con el resto del sistema como una fuente equivalente en la barra de su SET que lleve las cargas nuevas de los demás.
- RF-25: EL SISTEMA evaluará las variantes de un alimentador de una red real en menos de 60 s.
- RF-26: EL SISTEMA dará el mismo veredicto de cada variante con cualquier número de hilos del motor.
- RF-27: CUANDO corrija la caída con lo medido en DIgSILENT (098:RF-30), EL SISTEMA calculará el factor con el mismo flujo con que mide las variantes.
- RF-28: EL SISTEMA resolverá con ese mismo flujo del gemelo todo cálculo de PIT, VAD, PIDE y estudios que use el gemelo sobre una red con fases.
- RF-29: CUANDO lea los resultados de un flujo de DIgSILENT, EL SISTEMA tomará la potencia como la suma de sus fases y la tensión de una barra como la mínima de sus fases.
- RF-30: EL SISTEMA quedará contrastado en DIgSILENT, por la web, con la selección de obras de un sistema con ramas de una y dos fases, con la concordancia de RF-18 y los segundos de RF-25 medidos.
- RF-31: (enmienda 081:RF-96; auditoría del 2026-12-06) EL SISTEMA no juzgará por su propia corriente una rama de
  impedancia de acoplador (por debajo del umbral con que el flujo une sus dos barras) al buscar corrientes imposibles en
  un candidato de la PINN; las ramas que no son acopladores se siguen juzgando. Hasta el 2026-12-06 un ElmCoup con un tope
  de 0,00018 p.u. rechazó los tres candidatos de la PINN traídos de Colab.

### Ampliación del 2026-12-06: lo que aprende la PINN del gemelo (P3 y P4)

- RF-32: (auditoría de la PINN del 2026-12-06) EL SISTEMA entrenará la PINN con la misma física con que la examina
  la puerta: el balance de cada barra con el shunt entero, su parte activa (pérdidas del banco y rama a tierra, `pfe`
  del TypTr2 según el catálogo de la 115) y su parte reactiva; el residuo de PyTorch y el de `residuo` darán el mismo
  valor con un shunt con parte activa.

Investigación del 2026-12-06 (`<repositorio>/datos/registros/puertas/puertas_0512/pinn/investigacion_pinn.md`, propuestas P3 y P4). El modelo en uso
(`20261130-132743-0bf4`, s13 de Colab) da 0,0030 p.u. de error medio de tensión en la prueba frente a 0,00405 de la física,
pero su término de datos no baja desde la época 0 (2,488·10⁻⁵ p.u.² en la primera y 2,493·10⁻⁵ en la última): se entrena
con un grafo por paso, sin normalizar el objetivo y con un peso físico fijo de 10⁻⁴ frente a un término físico de 0,31 a
0,95 p.u.². Además, la red solo ve tres rasgos por rama (log |z|, ángulo de z y log de la corriente nominal), cuando las
relaciones de toma, el shunt y las fases ya viajan en la muestra y solo entran en la pérdida. La física de la base sigue
siendo el flujo equilibrado (ver «Fuera de alcance»): el número de fases entra como rasgo, no como flujo. Ninguna puerta del
modelo cambia.

- RF-33: DONDE la configuración del entrenamiento pida minilotes, EL SISTEMA ajustará cada paso con varios grafos a la vez y dará por grafo los mismos términos de datos, física y fronteras que el cálculo de cada grafo por separado.
- RF-34: DONDE la configuración pida el objetivo normalizado, EL SISTEMA medirá el término de datos sobre la diferencia entre la tensión de DIgSILENT y la de la base física dividida por su desviación típica en el entrenamiento.
- RF-35: CUANDO guarde un modelo entrenado con el objetivo normalizado, EL SISTEMA guardará con él la media y la desviación típica de esa diferencia, y las conservará al reabrirlo.
- RF-36: DONDE la configuración pida el peso adaptativo de la física, EL SISTEMA lo recalculará con el equilibrio de gradientes de Wang, Teng y Perdikaris (2021) y dejará su valor de cada época en los términos del entrenamiento.
- RF-37: EL SISTEMA abrirá un modelo guardado sin estas opciones con lo que hacía al entrenarse: un grafo por paso, el objetivo sin normalizar y el peso físico fijo.
- RF-38: CUANDO entrene en una GPU grande, EL SISTEMA pedirá los minilotes, el objetivo normalizado, el peso adaptativo y la arquitectura `csg2` solo con opciones que la herramienta de entrenamiento admite.
- RF-39: DONDE la arquitectura sea `csg2`, EL SISTEMA dará a la red, por rama, las relaciones de toma de cada extremo, la susceptancia a tierra, el número de fases y la corriente de la base física relativa a la nominal.
- RF-40: DONDE la arquitectura sea `csg2`, EL SISTEMA dará a la red, por nodo, el shunt activo y reactivo, la distancia eléctrica a la fuente, el residuo de la base física y, en una SED, su potencia nominal y sus pérdidas en vacío y en cortocircuito.
- RF-41: EL SISTEMA tomará cada rasgo de RF-39 y RF-40 del grafo y, si el grafo no lo trae, de la ficha del perfil de la empresa y, sin ella, de la NTP 370.400 del conversor.
- RF-42: SI un rasgo de RF-39 o RF-40 no está en el grafo ni en las fichas, ENTONCES EL SISTEMA lo marcará como «sin dato» en vez de suponer un valor.
- RF-43: CUANDO lea un proyecto para el gemelo, EL SISTEMA dejará en cada transformador y en cada línea los atributos de su tipo que nombra el catálogo de DIgSILENT (TypTr2: `strn`, `uktr`, `pcutr`, `pfe`, `curmg`, `dutap`, `ntpmn`, `ntpmx`; TypLne: `rline`, `xline`, `bline`, `InomAir`, `nlnph`), sin escribir los que no lea.
- RF-44: EL SISTEMA guardará con un modelo `csg2` las fichas con que calculó sus rasgos, para que dé los mismos rasgos en otro equipo o en Colab.
- RF-45: EL SISTEMA dará los mismos rasgos de RF-39 y RF-40 a una muestra y al grafo que se rehace de ella para evaluarla.
- RF-46: EL SISTEMA abrirá un modelo `csg` guardado antes de `csg2` y predecirá con él lo mismo que predecía.

Investigación del 2026-12-06 (propuestas P10 y P5): la puerta de la PINN solo miraba el error medio de tensión por familia;
la cola (el percentil 95 y el máximo de |ΔV|) y la barra de tensión mínima, que es la que decide la norma, no entraban. Y
la cobertura del intervalo conforme se calculaba con las barras de 4 familias de calibración, cuando las barras de una
familia están correlacionadas y la unidad que se puede tratar como intercambiable es la familia. Ninguna puerta baja.

- RF-47: CUANDO examine un candidato de la PINN, EL SISTEMA medirá en el conjunto de la prueba y en cada familia, para el candidato, la física y el modelo en uso, el percentil 95 y el máximo de |ΔV| en las barras medidas, además del error medio.
- RF-48: CUANDO examine un candidato de la PINN, EL SISTEMA medirá en cada episodio de la prueba la diferencia entre la tensión mínima del modelo y la de DIgSILENT en las barras medidas, y dará su media por familia.
- RF-49: DONDE el episodio traiga la cargabilidad de sus ramas leída en DIgSILENT, EL SISTEMA medirá el error de cargabilidad del modelo en esas ramas, en puntos porcentuales; SI no la trae, ENTONCES lo dejará sin dato, no a cero.
- RF-50: SI en alguna familia de la prueba el percentil 95 de |ΔV| del candidato supera el de la física, o el del modelo en uso, más allá de la tolerancia del error medio, ENTONCES EL SISTEMA no lo promoverá.
- RF-51: EL SISTEMA guardará la evaluación del candidato con la versión 2 de su esquema y leerá la de la versión 1 con las métricas de RF-47 a RF-49 sin medir.
- RF-52: CUANDO calibre el intervalo conforme, EL SISTEMA puntuará cada familia de calibración con el máximo de |e|/(σ+ε) de sus barras y episodios y tomará el cuantil conforme de esas puntuaciones.
- RF-53: SI las g familias de calibración no cumplen ⌈(g+1)·cobertura⌉ ≤ g, ENTONCES EL SISTEMA dirá cuántas hay y no publicará la cobertura, sin cambiar ese umbral.
- RF-54: DONDE la cobertura sea publicable, EL SISTEMA dará con cada predicción el intervalo del cuantil por familias y medirá en la prueba la fracción de familias con todas sus barras dentro.
- RF-55: EL SISTEMA guardará el informe conforme con la versión 2 de su esquema y abrirá un modelo de la versión 1 con su cuantil y su cobertura de antes.

### Ampliación del 2026-12-06: la PINN aprende por alimentador (P8)

Investigación del 2026-12-06 (propuesta P8). Cada episodio era una muestra del sistema entero: Pisco, con 4 583 barras y 21
alimentadores, una sola por flujo de DIgSILENT; el dominio de nodos (de la mitad del menor al doble del mayor) dejaba fuera a
las redes de otro tamaño, y la calibración conforme tenía 4 familias cuando hacen falta 9 para publicar su cobertura. Cortado
en la barra de su SET, cada alimentador es una muestra de 2 a 836 barras y su propia familia, sin horas nuevas de DIgSILENT.
Medido en Pisco (2026-12-06, CPU): con la tensión que el sistema da en su SET, cada subred da en sus barras la tensión del
sistema entero con 3·10⁻¹¹ p.u. de diferencia, y su flujo tarda de 0,001 a 0,004 s frente a 0,02 s del sistema.

- RF-56: DONDE la configuración del entrenamiento pida la muestra por alimentador, EL SISTEMA hará de cada alimentador de un episodio una muestra: su subred cortada en la barra de su SET, con una fuente equivalente en esa barra.
- RF-57: EL SISTEMA dará a la fuente equivalente de cada alimentador la tensión que DIgSILENT dio en la barra de su SET en ese episodio.
- RF-58: SI DIgSILENT no dio la tensión de la barra de la SET de un alimentador en un episodio, ENTONCES EL SISTEMA dejará fuera ese alimentador de ese episodio y dirá el motivo.
- RF-59: MIENTRAS la muestra sea por alimentador, EL SISTEMA dará a cada alimentador su propia familia, la de su episodio con la cabecera del alimentador.
- RF-60: MIENTRAS la muestra sea por alimentador, EL SISTEMA repartirá las particiones por episodio antes de cortar, con todos los alimentadores de un episodio en la partición de su episodio y la prueba como el sistema entero de su red.
- RF-61: DONDE el modelo se haya entrenado por alimentador, EL SISTEMA predecirá una red entera alimentador por alimentador, con la fuente equivalente de cada uno en la tensión de la física en la barra de su SET y la física en las barras que no son de ningún alimentador.
- RF-62: EL SISTEMA abrirá un modelo guardado sin la opción de muestra como uno entrenado por sistema.
- RF-63: CUANDO entrene en una GPU grande, EL SISTEMA pedirá la muestra por alimentador con una opción que la herramienta de entrenamiento admite.
- RF-64: EL SISTEMA quedará contrastado en la red de un sistema real: cada subred con la tensión que el sistema da en su SET tendrá en sus barras la tensión del sistema entero con 10⁻⁶ p.u. o menos, y su flujo tardará menos que el del sistema entero.

### Ampliación del 2026-12-06: la PINN por fases, `csg3f` (P7)

Investigación del 2026-12-06 (`<repositorio>/datos/registros/puertas/puertas_0512/pinn/investigacion_pinn.md`, sección 1.3 y propuesta P7). La
física de `csg` y `csg2` es equilibrada de secuencia positiva: un episodio con `iopt_net = 1` se bloquea
(`contratos_fisicos`), la base de la PINN resuelve el sistema equilibrado y la salida es una tensión por barra. Las redes
con ramas de una y dos fases, como la de un sistema real con 1 057 ramas así (082, ampliación del 2026-12-03), no enseñan a
la PINN. `csg3f` es una arquitectura nueva y opcional; `csg` y `csg2` no cambian.

- RF-69: DONDE la arquitectura sea `csg3f`, EL SISTEMA tomará como base física de la PINN el flujo por fases del gemelo (RF-21), y el equilibrado solo si el grafo no trae sus fases.
- RF-70: DONDE la arquitectura sea `csg3f`, EL SISTEMA dará tres tensiones y tres ángulos por barra y solo corregirá las fases que la barra tiene, dejando las demás en su base.
- RF-71: DONDE la arquitectura sea `csg3f`, EL SISTEMA medirá el término de datos en cada fase medida y el término físico con el balance de potencia de cada fase de cada barra, con la secuencia cero de cada rama.
- RF-72: MIENTRAS juzgue un modelo `csg3f`, EL SISTEMA tomará como tensión de cada barra la mínima de sus fases y juzgará cada rama por la corriente de su fase más cargada (RF-22).
- RF-73: DONDE la arquitectura sea `csg3f`, EL SISTEMA enseñará con un episodio de flujo desequilibrado cuyo grafo trae las letras de fase; para `csg` y `csg2` lo seguirá bloqueando.
- RF-74: SI un episodio de una red con ramas de una o dos fases no trae la tensión de cada fase, ENTONCES EL SISTEMA no lo usará para `csg3f` y dirá por qué.
- RF-75: SI un episodio de una red con ramas de una o dos fases se calculó con el flujo equilibrado, ENTONCES EL SISTEMA no lo usará para `csg3f` y dirá por qué.
- RF-76: CUANDO lea los resultados de un flujo para el gemelo, EL SISTEMA guardará con el episodio la tensión de cada fase de cada barra que dé DIgSILENT, además de la de siempre.
- RF-77: EL SISTEMA abrirá los modelos y los episodios guardados antes de `csg3f` y calculará con ellos lo mismo que antes.
- RF-78: SI un paquete de Colab se preparó para `csg3f` y se pide entrenarlo con otra arquitectura, o al revés, ENTONCES EL SISTEMA lo rechazará antes de entrenar.
- RF-79: EL SISTEMA dará la misma base por fases a una muestra y al grafo que se rehace de ella para evaluarla.

### Ampliación del 2026-12-06: el control Volt/VAR en el gemelo (P6)

Investigación del 2026-12-06 (`<repositorio>/datos/registros/puertas/puertas_0512/pinn/investigacion_pinn.md`, §1.3 y propuesta P6). Un episodio con
tomas automáticas (`iopt_at`), bancos con escalón automático (`iopt_asht`) o reguladores (`ElmVoltreg`) se bloqueaba
entero: la lectura solo traía la posición escrita y el regulador no era rama. El gemelo nunca veía el control Volt/VAR, que
MAPDN y los trabajos de control Volt/VAR sobre grafo señalan como la parte con más valor. La lectura deja ahora el estado
que calculó DIgSILENT como dato fijo del grafo, en su versión 4. La campaña del 06-12 se capturó con la versión 3 y su
conjunto no puede encoger. El oráculo de la conversión no cambia: el DGS sigue escribiendo los reguladores en su toma
neutra (ver «Fuera de alcance»).

- RF-65 a RF-68: no se usan (quedaron libres al integrar las ampliaciones del 2026-12-06, que se numeraron por separado).
- RF-80: CUANDO lea un proyecto para el gemelo, EL SISTEMA dejará en cada transformador y en cada regulador, junto a la posición de toma escrita, la posición que resulta del flujo de carga de DIgSILENT.
- RF-81: CUANDO lea un proyecto para el gemelo, EL SISTEMA dejará en cada banco, junto al escalón escrito, el escalón en servicio que resulta del flujo.
- Aclaración de RF-81: la barra del banco suma la potencia reactiva del escalón efectivo; con el escalón escrito, la misma que en la versión 3.
- RF-82: EL SISTEMA representará cada regulador de tensión con tipo como una rama de su barra de fuente a su barra de carga, con la impedancia serie de su tipo y la relación de su posición de toma efectiva en el lado de carga.
- RF-83: EL SISTEMA calculará la relación de una toma con la posición efectiva cuando el grafo la traiga, y con la escrita cuando no la traiga.
- RF-84: SI el flujo de DIgSILENT movió tomas o escalones (`iopt_at` o `iopt_asht`) y el grafo no trae la posición o el escalón efectivo de alguno, ENTONCES EL SISTEMA no enseñará con ese episodio y nombrará el equipo al que le falta.
- RF-85: EL SISTEMA leerá y entrenará los episodios con el grafo de la versión 3 con la misma muestra que antes de la versión 4, sin quitar ninguno del conjunto de entrenamiento.
- RF-86: SI un modelo se entrenó con la versión 3 del grafo y la red trae un regulador o un estado efectivo distinto del escrito, ENTONCES EL SISTEMA no usará ese modelo en esa red y dirá que su versión no la cubre.
- RF-87: CUANDO un agente mueva una toma en el gemelo, EL SISTEMA moverá la posición con que se calcula su relación.
- RF-88 a RF-89: no se usan (quedaron libres al integrar las ampliaciones del 2026-12-06, que se numeraron por separado).

### Ampliación del 2026-12-06: más familias reales para la PINN (P2)

Investigación del 2026-12-06 (P2). La matriz de escenarios del gemelo vive en la 024 (RF-11, RF-12, cumplida, que no crece)
y en la 027 (RF-4); esta ampliación la extiende aquí. El examen del modelo en uso tenía 4 familias de calibración, y la
cobertura conforme solo se publica con g ≥ 9 (⌈(g+1)·0,9⌉ ≤ g). La demanda sola no da familias, porque sus puntos comparten
la del estado topológico; las dan los estados de la red que el operador puede tener de verdad. La N-1 de la 024 abría
tramos (`ElmLne.outserv`), que el operador no puede abrir donde no hay maniobra. Meta: más de 150 familias de al menos 5
redes, con 18 o más de validación.

- RF-90: (amplía 024:RF-11 y 027:RF-4) EL SISTEMA aplicará a cada estado de la matriz del gemelo (el intacto, cada maniobra y cada obra) los factores de demanda del hipercubo latino del valle medido a la punta, con la semilla del perfil.
- RF-91: (enmienda 024:RF-11) EL SISTEMA abrirá en la N-1 de la matriz solo acopladores e interruptores de cubículo cerrados de la red; nunca un tramo sin punto de maniobra, un transformador ni un enlace ya abierto.
- RF-92: DONDE haya obras de la escalera de los alimentadores (bancos, cambio de sección, terna, regulador y transferencia), EL SISTEMA las añadirá a la matriz como contrafactuales, cada una construida con el guion de las obras en una copia propia del proyecto que se borra al terminar.
- RF-93: EL SISTEMA armará cada escenario de la matriz con la red importada y sus obras sobre barras y tramos que existen, sin añadir SED ni cargas, y dejará su resultado a DIgSILENT.
- RF-94: (amplía 024:RF-12) EL SISTEMA añadirá a la familia de un episodio la huella de su maniobra y de su obra, para que cada variante sea su propia familia y sus puntos de demanda caigan en la misma partición.
- RF-95: EL SISTEMA dejará igual la familia de un episodio sin maniobra ni obra de la matriz (el caso base y los episodios ya guardados), para que los modelos anteriores conserven su genealogía (060:RF-3).
- RF-96: EL SISTEMA llevará la versión del reparto por familias en la huella de toda familia de una variante de la matriz.
- RF-97: EL SISTEMA preseleccionará los escenarios que manda a DIgSILENT con la incertidumbre del oráculo en uso o, sin él, con el flujo por fases en lote de RF-25, tomando una variante de cada familia antes que la segunda de ninguna y descartando las que dejan sin tensión toda la carga.
- RF-98: EL SISTEMA contará las familias y los escenarios que daría la matriz sobre el grafo de una red real, sin DIgSILENT.

### Ampliación del 2026-12-06: OpenDSS también resuelve por fases (motores abiertos)

Orden del usuario del 2026-12-06: «¿Por qué OpenDSS no está operativo? Debería estar en funcionamiento: los motores de
código abierto no están operativos y se supone que ellos también calculan». OpenDSS (dss-python) estaba instalado y solo
resolvía la red equilibrada (083:RF-16); el flujo por fases del gemelo era solo power-grid-model, que no tiene ramas de una
o dos fases (issue 1691) y las modela trifásicas con su secuencia cero. El Plan Maestro (§6) elige el motor abierto por la
capacidad del estudio: OpenDSS para la distribución por fases y el desequilibrio. Un motor abierto no valida su propio
cálculo: se compara con otro armado aparte, con la fórmula de la caída por fases y con DIgSILENT.

- RF-99: EL SISTEMA resolverá el flujo por fases del gemelo también con OpenDSS, con cada rama con solo las fases que trae
  el grafo, y dará la misma solución que con power-grid-model: la tensión de la peor fase de cada barra, la de cada fase
  y la corriente de la fase más cargada de cada rama.
- RF-100: CUANDO se pidan muchas demandas sobre la misma red con OpenDSS, EL SISTEMA armará el circuito una vez y
  cambiará solo las cargas de cada demanda.
- RF-101: EL SISTEMA resolverá el flujo por fases con el motor que diga el pedido, la clave `escalera.motor_oraculo` del
  perfil o `CSG_MOTOR_FLUJO` (`pgm`, `dss` o `auto`), y con power-grid-model si ninguno lo dice.
- RF-102: EL SISTEMA dirá en cada solución del gemelo y en cada medida del oráculo de obras qué motor la calculó.
- RF-103: SI el motor por fases pedido no está instalado, ENTONCES EL SISTEMA lo dirá en los avisos y resolverá con el
  otro motor por fases, y sin ninguno con el flujo equilibrado.
- RF-104: EL SISTEMA dará una herramienta que mida los dos motores por fases sobre la misma red y la misma demanda:
  segundos por flujo y por lote, diferencia máxima y media de la tensión de cada fase en las barras de media, ramas por
  encima del 100 % con cada uno y, si la lectura trae la tensión de cada fase que dio DIgSILENT, la diferencia de cada
  motor con ella.
- RF-105: MIENTRAS la medición de RF-104 en una red real no muestre a OpenDSS igual o más cerca de DIgSILENT que
  power-grid-model, EL SISTEMA mantendrá power-grid-model como motor por fases por defecto.

### Ampliación del 2026-12-09: la PINN equilibrada y la por fases, cada una en su ranura

Auditoría del 09-12: la PINN equilibrada (`csg`, `csg2`) y la por fases (`csg3f`) se anotaban las dos como «pinn» en el
registro común y compartían el puntero `promovido.json` del gemelo: la última promovida sustituía a la otra. La web
buscaba además un registro «pinn_fases» que nadie escribía, y el panel de reentreno no encontraba el modelo por fases en
uso.

- RF-106: EL SISTEMA guardará la PINN equilibrada y la por fases en ranuras distintas, cada una con su nombre en el
  registro común («pinn» y «pinn_fases»), su puntero de modelo en uso y su historial, de modo que promover, retirar o
  volver al anterior en una no cambie el modelo en uso de la otra.
- RF-107: SI el puntero común de antes del 2026-12-09 tiene una PINN por fases, ENTONCES EL SISTEMA la tomará como el
  modelo en uso de la ranura por fases y tomará como equilibrada la última equilibrada de su cadena de anteriores, y lo
  dejará escrito así en la primera promoción o retirada.
- RF-108: CUANDO el gemelo, el oráculo de obras, el agente en sombra o el arranque de la calibración pidan la PINN para
  una red, EL SISTEMA dará la por fases si la red tiene barras o cargas de una o dos fases, la equilibrada si no, y la
  otra ranura si la que toca está vacía.
- RF-109: EL SISTEMA contará en los criterios de reentreno el modelo en uso de cada familia de la PINN con la ranura de
  RF-106 y la deducción de RF-107, sin que una familia cuente el modelo de la otra.

Ampliación del 2026-12-09: la concordancia de RF-18 medida con las 466 variantes de las corridas reales daba 0,604
(Wilson 0,555). De los 140 falsos factibles, 102 eran de NA203 (Nasca): terna o sección sobre la mitad «X(1)» de un tramo
que partió una carga nueva. DIgSILENT graba la obra con las cargas apartadas y la lleva al tramo entero
(`obras_pf._Plan.tramo`); la mitad, que crea la variación de la carga, se quedaba con su circuito (SEC_1091_1046727(1) al
190 % en las 147 medidas). El oráculo reforzaba las dos mitades.

- RF-110: CUANDO una terna o una sección pida la mitad «X(n)» de un tramo que una carga nueva partió al conectarse (comparte
  con «X» la barra que creó la carga, `NODE_T_` o la de una carga nueva), EL SISTEMA la aplicará en el oráculo como
  DIgSILENT: en «X» una vez, y la mitad seguirá con su conductor y su circuito, y lo dirá. Otra «X(n)» de la red se
  cambia como cualquier tramo.
- RF-111: SI el oráculo no puede aplicar una obra de la variante como DIgSILENT (un tramo, una rama o un transformador que
  no está en su grafo, un conductor o una potencia sin datos), ENTONCES EL SISTEMA no la dará por buena y dirá en su
  motivo qué no pudo modelar; la falta de un dato nunca será un «cumple».
- RF-112: CUANDO la web guarde una variante medida (087:RF-17), EL SISTEMA guardará además lo medido en DIgSILENT (si cumplió
  con la máxima, la carga máxima, la tensión mínima y máxima de media y la fracción de los sorteos), la versión del
  oráculo que la juzgó y la fecha, y la concordancia de RF-17 se dará también por versión del oráculo; las filas de antes
  quedan como estaban, en «sin versión».
- RF-113: SI una variante cumplió con la máxima en DIgSILENT y sus sorteos no se midieron, ENTONCES EL SISTEMA no la guardará
  como medida: no es un «no cumple» de DIgSILENT.

Ampliación del 2026-12-09 (c): la reevaluación fuera de DIgSILENT de las variantes medidas (T35) deja tres causas del
oráculo y una decisión del integrador. (1) En NA203 ninguna variante con la mitad partida llegaba a la máxima: la mitad es
el mismo tramo físico que partió la carga y la obra debe llegar a las dos mitades (T34). (2) En NA205 el regulador de
SEC_1091_305835 tiene su «desde» aguas abajo: el oráculo escalaba el lado de la fuente y subía barras de 1,041 a 1,065 p.u.
(«sale de los límites»), con DIgSILENT en 0,97 de mínima. (3) En la red unida de Pisco, el oráculo juzgaba barras de otro
alimentador (SI112 al evaluar PA217 o AL209: «13062 sale de los límites 0,972→0,895») que DIgSILENT no mide
(`obras_pf.medida_para_criterio` mide el alimentador, sus vecinos de maniobra y las barras de las cargas nuevas).

- RF-114: CUANDO una terna o una sección pida un tramo «X» que una carga nueva partió al conectarse, o su mitad «X(n)», EL
  SISTEMA aplicará la obra a las dos mitades, en DIgSILENT (`obras_pf.py` la graba en «X» y en «X(n)» con la variación de
  la carga que creó la mitad activa) y en el oráculo (refuerza «X» y «X(n)» igual), y lo dirá. Aclaración de RF-110: la
  mitad deja de seguir «con su conductor y su circuito»; el resto de RF-110 (una vez por tramo, otra «X(n)» de la red se
  cambia como cualquier tramo) sigue.
- RF-115: CUANDO el oráculo aplique un regulador nuevo o la consigna de uno existente sobre una rama, EL SISTEMA regulará el
  lado de la rama que no lleva a la fuente (aguas abajo), con la tensión de la barra de ese lado, sea su «desde» o su
  «hasta».
- RF-116: SI el oráculo tiene las barras de media de cada alimentador, ENTONCES EL SISTEMA juzgará la variante solo con lo
  que DIgSILENT mide: las barras del alimentador, de sus vecinos de maniobra y de los alimentadores de sus obras, las de las
  cargas nuevas y los tramos con un extremo en ellas; sin ese mapa juzga como antes, la red entera de su grafo. Una
  barra que no está en el mapa se juzga siempre: solo quedan fuera las de los otros alimentadores.
- RF-117: CUANDO el oráculo juzgue una variante, EL SISTEMA no dará por «sale de los límites», «baja más» ni «se carga
  más» una barra o un tramo que crea la variación de una carga nueva al conectarse (su ramal y su SED, del nodo de la
  carga hasta su barra de media): en DIgSILENT no existen en «Sin proyecto». La barra de media de la carga se juzga como
  siempre. LL202 (2026-11-27), AL105 (2026-12-03), CA101 y CHN102 (2026-11-05): «NODE_SEN0001 sale de los límites:
  0,993 → 0,940» en el oráculo, aceptada en DIgSILENT.
- RF-118: CUANDO se compruebe la concordancia de RF-18, EL SISTEMA la juzgará con las filas de la versión vigente del
  oráculo (`por_version` de RF-112), con al menos 200 filas y la cota inferior de Wilson de 0,95 o más; las filas de las
  versiones anteriores y las «sin versión» se informarán sin decidir. SI la versión vigente tiene menos de 200 filas,
  ENTONCES la comprobación fallará y dirá cuántas faltan; nunca se omite por ello. La puerta de integración del
  2026-12-09 caía con 0,604 (Wilson 0,555) en 396 filas, todas de oráculos anteriores a las correcciones de RF-110 a
  RF-117.
- RF-119: CUANDO una obra de terna caiga en un tramo, EL SISTEMA (oráculo) le sumará un circuito, como `obras_pf._terna`
  (`nlnum` n → n + 1), con los circuitos que el tramo ya tenga en la red leída y los que sumen otras ternas de la misma
  variante; el conductor de todos cambia solo si el de la obra lleva más corriente que el que el tramo tiene ya
  (042:RF-99). La sección cambia el conductor de todos sus circuitos. NA203 (2026-12-09): con dos o tres ternas sobre la
  misma troncal el oráculo partía la impedancia por dos con cada una (1/8 con tres, frente a 1/4 en DIgSILENT).
- RF-120: CUANDO el oráculo juzgue las barras de las cargas nuevas, EL SISTEMA juzgará también las barras de media de
  la SED de cada una (`nombre_pf(sed)` y `nombre_pf('NODE_' + sed)`) si existen en el grafo con más de 1 kV, como
  `obras_pf.barras_propias_de_cargas` (042:RF-123). NA203: DIgSILENT rechazaba por NODE_PREDIO_… y el oráculo solo
  miraba la barra de enganche.
- RF-121: CUANDO una variante lleve un regulador, EL SISTEMA (oráculo) llevará la barra regulada a la banda de la
  consigna (± `BANDA_TENSION_PU`) por tomas de `rango_pct / pasos`, la primera que entre, y no más allá del rango, como el
  ElmVoltreg que construye `obras_pf.py`. NA203: el oráculo dejaba la barra en 1,000 p.u. y DIgSILENT en la primera toma
  sobre 0,99; 49 falsos factibles de 70, todos con regulador.
- RF-122: CUANDO una terna o una sección cambien un tramo, EL SISTEMA (oráculo) cambiará también su susceptancia en
  derivación: la del tipo nuevo (`bline`, mitad en cada extremo) por el número de circuitos, como el ElmLne releído.
- RF-123: CUANDO una terna no traiga `cambia_tipo` para un tramo y sí `tipo` o `tipo_cable`, EL SISTEMA (oráculo)
  elegirá el conductor como `obras_pf._conductor_de_terna`: el de cable en un tramo de cable y el aéreo en los demás,
  solo si lleva más corriente. El tramo es de cable si la red leída lo dice y, si no, si la susceptancia de su tipo está
  más cerca (en escala logarítmica) de la del cable de la obra que de la del aéreo.
- RF-124: (Pisco, 2026-12-12) CUANDO la concordancia lea una medida de DIgSILENT de una variante, EL SISTEMA le dará su
  clase (`reglas_conversor.clase_de_medida`: cumple, no cumple, no aplicada, carga nueva sin tensión, error al crear la
  obra) y contará «no aplicada» y «carga nueva sin tensión» como rechazo de DIgSILENT, es decir, como falso factible si
  el oráculo la aprobó; dirá cuántas filas hay de cada clase. SI la obra no se pudo crear, ENTONCES la fila no entrará:
  no juzga ni al oráculo ni a DIgSILENT. Las filas anteriores, sin la medida, no cambian ni su huella. (En Pisco, 299
  aciertos de 563, cota de Wilson 0,490, con 241 falsos factibles; las 57 no aplicadas y las 18 sin tensión del 12-12 no
  se contaban.)
- RF-125: (Nasca, 2026-12-13) CUANDO el oráculo mida un sorteo que trae el factor de cada alimentador, EL SISTEMA
  escalará la carga existente de cada barra por el factor de su alimentador, solo en el alimentador evaluado y los de sus
  obras, y dejará las demás cargas en su máxima y las centrales sin escalar, como `obras_pf._Sorteo.escalar` (el `scale0`
  de las ElmLod del plan). En la versión 2026-12-09.5, 39 de los 64 falsos factibles eran de sorteos, 35 de ellos de
  NA205: el oráculo escalaba toda la red por la media de los factores del sistema (0,5-0,8) y DIgSILENT ponía NA205 a su
  propio factor, negativo en el flujo inverso (-0,09 a -0,19), con sus cargas nuevas a 1,050-1,054 p.u.
- RF-126: CUANDO la barra de una carga nueva esté en baja tensión, EL SISTEMA (oráculo) la juzgará con la tensión de la
  barra de media de su SED, la del lado de alta de su transformador, con el nombre de la de baja, como
  `obras_pf.medida_para_criterio` (042:RF-191); ninguna barra de baja se juzgará por sí misma.
- RF-127: CUANDO el oráculo calcule la fracción de sorteos que cumplen, EL SISTEMA aplicará la regla de DIgSILENT: la
  primera etapa de `sorteos_etapa`, el resto solo si queda entre `sorteos_decide_no` y `sorteos_decide_si` (042:RF-87) y
  la parada en cuanto los fallos pasan de los que admite `cumplimiento` (025:RF-72), y dirá cuántos sorteos se usaron y
  el factor y los motivos de cada sorteo que falla.
- RF-128: CUANDO el plan con que DIgSILENT confirmará lleve `parada_bayesiana` (087:RF-8), EL SISTEMA (oráculo)
  cortará sus sorteos con la misma parada bayesiana, con la regla de RF-127; la web le pasará el mismo valor que pone en
  el plan.
- RF-129: CUANDO DIgSILENT vaya a juzgar la escalera con la norma (`objetivo_absoluto`, 098:RF-60: desde sus obras),
  EL SISTEMA (oráculo) la juzgará igual, en la máxima, en los sorteos, en el valle y en lo que explora con el flujo
  físico: lo que ya violaba y sigue violando también rechaza. (IN113, Ica, 2026-12-12: «sigue sobre su límite» en
  DIgSILENT y «cumple» en el oráculo.)
- RF-130: CUANDO la escalera guarde una variante medida en `variantes_medidas.jsonl`, EL SISTEMA guardará en `cumple`
  si cumplió en DIgSILENT con el criterio de hoy (la máxima, la fracción de sorteos del perfil y el valle), sin su costo,
  y aparte si era factible (con costo) y si es definitiva en el horizonte; las filas de antes, sin esos campos, se leerán
  como estaban. (La que cumplía sin costo unitario contaba como falso factible del oráculo.)
- RF-131: CUANDO la escalera guarde una variante medida, EL SISTEMA guardará el primer motivo por el que no cumple en
  cada lado (oráculo y DIgSILENT): su clase, su valor con la variante y su unidad y, si lo da, el de «Sin proyecto»,
  sin nombres de barras ni tramos (087:RF-17); `None` en el lado que cumple.
- RF-132: CUANDO un alimentador medido en su subred (RF-24) pida la tensión de su SET con una demanda, EL SISTEMA la
  tomará del flujo del sistema entero que otro alimentador ya pidió con esa misma demanda y esas cargas nuevas, y cada
  flujo del sistema guardará la tensión de todas las barras de SET. (Chincha, 2026-12-13: 1292 flujos en 953 s; cada
  alimentador repetía el mismo flujo del sistema, de 0,6 s, por cada demanda sorteada.)
- RF-133: CUANDO el oráculo dé por cumplida una variante, EL SISTEMA la juzgará también en el peor caso de su error
  frente a DIgSILENT (la tensión de media más baja y más alta en `escalera.margen_oraculo_pu` y la carga más alta en
  `escalera.margen_oraculo_carga_pct`, del perfil; sin ellos, 0,005 p.u. y 2 %), con la máxima y con sus sorteos, y la
  marcará «dudosa» si en ese peor caso no cumple. (Usuario, 2026-12-15: «para pasar de 77 % al 100 %». De los 64 falsos
  factibles de la versión 2026-12-09.5, LL204 quedó en DIgSILENT a 0,9493 p.u. con 0,9501 del oráculo, NA205 e IN113 al
  101-102 % de carga con el oráculo bajo el 100 %, y PE104 con la 2026-12-13.2 cumplió en el 91 % de los sorteos de
  DIgSILENT y en todos los del oráculo.)
- RF-134: MIENTRAS una variante sea dudosa, EL SISTEMA la mantendrá en el orden por costo de las que cumplen, para que
  DIgSILENT la confirme o la rechace, sin darla por segura.
- RF-135: CUANDO la escalera guarde una variante medida, EL SISTEMA guardará si el oráculo la dio por dudosa y la carga
  máxima que calculó, fuera de los rasgos del modelo de obras, y la concordancia de RF-18 contará las dudosas aparte, sin
  aciertos ni fallos, con su número y su tasa.
- RF-136: CUANDO una variante lleve un regulador, EL SISTEMA (oráculo) juzgará su carga como la de un elemento más: la
  corriente de su tramo frente a la corriente nominal de su unidad. (AL209, Pisco, 2026-12-10: DIgSILENT rechazó tres
  variantes con regulador por una carga de 1 535 a 1 673 % y el oráculo, que solo juzgaba las líneas, las daba por
  buenas.)
- RF-137: (usuario, 2026-12-16: «mide las 200 variantes y sube main») CUANDO se pida medir la concordancia de un
  proyecto, EL SISTEMA medirá en DIgSILENT, sin aplicar ninguna obra ni tocar las que ya tiene, las variantes que el
  oráculo vigente juzga para cada alimentador con cargas nuevas (primero las que da por buenas, luego las demás),
  guardará cada tanda en cuanto se mide y parará al llegar al número pedido de filas de esa versión (RF-118).
- Aclaración de RF-137 (Chincha, CA101, 2026-12-16: 27 variantes medidas y 0 contadas): no se miden las dudosas
  (RF-135), que no cuentan en la concordancia, ni una variante con los mismos rasgos que otra ya medida de esa versión
  en el mismo alimentador; el registro dice cuántas de cada una se saltaron.
- Aclaración de RF-137 (usuario, 2026-12-16: «mide en cargas nuevas y sube main»; Chincha, CA105: con sus obras «Con
  proyecto» ya cumplía y no se medía ninguna variante): las variantes se miden como en «Cargas nuevas», con las obras
  de la escalera del alimentador apartadas durante la medida y devueltas al terminar; las del operador no se tocan. El
  oráculo las juzga sin esas mismas obras, para que los dos lados midan la misma red. La comprobación previa de «ya
  cumple con sus obras» (042:RF-149) no corta la medida de la concordancia, y una carga nueva que el operador apartó
  (042:RF-201) queda desactivada en DIgSILENT mientras se mide, como ya lo está en el oráculo.
- RF-138: EL SISTEMA (oráculo) juzgará en el valle solo las variantes con bancos, como DIgSILENT (042:RF-120, usuario,
  2026-11-30: «solo debería ser del valle solo para bancos»); las demás, con la máxima demanda y sus sorteos. (Chincha,
  2026-12-17: el oráculo rechazaba por el valle una terna y dos secciones con regulador que DIgSILENT daba por buenas.)
- RF-139: CUANDO se mida para la concordancia, EL SISTEMA no guardará ninguna alternativa como elegida del alimentador ni
  volverá a medir su obra aplicada: medir no decide obras.
- RF-140: EL SISTEMA (oráculo) calculará en lote los sorteos de cada variante, medirá una sola vez la red sin obras de cada
  demanda y dará el mismo juicio que de uno en uno. (Chincha, CA105, 2026-12-17: de 755 a 200 s con los mismos 56
  veredictos; los 755 s incluían el medidor de tiempos y 194 s de la búsqueda en sombra, que al medir no se hace.)
- RF-141: CUANDO se mida para la concordancia, EL SISTEMA medirá en DIgSILENT todas las variantes pedidas con sus sorteos,
  sin parar por tener bastantes alternativas, en órdenes de hasta 15: cada orden vuelve a leer la red entera.
- RF-142: EL SISTEMA (oráculo) juzgará cada sorteo con el factor de cada alimentador igual que juzga la máxima: la barra
  de baja de una carga nueva con la de media de su SED (042:RF-191), el objetivo absoluto (098:RF-60) y el peor caso de
  su error (RF-133).
- RF-143: (21-12: el paquete de la PINN por fases cayó con `MemoryError` al cargar el búfer entero) EL SISTEMA leerá los
  episodios del búfer de uno en uno al sacar sus muestras.
- RF-144: (29-12, medición de la concordancia en un sistema real) CUANDO una variante no cabe en la subred del
  alimentador, EL SISTEMA la juzgará con el sistema entero en el «sin» y en el «con», en la máxima, en los sorteos y en
  valle, sin contar los tramos de los demás alimentadores. Con el «sin» de la subred y el «con» del sistema, los tramos de
  otro alimentador que ya estaban sobrecargados contaban como culpa de la obra.
- RF-145: (29-12) CUANDO DIgSILENT mida una variante, EL SISTEMA leerá también la carga de los reguladores en servicio de
  cada alimentador medido y la juzgará con el límite de los demás elementos, como el oráculo (RF-136). Sin ella, una obra
  con el regulador en un tramo de dos ternas se daba por buena con el regulador por encima de su nominal.
- RF-146: (29-12) SI el oráculo no puede aplicar una obra de la variante, también un enlace o una migración sin su
  geometría, ENTONCES EL SISTEMA lo dirá, no la dará por buena (RF-111) y la marcará «dudosa», para que la decida
  DIgSILENT (RF-134). Se medía la red sin la obra y se guardaba como el resultado de la obra.

## Fuera de alcance

- RF-147: CUANDO se pida la concordancia del oráculo, EL SISTEMA juzgará primero con la versión vigente las obras que
  DIgSILENT ya midió en todos los espacios del equipo, de cualquier sistema, con los límites de su plan y la red de su misma
  huella, contará cada obra una vez, dirá cuántas quedan fuera y por qué motivo sin mirar el veredicto del oráculo, y medirá
  en DIgSILENT solo las que falten para el objetivo (2026-12-29: corregir el oráculo obligaba a medir otra vez las 200).
- RF-148: SI una medida guardada dio por buena una obra con regulador sin leer la carga del regulador, ENTONCES EL SISTEMA no
  la reutilizará en la escalera, no la usará para entrenar ni la contará en la concordancia, y la medirá de nuevo cuando haga
  falta (2026-12-29: cinco medidas guardadas volvieron como buenas con el regulador al 109 %).
- RF-149: CUANDO lea en DIgSILENT la red para el oráculo, EL SISTEMA calculará antes el flujo del caso que lee, para que cada
  barra lleve su tensión medida y cada regulador su toma, sea cual sea el caso que estaba abierto.
- RF-150: SI una carga tiene factor de escala 0, ENTONCES EL SISTEMA la contará sin demanda en la red del oráculo y en todo
  cálculo que lea su potencia de DIgSILENT.
- RF-151: EL SISTEMA dará, en el flujo por fases, la corriente que pasa por cada rama con toma o regulador, sin la que
  circula entre las dos admitancias de su circuito equivalente.
- Los reguladores con su tomas en movimiento: el DGS los escribe en la toma neutra, y así se calculan.
- Cambiar el DGS: el escritor no cambia. Su demanda solo cambia cuando la corrección de RF-11 da otro factor.
- La calibración de «Sin proyecto», que sigue en DIgSILENT (specs 006, 015, 035).
- El PINN del gemelo (045) en `csg` y `csg2`: su física base sigue siendo el flujo equilibrado de ``ModeloMallado``. La
  base por fases es solo la de la arquitectura `csg3f` (RF-69 a RF-79), con su propio entrenamiento (T24).
- Jackknife+ y la validación cruzada conforme por familias (Barber, Candès, Ramdas y Tibshirani, 2021) para el intervalo
  de la PINN: piden reajustar la red sin cada familia o pliegue, un entrenamiento por pliegue que va con el de Colab
  (spec 113). La puerta calibra por familias con la partición de RF-52.
- Los transformadores de una o dos unidades como tales: power-grid-model no los tiene (issue 1691) y van como estrella-estrella
  trifásica con la carga en sus fases, como en RF-6.
- OpenDSS con los transformadores como `Transformer` de OpenDSS, el QSTS y los armónicos (Plan Maestro §6): en RF-99 los
  transformadores son ramas con su Z1 y su Z0, como en power-grid-model, para que la diferencia medida sea solo la de las
  fases de las ramas.

## Relación con otras specs

- Deja sin efecto la exclusión de 057 («el oráculo sigue siendo equilibrado»), que al estar cumplida no crece.
- Se apoya en 054:RF-7 y usa la corrección de 080:RF-43 y RF-45, de la que depende: se integra después de la 080.
- La 081 decide qué hace la importación con el veredicto; esta spec, cómo se calcula el veredicto.

## Criterios de aceptación

- Un modelo sintético con un elemento de cada clase cuadra su recuento, en las dos disposiciones de export.
- Un ramal monofásico da en su fase una caída mayor que el flujo equilibrado.
- TI09 y C+æ02 reimportados y en Caso base, con su demanda ya corregida con este flujo.

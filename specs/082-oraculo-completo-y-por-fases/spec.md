# Spec 082 — El oráculo calcula todo lo del modelo, y por fases

Estado: aprobada · Fecha: 2026-11-03 · Ampliada: 2026-12-03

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

## Fuera de alcance

- Los reguladores con su tomas en movimiento: el DGS los escribe en la toma neutra, y así se calculan.
- Cambiar el DGS: el escritor no cambia. Su demanda solo cambia cuando la corrección de RF-11 da otro factor.
- La calibración de «Sin proyecto», que sigue en DIgSILENT (specs 006, 015, 035).
- El PINN del gemelo (045): su física base sigue siendo el flujo equilibrado de ``ModeloMallado``; pasarla a fases cambia
  lo que aprende y va con su propio entrenamiento.
- Los transformadores de una o dos unidades como tales: power-grid-model no los tiene (issue 1691) y van como estrella-estrella
  trifásica con la carga en sus fases, como en RF-6.

## Relación con otras specs

- Deja sin efecto la exclusión de 057 («el oráculo sigue siendo equilibrado»), que al estar cumplida no crece.
- Se apoya en 054:RF-7 y usa la corrección de 080:RF-43 y RF-45, de la que depende: se integra después de la 080.
- La 081 decide qué hace la importación con el veredicto; esta spec, cómo se calcula el veredicto.

## Criterios de aceptación

- Un modelo sintético con un elemento de cada clase cuadra su recuento, en las dos disposiciones de export.
- Un ramal monofásico da en su fase una caída mayor que el flujo equilibrado.
- TI09 y C+æ02 reimportados y en Caso base, con su demanda ya corregida con este flujo.

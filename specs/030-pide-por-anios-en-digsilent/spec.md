# Spec 030 — Los años del PIDE en casos y escenarios de DIgSILENT

Estado: aprobada (2026-12-03: RF-16 a RF-20, falta T4) · antes cumplida (revisión 033 del 2026-10-29) · pedida por el usuario el 2026-10-28 («para ser más organizados, estos años 0, 4, 8, 12, 16
y 20 en DIgSILENT se crean en carpetas, y de la misma manera en escenarios de operación»; «es
porque habrá casos sin proyecto, con proyecto y con cargas nuevas, e igual para escenarios de
estudio, en cada año propuesto»).
La proyección econométrica con variables exógenas, que la 029 dejó para «la 030», pasa a la 031.

## Por qué

El PIDE (024:RF-51, RF-53) escalaba la demanda de cada año en memoria y la devolvía al terminar:
el proyecto no guardaba nada, y para ver en DIgSILENT la red del año 12 había que rehacerlo a
mano. Con un caso y un escenario por año, ordenados en su carpeta, el operador abre cualquier
año, mira su flujo y sus problemas, y las obras de ese año se prueban en él.

## Requisitos

- RF-1: CUANDO se ejecute el PIDE, EL SISTEMA creará en la carpeta de casos de estudio del
  proyecto una carpeta «PIDE» con una carpeta por año del horizonte («Año 00», «Año 04»…), y en
  cada una los casos «Sin proyecto», «Cargas nuevas» y «Con proyecto», copias de los del proyecto
  (los de su año de medición, si los hay); el que no exista en el proyecto no se crea.
- RF-2: EL SISTEMA creará en la carpeta de escenarios de operación la misma estructura, «PIDE» y
  una carpeta por año, con un escenario por caso con su mismo nombre, y lo dejará activo en él.
- RF-8: EL SISTEMA marcará las copias de cada año con su propio papel, para que no se confundan
  con los casos del proyecto.
- RF-3: EL SISTEMA escribirá en el escenario de cada año la demanda de cada carga escalada con la
  tasa de su alimentador ((1 + tasa)^año, spec 029) o la del sistema.
- RF-4: EL SISTEMA diagnosticará cada año en su «Sin proyecto», con su escenario.
- RF-5: SI ya existen el caso o el escenario de un año de una corrida anterior, ENTONCES EL SISTEMA
  los renovará con la demanda de ahora, sin duplicarlos.
- RF-6: EL SISTEMA no tocará el «Caso base», «Sin proyecto», «Con proyecto» ni sus escenarios, y
  al terminar dejará activo el caso que estaba.
- RF-7: EL SISTEMA dirá en el informe del PIDE el caso y el escenario de cada año.
- RF-9: EL SISTEMA no aplicará ninguna tasa de crecimiento a las cargas nuevas (las de la spec 007,
  en sus variaciones `Carga_…`): su demanda es constante en todos los años (usuario, 2026-10-28:
  «las cargas nuevas deben ser constantes, no tienen tasa de crecimiento una vez que se conectan»).
- RF-10: EL SISTEMA aceptará en el libro de cargas nuevas una columna opcional de año de ingreso,
  como año calendario (2030) o como año del PIDE (4); sin ella, la carga entra en el año 00.
- RF-11: EL SISTEMA dejará cada carga nueva en servicio en los casos «Cargas nuevas» y «Con
  proyecto» de los años del PIDE iguales o posteriores a su ingreso, y fuera de servicio en los
  anteriores, en el escenario de cada año («más adelante las cargas deben ingresarse por años en el
  escenario que le corresponde»).
- RF-13: EL SISTEMA aceptará una carga nueva fraccionada: una columna de total y columnas de año
  (la cabecera es el año, calendario o del PIDE: «2027», «Año 4») con la potencia que entra en
  cada uno (usuario, 2026-10-28: «las cargas se fraccionan hasta en tres partes o más, van entrando
  por cierta cantidad de potencia hasta sumar el total requerido»).
- RF-14: SI las partes de una carga no suman su total (con un 1 % de tolerancia), ENTONCES EL
  SISTEMA la rechazará y dirá las dos sumas.
- RF-15: EL SISTEMA dará a la carga fraccionada, en cada año del PIDE, la potencia acumulada de
  sus partes hasta ese año (fuera de servicio antes de la primera) y, desde la última, el total,
  constante (RF-9).
- RF-12: EL SISTEMA tomará como año 00 el año de la medición con que se calibró el proyecto, para
  pasar un año calendario de ingreso a año del PIDE.

### Todos los años del corto plazo, con sus casos (usuario, 2026-12-03)

«Las demandas nuevas en bloque ya tienen columnas de años; entonces ya se debe vincular con pronósticos para los 4
años; el año cero es donde se hace la evaluación, en este caso 2026»; «para todos los años debe haber todos los casos;
va a ser para diagnósticos; por eso en cada año todos los casos deben ir en carpetas, así como sus escenarios de
operación, y las variaciones deben ser por años». Decisiones del mismo día: se evalúan los años 0 a 4 (2026 a 2030), y el
«Cargas nuevas» del año 0 lleva solo lo que entra ese año (del libro vigente, 700 kW de 94 MW).

- RF-16: CUANDO se arme «Con proyecto» de un alimentador o un sistema, EL SISTEMA creará en la carpeta «PIDE» una carpeta
  por cada año del corto plazo, del año 00 al del periodo («Año 00» … «Año 04»), con sus casos «Sin proyecto»,
  «Cargas nuevas» y «Con proyecto» y un escenario de operación por caso (RF-1, RF-2), sin duplicar las del PIDE de largo
  plazo que coincidan.
- RF-17: EL SISTEMA escribirá en el escenario de cada año la demanda existente de cada alimentador con el factor de ese
  año que usa la escalera (042:RF-133): el de la proyección aceptada (031:RF-11) o, sin ella, el de la tasa de su
  alimentador (029) y, sin ella, la del perfil, y lo dirá.
- RF-18: EL SISTEMA dará a cada carga nueva, en el escenario de cada año, la potencia acumulada de sus columnas de año
  hasta ese año (RF-13, RF-15), 0 antes de su primera, sin tocar su variación; en el año 00, solo lo que entra ese año.
- RF-19: EL SISTEMA dejará en el «Con proyecto» de cada año las obras que ese año necesita según la escalera (042): la
  elegida desde el año en que entra y la siguiente desde el año en que la anterior deja de aguantar, cada una con su
  variación y la etapa fechada en su año; el caso de un año ve solo las obras hasta su año.
- RF-20: EL SISTEMA diagnosticará cada año en sus tres casos (tensiones, cargabilidad de tramos y transformadores) y dirá
  en el informe, por año, el caso, su escenario, si converge y lo que no cumple.

## Fuera de alcance

- Aplicar en los casos de cada año las obras del PIDE: siguen en «Con proyecto» (024:RF-46, RF-47).
- La proyección econométrica (spec 031).

# Spec 030 — Los años del PIDE en casos y escenarios de DIgSILENT

Estado: cumplida (2026-12-09: T4b cerrada con la corrida de Pisco del 07-12, «Año 00» a «Año 04» con sus tres casos en DIgSILENT; 2026-12-06: RF-21 a RF-27, recalibrar por año desde la web, T5; 2026-12-03: RF-16 a RF-20, T4 cerrada el 2026-12-09 con su código) · antes cumplida (revisión 033 del 2026-10-29) · pedida por el usuario el 2026-10-28 («para ser más organizados, estos años 0, 4, 8, 12, 16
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

### Recalibrar por año desde la web (usuario, 2026-12-05)

«La nueva recalibración se debe hacer desde la web, con los nuevos pronósticos máximos en cada año y con sus pronósticos
de clientes fijos». La pantalla es la 086 (RF-159 a RF-166), que tiene estas rutas en un solo sitio; aquí, lo que da el
servidor. La proyección y las tasas manuales son de la 031 (RF-32, RF-34, RF-35, RF-40 a RF-42).

- RF-21: EL SISTEMA dará en `GET /api/demanda/proyeccion` (espacio, proyecto y estudio: `corto_plazo` por defecto o
  `pide`), por cada alimentador calibrado del proyecto, la máxima del año 00 (la cabecera de su calibración) y la de cada
  año del estudio, en calendario, por el factor de ese año, con su origen y su aviso; el corto plazo con el modelo
  elegido o la tasa manual (031:RF-32, RF-40) y el PIDE solo con la proyección aceptada (031:RF-11) o la tasa del perfil;
  y con el estudio, su norma, el modelo elegido con su estado y si la proyección está aceptada.
- RF-22: EL SISTEMA dará con cada alimentador la P de cada cliente fijo en cada año (031:RF-35) y la de cada SED con
  demanda medida en «3.1 Demandas en bloque» (041:RF-9), que crece con su alimentador (031:RF-37), y si su histórico es
  sólido con su motivo (031:RF-42).
- RF-23: SI el proyecto no tiene calibración guardada o no consta el año de su medición, ENTONCES EL SISTEMA responderá
  200 con `alimentadores` vacío y un aviso que diga qué falta; SI el estudio no es uno de los dos, ENTONCES 422.
- RF-24: CUANDO se pida `POST /api/demanda/proyeccion/generar`, EL SISTEMA encolará la proyección anual del proyecto
  (031:RF-31) como trabajo `proyeccion_anual`.
- RF-25: CUANDO se pida `POST /api/demanda/recalibrar-anios` con `{space, project, estudio, anios, casos,
  alimentadores}` (`"todos"` o una lista), EL SISTEMA encolará el trabajo `recalibrar_anios` en el carril de la
  recalibración, que usa DIgSILENT, con solo esos años y casos, y cancelable entre un año y el siguiente; SI una lista
  está vacía, un año no es del estudio o es el 00 (el «Caso base» medido), un caso no es de los tres o un alimentador no
  tiene proyección, ENTONCES responderá 422 con el motivo sin encolar nada.
- RF-26: EL SISTEMA escribirá en el escenario de cada año y caso elegido, en «PIDE/Año NN» (RF-16), cada SED de clientes
  fijos con la proyección de sus clientes, cada SED medida con el factor de su alimentador y las demás con el factor que
  deja la suma del alimentador en su máxima de ese año, con las tasas manuales vigentes al lanzarse (031:RF-41); SI una
  de esas SED no está en el proyecto de DIgSILENT, ENTONCES lo dirá.
- RF-27: Al terminar, EL SISTEMA dará en `informes`, por año (en calendario) y caso pedido, el caso y su escenario, si
  converge, las pérdidas y lo que no cumple, y por alimentador la máxima objetivo, la lograda en su cabecera, las fijas,
  las escaladas con su factor y los kW de cargas nuevas en bloque de ese año; el caso que el proyecto no tiene, como
  saltado con su motivo.
- RF-28: EL SISTEMA dará a la demanda de cada alimentador en cada año el mismo factor con que la escalera eligió sus
  obras (042:RF-133, ``alcance_anual``): la tasa manual del operador (031:RF-40) o la proyección del modelo elegido
  (031:RF-32), aceptada o validada en el corto plazo; solo sin ninguna, la tasa medida en su cabecera (029) o la del
  perfil (RF-17), y lo dirá. Pisco (2026-12-07): la escalera iba con la proyección (3,5 %/año, factor 1,146 en el año
  04) y los años, sin la «aceptada», con la tasa de la cabecera (14,71 %/año, factor 1,73): «Cargas nuevas» y «Con
  proyecto» no convergían del año 02 al 04.
- Aclaración de RF-17 y RF-28 (118:RF-18; usuario, 2026-12-10): la tasa medida en la cabecera entra neta de lo que entró
  en bloque; sin ese dato no se usa, y el alimentador crece con la vegetativa del perfil. La bruta contaba dos veces a los
  clientes grandes, que ya entran como cargas en bloque.

- RF-29: CUANDO el libro de cargas nuevas vaya a DIgSILENT, EL SISTEMA nombrará cada carga con un nombre corto: las
  iniciales de lo que distingue al cliente en su descripción (sin «SU», la razón social, la potencia ni el lugar), o la
  sigla del libro si la trae (093:RF-1), el alimentador y las dos últimas cifras del año en que entra
  (`<iniciales>_<alimentador>_<aa>`). Una fila con su SED (ampliación de una SED existente, 040:RF-3) conserva su nombre;
  dos clientes distintos con el mismo nombre corto se distinguen con un número tras las iniciales. Usuario, 2026-12-10:
  «las cargas deberán llevar su nombre carga y los últimos dígitos del año que va conectar» y «los nombres de cargas
  deben ser cortos, deben ir sus iniciales, alimentador».
- RF-30: CUANDO una carga fraccionada (RF-13) tenga partes en más de un año, EL SISTEMA la llevará a DIgSILENT como una
  carga por año, cada una con la potencia de su parte, su año de ingreso, el punto UTM de su fila y el nombre de RF-29
  seguido de `_<n>` (1, 2… por año de entrada): «si son varias partes poner 1, 2 así sucesivamente». Cada parte
  conserva la descripción y el expediente de su fila, y el libro la reclama por los dos (099:RF-13). Solo con la opción del plan del
  módulo «Cargas en DIgSILENT» (`por_parte_anual`); sin ella (el PIT, el F-100, la web), el libro se lee como antes.
- RF-31: EL SISTEMA no tratará como duplicadas (040:RF-1, 099:RF-1, RF-14) ni como ampliación una de otra (040:RF-3) dos
  partes de la misma fila del libro, aunque estén en el mismo punto: la huella de cada carga guarda su fila y su parte.
  Dos filas distintas en el mismo punto siguen siendo la misma carga.

## Fuera de alcance

- Aplicar en los casos de cada año las obras del PIDE: siguen en «Con proyecto» (024:RF-46, RF-47).
- La proyección econométrica (spec 031).

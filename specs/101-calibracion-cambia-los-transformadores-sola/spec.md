# Spec 101 — La calibración cambia sola los transformadores que impiden converger

Estado: implementada (2026-12-11: RF-28 y RF-29, sin cambios físicos y corregir lo que no deja converger; T15 y T16 cerradas; falta T12 y T14 en DIgSILENT) · antes implementada (2026-12-07: RF-21, la recalibración solo escala demandas, T11; falta T12 en DIgSILENT) · antes cumplida (reabierta el 2026-11-20 con MEJ10-FIJAS por orden del usuario: RF-15) · antes cumplida (2026-11-10: T3 en DIgSILENT y RF-14) · Fecha: 2026-11-09 · Origen: usuario, 2026-11-09, calibración de CA191 + CHN192
(`20261109-152654_CSG_TXT_CA191_CHN192`): «no se acepta que no converge, todo tiene que converger, y para eso
debería hacer los cambios físicos según corresponde».

## Contexto y objetivo

La calibración de CA191 + CHN192 del 2026-11-09 terminó en FALLO_VALIDACION_NATIVA. Seis SED fijas de CA191 y una de
CHN192 piden más que su transformador: SE20701 pide 1 506 kVA y el TXT le da 50 kVA, y SE20049 pide 2 824 kVA con
500 kVA. Sin `iopt_lev` el flujo no converge, y con `iopt_lev` las cargas pasan a impedancia y no consumen lo escrito.
El guion ya proponía para cada una el transformador de la ficha NTP 370.400 (020:RF-6), pero lo dejaba para que el
operador lo marcara y pulsara «Implementar transformadores» (020:RF-13 a RF-15). El objetivo es que la calibración
haga ese cambio físico ella misma, en el mismo trabajo, y vuelva a calibrar hasta converger con lo que la red consume.
La 020 está cumplida y no crece; esta spec la cita.

## Usuarios / actores

Operador que calibra «Sin proyecto» desde la web (spec 006, 014, 015 y 020), y `tools/sistema_web.py`, que calibra
por la misma ruta.

## Requisitos funcionales (EARS)

- RF-1: CUANDO una calibración aplicada no queda válida, EL SISTEMA buscará en su informe las SED que piden más del
  100 % de su potencia instalada y tienen propuesta de transformador de la 020.
- RF-2: CUANDO hay SED de RF-1, EL SISTEMA implementará sus transformadores en «Sin proyecto» en el mismo trabajo,
  sin esperar al operador, con las reglas de 020:RF-16 a RF-24.
- RF-3: CUANDO termina el cambio de RF-2, EL SISTEMA volverá a calibrar todo el proyecto a la vez (021:RF-54), con el
  mismo plan.
- RF-4: SI tras recalibrar sigue sin quedar válida y aparecen SED de RF-1 que aún no se cambiaron o necesitan más
  potencia, ENTONCES EL SISTEMA repetirá RF-2 y RF-3 con ellas.
- RF-5: EL SISTEMA no repetirá la ronda de RF-4 más de 3 veces.
- RF-6: EL SISTEMA dejará de repetir en cuanto una ronda no traiga ningún cambio nuevo.
- RF-7: SI la calibración no queda válida y no hay SED de RF-1, ENTONCES EL SISTEMA dará el fallo con su motivo físico
  y lo que falta para cambiarlas: la tabla de fichas, la tensión fuera de rango o más de un transformador
  (020:RF-10 a RF-12).
- RF-8: EL SISTEMA anotará en el Registro, por alimentador y por ronda, las SED cambiadas, con su potencia de antes y la
  nueva.
- RF-9: EL SISTEMA dará en el resultado del trabajo los cambios de todas las rondas y la calibración de la última ronda.
- RF-10: SI el trabajo se cancela, ENTONCES EL SISTEMA no empezará otra ronda.
- RF-11: SI el trabajo se cancela, ENTONCES EL SISTEMA conservará los cambios ya hechos (020:RF-27).
- RF-12: EL SISTEMA dejará al operador las SED entre el umbral de carga del perfil y el 100 %, con la casilla y el botón
  de 020:RF-13: no impiden converger.
- RF-13: MIENTRAS se simula la calibración, EL SISTEMA no cambiará ningún transformador.
- RF-14: CUANDO la primera pasada de la calibración (la que mide para los bancos, 021:RF-64) cambie transformadores
  (083:RF-31), EL SISTEMA los dejará anotados, con su aviso, en el informe que vale. (CA191 + CHN192 de prueba,
  2026-11-10: SE20701 quedó con 3 × 630 kVA en «SED_NTP_» y ningún informe lo decía.)
- RF-15: (orden del usuario del 20-11) CUANDO la calibración cambie sola los transformadores, EL SISTEMA partirá de los
  kVA de la fuente del grupo de la SED (015:RF-75): no cambiará los de una SED cuyo grupo ya lleva su carga ni los de
  una fija a revisar, y anotará como reconstrucción el que cambie porque la medida no cabe en esos kVA (020:RF-64). Una
  distribuidora real puso 5 × 630 kVA en una SED de 100 kVA, de un grupo de 1 330 kVA, con una fija inflada por su FM.
- RF-16: (usuario, 2026-11-27: «hazlo en orden», tras LL202 y LL203) CUANDO el operador calibre con «Partir de los
  transformadores del archivo», EL SISTEMA quitará antes la variación `SED_NTP_` del conversor de ese proyecto (solo la
  suya y solo de ese proyecto, desactivándola en sus casos), calibrará con los transformadores del archivo y cambiará
  después solo los que pida la nueva máxima (RF-1 a RF-6); las rondas de RF-4 no la vuelven a quitar, y el informe
  dice qué quitó. (LL202 y LL203: transformadores agrandados 2,5 y 25 veces por una máxima diez veces mayor.)
- RF-17: (usuario, 2026-11-27: «adelanta el 3 y 4») CUANDO `tools/sistema_web.py` reciba `--proyecto` sin
  `--con-proyecto`, EL SISTEMA calibrará ese proyecto existente de DIgSILENT (también uno convertido en otro espacio)
  sin convertirlo ni importarlo nunca, y si su «Caso base» no está verificado lo dirá y parará; con
  `--transformadores-del-archivo`, el plan llevará RF-16. (LL202 no estaba en el registro del espacio y se habría
  reimportado.)
- RF-18: (usuario, 2026-11-27, LL203: «está en Sin proyecto, ya es existente») SI la variación `SED_NTP_` tiene
  objetos que no son transformadores (lo que el operador grabó con su etapa activa), ENTONCES EL SISTEMA no la
  borrará con RF-16: deshará solo los transformadores de su etapa, conservará lo demás y lo dirá. (LL203: su
  regulador existente de 5 MW y su barra quedaron dentro de `SED_NTP_`.)
- RF-19: (usuario, 2026-11-27: «debe corregirse para que corra de forma automática»; LL203) SI en «Sin proyecto»
  más de la mitad de los transformadores tiene más de 1,5 veces su kVA del «Caso base», ENTONCES EL SISTEMA partirá
  solo de los transformadores del archivo (RF-16, RF-18) antes de calibrar y lo dirá con las dos cifras; con RF-18,
  los restituye escribiendo el tipo y las unidades del «Caso base» y comprueba los kVA, y si no vuelven no calibra.
  (LL203: 67 895 kVA frente a 5 069; `Delete` sobre la etapa no los deshacía y las escaladas quedaban en casi cero.)
- RF-20: (Pisco, 2026-12-07: «no converge es error que debe corregir»; al recalibrar solo AL209 y PA217, la restitución
  de RF-19 devolvió al «Caso base» los 1 303 transformadores del proyecto y SE30197, fija de AL108 con 512 kW, quedó en
  40 kVA, al 985 %: el flujo solo convergía con la adaptación del modelo) CUANDO la calibración calibre solo parte de los
  alimentadores de un proyecto (con la restitución de RF-16 y RF-19 en esa corrida o en una anterior), EL SISTEMA pondrá, en «Sin proyecto» y en la variación `SED_NTP_`,
  el transformador de su ficha (020:RF-6 a RF-12) en cada SED de los alimentadores que no se calibran cuya demanda escrita
  pase de su potencia instalada, y lo dirá en el informe; las que no tengan propuesta se nombran.
- RF-21: (usuario, 2026-12-07, Pisco: «la recalibración sin tocar lo físico, con la actualización de cargas máximas,
  pero sí al final se debe hacer un diagnóstico para ver si con proyecto no existen problemas o están fuera de los
  límites de la normativa») CUANDO todos los alimentadores de la calibración tengan una calibración anterior en esos
  casos (recalibración, 035:RF-21), EL SISTEMA solo escalará las demandas: no restituirá transformadores (RF-16, RF-19),
  no pondrá los de ficha (RF-1 a RF-6, RF-20, 083:RF-31) ni retirará o añadirá bancos (039:RF-44, 021:RF-64), y lo dirá en
  cada informe; lo que no cabe queda en el informe y en el diagnóstico final (091:RF-40). «Partir de los transformadores
  del archivo» (RF-16), que lo pide el operador, sigue valiendo.
- RF-22: (Pisco(1), 2026-12-11) SI las cargas de un alimentador suman más del doble de lo que mide su cabecera
  (pérdidas activas negativas), ENTONCES EL SISTEMA no le cambiará ningún transformador y dirá que alimenta carga de otra
  cabecera, con las dos cifras. (AL108 alimentaba la zona de PO101: 18 092 kW de cargas con 3 536 kW en su cabecera, y
  dos rondas le cambiaron unos 60 transformadores sin que pudiera cuadrar.)
- RF-23: (Pisco(1), 2026-12-11) CUANDO se calibre un proyecto de DIgSILENT que no salió de una conversión (018:RF-25),
  EL SISTEMA lo recalibrará solo en demandas aunque sea su primera calibración: no cambiará ni retirará ningún
  transformador ni banco, tampoco los que lleven las marcas del conversor (`SED_NTP_`, `BC_CAL_`), y dejará la red del
  operador como estaba. (Usuario: «recalibrar es solo actualizar las cargas con su máxima, sin modificar la parte física,
  porque antes ya estaba hecha manualmente». Una primera versión retiraba lo marcado del conversor: en Pisco(1) esa
  variación y esos bancos vinieron con la copia con el trabajo del operador, y la red dejó de converger.)
  Enmienda (usuario, 2026-12-11, Pisco: «las fuentes que no tienen medición se desactivan; eso ya está definido»): dejar
  fuera de servicio la cabecera de un alimentador sin medición válida (022:RF-112) no es un cambio físico sino de
  operación, en su escenario, y SE HARÁ también en estos proyectos.
- RF-24: (Pisco(1), 2026-12-11) La huella de una calibración solo en demandas (RF-23) SERÁ distinta de la de una
  calibración con cambios físicos con la misma medida: la anterior se rehace una sola vez y, desde entonces, el proyecto se
  retoma donde quedó y salta lo hecho (028:RF-47, RF-51), sin recalibrar todo. (Usuario: «la reanudación de cualquier
  proyecto existente debe ser en la última que se dejó; nada debe comenzar de cero ni hacer dobles trabajos».)
- RF-25: (Pisco(1), 2026-12-11) CUANDO el operador lo pida con la lectura del gemelo de antes de una corrida, EL SISTEMA
  devolverá cada transformador del caso a su tipo y sus unidades leídos (con un tipo del proyecto de los mismos datos,
  escrito en la etapa de `SED_NTP_`) y creará de nuevo en su barra los bancos leídos que falten, con sus escalones y su
  potencia; correrá el flujo y dirá qué no pudo restituir. (La primera versión de RF-23 devolvió 100 transformadores al
  «Caso base» y borró 26 bancos del operador en Pisco(1); DIgSILENT no tenía versiones ni papelera.)
- RF-26: (Pisco(1), 2026-12-11) SI un flujo de la calibración no converge con todos los factores de escala por debajo de
  0,01, ENTONCES EL SISTEMA dirá en el informe que el fallo es de la red y no de la demanda, para revisar lo físico antes
  de las cargas. (El segundo flujo, a ×0,001, tampoco convergía: faltaban 26 bancos del operador.)
- RF-27: (Nasca(1), 2026-12-11) SI las escaladas quedan casi en cero (015:RF-71) y el flujo pierde más del 15 % de la
  cabecera entre ella y las cargas, ENTONCES EL SISTEMA dirá que la red no lleva su carga medida, con las pérdidas en kW y
  en porcentaje, y pedirá revisar lo físico (reguladores, conductores, tensiones) frente al proyecto de origen antes que
  las fijas. (LL203: la copia no traía el regulador del original; su cliente fijo de 2,3 MW a 82 km dejaba la MT en
  0,69 pu y el flujo perdía 1 046 kW de 3 485; el aviso pedía revisar una fija que era buena.)
- RF-28: (auditoría del 2026-12-11, NA(1) y PI(1)) CUANDO se calibre en recalibración o un proyecto existente (RF-21,
  RF-23), EL SISTEMA tampoco pasará los tramos a su ficha, ni pondrá los bancos existentes a su máxima, ni abrirá la
  cabecera de un alimentador sin medición (lo dirá y lo dejará con su demanda), ni pondrá en operación los equipos que
  el escaneo encuentre apagados (028:RF-52: solo los dirá); comparará los tipos de DIgSILENT por su nombre completo y no
  por el envoltorio de la API; y, si no puede releer la lista de DIgSILENT, tratará el proyecto como existente. (La
  calibración marcada «sin cambios físicos» reasignó 1 927 tramos en NA(1) y 2 979 en PI(1), y dejó CAB_AL107 abierta.)
- RF-29: (usuario, 2026-12-11: «sin modificación física, pero si existe algo físico que no deja converger, se debe
  corregir») CUANDO en un proyecto existente el flujo no converja, o RF-26 o RF-27 digan que el fallo es de la red, EL
  SISTEMA corregirá lo físico que lo impide, en su propia variación del conversor y solo eso: repondrá desde el proyecto
  de origen, si lo hay, los reguladores, bancos y transformadores que la copia no trae, y dejará en el informe cada
  cambio con su antes y su después y el flujo que vuelve a converger. Sin origen ni remedio, lo dirá y no calibrará ese
  alimentador.

## Requisitos no funcionales

- Universal: vale para cualquier distribuidora con tabla de fichas en su perfil (constitución P13). Sin tabla, rige RF-7.
- Escala: las rondas son por proyecto, no por alimentador; con todos los alimentadores del sistema, cada ronda es una
  sola recalibración.

## Casos límite

- La SED pasa del 100 % solo con el reparto de la calibración (una escalada): entra en RF-1 igual que una fija.
- La propuesta de una ronda es la misma que ya se aplicó (mismo transformador y misma potencia): no cuenta como cambio
  nuevo (RF-6).
- Un alimentador del proyecto da error al prepararse: los demás siguen y el error queda en su informe (021:RF-57).

## Fuera de alcance

- Las escaleras de obras de «Con proyecto» (042) y las cargas nuevas.
- Cambiar los datos del archivo o el «Caso base», que sigue con los kVA del TXT (032:RF-14).
- Decidir si un cliente está mal cruzado con su SED: se avisa como en 015:RF-59, y el transformador se cambia igual.

## Criterios de finalización

Cada RF citado por una prueba (`grep -rnoE "101:RF-[0-9]+" tests`), la suite en verde, y una calibración real de
CA191 + CHN192 desde la web que termine válida sin pulsar ningún botón.

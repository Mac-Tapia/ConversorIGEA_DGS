# Spec 095 — Escaladas proporcionales a su potencia instalada

Estado: cumplida · Fecha: 2026-11-06 · Origen: usuario, 2026-11-06, AL299: «los escalados deben hacer el probabilístico
según su potencia instalada; ningún SED debe estar sin carga» y, preguntado, «proporcional a su kVA».

## Contexto y objetivo

La 041 (RF-2) daba más utilización a las escaladas de mayor potencia, con una pendiente sacada de las fijas. En AL299
(fijas coincidentes, 2026-11-06) la pendiente fue 0,306: con un factor común de 0,107, las SED de 5 y 10 kVA quedaban
con 0,10 a 0,26 kW (2 a 3 % de su kVA) frente al 10 % de media, y 23 de 69 escaladas por debajo de 1 kW. Cambia 041:RF-2
y la parte de 041:RF-3 que saca la pendiente de las fijas o del perfil (spec cumplida, que no crece).

## Requisitos funcionales (EARS)

- RF-1: EL SISTEMA dará a cada SED escalada la misma utilización esperada (kW por kVA instalado): su P esperada será
  proporcional a su potencia instalada, sin pendiente con la potencia.
- RF-2: EL SISTEMA seguirá sorteando el factor propio de cada escalada (041:RF-1) con la dispersión de las fijas del
  mismo alimentador, medida alrededor de su utilización media; de las fijas ya no tomará pendiente.
- RF-3: SI el perfil de empresa trae `calibracion.reparto_probabilistico.pendiente`, ENTONCES EL SISTEMA usará solo su
  dispersión y dirá en el informe que la pendiente se ignora por RF-1.
- RF-4: (usuario, 2026-11-27, LL203 y LL202) EL SISTEMA repartirá las escaladas por el kVA instalado de la fuente
  (TXT, MDB o VNR-GIS) cuando la fuente lo traiga, y por el de DIgSILENT solo sin él: un transformador agrandado para
  converger (101) no trae más clientes. (LL203: 5 614 kVA en la fuente y 138 455 en DIgSILENT; SE80153 con 6 300 kVA.)
- RF-5: (regla del usuario del 2026-11-06, «ninguna SED puede quedar sin carga ni con valores casi nulos»; PA217,
  2026-12-03) CUANDO reparte las escaladas, por kVA o en cada muestra y en el P50 del reparto probabilístico (041), EL
  SISTEMA subirá a 1 kW (`ESCALADA_CASI_CERO_KW`) cada escalada con potencia instalada que quede por debajo y
  descontará lo subido de las demás escaladas en proporción a su potencia, sin cambiar la suma de las escaladas. (PA217:
  con sus fijas en el instante coincidente, 5 990 de 7 282 kW de cabecera con 407 kW de pérdidas, y un cliente de 3,5 MW
  que se queda fijo por 039:RF-28, sus escaladas quedaban con un factor de 0,0493 y 20 de 156 bajo 1 kW.)
- RF-6: SI la suma de los pisos de todas las escaladas con potencia instalada pasa de lo que queda para ellas, ENTONCES
  EL SISTEMA no aplicará el piso y la validación (015:RF-71) dirá que ni con el piso alcanza, con los kW que pedirían
  los pisos y los que quedan.
- RF-7: CUANDO valida la calibración, EL SISTEMA no contará como casi en cero las escaladas que el piso levantó, las
  nombrará como levantadas y, con las fijas coincidentes (039:RF-41), avisará del factor común bajo sin invalidar la
  calibración (enmienda 015:RF-71 en ese caso; con las fijas del máximo de cada mes el factor bajo sigue invalidando,
  como en AL299).
- Aclaración de RF-7 (Chincha, 2026-12-18): una sola fija a su máximo del mes cuenta aquí como coincidente: no suma
  máximos de días distintos. Con una escalada bajo 1 kW sigue sin valer.
- RF-8: CUANDO escribe el reparto en DIgSILENT, EL SISTEMA dará a cada escalada el factor de escala que le deja el piso,
  con su P y Q base sin cambiar, y la validación nativa comparará la proporcionalidad de las escaladas descontando esa
  relación.
- RF-9: (Chincha, 2026-12-04; el usuario: «el oráculo lo debió corregir») CUANDO reparte la fija de un cliente entre su
  SED y sus hermanas «<sed>-n» (015:RF-74), EL SISTEMA usará los kVA de los transformadores que tienen en DIgSILENT, y
  los de la fuente solo si alguno del grupo no lo trae: RF-4 vale para las escaladas, no para la potencia medida de un
  cliente, que pasa por los transformadores que hay. (SE20701: 490 kW, 50 + 50 + 50 kVA en la fuente y la principal
  puesta en 1 260 kVA por 083:RF-31; cada hermana de 50 kVA llevaba 163 kW y el oráculo no convergía en CA101.)

## Fuera de alcance

Cambiar cómo se cuadran P y Q (035) o el trato de las fijas.

## Criterios de finalización

`grep -rnoE "095:RF-[0-9]+" tests | sort -u` cita todos sus RF; suite enfocada en verde; AL299 recalibrado con todas las
escaladas proporcionales a su kVA.

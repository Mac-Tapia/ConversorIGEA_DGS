# Spec 117 — Motor abierto en paralelo a DIgSILENT: cada estudio con los dos, y sin DIgSILENT con el abierto

Estado: implementada (2026-12-07: T1 y T2 cerradas; RF-26 a RF-31, lo que los agentes piden al motor abierto, con T14 a T16; 2026-12-09: T3 a T11, T14 y T15 cerradas; T13 cerrada en el navegador; falta T12 y T16 en DIgSILENT) · Fecha: 2026-12-06 · Origen: orden del usuario del 2026-12-06 y Plan Maestro §6 (PAQUETE P1)

## Contexto y objetivo

El usuario, 2026-12-06: «había dos opciones, uno era con motor que conectaba DIgSILENT, pero había otro motor que
reemplazaba DIgSILENT, hacía todo lo que se hacía con DIgSILENT pero con motores abiertos open source; así está en el
plan maestro»; y luego: «el motor open source debe estar en paralelo al motor que trabaja con DIgSILENT; por eso, si no
hay DIgSILENT, el conversor trabaja con el motor open source; debe seguir toda la implementación del motor abierto según
el plan maestro».

El Plan Maestro (§6.1) pide abrir un puerto **por capacidad del estudio** en lugar de `usa_powerfactory` y
`SesionPowerFactory` como obligación central, y que cada estudio declare implementado, piloto, experimental o no
disponible. También dice (§6.5) que la ausencia de DIgSILENT no debe impedir abrir el GIS ni correr los estudios que el
motor abierto soporta. El 2026-12-06, `dominio/matriz_estudios.py` daba una columna abierta solo a flujo, flujo
desequilibrado, calibración, obras y PIT; el cortocircuito figuraba como «no disponible», y N-1, perfil de tensión,
condensadores, balance de fases, troncal, punto de apertura, curvas PV, cuasi-dinámica, capacidad de alojamiento y
fiabilidad dependían solo de DIgSILENT. Sin DIgSILENT, la web no estudiaba. Desde la 107:RF-61 (2026-12-06), el
cortocircuito tiene columna abierta en piloto (la Ik″ máxima trifásica con pandapower); N-1 y fiabilidad siguen sin
motor abierto (T6, T9).

Los motores ya están en el equipo y se importan (`~/.convertersmartgrid/motores_deps`): power-grid-model (flujo
simétrico y asimétrico, cortocircuito IEC 60909), OpenDSS por DSS-Python (flujo por fases, series temporales),
lightsim2grid (Newton KLU) y pandapower (IEC 60909, flujo). El oráculo de la escalera de obras ya usa power-grid-model
asimétrico (`flujo_fases.resolver_red`). Esta spec los ordena tras un solo contrato y los pone **en paralelo** a
DIgSILENT.

## Usuarios / actores

Ingeniero de planificación de cualquier distribuidora, con DIgSILENT o sin él, desde la web o el CLI; el revisor que
coteja un resultado abierto con el de DIgSILENT; el asistente y los agentes, que piden estudios por el mismo contrato.

## Historias de usuario

- Como ingeniero sin licencia de DIgSILENT, quiero convertir, calibrar y estudiar mi red con el motor abierto, y que el
  informe diga qué motor calculó cada cifra.
- Como ingeniero con DIgSILENT, quiero que cada estudio corra a la vez en DIgSILENT y en el motor abierto, y ver la
  diferencia entre ambos por barra y fase.
- Como revisor, quiero saber de cada estudio si en el motor abierto está implementado, en piloto, experimental o no
  disponible, y por qué.

## Requisitos funcionales (EARS)

### Contrato por capacidad

- RF-1: EL SISTEMA definirá un contrato de motor de estudios con su identificador, su versión, si resuelve desequilibrio,
  los estudios que soporta y sus limitaciones declaradas, y un contrato de resultado con convergencia, alcance validado,
  diagnósticos, resultados por barra y fase (tensión, ángulo, P, Q), resultados por rama y fase (corriente, P, Q,
  pérdidas, cargabilidad) y la evidencia del motor (Plan Maestro §6.4).
- RF-2: EL SISTEMA declarará, para cada estudio de la matriz y cada motor, uno de los estados implementado, piloto,
  experimental o no disponible, con el motivo cuando no esté implementado.
- RF-3: EL SISTEMA elegirá el motor abierto de cada estudio por su capacidad (desequilibrio, cortocircuito, series
  temporales) y no por un indicador `usa_powerfactory`.
- RF-4: SI un estudio no cabe en la física de un motor (un cortocircuito monofásico sin impedancia homopolar, un flujo
  desequilibrado con un motor de secuencia positiva), ENTONCES EL SISTEMA lo bloqueará con el motivo y no lo sustituirá
  por un cálculo parecido (Plan Maestro §6.4).

### En paralelo y sin DIgSILENT

- RF-5: CUANDO se lance un estudio y DIgSILENT esté disponible y lo implemente, EL SISTEMA lo correrá en DIgSILENT por su
  carril único y, a la vez, en el motor abierto por un carril propio, sin que uno espere al otro.
- RF-6: CUANDO los dos terminen, EL SISTEMA guardará los dos resultados y su comparación: máximo y RMSE de la diferencia
  de tensión por barra y fase, diferencia de corriente, de potencia de cabecera y de pérdidas, convergencia y tiempo de
  cada uno, con la tolerancia de ese estudio tomada del perfil.
- RF-7: MIENTRAS DIgSILENT no esté disponible (sin instalación, sin su Python o sin licencia), EL SISTEMA correrá cada
  estudio con el motor abierto, y la web y el informe dirán que lo calculó el motor abierto.
- RF-8: SI el motor abierto falla o no converge mientras DIgSILENT da un resultado, ENTONCES EL SISTEMA entregará el de
  DIgSILENT y anotará el fallo del abierto con su diagnóstico; y a la inversa.
- RF-9: EL SISTEMA no dará por validado un resultado del motor abierto comparándolo consigo mismo: la comparación es con
  DIgSILENT, con un caso público de referencia o con la medición (Plan Maestro §6.6).

### Casos de estudio en el motor abierto

- RF-10: EL SISTEMA representará en el motor abierto los casos «Caso base», «Sin proyecto», «Cargas nuevas» y «Con
  proyecto» sobre el mismo modelo convertido: la demanda calibrada de cada SED, cada carga nueva con su variación propia
  y su año de entrada, y cada obra con su año de entrada.
- RF-11: CUANDO se pida un caso de un año, EL SISTEMA aplicará en el motor abierto la demanda proyectada de ese año y
  solo las cargas nuevas y las obras cuya entrada sea de ese año o anterior.
- RF-12: CUANDO DIgSILENT no esté disponible, EL SISTEMA calibrará cada alimentador a su máxima de cabecera con el motor
  abierto y guardará la calibración con la misma forma que la de DIgSILENT.

  Aclaración de RF-7 y RF-12 (2026-12-09, T13): sin DIgSILENT no hay red del gemelo que estudiar; la red del motor
  abierto sale del modelo convertido de cada alimentador (la misma red de pandapower del oráculo, 057), unidos en un
  grafo. La máxima es la de 2.2 de la web, buscada sin proyecto; cada alimentador escala todas sus cargas (sin libro de
  clientes no hay fijas, como en DIgSILENT por la 035) y su informe lo dice. La calibración se guarda en el espacio con
  sus grafos de «Caso base» y «Sin proyecto», y los estudios abiertos la usan con el proyecto `abierto:<token>`; «Con
  proyecto» y «Cargas nuevas» siguen pidiendo DIgSILENT. Con DIgSILENT disponible la calibración abierta se niega
  (409): se calibra en él. `CSG_SIN_DIGSILENT=1` hace que el conversor no vea ninguna DIgSILENT, para probar en un
  equipo que la tiene lo que ve quien no la tiene.

### Estudios del motor abierto (subconjunto de la V1, Plan Maestro §6.2 y §12.1)

- RF-13: EL SISTEMA calculará con el motor abierto el flujo de potencia equilibrado y por fases, con el perfil de
  tensión, la cargabilidad de líneas y transformadores y las pérdidas por alimentador, en las columnas de resultados de
  los estudios de DIgSILENT (`estudios_pf.COLUMNAS_RESULTADOS`).
- RF-14: EL SISTEMA calculará con el motor abierto el cortocircuito trifásico, bifásico, bifásico a tierra y monofásico
  por IEC 60909, máximo y mínimo, en cada barra, con las impedancias de secuencia del modelo.
- RF-15: EL SISTEMA calculará con el motor abierto las contingencias N-1 de líneas, transformadores y fuentes, con la
  transferencia por los puntos de maniobra del modelo y las violaciones de cada contingencia.
- RF-16: EL SISTEMA calculará con el motor abierto el balance de fases por alimentador (desbalance de corriente y de
  tensión) y propondrá reasignaciones de fase de las cargas monofásicas y bifásicas que lo reducen.
- RF-17: EL SISTEMA calculará con el motor abierto la ubicación y el tamaño de los bancos de condensadores y la
  optimización del perfil de tensión, comprobados en la máxima y en el valle.
- RF-18: EL SISTEMA calculará con el motor abierto la troncal, el punto de apertura óptimo entre dos alimentadores y la
  transferencia de carga por los puntos de maniobra.
- RF-19: EL SISTEMA calculará con el motor abierto las series temporales cuasi-estáticas con el perfil horario de cada
  alimentador, las curvas PV hasta el colapso y la capacidad de alojamiento de generación distribuida por barra.
- RF-20: EL SISTEMA calculará con el motor abierto la fiabilidad (SAIFI, SAIDI, CAIDI, ENS) con un algoritmo propio
  auditable sobre la topología y las tasas del libro de protecciones.
- RF-21: EL SISTEMA declarará no disponibles en el motor abierto el flujo armónico sin fuentes armónicas en el modelo, la
  dinámica RMS, los transitorios electromagnéticos, la puesta a tierra y el arco eléctrico, con su motivo.

### Web, informes y evidencia

- RF-22: EL SISTEMA abrirá la web, el plano y todas sus pestañas sin DIgSILENT instalado, y ofrecerá cada estudio que el
  motor abierto implemente.
- RF-23: EL SISTEMA mostrará en la web, por estudio, el motor que calculó, su estado y, si corrieron los dos, la
  comparación.
- RF-24: EL SISTEMA hará los informes de estudio y factibilidad (spec 017) con los resultados del motor abierto, diciendo
  qué motor calculó cada tabla.
- RF-25: EL SISTEMA guardará con cada resultado abierto el motor, su versión y la huella del modelo y del caso, para que
  la corrida se reproduzca.

### Lo que los agentes piden al motor abierto (2026-12-07)

El usuario, 2026-12-07: los MADRL deben «operar el motor implementado OPEN SOURCE» y hacer «todos los estudios
eléctricos». Hasta entonces MASAC evaluaba con el flujo equilibrado (`MotorAbierto`) y veía una tensión por barra: un
ramal monofásico cargado en una sola fase no se veía (114:RF-114). Y N-1, cortocircuito y confiabilidad solo los daba
DIgSILENT, así que los agentes no podían usarlos como restricción sin pedir su turno (114:RF-119). Los agentes son un
cliente más de este contrato: no traen otro motor ni otro cálculo.

- RF-26: CUANDO un agente de obras o de transferencias pida evaluar una red, EL SISTEMA resolverá su flujo por fases con
  el motor abierto por el contrato de RF-1 y le dará la tensión de cada fase de cada barra (114:RF-114).
- RF-27: EL SISTEMA dará al agente, con el mismo flujo, la carga de cada fase de cada tramo y de cada transformador, con
  0 en la fase que el elemento no tiene.
- RF-28: SI el motor por fases no está instalado o la red no trae sus fases, ENTONCES EL SISTEMA dará al agente el flujo
  equilibrado como estudio `flujo` (no `flujo_desequilibrado`), con `por_fases` en falso y su motivo; el estudio por
  fases queda bloqueado según RF-4 y no se cuenta como hecho. Es la única excepción a RF-4, y solo para los agentes:
  el episodio no se detiene, pero nadie lo lee como un flujo por fases.
- RF-29: CUANDO un agente pida las restricciones de una red propuesta, EL SISTEMA calculará con el motor abierto las
  contingencias N-1 (RF-15), el cortocircuito IEC 60909 (RF-14) y la fiabilidad (RF-20), y dará cada violación con su
  elemento, su límite y su margen (114:RF-119).
- RF-30: SI uno de esos estudios no está implementado en el motor abierto (RF-2), ENTONCES EL SISTEMA dará al agente su
  estado y su motivo, y no lo contará como cumplido.
- RF-31: EL SISTEMA dará con cada resultado que pida un agente el motor, su versión y el estado del estudio, para que el
  episodio lo registre (114:RF-118) y su paridad con DIgSILENT se mida con la tolerancia de RF-6.

## Fuera de alcance

- Flujo armónico, dinámica RMS, transitorios EMT, puesta a tierra y arco eléctrico (RF-21): se muestran no disponibles.
- ETAP (Plan Maestro §6.5): adaptador opcional, en otra spec.
- Retirar DIgSILENT: sigue como motor de referencia en paralelo.
- Cómo usan los agentes las restricciones (escudo, multiplicadores lagrangianos, recompensa): es de la 114 (RF-119). Aquí
  solo se calcula lo que piden.

## Relación con otras specs

- 002 (puertos y carriles): el carril del motor abierto es aparte del carril único de DIgSILENT (002:RF-42).
- 011 y 012 (estudios de DIgSILENT): mismas claves y columnas de resultados.
- 082 y 083 (oráculo por fases y motores de flujo): esta spec reutiliza `flujo_fases` y `motores_flujo`, sin duplicarlos.
- 042, 052 y 087 (escalera de obras): ya usan el oráculo abierto; el «Con proyecto» abierto (RF-10) toma sus obras.
- 107 (PIT): su motor abierto pasa a este contrato.
- 025, 030 y 031 (casos por año y proyección): RF-11.
- 017 (informes): RF-24.
- 114 (agentes MADRL y MASAC): sus RF-114 y RF-119 piden al motor abierto el flujo por fases y los estudios de
  restricción (RF-26 a RF-31); su T48 y su T53 dependen de las T14 y T15 de aquí.
- 111 (unifilar): su RF-35 a RF-39 sacan del oráculo la tensión por fase de cada barra y la cargabilidad por fase de
  cada tramo para las capas del plano (rama sin integrar el 2026-12-07); RF-27 reutiliza la de los tramos, y la de los
  transformadores queda por hacer.

## Criterios de aceptación

- Sin DIgSILENT instalado, la web convierte, calibra y estudia un sistema real con el motor abierto, y el informe dice
  qué motor calculó cada tabla.
- Con DIgSILENT, cada estudio implementado en los dos corre en paralelo y deja su comparación por barra y fase en Pisco.
- La matriz de estudios declara el estado de cada estudio en el motor abierto, y la suite falla si un estudio de la
  matriz no lo declara.
- Un agente de la 114 recibe del motor abierto, en Pisco, la tensión y la carga de cada fase y las violaciones de N-1,
  cortocircuito y fiabilidad con el motor y el estado de cada estudio, sin tomar DIgSILENT.

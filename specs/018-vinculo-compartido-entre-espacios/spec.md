# Spec 018 - Vínculo de proyectos de DIgSILENT compartido entre espacios de trabajo

Estado: cumplida (2026-12-13: RF-26, T19; 2026-12-06: RF-24, T17; 2026-12-04: RF-23, T16; 2026-12-01: RF-22, T15) · antes cumplida (revisión 033 del 2026-10-29) · implementada (2026-10-15; RF-9 a RF-12 añadidos y hechos el mismo día) - Fecha:
2026-10-15 - Origen: PROJECT_BINDING_MISSING sobre CA191 en un espacio de trabajo que no
aceptó el proyecto (2026-10-15)

## Contexto y objetivo

El vínculo entre un proyecto de DIgSILENT y su fuente (spec 015) se guardaba solo en el
`workspace.json` del espacio que lo aceptó. La carpeta de DIgSILENT es común a todos los
espacios, así que cualquier espacio lista el proyecto, pero no puede usarlo: la web se
bloqueaba con `PROJECT_BINDING_MISSING` sin una causa visible.

Además, «Verificar el caso base» no comprobaba el vínculo en el servidor. La primera
verificación de un proyecto sin vínculo lo creaba con la fuente activa, sin demostrar que
el proyecto procedía de esa fuente. Era el hueco que la aceptación existe para cerrar.

La huella de la fuente (`source_fingerprint`) cubre los ficheros de entrada, no las
opciones de conversión. Dos espacios con la misma fuente pueden producir DGS distintos, así
que compartir el vínculo exige comprobar también el DGS que se aceptó.

## Requisitos

- RF-1: Cuando un proyecto de DIgSILENT tiene un vínculo aceptado en cualquier espacio de
  trabajo y la fuente activa del espacio tiene el mismo modo y la misma huella, el sistema
  deberá usar ese vínculo sin repetir la aceptación.
- RF-2: Mientras el registro compartido de vínculos sea ilegible, el sistema deberá bloquear
  el uso de los proyectos con `PROJECT_BINDING_REGISTRY_UNREADABLE`, sin caer a la copia del
  espacio y sin sobrescribir el registro.
- RF-3: Cuando el espacio de trabajo no tenga ejecución fuente activa, el sistema deberá
  informar `PROJECT_BINDING_NO_ACTIVE_SOURCE`, y no un desajuste de fuente.
- RF-4: Cuando la carpeta del vínculo y la carpeta actual de DIgSILENT sean distintas, el
  sistema deberá bloquear el proyecto con `PROJECT_BINDING_FOLDER_MISMATCH`.
- RF-5: Cuando se pida verificar el «Caso base», el servidor deberá exigir un vínculo válido
  para los alimentadores pedidos antes de tocar DIgSILENT, y la verificación no deberá crear
  vínculos nuevos.
- RF-6: Cuando el DGS de un alimentador con huella registrada no sea el que se aceptó, el
  sistema deberá bloquear la acción con `PROJECT_BINDING_DGS_MISMATCH`. Un alimentador sin
  huella registrada no se bloquea por esta causa.
- RF-7: El registro compartido deberá escribirse de forma atómica, conservar todos los
  proyectos y no dejar ficheros temporales.
- RF-8: Al arrancar el servidor, los vínculos que ya tienen los espacios de trabajo deberán
  pasar al registro compartido. Si un mismo proyecto tiene vínculos distintos, gana el
  aceptado más tarde; un vínculo cuya huella no cuadra se descarta; una segunda siembra no
  cambia nada.

### Usar la fuente con la que se aceptó (añadido el 2026-10-15)

El registro compartido no bastó para CA191: el navegador abrió un espacio nuevo, sin fuente
cargada, y el proyecto quedó bloqueado con `PROJECT_BINDING_NO_ACTIVE_SOURCE`, aunque su
ejecución fuente seguía en disco en el espacio que lo aceptó y su «Caso base» estaba
verificado. La pestaña de cargas promete trabajar «sin convertir nada»; pedir que se vuelva
a cargar y convertir la misma fuente para demostrar lo que el disco ya demuestra rompía el
flujo. Tras reiniciar la web pasaba algo parecido: verificar el «Caso base» exigía la red
cargada en memoria, que no hace falta para comparar el DGS y su sidecar.

- RF-9: Cuando un proyecto esté bloqueado por `PROJECT_BINDING_NO_ACTIVE_SOURCE` o
  `PROJECT_BINDING_SOURCE_MISMATCH` y la ejecución fuente de su vínculo exista en disco, en
  este espacio o en otro, con el mismo modo y la misma huella que el vínculo, el listado de
  proyectos deberá decirlo (`binding_fuente_disponible`).
- RF-10: Cuando el operador pida usar la fuente del vínculo, el sistema deberá copiar esa
  ejecución al espacio si no la tiene, hacerla la ejecución activa, traer del espacio de
  origen la última calibración del proyecto y los DGS unidos de esa ejecución si el espacio
  no los tiene, y los libros de demanda medida que sigan en disco si el espacio no tiene
  ninguno, y devolver el estado del vínculo de los proyectos ya leídos sin volver a
  abrir DIgSILENT. Las entradas del espacio no se tocan. Si la ejecución no está, o su
  manifiesto no tiene el modo y la huella del vínculo, deberá informar
  `PROJECT_BINDING_SOURCE_UNAVAILABLE` y no cambiar nada.
- RF-11: Cuando el proyecto elegido esté bloqueado por `PROJECT_BINDING_NO_ACTIVE_SOURCE` con
  la fuente del vínculo disponible, la interfaz deberá usarla sin pedir confirmación, porque
  el espacio no tiene nada que perder; con otra fuente activa, deberá ofrecer un botón que
  diga qué ejecución se usará.
- RF-12: La verificación del «Caso base» no deberá exigir la red cargada en memoria: le
  bastan el manifiesto de la ejecución activa y el DGS con su sidecar en disco. Un DGS de una
  reconstrucción sí la exige, porque su informe se valida con lo cargado, y entonces el
  mensaje deberá decir que se cargue la red.
- RF-13: Cuando se abra la pestaña de cargas sin una lectura de proyectos en la sesión (por
  ejemplo, tras reiniciar la web), el sistema deberá mostrar la última lista leída en el
  espacio o, si el espacio no tiene ninguna, la más reciente de la misma carpeta de DIgSILENT
  en otro espacio, con el vínculo recalculado, sin abrir DIgSILENT; «Volver a leer
  proyectos» la actualiza. Como la carpeta es común, manda la lectura más reciente, sea del
  espacio o de otro; y SI una acción pide un proyecto que estaba en una lectura anterior y
  falta en la más reciente, ENTONCES el sistema la rechazará antes de abrir DIgSILENT,
  proponiendo los de sus mismos alimentadores, sea cual sea su nombre (CA191_CHN192,
  2026-11-13).
- RF-14: Cuando una acción sobre un proyecto de DIgSILENT (verificar el «Caso base» y toda
  acción nativa) reciba el nombre de una red unida o por sistema del espacio (`SISTEMA_NASCA`),
  el sistema deberá tomarlo como sus alimentadores antes de comprobar el vínculo. (Nasca,
  2026-10-24: verificar el «Caso base» con `['SISTEMA_NASCA']` falló con
  `PROJECT_BINDING_FEEDER_MISMATCH`, aunque el vínculo tenía todos sus alimentadores.)
- RF-15: Cuando la verificación del «Caso base», que lee el DGS, encuentre la ejecución activa
  con la misma fuente (modo y huella) que la del vínculo pero sin el DGS aceptado, el sistema
  deberá usar sola la ejecución del vínculo, como con
  «Usar la fuente del vínculo» (RF-10), y decirlo, en vez de pedir DGS que nunca se
  importaron. (Nasca, 2026-10-24: tras importar `SISTEMA_NASCA` se volvió a cargar la misma
  fuente; la verificación pedía `CH191.dgs` y los demás de la ejecución nueva.) Las demás
  acciones nativas trabajan sobre el proyecto ya importado y no cambian la ejecución activa
  (Chincha, 2026-10-24: puesto también en ellas, la escalera cambió sola de ejecución y falló).
- RF-16: Si el proyecto vinculado no se puede activar en DIgSILENT al verificar el «Caso base», la
  verificación deberá decir el motivo que dio DIgSILENT y marcar si el proyecto ya no existe
  (`proyecto_ausente`), en vez de «el guion terminó con el código 2 sin informe». (PE10 de prueba,
  2026-11-10: el proyecto se había borrado en DIgSILENT y el vínculo seguía en la web.)
- RF-17: Cuando `tools/sistema_web.py` retome un proyecto cuyo «Caso base» diga `proyecto_ausente`, el
  sistema deberá convertir de nuevo el grupo desde la fuente cargada (el DGS de antes es de otra
  ejecución y la web no lo importa: `SOURCE_RUN_MISMATCH`), importarlo sin borrar nada, verificar el
  proyecto nuevo y seguir con él; si la importación no deja un proyecto nuevo, deberá parar con su
  error en vez de calibrar un proyecto que no existe.
- RF-18: Cuando el registro de vínculos de la carpeta de datos de la web no tenga un proyecto, el sistema deberá
  buscarlo, solo leyendo, en el registro de la carpeta de datos anterior (`output/web/vinculos_pf.json`) y usarlo si
  su huella cuadra con su contenido y es de la carpeta de DIgSILENT en uso; nunca escribirá en ese registro.
  (2026-11-13: un proyecto aceptado el día 9 salía como «importado a mano»: su vínculo estaba en el registro
  anterior, con otros 68, y la web nueva no lo leía.)
- RF-19: Ninguna acción nativa (calibración, estudios, obras) se bloqueará por el vínculo: sin vínculo usable, el
  sistema deberá seguir con el vínculo guardado si lo hay, o con uno armado con el propio proyecto de DIgSILENT
  (origen «proyecto»), y dirá la causa como aviso informativo, nunca «se importó a mano». (Regla del usuario,
  2026-11-13: se calibra cualquier proyecto de DIgSILENT, convertido o no por el conversor.)
  Desde el paso 4 se elige cualquier proyecto leído de DIgSILENT, con sus alimentadores, y con él
  se hacen las obras, los estudios de 4.2 (también la cuasi-dinámica y la evaluación económica
  cuando tienen sus datos), la transferencia, los informes y la planificación del PIDE y de largo
  plazo, tal cual está en DIgSILENT, sin calibrarlo en la web (usuario, 2026-11-13).

### Verificar el «Caso base» con la ejecución del vínculo, de otra fuente (añadido el 2026-11-28)

El 2026-11-27 un proyecto convertido en un espacio se recalibraba desde el espacio del operador, cuya
fuente activa es otra conversión de los TXT. La calibración ya lo admitía (RF-19), pero «Verificar el
Caso base» fallaba con `PROJECT_BINDING_SOURCE_MISMATCH` y un «Trabajo fallido» rojo. Usar la fuente
del vínculo (RF-10) no sirve aquí: cambia la ejecución activa del espacio, y los demás proyectos del
mismo espacio, convertidos con la fuente activa, pasarían a fallar. RF-15 solo resuelve la misma fuente.

- RF-20: CUANDO se pida verificar el «Caso base» de un proyecto bloqueado por
  `PROJECT_BINDING_SOURCE_MISMATCH` y la ejecución fuente de su vínculo esté en disco, en este espacio o
  en otro, con un manifiesto íntegro de su mismo modo y su misma huella, EL SISTEMA verificará con los
  DGS y la geografía de esa ejecución, solo leyéndola, sin cambiar la ejecución activa del espacio y
  diciéndolo en el registro del trabajo.
- RF-21: SI la verificación del «Caso base» de un proyecto bloqueado por
  `PROJECT_BINDING_SOURCE_MISMATCH` no encuentra en disco la ejecución de su vínculo, ENTONCES EL SISTEMA
  la rechazará antes de abrir DIgSILENT con `PROJECT_BINDING_SOURCE_UNAVAILABLE` y un mensaje que diga
  qué ejecución falta y qué hacer, sin cambiar la ejecución activa.

## Fuera de alcance

- Bloqueo entre procesos: si varios procesos de la web escribieran el mismo registro, haría
  falta un bloqueo de fichero. Hoy hay un único proceso.
- Comprobación del DGS en el listado de proyectos: solo se aplica en las acciones.

## Decisiones

- El registro compartido prevalece sobre la copia del espacio. La copia solo responde cuando
  el registro no tiene el proyecto (espacios anteriores a esta spec).
- La huella de la fuente y la huella del DGS se comprueban juntas. La primera dice que la
  entrada es la misma; la segunda, que la conversión también.

## La carpeta cambia y la lectura vieja no manda (2026-12-01)

El usuario pidió importar los sistemas en su carpeta de trabajo y no en la de aceptación: «se supone que debes importar
en la carpeta que se trabaja y esa carpeta lee el conversor para hacer análisis». Al quitar la empresa del espacio, la
importación fue a la carpeta del perfil, pero la verificación del «Caso base» comparó el vínculo con la última lectura
de proyectos, que era de la carpeta anterior, y falló con PROJECT_BINDING_FOLDER_MISMATCH.

- RF-22: CUANDO cambie la empresa del espacio (la que decide su carpeta de DIgSILENT), EL SISTEMA descartará la lectura de
  proyectos de la carpeta anterior, para que la siguiente comprobación de un vínculo no la tome por la carpeta actual; la
  próxima lectura será de la carpeta nueva.
- RF-23: (Chincha, 2026-12-04) CUANDO se adopte la ejecución del vínculo de un proyecto y la red cargada en memoria sea
  de otra ejecución con la misma huella de fuente, EL SISTEMA conservará esa red como la de la ejecución del vínculo; solo
  con otra huella la descartará. (Tras reiniciar la web, cargar la fuente creaba otra ejecución, adoptar la del vínculo
  la descartaba y la calibración se planeaba sin la red: los kVA salían del DGS de todo el sistema, 179 742 kVA, y PE104
  y PN106, que miden más de lo que su red puede dar, se calibraban.)
- RF-24: (2026-12-06) CUANDO arranque la web y un registro de vínculos de una carpeta de datos anterior (RF-18) tenga
  proyectos que el registro actual no tiene, EL SISTEMA llevará al registro actual los que conserven su huella; lo que ya
  esté en el actual se quedará como está, uno alterado no pasará y el registro anterior solo se leerá. Una segunda vez no
  cambiará nada. (El registro de `output/web` era el único con los proyectos aceptados antes de mudar los datos de la web,
  065:RF-10, y la web dependía de leerlo como respaldo; así se puede retirar sin perder ninguno.)
- RF-25: (2026-12-11) CUANDO se pida calibrar un proyecto de DIgSILENT que no salió de ninguna conversión de la web (una
  copia hecha por el operador u otro proyecto sin vínculo), EL SISTEMA tomará sus alimentadores de la lectura de
  DIgSILENT, no le aplicará la guarda de 022:RF-115 ni actualizará su red desde la fuente, no verificará su «Caso base»
  contra un DGS y lo calibrará con lo que trae DIgSILENT (015:RF-70). (Pisco(1), Nasca(1) e Ica(1), copias de los
  sistemas: el guion las paraba por no ser el proyecto vinculado y la web decía «no se encontraron los alimentadores».)
- RF-26: (2026-12-13) CUANDO la cadena de un sistema vaya a calibrar y la última relectura de DIgSILENT que guarda la web
  ya traiga el proyecto, EL SISTEMA no volverá a leer la carpeta de proyectos (el vínculo ya ve el proyecto); sin él, la
  relee como siempre. (Ica: cada vuelta, con la calibración al día, releía la misma lista durante 5 minutos; el usuario:
  «una sola lectura».)
- RF-27: (Chincha, 2026-12-13) CUANDO al adoptar la ejecución del vínculo se quede la red ya cargada por tener la misma
  huella (RF-23), EL SISTEMA referirá a la ejecución adoptada también el recibo de lo leído (034:RF-20), solo si sus
  ficheros custodiados tienen los mismos bytes; si no, descartará la red cargada. (Tras reiniciar la web, la
  reconversión de la reconstrucción por medida paraba en SOURCE_READ_RECEIPT_MISMATCH: el recibo seguía nombrando la
  ejecución recién creada.)

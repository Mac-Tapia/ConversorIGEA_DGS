---
name: convertersmartgrid-lecciones
description: >-
  Lecciones aprendidas del conversor ConverterSmartGrid en las corridas reales (Pisco, Nasca, Ica, Chincha) y en su
  integración: cómo correr un sistema en DIgSILENT por la web, cómo leer su cuadre y su diagnóstico, qué hacer cuando no
  converge, cómo integrar sin tirar la máquina y cómo llevar cada lección a los agentes (MADRL). Usar ANTES de lanzar
  tools/sistema_web.py, de integrar ramas o de entrenar agentes, y al cerrar cada corrida para añadir la lección nueva.
---

# Lecciones aprendidas (mejora continua)

Cada fallo real deja aquí su lección, con el caso que la motivó, en el mismo cambio que la corrige. Una lección que
cambia el código entra además como RF con su prueba (spec 081: cada fallo, una comprobación permanente) y, si afecta a
lo que deciden los agentes, como regla del registro común `dominio/reglas_conversor.py` (114:RF-108): la escalera y los
agentes aprenden lo mismo.

## Correr un sistema en DIgSILENT

- Siempre por la web con `tools/sistema_web.py`, como el operador; nada de guiones que repitan la API.
- Dos pasos por sistema (Pisco, 07-12): (1) calibración con la máxima propia del año y las fijas coincidentes
  (`--maxima propia --criterio-fijas coincidente`), estudios, cuadre y diagnóstico; (2) el libro de cargas en bloque y
  «Con proyecto» (`--proyecto P --con-proyecto <alimentadores calibrados> --cargas-nuevas <libro>`).
- Un solo `sistema_web.py` por espacio: dos a la vez importan el mismo alimentador y se borran el proyecto (el conversor
  lo rechaza). Sistemas del mismo espacio (Nasca, Ica, Chincha) van en cadena; sistemas de espacios distintos, a la vez.
- Recalibrar solo el proyecto vinculado y calibrado (el de más calibraciones aplicadas recientes); nunca
  `--recalibrar-todo` sin orden: la huella (028:RF-47) salta lo ya calibrado.
- La recalibración solo escala demandas (101:RF-21); un libro nuevo con «Con proyecto» hecho solo se aplica y se
  verifica (042:RF-152); desde cero, la escalera. Obras solo si hay problemas y solo por la escalera.
- Un registro de cadena nuevo (`--registro-cadena`) obliga a recalcular el cuadre; con el mismo, se retoma lo hecho.

## Cuadre y diagnóstico

- El cuadre toma la última calibración de cada alimentador del mismo año de casos, en cualquier ejecución
  (091:RF-42, RF-44; Nasca 07-12: 12 de 13 salían «sin máxima calibrada» tras recalibrar uno aparte).
- Con una central en el tramo se cuadra por zonas, no contra la máxima entera (091:RF-43; NA205 salía al −83,6 %).
- «Sin flujo del sistema» en el cuadre = los estudios no incluyeron ese alimentador: mirar los avisos del plan.

## Cuando no converge

- No converger es un error del conversor, nunca un resultado: leer primero el `historial` de DIgSILENT en el informe,
  aislar con sus mensajes y corregir el conversor (oráculo antes de importar, 057; transformadores que impiden
  converger, 101). Los agentes aprenden esas correcciones (tarjeta c10 de la 114).

## Integrar sin tirar la máquina (07-12)

- Una puerta de commit a la vez: dos puertas, nueve agentes y DIgSILENT dejaron la web sin memoria y cortaron la
  escalera de Nasca. Antes de lanzar algo pesado, mirar la memoria libre.
- Ninguna puerta de commit mientras DIgSILENT corre una escalera (07-12, segunda caída: el servidor de DIgSILENT ocupa unos 2 GB; con una puerta y los agentes, la web no pudo reservar 512 MB y cortó el «Con proyecto» de Nasca otra vez). Las puertas, entre corridas.
- La web del puerto 8765 la usa el operador: no reiniciarla sin decirlo; si cae, levantarla y retomar la cadena.
- Commits solo por `cola_puerta.ps1`, con los ficheros en el índice por su ruta; no editar el árbol mientras su
  puerta corre.
- Regenerar el catálogo y el C4 después de poner los ficheros nuevos en el índice (el generador usa `git ls-files`); las
  pruebas de las imágenes del C4 redibujan en la primera corrida y pasan en la segunda.
- Ningún nombre real de distribuidora en src, tests ni specs; ningún `@import` en `styles.css` (086:RF-21).
- Revisar cada entrega de subagente (diff, pruebas, corrección) antes de integrarla; nada aparcado.
- Copiar un worktree para un subagente: el `.git` de un worktree es un fichero, y `robocopy /XD .git` no lo excluye
  (09-12: el `git init` y el commit de las copias fueron al worktree de integración; se deshizo con `update-ref` y
  `read-tree`). Borrar ese fichero en la copia y comprobar `git rev-parse --absolute-git-dir` antes de escribir.
- En PowerShell, `[IO.File]` resuelve una ruta relativa contra el directorio del proceso, no contra `Set-Location`
  (09-12: escribió el `config/entrega.json` del checkout principal). Rutas absolutas siempre.
- Una prueba en verde no prueba que el flujo use el módulo: 31 módulos solo los importaban las pruebas (009:RF-19). Y un
  paquete que el entorno de desarrollo trae por otra vía no está en el instalador (086:RF-186).

## Medidores de cabecera (08-12)

- Toda lectura de una hoja de medidor aplica su corrección: la registrada del medidor (039:RF-26, registro común de la
  empresa, RF-39) y, sin ella, la regla del perfil por prefijo de alimentador (039:RF-57; por defecto factor 1). Nada
  lee en crudo por olvido: `Cabecera` las aplica sin que se las pasen (RF-56) y una prueba permanente lo vigila. El
  pronóstico, el crecimiento, el valle y el instante del sistema leían los LL de Nasca diez veces más altos.
- La corrección se ve en la web junto a la máxima y en el `objetivo` del informe de calibración; si una calibración
  sale fuera de escala, mirar primero ahí y en el balance (RF-43, RF-49, RF-50), no buscar obras.
- Las reglas de una empresa viven en su perfil; el código no nombra empresas ni alimentadores (constitución P13).

## Retomar sin repetir (08-12)

- Un alimentador que falla en la escalera no tumba a los demás (042:RF-156); su resultado se guarda en cuanto termina,
  con su huella, y la retoma no lo repite. Antes, NA203 falló tras 4 h y se perdieron LL202, LL204 y NA102.
- Tras el bloque, el que cumple la norma sin obras solo se verifica (042:RF-155): verificar antes de subir la escalera.
- Con un estudio fallido, el cuadre y el diagnóstico se calculan igual (091:RF-46; Ica, 08-12).
- Nada en la web recorre todas las ejecuciones de un espacio en cada consulta: índice guardado en el espacio
  (091:RF-45; la web cayó con MemoryError leyendo 467 informes). Lo que crece con los proyectos se indexa.
- Un proceso que vive horas se recicla: el servidor de DIgSILENT llegó a 3,6 GB en la escalera y tumbó la web; ahora se
  cierra entre órdenes al pasar de 2 500 MB (019:RF-29).
- Un solo criterio de norma: la verificación tras el bloque juzgaba solo media tensión y el diagnóstico también la BT;
  LL202, LL203 y NA101 pasaban como «en norma» sin estarlo (042:RF-155). Decidir y diagnosticar con la misma medida.
- Antes de pedir otra tanda, leer por qué fallan los sorteos de la anterior (09-12, NA205): doce tandas de terna y
  sección al 10-20 %, todas por sobretensión de las cargas nuevas con factor negativo (flujo inverso). Un conductor
  mayor sube la tensión: si la causa no la corrige la familia del escalón, se pasa al siguiente (087:RF-95).

## Proyectos de DIgSILENT que el conversor no creó (11-12)

- Una copia o un proyecto del operador (sin vínculo, 018:RF-25) se recalibra solo en demandas aunque sea su primera vez
  (101:RF-23, regla `proyecto_existente_solo_demandas`): nada físico se cambia ni se retira. Las marcas del conversor
  (`SED_NTP_`, `BC_CAL_`) no prueban que algo sea suyo: en Pisco(1) venían con la copia y llevaban el trabajo del
  operador; retirarlas dejó la red sin converger aun con las cargas casi a cero.
- Si un flujo no converge con las cargas casi a cero, el fallo es de la red, no de la demanda: mirar qué se cambió o
  retiró en lo físico antes de tocar las cargas.
- DIgSILENT no tiene papelera ni versiones para lo borrado por la API. Lo físico se recupera con la lectura del gemelo de
  antes de la corrida (`gemelo_lectura_*.json` de `runs/<corrida>/salida`): `tools/restituir_fisico_pf.py --simular`
  primero, luego sin él (101:RF-25). Antes de borrar algo, que exista esa lectura.
- La tasa de crecimiento va en la calibración, no después, y **solo a la máxima de cada cabecera**: las fijas son fijas y
  constantes, sin tasa (usuario, 11-12; 004:RF-127). El resto, por el reparto probabilístico; luego la copia a «Cargas
  nuevas» con el bloque. En la web, el campo «Crecimiento (%)» (RF-128); un rango en cadena con `--crecimiento DESDE
  --crecimiento-hasta HASTA --crecimiento-paso PASO`, que se para en la primera que no valida y deja la última válida
  (RF-129).
- La huella de la calibración distingue «solo demandas» (101:RF-24): lo calibrado con cambios físicos se rehace una vez
  y desde entonces se retoma sin `--recalibrar-todo`.
- La web de un worktree se arranca con `PYTHONPATH=src`: sin él cargó el paquete instalado del árbol principal y no veía
  el espacio. Y la orden pasa ese mismo paquete a sus subprocesos.
- Cancelar un trabajo de la web (`POST /api/jobs/<id>/cancel`) espera a que termine su paso; reiniciar la web solo
  cuando no escribe en DIgSILENT.

## Recalibrar un proyecto que ya existe (11-12, Pisco al 5 %)

- La recalibración no verifica el «Caso base» en la cadena (015:RF-79): sin DGS en el espacio fallaba (Nasca).
- «Con proyecto» lleva la demanda exacta de «Sin proyecto»; comparar con la precisión de DIgSILENT (1e-6).
- Un alimentador de solo fijas validado por su tolerancia de medida (039:RF-38) se juzga en el cuadre con esa misma
  tolerancia (091:RF-50): con el 1 % salía «no cuadra» y «por revisar» en cada orden, y recalibrar da lo mismo.
- Si la calibración del alimentador cuadra y el flujo del sistema no (PO101 −4 %, PA217 +3,7 %), la causa no es la
  demanda: mirar en DIgSILENT la fuente duplicada, la transferencia o la SED compartida antes de recalibrar.
- La recalibración retoma el libro del bloque y los «Con proyecto» de la última orden (004:RF-138): la cadena entera
  sin pedirlos otra vez.
- Recalibrar = solo demandas. No se verifica su «Caso base» contra el DGS del espacio (el proyecto puede ser de otro TXT:
  Pisco era de agosto y el espacio de octubre → siete alimentadores «no verificados (gps_barras)» y nada calibrado), no se
  lleva la red del archivo por diferencias y no se limita a «los que cambian»: la huella (028:RF-47) salta lo ya al día
  (015:RF-79, `--recalibracion`, que pone la web).
- **Un arreglo tiene que llegar por el camino que usa la web**: la marca se puso solo con `--proyecto`, pero un sistema
  vinculado va con `--zonal`; el segundo intento falló igual. Antes de relanzar, leer la orden exacta en el registro
  (`GET /api/jobs/<id>/registro`, primera línea `$ …`) y una prueba que reproduzca ese camino, en rojo sin el arreglo.
- Leer el registro y el `recalibrar_resumen_<trabajo>.json` de la corrida (el 400 de `/demanda/ajuste/plan` trae la causa)
  antes de tocar nada; un aviso «X no se recalibran y conservan su última calibración» con una tasa nueva es un fallo.
- En el Bash de esta máquina, `MSYS_NO_PATHCONV=1` al pasar rutas `/api/...` como argumento: Git Bash las vuelve
  `C:/...`. El estado de un trabajo es `GET /api/jobs/<id>` (no bajo el espacio).
- **Una corrida fallida también escribe**: la primera de Pisco cayó en el plan, pero antes ya había llevado la red de
  octubre por diferencias (`actualizar_red_<id>.json` a las 19:08). Tras un fallo, buscar qué dejó escrito
  (`actualizaciones_red/`, `runs/*/salida/*.json` más nuevos que la última calibración válida) antes de relanzar.
- «Una carga no consume lo escrito» con la barra en tensión: mirar en DIgSILENT las fases del transformador frente a las
  de la carga y la barra, y comparar el caso con el «Caso base». SE30466: la red base pasó a trifásica y la etapa de
  `SED_NTP_` seguía con `TR_50kVA_1F` (D/D): tres fases iguales, `m:U1` = 0 y la carga en triángulo a 0 kW. Una etapa del
  conversor que sobrescribe un elemento queda vieja cuando la red base cambia: se repara antes de calibrar (022:RF-130).
- Lo mismo con los tramos de `Fichas_`: AL105 siguió con la SED a 0,98/0,34/0,64 p.u. porque su etapa tenía
  `SEC_1091_903921` con `AA05003D_10kV_FICHA_2F` y la base ya era trifásica. Antes de calibrar, toda etapa del conversor
  (`SED_NTP_`, `Fichas_` y las que vengan) toma de la base sus fases y su largo (022:RF-131); si sus barras difieren, no
  se toca y se informa. Vale para cualquier alimentador, sistema y empresa: el flujo lo hace solo, sin sondas a mano.
- **Una recalibración recorre todo el sistema**: la de Pisco calibró 5 y luego 11 de 22 porque la regla «solo los sin
  calibración válida» de la actualización por diferencias (022:RF-111) se aplicaba también al recalibrar (015:RF-79).
  Señal: el plan nombra menos alimentadores que el sistema sin decir por qué.
- **Una tasa que no cabe no bloquea**: PA218 pedía 188 kW con el 5 % y su red daba 183 kW; se calibra con lo medido y el
  exceso va al diagnóstico de «Con proyecto» (004:RF-137). Nunca un alimentador «bloqueado» por la tasa.
- **Sin medición = fuera de servicio, también en un proyecto existente** (022:RF-112, 101:RF-23 enmendado): AL107 (0 kW)
  y PI101 (sin registro numérico en el año) siguieron en servicio porque el proyecto existente se saltaba la regla y el
  medidor con error no llegaba al plan. Revisar en el plan que cada alimentador sin medición diga «fuera de servicio».
- **Cubículos de más o sin elemento** (022:RF-132): SU FUNDO GINI quedó con tres cubículos para dos extremos, uno grabado
  en `SED_NTP_` por una corrida anterior; al adelantar la etapa, DIgSILENT dijo «Cubicle/Feeder … point to same Element»
  y ni «Cargas nuevas» ni «Con proyecto» calculaban. Se quitan de la etapa del conversor que los añadió, con ella
  grabando; nunca de la variación de una carga nueva ni del operador. Antes de crear algo en DIgSILENT, mirar si ya
  existe: si existe, no se pone ni se duplica.
- **Solo fuente = fuera de servicio** (022:RF-114 enmendado): SI114, 127 m de línea sin SED ni cliente, queda fuera de
  servicio como el que no tiene medición, y en la recalibración el sin medición va al plan aunque la huella no lo elija.
- **Tras recalibrar, la cadena completa**: activar las cargas nuevas (desactivadas, con su demanda al 100 %), verificar
  «Cargas nuevas», recalibrar «Con proyecto» desactivando solo sus cargas y obras (no las variaciones de «Sin proyecto»),
  diagnosticar por norma; lo que cumple no se toca; lo que no, sigue desde sus obras y, si no basta, oráculo y DIgSILENT.
  La orden de la web lleva `con_proyecto` y el libro del bloque; sin ellos, la cadena terminaba en estudios con «Con
  proyecto» viejo.
- Orden para el siguiente sistema (Nasca, Ica, Chincha, otra empresa): leer el plan entero antes de que calibre (todos
  los alimentadores, sin bloqueados por tasa, los sin medición fuera de servicio) y, al terminar, que el informe traiga
  `sed_ntp_fases` con lo reparado en las etapas; si un alimentador «no consume lo escrito», es una etapa vieja: no relanzar
  sin hallar el elemento.

## Escalera sobre una red sin sus cargas (12-12, Pisco AL209)

- Una variante con una carga nueva a «?» p.u. no es una obra que no cumple: la red dejó de tener sus cargas. Se para y se
  busca la causa; seguir midiendo costó dos horas y 32 variantes inútiles (081:RF-101 lo hace solo).
- La tensión de una barra existente no prueba que su carga esté: sin la carga da la de la fuente (1,058 en AL209). Mirar la
  barra propia de la carga (NODE_T_*) o la carga misma.
- Cada recalibración adelanta 10⁶ s la hora de los casos que calibra. Un caso que no se adelantó deja inactivas las etapas
  fechadas con la hora de otro, aunque su variación esté activa. Comparar `iStudyTime` de los casos y `tAcTime` de las
  etapas antes de suponer un borrado (081:RF-100).
- Subir la hora dentro de una orden no se mantiene: el servidor repone la de su foto. Lo que persiste es mover la etapa.
- Un `__enter__` que falla no llama a `__exit__`: el escenario temporal se quedaba activo en el caso (081:RF-102).
- Antes de cancelar un trabajo, guardar su registro: al terminar se borraba (081:RF-103 ya lo conserva).
- Auditar en cuanto aparece algo raro en el registro: no esperar a que el usuario pregunte por qué tarda.

## Sistemas completos por SET (11-12, Chincha)

- Antes de importar un sistema nuevo, revisar el DGS por grid: cada SET su ElmNet, sus alimentadores y cargas, ninguno
  vacío. Un alimentador del TXT con solo su fuente (PN208, CN103) no se dibuja vacío: va en `solo_fuente` del manifiesto
  con su causa (022:RF-129). Comparar la lista de la estructura con el libro de medidores: un alimentador nuevo (CHN101)
  puede tener medidor y no estar en la lista vieja de la web.

## Tasa de crecimiento y traslados entre alimentadores (18-12, Ica y Pisco)

- **Un caso que no converge no se guarda** (004:RF-162): el 10 % tumbó «Cargas nuevas» de Ica (IN111 y SM117 sin obras) y
  el guion lo había guardado antes de mirar. Primero el flujo, después guardar; si un alimentador no admite la tasa entera,
  lleva la parte que converge y se dice cuál y cuánta.
- **«Cargas nuevas» se renueva aunque el alimentador de la orden no tenga cargas nuevas** (118:RF-104): SL142 quedó con 41
  cargas viejas. La tasa va la última: toda orden de estudios vuelve a copiar «Cargas nuevas» de «Sin proyecto» y la borra.
- **Si el operador dice que un cliente o una parte de la red pasó a otro alimentador y el archivo es anterior**, la máxima de
  hoy no se reparte entre las cargas de antes: primero el traslado en DIgSILENT (`tools/transferencia_definitiva_pf.py`,
  098:RF-72) y su registro (098:RF-71), después calibrar los dos alimentadores.
- La máxima de un alimentador que cedió o recibió carga se toma solo desde la fecha del traslado.
- **Una etapa adelantada conserva su orden, haya o no segundos libres** (118:RF-105; Pisco, 18-12): crear una variación baja
  la hora del caso, y treinta etapas quedaron del revés; la migración de SI112 dejó de mandar y «Con proyecto» no calculaba.
- **Restituir no es solo borrar lo creado**: la hora del caso y las fechas de las etapas también cambian. Que converja no
  prueba que la red sea la de antes: comparar tipos, tensiones y maniobras con la lectura previa (al restaurar a mano, una
  obra quedó antes de las fichas, 70 tramos de AL105 perdieron su sección y los tres casos convergían igual).

## Máximas de 15 minutos del año (18-12, los cuatro sistemas)

- Antes de calibrar un sistema, listar las cinco mayores de cada alimentador y mirar los días de alrededor: pico de un
  día = falla o maniobra; nivel que dura hasta el último registro = carga que entró (los meses de antes se declaran en
  `calibracion.dias_atipicos`, CA206: 6,9 kW en vez de 136); nivel que dura días y vuelve = transferencia.
- Un exceso de menos del 5 % sobre lo demás no es atípico (004:RF-165; CO101, NA205).
- Un registro de 3 276,7 kW es un medidor en su tope (32 767): la máxima real es algo mayor.
- Máxima en un mes sin libro de clientes: sus fijas no tienen registro de ese instante y el alimentador no se calibra
  (LL202). Pedir desde la primera orden `--maximo-mes` para los que tengan fijas y caigan en ese mes.
- Una guardia compara las máximas leídas con las esperadas y cancela antes de que se escriba en DIgSILENT.

## Llevar la lección a los agentes

- Toda regla nueva del conversor entra en `reglas_conversor.REGLAS` con su cita y una prueba que la nombre por su id; su
  huella cambia y una política entrenada con otra huella no se usa (114:RF-113).
- Lo que el conversor no da por bueno (no cuadra, sin diagnóstico, no converge, obra en una recalibración) no entrena.

## Cargas en su instante, sin confundir lo del conversor con lo del operador (18-12, Ica)

- Toda orden que escribe demandas registra lo que escribió (`guardar_lo_escrito`, 083:RF-27). El 17-12 se pusieron 883 SED
  medidas sin registrarlo; el 18-12 la recalibración tomó 1 100 cargas por cambios a mano y 23 de 24 alimentadores no
  cuadraron. Al recalibrar, la medición nueva manda (014:RF-36).
- Antes de escribir en DIgSILENT, sumar por alimentador fijas + medidas + lo conservado «a mano» contra su cabecera: es
  cuestión de segundos con el plan y el escaneo. El oráculo lo dijo a los 16 s y la orden siguió 20 minutos más.
- «N cargas cambiadas» en el escaneo, con N casi igual al total de SED, es una escritura del conversor, no del operador.

## Lo que falla en silencio (18-12, Ica)

- Un plan B callado es un fallo: el reparto en paralelo caía a serie (`cannot pickle 'SuperLU' object`) y solo lo decía al
  final del informe; 96 minutos. Todo plan B se dice en el registro en el momento, con `AVISO:` (041:RF-12).
- La prueba del paralelo usaba un oráculo de mentira que sí se serializaba: estaba en verde con el real roto. Lo que cruza
  de proceso se prueba con el objeto real (`entrada_oraculo.json` lo reproduce sin DIgSILENT en un minuto).
- Antes de lanzar un sistema, comparar por alimentador fijas + SED medidas con su cabecera: lo que no cabe cede solo
  (004:RF-161), no para la orden.
- Una regla de plausibilidad compara las mismas unidades: kVA con kVA (039:RF-63). Una fija liberada se dice al usuario.
- Al empezar el siguiente sistema, buscar `AVISO:` en el registro en los primeros minutos.
- El servidor de DIgSILENT recarga los guiones de `tools/` en cada orden, pero no los módulos del paquete: con código
  corregido se reabre solo (019:RF-31). No editar `src/` con una orden en curso.
- Un guion de edición calcula y comprueba el texto nuevo **antes** de abrir el fichero para escribir: `open(f, 'w')` antes
  de un `assert` que falla lo deja vacío (18-12, una prueba, recuperada de la sesión).

## Tasas, memoria y cierre (19-12)

- La tasa medida en la cabecera es bruta: cuenta dos veces los clientes que ya entran en bloque. Todo plan por años (corto
  plazo, PIDE y SET nueva) toma la neta o la vegetativa del perfil, por un solo punto de entrada (118:RF-18).
- Ninguna edición del árbol mientras corre un pytest, aunque parezca en otro módulo: las pruebas de gobierno leen todo.
- El asunto de un `feat` cita `NNN:RF-n`; `feat(NNN,…)` no vale y la puerta no lo ve, porque mira el commit antes de que
  exista (033:RF-21).
- Una medida por versión sale de las filas crudas: el recuento por versión del oráculo daba siempre vacío (082:RF-142).

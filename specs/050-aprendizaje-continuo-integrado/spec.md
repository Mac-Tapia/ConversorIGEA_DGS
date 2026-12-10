# Spec 050 — Aprendizaje continuo integrado

Estado: aprobada · Fecha: 2026-11-01

## Contexto y objetivo

El usuario exige que LLM, PINN, RNN y los demás componentes integrados cooperen
en aprendizaje automático, diagnóstico, propuestas y mejora de sus propios datasets,
usando evidencia real de este proyecto. Entrenar familias por separado no acredita
su sincronización. Esta spec amplía 024/027 y consume 043–048, sin reabrir specs cerradas.

## Requisitos funcionales (EARS)

- RF-1: CUANDO comience un ciclo de aprendizaje, EL SISTEMA fijará una instantánea común de archivos, contexto, episodios y versiones, con hashes, antes de preparar los datasets de cada familia.
- RF-2: CUANDO el ciclo prepare datasets, EL SISTEMA conservará el vínculo de cada muestra con la instantánea, su origen observado, simulado nativo o redactado, y las particiones causales compartidas por observación o escenario.
- RF-3: SI falta una etiqueta física nativa, ENTONCES EL SISTEMA impedirá que una respuesta del LLM o de otro sustituto se use como si fuera verdad eléctrica observada.
- RF-4: CUANDO haya nuevos datos válidos o deriva según 027, EL SISTEMA programará un ciclo idempotente mediante la cola y el coordinador existentes, con presupuestos de tiempo, memoria, GPU y licencia, cancelación y prioridad del operador.
- RF-5: CUANDO los modelos cooperen en una propuesta, EL SISTEMA conservará qué aportó cada versión: interpretación del LLM, pronóstico temporal, estimación física, alternativas de optimización, evidencia recuperada y validación nativa.
- RF-6: CUANDO ajuste un candidato, EL SISTEMA conservará ejemplos históricos válidos y comprobará por familia y contexto la retención de capacidades anteriores, sin reutilizar prueba para elegir hiperparámetros.
- RF-7: CUANDO publique versiones compatibles para uso conjunto, EL SISTEMA exigirá puertas individuales y evaluación conjunta sobre evidencia reservada, reapertura de los artefactos y reversión al conjunto anterior; un empate o deterioro no acredita mejora.
- RF-8: SI falta un adaptador, dato, recurso o validación obligatorios, ENTONCES EL SISTEMA registrará el bloqueo del ciclo y mantendrá el conjunto aceptado, sin anunciar entrenamiento ni sincronización completos.
- RF-9: CUANDO el sistema proponga nuevos escenarios o anotaciones para aprender, EL SISTEMA validará su procedencia y consistencia, conservará los rechazados y evitará usar sus propias predicciones como recompensa o etiqueta verdadera sin contraste independiente.
- RF-10: CUANDO web o CLI muestren el aprendizaje, EL SISTEMA distinguirá preparación, entrenamiento, selección, evaluación, publicación, activación y aceptación nativa, con las versiones y motivos reales de cada estado.
- RF-11: CUANDO se prepare un ciclo sobre rutas reales declaradas, EL SISTEMA generará un manifiesto de procedencia por registro y un contexto del ciclo en una carpeta nueva.
- RF-12: MIENTRAS prepara el ciclo, EL SISTEMA leerá los almacenes de origen sin escribir en ellos.
- RF-13: EL SISTEMA calculará la huella 043 de un episodio solo con los catorce campos de su identidad leídos del episodio o de un complemento declarado.
- RF-14: SI un complemento declarado contradice un campo del episodio, ENTONCES EL SISTEMA pondrá el episodio en cuarentena en vez de sustituir el campo.
- RF-15: SI un registro consumido por una familia no tiene procedencia demostrable, ENTONCES EL SISTEMA lo reportará en cuarentena con su motivo y no emitirá referencia para él.
- RF-16: CUANDO prepare la vista del búfer, EL SISTEMA copiará solo los episodios que pueden enseñar y tienen referencia.
- RF-17: DONDE un registro documental no traiga fecha propia, EL SISTEMA usará como instante la fecha de sellado de su manifiesto y dejará escrito ese origen.
- RF-18: SI el registro pertenece a una fuente física, ENTONCES EL SISTEMA no le aplicará el instante de sellado de RF-17.
- RF-19: CUANDO una serie de cabecera quede apartada, EL SISTEMA la reportará con el motivo textual del lector y conservará el bloqueo de la familia GRU.
- RF-20: SI una serie de cabecera no se vincula a una única identidad 043, ENTONCES EL SISTEMA la pondrá en cuarentena sin atribuirle otro contexto.
- RF-21: SI falta la ruta de una fuente, ENTONCES EL SISTEMA la declarará pendiente junto con las familias que quedan sin preparar.
- RF-22: MIENTRAS el ciclo no pida series concretas de cabecera, EL SISTEMA aplicará a sus objetivos el apartado con motivo y el tramo común de la lectura de cabeceras de 060:RF-5.
- RF-23: CUANDO capture un episodio, EL SISTEMA guardará en su contexto físico el periodo, el criterio de fijas y la huella del perfil que consten.
- RF-24: CUANDO una los datasets de lenguaje, EL SISTEMA bloqueará la unión si un registro de origen cambia de partición.
- RF-25: SI el complemento de identidad no nombra a su responsable, ENTONCES EL SISTEMA lo rechazará.
- RF-26: CUANDO referencie un registro generado por plantilla, EL SISTEMA usará como fuente la parte sellada del dataset y conservará su etiqueta de maestro.
- RF-27: DONDE se declare el proyecto de un libro de sistema, EL SISTEMA vinculará sus series al caso base más reciente de ese proyecto con identidad 043 completa.
- RF-28: CUANDO genere casos evolutivos desde escaleras guardadas, EL SISTEMA reportará el parámetro que falte en vez de crear el caso sin él.
- RF-29: CUANDO una consulta reservada de recuperación la redacte el maestro, EL SISTEMA la marcará con ese origen y la informará por separado de las humanas al evaluar.
- RF-30: CUANDO prepare las órdenes del ciclo, EL SISTEMA calculará la huella de la política a partir de las políticas 044 con que se evalúa.
- RF-31: EL SISTEMA medirá el presupuesto de memoria del ciclo con el mismo criterio que cada trabajador: en Windows, el margen comprometible con al menos 0,5 GiB físicos.
- RF-32: CUANDO se prepare el plan del ciclo, EL SISTEMA lo construirá desde las fuentes declaradas o presentes en el almacén del asistente, con la huella SHA-256 de cada dataset, sin escoger espacio, contexto, dataset ni presupuesto que el operador no declare.
- RF-33: CUANDO valide el plan del ciclo, EL SISTEMA enumerará todo lo que falta o ya no coincide, por campo, familia, fuente y huella, en palabras del operador con la opción que lo resuelve; un plan con faltas no se escribe y la cola lo revalida antes de congelar.
- RF-34: EL SISTEMA incluirá en el plan una matriz de las siete familias con fuentes y huellas, contexto, referencias, cuarentena, recursos, revisión, puertas obligatorias y estado `listo_para_preflight` o `bloqueado_por_datos` con su motivo; ninguna puerta obligatoria se quita desde el plan.
- RF-35: MIENTRAS solo prepara el plan, EL SISTEMA escribirá únicamente los manifiestos en la carpeta nueva declarada y el plan en la ruta declarada, sin congelar instantánea, crear ciclos ni entrenar.
- RF-36: SI falta el plan del ciclo, CUANDO la vigilancia vea datos nuevos suficientes, EL SISTEMA preparará el plan solo, en una carpeta nueva del almacén de aprendizaje, y encolará el ciclo con él.
- RF-37: CUANDO prepare el plan solo, EL SISTEMA usará como espacio el de la última corrida por la web y, si en la sesión no hubo ninguna, el espacio guardado más recientemente.
- RF-38: CUANDO prepare el plan solo, EL SISTEMA reconstruirá un dataset v2 desde el almacén en una carpeta nueva, sin escribir en el almacén ni en el dataset que ya había.
- RF-39: CUANDO prepare el plan solo, EL SISTEMA declarará como fuentes las que el espacio y el almacén ya tienen: el libro de cabecera del espacio, los casos de las escaleras guardadas de sus proyectos y el corpus sellado del almacén, cuando existan.
- RF-40: CUANDO prepare el plan solo, EL SISTEMA usará el presupuesto por defecto declarado como constante, con su motivo escrito junto a ella.
- RF-41: SI una familia no tiene su fuente o ninguno de sus registros tiene procedencia, ENTONCES EL SISTEMA la omitirá del plan preparado solo, con lo que le falta, y preparará el ciclo con las demás.
- RF-42: SI el preflight del ciclo bloquea algunas familias y otras quedan preparadas, ENTONCES EL SISTEMA omitirá las bloqueadas con su motivo y seguirá el ciclo con las preparadas.
- RF-43: EL SISTEMA anotará un bloqueo o una omisión de la vigilancia solo cuando cambie su motivo, no en cada vuelta.
- RF-44: SI el plan vigente lo preparó el sistema, CUANDO la vigilancia vea datos nuevos suficientes, EL SISTEMA lo preparará de nuevo con esos datos, y nunca sobrescribirá un plan que declaró el operador.
- RF-45: MIENTRAS corre un ciclo con un plan preparado solo, EL SISTEMA exigirá a cada familia todas sus puertas de promoción (071:RF-3, RF-4), de modo que entrenar no promueva ningún candidato que no pase la suya.
- RF-46: CUANDO un ciclo automático termine bien, EL SISTEMA dará por usados los datos que lo dispararon, para no lanzarlo otra vez con los mismos.
- RF-47: SI la GPU la tiene otro proceso vivo cuando la vigilancia pide el ciclo, ENTONCES EL SISTEMA no lo encolará, anotará quién la tiene (RF-43) y lo encolará en una vuelta siguiente con la GPU libre.
- RF-48: MIENTRAS corre el ciclo, SI otro trabajo de la web queda en cola o en curso o la GPU la toma otro proceso, ENTONCES EL SISTEMA pedirá parar al ciclo y lo terminará si no ha parado en 30 s, de modo que suelte el carril.
- RF-54: EL SISTEMA encolará el ciclo en un carril propio de la web («aprendizaje»), distinto del de la conversión, la
  calibración y DIgSILENT, de modo que ninguna orden del conversor se rechace ni espere por un ciclo en curso, y
  `tools/sistema_web.py` solo esperará a los trabajos de su mismo carril. Usuario, 2026-12-04: «el ciclo de aprendizaje
  debería tener su propio carril; no debería afectar en nada al conversor, según su flujo de trabajo y su arquitectura»;
  esa madrugada un ciclo lanzado a las 02:07:56 tomó el carril `engine` del espacio de Pisco y su recalibración se
  quedó esperando, porque la web rechazaba la orden con 409 y el ciclo, sin nada en cola, no cedía (RF-48). Tampoco
  al empezar: `sistema_web` no espera a ningún ciclo del espacio, reconocido por su carril o, si una web no lo trae,
  por su tipo `aprendizaje:*`. Usuario, 2026-12-04 (TM103 de Chincha, parada detrás del ciclo hasta cancelarlo a
  mano): «su carril del ciclo de aprendizaje no debió parar la calibración; ya es libre e independiente».
- RF-49: CUANDO elija el espacio del ciclo (RF-37), EL SISTEMA descartará los espacios que anotó la aceptación de la versión (100:RF-24) y los que nombran sus variables.
- RF-50: CUANDO el ciclo suelte el carril (RF-48), EL SISTEMA lo dirá en el Registro con su motivo, terminará el trabajo sin darlo por fallido ni por usados sus datos (RF-46) y dejará que la vigilancia lo pida otra vez.
- RF-51: CUANDO una etapa del ciclo termine bloqueada, EL SISTEMA dirá en el ciclo su motivo tal como lo dio la
  etapa (su «reason», su «motivo» o sus «fallos») y, si no dio ninguno, que no lo dio. El 2026-11-29 el
  primer ciclo real quedó bloqueado con «pinn: » aunque la PINN explicaba por qué no entrenaba.
- RF-52: CUANDO una corrida de la web deje episodios nuevos de los agentes de obras y control (114:RF-45), EL SISTEMA
  los contará como datos nuevos para RF-4, con su procedencia y por fuente y empresa, y el ciclo incluirá a MASAC y a
  MAPPO-GAT junto al LLM, el PINN y los de pronóstico. Usuario, 2026-12-02: «que vayan entrenando los MADRL al entrar en
  operación, de aprender cada vez más».
- RF-53: EL ciclo evaluará la cooperación: el pronóstico que usa el agente, el oráculo que mide sus pasos y el LLM que lo
  explica se evalúan juntos sobre evidencia reservada (RF-7); si una versión nueva de uno empeora el conjunto, no se
  publica aunque pase su puerta individual.
- RF-55: CUANDO un ciclo automático corra sus etapas y no promueva ningún modelo (un candidato rechazado por sus
  puertas, una familia bloqueada por datos), EL SISTEMA dará por usados los datos que evaluó, como en RF-46, y el
  siguiente ciclo esperará a que la vigilancia vea datos nuevos suficientes (026:RF-23); uno que se bloquee antes de
  sus etapas, ceda (RF-50) o se cancele no los gasta. Usuario, 2026-12-04: «la actualización se debe hacer de forma
  automática: el conversor debe hacer un nuevo entrenamiento cuando se tenga un dataset bastante para un nuevo
  entrenamiento». Ese día el ciclo de las 15:53 evaluó y no promovió nada, salió con 2 y las mismas 45 órdenes lo
  relanzaron en cada vuelta y en cada reinicio de la web.
- RF-56: CUANDO la vigilancia cuente los datos nuevos (RF-4), EL SISTEMA contará también las líneas nuevas de los
  episodios de los agentes de obras, por fuente y empresa, y los libros nuevos o cambiados de la medición de cabecera de
  cada espacio, desde el corte de lo ya usado, sin abrir los episodios ni los libros.
- RF-57: CUANDO haya al menos `MINIMO_EPISODIOS_AGENTES` episodios nuevos de los agentes, `MINIMO_LIBROS_CABECERA`
  libros de cabecera nuevos o cambiados o `MINIMO_CANDIDATOS_COLAB` candidatos traídos de Colab sin puerta local, EL
  SISTEMA pedirá el ciclo común con ese motivo, como con los episodios del gemelo y las órdenes (026:RF-23).
- RF-58: CUANDO la etapa de las familias vinculadas del ciclo termine bien, EL SISTEMA avanzará el corte de los episodios
  de los agentes, de los libros de cabecera y de los candidatos traídos que examinó; si la etapa cede o falla, no lo
  avanzará (RF-46, RF-50).
- RF-59: CUANDO corra el ciclo con episodios de los agentes, EL SISTEMA anotará en el registro 043 de MASAC y de
  MAPPO-GAT el dataset de episodios de su próximo entrenamiento, con las líneas y la huella de cada fichero por fuente y
  empresa, y dirá que ese entrenamiento se cierra en Colab.
- RF-60: CUANDO corra el ciclo con la medición de cabecera de un espacio, EL SISTEMA medirá en la CPU los métodos de
  perfil del pronóstico 089 y registrará en 043, por espacio, clase y magnitud, un único candidato: el método ganador,
  con la huella del dataset y la de su informe.
- RF-61: EL SISTEMA promoverá el método de perfil de RF-60 solo si su WAPE de prueba es menor que el de la referencia
  ingenua estacional en los mismos instantes; si no, lo registrará rechazado con ese motivo.
- RF-62: CUANDO se traiga un candidato de Colab, EL SISTEMA lo dejará pendiente de su puerta local, y el ciclo siguiente
  se la pasará solo, sin que el operador la lance.
- RF-63: CUANDO un candidato traído termine su puerta local, EL SISTEMA lo registrará en 043 bajo su familia con su
  decisión, su diagnóstico y la huella de su `candidato.json`, y lo promoverá solo si pasa su puerta individual y la
  conjunta (RF-7, RF-53).
- RF-64: SI el paquete de un candidato traído no es el último que se preparó de su familia en este equipo, o falta el
  dato local con que su puerta mide, ENTONCES EL SISTEMA lo registrará bloqueado por datos con lo que falta, sin
  activarlo.
- RF-65: CUANDO vuelva de Colab un candidato del pronóstico 089, su puerta local medirá de nuevo en la CPU con los pares
  de prueba que trae, y pasará solo si su dataset es el del paquete preparado aquí y el ganador mejora al perfil elegido
  en la mejora fijada por la 089.
- RF-66: SI la puerta local de una familia ya registra su candidato en 043 (la PINN y el intérprete), ENTONCES EL
  SISTEMA anotará su decisión sin registrarlo otra vez.
- RF-67: (auditoría del 2026-12-06) CUANDO vuelva de Colab un candidato del intérprete con validación cruzada, su
  puerta local correrá sola con la del intérprete (`asistente_entrenar.py --examinar-colab`), con el corpus completo que
  anotó el `preparar.json` de su paquete, y anotará la decisión de la herramienta (RF-66, 113:RF-107). Hasta el
  2026-12-06 esa familia no tenía examinador y sus tres candidatos quedaron bloqueados por datos.
- RF-68: (2026-12-07) EL SISTEMA no aprenderá de un episodio que el conversor no da por bueno (cabecera que no cuadra,
  «Con proyecto» sin diagnóstico, obra física en una recalibración): lo juzgará con el registro de reglas de la 114
  (`reglas_conversor.episodio_admitido`, 114:RF-108, RF-110) y contará los descartados aparte. La mejora continua del
  conversor y la de los agentes usan así las mismas lecciones.
- RF-69: (2026-12-08) CUANDO el registro promueva un candidato de MASAC traído de Colab, tras su puerta y la
  conjunta (RF-53, RF-63), EL SISTEMA lo dejará como la política MASAC del modo sombra de la web, con la anterior guardada
  para volver atrás; al examinarlo no se instala, porque la puerta conjunta aún puede rechazarlo. SI no se puede dejar,
  ENTONCES la promoción queda y el motivo se dice (auditoría del 2026-12-08: un MASAC promovido no llegaba a la sombra).
- RF-70: (2026-12-08) CUANDO cambien las órdenes o los informes del almacén del asistente, la vigilancia reconstruirá el
  dataset v2 en una carpeta nueva con la huella de sus fuentes, y `reentrenar_modelos.py` leerá por defecto el más
  reciente.
- RF-71: (2026-12-08) EL SISTEMA dirá para cada familia del ciclo (transformer, clasificador, gru, pinn, evolutivos,
  embeddings y qlora) sus familias de Colab o el motivo por el que no entrena allí.

## Requisitos no funcionales

Reutilizar búfer 024, cola web, `TrainingCoordinator`, `RegistroModelo` y contexto
043; no crear un segundo motor nativo ni promover modelos desde texto libre.
Los datasets de lenguaje, series y grafos tienen representaciones distintas;
comparten identidad y procedencia, no objetivos ni etiquetas intercambiables.
Los permisos y las condiciones de implementación nativa siguen sus specs vigentes.

Aclaraciones de RF-1/RF-2/RF-3/RF-8 (P19, 2026-11-08): el corpus documental
tiene identidad propia por nombre y huellas, separada de los proyectos físicos 043.
Una referencia a una observación declara contexto, fuente congelada, registro fuente,
instante con zona y huella del contenido representado; ninguna familia inventa esos
datos ni infiere aceptación eléctrica del contexto documental. La preparación relee
las particiones que consume cada trabajador y bloquea discrepancias antes del ajuste.
Una fuente sin productor verificable conserva un bloqueo; no se presenta como vista válida.

Aclaraciones de RF-4/RF-10 (P19, 2026-11-08): la vigilancia encola un único ciclo
con plan explícito, idempotencia y cancelación cooperativa entre etapas. El permiso
de autoentrenar estuvo apagado por defecto hasta el 2026-11-13; carecer de plan registra bloqueo.
Aclaración de RF-4 (usuario, 2026-11-13): el permiso de empezar desaparece. El ciclo se
programa siempre, salvo la orden explícita `CSG_AUTOENTRENAMIENTO=0` (071:RF-6), y lee su
plan de los datos del asistente (`aprendizaje/plan.json`) o de `CSG_APRENDIZAJE_PLAN`, que
solo cambia la ruta. Sin plan sigue el bloqueo visible de RF-8, y la promoción sigue con sus puertas.

Aclaraciones de RF-13/RF-15 (T6, 2026-11-08): los episodios reales traen fuente, proyecto,
alimentadores, caso y huellas de topología, controles y escenario, pero no `profile_hash`,
y la mayoría tampoco periodo ni criterio de fijas. `clave_contexto` exige los catorce campos:
una huella calculada con menos no es una identidad 043 y no entra en el mapa de proyectos,
porque abriría la comprobación física de `muestra_de_registro`. Lo que falta lo aporta un
complemento declarado por el responsable, o el episodio queda en cuarentena.

Aclaración de RF-19 (integrador, 2026-11-08): el bloqueo de la familia GRU rige cuando se piden series concretas; sin
pedirlas, las apartadas constan en la preparación con su motivo y el ciclo sigue con las demás (RF-22). Motivo: dos lectores
del mismo libro daban criterios distintos, y la excepción de 060:RF-5 no llegaba al ciclo.

Decisiones del integrador para los datos anteriores a RF-23 (2026-11-08): el complemento declara `declarado_por`; el
periodo es el del episodio si lo trae y, si no, el mes de la última calibración de su proyecto; el criterio de fijas es el
del informe de calibración; `profile_hash` es la huella del perfil vigente, declarada al preparar y no capturada. Las
consultas reservadas de recuperación del maestro no son humanas y no sustituyen a 047/077.

Aclaración de RF-32 y RF-36 a RF-46 (usuario, 2026-11-27: «nada debe estar bloqueado y el reentrenamiento automático debe
hacerse cuando ya tenga un dataset suficiente para hacer un entrenamiento»). La vigilancia veía «45 órdenes nuevas…» y
cada minuto anotaba «Falta el plan del ciclo de aprendizaje»: 2,6 MB de líneas iguales y ningún entrenamiento, porque
la herramienta que prepara el plan existía pero nadie la llamaba. RF-32 sigue rigiendo para el plan que declara el
operador con la herramienta; cuando no lo hay, el sistema lo prepara solo y deja escrito en el informe de la
preparación qué espacio, fuentes y presupuesto eligió y por qué. «Datos suficientes» es el umbral de la vigilancia
(026:RF-23: 10 episodios o 20 órdenes nuevas); por familia, que tenga su fuente y al menos un registro con
procedencia. Cada trabajador conserva además sus propios mínimos y puertas: un ciclo con pocos datos rechaza su
candidato, no promueve. Una familia omitida no es un fallo del ciclo, y tampoco se presenta como entrenada.

Aclaración de RF-39: la medición de cabecera entra cuando el espacio la tiene como un libro; si es una carpeta de
varios libros, la GRU se omite diciendo que hay que declarar cuál, porque el ciclo aprende de un libro y elegir uno
por su nombre mezclaría sistemas. La zona horaria de las series es la del perfil de la empresa (`zona_horaria`); sin
ella la GRU se omite con ese motivo (constitución P13: no se supone la de ninguna empresa). El corpus generativo es
`corpus_llm/` del almacén; sin él, QLoRA se omite.

Aclaración de RF-47 a RF-50 (2026-11-28, 11:31): al reiniciar la web, el ciclo automático se encoló en el carril `engine`
con la GPU en manos de la suite; su entrenamiento quedó «bloqueado: GPU ocupada», pero el trabajo siguió ocupando el carril
y la aceptación de la 100 esperó detrás («su carril lo tiene «Ciclo conjunto de aprendizaje»: se espera a que termine»)
hasta que se canceló a mano. Además eligió como espacio uno de la aceptación, porque fue el del último trabajo de la web.
«Otro proceso» es cualquiera que no sea la web, uno de sus antecesores o lo que lanzó el propio ciclo. El ciclo cedido se
retoma desde su última etapa terminada (la reanudación del coordinador), no desde cero.

Aclaración de RF-56 a RF-66 (usuario, 2026-12-04: «la actualización de los modelos debe ser automática; el conversor
reentrena cuando hay datos suficientes y los datasets quedan vinculados de verdad con los modelos de pronóstico, MADRL y
Colab»). Hasta entonces MASAC y MAPPO-GAT solo corrían en Colab o a mano, fuera del ciclo y del registro 043; el
pronóstico 089 no guardaba más que su `competicion.json`, sin registro, y la web no lo entrenaba nunca; y «traer» dejaba
el candidato de Colab con `activado: False` sin que nada pasara su puerta local. Los umbrales son constantes con nombre
junto a la vigilancia: 10 episodios de los agentes, como los del gemelo (026:RF-23), porque cada uno es un alimentador
entero medido por DIgSILENT; 1 libro de cabecera, porque cada libro es un mes nuevo o el mes en curso que creció; y 1
candidato traído, porque cada uno ya costó una corrida de Colab. El entrenamiento de MASAC, MAPPO-GAT y las redes del
pronóstico se cierra en Colab (orden del 2026-11-28): el ciclo local anota su dataset, mide lo que se mide en la CPU y
pasa la puerta local de lo que vuelve. La puerta conjunta de RF-63 compara con el miembro activo de la familia, en las
medidas que su puerta da, con la regla de RF-7 (un empate no acredita mejora); la evaluación conjunta del pronóstico que
usa el agente, el oráculo que mide sus pasos y el LLM que lo explica, sobre una corrida real, sigue en la T12. La
proyección anual 031 y la GRU 046 con más de un libro de cabecera quedan como estaban (RF-39).

## Fuera de alcance

No prometer inteligencia general, progreso ilimitado ni que todo ajuste mejore.
No modificar los planos anteriores a la exportación de la distribuidora. No mezclar otros
proyectos, entrenar en servicios externos ni convertir datos redactados en humanos.

## Criterios de finalización

Cada RF requiere prueba trazable y evidencia del ciclo completo sobre datos locales.
Un contrato puro probado con fixtures no acredita un entrenamiento real. Todas las
familias obligatorias deben ejecutarse y evaluarse, sin omisiones encubiertas.

## Fundamento científico

- Maestría de [Konstantin Witosek, DLR/Leipzig, 2025](https://elib.dlr.de/220552/):
  destilación de LLM y evaluación de su utilidad en tareas del dominio.
- Doctorado de [Mirzadeh, WSU, 2022](https://doi.org/10.7273/000004632):
  el aprendizaje secuencial puede perder conocimientos anteriores; exige evaluar retención.
- [Van de Ven, Tuytelaars y Tolias, Nature Machine Intelligence, 2022](https://doi.org/10.1038/s42256-022-00568-3):
  separar contextos y escenarios de aprendizaje incremental y contrastar replay.
- [Yang et al., Neural Networks, 2026](https://doi.org/10.1016/j.neunet.2025.108226):
  revisión del aprendizaje continuo, deriva y olvido catastrófico.

Las referencias sustentan la metodología; no prueban resultados del conversor.

Consulta web primaria P19 (2026-11-08): la tesis de maestría respalda evaluar el
alumno con fuentes del dominio; el [doctorado de Mirzadeh](https://rex.libraries.wsu.edu/esploro/outputs/doctoral/Alleviating-Catastrophic-Forgetting-in-Continual-Learning/99900898638301842)
respalda medir el olvido antes de sustituir modelos; el artículo de Nature Machine
Intelligence respalda explicitar contextos y escenarios de aprendizaje incremental.
Estas fuentes justifican procedencia, reserva y retención como método; no certifican
las puertas, el software ni aceptación eléctrica de esta implementación.

## Fronteras de implementación 002/050 (U0, 2026-11-08)

RF-2/3 conservan un único contrato puro de muestra, procedencia y etiquetas, compartido
por productores y consumidores. RF-7 conserva un lector verificado del conjunto que
no importa preparación ni entrenamiento. RF-4/8 requieren composición explícita de
los productores reales en las entradas CLI y plan de vigilancia; su ausencia en una
llamada Python directa bloquea con motivo explícito. No se cambian las fuentes,
particiones, puertas, planes ni la API web. La corrección no añade excepciones a la
política de capas de 002 y no acredita las tareas reales T1b–T5b.

Fundamento de la separación consultado en web: la [maestría de Avilés Redondo,
UPM, 2025](https://oa.upm.es/90309/) estudia una migración de capas a puertos y
adaptadores; el [doctorado de Uzun, Wageningen, 2021](https://doi.org/10.18174/544468)
contrasta código y vistas arquitectónicas para detectar divergencias. El artículo
[Murphy y Notkin, IEEE Computer, 1997](https://www.cs.ubc.ca/~murphy/papers/rm/rm-case-study.pdf)
sustenta comparar un modelo intencionado con dependencias extraídas del código y
refinarlo iterativamente. Se aplican como método de separación y comprobación; no
certifican pureza semántica, conservación científica ni aceptación nativa del producto.

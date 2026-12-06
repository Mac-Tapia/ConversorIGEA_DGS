# Spec 043 — Consolidación y gobierno de modelos

Estado: aprobada · Fecha: 2026-10-31

## Contexto y objetivo

El worktree de reentrenamiento contiene registro, coordinador, datasets y QLoRA que deben integrarse antes de añadir otro circuito de entrenamiento. Los informes históricos no prueban activación en la raíz.

## Usuarios y alcance

Ingeniero de planificación desde web/CLI y agente ejecutor del plan SDD.
Dependencias y relación: 024, 026 y 027; integración selectiva del worktree de reentrenamiento.

## Requisitos funcionales (EARS)

- RF-1: EL SISTEMA mantendrá un único registro de candidatos con los estados terminales PROMOVIDO, RECHAZADO, BLOQUEADO_POR_DATOS y ERROR_ENTORNO.
- RF-2: CUANDO se registre un experimento, EL SISTEMA conservará su contexto exacto de fuente, red, caso, año, periodo, criterio de fijas, perfil, controles y revisiones.
- RF-3: CUANDO se construya un dataset, EL SISTEMA distinguirá órdenes reales revisadas, datos sintéticos y contexto documental por su custodia.
- RF-4: SI dos registros comparten una misma observación o escenario de origen, ENTONCES EL SISTEMA los agrupará antes de particionar.
- RF-5: CUANDO se promueva un candidato, EL SISTEMA exigirá sus puertas aprobadas y una reapertura correcta de los artefactos en otro proceso.
- RF-6: MIENTRAS haya una etapa CUDA activa, EL SISTEMA impedirá que otra etapa de entrenamiento tome la misma GPU.
- RF-7: CUANDO se reanude una ejecución, EL SISTEMA preservará las etapas terminales compatibles con la configuración registrada.
- RF-8: CUANDO la web consulte los modelos, EL SISTEMA mostrará el estado respaldado por el informe vigente de cada familia.
- RF-9: CUANDO se prepare un proyecto de GitHub para reutilizarlo, EL SISTEMA registrará su URL de origen, revisión exacta y licencia verificable en un catálogo versionado.
- RF-10: SI una copia de terceros contiene cambios locales o una revisión distinta de la fijada, ENTONCES EL SISTEMA impedirá reemplazarla automáticamente.
- RF-11: EL SISTEMA mantendrá las copias de terceros fuera de la instalación y del arranque obligatorios del conversor.

## Requisitos no funcionales

- RF-13: CUANDO el coordinador invoque un trabajador de entrenamiento o evaluación, EL SISTEMA usará un entrypoint existente con argumentos compatibles, conservará informe atómico de éxito, bloqueo o error, y distinguirá operación ejecutada de promoción, sin descargar datos ni activar candidatos implícitamente.
- RF-14: EL SISTEMA construirá el dataset de entrenamiento con una orden propia, en una carpeta nueva, sin pisar el anterior.
- RF-15: CUANDO se construya el dataset, EL SISTEMA dirá si está completo, y qué falta, midiendo solo datos reales revisados frente a los umbrales de la spec 027.
- RF-16: (auditoría del 18-11, H09; amplía el harness de la 044, cumplida) CUANDO el harness de evaluación llame a un
  proveedor con plazo por caso (`CSG_HARNESS_PLAZO_CASO_S`, por defecto 900 s en la etapa del coordinador) o con
  presupuesto de la campaña (`CSG_HARNESS_PRESUPUESTO_S`, por defecto 14 400 s), EL SISTEMA esperará la respuesta
  vigilando también la cancelación; el caso que pase su plazo queda en error con la causa, al proveedor atascado no se
  le piden más casos y los que faltan quedan cancelados dentro del denominador; agotado el presupuesto, lo que falta
  queda cancelado. El informe termina siempre con su estado, dice qué casos pueden seguir calculando (no se finge que
  se detuvieron), no permite la promoción ni cambia el modelo activo. Un valor que no es un número positivo deja el de
  por defecto.

- RF-17: (d8, 2026-11-21, T9) CUANDO `tools/reentrenar_modelos.py run` lance el QLoRA de la campaña, EL SISTEMA le pasará
  la decisión de `decidir_ajuste` (`--qlora-decision`) o el experimento autorizado (`--qlora-experimento-autorizado`)
  que exige 047:RF-59; sin ninguno de los dos, la etapa queda bloqueada con ese motivo, como hasta ahora.

Trazas del asistente (auditoría del 2026-12-05, R1; lote L4, T11 a T13). Lo que hacía una orden quedaba repartido entre
`decisiones.jsonl`, `equipo_acciones.jsonl` (solo huellas), `reintentos.jsonl` y el Registro del trabajo: ninguna fuente
decía, de una orden, qué se entendió, qué se hizo, cuánto tardó y cómo acabó, y el harness no podía medir el éxito por
tipo de orden.

- RF-18: CUANDO el asistente ejecute una orden, EL SISTEMA dejará su traza con la orden, la tarea interpretada y su
  confianza, el plan (sus pasos y sus datos), cada herramienta llamada con sus argumentos, su duración y su resultado o
  su error, el trabajo de la web que lanzó con su estado final, y la respuesta final.
- RF-19: EL SISTEMA dará a cada traza un identificador de llamada y el de su padre (la traza del proyecto entero para la
  orden de cada etapa), y la escribirá también cuando la orden se cancele, falle o se rechace, con ese estado y su error.
- RF-20: EL SISTEMA no guardará en la traza credenciales, rutas de ficheros, correos, el contenido de lo que se sube ni
  los datos personales del formulario (solicitante, documento, teléfono, dirección); de un fichero se guarda que había
  uno, y de los datos de la orden, su huella.
- RF-21: CUANDO la orden termine con entregables, EL SISTEMA comprobará cada uno en disco y anotará su nombre con su
  huella SHA-256 y su tamaño, o que no está.
- RF-22: EL SISTEMA guardará con cada error su firma, el texto sin cifras ni identificadores de trabajo, para reconocer
  el mismo fallo aunque cambien la hora o el trabajo.
- RF-23: EL SISTEMA publicará la traza de forma atómica al empezar la orden, tras cada paso y al terminar; SI no se
  puede escribir, ENTONCES la orden seguirá y la traza anterior quedará entera.
- RF-24: EL SISTEMA guardará las trazas en la carpeta del espacio, y la revisión diaria de la 062 retirará las de más de
  siete días con la regla de sus temporales.
- RF-25: CUANDO el harness lea las trazas, EL SISTEMA dará por tipo de orden la tasa de éxito con su intervalo de
  Wilson al 95 % (las canceladas y las cortadas, contadas aparte y fuera del denominador) y los fallos que se repiten,
  agrupados por su firma, sin promover nada.
- RF-26: CUANDO el harness lo pida, EL SISTEMA convertirá cada traza cerrada en un episodio del aprendizaje continuo
  (050) con su intención, sus acciones, su resultado y su recompensa, agrupado por la huella de la orden (RF-4).
- RF-12: CUANDO se preparen dependencias y pesos locales, EL SISTEMA conservará versiones, revisiones, licencias, tamaños y hashes de los modelos seleccionados; verificará archivos completos y disponibilidad local sin activar candidatos ni declarar aceptación por descargarlos. Los fallos se guardarán con salida no exitosa y sin eliminar descargas parciales; con el archivo publicado y verificado, sus fragmentos se eliminarán. La instalación de paquetes conservará las versiones existentes del núcleo y acreditará imports y operaciones reales.

Python 3.12; datos locales; entrenamiento CUDA exclusivo sin fallback silencioso a
CPU; trabajo nativo en carril único y tareas largas cancelables. Preservar entrada,
referencias, parches ajenos y determinismo del conversor. Adaptadores ML opcionales
no bloquean el núcleo. Identidad de fuente/caso y norma se conservan en informes.

## Casos límite

- Contextos con igual nombre y fuente distinta: T2, test_contexto_distinto_no_reutiliza.
- Lock GPU ilegible o perteneciente a proceso vivo: T1, test_lock_ilegible_bloquea.
- Artefacto promovido que no reabre: T3, test_smoke_fallido_no_promueve.
- Órdenes sintéticas contadas como reales: T2, test_sintetico_no_es_gold_real.
- Informe reanudado con configuración distinta: T3, test_resume_config_distinta_rechaza.

## Fuera de alcance

No entrenar arquitecturas nuevas en este paquete; no copiar pesos ni todo el worktree; no cambiar las puertas eléctricas.

## Criterios de finalización

Cada RF tiene una prueba con cita `043:RF-n`, su tarea cerrada con evidencia y
las regresiones afectadas en verde. Las tareas nativas solo se cierran con el motor
real, sin skip/xfail ni dobles como sustituto. Si se modifica lector/modelo, incluir
los datos reales exigidos por la constitución y las dos disposiciones si aplica.
No declarar promoción, entrenamiento ni aceptación eléctrica a partir del plan.

## Fundamento científico y técnico

El fundamento general incluye la [tesis de maestría de Zhang (UCR, 2024)](https://escholarship.org/uc/item/4g839337), la [tesis doctoral de Stiasny (DTU, 2023)](https://orbit.dtu.dk/en/publications/physics-informed-neural-networks-for-power-system-dynamics/) y los artículos de revistas indexadas citados en la investigación (retirado el 2026-11-24, en git: `git show 2fd22a65:docs/INVESTIGACION_IA_GEMELO_CONVERSOR_2026-10-31.md`). Justifican evaluar modelos físicos/híbridos y su trazabilidad; no sustituyen evidencia local ni fijan límites normativos.

La evaluación reproducible y la separación de modelos/datos materializan las limitaciones de escalabilidad y confianza discutidas por Stiasny; reutilizar el donante reduce vías de promoción inconsistentes.

## Clarificaciones de diseño

El usuario autorizó implementar este alcance. El estado aprobada indica que quedan
tareas abiertas; crear el plan no cambia el estado de specs anteriores.
Las capacidades, datos o licencias ausentes son condiciones detectables de bloqueo,
no autorizaciones para inventar resultados.


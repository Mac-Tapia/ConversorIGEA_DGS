# Spec 062 — Retención diaria de ejecuciones y temporales

Estado: cumplida (2026-12-16: T7 cerrada con la revisión diaria de la web del 16-12 en la raíz por tipos. 2026-12-06: RF-11 a RF-13 con su código y sus pruebas, T6; faltaba T7, la primera revisión de la web con la raíz de datos por tipos. Antes, cumplida el 2026-11-22: T5, RF-9 y RF-10, con su rojo y su verde) · Fecha: 2026-11-01

El usuario eligió revisar cada día y eliminar ejecuciones y temporales de más de
siete días. Amplía034/036/061: conserva originales, modelos e informes vinculados,
y sustituye la retención indefinida de ejecuciones obsoletas por esta política.

- RF-1: EL SISTEMA revisará los archivos gestionados cada24 horas mientras esté funcionando la web y recuperará revisiones vencidas al arrancar.
- RF-2: CUANDO revise una ejecución reconocida sin referencias vigentes y con todos sus archivos de más de siete días, EL SISTEMA retirará esa ejecución.
- RF-3: MIENTRAS existan trabajos en cola o en curso, EL SISTEMA aplazará la limpieza e impedirá una admisión simultánea al borrado.
- RF-4: EL SISTEMA conservará las ejecuciones activas, cargadas, reconstruidas o vinculadas mediante los metadatos de cualquier espacio.
- RF-5: EL SISTEMA limitará el borrado a ejecuciones y temporales gestionados dentro de su raíz web, rechazando enlaces de redirección y conservando originales externos, modelos e informes.
- RF-6: CUANDO retire temporales de las carpetas gestionadas, EL SISTEMA exigirá más de siete días de antigüedad y ausencia de referencias vigentes.
- RF-7: CUANDO termine o falle una revisión, EL SISTEMA conservará un resumen acotado con eliminados, conservados y errores, sin anunciar éxito ante errores de E/S.
- RF-8: CUANDO se consulte el monitor, EL SISTEMA mostrará la política, la última revisión y su próxima fecha, sin añadir sondeo periódico.

Custodias enlazadas (2026-11-22, tarjeta CUSTODIA-ENLACE; desde 034:RF-42 una recarga enlaza el original ya custodiado):

- RF-9: SI al retirar una ejecución no se puede quitar un fichero que comparte su contenido con otro enlace, ENTONCES EL SISTEMA dejará ese fichero y el manifiesto de la ejecución, la anotará entre las conservadas como «compartido con la ejecución activa» (o «con otra ejecución» si el enlace no es de una vigente), sin registrarlo como error, y la revisión siguiente terminará de retirarla.
- RF-10: EL SISTEMA informará por separado los bytes lógicos retirados y los liberados en disco, y un fichero con otro enlace fuera de lo retirado no sumará a los liberados.

Planes consumidos y pesos rechazados (2026-12-06). Al revisar la raíz de datos, 20,9 GB en este equipo, el usuario:
«no me parece correcto que ocupe tanto almacenamiento»; aceptó la recomendación («sí, hazlo»). Cada calibración deja
un plan por alimentador de ~1,7 MB en `planes/` que nadie retiraba (1 465 planes, 3,1 GB), y el registro guardaba los
pesos de cada candidato rechazado del intérprete de órdenes (51 candidatos, 1,7 GB), que para diagnosticarlo solo
necesita sus métricas y su decisión.

- RF-11: CUANDO revise los planes de un espacio, EL SISTEMA retirará los planes de calibración (`ajuste_cabecera_*`) de más de siete días sin referencia vigente, salvo los de la última calibración del espacio, y conservará los demás planes, que la web vuelve a leer.
- RF-12: CUANDO revise el registro de modelos, EL SISTEMA retirará los ficheros de pesos de un candidato rechazado de más de siete días que no sea el activo, el anterior, el último ni uno en uso provisional, y conservará sus manifiestos, métricas, decisión y la huella de cada peso retirado.
- RF-13: CUANDO se consulte un candidato con sus pesos retirados por RF-12, EL SISTEMA lo mostrará con sus pesos marcados como retirados, sin error de integridad, y rechazará cargarlo, promoverlo o ponerlo en uso provisional.

Fuera de alcance: limpieza de otros proyectos, edición de planos de la herramienta de origen, borrado de
modelos en uso o aprobados, de episodios del gemelo o de evidencia nativa, y tareas del sistema operativo cuando la
web está apagada.
La antigüedad no prueba por sí sola que un archivo sea obsoleto. La revisión no
modifica fuentes ni el funcionamiento eléctrico.

## Fundamento científico

La [maestría de Ozen, Harvard](https://dash.harvard.edu/entities/publication/c73dfe9f-e3f6-48ba-bd48-d52559ed9ea2)
estudia reemplazo de cachés. El [doctorado de Cui, CityU](https://scholars.cityu.edu.hk/en/studentTheses/secure-deduplication-systems-with-advanced-applications/)
estudia deduplicación y seguridad de los datos. El [artículo de revista IEEE sobre
deduplicación](https://ieeexplore.ieee.org/abstract/document/7529062) fundamenta distinguir
datos únicos de redundancia. [Nectar, OSDI2010](https://www.usenix.org/conference/osdi10/nectar-automatic-management-data-and-computation-datacenters)
fundamenta proteger datos referenciados y trabajos concurrentes antes de recolectar
derivados regenerables. Siete días y24 horas son la elección del usuario, no umbrales
deducidos de esos estudios.

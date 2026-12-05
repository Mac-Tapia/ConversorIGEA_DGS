# Notas de la versión

## 1.0.0rc8 (candidata, sin aceptar)

Candidata a la 1.0.0. Se entrega sin firma de código: Windows SmartScreen puede avisar al instalar; compruebe el
instalador con su `SHA256SUMS` antes de ejecutarlo.

Cambia en «Con proyecto»:

- La sección y la terna ya no cambian el tipo de los tramos monofásicos ni bifásicos: el flujo de un alimentador largo
  con colas de una o dos fases dejaba de converger en todas las obras.
- Una obra que no se pudo aplicar dice lo que informó DIgSILENT, no un motivo vacío.

Cambia en el aprendizaje de los modelos:

- La calibración no espera al ciclo de aprendizaje: va en su propio carril.
- Un ciclo que evaluó sus datos y no promovió nada no se repite con los mismos datos.
- Los episodios de los agentes de obras, los libros nuevos de cabecera y lo traído de Colab abren el ciclo solos; lo
  traído de Colab pasa su puerta local sin que nadie la lance, y el pronóstico deja un único candidato registrado.

La arquitectura muestra el estado real de cada modelo y agente, sus carriles y su memoria.

Pendiente de aceptar: la prueba en un equipo limpio, y las corridas en DIgSILENT con esta versión congelada.

## 1.0.0rc7 (candidata, sin aceptar)

Candidata a la 1.0.0, con lo probado de punta a punta en un sistema eléctrico real de 17 alimentadores.

Cambia en «Con proyecto»:

- La obra de corto plazo se elige con el límite de carga de los estudios; el de planeamiento, solo para la definitiva.
- El oráculo y DIgSILENT trabajan a la vez: cada alimentador se confirma en cuanto el oráculo lo elige, y no se
  mide en DIgSILENT un escalón que no puede costar menos que la obra ya confirmada.
- Cada alimentador se mide con las cargas nuevas de todos; una obra aprobada no se retira y la confirmación de
  todo el sistema comprueba antes que estén activas.
- Lo medido queda guardado y se reutiliza tras reiniciar; un trabajo interrumpido se puede reanudar.
- Un solo resumen ejecutivo del sistema, con un botón, y las obras se pueden retirar por su nombre.

Pendiente de aceptar: la prueba en un equipo limpio, y las corridas en DIgSILENT con esta versión congelada.

## 1.0.0rc6 (candidata, sin aceptar)

Candidata a la 1.0.0. Las notas completas de la publicación se instalan con el programa, en
`documentos\NOTAS_VERSION_1.0.0.md` de la carpeta del programa, junto al manual de instalación, el de órdenes y la guía para
que la pruebe una persona ajena. El menú Inicio abre el manual de instalación.

Cambia en el instalador:

- Los manuales y las notas quedan en la carpeta del programa: antes se borraban al terminar la instalación.
- La versión se escribe en un solo sitio, el paquete; el instalador la lee de su rueda, y «Acerca de» enseña solo estas notas.
- Al instalar sobre otra versión, esa queda registrada para volver atrás, también si era un rc que no lo registraba.

Pendiente de aceptar: la prueba en un equipo limpio, y las corridas en DIgSILENT con esta versión congelada.

## 1.0.0rc1 (candidata, sin aceptar)

Primera versión que se instala fuera del entorno de desarrollo.

- Instalador sin internet, con Python propio, y programa y datos en carpetas separadas.
- Actualización con copia previa de los datos y vuelta atrás.
- Orden `doctor` y pantalla de diagnóstico: qué falta, qué función afecta y cómo arreglarlo.
- Registro en ficheros rotativos y paquete de soporte sin datos del cliente.

Incluye: cargar la fuente y convertir; importar con «Caso base» verificado; calibrar; cargas nuevas; «Con proyecto» con escalera;
informes de estudio y de factibilidad con su Excel; estudios de flujo, N-1 y transferencia.

En beta, dicho en pantalla: asistente de órdenes, SET nueva, diagnóstico y borrador del PIDE, confiabilidad.

No existen en esta versión: cortocircuito y protecciones.

Pendiente de aceptar: la prueba en un equipo limpio, y las corridas en DIgSILENT con esta versión congelada.

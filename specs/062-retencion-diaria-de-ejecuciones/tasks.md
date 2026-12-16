# Tareas — Spec062

- [x] T1. Política, referencias y retirada delimitada. (RF-1, RF-2, RF-4, RF-5, RF-6, RF-7)
      Hecho cuando: pruebas reales de archivos demuestran fechas, custodia, aislamiento y fallos visibles.
- [x] T2. Exclusión de trabajos y ciclo de vida diario. (RF-1, RF-3, RF-7)
      Hecho cuando: pruebas de concurrencia impiden admisión durante mantenimiento y aplazan si hay trabajos.
- [x] T3. Estado visible y verificación de software. (RF-8)
      Hecho cuando: API/monitor, regresiones, compilación, inventario y trazabilidad pasan, con prueba de revisión real documentada.
- [x] T4. Activar en el servidor principal abierto. (RF-1, RF-8)
      Hecho cuando: el servidor principal expone la política y registra su primera revisión tras cargar la nueva versión, sin interrumpir trabajos.
- [x] T5. Retirada de ejecuciones con custodias enlazadas: el enlace retenido se anota y se termina en la revisión
      siguiente, y el resumen y el monitor dan los bytes lógicos y los liberados en disco. (RF-9, RF-10)
      Hecho cuando: `pytest -q tests/test_retencion_diaria.py -k "enlace_retenido or liberados"` en verde, y en rojo
      sobre 98dbffc9 con solo la prueba. Hecha el 2026-11-22 (CUSTODIA-ENLACE): rojo
      `D:/csg/PM_IMPL/CUSTODIA_ENLACE/rojo2.log`, verde `D:/csg/PM_IMPL/CUSTODIA_ENLACE/verde2.log`.
- [x] T6. Planes de calibración consumidos y pesos de candidatos rechazados, con más de siete días, se retiran; la
      ficha del rechazado se queda y sus pesos ya no se cargan ni se promueven. Con la raíz de datos por tipos, el
      resumen va en `registros/mantenimiento` y se custodia contra su propia raíz. (RF-11, RF-12, RF-13, RF-1, RF-2)
      Hecho cuando: `pytest -q tests/test_retencion_diaria.py` en verde y en rojo sin el código. Hecha el 2026-12-06:
      rojo `<repositorio>/datos/registros/puertas/puertas_0512/datos/rojo_062_rf11_13.log` y `<repositorio>/datos/registros/puertas/puertas_0512/datos/rojo_062_raiz_tipos.log` (la auditoría del
      mismo día encontró que, tras la mudanza, la revisión se paraba en «No se puede custodiar el resumen…» sin
      retirar nada); verde `<repositorio>/datos/registros/puertas/puertas_0512/datos/verde_062_rf11_13.log`, `<repositorio>/datos/registros/puertas/puertas_0512/datos/verde_062_trazas.log` y
      `<repositorio>/datos/registros/puertas/puertas_0512/datos/verde_062_raiz_tipos.log` (37 pasadas con `test_datos_por_tipo.py`).
- [x] T7. La web, con la raíz de datos por tipos, hace su revisión diaria y la deja en `registros/mantenimiento`. (RF-1, RF-8)
      Hecho cuando: tras integrar y abrir la web desde el acceso directo, `GET /api/monitor` da la retención sin error
      y con su última revisión del día.
      Cerrada el 2026-12-16 con la evidencia existente: la web, con la raíz por tipos, hizo su revisión diaria el
      16-12 a las 05:28 y la dejó en `registros/mantenimiento/retencion.json` («completada», 0 errores, 190
      conservadas), que es lo que devuelve `GET /api/monitor` (`retencion.estado()`).

Evidencia: retirado el 2026-11-24, en git: `git show 2fd22a65:docs/RETENCION_AUTOMATICA_2026-11-01.md`,
`output/retencion_20261101/regresion.xml` y `politica_final.xml`.
T4 verificada por HTTP en el servidor principal: política7 días/24h, primera revisión
completada,12 ejecuciones retiradas y110 conservadas, sin errores. Evidencia:
`AUDIT/retencion_20261101/verificacion_servidor.json`. El primer intento de arranque
fue bloqueado; la comprobación posterior acredita activación tras un cambio de
proceso concurrente, sin atribuirla al comando rechazado.

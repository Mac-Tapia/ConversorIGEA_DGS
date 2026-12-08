# Tareas — Spec 091

- [x] T1. Mensajes de DIgSILENT, causa en el Registro y marcas huérfanas. (RF-1 a RF-6)
      Hecho cuando: `pytest -q tests/test_flujo_a_estudio.py -k "digsilent or marcas or causa"` en verde.
      Evidencia (2026-11-07): 8 pasadas; `tests/test_pf_arnes*.py` con ellas, 36 pasadas.
- [x] T2. Las pestañas visitadas siguen montadas y otro espacio las reinicia. (RF-7, RF-8)
      Hecho cuando: `pytest -q tests/test_flujo_a_estudio.py -k pestanas` en verde.
      Evidencia (2026-11-07): 2 pasadas; `npx tsc --noEmit -p frontend` sin errores. En el navegador, T7.
- [x] T3. Clientes cruzados por su hoja. (RF-9 a RF-13)
      Hecho cuando: `pytest -q tests/test_flujo_a_estudio.py -k hoja` en verde.
      Evidencia (2026-11-07): 7 pasadas; `tests/test_demanda_medida*.py` con ellas, 159 pasadas (los totales del
      cruce llevan `por_hoja`).
- [x] T4. La máxima de cada proyecto y el cruce antes de ajustar. (RF-14 a RF-19)
      Hecho cuando: `pytest -q tests/test_flujo_a_estudio.py -k "maxima or cruce"` en verde.
      Evidencia (2026-11-07): 7 pasadas; con `test_contrato_api`, `test_libros_por_anio_*` y
      `test_ajuste_cabecera_web`, 114 pasadas; contrato de la API regenerado; `tsc` sin errores.
- [x] T5. El estudio después de la recalibración, avisado y sin bloquear. (RF-20 a RF-23)
      Hecho cuando: `pytest -q tests/test_flujo_a_estudio.py -k estudio` en verde.
      Evidencia (2026-11-07): 29 pasadas (el nombre del fichero lleva «estudio»: corren todas); con
      `tests/test_estudios_pf_web.py`, 24 pasadas; `tsc` sin errores.
- [x] T6. Lo que se informa. (RF-24 a RF-32, RF-34)
      Hecho cuando: `pytest -q tests/test_flujo_a_estudio.py -k "informa or texto or empate or doctor or foto"` en verde.
      Evidencia (2026-11-07): `tests/test_flujo_a_estudio.py` entero, 40 pasadas; con `test_ajuste_cabecera_guion`,
      `test_q_con_bancos`, `test_ajuste_cabecera_web` y `test_digital_twin_integration`, 227 pasadas. RF-34 ya estaba
      en `digital_twin/integration.py`: su prueba lo comprueba con una lectura bloqueada.
- [x] T7. [DIgSILENT] Calibración, recalibración y estudio por la web con TM192 de los TXT originales, y el mensaje con DIgSILENT abierto. (RF-1, RF-7, RF-16, RF-17, RF-19, RF-21, RF-24, RF-25)
      Hecho cuando: el recorrido en el navegador deja el ajuste apagado y explicado hasta que le toca, el estudio con su aviso hasta la recalibración, y sus cifras constan en esta tarea.
      Cerrada el 2026-11-08 por orden del usuario, sin corrida propia: ya no es una tarea pendiente por proyecto; su comprobación pasa a la aceptación automática (spec 100).
- [x] T8. La muerte a mitad de una orden no se informa como licencia. (RF-35)
      Hecho cuando: `causa_sin_conexion` dice «murió a mitad» si el registro de una orden de los últimos 15 minutos lo anota, y la licencia solo sin esa causa.
      Cerrada el 2026-11-24: rojo válido por aserción (1 failed, 1 passed) y verde (46 passed) en `tests/test_flujo_a_estudio.py`.
- [x] T9. «Todo 2026» cruza los clientes, cada alimentador con el libro del mes de su máxima. (RF-19)
      Hecho cuando: `tests/test_flujo_a_estudio.py` (091:RF-19) en verde con su rojo por aserción, y el contrato de la
      API regenerado (`tests/test_contrato_api.py`).
      Hecho el 2026-11-26: rojo `D:/csg/PM_IMPL/ANIO_ENTERO/rojo.log` (el mismo mensaje que vio el operador en 2.3 con
      dos alimentadores de máximas en meses distintos); verde 43 passed (`verde.log`) y 60 con el contrato.
- [x] T10. La cadena hasta los estudios y el informe, sin repetir y con el fallo escrito. (RF-36, RF-37, RF-38)
      Hecho cuando: `pytest -q tests/test_sistema_web_cadena.py -k "estudios or main"` en verde: tras calibrar van los
      estudios y el resumen; con la misma calibración y obras no se repiten y con otras obras sí; un estudio fallido deja
      su paso «con_fallos» y conserva lo anterior. Hecho el 2026-12-05 (lote L6).
- [ ] T11. [DIgSILENT] Un sistema por la web de la calibración al resumen ejecutivo sin pasos a mano. (RF-36, RF-37)
      Hecho cuando: `tools/sistema_web.py --estudios flujo --informe` sobre un sistema ya calibrado en un espacio de prueba
      deja el resumen ejecutivo, y la misma orden repetida no vuelve a ejecutar los estudios.
- [x] T12. El cuadre de la máxima y el diagnóstico de «Con proyecto» al final de toda orden. (RF-39, RF-40, RF-41)
      Hecho cuando: `pytest -q tests/test_cuadre_y_diagnostico.py` en verde con su rojo.
      Hecho el 2026-12-07: rojo sobre 36f7f003 (sin `cuadre_de_la_maxima` ni `diagnostico_con_proyecto`) y verde
      (registros fuera de git, `rojo_091_101.log` y `verde_091_101.log`, en el scratchpad de la sesión del 07-12).
- [ ] T13. [DIgSILENT] Pisco: la orden termina con el cuadre de cada alimentador y el diagnóstico de «Con proyecto».
      (RF-39, RF-40, RF-41)
      Hecho cuando: el registro de `tools/sistema_web.py` de Pisco lista la máxima, la cabecera de DIgSILENT y la
      diferencia de cada alimentador, coincide con la sonda de cabeceras, y dice el estado de norma de «Con proyecto».
- [x] T14. El cuadre con la última calibración de cada alimentador y por las zonas de su central. (RF-42, RF-43)
      Hecho cuando: `pytest -q tests/test_cuadre_y_diagnostico.py` en verde con su rojo.
      Hecho el 2026-12-07: rojo sobre 2041b61e (dos fallidas: sin `ultimo_informe_por_alimentador` y sin el cuadre por
      zonas) y verde (registros fuera de git, `rojo_091_rf42_43.log` y `verde_091_rf42_43.log`, en el scratchpad de la
      sesión del 07-12). La corrida de Nasca que lo mostró queda para la T13.
- [x] T15. Los estudios del proyecto con la última calibración de cada alimentador pedido. (RF-44)
      Hecho cuando: `pytest -q tests/test_cuadre_y_diagnostico.py -k 091_rf44` en verde con su rojo.
      Hecho el 2026-12-07: rojo sobre 91340b97 (sin `ajuste_con_los_ultimos`) en
      <repositorio>/datos/registros/puertas/puertas_0612/rojo_091_rf44.log; verde con las 7 del fichero. La corrida de
      Nasca con los trece alimentadores en los estudios queda para la T13.
      Corregido el 2026-12-07 tras la revisión adversarial: se toma la última calibración DEL MISMO AÑO (antes, una de
      2025 posterior tapaba la de 2026 y el alimentador salía «no está calibrado»), y el que solo tiene otro año queda
      fuera con ese motivo. Rojo sobre 2ab6b88a en <repositorio>/datos/registros/puertas/puertas_0612/rojo_091_rf44_anio.log
      (la firma devuelve ya los motivos); verde con las 7 de tests/test_cuadre_y_diagnostico.py.
- [x] T16. Lo que dejó la segunda revisión adversarial del 07-12 en RF-42 a RF-44. (RF-42, RF-43, RF-44)
      Hecho cuando: `pytest -q tests/test_cuadre_y_diagnostico.py` en verde con su rojo.
      Hecho el 2026-12-07: (1) sin alimentadores pedidos (la orden de un zonal) entran todos los calibrados del año;
      (2) un intento fallido, revertido o sin empezar no tapa la calibración aplicada; (3) el cuadre toma la de los casos
      de siempre; (4) la zona quieta de la central no decide; (5) el aviso dice «de otra calibración del proyecto»;
      (6) una prueba de la cadena de `sistema_web.py` con `por_alimentador` y `criterio_cuadre`. Rojo sobre el índice de
      `fix/cuadre-0712` (5 fallidas) y verde con las 12 del fichero (`rojo_cuadre_0712.log` y `verde_cuadre_0712.log`,
      en el scratchpad de la sesión).
- [x] T17. El índice de los informes de calibración del espacio y el cuadre con estudios fallidos. (RF-45, RF-46)
      Hecho cuando: `pytest -q tests/test_indice_ajustes.py tests/test_sistema_web_cadena.py` en verde.
      Hecho el 2026-12-08: `indices/ajustes_cabecera.json`; solo se leen enteros los elegidos; el cuadre se calcula aunque un estudio falle.
- [x] T18. Lo que no cuadró se recalibra en la orden siguiente, una vez. (RF-47)
      Hecho cuando: `pytest -q tests/test_sistema_web_cadena.py -k rf47` en verde con su rojo.
      Hecho el 2026-12-08: `sin_cuadrar_de_la_cadena` en `tools/sistema_web.py`; los recalibrados quedan en el paso de
      la calibración (`recalibrados_por_cuadre`) para no repetirlos.

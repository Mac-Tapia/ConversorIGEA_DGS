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
- [x] T11. [DIgSILENT] Un sistema por la web de la calibración al resumen ejecutivo sin pasos a mano. (RF-36, RF-37)
      Hecho cuando: `tools/sistema_web.py --estudios flujo --informe` sobre un sistema ya calibrado en un espacio de prueba
      deja el resumen ejecutivo, y la misma orden repetida no vuelve a ejecutar los estudios.
      Avance (09-12, con la evidencia existente; no se vuelve a correr): la mitad está: la orden repetida no vuelve a
      ejecutar los estudios (Nasca, 08-12: «Estudios: done» en `sistema_nasca_0812_cargas_b.log` y «ya hechos … no se
      repiten» en `…_c.log`). No hay resumen ejecutivo de esas corridas (los únicos son del 25 y 27-11, anteriores a la
      091). Falta `--informe` hasta el resumen ejecutivo.
      Relectura (09-12): en los registros de la web real del 06 al 09-12 no consta ningún `POST …/pf/estudios/<id>/resumen`
      (solo `plan` y `ejecutar`, dos de ellos el 09-12), y ningún espacio de datos tiene un resumen ejecutivo posterior
      al 05-12. Falta (09-12): `tools/sistema_web.py --estudios flujo --informe` sobre Nasca o Pisco ya calibrados, hasta
      el resumen ejecutivo.
      Comprobado (09-12, cierre con la evidencia existente, sin correr nada): ningún resumen ejecutivo en los espacios
      desde el 05-12. No se cierra.
      Hecho (09-12, 19:23, por la web de la integración en el espacio de prueba de los sistemas, sin recalibrar):
      `tools/sistema_web.py --zonal Nasca --proyecto <el del sistema> --estudios flujo --informe` dice «Todos los
      alimentadores con medidor tienen una calibración válida y la red no cambió: no se recalibra» y deja
      `resumen_ejecutivo_estudios_2428acf090e7.docx` (corrida 20261209T192303-d0f65cedb6b0). La orden repetida no
      vuelve a ejecutar los estudios: «Estudios de … SISTEMA_NASCA: ya hechos con la misma calibración y obras (corrida
      7371b1457496); no se repiten» (`datos/registros/puertas/puertas_0612/sistema_nasca_0812_cargas_c.log`).
      Registro: `D:\converter\evidencia_0912_dig_lote2\sistema_nasca_informe.log`.
- [x] T12. El cuadre de la máxima y el diagnóstico de «Con proyecto» al final de toda orden. (RF-39, RF-40, RF-41)
      Hecho cuando: `pytest -q tests/test_cuadre_y_diagnostico.py` en verde con su rojo.
      Hecho el 2026-12-07: rojo sobre 36f7f003 (sin `cuadre_de_la_maxima` ni `diagnostico_con_proyecto`) y verde
      (registros fuera de git, `rojo_091_101.log` y `verde_091_101.log`, en el scratchpad de la sesión del 07-12).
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
- [x] T19. El alimentador dedicado con diferencia de medidores se juzga con la cabecera de su calibración. (RF-48)
      Hecho cuando: `pytest -q tests/test_cuadre_y_diagnostico.py -k rf48` en verde con su rojo.
      Hecho el 2026-12-08: `_cuadre_dedicado` en `aplicacion/resumen_casos.py`; la web da `dedicado` y `cabecera` en el
      último informe de cada alimentador y la cadena los pasa al cuadre.
- [x] T20. Los estudios retomados rehacen su diagnóstico con el criterio vigente, sin DIgSILENT. (RF-49)
      Hecho cuando: `pytest -q tests/test_cuadre_y_diagnostico.py -k rf49` en verde con su rojo.
      Hecho el 2026-12-10: `violaciones_vigentes` en `aplicacion/estudios_pf.py` y `Web.trabajo` en
      `tools/sistema_web.py`; la rama retomada de `estudios_e_informe` las usa y anota el diagnóstico nuevo.

- [x] T21. El alimentador dedicado válido se juzga en el cuadre con su tolerancia de medida. (RF-50)
      Hecho cuando: `pytest -q tests/test_cuadre_y_diagnostico.py -k rf50` pasa. Hecho el 2026-12-11; en DIgSILENT, la
      orden siguiente de Pisco.

- [x] T22. «Resumen ejecutivo al final» en la web. (RF-51)
      Hecho cuando: `npm test` en `frontend/` pasa con `091:RF-36 — «Resumen ejecutivo al final»`. Hecho el 2026-12-12.

- [x] T23. El alimentador fuera de servicio se dice así en el cuadre. (RF-52)
      Hecho cuando: `pytest -q tests/test_cuadre_y_diagnostico.py -k rf52` pasa. Hecho el 2026-12-12.

- [x] T13. [DIgSILENT] Pisco: la orden termina con el cuadre de cada alimentador y el diagnóstico de «Con proyecto».
      (RF-39, RF-40, RF-41)
      Hecho cuando: el registro de `tools/sistema_web.py` de Pisco lista la máxima, la cabecera de DIgSILENT y la
      diferencia de cada alimentador, coincide con la sonda de cabeceras, y dice el estado de norma de «Con proyecto».
      Avance (09-12, con la evidencia existente; no se vuelve a correr): el cuadre por alimentador (máxima, DIgSILENT y
      diferencia) y el diagnóstico de «Con proyecto» salen en Ica
      (`datos/registros/puertas/puertas_0612/sistema_ica_0812.log`, `sistema_ica_0912.log`) y en Nasca
      (`sistema_nasca_0812_cargas_c.log`), pero no en Pisco: su última calibración (07-12,
      `sistema_pisco_0712_pampa.log`) es anterior al cuadre. Falta Pisco con la sonda de cabeceras.
      Comprobado (09-12, cierre con la evidencia existente, sin correr nada): ninguna corrida de Pisco después del
      07-12; su último registro de calibración (`sistema_pisco_0712_pampa.log`) no trae el cuadre. No se cierra.
      Cerrada el 2026-12-12 con Pisco, cadena de las 11:34 del 12-12 (`20261201-204727_CSG_TXT_SISTEMA_PISCO`, corrida
      20261212T113443-0d46808dadd8, registro `pisco_1212_cierre2.log`): l. 325-347 máxima, DIgSILENT y diferencia de
      cada alimentador, y l. 348-370 el diagnóstico de «Con proyecto»; las cabeceras coinciden con las releídas en
      DIgSILENT por la auditoría del bloque (`cargas_pf_aplicacion_a6170a1697f6.json`: AL104 3 377,35 kW, AL105 4 630,19
      kW, PA219 4 632,58 kW).



- [x] T24. La cadena no arrastra fallidos de otra vez. (RF-53)
      Hecho cuando: la prueba que cita 091:RF-53 pasa. Hecho el 2026-12-12.
- [x] T25. El conversor revisa su resultado y no da el sistema por cerrado con algo pendiente; lo fuera de norma
      vuelve una vez a su escalera. (RF-54, RF-55)
      Hecho cuando: las pruebas que citan 091:RF-54 y RF-55 pasan. Hecho el 2026-12-12.
- [x] T26. [DIgSILENT] Pisco por `tools/sistema_web.py` termina con «Cierre:» en su registro. (RF-54, RF-55)
      Hecho cuando: el registro de la orden de Pisco dice «Cierre:» con su veredicto.
      Cerrada el 2026-12-12 con Pisco, cadena de las 11:34 del 12-12 (`20261201-204727_CSG_TXT_SISTEMA_PISCO`, corrida
      20261212T113443-0d46808dadd8, registro `pisco_1212_cierre2.log`): l. 371-372 «Cierre: AL107, PI101, SI114 fuera de
      servicio …» y «Cierre: los 19 alimentadores en servicio cuadran y cumplen la norma en «Con proyecto»».
- [x] T27. El cierre sin los fuera de servicio sin medición, y la sobrecarga de transformadores y la tensión de la
      propia SET como informativas. (RF-56, RF-57, RF-58)
      Hecho cuando: `pytest -q tests/test_sistema_web.py -k "rf56 or rf57 or rf58"` en verde. Hecho el 2026-12-12; el
      cierre que no cerraba es la cadena `SISTEMA_PISCO.json` del 12-12 a las 09:20 (AL107, PI101, AL209 y PA217).
- [ ] T28. [DIgSILENT] Pisco cierra con AL107 y PI101 aparte y AL209 y PA217 como informativos. (RF-56, RF-57, RF-58)
      Hecho cuando: la cadena de Pisco por `tools/sistema_web.py` dice «Cierre:» cerrado, con los fuera de servicio y
      las informativas dichos aparte.
- [x] T29. La elección del oráculo hecha en la misma red no se repite al relanzar. (RF-59)
      Hecho cuando: `pytest -q tests/test_seleccion_por_oraculo.py -k rf59` en verde. Hecho el 2026-12-12: la elección
      queda en `indices/elecciones_oraculo.pkl` del espacio con su huella; sin el parámetro `previas` la prueba falla.
- [x] T30. [DIgSILENT] Un sistema relanzado tras cortarse en «Con proyecto» dice en el Registro que reutiliza la
      elección del oráculo de cada alimentador ya elegido y solo elige los que faltan. (RF-59)
      Hecho cuando: el registro de esa corrida tiene «la elección del oráculo de la pasada anterior, en la misma red,
      vale» para los alimentadores elegidos antes del corte.
      Cerrada el 2026-12-16 con la evidencia existente: relanzados tras cortarse en «Con proyecto», Chincha (15-12,
      trabajo e9a0df50bfba, tras d7f13c27bf10) e Ica (13-12, trabajo 5382b4c03344, tras 5424251ec93f) dicen «la
      elección del oráculo de la pasada anterior, en la misma red, vale» para CA101 y SM218.
- [x] T31. El diagnóstico juzga la tensión alta con la tensión de la cabecera del propio flujo. (RF-60)
      Hecho cuando: `pytest -q tests/test_cuadre_y_diagnostico.py tests/test_estudios_pf_guion.py -k rf60` en verde.
      Hecho el 2026-12-22; las dos pruebas fallan sin el arreglo.
- [x] T32. [DIgSILENT] PI103 y PI116 de Pisco quedan en norma, con la tensión alta de la barra de la SET informativa. (RF-60)
      Hecho cuando: la cadena de Pisco por `tools/sistema_web.py` dice PI103 y PI116 «en norma» sin repetir su escalera.
      Cerrada el 2026-12-22 con la cadena de Pisco (trabajo e98061556b58 y sus estudios, 03:22-03:40): «PI103: en norma»,
      «PI116: en norma» y «Cierre: los 3 alimentadores en servicio cuadran y cumplen la norma en «Con proyecto»», sin
      repetir sus escaleras (27,9 min frente a los 68,5 + 40,4 min de la corrida anterior).

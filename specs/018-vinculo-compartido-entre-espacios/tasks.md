# Tareas - Spec 018

Una tarea cada vez, pruebas primero. Al terminarla: suite en verde, `- [x]`, y parar.

- [x] T1. Registro compartido en `powerfactory_binding.py`: lectura y escritura atómica con
      bloqueo, `vinculo_guardado` (el registro prevalece sobre la copia) y
      `record_project_binding` que escribe primero el registro. (RF-1, RF-2, RF-7)
      Hecho cuando: `pytest -q tests/test_powerfactory_binding.py` en verde.
- [x] T2. Causas `PROJECT_BINDING_NO_ACTIVE_SOURCE` y `PROJECT_BINDING_FOLDER_MISMATCH` en
      `require_project_binding`. (RF-3, RF-4)
      Hecho cuando: las pruebas de RF-3 y RF-4 en verde.
- [x] T3. Exigencia del vínculo en el servidor para `pf_verificar_base`; el espacio recibe
      `vinculos_compartidos` en `WorkspaceStore`. (RF-5)
      Hecho cuando: la prueba de RF-5 en verde y `tests/test_caso_base_web.py` en verde.
- [x] T4. Comprobación del DGS aceptado (`comprobar_dgs_vinculados`) en `native_action_context`
      y en la verificación. (RF-6)
      Hecho cuando: la prueba de RF-6 en verde.
- [x] T5. Interfaz: el paso 1.1 y el paso 2 dependen del bloqueo real, con el mensaje de la
      causa. Hecho cuando: `npm run build` en `frontend/` sin errores.
- [x] T6. Revisión: literales con mojibake corregidos y suite de vínculo, API web, caso base y
      ajuste en verde.
      Hecho cuando: la suite de vínculo, API web, caso base y ajuste en verde y sin literales con mojibake.
- [x] T7. Siembra del registro al arrancar (`WorkspaceStore`, `sembrar_registro`): los vínculos
      de los espacios existentes pasan al registro, validados por su huella. (RF-8)
      Hecho cuando: `pytest -q tests/test_powerfactory_binding.py` en verde, con la prueba de RF-8.
- [x] T8. `estado_vinculos` y `adoptar_fuente_del_vinculo` en `web/services.py`, con la ruta
      `POST /powerfactory/adoptar-fuente` como trabajo del carril del motor. (RF-9, RF-10)
      Hecho cuando: las pruebas de RF-9 y RF-10 en `tests/test_powerfactory_binding.py` en verde.
- [x] T9. Verificación del «Caso base» con la ejecución activa en disco, sin la red en memoria.
      (RF-12) Hecho cuando: la prueba de RF-12 en `tests/test_powerfactory_binding.py` y
      `tests/test_caso_base_web.py` en verde.
- [x] T10. Interfaz: uso automático sin fuente activa, botón con otra fuente, y un texto para
      cada causa. (RF-11) Hecho cuando: `npm run build` sin errores y la prueba del front.
- [x] T11. `pf_proyectos_guardados` y `GET /powerfactory/projects`; la pestaña la usa cuando no
      hay lectura en la sesión; y ningún proyecto se bloquea por el vínculo, que se busca también en el registro
      anterior. (RF-13, RF-18, RF-19) Hecho cuando: las pruebas de RF-18 y RF-19 en `tests/test_caso_base_web.py`,
      y la de RF-13 en
      `tests/test_caso_base_web.py` en verde y `npm run build` sin errores.
- [x] T12. Retro (033, 2026-10-29): RF-14, RF-15, añadidos a la spec como cambio después de
      escribir las tareas e implementados con su prueba sin tarea propia. (RF-14, RF-15)
      Hecho cuando: las pruebas que los citan pasan (pruebas de `tests/test_powerfactory_binding.py`).
- [x] T13. [DIgSILENT] Proyecto vinculado que ya no está: el motivo en la verificación y la importación de
      nuevo desde `sistema_web.py`. (RF-16, RF-17) Hecho cuando: las pruebas de 018:RF-16 y 018:RF-17 de
      `tests/test_caso_base_web.py` y `tests/test_sistema_web.py` en verde, y el PE10 de prueba (espacio
      35ff5dab8b2b46a6) importado de nuevo y calibrado por la web.
      Evidencia (2026-11-10): `sistema_web.py --red CA191 PE194` dijo «ya no está en DIgSILENT», convirtió e
      importó `20261110-021747_CSG_TXT_8fc733e4_01_PE10` (Caso base VERIFICADO) y calibró CA191 (−0,02 %) y PE194
      (−0,43 %), ambos VALIDO; la aceptación nativa sobre él está en `<repositorio>/datos/registros/evidencia_nativa/20261110_PE10_t4b`.
- [x] T14. Verificación del «Caso base» con la ejecución del vínculo cuando es de otra fuente: la vista de
      solo lectura de esa ejecución en `web/services.py` para `dgs_jobs`, `comprobar_dgs_vinculados` y
      `check_powerfactory_source_run`, y la identidad de la fuente en `require_project_binding`. (RF-20, RF-21)
      Hecho cuando: las pruebas de 018:RF-20 y 018:RF-21 de `tests/test_powerfactory_binding.py` en verde,
      con las de RF-5, RF-12 y RF-15.
- [x] T15. La lectura de proyectos de la carpeta anterior se descarta al cambiar la empresa del espacio. (RF-22)
      Hecho cuando: `pytest -q tests/test_carpeta_por_empresa.py -k rf22` en verde con su rojo por aserción en la base.
      Hecho el 2026-12-01: rojo por aserción en la base en D:/csg/PM_IMPL/018_rf22_rojo.log; verde las 19 de la carpeta
      por empresa. La web lo usa al reiniciarse.
- [x] T16. Adoptar la ejecución del vínculo conserva la red cargada con la misma huella de fuente. (RF-23)
      Hecho cuando: `pytest -q tests/test_powerfactory_binding.py -k rf23` en verde con su rojo por aserción en la base.
      Hecho el 2026-12-04: rojo por aserción en la base (1 fallida); verde las 43 de `tests/test_powerfactory_binding.py`.
- [x] T17. Al arrancar, los vínculos íntegros del registro anterior pasan al actual. (RF-24)
      Hecho cuando: `pytest -q tests/test_powerfactory_binding.py -k rf24` en verde con su rojo por aserción en la base.
      Hecho el 2026-12-06: rojo por aserción en la base (1 fallida, `Oct/IN222` no pasaba); verde las 44 de
      `tests/test_powerfactory_binding.py`.
- [x] T18 PROYECTO-SIN-VINCULO (11-12). Un proyecto de DIgSILENT que no salió de una conversión se calibra con lo que
      trae, sin pedir el vínculo. (RF-25)
      Hecho cuando: `pytest -q tests/test_sistema_web.py tests/test_vincular_copia.py` en verde. Hecho el 2026-12-11: en
      verde, y las copias Pisco(1) y Nasca(1) recorridas por `tools/sistema_web.py`.
- [x] T19 UNA-SOLA-LECTURA (13-12). La cadena no relee la carpeta de proyectos si la última lectura ya trae el proyecto. (RF-26)
      Hecho cuando: `pytest -q tests/test_sistema_web.py -k rf26` en verde. Hecho el 2026-12-13.
- [x] T20 RECIBO-ADOPTADO (13-12). Al quedarse la red cargada con la misma huella, su recibo pasa a la ejecución
      adoptada si los bytes son los mismos (`services._recibo_en_la_ejecucion`). (RF-27)
      Hecho cuando: `pytest -q tests/test_powerfactory_binding.py -k rf23` en verde. Hecho el 2026-12-13: en verde.

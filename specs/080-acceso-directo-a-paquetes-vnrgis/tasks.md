# Tareas — Spec 080

- [x] T1. Descubrimiento de ciclos, clasificación por sección y vigente por empresa. (RF-1, RF-2, RF-3, RF-4, RF-5, RF-6, RF-7, RF-8, RF-9, RF-10)
      Hecho cuando: `pytest tests/test_vnr_accesos_directos.py tests/test_vnr_etl.py` en verde y, contra el portal real, salen Empresa D y Empresa C con su resolución vigente.
- [x] T2. Extraer la copia del paquete y asignarla; extractor de RAR fuera del PATH. (RF-18, RF-19, RF-20, RF-21, RF-22, RF-23, RF-24)
      Hecho cuando: `pytest tests/test_vnr_accesos_directos.py tests/test_vnr_official_web.py` en verde.
- [x] T3. La entrada VNR-GIS de la web, por distribuidora, con las puertas A–H que informan sin bloquear. (RF-11, RF-12, RF-13, RF-14, RF-15, RF-16, RF-17, RF-56, RF-57)
      Hecho cuando: `npx tsc --noEmit -p frontend` y `npm run build` correctos, y las pruebas de API en verde. Y `pytest tests/test_vnr_web_adapter.py` en verde: la incidencia de G/H llega al resultado de la carga en la web.
      Hecho en 8985d25f (F v11: suite 11 035, 0 F, 0 omitidas); pruebas: tests/test_vnr_web_adapter.py.
- [x] T5. El motor puede abrir la copia custodiada de una empresa nueva. (RF-25, RF-26)
      Hecho cuando: `pytest tests/test_vnr_accesos_directos.py tests/test_vnr_sqlserver.py` en verde y la carga real de Empresa D, base nunca restaurada, pasa de RESTORE.
- [x] T6. Ninguna salida con red se pierde y cada alimentador conserva su nombre. (RF-27, RF-28, RF-32, RF-33)
      Hecho cuando: `pytest tests/test_vnr_accesos_directos.py tests/test_vnr_sqlserver.py` en verde y la suite completa sin nombres cambiados en la fuente TXT.
- [x] T8. El CRS que declara la propia fuente. (RF-34)
      Hecho cuando: `pytest tests/test_vnr_accesos_directos.py` en verde y `TI09` convierte por la web sin pedir CRS.
- [x] T7. Herramienta de cruce de la totalidad. (RF-29, RF-30, RF-31)
      Hecho cuando: `tools/validar_totalidad_vnr.py` da OK con Empresa D y con Empresa C cargadas por la web.
- [x] T9. Celdas, derivaciones, kvar de los bancos y aviso de lo no modelado. (RF-35, RF-36, RF-37)
      Hecho cuando: `pytest tests/test_vnr_accesos_directos.py tests/test_vnr_sqlserver.py` en verde.
- [x] T10. Reguladores hasta el DGS; pararrayos y seccionadores cerrados fuera. (RF-38, RF-39, RF-40, RF-41)
      Hecho cuando: `pytest tests/test_vnr_accesos_directos.py` en verde y un alimentador con `BR` importa en DIgSILENT con su regulador.
- [x] T11. Demanda proporcional de relleno, factor sin tensiones imposibles, toda carga de `Sed` como SED y reducción por igual. (RF-42, RF-43, RF-44, RF-45)
      Hecho cuando: `pytest tests/test_vnr_accesos_directos.py` en verde y `TI09` pasa la verificación previa.
- [x] T12. Códigos operativos de las SED y reguladores en el recuento esperado. (RF-46, RF-47, RF-48)
      Hecho cuando: `pytest tests/test_vnr_accesos_directos.py` en verde y `TI09` y `C+æ02` en DIgSILENT con sus SED por código operativo y `equipment_pass` verdadero.
- [x] T13. Un catálogo por empresa, con semilla sin datos de ninguna, reguladores a 60 Hz, y cada tramo aéreo o cable, con su tipo, su estado y la capacitancia de los cables. (RF-49, RF-50, RF-51, RF-52, RF-53, RF-54, RF-55, RF-58)
      Hecho cuando: `pytest tests/test_vnr_accesos_directos.py tests/test_catalogo_crece.py` en verde y dos alimentadores reales de prueba en DIgSILENT sin filas de otra empresa en su catálogo. Y `pytest tests/test_vnr_cymdist_bridge.py tests/test_vnr_web_adapter.py tests/test_catalog_resolution.py tests/test_vnr_etl.py tests/test_vnr_sqlserver.py` en verde, con `comparar_red` vacío de SQL → GeoPackage → capas en tramos MT y BT, nodos, SED y equipos, y un alimentador real en una copia da su `vm_min` antes y después.
      Ampliado (2026-11-20, MEJ17): RF-49 dice ahora «Lo comprobará en cada carga: SI el fichero de la empresa trae filas añadidas al aparecer otra (un fichero copiado de otra carpeta, un código de empresa cambiado), ENTONCES EL SISTEMA lo dirá en los avisos y en la procedencia de la carga (`CATALOGO_CON_FILAS_DE_OTRA_EMPRESA`, con sus códigos) y en el registro del trabajo, sin bloquearla; la semilla no es de ninguna empresa.»: `catalog.filas_de_otra_empresa` (por la empresa que dice cada fila y, con los códigos de la fuente, por su código), usada por `sources/vnr._cargar_copia_sql` y por el registro de `web/services`. La importación en DIgSILENT y el `vm_min` pasan a T19, que lleva su guion.
      Hecho el 2026-11-20 (MEJ17, wt_d8_080 sobre el árbol c4326366): rojo D:/csg/PM_IMPL/MEJ17_080T13/rojo_202949.log (sobre el árbol base con solo la prueba nueva: 3 F, las 3 por aserción; la de la vía de capas real pasa ya con el código de antes); verde D:/csg/PM_IMPL/MEJ17_080T13/verde_nucleo_203509.log (las siete pruebas de la tarea con test_capas, test_inventario, test_trazabilidad_specs, test_textos_sin_requisitos, test_json_atomico y test_sin_nombres_reales: 538 passed, 0 F, 0 omitidas), las 197 vecinas de la puerta en verde_vecinas_203936.log (4 730 passed; sus 5 F y 16 E, todas «SinGPU» por correr sin GPU, y la omitida por falta de node_modules, repetidas con la GPU en verde_gpu_212551.log: 62 passed, 0 F, 0 omitidas). Con la copia real de la suite (`CSG_VNR_BAK`): `test_copia_real_sql_geopackage_capas_da_la_misma_red` y `test_dos_alimentadores_reales_con_el_catalogo_de_su_empresa` (dos alimentadores, uno con cables, al DGS con el catálogo de su empresa creado con la semilla: 0 filas de otra, tipos de su fuente o de la semilla, cada cable con `bline` > 0 y todo a 60 Hz); y la empresa entera por SQL → GeoPackage → capas con `comparar_red` vacío en 15 206 tramos MT, 137 292 BT, 15 241 nodos, 7 024 SED, 221 maniobras y 80 bancos (la copia no trae reguladores), en 21 s y 0,56 GiB: D:/csg/PM_IMPL/MEJ17_080T13/comparar_red_empresa_entera.log.
- [x] T19. La parte nativa de T13 en DIgSILENT: dos alimentadores reales de prueba de una copia VNR-GIS importados por la web con el catálogo de su empresa, y uno de ellos en una copia del proyecto con su `vm_min` antes (los tipos de cable con `bline` 0, como salían antes de RF-58) y después (con su capacitancia). (RF-49, RF-52, RF-53, RF-58)
      Hecho cuando: con la puerta parada y DIgSILENT libre, `python tools/sistema_web.py --espacio <id> --red <COD1> <COD2> --demanda-dir <CSG_DEMANDA_DIR> --periodo <AAAA-MM>` importa los dos (uno con tramos de cable) sin el aviso `CATALOGO_CON_FILAS_DE_OTRA_EMPRESA`; ningún `TypLne` del proyecto tiene un código que no sea de la fuente ni de la semilla; cada `TypLne` de cable tiene `bline` > 0 y cada `TypVoltreg`, 60 Hz; y en una copia del proyecto el flujo da su `vm_min` con los cables como están y con su `bline` a 0, los dos anotados con la ruta de la evidencia.
      Hecho el 2026-11-22 en DIgSILENT, con la puerta parada, en un espacio y un proyecto NUEVOS de prueba (bloque
      D:/csg/PM_IMPL/DIG_BLOQUE2/T19_080/, línea del INFORME.md de ese bloque): los dos alimentadores de prueba (uno con
      12 de 57 tramos de cable y otro con 23 de 333) se convirtieron con el catálogo de su empresa y se importaron como
      proyecto nuevo por `tools/sistema_web.py`, con el flujo convergido, el Caso base VERIFICADO y los dos calibrados
      VALIDO, sin ninguna línea `CATALOGO_CON_FILAS_DE_OTRA_EMPRESA` (`t19.log`, `sistema_web.log`); en solo lectura
      (`sonda_t19_paso4.json`), los 27 `TypLne` tienen código de la fuente o de la semilla y los 10 de cable `bline` > 0;
      no hay `TypVoltreg` en esos alimentadores, así que la condición de 60 Hz no tiene a quién aplicarse. En la copia
      `…_copi` del proyecto (`sonda_t19.json`, 08:16) el flujo da rc=0 en las 535 barras con `vm_min` 0,79554 p.u. con los
      cables a `bline` 0 y 0,79582 p.u. con su capacitancia, en la misma barra.
- [x] T14. Índices por salida en la lectura de la copia de SQL Server: ninguna tabla se recorre una vez por salida. (RF-59)
      Hecho cuando: `pytest tests/test_vnr_sqlserver.py -k "no_recorre_las_tablas"` falla antes del cambio (las tablas crecen de 2 a 6 copias) y pasa después, y `pytest tests/test_vnr_sqlserver.py tests/test_vnr_web_adapter.py tests/test_vnr_cymdist_bridge.py` sigue en verde.
      Hecho en a9918f93 (GRUPO-G); pruebas: tests/test_vnr_cymdist_bridge.py tests/test_vnr_sqlserver.py tests/test_vnr_web_adapter.py -k no_recorre_las_tablas.
- [x] T15. La red BT se lee por bloques y solo se guarda la de las salidas pedidas: `leer_datos(con_bt=True, salidas=…)` con `_leer_red_bt` y `_por_bloques` (`fetchmany` de `FILAS_POR_BLOQUE`), el resumen en `DatosVnr.resumen_bt` para `_tramos_bt`, la memoria estimada antes de leer (`_avisar_memoria_bt`, `MEMORIA_BT_ESTIMADA_SUPERA_LA_LIBRE`), y `leer_base_restaurada` pasa las salidas a la lectura. (RF-60)
      Hecho cuando: `pytest tests/test_vnr_sqlserver.py -k "memoria_de_la_red_bt or no_se_lee_entera or avisa_si_su_memoria"` falla por aserción con el código de antes (rojo) y pasa después; `pytest tests/test_vnr_sqlserver.py -k "red_bt"` en verde, con la huella sha256 del modelo igual a la de las tablas enteras; `pytest tests/test_vnr_sqlserver.py tests/test_vnr_web_adapter.py tests/test_vnr_cymdist_bridge.py tests/test_vnr_accesos_directos.py` sigue en verde; y la lectura con `con_bt=True` de una sola empresa, por el carril, da un pico ≤ 2 GB.
      Hecho en la fila 080-T15-17 (f7, 17-11): rojo VALIDO en el árbol ad0a32b6 (e2a99c73 con las pruebas nuevas: 8 F, 8 por aserción); corrida real con `bak-a-capas … --lote-salidas 20` por el carril, solo lectura de SQL Server: distribuidora del ensayo pico 0,16 GiB (137 292 tramos BT, 5 lotes, 9,6 s) y base mayor pico 0,193 GiB (843 251 tramos BT, 20 lotes, 141,4 s); huellas en D:/csg/PM_IMPL/080_T15_17/SHA256SUMS.txt.
- [x] T16. La exportación a capas en flujo: `capas.exportar_base_a_capas_en_flujo` con la red MT una vez y la BT volcada a disco y escrita por lotes de salidas (`sqlserver_vnr.volcar_red_bt`, `RedBtEnDisco`, `pyogrio.write_arrow`), el CLI `bak-a-capas` y el guion de ensayo (`--flujo`) por ella, y la estimación de memoria y disco con su línea en el registro y en la pantalla. (RF-60)
      Hecho cuando: `pytest tests/test_vnr_sqlserver.py -k "cadena_entera or se_ve_en_el_registro or imprime_la_estimacion"` falla por aserción con el código de antes (rojo) y pasa después; `pytest tests/test_vnr_sqlserver.py -k "en_flujo"` en verde, con el GeoPackage igual tabla a tabla; los vecinos VNR, `test_capas`, `test_trazabilidad_specs` y `test_arquitectura_generada` siguen en verde; y `python -m convertersmartgrid.adaptadores.entrada.vnr.cli bak-a-capas <base_red> <destino.gpkg> --lote-salidas N` da, con la empresa entera, ≤ 0,7 GiB en la distribuidora del ensayo y ≤ 2 GB en la base mayor.
      Avance (2026-11-17, f7 con c2): «--flujo» eran opciones del guion de ensayo de 82, que no está en el
      repositorio ni en el equipo. Una tarea no se cierra contra una opción que no existe: el ensayo se hace con la orden
      `bak-a-capas … --lote-salidas`, que en el código llama a `capas.exportar_base_a_capas_en_flujo` (red MT y BT
      volcadas a disco: `volcar_red_mt`, `volcar_red_bt` y `_CapasMtEnDisco`). Guion: `D:/csg/PM_IMPL/GUION_PRUEBAS_D.md`,
      corrida C.
      Hecho en la fila 080-T15-17 (f7, 17-11): rojo VALIDO en el árbol ad0a32b6 (e2a99c73 con las pruebas nuevas: 8 F, 8 por aserción); corrida real con `bak-a-capas … --lote-salidas 20` por el carril, solo lectura de SQL Server: distribuidora del ensayo pico 0,16 GiB (137 292 tramos BT, 5 lotes, 9,6 s) y base mayor pico 0,193 GiB (843 251 tramos BT, 20 lotes, 141,4 s); huellas en D:/csg/PM_IMPL/080_T15_17/SHA256SUMS.txt.
- [x] T17. La red MT en flujo en la exportación a capas: `sqlserver_vnr.volcar_red_mt` y `RedMtEnDisco` (las tablas MT por bloques al SQLite temporal, y el canónico por lotes de salidas con `_canonico_de_la_salida`, la misma función que `modelo_canonico`), y `capas._CapasMtEnDisco` (las capas MT guardadas lote a lote y escritas cada una de una vez). (RF-60)
      Hecho cuando: `pytest tests/test_vnr_sqlserver.py -k "red_mt_de_la_empresa or red_mt_en_flujo_se_lee"` falla por aserción con el código de antes (rojo) y pasa después; `pytest tests/test_vnr_sqlserver.py -k "en_flujo or capas_mt or indices_por_salida"` en verde, con el GeoPackage igual tabla a tabla; los vecinos VNR y las pruebas estructurales siguen en verde; y `python -m convertersmartgrid.adaptadores.entrada.vnr.cli bak-a-capas <base_red> <destino.gpkg> --lote-salidas N`, que exporta también la red MT en flujo, da, con la empresa entera, ≤ 0,7 GiB en la distribuidora del ensayo y ≤ 2 GB en la base mayor.
      Avance (2026-11-17, f7 con c2): «--flujo» y «--sin-via-de-capas» eran opciones del guion de ensayo de 82, que no está en el
      repositorio ni en el equipo. Una tarea no se cierra contra una opción que no existe: el ensayo se hace con la orden
      `bak-a-capas … --lote-salidas`, que en el código llama a `capas.exportar_base_a_capas_en_flujo` (red MT y BT
      volcadas a disco: `volcar_red_mt`, `volcar_red_bt` y `_CapasMtEnDisco`). Guion: `D:/csg/PM_IMPL/GUION_PRUEBAS_D.md`,
      corrida C.
      Hecho en la fila 080-T15-17 (f7, 17-11): rojo VALIDO en el árbol ad0a32b6 (e2a99c73 con las pruebas nuevas: 8 F, 8 por aserción); corrida real con `bak-a-capas … --lote-salidas 20` por el carril, solo lectura de SQL Server: distribuidora del ensayo pico 0,16 GiB (137 292 tramos BT, 5 lotes, 9,6 s) y base mayor pico 0,193 GiB (843 251 tramos BT, 20 lotes, 141,4 s); huellas en D:/csg/PM_IMPL/080_T15_17/SHA256SUMS.txt.
- [x] T18. Carril «red» para la búsqueda de publicaciones: `web/jobs.LANES` y el contrato de la API lo admiten,
      `vnr_publications_refresh` encola ahí y la entrada solo se bloquea con el motor ocupado. (RF-61)
      Hecho cuando: `pytest tests/test_operaciones_en_cola.py -k rf61` falla por aserción con el código de antes (rojo:
      el trabajo iba al carril «engine») y pasa con el nuevo, y el recorrido F01 de `test/e2e` pasa en el navegador.
      Encontrado (2026-11-16, 4d) por F01 en navegador real: sin red, la búsqueda automática dejaba la entrada bloqueada.
- [x] T20. Sin búsqueda en internet con la salida al portal apagada, y los fallos de páginas en un solo aviso: `refresh_official_catalog` no lee nada sin la salida `vnr_oficial`, `/api/vnr/publications` da `salida` (permitida, motivo, variable), y `InputsPanel.tsx` no busca solo, desactiva el botón con el motivo, dice en una línea cómo encenderla y agrupa los fallos sin URL; `.alert` con `overflow-wrap: anywhere`. (RF-62)
      Hecho cuando: `pytest tests/test_vnr_accesos_directos.py -k "salida_al_portal or no_lee_ninguna"` falla por aserción con el código de antes (rojo) y pasa con el nuevo; `pytest tests/test_vnr_accesos_directos.py tests/test_vnr_official_web.py tests/test_operaciones_en_cola.py` y `tests/test_inventario.py` en verde; y en `frontend`, `npx tsc --noEmit`, `npm run build` y `npm test` correctos.
      Hecho en la rama `fix/vnr-aviso-salida` (05-12, desde e7f2ca65): rojo con el `src` de e7f2ca65 (3 F por aserción: sin `salida` en la respuesta y la página del año leída con la salida apagada); con el nuevo, 96 pasadas en las tres de VNR y la cola; `npx tsc --noEmit` sin errores, `npm run build` correcto y `npm test` 364 pasadas, 0 fallidas.
- [x] T4. Prueba en el navegador real con el portal real. (Todos)
      Hecho cuando: en el navegador, Empresa D queda con `ELSE_VNR_22_REC.bak` asignada y su carga lista sus alimentadores, y Empresa C muestra su paquete de la RCD 184-2026.
- [x] T21. La puerta F sin relectura dice «no se evaluó», no «falló». (RF-63)
      Hecho cuando: `pytest tests/test_vnr_web_adapter.py -k rf62` falla por aserción con el código de antes y pasa con
      el nuevo, y las de `tests/test_vnr_web_adapter.py` y `tests/test_vnr_etl.py` siguen en verde.
      Hecho el 2026-12-05: rojo en D:/csg/multiempresa_runtime/rojo_080_rf62.log; verde 153 passed
      (D:/csg/multiempresa_runtime/verde_080_rf62.log).
- [x] T22. Un nombre único por alimentador: `naming.nombres_unicos` sobre la red cargada, los trozos sin espacios, y
      el inventario, `batch.output_names`, `DatasetRed.resolve_feeder` y la preparación de la web con ese nombre. (RF-64)
      Hecho cuando: `pytest tests/test_batch_robustness.py -k rf63` falla por aserción con el código de antes y pasa
      con el nuevo; las de nombres, lote, conjunto e inventario siguen en verde, y en la web la red de la prueba lista
      cada alimentador con su nombre y lo convierte.
      Hecho el 2026-12-05: rojo en D:/csg/multiempresa_runtime/rojo_080_rf63.log; verde 42 passed sintéticas
      (verde_080_rf63.log) y 14 con los datos reales de la suite (verde_080_rf63_real.log).

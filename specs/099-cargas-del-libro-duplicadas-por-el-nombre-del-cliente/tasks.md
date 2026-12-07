# Tareas 099

- [x] T1. Nombre del cliente y última fila del libro en las cargas nuevas, con el mismo punto. (RF-1, RF-2, RF-3, RF-4, RF-6)
      Hecho cuando: `pytest -q tests/test_cargas_duplicadas_cliente.py` en verde.
- [x] T2. La variación de una fila que deja de contar se elimina como 040:RF-6. (RF-5)
      Hecho cuando: `pytest -q tests/test_cargas_duplicadas_cliente.py` en verde.
- [x] T4. La web enseña las filas repetidas al cargar el libro, en el plan de «Cargas en DIgSILENT». (RF-7)
      Hecho cuando: `pytest -q tests/test_cargas_duplicadas_cliente.py` en verde y `npm run build` sin errores.
- [x] T5. Lo repetido sale del plan al cargar el libro y su variación antigua se borra por su nombre o su punto. (RF-8)
      Hecho cuando: `pytest -q tests/test_cargas_duplicadas_cliente.py` en verde.
- [x] T3. [DIgSILENT] Cargas nuevas de CA191 + CHN192 desde la web con `NuevosclientesMayoresv3.xlsx`: CH_23 se crea, CH_20
      no, y su variación del 2026-11-05 se elimina. (RF-1, RF-5)
      Hecho cuando: el informe de la aplicación lo dice y el proyecto lo muestra.
      Hecho el 2026-11-08 en `20261105-124711_CSG_TXT_CA191_CHN192` (espacio 2131c6bc8b924e63): la aplicación
      `cargas_pf_aplicacion_db6ccd406524.json` da CH_20 como duplicada de CH_23 y no la crea, y reutiliza CH_23
      (`Carga_CH_23_CA191_20261107_182645`, creada el 2026-11-07). Relectura del proyecto en DIgSILENT: tres variaciones
      de carga, CH_10, CH_18 y CH_23, ninguna de CH_20.
- [x] T6. Expedientes distintos, cargas distintas; la fila de totales se salta. (RF-9, RF-10)
      Hecho cuando: `pytest -q tests/test_cargas_duplicadas_cliente.py -k "rf9 or rf10"` en verde y el libro V4 se lee
      en la web sin repetidas.
      Hecho el 2026-12-03: verde; con el V4 original el lector da 117 cargas, SUREXPORT dos veces con sus expedientes,
      ninguna repetida, y Nasca toma 44 cargas en la web (`D:/csg/PM_IMPL/nasca_ica_20261203/nasca_con.log`).
- [x] T7. Una variación de carga nueva, de una sola fila. (RF-11)
      Hecho cuando: `pytest -q tests/test_cargas_ubicacion_red_unida.py -k rf11` en verde con su rojo por aserción.
      Cerrada el 2026-12-03: rojo por aserción y verde (registros fuera de git, `rojo_cargas.log` y `verde_nuevas.log`
      de la card cargas-ubicacion-y-conjunto, en `D:/csg/PM_IMPL/UBICACION/`).
- [x] T8. La solicitud sin coordenadas toma el punto de la otra fila del mismo cliente y alimentador. (RF-12)
      Hecho cuando: `pytest -q tests/test_cargas_duplicadas_cliente.py -k rf12` en verde con su rojo por aserción.
      Cerrada el 2026-12-06: rojo por aserción con el lector anterior y verde (registros fuera de git,
      `rojo_099_rf12.log` y `verde_099_rf12.log` de la card medidas).
- [x] T9. Dos expedientes en el mismo punto son dos cargas en DIgSILENT, cada una con su nombre y su variación, y
      ninguna borra la de la otra. (RF-9, RF-11)
      Hecho cuando: `pytest -q tests/test_cargas_ubicacion_red_unida.py -k rf9_rf11` en verde con su rojo por aserción.
      Cerrada el 2026-12-07: rojo por aserción con el lector y el guion anteriores (69 caracteres) y con el guion
      anterior solo (la segunda «duplicada … mismo punto»), y verde (registros fuera de git, `rojo_099_rf9_rf11.log`,
      `rojo_099_rf9_guion.log` y `verde_099_rf9_rf11.log`, en el scratchpad de la sesión del 07-12).
- [x] T10. Al aplicar un libro, la carga nueva que ninguna fila reclama se retira con su variación; toda fila
      cuenta, también la que sale con error, y sin libro no se retira nada. (RF-13)
      Hecho cuando: `pytest -q tests/test_cargas_ubicacion_red_unida.py -k rf13` en verde con su rojo por aserción.
      Cerrada el 2026-12-07: rojo por aserción con el lector y el guion del commit anterior (ninguna retirada) y
      verde (registros fuera de git, `rojo_099_rf13_rf14.log` y `verde_099_rf13_rf14.log`, en el scratchpad de la
      sesión del 07-12).
- [x] T11. A 25 m o menos en el mismo alimentador, dos cargas nuevas son la misma, en el libro y frente a las ya
      creadas en DIgSILENT, salvo un incremento de potencia, que dice la columna DOCUMENTO. (RF-14)
      Hecho cuando: `pytest -q tests/test_cargas_ubicacion_red_unida.py -k rf14` en verde con su rojo por aserción.
      Cerrada el 2026-12-07: rojo por aserción con el guion del commit anterior (la carga a 20 m quedaba junto a la
      nueva) y verde, con las pruebas de cargas enteras (444 pasadas, 4 omitidas sin datos reales; mismos registros).

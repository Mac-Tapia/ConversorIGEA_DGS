# Tareas — Spec 111

Una tarea cada vez, pruebas primero. Al terminarla: suite en verde, `- [x]`, y parar.
Cada fichero nuevo entra en `CODIGO_FUENTE.md` y en `docs/architecture/subsistemas.json` en la tarea que lo crea
(`tests/test_inventario.py`). Ninguna tarea toca `web/services.py`, `pide_economia.py`, `adaptadores/entrada/vnr/**` ni
`catalog_resolution.py`. Las órdenes de `npm` y `npx` se ejecutan en `frontend/`.

- [x] T1. Arnés e2e: `@playwright/test` y `@axe-core/playwright` como dependencias de desarrollo, `playwright.config.ts`
      y `e2e/preparar.mjs`, que arranca la web con un espacio sintético sorteado; primera prueba: las pestañas y
      acciones de hoy siguen ahí. (RF-16)
      Hecho cuando: `npx playwright test -c e2e/playwright.config.ts linea_base.spec.ts` (111:RF-16) en verde y
      `npm run build` correcto. Código del arnés hecho (`frontend/e2e/`, aclaración T1 del plan, y
      `tests/test_e2e_arnes.py`).
      Corrida (2026-11-16, 4d): en Chrome real, claro y oscuro, «2 passed» (semilla 1869780053, 3 alimentadores) y
      `npm run build` rc=0. Antes, `web_de_prueba.py` arrancaba a nivel de módulo: los hijos «spawn» de la
      conversión creaban otra sesión (401) y la conversión fallaba; ahora todo va en `main()`, con su prueba
      permanente en `tests/test_e2e_arnes.py`.
- [x] T2. Medición de la línea base: peso de la página y tiempo hasta el primer dibujo de la vista previa Leaflet de la
      red unida con todos los alimentadores de una entrega sorteada grande; fija el presupuesto y decide si basta
      Leaflet con lienzo o hace falta deck.gl en la página. (RF-1)
      Hecho cuando: `npx playwright test -c e2e/playwright.config.ts medicion_plano.spec.ts` deja la medición con la semilla y el número de
      alimentadores, y `plan.md` anota la cifra, el presupuesto y la decisión.
      Medición (2026-11-16, 4d): 40 alimentadores, semilla 20261116: 316 594 bytes y 6,0 a 8,6 s; presupuesto 2 MB y
      12 s; Leaflet con lienzo basta (plan.md, «Medición de la línea base»).
- [x] T3. Identidad y revisión de la red en `plano_red.py`: código de la fuente por elemento, cruce con el nombre en
      DIgSILENT por `dgs.nombre_en_pf`. Esa función **no existe en 51895566**: esta tarea la CREA en `dgs.py` como alias
      público de `_loc_name`, igual a él y sin cambiar ningún DGS; ningún módulo importa el nombre privado. Aviso de
      colisiones y huella de revisión. (RF-2, RF-11)
      Hecho cuando: `.venv/Scripts/python.exe -m pytest -q tests/test_plano_red.py -k "identidad or revision or nombre_en_pf" tests/test_capas.py`
      en verde. Una prueba comprueba que `dgs.nombre_en_pf(x) == dgs._loc_name(x)` sobre identificadores sorteados (con
      tildes, espacios y longitud por encima del límite), y que el DGS de referencia sintético sale idéntico byte a byte.
- [x] T4. Vista del plano: todos los vértices de la fuente por alimentador, sin simplificar; dato original, lo deducido
      con su motivo y el estado de calidad de cada elemento; doble terna y alimentador sin coordenadas. (RF-1, RF-2,
      RF-3)
      Hecho cuando: `.venv/Scripts/python.exe -m pytest -q tests/test_plano_red.py` en verde con las dos disposiciones y
      dos perfiles sintéticos.
- [x] T5. Variación del plano en `variacion_plano.py`: maniobra y tramo nuevo (vértices tal como se dibujaron, longitud
      GIS y eléctrica por separado), guardada con versión y su revisión de partida en el espacio, nunca en el caso
      base; la geografía y el DGS quedan con la misma huella. (RF-4, RF-5)
      Hecho cuando: `.venv/Scripts/python.exe -m pytest -q tests/test_variacion_plano.py -k "maniobra or tramo"` en
      verde.
- [x] T6. Reglas de topología de la edición: dos tramos que se cruzan sin nodo ni equipo no se conectan; el ajuste de un
      extremo a un nodo cercano es una propuesta con su distancia, aplicada solo al confirmarla; radio
      `editor_ajuste_m` del perfil. (RF-6, RF-7)
      Hecho cuando: `.venv/Scripts/python.exe -m pytest -q tests/test_variacion_plano.py -k "cruce or ajuste"` en verde.
- [x] T7. Inserción de equipos con validación de tensión, fases y conexión, y la lista de lo que falta; un equipo sin
      parámetros no se acepta. (RF-8)
      Hecho cuando: `.venv/Scripts/python.exe -m pytest -q tests/test_variacion_plano.py -k equipo` en verde.
- [x] T8. Deshacer y rehacer las ediciones de una variación sin confirmar; al confirmarla, el diario queda cerrado.
      (RF-9)
      Hecho cuando: `.venv/Scripts/python.exe -m pytest -q tests/test_variacion_plano.py -k "deshacer or rehacer"` en
      verde.
- [x] T9. Resultado por elemento con el motor abierto: `oraculo.resultados_por_elemento` y `resultados_plano.py`, que
      aplica la variación a una copia del modelo; si no converge, no hay resultado que pintar y se dan los mensajes del
      motor; el resultado guarda el motor, el caso y la revisión. (RF-10, RF-11, RF-17, RF-18)
      Hecho cuando: `.venv/Scripts/python.exe -m pytest -q tests/test_resultados_plano.py -k "abierto or converge"` y
      `tests/test_oraculo.py` en verde.
- [x] T10. Capas de resultados: tensión por barra, corriente y cargabilidad por tramo y estado de cada equipo, con
      unidad, banda, umbral del perfil (o el de por defecto, dicho), caso y motor; un incumplimiento lleva texto,
      icono, valor y umbral; los resultados de DIgSILENT se traducen por la identidad y solo se pintan si coinciden el
      caso y la revisión. (RF-10, RF-11, RF-13, RF-18)
      Hecho cuando: `.venv/Scripts/python.exe -m pytest -q tests/test_resultados_plano.py -k "capa or umbral or revision"`
      en verde.
- [x] T11. Comparación de dos casos por elemento sobre el mismo plano, con aviso cuando los motores son distintos.
      (RF-12, RF-19)
      Hecho cuando: `.venv/Scripts/python.exe -m pytest -q tests/test_resultados_plano.py -k comparar` en verde.
- [x] T12. Guion `tools/variacion_plano_pf.py`: la variación, en una variación temporal del conversor dentro de una
      copia del caso (y del escenario de operación si lo hay), `ComLdf`, lectura con `geografia`, borrado y
      restitución comprobada con `pf_estado`; elección del motor por licencia y vínculo del proyecto. (RF-4, RF-10,
      RF-17)
      Hecho cuando: `.venv/Scripts/python.exe -m pytest -q tests/test_variacion_plano_pf_guion.py` en verde con
      `tests/fake_pf.py` y `.venv/Scripts/python.exe tools/variacion_plano_pf.py --help` responde sin DIgSILENT.
- [x] T13. API en `web/plano_api.py` (`registrar_rutas_plano`) y contratos en `web/api_contract.py`; cableado mínimo
      en `web/app.py`, pactado con el integrador; versión con `409` si cambió la versión o la revisión de la red;
      estudiar como trabajo en su carril; las rutas de antes siguen. (RF-4, RF-9, RF-15, RF-16, RF-17)
      Hecho cuando: `.venv/Scripts/python.exe -m pytest -q tests/test_plano_api.py tests/test_contrato_api.py` en verde y
      `.venv/Scripts/python.exe tools/generar_contrato_api.py --check` sin deriva. Código hecho (`web/plano_api.py`,
      sus contratos y `tests/test_plano_api.py`); falta el cableado de `web/app.py` con su contrato regenerado, que
      monta el integrador con el parche aparte de la entrega.
      Hecho en 8985d25f (F v11: suite 11 035, 0 F, 0 omitidas); pruebas: tests/test_contrato_api.py tests/test_plano_api.py.
- [x] T14. Página del plano en `pagina_plano.py`: Leaflet propio con lienzo, capas por vista, nivel de detalle solo
      gráfico y reversible, leyenda con unidad, umbral, caso y motor, tokens claro y oscuro, sin fondo si las teselas
      están apagadas, CSP aislada y mensajes `postMessage` con esquema cerrado. (RF-1, RF-2, RF-10, RF-13, RF-14,
      RF-18)
      Hecho cuando: `.venv/Scripts/python.exe -m pytest -q tests/test_pagina_plano.py` en verde.
- [x] T15. Pestaña «Plano de la red»: `api/plano.ts` y `features/plano/` (plano, buscador por código, inspector,
      ediciones con deshacer y rehacer, tabla enlazada y virtualizada, capas, caso y comparación), montada en
      `app/App.tsx` sin quitar nada; anuncios `aria-live`; todo con teclado; ninguna regla eléctrica ni umbral en el
      navegador; textos sin RF ni jerga. (RF-2, RF-3, RF-9, RF-12, RF-13, RF-14, RF-15, RF-16, RF-18, RF-19)
      Hecho cuando: `npm run lint`, `npm run typecheck`, `npm test` (`test/plano.test.mjs`) y `npm run build` en verde.
      Hecho (`api/plano.ts`, `features/plano/`, la pestaña en `App.tsx` y su paso en `pasoDeTrabajo.ts`): lint,
      typecheck, `test/plano.test.mjs` y `npm run build` en verde (evidencia en la entrega T15 v2, fuera de git).
- [x] T16. Recorridos e2e en navegador real: maniobra → flujo con el motor abierto → resultados sobre el plano, y
      comparación de dos casos, los dos también solo con teclado; axe sin fallos serios en claro y en oscuro; huellas de
      los vértices de la fuente iguales antes y después. (RF-1, RF-2, RF-3, RF-4, RF-10, RF-11, RF-12, RF-13, RF-14,
      RF-16, RF-17, RF-18, RF-19)
      Hecho cuando: `npx playwright test -c e2e/playwright.config.ts plano.spec.ts` en verde, con la semilla en el registro.
      Hecho en la fila 111-T16 (f7, 17-11): `frontend/e2e/plano.spec.ts`, en claro y oscuro y solo con el teclado: buscar
      una maniobra, abrir una variación, cambiar su estado y estudiar con el motor abierto (resultados sobre el plano con
      el motor dicho), un segundo caso estudiado y la comparación del A con el B; axe sin infracciones graves y las huellas
      de los vértices de la fuente iguales antes y después. Sustituye al F02 vacío de 086 T79 (086:RF-107).
- [x] T17. Revisión a mano en navegador real: solo teclado, lector de pantalla, contraste en claro y oscuro, foco
      visible y microcopia sin exceso de texto. (RF-13, RF-14)
      Hecho cuando: la nota de la revisión, con capturas, está en la evidencia de la entrega (fuera de git) sin
      hallazgos abiertos.
      MEJ6-A11Y (2026-11-20): D1, D2, D3, M1, M2 corregidos; falta repetir los guiones del revisor sobre la versión
      corregida y el plano con entrega cargada.
      Hecho el 2026-11-20 (d8, revisor origen maestro): revisión en navegador real sobre c4326366 +
      NAV_propuesta.patch con la entrega cargada (14 pestañas, claro y oscuro): axe 0 (también en el diálogo y en el
      marco del plano), 180 Tab sin trampa con foco visible, separadores del plano con flechas, foco visible dentro
      del marco, reflujo a 320 px y microcopia sin citas; D1–D3 y M1–M2 confirmados, y NAV-2 (aviso que tapaba la
      red), NAV-3 (controles del mapa en inglés) y NAV-4 (casilla de 13 px) corregidos con rojo previo. Evidencia:
      D:/csg/PM_IMPL/NAV_BLOQUE/t17_final/ (capturas, aria/, resultado_*.json) e INFORME.md. Informe:
      D:/csg/PM_IMPL/NAV_BLOQUE/INFORME.md, sección «111 T17: revisión a mano en navegador real».
- [x] T18. [DIgSILENT] Recorrido real por la web sobre una copia de un proyecto de prueba: una maniobra y un tramo nuevo
      estudiados en DIgSILENT, resultados sobre el plano con el motor dicho, y el caso base y los casos del operador
      como estaban. (RF-4, RF-10, RF-11, RF-17, RF-18)
      Hecho cuando: la evidencia de la corrida (informe del guion, foto de `pf_estado` antes y después y capturas del
      plano) está fuera de git y la relectura no da ninguna diferencia en los casos del operador.
      Hecho el 2026-11-22 sobre el código integrado (98dbffc9), en la copia de un proyecto de prueba VNR-GIS: maniobra y
      tramo nuevo desde la geografía real de la red (sin dibujo a mano), estudiados en DIgSILENT (Newton-Raphson
      converge en 3 iteraciones), resultados en el plano con el motor DIgSILENT, capturas del plano y relectura
      sin diferencias en los casos del operador; evidencia fuera de git.
- [x] T19. Validación: cada RF citado por al menos una prueba y en verde. (Todos)
      Hecho cuando: `grep -rnoE "111:RF-[0-9]+" tests frontend/test frontend/e2e | sort -u` lista de RF-1 a RF-19.
      Hecho en 8985d25f (F v11: suite 11 035, 0 F, 0 omitidas); pruebas: las del criterio.
- [x] T20. Selección enlazada plano ↔ tabla ↔ inspector con encuadre y zoom al elemento. (RF-20)
      Hecho cuando: un recorrido e2e en navegador real selecciona en cada vista y comprueba las otras dos y el encuadre,
      y `npm test` cubre la sincronización sin navegador.
      Hecho en la fila 111-T20 (f7, 17-11): `seleccionEnlazada` en logicaPlano.ts (una regla para toda selección; la que viene del
      plano también encuadra con margen), Escape y «Quitar la selección» la quitan en todas las vistas, y el mensaje
      «deseleccionar» en pagina_plano.py; pruebas: frontend/test/planoEspacio.test.mjs, tests/test_pagina_plano.py y
      frontend/e2e/plano_espacio.spec.ts.
- [x] T21. Del hallazgo al elemento: cada fila de hallazgos del informe y de las tablas lleva al plano y al inspector con
      valor, umbral, norma citada, caso y motor. (RF-21)
      Hecho cuando: e2e en navegador real desde un hallazgo de cada tipo y prueba del servidor de que la norma citada sale
      de la biblioteca (ninguna cita escrita en el frontend).
      Hecho en la fila 111-T21 (f7, 17-11): `resultados_plano.normas_de_las_capas` lee la norma de cada hallazgo de la biblioteca
      (tensión: calidad.tension.tolerancia_ntcse) y da la cargabilidad de distribución como criterio de la empresa
      (perfil: estudios.cargabilidad_max_pct, con su origen); el inspector enseña valor, umbral, norma, caso y motor;
      pruebas: tests/test_resultados_plano.py, frontend/test/planoEspacio.test.mjs y frontend/e2e/plano_espacio.spec.ts.
- [x] T22. El espacio de trabajo de ingeniería en una pantalla (plano, tabla e inspector redimensionables y recordados).
      (RF-22)
      Hecho cuando: e2e en navegador real a 1366×900 y a 1920×1080, en claro y oscuro, y la matriz de la web sin ninguna
      vista retirada.
      Hecho en la fila 111-T22 (f7, 17-11): la pestaña es una sola pantalla con el plano, la tabla y el inspector, con dos
      separadores accesibles (flechas, Inicio y Fin) y el reparto recordado por espacio; estrecha, se apilan sin quitar
      ninguna vista; pruebas: frontend/test/planoEspacio.test.mjs y frontend/e2e/plano_espacio.spec.ts a 1366×900 y 1920×1080.
- [x] T23. Unifilar automático sincronizado con el plano (selección y resultados), sin tocar geometrías ni impedancias. (RF-23)
      Hecho cuando: rojo por aserción (sin unifilar) y verde con sus pruebas de render y su e2e en navegador real.
      Hecho en la fila PLANO-A (4d, 18-11): dominio/disposicion_unifilar.py da la disposición por anchura desde la
      cabecera, común con el unifilar del PIT (107:RF-15, mismas hojas); la vista del plano trae su unifilar y la
      pestaña lo enseña con los mismos códigos, la misma selección y las mismas bandas; pruebas:
      tests/test_plano_unifilar.py, frontend/test/unifilar.test.mjs y frontend/e2e/unifilar.spec.ts (claro y oscuro).
- [x] T24. Varios alimentadores a la vez, cada uno con su color y su capa. (RF-24)
      Hecho cuando: rojo por aserción (un solo alimentador y un solo color) y verde con sus pruebas del servidor y de la
      pestaña, y comprobado en navegador real.
      Hecho en la fila PLANO-VARIOS (ce, 19-11): «Ver también» en PlanoRed.tsx (casillas con filtro; el principal sigue en
      su desplegable) pide el plano y su página con todos; pagina_plano.py da un color por alimentador
      (COLORES_ALIMENTADOR, claro y oscuro), su capa en el selector y la leyenda; el resalte vuelve a su color; pruebas:
      tests/test_plano_varios_alimentadores.py y frontend/test/planoVariosAlimentadores.test.mjs.
- [x] T25. Los puntos de transferencia entre los alimentadores del plano. (RF-25)
      Hecho cuando: rojo por aserción y verde con una barra común, un trecho común, una vista combinada y el contrato.
      Hecho en la fila PLANO-VARIOS (ce, 19-11): plano_red.transferencias (barras de frontera con el mismo código; medido
      en una entrega real: una barra común entre vecinos), en el resumen del plano, su contrato
      (TransferenciaPlanoRespuesta) y la página (rombo con los alimentadores, la barra y sus maniobras); la pestaña los
      lista y cada uno lleva a su barra; pruebas: tests/test_plano_varios_alimentadores.py y
      frontend/test/planoVariosAlimentadores.test.mjs.
- [x] T26. Etiquetas del código y la potencia de la SED y de la sección del conductor. (RF-26)
      Hecho cuando: rojo por aserción y verde con las tres capas apagadas al abrir y la sección de cada tramo.
      Hecho en la fila PLANO-VARIOS (ce, 19-11): la vista da `seccion_mm2` de cada tramo (catalog.seccion_de_codigo); la
      página tiene tres capas de etiquetas desde ZOOM_ETIQUETAS y el aviso para acercarse; prueba:
      tests/test_plano_varios_alimentadores.py.
- [x] T27. El fondo de calles llega: las teselas piden con el origen como «Referer». (RF-27)
      Hecho cuando: el «403 Access blocked» reproducido (sin «Referer», la imagen de bloqueo de 6,7 kB; con el origen, la
      tesela de 19,7 kB), rojo por aserción y verde, y comprobado en navegador real.
      Hecho en la fila PLANO-VARIOS (ce, 19-11): preview.REFERER_TESELAS en el `L.tileLayer` común (plano, vista previa y
      mapa de las cargas nuevas); prueba: tests/test_plano_varios_alimentadores.py.
      Comprobado en navegador real el 19-11 (claro y oscuro): frontend/e2e/plano_varios.spec.ts en verde, registro en
      `D:/csg/PM_IMPL/GWEB2/hueco/e2e_plano.log`.
- [x] T28. El estudio de una variación que no converge termina «no converge» con el motivo del motor; el plano pide sus
      capas también en ese estado y enseña el motivo. (RF-28)
      Hecho cuando: rojo por aserción y verde con su prueba: `tests/test_motores_web_mej4.py` (111:RF-28) y las vecinas
      `tests/test_plano_api.py`, `tests/test_resultados_plano.py` y `frontend/test/plano.test.mjs`.
      Hecho el 2026-11-19 (d8, fila MEJ2): rojo sobre la base por aserción (D:/csg/PM_IMPL/MEJ2/rojo.log) y verde en el
      hueco de MEJ2 (D:/csg/PM_IMPL/MEJ2/estado.txt: fase 1, pruebas nuevas con sus vecinas y e2e).
- [x] T29. Selector del motor en `PlanoRed.tsx` («Elegir solo», «Motor abierto», DIgSILENT si es posible); `motor` en
      `EstudiarPlanoPeticion` y `digsilent_posible` en `MotorPlanoRespuesta`; `FuenteWeb.disponible` con
      `services.digsilent_disponible`. (RF-29)
      Hecho cuando: rojo por aserción y verde con su prueba: `tests/test_motores_web_mej4.py` (111:RF-29),
      `tests/test_plano_api.py` y `tests/test_resultados_plano.py`, con el contrato de la API regenerado.
      Hecho el 2026-11-19 (d8, fila MEJ2): rojo sobre la base por aserción (D:/csg/PM_IMPL/MEJ2/rojo.log) y verde en el
      hueco de MEJ2 (D:/csg/PM_IMPL/MEJ2/estado.txt: fase 1, pruebas nuevas con sus vecinas y e2e).
- [x] T30. Ver el plano no corre el oráculo: `FuenteWeb.modelo_del_plano` (`services.build_model(..., oraculo=False)`)
      en `GET …/plano` y `GET …/plano/pagina`; abrir, editar y estudiar siguen con el modelo completo. La página lleva
      de cada vista solo `pagina_plano.CAMPOS_DIBUJO`. (RF-30)
      Hecho cuando: rojo por aserción y verde con sus pruebas (`tests/test_plano_api.py` y `tests/test_pagina_plano.py`,
      111:RF-30) y la medida en navegador real con `frontend/e2e/escala_dibujo.mjs` da p95 ≤ 12 s con 200
      alimentadores sin empeorar 10 ni 50.
      Hecho el 2026-11-22 (d8, MEJ36, base 5ad2a512): perfil del servidor con 10 alimentadores, 5,2 de 5,26 s en
      `_corregir_con_oraculo` (pandapower); el navegador, unos 0,1 s. Plano p50/p95 antes → después: 10 alimentadores
      2,96/5,48 → 0,08/0,17 s; 50, 12,3/15,2 → 0,47/0,56 s; 200, 49,7/52,9 → 5,77/6,60 s (10 repeticiones, Edge 158).
      La página de 200 pasa de 12,8 a 3,4 MB; el servidor la sirve en 1,9 s. Evidencia: `D:/csg/PM_IMPL/MEJ36_PLANO/` (antes/,
      despues/, rojo.log, verde.log).
- [x] T31. El vínculo del plano por la huella de la fuente: `FuenteWeb.vinculo` acepta el vínculo de la ejecución activa
      o el de la misma `source_fingerprint` que `ws.loaded_source_fingerprint`. (RF-31)
      Hecho cuando: rojo por aserción y verde con `tests/test_plano_api.py` (111:RF-31) y sus vecinas del plano.
- [x] T32. La geografía del plano de una conversión anterior o de la red unida: `FuenteWeb.ruta_geografia` busca, tras la
      salida activa, la de `ws.conversions[alimentador]` y la de `<grupo>_geography.json` de la red unida que lo contiene,
      con la misma huella de la fuente que `ws.loaded_source_fingerprint`; `FuenteWeb.alimentadores` los lista. (RF-32)
      Hecho cuando: rojo por aserción y verde con `tests/test_plano_api.py` (111:RF-32) y sus vecinas del plano.
- [x] T33. Las calles del mapa las sirve la propia web. (RF-27, enmienda del 26-11)
      Hecho cuando: `tests/test_plano_varios_alimentadores.py` (111:RF-27) en verde con su rojo por aserción, las de
      seguridad y mapas en verde, y el plano de un alimentador con calles en el navegador.
      Hecho el 2026-11-26 (código): rojo `D:/csg/PM_IMPL/TESELAS/rojo.log`; verde 189 passed (`verde.log`). La
      comprobación del Referer en un Chromium real: `referer_sandbox.py` del 26-11 (normal con Referer, aislada sin él).
- [x] T34. La red unida de la salida activa no se lista como alimentador: `FuenteWeb.alimentadores` quita los nombres de
      los grupos del espacio y de sus DGS. (RF-33)
      Hecho cuando: rojo por aserción y verde con `tests/test_plano_api.py` (111:RF-33), y el plano de la web propia
      responde tras convertir un sistema entero.
- [x] T35. El plano a escala (BP-33, lote L11): en `pagina_plano.py`, el control de capas tras `fitBounds`, un
      `Intl.NumberFormat` por número de decimales y el JSON de los datos sin espacios; y `tests/test_plano_escala.py`, con
      la red de escala de 200 alimentadores, mide en CPU las vistas, la página y el dibujo en Chromium sin cabeza con sus
      umbrales. (RF-34)
      Hecho cuando: rojo por aserción sobre la base y verde con `tests/test_plano_escala.py` (111:RF-34),
      `tests/test_pagina_plano.py` y `tests/test_plano_varios_alimentadores.py`; y `frontend/e2e/escala_dibujo.mjs` con
      200 alimentadores da un p95 del plano ≤ 12 s en Edge, medido antes y después.
      Hecho el 2026-12-05 (lote L11, base e7f2ca65): rojo por aserción sobre la base (dibujo 4,8/5,2/5,7 s en Chromium sin
      cabeza; el control antes del encuadre); verde con las tres. Edge 158, 200 alimentadores: plano p50/p95 9,0/13,8 s
      (5 repeticiones, equipo cargado; 5,4 y 6,0 s las de equipo libre) → 2,09/3,02 s (10 repeticiones); el guion de la
      página, 3,9 → 0,29 s; la página, 3,38 → 3,16 MB. Evidencia: `D:/csg/PM_IMPL/L11_PLANO/` (antes/, despues/,
      rojo.log, verde.log).
- [x] T36. Los valores por fase en el resultado del motor abierto y en las capas, con su banda del servidor. (RF-37)
      Hecho cuando: rojo por aserción sobre la base y verde con `tests/test_resultados_plano.py` (111:RF-37): un alimentador
      con tramos monofásicos da `por_fase` en tensión y cargabilidad con su banda, y uno equilibrado no lo da y lo dice.
      Hecho el 2026-12-07: rojo por aserción sobre 2041b61e (las dos disposiciones) en
      <repositorio>/datos/registros/puertas/puertas_0612/unifilar_0712/rojo_python.log; verde en verde_python.log de esa
      carpeta: `oraculo.resultados_por_elemento` da `u_pu_fases` y `carga_pct_fases` con el flujo por fases y
      `resultados_plano.capas` el `por_fase` de cada elemento con su banda.
- [x] T37. El unifilar con React Flow y ELK, con sus fases y la vista simple de respaldo. (RF-35, RF-36, RF-38, RF-39)
      Hecho cuando: rojo por aserción sobre la base y verde con `frontend/test/unifilarFlujo.test.mjs` (la disposición de
      ELK desde la cabecera, una maniobra sobre su tramo, los trazos por fases, el respaldo por tamaño) y
      `frontend/test/unifilar.test.mjs`; `npm run typecheck`, `npm run lint` y `npm run build` correctos; y en un
      navegador real el unifilar de un alimentador de prueba se ve, se elige un elemento y se pasa a la vista simple.
      Código y pruebas hechos el 2026-12-07 (rojo 6 de 6 por aserción sobre 2041b61e en rojo_frontend.log; verde 394 de
      394 en verde_frontend.log; build publicado con el validador de 065:RF-3 que ya no toma por recurso el texto de un
      mensaje). Falta verlo en un navegador real.
      Cerrada el 2026-12-09 en navegador real (sobre 58ebc37e con los cambios de la entrega 0912-g): rojo con
      `frontend/e2e/unifilar.spec.ts` (111 T23 buscaba el SVG de la vista simple; el esquema de React Flow es ya la vista
      por omisión) y axe en el esquema: el crédito de React Flow a 2,84:1 y, en oscuro, el botón pulsado de la barra
      del unifilar a 1,66:1 (1,04:1 con el puntero encima); corregidos en `shared/styles.css` y `UnifilarFlujo.tsx`
      (`.btn`). Verde con `frontend/e2e/unifilar_fases.spec.ts` (111 T37: el esquema con cada barra y su cabecera, una
      barra elegida con un clic, resaltada y en el inspector, la vista simple con la misma selección y vuelta al
      esquema) en claro y en oscuro; capturas en
      `output/e2e/58ebc37e1fc931271c6a076c8b78ac12e9a58693-sucio/111_unifilar/{claro,oscuro}/T37_*.png`. `npm run
      typecheck`, `lint`, `test` (400 de 400) y `build` correctos; `npm run e2e:todo`: 38 y 24 en verde, sin omitidas.
- [x] T38. El unifilar por fases con el flujo desequilibrado de una red real, en la web. (RF-37)
      Hecho cuando: en la web, el unifilar de un alimentador con tramos monofásicos muestra la tensión de cada fase tras
      su estudio con el motor abierto, con la evidencia de la captura y del resultado.
      Cerrada el 2026-12-09. Prueba permanente: `frontend/e2e/unifilar_fases.spec.ts` (111 T38) sobre un segundo espacio
      de `web_de_prueba.py` con un alimentador ABC, AB y A (en el sorteado, el tramo «A» intermedio sube a tres fases y
      con la semilla podía no quedar ninguno monofásico: rojo «algún alimentador … trae un tramo monofásico»): estudio
      con el motor abierto, `flujo` «desequilibrado», leyenda «Por fase», la barra de arriba con A, B y C y la del final
      del tramo monofásico con su fase, valor y banda en el inspector y en la etiqueta del nodo; el tramo, solo su fase.
      Capturas y resultado en `output/e2e/58ebc37e1fc931271c6a076c8b78ac12e9a58693-sucio/111_unifilar/{claro,oscuro}/`
      (`T38_*.png`, `T38_resultado.json`). Red real: los TXT de la suite (`CSG_RED`) en una web aislada (puerto 8811,
      carpeta temporal), un alimentador de 212 elementos con 39 tramos monofásicos: motor abierto, «desequilibrado»,
      barra monofásica «A 0,999 p.u. normal» y barra trifásica A, B y C a 0,999 p.u.; en
      `output/e2e/58ebc37e1fc931271c6a076c8b78ac12e9a58693-sucio/111_unifilar/red_real/` (fuera de git, datos de la
      distribuidora).
- [x] T39. La revisión del 2026-12-07 del unifilar: el inspector con los valores de cada fase y su banda; el valor, la
      banda y el incumplimiento del elemento, los de su fase peor; las capas dicen su `flujo` y la leyenda solo dice
      «equilibrado» si el motor lo corrió (DIgSILENT no da fases); dos SED con el mismo código no repiten id en ELK ni
      en React Flow; y un tramo monofásico da solo su fase. (RF-35, RF-37)
      Hecho cuando: rojo por aserción sobre la base y verde con `tests/test_resultados_plano.py` (111:RF-37: la fase
      peor, el `flujo` de DIgSILENT y el tramo monofásico en las dos disposiciones) y
      `frontend/test/unifilarFlujo.test.mjs` (111:RF-35, RF-37: SED repetidas, leyenda e inspector).
      Hecho el 2026-12-07 sobre 2041b61e: Python, 4 rojas con el `resultados_plano` de la base y 23 de 23 verdes; el
      tramo monofásico falla si `_por_fase` ignora las letras del tramo; front, 3 rojas sobre la base y 30 de 30 verdes
      con `plano.test.mjs` y `planoEspacio.test.mjs`.
- [x] T40. El inventario de licencias del front cubre el lock: `tools/construir_candidato.py licencias-front` rehace
      `frontend/licencias/` de los tarballs que fija `package-lock.json`, comprobados por su `integrity`. (RF-39)
      Hecho cuando: rojo por aserción sobre la base y verde con `tests/test_instalacion_programa.py` (111:RF-39): cada
      paquete de producción del lock tiene su texto, con EPL-2.0 para ELK y MIT para React Flow.
      Hecho el 2026-12-07: rojo con el manifest de tres paquetes (KeyError de `@types/d3-color` convertido en
      «Licencias del front incompletas»); regenerado con 27 paquetes (MIT, ISC, BSD-3-Clause y EPL-2.0 OR
      GPL-3.0-or-later); 14 verdes de las licencias y avisos del candidato.
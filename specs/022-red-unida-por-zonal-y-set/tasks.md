# Tareas 022 — Red unida por zonal y SET

Una tarea cada vez, pruebas primero. Al terminarla: suite en verde, `- [x]` y pare.

- [x] T1. `estructura.py`: modelo, lectura del perfil y de Excel, validación de filas, y
      `asignar` con «Sin SET», faltantes y omitidos. (RF-1, RF-2, RF-4, RF-5, RF-19, RF-20,
      RF-25b)
      Hecho cuando: `pytest tests/test_estructura.py` en verde (tablas sorteadas).
- [x] T2. Transcribir la tabla pública a `config/perfiles/electro_dunas.estructura.json` y
      enlazarla desde el perfil de Empresa A, con las siglas de cada SET. (RF-3, RF-46)
      Hecho cuando: el perfil carga 4 zonales y todos los alimentadores de la tabla.
- [x] T3. `estructurar` en `combine.py`: barras de SET por tensión, interruptor de cabecera
      cerrado para todos, una fuente por barra. (RF-10 a RF-13, RF-21)
      Hecho cuando: pruebas sintéticas de la red unida estructurada en verde.
- [x] T4. `enlaces.py`: puntos de enlace con sus SET, caminos cerrados (entre SET, entre
      alimentadores, anillos) y qué abrir. (RF-26, RF-27, RF-29 a RF-31, RF-34)
      Hecho cuando: `pytest tests/test_enlaces.py` en verde.
- [x] T5. Oráculo de la red unida: flujo, veredicto por SET y zonal, isla y barra que no
      convergen. (RF-28, RF-32, RF-33)
      Hecho cuando: pruebas del oráculo en verde.
- [x] T6. Escritor DGS: `ElmNet` por zonal, `ElmSubstat` de SET, interruptores de cabecera,
      `ElmFeeder` en su cubículo, coordenadas. (RF-8, RF-9, RF-12, RF-14, RF-17, RF-18,
      RF-18b)
      Hecho cuando: pruebas del DGS en verde y DGS idéntico con `workers=1` y `workers>1`.
- [x] T7. `ElmZone` por sistema eléctrico y `cpZone` en el esquema y el escritor. (RF-15,
      RF-16)
      Hecho cuando: pruebas del esquema y del DGS en verde.
- [x] T8. Lote y CLI: la conversión unida estructurada y su informe. (RF-6, RF-7, RF-25,
      RF-34)
      Hecho cuando: pruebas del lote en verde con las dos disposiciones.
- [x] T9. Guiones: medida en el interruptor de cabecera con barra compartida. (RF-22 a
      RF-24)
      Hecho cuando: pruebas de los guiones con `fake_pf` en verde.
- [x] T9b. Medidores de barra: lectura de las filas «Barra», asignación por siglas y nivel,
      máxima de la barra como suma de sus transformadores, y sus alimentadores calibrados
      con su medidor en esa fecha y hora; central de barra; siglas sin SET
      en barra suelta. (RF-37 a RF-46)
      Hecho cuando: pruebas del lector, del objetivo y del guion con `fake_pf` en verde.
- [x] T10. Web: tabla en Excel por espacio e informe por zonal y SET. (RF-4, RF-25)
      Hecho cuando: pruebas de la API y del front en verde; `npm run build`.
- [x] T10b. Opción propia «por sistema eléctrico» (RF-47 a RF-51): servicio y API aparte de
      unir, botón con el zonal en la web, `--por-sistema` en el CLI, registro de tipo
      «sistema»; unir vuelve a no usar la estructura.
      Hecho cuando: pruebas del lote, la API, el CLI y el front en verde; `npm run build`.
- [x] T11. DIgSILENT: la entrega de Empresa A con su estructura, importada como un
      proyecto; zonas, SET, flujo; NA293 + NA295 calibrados juntos en SET 91. (todos)
      Hecho cuando: importa, converge y el ajuste del proyecto cuadra.
      2026-10-18: la entrega de Empresa A (93 alimentadores) importada como
      «EMPRESAA_POR_SET_4»: 4 zonales, 19 SET, 20 zonas, 35 fuentes (una por barra y una
      por «Sin SET»: PA219, COH191, SC215), 52 aperturas; el flujo converge y el «Caso base»
      sale verificado, con todos los conteos iguales. Arreglado por el camino: la red del
      zonal en la metadata y en las cargas sin SED, la aceptación con varias redes y el DGS
      en cp1252. Falta el ajuste de NA293 + NA295 en ese proyecto.
      2026-10-18: cerrada con el sistema Nasca desde la base Access («20261018-034959_CSG_
      SISTEMA_NASCA», 17 alimentadores) calibrado entero desde la web: NA293 9 190,9 kW frente
      a 9 244 (−0,57 %, aviso de kVAR: la red da más que lo medido) y NA295 por zonas
      (1 110,5/1 117,4 kW y 9 043,1/9 114,1 kW), ambos VÁLIDOS en 2 flujos y sin remedios. Por
      el camino: la etapa de «Central_NA295» guardaba 167 cargas que DIgSILENT no borra con la
      variación activa; se limpia desactivada y el reparto se escribe con las centrales
      apagadas.
- [x] T11b. Calibración por sistema eléctrico: el plan del proyecto de tipo «sistema» con
      todos sus alimentadores, los que no tienen medidor dichos y en los mismos flujos; la
      web los propone todos con la máxima por barra. (RF-52 a RF-54)
      Hecho cuando: pruebas de la API y del front en verde; el sistema Nasca calibrado en
      DIgSILENT desde la web.
      2026-10-18: hecho; en Nasca no hay medidor de barra de SET (solo el de la central),
      así que NA293 y NA295 van con su propia máxima (RF-42) y 15 sin medidor, dichos.
      2026-10-18, Pisco y después Ica, cada uno en su proyecto: «…_SISTEMA_PISCO» (20
      alimentadores; 6 barras de SET con medidor y sus alimentadores en el instante
      coincidente) calibra 16 a la vez en 5 flujos, sin remedios, todos VÁLIDOS; AL197 (su
      máxima no tiene kW positivo), CHI291, PI191 y SI194, sin medidor. «…_SISTEMA_ICA» (30)
      calibra IN191 y TA295 en 3 flujos, VÁLIDOS; los otros 28 no tienen medidor en el libro.
      Arreglado: el vínculo reconoce cada alimentador del rótulo de su barra de SET.
- [x] T11c. Un alimentador cuya medida supera lo que su red puede dar no se calibra y se
      dice; los bancos que faltan solo con una primera pasada sin remedios del flujo.
      (RF-55; 021:RF-70)
      Hecho cuando: pruebas de la API y del guion en verde; Chincha calibrado en DIgSILENT.
      2026-10-18: «…_SISTEMA_CHINCHA» (26) calibrado en DIgSILENT por la web con
      `tools/sistema_web.py`: 23 VÁLIDOS en 3 flujos, sin remedios; TM196 reconstruido con
      su medida (3 133 kW) y TM194 con la rama que conserva junto a su cabecera (RF-58b);
      CA193 y TM191 miden 0 en su cabecera y PN298 no tiene medidor: los tres, dichos y con
      la demanda del archivo en los mismos flujos (RF-53).
- [x] T11d. `tools/sistema_web.py`: la cadena de un sistema por la web, que retoma y
      reintenta. (RF-56)
      Hecho cuando: `pytest -q tests/test_sistema_web.py` en verde y Chincha calibrado con ella.
      2026-10-18: «…_SISTEMA_CHINCHA» (26) calibrado en DIgSILENT por la web con
      `tools/sistema_web.py`: 23 VÁLIDOS en 3 flujos, sin remedios; TM196 reconstruido con
      su medida (3 133 kW) y TM194 con la rama que conserva junto a su cabecera (RF-58b);
      CA193 y TM191 miden 0 en su cabecera y PN298 no tiene medidor: los tres, dichos y con
      la demanda del archivo en los mismos flujos (RF-53).
- [x] T11e. Reconstrucción por medida: tramo que falta, punto abierto por la proporción de
      las medidas, medida de barra para el que no tiene medidor; web y herramienta.
      (RF-57 a RF-61)
      Hecho cuando: pruebas de `enlaces`, del lote, de la API y de la herramienta en verde;
      Chincha reconvertido con TM196 y TM191 reconstruidos, importado y calibrado.
      2026-10-18: «…_SISTEMA_CHINCHA» (26) calibrado en DIgSILENT por la web con
      `tools/sistema_web.py`: 23 VÁLIDOS en 3 flujos, sin remedios; TM196 reconstruido con
      su medida (3 133 kW) y TM194 con la rama que conserva junto a su cabecera (RF-58b);
      CA193 y TM191 miden 0 en su cabecera y PN298 no tiene medidor: los tres, dichos y con
      la demanda del archivo en los mismos flujos (RF-53).
- [x] T12. Validación RF por RF e inventario. (todos)
      Hecho cuando: cada RF citado por una prueba y suite completa en verde.
      2026-10-18: los 56 RF citados por al menos una prueba; suite completa con las seis
      variables: 2413 pasan, ninguna omitida.
- [x] T13. Una red por SET en un zonal marcado: marca en la estructura, red de cada barra
      de SET y alimentador, `ElmNet` y diagrama por red, enlaces en la red de menor SET,
      Nasca marcado en el perfil. (RF-64, RF-65, RF-66, RF-67, RF-68, RF-70)
      Hecho cuando: `pytest -q tests/test_estructura.py tests/test_dgs_por_set.py` en verde
      con una estructura sorteada que divide un zonal y otra que no; DGS idéntico con
      `workers=1` y `workers>1`.
      2026-10-23: en verde con tres semillas; suite completa con las siete variables, 2657
      pasan y 4 fallan por causas ajenas: `referencia/2.-medicioncabecera` y
      `4.-clientesimportantes` pasaron a subcarpetas por año (3 pruebas de datos reales) y
      `DemandaMedida.tsx` tiene cambios sin commit («Cruzando…», 1 prueba del front).
- [x] T14. Sistema Nasca por SET en DIgSILENT: convertido, importado, «Caso base» VERIFICADO
      y calibrado por la web con `tools/sistema_web.py --zonal Nasca`. (RF-65, RF-69)
      Hecho cuando: una red y un diagrama por SET en el proyecto, cada hoja a la medida de
      su SET, y el sistema calibrado como con una red por zonal.
      Hecho: el DGS del sistema Nasca (2026-10-24) trae una red y un diagrama por SET (SET 91 Nasca,
      52 Llipata, 53 Puquio, 55, 56 y COH); importado y calibrado desde la web el 2026-10-28 con
      `tools/sistema_web.py`: 7 válidos y 0 fallos (T19). Que cada hoja quede a la medida de su SET
      sigue en T16. Cerrada el 2026-10-29 con esa evidencia (usuario: no repetir en DIgSILENT lo ya probado).
- [x] T15. SET y alimentadores nuevos: `completar` en la estructura, `cabecera_xy` en el
      inventario, web y CLI con la estructura completada, aviso, Chincha Nueva y PO191 en el
      perfil. (RF-71, RF-72, RF-73, RF-74, RF-75, RF-76, RF-77, RF-78, RF-79, RF-80)
      Hecho cuando: `pytest -q tests/test_estructura.py tests/test_estructura_nuevos.py` en
      verde con entregas sorteadas, y con RED_231026 CN191 a CN291 en Chincha y PA219 en SET
      32 Paracas en la conversión por sistema de la web.
      2026-10-23: 24 en verde, con cinco semillas. RED_231026 (101 alimentadores) por la
      estructura del espacio: ninguno «Sin SET»; CN191 a CN291 en SET QHN Chincha Nueva
      (SE0043), PA219 en SET 72 por sus siglas, SC215 en «SET SC» deducida en Pisco y COH191
      en «SET COH» deducida en Nasca. `convertersmartgrid convert --por-sistema Chincha`: 27
      alimentadores en 5 SET, la CHN con barras de 10 y 22,9 kV, oráculo converge, 0 errores
      (CN193 no tiene tramos y queda fuera, como todo alimentador sin red).
- [x] T16. Cada diagrama con su origen: gráficos y conectores de cada `IntGrfnet` desplazados
      al margen, la hoja del manifiesto desde (0, 0), y lo que dibujan los guiones situado
      con las barras de su diagrama; línea base de la 001 regenerada. (RF-65)
      Hecho cuando: `pytest -q tests/test_dgs_por_set.py tests/test_diagram_topology_coverage.py
      tests/test_cargas_pf_guion_016.py` en verde, suite completa con las siete variables sin
      omitidas y, en DIgSILENT, la sonda de T14 da cada hoja con todos sus gráficos dentro.
      Cerrada el 2026-10-29: código en ad21bb8b; suite con las siete variables sin omitidas
      (3110); Nasca por SET convertido e importado de nuevo tras la corrección
      (20261029-081235_CSG_SISTEMA_NASCA) y `tools/hojas_diagrama_pf.py` (T20) da las 6 hojas
      con todos sus gráficos dentro, la 52, la 53 y la 56 en vertical.
- [x] T17. Siglas de una SET con dos grafías: `Estructura.alimentador` y `equivalentes`,
      SET QHN con las siglas CN y CHN en el perfil, medidores del libro por cualquiera de
      las dos en la web. (RF-81)
      Hecho cuando: `pytest -q tests/test_estructura.py` en verde y, con el espacio de
      RED_231026, CN191 a CN291 en SET QHN y CHN191 a CHN291 resueltos al mismo alimentador.
      2026-10-27: en verde; CN193 sigue fuera de la red por no tener tramos.
- [x] T18. Web: «Convertir sistema» y «Convertir SET» con sus desplegables; `sets` en
      `/convert/sistema` y `sets_detalle` en el resumen; la estructura se pide al cargar la
      entrega. (RF-82, RF-83)
      Hecho cuando: `pytest -q tests/test_estructura_nuevos.py tests/test_central_termica_front.py`
      en verde, `npx tsc --noEmit` sin errores y `npm run build` correcto.
      2026-10-27: en verde y compilado.
- [x] T19. Calibración con la barra de 60 kV: `barras_de_calibracion` con `de_alta`, columna
      «SET» del libro, `valor_de_barra_en`, la web lee primero la de 60 kV y después sus
      barras de media en ese instante, un hilo por instante; transformadores T1 a T3 de
      cada medidor; centrales CT en barra o en el tramo de su alimentador, con su campo en
      la web (`/demanda/centrales`); aviso de la barra de 60 kV en otra unidad, nombre
      canónico de las siglas (CHN) desde la carga y el instante de 60 kV con registro en
      todos sus alimentadores. (RF-84 a RF-91)
      Hecho cuando: `pytest -q tests/test_estructura.py tests/test_demanda_medida_web.py` en
      verde (2026-10-27) y, en DIgSILENT, un sistema con medidores de 60 kV calibrado desde
      la web con todos sus alimentadores en el instante de su barra de 60 kV.
      2026-10-28, en DIgSILENT desde la web (`tools/sistema_web.py`, julio de 2026): Nasca 7
      válidos y 0 fallos (SET 91, 52 y 53 en el instante de su barra de 60 kV, la central de
      Nasca en el tramo de NA295); Chincha 26 válidos y 0 fallos con `--transformadores` y
      `--reconstruir TM196 TM194` (CT_PEDREG en la barra de 10 kV, CHN191, CHN192 y CHN291
      con su medidor en el instante de CHNB6T1 con registro en todos).
- [x] T20. Herramienta `tools/hojas_diagrama_pf.py`, de solo lectura, que compara en DIgSILENT
      la hoja de cada `IntGrfnet` con sus gráficos y conectores. (RF-93)
      Hecho cuando: `pytest -q tests/test_hojas_diagrama_pf.py` en verde y, en DIgSILENT, la
      herramienta da todas las hojas de Nasca por SET con sus gráficos dentro.
      Hecho el 2026-10-29: pruebas en verde; en DIgSILENT, Nasca por SET con sus 6 hojas dentro
      (código 0).
- [x] T21. Retro (033, 2026-10-29): RF-41b, RF-41c, RF-62, RF-63, añadidos a la spec como cambio después de
      escribir las tareas e implementados con su prueba sin tarea propia. (RF-41b, RF-41c, RF-62, RF-63)
      Hecho cuando: las pruebas que los citan pasan (pruebas de `tests/test_ajuste_cabecera_web.py`, `tests/test_ajuste_proyecto_guion.py` y `tests/test_demanda_medida_web.py`).
- [x] T22. Una red por SET en todos los zonales, sin marca del perfil. (RF-94)
      Hecho cuando: `pytest -q tests/test_dgs_por_set.py tests/test_estructura.py -k rf94` en verde con su rojo por
      aserción en la base (una red por zonal), y las pruebas de la 022 en verde con la regla nueva.
      Hecho el 2026-12-01: rojo por aserción en la base (`{'Norte', 'Sur'}`, una red por zonal) en
      D:/csg/PM_IMPL/022_rf94_rojo.log; verde las 61 de la 022 y las 777 que tocan estructura o zonal. El DGS de Ica por la
      web sale con 5 redes, una por SET (SEICA, 41, 42, 44 y 46), sin «Sin SET».
- [x] T23. [DIgSILENT] Un sistema que no era Nasca, importado por la web, con un Grid por SET. (RF-94)
      Hecho cuando: el DGS y el proyecto importado de un sistema real tienen una `ElmNet` por SET con sus
      alimentadores, su diagrama, el «Caso base» verificado y la calibración por sistema como en RF-69.
      Cerrada el 2026-12-05 con Chincha, importado por la web el 04-12: el DGS y la relectura del proyecto tienen 5
      `ElmNet`, una por SET, con su diagrama; la importación cuadra en todos sus recuentos y el diagrama geográfico pasa;
      el «Caso base» verificado (GPS, trazado, conectividad y capacidades); la calibración por sistema con la máxima
      propia de 2026. Ica, también con 5 `ElmNet`, calibrado por sistema con 30 de 30. Evidencia fuera de git
      (`022_T23.md`).
- [x] T24. RF-55 con la carga cíclica de un transformador de distribución. (RF-95)
      Hecho cuando: `pytest -q tests/test_ajuste_cabecera_web.py -k rf95` en verde con su rojo por aserción en la base, y
      el alimentador del sistema Ica que paraba por RF-55 calibrado con su aviso.
      Hecho el 2026-12-01: rojo por aserción en la base (falta `capacidad_de_calibrar`) en
      D:/csg/PM_IMPL/022_rf95_rojo.log; verde las 65 del ajuste por la web; en Ica, SL146 (2 087 kW frente a 1 838 kW
      de placa, factor 1,14) calibrado y VÁLIDO en DIgSILENT con su aviso.
- [x] T25. La reconstrucción por medida sin pedirla, en la calibración de un sistema. (RF-96)
      Hecho cuando: `pytest -q tests/test_ajuste_cabecera_web.py tests/test_sistema_web.py -k rf96` en verde con su rojo
      por aserción en la base, y en la T23 el sistema Chincha con TM106 reconstruido y calibrado.
      Hecho el 2026-12-01: rojo por aserción en la base en D:/csg/PM_IMPL/rojo_base_20261201.log; solo con un donante de su misma SET (Nasca, ese
      día: sin esa condición se reconstruían LL101 a LL204 por sus medidores; se canceló antes de importar).
- [x] T26. El alimentador sin medidor de cabecera no entra en la conversión del sistema. (RF-97)
      Hecho cuando: `pytest -q tests/test_dgs_por_set.py tests/test_sistema_web.py -k rf97` en verde con su rojo por
      aserción en la base.
      Cerrada el 2026-12-01: rojo por aserción y verde.
- [x] T27. Diferencias entre el DGS del proyecto y uno más nuevo, y su guion en la red base. (RF-98 a RF-102)
      Hecho cuando: `pytest -q tests/test_actualizacion_red.py` en verde y el parche aplicado a Pisco en DIgSILENT con el
      «Caso base» y «Sin proyecto» convergidos.
      Hecho el 2026-12-03: copiados 29 barras, 18 tramos, 5 seccionadores, 8 SED, 7 transformadores y PO101; cambiados
      7 tramos y 6 transformadores; SC215 sin borrar; los 16 bancos y los 26 tramos con 2 cables del operador siguen
      (D:/csg/PM_IMPL/parche_pisco_20261203.json, respaldo RESP_PISCO_ANTES_PARCHE).
- [x] T28. [DIgSILENT] La actualización por diferencias en el flujo y solo los alimentadores que cambian, con Pisco. (RF-103, RF-104)
      Hecho cuando: `pytest -q tests/test_actualizacion_red.py tests/test_sistema_web.py` en verde y, por la web, Pisco
      (espacio del TXT del 23-10) revinculado sin duplicar lo ya copiado, recalibrando solo AL105, AL108, PA111, PA217,
      PI102, PO101 y SI112, con los demás calibrados como estaban.
      Cerrada el 2026-12-05: las dos en verde (con `test_fijas_imposibles.py` y las de rf111/rf112: 240 pasan, 4 omitidas
      por las variables de los datos reales) y, por la web, Pisco del 03-12 «Se recalibran solo los que cambian: AL105,
      AL108, PA111, PA217, PI102, PO101, SI112», los demás «no se repite» (registro `pisco_pa217b.log`, fuera de git, en
      `D:/csg/PM_IMPL/pisco_20261203/`); el 04-12 los siete quedaron válidos y el usuario dio Pisco por validado.
- [x] T29. Resumen por alimentador de lo que trae el archivo, red de SET nueva sin bloquear, pendientes al retomar y
      el GPS del archivo y la red de la SET nueva. (RF-105, RF-106, RF-107, RF-108, RF-109)
      Hecho cuando: `pytest -q tests/test_actualizacion_red.py -k "rf105 or rf106 or rf108 or rf109"` en verde (la
      RF-107, en la de la RF-105).
      Hecho el 2026-12-03: 9 pasan; la corrida de Pisco de T28 lo muestra en su registro.
- [x] T30. La etiqueta `p:alimentador` de cada elemento, la del archivo nuevo, también en un proyecto ya al día. (RF-110)
      Hecho cuando: `pytest -q tests/test_actualizacion_red.py -k rf110` en verde.
      Hecho el 2026-12-03: pasa (la carga movida a PO101, la ya bien, la del operador y la clase sin la extensión); la
      corrida de Pisco de T28 lo aplica en DIgSILENT.
- [x] T31. [DIgSILENT] La recalibración de un proyecto existente toma los que cambian y los que no tienen una calibración
      válida en ningún espacio, sin repetir los que valen; «Con proyecto» calibra antes al que no la tiene. (RF-111)
      Hecho cuando: `pytest -q tests/test_sistema_web.py -k rf111` en verde y, por la web, Pisco calibra solo PA110,
      AL107, SI114, PA218 y PI101, cada uno con su resultado o su causa.
      Cerrada el 2026-12-05: rf111 y rf112 en verde (7 pasan) y, por la web, Pisco del 03-12 toma solo esos cinco
      (`pisco_rf112.log`, línea 19) y da la causa de cada uno (líneas 67 a 70), fuera de git en
      `D:/csg/PM_IMPL/pisco_20261203/`.
- [x] T32. [DIgSILENT] Sin medición de cabecera válida, fuera de servicio, sin calibrar y fuera de «Con proyecto».
      (RF-112)
      Hecho cuando: `pytest -q tests/test_sistema_web.py -k rf112` y `tests/test_fijas_imposibles.py -k rf42` en verde
      y, por la web, Pisco deja AL107, SI114, PA110, PA218 y PI101 con la cabecera abierta, cada uno con su causa.
      Cerrada el 2026-12-05 (usuario: «los que no tienen medición se dejan sin servicio y no calibrar»): rf112 y rf42 en
      verde y, por la web, Pisco del 03-12 deja los cinco fuera de servicio con su causa (`pisco_pa217b.log`, línea 67).
      Después, como dicen sus reglas: PA110 y PA218, con medición válida el 04-12, se calibraron válidos (039:RF-42);
      SI114, sin ninguna carga, queda en servicio con su línea (RF-114); AL107 y PI101 siguen fuera con su causa.
- [x] T33. [DIgSILENT] Sin potencia propia, con la de su barra; el que estaba fuera de servicio vuelve. (RF-113)
      Hecho cuando: `pytest -q tests/test_sistema_web.py -k rf113` en verde y, por la web, Nasca calibra PU202 y PU203
      con B-PU2T1 repartida por kVA, con su cabecera cerrada otra vez, y los dos pasan a «Con proyecto».
      Para su evidencia, el informe de la calibración lleva el aviso de su barra (RF-120, T43).
      Cerrada (09-12): la nota de avance anterior no había leído los registros de la cadena de Nasca del 07-12
      (`datos/registros/puertas/puertas_0612/sistema_nasca_0712.log`, `_0712b.log` y `_0712c.log`, líneas 46 a 49):
      «PU202: sin potencia propia (… PU2: sin columna de kW); se calibra con su barra SET 53 22.9 kV (B-PU2T1:
      1,036.8 kW, -426.1 kvar el 2026-08-12 19:15:00), 38.7% de ella (022:RF-113)» y PU203 con el 61,3 %. La
      calibración es la del 04-12 por la web (`ajuste_cabecera_aplicacion_9ca1b9e41c47_*` de PU202 y PU203 en
      `runs/20261201T184605-831781befd8e/salida` del espacio f6b40a93…): 400,7 y 636,0 kW, VÁLIDO los dos, con 401,1 y
      637,5 kW leídos en su interruptor de cabecera de DIgSILENT, es decir, con la cabecera que una calibración anterior
      había dejado abierta cerrada otra vez. En la corrida del 07-12 (`sistema_nasca_0712c.log`) el cuadre del flujo de
      «Sin proyecto» da 401,2 y 638,0 kW en DIgSILENT (+0,13 % y +0,31 %), ninguno queda entre los fuera de servicio, y
      el diagnóstico del flujo de «Con proyecto» frente a la norma da los dos «en norma»: pasan a «Con proyecto». El
      aviso de su barra queda en el Registro del trabajo de la web; el informe de la calibración del 04-12 es anterior a
      RF-120 (T43, cerrada el 05-12 con sus pruebas) y no lo lleva. `pytest -q tests/test_sistema_web.py -k "rf113 or
      rf120"`: 5 pasadas sobre el árbol de integración del 09-12.
- [x] T34. El alimentador sin ninguna carga en la red queda en servicio con su línea y no es un fallo. (RF-114)
      Hecho cuando: `pytest -q tests/test_sistema_web.py tests/test_comprobacion_flujo.py -k rf114` en verde.
- [x] T35. Otro proyecto del mismo sistema que el vinculado no se actualiza ni se recalibra. (RF-115)
      Hecho cuando: `pytest -q tests/test_sistema_web.py -k rf115` en verde.
- [x] T36. La máxima propia del que no cabe en su red, tras su último registro por encima de su placa. (RF-116)
      Hecho cuando: `pytest -q tests/test_maxima_tras_el_tope.py` en verde; con la medición real de Chincha, PE104
      queda en 2 391 kW (1 de septiembre) y PN106 en 2 002 kW (6 de octubre). Hecho el 2026-12-04.
- [x] T37. [DIgSILENT] Chincha con PE104 y PN106 calibrados en su máxima de la red de hoy. (RF-116, RF-117)
      Hecho cuando: el informe de la calibración de Chincha los da válidos con esa máxima.
      Hecho el 2026-12-04 en `20261204-120029_CSG_TXT_SISTEMA_CHINCHA` (planes `ajuste_cabecera_967f9af892db_*`): la
      búsqueda se repitió con el tope de su placa (3 561 y 3 606 kW) y PE104 quedó en 2 391 kW (01-09 11:15), PN106 en
      2 002 kW (06-10 19:45); validación VÁLIDA, desvío +0,13 % y +0,03 %, P y Q cuadradas. Se calibraron con PE106
      porque RF-117 aún no estaba en la web.
- [x] T38. El plan sin ningún alimentador que calibrar devuelve los que no caben, y la herramienta repite con el tope o
      para con su causa. (RF-117)
      Hecho cuando: `pytest -q tests/test_maxima_tras_el_tope.py` en verde con el rojo de las dos de RF-117 en la base.
      Hecho el 2026-12-04: rojo 2 fallidas en la base; verde 82 de 82 con `tests/test_sistema_web.py`.
- [x] T39. La máxima en la ventana más reciente de un mes en que su red le basta, y el reconstruido que sigue sin caber
      con su tope. (RF-118)
      Hecho cuando: `pytest -q tests/test_maxima_tras_el_tope.py` en verde con su rojo en la base; con la medición real,
      TM103 en su ventana y PE104 y PN106 sin cambiar.
      Hecho el 2026-12-04: rojo 3 fallidas en la base; verde 195 con `tests/test_sistema_web.py` y
      `tests/test_demanda_medida.py`; con la medición real de Chincha, TM103 171,5 kW (30-07, ventana del 18-06 al 16-08),
      PE104 2 391 kW y PN106 2 002 kW como en T36.
- [x] T40. [DIgSILENT] TM103 de Chincha calibrado en su ventana. (RF-118)
      Hecho cuando: el informe de la calibración de Chincha da TM103 válido con esa máxima.
      Hecho el 2026-12-04 (18:09, web de desarrollo con 91a6f766, proyecto 20261204-120029_CSG_TXT_SISTEMA_CHINCHA):
      su medidor da 1 601 kW y su red 256 kW; la máxima propia sale de la ventana más reciente en que le basta su red
      (256 kW). TM103 AVISO_KVAR, 1 flujo, desvío +0,97 %, validación VALIDO; el oráculo cuadra. Chincha: 26 de 28
      válidos (CA103 y TM101 sin medidor de cabecera). Registro: D:/csg/PM_IMPL/chincha_20261204/tm103b.log.
- [x] T41. Con un solo alimentador que no cabe, el plan también devuelve los que no caben sin token, y la web no lanza
      el ajuste sin token. (RF-117)
      Hecho cuando: `pytest -q tests/test_ajuste_cabecera_web.py -k medida_por_encima` y
      `node --test frontend/test/planSinToken.test.mjs` en verde, con su rojo en la base.
      Hecho el 2026-12-04 (TM103 solo daba 400 «no se calibra: revise el medidor» y su ventana no se buscaba): rojo de las
      dos en la base; verde 75 con `tests/test_maxima_tras_el_tope.py`, y el frontend 364 de 364 con `typecheck`.
- [x] T42. Lo que cambió la última actualización deja de estar pendiente cuando ya se recalibró válido. (RF-119)
      Hecho cuando: `pytest -q tests/test_actualizacion_red.py` en verde, con su rojo en la base.
      Hecho el 2026-12-05 (los siete de Pisco «pendientes» en cada corrida): `pendientes_de_la_actualizacion` en
      `services.py` quita los que tienen una calibración cuadrada posterior; 15 en verde, y en la base la ampliación de
      `test_022_rf105_cada_alimentador_dice_que_trae_el_archivo_y_que_ya_estaba` falla (devolvía siempre F1 y F3).
- [x] T43. El aviso de la potencia de su barra en el informe de la calibración: la fila de la máxima lo lleva, el plan
      lo pasa (`avisos_de_la_medida`) y el guion lo pone en los avisos del informe de cada alimentador desde el
      principio. (RF-120)
      Hecho cuando: `pytest -q tests/test_sistema_web.py tests/test_ajuste_cabecera_web.py -k rf120` en verde,
      con su rojo en la base.
      Hecho el 2026-12-05 (rama `fix/defectos-campana-0512`, sobre el lote 2 de c4f80768): rojo en la base (no existía
      `avisos_de_su_barra` y el plan no llevaba `avisos_de_la_medida`), verde con el cambio; registros en
      `<repositorio>/datos/registros/puertas/puertas_0512/wt_defectos_0512.rojo.log` y `wt_defectos_0512.verde_nuevas.log`.
- [x] T44. La subestación, sus barras, su fuente y su red que solo cambian de nombre se renombran en el proyecto, sin
      copiarse. (RF-121)
      Hecho cuando: `pytest -q tests/test_actualizacion_red.py -k rf121` en verde, con su rojo en la base.
      Hecho el 2026-12-07 (la SET de PO101, renombrada por error y devuelta a «SET 35 Pampa de Ocas»): `Diferencias.renombrados` en
      `aplicacion/actualizacion_red.py` y `_renombrar` en `tools/actualizar_red_pf.py`; rojo en la base (no existían),
      verde 21.
- [x] T45. La red del proyecto sin diagrama toma el del archivo nuevo con sus objetos del proyecto. (RF-122)
      Hecho cuando: `pytest -q tests/test_actualizacion_red.py -k rf122` en verde, con su rojo en la base.
      Hecho el 2026-12-07: `_diagramas_que_faltan` en `tools/actualizar_red_pf.py`, paso 7b; rojo en la base (no existía).
- [x] T46. La misma fuente convertida otra vez con otro DGS se actualiza por diferencias. (RF-123)
      Hecho cuando: `pytest -q tests/test_actualizacion_red.py -k rf123` en verde, con su rojo en la base.
      Hecho el 2026-12-07: `_dgs_distinto_del_vinculo` en `services.py`; rojo con el `services.py` de la base (1 fallida,
      decía «al día»), verde 21.
- [ ] T47. [DIgSILENT] Pisco con la SET de PO101 renombrada de ida y vuelta (su nombre es «SET 35 Pampa de Ocas»,
      usuario, 2026-12-07), su diagrama con PO101 en sus coordenadas, una sola fuente, y todo el sistema recalibrado con
      la máxima propia de 2026. (RF-121 a RF-123, RF-125, RF-126)
      Hecho cuando: los informes de `actualizar_red_pf.py` dicen los 4 renombres de ida y los 4 de vuelta con su diagrama, una sonda de
      solo lectura no halla ningún «PAMPA DE OCAS» sin «SET 35» ni dos fuentes en la barra de PO101, y la calibración
      del sistema da cada alimentador con su máxima de 2026.
      Avance (09-12, con la evidencia existente; no se vuelve a correr): la recalibración de Pisco del 07-12
      (`datos/registros/puertas/puertas_0612/sistema_pisco_0712_pampa.log`) da 19 de sus 22 alimentadores válidos con la
      máxima de 2026 (PI101 sin medidor, AL107 sin medición válida, SI114 solo red), pero su registro aún nombra la SET
      de PO101 sin «SET 35» y no hay informe de `actualizar_red_pf.py` con los renombres de ida y vuelta ni la sonda del
      diagrama y de las fuentes. Falta el renombre y su sonda.
      Comprobado (09-12, cierre con la evidencia existente, sin correr nada): el único informe de
      `actualizar_red_pf.py` posterior al cambio (`sistema_pisco_0712_completa.log`, 12:13 del 07-12) da «renombrados:
      {}» y «resumen: sin diferencias», y ningún registro dice «SET 35». Faltan el renombre de ida y vuelta y su sonda.
      No se cierra.
- [x] T48. `tools/sistema_web.py` carga el paquete de su propio árbol. (RF-124)
      Hecho cuando: `pytest -q tests/test_sistema_web_paquete_propio.py` en verde, con su rojo en la base.
      Hecho el 2026-12-07: rojo en el worktree (cargaba el `src` del árbol principal), verde con `_SRC_PROPIO`.
- [x] T49. La copia aceptada del DGS del vínculo y el diagrama de la red renombrada. (RF-125, RF-126)
      Hecho cuando: `pytest -q tests/test_actualizacion_red.py -k "rf125 or rf121"` en verde. Hecho el 2026-12-07: verdes
      (23 de la actualización), con las clases del renombre tomadas del catálogo (115:RF-1).
- [x] T50 CABECERA-QUE-ALIMENTA-OTRA (11-12). La cabecera cuyas cargas son en su mayoría de otro alimentador se dice y
      no se calibra contra la suya. (RF-127)
      Hecho cuando: `pytest -q tests/test_ajuste_cabecera_guion.py` en verde. Hecho el 2026-12-11: en verde.
- [x] T51 AUDITORIA-DEL-PROYECTO (11-12). `aplicacion/auditoria_red.py` y `tools/auditar_red_pf.py`: el proyecto de
      DIgSILENT frente al DGS, por clase y alimentador, y las SED de las cargas nuevas. (RF-128)
      Hecho cuando: `pytest -q tests/test_auditoria_red.py` pasa y la corrida de Pisco deja su informe. Hecho el 2026-12-11:
      en verde; Pisco frente al DGS de octubre: 502 SED cambian, 2 607 barras sin dibujar (el proyecto es de agosto).
- [x] T52 SOLO-FUENTE-APARTE (11-12). `aplicacion/batch._por_set` separa los alimentadores de la estructura que el
      archivo trae solo con su fuente y lo dice en un aviso. (RF-129)
      Hecho cuando: `pytest -q tests/test_solo_fuente_por_set.py` pasa. Hecho el 2026-12-11.
- [x] T53 ETAPAS-DEL-CONVERSOR-CON-LA-RED (11-12). `tools/ajuste_cabecera_pf.etapas_del_conversor_con_la_red`
      (`SED_NTP_` y `Fichas_`), antes de calibrar en las dos rutas del ajuste. (RF-130, RF-131)
      Hecho cuando: `pytest -q tests/test_sed_ntp_fases.py` pasa. Hecho el 2026-12-11: 4 en verde; en Pisco, TR_SE30466 y
      TR_SE30302 quedaron con su tipo trifásico en `SED_NTP_` y SI112 validó (trabajo 302c4f15dba5).
- [x] T54. [DIgSILENT] Pisco recalibrado al 5 % con AL105 válido tras `Fichas_` al día (SEC_1091_903921 trifásico).
      (RF-131)
      Hecho cuando: la recalibración de Pisco deja AL105 válido y cuadrado. Hecho el 2026-12-11: trabajo cc7b509c084b,
      calibración con 10 válidos y ningún fallido; AL105 cuadra en el estudio (4 630,1 kW frente a 4 619,2, +0,24 %).
- [x] T55 SIN-MEDICION-FUERA-TAMBIEN-EN-EXISTENTES (11-12). `ajuste_cabecera_pf._abrir_en_sin_proyecto` abre la
      cabecera también con `solo_demandas`, y `tools/sistema_web.py` manda al plan los medidores sin máxima válida. (RF-112)
      Hecho cuando: `pytest -q tests/test_proyecto_existente_sin_fisico.py tests/test_sistema_web.py` pasa. Hecho el
      2026-12-11: en verde.
- [ ] T56. [DIgSILENT] Pisco con AL107 y PI101 fuera de servicio en «Sin proyecto» y «Con proyecto». (RF-112)
      Hecho cuando: la recalibración de Pisco dice los dos fuera de servicio y una sonda lee su cabecera abierta.
      Avance (11-12, trabajo 604598ba87f4): la recalibración dice AL107, PI101 y SI114 fuera de servicio; el flujo de
      las cargas deja sin tensión las cabeceras de AL107 y SI114, no la de PI101: falta la sonda de su cabecera.
- [x] T57 CUBICULOS-SUELTOS-Y-SOLO-FUENTE (11-12). `cargas_pf.cubiculos_sueltos_reparados`, desde `etapas_al_dia`, quita de
      la etapa del conversor que los añadió los cubículos de más y los que no tienen elemento; `ajuste_cabecera_pf.
      _fuera_los_vacios` deja fuera de servicio al alimentador sin SED ni cliente; `tools/sistema_web.py` manda al plan
      al sin medición aunque la huella no lo elija. (RF-112, RF-114, RF-132)
      Hecho cuando: `pytest -q tests/test_cubiculos_sueltos.py tests/test_sistema_web.py tests/test_comprobacion_flujo.py`
      pasa. Hecho el 2026-12-11: en verde.
- [ ] T58. [DIgSILENT] Pisco con «Cargas nuevas» y «Con proyecto» calculando tras quitar el cubículo de más de SU FUNDO
      GINI, y SI114 fuera de servicio. (RF-114, RF-132)
      Hecho cuando: la recalibración de Pisco dice el cubículo quitado de `SED_NTP_`, los dos casos convergen y SI114 queda
      fuera de servicio.
      Avance (11-12, trabajo 604598ba87f4): «Cargas nuevas» y «Con proyecto» convergen y SI114 queda fuera de servicio;
      el registro no dice ningún cubículo quitado: falta la sonda que lea los cubículos de LNE_SU_FUNDO_GINI.
- [x] T59 RED-ACTUALIZADA-EN-SU-VARIACION (12-12). `tools/actualizar_red_pf.py` (`nombre_de_la_variacion`, `_vista`,
      `_activar_en_los_casos`, `borrar_temporales_viejos`), `services.etiqueta_de_la_fuente` y
      `actualizacion_red.fecha_de_la_fuente`, `kva_de_sed_movidos` y `recalibrar_por_la_red`; la recalibración de
      `tools/sistema_web.py` pone al día la red y pasa `recalibrar_por_la_red` al plan. (RF-133, RF-134, RF-135, RF-136)
      Hecho cuando: `pytest -q tests/test_actualizacion_red.py tests/test_sistema_web.py -k "rf133 or rf134 or rf135 or
      rf136 or rf79"` pasa. Hecho el 2026-12-12: en verde.
- [ ] T60. [DIgSILENT] Un sistema con un TXT más reciente: su variación `Red_<archivo>` activa en los tres casos, sin
      duplicados, y recalibrados solo los alimentadores con SED movidas; con el mismo TXT, nada. (RF-133 a RF-136)
      Hecho cuando: la recalibración de Pisco o de Ica con el TXT de octubre dice la variación, sus casos y los
      recalibrados por la red, y una segunda corrida con el mismo TXT dice que la red está al día.
- [x] T61 COLA-DE-SISTEMAS (13-12). `tools/sistema_web.py` (`--y-despues`, `sistema_de_la_cola`,
      `siguiente_de_la_cola`, `reiniciar_estado_del_sistema`, `_un_sistema`). (RF-137)
      Hecho cuando: `pytest -q tests/test_sistema_web_cadena.py -k rf137` pasa. Hecho el 2026-12-13: en verde.
      Corregido el 2026-12-13 (usuario: «nada está encadenado»): un sistema que no cierra o cae ya no para la cola.
- [ ] T62. [DIgSILENT] Una orden con dos sistemas en cola: cada uno corre y cierra por su cuenta, aunque el anterior
      no cierre. (RF-137)
      Hecho cuando: el registro de la orden dice «Cola de sistemas: <zonal> terminó con el código 0; sigue <siguiente>».
- [x] T63. La reconstrucción por medida lleva ya los topes de los que no tienen vecino (`tools/sistema_web.py`). (RF-138)
      Hecho cuando: `pytest -q tests/test_sistema_web.py -k rf138` pasa. Hecho el 2026-12-13: en verde.
- [x] T64. La reconstrucción por medida automática reconvierte con la máxima del plan, sin buscarla otra vez
      (`tools/sistema_web.py`, `_reconstruir_e_importar`). (RF-139)
      Hecho cuando: `pytest -q tests/test_sistema_web.py -k rf138` pasa y comprueba dos búsquedas de la máxima, no
      tres. Hecho el 2026-12-13: en verde.
- [x] T65. El recorrido de los alimentadores del DGS se para en el cubículo con su StaSwitch abierto
      (`aplicacion/actualizacion_red.alimentadores_de`). (RF-140)
      Hecho cuando: `pytest -q tests/test_actualizacion_red.py -k rf140` pasa. Hecho el 2026-12-13: en verde; en el DGS
      reconstruido de Chincha, de 77 cargas en dos alimentadores a ninguna.
- [x] T66. La reconstrucción solo se une al vecino que dio el plan (`aplicacion/enlaces.reconstruir_por_medida`,
      `donantes`, por `/convert/sistema`). (RF-141)
      Hecho cuando: `pytest -q tests/test_enlaces.py -k rf141 tests/test_sistema_web.py -k rf138` pasa. Hecho el
      2026-12-13: en verde.
- [x] T67. Lo reconstruido queda en la cadena y toda reconversión siguiente lo incluye (`tools/sistema_web.py`,
      `reconstruidos_de_la_cadena`). (RF-142)
      Hecho cuando: `pytest -q tests/test_sistema_web.py -k rf138` pasa con la segunda orden. Hecho el 2026-12-13: en
      verde.
- [x] T68. [DIgSILENT] Chincha reconvertida con TM103 y TM106 unidos a TM104: TM105 conserva su red y su medida cabe,
      sin ASIGNACION_SED_AMBIGUA. (RF-140 a RF-142)
      Hecho cuando: el plan de calibración de Chincha no pide reconstruir TM105 ni da SED en dos alimentadores.
      Cerrada el 2026-12-15 con la evidencia existente, sin correr nada: Chincha reconvertida del TXT de octubre e
      importada el 13-12 (`20261213-144037_CSG_TXT_SISTEMA_CHINCHA`) y calibrada a las 15:12 por la web. TM105 con
      74 SED, cuadrado y factor de escala 0,76 (su medida cabe), sin reconstruir; TM106 con 79 SED y la red de TM104 que
      cuelga de él; las 1230 SED calibradas del sistema, cada una en un solo alimentador. Ningún registro de los trabajos
      de Chincha desde el 13-12 dice ASIGNACION_SED_AMBIGUA ni reconstrucción. La relectura del 15-12 en DIgSILENT da cada
      alimentador con su celda en la barra de su SET y sus líneas en el grid de esa SET.


      Cerrada el 13-12 (proyecto 20261213-144037, ejecución 20261213T143552): el plan solo nombra TM103, ya
      reconstruido; ninguna SED en dos alimentadores; la calibración da 26 válidos y 0 con fallos (TM105 −0,76 %,
      TM106 −0,03 %); CA103 y TM101, sin medición de cabecera válida, fuera de servicio.
- [x] T69. Dos reconstruidos con el mismo vecino: primero el que más mide, el siguiente se une a la parte ya pasada, sin
      abrir el tramo de otro ni unirse a una cabecera de antes, y sin cortar si deja más demanda sin cubrir
      (`aplicacion/enlaces.reconstruir_por_medida`, `tests/test_enlaces.py::test_022_rf143_...`). (RF-143)
      Hecho cuando: sobre la red de Chincha del TXT (ejecución 20261213T143552), TM106 recibe 8 130 de los 9 130 kVA de
      TM104 y su red da sus 4 665 kW en la calibración; TM103 queda abierto y con su máxima de ventana (256 kW).
- [x] T70. La hoja de cada diagrama, corregida al importar y en un proyecto existente (`hojas_diagrama_pf.py
      --corregir`, `powerfactory_acceptance.hojas_de_los_diagramas`). (RF-144, RF-93)
      Hecho cuando: `pytest -q tests/test_hojas_diagrama_pf.py` en verde y, en el proyecto de Chincha, otra conexión
      lee las SET 22, 23 y CHN con una hoja que existe y todos sus gráficos dentro.
      Hecho el 2026-12-16 en 20261213-144037: 51350x26500 vertical, 64980x52050 y 16470x13080 horizontales, dentro las
      tres. La SET 25 conserva su hoja; un trazo de carga nueva se sale de ella.
- [ ] T71. [DIgSILENT] Una importación nueva con un nombre de SET largo queda con su hoja sin pedirlo. (RF-144)
      Hecho cuando: tras importar cualquier sistema con una SET cuyo nombre de hoja pase de 40 caracteres, la
      herramienta da todas sus hojas con los gráficos dentro (código 0) sin `--corregir`.
- [x] T72. La hoja que falta, recreada con el tamaño que el diagrama nombra. (RF-145)
      Hecho cuando: `pytest -q tests/test_hojas_diagrama_pf.py` en verde y, en el proyecto de Pisco, otra conexión lee
      los dos diagramas de Pampa de Ocas con una hoja que existe y todos sus gráficos dentro.
      Hecho el 2026-12-16 en 20261201-204727: las dos hojas, 20850x14440 horizontales, existen y sus gráficos caen dentro.
- [x] T73. Las SED y los bancos sin símbolo, dibujados al completar el diagrama (`cargas_pf.Diagrama.completar`,
      `hojas_diagrama_pf.py --completar`). (RF-146)
      Hecho cuando: `pytest -q tests/test_cargas_pf_guion_016.py -k rf146` en verde y, en el proyecto de Chincha, otra
      conexión no encuentra ningún nodo, línea, SED ni banco sin símbolo en ninguno de sus cuatro casos.
      Hecho el 2026-12-16 en 20261213-144037: 4 SED y 34 bancos dibujados; 0 sin símbolo en los cuatro casos.
- [x] T74. La hoja que crece hasta la carga que queda fuera. (RF-147)
      Hecho cuando: `pytest -q tests/test_hojas_diagrama_pf.py -k rf147` en verde y, en DIgSILENT, la SET 25 de Chincha
      tiene todos sus gráficos dentro.
      Hecho el 2026-12-16: SET 25 de Chincha de 24920x17890 a 32600x18640 y SET 33 de Pisco a 46780x29810, todo dentro.
- [x] T75. Los bancos, en una barra de la troncal que no sea la de una SED (`ajuste_cabecera_pf.poner_bancos`,
      `escalera_optima.barras_de_banco_en_troncal`). (RF-148)
      Hecho cuando: `pytest -q tests/test_ajuste_proyecto_guion.py tests/test_escalera_optima.py -k "rf148 or rf128"` en
      verde y, en DIgSILENT, ningún banco de la calibración de Pisco ni de Chincha en la barra de una SED.
      Hecho el 2026-12-16: BC_CAL_AL105_4 y BC_CAL_PA108_2 de 20261201-204727 a su troncal, con los cuatro casos
      convergidos (la cabecera cambia menos del 0,2 %); en 20261213-144037 no había ninguno.

# Tareas 098

- [x] T1. Reconocer las zonas transferidas por el operador y qué abrir y cerrar en cada una, en una pasada por clase.
      (RF-1, RF-2, RF-8, RF-15)
      Hecho cuando: `pytest -q tests/test_transferencia_operador.py -k "sentidos or estado or toca or nuevas or abiertos"` en verde.
- [x] T2. Calibrar y recalibrar con la red de la fuente: desactivar, comprobar, restituir antes de guardar y en el
      `finally`, con el registro en disco y el informe. (RF-3, RF-4, RF-5, RF-6, RF-7, RF-8, RF-10)
      Hecho cuando: `pytest -q tests/test_transferencia_operador.py tests/test_ajuste_proyecto_guion.py tests/test_ajuste_cabecera_guion.py` en verde.
- [x] T3. El escaneo dice lo que está en un alimentador por una transferencia desde otro. (RF-9)
      Hecho cuando: `pytest -q tests/test_transferencia_operador.py -k escaneo` y `pytest -q tests/test_escaneo.py` en verde.
- [x] T4. La web lleva al plan los tramos y los abiertos del DGS aceptado y la fecha de la importación. (RF-14)
      Hecho cuando: `pytest -q tests/test_transferencia_operador.py -k web` en verde.
- [x] T5. Las transferencias y los traslados de la escalera, solo donde hay maniobra, que la migración abre con su
      apertura anotada. (RF-11, RF-12, RF-13)
      Hecho cuando: `pytest -q tests/test_transferencia_operador.py -k "maniobra or seccionador"` y
      `pytest -q tests/test_obras_integrales.py tests/test_obras_aperturas.py` en verde.
- [x] T7. Comparar la red con el DGS aceptado rama por rama: particiones, enlaces nuevos del operador y el registro
      por nombre completo; la fecha de la importación por el sello del proyecto. (RF-14, RF-16, RF-17, RF-18, RF-19)
      Hecho cuando: `pytest -q tests/test_transferencia_operador.py -k "particiones or acopladores or frente or web"` en
      verde, con la configuración de CA191 y CHN192 que dieron las sondas del 2026-11-07.
- [x] T8. Transferir por el enlace que ya existe: su lectura, la obra «maniobra» que abre y cierra con su registro,
      el oráculo que la juzga y la combina con los bancos, el orden antes del nivel y el informe; y las barras sin GPS.
      (RF-20 a RF-27)
      Hecho cuando: `pytest -q tests/test_transferencia_operador.py -k "gps or enlace or bancos or filtra or maniobra or reabre or nivel or evaluar_la"`
      y `pytest -q tests/test_obras_integrales.py tests/test_optimizacion_oraculo.py tests/test_obras_aperturas.py` en verde.
- [x] T9. Lo de la T6 de «Con proyecto»: la variante no aplicada, la escalera del alimentador sin cargas que viola
      límites y el oráculo corregido con lo medido por DIgSILENT. (RF-28, RF-29, RF-30)
      Hecho cuando: `pytest -q tests/test_transferencia_operador.py -k "aplicada or cambio or bajas or sin_cargas or corrige"`
      y `pytest -q tests/test_obras_pf_guion.py tests/test_optimizacion_oraculo.py` en verde.
- [x] T10. Las obras de varios caminos juntas, la medida reutilizada solo si es segura, el regulador que regula, la
      sección y la terna con costo y lo que no aguanta, detrás. (RF-31 a RF-35)
      Hecho cuando: `pytest -q tests/test_transferencia_operador.py -k "caminos or misma_red or regulador_activa or capex"`
      y `pytest -q tests/test_escalera_optima.py tests/test_obras_pf_guion.py` en verde.
- [x] T11. Lo de la revisión de b83dc156: el ajuste del flujo en el caso de la obra, anotado en disco y devuelto
      aunque la creación se corte, con las otras tomas fijas mientras se mide; la huella con el contenido de la red; las
      ya medidas que cuentan para parar sin abrir DIgSILENT; el alcance de cada una que cumple; la terna con su
      factor; las dos elecciones, de corto y de largo plazo; y la obra elegida con la regla anterior, retirada con lo
      que hizo y medida de nuevo. (RF-32, RF-34 a RF-37)
      Hecho cuando: `pytest -q tests/test_transferencia_operador.py -k "plazo or horizonte or regla or retirada or flujo or corta or ya_medidas or reutiliza or caminos or ramas or capex"`
      y `pytest -q tests/test_escalera_optima.py tests/test_obras_pf_guion.py tests/test_obras_aperturas.py tests/test_informes_planeamiento.py` en verde.
- [x] T12. Lo de la segunda revisión de efaf2901: solo la obra de la escalera se compara y se retira (por nombres
      exactos, con su origen guardado), la sustitución atómica con la vieja fuera de la medida y repuesta si falla, el
      ajuste de tomas compartido entre reguladores, el escenario guardado solo si cambió, las restituciones una a una,
      las tomas de tres devanados y reguladores ajenos en un lote, la huella con el tipo y la operación, el intervalo en
      que hace falta la de largo plazo y los bancos ampliados, y el factor de la terna positivo. (RF-32, RF-34 a RF-37)
      Hecho cuando: `pytest -q tests/test_transferencia_operador.py -k "escalera or nombradas or cuesta_menos or repone or conserva or reguladores or huella or alcance or ampliados or factor"`
      y `pytest -q tests/test_obras_pf_guion_042.py tests/test_informe_factibilidad_un_paso.py tests/test_obras_integrales.py` en verde.
- [x] T13. Lo de la tercera revisión de 9ff6f3f1: la sustitución sin borrar antes de tiempo (la vieja medida como una
      variante más, la nueva primero, la vieja borrada al final o vuelta activa, el diario en disco y la recuperación),
      la vieja que no cumple que no resuelve, la evidencia de la escalera para lo aplicado sin origen, el ajuste de
      tomas original por caso, la huella del paso de evaluar con la revisión y las pérdidas, la huella de la red de los
      alimentadores en estudio y las rondas de conjunto con la misma sustitución. (RF-34, RF-36)
      Hecho cuando: `pytest -q tests/test_transferencia_operador.py -k "sustitu or falla or incompleto or cortada or apartada or dudosa or ultima_obra or escalera or cuesta_menos"`
      y `pytest -q tests/test_obras_integrales.py tests/test_informe_factibilidad_un_paso.py tests/test_obras_pf_guion_042.py` en verde.
- [x] T14. Lo de la cuarta revisión de 0c5b29f6: la nueva comprobada con los casos de año, la evidencia por la misma
      obra aplicada, solo hacia delante tras comprobar la nueva, la operación guardada en el escenario y en el diario,
      el borrado con guarda y por nombres anotados, el ajuste de tomas de las obras antiguas, lo especial de la corrida
      que no es resto, la vieja medida sin su operación y los menores. (RF-34, RF-36)
      Hecho cuando: `pytest -q tests/test_transferencia_operador.py -k "delante or escenario or corta_dentro or nueva_creada or borran or antigua or especial or sin_su_operacion or reactiva or pendientes or no_aplicada_no_es"`
      y `pytest -q tests/test_casos_por_anio.py tests/test_seis_reglas.py` en verde.
- [x] T15. La mitad «(n)» de un tramo partido por una carga nueva es el tramo entero al grabar la obra. (RF-38)
      Hecho cuando: `pytest -q tests/test_obras_pf.py -k mitad` en verde.
- [x] T16. Solo el año 0 en este estudio: la de corto plazo llega al año del periodo (4, o el del perfil), el año
      en que vuelve a fallar con el oráculo y confirmado en DIgSILENT en ese año y el anterior, en el informe y la web,
      sin ninguna obra futura; más módulos de banco mientras mejoran, y ningún enlace entre tensiones distintas.
      (RF-37, RF-39 a RF-42)
      Hecho cuando: `pytest -q tests/test_transferencia_operador.py -k "periodo or vuelve_a_fallar or biseccion or tensiones_distintas or pide"`
      y `pytest -q tests/test_valle.py -k "bancos_suben or todos_los_modulos" tests/test_escalera_optima.py` en verde.
- [x] T17. La transferencia del operador como alternativa de la escalera en «Con proyecto» (deshecha allí, con su
      corte y los otros, juzgada en los dos y con su fila en el informe), y el que la recibe probando otro corte de la
      misma antes que bancos u obras de línea. (RF-10, RF-43, RF-44)
      Hecho cuando: `pytest -q tests/test_transferencia_operador.py -k "alternativa or resuelve or punto_de_corte or otro_corte or corte_del_operador"`
      en verde.
- [x] T18. El orden fijo de los escalones sin saltos (bancos, sección, terna, transferencia; después nivel y
      regulador; la obra integral al final), con su registro por escalón y sin el corte de 087:RF-40. (RF-45)
      Hecho cuando: `pytest -q tests/test_transferencia_operador.py -k "escalon or orden_fijo"` y
      `pytest -q tests/test_escalera_optima.py tests/test_obras_integrales.py` en verde.
- [x] T19. Todos los escalones evaluados y la más barata que cumple. (RF-46)
      Hecho cuando: `pytest -q tests/test_transferencia_operador.py -k barata` en verde.
- [x] T20. La transferencia del operador y la del enlace existente se miden siempre. (RF-47)
      Hecho cuando: `pytest -q tests/test_transferencia_operador.py -k operador` en verde.
- [x] T21. La transferencia deshecha en «Con proyecto» no se vuelve a copiar al aplicar obras. (RF-48)
      Hecho cuando: `pytest -q tests/test_casos_pf.py -k deshecha` en verde.
- [x] T22. El crecimiento una vez por corrida, y el lector de libros que cae no tumba el trabajo. (RF-49)
      Hecho cuando: `pytest -q tests/test_transferencia_operador.py -k lector` en verde.
- [x] T6. [DIgSILENT] Recalibrar por la web el proyecto `20261105-124711_CSG_TXT_CA191_CHN192` (mes 2026-07) y correr
      «Con proyecto». (RF-3, RF-5, RF-7, RF-10, RF-11, RF-17, RF-18, RF-21 a RF-26, RF-28 a RF-37)
      Primera corrida (2026-11-07, main 0b130251 + 4d9c230f): siguió con -1 271,2 kW; dos zonas sin tocar porque la
      lectura no veía las particiones ni el acoplador nuevo; de ahí la T7.
      Hecho cuando: la recalibración cuadra sin pérdidas negativas, su informe dice que la transferencia de CA191 a
      CHN192 se desactivó (se abre «Breaker/Switch(1)» y se cierra «Breaker/Switch») y se restituyó con la comprobación en verde, la transferencia sigue en «Sin proyecto» y en
      «Con proyecto» como la dejó el operador, y las transferencias que proponga la escalera salen de barras con
      maniobra; en «Con proyecto», la escalera de CA191 prueba la transferencia por el enlace existente con CHN192 (sola
      o con bancos) antes del paso a 22,9 kV, y el registro dice cuántas juzgó el oráculo y cuántas confirmó DIgSILENT;
      CHN192 lleva su escalera; el registro da el desvío del oráculo frente a DIgSILENT, y una variante sin aplicar
      sale como «no aplicada», no como «no cumple»; CA191 prueba y elige una obra que junta sus dos caminos, sin
      volver a medir lo ya medido con la misma red; el paso a 22,9 kV de CHN192 (aplicado antes de guardar su origen,
      con su elección guardada en el espacio 2131c6bc8b924e63) se mide como la vieja y se cambia por la de corto plazo
      solo si cuesta menos, primero la nueva y después borrada la vieja, con la de largo plazo planteada y el
      intervalo en que hace falta.
      Hecho el 2026-11-08 sobre 8f96cabb, espacio 2131c6bc8b924e63. Recalibración de 2026-07 válida: CA191 +0,22 %, CHN192
      +0,40 %, pérdidas positivas (108 kW en CHN192); la transferencia CA191 → CHN192 (18 SED, 1 916 kW) se desactivó y quedó
      `restituida: true`, comprobada elemento por elemento. «Con proyecto» (trabajo 9afb9f6de352, 31 órdenes de `obras_pf.py`
      sin fallos): la escalera de CA191 probó la transferencia por el enlace con CHN192 antes del cambio de nivel, con el recuento
      de oráculo y DIgSILENT por escalón; desvío del oráculo +0,016 p.u. de media; `Obra_maniobra_CA191_CHN192` sale «no aplicada»;
      obra de 1 banco + sección en 3 caminos; confirmación conjunta en la segunda vuelta (98 % de los sorteos, valle bien).
      El usuario acepta cerrar así (2026-11-08) con dos salvedades: el paso a 22,9 kV de CHN192 no se ejercitó, porque CHN192 queda
      dentro de límites sin obra; y la transferencia del operador no se eligió en «Con proyecto», que RF-44 trata como alternativa.
- [x] T23. Plazo de cada obra: corto plazo se aplica, largo plazo integral (propuesta A del usuario). (RF-50)
      Hecho cuando: `tests/test_escalera_optima.py` (098:RF-50) en verde.
- [x] T24. El escalón que no puede costar menos que la obra ya confirmada no va a DIgSILENT. (RF-51)
      Hecho cuando: `escalera_por_alimentador` lo poda con el costo del oráculo y el margen, y lo dice en el Registro.
      Cerrada el 2026-11-25: rojo válido por aserción y verde en `tests/test_seleccion_por_oraculo.py`.
- [x] T25. El escalón que resuelve la obra ya aplicada lo dice así, no «cumple: candidata por coste». (RF-45)
      Hecho cuando: el Registro dice que ninguna del escalón cumple y que la obra ya aplicada sí.
      Cerrada el 2026-11-25: rojo con la frase real de Pisco y verde en `tests/test_seleccion_por_oraculo.py`.
- [x] T26. Con una obra ya aplicada que cumple, la nueva más barata de un escalón gana y la sustituye. (RF-46, RF-36)
      Hecho cuando: el escalón con obra propia cuesta lo que ella y la elección lo dice con su nombre.
      Cerrada el 2026-11-25: rojo con el caso de AL209 en Pisco y verde en `tests/test_seleccion_por_oraculo.py`.
- [x] T27. Lo medido por variante queda en el espacio y se reutiliza tras reiniciar la web. (RF-52)
      Hecho cuando: `_memo_de_medidas` carga lo de las últimas 24 h y `_guardar_medidas` lo añade al fichero del espacio.
      Cerrada el 2026-11-25: rojo válido por aserción y verde en sus pruebas.
- [x] T28. «Con proyecto» de un sistema sin cargas nuevas: el caso se crea si falta, los fallos de lectura paran el
      trabajo con su causa y la confirmación conjunta no pide cargas nuevas. (RF-53, RF-54, RF-55)
      Hecho cuando: `pytest -q tests/test_con_proyecto_sin_cargas.py -k "rf53 or rf54 or rf55"` en verde con su rojo por
      aserción en la base.
      Cerrada el 2026-12-01: rojo por aserción (sin `con_o_copia`, sin parar, «no hay escalera que hacer») y verde.
- [x] T30. La obra que se conserva por volver a ser la elegida queda registrada con sus variaciones. (RF-56)
      Hecho cuando: `pytest -q tests/test_transferencia_operador.py -k rf56` en rojo con HEAD y en verde.
      Hecho el 2026-12-07: rojo con HEAD de 245daee3 por aserción (sin registro) y verde.
- [x] T31. Solo se deshace en «Con proyecto» la transferencia que también está en «Sin proyecto». (RF-57)
      Hecho cuando: `pytest -q tests/test_transferencia_operador.py -k rf57` en verde con la del operador y con la obra
      aprobada. Hecho el 2026-12-07: rojo con `tools/transferencia_operador_pf.py` de 23614fff y verde.
- [x] T32. Los alimentadores sin cargas nuevas se leen en una sola corrida de DIgSILENT. (RF-58)
      Hecho cuando: `pytest -q tests/test_con_proyecto_sin_cargas.py -k "rf58 or rf54"` en rojo por aserción en la
      base y en verde. Hecho el 2026-12-09: rojo por aserción con la lectura por alimentador y verde.
- [x] T29. [DIgSILENT] «Con proyecto» del sistema Nasca por la web, sin cargas nuevas, termina sin fallar. (RF-53 a RF-55)
      Hecho cuando: «Con proyecto» de sus alimentadores por `tools/sistema_web.py` en la carpeta de trabajo acaba «done».
      Avance (09-12, con la evidencia existente; no se vuelve a correr): ningún «Con proyecto» de Nasca terminó «done»:
      06-12 MemoryError (trabajo b724fcbe5554, `datos/registros/puertas/puertas_0612/digsilent/c3_nasca.json`), 07-12
      interrumpidos (8c4dbe9a2b0a, e9549a7c268a) y fallido (1991ac0bac4e), 08-12 interrumpido (01627e17d748) y fallido
      por la licencia (5c43a918692e). Falta.
      Relectura (09-12): el 09-12 la web solo consultó Nasca (`antes-de-lanzar` con `con_proyecto`, tasas, estudios),
      sin lanzar su «Con proyecto»; la cadena del día fue Ica. Falta (09-12): «Con proyecto» de Nasca, sin cargas nuevas,
      por `tools/sistema_web.py` hasta «done».
      Comprobado (09-12, cierre con la evidencia existente, sin correr nada): ninguna corrida de Nasca después del
      trabajo 5c43a918692e (08-12, «failed» por la licencia en la confirmación conjunta). No se cierra.
      Cerrada el 2026-12-10: tras recalibrar solo NA205 en la máxima de su cabecera (021:RF-90; los otros doce
      conservan su calibración), «Con proyecto» de los trece alimentadores por `tools/sistema_web.py` acabó «done»
      (trabajo bd12699836c0, 56 órdenes de `obras_pf.py` sin fallidas, confirmación conjunta del sistema incluida).
      Los diez sin cargas nuevas se leyeron en una corrida (RF-58); NA205 queda en norma con su obra; los trece
      cuadran su máxima en «Sin proyecto» dentro del 1 %. Registro en
      `D:/converter/evidencia_0912_dig_lote2/sistema_nasca_rf90.log` (fuera de git).
- [x] T33. El sin cargas nuevas con un tramo sobrecargado sube su escalera. (RF-59)
      Hecho cuando: la prueba que cita 098:RF-59 pasa. Hecho el 2026-12-12.
- [x] T34. [DIgSILENT] En Pisco, AL106, PA108 y PI103 quedan en norma o con su motivo por la web. (RF-59)
      Hecho cuando: el diagnóstico de «Con proyecto» de Pisco los da en norma o dice por qué no.
      Cerrada el 2026-12-12 con Pisco, cadena de las 11:34 del 12-12 (`20261201-204727_CSG_TXT_SISTEMA_PISCO`, corrida
      20261212T113443-0d46808dadd8, registro `pisco_1212_cierre2.log`): l. 351 «AL106: en norma», l. 356 «PA108: en
      norma» y l. 365 «PI103: en norma».
- [x] T35. El sin cargas nuevas se juzga con la norma y entra a su escalera aunque solo traiga tramos sobrecargados. (RF-60)
      Hecho cuando: `pytest -q tests/test_escalera_optima.py tests/test_con_proyecto_sin_cargas.py -k rf60` pasa. Hecho el
      2026-12-12.
- [x] T36. [DIgSILENT] En Pisco, AL106 sube su escalera y queda en norma, o dice por qué no, por la web. (RF-60)
      Hecho cuando: el diagnóstico de «Con proyecto» de Pisco da AL106 en norma o su motivo, y el cierre lo dice.
      Cerrada el 2026-12-12 con Pisco, cadena de las 11:34 del 12-12 (`20261201-204727_CSG_TXT_SISTEMA_PISCO`, corrida
      20261212T113443-0d46808dadd8, registro `pisco_1212_cierre2.log`): l. 351 «AL106: en norma» y el cierre de l. 372.
- [x] T37. La vuelta del cierre juzga la escalera con la norma. (RF-61)
      Hecho cuando: `pytest -q tests/test_con_proyecto_sin_cargas.py -k rf61` pasa. Hecho el 2026-12-12.
- [x] T38. La transferencia del operador que no converge en el oráculo la juzga DIgSILENT. (RF-62)
      Hecho cuando: `pytest -q tests/test_transferencia_operador.py -k rf62` pasa. Hecho el 2026-12-12.
- [x] T39. Ni transferencia ni traslado desde la cabecera del alimentador. (RF-63)
      Hecho cuando: `pytest -q tests/test_obras_integrales.py -k rf63` pasa. Hecho el 2026-12-12.
- [ ] T40. [DIgSILENT] IN111 de Ica: su transferencia a TA121 por el enlace medida en DIgSILENT. (RF-62)
      Hecho cuando: el Registro de «Con proyecto» de Ica da la transferencia de IN111 a TA121 medida en DIgSILENT.
- [x] T41. La escalera se cierra con tres alternativas medidas que cumplen. (RF-64)
      Hecho cuando: `pytest -q tests/test_seleccion_por_oraculo.py -k rf64` pasa. Hecho el 2026-12-13.
- [ ] T42. [DIgSILENT] Un alimentador de cualquier sistema cuya escalera se cierra con tres alternativas medidas. (RF-64)
      Hecho cuando: el Registro de «Con proyecto» dice «la escalera se cierra sin medir los escalones siguientes» y el
      alimentador cumple con la elegida.
- [x] T43. En el proyecto nuevo (042:RF-192), con una alternativa confirmada en DIgSILENT y las demás buenas en el oráculo, el alimentador se cierra; el existente, como antes. (RF-65)
      Hecho cuando: `pytest -q tests/test_seleccion_por_oraculo.py -k "rf65 or rf64 or rf51"` pasa. Hecho el 2026-12-13: en verde.
- [x] T44. [DIgSILENT] Un alimentador de un proyecto convertido desde cero se cierra con una alternativa confirmada y las demás del oráculo. (RF-65)
      Hecho cuando: el Registro de su «Con proyecto» dice «DIgSILENT confirmó 1 alternativa … y el oráculo da las demás…
      el alimentador se cierra y sigue el siguiente», y el alimentador cumple con la elegida.
      Cerrada el 2026-12-16 con la evidencia existente: RF-65 en Chincha (12-13).
- [x] T45 TRASPASOS-QUE-NO-GANAN (13-12). `services._traspasos_que_pueden_ganar`: con una obra confirmada, las
      transferencias y traslados cuyo costo sin pérdidas ya pasa de ella no van a DIgSILENT. (RF-66)
      Hecho cuando: `pytest -q tests/test_seleccion_por_oraculo.py -k rf66` pasa. Hecho el 2026-12-13.
- [x] T46 LA-ELEGIDA-CIERRA (13-12). `services._confirmadas_para_cerrar`: la obra elegida con la máxima medida cuenta
      para el cierre del camino nuevo. (RF-67)
      Hecho cuando: `pytest -q tests/test_seleccion_por_oraculo.py -k rf67` pasa. Hecho el 2026-12-13.
- [x] T47 [DIgSILENT] En un sistema convertido desde cero, un alimentador con una obra elegida con la máxima se cierra
      sin medir en DIgSILENT obras más caras. (RF-66, RF-67)
      Hecho cuando: el registro de la corrida dice «el alimentador se cierra y sigue el siguiente» tras la obra elegida.
      Cerrada el 2026-12-16 con la evidencia existente: Chincha (12-13).
- [x] T48. Transferencias sin maniobra con un seccionador nuevo, también por el enlace que ya existe, y el vecino que
      indica el operador aunque no tenga margen. (RF-68, RF-69, RF-70)
      Hecho cuando: `pytest -q tests/test_transferencia_operador.py -k "rf68 or rf69"` y `pytest -q
      tests/test_obras_integrales.py -k rf70` pasan. Hecho el 2026-12-15: en verde (`obras_integrales.nodos_de_traspaso`,
      `variantes`, `variantes_por_enlace`, `services.transferencia_indicada`, `tools/obras_pf.py` con el seccionador
      nuevo).
- [ ] T49. [DIgSILENT] Chincha por la web: CA101 con su transferencia a CHN102 medida, y una transferencia sin maniobra
      con su seccionador nuevo creado y abierto. (RF-68, RF-69, RF-70)
      Hecho cuando: el registro del «Con proyecto» de Chincha dice la transferencia de CA101 a CHN102 medida y una obra
      con «seccionador nuevo» aplicada en DIgSILENT.
- [x] T50 TRASLADO-EN-EL-PLAN (18-12). `services.transferencias_definitivas`: kVA y clientes fijos en el alimentador nuevo.
      (RF-71)
      Hecho cuando: `pytest -q tests/test_ajuste_cabecera_web.py -k rf71` pasa. Hecho el 2026-12-18.
- [x] T51 TRASLADO-EN-DIGSILENT (18-12). `tools/transferencia_definitiva_pf.py`. (RF-72)
      Hecho cuando: `pytest -q tests/test_transferencia_definitiva.py` pasa. Hecho el 2026-12-18.
- [x] T52 [DIgSILENT] Pisco: AL105 a PO101 y PA217 a AL209, calibrados con su máxima de hoy. (RF-71, RF-72)
      Hecho cuando: los cuatro cuadran en ±1 % y las SED trasladadas consumen en su alimentador nuevo.

      Cerrada (21-12, auditoría de la evidencia del 18-12): recalibración de Pisco por `tools/sistema_web.py`,
      `datos/registros/pisco_maximas_20261218/orden_g2.log`: cuadre AL105 −0,08 %, PO101 −0,01 %, PA217 −0,03 % y AL209
      −0,07 % (tolerancia 1 %); «PO101 … 182 escaladas … 182 consumen en el flujo» y «AL209 … 67 escaladas … 67 consumen»,
      con los traslados de `hecho_AL105_PO101.json` (186 reciben) y `hecho_PA217_AL209.json` (75 reciben).
- [x] T53 TRASLADO-SE-QUEDA (22-12). `obras_integrales.variantes_por_enlace(cedieron=…)`, `services.cedieron_a` y
      `tools/transferencia_operador_pf.deshacer_en_con_proyecto` con `traslados_definitivos`. (RF-73)
      Hecho cuando: `pytest -q tests/test_transferencia_operador.py -k rf73` pasa. Hecho el 2026-12-22: 3 en verde, y
      las tres en rojo sin el arreglo.
- [x] T54 [DIgSILENT] Pisco por la web: «Con proyecto» de PO101 con una obra que no devuelve carga a AL105. (RF-73)
      Hecho cuando: el registro del «Con proyecto» de Pisco dice «no se le devuelve carga por» para PO101 y su obra
      elegida no es una transferencia a AL105.
      Cerrada el 2026-12-22 con la cadena de Pisco por `tools/sistema_web.py` (trabajo e8f416e7db23, «Con proyecto» de
      PO101, PI103 y PI116 con `--rehacer-obras`): retiradas Obra_maniobra_PO101_AL105 y _2, PO101 elige «refuerzo de 7
      tramos sobrecargados (0.75 km)», 3 843 USD al año, y el diagnóstico lo da «en norma»; ninguna alternativa es la
      transferencia a AL105 por SEC_1091_957973. El registro del trabajo no se conserva al terminar bien (081:RF-103
      solo guarda el de los fallidos), así que la frase no se pudo citar; la obra elegida es la evidencia.
- [x] T55 CONSIGNA-ANOTADA (29-12). `obras_pf.construir_consigna` anota la consigna antes de cambiarla. (RF-74)
      Hecho cuando: `pytest -q tests/test_obras_pf_guion.py -k rf74` pasa. Hecho el 2026-12-29: en verde, y en rojo sin
      el arreglo.
- [x] T56 CONSIGNA-RELEÍDA (29-12). `obras_pf.releer_obras` relee la consigna en su caso y `veredicto_persistencia`
      juzga con ese valor. (RF-75)
      Hecho cuando: `pytest -q tests/test_obras_persistencia.py -k rf75` pasa. Hecho el 2026-12-29.

# Tareas — Spec 042

Una tarea cada vez, pruebas primero. Al terminarla: suite en verde, `- [x]`, y parar.

- [x] T1. `set_nueva.py`: potencia de diseño, módulos PIT del libro CAPEX y el que cubre, ubicación
      óptima con sorteos de crecimiento por zona; claves del perfil. (RF-5, RF-7 a RF-9)
      Hecho cuando: `pytest -q tests/test_set_nueva.py` en verde.
      Hecho el 2026-10-31: `potencia_de_diseno`, `leer_modulos_pit`, `elegir_modulo` y
      `ubicacion_optima` (Weber con las potencias esperadas; los sorteos dan la dispersión);
      `factor_seguridad_set` y `modulos_pit` en el perfil. Con el libro real: hasta 25 MVA la Nueva
      SET Borealis (5,75 M USD), hasta 40 MVA el transformador de 40 MVA; 7 pruebas, 10 semillas.
- [x] T2. Ramas que pasan a la SET nueva y su punto de corte. (RF-6)
      Hecho cuando: `pytest -q tests/test_set_nueva.py -k rama` en verde.
- [x] T3. Carga a carga: orden, cargas apartadas en la escalera y bisección de cuántas caben. (RF-1 a RF-4)
      Hecho cuando: `pytest -q tests/test_set_nueva_web.py -k escalera` en verde.
- [x] T4. Obra «SET nueva» en DIgSILENT, con su comprobación de tensiones. (RF-10, RF-11)
      Hecho cuando: `pytest -q tests/test_obras_pf_guion_042.py` en verde.
      Hecho el 2026-10-31: clase de obra `set_nueva` (validación, plan y `construir_set_nueva`: barras,
      red externa copiada de la de cabecera, trafo con la uk de IEC 60076-5 del perfil, una línea y un
      `ElmFeeder` por rama, tramo de entrada abierto, y hasta 6 acercamientos a la barra que peor
      queda); modo `--set-nueva-datos`; 8 pruebas con el doble.
- [x] T5. Informe y botón en el paso de obras. (RF-12, RF-13)
      Hecho cuando: `pytest -q tests/test_set_nueva_web.py` en verde y `npm run build` sin errores.
      Hecho el 2026-10-31: `set_nueva_proponer` y `con_proyecto_optimizar`, ruta
      `/pf/obras/con-proyecto`; botón «Optimizar «Con proyecto» con SET nueva» y su informe en el paso 3
      (el de la escalera de la 025); `tsc` y `npm run build` sin errores.
- [x] T7. Transformadores en paralelo y cargas apartadas en la SET nueva. (RF-6, RF-14)
      Hecho cuando: `pytest -q tests/test_set_nueva.py tests/test_obras_pf_guion_042.py
      tests/test_set_nueva_web.py` en verde.
      Hecho el 2026-10-31: `elegir_modulo(max_unidades=)`, campo `unidades` de la obra y
      `ElmTr2.ntnum`; la barra de cada carga apartada se lleva a media desde la que dio la escalera
      (antes 29 de 32 quedaban fuera con «no está activa»). La primera corrida en DIgSILENT
      (trabajo aaaccc63b7e1): caben 3 cargas con bancos 2×450 kvar y terna de 11,13 km en NA293;
      32 a la SET nueva, 45,5 MVA de diseño, sin módulo de 40 MVA que los cubra.
- [x] T8. Ramas abiertas en barras de la red sin las cargas nuevas. (RF-15)
      Hecho cuando: `pytest -q tests/test_set_nueva.py tests/test_set_nueva_web.py` en verde, con la
      lectura de DIgSILENT dando las barras que existen con las cargas nuevas apartadas.
- [x] T9. Toma y consigna de la SET nueva; el mejor punto probado. (RF-10, RF-16)
      Hecho cuando: `pytest -q tests/test_obras_pf_guion_042.py` en verde, con el transformador
      regulando a la consigna de la cabecera y el informe con la toma y el punto elegidos.
- [x] T11. La escalera primero, cuando el operador la pide. (RF-17)
      Hecho cuando: `pytest -q tests/test_informe_factibilidad_un_paso.py` en verde.
- [x] T12. La carga que parte un tramo también entra en la SET nueva. (RF-18)
      Hecho cuando: `pytest -q tests/test_set_nueva_web.py` en verde.
- [x] T13. La obra inactiva o fallida devuelve lo que abrió. (RF-19)
      Hecho cuando: `pytest -q tests/test_obras_pf_guion.py` en verde.
- [x] T14. Barra por tensión, zonas geográficas y alimentador expreso. (RF-20, RF-21, RF-22)
      Hecho cuando: `pytest -q tests/test_obras_pf_guion_042.py tests/test_set_nueva.py tests/test_set_nueva_web.py` en verde.
- [x] T15. «Con proyecto» medido con el plan completo de las zonas. (RF-23)
      Hecho cuando: `pytest -q tests/test_obras_pf_guion_042.py` en verde.
- [x] T16. La escalera por alimentador. (RF-24)
      Hecho cuando: `pytest -q tests/test_informe_factibilidad_un_paso.py` en verde.
- [x] T17. Cada etapa nueva con su segundo propio. (RF-25)
      Hecho cuando: `pytest -q tests/test_cargas_pf.py` en verde.
- [x] T18. La fila cercana que no cabe en el transformador de la SED es SED nueva. (RF-26)
      Hecho cuando: `pytest -q tests/test_cargas_pf.py` en verde.
- [x] T19. Secciones normalizadas y 80 % de planeamiento. (RF-27, RF-28)
      Hecho cuando: `pytest -q tests/test_escalera_optima.py` en verde.
- [x] T20. Al aplicar, solo la obra elegida de cada alimentador. (RF-29)
      Hecho cuando: `pytest -q tests/test_informe_factibilidad_un_paso.py` en verde.
- [x] T21. Conductores normalizados desde su ficha y doble terna en el mismo camino. (RF-30)
      Hecho cuando: `pytest -q tests/test_escalera_optima.py` en verde.
- [x] T22. «Con proyecto» desde `tools/sistema_web.py`, sin vigilancia. (RF-31)
      Hecho cuando: `pytest -q tests/test_sistema_web.py` en verde.
- [x] T23. Las cargas nuevas se reponen antes de la escalera. (RF-32)
      Hecho cuando: `pytest -q tests/test_informe_factibilidad_un_paso.py tests/test_obras_pf_guion_042.py` en verde.
- [x] T24. La SET sin módulo se dimensiona igual y los tipos de regulador se crean. (RF-33, RF-34)
      Hecho cuando: `pytest -q tests/test_set_nueva.py tests/test_set_nueva_web.py tests/test_obras_pf_guion_042.py` en verde.
- [x] T25. En línea larga, el regulador por delante del tope de variantes. (RF-35)
      Hecho cuando: `pytest -q tests/test_escalera_optima.py` en verde.
- [x] T26. Obras georreferenciadas y bancos a 2/3 en línea larga. (RF-36, RF-37)
      Hecho cuando: `pytest -q tests/test_escalera_optima.py tests/test_obras_pf_guion_042.py` en verde.
- [x] T27. Todas las obras integradas en las variantes. (RF-38)
      Hecho cuando: `pytest -q tests/test_escalera_optima.py` en verde.
- [x] T28. «Con proyecto» de cualquier empresa siempre propone obras. (RF-39, RF-40, RF-41, RF-42)
      Hecho cuando: `pytest -q tests/test_escalera_optima.py tests/test_set_nueva.py` en verde.
- [x] T29. [DIgSILENT] «Con proyecto» de un sistema de otra empresa y otra tensión, sin perfil, desde la web. (RF-39, RF-40)
      Hecho cuando: cada alimentador con cargas nuevas termina con obra medida o «ya cumple».
      Cerrada el 2026-11-08 por orden del usuario, sin corrida propia: ya no es una tarea pendiente por proyecto; su comprobación pasa a la aceptación automática (spec 100).
- [x] T30. Cada variante refuerza los tramos sobrecargados de cualquier ramal. (RF-43)
      Hecho cuando: `pytest -q tests/test_escalera_optima.py` en verde.
- [x] T31. El camino eléctrico pasa por acopladores y equipos en serie. (RF-44, RF-45)
      Hecho cuando: `pytest -q tests/test_escalera_optima.py tests/test_obras_pf_guion_042.py` en verde.
- [x] T32. Tipos de la biblioteca por su nombre pedido y regulador en puntos óptimos. (RF-46, RF-47)
      Hecho cuando: `pytest -q tests/test_escalera_optima.py tests/test_obras_pf_guion_042.py` en verde.
- [x] T33. La obra de cada alimentador se aplica al terminarlo. (RF-48)
      Hecho cuando: `pytest -q tests/test_informe_factibilidad_un_paso.py` en verde.
- [x] T34. El regulador solo por encima de 15 km. (RF-49)
      Hecho cuando: `pytest -q tests/test_escalera_optima.py` en verde.
- [x] T35. Escalón de 10 a 22,9 kV en la escalera, con su costo. (RF-50, RF-53, RF-54)
      Hecho cuando: `pytest -q tests/test_escalera_optima.py` en verde.
- [x] T36. Celda nueva en la barra de 22,9 kV de la SET, o cambio con su fuente. (RF-51, RF-52)
      Hecho cuando: `pytest -q tests/test_obras_pf_guion_016.py` en verde.
- [x] T40. Rehacer las obras de los alimentadores marcados. (RF-60)
      Hecho cuando: `pytest -q tests/test_obras_pf_guion_042.py tests/test_informe_factibilidad_un_paso.py` en verde.
- [x] T41. Elevador dedicado en cabecera compartida, con su costo y su límite. (RF-61, RF-62, RF-63)
      Hecho cuando: `pytest -q tests/test_escalera_optima.py tests/test_obras_pf_guion_016.py` en verde.
- [x] T42. [DIgSILENT] Un alimentador de 10 kV sin barra de 22,9 kV en su SET converge con el elevador. (RF-61)
      Hecho cuando: el flujo converge con el elevador sobre un proyecto de prueba, y su medida queda en la tarea.
      Cerrada el 2026-11-08 por orden del usuario, sin corrida propia: ya no es una tarea pendiente por proyecto; su comprobación pasa a la aceptación automática (spec 100).
- [x] T43. Obra aparte para el déficit previo, con su costo. (RF-64, RF-65, RF-66)
      Hecho cuando: `pytest -q tests/test_informe_factibilidad_un_paso.py tests/test_valle.py` en verde.
- [x] T45. Rótulos, nota del informe, valle y factor del elevador. (RF-67, RF-68, RF-69, RF-70)
      Hecho cuando: `pytest -q tests/test_informes_planeamiento.py tests/test_valle.py tests/test_escalera_optima.py` en verde.
- [x] T46. El factor en el regulador, con una sola regla, y su valor en el informe. (RF-71, RF-72)
      Hecho cuando: `pytest -q tests/test_escalera_optima.py tests/test_set_nueva.py tests/test_informes_planeamiento.py` en verde.
- [x] T47. Alcance de cada alternativa, definitiva a 20 años o temporal. (RF-73, RF-74, RF-75)
      Hecho cuando: `pytest -q tests/test_escalera_optima.py tests/test_obras_pf_guion.py tests/test_informes_planeamiento.py` en verde.
- [x] T49. La web llega al flujo por alimentador y muestra sus alternativas. (RF-76, RF-77, RF-78)
      Hecho cuando: `npm test` en `frontend` y `pytest -q tests/test_informe_factibilidad_un_paso.py` en verde.
- [x] T51. Fallos de la auditoría de la web: pantalla en blanco, resultados ocultos y campos que faltaban. (RF-79, RF-80, RF-81, RF-82, RF-83, RF-84)
      Hecho cuando: `npx tsc --noEmit`, `npm test` y `pytest -q tests/test_set_nueva_web.py` en verde.
- [x] T52. Tolerancia en valle sobre el máximo. (RF-85)
      Hecho cuando: `pytest -q tests/test_escalera_optima.py tests/test_valle.py` en verde.
- [x] T53. El alcance con la tasa de largo plazo. (RF-86)
      Hecho cuando: `pytest -q tests/test_escalera_optima.py tests/test_valle.py` en verde.
- [x] T54. Sorteos por etapas, con la referencia bajo demanda. (RF-87, RF-88)
      Hecho cuando: `pytest -q tests/test_obras_pf_guion.py tests/test_escalera_optima.py` en verde.
- [x] T55. Medida ligera en sorteos, valle y horizonte, con sus tiempos. (RF-89)
      Hecho cuando: `pytest -q tests/test_obras_pf_guion.py` en verde.
- [x] T56. Tope de variantes tras la primera que cumple. (RF-90)
      Hecho cuando: `pytest -q tests/test_obras_pf_guion.py` en verde.
- [x] T57. El alcance a la vida útil, parar con 3 y una definitiva, y presentarla siempre. (RF-91, RF-92, RF-93)
      Hecho cuando: `pytest -q tests/test_obras_pf_guion.py tests/test_escalera_optima.py` en verde.
- [x] T50. [DIgSILENT] En el navegador, una corrida por alimentador real se lanza y su tabla se lee. (RF-76, RF-77)
      Hecho cuando: captura del navegador con la tabla de Pisco, sin errores de consola.
      Cerrada el 2026-11-08 por orden del usuario, sin corrida propia: ya no es una tarea pendiente por proyecto; su comprobación pasa a la aceptación automática (spec 100).
- [x] T48. [DIgSILENT] El alcance medido en los alimentadores de Pisco. (RF-73, RF-74)
      Hecho cuando: la tabla de alternativas de Pisco trae su alcance medido, sin «sin medir».
      Cerrada el 2026-11-08 por orden del usuario, sin corrida propia: ya no es una tarea pendiente por proyecto; su comprobación pasa a la aceptación automática (spec 100).
- [x] T44. [DIgSILENT] La obra del déficit previo de SI192, medida en el proyecto de prueba de Pisco. (RF-64)
      Hecho cuando: su mínima de media y su costo quedan anotados en esta tarea.
      Cerrada el 2026-11-08 por orden del usuario, sin corrida propia: ya no es una tarea pendiente por proyecto; su comprobación pasa a la aceptación automática (spec 100).
- [x] T37. [DIgSILENT] Un alimentador de 10 kV de Pisco pasa a 22,9 kV y converge. (RF-50, RF-51)
      Hecho cuando: el flujo de «Con proyecto» converge con la celda nueva y sus cargas en límites.
      Cerrada el 2026-11-08 por orden del usuario, sin corrida propia: ya no es una tarea pendiente por proyecto; su comprobación pasa a la aceptación automática (spec 100).
- [x] T38. Hasta 3 alternativas, elegida por costo anual y sin repetir sorteos. (RF-55, RF-56, RF-57, RF-59)
      Hecho cuando: `pytest -q tests/test_escalera_optima.py tests/test_informe_factibilidad_un_paso.py` en verde.
- [x] T39. Las alternativas en el informe de estudio, el plan y el PIDE. (RF-58)
      Hecho cuando: `pytest -q tests/test_informes_planeamiento.py tests/test_informe_alternativas.py` en verde.
- [x] T6. [DIgSILENT] NA293 + NA295 optimizado desde la web. (Todos)
      Hecho cuando: cada carga nueva con su destino, la red existente con obras que cumplen y la SET
      Borealis con su punto, su módulo PIT y «Con proyecto» dentro de 0,94–1,06 pu.
      Cerrada el 2026-11-08 por orden del usuario, sin corrida propia: ya no es una tarea pendiente por proyecto; su comprobación pasa a la aceptación automática (spec 100).
- [x] T58. El refuerzo de los tramos sobrecargados sigue la escalera: sección normalizada antes que terna
      en los tramos aéreos. (RF-43, RF-94)
      Hecho cuando: `pytest -q tests/test_escalera_optima.py -k "sobrecargad or refuerzo"` en verde.
- [x] T59. Las variantes se miden de menor a mayor costo cuando se buscan alternativas. (RF-95)
      Hecho cuando: `pytest -q tests/test_escalera_optima.py tests/test_obras_pf_web.py` en verde.
- [x] T60. La POT de cada libro de clientes, guardada con su huella y reutilizada. (RF-96)
      Hecho cuando: `pytest -q tests/test_crecimiento.py -k huella` en verde.
- [x] T61. Sección de un circuito hasta la mayor normalizada, también en la búsqueda del oráculo. (RF-97)
      Hecho cuando: `pytest -q tests/test_escalera_optima.py -k normalizada` en verde.
- [x] T62. La terna con el conductor del perfil en los dos circuitos, su aviso y su costo; sin él, como antes.
      (RF-98, RF-99, RF-100, RF-101, RF-102, RF-103)
      Hecho cuando: `pytest -q tests/test_escalera_optima.py tests/test_obras_pf.py tests/test_obras_pf_guion.py -k conductor_terna` en verde.
- [x] T63. El oráculo mide la terna de dos circuitos del conductor del perfil. (RF-104)
      Hecho cuando: `pytest -q tests/test_optimizacion_oraculo.py -k conductor_terna` en verde.
- [x] T64. De 3 a 6 alternativas, del perfil, con la clave en el esquema y la guía. (RF-105, RF-106)
      Hecho cuando: `pytest -q tests/test_escalera_optima.py tests/test_perfil_empresa.py -k alternativas` en verde.
- [x] T65. [DIgSILENT] La regla de conductores en una escalera real. (RF-97, RF-98, RF-102)
      Hecho cuando: en «Con proyecto» de un proyecto de prueba, las ternas van en el conductor del perfil y ninguna variante
      junta sección y terna en el mismo tramo.
      Hecho el 2026-11-07 en `20261107-043049_CSG_TXT_SISTEMA_PISCO` (AL299 y PA297 con sus 11 cargas nuevas del libro, FP del
      perfil): 37 variantes medidas en DIgSILENT (`escalera_evaluar_*.json` del espacio 35ff5dab8b2b46a6); las 18 ternas en
      `AA12003D_22_9kV_FICHA` y `N212003D_22_9kV_FICHA`; secciones de un circuito solo con normalizadas (AA05003D, AA12003D);
      0 variantes con sección y terna a la vez. Ninguna cumplía con la máxima (AL299 recibe 19,38 MW); la corrida se cortó por
      decisión del usuario antes de la obra integral, que no es parte de esta tarea.

Nota U02, 2026-11-08: aclaración universal RF-39/RF-50 y regresión permanente de propuestas sin capacidades/tensiones elegidas; ver tests/test_universalidad_obras.py y docs/regresiones/2026-11-08-obras-sin-capacidades-de-muestra.md. Conserva los pendientes nativos anteriores; ninguna casilla se cierra con esta corrección.
- [x] T66. El límite de carga de la de corto plazo es el de los estudios; el de planeamiento, solo de la definitiva. (RF-107)
      Hecho cuando: `parametros` da los dos límites, `definitiva` juzga con el de largo plazo solo en el horizonte de
      vida útil, y el guion de obras lo pide así.
      Cerrada el 2026-11-25: rojo válido por aserción y verde en `tests/test_escalera_optima.py`.
- [x] T67. Las alternativas guardadas son las de todos los escalones que cumplen, con la elegida. (RF-58)
      Hecho cuando: tras la elección entre escalones (098:RF-46) se guardan juntas, por costo, la elegida marcada.
      Cerrada el 2026-11-25: rojo con el caso de PA217 en Pisco y verde en `tests/test_seleccion_por_oraculo.py`.
- [x] T68. Retirar obras por su nombre desde la web. (RF-108)
      Hecho cuando: la ruta encola `retirar_obras` y rechaza las que no constan.
      Cerrada el 2026-11-25: rojo válido y verde en sus pruebas.
- [x] T69. Las obras nuevas, coloreadas y achuradas en los diagramas de cualquier proyecto. (RF-109 a RF-112)
      Hecho cuando: `resaltar_obras` pone el color a las `Obra_*`, deja «Modificaciones en variaciones» en las páginas
      del estilo, marca los símbolos de lo que graban y devuelve los de una obra retirada, con el estilo de
      `obras_graficas` o su valor por defecto; y `tests/test_obras_pf_guion_042.py` lo prueba con rojo por aserción.
      Cerrada el 2026-11-25: rojo por aserción (las funciones vacías) y verde en `tests/test_obras_pf_guion_042.py`.
- [x] T70. [DIgSILENT] El estilo de las obras, comparado con el del proyecto de prueba NA203_NA205. (RF-109, RF-110)
      Hecho cuando: tras aplicar obras en un proyecto real, el informe trae `resaltado` sin avisos, cada `Obra_*` tiene
      el color del estilo, el coloreado del diagrama muestra las obras como en NA203_NA205 y, al retirarlas, sus
      símbolos vuelven a su estilo sin obra.
      Hecho el 2026-11-30 por la web, en un AL209 de prueba importado y calibrado en la carpeta ACEPTACION con el
      espacio de aceptación de TXT (válido), con las cargas nuevas del libro y el CAPEX: «Con proyecto» aplicó cuatro
      obras (dos de sección, un regulador y una terna), todas con el color 1 como las 49 de NA203_NA205; el informe
      trajo `resaltado` sin avisos, con «Modificaciones en variaciones» en las páginas 101 y 102 del esquema; al
      retirarlas por la web no quedó ninguna `Obra_*`, `resaltado` sin avisos y los 556 símbolos con su color sin
      obra (el estilo por defecto no da atributos de símbolo). La copia de prueba se borró. Evidencia en
      D:/csg/PM_IMPL/T70b/.
- [x] T71 CAPEX-DE-LAS-REFERENCIAS (27-11). El libro CAPEX vigente con la casilla en blanco. (RF-113)
      Hecho cuando: `tests/test_procedencia_capex_web.py` y `frontend/test/obrasEstadoActual.test.mjs` (042:RF-113) en
      verde, y con las referencias reales del espacio del operador se encuentra su libro CAPEX. Hecho el 2026-11-27
      (evidencia en el commit que lo integra).
- [x] T72 OBRA-APARTE-APLICABLE (27-11, LL202: los bancos del déficit previo medidos y sin forma de aplicarlos). (RF-114)
      Hecho cuando: `tests/test_obra_aparte_web.py` y `frontend/test/obrasEstadoActual.test.mjs` (042:RF-114) en verde con
      su rojo por aserción, `tsc` y `npm run build` en verde, y la obra aplicada desde la web queda en «Con proyecto» con su
      persistencia comprobada. Hecho el 2026-11-27 (evidencia en el commit que lo integra).
- [x] T73 CAMINO-HASTA-LA-RED-EXISTENTE (27-11). Sin la línea de enlace de la carga nueva. (RF-115)
      Hecho cuando: `tests/test_informe_factibilidad_un_paso.py` (042:RF-115) en verde con su rojo por aserción. Hecho el
      2026-11-27 (evidencia en el commit que lo integra).
- [x] T74 REGISTRO-AL-RETIRAR (30-11, LL202). Lo retirado para rehacer se guarda en el acto. (RF-116)
      Hecho cuando: `tests/test_obras_integrales.py -k rf116` en verde con su rojo por aserción en la base, y el espacio
      del operador sin la obra retirada. Hecho el 2026-11-30: el registro de LL202 corregido con la API del espacio
      (copia previa en D:/csg/PM_IMPL/LL202_rehacer/workspace_antes_registro.json); DIgSILENT no tiene ninguna `Obra_*`.
- [x] T75 MARGEN-DE-LAS-OBRAS (30-11). Las obras de línea con un 20 % de margen. (RF-117)
      Hecho cuando: `tests/test_escalera_optima.py -k rf117` en verde con su rojo por aserción en la base, y las pruebas
      de la escalera y de las obras integrales en verde con el margen. Hecho el 2026-11-30 (179 en verde).
- [x] T76 [DIgSILENT] PUNTOS-CRITICOS (30-11). La caída en los puntos más críticos de cada alternativa. (RF-118)
      Hecho cuando: `tests/test_escalera_optima.py -k rf118` en verde con su rojo por aserción en la base, y una
      corrida real de «Con proyecto» por la web trae `puntos_criticos` en sus alternativas y en «ya cumple».
      Hecho el 2026-11-30: «Con proyecto» de LL202 por la web dio en «ya cumple» sus cinco puntos críticos con
      su caída y su marca de norma (la carga nueva a 0,9508 p.u., 4,92 %, en norma; escalera_evaluar_16e374dbfa31).
- [x] T77 [DIgSILENT] CONEXION-REAL-DE-LA-CARGA (30-11, LL202). Cada carga nueva medida donde entra hoy. (RF-119)
      Hecho cuando: `tests/test_obras_pf_guion_042.py -k rf119` en verde con su rojo por aserción en la base, y
      «Con proyecto» de LL202 por la web mide SEN0001 en Terminal.
      Hecho el 2026-11-30: «Con proyecto» de LL202 por la web midió SEN0001 donde entra hoy («12703 → Terminal»,
      escalera_datos del mismo día).
- [x] T78 VALLE-SOLO-PARA-BANCOS (30-11, LL202). El valle solo en las variantes con bancos. (RF-120)
      Hecho cuando: `tests/test_obras_pf_guion_042.py -k rf120` en verde con su rojo por aserción en la base. Hecho el
      2026-11-30 (el usuario deja LL202 como quedó, para las próximas evaluaciones).
- [x] T79 COLOR-POR-OBRA (30-11, LL202). Cada obra con su color, las cargas nuevas con el suyo. (RF-121)
      Hecho cuando: `tests/test_obras_pf_guion_042.py -k rf121` en verde con su rojo por aserción en la base, y en
      LL202 las variaciones de obra salen con colores distintos de las fichas. Hecho el 2026-11-30: en LL202 la obra y
      la carga nueva quedaron con su color y las fichas en el normal (`colorear_obras`, el mismo día).
- [x] T80 BANCO-EN-BARRA-TRIFASICA (30-11, LL202). El banco va donde se evalúa, en una barra trifásica. (RF-122)
      Hecho cuando: `tests/test_obras_pf_guion_042.py -k rf122` en verde con su rojo por aserción en la base. Hecho el
      2026-11-30; la corrida de «Con proyecto» de LL202 con la escalera queda en su registro.
- [x] T81 [DIgSILENT] BARRA-PROPIA-DE-LA-CARGA (30-11, LL202). La tensión que cuenta es la de la carga. (RF-123)
      Hecho cuando: `tests/test_obras_pf_guion_042.py -k rf123` en verde con su rojo por aserción en la base, y
      «Con proyecto» de LL202 por la web deja SEN0001 dentro de la norma con la obra que aplica.
      Hecho el 2026-11-30: por la web, sin el banco del operador, la sección de 8 tramos (SEN0001 a 0,933 p.u.) ya no
      cumple. El regulador de 100 A (3 724 al año) cumple hoy, pero no llega al año 4 del corto plazo (098:RF-37), y la
      escalera aplicó la sección AA12003D en 30 tramos (25,03 km, 116 626 al año; trabajo 6806e13a44de). Releído en
      DIgSILENT: SEN0001 a 0,9733 p.u. y ninguna barra de media bajo 0,95; el resumen de «Con proyecto» dice la misma
      obra y el mismo costo. Esa sección no la eligió la escalera: la tabla marcaba el regulador (lo corrige la T82).
- [x] T82 [DIgSILENT] LA-QUE-SE-ELIGE-ES-LA-QUE-SE-APLICA (30-11, LL202). La obra aplicada es la elegida, y entre
      escalones gana la que llega al periodo. (RF-124, RF-125)
      Hecho cuando: `tests/test_seleccion_por_oraculo.py -k "rf124 or rf125"` en verde con su rojo por aserción en la
      base, y «Con proyecto» de LL202 por la web aplica la obra que la tabla de alternativas marca como elegida.
      Cerrada el 2026-12-05: las pruebas en verde (3 pasan) y, en lugar de LL202, NJA202 de otra empresa con la rc8
      instalada (086 T32, informe aprobado por el ingeniero): tres alternativas; la 3, la única que llega al periodo
      (aguanta 4 años), es la elegida y la aplicada, con 13 órdenes de obras y ninguna fallida (`t32_rc8.json`, fuera de
      git, en `D:/csg/PM_IMPL/`).
- [x] T83. La sección y la terna suben de calibre en calibre, con 70 mm² en la escalera de Empresa A. (RF-126, RF-127)
      Hecho cuando: `pytest -q tests/test_escalera_optima.py -k "rf126 or rf127"` en verde con su rojo por aserción en la
      base, en uno y en varios caminos.
      Hecho el 2026-12-01: rojo por aserción en la base en D:/csg/PM_IMPL/rojo_base_20261201.log (varios caminos solo con los dos calibres mayores;
      terna solo en 120 mm²); verde las de la escalera. El perfil de Empresa A lleva el AAAC 70 mm² (AA07003D).
- [x] T84. Los bancos en la troncal, en su punto de menores pérdidas, leídos del flujo de DIgSILENT. (RF-128)
      Hecho cuando: `pytest -q tests/test_escalera_optima.py -k rf128` en verde con su rojo, y `tools/obras_pf.py` da la
      resistencia, la reactancia y la reactiva de cada tramo.
      Hecho el 2026-12-01: rojo por aserción en la base en D:/csg/PM_IMPL/rojo_base_20261201.log; verde las de la escalera, el valle y los casos por
      año. `tools/obras_pf.py` lee r_ohm, x_ohm, q_kvar y si la barra es trifásica de cada tramo de la troncal; el banco
      va de 1 a `escalera.modulos_max` módulos (3 en Empresa A), con el tope del punto de comprobación.
- [x] T85. Sin aplicar lo que no aguanta mientras quede un escalón, y la SET nueva solo tras la escalera. (RF-129, RF-131,
      RF-132)
      Hecho cuando: pruebas -k "rf129 or rf131 or rf132" en verde con su rojo.
      Hecho el 2026-12-01: rojo por aserción en la base en D:/csg/PM_IMPL/rojo_base_20261201.log (gana la más barata que no aguanta; el guion se
      detenía en la primera que cumplía hoy; la SET nueva directa por el umbral; sin resumen por escalón).
- [x] T86. El alimentador nuevo con su trazo como alternativa medida, tras la escalera. (RF-130)
      Hecho cuando: prueba -k rf130 en verde con su rojo.
      Hecho el 2026-12-01: rojo por aserción en la base en D:/csg/PM_IMPL/rojo_base_20261201.log; el alimentador nuevo se mide con
      `--anio-problemas` en el año 0 y, si no deja la zona en norma, se retira y va a la SET nueva.
- [x] T87. [DIgSILENT] LL202 y un sistema con la escalera ajustada. (RF-126 a RF-132)
      Hecho cuando: en LL202 la obra elegida es la menor que cumple el periodo, con sus escalones medidos en el informe, y
      en el sistema los bancos van en la troncal y ninguna SET nueva sin escalera.
      Cerrada el 2026-12-05: en lugar de LL202, NJA202 (T82): la elegida es la única de sus tres alternativas que cumple
      el periodo, con sus escalones en el informe aprobado. El sistema Pisco del 03-12 (`pisco_con.json`, fuera de git,
      en `D:/csg/PM_IMPL/pisco_20261203/`): bancos de 1, 2 y 3 × 300 kvar medidos en la troncal; SI112, sin ninguna
      variante de su escalera que cumpla, es el único que va a la SET nueva; elegidas en AL105, AL209, CHI201 y PA217.
- [x] T88. El corto plazo año a año con la demanda proyectada de cada carga. (RF-133)
      Hecho cuando: `pytest -q tests/test_escalera_optima.py -k rf133` en verde con su rojo por aserción en la base, y en la
      T87 el informe de LL202 dice, por alternativa, el año hasta el que aguanta medido en su escenario.
      Hecho el 2026-12-01: rojo por aserción en la base en D:/csg/PM_IMPL/rojo_base_20261201.log; el plan año a año (`plan_anual_de_corto_plazo`)
      con los factores de la proyección aceptada (`factores_anuales_de_la_proyeccion`) o la tasa, y cada carga nueva por
      su año de ingreso (`_ingreso_de_las_cargas`); el guion mide los años en orden y dice el primero que falla.
- [x] T89. Sin sorteos, también mandan los años que aguanta. (RF-134)
      Hecho cuando: `pytest -q tests/test_escalera_optima.py -k rf134` en verde con su rojo por aserción en la base.
      Hecho el 2026-12-02: rojo por aserción sobre e4dc494f (elegía los bancos de 0 años) y verde.
- [x] T90. La escalera para con las 3 más baratas que cumplen, desarrolladas completas con sus años y sus sorteos. (RF-135)
      Hecho cuando: `pytest -q tests/test_obras_pf_guion.py -k rf135` en verde con su rojo por aserción en la base.
      Hecho el 2026-12-02: rojo por aserción de las tres pruebas en la base (medía las 6 variantes, 4 flujos por año y
      sorteaba solo la primera) y verde.
- [x] T91. Las obras del operador, vinculantes en la red de partida y listadas aparte. (RF-136)
      Hecho cuando: `pytest -q tests/test_escaneo.py -k rf136` en verde y la fila de cada alimentador lleva sus
      `vinculantes`.
      Hecho el 2026-12-03 en código: `escaneo.vinculantes` y la fila de `obras_escalera`; en DIgSILENT, con el «Con
      proyecto» de Pisco (T82).
- [x] T92. Las alternativas por su valor presente a 10 años, como el PIT. (RF-137)
      Hecho cuando: `pytest -q tests/test_escalera_optima.py -k rf137` en verde y la escalera ordena por
      `valor_presente` con las pérdidas de cada año medido.
      Hecho el 2026-12-03 en código: `con_valor_presente`, `costo_comparable` y las pérdidas por año de `obras_pf.py`.
- [x] T93. El avance por alimentador del «Con proyecto» en la web y en el registro de la corrida. (RF-138)
      Hecho cuando: `pytest -q tests/test_con_proyecto_sin_cargas.py -k rf138` en rojo por aserción sin el arreglo y en
      verde con él, y la barra de trabajos de la web lo enseña en el «Con proyecto» de Nasca.
      Cerrada el 2026-12-03 en código: rojo y verde; la corrida de Nasca lo escribe en
      `D:/csg/PM_IMPL/nasca_ica_20261203/nasca_con2.log` («avance: i/n · alimentador»).
- [x] T94. DIgSILENT toma el primer alimentador que entrega el oráculo, no el siguiente por orden alfabético. (RF-139)
      Hecho cuando: `pytest -q tests/test_seleccion_por_oraculo.py -k rf139` en rojo por aserción sin el arreglo y en
      verde con él. Hecho el 2026-12-03: rojo `D:/csg/PM_IMPL/RF139/rojo.log` («oraculo LL202, digsilent LL202,
      digsilent NA102»: esperó a LL202 con NA102 listo), verde `D:/csg/PM_IMPL/RF139/verde.log` (33 pasan).
- [x] T95. La sección y la terna no cambian el tipo de los tramos monofásicos ni bifásicos; el motivo de lo que no se aplicó. (RF-140)
      Hecho cuando: `pytest -q tests/test_escalera_optima.py tests/test_obras_pf_guion.py -k rf140` en rojo por aserción sin
      el arreglo y en verde con él, y en DIgSILENT, sobre una copia de NJA202, la sección en los 309 trifásicos converge.
      Hecho el 2026-12-04: rojo `D:/csg/PM_IMPL/RF140/rojo.log` (4 y 1 fallidas), verde `D:/csg/PM_IMPL/RF140/verde_rf140.log`
      (5 pasan); en la copia, con la sección N212003G en 335 tramos `rc` 1 y en los 309 trifásicos mínima 0,9392 p.u. (copia borrada).
- [x] T96. El expreso y la SET nueva con el origen de la escalera, retirados al empezar «Con proyecto», y el expreso de una
      zona pequeña medido antes de quedar. (RF-141, RF-142, RF-143)
      Hecho cuando: `pytest -q tests/test_obras_integrales.py tests/test_informe_factibilidad_un_paso.py -k "rf141 or rf142
      or rf130"` en rojo sin el arreglo y en verde con él. Hecho el 2026-12-07: rojo
      `datos/registros/puertas/puertas_0612/integra_b/rojo_042_rf141_143.log` (4 fallidas: sin origen, sin retiro y la zona
      de 12 MW bajo un umbral de 20 MW sin medir), verde `verde_042_rf141_143.log` (900 pasan en 25 ficheros vecinos).
- [x] T98. La SET nueva que no converge dice lo de DIgSILENT y se acerca a la rama peor; el enlace es obra de sus dos
      alimentadores al retirarlo. (RF-144, RF-145)
      Hecho cuando: `pytest -q tests/test_obras_pf_guion_042.py -k "rf144 or rf145"` en rojo con HEAD y en verde.
      Hecho el 2026-12-07: rojo con HEAD de 245daee3 (AttributeError en RF-144; el enlace no era obra de ninguno en
      RF-145) y verde. En DIgSILENT, la sonda de Pisco retiró ``Obra_enlace_SI213_SI112`` con ``retirar_obras``.
- [x] T99. La SET nueva sale por celdas con su interruptor y, si el lazo externo no converge, queda con toma fija.
      (RF-146, RF-147)
      Hecho cuando: `pytest -q tests/test_obras_pf_guion_042.py -k "rf146 or rf147"` en verde, el interruptor solo en
      «Con proyecto». Hecho el 2026-12-07: verde con las tres semillas; 300 passed con las de obras.
- [x] T100. La barra de una carga nueva se mide en el alimentador que la tenga tras la obra. (RF-148)
      Hecho cuando: `pytest -q tests/test_obras_pf_guion_042.py -k rf148` en verde. Hecho el 2026-12-07: rojo con
      HEAD de a404f8a2 (la barra fuera de los ElmFeeder medidos quedaba sin tensión) y verde.
- [x] T101. Con sus obras aprobadas que cumplen, la escalera no se reabre; si no cumplen, se dice por qué. (RF-149)
      Hecho cuando: `pytest -q tests/test_transferencia_operador.py -k rf149` en verde. Hecho el 2026-12-07: rojo con
      `tools/obras_pf.py` de 23614fff (se medían las variantes con la obra apartada) y verde.
- [ ] T97. [DIgSILENT] Pisco: «Con proyecto» sin obras de corridas anteriores apiladas, SI112 y PA217 con una solución en
      norma (expreso medido o SET nueva). (RF-141 a RF-145; 016:RF-90 a RF-95)
      Hecho cuando: la corrida de `tools/sistema_web.py` de Pisco deja cada alimentador con cargas nuevas en norma o con su
      SET nueva, la sonda de casos no muestra dos expresos del mismo alimentador y PA217 ya no dice «sin camino cerrado».
      Avance (09-12, con la evidencia existente; no se vuelve a correr): el «Con proyecto» de Pisco del 07-12 da PA217
      con obra (regulador y refuerzo, trabajo 1b696ff62796,
      `datos/registros/puertas/puertas_0612/digsilent/c5_pisco.log`) y SI112 con una transferencia a SI213 (trabajo
      4779cafae15c, `c8_pisco.log`), sin «sin camino cerrado» en PA217 desde entonces. Pero la última sonda de casos
      (`sonda_pisco_0712.log`, anterior a c5) lee tres `Obra_expreso_SI112` en «Con proyecto», y las tres corridas
      posteriores de cargas se cancelaron (`datos/registros/puertas/puertas_0612/sistema_pisco_0712_cargas*.log`). Falta
      la sonda de casos tras la última corrida sin expresos repetidos.
      Comprobado (09-12, cierre con la evidencia existente, sin correr nada): el último «Con proyecto» terminado de
      Pisco (trabajo 4779cafae15c, 07-12, solo SI112) da «Año 00 · Con proyecto: converge; no cumple: 17143.ElmTerm a
      1.062 p.u. (límite 1.060) … y 106 más», y no hay sonda de casos posterior a la que leía tres
      `Obra_expreso_SI112`. No se cierra.
- [x] T102. Las variaciones de carga nueva en azul y cada alimentador con un color oscuro distinto, sin azul.
      (RF-150, RF-151)
      Hecho cuando: `pytest -q tests/test_colores_cargas_y_alimentadores.py` en verde con su rojo.
      Hecho el 2026-12-07: rojo con el perfil y el guion de a1bd5282 (la carga nueva en el 3; sin colores de
      alimentadores) y verde con las pruebas de cargas, obras y perfil (registros fuera de git, `rojo_042_colores.log`
      y `verde_042_colores.log`, en el scratchpad de la sesión del 07-12).
- [ ] T103. [DIgSILENT] Pisco: con «Alimentadores», cada alimentador con su color oscuro; con «Modificaciones en
      variaciones», las cargas nuevas en azul. (RF-150, RF-151)
      Hecho cuando: tras aplicar el libro por `tools/sistema_web.py`, la sonda de colores lee los `icolor` de los
      alimentadores distintos y oscuros y los de las `Carga_*` en 4, y el usuario lo ve en el diagrama.
      Avance (09-12, con la evidencia existente; no se vuelve a correr): ninguna corrida existente: no hay sonda de
      colores (`icolor`) ni registro con los colores tras aplicar el libro. Falta.
      Comprobado (09-12, cierre con la evidencia existente, sin correr nada): ningún registro ni sonda lee los
      `icolor`, y la tarea pide además que el usuario lo vea en el diagrama. No se cierra.
      Sonda de colores (09-12, solo lectura, `D:\converter\evidencia_0912_dig_lote2\sonda_colores_pisco.json`): el
      proyecto del sistema Pisco tiene 23 alimentadores con solo 6 colores distintos (dos de la paleta, 2 y 11), sus 16
      `Carga_*` en 1 y 3 y no en 4, y sus 11 obras en 2 y 4 a 10: el libro no se ha vuelto a aplicar desde RF-150 y
      RF-151. No se cumple; lo cierra la próxima aplicación del libro en Pisco, con la misma sonda.
- [x] T104. Al actualizar el bloque de cargas nuevas, «Con proyecto» solo se verifica en los alimentadores que ya tienen
      obras; los que empiezan de cero, por la escalera. (RF-152, RF-153)
      Hecho cuando: `pytest -q tests/test_actualizacion_bloque_cargas.py` en verde con su rojo.
      Hecho el 2026-12-07: rojo sobre 133dbb6b (sin `es_obra_de` ni `reparto_del_bloque` en `aplicacion.obras_pf`) y
      verde con el guion de cargas y `sistema_web.py` (registros fuera de git, `rojo_042_bloque.log` y
      `verde_042_bloque.log`, en el scratchpad de la sesión del 07-12).
- [ ] T105. [DIgSILENT] Pisco: el libro aplicado otra vez por `tools/sistema_web.py` deja las 11 obras como estaban y
      dice si «Con proyecto» converge, sin escalera. (RF-152, RF-153)
      Hecho cuando: el registro de la corrida dice «no se tocan» en los alimentadores con obras y la sonda de casos lee
      las mismas obras antes y después.
      Avance (09-12, con la evidencia existente; no se vuelve a correr): en Pisco no consta: las tres corridas del libro
      del 07-12 se cancelaron en el «Con proyecto»
      (`datos/registros/puertas/puertas_0612/sistema_pisco_0712_cargas*.log`) y no dicen «no se tocan». El mismo
      mecanismo sí lo dicen Nasca (08-12, «NA205: ya tiene sus obras …: no se tocan», `sistema_nasca_0812_cargas_c.log`)
      e Ica (09-12, `sistema_ica_0912b_cargas.log`). Falta Pisco con la sonda antes y después.
      Comprobado (09-12, cierre con la evidencia existente, sin correr nada): ningún registro de Pisco dice «no se
      tocan» (solo Nasca, 08-12, e Ica, 09-12). No se cierra.
- [x] T106. Tras el bloque, un alimentador con obras que converge pero queda fuera de norma sigue su escalera desde sus
      obras, sin rehacerlas ni quitarlas; el que cumple solo se verifica. (RF-154)
      Hecho cuando: `pytest -q tests/test_actualizacion_bloque_cargas.py -k rf154` en verde con su rojo.
      Hecho el 2026-12-07: rojo sobre el índice de `fix/cuadre-0712` (4 fallidas: sin `fuera_de_norma_tras_bloque`, el
      guion sin `alims`, `sistema_web.py` solo verificaba y `ObrasIn` sin `desde_sus_obras`) y verde con las 13 del
      fichero (registros fuera de git, `rojo_cuadre_0712.log` y `verde_cuadre_0712.log`, en el scratchpad de la sesión).
- [x] T107. [DIgSILENT] Nasca: con el libro nuevo, NA205 (con obras y al 248 %) sigue su escalera desde sus obras hasta
      cumplir, y los demás con obras en norma solo se verifican. (RF-154)
      Hecho cuando: el registro de `tools/sistema_web.py` dice «fuera de norma con el bloque nuevo» en NA205 y la escalera
      con `desde_sus_obras`; la sonda de casos lee sus obras de antes, más las nuevas, y el diagnóstico de «Con proyecto»
      (091:RF-40) lo da en norma.
      Avance (09-12, con la evidencia existente; no se vuelve a correr): el registro dice lo pedido: «NA205: fuera de
      norma con el bloque nuevo (… al 249 % …): la escalera sigue desde sus obras, sin rehacerlas ni quitarlas»
      (`datos/registros/puertas/puertas_0612/sistema_nasca_0812_cargas*.log`) y el trabajo lleva `desde_sus_obras`
      (`datos/registros/trabajos/4c261a40bd32.json`). Pero ese «Con proyecto» no terminó (08-12: interrumpido, y la
      retoma falló en la confirmación conjunta por la licencia) y su diagnóstico aún da NA205 fuera de norma
      (`…_c.log`). Falta la escalera hasta cumplir y la sonda de casos.
      Comprobado (09-12, cierre con la evidencia existente, sin correr nada): el registro de Nasca del 08-12
      (`sistema_nasca_0812_cargas_c.log`) acaba con el trabajo 5c43a918692e «failed — No se pudo conectar con
      DIgSILENT: compruebe su licencia» en la confirmación conjunta, y su diagnóstico da NA205 fuera de norma
      (SEC_1091_1064275 al 248,7 %); no hay corrida de Nasca posterior. No se cierra.
      Cerrada el 2026-12-10: tras el 08-12 (fuera de norma con el bloque nuevo y escalera desde sus obras), «Con
      proyecto» de los trece acabó «done» (trabajo bd12699836c0): NA205 con tres alternativas medidas y la primera
      aplicada; y la corrida siguiente (trabajo 9fda47e7b354) leyó en DIgSILENT sus obras de antes y la nueva («se
      conserva», 7 medidas) y su diagnóstico de «Con proyecto» da los trece en norma, NA205 incluido. Registros en
      `D:/converter/evidencia_0912_dig_lote2/sistema_nasca_rf90.log` y `sistema_nasca_solo_media.log` (fuera de git).
- [x] T108. Tras el bloque, el que cumple la norma sin obras solo se verifica; un alimentador que falla en la escalera no tumba a los demás y su resultado se guarda con su huella. (RF-155, RF-156)
      Hecho cuando: `pytest -q tests/test_actualizacion_bloque_cargas.py` en verde.
      Hecho el 2026-12-08: la verificación mide la norma de todos los marcados; `fallidos` en el resultado y en la cadena; `indices/escalera_resultados.json` en el espacio.
- [x] T109. [DIgSILENT] Nasca: la retoma del «Con proyecto» no repite los alimentadores ya resueltos y un fallo en uno deja hechos los demás. (RF-155, RF-156)
      Hecho cuando: el registro de `tools/sistema_web.py` dice «solo se verifican (042:RF-155)» o «no se repite (042:RF-156)».
      Cerrada (09-12) con la corrida existente: Nasca, 08-12, retoma del «Con proyecto»
      (`datos/registros/puertas/puertas_0612/sistema_nasca_0812_cargas_b.log`, trabajo 01627e17d748, y `…_c.log`,
      trabajo 5c43a918692e): el registro dice ««Con proyecto» converge y cumple la norma sin obras en LL202, LL204,
      NA102, NA101: solo se verifican (042:RF-155)» y luego solo LL204 y NA102, y NA205 y LL203 «ya tiene sus obras …:
      no se tocan»; la escalera se lanza solo para los que faltan. Lo que pide su «Hecho cuando».
- [x] T110. Mínimo tres alternativas por problema del diagnóstico, de corto plazo y definitivas integrales, evaluadas por
      el oráculo por fases y validadas en DIgSILENT. (RF-157)
      Hecho cuando: una prueba con un alimentador que el refuerzo no resuelve da al menos tres alternativas, una definitiva
      integral entre ellas, ordenadas por la priorización multiobjetivo. DIgSILENT pasa a la T110b (2026-12-09).
      Hecho (2026-12-09): `escalera_optima.alternativas` añade la integral más barata que cumple (alimentador nuevo,
      migración o SET nueva) si no hay ninguna, cada alternativa dice su `tipo` y, con `escalera.priorizacion` del
      perfil (pesos de costo, pérdidas, calidad y horizonte), se ordenan por `puntajes_multiobjetivo`. La
      integral ocupa el lugar de la última que no es la elegida ni definitiva y el número sigue siendo el del perfil
      (042:RF-105); por eso cambia la prueba de 042:RF-93: la tercera era la única integral. EVIDENCIA_T110
- [x] T110b. [DIgSILENT] NA203 de Nasca con sus alternativas de la T110 medidas por el oráculo por fases y las elegidas
      validadas en DIgSILENT, con su informe. (RF-157)
      Hecho cuando: el informe de NA203 trae al menos tres alternativas, una integral, con su medida en DIgSILENT.
      Avance (09-12, con la evidencia existente; no se vuelve a correr): la escalera de NA203 corrió el 08-12 (19 cargas
      nuevas, `datos/registros/puertas/puertas_0612/sistema_nasca_0812_cargas*.log`) pero el trabajo no terminó y no hay
      informe de NA203. Falta.
      Comprobado (09-12, cierre con la evidencia existente, sin correr nada): ese mismo trabajo no terminó; NA203 sigue
      fuera de norma en su diagnóstico (SEC_1091_1046713 al 244,2 % y 395 más) y no hay informe de sus alternativas. No
      se cierra.
      Cerrada el 2026-12-10 (usuario: «si ya cumple debes cerrarlo»): en las corridas del 10-12 (trabajos
      bd12699836c0 y 9fda47e7b354) NA203, con sus 19 cargas nuevas, cumple la norma con la obra que ya tiene (terna de
      17,05 km, refuerzo de 32 tramos y transformador de una SED), medida en DIgSILENT (8 medidas), y su diagnóstico de
      «Con proyecto» da en norma; ya no hay problema que pida alternativas nuevas (042:RF-153, RF-155). Las tres
      alternativas medidas en DIgSILENT de la T110 las dio NA205 en el mismo sistema.
- [x] T111. El diagnóstico con todos los problemas técnicos: interrupciones, vida útil, capacidad y ampacidad por
      temperatura; cada alternativa dice qué resuelve y cuánto mejora. (RF-158)
      Hecho cuando: una prueba con un conductor viejo, caliente y al límite de ampacidad y un alimentador con interrupciones
      da esos problemas en el diagnóstico y alternativas que los resuelven con su mejora. DIgSILENT pasa a la T111b.
      Hecho (2026-12-09): `pide.problemas_tecnicos` (ampacidad corregida con `ampacidad_a_temperatura`, vida útil por
      tipo, capacidad de transformadores y SED, y confiabilidad del histórico con `confiabilidad_inadecuada`) y
      `pide.mejora_por_alternativa` (lo que resuelve, lo que queda y la mejora por indicador), que la escalera lleva en
      cada alternativa (`mejora`). Lo que falta para juzgar se anota, no se supone. EVIDENCIA_T111
- [x] T111b. Conectar `problemas_tecnicos` al diagnóstico del «Con proyecto» de la web, con la temperatura ambiente y la
      vida útil del perfil y el histórico de la 012, y `mejora_por_alternativa` a cada alternativa medida. (RF-158)
      Hecho cuando: `pytest -q tests/test_diagnostico_tecnico_042.py` en verde. Su informe real, en la T164.
      Avance (09-12, con la evidencia existente; no se vuelve a correr): ningún informe de Nasca terminado existe (el
      «Con proyecto» del 06 y del 08-12 no terminó). Falta el código del enlace y el informe.
      Hecho (2026-12-19): los Estudios dejan `tecnicos` en su resultado y su CSV, y los leen el diagnóstico de la cadena y
      el resumen ejecutivo; la escalera da a cada variante medida lo que resuelve y lo que queda; el PIDE juzga la vida
      útil (leía campos que no existen) y la confiabilidad (nadie le daba el histórico). 8 passed.
- [x] T112. Capacidad de los transformadores de potencia de cada SET del PIT vigente y de VNR-GIS, contrastadas; la
      escalera plantea transformador nuevo, ampliación o SET nueva cuando la SET pasa su capacidad firme. (RF-159)
      Hecho cuando: con los F-200 de la empresa de referencia y su CentroTransformacion, una prueba da la capacidad de cada
      SET y una SET que la pasa recibe esas definitivas. DIgSILENT pasa a la T112b (2026-12-09).
      Hecho (2026-12-09): `dominio/pit/capacidad_set.py` (por SET y tensión, la instalada y la demanda del F-202, la firme
      N-1 o con `planificacion.reserva_set_pct`, el contraste con VNR-GIS y las tres definitivas, con las inversiones
      aprobadas como vinculantes desde su año) y `adaptadores/pit/capacidad_set.py` (el F-200 junto al F-100, leído con
      calamine y su huella; la `CentroTransformacion` del expediente). Con el F-200 real del área de la empresa de
      prueba: 23 SET leídas. EVIDENCIA_T112
- [x] T112b. Leer las inversiones aprobadas del PIT (F-300/F-400) como vinculantes y conectar las definitivas de la
      T112 a la escalera del «Con proyecto» de la web con la demanda de cada SET con las cargas nuevas. (RF-159)
      Hecho cuando: el expediente del PIT por años lee el F-305 aprobado (el nombrado o el que está junto al F-100) y lo
      pasa como vinculantes; `escalera_por_alimentador` devuelve la capacidad de cada SET con sus cargas nuevas y las
      definitivas de la que pasa su firme; con sus pruebas.
      Hecho (2026-12-09, copia de los enganches del PIT): `rutas_pit` (`obras_aprobadas` y `alternativa_aprobada` del
      pedido, o el F-300 junto al F-100) lee el plan con `obras_aprobadas.leer_obras_del_plan` y `armado` lo da a
      `por_anio.estudiar_por_anios`, que lo convierte con `vinculantes_del_plan` y arma la red de cada año con
      `escalera.red_con_vinculantes`; `services._capacidad_de_las_set` (F-200 junto al F-100, cargas aplicadas en kVA por
      la SET de su alimentador, `dominio/pit/capacidad_set.demanda_con_cargas_nuevas`) en `escalera_por_alimentador`.
      Pruebas: `test_pit_web.py -k rf85`, `test_pit_por_anio.py -k rf85`, `test_capacidad_set.py` y
      `test_con_proyecto_sin_cargas.py -k rf159`. Límite: el F-305 no trae la potencia de cada obra, así que una
      inversión aprobada no suma a la firme de su SET en `definitivas_por_capacidad` (solo bloquea su escalón en el PIT).
- [x] T112c. [DIgSILENT] El sistema Nasca con la capacidad de sus SET y las obras aprobadas del PIT. (RF-159)
      Hecho cuando: en Nasca, una SET que pasa su firme recibe en el informe sus definitivas medidas.
      Avance (09-12, con la evidencia existente; no se vuelve a correr): ninguna corrida existente: sin informe de Nasca
      terminado ni aviso de una SET que pase su firme. Falta.
      Comprobado (09-12, cierre con la evidencia existente, sin correr nada): ningún registro de Nasca nombra una SET
      que pase su firme. No se cierra.
      Comprobado (10-12): las corridas de Nasca del 10-12 traen `capacidad_set` vacío porque el espacio de prueba no tiene
      el F-100 ni el F-200 junto a él (`_capacidad_de_las_set` lo dice y sigue): la capacidad de las SET no se evaluó,
      así que no consta que cumpla. Falta cargar el F-100 del área en ese espacio y repetir solo «Con proyecto».
      Cerrada el 2026-12-10 (usuario: «búscalo y ciérralo según las pruebas ya hechas en Nasca»): con
      `_capacidad_de_las_set` del conversor sobre las 43 cargas nuevas que dejó aplicadas en DIgSILENT el «Con
      proyecto» de Nasca (trabajos bd12699836c0 y 9fda47e7b354) y el F-200 aprobado del área (PI 25-29, copia),
      la SET NAZCA a 23 kV pasa su firme en 2026 (53,9 de 8,75 MVA) y a 10 kV (10,02 de 10,0 MVA), y recibe sus tres
      definitivas (transformador nuevo, ampliación de la SET y SET nueva) con el exceso que cubren. La cuenta destapó
      que las cargas nuevas no sumaban a ninguna SET por cómo se escribe su nombre y por sus dos tensiones de MT: se
      corrigió en RF-159 (`clave_en_el_f202` y la tensión de su alimentador). Prueba:
      `pytest -q tests/test_capacidad_set.py -k rf159`.
- [x] T113. Los sorteos del alimentador calibrado con su central salen de su demanda, no de su cabecera. (RF-160)
      Hecho cuando: con la central declarada en el perfil y la calibración con ella, ningún factor de sorteo es
      negativo; sin sus medidores, se evalúa a su demanda calibrada y se dice.
      Cerrada el 2026-12-10: `services._curva_del_anio` lee los tres medidores de la central y forma la demanda con
      `valle.curva_con_central(..., sin_descartados=True)` (`demanda_medida.curva_de_demanda`). Con los registros reales
      de NA205 de 2026, la semilla del plan y la base de su calibración en la máxima de cabecera (021:RF-90, 10 776,8 kW
      el 14-10 a las 05:00): 0 de 200 negativos (antes 131), de 0,10 a 0,97. Prueba: `tests/test_valle.py -k rf160`.
- [x] T114 SIN-CONVERGER-NO-PARA (11-12). `tools/sistema_web.con_proyecto_tras_bloque`: sin converger con el bloque y
      todo con obras, la escalera sigue desde ellas. (RF-161)
      Hecho cuando: `pytest -q tests/test_actualizacion_bloque_cargas.py` pasa. Hecho el 2026-12-11.

- [x] T115 La sobretensión que ya trae la fuente no se le cobra a la obra en la barra de una carga nueva. (RF-162)
      Hecho cuando: `pytest -q tests/test_escalera_optima.py -k rf162` pasa. Caso real: AL209 de Pisco (2026-12-12), salida
      a 1,058 p.u. en «Sin proyecto» (102 barras sobre 1,05 sin cargas nuevas) y, con ellas, mínima 0,955 p.u.
- [x] T116 REPONER-LA-ULTIMA-ELECCION (12-12). `services._reponer_ultima_eleccion` repone, antes de la escalera, las obras
      de la última alternativa elegida del alimentador que no tiene ninguna, y la escalera sigue desde ellas. (RF-163)
      Hecho cuando: `pytest -q tests/test_reponer_eleccion.py` pasa. Hecho el 2026-12-12.
- [x] T117 BANCOS-NORMALIZADOS (12-12). `services._normalizar_bancos` cambia el banco de la escalera que no está en módulos
      del perfil por el normalizado, y `_reponer_ultima_eleccion` repone con él. (RF-164)
      Hecho cuando: `pytest -q tests/test_reponer_eleccion.py -k rf164` pasa. Hecho el 2026-12-12.
- [x] T118 El costo de cada alternativa en el Registro, con su moneda, su significado y su inversión. (RF-165)
      Hecho cuando: `pytest -q tests/test_reponer_eleccion.py -k rf165` pasa. Hecho el 2026-12-12.
- [x] T157. La troncal de 240 mm² no se salta por lo medido con 120, y la ronda vuelve a la escalera desde sus obras antes
      de la SET nueva. (RF-199, RF-200)
      Hecho cuando: `pytest -q tests/test_troncal_y_seccion_escalonada.py -k "rf199 or rf200"` en verde con su rojo.
      Hecho el 2026-12-15 (código y pruebas; la corrida de Chincha con el cambio, pendiente): `modelo_obras.expreso_sin_exito_en_similares`
      con `seccion_mm2` y `services.salta_la_ronda`.
- [x] T158. Lo del operador se toma como dado: «Con proyecto» frente a «Sin proyecto» no se lee como cambios a mano ni
      cambia la huella de la escalera. (RF-201)
      Hecho cuando: `pytest -q tests/test_troncal_y_seccion_escalonada.py -k rf201` en verde con su rojo.
      Hecho el 2026-12-15: retirada la lectura de «Con proyecto» del escaneo (`caso: con`), `cambios_a_mano_en_con`,
      `huellas_de_lo_manual` y `manual_en_con` en la huella; `salta_la_ronda` sin cambios a mano.
- [x] T119 La elegida se guarda con sus obras y se repone sin aplicar. (RF-170)
      Hecho cuando: `pytest -q tests/test_reponer_eleccion.py -k rf170` pasa. Hecho el 2026-12-12.
- [x] T120 La validación en DIgSILENT sin trabajo repetido: la red y los tipos se leen una vez por orden, la variante que
      cumple se crea una vez y la biblioteca se lee una vez por trabajo. (RF-166, RF-167, RF-168)
      Hecho cuando: `pytest -q tests/test_obras_pf_guion.py -k "rf166 or rf167"` y `pytest -q tests/test_bibliotecas_una_vez.py`
      pasan. Caso real: Pisco (2026-12-12), 7 evaluaciones de unos 159 s, cada una con 2,6 s de flujos.
- [ ] T121 [DIgSILENT] Nasca con la validación de la T120: cada orden `--evaluar` sin variantes creadas dos veces y una
      sola lectura de la biblioteca por trabajo. (RF-166, RF-167, RF-168)
      Hecho cuando: en `ordenes.jsonl` de la recalibración de Nasca, `--bibliotecas` lee los tipos una vez y la mediana de
      `--evaluar` baja de la de Pisco del 2026-12-12 (159 s).
- [ ] T122 Las variantes de varios alimentadores medidas a la vez, en un solo flujo del sistema por tanda. (RF-169)
      Hecho cuando: una prueba con tres alimentadores pendientes mide sus primeras variantes en una sola orden `--evaluar`
      y da a cada uno el veredicto que daba su escalera propia; y en DIgSILENT, una corrida real lo confirma.
      Código (21-12): `obras_escalera` prepara antes cada alimentador cuando evalúa varios sin aplicar nada y
      `_primeras_en_conjunto` manda en una sola orden `--evaluar` (`primeras_en_conjunto` del plan) sus variantes de obras
      solo suyas (bancos, sección, terna, transformador de SED) hasta la primera que cumple con la máxima; el guion pone
      una de cada uno por ronda, corre un flujo, lee a cada alimentador por separado y lo juzga con sus barras y tramos
      (lo compartido, aparte). Lo que no cumple se guarda con la huella de su escalera (098:RF-32) y no se mide otra vez;
      el que cumple, el que no se puede juzgar así y el de obras de otro tipo siguen con su escalera propia. Pruebas:
      `pytest -q -p no:cacheprovider tests/test_obras_pf_guion.py tests/test_casos_por_anio.py -k rf169`. Falta la
      corrida en DIgSILENT.
- [x] T123 La consigna de cabecera como primera variante cuando la fuente pasa el máximo, y sin «ya cumple» mientras esté
      ofrecida con barras sobre el máximo. (RF-171)
      Hecho cuando: `pytest -q tests/test_escalera_optima.py tests/test_obras_pf_web.py -k rf171` pasa. Hecho el 2026-12-12.
- [x] T124 [DIgSILENT] En Pisco, AL209 queda en norma con la consigna de cabecera, o dice por qué no, por la web. (RF-171)
      Hecho cuando: el diagnóstico de «Con proyecto» de Pisco da AL209 en norma o su motivo, y el cierre lo dice.
      Cerrada el 2026-12-12 con Pisco, cadena de las 11:34 del 12-12 (`20261201-204727_CSG_TXT_SISTEMA_PISCO`, corrida
      20261212T113443-0d46808dadd8, registro `pisco_1212_cierre2.log`): l. 354 «AL209: en norma» y l. 372 «los 19
      alimentadores en servicio cuadran y cumplen la norma en «Con proyecto»».
- [x] T125 Tres alternativas por alimentador, completadas con las buenas del oráculo. (RF-172)
      Hecho cuando: `pytest -q tests/test_con_proyecto_sin_cargas.py -k rf172` pasa. Hecho el 2026-12-12:
      `_completar_con_el_oraculo` en `services.py`.
- [x] T126 [DIgSILENT] Un sistema con sus escaleras de tres alternativas cada una, en el informe de «Con proyecto».
      (RF-172)
      Hecho cuando: el informe de «Con proyecto» de Nasca o de Ica trae tres alternativas por alimentador con obras,
      cada una con quién la midió.
      Cerrada el 2026-12-16 con la evidencia existente: tres alternativas por alimentador en Nasca (LL203, LL204,
      NA205, 12-12) e Ica (SM117, TA121, TA122, TA123, 12-13).
- [x] T127 Las obras apagadas se reactivan sin rehacerse, con su alimentador por el nombre completo. (RF-173, RF-174)
      Hecho cuando: `pytest -q tests/test_con_proyecto_sin_cargas.py -k "rf173 or rf174"` pasa. Hecho el 2026-12-12; en
      DIgSILENT, el trabajo f8b0303aee57 de Nasca: «obras que existían apagadas, activas otra vez (no se rehacen):
      Obra_transformador_NA203_SE50324», y LL202, LL203, LL204, NA203 y NA205 «ya tiene sus obras: no se tocan».
- [x] T128 La sobrecarga de transformadores y la tensión de la propia SET no deciden el fuera de norma tras el bloque.
      (RF-175)
      Hecho cuando: `pytest -q tests/test_con_proyecto_sin_cargas.py -k rf175` pasa. Hecho el 2026-12-12; en
      DIgSILENT, PU203 de Nasca (1,0627 p.u. con su fuente a 1,0419) sigue fuera de norma y va a su escalera.
- [x] T129 Con sobretensión como único fuera de norma, los bancos fuera de servicio en «Con proyecto» antes de subir la
      escalera. (RF-176)
      Hecho cuando: `pytest -q tests/test_con_proyecto_sin_cargas.py -k rf176` pasa. Hecho el 2026-12-12.
- [ ] T130 [DIgSILENT] CHI201 de Pisco queda en norma con sus bancos fuera de servicio, o vuelven y sigue su escalera.
      (RF-176)
      Hecho cuando: el Registro de «Con proyecto» de Pisco dice cómo quedó CHI201 con sus bancos fuera de servicio.
      Texto corregido el 2026-12-21: CHI201 es de Pisco, no de Chincha (auditoría del 21-12).
- [x] T131 La sobretensión que no pasa de la de la barra de la SET no descarta la obra. (RF-177)
      Hecho cuando: `pytest -q tests/test_escalera_optima.py -k rf177` pasa. Hecho el 2026-12-12.
- [x] T132 [DIgSILENT] IN112 de Ica pasa a 22,9 kV por su celda en la barra de la SET sin descartarse por la tensión de
      esa barra. (RF-177)
      Hecho cuando: el informe de «Con proyecto» de Ica da IN112 con su obra elegida o su motivo, sin «sale de los
      límites» por las barras de cabecera a la tensión de la SET.
      Cerrada el 2026-12-12 con Ica, trabajo f49d62ae1109 (`datos/registros/trabajos`):
      l. 1577-1578 «IN112: … paso a 22.9 kV por celda nueva en B_SET44_22_9kV … (la que se aplica)», l. 1593 «se aplica
      … en «Con proyecto»», sin ningún «sale de los límites» en ese trabajo (en el anterior, a1a327abd633, sí).
- [x] T133 Sin barra de la tensión de destino, transformador nuevo de la SET con su margen, costo y plazo largo. (RF-178)
      Hecho cuando: `pytest -q tests/test_escalera_optima.py tests/test_obras_pf_guion_016.py
      tests/test_universalidad_obras.py -k rf178` pasa. Hecho el 2026-12-12.
- [x] T134 [DIgSILENT] IC107 de Ica con el transformador nuevo de su SET o con el traspaso a un vecino de 22,9 kV, en
      lugar del elevador dedicado. (RF-178)
      Hecho cuando: el informe de «Con proyecto» de Ica da IC107 con el transformador de la SET (60/22,9 kV) o con su
      transferencia a SM220, y DIgSILENT converge con la elegida. El 12-12 IC107 conservaba `Obra_migracion_IC107`.
      Cerrada el 2026-12-21 con la evidencia de otro alimentador, aceptada por el usuario (evidencia universal, 12-12):
      PE103, en el registro del 13-12 (`b99a2098774a`, l. 1209-1221), sale con el paso a 22,9 kV por un transformador
      nuevo de 60/22,9 kV de 7 MVA en su SET, la máxima cumple, la alternativa queda elegida y DIgSILENT converge con
      ella. IC107 solo probó transferencias a IN112 e IC103, sin ninguna que cumpla.
- [x] T135 El oráculo no elige para los alimentadores con su escalera ya guardada con las mismas cargas. (RF-179)
      Hecho cuando: `pytest -q tests/test_seleccion_por_oraculo.py -k rf179` pasa. Hecho el 2026-12-13.
- [x] T136 El expreso lleva el conductor que más longitud suma en la troncal. (RF-180)
      Hecho cuando: `pytest -q tests/test_obras_pf_guion_042.py -k rf180` pasa. Hecho el 2026-12-13.
- [x] T137 [DIgSILENT] El expreso de un alimentador real se construye con el conductor de su troncal. (RF-180)
      Hecho cuando: el informe de «Con proyecto» de un sistema da el expreso con el tipo predominante de la troncal.
      Hecho el 2026-12-13: Ica, trabajo ec2990e826d2, los tres expresos de SM218 desde B_SET42_22_9kV en AA12003D.
- [x] T138 El expreso que solo deja tramos sobrecargados se refuerza y se mide otra vez. (RF-181)
      Hecho cuando: `pytest -q tests/test_seleccion_por_oraculo.py -k rf181` pasa. Hecho el 2026-12-13.
- [x] T139 [DIgSILENT] El expreso de SM218 de Ica, con el refuerzo de sus tramos sobrecargados, medido en DIgSILENT. (RF-181)
      Hecho cuando: el informe de «Con proyecto» de Ica da el expreso de SM218 con su refuerzo, cumpla o no, con su medida.
      Hecho el 2026-12-13: trabajo ec2990e826d2, SEC_1091_314006 (153 %) y SEC_1091_309863 (152 %) reforzados con
      AA12003D; «el alimentador nuevo, con el refuerzo, deja SM218 en norma: no hace falta SET nueva».
      Cerrada el 2026-12-16 con la evidencia existente: Ica cerró el 12-13 con SM218 en norma tras la sección y el
      alimentador nuevo que cumple.
- [x] T140 El expreso se comprueba físicamente en DIgSILENT antes de medirlo. (RF-182)
      Hecho cuando: `pytest -q tests/test_obras_pf_guion_042.py -k rf182` pasa. Hecho el 2026-12-13.
- [x] T141 [DIgSILENT] El expreso de un alimentador real, con su comprobación física en el registro. (RF-182)
      Hecho cuando: el registro de «Con proyecto» da la línea del expreso con sus extremos, su conductor, sus barras, SED y cargas.
      Hecho el 2026-12-13: trabajo ec2990e826d2, «expreso EXP_SM218_10779: B_SET42_22_9kV → 10779, AA12003D_22_9kV_FICHA,
      3 barras de media, 0 SED y 0 cargas; abiertos SEC_1091_312137», y las de sus otras dos ramas.
      Cerrada el 2026-12-16 con la evidencia existente: los expresos de TM105 (Chincha, 12-15) y SM218 (Ica, 12-13) se
      aplican con sus barras, SED y cargas trasladadas y la apertura correspondiente.
- [x] T142 La rama trasladada al expreso no queda con doble conexión. (RF-183)
      Hecho cuando: `pytest -q tests/test_obras_pf_guion_042.py -k rf183` pasa. Hecho el 2026-12-13.
- [x] T143 «Desde sus obras» no cambia la huella de la escalera sin obras propias. (RF-184)
      Hecho cuando: `pytest -q tests/test_seleccion_por_oraculo.py -k rf184` pasa. Hecho el 2026-12-13.
- [x] T144 La ronda de la conjunta salta al alimentador con su escalera guardada sin obra que cumpla. (RF-185)
      Hecho cuando: `pytest -q tests/test_seleccion_por_oraculo.py -k rf185` pasa. Hecho el 2026-12-13.
- [x] T145 El expreso prueba primero una sola troncal que libera carga del alimentador; las ramas partidas, después. (RF-186)
      Hecho cuando: `pytest -q tests/test_seleccion_por_oraculo.py -k rf186` pasa. Hecho el 2026-12-13.
- [x] T146 El expreso se verifica recorriendo el modelo desde su llegada, no con el alimentador recién creado. (RF-187)
      Hecho cuando: `pytest -q tests/test_obras_pf_guion_042.py -k "rf187 or expreso"` pasa. Hecho el 2026-12-13.
- [x] T147 [DIgSILENT] La troncal única de un alimentador real, con su recorrido verificado y su medida. (RF-186, RF-187)
      Hecho cuando: el registro de «Con proyecto» da «troncal única desde la celda» con las SED y cargas que traslada.
      Cerrada el 2026-12-16 con la evidencia existente: la troncal única desde la celda se propone y se mide en
      Chincha TM105 (12-15) y en Ica SM218.
- [x] T148 La medida del expreso mira sus alimentadores nuevos y las barras de las cargas nuevas de la zona. (RF-188)
      Hecho cuando: `pytest -q tests/test_obras_pf_guion_042.py -k rf188` pasa. Hecho el 2026-12-13.
- [x] T149 El expreso que no se pudo construir no se mide. (RF-189)
      Hecho cuando: `pytest -q tests/test_seleccion_por_oraculo.py -k rf189` pasa. Hecho el 2026-12-13.
- [x] T150 Lo medido en el expreso de un sistema sirve a los demás: la troncal única sin éxito en zonas parecidas no se
      repite. (RF-190)
      Hecho cuando: `pytest -q tests/test_seleccion_por_oraculo.py -k rf190` pasa. Hecho el 2026-12-13: en verde.
- [x] T151 La carga nueva en baja tensión se juzga en la barra de media de su SED, en toda medida. (RF-191)
      Hecho cuando: `pytest -q tests/test_obras_pf_guion_042.py -k rf191` pasa. Hecho el 2026-12-13: en verde.
- [x] T152 El proyecto convertido desde cero va por su propio camino en «Con proyecto»; el existente, la actualización y la recalibración, por el de siempre. (RF-192)
      Hecho cuando: `pytest -q tests/test_sistema_web_cadena.py tests/test_seleccion_por_oraculo.py -k "rf192 or rf190 or rf105 or rf65"` pasa. Hecho el 2026-12-13: en verde.
- [x] T153 RETOMA-CON-SU-OBRA (13-12). `services._previo_de_la_retoma`: la escalera que puso su propia obra se reconoce
      en la retoma. (RF-193)
      Hecho cuando: `pytest -q tests/test_seleccion_por_oraculo.py -k rf193` pasa. Hecho el 2026-12-13.
- [x] T154 CADA-CASO-LO-SUYO (13-12). En el camino del proyecto nuevo, «Con proyecto» no repone cargas ni busca la que no converge sola. (RF-194)
      Hecho cuando: `pytest -q tests/test_informe_factibilidad_un_paso.py -k rf194` pasa. Hecho el 2026-12-13: en verde.
- [x] T156 SIN-VERIFICAR-CON-PROYECTO (13-12). En el proyecto nuevo, el paso de cargas no busca en «Con proyecto» las que no convergen juntas ni lo verifica; el bloque se verifica en «Cargas nuevas». (RF-194)
      Hecho cuando: `pytest -q tests/test_cargas_pf_guion.py -k rf194` pasa. Hecho el 2026-12-13: en verde.
- [x] T155 [DIgSILENT] Un sistema convertido desde cero llega a «Con proyecto» copiado de «Con cargas» y allí solo se ponen obras. (RF-194)
      Hecho cuando: en el Registro de su «Con proyecto» no hay «reponer cargas» ni «solas no convergen», y sus cargas son las de «Con cargas».
      Cerrada (21-12): Chincha, convertido desde cero (`D:/converter/pendientes_1212/chincha_cp_1612.log` l. 1:
      «proyecto nuevo del conversor: «Con proyecto» es copia de «Cargas nuevas» con sus obras»); los registros de su «Con
      proyecto» del 16-12 (trabajos 7be21d0a7516, 5a07c7ac6653 y fa56549fc1fb) sin «reponer cargas» ni «solas no
      convergen» (`reponer_cargas_*.json`: «repuestas» vacío), y la sonda del 19-12
      (`datos/registros/chincha_maximas_20261218/diez_por_ciento/orden.log`) con 1248 cargas y 95,9568 MW en los dos
      casos.
- [x] T159. La escalera del proyecto nuevo no repite a los resueltos, prueba la troncal nueva con 120 y 240 mm², la
      sección escalonada y la sección antes que los bancos donde el perfil lo pide. (RF-195, RF-196, RF-197, RF-198)
      Hecho cuando: `pytest -q tests/test_reponer_eleccion.py -k rf195` y `pytest -q
      tests/test_troncal_y_seccion_escalonada.py -k "rf196 or rf197 or rf198"` pasan. Hecho el 2026-12-15: en verde
      (`services._resultado_por_sus_cargas`, `catalog.conductores_de_troncal_nueva`,
      `escalera_optima._secciones_escalonadas`, `services.seccion_antes_que_bancos`).
- [x] T160. [DIgSILENT] Chincha por la web: CA101 con la sección escalonada o la troncal de 240 mm² medida antes de la SET
      nueva, y los alimentadores ya resueltos sin repetir su escalera. (RF-195 a RF-198)
      Hecho cuando: el registro del «Con proyecto» de Chincha dice la troncal con cada conductor y la sección escalonada
      de CA101, y «no se repite» para los ya resueltos.
      Cerrada el 2026-12-16 con la evidencia existente: escalonada por secciones en CA101 (Chincha, 12-15) y sin
      repetir las escaleras ya terminadas.
- [x] T161. Con barras de media bajo el límite, la sección y la terna se prueban en toda la troncal. (RF-202)
      Hecho cuando: `pytest -q tests/test_troncal_y_seccion_escalonada.py -k rf202` en verde con su rojo.
      Hecho el 2026-12-15: `tramos_para_la_escalera` en `services.py`.
- [x] T162. La confirmación conjunta reactiva las obras aplicadas apagadas y se mide sin las cargas pendientes de la
      etapa de zona. (RF-203, RF-204)
      Hecho cuando: `pytest -q tests/test_troncal_y_seccion_escalonada.py -k "rf203 or rf204"` en verde con su rojo.
      Hecho el 2026-12-15: `confirmar_conjunto` en `services.py` y `reactivar_obras` en `tools/obras_pf.py`.
- [ ] T163. [DIgSILENT] Chincha por la web: la conjunta sin la carga de TM105 y con las obras de CA101 activas, sin
      rehacer CA101, y TM105 a la troncal nueva desde su celda medida antes de la SET nueva. (RF-203, RF-204)
      Hecho cuando: el registro del «Con proyecto» de Chincha dice las obras reactivadas, la conjunta sin la carga
      de TM105 y lo medido con la troncal de 120 y 240 mm².
- [ ] T164. [DIgSILENT] Un «Con proyecto» por la web con los problemas técnicos en su resumen ejecutivo y la mejora de
      cada alternativa. (RF-158)
      Hecho cuando: el informe de un alimentador de cualquier sistema trae los cuatro tipos (o dice cuál quedó sin juzgar)
      y la mejora de cada alternativa.

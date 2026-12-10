# Tareas — spec 115

- [x] T1. Catálogo de clases y atributos con su referencia, y el módulo que lo lee. (RF-1)
      Hecho cuando: `pytest -q tests/test_catalogo_pf.py` en verde: cada clase que escribe el DGS del conversor está en
      el catálogo, cada atributo de operación tiene referencia y ninguna lista de clases queda escrita a mano en
      `actualizacion_red.py`.
      Avance del 2026-12-03: `tools/catalogo_pf.py`, `dominio/catalogo_pf.py` y `recursos/pf_catalogo.json` (32 clases,
      455 atributos, 47 reglas). `actualizacion_red.py` y `actualizar_red_pf.py` ya toman sus listas del catálogo.
      Hecho el 2026-12-05: las descripciones que da DIgSILENT (`descripciones_pf.json`, junto a los extractos) ya
      estaban en el catálogo: todo atributo de red y de operación tiene su significado y su referencia. Los nombres de
      cada clase para el operador (022:RF-105) pasan al catálogo (`nombres_operador`,
      `catalogo_pf.nombres_para_el_operador`), y el guion toma del catálogo el orden de copia y las clases con tipo de
      la biblioteca. `test_rf1_ninguna_lista_de_clases_a_mano_en_la_actualizacion` (rojo antes del cambio:
      `actualizacion_red.py:258`) recorre el AST de los dos ficheros. `pytest -q tests/test_catalogo_pf.py`: 6 passed,
      y con `CSG_MANUAL_PF` el generador reproduce el catálogo del repositorio.
- [x] T2. La comparación de dos DGS con las listas del catálogo y el emparejamiento por red y nombre. (RF-2, RF-3)
      Hecho cuando: `pytest -q tests/test_actualizacion_red.py tests/test_catalogo_pf.py` en verde, con un caso de dos
      objetos del mismo nombre en dos redes.
      Hecho el 2026-12-05: un nombre repetido en alguno de los dos DGS se compara por `carpeta\nombre` (la red o la
      subestación de su `fold_id`) y se dice en `repetidos`; dos del mismo nombre en la misma carpeta van a `ambiguos` y
      no se comparan. Vale también para las barras (la «B_10kV» de dos SET). El guion busca esas claves por su carpeta.
      `test_115_rf3_dos_objetos_del_mismo_nombre_en_dos_redes_se_emparejan_por_su_red` y
      `test_115_rf3_el_guion_busca_por_carpeta_y_nombre` (rojos por aserción antes del cambio).
      `pytest -q tests/test_actualizacion_red.py tests/test_catalogo_pf.py`: 23 passed.
- [x] T3. Alimentador nuevo en su carpeta y aviso de lo que tapa una etapa. (RF-4, RF-5)
      Hecho cuando: `pytest -q tests/test_actualizacion_red.py -k "rf4 or rf5"` en verde.
      Hecho el 2026-12-03: `_carpeta_de_alimentadores` y `_avisar_etapas` en `tools/actualizar_red_pf.py`; RF-3 también
      (`_Indice` en el guion y `Diferencias.repetidos` en la comparación), con sus pruebas en verde.
- [x] T4. El DGS con el identificador de la fuente y la marca de lo que crea el conversor. (RF-6)
      Hecho cuando: `pytest -q tests/test_dgs.py tests/test_linea_base_001.py` en verde con las líneas base regeneradas
      por su orden, y la importación de un alimentador en DIgSILENT muestra `chr_name` y `dat_src`.
      Avance del 2026-12-05 (falta solo DIgSILENT): `dgs.py` escribe la fila `Source` = `CSG` en la tabla General
      (`MARCA_DEL_CONVERSOR`, con un FID pedido al final para no renumerar nada) y el código de la fuente en `chr_name`
      de barras, tramos, cargas, SED (subestación y transformador), bancos y maniobras (columna nueva en el esquema). Un
      código de más de 20 caracteres no se escribe: cortado señalaría a otro elemento; en los TXT de referencia los
      nodos, tramos y cargas llevan códigos compuestos de 23 a 26 caracteres y quedan sin él (en TA121, 64 de 633
      barras y 219 de 530 tramos con código; SED y maniobras, todas). `tests/test_dgs.py` (3 pruebas, rojas por
      aserción antes del cambio). Con tres alimentadores reales, el DGS nuevo sin la columna `chr_name` ni la fila
      `Source` es el anterior byte a byte. Líneas base de la 001 regeneradas con `tools/linea_base_dgs.py` (TXT y
      `--mdb`, con el catálogo de `CSG_CATALOGO_PROYECTO`): mismas entradas, parámetros y resumen del lote; cambian los
      96 + 1 DGS del TXT y los 101 de Access. `pytest -q tests/test_dgs.py tests/test_linea_base_001.py -rs` con las
      variables de la suite: 6 passed, ninguna omitida (incluye los DGS idénticos con `workers=4`).
      Avance del 2026-12-06: aquellas líneas base quedaron en el `output/` de su worktree; en el de esta rama y en el
      del checkout principal seguía la del 05-11, y las tres pruebas se omitían sin decirlo («Sin línea base»). La
      puerta del 06-12 las encontró al ponerla: 97, 96 y 101 DGS distintos. Comprobado con el código anterior al cambio
      (c4f80768, el padre de b168d033): reproduce la línea base del 05-11 (96 + 1 del TXT y 101 de Access, todos
      iguales), y el de ahora, sin la columna `chr_name` ni la fila `Source;CSG`, da esos mismos DGS byte a byte (97 y
      101 de 101). Regeneradas en el `output/` de esta rama con el catálogo de `CSG_CATALOGO_PROYECTO`; las del 05-11
      se conservan al lado como `*_antes_115.json`. Al integrar, el checkout principal necesita las mismas.
      Avance (09-12, con la evidencia existente; no se vuelve a correr): ninguna importación existente se ha releído
      para ver `chr_name` y `dat_src`. Falta.
      Relectura (09-12): no hay ninguna importación nueva desde el cambio. Los proyectos de los sistemas son del 01 y
      04-12 (antes de b168d033); después solo hubo «actualizar red» sobre el de Pisco (07-12, con un DGS que ya trae
      `chr_name`), que copia las diferencias desde un proyecto temporal y no deja los atributos nuevos en los elementos
      que ya estaban (sin nuevos ni cambiados en su informe). Releer esos proyectos en DIgSILENT no lo demostraría.
      Falta (09-12): importar un alimentador por la web con el código actual en un espacio de prueba y leer `chr_name`
      y `dat_src` de sus barras, tramos, cargas y SED.
      Hecho (09-12, relectura de solo lectura en DIgSILENT, sin importar nada para esto): NA203 se importó el 09-12 a las
      17:25 por la web con el código actual, en la carpeta de prueba de la concordancia
      (`20261209-172525_CSG_TXT_NA203`): 105 de sus 407 barras y 608 de sus 625 tramos llevan `chr_name` (las que faltan
      tienen un código de más de 20 caracteres, RF-6) y su `dat_src` es `CSG` (las barras que crea DIgSILENT, `MAN`).
      El mismo alimentador importado el 21-11 con el código anterior (`20261121-202921_CSG_TXT_NA203`): 0 de 347 y 0
      de 496, `dat_src` `MAN`. Sonda: `D:\converter\evidencia_0912_dig_lote2\sonda_proyectos.json`.
      `pytest -q tests/test_dgs.py tests/test_linea_base_001.py -rs` con las variables de la suite: 6 passed in 361.87s, 0 omitidas (09-12, 20:08).
- [x] T5. El motor abierto como el TechRef: líneas, transformadores, cargas, bancos y carga de las ramas. (RF-7)
      Hecho cuando: `pytest -q tests/test_motores_flujo.py tests/test_catalogo_pf.py` en verde, con un caso por
      apartado (a) a (f) contra el valor de su ecuación, y la diferencia con un flujo guardado de DIgSILENT no crece.
      Avance el 2026-12-03: el motor hace (a) a (f) con su ecuación del TechRef (linea_pi, transformador_pi,
      terminos_de_cargas, banco_s_1pu, carga_de_ramas) y todos los motores ven lo que va a tierra; 101 pruebas pasan y
      con la evidencia nativa el error medio de tensión baja de 0,0048 a 0,0020 p.u. en el «Caso base». Falta que el lector
      de DIgSILENT (digital_twin_snapshot_pf.py) y el oráculo le pasen bline, curmg, pfe, los tipos de carga y los bancos.
      Hecho el 2026-12-05: el lector pasa la media Y de cada línea (bline o cline), xsc y la rama magnetizante de cada
      transformador (curmg, pfe, itrdr, itrdl), el banco a 1 p.u. de su barra con ushnm, tandc y ctech, y las ElmLodmv,
      ElmLodlv y ElmLodlvp sumadas o en `no_representados` con su motivo; quita de las aproximaciones lo que ya trae y
      declara la dependencia de la tensión por tipo (iopt_pq), que la muestra del oráculo no lleva. El oráculo suma lo
      que va a tierra de las ramas y las pérdidas del banco a `s_shunt` (lo ven el Z-bus, los otros motores, el radial y
      el residuo) y lo conserva al rehacer el grafo. `pytest -q tests/test_motores_flujo.py tests/test_catalogo_pf.py`:
      29 pasan, 0 omitidas con `CSG_EVIDENCIA_NATIVA`; con la evidencia del 2026-11-10 el error medio de tensión de cada
      papel releído no crece (0,00482 p.u. en el «Caso base», el mismo que se escribió: esa evidencia no trae bline ni
      curmg). Las 32 pruebas del gemelo y el oráculo que tocan el lector o la muestra: 838 pasan.
- [x] T6. Web y mapas con los nombres y unidades de los resultados del catálogo. (RF-8)
      Hecho cuando: `npm test` y `npx tsc --noEmit` en verde y `pytest -q tests/test_catalogo_pf.py -k rf8` en verde.
      Hecho el 2026-12-05: `dominio/variables_resultado.py` toma del catálogo la variable y la unidad de cada resultado
      (m:u en p.u., c:loading en %, m:Psum en kW con el factor desde MW, m:I en A) y `shared/variablesResultado.ts` lleva
      lo mismo; la leyenda del plano (capas, comparación y página) dice la variable, el cuadro de pérdidas de «Estudios»
      rotula con ella y el resumen de los informes también. `npm test` 364 pasan, `npx tsc --noEmit` sin errores,
      `npm run build` correcto y `pytest -q tests/test_catalogo_pf.py -k rf8` 3 pasan.
- [ ] T7. [DIgSILENT] Pisco actualizado con el catálogo: redes, alimentadores y avisos de etapa. (RF-1 a RF-5)
      Hecho cuando: por la web, la actualización de Pisco deja cada SET en su red activa y el alimentador nuevo en su
      carpeta, con el «Caso base» verificado.
      Avance (09-12, con la evidencia existente; no se vuelve a correr): la actualización de Pisco del 07-12
      (`datos/registros/puertas/puertas_0612/sistema_pisco_0712_pampa.log`) deja «Caso base: done VERIFICADO» y conserva
      sus 22 alimentadores, pero sin alimentador nuevo y sin sonda de redes activas por SET. Falta.
      Comprobado (09-12, cierre con la evidencia existente, sin correr nada): la última actualización de Pisco (07-12,
      12:13, `sistema_pisco_0712_completa.log`) da «sin diferencias» y su «Caso base» falló por
      PROJECT_BINDING_DGS_MISMATCH; la de las 11:35 lo verificó sin alimentador nuevo. Ninguna sonda de redes activas
      por SET. No se cierra.
- [x] T8. La tensión de un banco en fase-neutro pasa a la de línea al convertir, para cualquier tensión. (RF-9)
      Hecho cuando: `pytest -q tests/test_capacitor_canonical.py -k rf9` en verde con 10; 13,8; 22,9 y 33 kV. Hecho el
      2026-12-07: rojo sin la corrección («6.0 == 10.39…») y verde; los 96 DGS de los TXT de prueba, iguales con y sin
      ella (ninguno trae bancos así).

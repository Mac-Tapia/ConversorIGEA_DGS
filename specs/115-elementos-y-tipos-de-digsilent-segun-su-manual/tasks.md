# Tareas — spec 115

- [ ] T1. Catálogo de clases y atributos con su referencia, y el módulo que lo lee. (RF-1)
      Hecho cuando: `pytest -q tests/test_catalogo_pf.py` en verde: cada clase que escribe el DGS del conversor está en
      el catálogo, cada atributo de operación tiene referencia y ninguna lista de clases queda escrita a mano en
      `actualizacion_red.py`.
      Avance del 2026-12-03: `tools/catalogo_pf.py`, `dominio/catalogo_pf.py` y `recursos/pf_catalogo.json` (32 clases,
      455 atributos, 47 reglas). `actualizacion_red.py` y `actualizar_red_pf.py` ya toman sus listas del catálogo.
      Falta el significado de unos cien atributos que la documentación del DGS no describe: los da DIgSILENT con
      `python tools/catalogo_pf.py --extractos <carpeta> --leer-digsilent`, que se lanza cuando la cola de Pisco
      suelte el turno.
- [ ] T2. La comparación de dos DGS con las listas del catálogo y el emparejamiento por red y nombre. (RF-2, RF-3)
      Hecho cuando: `pytest -q tests/test_actualizacion_red.py tests/test_catalogo_pf.py` en verde, con un caso de dos
      objetos del mismo nombre en dos redes.
- [x] T3. Alimentador nuevo en su carpeta y aviso de lo que tapa una etapa. (RF-4, RF-5)
      Hecho cuando: `pytest -q tests/test_actualizacion_red.py -k "rf4 or rf5"` en verde.
      Hecho el 2026-12-03: `_carpeta_de_alimentadores` y `_avisar_etapas` en `tools/actualizar_red_pf.py`; RF-3 también
      (`_Indice` en el guion y `Diferencias.repetidos` en la comparación), con sus pruebas en verde.
- [ ] T4. El DGS con el identificador de la fuente y la marca de lo que crea el conversor. (RF-6)
      Hecho cuando: `pytest -q tests/test_dgs.py tests/test_linea_base_001.py` en verde con las líneas base regeneradas
      por su orden, y la importación de un alimentador en DIgSILENT muestra `chr_name` y `dat_src`.
- [ ] T5. El motor abierto como el TechRef: líneas, transformadores, cargas, bancos y carga de las ramas. (RF-7)
      Hecho cuando: `pytest -q tests/test_motores_flujo.py tests/test_catalogo_pf.py` en verde, con un caso por
      apartado (a) a (f) contra el valor de su ecuación, y la diferencia con un flujo guardado de DIgSILENT no crece.
      Avance el 2026-12-03: el motor hace (a) a (f) con su ecuación del TechRef (linea_pi, transformador_pi,
      terminos_de_cargas, banco_s_1pu, carga_de_ramas) y todos los motores ven lo que va a tierra; 101 pruebas pasan y
      con la evidencia nativa el error medio de tensión baja de 0,0048 a 0,0020 p.u. en el «Caso base». Falta que el lector
      de DIgSILENT (digital_twin_snapshot_pf.py) y el oráculo le pasen bline, curmg, pfe, los tipos de carga y los bancos.
- [ ] T6. Web y mapas con los nombres y unidades de los resultados del catálogo. (RF-8)
      Hecho cuando: `npm test` y `npx tsc --noEmit` en verde y `pytest -q tests/test_catalogo_pf.py -k rf8` en verde.
- [ ] T7. [DIgSILENT] Pisco actualizado con el catálogo: redes, alimentadores y avisos de etapa. (RF-1 a RF-5)
      Hecho cuando: por la web, la actualización de Pisco deja cada SET en su red activa y el alimentador nuevo en su
      carpeta, con el «Caso base» verificado.

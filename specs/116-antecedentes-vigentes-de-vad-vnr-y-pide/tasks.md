# Tareas — spec 116

- [x] T1. Catálogo de antecedentes con su huella, su rol y su vigencia, la configuración local y la herramienta.
      (RF-1, RF-2, RF-3, RF-4, RF-5, RF-6, RF-17)
      Hecho cuando: rojo por aserción y verde con `pytest -q tests/test_antecedentes.py -k "catalogo or herramienta"`.
- [x] T2. Comparación de cifras con el vigente y las cifras del VAD y del VNR con su clave. (RF-7, RF-8, RF-9, RF-10,
      RF-12)
      Hecho cuando: rojo por aserción y verde con `pytest -q tests/test_antecedentes.py -k comparacion`.
- [x] T3. Módulos y costos del VAD nuevo desde el vigente, el libro de la comparación y sus cifras del informe.
      (RF-11, RF-13, RF-14)
      Hecho cuando: rojo por aserción y verde con `pytest -q tests/test_antecedentes.py -k "costos or libro"`.
- [x] T4. Episodios de las carteras para los agentes y fragmentos citables para el asistente. (RF-15, RF-16)
      Hecho cuando: rojo por aserción y verde con `pytest -q tests/test_antecedentes.py -k "episodios or fragmentos"`.
- [x] T5. Comparación real del VAD: el archivo de cálculo del VAD vigente de la empresa de referencia registrado con sus
      celdas de resultado, y un VAD del conversor comparado con él. (RF-7, RF-11, RF-13)
      Hecho cuando: `tools/antecedentes.py --comparar` da la comparación con cada diferencia con causa o «sin causa».
      Bloqueo (2026-12-03): los libros de cálculo de la fijación vigente de esa empresa no están en disco (inventario,
      apartado D); hay que descargarlos del proceso del regulador. Responsable: el integrador de la card.
      Revisión (2026-12-09): siguen sin estar; de esa empresa solo hay en los antecedentes los comentarios a los TdR de
      2022. Hay en disco los archivos de cálculo del VAD 2022-2026 de la empresa de prueba (anexo 5, en un .zip), pero
      ninguna corrida del VAD del conversor de esa empresa con la que compararlos. Falta: los libros de la fijación
      vigente de la empresa de referencia (descarga, con permiso del usuario) o, para la de prueba, un VAD del conversor.
      Avance (2026-12-09, tarjeta 0912-g-vnr), con la empresa de prueba: el VAD vigente («Resumen VAD» del libro del VAD
      2022-2026, anexo 5, extraído a una carpeta propia fuera de git) registrado como antecedente aprobado con 4 celdas
      (VADMT 5,056, VADBT 17,930 y VADSED 3,213 USD/kW-mes; CF 0,931 USD/cliente-mes). El estudio VAD del espacio de
      prueba se crea por la web (TdR R033-2026, «conforme»), pero no se arma: «armar» con
      el caso del espacio responde 422 («la red convertida del espacio (fuente vnr) no trae sistemas eléctricos») y
      `tools/vad_estudio.py` sale con código 2 («el caso no trae sistemas.json»). `--comparar` da 4 solo en el vigente
      y ninguna cifra del conversor: no es la comparación completa. Falta, y por qué: (1) el inventario del expediente
      para el VAD (`derivados/vnr/inventario_vnr.json`, 108:RF-78) solo se escribe con el VNR total, y el VNR de la
      empresa de prueba no lo tiene: 1 518 partidas sin costo, porque ni el SICODI del espacio ni el del anexo 5 traen
      la BT del expediente con su letra (Y y Z; el del anexo 5 pone toda la BT con X) ni códigos BT como AS01611; hace
      falta la equivalencia de letras y códigos BT del SICODI (spec 108); (2) el VAD del conversor (`resultados_vad`)
      calcula con las variables de cada sistema que trae el caso («resultados»: anualidad del VNR, COyM, mercado), y
      ningún paso las saca del espacio ni de los «Inputs VAD» (capex, demanda y OPEX) del vigente; leerlas es una
      funcionalidad nueva que pide su RF en la 108.
      Avance 2 (2026-12-09, tarjeta 0912-g-vnr): hechas las dos piezas. (1) 108:RF-151, la letra del SICODI dentro de
      su nivel (BT o MT) cuando el SICODI da una sola: las partidas sin costo del VNR de la empresa de prueba bajan de
      1 518 a 325, todas nombradas (MT 172: 96 tramos AA con letra BT y conductor MT, 38 RE, 12 PA, 10 SE, 9 BC, 3 IN,
      3 SF, 1 N2; BT 48: LU04006 y LU06006 con estructura de concreto, que el SICODI solo da con A; 14 sin código
      NA2XSY/NA2XY; 91 conexiones, la única razón normativa: Guía 232-2017 art. 16.4.4 y TdR 6.3, se costean en la
      fijación de los costos de conexión y quedan fuera del VAD). Con las otras 234 sin costo, el VNR no tiene total y
      `inventario_vnr.json` no se escribe (108:RF-78), como debe: ninguna se pone en cero. (2) 108:RF-152, las variables
      por sistema de los «Inputs VAD» del vigente (registrados con su huella, RF-22) y el VNR por nivel del espacio:
      el VAD se arma por la web de prueba (estudio «conforme»), con «resultados» incompleto. `--comparar` (RF-23):
      igual 0, con causa 0, sin causa 0, solo en el vigente 4, solo en el nuevo 32; no reproduce. Las 4 celdas:
      VADMT 5,056, VADBT 17,930 y VADSED 3,213 USD/kW-mes sin cifra del conversor, porque la anualidad del VNR por
      nivel falta en los 22 sistemas (las 234 partidas sin costo de arriba); CF 0,931 USD/cliente-mes sin cifra de
      empresa porque falta en 6 sistemas: SE0049, SE0051, SE0053 y SE0054 traen 0 clientes o un texto en «Clientes» y
      «CF» del vigente, y SR0043 y SR0045 (códigos de «Demanda») no están en «Opex», que usa SR0041 y SR1043. En los 16
      sistemas con CF, el mensual del conversor va de 0,928 a 0,950 USD/cliente-mes (el vigente de empresa, 0,931).
      Falta para cerrar: el costo de las 234 partidas sin razón normativa (un SICODI con la BT de concreto y los códigos
      RE, PA, SE, BC, IN, SF, N2 y NA2XSY/NA2XY del expediente, o su equivalencia en el Anexo 6), y los clientes de los
      6 sistemas sin CF. Sigue abierta: la comparación no sale completa.
      Avance 3 (2026-12-09, tarjeta 0912-g-vnr, decisión del integrador): las 91 conexiones salen del VNR del VAD como
      excluidas por norma (108:RF-153) y los 96 tramos AA de la red BT se adaptan como BT (108:RF-154): quedan 138
      partidas sin costo (detalle en la 108 T83; corrige el avance 2: el secundario «C» de las luminarias es el pastoral
      de 3,2 m, no una estructura de concreto). El CF de la empresa da su parcial ponderado por clientes (108:RF-155) y
      `--comparar` lo empareja con su causa (RF-24): igual 0, con causa 1, sin causa 0, solo en el vigente 3, solo en el
      nuevo 33; no reproduce. Las 4 celdas:
      | Celda | Vigente | Conversor | Diferencia | Estado y causa |
      | --- | --- | --- | --- | --- |
      | empresa CF mensual | 0,931115 | 0,931162 | +0,000046 (0,005 %) | con causa: ponderado por NCL con 16 de 22 sistemas; sin dato SE0049, SE0051, SE0053, SE0054, SR0043, SR0045 |
      | empresa VADMT mensual | 5,056155 | sin valor | — | solo en el vigente: hueco en los 22 sistemas |
      | empresa VADBT mensual | 17,929822 | sin valor | — | solo en el vigente: hueco en los 22 sistemas |
      | empresa VADSED mensual | 3,213231 | sin valor | — | solo en el vigente: hueco en los 22 sistemas |
      Lo que impide los tres VAD: el VNR por nivel de cada sistema solo entra al VAD con el VNR total (108:RF-78), y las
      138 partidas sin costo de la 108 T83 lo impiden (48 luminarias LU04006/LU06006 sin su pastoral o su sector en el
      SICODI; 39 RE, 12 PA, 10 SE, 9 BC, 3 IN, 3 SF y 1 N2 sin costo en su sector; 13 cables sin código o con dos
      códigos en el Anexo 2); solo SE0056 queda completo, y SR0043 y SR0045 no están en el expediente VNR. Sigue
      abierta: VADMT, VADBT y VADSED no se emparejan.
      Cerrada (2026-12-09, tarjeta 0912-g-vnr): con el VNR total declarado de la 108 T83 (174 553 335 USD, con 41 claves
      «sin costo en el SICODI vigente» listadas, 108:RF-158) el inventario para el VAD se escribe; los 9 147 tramos BT
      sin código en el expediente no pasan y se cuentan (108:RF-160). El VAD del espacio de prueba se arma por la web
      («conforme», los 20 sistemas OK) y `--comparar` da: igual 0, con causa 4, sin causa 0, solo en el vigente 0, solo
      en el nuevo 150; no reproduce. Las 4 celdas:
      | Celda | Vigente | Conversor | Diferencia | Estado y causa |
      | --- | --- | --- | --- | --- |
      | empresa CF mensual | 0,931115 | 0,931162 | +0,000046 (0,005 %) | con causa: ponderado por NCL con 16 de 20 sistemas; sin dato SE0049, SE0051, SE0053, SE0054 |
      | empresa VADMT mensual | 5,056155 | 4,810818 | −0,245337 (4,9 %) | con causa: ponderado por MWMT con 19 de 20 sistemas; sin dato SE0056 |
      | empresa VADBT mensual | 17,929822 | 18,888543 | +0,958721 (5,3 %) | con causa: ponderado por MWBT con 19 de 20 sistemas; sin dato SE0056 |
      | empresa VADSED mensual | 3,213231 | 3,835548 | +0,622317 (19,4 %) | con causa: ponderado por MWBT con 19 de 20 sistemas; sin dato SE0056 |
      SE0056 no tiene red MT en el expediente (solo BT y 2 SED): sin «aVNRMT», sus VAD quedan sin valor. Las cifras del
      conversor llevan, además, las partidas declaradas sin costo en el SICODI vigente (sin valor, no en cero) y no los
      9 147 tramos BT sin código: las dos cosas bajan el VNR frente al real y van en el inventario y en el libro.
- [x] T6. Comparación real del VNR: el inventario VNR-GIS de la última fijación convertido (specs 023 y 080) y sus
      formatos A1 a D1 comparados con los del vigente. (RF-7, RF-12, RF-13, RF-20, RF-21)
      Hecho cuando: `tools/antecedentes.py --comparar` sobre los formatos del conversor y los del vigente.
      Bloqueo (2026-12-03): el vigente llega como copia de SQL Server (.bak); su conversión pide un turno de SQL Server
      Express, fuera de esta card.
      Revisión (2026-12-09): sigue igual; el .bak del vigente está dentro de un .rar y no se ha convertido. Falta:
      extraerlo, restaurarlo en SQL Server Express (turno propio) y convertir su inventario con la 023.
      Cerrada (2026-12-09, tarjeta 0912-g-vnr), con la empresa de prueba: su expediente VNR-GIS (`CSG_VNR_BAK`)
      restaurado en la instancia y convertido por la web (108 T66; 19 141 tramos MT, 126 604 BT, 2 767 SED, 20
      sistemas), y su VNR vigente, el resumen de la empresa modelo de la fijación del VAD 2022-2026 (anexo 5 del
      proceso, extraído a una carpeta propia fuera de git), registrado como antecedente aprobado con 71 celdas de
      resultado (cantidades y miles de USD de la empresa y por sector típico, y el VNR de cada sistema como suma de MT,
      BT y SED en USD × 0,001). `tools/antecedentes.py --comparar <formatos_vnr.xlsx> --entregable vnr --causas …`
      da 25 con causa, 2 sin causa (el VNR de la SED monoposte, 6 774,8 frente a 13 228,3 miles, y el de la compacta
      bóveda, 0 frente a 5 029,3: otra empresa modelo y otro SICODI), 32 solo en el vigente (totales que el conversor
      no da por las 1 518 partidas sin costo del SICODI del espacio, y los dos SER, que el conversor pone en su sector)
      y 1 591 solo en el conversor (cifras que el resumen no publica). El estudio por la web compara solo con el mismo
      vigente (108:RF-67). Para hacerlo: RF-20 (celdas sumadas y con factor), RF-21 (el libro o el resultado del VNR
      como entrada, y las mismas claves con el grupo en `cifras_de_vnr`), con
      `test_comparacion_celdas_sumadas_y_con_factor`, `test_comparacion_desde_el_resultado_del_estudio_vnr` y
      `test_comparacion_cifras_del_vad_y_del_vnr`. El `.bak` de la fijación 2022 de la empresa de referencia también
      quedó restaurado en la instancia (red y parámetros), pero sus formatos A1 a D1 no están en ningún fichero del
      equipo: los saca VNR-GIS con informes Crystal.

- [x] T7. Corpus regulatorio histórico de todas las distribuidoras: PIT (procesos, supervisión mensual, liquidaciones),
      VAD, VNR y sanciones (supervisión y TASTEM) con multa y cálculo; índice con huella y descarga reanudable. (RF-18)
      Hecho cuando: el índice lista todas las empresas y periodos publicados, y una prueba con un sitio simulado comprueba
      que lo ya bajado con la misma huella no se baja otra vez.
      Hecho (2026-12-09): `aplicacion/corpus_regulatorio.py` (catálogo validado, descarga uno a uno a un `.part`
      reanudable, índice con URL, fichero, tamaño, fecha y sha256, sin bajar ni guardar dos veces; el resumen por empresa,
      periodo y clase) y `tools/corpus_regulatorio.py`; `pytest -q tests/test_corpus_regulatorio.py`. La corrida real
      sobre el sitio del regulador pasa a la T7b.
- [ ] T7b. El corpus real: el catálogo de lo publicado por el regulador para todas las empresas y periodos, y
      `tools/corpus_regulatorio.py` corrido sobre él. (RF-18)
      Hecho cuando: `--resumen` lista todas las empresas y periodos publicados, por clase.
      Falta: el permiso del usuario para descargar y el catálogo de URL del sitio del regulador.
      Avance (2026-12-21): el usuario pidió usar las descargas que ya están en su Drive en vez de bajar otra vez. El
      `--resumen` sobre el corpus del Drive da 640 ficheros de la clase `pit_proceso`, de 74 empresas y los periodos
      2013-2017 a 2025-2029 (fuera de git: `D:/converter/evidencia_116_t7b_resumen.json`). Con el catálogo del regulador
      del 09-12 (5 350 publicados), le faltan 709: 462 de `pit_liquidacion`, 146 del VAD, 57 de `pit_proceso`, 43 del VNR
      y 1 de supervisión (`D:/converter/evidencia_116_t7b_faltan.json`). Falta: indexar lo que ya está bajado del VAD y
      del VNR, o bajar lo que falta si el usuario lo pide.
- [x] T8. Dataset tabular por empresa, área, periodo y elemento (estado, retraso, sanción), anonimizado para Colab,
      partido por empresa para validar fuera de la empresa de entrenamiento. (RF-18, RF-19)
      Hecho cuando: una prueba con datos inventados arma las tablas y deja fuera del entrenamiento las empresas de prueba.
      Avance (2026-12-08): la tabla por empresa, periodo, corte y año previsto (previstos, en servicio, brecha, meses
      vencido) y los factores de frenaje, desde los informes de supervisión del PIT de todas las concesionarias
      (`tools/dataset_regulatorio.py`; `pytest -q tests/test_dataset_regulatorio.py`, 3 verdes; con 16 informes
      reales, 19 empresas, 1188 filas, 245 factores y ninguna línea descartada). El mismo día, con los 53 informes
      de 2020 a 2026: el cuadro de 2025 en adelante («Concluido (sin AVA)») y el de 2024, que es una imagen y se lee
      por OCR (`pytest -q tests/test_dataset_regulatorio.py`, 3 verdes): 51 informes leídos, 25 empresas, 1731 filas,
      1162 factores; los de febrero y diciembre de 2024 quedan contados sin cuadro (el OCR no recupera sus filas).
      Falta el detalle por elemento y la sanción con su multa, cuando la T7 baje las resoluciones.
      Hecho (2026-12-09, rama `tarea/0912-g-vad`): `aplicacion/dataset_regulatorio.py` arma la tabla por elemento
      (empresa, área y elemento con seudónimo; módulo, año previsto y real, retraso en meses al corte, estado normalizado
      y sanción en UIT) y la de sanciones (las que no nombran elemento, con su multa), descarta con su motivo lo que no se
      lee, y las parte por empresa como el resto (la de prueba fuera del entrenamiento, de la validación y de Colab);
      `tools/dataset_regulatorio.py --elementos <json> --sanciones <json>` las recibe. Prueba con datos inventados:
      `pytest -q tests/test_dataset_regulatorio.py`, 4 verdes
      (`test_116_rf18_rf19_tablas_por_elemento_con_estado_retraso_y_sancion`); rojo con el `src` del índice:
      `TypeError: construir() got an unexpected keyword argument 'elementos'`. Las filas reales por elemento y las
      sanciones reales con su multa llegan cuando la T7b baje las resoluciones (en disco no hay ninguna; los informes de
      supervisión solo dan conteos por estado, no elementos).
- [x] T9. Lector del expediente publicado de un PIDE vigente: formatos F01 a F15, cartera y modelos de DIgSILENT por su
      huella, y cada hueco con su motivo. (RF-25, RF-26)
      Hecho cuando: verde con `pytest -q tests/test_expediente_pide_publicado.py`, con la real de `CSG_EXPEDIENTES_PIDE`.
      Hecho (2026-12-09): `adaptadores/expediente_pide_publicado.py`, con el lector común de libros
      (`demanda_medida.abrir_libro`) y la cartera del PIDE aprobado (`antecedentes.leer_cartera`). Rojo: sin el módulo,
      la colección de la prueba falla. Real, con los dos periodos del PIDE de la empresa de referencia (los 12 .rar del
      primero extraídos fuera de git con UnRAR, ninguno con contraseña ni dañado, originales intactos): el segundo trae
      F01 a F15, cuatro modelos y obras de cartera, sin huecos; el primero solo publica con su nombre el F10 (catorce
      huecos nombrados: proyecciones, fichas, evaluación y valorización van en anexos con otro nombre), 47 modelos y
      obras del anexo de inversiones.

- [x] T10. Las carteras de PIDE registradas pasan solas al almacén de los agentes al preparar el paquete. (RF-27)
      Hecho cuando: `pytest -q tests/test_antecedentes.py -k rf27` en verde con su rojo.
      Hecho el 2026-12-15: `adaptadores.antecedentes.carteras_al_almacen`, usada por `tools/antecedentes.py --episodios`
      y por el paquete de Colab con el coordinador.

- [x] T11. El dataset regulatorio une las escrituras de cada empresa con las siglas del corpus, quita los frenajes
      repetidos y deja la empresa de prueba fuera del entrenamiento; el botón de la web pasa las siglas. (RF-28, RF-29,
      RF-30)
      Hecho cuando: verde con `pytest -q tests/test_dataset_regulatorio_siglas_116.py`, con las de
      `tests/test_dataset_regulatorio.py`, y el dataset real reconstruido sin fugas, sin repetidos ni nombres reales.
      Cerrada el 2026-12-16 con la evidencia existente: `tests/test_dataset_regulatorio_siglas_116.py` y
      `tests/test_dataset_regulatorio.py`, 8 passed; el dataset real reconstruido el 15-12 (fuera de git) une las
      siglas (31 → 24 empresas), quita 222 frenajes repetidos y deja una empresa de prueba fuera del entrenamiento,
      sin empresas compartidas entre particiones, sin filas repetidas y solo con seudónimos.

- [x] T12. Abrir cada comprimido del corpus con su entregable, empresa y periodo, reanudable, con los que no se abren y
      su causa. (RF-31, RF-33, RF-36)
      Hecho cuando: `pytest -q tests/test_expedientes_corpus_116.py` en verde con su rojo, con comprimidos inventados
      (uno con contraseña, uno dañado, uno sin formatos).
      Hecho (2026-12-17): comprimidos inventados (con contraseña, dañado, solo planos, anidado), rojo: `ImportError: cannot import name 'lector_corpus'` al recoger `tests/test_expedientes_corpus_116.py` sobre HEAD b168d0339; verde: 298 passed con `tests/test_expedientes_corpus_116.py`, `test_almacen_dataset_116.py`, `test_dataset_regulatorio*.py`, `test_inventario.py`, `test_sin_piezas_sueltas.py`, `test_trazabilidad_specs.py`, `test_capas.py`, `test_piezas_enganchadas.py` y `test_corpus_regulatorio.py` (fuera, `test_commits_feat_nombran_su_spec`, ajena, y `test_sin_definiciones_que_nada_use`, que no ve los ficheros nuevos hasta que entren en git).

- [x] T13. Cada expediente abierto, por el lector de su entregable, a filas por obra o elemento en el dataset, partidas
      por empresa y con seudónimo, en el paquete de Colab de cada familia. (RF-32, RF-34)
      Hecho cuando: verde con `pytest -q tests/test_expedientes_corpus_116.py tests/test_dataset_regulatorio.py`.
      Hecho (2026-12-17): obras del F-305 y de la cartera a filas por entregable con seudónimo y partición; rojo: `ImportError: cannot import name 'lector_corpus'` al recoger `tests/test_expedientes_corpus_116.py` sobre HEAD b168d0339; verde: 298 passed con `tests/test_expedientes_corpus_116.py`, `test_almacen_dataset_116.py`, `test_dataset_regulatorio*.py`, `test_inventario.py`, `test_sin_piezas_sueltas.py`, `test_trazabilidad_specs.py`, `test_capas.py`, `test_piezas_enganchadas.py` y `test_corpus_regulatorio.py` (fuera, `test_commits_feat_nombran_su_spec`, ajena, y `test_sin_definiciones_que_nada_use`, que no ve los ficheros nuevos hasta que entren en git).

- [x] T14. El índice marca lo extraído con la huella del dataset; la web encuentra el dataset sin variable. (RF-35,
      RF-37)
      Hecho cuando: verde con `pytest -q tests/test_expedientes_corpus_116.py -k "rf35 or rf37"`.
      Hecho (2026-12-17): `-k "rf35 or rf37"` verde; rojo: `ImportError: cannot import name 'lector_corpus'` al recoger `tests/test_expedientes_corpus_116.py` sobre HEAD b168d0339.

- [ ] T15. Corrida real sobre el corpus de la nube: cuántos comprimidos se abrieron, filas por entregable y empresa, los
      que no y por qué, y el paquete de MADRL con el dataset. (RF-31 a RF-37)
      Hecho cuando: el informe del dataset real lo dice y el manifiesto del paquete de Colab lo trae incluido.

- [x] T16. Cada fichero del corpus (índice, sueltos y miembros de comprimidos, recursivo) con su registro, y la
      cobertura contada; la construcción falla si alguno queda sin registro. (RF-38)
      Hecho cuando: `pytest -q tests/test_expedientes_corpus_116.py -k rf38` en verde con su rojo.
      Hecho (2026-12-17): `-k rf38` verde (la construcción falla con un fichero sin registro); rojo: `ImportError: cannot import name 'lector_corpus'` al recoger `tests/test_expedientes_corpus_116.py` sobre HEAD b168d0339.

- [x] T17. Una fila por obra enlazada entre etapas, tipos y unidades normalizados, esquema y su informe de calidad.
      (RF-39)
      Hecho cuando: `pytest -q tests/test_expedientes_corpus_116.py -k rf39` en verde con su rojo.
      Hecho (2026-12-17): `-k rf39` verde; rojo: `ImportError: cannot import name 'lector_corpus'` al recoger `tests/test_expedientes_corpus_116.py` sobre HEAD b168d0339.

- [x] T18. Cada fichero como documento del RAG y la estructura de cada expediente, en el dataset, en el corpus de
      conocimiento y en el paquete de Colab. (RF-40, RF-41, RF-42)
      Hecho cuando: `pytest -q tests/test_expedientes_corpus_116.py -k "rf40 or rf41 or rf42"` en verde con su rojo.
      Hecho (2026-12-17): `-k "rf40 or rf41 or rf42"` verde; rojo: `ImportError: cannot import name 'lector_corpus'` al recoger `tests/test_expedientes_corpus_116.py` sobre HEAD b168d0339.

- [x] T19. La base SQLite viva y única, sus exportaciones por versión (Parquet, CSV, JSONL) con sus huellas y el Excel
      solo de calidad. (RF-43, RF-44, RF-45)
      Hecho cuando: `pytest -q tests/test_almacen_dataset_116.py -k "rf43"` en verde con su rojo.
      Hecho (2026-12-17): `-k rf43` verde; rojo: `ImportError: cannot import name 'almacen_dataset'` al recoger `tests/test_almacen_dataset_116.py` sobre HEAD b168d0339.

- [x] T20. Construcciones incrementales con versiones, estudios de la web con su origen, la transacción que deja la
      versión anterior si se corta y el reentreno solo con filas nuevas. (RF-46, RF-47, RF-48)
      Hecho cuando: `pytest -q tests/test_almacen_dataset_116.py -k "rf46 or rf47 or rf48"` en verde con su rojo.
      Hecho (2026-12-17): `-k "rf46 or rf47 or rf48"` verde (dos construcciones, estudio con su origen, corte a mitad, reentreno); rojo: `ImportError: cannot import name 'almacen_dataset'` al recoger `tests/test_almacen_dataset_116.py` sobre HEAD b168d0339.

- [x] T21. La etapa de calidad: esquema, cuarentena, estadísticas de entrenamiento y la puerta del paquete de Colab.
      (RF-49 a RF-52)
      Hecho cuando: `pytest -q tests/test_almacen_dataset_116.py -k "rf50 or rf51 or rf52"` en verde con su rojo.
      Hecho (2026-12-17): `-k "rf50 or rf51 or rf52"` verde; rojo: `ImportError: cannot import name 'almacen_dataset'` al recoger `tests/test_almacen_dataset_116.py` sobre HEAD b168d0339.

- [x] T22. Los episodios de decisión desde las carteras de los expedientes, con la tupla del coordinador. (RF-53)
      Hecho cuando: `pytest -q tests/test_almacen_dataset_116.py -k rf53` en verde con su rojo.
      Hecho (2026-12-17): `-k rf53` verde con la tupla del coordinador de la 114; rojo: `ImportError: cannot import name 'almacen_dataset'` al recoger `tests/test_almacen_dataset_116.py` sobre HEAD b168d0339. Falta, fuera de esta tarea, el Dec-POMDP del conversor entero (módulos, trabajos de la web, DIgSILENT y oráculo) pedido el 17-12.

- [x] T23. Los episodios desde los registros reales del conversor: corridas de la web, estudios, variantes medidas y
      correcciones de lo que no converge, con su marca y con seudónimo. (RF-54, RF-55, RF-56)
      Hecho cuando: `pytest -q tests/test_dec_pomdp_conversor.py -k "rf54 or rf55 or rf56"` en verde con su rojo.
      Hecho (2026-12-17): `dominio/episodios_conversor.py` y `tools/dataset_regulatorio.py --espacios`; rojo: `ImportError: cannot import name 'dec_pomdp_conversor' from 'convertersmartgrid.dominio'` al recoger `tests/test_dec_pomdp_conversor.py` sobre HEAD b168d0339; verde: `tests/test_dec_pomdp_conversor.py` 10 passed; con la lista enfocada (116, inventario, piezas sueltas, trazabilidad, capas, contratos de los módulos y piezas enganchadas) 319 passed y 2 ajenas o por git (`test_commits_feat_nombran_su_spec` y `test_sin_definiciones_que_nada_use`, que no ve los ficheros nuevos).

- [x] T24. Guardar en disco los trabajos terminados de la web y las correcciones de convergencia de cada calibración,
      para que entren solos como episodios (hoy los trabajos solo viven en memoria, 086:RF-114). (RF-54, RF-55)
      Hecho cuando: una corrida de la web deja su registro y `tools/dataset_regulatorio.py --espacios` lo lleva a
      `pasos`.
      Avance (2026-12-19): código y prueba hechos (`terminados.jsonl` y `correcciones_convergencia.jsonl`); falta la
      corrida, con la web reiniciada con esta versión.
      Cerrada el 2026-12-21 con una web propia de esta versión (puerto 8766, carpeta de datos aparte, espacio de prueba;
      evidencia fuera de git en `D:/converter/evidencia_web_prueba_2112`): la carga de los TXT y la conversión de AL104
      quedaron en `_trabajos/terminados.jsonl` (`f7fd2c06a5fc` y `88382e5ca7aa`, «done»), y
      `tools/dataset_regulatorio.py --espacios` con la empresa propia llevó el trabajo a `pasos` (macroacción «load»,
      origen «conversor», recompensa 1) y a `episodios`.

- [x] T25. Cada libro del corpus se abre en un proceso aparte: si su lector aborta o no termina, el fichero queda no
      leído con su causa y la lectura sigue. (RF-57)
      Hecho cuando: `pytest -q tests/test_expedientes_corpus_116.py -k rf57` en verde con su rojo.
      Hecho (2026-12-18): `tests/test_expedientes_corpus_116.py` 17 passed (las dos de RF-57: `os._exit` en el proceso
      de los libros y un plazo vencido, y el libro caído registrado con su causa); rojo: `AttributeError: module
      'lector_corpus' has no attribute 'LectorCaido'` sobre a880fd39e. Motivo: la corrida real del 17-12 murió con
      «memory allocation of 18431344640 bytes failed» al leer un libro de un comprimido.

- [x] T26. La pasada con OCR reabre solo los ficheros con PDF escaneados leídos sin él. (RF-58)
      Hecho cuando: `pytest -q tests/test_expedientes_corpus_116.py -k rf58` en verde con su rojo.
      Hecho (2026-12-18): `tests/test_expedientes_corpus_116.py` 18 passed; rojo: `AttributeError: module
      'lector_corpus' has no attribute 'pide_ocr'` sobre b07ca6f69.

- [x] T27. Las huellas del corpus se guardan mientras avanza la lectura. (RF-59)
      Hecho cuando: `pytest -q tests/test_expedientes_corpus_116.py -k rf59` en verde con su rojo.
      Hecho (2026-12-18): `tests/test_expedientes_corpus_116.py` 19 passed; rojo: `AttributeError: <module 'lector_corpus'>
      has no attribute 'GUARDAR_HUELLAS_CADA'` sobre 385a0e9ce (las huellas solo se escribían en el `finally`).

- [x] T28. La prueba del dataset por periodo, sin apartar empresas: lo anterior de todas entrena. (RF-60)
      Hecho cuando: `pytest -q tests/test_dataset_regulatorio.py -k rf60` en verde con su rojo.
      Hecho (2026-12-18): `tests/test_dataset_regulatorio.py` 5 passed y las del dataset, el corpus y el almacén 52
      passed; rojo: `TypeError: construir() got an unexpected keyword argument 'periodos_prueba'` sobre 208887853.
- [x] T29. Un carácter que UTF-8 no escribe no aborta la lectura del corpus. (RF-61)
      Hecho cuando: `pytest -q tests/test_expedientes_corpus_116.py -k rf61` en verde con su rojo.
      Hecho (2026-12-18): `tests/test_expedientes_corpus_116.py` 20 passed; rojo, sin la limpieza: `UnicodeEncodeError:
      'utf-8' codec can't encode character '\ude2f' … surrogates not allowed`, el mismo de la corrida real.
- [x] T30. Las alternativas y las observaciones de los planes anteriores entran en el dataset. (RF-62 a RF-65)
      Hecho cuando: `pytest -q tests/test_historia_regulatoria_116.py` en verde y la base real suma sus filas sin bajas.
- [ ] T32. El asistente de conocimiento aprende de las observaciones y las alternativas de los planes anteriores. (RF-66)
      Hecho cuando: `pytest -q tests/test_corpus_conocimiento.py -k historia` en verde y el corpus real las lleva en su paquete.
- [x] T31. Las alternativas y las observaciones del VAD de todos sus periodos, con su propio lector. (RF-62, RF-67)
      Hecho cuando: `alternativas_vad.jsonl` y `observaciones_vad.jsonl` salen de los informes publicados y entran en la base.
      Medido (2026-12-24): el lector del PIT, sobre nueve informes de absolución del VAD, toma índices y títulos por
      observaciones y no reconoce ninguna conclusión.
      Hecho (2026-12-27): `tools/historia_pit.py --tarea vad` saca 1 534 observaciones de los catorce informes de absolución
      publicados (2022-2026 y 2026-2030), 1 493 con su conclusión. Esos informes no comparan alternativas: su fichero sale vacío.

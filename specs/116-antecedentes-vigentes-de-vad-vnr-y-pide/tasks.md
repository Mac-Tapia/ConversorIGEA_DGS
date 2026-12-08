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
- [ ] T5. Comparación real del VAD: el archivo de cálculo del VAD vigente de la empresa de referencia registrado con sus
      celdas de resultado, y un VAD del conversor comparado con él. (RF-7, RF-11, RF-13)
      Hecho cuando: `tools/antecedentes.py --comparar` da la comparación con cada diferencia con causa o «sin causa».
      Bloqueo (2026-12-03): los libros de cálculo de la fijación vigente de esa empresa no están en disco (inventario,
      apartado D); hay que descargarlos del proceso del regulador. Responsable: el integrador de la card.
- [ ] T6. Comparación real del VNR: el inventario VNR-GIS de la última fijación convertido (specs 023 y 080) y sus
      formatos A1 a D1 comparados con los del vigente. (RF-7, RF-12, RF-13)
      Hecho cuando: `tools/antecedentes.py --comparar` sobre los formatos del conversor y los del vigente.
      Bloqueo (2026-12-03): el vigente llega como copia de SQL Server (.bak); su conversión pide un turno de SQL Server
      Express, fuera de esta card.

- [ ] T7. Corpus regulatorio histórico de todas las distribuidoras: PIT (procesos, supervisión mensual, liquidaciones),
      VAD, VNR y sanciones (supervisión y TASTEM) con multa y cálculo; índice con huella y descarga reanudable. (RF-18)
      Hecho cuando: el índice lista todas las empresas y periodos publicados, y una prueba con un sitio simulado comprueba
      que lo ya bajado con la misma huella no se baja otra vez.
- [ ] T8. Dataset tabular por empresa, área, periodo y elemento (estado, retraso, sanción), anonimizado para Colab,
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

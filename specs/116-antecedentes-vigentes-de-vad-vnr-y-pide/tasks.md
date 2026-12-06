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

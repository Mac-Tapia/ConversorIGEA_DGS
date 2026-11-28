# Plan 113 — Entrenamiento remoto en Colab con evaluación local

## Módulos

- `notebooks/ConverterSmartGrid.ipynb` (RF-1, RF-2, RF-3, RF-7, RF-8, RF-9, RF-14): celdas por familia; la primera clona
  y comprueba la revisión; monta Drive, verifica el manifiesto, entrena con puntos de control y deja los candidatos.
- `src/convertersmartgrid/aplicacion/entrenamiento_remoto.py` (RF-4, RF-5, RF-6, RF-9, RF-10, RF-15): manifiestos,
  empaquetado y anonimización por tipo de dataset, comprobación de huellas a la vuelta. Sin red: recibe un cliente de Drive.
- `src/convertersmartgrid/presentacion/web/` (RF-4, RF-10, RF-11, RF-13): rutas «preparar y abrir Colab», «traer
  candidatos» y aviso de datos nuevos; usan la integración de Drive de la 109 y el registro de modelos de la 043.
- `tools/entrenamiento_remoto.py` (RF-10, RF-14): lo mismo desde la línea de órdenes, para VS Code.
- `src/convertersmartgrid/presentacion/web/entrenar_colab.py` (RF-24 a RF-32): las filas del panel con el dataset de
  cada familia resuelto desde el almacén del asistente, el búfer del gemelo, la cabecera del espacio o el corpus de
  redacción sellado; la previa corta; y el trabajo que prepara el dataset y el paquete. La confirmación de un solo uso
  sigue en `app.py`: el botón la pide y la gasta en el mismo clic.
- `adaptadores/digital_twin/buffer.py` (RF-26): `proyectos_con_red`, los proyectos con una red capturada en el búfer,
  leyendo de cada uno sus episodios del más reciente hacia atrás hasta el primero con grafo.
- `src/convertersmartgrid/aplicacion/informe_colab.py` (RF-35 a RF-49): el estudio de una corrida. Lee lo que dejó la
  orden de `tools/` de cada candidato y decide su estudio por ese contenido (competición, selección, resultado de obras,
  informe de la PINN, manifiesto del QLoRA); los contrastes son los de `dominio/evaluacion_harness/estadistica.py`
  (Wilson, McNemar, Diebold–Mariano, Wilcoxon, Holm y bootstrap agrupado, al que se añade el de varias medidas), las
  medidas del pronóstico las de `dominio/metricas_pronostico.py` (mudadas sin cambios del adaptador de la 089) y la
  puerta de obras la de `dominio/puerta_obras.py` (mudada de `madrl_obras`). La llaman la celda final del cuaderno y
  `tools/entrenamiento_remoto.py informe`.
- RF-50: `destilacion_integral.predicciones_de` (solo en la vía de Colab) y la curva de `tools/madrl_entrenar.py`.
- Puertas: las existentes de cada familia (047/070 asistente, 045/071 PINN y gemelo, 089 pronóstico, 074/114 MASAC).

## Decisiones

- El cuaderno se abre desde GitHub en la revisión exacta (`colab.research.google.com/github/…/blob/<commit>/…`) y no
  subiendo el fichero local: garantiza que el código de Colab es el instalado. Descartado: subir el `.ipynb` a mano.
- Los datos van por el Drive privado del operador y nunca por GitHub. Descartado: un almacén propio en la nube.
- El paquete se escribe en la carpeta de Google Drive de escritorio (`G:/Mi unidad/ConverterSmartGrid/colab`, o la de
  `CSG_DRIVE_COLAB`), que Drive sincroniza solo y Colab monta en `/content/drive/MyDrive/ConverterSmartGrid/colab`.
  Descartado por ahora: subir por la API de Drive de la 109, que pide el OAuth real que quedó parado (no bloquea: la API
  puede añadirse después como otro destino).
- El cuaderno no trae un entrenamiento propio: ejecuta las mismas órdenes de `tools/` que el equipo (RF-16), así que el
  resultado de Colab y el local se comparan y se examinan igual.
- La evaluación es siempre local, frente a conjuntos sellados que no salen. Descartado: evaluar en Colab.
- Web sin rutas (RF-24 a RF-32): el dataset se resuelve en el servidor; la petición solo dice la familia y, en MADRL, el
  proyecto. Descartado: seguir pidiendo la carpeta, que obligaba al operador a saber dónde deja cada guion su salida.
- Estudio (RF-35 a RF-49): la estadística vive en el proyecto y no en el cuaderno, así el equipo recalcula lo mismo
  al traer los candidatos. Descartado: escribir el estudio en celdas del cuaderno, que no se probaría ni se repetiría
  aquí. El bootstrap remuestrea series (o filas del intérprete) enteras con una semilla fija; Diebold–Mariano va sobre
  el error diario con h = 7 porque los errores de un mismo origen están correlacionados a lo largo de la semana.
  Descartado: Diebold–Mariano instante a instante, que con 2 880 pasos correlacionados da valores p falsos.
- Cuaderno en cola (RF-34): cada paquete cambia el código a su revisión y vuelve a importar el módulo de Colab desde ella
  (se quitan de `sys.modules` los del proyecto), así una cola mezcla paquetes de revisiones distintas sin que uno entrene
  con el código de otro. Descartado: un núcleo nuevo por paquete, que Colab no permite desde una celda.

## Pruebas

- Sintéticas: manifiesto con huellas; rechazo por huella o revisión distintas; los sellados nunca en el paquete; el
  cuaderno sin salidas; anonimización por tipo con nombres sintéticos.
- Doble de Drive (como 109) para subir y traer sin red.
- Real: un ensayo corto en Colab Pro con un dataset pequeño, medido, y un candidato traído que pasa o no sus puertas.

# Plan 116 — Antecedentes vigentes de VAD, VNR y PIDE

Estado: aprobado (2026-12-03)

## Módulos

- `src/convertersmartgrid/dominio/antecedentes.py` (RF-7 a RF-11, RF-14; y 072:RF-79, RF-81 a RF-86): puro, sin E/S.
  La comparación de cifras con su tolerancia y su causa, la tabla de costos con referencia, la familia de una obra por
  sus palabras, las obras vinculantes de un PIDE aprobado y la reproducción de una cartera.
- `src/convertersmartgrid/aplicacion/antecedentes.py` (RF-1 a RF-6, RF-12, RF-16, RF-17; 072:RF-77, RF-78, RF-80): el
  catálogo en `<espacio>/fuentes/antecedentes.json` (junto al índice de `fuentes_empresa`, con su huella, su escritura
  atómica y su regla de vigencia por periodo), la lectura de la configuración local, la verificación de la huella, la
  lectura de celdas de un libro de cálculo y de la cartera de un PIDE con el lector común (`demanda_medida.abrir_libro`),
  las cifras del resultado del VAD y de los formatos del VNR, y los fragmentos citables para el asistente.
- `src/convertersmartgrid/adaptadores/antecedentes.py` (RF-13, RF-15): el libro de la comparación (openpyxl), las cifras
  del informe del estudio (`adaptadores/vad/informes.Cifra`) y los episodios de las carteras con la interfaz pública de
  `coordinacion_agentes` (`procedencia`, `ESQUEMA_EPISODIO`, `AlmacenEpisodios`), sin tocar su código.
- `tools/antecedentes.py` (RF-6, RF-13, RF-15; 072:RF-85): registrar, listar y verificar; leer una cartera; reproducir
  un PIDE contra una propuesta; comparar un libro nuevo con el vigente; y dejar los episodios.
- `config/antecedentes.example.json` (RF-6, RF-17): el ejemplo sin datos; el real, `config/antecedentes.json`, es local.
- `src/convertersmartgrid/adaptadores/expediente_pide_publicado.py` (RF-25, RF-26): el expediente publicado de un PIDE.
  Recorre sus carpetas y ZIP (directorio central, sin extraer), reconoce cada formato F01 a F15 por el nombre de su
  fichero, abre cada uno con el lector común (`demanda_medida.abrir_libro`, python-calamine, solo lectura; el miembro de
  un ZIP, en memoria) y guarda de cada hoja su tamaño y su primera fila con datos; la cartera, con
  `antecedentes.leer_cartera` (072:RF-77, RF-80); los modelos de DIgSILENT, por su huella, sin abrirlos. Lo que falta o
  no se abre es un hueco con su motivo. Un .rar se extrae antes, fuera de git, a una carpeta que se añade a las rutas.
  Descartado: reconocer un formato por el nombre de su hoja (lo publicado con otro nombre no es el formato de la norma)
  y un lector de libros propio.

## Decisiones

- **Un índice aparte en la carpeta de fuentes, no una fila de `fuentes.json`.** `Fuente` se construye con `**fila` y una
  clave nueva rompería la lectura de las fuentes ya registradas en los espacios; tampoco se copian expedientes de cientos
  de MB al espacio (RF-2). Descartado: ampliar `Fuente` con campos opcionales y una ruta externa (cambia el contrato de
  todos los lectores de `fuentes_empresa`).
- **Reutilizar el dataset PIDE existente, no duplicarlo.** `output/pide_dataset/<empresa>` ya trae el sha256 de cada
  fichero de los expedientes en su `manifest.jsonl`; la herramienta lo usa para comprobar la huella declarada sin
  rehacer el corpus (decisión del encargo: «no dupliques el dataset»).
- **Los episodios de un PIDE no llevan la etiqueta `motor_nativo`.** `madrl_politica` solo aprende de esa etiqueta: una
  obra de un consultor no es una medida de DIgSILENT. Descartado: un tipo de episodio nuevo en `TIPOS_EPISODIO`, que es
  código de la card de los agentes (interfaz para el integrador, en la entrega).
- **Comparación por clave, no por posición.** Cada celda declarada lleva su clave (sistema y concepto, o formato e ítem):
  un libro con otra disposición se compara igual.

## Pruebas

`tests/test_antecedentes.py`, sintéticas con empresas y cifras inventadas (RF-1 a RF-17; 072:RF-77 a RF-86), y una de
datos reales que lee `CSG_ANTECEDENTES` (la configuración local) y lee la cartera del PIDE aprobado con su total de
control. `tests/test_expediente_pide_publicado.py` (RF-25, RF-26): expedientes inventados y la real, con los
expedientes de la configuración local de `CSG_EXPEDIENTES_PIDE`.

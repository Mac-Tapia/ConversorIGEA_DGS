# Entrenamientos en Colab: qué lanzar y qué esperar

Spec 113 (RF-91). Lo que dice cada tarea lo da el código (`entrenamiento_remoto.TAREAS_COLAB`); esta guía lo resume.

## Antes de abrir Colab

1. Integra y sube a GitHub la revisión con la que vas a preparar: Colab clona esa revisión exacta (RF-2).
2. En la web: Asistente → «Entrenar en Colab Pro» → «Abrir en Colab» sube todas las familias listas y abre el cuaderno
   (RF-165, RF-166). Una sola: «Detalle por familia» → «Entrenar en Colab» en su fila. Para la 089 T18, el pronóstico;
   para la 114 T7 y T27, MADRL de Pisco; para la 114 T21, MADRL y MASAC de cada sistema; y así según la tabla.
3. Espera a que Drive para escritorio sincronice `ConverterSmartGrid/colab/paquetes`.
4. No cambies la revisión de la web hasta traer los candidatos: «traer» rechaza los de otra revisión (RF-10).

## En Colab

- Todo: «Entorno de ejecución → Ejecutar todo». La celda 4.0 entrena lo pendiente en el orden de dependencias que da el
  código (`entrenamiento_remoto.ORDEN_COLAB`, RF-169, RF-170) y la introducción del cuaderno lo escribe con su porqué;
  las celdas 4.1 a 4.5 y las de la sección 6 son anexo y dicen después que no queda nada.
- Una tarea sola: ejecuta las celdas 1 a 4 y después la celda de la tarea, en la sección 6.
- Si la sesión se corta, vuelve a ejecutar: se retoma desde Drive.

## Por tarea

GPU: la H100 (80 GiB) en todas (113:RF-33, usuario, 2026-12-06: «todos deberían lanzarse en H100»); nada se entrena en la
GPU del equipo (113:RF-94). Con menos de 38 GiB no se aplican los ajustes de GPU grande (RF-74) y se entrena una sola
semilla; una T4 sirve solo para probar que la celda arranca. Tiempos medidos en la A100 del 28-11 al 01-12, con las
semillas a la vez: en la H100 son un techo.

Cuándo reentrenar (113:RF-95 a RF-97): la web lo recomienda en el panel «Entrenar en Colab Pro» solo cuando la familia
tiene datos nuevos suficientes, el modelo en uso lo necesita (no hay, falla en lo nuevo o tiene más de 180 días) y pasaron
7 días desde su último paquete; un paquete con el mismo dataset y el mismo código que el anterior no se sube.

| Tarea | Celda | GPU | Tiempo | Antes | Qué esperar en Drive (`candidatos/`) |
| --- | --- | --- | --- | --- | --- |
| 089 T18 | 089 T18 | H100 | 2 a 3 h | El lote L5 (iTransformer) integrado | `competicion.json` de `cabecera_kW` y `cabecera_kVAR` con iTransformer y su paso por origen |
| 113 T7 | 113 T7 | H100 | 35 min | Corpus de redacción sellado (072 T9b) | Adaptador QLoRA por semilla, con `tiempos.json` |
| 113 T26 | 113 T26 | H100 | 3 a 4 h | — | La celda dice unidades a la vez e hilos; primer origen de N-HiTS < 1322 s en `registro.txt`. Para RF-82, interrumpir la celda: no arranca nada más |
| 113 T28 | 113 T28 | H100 | La de la celda que se ejecute | Una celda de entrenamiento ejecutada | `uso_recursos.csv`, una fila por minuto |
| 113 T29 | 113 T29 | H100 | 35 min | Corpus de redacción sellado | `registro.txt` sin «couldn't connect to huggingface.co» |
| 113 T30 | 113 T30 | H100 | 20 a 30 min | Paquete de MASAC con la revisión vigente | `candidato.json` con `ajuste_gpu` «--episodios 1000 …» |
| 114 T7 | 114 T7 | H100 | 1 a 3 h | Paquete de obras de Pisco | `modelo/` de MAPPO-GAT para `madrl_puerta.py` |
| 114 T21 | 114 T21 | H100 | 3 a 5 h | Paquetes de MADRL y MASAC de los cuatro sistemas | Un candidato por paquete y semilla; el ciclo de la 050 lo examina |
| 114 T27 | 114 T27 | H100 | 1 a 3 h | Episodios de la escalera de Pisco (114 T16) en el almacén del agente | `resultado.json` con `imitacion` y `metricas.csv` por iteración |
| 070 T28 | 070 T28 | H100 | 2 h | Paquete del intérprete con validación cruzada | `validacion_colab.json` y `resumen.json` |
| 050 T4b | 050 T4b | H100 | 8 a 12 h (una o varias sesiones) | Paquetes de todas las familias | Todos los candidatos; el equipo los publica como conjunto |
| 072 T9b | 072 T9b | H100 | 35 min | Revisión humana del corpus registrada y sellado otra vez | Adaptador QLoRA; la puerta local examina con la prueba sellada |

## Al terminar

- Con la web abierta, lo nuevo de Drive se trae solo y la puerta local lo examina (RF-88); si no, «Traer los
  candidatos». Nada se activa sin su puerta.
- La última celda deja `informe_colab.html` e `informe_colab.json` con el estudio de la corrida (RF-35).
- Si una unidad falló: `candidatos/<paquete>_error.txt` y su `registro.txt`.

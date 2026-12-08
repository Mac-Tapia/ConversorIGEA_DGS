# Spec 116 — Antecedentes vigentes: el VAD, el VNR y el PIDE nuevos parten del aprobado

Estado: aprobada (2026-12-03: falta T5 y T6, la comparación con los archivos reales del VAD y del VNR vigentes) · Fecha: 2026-12-03 · Origen: orden del usuario del 2026-12-03

## Contexto y objetivo

El usuario, 2026-12-03: «también el VAD existe actual, como el VNR; en base de eso, al trabajar uno nuevo se debe tomar
como referencia los cálculos y los archivos; y el PIDE también existe: existen dos PIDE de [la empresa de referencia],
eso debes usar, busca las obras».

Hasta hoy cada estudio (VAD de la spec 108, VNR de la Guía, 108:RF-20 a RF-25, y PIDE de la 072) se calculaba desde
cero. El conversor guardaba las fuentes de la empresa por clase, periodo y huella (`fuentes_empresa`, memoria «ficheros
reemplazables por periodo»), pero no sabía cuál de ellas era el estudio **aprobado** del que parte el siguiente, ni lo
comparaba con él. La 108 lo excluía expresamente («copiar resultados de estudios anteriores: solo se aprende su
estructura»); esta spec no copia: toma el vigente como **referencia rotulada** y obliga a que cada diferencia con él tenga
su causa. La 108 está cumplida y no crece; esta spec la cita.

El inventario de lo que hay en disco (fuera de git, `D:/csg/PM_IMPL/ANTECEDENTES/inventario.md`) halló: las carteras de
obras de los dos PIDE de la empresa de referencia (el de 2021 y el de 2026), el inventario VNR de la última fijación como
base de datos VNR-GIS, y que los libros de cálculo del VAD vigente de esa empresa no están descargados (sí los de otra
empresa del mismo proceso, que valen como plantilla de estructura). Las obras del PIDE como vinculantes y su
reproducción son de la 072 (072:RF-77 a RF-86); esta spec da el catálogo de antecedentes que las alimenta.

## Usuarios / actores

Ingeniero de planificación o de regulación de cualquier distribuidora, desde la web o el CLI; el asistente y los agentes,
que leen los antecedentes con su cita; el revisor que coteja un estudio nuevo con el aprobado.

## Requisitos funcionales (EARS)

### Catálogo de antecedentes

- RF-1: EL SISTEMA guardará cada antecedente de un entregable (PIDE, VAD o VNR) con su entregable, su periodo, la empresa
  de su procedencia, su rol (aprobado, anterior o referencia), su sha256 y la ruta configurada en el equipo, en el
  registro de fuentes del espacio, fuera de git.
- RF-2: CUANDO se registre un antecedente, EL SISTEMA calculará el sha256 de los bytes leídos y no copiará el fichero al
  espacio.
- RF-3: SI un antecedente registrado ya no está en su ruta o su sha256 cambió, ENTONCES EL SISTEMA lo dirá con su ruta y
  su huella registrada, y no lo usará como referencia.
- RF-4: CUANDO se registre un antecedente aprobado de un entregable y una empresa, EL SISTEMA lo marcará vigente y dejará
  el aprobado de un periodo anterior como antecedente no vigente, sin borrarlo.
- RF-5: CUANDO se pida la referencia de un entregable y una empresa, EL SISTEMA dará el aprobado vigente; SI no hay
  ninguno, ENTONCES lo dirá y el estudio seguirá sin referencia.
- RF-6: EL SISTEMA registrará los antecedentes desde un fichero de configuración local con una herramienta de línea de
  órdenes, y el ejemplo versionado de ese fichero no tendrá datos de ninguna empresa.

### Comparación con el vigente

- RF-7: CUANDO se compare un cálculo nuevo con el archivo de cálculo vigente, EL SISTEMA leerá las celdas de resultado
  declaradas en el antecedente y dará de cada una el valor vigente, el nuevo, la diferencia y su estado: igual, con causa
  o sin causa.
- RF-8: EL SISTEMA dará por igual una cifra cuya diferencia relativa no pase la tolerancia declarada, y sin tolerancia
  declarada, 1e-6.
- RF-9: SI una diferencia no tiene causa declarada, ENTONCES EL SISTEMA la marcará «sin causa» y la comparación no dirá
  que el cálculo reproduce el vigente.
- RF-10: EL SISTEMA dará nombradas las cifras del vigente que el cálculo nuevo no tiene y las del nuevo sin pareja en el
  vigente, nunca como cero.
- RF-11: CUANDO se arme la tabla de módulos y costos de un VAD nuevo, EL SISTEMA partirá de los del VAD vigente y aceptará
  un módulo o un costo distinto solo con su causa (nueva resolución de costos, nuevo inventario, cambio de sector
  típico o de norma); sin causa, se queda el vigente y se dice.
- RF-12: EL SISTEMA convertirá el resultado del VAD (por sistema y concepto) y los formatos del VNR (por formato e ítem)
  en cifras con la misma clave que las celdas declaradas del vigente.
- RF-13: CUANDO se emita la comparación de un VAD o un VNR nuevo con su vigente, EL SISTEMA escribirá un libro con cada
  cifra, su diferencia y su causa, y un resumen con cuántas son iguales, con causa y sin causa, y lo dará también como
  cifras del informe del estudio, cada una con su origen.
- RF-14: EL SISTEMA rotulará cada cifra que se tome del vigente con su origen («antecedente», el entregable, el periodo y
  la huella del archivo).

### Agentes y asistente

- RF-15: EL SISTEMA dará a los agentes las obras de cada PIDE registrado como episodios de su almacén, separados por
  fuente y empresa, con la procedencia «pide_aprobado» o «pide_anterior» y sin la etiqueta del motor nativo, para que
  sirvan de casos de reproducción y no entrenen como medida de DIgSILENT.
- RF-16: EL SISTEMA dará al asistente cada antecedente y cada obra de un PIDE registrado como fragmento citable con su
  entregable, su periodo, su empresa, su fichero, su hoja y su fila.
- RF-17: EL SISTEMA no tendrá en el código, en las pruebas ni en la configuración versionada el nombre, el periodo ni las
  rutas de los antecedentes de una empresa (constitución P13, MEJ7-NOMBRES).
- RF-18: (usuario, 2026-12-08: «descarga las resoluciones de sanción con sus multas y los cálculos de las multas; de todas
  las empresas del PIT, VNR y VAD, para hacer un dataset sólido con datos históricos para entrenar todos los componentes
  de la arquitectura de inteligencia artificial»; «para todas las empresas distribuidoras: el conversor es universal y los
  de inteligencia artificial deben operar para todas las empresas») EL SISTEMA reunirá, para todas las distribuidoras y
  todos los periodos, el corpus regulatorio público de Osinergmin: los procesos del PIT (aprobaciones, modificaciones,
  formatos F-100 a F-400), su supervisión (estado de cada elemento por mes: en servicio, concluido sin acta, en ejecución,
  sin avance, y los factores de demora), las liquidaciones anuales (actas de alta y de baja), los procesos del VAD y del
  VNR (VNR-GIS por empresa), y las resoluciones de sanción de la supervisión y del TASTEM con su multa, su fórmula y su
  memoria de cálculo. Cada fichero con su URL, fecha, tamaño y huella, sin descargarlo dos veces; un fichero a la vez y
  sin enviar nada del usuario. De él armará un dataset tabular por empresa, área de demanda, periodo y elemento (obra,
  módulo, año previsto, año real, retraso, estado, sanción) que alimenta a todos los componentes de IA (agentes, oráculo,
  pronóstico, asistente), anonimizado para Colab (113:RF-6).
- RF-19: Ningún componente de IA se entrena ni se valida con una sola empresa: el dataset de RF-18 se parte por empresa
  (las de prueba fuera del entrenamiento) para medir que la política vale para cualquier distribuidora.

## Requisitos no funcionales

Universal: cualquier distribuidora, cualquier periodo; las pruebas usan empresas y cifras inventadas, y las de datos
reales leen la configuración local por `CSG_ANTECEDENTES`. Ningún fichero de una distribuidora entra en git.

## Casos límite

Un antecedente movido de carpeta (otra huella o ninguna). Dos aprobados del mismo entregable y periodo (el último
registrado es el vigente). Un vigente sin celdas de resultado declaradas (la comparación lo dice y no compara). Un VAD
cuyo archivo de cálculo vigente no está descargado (sin referencia, y se dice).

## Fuera de alcance

Descargar de la página del regulador los archivos de un proceso (se registran cuando están en disco). Declarar un
estudio «aprobado». Restaurar bases VNR-GIS: lo hace la vía de las specs 023 y 080. El código de los agentes
(`coordinacion_agentes`), de la card de los agentes: esta spec solo usa su interfaz pública.

## Criterios de finalización

Cada RF citado por una prueba (`grep "116:RF-"`), y la comparación real de un VAD y un VNR con sus vigentes registrados.

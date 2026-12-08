---
name: convertersmartgrid-lecciones
description: >-
  Lecciones aprendidas del conversor ConverterSmartGrid en las corridas reales (Pisco, Nasca, Ica, Chincha) y en su
  integración: cómo correr un sistema en DIgSILENT por la web, cómo leer su cuadre y su diagnóstico, qué hacer cuando no
  converge, cómo integrar sin tirar la máquina y cómo llevar cada lección a los agentes (MADRL). Usar ANTES de lanzar
  tools/sistema_web.py, de integrar ramas o de entrenar agentes, y al cerrar cada corrida para añadir la lección nueva.
---

# Lecciones aprendidas (mejora continua)

Cada fallo real deja aquí su lección, con el caso que la motivó, en el mismo cambio que la corrige. Una lección que
cambia el código entra además como RF con su prueba (spec 081: cada fallo, una comprobación permanente) y, si afecta a
lo que deciden los agentes, como regla del registro común `dominio/reglas_conversor.py` (114:RF-108): la escalera y los
agentes aprenden lo mismo.

## Correr un sistema en DIgSILENT

- Siempre por la web con `tools/sistema_web.py`, como el operador; nada de guiones que repitan la API.
- Dos pasos por sistema (Pisco, 07-12): (1) calibración con la máxima propia del año y las fijas coincidentes
  (`--maxima propia --criterio-fijas coincidente`), estudios, cuadre y diagnóstico; (2) el libro de cargas en bloque y
  «Con proyecto» (`--proyecto P --con-proyecto <alimentadores calibrados> --cargas-nuevas <libro>`).
- Un solo `sistema_web.py` por espacio: dos a la vez importan el mismo alimentador y se borran el proyecto (el conversor
  lo rechaza). Sistemas del mismo espacio (Nasca, Ica, Chincha) van en cadena; sistemas de espacios distintos, a la vez.
- Recalibrar solo el proyecto vinculado y calibrado (el de más calibraciones aplicadas recientes); nunca
  `--recalibrar-todo` sin orden: la huella (028:RF-47) salta lo ya calibrado.
- La recalibración solo escala demandas (101:RF-21); un libro nuevo con «Con proyecto» hecho solo se aplica y se
  verifica (042:RF-152); desde cero, la escalera. Obras solo si hay problemas y solo por la escalera.
- Un registro de cadena nuevo (`--registro-cadena`) obliga a recalcular el cuadre; con el mismo, se retoma lo hecho.

## Cuadre y diagnóstico

- El cuadre toma la última calibración de cada alimentador del mismo año de casos, en cualquier ejecución
  (091:RF-42, RF-44; Nasca 07-12: 12 de 13 salían «sin máxima calibrada» tras recalibrar uno aparte).
- Con una central en el tramo se cuadra por zonas, no contra la máxima entera (091:RF-43; NA205 salía al −83,6 %).
- «Sin flujo del sistema» en el cuadre = los estudios no incluyeron ese alimentador: mirar los avisos del plan.

## Cuando no converge

- No converger es un error del conversor, nunca un resultado: leer primero el `historial` de DIgSILENT en el informe,
  aislar con sus mensajes y corregir el conversor (oráculo antes de importar, 057; transformadores que impiden
  converger, 101). Los agentes aprenden esas correcciones (tarjeta c10 de la 114).

## Integrar sin tirar la máquina (07-12)

- Una puerta de commit a la vez: dos puertas, nueve agentes y DIgSILENT dejaron la web sin memoria y cortaron la
  escalera de Nasca. Antes de lanzar algo pesado, mirar la memoria libre.
- Ninguna puerta de commit mientras DIgSILENT corre una escalera (07-12, segunda caída: el servidor de DIgSILENT ocupa unos 2 GB; con una puerta y los agentes, la web no pudo reservar 512 MB y cortó el «Con proyecto» de Nasca otra vez). Las puertas, entre corridas.
- La web del puerto 8765 la usa el operador: no reiniciarla sin decirlo; si cae, levantarla y retomar la cadena.
- Commits solo por `cola_puerta.ps1`, con los ficheros en el índice por su ruta; no editar el árbol mientras su
  puerta corre.
- Regenerar el catálogo y el C4 después de poner los ficheros nuevos en el índice (el generador usa `git ls-files`); las
  pruebas de las imágenes del C4 redibujan en la primera corrida y pasan en la segunda.
- Ningún nombre real de distribuidora en src, tests ni specs; ningún `@import` en `styles.css` (086:RF-21).
- Revisar cada entrega de subagente (diff, pruebas, corrección) antes de integrarla; nada aparcado.

## Medidores de cabecera (08-12)

- Toda lectura de una hoja de medidor aplica su corrección: la registrada del medidor (039:RF-26, registro común de la
  empresa, RF-39) y, sin ella, la regla del perfil por prefijo de alimentador (039:RF-57; por defecto factor 1). Nada
  lee en crudo por olvido: `Cabecera` las aplica sin que se las pasen (RF-56) y una prueba permanente lo vigila. El
  pronóstico, el crecimiento, el valle y el instante del sistema leían los LL de Nasca diez veces más altos.
- La corrección se ve en la web junto a la máxima y en el `objetivo` del informe de calibración; si una calibración
  sale fuera de escala, mirar primero ahí y en el balance (RF-43, RF-49, RF-50), no buscar obras.
- Las reglas de una empresa viven en su perfil; el código no nombra empresas ni alimentadores (constitución P13).

## Retomar sin repetir (08-12)

- Un alimentador que falla en la escalera no tumba a los demás (042:RF-156); su resultado se guarda en cuanto termina,
  con su huella, y la retoma no lo repite. Antes, NA203 falló tras 4 h y se perdieron LL202, LL204 y NA102.
- Tras el bloque, el que cumple la norma sin obras solo se verifica (042:RF-155): verificar antes de subir la escalera.
- Con un estudio fallido, el cuadre y el diagnóstico se calculan igual (091:RF-46; Ica, 08-12).
- Nada en la web recorre todas las ejecuciones de un espacio en cada consulta: índice guardado en el espacio
  (091:RF-45; la web cayó con MemoryError leyendo 467 informes). Lo que crece con los proyectos se indexa.
- Un proceso que vive horas se recicla: el servidor de DIgSILENT llegó a 3,6 GB en la escalera y tumbó la web; ahora se
  cierra entre órdenes al pasar de 2 500 MB (019:RF-29).
- Un solo criterio de norma: la verificación tras el bloque juzgaba solo media tensión y el diagnóstico también la BT;
  LL202, LL203 y NA101 pasaban como «en norma» sin estarlo (042:RF-155). Decidir y diagnosticar con la misma medida.

## Llevar la lección a los agentes

- Toda regla nueva del conversor entra en `reglas_conversor.REGLAS` con su cita y una prueba que la nombre por su id; su
  huella cambia y una política entrenada con otra huella no se usa (114:RF-113).
- Lo que el conversor no da por bueno (no cuadra, sin diagnóstico, no converge, obra en una recalibración) no entrena.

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
- «Con proyecto» que no converge antes de ninguna obra (Ica, 08-12) hace fallar todas las variantes de la escalera: la
  corrección es física y con su costo (transformador de SED, sección o terna, regulador, bancos, transferencia en un
  punto de maniobra, alimentador o SET nueva), primero en los alimentadores cuyas cargas no caben (087:RF-76 a RF-82).
  Ajustar el solucionador o apartar cargas no cuenta como corrección; sin partida convergida, el resultado es
  `sin_validar`, nunca «cumple».
- Un cambio en `services.py` o en la web no llega a una corrida en marcha: la web cargó el código viejo. Reiniciarla
  (avisando al operador) antes de relanzar.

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
- Las pruebas de todas las sesiones y agentes pasan por `turno_pytest.ps1`, en cola por orden de llegada (08-12: una
  corrida esperó 30 min porque otras tomaban el cerrojo antes); mirar la memoria libre antes de lanzar más agentes.
- Fusionar entregas con tres vías por fichero, con los finales de línea normalizados; dos agentes que escriben el mismo
  lector se unifican antes de integrar (VNR, 08-12: 13 choques por lectores duplicados).
- Nada se descarga sin permiso expreso del usuario, ni por un agente: una norma que falta se pide, y la descargada se
  guarda con su huella y su origen.
- Escribir JSON siempre con `publicar_duradero` (001:RF-5): dos entregas del 08-12 escribían con `write_text`.
- Copiar un worktree para un subagente: el `.git` de un worktree es un fichero, y `robocopy /XD .git` no lo excluye
  (09-12: el `git init` y el commit de las copias fueron al worktree de integración; se deshizo con `update-ref` y
  `read-tree`). Borrar ese fichero en la copia y comprobar `git rev-parse --absolute-git-dir` antes de escribir.
- En PowerShell, `[IO.File]` resuelve una ruta relativa contra el directorio del proceso, no contra `Set-Location`
  (09-12: escribió el `config/entrega.json` del checkout principal). Rutas absolutas siempre.
- Una prueba en verde no prueba que el flujo use el módulo: 31 módulos solo los importaban las pruebas (009:RF-19). Y un
  paquete que el entorno de desarrollo trae por otra vía no está en el instalador (086:RF-186).
- Trabajar sobre lo vigente (09-12): antes de repartir trabajo, comparar la base con el árbol de integración y con lo
  que otra sesión dejó en el checkout principal; unir lo nuevo de cada lado, sin pisar ninguno.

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
- Antes de «recalibrar lo que no cuadra», leer por qué no cuadra: en Ica (08-12) SM220, TA124 y SM119 tienen un solo
  cliente fijo que mide tanto como su cabecera; con sus pérdidas, la cabecera nunca da la máxima. Recalibrar con la
  misma medida da lo mismo (la huella de la 028 lo saltaba). Es diferencia de medidores y se dice así (091:RF-48).

## Oráculo frente a DIgSILENT (09-12)

- Un falso factible se busca en lo que DIgSILENT hizo, no en el flujo: NA203 (Nasca) tenía 102 de los 140 de la
  concordancia, todos con la mitad «X(1)» de un tramo partido por una carga nueva al 190 %. DIgSILENT graba la obra con las
  cargas apartadas y la lleva al tramo entero; el oráculo reforzaba las dos mitades (082:RF-110). Reevaluar con el grafo
  de la corrida (`oraculo_datos_*.json`) y el plan de cada tanda (`planes/escalera_evaluar_*.json`) reproduce el veredicto
  del oráculo sin DIgSILENT: así se ve la causa antes de tocar código.
- Lo que el oráculo no puede aplicar no cumple (082:RF-111), y una variante sin sortear no es un «no cumple» (RF-113).

## Expediente VNR-GIS (09-12)

- Toda vía de lectura del `.bak` elige sus tablas igual: la copia abierta en SQLite elegía sin contar filas y copiaba
  `Consolida_vnrMetradoAdaIE`, vacía, en vez de `vnrMetradoPreIE` (108:RF-75). Si una vía cambia una regla, las otras
  también.
- Cuadrar contra `vnrMetradoPreIE` subcomponente a subcomponente antes de dar por leído el expediente: las estructuras BT
  y los controles del AP se reparten por la red de su tramo (3106, 3107, 3206; 3105, 3205; 108:RF-150). 1501 es propio
  de VNR-GIS, fuera del Anexo 3 de la Guía: no se metra.
- Un código del Anexo 2 puede estar en varias filas (PX0801 en 1 D1, 3 A6.1, 3 A6.2 y 3 B6): la fila del formato sale
  del subcomponente del elemento, no de la primera del código; si no, el cotejo cuadra y el libro no (108:RF-150).
- Antes de comparar un VNR con otro, mirar las letras de tensión y los códigos del SICODI que se usa: el de los
  archivos de cálculo del VAD pone toda la BT con la letra X y no trae los códigos BT del expediente (AS01611…), así que
  el VNR queda sin total aunque el metrado esté entero. La comparación con el vigente se hace entonces por cantidades
  (116:RF-21) y lo que falta se dice.

## Llevar la lección a los agentes

- Toda regla nueva del conversor entra en `reglas_conversor.REGLAS` con su cita y una prueba que la nombre por su id; su
  huella cambia y una política entrenada con otra huella no se usa (114:RF-113).
- Lo que el conversor no da por bueno (no cuadra, sin diagnóstico, no converge, obra en una recalibración) no entrena.

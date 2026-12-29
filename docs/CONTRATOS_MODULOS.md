# Contratos de los módulos

Generado por `tools/generar_contratos_modulos.py` desde `src/convertersmartgrid/dominio/contratos_modulos.py` y la tabla de carriles de
`presentacion/web/jobs.py` (spec 002, RF-53 a RF-64). No se edita a mano: el gancho de commit lo regenera.

Rutas relativas a la carpeta del espacio. `<salida>/` es la salida de la ejecución activa (`runs/<id>/salida/`
o `salida/`); `<web>/` es la carpeta común de todos los espacios. `*` es parte de un nombre; una ruta que acaba
en `/` es una carpeta. Entregable: lo que se da a la empresa o al regulador.

## Resumen

| Módulo | Tipos de trabajo | Carriles | Recursos | Entradas | Salidas | Entregables |
| --- | --- | --- | --- | --- | --- | --- |
| [`conversion`](#conversion) | 8 | conversion | — | 4 | 24 | 1 |
| [`importacion`](#importacion) | 11 | digsilent | digsilent | 3 | 15 | 0 |
| [`escaneo`](#escaneo) | 3 | digsilent | digsilent | 1 | 6 | 0 |
| [`demanda`](#demanda) | 5 | demanda | — | 3 | 4 | 0 |
| [`calibracion`](#calibracion) | 5 | calibracion, recalibracion | digsilent | 3 | 13 | 0 |
| [`proyeccion`](#proyeccion) | 2 | gemelo | gpu | 4 | 4 | 0 |
| [`cargas_nuevas`](#cargas-nuevas) | 4 | cargas | digsilent | 2 | 7 | 0 |
| [`obras`](#obras) | 8 | obras | digsilent | 4 | 31 | 0 |
| [`estudios`](#estudios) | 9 | abierto, obras | digsilent | 2 | 12 | 0 |
| [`informes`](#informes) | 4 | obras | digsilent | 2 | 5 | 3 |
| [`corto_plazo`](#corto-plazo) | 1 | obras | digsilent | 4 | 2 | 2 |
| [`pide`](#pide) | 3 | planeamiento | digsilent | 8 | 4 | 1 |
| [`largo_plazo`](#largo-plazo) | 0 | — | digsilent | 5 | 1 | 1 |
| [`pit`](#pit) | 4 | planeamiento | digsilent | 16 | 3 | 1 |
| [`vad`](#vad) | 2 | planeamiento | — | 9 | 1 | 1 |
| [`vnr`](#vnr) | 3 | datos, planeamiento, red | red | 6 | 4 | 1 |
| [`gemelo`](#gemelo) | 5 | aprendizaje, gemelo | digsilent, gpu | 3 | 2 | 0 |
| [`agentes`](#agentes) | 1 | agentes | — | 2 | 1 | 0 |
| [`asistente`](#asistente) | 6 | asistente, control | gpu | 1 | 4 | 0 |
| [`aprendizaje`](#aprendizaje) | 5 | aprendizaje | gpu | 3 | 2 | 0 |
| [`correo`](#correo) | 1 | correo | red | 1 | 1 | 0 |
| [`nube`](#nube) | 5 | datos | red | 1 | 2 | 0 |
| [`plano`](#plano) | 1 | obras | digsilent | 1 | 2 | 0 |
| [`datos`](#datos) | 3 | datos | — | 1 | 1 | 0 |

## conversion

**Fuente y conversión.**

Tipos de trabajo: `load` (conversion), `diagnose` (conversion), `reconstruct` (conversion), `convert` (conversion), `convert_group` (conversion), `catalog` (conversion), `vnr_export_dgs` (conversion), `vnr_export_cymdist` (conversion).

Recursos: ninguno.

### Entradas

| Ruta | Origen | Clase | Obligatoria | Qué |
| --- | --- | --- | --- | --- |
| `entradas/` | operador | — | sí | los TXT, una .mdb o un paquete o .bak VNR-GIS (una fuente por vez) |
| `.subidas/` | operador | — | no | subidas por partes antes de pasar a entradas/ |
| `fuentes/perfil/` | fuentes | `perfil` | no | convenciones de la empresa: CRS, SED de medición, escala |
| `catalogo_corregido.xlsx` | operador | — | no | catálogo de parámetros corregido por el operador |

### Salidas

| Ruta | Formato | Entregable | Qué |
| --- | --- | --- | --- |
| `runs/*/source_manifest.json` | .json | no | huellas de la fuente de la ejecución |
| `runs/*/originales/` | carpeta | no | copia custodiada de la fuente |
| `runs/*/derivados/` | carpeta | no | modelo canónico VNR-GIS de la ejecución |
| `derivados/` | carpeta | no | red convertida del espacio (red.json, vnr/canonical.json) para los demás módulos |
| `conversiones.json` | .json | no | estado de la conversión por alimentador |
| `catalogo_corregido.xlsx` | .xlsx | no | catálogo corregido que usa la conversión |
| `<salida>/*.dgs` | .dgs | sí | un DGS por alimentador o por grupo |
| `<salida>/batch_manifest.json` | .json | no | OK o FAIL de cada alimentador del lote |
| `<salida>/*_geography.json` | .json | no | trazado GPS (010) |
| `<salida>/*_geography_validation.txt` | .txt | no | validación del trazado |
| `<salida>/*_validation.*` | .json/.txt | no | validación estricta del DGS |
| `<salida>/*_feeder_metadata.json` | .json | no | metadatos del alimentador |
| `<salida>/*_manifest.json` | .json | no | manifiesto de un grupo o red unida |
| `<salida>/*_preview.*` | .geojson/.html | no | vista previa |
| `<salida>/dataset_inventory.json` | .json | no | inventario del dataset cargado |
| `<salida>/reconstruction_report.json` | .json | no | informe de la reconstrucción |
| `<salida>/universal_source_audit.json` | .json | no | auditoría del contrato universal de fuentes (034) |
| `<salida>/catalogo_parametros.xlsx` | .xlsx | no | catálogo de parámetros exportado |
| `<salida>/plantilla_datos_empresa.xlsx` | .xlsx | no | plantilla de datos de la empresa |
| `<salida>/plantillas/` | carpeta | no | plantillas de entrada |
| `<salida>/cache/` | carpeta | no | caché de la conversión |
| `<salida>/.csg-stage-*/` | carpeta | no | publicación atómica en curso (regla 7 del motor) |
| `<salida>/sistema/` | carpeta | no | red unida por sistema (022) |
| `<salida>/anio0/` | carpeta | no | red del año 0 |

## importacion

**Importación, Caso base y sesión de DIgSILENT.**

Tipos de trabajo: `powerfactory` (digsilent, DIgSILENT), `system` (digsilent, DIgSILENT), `pf_projects` (digsilent, DIgSILENT), `pf_verificar_base` (digsilent, DIgSILENT), `pf_verificar` (digsilent, DIgSILENT), `pf_adoptar_fuente` (digsilent), `guiones_listar` (digsilent, DIgSILENT), `guion_ejecutar` (digsilent, DIgSILENT), `pfd_diagnostico` (digsilent, DIgSILENT), `sesion` (digsilent, DIgSILENT), `pf_borrar_copias` (digsilent, DIgSILENT).

Recursos: digsilent.

### Entradas

| Ruta | Origen | Clase | Obligatoria | Qué |
| --- | --- | --- | --- | --- |
| `<salida>/*.dgs` | modulo:conversion | — | sí | los DGS a importar |
| `fuentes/pfd/` | fuentes | `pfd` | no | proyecto .pfd de DIgSILENT para adoptar o diagnosticar |
| `pfd/` | operador | — | no | proyecto .pfd subido para su diagnóstico |

### Salidas

| Ruta | Formato | Entregable | Qué |
| --- | --- | --- | --- |
| `<salida>/*_caso_base.*` | .json/.txt | no | informe del Caso base con su huella (086:RF-13) |
| `<salida>/*_powerfactory_acceptance.*` | .json/.txt | no | aceptación de la importación |
| `<salida>/*_preflight.json` | .json | no | comprobación previa a importar |
| `<salida>/pf_proyectos.json` | .json | no | proyectos de DIgSILENT del espacio |
| `<salida>/aceptaciones/` | carpeta | no | informes de aceptación por invocación |
| `<salida>/aceptacion_*` | .json/.log | no | aceptación física de una carga |
| `<salida>/migracion_*` | .json | no | migración de un proyecto |
| `planes/verificar_*.json` | .json | no | plan de la verificación del Caso base |
| `<salida>/verificar_*.json` | .json | no | informe de la verificación |
| `planes/guion*_*.json` | .json | no | plan de un guion ejecutado desde la web |
| `<salida>/guion*_*.json` | .json | no | informe de un guion ejecutado desde la web |
| `planes/borrar_copias_*.json` | .json | no | plan del borrado de las copias de prueba (086:RF-150) |
| `<salida>/borrar_copias_*.json` | .json | no | informe del borrado de las copias de prueba |
| `pfd/` | carpeta | no | proyectos .pfd subidos |
| `workspace.json` | .json | no | el vínculo con el proyecto importado (campo del espacio) |

## escaneo

**Escaneo y cambios del operador.**

Tipos de trabajo: `pf_escaneo` (digsilent, DIgSILENT), `pf_traslado_operador` (digsilent, DIgSILENT), `pf_actualizar_red` (digsilent, DIgSILENT).

Recursos: digsilent.

### Entradas

| Ruta | Origen | Clase | Obligatoria | Qué |
| --- | --- | --- | --- | --- |
| `workspace.json` | modulo:importacion | — | sí | el proyecto importado y su vínculo |

### Salidas

| Ruta | Formato | Entregable | Qué |
| --- | --- | --- | --- |
| `planes/escaneo_*.json` | .json | no | plan del escaneo |
| `<salida>/escaneo_*.json` | .json | no | cambios del operador hallados (028) |
| `planes/traslado_operador_*.json` | .json | no | plan del traslado |
| `<salida>/traslado_operador_*.json` | .json | no | informe del traslado |
| `planes/actualizar_red_*.json` | .json | no | plan de la actualización de la red |
| `<salida>/actualizar_red_*.json` | .json | no | informe de la actualización de la red |

## demanda

**Demanda y máximas.**

Tipos de trabajo: `demanda_cabecera` (demanda), `demanda_comparar_fijas` (demanda), `demanda_clientes_index` (demanda), `demanda_cabecera_index` (demanda), `clientes_fijos_evolucion` (demanda).

Recursos: ninguno.

### Entradas

| Ruta | Origen | Clase | Obligatoria | Qué |
| --- | --- | --- | --- | --- |
| `fuentes/demanda/` | fuentes | `demanda` | sí | libros de cabecera, clientes y suministros |
| `fuentes/medicion/` | fuentes | `medicion` | no | medición de cabecera y de las SED |
| `demanda/` | operador | — | sí | libros de demanda subidos por tipo (104: se reconocen solos) |

### Salidas

| Ruta | Formato | Entregable | Qué |
| --- | --- | --- | --- |
| `demanda/` | carpeta | no | libros, índices y alias de medidores |
| `clientes_fijos/` | carpeta | no | evolución anual de los clientes fijos (105) |
| `<salida>/demanda_medida/` | carpeta | no | comparación de la demanda medida |
| `<salida>/pronostico/` | carpeta | no | dataset de demanda para el pronóstico |

## calibracion

**Calibración y recalibración.**

Tipos de trabajo: `ajuste_simular` (calibracion, DIgSILENT), `ajuste_aplicar` (calibracion, DIgSILENT), `ajuste_transformadores` (calibracion, DIgSILENT), `recalibrar` (recalibracion), `recalibrar_anios` (recalibracion, DIgSILENT).

Recursos: digsilent.

### Entradas

| Ruta | Origen | Clase | Obligatoria | Qué |
| --- | --- | --- | --- | --- |
| `demanda/` | modulo:demanda | — | sí | máximas y fijas en su instante |
| `workspace.json` | modulo:importacion | — | sí | el proyecto importado |
| `fuentes/medicion/` | fuentes | `medicion` | no | medición de cabecera |

### Salidas

| Ruta | Formato | Entregable | Qué |
| --- | --- | --- | --- |
| `planes/ajuste_cabecera_*.json` | .json | no | plan del ajuste por alimentador (y sus transformadores) |
| `<salida>/ajuste_cabecera_*.json` | .json | no | simulación y aplicación del ajuste |
| `<salida>/recalibrar_resumen_*.json` | .json | no | resumen de lo no calibrado (081:RF-21) |
| `planes/recalibrar_anios_*.json` | .json | no | plan de «Recalibrar por año» (030:RF-25) |
| `<salida>/recalibrar_anios_*.json` | .json | no | informes por año y caso de la recalibración |
| `planes/cancelar_*.flag` | .flag | no | aviso de cancelación al guion en curso |
| `planes/oraculo_datos_*.json` | .json | no | datos para el oráculo antes de calibrar (083) |
| `<salida>/oraculo_datos_*.json` | .json | no | informe del oráculo |
| `demandas_en_bloque/` | carpeta | no | demandas del bloque por proyecto |
| `transferencias_definitivas.json` | .json | no | SED trasladadas para siempre, por proyecto (098:RF-71) |
| `perfiles_sed/` | carpeta | no | mediciones por SED, indexadas por proyecto (118:RF-78) |
| `datos_empresa/` | carpeta | no | datos de la empresa por proyecto (máximas, fijas, transformadores) |
| `workspace.json` | .json | no | las calibraciones aplicadas por proyecto (campo del espacio) |

## proyeccion

**Proyección de la demanda (031).**

Tipos de trabajo: `gemelo_pronostico` (gemelo), `proyeccion_anual` (gemelo).
También corre dentro de: `pide`.

Recursos: gpu.

### Entradas

| Ruta | Origen | Clase | Obligatoria | Qué |
| --- | --- | --- | --- | --- |
| `fuentes/medicion/` | fuentes | `medicion` | sí | medición de cabecera |
| `fuentes/proyeccion/` | fuentes | `proyeccion` | no | proyección cargada por el operador |
| `planes/exogenas/` | operador | — | no | variables exógenas de la proyección |
| `workspace.json` | modulo:calibracion | — | no | la calibración aplicada y su año de medición |

### Salidas

| Ruta | Formato | Entregable | Qué |
| --- | --- | --- | --- |
| `planes/exogenas/` | carpeta | no | variables exógenas guardadas |
| `planes/proyeccion_anual/*/` | carpeta | no | evaluacion.json, proyeccion.json y vigente.json por proyecto |
| `planes/gemelo_*.json` | .json | no | plan de la lectura del gemelo |
| `<salida>/gemelo_*.json` | .json | no | lectura, tramos y escenarios del gemelo |

## cargas_nuevas

**Cargas nuevas y demandas por SED.**

Tipos de trabajo: `cargas_simular` (cargas, DIgSILENT), `cargas_aplicar` (cargas, DIgSILENT), `cargas_deshacer` (cargas, DIgSILENT), `mapa_cargas_digsilent` (cargas, DIgSILENT).

Recursos: digsilent.

### Entradas

| Ruta | Origen | Clase | Obligatoria | Qué |
| --- | --- | --- | --- | --- |
| `fuentes/cargas_nuevas/` | fuentes | `cargas_nuevas` | sí | libro de cargas nuevas de planificación |
| `planes/ajuste_cabecera_*.json` | modulo:calibracion | — | sí | la variación calibrada |

### Salidas

| Ruta | Formato | Entregable | Qué |
| --- | --- | --- | --- |
| `planes/cargas_pf_*.json` | .json | no | plan de las cargas en DIgSILENT |
| `<salida>/cargas_pf_*.json` | .json | no | simulación, aplicación y deshacer de las cargas |
| `<salida>/cargas_deshacer_*.json` | .json | no | lo que deshace una carga |
| `planes/ubicacion_cargas_*.json` | .json | no | plan de la ubicación de las cargas |
| `<salida>/ubicacion_cargas_*.json` | .json | no | ubicación de las cargas |
| `planes/reponer_cargas_*.json` | .json | no | plan para reponer las cargas |
| `<salida>/reponer_cargas_*.json` | .json | no | informe de reponer las cargas |

## obras

**Obras y escalera de «Con proyecto».**

Tipos de trabajo: `obras_bibliotecas` (obras, DIgSILENT), `obras_simular` (obras, DIgSILENT), `obras_aplicar` (obras, DIgSILENT), `obras_retirar` (obras, DIgSILENT), `obras_escalera` (obras, DIgSILENT), `obras_con_proyecto` (obras, DIgSILENT), `set_nueva_operacion` (obras, DIgSILENT), `transferencia` (obras, DIgSILENT).

Recursos: digsilent.

### Entradas

| Ruta | Origen | Clase | Obligatoria | Qué |
| --- | --- | --- | --- | --- |
| `fuentes/catalogo/` | fuentes | `catalogo` | sí | costos de las obras (CAPEX y módulos) |
| `fuentes/sicodi/` | fuentes | `sicodi` | no | costos estándar del SICODI |
| `planes/cargas_pf_*.json` | modulo:cargas_nuevas | — | sí | las variaciones con cargas |
| `planes/proyeccion_anual/*/` | modulo:proyeccion | — | no | la proyección vigente |

### Salidas

| Ruta | Formato | Entregable | Qué |
| --- | --- | --- | --- |
| `planes/obras_*.json` | .json | no | planes de las bibliotecas, simulación, aplicación y retiro |
| `<salida>/obras_*.json` | .json | no | informes de las obras |
| `planes/retirar_obras_*.json` | .json | no | plan para retirar obras |
| `<salida>/retirar_obras_*.json` | .json | no | informe del retiro |
| `planes/escalera_*.json` | .json | no | datos y evaluación de la escalera |
| `<salida>/escalera_*.json` | .json | no | informes de la escalera |
| `cargas_apartadas.json` | .json | no | cargas nuevas que el operador aparta, por proyecto (042:RF-201) |
| `planes/conjunto_*.json` | .json | no | datos y evaluación de un conjunto de obras |
| `<salida>/conjunto_*.json` | .json | no | informes del conjunto de obras |
| `planes/refuerzo_*.json` | .json | no | plan del refuerzo de la rama que recibe cargas trasladadas |
| `planes/anio_problemas_*.json` | .json | no | año en que aparecen los problemas |
| `planes/alimentador_nuevo_cumple_*.json` | .json | no | si un alimentador nuevo resuelve la zona (042) |
| `<salida>/alimentador_nuevo_cumple_*.json` | .json | no | informe del alimentador nuevo |
| `planes/oraculo_previo_*.json` | .json | no | déficit de la carga con el oráculo antes de la obra |
| `<salida>/oraculo_previo_*.json` | .json | no | informe del oráculo previo |
| `planes/oraculo_expreso_*.json` | .json | no | grafo de la zona para medir la troncal nueva con el oráculo |
| `<salida>/oraculo_expreso_*.json` | .json | no | informe del grafo de la troncal nueva |
| `<salida>/refuerzo_*.json` | .json | no | informe del refuerzo de la rama trasladada |
| `<salida>/anio_problemas_*.json` | .json | no | informe del año de los problemas |
| `planes/set_nueva_*.json` | .json | no | datos y operación de una SET nueva |
| `<salida>/set_nueva_*.json` | .json | no | informe de la SET nueva |
| `planes/transferencia*_*.json` | .json | no | plan de una transferencia de carga |
| `<salida>/transferencia*_*.json` | .json | no | informe de la transferencia |
| `planes/vecinos_*.json` | .json | no | alimentadores vecinos para transferir |
| `<salida>/vecinos_*.json` | .json | no | informe de los vecinos |
| `planes/trafo_set_*.json` | .json | no | transformadores de SET |
| `<salida>/trafo_set_*.json` | .json | no | informe de los transformadores de SET |
| `<salida>/alternativas_escalera.json` | .json | no | alternativas de la escalera |
| `<salida>/valle_de_obras.json` | .json | no | comprobación de las obras en valle |
| `<salida>/corto_plazo.json` | .json | no | obras de corto plazo |
| `workspace.json` | .json | no | las obras aplicadas por proyecto (campo del espacio) |

## estudios

**Estudios eléctricos.**

Tipos de trabajo: `estudios` (obras, DIgSILENT), `estudio` (obras, DIgSILENT), `protecciones_ajustes` (obras), `protecciones_capacidades` (obras, DIgSILENT), `protecciones_fallas` (obras, DIgSILENT), `datos_confiabilidad` (obras, DIgSILENT), `entradas_estudios` (obras), `estudio_abierto` (abierto), `calibracion_abierta` (abierto).

Recursos: digsilent.

### Entradas

| Ruta | Origen | Clase | Obligatoria | Qué |
| --- | --- | --- | --- | --- |
| `planes/obras_*.json` | modulo:obras | — | sí | las obras aplicadas |
| `fuentes/interrupciones/` | fuentes | `interrupciones` | no | histórico de interrupciones para la confiabilidad |

### Salidas

| Ruta | Formato | Entregable | Qué |
| --- | --- | --- | --- |
| `planes/estudios_*.json` | .json | no | plan de los estudios |
| `planes/estudio_*.json` | .json | no | plan de un estudio por caso |
| `<salida>/estudio*_*` | .json/.csv | no | resultados y violaciones de los estudios |
| `planes/casos_*.json` | .json | no | casos de estudio |
| `<salida>/casos_*.json` | .json | no | informe de los casos |
| `planes/protecciones_*.json` | .json | no | plan de las protecciones |
| `<salida>/protecciones_*.json` | .json | no | informe de las protecciones |
| `<salida>/protecciones/` | carpeta | no | ajustes de las protecciones |
| `planes/datos_confiabilidad_*.json` | .json | no | plan de la confiabilidad |
| `<salida>/datos_confiabilidad_*.json` | .json | no | datos de la confiabilidad (012) |
| `estudios/` | carpeta | no | estudios del motor abierto y su comparación con DIgSILENT (117) |
| `calibraciones_abiertas/` | carpeta | no | calibraciones con el motor abierto, sin DIgSILENT: informes y redes de sus casos (117:RF-12) |

## informes

**Informes de estudio.**

Tipos de trabajo: `informe_estudio` (obras), `informe_documentos` (obras), `informe_trafo_cargas` (obras, DIgSILENT), `informe_trafo` (obras, DIgSILENT).

Recursos: digsilent.

### Entradas

| Ruta | Origen | Clase | Obligatoria | Qué |
| --- | --- | --- | --- | --- |
| `<salida>/estudio*_*` | modulo:estudios | — | sí | lo que guardó la corrida de los estudios |
| `fuentes/perfil/` | fuentes | `perfil` | no | libro y plantilla del perfil (066) |

### Salidas

| Ruta | Formato | Entregable | Qué |
| --- | --- | --- | --- |
| `<salida>/informe_estudio_*` | .docx/.pdf/.xlsx/.json | sí | informe de estudio con su libro Excel |
| `<salida>/informe_trafo*` | .docx/.json | sí | informe de transformadores |
| `<salida>/imagenes_informe/` | carpeta | no | imágenes de los informes |
| `informes/` | carpeta | sí | informes archivados del espacio |
| `<salida>/reproduccion_*/` | carpeta | no | informe reproducido con lo que guardó su corrida (017:RF-160) |

## corto_plazo

**Factibilidad de suministro de una carga nueva.**

Tipos de trabajo: `informe_factibilidad` (obras, DIgSILENT).

Recursos: digsilent.

### Entradas

| Ruta | Origen | Clase | Obligatoria | Qué |
| --- | --- | --- | --- | --- |
| `fuentes/cargas_nuevas/` | fuentes | `cargas_nuevas` | sí | la carga nueva analizada |
| `fuentes/demanda/` | fuentes | `demanda` | sí | demanda medida del alimentador |
| `fuentes/catalogo/` | fuentes | `catalogo` | sí | costos de las obras |
| `entradas/` | operador | — | no | PDF del solicitante |

### Salidas

| Ruta | Formato | Entregable | Qué |
| --- | --- | --- | --- |
| `<salida>/informe_factibilidad_*` | .docx/.pdf/.xlsx/.json | sí | informe de factibilidad con su libro |
| `<salida>/factibilidad_*` | .docx/.pdf | sí | documento de factibilidad |

## pide

**PIDE (plan de inversiones en distribución).**

Tipos de trabajo: `pide` (planeamiento, DIgSILENT), `pide_encadenado` (planeamiento, DIgSILENT), `pide_demanda` (planeamiento, DIgSILENT).

Recursos: digsilent.

### Entradas

| Ruta | Origen | Clase | Obligatoria | Qué |
| --- | --- | --- | --- | --- |
| `fuentes/demanda/` | fuentes | `demanda` | sí | análisis del mercado |
| `fuentes/proyeccion/` | fuentes | `proyeccion` | sí | proyección de la demanda (F01) |
| `fuentes/interrupciones/` | fuentes | `interrupciones` | sí | F06 |
| `fuentes/catalogo/` | fuentes | `catalogo` | sí | costos de las obras |
| `fuentes/pide/` | fuentes | `pide` | no | PIDE vigente de la empresa |
| `planes/proyeccion_anual/*/` | modulo:proyeccion | — | sí | la proyección evaluada |
| `<salida>/corto_plazo.json` | modulo:obras | — | no | la obra de corto plazo y el año en que vuelve a fallar |
| `<salida>/pide*_*` | modulo:largo_plazo | — | no | el plan de largo plazo (F01 a F07) |

### Salidas

| Ruta | Formato | Entregable | Qué |
| --- | --- | --- | --- |
| `planes/pide_fuentes/` | carpeta | no | fuentes del PIDE de una corrida |
| `planes/pide*_*.json` | .json | no | plan del PIDE y del PIDE anual |
| `<salida>/pide*_*` | .json/.xlsx | sí | F01 a F15 del PIDE |
| `planes/proyeccion_anual/*/` | carpeta | no | vigente.json de la proyección que fija el PIDE |

## largo_plazo

**Plan de largo plazo.**

Tipos de trabajo: —.
También corre dentro de: `pide`.

Recursos: digsilent.

### Entradas

| Ruta | Origen | Clase | Obligatoria | Qué |
| --- | --- | --- | --- | --- |
| `fuentes/demanda/` | fuentes | `demanda` | sí | análisis del mercado |
| `fuentes/proyeccion/` | fuentes | `proyeccion` | sí | proyección de la demanda |
| `fuentes/interrupciones/` | fuentes | `interrupciones` | sí | calidad del suministro |
| `fuentes/catalogo/` | fuentes | `catalogo` | sí | costos de las obras |
| `planes/pide*_*.json` | modulo:pide | — | sí | el plan del PIDE con el horizonte del largo plazo (4 a 20 años) |

### Salidas

| Ruta | Formato | Entregable | Qué |
| --- | --- | --- | --- |
| `<salida>/pide*_*` | .xlsx | sí | F01 a F07 del plan de largo plazo |

## pit

**PIT (plan de inversiones en transmisión, 107).**

Tipos de trabajo: `pit_diagnostico` (planeamiento, DIgSILENT), `pit_expediente` (planeamiento, DIgSILENT), `pit_pfd` (planeamiento, DIgSILENT), `pit_f100` (planeamiento).

Recursos: digsilent.

### Entradas

| Ruta | Origen | Clase | Obligatoria | Qué |
| --- | --- | --- | --- | --- |
| `fuentes/perfil/` | fuentes | `perfil` | sí | área de demanda |
| `fuentes/proyeccion/` | fuentes | `proyeccion` | sí | demanda a 30 años del área |
| `fuentes/demanda/` | fuentes | `demanda` | sí | potencia desde la energía (F-103) |
| `fuentes/cargas_nuevas/` | fuentes | `cargas_nuevas` | sí | usuarios libres (F-113 a F-118) |
| `fuentes/sicodi/` | fuentes | `sicodi` | sí | costos estándar |
| `fuentes/red_area/` | fuentes | `red_area` | sí | red del área |
| `fuentes/alternativas/` | fuentes | `alternativas` | no | alternativas del PIT |
| `fuentes/pit/` | fuentes | `pit` | no | PIT vigente |
| `fuentes/f100_anterior/` | fuentes | `f100_anterior` | no | F-100 del periodo del .pfd base, que dice qué carga lleva cada barra (107:RF-242) |
| `fuentes/red_partida/` | fuentes | `red_partida` | no | obras ya aprobadas con su documento (107:RF-266) |
| `fuentes/f200/` | fuentes | `f200` | no | potencia instalada de cada SET (F-202) |
| `fuentes/f100/` | fuentes | `f100` | no | F-100 vigente, plantilla del periodo nuevo |
| `fuentes/exogenas/` | fuentes | `exogenas` | no | variables exógenas (F-104) |
| `fuentes/ventas/` | fuentes | `ventas` | no | ventas por año (F-105) |
| `fuentes/clientes/` | fuentes | `clientes` | no | clientes importantes del año base (F-113) |
| `entradas_pit/` | operador | — | no | libro de la red y proyección subidos para el PIT |

### Salidas

| Ruta | Formato | Entregable | Qué |
| --- | --- | --- | --- |
| `entradas_pit/` | carpeta | no | entradas del PIT subidas desde la web |
| `derivados/pit_f100/` | carpeta | no | F-100 del periodo nuevo, su estado por hoja y lo calculado |
| `expedientes_pit/` | carpeta | sí | F-001 a F-201, diagnóstico, alternativas y programa por área y periodo, con su estudio en DIgSILENT |

## vad

**VAD (estudio de costos de la empresa modelo, 108).**

Tipos de trabajo: `vad_empresa_modelo` (planeamiento), `vad_informe_definitivo` (planeamiento).

Recursos: ninguno.

### Entradas

| Ruta | Origen | Clase | Obligatoria | Qué |
| --- | --- | --- | --- | --- |
| `fuentes/perfil/` | fuentes | `perfil` | sí | sector típico |
| `fuentes/sicodi/` | fuentes | `sicodi` | sí | costos estándar |
| `fuentes/medicion/` | fuentes | `medicion` | sí | máxima demanda |
| `fuentes/interrupciones/` | fuentes | `interrupciones` | sí | calidad (6.11) |
| `fuentes/vad_caso/` | fuentes | `vad_caso` | sí | caso del VAD |
| `fuentes/tdr/` | fuentes | `tdr` | sí | términos de referencia |
| `fuentes/vad/` | fuentes | `vad` | no | VAD vigente |
| `<salida>/vnr/` | modulo:vnr | — | no | la anualidad del VNR |
| `planes/pide*_*.json` | modulo:pide | — | no | las obras por año de la última corrida del PIDE (pide_vad_v2) |

### Salidas

| Ruta | Formato | Entregable | Qué |
| --- | --- | --- | --- |
| `vad/` | carpeta | sí | estudio.json, Anexo 2 .xlsx e informe .docx por estudio |

## vnr

**VNR (Guía 232-2017) y publicaciones oficiales.**

Tipos de trabajo: `vnr_estudio` (planeamiento), `vnr_publications` (red), `vnr_download` (datos).

Recursos: red.

### Entradas

| Ruta | Origen | Clase | Obligatoria | Qué |
| --- | --- | --- | --- | --- |
| `derivados/` | modulo:conversion | — | sí | la red VNR-GIS convertida |
| `fuentes/perfil/` | fuentes | `perfil` | sí | sector típico |
| `fuentes/sicodi/` | fuentes | `sicodi` | sí | costos estándar CEIE |
| `fuentes/medicion/` | fuentes | `medicion` | sí | máxima demanda por SED |
| `fuentes/otro/` | fuentes | `otro` | no | franja corrosiva, inventario anterior y costos INE |
| `entradas/_vnr_downloads/` | operador | — | no | paquetes descargados de la distribuidora |

### Salidas

| Ruta | Formato | Entregable | Qué |
| --- | --- | --- | --- |
| `<salida>/vnr/` | carpeta | sí | resultado_vnr.json, formatos A1 a D1, mapas .geojson y altas y bajas |
| `entradas/_vnr_downloads/` | carpeta | no | descargas con su SHA |
| `<web>/_vnr_catalog/` | carpeta | no | catálogo común de publicaciones |
| `<web>/_vnr_uploads/` | carpeta | no | subidas comunes de paquetes VNR-GIS |

## gemelo

**Gemelo digital y oráculo (024, 045).**

Tipos de trabajo: `gemelo_aprender` (gemelo, DIgSILENT), `gemelo_temporal` (gemelo), `gemelo_entrenar` (aprendizaje), `gemelo_evaluar` (gemelo), `gemelo_deriva` (gemelo).

Recursos: digsilent, gpu.

### Entradas

| Ruta | Origen | Clase | Obligatoria | Qué |
| --- | --- | --- | --- | --- |
| `<web>/_digital_twin/` | comun | — | no | modelos y datasets del gemelo |
| `workspace.json` | modulo:calibracion | — | no | el proyecto calibrado |
| `workspace.json` | modulo:obras | — | no | las obras de la escalera de los alimentadores |

### Salidas

| Ruta | Formato | Entregable | Qué |
| --- | --- | --- | --- |
| `<web>/_digital_twin/` | carpeta | no | modelos, datasets y evaluaciones |
| `<salida>/gemelo_entrenamiento_*.json` | .json | no | informe del entrenamiento |

## agentes

**Agentes MADRL en sombra (114).**

Tipos de trabajo: `agente_sombra` (agentes).

Recursos: ninguno.

### Entradas

| Ruta | Origen | Clase | Obligatoria | Qué |
| --- | --- | --- | --- | --- |
| `planes/escalera_*.json` | modulo:obras | — | sí | la escalera de las obras |
| `planes/proyeccion_anual/*/` | modulo:proyeccion | — | no | la proyección |

### Salidas

| Ruta | Formato | Entregable | Qué |
| --- | --- | --- | --- |
| `<web>/_agente_masac/` | carpeta | no | episodios y decisiones en sombra |

## asistente

**Asistente y RAG (026, 070).**

Tipos de trabajo: `asistente` (asistente), `asistente_interpretar` (asistente), `asistente_indice` (asistente), `asistente_revision` (asistente), `agente_proyecto` (asistente), `asistente_control` (control).

Recursos: gpu.

### Entradas

| Ruta | Origen | Clase | Obligatoria | Qué |
| --- | --- | --- | --- | --- |
| `<web>/_asistente/` | comun | — | sí | índice, modelos y órdenes |

### Salidas

| Ruta | Formato | Entregable | Qué |
| --- | --- | --- | --- |
| `<web>/_asistente/` | carpeta | no | planes, recibos, índice y órdenes |
| `<salida>/agente_proyecto.json` | .json | no | estado del agente del proyecto |
| `<salida>/observacion/` | carpeta | no | operaciones observadas (061) |
| `asistente_trazas/` | carpeta | no | la traza de cada orden del asistente (043:RF-18) |

## aprendizaje

**Aprendizaje continuo y Colab (050, 113).**

Tipos de trabajo: `asistente_entrenar` (aprendizaje), `asistente_mejora` (aprendizaje), `colab_preparar` (aprendizaje), `dataset_regulatorio` (aprendizaje), `pide_dataset` (aprendizaje), `aprendizaje:*` (aprendizaje).

Recursos: gpu.

### Entradas

| Ruta | Origen | Clase | Obligatoria | Qué |
| --- | --- | --- | --- | --- |
| `<web>/_asistente/` | modulo:asistente | — | sí | órdenes y datasets |
| `fuentes/pide/` | fuentes | `pide` | no | PIDE vigente de la empresa (origen del dataset del PIDE) |
| `<web>/_agente_masac/` | modulo:agentes | — | no | episodios |

### Salidas

| Ruta | Formato | Entregable | Qué |
| --- | --- | --- | --- |
| `<web>/_asistente/` | carpeta | no | aprendizaje/, candidatos y evaluacion.json |
| `<salida>/benchmarks/` | carpeta | no | benchmarks reproducibles (112) |

## correo

**Envío de informes por correo (110).**

Tipos de trabajo: `correo_envio` (correo).

Recursos: red.

### Entradas

| Ruta | Origen | Clase | Obligatoria | Qué |
| --- | --- | --- | --- | --- |
| `informes/` | modulo:informes | — | sí | el informe que se envía |

### Salidas

| Ruta | Formato | Entregable | Qué |
| --- | --- | --- | --- |
| `envios/` | carpeta | no | recibos de cada envío con el SHA de sus adjuntos |

## nube

**Fuentes y expedientes en la nube (109).**

Tipos de trabajo: `nube_importar` (datos), `nube_versiones` (datos), `nube_traer` (datos), `nube_publicar` (datos), `nube_compartir` (datos).

Recursos: red.

### Entradas

| Ruta | Origen | Clase | Obligatoria | Qué |
| --- | --- | --- | --- | --- |
| `informes/` | modulo:informes | — | no | el expediente que se publica |

### Salidas

| Ruta | Formato | Entregable | Qué |
| --- | --- | --- | --- |
| `nube/` | carpeta | no | vínculos y versiones de lo traído o publicado |
| `entradas/` | carpeta | no | lo traído de la nube a las entradas |

## plano

**Plano de la red y su estudio.**

Tipos de trabajo: `plano_estudiar` (obras, DIgSILENT).

Recursos: digsilent.

### Entradas

| Ruta | Origen | Clase | Obligatoria | Qué |
| --- | --- | --- | --- | --- |
| `derivados/` | modulo:conversion | — | sí | la red convertida |

### Salidas

| Ruta | Formato | Entregable | Qué |
| --- | --- | --- | --- |
| `planes/plano_pf_*.json` | .json | no | plan del estudio del plano |
| `<salida>/plano_pf_*.json` | .json | no | resultados en el trazo |

## datos

**Copias y descargas.**

Tipos de trabajo: `copia_datos` (datos), `archive` (datos), `download` (datos).

Recursos: ninguno.

### Entradas

| Ruta | Origen | Clase | Obligatoria | Qué |
| --- | --- | --- | --- | --- |
| `<salida>/*.dgs` | modulo:conversion | — | sí | los DGS que se empaquetan para descargar |

### Salidas

| Ruta | Formato | Entregable | Qué |
| --- | --- | --- | --- |
| `tmp/` | carpeta | no | zips de descarga temporales; la copia de los datos va a la carpeta que elige el operador, fuera de los espacios (086:RF-85) |

## Rutas del propio espacio

No son de un módulo: el estado del espacio, el diario de trabajos y la retención.

| Ruta | Formato | Qué |
| --- | --- | --- |
| `workspace.json*` | .json | estado del espacio y su copia (workspace.py) |
| `workspace.v2.json` | .json | estado del espacio en su versión 2 |
| `conversiones.json*` | .json | copia del estado de la conversión |
| `entradas/_auto/` | carpeta | entradas preparadas solas |
| `fuentes/fuentes.json` | .json | índice de las fuentes de la empresa (fuentes_empresa.py) |
| `planes` | carpeta | carpeta de los planes (Workspace.plans_dir); cada plan es de su módulo |
| `runs` | carpeta | carpeta de las ejecuciones; lo de dentro es de cada módulo |
| `runs/*/salida` | carpeta | salida de una ejecución (Workspace.out_dir); lo de dentro es de cada módulo |
| `salida` | carpeta | salida sin ejecución activa (Workspace.out_dir); lo de dentro es de cada módulo |
| `tmp/` | carpeta | temporales que limpia la retención (062) |
| `<web>/_trabajos/` | carpeta | diario durable de los trabajos (jobs.py) |
| `<web>/_mantenimiento/` | carpeta | estado de la retención diaria (062) |
| `<web>/vinculos_pf.json` | .json | vínculo de proyectos de DIgSILENT entre espacios (018) |

## Capacidades compartidas

Un solo punto de entrada por cálculo, el mismo para todos los módulos (118:RF-22, RF-24).

| Capacidad | Punto de entrada | La llaman | La reciben de otro | No la usan |
| --- | --- | --- | --- | --- |
| oraculo: el flujo de la red y su veredicto de norma sin DIgSILENT | `convertersmartgrid.adaptadores.optimizacion_oraculo:Oraculo` | obras | pide (de obras), largo_plazo (de pide), vad (de pide) | pit: la red de transmisión del área es mallada y se calcula con el motor del PIT (adaptadores/pit/motores.py); vnr: valora lo que existe con el SICODI: no calcula flujo, demanda ni obras |
| sorteos: los sorteos de la demanda, juzgados como los juzga DIgSILENT | `convertersmartgrid.adaptadores.optimizacion_oraculo:sorteos_como_digsilent` | obras | pide (de obras), largo_plazo (de pide), vad (de pide) | pit: su diagnóstico es determinista, con la máxima y el N-1 de cada año; vnr: valora lo que existe con el SICODI: no calcula flujo, demanda ni obras |
| diagnostico: qué incumple un alimentador y qué obra lo corrige | `convertersmartgrid.dominio.diagnostico_obras:diagnosticar` | obras | pide (de obras), largo_plazo (de pide), vad (de pide) | pit: diagnostica el área con el N-1 y la norma de transmisión (adaptadores/pit/diagnostico.py); vnr: valora lo que existe con el SICODI: no calcula flujo, demanda ni obras |
| busqueda_global: la búsqueda de combinaciones de obras con el oráculo | `convertersmartgrid.aplicacion.busqueda_global_obras:buscar` | obras | pide (de obras), largo_plazo (de pide), vad (de pide) | pit: la red de transmisión del área es mallada y se calcula con el motor del PIT (adaptadores/pit/motores.py); vnr: valora lo que existe con el SICODI: no calcula flujo, demanda ni obras |
| optimizador_evolutivo: el algoritmo genético de varios objetivos | `convertersmartgrid.adaptadores.digital_twin.evolutivo:nsga2` | obras | pide (de obras), largo_plazo (de pide), vad (de pide) | pit: compara las alternativas de cada problema una por una; vnr: valora lo que existe con el SICODI: no calcula flujo, demanda ni obras |
| eleccion: la elección de la obra entre las que cumplen | `convertersmartgrid.aplicacion.escalera_optima:elegir` | obras, pit | pide (de obras), largo_plazo (de pide), vad (de pide) | vnr: valora lo que existe con el SICODI: no calcula flujo, demanda ni obras |
| calibracion_abierta: la calibración de las demandas sin DIgSILENT | `convertersmartgrid.adaptadores.motores_estudio.calibracion:calibrar` | calibracion | obras (de calibracion), pide (de calibracion), largo_plazo (de pide), vad (de calibracion) | pit: su demanda es la del F-100 del área; vnr: valora lo que existe con el SICODI: no calcula flujo, demanda ni obras |
| pronostico: la demanda de cada año del estudio | `convertersmartgrid.adaptadores.proyeccion_anual:pronosticar_estudio` | proyeccion, obras, pide | largo_plazo (de pide), vad (de pide) | pit: su demanda es la del F-100 del área; vnr: valora lo que existe con el SICODI: no calcula flujo, demanda ni obras |
| crecimiento: la tasa de cada alimentador existente, con su origen y su banda | `convertersmartgrid.aplicacion.crecimiento_existente:crecimiento_del_existente` | obras, pide | largo_plazo (de pide), vad (de pide) | pit: su demanda es la del F-100 del área; vnr: valora lo que existe con el SICODI: no calcula flujo, demanda ni obras |
| tiempo_por_etapa: cuánto tarda cada etapa de un trabajo y cuál pasa de su presupuesto | `convertersmartgrid.aplicacion.tiempos_etapa:Cronometro` | obras, pide, largo_plazo, pit, vad, vnr | — | — |

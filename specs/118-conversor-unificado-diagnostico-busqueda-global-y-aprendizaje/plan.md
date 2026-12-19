# Plan — Spec 118

| Parte | Módulos | RF |
| --- | --- | --- |
| Concordancia por versión y motivo | `dominio/concordancia_oraculo.py` (`por_version_y_motivo`), llamada desde `services.concordancia_del_oraculo` | RF-1 |
| Sorteos con el criterio de DIgSILENT | `adaptadores/optimizacion_oraculo.py` (fracción mínima y barras de `obras_pf.medida_para_criterio`) | RF-2 |
| Corrección aprendida del oráculo | `dominio/correccion_oraculo.py` (nuevo): sesgo y margen por clase de obra desde `variantes_medidas.jsonl`, validación dejando fuera cada sistema; el `Oraculo` la resta al juzgar | RF-3, RF-4 |
| Lo no confirmado vuelve | `services._variantes_medidas` ya guarda cada medida (087:RF-17); la elección siguiente lee la corrección vigente | RF-5 |
| Diagnóstico | `dominio/diagnostico_obras.py` (nuevo): clase por alimentador desde tensiones, cargabilidades, reactivo, convergencia y margen del vecino; `obras_por_diagnostico` da las familias de obra | RF-6, RF-7 |
| No converge y cargas que no se quedan | `services.escalera_por_alimentador`: las cargas de los `ya_guardados` sin «cumple» a `partida['culpables']` antes del oráculo | RF-8, RF-9 |
| Búsqueda global | `aplicacion/busqueda_global_obras.py` (nuevo): problema de pymoo con genes enteros (una opción por familia y alimentador), reparación, evaluación en lote por una función que recibe la generación entera; frente de Pareto y elegida por costo que cumple | RF-10 a RF-13 |
| Cota exacta | `aplicacion/busqueda_global_obras.cota_highs` con `highspy` para bancos y transferencias linealizados | RF-14 |
| En sombra hasta el 95 % | `services`: la búsqueda global corre tras la escalera y se compara; decide solo con `concordancia >= 0,95` validada | RF-15, RF-16 |
| Sobol | `adaptadores/optimizacion_oraculo.sorteos_markov`: `scipy.stats.qmc.Sobol` con semilla del trabajo | RF-17 |
| Crecimiento del existente | `services._tasa_del_plan`: sin tasa manual, la de la proyección (031) o la de cabecera (`aplicacion/crecimiento.tasas_por_alimentador`); banda 10–90 % | RF-18, RF-19 |
| Tiempo por etapa | `aplicacion/tiempos_etapa.py` (nuevo): cronómetro por etapa y alimentador; presupuesto `escalera.presupuesto_s_por_alimentador` del perfil | RF-20, RF-21 |
| Un punto de entrada | `dominio/contratos_modulos.py` declara la capacidad y su implementación vigente; los duplicados se retiran o delegan | RF-22 |
| Tareas del modelo de varias tareas | `adaptadores/digital_twin/multitarea_datos.py`: cada calibración válida con la lectura de DIgSILENT que lleva sus mismas cargas; `multitarea.tarea_de`, sin nombres | RF-93, RF-94, RF-102 |
| Modelo de varias tareas | `adaptadores/digital_twin/multitarea.py`: codificador de grafo común; demanda de las SED sin medición que suma la cabecera; flujo físico con ella y corrección de tensión, carga y pérdidas | RF-95 |
| Adaptación a un alimentador nuevo | `multitarea.adaptar`: un vector por alimentador, ajustado con sus SED medidas (CAVIA); dice cuántas usó | RF-96 |
| Examen y decisión | `multitarea.examinar` (por sistema o por empresa), `comparar` y `decidir`; `tools/multitarea.py` | RF-97, RF-98, RF-99, RF-103 |
| Uso | `multitarea.predecir`: propuesta que confirma DIgSILENT; fuera de lo aprendido, la física con su motivo. `cargar` no abre una versión que no pasó, salvo en sombra | RF-99, RF-100, RF-101 |

Decisiones:

- pymoo (Apache-2.0, ya instalado) y no un NSGA-II propio más: `digital_twin/evolutivo.py` queda solo para el PIDE hasta
  que su contrato pase a pymoo (RF-22). Descartado EvoTorch: GPU solo en Colab.
- La corrección del oráculo es un sesgo y un margen por clase (estadística simple, auditable) y no una red neuronal:
  842 filas de 14 grupos no bastan para una red y la constitución pide explicar cada decisión.
- La búsqueda global no sustituye a la escalera hasta el 95 % validado (RF-15): la escalera de hoy cumple y es la línea
  base.

- El modelo de varias tareas aprende lo que la física no sabe, la demanda de cada SED sin medición, y no lo que ya calcula:
  con las cargas conocidas el flujo del gemelo da la tensión de DIgSILENT con 0 a 0,004 p.u. de error medio por alimentador.
- Metaaprendizaje por contexto (CAVIA) y no MAML completo: solo se ajustan ocho números por alimentador, porque muchos
  traen pocas SED medidas y ajustar toda la red con ellas la sobreajusta.
- La demanda se enseña y se examina solo con SED medidas: una repartida por kVA es el propio reparto.

Pruebas: sintéticas con redes sorteadas (sin nombres reales), y la corrección con un conjunto congelado de variantes
medidas sin nombres (`CSG_CONCORDANCIA_OBRAS`, 082:RF-18).

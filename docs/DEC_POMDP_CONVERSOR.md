# El conversor como Dec-POMDP jerárquico con restricciones

Generado por `tools/generar_dec_pomdp.py` desde `src/convertersmartgrid/dominio/dec_pomdp_conversor.py` y el código (spec 114, RF-150 a RF-156; spec 116, RF-54 a RF-56). No se edita a mano.

## La tupla

$$\mathcal{M} = \langle I, S, \{A_i\}_{i\in I}, T, R, \{C_k\}, \{\Omega_i\}_{i\in I}, O, \gamma, h, b_0 \rangle$$

- **I** = I_mód ∪ I_op: 24 agentes de módulo (los de `contratos_modulos.MODULOS`) y 4 agentes de operación (DIgSILENT, oráculo, motor abierto y corrector).
- **A_i**: en un agente de módulo, sus macroacciones, que son los trabajos de la web (`jobs.CARRIL_DE_TIPO`) con los parámetros de sus peticiones; terminan cuando termina el trabajo (MacDec-POMDP). En un agente de operación, sus acciones primitivas: los métodos de la API de DIgSILENT que cambian el estado, sus comandos (`Com*`), las evaluaciones del oráculo, los flujos del motor abierto y las correcciones.
- **S** = S_módulos × S_red × S_fallos: lo que hay en las salidas de cada módulo, el estado de DIgSILENT (proyecto, caso, variaciones, etapas, hora de estudio y resultados) y los fallos observables.
- **T**: la cadena de dependencias entre módulos (abajo) y el paso del año o el corte al terminar el episodio de un año (114:RF-116).
- **R** = −(costo): el vector `obras`, `perdidas`, `ens`, `violaciones` de `recompensa_vectorial` y los términos de convergencia y eficiencia (abajo).
- **C_k**: la norma como costos restringidos con multiplicadores de Lagrange (074:RF-4, RF-32; MACPO), no sumada a la recompensa.
- **Ω_i**, **O**: cada agente de módulo ve las salidas declaradas de su módulo; DIgSILENT ve las lecturas de su API; el corrector ve los fallos. La observación es parcial: ninguno ve el estado entero.
- **γ**: tasa del perfil (recompensa_vectorial.valor_presente). **h**: años del horizonte del entregable (recompensa_vectorial.HORIZONTE_POR_DEFECTO). **b₀**: Caso base verificado con su huella (086:RF-13) y las fuentes del espacio (fuentes/).

## Agentes de módulo y sus macroacciones

| Agente | Macroacciones (trabajos de la web) | Consume de | Delega en | Recursos |
| --- | --- | --- | --- | --- |
| `conversion` | load, diagnose, reconstruct, convert, convert_group, catalog, vnr_export_dgs, vnr_export_cymdist | — | — | — |
| `importacion` | powerfactory, system, pf_projects, pf_verificar_base, pf_verificar, pf_adoptar_fuente, guiones_listar, guion_ejecutar, pfd_diagnostico, sesion, pf_borrar_copias | conversion | digsilent, corrector | digsilent |
| `escaneo` | pf_escaneo, pf_traslado_operador, pf_actualizar_red | importacion | digsilent, corrector | digsilent |
| `demanda` | demanda_cabecera, demanda_comparar_fijas, demanda_clientes_index, demanda_cabecera_index, clientes_fijos_evolucion | — | — | — |
| `calibracion` | ajuste_simular, ajuste_aplicar, ajuste_transformadores, recalibrar, recalibrar_anios | demanda, importacion | digsilent, corrector, oraculo, motor_abierto | digsilent |
| `proyeccion` | gemelo_pronostico, proyeccion_anual | calibracion | — | gpu |
| `cargas_nuevas` | cargas_simular, cargas_aplicar, cargas_deshacer, mapa_cargas_digsilent | calibracion | digsilent, corrector, oraculo, motor_abierto | digsilent |
| `obras` | obras_bibliotecas, obras_simular, obras_aplicar, obras_retirar, obras_escalera, obras_con_proyecto, set_nueva_operacion, transferencia | cargas_nuevas, proyeccion | digsilent, corrector, oraculo, motor_abierto | digsilent |
| `estudios` | estudios, estudio, protecciones_ajustes, protecciones_capacidades, protecciones_fallas, datos_confiabilidad, entradas_estudios, estudio_abierto, calibracion_abierta | obras | digsilent, corrector, oraculo, motor_abierto | digsilent |
| `informes` | informe_estudio, informe_documentos, informe_trafo_cargas, informe_trafo | estudios | digsilent, corrector | digsilent |
| `corto_plazo` | informe_factibilidad | — | digsilent, corrector, oraculo, motor_abierto | digsilent |
| `pide` | pide, pide_encadenado, pide_demanda | largo_plazo, obras, proyeccion | digsilent, corrector, oraculo, motor_abierto | digsilent |
| `largo_plazo` | (lo lanza otro módulo) | pide | digsilent, corrector | digsilent |
| `pit` | pit_diagnostico, pit_expediente, pit_pfd, pit_f100 | — | digsilent, corrector, oraculo, motor_abierto | digsilent |
| `vad` | vad_empresa_modelo, vad_informe_definitivo | pide, vnr | — | — |
| `vnr` | vnr_estudio, vnr_publications, vnr_download | conversion | — | red |
| `gemelo` | gemelo_aprender, gemelo_temporal, gemelo_entrenar, gemelo_evaluar, gemelo_deriva | calibracion, obras | digsilent, corrector, oraculo, motor_abierto | digsilent, gpu |
| `agentes` | agente_sombra | obras, proyeccion | oraculo, motor_abierto | — |
| `asistente` | asistente, asistente_interpretar, asistente_indice, asistente_revision, agente_proyecto, asistente_control | — | — | gpu |
| `aprendizaje` | asistente_entrenar, asistente_mejora, colab_preparar, dataset_regulatorio, pide_dataset, aprendizaje:* | agentes, asistente | — | gpu |
| `correo` | correo_envio | informes | — | red |
| `nube` | nube_importar, nube_versiones, nube_traer, nube_publicar, nube_compartir | informes | — | red |
| `plano` | plano_estudiar | conversion | digsilent, corrector | digsilent |
| `datos` | copia_datos, archive, download | conversion | — | — |

## Agentes de operación y sus acciones primitivas

### `digsilent`: DIgSILENT por su API (pf_arnes, pf_servidor, tools/*_pf.py)

- Acciones (46): `activar:Activate`, `activar:Deactivate`, `borrar:Clear`, `borrar:Delete`, `crear:AddCopy`, `crear:AddCubicle`, `crear:AddRef`, `crear:CreateObject`, `crear:CreateProject`, `crear:Move`, `crear:NewStage`, `crear:PasteCopy`, `crear:SplitLine`, `ejecutar:CalcMaxHostedPower`, `ejecutar:ContinueTrace`, `ejecutar:Execute`, `ejecutar:ExecuteInitialStep`, `ejecutar:ExecuteNextStep`, `ejecutar:Process`, `ejecutar:StartTrace`, `ejecutar:StopTrace`, `ejecutar:TotalLossCost`, `modificar:SetAttribute`, `modificar:SetColouring`, `modificar:SetExternalObject`, `modificar:SetInputParameterDouble`, `modificar:SetInputParameterInt`, `modificar:SetInputParameterString`, `modificar:SetObjs`, `modificar:SetStudyTime`, `persistir:Save`, `ejecutar:ComBbone`, `ejecutar:ComLdf`, `ejecutar:ComOutage`, `ejecutar:ComPfdexport`, `ejecutar:ComShc`, `ejecutar:ComShctrace`, `ejecutar:ComSimoutage`, `ejecutar:ComTececo`, `ejecutar:ComTransfer`, `modificar:iopt_allbus`, `modificar:iopt_at`, `modificar:iopt_fls`, `modificar:iopt_net`, `modificar:iopt_typ`, `modificar:loc_name`
- Observa (48): `GetActiveNetworkVariations`, `GetActiveProject`, `GetActiveScenario`, `GetActiveStudyCase`, `GetAttribute`, `GetAttributeDescription`, `GetAttributeLength`, `GetAttributeUnit`, `GetCalcRelevantObjects`, `GetClassName`, `GetCompleteBbPath`, `GetConnectedElements`, `GetContent`, `GetContents`, `GetCurrentTimeStep`, `GetCurrentUser`, `GetDataFolder`, `GetDeviceTime`, `GetFaultType`, `GetFromStudyCase`, `GetFullName`, `GetGlobalLibrary`, `GetLocalLibrary`, `GetMaxFdetectCalcI`, `GetNode`, `GetNumberOfColumns`, `GetNumberOfRows`, `GetObject`, `GetObjs`, `GetOperationValue`, `GetOutputWindow`, `GetParent`, `GetProjectFolder`, `GetRecordingStage`, `GetStartedDevices`, `GetTieOpenPoint`, `GetTouchingStageObjects`, `GetTransferCalcData`, `GetTrippedDevices`, `GetValue`, `GetVariable`, `GetVersion`, `HasAttribute`, `HasResults`, `IsEnergized`, `IsLastIterationFeasible`, `IsLdfValid`, `NextStepAvailable`

### `oraculo`: Oráculo de obras (optimizacion_oraculo)

- Acciones (15): `evaluar:condensador`, `evaluar:linea_nueva`, `evaluar:maniobra`, `evaluar:regulador`, `evaluar:seccion`, `evaluar:terna`, `evaluar:transformador`, `a_confirmar`, `buscar_combinacion`, `frente_pareto`, `medir_demandas`, `refuerzo_hasta_cumplir`, `revision_fisica`, `sorteos_como_digsilent`, `transferencias_con_oraculo`
- Observa (4): `tensiones`, `cargas`, `factibilidad`, `error frente a DIgSILENT (082)`

### `motor_abierto`: Motores de flujo abiertos (motores_flujo, n1_motor_abierto)

- Acciones (6): `flujo:anderson`, `flujo:dss`, `flujo:newton`, `flujo:pgm`, `flujo:zbus`, `n1:estudio_n1`
- Observa (4): `tensiones`, `cargas`, `convergencia`, `contingencias`

### `corrector`: Corrección de lo que impide converger (correcciones_convergencia, 101, 118)

- Acciones (6): `corregir:oraculo`, `corregir:transformadores`, `corregir:digsilent`, `corregir:regulador_invertido`, `corregir:activar_tomas`, `corregir:variaciones_y_hora`
- Observa (9): `no_converge`, `transformador_impide_converger`, `regulador_invertido`, `tomas_apagadas`, `variacion_inactiva`, `hora_anterior_a_la_etapa`, `tension_indefinida`, `barra_a_cero`, `red_no_convergida_al_importar`

## Transiciones entre módulos

| Deja | Consume |
| --- | --- |
| `agentes` | `aprendizaje` |
| `asistente` | `aprendizaje` |
| `calibracion` | `cargas_nuevas` |
| `calibracion` | `gemelo` |
| `calibracion` | `proyeccion` |
| `cargas_nuevas` | `obras` |
| `conversion` | `datos` |
| `conversion` | `importacion` |
| `conversion` | `plano` |
| `conversion` | `vnr` |
| `demanda` | `calibracion` |
| `estudios` | `informes` |
| `importacion` | `calibracion` |
| `importacion` | `escaneo` |
| `informes` | `correo` |
| `informes` | `nube` |
| `largo_plazo` | `pide` |
| `obras` | `agentes` |
| `obras` | `estudios` |
| `obras` | `gemelo` |
| `obras` | `pide` |
| `pide` | `largo_plazo` |
| `pide` | `vad` |
| `proyeccion` | `agentes` |
| `proyeccion` | `obras` |
| `proyeccion` | `pide` |
| `vnr` | `vad` |

## Fallos observables y su corrección

| Fallo | Se observa | Lo corrigen | Cita |
| --- | --- | --- | --- |
| `no_converge` | el historial de DIgSILENT del flujo (estado NO_CONVERGE del informe) | corrector:digsilent, corrector:transformadores, corrector:oraculo | 078:RF-7, 101:RF-1 |
| `transformador_impide_converger` | el transformador saturado que señala la calibración | corrector:transformadores | 101:RF-1 |
| `regulador_invertido` | la potencia entra al regulador en automático por su lado de carga | corrector:regulador_invertido | 118:RF-87 |
| `tomas_apagadas` | un regulador en automático con el ajuste de tomas del flujo apagado | corrector:activar_tomas, digsilent:modificar | 118:RF-88 |
| `variacion_inactiva` | una variación del caso de origen que falta en el caso del año | corrector:variaciones_y_hora, digsilent:activar | 118:RF-89 |
| `hora_anterior_a_la_etapa` | la hora del caso anterior a la etapa de una obra: la obra no se aplica | corrector:variaciones_y_hora, digsilent:modificar | 118:RF-89 |
| `tension_indefinida` | tensión «?» en una barra de media tensión tras el flujo | corrector:digsilent | auditar al primer síntoma (lecciones del 12-12) |
| `barra_a_cero` | barra a 0 p.u.: fuera de servicio o aislada | corrector:digsilent, digsilent:modificar | lecciones del 12-12 |
| `red_no_convergida_al_importar` | el oráculo no converge el «Caso base» antes de importar | corrector:oraculo | 057:RF-1 |

## Costos restringidos de la norma

| C_k | Campo del perfil | Sentido | Cita |
| --- | --- | --- | --- |
| `tension_minima` | `tension_min_pu` | ≥ | NTCSE; perfil de la escalera (042) |
| `tension_maxima` | `tension_max_pu` | ≤ | NTCSE; perfil de la escalera (042) |
| `cargabilidad` | `cargabilidad_max_pct` | ≤ | 042:RF-107 |
| `cumplimiento_probabilistico` | `cumplimiento` | ≥ | fracción de sorteos que cumplen (041, 087) |

## Términos de la recompensa

| Término | Signo | Dónde lo calcula el conversor | Cita |
| --- | --- | --- | --- |
| `obras` | − | recompensa_vectorial.recompensa (obras) | 114:RF-116 |
| `perdidas` | − | recompensa_vectorial.recompensa (perdidas) | 114:RF-116 |
| `ens` | − | recompensa_vectorial.recompensa (ens) | 114:RF-116 |
| `violaciones` | − | recompensa_vectorial.recompensa (violaciones) | 114:RF-116 |
| `no_converge` | − | correcciones_convergencia.penalidad_no_convergencia | 114:RF-113 |
| `n1` | − | n1_motor_abierto.penalidad_n1 | 114 (escudo N-1) |
| `criterio_pide` | + | madrl_pide.recompensa_por_criterio_pide | 114:RF-126 |
| `flujos_digsilent` | − | coordinacion_agentes.costo_de_medir (flujos_digsilent) | 087:RF-48: el oráculo filtra y DIgSILENT confirma |
| `medir_dos_veces` | − | coordinacion_agentes.costo_de_medir (medir_dos_veces) | 098:RF-32 reutiliza lo medido con la misma huella |
| `tiempo_digsilent` | − | coordinacion_agentes.costo_de_medir (tiempo_digsilent) | segundos de DIgSILENT por alimentador frente al presupuesto del perfil (118:RF-21) |

## Familias de apoyo

| Familia | Entradas | Salidas | La consultan |
| --- | --- | --- | --- |
| `oraculo_pinn` | grafo de la red, cargas y obras candidatas | tensiones, cargas y factibilidad (045, 082) | obras, cargas_nuevas, calibracion, estudios, pit, pide |
| `pronostico` | medición de cabecera y libros de demanda | demanda por año y alimentador (089, 031) | proyeccion, pide, pit, obras |
| `rag_llm` | normas, antecedentes y expedientes (116) | criterio citado y propuesta de corrección (047, 077) | asistente, pit, pide, vad, vnr, informes |
| `gnn` | grafo del alimentador | representación por nodo para la política GATv2 (074) | obras, agentes |

## Peticiones de la API y su agente

Cada petición es el parámetro de la macroacción del agente cuyo trabajo lanza; `operador` si su ruta no lanza ninguno (configuración o consulta).

| Petición | Agente |
| --- | --- |
| `ASuMaximaIn` | `operador` |
| `AbrirVariacionPeticion` | `operador` |
| `AceptarPeticion` | `operador` |
| `ActualizarRedIn` | `escaneo` |
| `AgenteOperacionIn` | `asistente` |
| `AgenteProyectoIn` | `asistente` |
| `AgenteProyectoListaIn` | `operador` |
| `AgenteSombraPeticion` | `agentes` |
| `AjusteIn` | `demanda` |
| `AjustePlanoPeticion` | `operador` |
| `AjustesF100` | `operador` |
| `ArchivoInformesPeticion` | `operador` |
| `AsistenteCorregirIn` | `operador` |
| `AsistenteDecisionIn` | `operador` |
| `AsistenteDirectorIn` | `asistente` |
| `AsistenteLibreriaIn` | `aprendizaje` |
| `AsistenteOrdenIn` | `asistente` |
| `AvisoAntesDeLanzar` | `operador` |
| `BibliotecasIn` | `obras` |
| `BorrarCopiasIn` | `importacion` |
| `CalibracionAbierta` | `operador` |
| `CambiarSalidaPeticion` | `operador` |
| `CambioNorma` | `operador` |
| `CapexVigenteDato` | `operador` |
| `CargaElegida` | `operador` |
| `CasoSinEstudio` | `operador` |
| `CentralIn` | `operador` |
| `CierreF100` | `operador` |
| `ColabFilaPeticion` | `aprendizaje` |
| `ColabPrepararPeticion` | `operador` |
| `CompararFijasIn` | `demanda` |
| `CompartirPeticion` | `nube` |
| `CompartirPrevia` | `operador` |
| `ConcordanciaIn` | `obras` |
| `ConectarPeticion` | `operador` |
| `ConfirmarPuntoPeticion` | `operador` |
| `ConstruirF100` | `operador` |
| `CopiaDatosPeticion` | `datos` |
| `CopiaDePrueba` | `operador` |
| `CopiaExistente` | `operador` |
| `CorreccionCabeceraIn` | `operador` |
| `CorreccionMedidorIn` | `operador` |
| `CorreoConfirmacion` | `operador` |
| `CorreoConfirmacionPeticion` | `correo` |
| `CorreoEnvio` | `operador` |
| `CorreoHistorial` | `operador` |
| `CorreoResolucionPeticion` | `operador` |
| `CorreoVistaPrevia` | `operador` |
| `CorreoVistaPreviaPeticion` | `operador` |
| `CostoEmpresa` | `operador` |
| `CostosEmpresa` | `operador` |
| `CrearEstudioVad` | `operador` |
| `DatosEmpresaAplicarIn` | `estudios` |
| `DecisionAgentePeticion` | `operador` |
| `DecisionAgenteSombra` | `operador` |
| `DemandaClientesIn` | `operador` |
| `DemandaExcelIn` | `operador` |
| `DemandaMedidorIn` | `operador` |
| `DemandaMedidoresIn` | `demanda` |
| `DescartarNoDisponibleIn` | `operador` |
| `DestinoVad` | `operador` |
| `DispositivosProteccionIn` | `operador` |
| `DominioInternetIn` | `operador` |
| `EditarVariacionPeticion` | `operador` |
| `ElegirPowerFactoryPeticion` | `operador` |
| `EscaneoIn` | `escaneo` |
| `EstadoF100` | `operador` |
| `EstudiarPlanoPeticion` | `plano` |
| `EstudioGuardado` | `operador` |
| `EstudioOfrecido` | `operador` |
| `EstudiosIn` | `operador` |
| `EvolucionFijasPeticion` | `demanda` |
| `FallaIn` | `operador` |
| `FeedersIn` | `conversion` |
| `FilaPerdidas` | `operador` |
| `FormatoPeticion` | `operador` |
| `FuenteF100` | `operador` |
| `FuenteNorma` | `operador` |
| `GuardarEntradaPeticion` | `operador` |
| `GuionIn` | `importacion` |
| `GuionesIn` | `importacion` |
| `HojaF100` | `operador` |
| `HuecoF100` | `operador` |
| `ImportarPeticion` | `nube` |
| `InformeEstudioIn` | `informes` |
| `InformeFactibilidadIn` | `corto_plazo` |
| `InformeFormularioIn` | `operador` |
| `InformeRepetirIn` | `informes` |
| `LecturaMapaPeticion` | `cargas_nuevas` |
| `MarcadorAgenteSombra` | `operador` |
| `NormaResumen` | `operador` |
| `ObraAparteIn` | `obras` |
| `ObrasIn` | `obras` |
| `ObservacionVad` | `operador` |
| `OptionsIn` | `operador` |
| `PedidoCalibracionAbierta` | `demanda` |
| `PedidoDiagnostico` | `pit` |
| `PedidoEstudiosAbiertos` | `estudios` |
| `PedidoExpediente` | `estudios` |
| `PedidoObservaciones` | `operador` |
| `PedidoPfd` | `pit` |
| `PedidoRedPf` | `pit` |
| `PerdidasReconocidasIn` | `operador` |
| `PideAnualIn` | `operador` |
| `PideCortoIn` | `operador` |
| `PideEncadenarPeticion` | `pide` |
| `PideFuenteIn` | `operador` |
| `PideIn` | `pide` |
| `PideObraAnualIn` | `operador` |
| `PromoverAprendidoPeticion` | `operador` |
| `PropuestaAgenteSombra` | `operador` |
| `ProteccionesCapacidadesIn` | `estudios` |
| `ProteccionesFallasIn` | `estudios` |
| `ProyeccionGenerarPeticion` | `proyeccion` |
| `PublicarPeticion` | `nube` |
| `PublicarPrevia` | `operador` |
| `PuntoFichaIn` | `operador` |
| `RaizPreviaCopia` | `operador` |
| `RecalibrarAniosPeticion` | `calibracion` |
| `RecalibrarIn` | `calibracion` |
| `RegenerarPedido` | `operador` |
| `RespuestaVad` | `operador` |
| `ResultadoAgenteSombra` | `operador` |
| `ResumenCasoIn` | `operador` |
| `RetirarObrasIn` | `obras` |
| `RevisionEquipoIn` | `asistente` |
| `SelectionIn` | `conversion` |
| `ServerPathIn` | `operador` |
| `SetNuevaOperacionIn` | `obras` |
| `SinCostoSicodi` | `operador` |
| `SistemaIn` | `conversion` |
| `SolicitudIn` | `operador` |
| `SourceScopeIn` | `operador` |
| `TasasManualesPeticion` | `operador` |
| `TrabajoF100` | `operador` |
| `TransferenciaIn` | `obras` |
| `TransformadorCalcularIn` | `informes` |
| `TransformadorListarIn` | `informes` |
| `TransformadorSetIn` | `operador` |
| `TransformadoresIn` | `calibracion` |
| `TrasladoOperadorIn` | `escaneo` |
| `TurnoVariacionPeticion` | `operador` |
| `VerificarIn` | `importacion` |
| `VistaUbicacionIn` | `operador` |
| `VnrDownloadIn` | `vnr` |
| `_Peticion` | `operador` |

## Episodios en la base del dataset (116:RF-54 a RF-56)

| Fuente | Tarea | Marca | Estado |
| --- | --- | --- | --- |
| carteras de obras de los expedientes del corpus (116:RF-53) | `pit, pide, vad, vnr` | `expediente` | con lector: adaptadores/episodios_regulatorios.py |
| estudios que la web elaboró (estudios_elaborados.estudios_de) | `estudio_electrico` | `elaborado_conversor` | con lector: episodios_de_estudios |
| variantes medidas de la escalera y de las transferencias (variantes_medidas.jsonl, 087:RF-17) | `escalera_obras, transferencia` | `medido_digsilent` | con lector: episodio_de_variante; el 2026-12-03 no había ninguna en este equipo |
| correcciones de lo que no converge (correcciones_convergencia.demostraciones) | `correccion_convergencia` | `medido_digsilent u oraculo` | con lector: episodio_de_correccion; la calibración de la web las guarda en correcciones_convergencia.jsonl |
| trabajos de la web, uno por corrida (jobs) | `el módulo del trabajo` | `medido_digsilent` | con lector: episodio_de_trabajo; la web anota cada trabajo terminado en terminados.jsonl |

## Fuentes

| Fuente | Qué toma el conversor |
| --- | --- |
| [Oliehoek y Amato (2016), A Concise Introduction to Decentralized POMDPs, Springer](https://www.khoury.northeastern.edu/home/camato/publications/OliehoekAmato16book.pdf) | la tupla ⟨I, S, {A_i}, T, R, {Ω_i}, O, h, b₀⟩ y la creencia inicial b₀ |
| [Amato, Konidaris et al. (2019), Modeling and Planning with Macro-Actions in Decentralized POMDPs, JAIR 64](https://lis.csail.mit.edu/pubs/amato-konidaris-jair19.pdf) | los agentes de módulo con macroacciones (un trabajo de la web) que terminan cada una a su tiempo |
| [Xiao, Hoffman y Amato (2020), Macro-Action-Based Deep Multi-Agent Reinforcement Learning, CoRL](https://arxiv.org/abs/2004.08646) | aprender con macroacciones asíncronas: el paso del módulo dura lo que dura su trabajo |
| [Gu et al. (2021), Multi-Agent Constrained Policy Optimisation (MACPO, MAPPO-Lagrangiano)](https://arxiv.org/abs/2110.02793) | la norma como costos restringidos C_k con multiplicadores de Lagrange (ya en 074:RF-4 y RF-32) |
| [Wang et al. (2021), Multi-Agent RL for Active Voltage Control on Power Distribution Networks (MAPDN), NeurIPS](https://github.com/Future-Power-Networks/MAPDN) | el control de tensión en distribución como Dec-POMDP con observación parcial por zona |
| [RTE France, Grid2Op / L2RPN](https://github.com/rte-france/Grid2Op) | las acciones topológicas y de maniobra (transferencias en interruptor o seccionador, 098) |
| [NREL, PowerGridworld](https://github.com/NREL/PowerGridworld) | el flujo de un motor abierto dentro de la observación de un entorno multiagente |
| [Formanek et al., OG-MARL y «Putting Data at the Centre of Offline MARL» (arXiv 2409.12001)](https://github.com/instadeepai/og-marl) | la base de episodios con su marca y su calidad, como dataset offline (116:RF-53 a RF-56) |
| [Bettini et al., BenchMARL (TorchRL); Hu et al., MARLlib (JMLR 2023)](https://github.com/facebookresearch/BenchMARL) | entrenar y comparar en Colab (ya en 114:RF-3, RF-14, RF-40) |
| [Grid-Agent (arXiv 2508.05702)](https://arxiv.org/abs/2508.05702) | el RAG/LLM como familia de apoyo que propone la corrección que ejecuta el agente (047) |

Lo que ya está en las specs no se repite aquí: el Dec-POMDP por niveles de la red y MASAC (114:RF-1, RF-3), MAPPO-GAT lagrangiano en obras (074), el asistente estructurado y la revisión por roles (047).

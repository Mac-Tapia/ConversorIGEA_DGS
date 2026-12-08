# Pseudocódigo de la arquitectura

El recorrido de cada flujo principal del conversor, paso a paso, con la función real que lo hace (090:RF-23). Cada cita
`ruta.py::función` la comprueba `tests/test_arquitectura_c4_al_dia.py`: si la función se renombra o desaparece, la suite la
nombra. `tools/generar_c4.py --escribir` copia estos bloques a la página interactiva (090:RF-24); el de cada vista se abre al
elegirla.

Convenciones: `←` asigna, `para cada` recorre, `si … entonces` decide, `encolar(carril, …)` manda un trabajo a un carril de
`presentacion/web/jobs.py`. Los nombres de los alimentadores nunca son fijos: «cada alimentador» es cada uno de la entrega.

## conversion — De la fuente al DGS validado

```text
web: convertir(espacio, alimentadores)                      src/convertersmartgrid/presentacion/web/services.py::convert
  dataset ← cargar la fuente del espacio (TXT, MDB o VNR-GIS, una sola)
                                                            src/convertersmartgrid/presentacion/web/services.py::load_dataset
  informe ← completar lo que falta con el catálogo y anotar cada supuesto
                                                            src/convertersmartgrid/aplicacion/reglas.py::preparar_dataset
  seleccion ← alimentadores pedidos o todos                 src/convertersmartgrid/aplicacion/batch.py::convert_selection
  procesos ← min(pedidos, alimentadores)                    src/convertersmartgrid/aplicacion/batch.py::resolve_workers
  para cada alimentador, en paralelo y con el mismo resultado byte a byte:
      modelo ← FeederModel de la red de ese alimentador     src/convertersmartgrid/dominio/model.py::build_feeder_model
      modelo ← reglas comunes (fases, puentes, capacidades) src/convertersmartgrid/aplicacion/reglas.py::aplicar_reglas
      auditar que no falte ningún equipo                    src/convertersmartgrid/aplicacion/reglas.py::auditar_completitud
      escribir el DGS con su esquema versionado             src/convertersmartgrid/adaptadores/dgs.py::write_dgs
      validar el DGS escrito; si falla, no se publica       src/convertersmartgrid/adaptadores/validate.py::validate_dgs
  publicar de forma atómica en el espacio, con su manifiesto y sus huellas
```

## powerfactory — Del DGS a DIgSILENT

```text
web: importar(espacio, proyecto)
  encolar(powerfactory, guion)                              src/convertersmartgrid/presentacion/web/jobs.py::JobManager.submit
  el carril lanza el guion como proceso aparte, con plan JSON
                                                            src/convertersmartgrid/presentacion/web/jobs.py::JobContext.run_process
  guion: turno exclusivo de DIgSILENT en la máquina         src/convertersmartgrid/adaptadores/pf_arnes.py::conectar
  preflight consultivo con pandapower: avisa, no omite el DGS
                                                            src/convertersmartgrid/adaptadores/oraculo.py::validar
  importar los DGS fijados, guardar, reabrir y releer      src/convertersmartgrid/presentacion/web/services.py::_importar_dgs_fijados
                                                            tools/powerfactory_acceptance.py::main
  verificar el «Caso base» sin volver a importar: GPS, conectividad, capacidades
                                                            src/convertersmartgrid/presentacion/web/services.py::pf_verificar_base
  informe JSON → el espacio; la web lo presenta con lo que devolvió DIgSILENT
```

## calibracion — Calibración con la máxima coincidente

```text
web: calibrar(proyecto, máximas, medidor, periodo)
  plan ← máxima de cabecera de cada alimentador, fijas y escaladas
                                                            src/convertersmartgrid/presentacion/web/services.py::ajuste_plan
  ejecutar el plan guardado por su token                    src/convertersmartgrid/presentacion/web/services.py::ajuste_ejecutar
    arranque ← tensiones del oráculo antes de calibrar (motor abierto)
                                                            src/convertersmartgrid/adaptadores/oraculo_calibracion.py::arranque_con_oraculo
    encolar(powerfactory, ajuste de cabecera)               src/convertersmartgrid/presentacion/web/services.py::_correr_guion_ajuste
      guion: para cada alimentador
          escalar las cargas hasta la máxima medida, con Q desde el factor de potencia
          si no converge entonces leer el historial de DIgSILENT y cambiar el
              transformador que lo impide (spec 101), nunca aceptar «no converge»
                                                            tools/ajuste_cabecera_pf.py::main
    la verdad de la calibración es la que relee DIgSILENT   src/convertersmartgrid/presentacion/web/services.py::_verdad_de_la_calibracion
  guardar por proyecto y año de medición                    src/convertersmartgrid/presentacion/web/services.py::_guardar_calibracion
```

## con-proyecto — «Con proyecto»: cargas nuevas y obras

```text
web: con_proyecto(proyecto, alimentadores)                  src/convertersmartgrid/presentacion/web/services.py::con_proyecto_optimizar
  con las cargas nuevas de todos los alimentadores activas:
  en un hilo, el oráculo elige la obra de cada alimentador:
      espacio ← variantes de la escalera bancos → sección → terna (+ regulador)
      mejor ← búsqueda de la combinación más barata que cumple
                                                            src/convertersmartgrid/adaptadores/optimizacion_oraculo.py::buscar_combinacion
      frente ← costo frente a pérdidas y margen             src/convertersmartgrid/adaptadores/optimizacion_oraculo.py::frente_pareto
  mientras tanto, DIgSILENT confirma cada alimentador en cuanto el oráculo lo elige:
      para cada escalón de la escalera, de menor a mayor costo:
          si su obra más barata cuesta más que la ya confirmada entonces saltarlo
          medir en DIgSILENT; si cumple entonces parar en él
                                                            src/convertersmartgrid/presentacion/web/services.py::escalera_por_alimentador
                                                            tools/obras_pf.py::main
  guardar las alternativas que cumplen, con la elegida marcada, para el informe
```

## motores — Motores abiertos de flujo

```text
flujo abierto de una red de distribución (oráculo, calibración, gemelo):
  sistema ← red factorizada una sola vez                    src/convertersmartgrid/adaptadores/digital_twin/flujo.py::SistemaMallado
  motor ← pedido, o CSG_MOTOR_FLUJO, o «auto»
  si auto entonces Z-bus y, si no converge, Newton
  si el motor no está instalado entonces cede al siguiente; nada se bloquea por un motor
                                                            src/convertersmartgrid/adaptadores/digital_twin/motores_flujo.py::resolver_con
     Z-bus: punto fijo        Anderson: punto fijo acelerado
                                                            src/convertersmartgrid/adaptadores/digital_twin/motores_flujo.py::anderson
     Newton-Raphson con KLU                                 src/convertersmartgrid/adaptadores/digital_twin/motores_flujo.py::newton
     power-grid-model                                       src/convertersmartgrid/adaptadores/digital_twin/motores_flujo.py::pgm
     OpenDSS                                                src/convertersmartgrid/adaptadores/digital_twin/motores_flujo.py::dss
  devuelve la solución y qué motor la calculó

pandapower (preflight y VAD sobre el FeederModel; PIT sobre la red del área):
  red ← FeederModel en pandapower, por fases si las trae   src/convertersmartgrid/adaptadores/oraculo.py::red_pandapower
  red del área de transmisión, con tomas, SVC y compensación
                                                            src/convertersmartgrid/adaptadores/pit/red_pandapower.py::calcular
  qué motor calcula cada estudio y con qué alcance          src/convertersmartgrid/dominio/matriz_estudios.py::matriz
  en el plano: DIgSILENT si hay licencia y el proyecto está vinculado; si no, el abierto
                                                            src/convertersmartgrid/adaptadores/resultados_plano.py::elegir_motor
```

## pit — Plan de inversiones en transmisión

```text
web: PIT del área de demanda                                src/convertersmartgrid/presentacion/web/rutas_pit.py::crear_router
  red ← red del área desde su ámbito y su fuente            src/convertersmartgrid/aplicacion/pit/red_area.py::desde_ambito
  motor ← DIgSILENT si hay licencia y se pide; si no, el abierto (pandapower)
                                                            src/convertersmartgrid/adaptadores/pit/motores.py::elegir_motor
  si motor = DIgSILENT entonces encolar(powerfactory, guion del PIT)
                                                            tools/pit_pf.py::main
  si no, encolar(engine, flujo abierto)                     src/convertersmartgrid/adaptadores/pit/motores.py::ejecutar
  para cada año del horizonte:
      diagnóstico con los límites de la norma vigente       src/convertersmartgrid/adaptadores/pit/diagnostico.py::diagnosticar
  alternativas: aplicar cada cambio a la red y comparar     src/convertersmartgrid/adaptadores/pit/alternativas.py::evaluar
  expediente con la forma oficial y su cita normativa       src/convertersmartgrid/adaptadores/pit/expediente.py::emitir
```

## vad — Estudio de costos del VAD

```text
web: estudio VAD de la empresa                              src/convertersmartgrid/presentacion/web/vad_api.py::registrar_rutas_vad
  estudio ← crear con el perfil, el grupo, el periodo y los TdR
                                                            src/convertersmartgrid/aplicacion/vad/estudio.py::crear_estudio
  exigir que cada norma y recurso usado esté vigente        src/convertersmartgrid/aplicacion/vad/estudio.py::exigir_vigente
  encolar(engine, empresa modelo eficiente en cuatro etapas):
                                                            src/convertersmartgrid/aplicacion/vad/trabajo.py::armar_empresa_modelo
      cada sistema eléctrico, paso a paso: caracterización → dimensionamiento → costos → COyM
      dimensionar SED y tramos con el flujo de pandapower sobre la red óptima
                                                            src/convertersmartgrid/adaptadores/vad/dimensionamiento.py::dimensionar
  la red real y la red óptima se calculan por separado
  comprobar el estudio con su registro normativo            src/convertersmartgrid/aplicacion/vad/estudio.py::comprobar_estudio
```

## vnr-guia — VNR de la Guía 232-2017

```text
web: VNR del espacio (no es el adaptador de entrada VNR-GIS)
  encolar(engine, cálculo)                                  src/convertersmartgrid/presentacion/web/vnr_api.py::calcular
  modelo ← el modelo común del espacio, de la fuente que se cargó
  zonas ← mapa de densidad de carga (art. 22)              src/convertersmartgrid/aplicacion/vad/vnr_guia.py::zonificar
  cambio de tecnología de cada tramo (Anexo 6)              src/convertersmartgrid/aplicacion/vad/vnr_guia.py::equivalencia
  adaptar la red MT del sector (art. 28)                    src/convertersmartgrid/aplicacion/vad/vnr_guia.py::adaptar_red_mt
  VNR adaptado del modelo, con los costos del SICODI        src/convertersmartgrid/adaptadores/vad/vnr_estudio.py::estudio_vnr
  formatos del VNR para el VAD
```

## carriles — Colas de trabajo por carril

```text
web: cada petición larga es un trabajo; nunca se calcula dentro de la petición
  encolar(trabajo) en el carril de su tipo, uno por módulo  src/convertersmartgrid/presentacion/web/jobs.py::JobManager.submit
                                                            src/convertersmartgrid/presentacion/web/jobs.py::carril_de
     conversion, digsilent, demanda, calibracion, recalibracion, cargas, obras, planeamiento, gemelo, agentes,
     asistente, aprendizaje, correo, red, control, datos
  un hilo por carril, en serie dentro del carril            src/convertersmartgrid/presentacion/web/jobs.py::JobManager._worker
  si el tipo usa DIgSILENT entonces esperar el recurso, en orden de llegada, diciendo quién lo tiene
                                                            src/convertersmartgrid/presentacion/web/jobs.py::RecursoDIgSILENT.tomar
  correr, informar avance por WebSocket y dejar el diario
                                                            src/convertersmartgrid/presentacion/web/jobs.py::JobManager._run
  soltar DIgSILENT al terminar, falle o se cancele          src/convertersmartgrid/presentacion/web/jobs.py::RecursoDIgSILENT.soltar
  cancelar: pide parar; si aún espera, queda cancelado ya   src/convertersmartgrid/presentacion/web/jobs.py::JobManager.cancel
```

## asistente — Asistente de órdenes

```text
operador escribe una orden en la web                        src/convertersmartgrid/presentacion/web/services.py::asistente_orden
  interpretación ← tarea y datos (codificador, Transformer, LLM local; «ninguna» si es charla)
                                                            src/convertersmartgrid/aplicacion/asistente/interprete.py::interpretar
  plan ← pasos de la tarea con los datos resueltos del espacio
                                                            src/convertersmartgrid/aplicacion/asistente/plan.py::resolver
                                                            src/convertersmartgrid/aplicacion/asistente/ejecutor.py::pasos
  mostrar el plan; nada se ejecuta sin la confirmación del operador
  si confirma entonces encolar(asistente, ejecutar), que llama a la API existente paso a paso
                                                            src/convertersmartgrid/presentacion/web/services.py::asistente_ejecutar
  si un paso falla entonces revisar el error y proponer la corrección
                                                            src/convertersmartgrid/aplicacion/asistente/ejecutor.py::revisar_tras_error
```

## aprendizaje — Memoria y ciclo de aprendizaje

```text
cada corrida de la web deja su episodio en el búfer del gemelo (_digital_twin: objetos JSON y episodios.sqlite3)
y cada orden confirmada o corregida en el almacén del asistente (_asistente)
vigilancia, en cada vuelta mientras la web está abierta  src/convertersmartgrid/presentacion/web/app.py::arrancar_vigilancia
  episodios, órdenes ← nuevos desde el último ciclo, contando sin abrirlos
                                                            src/convertersmartgrid/presentacion/web/services.py::asistente_nuevos
  si episodios ≥ 10 o órdenes ≥ 20 entonces aviso (026:RF-23)
                                                            src/convertersmartgrid/aplicacion/asistente/vigilancia.py::revisar_modelos
  encolar(aprendizaje, ciclo): su carril propio; el conversor no espera (050:RF-54)
                                                            src/convertersmartgrid/presentacion/web/app.py::encolar_ciclo_aprendizaje
ciclo de aprendizaje                                        src/convertersmartgrid/aplicacion/aprendizaje_continuo.py::ejecutar_ciclo
  instantánea ← copia congelada y verificada de los episodios, las órdenes y un libro de cabecera
                                                            src/convertersmartgrid/aplicacion/aprendizaje_continuo.py::congelar_instantanea
                                                            src/convertersmartgrid/aplicacion/aprendizaje_continuo.py::verificar_instantanea
  para cada familia de ORDEN_MODELOS: su vista con particiones por observación, entrenar en el turno de GPU
                                                            src/convertersmartgrid/aplicacion/aprendizaje_continuo.py::preparar_vistas
  puertas: preflight, retención por contexto, reapertura y evaluación conjunta (y la física de la PINN y la GRU)
                                                            src/convertersmartgrid/aplicacion/aprendizaje_continuo.py::evaluar_conjunto
  registrar el candidato con su decisión: PROMOVIDO, RECHAZADO, BLOQUEADO_POR_DATOS o ERROR_ENTORNO
                                                            src/convertersmartgrid/aplicacion/model_registry.py::RegistroModelo.registrar_candidato
  si pasa todas sus puertas y reabre en un proceso nuevo entonces ponerlo en uso
                                                            src/convertersmartgrid/aplicacion/model_registry.py::RegistroModelo.promover
                                                            src/convertersmartgrid/aplicacion/aprendizaje_continuo.py::publicar_conjunto
  pendiente de integrar (otra rama): un ciclo que evalúa sin promover da por usados sus datos (050:RF-55)
Colab (113), hoy a mano
  la web prepara el paquete anonimizado de la familia en Drive
                                                            src/convertersmartgrid/presentacion/web/entrenar_colab.py::preparar
                                                            src/convertersmartgrid/aplicacion/entrenamiento_remoto.py::preparar_paquete
  el operador ejecuta el cuaderno en Colab
  «traer» comprueba la huella y deja el candidato sin activar   src/convertersmartgrid/aplicacion/entrenamiento_remoto.py::traer_candidatos
  el estudio del candidato se hace en esta máquina          src/convertersmartgrid/aplicacion/informe_colab.py::estudiar_candidato
  la orden de la puerta local se devuelve como texto: nada la ejecuta sola
fuera del ciclo y del registro: MASAC y MAPPO-GAT (050 T12), el pronóstico de 15 min (089) y la proyección anual (031)
```

## madrl — Agentes MADRL en sombra

```text
el operador pide la propuesta de obras en sombra (carril agentes)
  director ← versiones de cada aporte: política, PINN u oráculo físico, proyección aceptada y crecimiento de fijos
                                                            src/convertersmartgrid/adaptadores/coordinacion_agentes.py::Director.coordinar
  demanda ← la proyección aceptada del año y el crecimiento de los fijos (114:RF-47)
                                                            src/convertersmartgrid/adaptadores/coordinacion_agentes.py::contexto_de_demanda
  evaluador ← la PINN en uso si pasa su puerta; si no, el flujo físico (114:RF-48)
                                                            src/convertersmartgrid/adaptadores/coordinacion_agentes.py::elegir_evaluador
  MAPPO-GAT propone obra a obra con la probabilidad del actor y el valor del crítico
                                                            src/convertersmartgrid/adaptadores/mappo_sombra.py::proponer_mappo_en_sombra
  se mide junto a la regla actual (la escalera), sin aplicar nada (114:RF-7)
                                                            src/convertersmartgrid/adaptadores/masac_sombra.py::quien_acierta
  el asistente explica la propuesta                         src/convertersmartgrid/adaptadores/coordinacion_agentes.py::explicar_propuesta
  cada decisión queda como episodio con su procedencia      src/convertersmartgrid/adaptadores/coordinacion_agentes.py::AlmacenEpisodios.guardar
MASAC en las transferencias de 2 o 3 alimentadores (114:RF-59 a RF-62)
  entorno ← los alimentadores, su SET y su coordinador; acciones: solo las transferencias en maniobras
                                                            src/convertersmartgrid/adaptadores/masac_transferencias.py::entorno_de_estudio
  referencia ← la mejor combinación de transferencias, recorriéndolas todas mientras sean pocas
                                                            src/convertersmartgrid/adaptadores/masac_transferencias.py::referencia_exhaustiva
entrenar: solo en Colab o a mano, fuera del ciclo y del registro
                                                            tools/masac_agente.py::main
                                                            tools/madrl_entrenar.py::main
la puerta en alimentadores no vistos decide «pasa» o «archivar»; lo que pasa se confirma en DIgSILENT en un proyecto de prueba
                                                            src/convertersmartgrid/adaptadores/madrl_puerta.py::decidir
```

## flujo-real — El flujo de hoy, de la fuente al PIDE, PIT y VAD

```text
sistema_web: un sistema eléctrico entero por la web (pasos 1 a 8)  tools/sistema_web.py::main
                                                            tools/sistema_web.py::correr
  1. cargar la fuente (TXT, MDB o VNR-GIS, una sola): encolar(conversion, load)
  2. convertir el sistema o sus alimentadores: encolar(conversion, convert_group)
                                                            tools/sistema_web.py::_convertir_e_importar
  3. importar en DIgSILENT: encolar(digsilent, powerfactory); si el proyecto ya existe, «Red actualizada»
                                                            tools/sistema_web.py::actualizar_red_del_proyecto
     verificar el «Caso base»: encolar(digsilent, pf_verificar_base)
                                                            tools/sistema_web.py::_caso_base_verificado
  5a. indexar la cabecera y los clientes: encolar(demanda, demanda_cabecera_index, demanda_clientes_index)
  4. escanear lo que cambió el operador: encolar(digsilent, pf_escaneo)
                                                            src/convertersmartgrid/presentacion/web/services.py::escanear_alimentadores
  5b. máxima propia del año y fijas en ese instante: encolar(demanda, demanda_cabecera)
  6. calibrar el año 00 con lo medido: encolar(calibracion, ajuste_aplicar)
                                                            src/convertersmartgrid/presentacion/web/services.py::ajuste_ejecutar
     arranque ← oráculo antes de calibrar                   src/convertersmartgrid/adaptadores/oraculo_calibracion.py::arranque_con_oraculo
  7. si hay libro de cargas nuevas entonces encolar(cargas, cargas_aplicar), cada una con su año de ingreso
                                                            tools/sistema_web.py::aplicar_cargas_nuevas
  8. si «Con proyecto» entonces encolar(obras, obras_con_proyecto): escalera año a año, con su año de entrada
                                                            tools/sistema_web.py::con_proyecto
                                                            src/convertersmartgrid/presentacion/web/services.py::con_proyecto_optimizar
orquestador del asistente: el proyecto entero (pasos 9 a 12)
                                                            src/convertersmartgrid/aplicacion/asistente/orquestador.py::ejecutar_proyecto
  9. estudios en operación normal y contingencias N-1: encolar(obras, estudios)
                                                            src/convertersmartgrid/presentacion/web/services.py::estudios_ejecutar
  10. PIDE: encolar(planeamiento, pide); bloque pide-por-anio
                                                            src/convertersmartgrid/presentacion/web/services.py::pide_ejecutar
  11. informe de estudio con su libro: encolar(obras, informe_estudio)
                                                            src/convertersmartgrid/presentacion/web/services.py::informe_estudio
  12. PIT, VAD y VNR, cada uno opcional: encolar(planeamiento, pit_expediente, vad_empresa_modelo, vnr_estudio)
nota: la proyección anual se genera en el paso 10, después de calibrar el año 00; la escalera del paso 8 solo la usa si
ya hay una aceptada (de una corrida anterior); si no, sigue con la tasa del perfil.
```

## pide-por-anio — Proyección, casos por año y PIDE, PIT y VAD por año

```text
años ← año 00 = presentación − 1; detalle 04 a 07 y largo plazo 04, 08, 12, 16 y 20 (RM 428-2017, prepublicada)
                                                            src/convertersmartgrid/dominio/estudio_planeamiento.py::estudio_de
proyección anual, primero (031):                            src/convertersmartgrid/presentacion/web/services.py::_pronostico_primero
  si hay una proyección aceptada por el operador entonces usar su modelo, el elegido por métricas
                                                            src/convertersmartgrid/adaptadores/proyeccion_anual.py::proyeccion_aceptada
  si no, pronosticar con los libros del espacio y dejarla sin aceptar; el PIDE sigue con la tasa del perfil
                                                            src/convertersmartgrid/adaptadores/proyeccion_anual.py::pronosticar_estudio
  factor de cada año ← el de la proyección aceptada o (1 + tasa del perfil)^año, que el operador puede fijar a mano
                                                            src/convertersmartgrid/adaptadores/proyeccion_anual.py::alcance_anual
casos por año (030), comunes al corto plazo y al PIDE:
  para cada año: copiar «Sin proyecto», «Cargas nuevas» y «Con proyecto» a «PIDE/Año NN»
      escalar cada carga con el factor del año sobre lo calibrado: los años siguientes no se recalibran
                                                            tools/pide_pf.py::casos_del_anio
      cada carga nueva entra en su año de ingreso           tools/pide_pf.py::fraccion_en
  diagnóstico de cada año con las obras heredadas de los anteriores
                                                            tools/pide_pf.py::_por_anios
  cada obra con su año de entrada y su valor presente       src/convertersmartgrid/aplicacion/escalera_optima.py::con_valor_presente
PIT: años de programación 1 a 5, 8 y 10 de la Norma Tarifas, relativos al primer año pedido
                                                            src/convertersmartgrid/dominio/pit/norma.py::anios_de_programacion
VAD: el PIDE aprobado entra en series de sus 4 años         src/convertersmartgrid/aplicacion/vad/pide_vad.py::incorporar_pide
  anualidad del VNR de la empresa modelo: aVNR = VNR × FRC  src/convertersmartgrid/adaptadores/vad/costos.py::avnr_ser
  VNR de la Guía 232-2017: anualidad de contraste           src/convertersmartgrid/adaptadores/vad/costos.py::anualidad_vnr_real
  la TIR solo se calcula en el PIDE                         src/convertersmartgrid/aplicacion/pide_economia.py::tir
```

## cuadre-maxima — Cuadre de la máxima con la última calibración de cada alimentador

```text
sistema_web: al final de cada orden, cuadre y diagnóstico con el flujo del sistema entero (091:RF-39, RF-40)
                                                            tools/sistema_web.py::cuadre_y_diagnostico
  informes ← GET /demanda/ajuste/ultimo con por_alimentador: la última calibración aplicada de cada alimentador del
      proyecto, en cualquier ejecución del espacio, no solo la del último ajuste (091:RF-42)
                                                            src/convertersmartgrid/presentacion/web/services.py::ultimo_informe_por_alimentador
      para cada informe runs/*/salida/ajuste_cabecera_aplicacion_*.json del proyecto: el más reciente de cada
          alimentador gana; de él, solo objetivo, tolerancia, criterio del cuadre, zonas, central, calibrado_con y caso
  completar con los informes del ajuste devuelto, sin pisar los de arriba
  objetivos ← máxima, fecha, tolerancia, criterio y zonas de cada alimentador
  para cada alimentador pedido, o cada uno con objetivo:    src/convertersmartgrid/aplicacion/resumen_casos.py::cuadre_de_la_maxima
      cabecera ← la que da DIgSILENT en «Sin proyecto» con el estudio de flujo del sistema
      si no hay máxima entonces «sin máxima calibrada»
      si no hay flujo del sistema entonces «sin flujo del sistema»; si no converge, «el flujo no converge»
      si el criterio es ZONAS_DE_LA_CENTRAL (CRITERIO_POR_ZONAS) y la calibración dejó su cabecera calculada
          entonces cuadre por zonas (091:RF-43); sin cabecera calculada, se compara con la máxima entera
                                                            src/convertersmartgrid/aplicacion/resumen_casos.py::_cuadre_por_zonas
          referencia ← la cabecera que dejó la calibración, ya descontada la generación de la central
          cuadra si cada zona (aguas arriba y aguas abajo de la central) quedó en su objetivo dentro de la tolerancia
              y la cabecera del flujo es la referencia dentro de la tolerancia
      si no, cuadra si |cabecera − máxima| ≤ tolerancia × máxima (la del plan, o DESVIO_CABECERA)
  devuelve 1 si alguno «no cuadra»; fuera de norma en «Con proyecto» no es un fallo: es lo que dice el diagnóstico
estudios del sistema: el plan toma la última calibración de cada alimentador pedido (091:RF-44)
                                                            src/convertersmartgrid/presentacion/web/services.py::estudios_plan
                                                            src/convertersmartgrid/presentacion/web/services.py::ajuste_con_los_ultimos
  para cada alimentador pedido que no está en el ajuste:
      si tiene una calibración aplicada del mismo año de casos, en cualquier ejecución, entonces entra con su aviso
      si solo la tiene de otro año entonces queda fuera con ese motivo: los años no se mezclan (025:RF-37)
      si no tiene ninguna entonces queda fuera: «no está calibrado»
  el filtro por año y sus motivos están en fix/cuadre-0712 después de 2ab6b88a, aún sin commit: al integrar, esa versión
Nasca (07-12): NA205, con su central en el tramo, se recalibró aparte; los otros 12 alimentadores, calibrados antes con
otro token, salían «sin máxima calibrada» en el cuadre y fuera de los estudios. Con RF-42 a RF-44 los doce entran en el
cuadre con su última calibración y NA205 cuadra por zonas; la corrida de Nasca que lo comprueba queda para la 091 T13.
```

## escudo-agentes — Un paso del entorno de los agentes con el escudo de reglas

```text
registro común de reglas del conversor (114:RF-108): cada regla con su id, el RF que la pide y su ámbito
    (modo, máscara, episodio o maniobra); lo leen la escalera, MAPPO-GAT, MASAC y el empaquetado de Colab
  versión de la regla en sombra ← la huella del registro: cambia con cualquier regla (114:RF-113)
                                                            src/convertersmartgrid/dominio/reglas_conversor.py::huella
modo de trabajo de cada alimentador (114:RF-109): recalibración, bloque con obras, calibración o desde cero
                                                            src/convertersmartgrid/dominio/reglas_conversor.py::modo_de_trabajo
  la calibración del conversor decide con el mismo registro que una recalibración no cambia nada físico (101:RF-21)
                                                            tools/ajuste_cabecera_pf.py::sin_cambios_fisicos
entorno ← red, parámetros, modos por alimentador (un modo desconocido no entra) y evaluador
                                                            src/convertersmartgrid/adaptadores/masac_entorno.py::EntornoAgente
paso(acciones de todos los agentes)                         src/convertersmartgrid/adaptadores/masac_entorno.py::EntornoAgente.step
  máscara de cada agente ← «no hacer nada» siempre; lo demás, solo si su zona incumple
                                                            src/convertersmartgrid/adaptadores/masac_entorno.py::EntornoAgente.mascara
      alimentador: si su modo no admite obras (recalibración, bloque con obras) entonces solo «no hacer nada»
                                                            src/convertersmartgrid/dominio/reglas_conversor.py::obras_admitidas
          si no, los escalones de la escalera que corrigen su violación, en su orden
                                                            src/convertersmartgrid/adaptadores/masac_entorno.py::EntornoAgente._permitidas
          lo mismo en el entorno de MAPPO-GAT               src/convertersmartgrid/adaptadores/madrl_obras.py::EntornoObras.permitidas
      SET y sistema: una transferencia libre solo si la escalera de un alimentador fuera de norma llegó a ella;
          tomas y consignas dentro de su rango
  transferencias ofrecidas ← solo en acopladores (ElmCoup) que no son fusibles (114:RF-111) y que no puso ni cambió
      el operador (114:RF-9); uno sin uso declarado se admite diciendo que no consta
                                                            src/convertersmartgrid/adaptadores/masac_entorno.py::transferencias_de
                                                            src/convertersmartgrid/dominio/reglas_conversor.py::maniobra_admitida
  primero el sistema, luego las SET y luego los alimentadores: la consigna baja antes que las obras
  para cada agente: si eligió fuera de su máscara entonces cuenta como «no hacer nada» (114:RF-20); si no, aplicar
  medir: con por_subred (para entrenar), la subred de cada alimentador si solo hubo obras de alimentador; la red
      entera al terminar, y es la que cuenta (114:RF-41)
  recompensa común ← − costo de obras y maniobras − tiempo − castigo por lo que el operador ya deshizo;
      al terminar, − penalidad de la norma + pérdidas ahorradas, y los multiplicadores de Lagrange se actualizan (074:RF-27)
  terminado si la red queda en norma o nadie hizo nada; truncado al límite de pasos
observación por fases (114:RF-114): con MotorAbiertoFases como evaluador (082:RF-21); sin fases, Z-bus equilibrado
                                                            src/convertersmartgrid/adaptadores/masac_entorno.py::MotorAbiertoFases.predecir
                                                            src/convertersmartgrid/adaptadores/digital_twin/flujo_fases.py::resolver_red
  observación del alimentador += mínima de cada fase, desequilibrio y carga de la fase más cargada (TAM_FASES = 6)
                                                            src/convertersmartgrid/adaptadores/masac_entorno.py::tramo_de_fases
  la vara de la escalera y evaluar_flujo usan la misma carga de la fase más cargada
                                                            src/convertersmartgrid/adaptadores/masac_entorno.py::EntornoAgente._preparar_acciones
                                                            src/convertersmartgrid/adaptadores/masac_entorno.py::EntornoAgente._evaluar
episodios para entrenar (114:RF-110, 050:RF-68): fuera el que no cuadra, el «Con proyecto» sin diagnóstico y el de una
obra física en una recalibración; se cuentan aparte en descartados_por_reglas
                                                            src/convertersmartgrid/dominio/reglas_conversor.py::episodio_admitido
                                                            src/convertersmartgrid/adaptadores/coordinacion_agentes.py::episodios_obras_para_colab
```

## recompensa-pide — «Con proyecto» con los criterios del PIDE y demostraciones del coordinador

```text
demostraciones del coordinador (114:RF-124)                 src/convertersmartgrid/adaptadores/madrl_pide.py::demostraciones_de_coordinador
  para cada episodio de una cartera de PIDE del catálogo de antecedentes (116:RF-15):
      peso ← 1 si es del PIDE aprobado vigente, 0,5 si es de uno anterior; la alternativa descartada y los episodios
          medidos de la política por elemento (114:RF-56) no enseñan aquí
      si no tiene alimentador, año o familia de obra entonces se cuenta con su motivo y se sigue
      demostración ← alimentador, año, familias de obra, su inversión y las causas que resuelven
  reproducción de la cartera aprobada (072 T34): precisión, exhaustividad y F1 por alimentador y familia, cuántas
      caen en su año con su tolerancia, y lo que sobra y lo que falta, listado
                                                            src/convertersmartgrid/adaptadores/madrl_pide.py::reproduccion_de_cartera
diagnóstico de los tres casos (114:RF-125): «Sin proyecto», «Cargas nuevas» y «Con proyecto»
  lectura ← el flujo del caso (motor abierto o DIgSILENT) con la forma del diagnóstico del PIDE; no decide nada
                                                            src/convertersmartgrid/adaptadores/madrl_pide.py::lectura_del_flujo
  etiqueta ← cada problema con su causa y las alternativas que la resuelven, con los límites de la norma y el perfil
                                                            src/convertersmartgrid/adaptadores/madrl_pide.py::ejemplo_de_diagnostico
                                                            src/convertersmartgrid/aplicacion/pide.py::diagnosticar
  exactitud del agente ← F1 de los elementos por causa y su media; una causa que no ve, o que inventa, cuenta cero
                                                            src/convertersmartgrid/adaptadores/madrl_pide.py::exactitud_del_diagnostico
recompensa de «Con proyecto» (114:RF-126)                   src/convertersmartgrid/adaptadores/madrl_pide.py::recompensa_por_criterio_pide
  candidatas ← las alternativas de cada problema, las del agente y las de la escalera, con su evaluación del art. 14
  orden ← criterios de selección de alternativas del PIDE (art. 15): puntaje, descarte y sobredimensión
                                                            src/convertersmartgrid/aplicacion/pide_economia.py::priorizar
  elegida por la norma ← la primera no descartada de cada problema
  para cada problema, la que eligió el agente:
      si no es candidata de ese problema entonces error
      si está descartada (no cumple la norma, o ampliación con VAN privado negativo) entonces −1, con su motivo
      si es la elegida por la norma entonces 1
      si no, su puntaje frente al de la elegida, por debajo de 1, con el aviso si queda sobredimensionada
  recompensa ← la media de los problemas
hoy son piezas con sus pruebas: ni el paso del entorno ni el entrenamiento las llaman todavía. La arquitectura destino
(114:RF-114 a RF-122): un director LLM que elige la tarea siguiente y la explica, nunca las obras, sobre agentes
jerárquicos con restricciones y un coordinador por SET o área de demanda; la IA decide y lo normado calcula.
```

## unifilar-elk — Disposición del unifilar con ELK y su respaldo

```text
servidor: capas del plano con lo que calculó el motor para ese caso y esa revisión
  resultados ← tensión de cada barra y carga de cada tramo; con flujo por fases, también las de cada fase
                                                            src/convertersmartgrid/adaptadores/oraculo.py::resultados_por_elemento
  capas ← cada valor con su banda; cada valor por fase, con su banda decidida aquí con los límites del elemento (111:RF-37)
                                                            src/convertersmartgrid/adaptadores/resultados_plano.py::capas
                                                            src/convertersmartgrid/adaptadores/resultados_plano.py::_con_fases
navegador: unifilar de un alimentador con React Flow y ELK (frontend/src/features/plano/UnifilarFlujo.tsx, 111:RF-35 a RF-38)
  motivo ← si barras + maniobras + SED pasan de LIMITE_NODOS_FLUJO (1 500) entonces vista simple, diciendo cuántos son
  elementos ← cada barra un nodo y cada tramo una arista con sus fases; una maniobra sobre un tramo lo parte con su
      nodo, la de una barra se dibuja en la barra, cada SED cuelga de su barra o del final de su tramo; lo que no tiene
      sus dos extremos en la vista se cuenta sin dibujar            (logicaUnifilarFlujo.ts: elementosUnifilar)
  fases de cada tramo ← las letras de la fuente; sin ellas, «fases sin dato», nunca trifásico supuesto (111:RF-36)
  grafo de ELK ← la cabecera primero y las barras en el orden del servidor; capas hacia la derecha, rutas ortogonales
                                                                    (logicaUnifilarFlujo.ts: grafoElk, OPCIONES_ELK)
  clave ← alimentador, revisión y cuántas barras, tramos, maniobras y SED tiene la vista
  si la disposición de esa clave ya está guardada entonces usarla: no se recalcula   (disposicionElk.ts: disponer)
  si no, mandar el grafo al trabajador de ELK, fuera del hilo de la página        (elkTrabajador.ts)
      si el navegador no admite trabajadores, o ELK falla, entonces la promesa se rechaza con el motivo
  si hay motivo, o el operador elige «vista simple», entonces la vista simple de siempre (UnifilarRed), con el motivo
  si no, React Flow con las posiciones de ELK: los tramos de menos de tres fases rotulados con sus letras, cada barra
      con sus fases y su tensión por fase en su información emergente y en su lectura accesible, y las bandas del
      servidor; sin valores por fase, «flujo equilibrado»
  el navegador no decide ninguna regla eléctrica: las fases son las de la fuente y las bandas, las del servidor
validador de la compilación (065:RF-3): el texto de un mensaje ya no se toma por un recurso
                                                            src/convertersmartgrid/presentacion/web/runtime.py::_referencias_js
```
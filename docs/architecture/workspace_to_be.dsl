workspace extends workspace.dsl {

    // C4 TO-BE de ConverterSmartGrid (034:RF-34, F-20 del Plan Maestro V1, 2026-11-14).
    // Extiende el modelo AS-IS de workspace.dsl: no redefine ninguno de sus elementos, solo declara las fronteras
    // nuevas o cambiadas, y cada elemento nuevo cita el ADR de docs/architecture/adr/ que lo decide (034:RF-37).
    // Lo que existe, o tiene spec aprobada en implementación, sigue en el AS-IS (Aclaración de 034:RF-31).
    // Los enlaces se fijan a la revisión 00d30651, base de esta TO-BE; nunca a main ni a una ruta de la máquina.
    // Limitación: sin Java ni Docker en la máquina, el DSL no se ha validado con Structurizr; se valida con el AS-IS.
    // Desde el 2026-12-05 la TO-BE del 14-11 se conserva sin cambios: lo que decidía ya está en el AS-IS (workspace.dsl,
    // con el flujo real, la proyección, los casos por año y las fuentes) o en su ADR, y las pruebas de la 034 (RF-34 a
    // RF-41) la leen con sus ADR. Una frontera nueva que ya existe va en el AS-IS y en un ADR.
    // 07-12, por orden del usuario de ese día: recibe además el destino del MADRL que toma el control (114:RF-114 a
    // RF-126, ADR-014). Lo que ya está en el código integrado o con su tarea cerrada (el registro de reglas, 114 T47; lo
    // que el PIDE enseña, T58 a T60; MAPPO-GAT, MASAC y su director) va en el AS-IS; el evaluador por fases también,
    // marcado en rama sin integrar, y se da por hecho al cerrar 114 T48. Aquí solo lo que falta: director LLM, coordinadores, agentes HAPPO-L y HASAC, escudo con los estudios
    // abiertos como restricciones, corpus de redes, arnés, acciones de operación, puertas y control. Usuario, 07-12: «el
    // MADRL debe aprender a controlar, a ejecutar códigos, a ordenar al equipo de modelos». La IA decide y lo normado
    // calcula: ningún agente calcula un costo ni una obra fuera de los módulos normados.

    model {
        oda = softwareSystem "Convertidor DWG del operador" "Convertidor de DXF a DWG que el operador ya tiene instalado (ODA File Converter u otro que declare la configuración); el conversor solo lo detecta, no lo distribuye." {
            url "https://github.com/Mac-Tapia/ConverterSmartGrid/blob/00d306517047c7588f18adcdc1a017becccfb175/specs/107-plan-de-inversiones-en-transmision/spec.md"
            tags "External,TO-BE"
            properties {
                "ADR" "ADR-006"
                "Estado" "pendiente"
            }
        }

        !element conversor {
            cadWriter = container "Planos y unifilares en DXF" "Escribe en DXF los planos A3 y los unifilares de cada alternativa y año; el DXF es la entrega garantizada y el DWG, un añadido si hay convertidor." "Python + ezdxf" {
                url "https://github.com/Mac-Tapia/ConverterSmartGrid/blob/00d306517047c7588f18adcdc1a017becccfb175/specs/107-plan-de-inversiones-en-transmision/spec.md"
                tags "Engine,TO-BE"
                properties {
                    "ADR" "ADR-006"
                    "Spec" "107, 072"
                }
            }
        }

        !element api {
            cmpFachadaServicios = component "Fachada de servicios" "web/services.py como fachada estable: delega cada caso de uso y no gana lógica; se retira cuando no quede consumidor." "Python" {
                url "https://github.com/Mac-Tapia/ConverterSmartGrid/blob/00d306517047c7588f18adcdc1a017becccfb175/specs/002-arquitectura-por-capas/tasks.md"
                tags "API,TO-BE"
                properties {
                    "ADR" "ADR-002"
                    "Spec" "002 T7, T9"
                }
            }
            cmpCasosDeUso = component "Casos de uso por subsistema" "Un módulo de aplicación por caso de uso, sacado de la fachada de uno en uno, con respuestas REST y DGS idénticos byte a byte." "Python" {
                url "https://github.com/Mac-Tapia/ConverterSmartGrid/blob/00d306517047c7588f18adcdc1a017becccfb175/specs/002-arquitectura-por-capas/spec.md"
                tags "API,TO-BE"
                properties {
                    "ADR" "ADR-002"
                    "Spec" "002"
                }
            }
        }

        // ------------------------------------------------------------------ el MADRL que toma el control (ADR-014)
        // Arquitectura elegida el 07-12 (114, «El MADRL toma el control del conversor»): un director LLM sobre agentes
        // jerárquicos heterogéneos con restricciones; un coordinador por SET o área de demanda; obras de MAPPO-GAT a
        // HAPPO-L y transferencias de MASAC a HASAC; el escudo de RF-108; arranque fuera de línea con las corridas reales y
        // las demostraciones del PIDE; en línea sobre el motor abierto en Colab H100; sombra y puertas antes del control.
        !element conversor {
            madCorpus = container "Corpus de redes de los agentes" "Las redes con que entrenan y se examinan los agentes: el grafo del gemelo de los cuatro sistemas eléctricos de la empresa de prueba (Pisco, Nasca, Ica y Chincha) con su huella, y las redes enteras de las distribuidoras convertidas desde su VNR-GIS oficial, una fuente por empresa, sin mezclarlas; lo que sale a Colab, con seudónimos." "JSON + SHA-256" {
                tags "Store,TO-BE"
                properties {
                    "ADR" "ADR-014"
                    "Spec" "114, 080, 113"
                    "RF" "114:RF-123, 113:RF-23"
                }
            }
        }

        !element agents {
            madDirector = component "Director LLM" "Elige la tarea siguiente del catálogo del asistente y la explica, nunca las obras; consulta el RAG de las normas. Un plan inválido se corrige una vez y, si no, sigue la secuencia determinista." "LLM local + catálogo de tareas" {
                tags "AI,TO-BE"
                properties {
                    "ADR" "ADR-014"
                    "Spec" "114"
                    "RF" "114:RF-121"
                }
            }
            madAcciones = component "Acciones de operación del conversor" "Las tareas del catálogo del asistente como acciones: cargar un TXT, una MDB o un VNR-GIS, leer los libros cargados, convertir, calibrar y correr un estudio o un módulo; las valida el mismo validador de órdenes, y lo rechazado entra en la observación con su motivo." "Python" {
                tags "AI,TO-BE"
                properties {
                    "ADR" "ADR-014"
                    "Spec" "114"
                    "RF" "114:RF-117"
                }
            }
            madCoordinador = component "Coordinadores por SET o área de demanda" "Uno por SET o área de demanda y uno por sistema, con cualquier número de alimentadores, sistemas y empresas: reparte las familias de obra por alimentador y año y propone las carteras del PIDE y del PIT y las opciones de diseño del VAD, que calculan los módulos normados. Recompensa vectorial (CAPEX y O&M del SICODI o de los módulos estándar sin mezclar, pérdidas, ENS y violaciones), su valor presente a 10 años y el frente de Pareto." "PyTorch" {
                tags "AI,TO-BE"
                properties {
                    "ADR" "ADR-014"
                    "Spec" "114"
                    "RF" "114:RF-115, RF-116, RF-120, RF-124"
                }
            }
            madHappo = component "Agente de alimentador HAPPO-L" "Obras del alimentador con HAPPO y lagrangiano PID, sucesor de MAPPO-GAT; cada paso, un año del PIDE con las obras heredadas con su año de entrada." "PyTorch: HAPPO + lagrangiano PID" {
                tags "AI,TO-BE"
                properties {
                    "ADR" "ADR-014"
                    "Spec" "114"
                    "RF" "114:RF-115, RF-122"
                }
            }
            madHasac = component "Agente de alimentador HASAC" "Transferencias de carga entre alimentadores de la misma SET o área, sucesor de MASAC; solo maniobras en interruptor o seccionador." "PyTorch: HASAC" {
                tags "AI,TO-BE"
                properties {
                    "ADR" "ADR-014"
                    "Spec" "114"
                    "RF" "114:RF-111, RF-115, RF-122"
                }
            }
            madEscudo = component "Escudo de reglas y estudios" "Cada acción de un agente pasa por las reglas del conversor con su huella y por las restricciones de los estudios abiertos; lo que no las cumple no se ejecuta." "Python" {
                tags "AI,TO-BE"
                properties {
                    "ADR" "ADR-014"
                    "Spec" "114"
                    "RF" "114:RF-108, RF-119"
                }
            }
            madArnes = component "Arnés de los agentes" "Un hilo por entorno de agentes: registra cada episodio (acciones, observación, recompensa, reglas aplicadas, motor y versión), se cancela por su fichero y retoma lo hecho, sin tomar DIgSILENT ni la GPU fuera de sus turnos." "Python + hilos" {
                tags "AI,TO-BE"
                properties {
                    "ADR" "ADR-014"
                    "Spec" "114"
                    "RF" "114:RF-118"
                }
            }
            madPuertas = component "Puertas de control" "Ninguna política en control sin valor presente no peor que la escalera, 0 violaciones tras el escudo, concordancia de «factible» con DIgSILENT de al menos el 95 % y generalización a un sistema no visto; la reproducción de la cartera aprobada del PIDE, como medida." "Python" {
                tags "AI,TO-BE"
                properties {
                    "ADR" "ADR-014"
                    "Spec" "114, 072"
                    "RF" "114:RF-122, RF-124"
                }
            }
            madControl = component "Agentes en control" "La política que pasó sus puertas ejecuta por las acciones de operación validadas; hasta entonces, sombra junto a la regla actual." "Python" {
                tags "AI,TO-BE"
                properties {
                    "ADR" "ADR-014"
                    "Spec" "114"
                    "RF" "114:RF-122"
                }
            }
        }

        !element flowEngines {
            madEstudiosAbiertos = component "Estudios abiertos de los agentes" "Con el motor abierto, los estudios que hoy hace DIgSILENT: flujo por fases, N-1, cortocircuito IEC 60909, confiabilidad, capacidad y perfil, con la tolerancia de la spec 117 frente a DIgSILENT; N-1, cortocircuito y confiabilidad son restricciones, no acciones." "Python: power-grid-model, OpenDSS" {
                tags "Engine,TO-BE"
                properties {
                    "ADR" "ADR-014"
                    "Spec" "114, 082"
                    "RF" "114:RF-114, RF-119"
                }
            }
        }

        // ------------------------------------------------------------------ relaciones nuevas
        cmpWeb -> cmpFachadaServicios "Llama como hasta hoy"
        cmpFachadaServicios -> cmpCasosDeUso "Delega, un caso de uso por commit"
        cmpCasosDeUso -> cmpEntrada "Carga y convierte por los puertos"
        cmpCasosDeUso -> cmpEstudios "Lanza estudios por el carril de su cola"
        planning -> cadWriter "Pide planos A3 de las obras"
        pit -> cadWriter "Pide unifilares por alternativa y año"
        cadWriter -> workspaceStore "Publica el DXF, de forma duradera, en el expediente"
        cadWriter -> oda "Convierte a DWG solo si lo detecta; si no, avisa cómo obtenerlo"
        gisEditor -> cmpSalida "Lee el GeoJSON del mismo modelo; sin grafo propio"

        // ------------------------------------------------------------------ el MADRL que toma el control (ADR-014)
        twin -> madCorpus "Grafo del gemelo de Pisco, Nasca, Ica y Chincha, con su huella (114:RF-123)"
        vnr -> madCorpus "Redes enteras de cada distribuidora desde su VNR-GIS oficial, una fuente por empresa (080)"
        madCorpus -> colab "Entrenamiento en línea sobre el motor abierto en Colab H100, con seudónimos (113:RF-23)"
        madCorpus -> madArnes "Las redes de cada entorno"
        jobs -> madArnes "Un hilo por entorno de agentes, en el carril agentes (114:RF-118)"
        madArnes -> agentEpisodeStore "Cada episodio con sus reglas, su motor y su versión"
        madArnes -> madDirector "Corre el entorno; se cancela por su fichero y retoma lo hecho"
        madDirector -> assistant "Elige la tarea siguiente del catálogo y la explica; nunca las obras (114:RF-121)"
        madDirector -> llm "Plan y explicación; un plan inválido se corrige una vez"
        madDirector -> madAcciones "La tarea elegida"
        madDirector -> madCoordinador "El alcance: sistema, SET o área de demanda"
        madAcciones -> cmpAsisNucleo "El mismo validador de órdenes: efectos y reglas (114:RF-117)"
        madAcciones -> jobs "Cada tarea en el carril de su módulo"
        agentEpisodeStore -> madCoordinador "Arranque fuera de línea con las corridas reales"
        pzPideAgentes -> madCoordinador "Demostraciones de las carteras del PIDE con su peso (114:RF-124)"
        madCoordinador -> madHappo "Familias de obra por alimentador y año"
        madCoordinador -> madHasac "Transferencias dentro de su SET o área"
        madCoordinador -> planning "Propone la cartera del PIDE; el módulo normado la calcula y la comprueba (114:RF-120)"
        madCoordinador -> pit "Propone la cartera del PIT; el módulo normado la calcula"
        madCoordinador -> vad "Propone opciones de diseño; el VAD las calcula"
        madCoordinador -> vnrGuia "Solo avisos, nunca costos (114:RF-120)"
        madHappo -> madEscudo "Cada acción pasa el escudo"
        madHasac -> madEscudo "Cada acción pasa el escudo"
        madHappo -> pzEvaluadorFases "Cada paso, un año del PIDE por fases"
        madHasac -> pzEvaluadorFases "Cada paso por fases"
        madEscudo -> pzReglas "Las reglas del conversor con su huella (114:RF-108)"
        madEscudo -> madEstudiosAbiertos "N-1, cortocircuito y confiabilidad como restricciones (114:RF-119)"
        madEstudiosAbiertos -> cmpMotoresAbiertos "Flujo por fases con power-grid-model u OpenDSS"
        colab -> madPuertas "Políticas entrenadas, traídas sin activar"
        madPuertas -> nativeRunner "Concordancia de «factible» con DIgSILENT (114:RF-122)"
        madPuertas -> pzRegistro "El candidato y su decisión, con sus huellas"
        madHappo -> assistant "En sombra junto a la regla actual, hasta pasar sus puertas"
        madHasac -> assistant "En sombra junto a la regla actual, hasta pasar sus puertas"
        madPuertas -> madControl "Solo la política que pasó sus puertas"
        madControl -> madAcciones "Ejecuta por las tareas validadas"
    }

    views {
        container conversor "ToBe-Contenedores" "TO-BE: contenedores con las fronteras nuevas (DXF) y sus ADR" {
            include *
            autoLayout lr
        }

        component api "ToBe-Componentes-Web" "TO-BE: la fachada de servicios delega en casos de uso (ADR-002)" {
            include *
            autoLayout lr
        }

        component dgs "ToBe-Componentes-Salida" "TO-BE: el editor del plano lee la salida del mismo modelo (ADR-009)" {
            include *
            autoLayout lr
        }

        component agents "ToBe-Componentes-Agentes" "TO-BE: el MADRL que toma el control, con su director, sus coordinadores, su escudo y sus puertas (ADR-014)" {
            include *
            autoLayout lr
        }

        component flowEngines "ToBe-Componentes-Motores-abiertos" "TO-BE: los estudios abiertos como restricciones de los agentes (ADR-014)" {
            include *
            autoLayout lr
        }

        dynamic agents "ToBe-MADRL-Control" "TO-BE: de la red del corpus a una política en control" {
            madCorpus -> madArnes "1. Las redes de cada entorno"
            madArnes -> madDirector "2. Corre el entorno en su hilo"
            madDirector -> madCoordinador "3. Tarea y alcance"
            madCoordinador -> madHappo "4. Familias de obra por alimentador y año"
            madHappo -> madEscudo "5. Cada acción pasa el escudo"
            // Sin el paso del escudo a los estudios abiertos: madEstudiosAbiertos es un componente de flowEngines y
            // Structurizr solo admite en esta vista los componentes de «agents»; esa relación va en ToBe-Componentes-Agentes.
            madCorpus -> colab "6. Entrenamiento en línea en Colab H100"
            colab -> madPuertas "7. Política traída sin activar"
            madPuertas -> madControl "8. Solo si pasa sus puertas"
            madControl -> madAcciones "9. Ejecuta por las tareas validadas"
            autoLayout lr
        }

        styles {
            element "TO-BE" {
                border dashed
                stroke #b4591d
                strokeWidth 4
            }
        }
    }
}

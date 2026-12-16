workspace "ConverterSmartGrid" "Arquitectura C4 navegable desde fuentes hasta entregables. Cifras del catálogo generado (spec 090) en la revisión fc2ac64d, 25-11-2026: 626 módulos de Python en 39 subsistemas." {

    // Las relaciones de componentes no se suben solas a los contenedores: cada vista muestra solo lo declarado.
    !impliedRelationships false

    // Los enlaces apuntan a la revisión fijada fc2ac64d, nunca a una ruta de la máquina.
    // 090:RF-19: cada componente nombra en «Subsistemas» los grupos de docs/architecture/subsistemas.json que reúne;
    // sus ficheros, las cifras de arriba y la marca «en implementación» las pone tools/generar_c4.py --escribir desde
    // docs/ARQUITECTURA_CATALOGO.md; tests/test_arquitectura_c4_al_dia.py exige su --comprobar. Cada grupo va en un solo componente.
    // 090:RF-20 a RF-22: «Motores abiertos de flujo» lleva una propiedad «Motor <nombre>» por cada motor de MOTORES
    // (adaptadores/digital_twin/motores_flujo.py), y «Colas de trabajo» una «Carril <nombre>» por cada carril de LANES
    // (presentacion/web/jobs.py); generar_c4.py --comprobar nombra el que falte o sobre. El VNR de la Guía 232-2017 es un
    // contenedor aparte del adaptador de entrada VNR-GIS y del VAD. El pseudocódigo de cada flujo: pseudocodigo.md (RF-23).
    // 07-12: el registro de reglas, lo que el PIDE enseña y el evaluador por fases de los agentes (114:RF-108 a RF-126), y
    // el unifilar de React Flow del plano (111:RF-35 a RF-39), vienen de las ramas feat/ia-control-0712,
    // feat/madrl-fases-0712 y feat/unifilar-react-flow-0712. Sus ficheros aún no están en la revisión fijada de los
    // enlaces: van en «Código» o en sus propiedades, sin enlace, y las piezas nuevas no tienen «Subsistemas» porque son
    // de la inteligencia («Inteligencia» «pieza»), como el director. El evaluador por fases sigue en rama, sin commit
    // (114 T48 abierta). Este DSL se integra después de feat/ia-control-0712 y feat/madrl-fases-0712, o en el mismo
    // cambio, nunca antes: la copia de tests/test_arquitectura_c4_al_dia.py lleva cada «Código» del DSL, y sin
    // dominio/reglas_conversor.py ni adaptadores/madrl_pide.py en el árbol sus pruebas dan FileNotFoundError.

    model {
        operador = person "Operador eléctrico" "Elige el alcance, confirma cada escritura y decide con evidencia." {
            url "http://127.0.0.1:8765/"
            tags "Person"
        }

        // ------------------------------------------------------------------ sistemas externos
        // 090:RF-31: tres fuentes de red independientes, cada una con su lector (adaptadores/sources/__init__.py::adapter_for),
        // que nunca se mezclan; los libros de demanda no son una fuente de red.
        fuentes = softwareSystem "Fuente TXT" "RED, CARGA y BD_Equipo, en sus dos disposiciones; se carga por su ruta." {
            url "https://github.com/Mac-Tapia/ConverterSmartGrid/blob/fc2ac64db270bb6680e3d81f69c07436a1d81344/src/convertersmartgrid/adaptadores/sources/txt.py"
            tags "External"
        }

        fuenteMdb = softwareSystem "Fuente Access (MDB)" "Base .mdb con la red y su catálogo de equipos; se carga por su ruta." {
            url "https://github.com/Mac-Tapia/ConverterSmartGrid/blob/fc2ac64db270bb6680e3d81f69c07436a1d81344/src/convertersmartgrid/adaptadores/sources/mdb.py"
            tags "External"
        }

        vnrGis = softwareSystem "Fuente VNR-GIS" "Paquete VNR-GIS de cualquier distribuidora; las copias .bak se restauran en SQL Server Express." {
            url "https://github.com/Mac-Tapia/ConverterSmartGrid/tree/fc2ac64db270bb6680e3d81f69c07436a1d81344/src/convertersmartgrid/adaptadores/entrada/vnr"
            tags "External"
        }

        libros = softwareSystem "Libros de demanda" "Medición de cabecera por año y libros de clientes: máxima, fijas y proyección." {
            url "https://github.com/Mac-Tapia/ConverterSmartGrid/blob/fc2ac64db270bb6680e3d81f69c07436a1d81344/src/convertersmartgrid/aplicacion/demanda_medida.py"
            tags "External"
        }

        colab = softwareSystem "Google Colab" "Entrena con el paquete anonimizado que la web deja en Drive; lo que vuelve se trae a colab/traidos sin activar." {
            url "https://github.com/Mac-Tapia/ConverterSmartGrid/blob/fc2ac64db270bb6680e3d81f69c07436a1d81344/src/convertersmartgrid/aplicacion/entrenamiento_remoto.py"
            tags "External,en implementación"
            properties {
                "Estado" "en implementación"
                "Spec" "113"
            }
        }

        rm428 = softwareSystem "RM 428-2017-MEM/DM" "Prepublicada, de referencia: metodología del PIDE, años 04 a 07 en detalle y 04, 08, 12, 16 y 20 de largo plazo." {
            url "https://github.com/Mac-Tapia/ConverterSmartGrid/blob/fc2ac64db270bb6680e3d81f69c07436a1d81344/config/pide_universal_2017.json"
            tags "External"
        }

        normaTarifas = softwareSystem "Norma Tarifas (RCD 217-2013)" "Años de programación de la demanda del PIT: 1 a 5, 8 y 10 (art. 5.9.4)." {
            url "https://github.com/Mac-Tapia/ConverterSmartGrid/blob/fc2ac64db270bb6680e3d81f69c07436a1d81344/config/normativa/rcd_217_2013.json"
            tags "External"
        }

        regulador = softwareSystem "Osinergmin / COES / MINEM" "Entes públicos: normas con su vigencia, costos oficiales y formatos del PIDE, del PIT y del VAD." {
            url "https://github.com/Mac-Tapia/ConverterSmartGrid/blob/fc2ac64db270bb6680e3d81f69c07436a1d81344/specs/README.md"
            tags "External"
        }

        powerfactory = softwareSystem "DIgSILENT PowerFactory" "Opcional, con licencia, 2021 o posterior: importa, verifica, calibra y estudia la red; sin él, los motores abiertos." {
            url "https://github.com/Mac-Tapia/ConverterSmartGrid/blob/fc2ac64db270bb6680e3d81f69c07436a1d81344/tools/powerfactory_acceptance.py"
            tags "Native"
        }

        llm = softwareSystem "LLM local" "Ollama en esta máquina, para el asistente y su revisión; solo direcciones locales." {
            url "https://github.com/Mac-Tapia/ConverterSmartGrid/blob/fc2ac64db270bb6680e3d81f69c07436a1d81344/src/convertersmartgrid/aplicacion/asistente/ollama.py"
            tags "External"
        }

        // 090:RF-31: decisión del usuario del 05-12: la nube es solo almacenamiento en Google Drive; OneDrive y el correo, opcionales.
        nube = softwareSystem "Google Drive" "Almacenamiento con la cuenta del operador: fuentes, expedientes y paquetes de Colab; OneDrive, opcional." {
            url "https://github.com/Mac-Tapia/ConverterSmartGrid/blob/fc2ac64db270bb6680e3d81f69c07436a1d81344/src/convertersmartgrid/adaptadores/nube/google_drive.py"
            tags "External"
            properties {
                "Spec" "109"
            }
        }

        correo = softwareSystem "Correo" "Opcional: Gmail u Outlook con la cuenta del operador." {
            url "https://github.com/Mac-Tapia/ConverterSmartGrid/blob/fc2ac64db270bb6680e3d81f69c07436a1d81344/src/convertersmartgrid/adaptadores/correo/proveedores.py"
            tags "External"
            properties {
                "Spec" "110"
            }
        }

        // ------------------------------------------------------------------ el sistema
        conversor = softwareSystem "ConverterSmartGrid" "Convierte, valida, calibra, estudia y documenta redes de distribución en la máquina del operador." {
            url "https://github.com/Mac-Tapia/ConverterSmartGrid/blob/fc2ac64db270bb6680e3d81f69c07436a1d81344/README.md"

            frontend = container "Interfaz web" "Selección, seguimiento, confirmación y descarga; compilada en frontend/dist." "React + TypeScript" {
                url "https://github.com/Mac-Tapia/ConverterSmartGrid/tree/fc2ac64db270bb6680e3d81f69c07436a1d81344/frontend/src"
                tags "Web"
                cmpInterfaz = component "Interfaz común" "Compilación, cliente tipado de la API y piezas comunes de las pestañas (110 ficheros)." "React + TypeScript" {
                    url "https://github.com/Mac-Tapia/ConverterSmartGrid/tree/fc2ac64db270bb6680e3d81f69c07436a1d81344/frontend/src"
                    tags "Web"
                    properties {
                        "Subsistemas" "Interfaz: compilación, cliente de la API y piezas comunes (`frontend/`)"
                    }
                }
                cmpInterfazConversion = component "Conversión y perfil" "Entradas, alimentadores, opciones, reconstrucción y perfil de la empresa (7 ficheros)." "React + TypeScript" {
                    url "https://github.com/Mac-Tapia/ConverterSmartGrid/tree/fc2ac64db270bb6680e3d81f69c07436a1d81344/frontend/src/features/conversion"
                    tags "Web"
                    properties {
                        "Subsistemas" "Interfaz: conversión y perfil de la empresa"
                    }
                }
                cmpInterfazEstudios = component "Cargas, estudios, obras e informes" "«Cargas en DIgSILENT», demanda, estudios, obras e informes (36 ficheros)." "React + TypeScript" {
                    url "https://github.com/Mac-Tapia/ConverterSmartGrid/tree/fc2ac64db270bb6680e3d81f69c07436a1d81344/frontend/src/features/powerfactory"
                    tags "Web"
                    properties {
                        "Subsistemas" "Interfaz: «Cargas en DIgSILENT», estudios, obras e informes"
                    }
                }
                cmpInterfazRegulatorio = component "Módulos regulatorios" "Pestañas del PIT, del VAD, del VNR y de la biblioteca normativa (7 ficheros)." "React + TypeScript" {
                    url "https://github.com/Mac-Tapia/ConverterSmartGrid/tree/fc2ac64db270bb6680e3d81f69c07436a1d81344/frontend/src/features/pit"
                    tags "Web"
                    properties {
                        "Subsistemas" "Interfaz: módulos regulatorios (PIT, VAD, VNR y biblioteca normativa)"
                    }
                }
                cmpInterfazNube = component "Nube y correo" "Elegir fuentes de la nube, publicar expedientes y ver versiones nuevas (5 ficheros)." "React + TypeScript" {
                    url "https://github.com/Mac-Tapia/ConverterSmartGrid/tree/fc2ac64db270bb6680e3d81f69c07436a1d81344/frontend/src/features/nube"
                    tags "Web"
                    properties {
                        "Subsistemas" "Interfaz: nube y correo"
                    }
                }
                cmpInterfazAsistente = component "Asistente en la web" "Órdenes, equipo, monitor, tarjeta del operador y aprendizaje (10 ficheros)." "React + TypeScript" {
                    url "https://github.com/Mac-Tapia/ConverterSmartGrid/tree/fc2ac64db270bb6680e3d81f69c07436a1d81344/frontend/src/features/asistente"
                    tags "Web"
                    properties {
                        "Subsistemas" "Interfaz: asistente"
                    }
                }
                cmpInterfazPruebas = component "Pruebas de la interfaz" "Pruebas sin navegador de las pestañas y de la lógica (66 ficheros)." "Node test runner" {
                    url "https://github.com/Mac-Tapia/ConverterSmartGrid/tree/fc2ac64db270bb6680e3d81f69c07436a1d81344/frontend/test"
                    tags "Web"
                    properties {
                        "Subsistemas" "Interfaz: pruebas de `frontend/test/`"
                    }
                }
            }

            gisEditor = container "Editor sobre el plano" "Ver la red, elegir un equipo, proponer maniobras u obras y ver los resultados en el mismo trazo, sin tocar el Caso base; el unifilar, con React Flow y la disposición de ELK en un trabajador." "React + Leaflet + React Flow" {
                url "https://github.com/Mac-Tapia/ConverterSmartGrid/blob/fc2ac64db270bb6680e3d81f69c07436a1d81344/specs/111-editor-electrico-sobre-el-plano-gis/spec.md"
                tags "Web"
                properties {
                    "Spec" "111"
                    "Unifilar" "frontend/src/features/plano/UnifilarFlujo.tsx y logicaUnifilarFlujo.ts: React Flow 13 (@xyflow/react 13.0.3, MIT) en lugar de los grids de DIgSILENT; cada barra un nodo, cada tramo una arista ortogonal con sus fases y cada maniobra un nodo de dos puertos con su estado (111:RF-35, RF-36)."
                    "Disposición" "frontend/src/features/plano/elkTrabajador.ts y disposicionElk.ts: ELK 0.12 (elkjs 0.12.2, EPL-2.0) por capas, en un trabajador fuera del hilo de la página, para que un alimentador de cientos de barras no congele la pestaña (111:RF-35, RF-39)."
                    "Valores por fase" "Con el flujo por fases del motor abierto, la tensión de cada fase de la barra y la cargabilidad de cada fase del tramo, con la banda que decide el servidor (oraculo.resultados_por_elemento, resultados_plano.capas con por_fase, api_contract.ValorFaseRespuesta); con el equilibrado, un solo valor y lo dice (111:RF-37)."
                    "Vista simple" "Si ELK falla o la vista pasa de LIMITE_NODOS_FLUJO (1500) elementos, el unifilar simple de siempre, diciendo por qué (111:RF-38)."
                }
            }

            security = container "Puerta de seguridad" "Host, Origin, token de sesión, política de contenido, edición y salidas a la red." "Middleware ASGI" {
                url "https://github.com/Mac-Tapia/ConverterSmartGrid/blob/fc2ac64db270bb6680e3d81f69c07436a1d81344/src/convertersmartgrid/presentacion/web/seguridad.py"
                tags "API"
            }

            api = container "API web" "REST y WebSocket: 309 rutas y 13 del VNR-GIS. Valida pedidos y coordina trabajos; no calcula." "FastAPI / Python 3.12" {
                url "https://github.com/Mac-Tapia/ConverterSmartGrid/blob/fc2ac64db270bb6680e3d81f69c07436a1d81344/src/convertersmartgrid/presentacion/web/app.py"
                tags "API"
                cmpWeb = component "Web" "Rutas, servicios, colas, seguridad, custodia, doctor, soporte y las API del PIT, VAD, VNR, normativa, nube y correo (47 ficheros)." "Python" {
                    url "https://github.com/Mac-Tapia/ConverterSmartGrid/tree/fc2ac64db270bb6680e3d81f69c07436a1d81344/src/convertersmartgrid/presentacion/web"
                    tags "API"
                    properties {
                        "Subsistemas" "Web: `web/`"
                    }
                }
            }

            jobs = container "Colas de trabajo" "Carriles conversion, digsilent, demanda, calibracion, recalibracion, cargas, obras, abierto, planeamiento, gemelo, agentes, asistente, aprendizaje, correo, red, control y datos; el de control solo cancela." "Hilos y colas de Python" {
                url "https://github.com/Mac-Tapia/ConverterSmartGrid/blob/fc2ac64db270bb6680e3d81f69c07436a1d81344/src/convertersmartgrid/presentacion/web/jobs.py"
                tags "Queue"
                properties {
                    "Carril conversion" "Leer la fuente, reconstruir, convertir y el catálogo (002:RF-40)."
                    "Carril digsilent" "Importar, leer, verificar, escanear y actualizar la red; toma el recurso DIgSILENT."
                    "Carril demanda" "Libros, máximas, fijas y cruce de clientes, sin DIgSILENT."
                    "Carril calibracion" "Ajuste a la máxima y transformadores; toma el recurso DIgSILENT."
                    "Carril recalibracion" "Solo espera: sus pasos (tools/sistema_web.py) van al carril de su módulo; reserva DIgSILENT en su espacio (086:RF-132)."
                    "Carril cargas" "Cargas nuevas y su mapa; toma el recurso DIgSILENT."
                    "Carril obras" "Obras, estudios, protecciones, confiabilidad e informes; DIgSILENT según la orden."
                    "Carril abierto" "Estudios con el motor abierto, sin DIgSILENT o a la vez que él; nunca toma su recurso (117:RF-7)."
                    "Carril planeamiento" "PIDE, PIT, VAD y VNR de la Guía; DIgSILENT según la orden."
                    "Carril gemelo" "Gemelo, pronóstico, evaluación y deriva."
                    "Carril agentes" "Agentes que proponen en sombra."
                    "Carril asistente" "Solo espera: cada paso del plan confirmado encola en el carril de su módulo."
                    "Carril aprendizaje" "Ciclo de aprendizaje, entrenamiento del asistente y Colab, aparte del conversor (050:RF-54)."
                    "Carril correo" "Envío de informes; espera a la red, no al motor ni a DIgSILENT (110)."
                    "Carril red" "Búsqueda de la publicación oficial del VNR-GIS; espera a la red (080:RF-61)."
                    "Carril control" "Solo cancela, para parar lo que corre con el asistente ocupado (070:RF-33)."
                    "Carril datos" "Copia de los datos, descargas y nube."
                    "Recurso DIgSILENT" "No es un carril: un dueño en toda la web, en orden de llegada; lo toman los tipos de USAN_DIGSILENT y, según la orden, los de DIGSILENT_SEGUN_LA_ORDEN (002:RF-42)."
                }
            }

            custody = container "Custodia de fuentes" "Ejecuciones fuente inmutables con alcance y huellas, sin mezclar fuentes." "Ficheros + SHA-256" {
                url "https://github.com/Mac-Tapia/ConverterSmartGrid/blob/fc2ac64db270bb6680e3d81f69c07436a1d81344/src/convertersmartgrid/presentacion/web/source_runs.py"
                tags "Store"
            }

            cloudConn = container "Conector de nube" "Elige fuentes en la nube, avisa de cambios y sube expedientes; cada estudio usa una copia fija con huella." "Python" {
                url "https://github.com/Mac-Tapia/ConverterSmartGrid/blob/fc2ac64db270bb6680e3d81f69c07436a1d81344/specs/109-fuentes-y-expedientes-en-la-nube-desde-la-web/spec.md"
                tags "API"
                properties {
                    "Spec" "109"
                }
                cmpNube = component "Nube" "Proveedores Google Drive y OneDrive, OAuth, cuentas, cofre y salida a la nube (11 ficheros)." "Python" {
                    url "https://github.com/Mac-Tapia/ConverterSmartGrid/tree/fc2ac64db270bb6680e3d81f69c07436a1d81344/src/convertersmartgrid/adaptadores/nube"
                    tags "API"
                    properties {
                        "Subsistemas" "Nube: Google Drive y OneDrive (spec 109)"
                    }
                }
            }

            mailer = container "Envío de informes" "Envía el informe cerrado o un enlace privado a su expediente, con vista previa, confirmación y recibo." "Python" {
                url "https://github.com/Mac-Tapia/ConverterSmartGrid/blob/fc2ac64db270bb6680e3d81f69c07436a1d81344/specs/110-envio-de-informes-por-correo-desde-la-web/spec.md"
                tags "API"
                properties {
                    "Spec" "110"
                }
            }

            vnr = container "Adaptador VNR-GIS" "Descubre, valida y exporta el VNR al mismo modelo común; su DGS sale del mismo escritor." "Python" {
                url "https://github.com/Mac-Tapia/ConverterSmartGrid/tree/fc2ac64db270bb6680e3d81f69c07436a1d81344/src/convertersmartgrid/adaptadores/entrada/vnr"
                tags "Engine"
                cmpVnr = component "VNR-GIS" "Conectores, descubrimiento, GIS, validación y puente al modelo común (50 ficheros)." "Python" {
                    url "https://github.com/Mac-Tapia/ConverterSmartGrid/tree/fc2ac64db270bb6680e3d81f69c07436a1d81344/src/convertersmartgrid/adaptadores/entrada/vnr"
                    tags "Engine"
                    properties {
                        "Subsistemas" "VNR-GIS: `adaptadores/entrada/vnr/`"
                    }
                }
            }

            engine = container "Motor de conversión" "Adapta, reconstruye, aplica reglas y construye FeederModel; hasta 4 procesos con el mismo DGS." "Python" {
                url "https://github.com/Mac-Tapia/ConverterSmartGrid/blob/fc2ac64db270bb6680e3d81f69c07436a1d81344/src/convertersmartgrid/aplicacion/batch.py"
                tags "Engine"
                cmpTransversales = component "Transversales" "Rutas de ejecución, nombres, perfil de empresa, privacidad, edición y salidas a la red (20 ficheros)." "Python" {
                    url "https://github.com/Mac-Tapia/ConverterSmartGrid/blob/fc2ac64db270bb6680e3d81f69c07436a1d81344/src/convertersmartgrid/dominio/runtime_paths.py"
                    tags "Engine"
                    properties {
                        "Subsistemas" "Motor: transversales"
                    }
                }
                cmpEntrada = component "Entrada de datos" "Lectores TXT, MDB y VNR, contrato de fuente, copia fija, identificación e inventario (17 ficheros)." "Python" {
                    url "https://github.com/Mac-Tapia/ConverterSmartGrid/tree/fc2ac64db270bb6680e3d81f69c07436a1d81344/src/convertersmartgrid/adaptadores/sources"
                    tags "Engine"
                    properties {
                        "Subsistemas" "Motor: entrada de datos"
                    }
                }
                cmpFachadas = component "Fachadas fuera del paquete" "Entrada de órdenes del VNR fuera del paquete (1 ficheros)." "Python" {
                    url "https://github.com/Mac-Tapia/ConverterSmartGrid/blob/fc2ac64db270bb6680e3d81f69c07436a1d81344/src/vnr_etl.py"
                    tags "Engine"
                    properties {
                        "Subsistemas" "Motor: fachadas fuera del paquete"
                    }
                }
                cmpReconstruccion = component "Reconstrucción y catálogo" "Completa lo que falta con el catálogo y anota cada supuesto (8 ficheros)." "Python" {
                    url "https://github.com/Mac-Tapia/ConverterSmartGrid/blob/fc2ac64db270bb6680e3d81f69c07436a1d81344/src/convertersmartgrid/aplicacion/reconstruction_pipeline.py"
                    tags "Engine"
                    properties {
                        "Subsistemas" "Motor: reconstrucción y catálogo"
                    }
                }
                cmpModelo = component "Modelo y reglas" "FeederModel, reglas comunes, puentes, fases y capacidades (9 ficheros)." "Python" {
                    url "https://github.com/Mac-Tapia/ConverterSmartGrid/blob/fc2ac64db270bb6680e3d81f69c07436a1d81344/src/convertersmartgrid/dominio/model.py"
                    tags "Engine"
                    properties {
                        "Subsistemas" "Motor: modelo y reglas"
                    }
                }
                cmpConversion = component "Conversión, red unida y oráculo" "Lote, red unida, enlaces, estructura y oráculo de convergencia (8 ficheros)." "Python" {
                    url "https://github.com/Mac-Tapia/ConverterSmartGrid/blob/fc2ac64db270bb6680e3d81f69c07436a1d81344/src/convertersmartgrid/aplicacion/batch.py"
                    tags "Engine"
                    properties {
                        "Subsistemas" "Motor: conversión, red unida y oráculo"
                    }
                }
            }

            oracle = container "Preflight consultivo" "Informa conectividad y convergencia antes de importar a PowerFactory; sus avisos no omiten el DGS." "pandapower" {
                url "https://github.com/Mac-Tapia/ConverterSmartGrid/blob/fc2ac64db270bb6680e3d81f69c07436a1d81344/src/convertersmartgrid/adaptadores/oraculo.py"
                tags "Engine"
            }

            flowEngines = container "Motores abiertos de flujo" "Flujo de potencia sin licencia sobre la misma red: Z-bus, Anderson, Newton, power-grid-model y OpenDSS para la distribución, y pandapower para el preflight, el VAD y el PIT; el resultado dice qué motor lo calculó." "Python: numpy, lightsim2grid, power-grid-model, dss-python, pandapower" {
                url "https://github.com/Mac-Tapia/ConverterSmartGrid/blob/fc2ac64db270bb6680e3d81f69c07436a1d81344/src/convertersmartgrid/adaptadores/digital_twin/motores_flujo.py"
                tags "Engine"
                properties {
                    "Spec" "083"
                    "Motor zbus" "Z-bus: punto fijo sobre la red factorizada; el de «auto», el más rápido con la red poco cargada."
                    "Motor anderson" "El mismo punto fijo con aceleración de Anderson; disponible, no por defecto."
                    "Motor newton" "Newton-Raphson con KLU (lightsim2grid); «auto» lo usa si el Z-bus no converge."
                    "Motor pgm" "power-grid-model; puede crecer al desequilibrado con las fases (082)."
                    "Motor dss" "OpenDSS (dss-python); puede crecer al desequilibrado con las fases (082)."
                    "Motor pandapower" "Newton-Raphson de pandapower: preflight y dimensionamiento del VAD sobre el FeederModel, y la red del área del PIT."
                }
                cmpMotoresAbiertos = component "Motores abiertos" "Red factorizada, los cinco motores de distribución, la red del PIT en pandapower y la matriz de qué motor calcula cada estudio (30 ficheros)." "Python" {
                    url "https://github.com/Mac-Tapia/ConverterSmartGrid/tree/fc2ac64db270bb6680e3d81f69c07436a1d81344/src/convertersmartgrid/adaptadores/digital_twin"
                    tags "Engine"
                    properties {
                        "Subsistemas" "Motor: motores abiertos de flujo (083, 107)"
                    }
                }
            }

            dgs = container "Escritor y validador DGS" "Escribe con esquema versionado, valida y publica de forma atómica." "Python + esquema DGS" {
                url "https://github.com/Mac-Tapia/ConverterSmartGrid/blob/fc2ac64db270bb6680e3d81f69c07436a1d81344/src/convertersmartgrid/adaptadores/dgs.py"
                tags "Engine"
                cmpSalida = component "Salida y módulos enchufables" "Esquemas versionados, escritor DGS, validación y módulos enchufables (22 ficheros)." "Python" {
                    url "https://github.com/Mac-Tapia/ConverterSmartGrid/blob/fc2ac64db270bb6680e3d81f69c07436a1d81344/src/convertersmartgrid/adaptadores/dgs.py"
                    tags "Engine"
                    properties {
                        "Subsistemas" "Motor: salida y módulos enchufables"
                    }
                }
            }

            nativeRunner = container "Guiones de DIgSILENT" "Lanza tools/*_pf.py con plan JSON y turno exclusivo; recibe informe JSON. Importa, calibra, aplica obras y corre estudios." "Python / API de PowerFactory" {
                url "https://github.com/Mac-Tapia/ConverterSmartGrid/blob/fc2ac64db270bb6680e3d81f69c07436a1d81344/src/convertersmartgrid/presentacion/web/services.py"
                tags "Native"
                cmpEnlacePf = component "Enlace con DIgSILENT" "Arnés de turno exclusivo, entorno, metadatos y vínculo fuente-proyecto (10 ficheros)." "Python" {
                    url "https://github.com/Mac-Tapia/ConverterSmartGrid/blob/fc2ac64db270bb6680e3d81f69c07436a1d81344/src/convertersmartgrid/adaptadores/pf_arnes.py"
                    tags "Native"
                    properties {
                        "Subsistemas" "Motor: enlace con DIgSILENT"
                    }
                }
                cmpGuiones = component "Guiones de DIgSILENT" "Importan, verifican, calibran, insertan cargas, aplican obras y corren estudios (51 ficheros)." "Python con el intérprete de PowerFactory" {
                    url "https://github.com/Mac-Tapia/ConverterSmartGrid/blob/fc2ac64db270bb6680e3d81f69c07436a1d81344/tools/powerfactory_acceptance.py"
                    tags "Native"
                    properties {
                        "Subsistemas" "Guiones de DIgSILENT: `tools/` (corren con su intérprete)"
                    }
                }
            }

            calibration = container "Demanda y calibración" "Libros por año, máxima coincidente y reparto de la demanda; el Caso base no se toca." "Python" {
                url "https://github.com/Mac-Tapia/ConverterSmartGrid/blob/fc2ac64db270bb6680e3d81f69c07436a1d81344/src/convertersmartgrid/aplicacion/demanda_medida.py"
                tags "Engine"
                cmpDemanda = component "Demanda y calibración" "Libros por año y libros nuevos, cabecera, cargas y reparto (24 ficheros)." "Python" {
                    url "https://github.com/Mac-Tapia/ConverterSmartGrid/blob/fc2ac64db270bb6680e3d81f69c07436a1d81344/src/convertersmartgrid/aplicacion/demanda_medida.py"
                    tags "Engine"
                    properties {
                        "Subsistemas" "Motor: demanda y calibración"
                    }
                }
            }

            optimizer = container "Obras y optimización" "Escalera de bancos, sección y terna, Optuna y NSGA-II; DIgSILENT confirma cada obra." "Python + NumPy + Optuna" {
                url "https://github.com/Mac-Tapia/ConverterSmartGrid/blob/fc2ac64db270bb6680e3d81f69c07436a1d81344/src/convertersmartgrid/aplicacion/escalera_optima.py"
                tags "AI"
                cmpObras = component "Obras y optimización" "Escalera, troncal, perfil de tensión, reguladores, obras integrales y optimización (50 ficheros)." "Python" {
                    url "https://github.com/Mac-Tapia/ConverterSmartGrid/blob/fc2ac64db270bb6680e3d81f69c07436a1d81344/src/convertersmartgrid/aplicacion/obras_pf.py"
                    tags "AI"
                    properties {
                        "Subsistemas" "Motor: obras y optimización"
                    }
                }
                mdlEvolutivos = component "Evolutivos" "Familia evolutivos (048): algoritmo genético, NSGA-II y evolución diferencial con el oráculo como evaluador; los mejores se confirman en DIgSILENT." "NumPy + pymoo" {
                    tags "AI,Modelo"
                    properties {
                        "Inteligencia" "familia"
                        "Familia" "evolutivos"
                        "Código" "src/convertersmartgrid/adaptadores/digital_twin/evolutivo.py"
                        "Estado real" "candidato rechazado por sus puertas"
                        "En uso" "ninguno"
                        "Desde" "2026-11-08"
                        "Evidencia" "_asistente/model_registry/evolutivos/latest.json: RECHAZADO (evaluación de configuraciones sobre captura; faltan contraste nativo independiente y retención)"
                    }
                }
                pzOptuna = component "Optuna" "Busca los hiperparámetros de cada candidato con su presupuesto." "Optuna" {
                    tags "AI"
                    properties {
                        "Inteligencia" "pieza"
                        "Código" "src/convertersmartgrid/adaptadores/digital_twin/hiperparametros.py"
                    }
                }
                pzPnl = component "PNL" "Programación no lineal continua (048): afina bancos y tomas del mejor candidato; sin Pyomo o IPOPT queda ERROR_ENTORNO." "Pyomo + IPOPT" {
                    tags "AI"
                    properties {
                        "Inteligencia" "pieza"
                        "Código" "src/convertersmartgrid/adaptadores/digital_twin/adaptador_pnl.py"
                    }
                }
            }

            studies = container "Estudios eléctricos" "Flujo, N-1, protecciones y transferencia con los módulos nativos de DIgSILENT." "Python" {
                url "https://github.com/Mac-Tapia/ConverterSmartGrid/blob/fc2ac64db270bb6680e3d81f69c07436a1d81344/src/convertersmartgrid/aplicacion/estudios_pf.py"
                tags "Engine"
                cmpEstudios = component "Estudios" "Estudios de red, protecciones y transferencia (12 ficheros)." "Python" {
                    url "https://github.com/Mac-Tapia/ConverterSmartGrid/blob/fc2ac64db270bb6680e3d81f69c07436a1d81344/src/convertersmartgrid/aplicacion/estudios_pf.py"
                    tags "Engine"
                    properties {
                        "Subsistemas" "Motor: estudios"
                    }
                }
            }

            reports = container "Informes" "Word, PDF, imágenes y libro Excel de estudio y factibilidad, con lo guardado por la corrida." "python-docx + COM" {
                url "https://github.com/Mac-Tapia/ConverterSmartGrid/blob/fc2ac64db270bb6680e3d81f69c07436a1d81344/src/convertersmartgrid/adaptadores/informes.py"
                tags "Engine"
                cmpInformes = component "Informes" "Word, libros, mapas del informe y mapa de cargas (18 ficheros)." "Python" {
                    url "https://github.com/Mac-Tapia/ConverterSmartGrid/blob/fc2ac64db270bb6680e3d81f69c07436a1d81344/src/convertersmartgrid/adaptadores/informes.py"
                    tags "Engine"
                    properties {
                        "Subsistemas" "Motor: informes"
                    }
                }
            }

            normativa = container "Biblioteca normativa" "Normas nacionales e internacionales con su vigencia, sus modificaciones y la cita de cada regla; vale para toda empresa, estudio y módulo, y para el asistente." "Python + JSON con esquema" {
                url "https://github.com/Mac-Tapia/ConverterSmartGrid/blob/fc2ac64db270bb6680e3d81f69c07436a1d81344/src/convertersmartgrid/aplicacion/biblioteca_normativa.py"
                tags "Engine"
                cmpNormativa = component "Biblioteca normativa y fuentes de la empresa" "Registro normativo con esquema, huellas de términos, fuentes de la empresa y vínculos del .pfd (5 ficheros)." "Python" {
                    url "https://github.com/Mac-Tapia/ConverterSmartGrid/blob/fc2ac64db270bb6680e3d81f69c07436a1d81344/src/convertersmartgrid/aplicacion/biblioteca_normativa.py"
                    tags "Engine"
                    properties {
                        "Subsistemas" "Motor: biblioteca normativa y fuentes de la empresa (107, 109)"
                    }
                }
            }

            planning = container "PIDE y planeamiento" "Largo plazo y PIDE de distribución: diagnóstico, obras, costos oficiales y formatos." "Python" {
                url "https://github.com/Mac-Tapia/ConverterSmartGrid/blob/fc2ac64db270bb6680e3d81f69c07436a1d81344/src/convertersmartgrid/aplicacion/pide.py"
                tags "Engine"
                cmpPide = component "PIDE y planeamiento" "PIDE, economía, proyecciones de mercado y estudio de planeamiento (34 ficheros)." "Python" {
                    url "https://github.com/Mac-Tapia/ConverterSmartGrid/blob/fc2ac64db270bb6680e3d81f69c07436a1d81344/src/convertersmartgrid/dominio/estudio_planeamiento.py"
                    tags "Engine"
                    properties {
                        "Subsistemas" "Motor: PIDE y planeamiento"
                    }
                }
            }

            pit = container "Plan de inversiones en transmisión" "Producto aparte para la transmisión secundaria y complementaria; comparte red, motores, costos e informes, no el método." "Python" {
                url "https://github.com/Mac-Tapia/ConverterSmartGrid/blob/fc2ac64db270bb6680e3d81f69c07436a1d81344/specs/107-plan-de-inversiones-en-transmision/spec.md"
                tags "Engine,en implementación"
                properties {
                    "Estado" "en implementación"
                    "Spec" "107"
                }
                cmpPit = component "PIT" "Ámbito y red del área de demanda, demanda regulatoria, diagnóstico con la norma, alternativas, formatos, expediente e informe (67 ficheros)." "Python" {
                    url "https://github.com/Mac-Tapia/ConverterSmartGrid/tree/fc2ac64db270bb6680e3d81f69c07436a1d81344/src/convertersmartgrid/dominio/pit"
                    tags "Engine"
                    properties {
                        "Subsistemas" "Motor: PIT (plan de inversiones en transmisión)"
                    }
                }
            }

            vad = container "Estudio de costos del VAD" "Empresa modelo eficiente en cuatro etapas, sistema por sistema; la red real y la red óptima se calculan por separado." "Python" {
                url "https://github.com/Mac-Tapia/ConverterSmartGrid/blob/fc2ac64db270bb6680e3d81f69c07436a1d81344/specs/108-estudio-de-costos-del-vad/spec.md"
                tags "Engine"
                properties {
                    "Spec" "108"
                }
                cmpVad = component "VAD" "Caracterización, dimensionamiento con pandapower, costos, COyM, modelos urbano y rural, formatos y entregables (32 ficheros)." "Python" {
                    url "https://github.com/Mac-Tapia/ConverterSmartGrid/tree/fc2ac64db270bb6680e3d81f69c07436a1d81344/src/convertersmartgrid/aplicacion/vad"
                    tags "Engine"
                    properties {
                        "Subsistemas" "Motor: VAD (estudio de costos de la empresa modelo, spec 108)"
                    }
                }
            }

            vnrGuia = container "VNR de la Guía 232-2017" "Valor nuevo de reemplazo del modelo común del espacio: mapa de densidad, cambio de tecnología del Anexo 6, adaptación de la red y costos del SICODI. No es el adaptador de entrada VNR-GIS." "Python" {
                url "https://github.com/Mac-Tapia/ConverterSmartGrid/blob/fc2ac64db270bb6680e3d81f69c07436a1d81344/src/convertersmartgrid/aplicacion/vad/vnr_guia.py"
                tags "Engine"
                properties {
                    "Spec" "108"
                }
                cmpVnrGuia = component "VNR de la Guía" "Zonificación, equivalencias del Anexo 6, adaptación de la red MT, BT y SED, estudio y formatos del VNR (10 ficheros)." "Python" {
                    url "https://github.com/Mac-Tapia/ConverterSmartGrid/blob/fc2ac64db270bb6680e3d81f69c07436a1d81344/src/convertersmartgrid/aplicacion/vad/vnr_guia.py"
                    tags "Engine"
                    properties {
                        "Subsistemas" "Motor: VNR de la Guía 232-2017 (spec 108)"
                    }
                }
            }

            twin = container "Gemelo digital" "Captura episodios y ofrece oráculos radial, mallado, PINN-GNN y GRU; filtra candidatos, DIgSILENT decide." "Python + PyTorch (CUDA)" {
                url "https://github.com/Mac-Tapia/ConverterSmartGrid/tree/fc2ac64db270bb6680e3d81f69c07436a1d81344/src/convertersmartgrid/adaptadores/digital_twin"
                tags "AI"
                cmpGemelo = component "Gemelo digital" "Episodios, búfer, captura, oráculos, temporal, pronóstico y evolutivos (34 ficheros)." "Python + PyTorch" {
                    url "https://github.com/Mac-Tapia/ConverterSmartGrid/tree/fc2ac64db270bb6680e3d81f69c07436a1d81344/src/convertersmartgrid/adaptadores/digital_twin"
                    tags "AI"
                    properties {
                        "Subsistemas" "Gemelo digital: `digital_twin/`"
                    }
                }
                mdlPinn = component "PINN-GNN" "Familia pinn: red de grafos informada por la física; aprende el flujo de los episodios y corrige al motor abierto, que queda de respaldo." "PyTorch (CUDA) + GNN" {
                    tags "AI,Modelo"
                    properties {
                        "Inteligencia" "familia"
                        "Familia" "pinn"
                        "Código" "src/convertersmartgrid/adaptadores/digital_twin/oraculo.py"
                        "Estado real" "en uso (promovido en el registro)"
                        "En uso" "20261130-132743-0bf4 (_digital_twin/modelos/promovido.json)"
                        "Desde" "2026-12-06"
                        "Evidencia" "el último candidato no lo sustituye: _asistente/model_registry/pinn/latest.json: RECHAZADO (corriente imposible en 219 ramas de la prueba con error de tensión aparte: ElmCoup:Network Model.IntPrjfolder/Network Data.IntPrjfolder/CA101_CHN102.ElmNet/EQ_1080_837764.ElmCoup da 1.673 p.u. sobre un tope de 0.0001825 p.u. (2 veces la física o su nominal))"
                    }
                }
                pzOraculo = component "Oráculo antes de calibrar" "Factores de arranque de cada alimentador antes de gastar flujos de DIgSILENT (083): motor abierto y, si pasa su puerta, la PINN." "Motores abiertos + PINN con respaldo físico" {
                    tags "AI"
                    properties {
                        "Inteligencia" "pieza"
                        "Código" "src/convertersmartgrid/adaptadores/oraculo_calibracion.py"
                    }
                }
            }

            forecast = container "Pronóstico de demanda" "Tres pronósticos sin un modelo compartido: la GRU del ciclo (046), el de 15 min (089) y la proyección anual del PIDE (031); ninguno se pone en uso solo." "Python + PyTorch" {
                url "https://github.com/Mac-Tapia/ConverterSmartGrid/blob/fc2ac64db270bb6680e3d81f69c07436a1d81344/src/convertersmartgrid/adaptadores/pronostico_demanda.py"
                tags "AI"
                mdlGru = component "GRU de cabecera" "Familia gru (046): compiten GRU, N-HiTS, TFT y PatchTST con GPU sobre un libro de cabecera congelado en la instantánea; el ganador va al registro. Excluida de Colab a propósito." "PyTorch (CUDA)" {
                    tags "AI,Modelo"
                    properties {
                        "Inteligencia" "familia"
                        "Familia" "gru"
                        "Código" "src/convertersmartgrid/adaptadores/digital_twin/temporal_entrenamiento.py"
                        "Estado real" "aprobado sin puesta en uso"
                        "En uso" "ninguno"
                        "Desde" "2026-11-08"
                        "Evidencia" "_asistente/model_registry/pronostico_cabecera/latest.json: PROMOVIDO; tareas abiertas: 089 T18"
                    }
                }
                pzPronostico15 = component "Pronóstico de 15 min" "Spec 089: se entrena desde la consola o en Colab, sin pesos guardados ni registro; deja competicion.json. La web solo regenera su dataset Parquet." "Python + PyTorch" {
                    tags "AI"
                    properties {
                        "Inteligencia" "pieza"
                        "Código" "src/convertersmartgrid/adaptadores/pronostico_demanda.py"
                    }
                }
                pzProyeccion = component "Proyección anual" "Spec 031: en CPU dentro del PIDE, sin registro; la lee la escalera para sus años y los agentes para su entorno." "Python" {
                    tags "AI"
                    properties {
                        "Inteligencia" "pieza"
                        "Código" "src/convertersmartgrid/adaptadores/proyeccion_anual.py"
                    }
                }
            }

            bench = container "Benchmarks anonimizados" "Datos de referencia desidentificados, solo en local, y protocolos por cohortes de empresa y de tiempo." "Python" {
                url "https://github.com/Mac-Tapia/ConverterSmartGrid/blob/fc2ac64db270bb6680e3d81f69c07436a1d81344/specs/112-datasets-de-referencia-anonimizados-y-benchmarks/spec.md"
                tags "AI,en implementación"
                properties {
                    "Estado" "en implementación"
                    "Spec" "112"
                }
                cmpBench = component "Benchmarks anonimizados" "Seudónimos, geometría pública, cohortes, series, control de reidentificación y reproducción (18 ficheros)." "Python" {
                    url "https://github.com/Mac-Tapia/ConverterSmartGrid/tree/fc2ac64db270bb6680e3d81f69c07436a1d81344/src/convertersmartgrid/adaptadores/benchmarks"
                    tags "AI"
                    properties {
                        "Subsistemas" "Motor: benchmarks anonimizados"
                    }
                }
            }

            assistant = container "Asistente y su equipo" "67 tareas; interpreta órdenes, muestra el plan y ejecuta solo tras confirmación; revisan fuentes, física, coste y riesgo." "Reglas + codificador de órdenes + LLM local" {
                url "https://github.com/Mac-Tapia/ConverterSmartGrid/tree/fc2ac64db270bb6680e3d81f69c07436a1d81344/src/convertersmartgrid/aplicacion/asistente"
                tags "AI"
                cmpAsisNucleo = component "Núcleo y operación" "Tareas, intérprete, plan, planes guardados, ejecutor y orquestador (19 ficheros)." "Python" {
                    url "https://github.com/Mac-Tapia/ConverterSmartGrid/blob/fc2ac64db270bb6680e3d81f69c07436a1d81344/src/convertersmartgrid/aplicacion/asistente/tareas.py"
                    tags "AI"
                    properties {
                        "Subsistemas" "Asistente: núcleo y operación"
                    }
                }
                cmpAsisModelos = component "Modelos de órdenes y documentos" "Transformer, codificador y clasificador de informes (9 ficheros)." "Python + PyTorch" {
                    url "https://github.com/Mac-Tapia/ConverterSmartGrid/blob/fc2ac64db270bb6680e3d81f69c07436a1d81344/src/convertersmartgrid/aplicacion/asistente/codificador_ordenes.py"
                    tags "AI"
                    properties {
                        "Subsistemas" "Asistente: modelos de órdenes y documentos"
                    }
                }
                cmpAsisDatos = component "Datos y entrenamiento" "Órdenes sintéticas, fijas y del maestro; currículos y destilación (29 ficheros)." "Python" {
                    url "https://github.com/Mac-Tapia/ConverterSmartGrid/blob/fc2ac64db270bb6680e3d81f69c07436a1d81344/src/convertersmartgrid/aplicacion/asistente/ordenes_maestro.py"
                    tags "AI"
                    properties {
                        "Subsistemas" "Asistente: datos y entrenamiento"
                    }
                }
                cmpAsisRag = component "Conocimiento y RAG" "Índice con el corpus normativo, vectores, reordenación y evaluación de la recuperación (12 ficheros)." "Python" {
                    url "https://github.com/Mac-Tapia/ConverterSmartGrid/blob/fc2ac64db270bb6680e3d81f69c07436a1d81344/src/convertersmartgrid/aplicacion/asistente/indice.py"
                    tags "AI"
                    properties {
                        "Subsistemas" "Asistente: conocimiento y RAG"
                    }
                }
                mdlTransformer = component "Intérprete Transformer" "Familia transformer (069, 070): codificador preentrenado con sus cabezas que lleva cada orden a una tarea y sus datos." "PyTorch: codificador + cabezas" {
                    tags "AI,Modelo"
                    properties {
                        "Inteligencia" "familia"
                        "Familia" "transformer"
                        "Código" "src/convertersmartgrid/aplicacion/asistente/transformer.py"
                        "Estado real" "candidato rechazado por sus puertas"
                        "En uso" "prov-8fd8a405a322c80c, uso provisional decidido por el usuario sin pasar las puertas (085:RF-26)"
                        "Desde" "2026-12-06"
                        "Evidencia" "_asistente/model_registry/transformer/latest.json: RECHAZADO (sinteticas, ejecución sola: acierto_tarea 0.961 bajo 0.98; maestro, ejecución sola: acierto_tarea 0.942 bajo 0.98; maestro, ejecución sola: plan_igual 0.939 bajo 0.95; acierta menos que el modelo en uso en el total: 0.786 < 0.829); tareas abiertas: 069 T7, 070 T11, 070 T28"
                    }
                }
                mdlClasificador = component "Clasificador de informes" "Familia clasificador: reconoce el tipo y el subtipo de un informe para el asistente." "PyTorch" {
                    tags "AI,Modelo"
                    properties {
                        "Inteligencia" "familia"
                        "Familia" "clasificador"
                        "Código" "src/convertersmartgrid/aplicacion/asistente/clasificador.py"
                        "Estado real" "en uso (promovido en el registro)"
                        "En uso" "reg-3f3a9dff3c560a71 (_asistente/modelos/informes/promovido.json)"
                        "Desde" "2026-11-24"
                        "Evidencia" "el último candidato no lo sustituye: _asistente/model_registry/clasificador/latest.json: RECHAZADO (reales: acierto_tipo 0.700 bajo 0.9; reales: acierto_subtipo 0.600 bajo 0.9); tareas abiertas: 043 T9"
                    }
                }
                mdlEmbeddings = component "Vectores (embeddings)" "Familia embeddings: recuperador contrastivo para la búsqueda con citas; hoy la búsqueda usa nomic-embed-text de Ollama sin afinar (097)." "sentence-transformers / Ollama" {
                    tags "AI,Modelo"
                    properties {
                        "Inteligencia" "familia"
                        "Familia" "embeddings"
                        "Código" "src/convertersmartgrid/aplicacion/asistente/embeddings.py"
                        "Estado real" "código y pruebas sin corrida real"
                        "En uso" "ninguno"
                        "Desde" "—"
                        "Evidencia" "sin decisión en el registro ni en el último ciclo"
                    }
                }
                mdlQlora = component "QLoRA del LLM local" "Familia qlora (047): destila las respuestas del maestro en un LLM pequeño con QLoRA; necesita GPU con memoria: Colab." "PEFT QLoRA + Ollama" {
                    tags "AI,Modelo"
                    properties {
                        "Inteligencia" "familia"
                        "Familia" "qlora"
                        "Código" "src/convertersmartgrid/aplicacion/asistente/llm_destilacion.py"
                        "Estado real" "pendiente de Colab"
                        "En uso" "ninguno"
                        "Desde" "2026-11-01"
                        "Evidencia" "_asistente/model_registry/qlora/latest.json: ERROR_ENTORNO (Memoria insuficiente: fisica=0.67 GiB, comprometible=1.9993019104003906; requiere 6.0 GiB fisicos o, en Windows, 0.5 GiB fisicos y 8.0 GiB comprometibles); tareas abiertas: 047 T4, 047 T7, 113 T7 [Colab], 113 T8, 113 T26 [Colab], 113 T28, 113 T29 [Colab], 113 T30, 113 T34, 113 T37, 113 T39 [Colab], 113 T51 [Colab], 113 T52 [Colab]"
                    }
                }
            }

            modelGovernance = container "Gobierno de modelos" "Registro de candidatos, puertas, puntero en uso, un turno de GPU para toda la máquina y ciclo de aprendizaje." "Python + JSON + SHA-256" {
                url "https://github.com/Mac-Tapia/ConverterSmartGrid/blob/fc2ac64db270bb6680e3d81f69c07436a1d81344/src/convertersmartgrid/aplicacion/model_registry.py"
                tags "AI"
                cmpGobierno = component "Gobierno de modelos" "Registro, coordinador de entrenamiento, GPU, contratos de aprendizaje y arnés de evaluación (34 ficheros)." "Python" {
                    url "https://github.com/Mac-Tapia/ConverterSmartGrid/blob/fc2ac64db270bb6680e3d81f69c07436a1d81344/src/convertersmartgrid/aplicacion/model_registry.py"
                    tags "AI"
                    properties {
                        "Subsistemas" "Motor: gobierno de modelos"
                    }
                }
                pzVigilancia = component "Vigilancia de datos nuevos" "Cuenta episodios del gemelo y órdenes del operador sin abrirlos; con 10 episodios o 20 órdenes pide un ciclo (026:RF-23)." "Python" {
                    tags "AI"
                    properties {
                        "Inteligencia" "pieza"
                        "Código" "src/convertersmartgrid/aplicacion/asistente/vigilancia.py"
                    }
                }
                pzCiclo = component "Ciclo de aprendizaje" "Congela y verifica una instantánea, prepara una vista por familia con sus particiones y entrena en el turno de GPU (050)." "Python + PyTorch (CUDA)" {
                    tags "AI"
                    properties {
                        "Inteligencia" "pieza"
                        "Código" "src/convertersmartgrid/aplicacion/aprendizaje_continuo.py"
                    }
                }
                pzPuertas = component "Puertas" "Preflight, retención por contexto, reapertura y evaluación conjunta; las físicas, además, su puerta física (050:RF-34)." "Python" {
                    tags "AI"
                    properties {
                        "Inteligencia" "pieza"
                        "Código" "src/convertersmartgrid/dominio/contratos_aprendizaje.py"
                    }
                }
                pzRegistro = component "Registro de modelos" "Candidatos inmutables por huella con su decisión: PROMOVIDO, RECHAZADO, BLOQUEADO_POR_DATOS o ERROR_ENTORNO (043)." "JSON + SHA-256" {
                    tags "AI"
                    properties {
                        "Inteligencia" "pieza"
                        "Código" "src/convertersmartgrid/aplicacion/model_registry.py"
                    }
                }
                pzEnUso = component "Modelo en uso" "Un solo puntero por familia: solo entra lo promovido y reabierto, o un uso provisional que decide el usuario (067, 085)." "Python + JSON" {
                    tags "AI"
                    properties {
                        "Inteligencia" "pieza"
                        "Código" "src/convertersmartgrid/aplicacion/asistente/modelos_en_uso.py"
                    }
                }
                pzColab = component "Entrenamiento en Colab" "La web prepara el paquete anonimizado de cada familia en Drive; el cuaderno se ejecuta a mano y «traer» deja el candidato sin activar (113)." "Colab Pro + Drive" {
                    tags "AI"
                    properties {
                        "Inteligencia" "pieza"
                        "Código" "src/convertersmartgrid/aplicacion/entrenamiento_remoto.py"
                    }
                }
                pzEvalLocal = component "Evaluación local" "Estudia el candidato traído de Colab en esta máquina; la orden de la puerta local se devuelve como texto y nada la ejecuta sola." "Python" {
                    tags "AI"
                    properties {
                        "Inteligencia" "pieza"
                        "Código" "src/convertersmartgrid/aplicacion/informe_colab.py"
                    }
                }
            }

            mcp = container "MCP local" "Las lecturas del asistente para un cliente de esta máquina, entre ellas consultar_norma con su cita: solo stdio y solo lectura." "Python + MCP (opcional)" {
                url "https://github.com/Mac-Tapia/ConverterSmartGrid/blob/fc2ac64db270bb6680e3d81f69c07436a1d81344/tools/mcp_conversor.py"
                tags "AI"
            }

            tooling = container "Herramientas de órdenes" "Operación, aceptación, entrenamientos y calidad desde la línea de órdenes." "Python" {
                url "https://github.com/Mac-Tapia/ConverterSmartGrid/tree/fc2ac64db270bb6680e3d81f69c07436a1d81344/tools"
                tags "Engine"
                cmpHerrOperacion = component "Operación, datos y aceptación" "Flujo completo por la web, informes de casos guardados y aceptación nativa (46 ficheros)." "Python" {
                    url "https://github.com/Mac-Tapia/ConverterSmartGrid/blob/fc2ac64db270bb6680e3d81f69c07436a1d81344/tools/sistema_web.py"
                    tags "Engine"
                    properties {
                        "Subsistemas" "Herramientas: operación, datos y aceptación"
                    }
                }
                cmpHerrModelos = component "Modelos, asistente y MADRL" "Entrenamientos y auditorías del gemelo, del asistente, del pronóstico y del piloto MADRL (43 ficheros)." "Python" {
                    url "https://github.com/Mac-Tapia/ConverterSmartGrid/blob/fc2ac64db270bb6680e3d81f69c07436a1d81344/tools/digital_twin_entrenar.py"
                    tags "AI"
                    properties {
                        "Subsistemas" "Herramientas: modelos, asistente y MADRL"
                    }
                }
                cmpHerrCalidad = component "Calidad y entrega" "Capas, arquitectura generada, contrato de la API, estado de specs, suite por tandas y candidato (26 ficheros)." "Python" {
                    url "https://github.com/Mac-Tapia/ConverterSmartGrid/blob/fc2ac64db270bb6680e3d81f69c07436a1d81344/tools/arquitectura.py"
                    tags "Engine"
                    properties {
                        "Subsistemas" "Herramientas: calidad y entrega"
                    }
                }
            }

            agents = container "Agentes MADRL" "Proponen en sombra y no actúan: MAPPO-GAT para las obras de la escalera y MASAC para las transferencias de 2 o 3 alimentadores; fuera del ciclo y del registro (050 T12)." "Python + PyTorch" {
                tags "AI"
                agtMasac = component "MASAC" "Agente masac (114): SAC discreto multiagente con CTDE para las transferencias de carga entre 2 o 3 alimentadores; se entrena en Colab o a mano." "PyTorch: actor compartido y crítico central" {
                    tags "AI,Agente"
                    properties {
                        "Inteligencia" "agente"
                        "Agente" "masac"
                        "Código" "src/convertersmartgrid/adaptadores/masac_transferencias.py"
                        "Estado real" "en sombra (propone y no actúa)"
                        "En uso" "ninguno: propone en sombra, fuera del ciclo y del registro (050 T12)"
                        "Desde" "—"
                        "Evidencia" "sin candidato en _asistente/model_registry; tareas abiertas: 114 T2, 114 T5, 114 T6, 114 T7 [Colab], 114 T12, 114 T14, 114 T15, 114 T8, 114 T16, 114 T17, 114 T18, 114 T19, 114 T20, 114 T21 [Colab], 114 T27 [Colab], 114 T28, 114 T39, 114 T40, 114 T53, 114 T57, 114 T61 [Colab], 114 T63, 114 T64, 114 T65, 114 T66, 114 T67"
                    }
                }
                agtMappoGat = component "MAPPO-GAT" "Agente mappo_gat (074, 114:RF-55): GATv2 compartida y PPO lagrangiano; propone obra a obra la escalera en sombra; se entrena en Colab o a mano." "PyTorch: GATv2 + PPO" {
                    tags "AI,Agente"
                    properties {
                        "Inteligencia" "agente"
                        "Agente" "mappo_gat"
                        "Código" "src/convertersmartgrid/adaptadores/mappo_sombra.py"
                        "Estado real" "en sombra (propone y no actúa)"
                        "En uso" "ninguno: propone en sombra, fuera del ciclo y del registro (050 T12)"
                        "Desde" "—"
                        "Evidencia" "sin candidato en _asistente/model_registry; tareas abiertas: 074 T11, 074 T12, 074 T8, 074 T14, 114 T2, 114 T5, 114 T6, 114 T7 [Colab], 114 T12, 114 T14, 114 T15, 114 T8, 114 T16, 114 T17, 114 T18, 114 T19, 114 T20, 114 T21 [Colab], 114 T27 [Colab], 114 T28, 114 T39, 114 T40, 114 T53, 114 T57, 114 T61 [Colab], 114 T63, 114 T64, 114 T65, 114 T66, 114 T67"
                    }
                }
                pzDirector = component "Director de los agentes" "Une las versiones de cada propuesta: el oráculo o el flujo físico, la proyección aceptada y el crecimiento de fijos, y la explicación del asistente (114:RF-45 a RF-54)." "Python" {
                    tags "AI"
                    properties {
                        "Inteligencia" "pieza"
                        "Código" "src/convertersmartgrid/adaptadores/coordinacion_agentes.py"
                    }
                }
                // 114:RF-108 a RF-113: hasta el 07-12 cada regla vivía en su sitio y los agentes no conocían la recalibración
                // sin cambios físicos, el bloque sin rehacer obras, el cuadre ni el diagnóstico: MAPPO-GAT ofrecía obras sobre
                // lo que puso el operador y MASAC trataba un fusible como maniobra.
                pzReglas = component "Reglas del conversor" "Escudo de los agentes: cada regla con su id, el RF que la pide y su ámbito (modo, máscara, episodio o maniobra), y una huella que versiona la regla en sombra; el guion de la calibración decide con el mismo registro (114:RF-108 a RF-113)." "Python, dominio puro" {
                    tags "AI"
                    properties {
                        "Inteligencia" "pieza"
                        "Código" "src/convertersmartgrid/dominio/reglas_conversor.py"
                    }
                }
                // 114:RF-124 a RF-126: la IA decide y lo normado calcula; las funciones son las del PIDE, sin copiarlas.
                pzPideAgentes = component "Lo que el PIDE enseña" "Demostraciones del coordinador con las carteras del PIDE (aprobado, peso 1; anterior, 0,5; la referencia no enseña), reproducción de la cartera aprobada, diagnóstico de los tres casos con pide.diagnosticar y recompensa de «Con proyecto» con pide_economia.priorizar; aún no lo llama ningún entorno (114:RF-124 a RF-126)." "Python" {
                    tags "AI"
                    properties {
                        "Inteligencia" "pieza"
                        "Código" "src/convertersmartgrid/adaptadores/madrl_pide.py"
                    }
                }
                // 114:RF-114: MotorAbierto resuelve el flujo equilibrado y el agente veía una tensión por barra: un ramal
                // monofásico cargado en una fase no se veía.
                pzEvaluadorFases = component "Evaluador por fases" "El flujo por fases del motor abierto (flujo_fases.resolver_red, 082:RF-21) en los dos entornos: en MASAC, MotorAbiertoFases y el tramo TAM_FASES de la observación del alimentador (la mínima de cada fase, el mayor desequilibrio, la carga de la fase más cargada de sus ramas y si el flujo fue por fases); en MAPPO-GAT, madrl_obras.flujo_por_fases y carga_por_fase cuando el entorno se crea con por_fases, y madrl_politica.tension_de_fases. Sin red por fases o sin motor por fases, el Z-bus equilibrado, marcado. En la rama feat/madrl-fases-0712, sin commit ni integrar: 114 T48 abierta (114:RF-114)." "Python + power-grid-model u OpenDSS" {
                    tags "AI"
                    properties {
                        "Inteligencia" "pieza"
                        "Código" "src/convertersmartgrid/adaptadores/masac_entorno.py"
                    }
                }
            }

            workspaceStore = container "Espacios y entregables" "Entradas, planes, DGS, informes y descargas de cada espacio." "Ficheros" {
                url "http://127.0.0.1:8765/"
                properties {
                    "Local path" "output/web"
                }
                tags "Store"
            }

            episodeStore = container "Búfer de episodios" "CSG_TWIN_DATA o _digital_twin: objetos JSON inmutables por huella como evidencia y episodios.sqlite3 como índice." "JSON + SQLite" {
                url "https://github.com/Mac-Tapia/ConverterSmartGrid/blob/fc2ac64db270bb6680e3d81f69c07436a1d81344/src/convertersmartgrid/adaptadores/digital_twin/buffer.py"
                tags "Store"
            }

            assistantStore = container "Almacén del asistente" "CSG_ASISTENTE_DATA o _asistente: órdenes (ejemplos y maestro), dataset, corpus del LLM, registro de modelos, ciclos de aprendizaje y paquetes de Colab." "JSONL + JSON + SHA-256" {
                properties {
                    "Local path" "output/web/_asistente"
                }
                tags "Store"
            }

            agentEpisodeStore = container "Episodios de los agentes" "Un JSONL por fuente y distribuidora con la procedencia de cada episodio; nunca se mezclan (114:RF-45)." "JSONL" {
                tags "Store"
            }

            demandStore = container "Medición de cabecera y libros de demanda" "Libros por año de cada espacio y el dataset del pronóstico de 15 min en Parquet (<espacio>/out/pronostico/dataset)." "Excel + Parquet" {
                tags "Store"
            }

            operationStore = container "Diario de operaciones y evidencia" "Estados por espacio, contexto inicial e informes custodiados; no promueve modelos." "SQLite + JSON + SHA-256" {
                url "https://github.com/Mac-Tapia/ConverterSmartGrid/blob/fc2ac64db270bb6680e3d81f69c07436a1d81344/src/convertersmartgrid/aplicacion/asistente/observacion.py"
                tags "Store"
            }

            // 090:RF-32: los módulos del flujo de hoy, leídos del código (05-12): el escaneo, la proyección anual, los casos
            // por año y el oráculo de la escalera.
            escaneo = container "Escaneo del alimentador" "Lee en DIgSILENT lo que cambió el operador y lo pone al día antes de buscar la máxima." "Python + guion de DIgSILENT" {
                url "https://github.com/Mac-Tapia/ConverterSmartGrid/blob/fc2ac64db270bb6680e3d81f69c07436a1d81344/src/convertersmartgrid/aplicacion/escaneo.py"
                tags "Native,en implementación"
                properties {
                    "Estado" "en implementación"
                    "Spec" "028"
                }
            }

            proyeccion = container "Proyección anual" "Compiten los modelos y gana el de mejores métricas; el operador la acepta. Sin ella, la tasa del perfil, que el operador puede fijar a mano. Hoy la lanza el PIDE tras calibrar el año 00." "Python" {
                url "https://github.com/Mac-Tapia/ConverterSmartGrid/blob/fc2ac64db270bb6680e3d81f69c07436a1d81344/src/convertersmartgrid/adaptadores/proyeccion_anual.py"
                tags "AI,en implementación"
                properties {
                    "Estado" "en implementación"
                    "Spec" "031"
                }
            }

            casosAnio = container "Casos por año" "Copia los casos a «PIDE/Año NN» y escala cada carga con el factor del año sobre lo calibrado; común al corto plazo y al PIDE." "Guion de DIgSILENT" {
                url "https://github.com/Mac-Tapia/ConverterSmartGrid/blob/fc2ac64db270bb6680e3d81f69c07436a1d81344/tools/pide_pf.py"
                tags "Native"
                properties {
                    "Spec" "030"
                }
            }

            oraculoEscalera = container "Oráculo en la escalera" "Elige la combinación de obras más barata que cumple y su frente de Pareto antes de gastar flujos de DIgSILENT." "Python + NSGA-II" {
                url "https://github.com/Mac-Tapia/ConverterSmartGrid/blob/fc2ac64db270bb6680e3d81f69c07436a1d81344/src/convertersmartgrid/adaptadores/optimizacion_oraculo.py"
                tags "AI,en implementación"
                properties {
                    "Estado" "en implementación"
                    "Spec" "087"
                }
            }
        }

        // ------------------------------------------------------------------ relaciones entre contenedores
        // 090:RF-31 y RF-32: las fuentes, los libros, Colab, las normas del PIDE y del PIT, y el flujo de hoy.
        fuenteMdb -> api "Entrega la base por su ruta"
        libros -> calibration "Entrega cabecera y medidores por año"
        libros -> proyeccion "Historia de la demanda"
        jobs -> escaneo "Ejecuta en el carril digsilent" "tipos: guion_ejecutar, guiones_listar, pf_actualizar_red, pf_adoptar_fuente, pf_borrar_copias, pf_escaneo, pf_projects, pf_traslado_operador, pf_verificar, pf_verificar_base, pfd_diagnostico, powerfactory, sesion, system"
        escaneo -> calibration "Red al día antes de la máxima"
        calibration -> proyeccion "Lo calibrado del año 00"
        operador -> proyeccion "Acepta el modelo o fija la tasa"
        forecast -> proyeccion "Modelos que compiten"
        proyeccion -> casosAnio "Factor de cada año"
        proyeccion -> optimizer "Factor de cada año de la escalera"
        casosAnio -> planning "Casos por año del PIDE"
        proyeccion -> pit "Demanda de cada año del área"
        optimizer -> oraculoEscalera "Pide la obra de cada alimentador"
        oraculoEscalera -> nativeRunner "DIgSILENT confirma cada escalón"
        rm428 -> planning "Metodología del PIDE"
        normaTarifas -> pit "Años de programación"
        modelGovernance -> colab "Paquete anonimizado en Drive"
        colab -> modelGovernance "Candidatos traídos sin activar"
        operador -> frontend "Usa" "HTTP local"
        operador -> assistant "Confirma o rechaza"
        fuentes -> api "Entrega archivos o rutas" "Subida o ruta"
        vnrGis -> vnr "Entrega base y capas" "SQL Server Express"
        regulador -> normativa "Publica normas, modificaciones y su vigencia"
        regulador -> planning "Publica costos y formatos"
        frontend -> security "Invoca y consulta" "REST + WebSocket"
        frontend -> gisEditor "Abre el plano"
        frontend -> assistant "Envía órdenes"
        gisEditor -> security "Propone maniobras y obras" "REST"
        security -> api "Deja pasar lo de esta máquina"
        api -> jobs "Encola trabajos"
        api -> operationStore "Registra estados y consulta el monitor por espacio"
        api -> custody "Registra la ejecución fuente"
        api -> normativa "Consulta y actualiza la biblioteca"
        custody -> engine "Entrega la copia fija"
        custody -> vnr "Entrega el paquete VNR custodiado"
        vnr -> engine "Exporta al modelo común"
        // 090:RF-29: un «Ejecuta en el carril X» por carril y elemento; sus tipos de trabajo los pone generar_c4.py --escribir
        // desde la tabla CARRIL_DE_TIPO de presentacion/web/jobs.py (por el catálogo). DIgSILENT es un recurso, no un carril.
        jobs -> engine "Ejecuta en el carril conversion" "tipos: catalog, convert, convert_group, diagnose, load, reconstruct, vnr_export_cymdist, vnr_export_dgs"
        jobs -> nativeRunner "Ejecuta en el carril digsilent" "tipos: guion_ejecutar, guiones_listar, pf_actualizar_red, pf_adoptar_fuente, pf_borrar_copias, pf_escaneo, pf_projects, pf_traslado_operador, pf_verificar, pf_verificar_base, pfd_diagnostico, powerfactory, sesion, system"
        jobs -> calibration "Ejecuta en el carril demanda" "tipos: clientes_fijos_evolucion, demanda_cabecera, demanda_cabecera_index, demanda_clientes_index, demanda_comparar_fijas"
        jobs -> calibration "Ejecuta en el carril calibracion" "tipos: ajuste_aplicar, ajuste_simular, ajuste_transformadores"
        jobs -> calibration "Ejecuta en el carril recalibracion" "tipos: recalibrar, recalibrar_anios"
        jobs -> optimizer "Ejecuta en el carril cargas" "tipos: cargas_aplicar, cargas_deshacer, cargas_simular, mapa_cargas_digsilent"
        jobs -> optimizer "Ejecuta en el carril obras" "tipos: datos_confiabilidad, entradas_estudios, estudio, estudios, informe_documentos, informe_estudio, informe_factibilidad, informe_trafo, informe_trafo_cargas, obras_aplicar, obras_bibliotecas, obras_con_proyecto, obras_escalera, obras_retirar, obras_simular, plano_estudiar, protecciones_ajustes, protecciones_capacidades, protecciones_fallas, set_nueva_operacion, transferencia"
        jobs -> studies "Ejecuta en el carril obras" "tipos: datos_confiabilidad, entradas_estudios, estudio, estudios, informe_documentos, informe_estudio, informe_factibilidad, informe_trafo, informe_trafo_cargas, obras_aplicar, obras_bibliotecas, obras_con_proyecto, obras_escalera, obras_retirar, obras_simular, plano_estudiar, protecciones_ajustes, protecciones_capacidades, protecciones_fallas, set_nueva_operacion, transferencia"
        jobs -> reports "Ejecuta en el carril obras" "tipos: datos_confiabilidad, entradas_estudios, estudio, estudios, informe_documentos, informe_estudio, informe_factibilidad, informe_trafo, informe_trafo_cargas, obras_aplicar, obras_bibliotecas, obras_con_proyecto, obras_escalera, obras_retirar, obras_simular, plano_estudiar, protecciones_ajustes, protecciones_capacidades, protecciones_fallas, set_nueva_operacion, transferencia"
        jobs -> flowEngines "Ejecuta en el carril abierto" "tipos: calibracion_abierta, estudio_abierto"
        jobs -> planning "Ejecuta en el carril planeamiento" "tipos: pide, pit_diagnostico, pit_expediente, pit_f100, pit_pfd, vad_empresa_modelo, vad_informe_definitivo, vnr_estudio"
        jobs -> pit "Ejecuta en el carril planeamiento" "tipos: pide, pit_diagnostico, pit_expediente, pit_f100, pit_pfd, vad_empresa_modelo, vad_informe_definitivo, vnr_estudio"
        jobs -> vad "Ejecuta en el carril planeamiento" "tipos: pide, pit_diagnostico, pit_expediente, pit_f100, pit_pfd, vad_empresa_modelo, vad_informe_definitivo, vnr_estudio"
        jobs -> vnrGuia "Ejecuta en el carril planeamiento" "tipos: pide, pit_diagnostico, pit_expediente, pit_f100, pit_pfd, vad_empresa_modelo, vad_informe_definitivo, vnr_estudio"
        jobs -> twin "Ejecuta en el carril gemelo" "tipos: gemelo_aprender, gemelo_deriva, gemelo_evaluar, gemelo_pronostico, gemelo_temporal, proyeccion_anual"
        jobs -> mdlPinn "Ejecuta en el carril gemelo" "tipos: gemelo_aprender, gemelo_deriva, gemelo_evaluar, gemelo_pronostico, gemelo_temporal, proyeccion_anual"
        jobs -> forecast "Ejecuta en el carril gemelo" "tipos: gemelo_aprender, gemelo_deriva, gemelo_evaluar, gemelo_pronostico, gemelo_temporal, proyeccion_anual"
        jobs -> mdlGru "Ejecuta en el carril gemelo" "tipos: gemelo_aprender, gemelo_deriva, gemelo_evaluar, gemelo_pronostico, gemelo_temporal, proyeccion_anual"
        jobs -> agtMasac "Ejecuta en el carril agentes" "tipos: agente_sombra"
        jobs -> agtMappoGat "Ejecuta en el carril agentes" "tipos: agente_sombra"
        jobs -> assistant "Ejecuta en el carril asistente" "tipos: agente_proyecto, asistente, asistente_indice, asistente_interpretar, asistente_revision"
        jobs -> mdlTransformer "Ejecuta en el carril asistente" "tipos: agente_proyecto, asistente, asistente_indice, asistente_interpretar, asistente_revision"
        jobs -> pzCiclo "Ejecuta en el carril aprendizaje" "tipos: aprendizaje:*, asistente_entrenar, asistente_mejora, colab_preparar, dataset_regulatorio, gemelo_entrenar, pide_dataset"
        jobs -> pzColab "Ejecuta en el carril aprendizaje" "tipos: aprendizaje:*, asistente_entrenar, asistente_mejora, colab_preparar, dataset_regulatorio, gemelo_entrenar, pide_dataset"
        jobs -> modelGovernance "Ejecuta en el carril aprendizaje" "tipos: aprendizaje:*, asistente_entrenar, asistente_mejora, colab_preparar, dataset_regulatorio, gemelo_entrenar, pide_dataset"
        jobs -> mailer "Ejecuta en el carril correo" "tipos: correo_envio"
        jobs -> vnr "Ejecuta en el carril red" "tipos: vnr_publications"
        jobs -> assistant "Ejecuta en el carril control" "tipos: asistente_control"
        jobs -> cloudConn "Ejecuta en el carril datos" "tipos: archive, copia_datos, download, nube_compartir, nube_importar, nube_publicar, nube_traer, nube_versiones, vnr_download"
        jobs -> workspaceStore "Ejecuta en el carril datos" "tipos: archive, copia_datos, download, nube_compartir, nube_importar, nube_publicar, nube_traer, nube_versiones, vnr_download"
        jobs -> nativeRunner "Toma el recurso DIgSILENT desde el carril de su módulo"
        engine -> dgs "Escribe modelo con esquema versionado"
        dgs -> workspaceStore "Publica DGS, validación y manifiesto"
        dgs -> nativeRunner "Entrega el DGS validado"
        nativeRunner -> oracle "Solicita preflight informativo"
        oracle -> nativeRunner "Devuelve avisos; la importacion continua"
        nativeRunner -> powerfactory "Plan JSON / API nativa"
        powerfactory -> nativeRunner "Informe JSON y lectura posterior"
        nativeRunner -> workspaceStore "Guarda planes, informes y vínculo"
        nativeRunner -> calibration "Calibra con la máxima coincidente"
        nativeRunner -> studies "Corre los estudios"
        nativeRunner -> twin "Captura acción y copia del estado"
        calibration -> optimizer "Entrega la red calibrada"
        optimizer -> planning "Aporta alternativas"
        studies -> reports "Entrega casos y flujos guardados"
        reports -> workspaceStore "Publica Word, PDF y libro"
        planning -> workspaceStore "Publica formatos y entregables"
        planning -> pit "Comparte red, costos e informes"
        planning -> vad "Comparte red, demanda y trazas; entrega el PIDE aprobado en series de 4 años"
        normativa -> planning "Reglas vigentes y citadas"
        normativa -> pit "Reglas vigentes y citadas"
        normativa -> vad "Reglas vigentes y citadas"
        pit -> workspaceStore "Publica el expediente del PIT"
        vad -> workspaceStore "Publica el estudio del VAD"
        normativa -> vnrGuia "Reglas de la Guía vigentes y citadas"
        vnrGuia -> workspaceStore "Lee el modelo común y publica los formatos del VNR"
        vnrGuia -> vad "Entrega el VNR adaptado"
        calibration -> flowEngines "Arranque del oráculo antes de calibrar"
        oracle -> flowEngines "Preflight con pandapower"
        pit -> flowEngines "Flujo, tensión, cargabilidad y N-1 sin licencia"
        pit -> nativeRunner "Con licencia, el guion del PIT"
        vad -> flowEngines "Dimensiona con el flujo de pandapower"
        gisEditor -> flowEngines "Estudio del plano sin licencia"
        twin -> flowEngines "Oráculo físico del gemelo"
        studies -> flowEngines "Qué motor calcula cada estudio"
        twin -> episodeStore "Persiste episodio y métricas"
        episodeStore -> twin "Provee muestras entrenables"
        episodeStore -> bench "Datos de referencia desidentificados"
        twin -> optimizer "Evalúa candidatos"
        twin -> modelGovernance "Registra candidatos"
        forecast -> modelGovernance "Registra candidatos sin promover"
        optimizer -> assistant "Entrega propuestas con límites"
        assistant -> api "Ejecuta mediante endpoints existentes tras confirmar"
        assistant -> llm "Pide inferencia local"
        assistant -> modelGovernance "Consulta el modelo en uso"
        assistant -> operationStore "Consulta avances e informes sin activar pesos"
        assistant -> normativa "Consulta la norma con su cita"
        mcp -> assistant "Usa las lecturas del proyecto"
        tooling -> modelGovernance "Entrena y mide candidatos"
        workspaceStore -> frontend "Sirve resultados y entregables"
        workspaceStore -> cloudConn "Entrega expedientes cerrados"
        cloudConn -> nube "Sube, comparte y vigila cambios"
        cloudConn -> mailer "Entrega el enlace privado del expediente"
        mailer -> correo "Envía con recibo"

        // ------------------------------------------------------------------ 090:RF-27 a RF-29: inteligencia, aprendizaje y memoria
        // Lo que hay hoy, sin el futuro: la vuelta desde Colab es manual, los agentes no entran al ciclo ni al registro, el
        // pronóstico de 15 min no publica nada y las bases de VNR-GIS, Access y SQLite solo alimentan la conversión.
        nativeRunner -> episodeStore "Cada corrida de la web deja su episodio"
        episodeStore -> pzVigilancia "Cuenta los episodios nuevos sin abrirlos"
        assistant -> assistantStore "Escribe órdenes confirmadas, correcciones y decisiones"
        assistantStore -> pzVigilancia "Cuenta las órdenes nuevas"
        pzVigilancia -> jobs "Con 10 episodios o 20 órdenes, encola el ciclo en el carril aprendizaje"
        episodeStore -> pzCiclo "Instantánea congelada y verificada de los episodios"
        assistantStore -> pzCiclo "Órdenes, dataset y procedencia"
        demandStore -> pzCiclo "Un libro de cabecera congelado (una carpeta queda fuera del plan)"
        pzCiclo -> mdlTransformer "Entrena y mide"
        pzCiclo -> mdlClasificador "Entrena y mide"
        pzCiclo -> mdlGru "Entrena y mide con GPU local"
        pzCiclo -> mdlPinn "Entrena y mide"
        pzCiclo -> mdlEvolutivos "Mide sus configuraciones"
        pzCiclo -> mdlEmbeddings "Entrena y mide"
        pzCiclo -> mdlQlora "Entrena y mide si cabe en la GPU"
        pzCiclo -> pzPuertas "Cada candidato"
        pzPuertas -> pzRegistro "Decisión con sus huellas"
        pzRegistro -> assistantStore "Guarda candidatos y punteros en model_registry"
        pzRegistro -> pzEnUso "Solo lo promovido y reabierto"
        pzEnUso -> assistant "Modelo en uso del intérprete y del clasificador"
        pzEnUso -> twin "PINN en uso del oráculo"
        pzCiclo -> pzColab "La web prepara el paquete anonimizado en Drive"
        pzColab -> pzEvalLocal "Vuelta manual: el cuaderno se ejecuta a mano y «traer» deja el candidato sin activar"
        pzEvalLocal -> pzPuertas "Manual: la orden de la puerta local se devuelve como texto; nada la ejecuta"
        pzColab -> agtMasac "Entrena a mano en Colab, fuera del ciclo y del registro"
        pzColab -> agtMappoGat "Entrena a mano en Colab, fuera del ciclo y del registro"
        pzColab -> pzPronostico15 "Entrena en Colab o en la consola; no guarda pesos ni va al registro"
        assistantStore -> mdlTransformer "Órdenes para entrenar"
        assistantStore -> mdlClasificador "Informes etiquetados"
        assistantStore -> mdlEmbeddings "Consultas y pasajes"
        assistantStore -> mdlQlora "Corpus sellado del maestro"
        episodeStore -> mdlPinn "Episodios con su flujo"
        episodeStore -> mdlEvolutivos "Casos de aprendizaje"
        calibration -> demandStore "Lee e indexa libros y cabeceras por año"
        demandStore -> mdlGru "Serie de cabecera"
        demandStore -> pzPronostico15 "Dataset en Parquet"
        demandStore -> pzProyeccion "Máximas por año"
        mdlTransformer -> cmpAsisNucleo "Interpreta cada orden"
        mdlEmbeddings -> cmpAsisRag "Vectores de búsqueda"
        mdlQlora -> llm "Adaptador del LLM local"
        mdlPinn -> pzOraculo "Corrección aprendida, con el flujo físico de respaldo"
        pzOraculo -> flowEngines "Flujo con el motor abierto"
        pzOraculo -> calibration "Factores de arranque antes de calibrar (083)"
        pzOptuna -> mdlEvolutivos "Hiperparámetros"
        mdlEvolutivos -> pzOraculo "Evalúa cada candidato"
        pzPnl -> mdlEvolutivos "Afina en continuo el mejor"
        mdlEvolutivos -> cmpObras "Alternativas que DIgSILENT confirma"
        agtMasac -> pzDirector "Pide versiones, demanda y evaluador"
        agtMappoGat -> pzDirector "Pide versiones, demanda y evaluador"
        pzDirector -> pzOraculo "Mide cada paso con el oráculo o el flujo físico (114:RF-48)"
        pzDirector -> forecast "Proyección aceptada y crecimiento de fijos (114:RF-47)"
        pzDirector -> llm "Explica la propuesta y traduce órdenes por el asistente (114:RF-49)"
        agtMasac -> agentEpisodeStore "Registra cada decisión en sombra"
        agtMappoGat -> agentEpisodeStore "Registra cada decisión en sombra"
        optimizer -> agentEpisodeStore "Las obras de la escalera confirmadas, como episodio (114:RF-45)"
        agentEpisodeStore -> agtMappoGat "Imitación de lo que eligió la escalera"
        agentEpisodeStore -> agtMasac "Episodios con procedencia"
        agtMappoGat -> assistant "Propuesta en sombra junto a la regla actual"
        agtMasac -> assistant "Transferencias propuestas en sombra"
        // 114:RF-108 a RF-114, RF-124 a RF-126 (07-12): el escudo, lo que enseña el PIDE y el evaluador por fases.
        cmpGuiones -> pzReglas "La calibración decide sin cambios físicos con el mismo registro (114:RF-109, 101:RF-21)"
        agtMappoGat -> pzReglas "Máscara: el modo de trabajo de cada alimentador y sin obras del operador (114:RF-109, RF-112)"
        agtMasac -> pzReglas "Ningún fusible como maniobra de transferencia; el acoplador sin uso declarado, admitido y dicho (114:RF-111)"
        pzDirector -> pzReglas "Filtra los episodios que salen a Colab y versiona la regla con la huella (114:RF-110, RF-113)"
        agentEpisodeStore -> pzPideAgentes "La forma de los episodios de cartera que leerá (pide_aprobado, pide_anterior; 116:RF-15); aún sin llamada"
        pzPideAgentes -> cmpPide "Diagnóstico del art. 8.5 y criterios de selección del art. 15, con las funciones del PIDE"
        agtMasac -> pzEvaluadorFases "Con MotorAbiertoFases, cada paso por fases y el tramo TAM_FASES en la observación (114:RF-114)"
        agtMappoGat -> pzEvaluadorFases "Mide por fases con flujo_por_fases cuando el entorno se crea con por_fases (114:RF-114)"
        pzEvaluadorFases -> cmpMotoresAbiertos "Flujo por fases; sin motor por fases, el Z-bus equilibrado y lo dice"

        // ------------------------------------------------------------------ relaciones entre componentes
        cmpInterfaz -> cmpWeb "Llama a la API"
        cmpInterfazConversion -> cmpInterfaz "Usa el cliente de la API"
        cmpInterfazEstudios -> cmpInterfaz "Usa el cliente de la API"
        cmpInterfazRegulatorio -> cmpInterfaz "Usa el cliente de la API"
        cmpInterfazNube -> cmpInterfaz "Usa el cliente de la API"
        cmpInterfazAsistente -> cmpInterfaz "Usa el cliente de la API"
        cmpInterfazPruebas -> cmpInterfaz "Prueba sin navegador"
        cmpWeb -> cmpNube "Sube expedientes"
        cmpWeb -> cmpEntrada "Carga y convierte"
        cmpWeb -> cmpNormativa "Consulta la biblioteca"
        cmpWeb -> cmpPit "Encola el diagnóstico y el expediente"
        cmpWeb -> cmpVad "Encola el estudio del VAD"
        cmpWeb -> cmpVnrGuia "Encola el cálculo del VNR"
        cmpVnr -> cmpEntrada "Puente al modelo común"
        cmpFachadas -> cmpVnr "Órdenes del VNR"
        cmpEntrada -> cmpReconstruccion "Datos de la fuente"
        cmpReconstruccion -> cmpModelo "Red completada"
        cmpModelo -> cmpConversion "Red con reglas"
        cmpConversion -> cmpSalida "Red comprobada"
        cmpSalida -> cmpEnlacePf "DGS validado"
        cmpEnlacePf -> cmpGuiones "Turno exclusivo"
        cmpGuiones -> cmpDemanda "Calibra"
        cmpDemanda -> cmpObras "Red calibrada"
        cmpObras -> cmpEstudios "Obras aplicadas"
        cmpEstudios -> cmpInformes "Casos guardados"
        cmpObras -> cmpPide "Alternativas"
        cmpPide -> cmpPit "Base común"
        cmpPide -> cmpVad "Base común"
        cmpNormativa -> cmpPit "Reglas citadas"
        cmpNormativa -> cmpVad "Reglas citadas"
        cmpNormativa -> cmpVnrGuia "Reglas de la Guía"
        cmpVnrGuia -> cmpVad "VNR adaptado"
        cmpNormativa -> cmpPide "Reglas citadas"
        cmpNormativa -> cmpAsisRag "Corpus normativo"
        cmpGuiones -> cmpGemelo "Episodios"
        cmpDemanda -> cmpMotoresAbiertos "Arranque del oráculo"
        cmpPit -> cmpMotoresAbiertos "Flujo abierto del área"
        cmpVad -> cmpMotoresAbiertos "Dimensionamiento"
        cmpGemelo -> cmpMotoresAbiertos "Oráculo físico"
        cmpEstudios -> cmpMotoresAbiertos "Matriz de motores"
        cmpGemelo -> cmpGobierno "Registra candidatos"
        cmpHerrModelos -> cmpGobierno "Entrena"
        cmpGemelo -> cmpBench "Datos de referencia"
        cmpGobierno -> cmpAsisNucleo "Modelo en uso"
        cmpAsisNucleo -> cmpAsisModelos "Interpreta órdenes"
        cmpAsisNucleo -> cmpAsisRag "Responde con citas"
        cmpAsisDatos -> cmpAsisModelos "Entrena"

        // ------------------------------------------------------------------ despliegue
        local = deploymentEnvironment "Local" {
            workstation = deploymentNode "Estación Windows" "Equipo local del operador" "Windows" {
                browser = infrastructureNode "Navegador" "http://127.0.0.1:8765"
                python = deploymentNode "Proceso web" "API, colas, motor e IA" "CPython 3.12" {
                    containerInstance api
                    containerInstance security
                    containerInstance jobs
                    containerInstance custody
                    containerInstance cloudConn
                    containerInstance mailer
                    containerInstance vnr
                    containerInstance engine
                    containerInstance oracle
                    containerInstance flowEngines
                    containerInstance dgs
                    containerInstance calibration
                    containerInstance optimizer
                    containerInstance studies
                    containerInstance reports
                    containerInstance planning
                    containerInstance normativa
                    containerInstance pit
                    containerInstance vad
                    containerInstance vnrGuia
                    containerInstance twin
                    containerInstance forecast
                    containerInstance assistant
                    containerInstance modelGovernance
                    containerInstance agents
                    containerInstance assistantStore
                    containerInstance agentEpisodeStore
                    containerInstance demandStore
                    containerInstance workspaceStore
                    containerInstance episodeStore
                    containerInstance operationStore
                }
                pfProc = deploymentNode "Intérprete de PowerFactory" "Guiones y servidor que se cierra sin órdenes" "Python de DIgSILENT" {
                    containerInstance nativeRunner
                }
                cli = deploymentNode "Línea de órdenes" "Herramientas, entrenamientos y MCP" "CPython 3.12" {
                    containerInstance tooling
                    containerInstance mcp
                    containerInstance bench
                }
                ui = deploymentNode "Interfaz compilada" "frontend/dist" "Ficheros estáticos" {
                    containerInstance frontend
                    containerInstance gisEditor
                }
                pf = infrastructureNode "DIgSILENT PowerFactory" "Proceso nativo exclusivo, 2021 o posterior, con tools/pf_servidor.py"
                sqlServer = infrastructureNode "SQL Server Express" "Restaura copias .bak de VNR-GIS"
                ollama = infrastructureNode "Ollama" "Inferencia local del asistente, opcional"
                gpu = infrastructureNode "GPU CUDA" "Un turno para la suite y los entrenamientos"
            }
        }
    }

    views {
        systemContext conversor "SystemContext" "Quién usa el sistema y con qué sistemas se relaciona" {
            include *
            autoLayout lr
        }

        container conversor "Containers" "Interfaz, API, motor, guiones de DIgSILENT, IA y almacenes" {
            include *
            autoLayout lr
        }

        component frontend "Componentes-Interfaz" "Interfaz web" {
            include *
            autoLayout lr
        }

        component api "Componentes-Web" "API web, nube y correo" {
            include *
            autoLayout lr
        }

        component engine "Componentes-Motor" "Motor de conversión y adaptador VNR-GIS" {
            include *
            autoLayout lr
        }

        component nativeRunner "Componentes-DIgSILENT" "Enlace y guiones de DIgSILENT" {
            include *
            autoLayout lr
        }

        component planning "Componentes-Planeamiento" "PIDE y planeamiento" {
            include *
            autoLayout lr
        }

        component pit "Componentes-PIT" "Plan de inversiones en transmisión" {
            include *
            autoLayout lr
        }

        component vad "Componentes-VAD" "Estudio de costos del VAD" {
            include *
            autoLayout lr
        }

        component vnrGuia "Componentes-VNR-Guia" "VNR de la Guía 232-2017" {
            include *
            autoLayout lr
        }

        component flowEngines "Componentes-Motores-abiertos" "Motores abiertos de flujo" {
            include *
            autoLayout lr
        }

        component normativa "Componentes-Normativa" "Biblioteca normativa y fuentes de la empresa" {
            include *
            autoLayout lr
        }

        component cloudConn "Componentes-Nube" "Conector de nube" {
            include *
            autoLayout lr
        }

        component bench "Componentes-Benchmarks" "Benchmarks anonimizados" {
            include *
            autoLayout lr
        }

        component twin "Componentes-Gemelo" "Gemelo digital y benchmarks" {
            include *
            autoLayout lr
        }

        component modelGovernance "Componentes-Gobierno" "Gobierno de modelos" {
            include *
            autoLayout lr
        }

        component assistant "Componentes-Asistente" "Asistente y su equipo" {
            include *
            autoLayout lr
        }

        component tooling "Componentes-Herramientas" "Herramientas de órdenes" {
            include *
            autoLayout lr
        }

        component agents "Componentes-Agentes" "Agentes MADRL y su director" {
            include *
            autoLayout lr
        }

        component forecast "Componentes-Pronostico" "Los tres pronósticos de demanda" {
            include *
            autoLayout lr
        }

        dynamic conversor "Conversion" "De la fuente al DGS validado" {
            fuentes -> api "1. Ingresar fuente"
            api -> custody "2. Custodiar y fijar huellas"
            custody -> engine "3. Adaptar, reconstruir y modelar"
            engine -> dgs "4. Escribir con esquema versionado"
            dgs -> workspaceStore "5. Validar y publicar atómicamente"
            workspaceStore -> frontend "6. Mostrar y descargar"
            autoLayout lr
        }

        dynamic conversor "PowerFactory" "Del DGS a la aceptación nativa y los estudios" {
            frontend -> security "1. Solicitar operación"
            security -> api "2. Comprobar origen y token"
            api -> jobs "3. Encolar en el carril de su módulo y pedir el recurso DIgSILENT"
            jobs -> nativeRunner "4. Lanzar proceso aislado"
            nativeRunner -> oracle "5. Consultar preflight pandapower"
            oracle -> nativeRunner "6. Informar avisos sin omitir DGS"
            nativeRunner -> powerfactory "7. Importar, verificar, calibrar y estudiar"
            powerfactory -> nativeRunner "8. Guardar, reabrir, releer y recalcular"
            nativeRunner -> workspaceStore "9. Conservar informe y vínculo"
            workspaceStore -> frontend "10. Presentar evidencia"
            autoLayout lr
        }

        dynamic conversor "Inteligencia" "De una acción aceptada a una propuesta confirmada" {
            nativeRunner -> twin "1. Capturar episodio"
            twin -> episodeStore "2. Persistir evidencia"
            episodeStore -> twin "3. Entrenar y evaluar modelos"
            twin -> optimizer "4. Ordenar alternativas"
            optimizer -> assistant "5. Explicar propuesta"
            operador -> assistant "6. Confirmar o rechazar"
            assistant -> api "7. Ejecutar por la API existente"
            autoLayout lr
        }

        // 090:RF-29: el aprendizaje de punta a punta, con sus pasos reales. Pendiente de integrar (otra rama): un ciclo que
        // evalúa sin promover da por usados sus datos (050:RF-55); hoy la vigilancia vuelve a contarlos.
        dynamic modelGovernance "Aprendizaje" "De la corrida al modelo en uso, en el carril aprendizaje" {
            nativeRunner -> episodeStore "1. Cada corrida de la web deja su episodio"
            episodeStore -> pzVigilancia "2. La vigilancia cuenta los nuevos: 10 episodios o 20 órdenes (026:RF-23)"
            pzVigilancia -> jobs "3. Encola el ciclo en su carril"
            episodeStore -> pzCiclo "4. Instantánea congelada y verificada"
            pzCiclo -> pzPuertas "5. Cada candidato pasa sus puertas"
            pzPuertas -> pzRegistro "6. Decisión con sus huellas"
            pzRegistro -> pzEnUso "7. Solo lo promovido y reabierto entra en uso"
            autoLayout lr
        }

        dynamic agents "Agentes" "Los agentes proponen en sombra con el oráculo, el pronóstico y el LLM" {
            agtMappoGat -> pzDirector "1. Pide versiones, demanda y evaluador"
            pzDirector -> forecast "2. Proyección aceptada y crecimiento de fijos"
            pzDirector -> pzOraculo "3. Mide cada paso"
            pzDirector -> llm "4. Explica la propuesta"
            agtMappoGat -> assistant "5. Propone en sombra junto a la regla actual"
            agtMappoGat -> agentEpisodeStore "6. Registra la decisión"
            autoLayout lr
        }

        dynamic conversor "Carriles" "Un carril por módulo, un hilo por carril; DIgSILENT es un recurso" {
            api -> jobs "1. Encolar en el carril de su tipo (002:RF-40)"
            jobs -> engine "2. conversion: leer y convertir en el proceso"
            jobs -> calibration "3. demanda y calibracion: libros, máximas y ajuste"
            jobs -> nativeRunner "4. el recurso DIgSILENT: un dueño, en orden de llegada"
            jobs -> assistant "5. asistente: el plan confirmado; control solo cancela"
            jobs -> mailer "6. correo: envío con recibo"
            jobs -> vnr "7. red: publicación oficial del VNR-GIS"
            autoLayout lr
        }

        dynamic conversor "FlujoPuntaAPunta" "De la fuente al aprendizaje, cada paso en su carril (002:RF-46)" {
            api -> jobs "1. Recalibrar: carril recalibracion; sus pasos vuelven por la API"
            jobs -> engine "2. conversion: fuente y DGS"
            jobs -> nativeRunner "3. digsilent: importación y Caso base, con el recurso"
            jobs -> calibration "4. demanda y calibracion: máximas y ajuste en «Sin proyecto»"
            jobs -> optimizer "5. cargas y obras: cargas nuevas y «Con proyecto», con el recurso"
            nativeRunner -> workspaceStore "6. Cada paso deja su informe en el espacio y el siguiente lo lee"
            jobs -> modelGovernance "7. aprendizaje: la vigilancia encola el ciclo con los episodios guardados; vista «Aprendizaje»"
            autoLayout lr
        }

        // 090:RF-32: el flujo de hoy, en el orden en que lo corren tools/sistema_web.py (pasos 1 a 8) y el orquestador del
        // asistente (9 a 12, ETAPAS y ETAPAS_MODULOS), cada paso con su carril.
        dynamic conversor "FlujoReal" "El flujo de hoy en su orden: cada paso con su carril y quién lo coordina" {
            fuentes -> api "1. Fuente: carril conversion (sistema_web)"
            jobs -> engine "2. Conversión: carril conversion (sistema_web)"
            jobs -> nativeRunner "3. Importación y Caso base: carril digsilent (sistema_web)"
            jobs -> escaneo "4. Escaneo: carril digsilent (sistema_web)"
            libros -> calibration "5. Libros y máximas: carril demanda (sistema_web)"
            nativeRunner -> calibration "6. Calibración del año 00 con lo medido: carril calibracion (sistema_web)"
            jobs -> optimizer "7 y 8. Cargas nuevas y escalera de obras por año: carriles cargas y obras (sistema_web)"
            nativeRunner -> studies "9. Estudios normal y N-1: carril obras (orquestador)"
            calibration -> proyeccion "10. PIDE: proyección anual primero, carril planeamiento (orquestador)"
            proyeccion -> casosAnio "10. PIDE: casos por año sobre lo calibrado"
            studies -> reports "11. Informes: carril obras (orquestador)"
            planning -> vad "12. PIT, VAD y VNR: carril planeamiento (orquestador)"
            autoLayout lr
        }

        dynamic conversor "MotoresAbiertos" "Quién calcula con los motores abiertos" {
            calibration -> flowEngines "1. Arranque antes de calibrar"
            oracle -> flowEngines "2. Preflight antes de importar"
            gisEditor -> flowEngines "3. Estudio del plano sin licencia"
            pit -> flowEngines "4. Flujo y N-1 del área"
            vad -> flowEngines "5. Dimensionamiento de la red óptima"
            twin -> flowEngines "6. Oráculo físico del gemelo"
            autoLayout lr
        }

        dynamic conversor "Regulatorio" "PIT, VAD y VNR de la Guía con la norma vigente" {
            regulador -> normativa "1. Normas y su vigencia"
            normativa -> pit "2. Reglas del PIT"
            pit -> flowEngines "3. Diagnóstico con el motor abierto"
            pit -> nativeRunner "4. O con DIgSILENT si hay licencia"
            normativa -> vnrGuia "5. Reglas de la Guía"
            vnrGuia -> vad "6. VNR adaptado"
            vad -> flowEngines "7. Dimensionamiento"
            vad -> workspaceStore "8. Estudio y formatos"
            autoLayout lr
        }

        deployment conversor "Local" "Deployment" "Despliegue local y límites de proceso" {
            include *
            autoLayout lr
        }

        styles {
            element "Person" {
                shape Person
                background #1d5d9b
                color #ffffff
            }
            element "External" {
                background #dceafa
                color #11263d
            }
            element "Web" {
                background #d9f1ee
                color #11263d
            }
            element "API" {
                background #e1f1e3
                color #11263d
            }
            element "Queue" {
                shape Pipe
                background #e1f1e3
                color #11263d
            }
            element "Engine" {
                background #e1f1e3
                color #11263d
            }
            element "Native" {
                background #fce8d4
                color #11263d
            }
            element "AI" {
                background #ede4f7
                color #11263d
            }
            element "Store" {
                shape Cylinder
                background #f4f7fa
                color #11263d
            }
            element "Modelo" {
                shape RoundedBox
            }
            element "Agente" {
                shape Hexagon
            }
            element "en implementación" {
                border dashed
                opacity 80
            }
            relationship "Relationship" {
                color #526579
                thickness 2
                routing Orthogonal
            }
        }
    }

    configuration {
        scope softwaresystem
    }
}

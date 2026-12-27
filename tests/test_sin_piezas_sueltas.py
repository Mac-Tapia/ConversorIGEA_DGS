"""009:RF-20 a RF-22 — sin piezas sueltas entre los módulos, la web y lo que escriben.

La auditoría del 2026-12-09 encontró piezas hechas y probadas que ningún flujo usaba: el VAD esperaba un PIDE que
nadie le daba, la ``tabla_n1.json`` de la proyección se escribía y nadie la leía, el dataset regulatorio y el del PIDE
solo se construían desde la consola, y el registro de vínculos (``config/modulos/vinculos.json``) declaraba consumos que
el contrato de los módulos no tenía. Cada pieza pasaba sus pruebas; el operador no la veía. 009:RF-19 mira los
módulos de ``src/`` que nadie importa; esta prueba mira las tres costuras que aquella deja pasar:

* RF-20: un vínculo «consume de» del registro sin su entrada en el contrato del módulo.
* RF-21: un módulo de ``src/`` que solo alcanza una herramienta de ``tools/`` que la web no lanza.
* RF-22: un JSON con nombre fijo que escribe ``src/`` y que ningún otro fichero lee.

Se lee con ``ast``, sin importar la web: la prueba no carga FastAPI ni torch.
"""
from __future__ import annotations

import ast
import json
import re
from pathlib import Path

from test_flujos_sin_huerfanos import MODULOS, PAQUETE, RAIZ, SRC, _importados, _resolver

HERRAMIENTAS = {p.name: p for p in (RAIZ / 'tools').glob('*.py')}

#: 009:RF-21: las herramientas de ``tools/`` que la web no lanza, y por qué. Una herramienta nueva que la web no lanza
#: entra aquí con su motivo; una que la web pasa a lanzar sale de la lista.
DESARROLLO: dict[str, str] = {
    'accept_digital_twin_in191_ta295.py': 'aceptación y regresión del desarrollador: Aceptación nativa del caso dorado del gemelo digital (spec 024, T8, RF-24 a RF-27).',
    'accept_three_sources.py': 'aceptación y regresión del desarrollador: Aceptación universal y auditada de MDB, TXT y VNR-GIS hasta el estudio nativo.',
    'aceptacion_nativa.py': 'aceptación y regresión del desarrollador: Aceptación nativa de las T4 de las specs 044, 045, 048 y 049: lo aplicado sigue tras reabrir.',
    'aceptacion_version.py': 'aceptación y regresión del desarrollador: Aceptación automática de una versión del conversor (spec 100): recorre la matriz de casos y da su veredicto.',
    'aceptar_agente.py': 'aceptación y regresión del desarrollador: Audita las 200 propuestas y evalúa el agente local por alcance (spec 047 T6).',
    'aceptar_dominio.py': 'aceptación y regresión del desarrollador: Preaceptación de replay nativo (065:RF-21), solo lectura y sin conectar motores.',
    'aceptar_restitucion_pf.py': 'aceptación y regresión del desarrollador: Aceptación nativa de la restitución del servidor de DIgSILENT (spec 064, T7).',
    'antecedentes.py': 'línea de órdenes del desarrollador: Antecedentes vigentes de PIDE, VAD y VNR en un espacio de la web (spec 116; 072:RF-77 a RF-86).',
    'apply_catalog_to_model.py': 'línea de órdenes del desarrollador: Actualiza las características eléctricas del modelo según el catálogo de fichas.',
    'arquitectura.py': 'gobierno del repositorio: Comprueba las capas, ciclos y accesos privados sin importar el producto.',
    'asistente_comparar_revision.py': 'modelos y corpus: consola del desarrollador o Colab: Rol único frente a cuatro roles con los mismos casos: errores hallados, coste y latencia (047 T3).',
    'asistente_destilar.py': 'modelos y corpus: consola del desarrollador o Colab: Prepara, entrena y verifica el alumno del maestro de sesión (spec 047 T5).',
    'asistente_evaluar_rag.py': 'modelos y corpus: consola del desarrollador o Colab: Evaluación sellada de la recuperación del asistente: BM25, híbrido y rerankers (047:RF-4, RF-27).',
    'asistente_indice_ampliado.py': 'modelos y corpus: consola del desarrollador o Colab: El corpus ampliado del asistente sin GPU: su tamaño, su recuperación BM25 y sus conjuntos nuevos (spec 077).',
    'asistente_informes_reales.py': 'modelos y corpus: consola del desarrollador o Colab: Registra informes reales etiquetados para el clasificador de informes (spec 026, RF-34).',
    'asistente_medir_ollama.py': 'modelos y corpus: consola del desarrollador o Colab: Mide los modelos locales de Ollama como intérpretes de órdenes y elige uno (spec 026, T4, RF-3).',
    'asistente_modelo_provisional.py': 'modelos y corpus: consola del desarrollador o Colab: Puesta en uso provisional de un modelo que no pasa las puertas, por decisión del usuario (085:RF-26 a RF-33).',
    'asistente_observar.py': 'modelos y corpus: consola del desarrollador o Colab: Incorpora copias de informes locales al monitor del conversor sin activar pesos (061:RF-8).',
    'asistente_ordenes_reales.py': 'modelos y corpus: consola del desarrollador o Colab: Reúne las órdenes reales del operador, las prepara para revisión e importa lo que él marque (spec 068).',
    'benchmark_escala_web.py': 'línea de órdenes del desarrollador: Benchmark de escala de la web y su API con redes sintéticas de 10, 50 y 200 alimentadores (spec 112).',
    'build_input_catalog.py': 'línea de órdenes del desarrollador: Genera en ``input/`` la tabla de parámetros eléctricos y audita los alimentadores.',
    'build_interactive_architecture.py': 'gobierno del repositorio: Genera la página distribuible de la arquitectura C4 interactiva desde su fuente en git.',
    'cabecera_ancha.py': 'línea de órdenes del desarrollador: Pasa la medición de cabecera «a lo ancho» al formato que lee la calibración (spec 051).',
    'catalogo_obras.py': 'datos y modelos del desarrollador: El catálogo único de obras desde la línea de órdenes; la web lo alimenta sola al aplicar obras y este guion importa carteras del PIDE y prepara los parámetros de los MADRL para Colab (118:RF-37 a RF-41).',
    'cobertura_normativa.py': 'gobierno del repositorio: Cobertura normativa: cada unidad de la norma, con el requisito, el código y la prueba que la cumplen (072:RF-121, 107:RF-66, 108:RF-81).',
    'comparar_motores_fases.py': 'modelos y corpus: consola del desarrollador o Colab: Compara los dos motores del flujo por fases del gemelo sobre la misma red y la misma demanda (spec 082, RF-104).',
    'comparar_suite_repartida.py': 'gobierno del repositorio: La suite entera con N = 1, 2 y 3 procesos sobre el MISMO árbol, y la comparación prueba a prueba (102:RF-5, T20).',
    'compare_schema.py': 'línea de órdenes del desarrollador: Compara las cabeceras de un DGS externo con un perfil de esquema empaquetado.',
    'construir_candidato.py': 'instalación y datos fuera de la web: Arma un candidato de la entrega: rueda propia, terceros con huella, documentos y manifiesto (spec 086, RF-36 a RF-39, RF-44).',
    'copia_datos.py': 'instalación y datos fuera de la web: Copia y restauración de los datos del conversor, con manifiesto (spec 086, RF-7, RF-10, RF-47).',
    'corpus_redaccion_pide.py': 'modelos y corpus: consola del desarrollador o Colab: Revisión humana del corpus PIDE que enseña al asistente a redactar (spec 072, RF-19, RF-48 a RF-50).',
    'corpus_regulatorio.py': 'modelos y corpus: consola del desarrollador o Colab: Baja el corpus regulatorio público de todas las distribuidoras sin repetir nada (116 T7, RF-18).',
    'expedientes_corpus.py': 'modelos y corpus: consola del desarrollador o Colab: Lee cada fichero del corpus regulatorio y de sus comprimidos para el dataset, reanudable por huella (116 T12, RF-31 a RF-38).',
    'historia_pit.py': 'modelos y corpus: consola del desarrollador o Colab: Une en tres libros lo que dejaron todos los PIT: observaciones, clientes de los F-100 y alternativas (107:RF-252 a RF-265).',
    'costos_cruce.py': 'línea de órdenes del desarrollador: Mide cuánto de una red convertida encuentra costo en el SICODI público (spec 072).',
    'digital_twin_auditar.py': 'modelos y corpus: consola del desarrollador o Colab: Audita el dataset de los modelos del agente antes de entrenar (spec 027, T0, RF-29 a RF-34).',
    'digital_twin_buffer.py': 'modelos y corpus: consola del desarrollador o Colab: Consulta y mantiene el búfer de episodios del gemelo digital (spec 024).',
    'entradas_calibracion.py': 'línea de órdenes del desarrollador: Libro Excel de las entradas de la calibración y la recalibración de un proyecto de DIgSILENT (006:RF-49).',
    'entrenamiento_remoto.py': 'modelos y corpus: consola del desarrollador o Colab: Entrenar en Colab Pro como opción del entrenamiento local: preparar el paquete y traer los candidatos (spec 113).',
    'entrenar_alimentadores_gpu.py': 'modelos y corpus: consola del desarrollador o Colab: Entrena una red de pronóstico por alimentador, uno tras otro, en la GPU (spec 089, RF-89 y RF-90).',
    'estadistica_ordenes.py': 'modelos y corpus: consola del desarrollador o Colab: Estadística de las órdenes de DIgSILENT: descriptiva, contraste entre versiones y fallos repetidos (081:RF-72 a RF-74).',
    'estado_specs.py': 'gobierno del repositorio: Estado de las specs: lee cada `specs/NNN-*/` con sus tareas y las citas de las pruebas.',
    'evaluacion_final.py': 'aceptación y regresión del desarrollador: Consolida la evaluación final de la 1.0 en ``docs/evaluaciones/044/EVALUACION_FINAL_1.0.json`` (044:RF-10, RF-11).',
    'exogenas_f104.py': 'línea de órdenes del desarrollador: Baja los libros del INEI y calcula las explicativas del F-104; su libro se carga en la web como la fuente «Exógenas» del F-100 (107:RF-336 a RF-338).',
    'evaluar_harness.py': 'modelos y corpus: consola del desarrollador o Colab: Entrada de consola del arnés de evaluación: no carga motores ni altera los modelos activos.',
    'fases_del_grafo.py': 'modelos y corpus: consola del desarrollador o Colab: Pone las letras de fase a un grafo del gemelo leído antes del 2026-12-03, desde el DGS de su misma conversión, para reusar los datasets de los agentes (082:RF-19, 114 T48); los grafos nuevos ya salen con sus letras de DIgSILENT.',
    'fidelidad_seleccion.py': 'aceptación y regresión del desarrollador: Comprueba que una selección de alimentadores pasa entera del TXT al DGS.',
    'fijar_entorno.py': 'gobierno del repositorio: Fija el cierre instalado del requirements principal para CPython 3.12/Windows.',
    'generar_arquitectura.py': 'gobierno del repositorio: Genera docs/ARQUITECTURA_CATALOGO.md desde el propio repositorio (spec 090).',
    'generar_c4.py': 'gobierno del repositorio: Pone al día las cifras del C4 de ``docs/architecture/`` desde el catálogo generado (spec 090, RF-19).',
    'generar_contrato_api.py': 'gobierno del repositorio: Genera o comprueba el contrato TypeScript desde el OpenAPI real de la aplicación.',
    'generar_contratos_modulos.py': 'gobierno del repositorio: Genera y comprueba el contrato de los módulos de la web (spec 002, RF-53 a RF-64).',
    'generar_dec_pomdp.py': 'gobierno del repositorio: Genera y comprueba el Dec-POMDP del conversor desde el código (spec 114, RF-150 a RF-156).',
    'informe_casos_guardados.py': 'línea de órdenes del desarrollador: Genera Word y evidencia tabular desde los flujos completos guardados por la web.',
    'informe_web.py': 'línea de órdenes del desarrollador: Genera un informe de la spec 017 desde la línea de órdenes, por la web (RF-105).',
    'instalar_candidato.py': 'instalación y datos fuera de la web: Instala, actualiza y vuelve atrás ConverterSmartGrid desde un candidato armado (spec 086, RF-36, RF-38, RF-39).',
    'interempresa_loco.py': 'modelos y corpus: consola del desarrollador o Colab: Deja una empresa fuera cada vez y dice si la conversión VNR o el pronóstico generalizan a otra empresa (spec 112).',
    'lanzar_pronostico_pide_gpu.py': 'modelos y corpus: consola del desarrollador o Colab: Pronóstico del PIDE en la GPU en un paso: quinquenio y largo plazo con el mejor modelo por métricas (031:RF-17, RF-18).',
    'linea_base_dgs.py': 'aceptación y regresión del desarrollador: Línea base de DGS para comprobar que una reorganización no cambia ninguna salida.',
    'madrl_entrenar.py': 'modelos y corpus: consola del desarrollador o Colab: Entrena el control MaskablePPO del piloto MADRL sobre un grafo y lo mide contra sus referencias (spec 074).',
    'madrl_obras.py': 'modelos y corpus: consola del desarrollador o Colab: Mide los controles del piloto MADRL sobre la red de un episodio del gemelo o un grafo (spec 074).',
    'matriz_operaciones.py': 'gobierno del repositorio: Matriz de operaciones del asistente, derivada del código (026:RF-51; A0 del plan de control integral).',
    'mcp_conversor.py': 'línea de órdenes del desarrollador: Servidor MCP local y de solo lectura del proyecto: leer, buscar y consultar la API (spec 077).',
    'fases_del_grafo.py': 'modelos y corpus: consola del desarrollador o Colab: Pone las letras de fase a un grafo del gemelo leído sin ellas, desde el DGS de su conversión (082:RF-19, 114 T48).',
    'medir_director.py': 'modelos y corpus: consola del desarrollador o Colab: Mide al director de los agentes con el LLM local real (114 T55, RF-121).',
    'medir_mejora.py': 'modelos y corpus: consola del desarrollador o Colab: Cuánto mejora una versión o un método de «Con proyecto»: registrar una corrida y comparar dos (spec 087, RF-21 a RF-27).',
    'metricas_harness.py': 'gobierno del repositorio: Métricas del harness: puertas de calidad, trabajos de la web y turno de GPU, por tipo (spec 102, RF-36 a RF-43).',
    'migrar_datos_por_tipo.py': 'instalación y datos fuera de la web: Mueve los datos de la disposición de antes a la raíz de datos por tipos (065:RF-30).',
    'mudar_carpeta_principal.py': 'instalación y datos fuera de la web: Muda la carpeta principal del entorno de desarrollo a ``ConverterSmartGrid`` sin perder nada (spec 058, RF-6, T6).',
    'pit_carga_ubicada.py': 'preparación de datos por área: deja en el espacio del PIT la carga ubicada (SED con su punto y su demanda calibrada) que lee la escalera de la web; hoy cruza el espacio de la calibración con el del PIT, que son distintos (107:RF-286).',
    'pit_expediente.py': 'aceptación y regresión del desarrollador: Coteja el expediente del PIT con el vigente del área y el F-100 construido con uno de referencia del mismo año base, hoja a hoja (107:RF-175, RF-234); la web construye el F-100 y el PIT, y este cotejo con los libros de la distribuidora es la evidencia del desarrollador (107 T83, T110).',
    'preguntas_entregables.py': 'línea de órdenes del desarrollador: Preguntas de metodología y criterios por entregable: comprueba, reparte, exporta, importa y sortea (spec 076).',
    'preparar_modelos_ia.py': 'modelos y corpus: consola del desarrollador o Colab: 043:RF-12: audita pesos locales; --descargar obtiene revisiones fijas sin activarlas.',
    'preparar_upstream_ia.py': 'modelos y corpus: consola del desarrollador o Colab: Prepara o verifica los clones GitHub fijados, sin instalar ni ejecutar terceros.',
    'pronostico_demanda.py': 'modelos y corpus: consola del desarrollador o Colab: Dataset, backtest y competición de modelos de demanda de cabecera, clientes fijos y escaladas (spec 089).',
    'proyeccion_anual.py': 'modelos y corpus: consola del desarrollador o Colab: Pronostica todos los años de un estudio del PIDE con el mejor modelo por métricas (spec 031).',
    'proyeccion_mercado.py': 'modelos y corpus: consola del desarrollador o Colab: Compara métodos de proyección anual contra lo ocurrido, con la historia del Formato 01 (spec 072).',
    'puerta_calidad.py': 'gobierno del repositorio: Puerta de calidad del repositorio (spec 102): ningún commit ni subida con la suite en rojo.',
    'registro_norma_completa.py': 'gobierno del repositorio: Las normas del PIDE, del VNR y del VAD completas en la biblioteca normativa: cada artículo o sección, numeral, literal, viñeta, disposición, anexo y f',
    'registro_norma_tarifas.py': 'gobierno del repositorio: La Norma Tarifas (RCD 217-2013-OS/CD) completa en la biblioteca normativa, artículo por artículo (107:RF-59).',
    'rellenar_identidad_043.py': 'modelos y corpus: consola del desarrollador o Colab: Rellena la identidad 043 de los episodios del gemelo grabados sin ella, en un registro aparte (086:RF-120).',
    'reubicar_corpus_llm.py': 'modelos y corpus: consola del desarrollador o Colab: Custodiar un corpus LLM tras un traslado exacto de datos, sin entrenar (047/065).',
    'rutas_sin_modelo.py': 'gobierno del repositorio: Rutas de la API sin modelo de respuesta, con una lista que solo baja (002:RF-38; H13, auditoría del 2026-11-14).',
    'semaforo_verticales.py': 'gobierno del repositorio: Semáforo por vertical: calibración, «Con proyecto», PIT, VAD, VNR, PIDE, pronóstico, asistente y agentes, cada una en verde, ámbar o rojo con sus moti',
    'suggest_line_type_aliases.py': 'línea de órdenes del desarrollador: Propone alias para los tipos de línea del RED que no están en el catálogo BD_Equipo.',
    'trazabilidad_candidato.py': 'aceptación y regresión del desarrollador: Genera la matriz de RF, implementación, pruebas, ejecución y pendientes (spec 065).',
    'unir_dataset_lenguaje.py': 'modelos y corpus: consola del desarrollador o Colab: Un dataset v2 único para las familias de lenguaje, desde varios datasets v2 ya construidos (050:RF-24).',
    'vad_estudio.py': 'línea de órdenes del desarrollador: Guion del estudio VAD: arma la empresa modelo sistema por sistema y deja su manifiesto (spec 108, T12).',
    'validar_totalidad_vnr.py': 'aceptación y regresión del desarrollador: Cruza lo que lista la web con la copia VNR-GIS restaurada, salida por salida (Spec 080).',
    'verificar_candidato.py': 'aceptación y regresión del desarrollador: Prepara o ejecuta la regresión trazable del candidato integrado (spec 065).',
    'verificar_entrega_integral.py': 'aceptación y regresión del desarrollador: Puerta integral de regresión de la entrega (065:RF-24; 086:RF-46).',
    'verify_architecture_links.py': 'gobierno del repositorio: Comprueba los enlaces públicos y locales del espacio Structurizr de la arquitectura.',
    'vnr_publico_empresa.py': 'línea de órdenes del desarrollador: Baja bajo demanda el paquete VNR-GIS vigente de UNA empresa, de lo publicado por Osinergmin (spec 112, T14).',
}

#: 009:RF-22: los JSON de nombre fijo que no lee otro fichero del conversor, y por qué. Un entregable (se descarga o se
#: entrega), un formato que lee una biblioteca o Colab, o el estado que relee el propio módulo que lo escribe.
SIN_LECTOR_DECLARADO: dict[str, str] = {
    # 118:RF-78: lo escribe y lo relee el mismo módulo (`leer_indice` de perfiles_sed.py).
    'indice.json': 'estado propio de perfiles_sed: qué piezas tiene cada SED medida, que relee leer_indice',
    'adaptador.json': 'estado del propio adaptador de NeuralForecast: lo relee al cargar el modelo guardado',
    'ajustes.json': 'evidencia del entrenamiento temporal, también del candidato rechazado (046:RF-7)',
    # 117:RF-12: lo escribe y lo relee el mismo módulo (`lista_de_calibraciones` de estudios_abiertos_api.py).
    'calibracion.json': 'estado propio de estudios_abiertos_api: el resumen de cada calibración con el motor abierto, '
                        'que relee lista_de_calibraciones para la web',
    'balance.json': 'entregable de la línea del VAD: el balance de energía de la red adaptada',
    'calculado.json': 'sustento del F-100 del periodo nuevo: F-121 y F-122 calculados sin Excel, junto al libro',
    'catalogo_colab.json': 'lo lee el cuaderno de Colab con el corpus del asistente',
    # 074:RF-34 (09-12): lo lee `redes_no_vistas` en el mismo módulo, por la constante `SELLO_NO_VISTO`.
    'sello.json': 'estado propio de madrl_puerta: el sello de cada red no vista, que relee redes_no_vistas antes de medir',
    'cfg.json': 'configuración del oráculo exportada junto a su dataset, para entrenarlo fuera',
    # 107:RF-189 (09-12): lo relee `cerrar_construccion` en el mismo módulo, por la constante `DIAGNOSTICO_REFERENCIA`.
    'referencia_diagnostico.json': 'estado propio de pfd_pit: el diagnóstico del vigente, que relee '
                                   'cerrar_construccion para comparar carga por carga',
    # 107:RF-242: lo relee `leer_analisis_base` en el mismo módulo, por la constante `ANALISIS_BASE`.
    'analisis_base.json': 'estado propio de pfd_pit: el análisis del modelo de partida, que relee leer_analisis_base',
    'red_partida.json': 'entregable del expediente del PIT: las obras ya aprobadas con su documento y el contraste con el '
                        'F-202 (107:RF-270)',
    'colab_informes.json': 'resumen del candidato del clasificador que se lleva a Colab',
    'complementos_tdr.json': 'entregable de la línea del VAD: los complementos que pide el TdR',
    'demanda_sustento.json': 'entregable del expediente del PIT: sustento de los formatos F-113, F-114 y F-116',
    'dispositivos.json': 'estado de las protecciones del proyecto: lo relee el propio módulo al guardar otra vez',
    'etapas.json': 'evidencia de las etapas del entorno del LLM local',
    'ficha.json': 'entregable de la biblioteca normativa: la ficha de cada actualización',
    'frente_pareto.json': 'evidencia de la política de obras junto a su carpeta',
    'manifiesto_local.json': 'manifiesto del corpus del asistente que queda en el equipo',
    'medicion.json': 'estado de la proyección: la medición con que se emitió, que relee la propia proyección',
    'model.safetensors.index.json': 'formato de Hugging Face: lo lee la biblioteca al cargar los pesos',
    'pide_por_anio.json': 'entregable de la línea del VAD: el cargo del PIDE año a año',
    'precios_en_barra.json': 'entregable del expediente del PIT: los precios en barra de la resolución',
    'radios_de_influencia.json': 'entregable del expediente del PIT: los radios de influencia de cada SET',
    'request.json': 'evidencia de cada importación en su carpeta de informes',
    'resultados_vad.json': 'entregable de la línea del VAD: los resultados de la empresa modelo',
    'resumen_colab.json': 'resumen de la corrida de Colab que vuelve con sus candidatos',
    'tasas_manuales.json': 'estado de la proyección: las tasas que escribió el operador, que relee la propia proyección',
    'ultimo.json': 'estado de la evolución de los clientes fijos: lo relee el propio módulo',
    'ultimo_checkpoint.json': 'puntero del último punto de control de la destilación, que relee la propia destilación',
    'vectores_meta.json': 'estado del índice del asistente: lo relee el propio índice',
}

#: Las funciones que escriben un JSON y dónde está su destino (``write_text`` y ``write_bytes`` sobre la ruta).
ESCRITORAS = {'write_json_atomic', 'publicar_duradero', '_escribir_json', '_write_json_atomic', 'escribir_json',
              'write_text', 'write_bytes'}


def _literales(texto: str) -> set[str]:
    try:
        arbol = ast.parse(texto)
    except SyntaxError:
        return set()
    return {n.value for n in ast.walk(arbol) if isinstance(n, ast.Constant) and isinstance(n.value, str)}


def _lanzadas() -> set[str]:
    """009:RF-21: las herramientas que la web lanza (su nombre, tal cual, en ``src/``: ``tools_dir() / '…'``,
    ``_script(…)``, ``guion_pf`` o la lista del arnés) y las que esas lanzan o importan."""
    lanzadas: set[str] = set()
    for p in MODULOS.values():
        lanzadas |= _literales(p.read_text(encoding='utf-8')) & set(HERRAMIENTAS)
    pendientes = list(lanzadas)
    while pendientes:
        texto = HERRAMIENTAS[pendientes.pop()].read_text(encoding='utf-8')
        nuevas = _literales(texto) & set(HERRAMIENTAS)
        for n in ast.walk(ast.parse(texto)):
            if isinstance(n, ast.Import):
                nuevas |= {a.name + '.py' for a in n.names if a.name + '.py' in HERRAMIENTAS}
            elif isinstance(n, ast.ImportFrom) and n.module and n.module + '.py' in HERRAMIENTAS:
                nuevas.add(n.module + '.py')
        for x in nuevas - lanzadas:
            lanzadas.add(x)
            pendientes.append(x)
    return lanzadas


def _cierre(inicio: set[str]) -> set[str]:
    vistos: set[str] = set()
    pendientes = list(inicio)
    while pendientes:
        m = pendientes.pop()
        if m in vistos:
            continue
        vistos.add(m)
        p = MODULOS[m]
        pendientes.extend(_resolver(_importados(p.read_text(encoding='utf-8'), m, p.name == '__init__.py')) - vistos)
    return vistos


def _de_herramienta(nombre: str) -> set[str]:
    return _resolver(_importados(HERRAMIENTAS[nombre].read_text(encoding='utf-8', errors='replace')))


def solo_desde_herramientas_no_lanzadas(lanzadas: set[str], desarrollo: dict[str, str]) -> dict[str, list[str]]:
    """009:RF-21: cada módulo de ``src/`` que solo alcanzan herramientas que la web no lanza, con las que no están
    declaradas en ``desarrollo``. Raíces: la web, la CLI, los entry-points, ``__main__``, el cuaderno y Colab, y las
    herramientas que la web lanza; nunca las demás herramientas."""
    no_lanzadas = set(HERRAMIENTAS) - lanzadas
    raices = _no_herramientas() | ({f'{PAQUETE}.presentacion.web.app'} & set(MODULOS))
    for t in lanzadas:
        raices |= _de_herramienta(t)
    alcanzables = _cierre(raices)
    sueltos: dict[str, list[str]] = {}
    for t in sorted(no_lanzadas):
        for m in _cierre(_de_herramienta(t)) - alcanzables:
            if t not in desarrollo:
                sueltos.setdefault(m, []).append(t)
    return sueltos


def _no_herramientas() -> set[str]:
    """Las raíces que no vienen de ``tools/``: el cuaderno, Colab, los entry-points y ``__main__``."""
    import tomllib

    raices: set[str] = set()
    for p in (RAIZ / 'colab').rglob('*.py') if (RAIZ / 'colab').is_dir() else ():
        raices |= _resolver(_importados(p.read_text(encoding='utf-8', errors='replace')))
    for cuaderno in (RAIZ / 'notebooks').glob('*.ipynb'):
        celdas = json.loads(cuaderno.read_text(encoding='utf-8')).get('cells', [])
        for c in celdas:
            if c.get('cell_type') == 'code':
                for linea in ''.join(c.get('source', [])).splitlines():
                    raices |= _resolver(_importados(linea.strip()))
    proyecto = tomllib.loads((RAIZ / 'pyproject.toml').read_text(encoding='utf-8'))['project']
    declarados = list(proyecto.get('scripts', {}).values())
    for grupo in proyecto.get('entry-points', {}).values():
        declarados += list(grupo.values())
    raices |= _resolver({d.split(':')[0] for d in declarados})
    raices |= {m for m in MODULOS if m.endswith('__main__')}
    return raices


def _constantes(arbol: ast.Module) -> dict[str, str]:
    return {n.targets[0].id: n.value.value for n in arbol.body
            if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name)
            and isinstance(n.value, ast.Constant) and isinstance(n.value.value, str)}


def _nombre_json(nodo: ast.AST, constantes: dict[str, str]) -> tuple[str, str | None] | None:
    """El nombre ``.json`` fijo al final de un destino ``x / 'n.json'``, ``Path('n.json')`` o una constante."""
    if isinstance(nodo, ast.BinOp) and isinstance(nodo.op, ast.Div):
        return _nombre_json(nodo.right, constantes)
    if isinstance(nodo, ast.Constant) and isinstance(nodo.value, str):
        v = nodo.value.rsplit('/', 1)[-1]
        return (v, None) if re.fullmatch(r'[\w.-]+\.json', v) else None
    if isinstance(nodo, ast.Name) and nodo.id in constantes:
        v = constantes[nodo.id].rsplit('/', 1)[-1]
        return (v, nodo.id) if re.fullmatch(r'[\w.-]+\.json', v) else None
    return None


def escrituras_json(textos: dict[Path, str]) -> list[tuple[Path, int, str, str | None]]:
    """009:RF-22: cada escritura de un JSON de nombre fijo: fichero, línea, nombre y la constante que lo nombra."""
    salida = []
    for p, texto in textos.items():
        arbol = ast.parse(texto)
        constantes = _constantes(arbol)
        for n in ast.walk(arbol):
            if not isinstance(n, ast.Call):
                continue
            f = n.func
            nombre = f.attr if isinstance(f, ast.Attribute) else getattr(f, 'id', '')
            if nombre not in ESCRITORAS:
                continue
            destino = (f.value if nombre in ('write_text', 'write_bytes') and isinstance(f, ast.Attribute)
                       else (n.args[0] if n.args else None))
            r = _nombre_json(destino, constantes) if destino is not None else None
            if r:
                salida.append((p, n.lineno, r[0], r[1]))
    return salida


def sin_lector(escrituras, lectores: dict[Path, str], declarados: dict[str, str]) -> dict[str, list[str]]:
    """009:RF-22: los JSON escritos que no nombra ningún otro fichero (ni por su nombre ni por su constante)."""
    faltan: dict[str, list[str]] = {}
    for p, linea, nombre, constante in escrituras:
        if nombre in declarados:
            continue
        leido = any(q != p and (nombre in t or (constante and re.search(rf'\b{constante}\b', t)))
                    for q, t in lectores.items())
        if not leido:
            faltan.setdefault(nombre, []).append(f'{p.relative_to(RAIZ).as_posix()}:{linea}')
    return faltan


def _lectores() -> dict[Path, str]:
    textos: dict[Path, str] = {}
    for base, sufijos in ((SRC, ('.py',)), (RAIZ / 'tools', ('.py',)), (RAIZ / 'frontend' / 'src', ('.ts', '.tsx')),
                          (RAIZ / 'colab', ('.py',)), (RAIZ / 'notebooks', ('.ipynb',))):
        for p in base.rglob('*') if base.is_dir() else ():
            if p.is_file() and p.suffix in sufijos:
                textos[p] = p.read_text(encoding='utf-8', errors='replace')
    return textos


# --- RF-20 ---------------------------------------------------------------------------------------------------------

def consumos_sin_contrato(vinculos: dict, contratos) -> list[str]:
    """009:RF-20: cada ``consume_de {modulo: X}`` del registro, con X registrado, sin su entrada ``modulo:X``."""
    por_nombre = {m.nombre: m for m in contratos}
    faltan = []
    for nombre, datos in (vinculos.get('modulos') or {}).items():
        for c in datos.get('consume_de') or ():
            x = c.get('modulo')
            if x not in por_nombre:
                continue
            if nombre not in por_nombre or not any(e.origen == f'modulo:{x}' for e in por_nombre[nombre].entradas):
                faltan.append(f'{nombre} ← {x}: {c.get("que", "")}')
    return faltan


def test_009_rf20_cada_consumo_del_registro_esta_en_el_contrato():
    """009:RF-20 — el registro de vínculos y el contrato de los módulos dicen lo mismo de quién consume de quién."""
    from convertersmartgrid.dominio.contratos_modulos import MODULOS as CONTRATOS

    vinculos = json.loads((RAIZ / 'config' / 'modulos' / 'vinculos.json').read_text(encoding='utf-8'))
    faltan = consumos_sin_contrato(vinculos, CONTRATOS)
    assert not faltan, ('Vínculos «consume de» del registro sin su entrada en el contrato del módulo: declare la '
                        'entrada `_m(…)` si el código la lee, o quite el vínculo del registro si no es real.\n  '
                        + '\n  '.join(faltan))


def test_009_rf20_el_detector_ve_un_consumo_sin_contrato():
    """009:RF-20 — un vínculo inventado sin entrada en el contrato se detecta; con su entrada, no."""
    from convertersmartgrid.dominio.contratos_modulos import Entrada, Modulo

    a = Modulo('a', 'A', ('a',), (), ())
    b = Modulo('b', 'B', ('b',), (), ())
    vinculos = {'modulos': {'a': {'consume_de': [{'modulo': 'b', 'que': 'x.json'}, {'modulo': 'fuera', 'que': 'y'}]}}}
    assert consumos_sin_contrato(vinculos, (a, b)) == ['a ← b: x.json']
    a2 = Modulo('a', 'A', ('a',), (Entrada('x.json', 'modulo:b'),), ())
    assert consumos_sin_contrato(vinculos, (a2, b)) == []


# --- RF-21 ---------------------------------------------------------------------------------------------------------

def test_009_rf21_ningun_modulo_solo_desde_una_herramienta_que_la_web_no_lanza():
    """009:RF-21 — lo que solo alcanza una herramienta de consola no lo ve el operador: la web la lanza o se declara."""
    lanzadas = _lanzadas()
    sueltos = solo_desde_herramientas_no_lanzadas(lanzadas, DESARROLLO)
    assert not sueltos, ('Módulos de src/ que solo alcanzan herramientas que la web no lanza: lance la herramienta '
                         'desde su trabajo de la web o declárela en DESARROLLO con su motivo.\n  '
                         + '\n  '.join(f'{m}: {", ".join(t)}' for m, t in sorted(sueltos.items())))


def test_009_rf21_desarrollo_es_exactamente_lo_que_la_web_no_lanza():
    """009:RF-21 — cada herramienta que la web no lanza está declarada con su motivo, y ninguna declarada sobra."""
    no_lanzadas = set(HERRAMIENTAS) - _lanzadas()
    sin_declarar = sorted(no_lanzadas - set(DESARROLLO))
    sobran = sorted(set(DESARROLLO) - no_lanzadas)
    sin_motivo = sorted(t for t, m in DESARROLLO.items() if not m.strip())
    assert not sin_declarar, ('Herramientas que la web no lanza y que no están en DESARROLLO: láncelas desde la web o '
                              'declárelas con su motivo.\n  ' + '\n  '.join(sin_declarar))
    assert not sobran, ('DESARROLLO declara herramientas que no existen o que la web ya lanza: quítelas.\n  '
                        + '\n  '.join(sobran))
    assert not sin_motivo, f'Herramientas de DESARROLLO sin motivo: {sin_motivo}'


def test_009_rf21_la_web_lanza_las_herramientas_de_sus_trabajos():
    """009:RF-21 — las tres herramientas que la auditoría del 2026-12-09 halló solo en la consola, ahora en la web."""
    lanzadas = _lanzadas()
    for herramienta in ('dataset_regulatorio.py', 'construir_dataset_pide.py', 'reproducir_informe.py'):
        assert herramienta in lanzadas, f'la web no lanza tools/{herramienta}'


# --- RF-22 ---------------------------------------------------------------------------------------------------------

def test_009_rf22_cada_json_escrito_lo_lee_otro_fichero():
    """009:RF-22 — un JSON que escribe src/ y nadie lee es trabajo que no llega a ningún flujo."""
    textos = {p: p.read_text(encoding='utf-8') for p in (SRC / PAQUETE).rglob('*.py')}
    faltan = sin_lector(escrituras_json(textos), _lectores(), SIN_LECTOR_DECLARADO)
    assert not faltan, ('JSON de nombre fijo que escribe src/ y que ningún otro fichero lee: léalo donde hace falta o '
                        'declárelo en SIN_LECTOR_DECLARADO con su motivo (entregable, formato ajeno o estado propio).\n  '
                        + '\n  '.join(f'{n}: {", ".join(v)}' for n, v in sorted(faltan.items())))


def test_009_rf22_los_declarados_se_siguen_escribiendo():
    """009:RF-22 — un JSON declarado sin lector que ya no se escribe sale de la lista."""
    textos = {p: p.read_text(encoding='utf-8') for p in (SRC / PAQUETE).rglob('*.py')}
    escritos = {n for _, _, n, _ in escrituras_json(textos)}
    assert not sorted(set(SIN_LECTOR_DECLARADO) - escritos)


def test_009_rf22_el_detector_ve_escrituras_y_lectores():
    """009:RF-22 — la constante, la ruta con ``/`` y ``write_text`` cuentan como escritura; otro fichero que nombra la
    constante o el nombre cuenta como lector; el propio escritor, no."""
    escritor = SRC / 'x_escritor.py'
    texto = ("NOMBRE = 'tabla.json'\n"
             "def f(c):\n    write_json_atomic(c / NOMBRE, {})\n    (c / 'otro.json').write_text('{}')\n"
             "    _escribir_json(c / 'tercero.json', {})\n    print(NOMBRE, 'otro.json')\n")
    escrituras = escrituras_json({escritor: texto})
    assert {(n, k) for _, _, n, k in escrituras} == {('tabla.json', 'NOMBRE'), ('otro.json', None),
                                                     ('tercero.json', None)}
    lectores = {escritor: texto, SRC / 'x_lector.py': 'from x import NOMBRE'}
    assert sorted(sin_lector(escrituras, lectores, {})) == ['otro.json', 'tercero.json']
    assert sorted(sin_lector(escrituras, lectores, {'otro.json': 'entregable'})) == ['tercero.json']

"""El contrato de cada módulo de la web: qué necesita, qué deja y dónde, con qué trabajos y qué recursos (002:RF-53).

La auditoría del Plan Maestro del 2026-12-05 encontró que ``config/modulos/vinculos.json`` solo describía seis módulos, y
que la matriz, la tabla de carriles, ``docs/ARQUITECTURA.md`` y el código se contradecían: la proyección se escribía en
``planes/proyeccion_anual/`` mientras la matriz la daba por cargada en ``fuentes/``, y el escaneo «alimentaba» un plan del
ajuste que no lo leía. Aquí se declara una vez; ``tools/generar_contratos_modulos.py`` escribe con ello
``docs/CONTRATOS_MODULOS.md`` y ``tests/test_contratos_modulos.py`` comprueba que el código no escribe nada sin declarar.

Solo datos y reglas puras, sin importar nada del producto ni leer ficheros: el gancho de git lo ejecuta aparte, desde
el índice, sin cargar FastAPI (090:RF-12).

Las rutas son relativas a la carpeta del espacio y usan ``/``:

* ``*`` es un trozo de un nombre y ``**`` cualquier número de carpetas; una ruta que acaba en ``/`` es una carpeta y
  cubre todo lo que haya debajo.
* ``<salida>/`` es la salida de la ejecución activa: ``runs/<id>/salida/`` o, sin ejecución, ``salida/``
  (``Workspace.out_dir``).
* ``<web>/`` es la carpeta común de todos los espacios (``output/web``).
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from functools import cache

SALIDA = '<salida>/'
COMUN = '<web>/'
#: Dónde puede vivir ``<salida>/``: la de la ejecución activa o la del espacio sin ejecución (``workspace.py``).
RAICES_DE_SALIDA = ('runs/*/salida/', 'salida/')
#: Los recursos que un trabajo toma en exclusiva o espera: DIgSILENT (002:RF-42), la GPU (106) y la red (110, 080).
RECURSOS = ('digsilent', 'gpu', 'red')
#: De dónde llega una entrada: la sube el operador, es una fuente de la empresa (``fuentes/<clase>/``), la deja otro
#: módulo (``modulo:<nombre>``), es común a todos los espacios o la deja el propio espacio.
ORIGENES = ('operador', 'fuentes', 'modulo', 'comun', 'espacio')


@dataclass(frozen=True)
class Entrada:
    """Lo que un módulo necesita: su ruta, su clase de fuente si es una y de dónde viene."""
    ruta: str
    origen: str = 'operador'
    clase: str | None = None
    obligatoria: bool = True
    que: str = ''


@dataclass(frozen=True)
class Salida:
    """Lo que un módulo deja: su ruta, su formato y si se entrega a la empresa o al regulador."""
    ruta: str
    formato: str
    entregable: bool = False
    que: str = ''


@dataclass(frozen=True)
class Modulo:
    """Un módulo de la web: sus tipos de trabajo (``jobs.CARRIL_DE_TIPO``), sus entradas, sus salidas y sus recursos.

    ``lanzado_por`` son tipos de otro módulo que también lo ejecutan (el largo plazo corre dentro del trabajo
    ``pide``); ``prefijos`` los tipos con sufijo variable (``aprendizaje:automatico``)."""
    nombre: str
    titulo: str
    tipos: tuple[str, ...]
    entradas: tuple[Entrada, ...]
    salidas: tuple[Salida, ...]
    recursos: tuple[str, ...] = ()
    lanzado_por: tuple[str, ...] = ()
    prefijos: tuple[str, ...] = ()


def _f(clase: str, que: str, *, obligatoria: bool = True) -> Entrada:
    """Una fuente de la empresa de la clase dada, en ``fuentes/<clase>/`` (``aplicacion/fuentes_empresa.py``)."""
    return Entrada(f'fuentes/{clase}/', 'fuentes', clase, obligatoria, que)


def _m(ruta: str, modulo: str, que: str, *, obligatoria: bool = True) -> Entrada:
    """Lo que deja otro módulo del registro."""
    return Entrada(ruta, f'modulo:{modulo}', None, obligatoria, que)


MODULOS: tuple[Modulo, ...] = (
    Modulo(
        'conversion', 'Fuente y conversión',
        ('load', 'diagnose', 'reconstruct', 'convert', 'convert_group', 'catalog', 'vnr_export_dgs', 'vnr_export_cymdist'),
        (Entrada('entradas/', 'operador', None, True, 'los TXT, una .mdb o un paquete o .bak VNR-GIS (una fuente por vez)'),
         Entrada('.subidas/', 'operador', None, False, 'subidas por partes antes de pasar a entradas/'),
         _f('perfil', 'convenciones de la empresa: CRS, SED de medición, escala', obligatoria=False),
         Entrada('catalogo_corregido.xlsx', 'operador', None, False, 'catálogo de parámetros corregido por el operador')),
        (Salida('runs/*/source_manifest.json', '.json', False, 'huellas de la fuente de la ejecución'),
         Salida('runs/*/originales/', 'carpeta', False, 'copia custodiada de la fuente'),
         Salida('runs/*/derivados/', 'carpeta', False, 'modelo canónico VNR-GIS de la ejecución'),
         Salida('derivados/', 'carpeta', False, 'red convertida del espacio (red.json, vnr/canonical.json) para los demás módulos'),
         Salida('conversiones.json', '.json', False, 'estado de la conversión por alimentador'),
         Salida('catalogo_corregido.xlsx', '.xlsx', False, 'catálogo corregido que usa la conversión'),
         Salida(SALIDA + '*.dgs', '.dgs', True, 'un DGS por alimentador o por grupo'),
         Salida(SALIDA + 'batch_manifest.json', '.json', False, 'OK o FAIL de cada alimentador del lote'),
         Salida(SALIDA + '*_geography.json', '.json', False, 'trazado GPS (010)'),
         Salida(SALIDA + '*_geography_validation.txt', '.txt', False, 'validación del trazado'),
         Salida(SALIDA + '*_validation.*', '.json/.txt', False, 'validación estricta del DGS'),
         Salida(SALIDA + '*_feeder_metadata.json', '.json', False, 'metadatos del alimentador'),
         Salida(SALIDA + '*_manifest.json', '.json', False, 'manifiesto de un grupo o red unida'),
         Salida(SALIDA + '*_preview.*', '.geojson/.html', False, 'vista previa'),
         Salida(SALIDA + 'dataset_inventory.json', '.json', False, 'inventario del dataset cargado'),
         Salida(SALIDA + 'reconstruction_report.json', '.json', False, 'informe de la reconstrucción'),
         Salida(SALIDA + 'universal_source_audit.json', '.json', False, 'auditoría del contrato universal de fuentes (034)'),
         Salida(SALIDA + 'catalogo_parametros.xlsx', '.xlsx', False, 'catálogo de parámetros exportado'),
         Salida(SALIDA + 'plantilla_datos_empresa.xlsx', '.xlsx', False, 'plantilla de datos de la empresa'),
         Salida(SALIDA + 'plantillas/', 'carpeta', False, 'plantillas de entrada'),
         Salida(SALIDA + 'cache/', 'carpeta', False, 'caché de la conversión'),
         Salida(SALIDA + '.csg-stage-*/', 'carpeta', False, 'publicación atómica en curso (regla 7 del motor)'),
         Salida(SALIDA + 'sistema/', 'carpeta', False, 'red unida por sistema (022)'),
         Salida(SALIDA + 'anio0/', 'carpeta', False, 'red del año 0'))),
    Modulo(
        'importacion', 'Importación, Caso base y sesión de DIgSILENT',
        ('powerfactory', 'system', 'pf_projects', 'pf_verificar_base', 'pf_verificar', 'pf_adoptar_fuente', 'guiones_listar',
         'guion_ejecutar', 'pfd_diagnostico', 'sesion', 'pf_borrar_copias'),
        (_m(SALIDA + '*.dgs', 'conversion', 'los DGS a importar'),
         _f('pfd', 'proyecto .pfd de DIgSILENT para adoptar o diagnosticar', obligatoria=False),
         Entrada('pfd/', 'operador', None, False, 'proyecto .pfd subido para su diagnóstico')),
        (Salida(SALIDA + '*_caso_base.*', '.json/.txt', False, 'informe del Caso base con su huella (086:RF-13)'),
         Salida(SALIDA + '*_powerfactory_acceptance.*', '.json/.txt', False, 'aceptación de la importación'),
         Salida(SALIDA + '*_preflight.json', '.json', False, 'comprobación previa a importar'),
         Salida(SALIDA + 'pf_proyectos.json', '.json', False, 'proyectos de DIgSILENT del espacio'),
         Salida(SALIDA + 'aceptaciones/', 'carpeta', False, 'informes de aceptación por invocación'),
         Salida(SALIDA + 'aceptacion_*', '.json/.log', False, 'aceptación física de una carga'),
         Salida(SALIDA + 'migracion_*', '.json', False, 'migración de un proyecto'),
         Salida('planes/verificar_*.json', '.json', False, 'plan de la verificación del Caso base'),
         Salida(SALIDA + 'verificar_*.json', '.json', False, 'informe de la verificación'),
         Salida('planes/guion*_*.json', '.json', False, 'plan de un guion ejecutado desde la web'),
         Salida(SALIDA + 'guion*_*.json', '.json', False, 'informe de un guion ejecutado desde la web'),
         Salida('planes/borrar_copias_*.json', '.json', False, 'plan del borrado de las copias de prueba (086:RF-150)'),
         Salida(SALIDA + 'borrar_copias_*.json', '.json', False, 'informe del borrado de las copias de prueba'),
         Salida('pfd/', 'carpeta', False, 'proyectos .pfd subidos'),
         Salida('workspace.json', '.json', False, 'el vínculo con el proyecto importado (campo del espacio)')),
        ('digsilent',)),
    Modulo(
        'escaneo', 'Escaneo y cambios del operador',
        ('pf_escaneo', 'pf_traslado_operador', 'pf_actualizar_red'),
        (_m('workspace.json', 'importacion', 'el proyecto importado y su vínculo'),),
        (Salida('planes/escaneo_*.json', '.json', False, 'plan del escaneo'),
         Salida(SALIDA + 'escaneo_*.json', '.json', False, 'cambios del operador hallados (028)'),
         Salida('planes/traslado_operador_*.json', '.json', False, 'plan del traslado'),
         Salida(SALIDA + 'traslado_operador_*.json', '.json', False, 'informe del traslado'),
         Salida('planes/actualizar_red_*.json', '.json', False, 'plan de la actualización de la red'),
         Salida(SALIDA + 'actualizar_red_*.json', '.json', False, 'informe de la actualización de la red')),
        ('digsilent',)),
    Modulo(
        'demanda', 'Demanda y máximas',
        ('demanda_cabecera', 'demanda_comparar_fijas', 'demanda_clientes_index', 'demanda_cabecera_index',
         'clientes_fijos_evolucion'),
        (_f('demanda', 'libros de cabecera, clientes y suministros'),
         _f('medicion', 'medición de cabecera y de las SED', obligatoria=False),
         Entrada('demanda/', 'operador', None, True, 'libros de demanda subidos por tipo (104: se reconocen solos)')),
        (Salida('demanda/', 'carpeta', False, 'libros, índices y alias de medidores'),
         Salida('clientes_fijos/', 'carpeta', False, 'evolución anual de los clientes fijos (105)'),
         Salida(SALIDA + 'demanda_medida/', 'carpeta', False, 'comparación de la demanda medida'),
         Salida(SALIDA + 'pronostico/', 'carpeta', False, 'dataset de demanda para el pronóstico'))),
    Modulo(
        'calibracion', 'Calibración y recalibración',
        ('ajuste_simular', 'ajuste_aplicar', 'ajuste_transformadores', 'recalibrar', 'recalibrar_anios'),
        (_m('demanda/', 'demanda', 'máximas y fijas en su instante'),
         _m('workspace.json', 'importacion', 'el proyecto importado'),
         _f('medicion', 'medición de cabecera', obligatoria=False)),
        (Salida('planes/ajuste_cabecera_*.json', '.json', False, 'plan del ajuste por alimentador (y sus transformadores)'),
         Salida(SALIDA + 'ajuste_cabecera_*.json', '.json', False, 'simulación y aplicación del ajuste'),
         Salida(SALIDA + 'recalibrar_resumen_*.json', '.json', False, 'resumen de lo no calibrado (081:RF-21)'),
         Salida('planes/recalibrar_anios_*.json', '.json', False, 'plan de «Recalibrar por año» (030:RF-25)'),
         Salida(SALIDA + 'recalibrar_anios_*.json', '.json', False, 'informes por año y caso de la recalibración'),
         Salida('planes/cancelar_*.flag', '.flag', False, 'aviso de cancelación al guion en curso'),
         Salida('planes/oraculo_datos_*.json', '.json', False, 'datos para el oráculo antes de calibrar (083)'),
         Salida(SALIDA + 'oraculo_datos_*.json', '.json', False, 'informe del oráculo'),
         Salida('demandas_en_bloque/', 'carpeta', False, 'demandas del bloque por proyecto'),
         Salida('transferencias_definitivas.json', '.json', False, 'SED trasladadas para siempre, por proyecto (098:RF-71)'),
         Salida('perfiles_sed/', 'carpeta', False, 'mediciones por SED, indexadas por proyecto (118:RF-78)'),
         Salida('datos_empresa/', 'carpeta', False, 'datos de la empresa por proyecto (máximas, fijas, transformadores)'),
         Salida('workspace.json', '.json', False, 'las calibraciones aplicadas por proyecto (campo del espacio)')),
        ('digsilent',)),
    Modulo(
        'proyeccion', 'Proyección de la demanda (031)',
        ('gemelo_pronostico', 'proyeccion_anual'),
        (_f('medicion', 'medición de cabecera'),
         _f('proyeccion', 'proyección cargada por el operador', obligatoria=False),
         Entrada('planes/exogenas/', 'operador', None, False, 'variables exógenas de la proyección'),
         # 009:RF-20: la proyección parte del proyecto calibrado (su año de medición es el año 0).
         _m('workspace.json', 'calibracion', 'la calibración aplicada y su año de medición', obligatoria=False)),
        (Salida('planes/exogenas/', 'carpeta', False, 'variables exógenas guardadas'),
         Salida('planes/proyeccion_anual/*/', 'carpeta', False, 'evaluacion.json, proyeccion.json y vigente.json por proyecto'),
         Salida('planes/gemelo_*.json', '.json', False, 'plan de la lectura del gemelo'),
         Salida(SALIDA + 'gemelo_*.json', '.json', False, 'lectura, tramos y escenarios del gemelo')),
        ('gpu',), ('pide',)),
    Modulo(
        'cargas_nuevas', 'Cargas nuevas y demandas por SED',
        ('cargas_simular', 'cargas_aplicar', 'cargas_deshacer', 'mapa_cargas_digsilent'),
        (_f('cargas_nuevas', 'libro de cargas nuevas de planificación'),
         _m('planes/ajuste_cabecera_*.json', 'calibracion', 'la variación calibrada')),
        (Salida('planes/cargas_pf_*.json', '.json', False, 'plan de las cargas en DIgSILENT'),
         Salida(SALIDA + 'cargas_pf_*.json', '.json', False, 'simulación, aplicación y deshacer de las cargas'),
         Salida(SALIDA + 'cargas_deshacer_*.json', '.json', False, 'lo que deshace una carga'),
         Salida('planes/ubicacion_cargas_*.json', '.json', False, 'plan de la ubicación de las cargas'),
         Salida(SALIDA + 'ubicacion_cargas_*.json', '.json', False, 'ubicación de las cargas'),
         Salida('planes/reponer_cargas_*.json', '.json', False, 'plan para reponer las cargas'),
         Salida(SALIDA + 'reponer_cargas_*.json', '.json', False, 'informe de reponer las cargas')),
        ('digsilent',)),
    Modulo(
        'obras', 'Obras y escalera de «Con proyecto»',
        ('obras_bibliotecas', 'obras_simular', 'obras_aplicar', 'obras_retirar', 'obras_escalera', 'obras_con_proyecto',
         'set_nueva_operacion', 'transferencia'),
        (_f('catalogo', 'costos de las obras (CAPEX y módulos)'),
         _f('sicodi', 'costos estándar del SICODI', obligatoria=False),
         _m('planes/cargas_pf_*.json', 'cargas_nuevas', 'las variaciones con cargas'),
         _m('planes/proyeccion_anual/*/', 'proyeccion', 'la proyección vigente', obligatoria=False)),
        (Salida('planes/obras_*.json', '.json', False, 'planes de las bibliotecas, simulación, aplicación y retiro'),
         Salida(SALIDA + 'obras_*.json', '.json', False, 'informes de las obras'),
         Salida('planes/retirar_obras_*.json', '.json', False, 'plan para retirar obras'),
         Salida(SALIDA + 'retirar_obras_*.json', '.json', False, 'informe del retiro'),
         Salida('planes/escalera_*.json', '.json', False, 'datos y evaluación de la escalera'),
         Salida(SALIDA + 'escalera_*.json', '.json', False, 'informes de la escalera'),
         Salida('cargas_apartadas.json', '.json', False, 'cargas nuevas que el operador aparta, por proyecto (042:RF-201)'),
         Salida('planes/conjunto_*.json', '.json', False, 'datos y evaluación de un conjunto de obras'),
         Salida(SALIDA + 'conjunto_*.json', '.json', False, 'informes del conjunto de obras'),
         Salida('planes/refuerzo_*.json', '.json', False, 'plan del refuerzo de la rama que recibe cargas trasladadas'),
         Salida('planes/anio_problemas_*.json', '.json', False, 'año en que aparecen los problemas'),
         Salida('planes/alimentador_nuevo_cumple_*.json', '.json', False, 'si un alimentador nuevo resuelve la zona (042)'),
         Salida(SALIDA + 'alimentador_nuevo_cumple_*.json', '.json', False, 'informe del alimentador nuevo'),
         Salida('planes/oraculo_previo_*.json', '.json', False, 'déficit de la carga con el oráculo antes de la obra'),
         Salida(SALIDA + 'oraculo_previo_*.json', '.json', False, 'informe del oráculo previo'),
         Salida('planes/oraculo_expreso_*.json', '.json', False, 'grafo de la zona para medir la troncal nueva con el oráculo'),
         Salida(SALIDA + 'oraculo_expreso_*.json', '.json', False, 'informe del grafo de la troncal nueva'),
         Salida(SALIDA + 'refuerzo_*.json', '.json', False, 'informe del refuerzo de la rama trasladada'),
         Salida(SALIDA + 'anio_problemas_*.json', '.json', False, 'informe del año de los problemas'),
         Salida('planes/set_nueva_*.json', '.json', False, 'datos y operación de una SET nueva'),
         Salida(SALIDA + 'set_nueva_*.json', '.json', False, 'informe de la SET nueva'),
         Salida('planes/transferencia*_*.json', '.json', False, 'plan de una transferencia de carga'),
         Salida(SALIDA + 'transferencia*_*.json', '.json', False, 'informe de la transferencia'),
         Salida('planes/vecinos_*.json', '.json', False, 'alimentadores vecinos para transferir'),
         Salida(SALIDA + 'vecinos_*.json', '.json', False, 'informe de los vecinos'),
         Salida('planes/trafo_set_*.json', '.json', False, 'transformadores de SET'),
         Salida(SALIDA + 'trafo_set_*.json', '.json', False, 'informe de los transformadores de SET'),
         Salida(SALIDA + 'alternativas_escalera.json', '.json', False, 'alternativas de la escalera'),
         Salida(SALIDA + 'valle_de_obras.json', '.json', False, 'comprobación de las obras en valle'),
         Salida(SALIDA + 'corto_plazo.json', '.json', False, 'obras de corto plazo'),
         Salida('workspace.json', '.json', False, 'las obras aplicadas por proyecto (campo del espacio)')),
        ('digsilent',)),
    Modulo(
        'estudios', 'Estudios eléctricos',
        ('estudios', 'estudio', 'protecciones_ajustes', 'protecciones_capacidades', 'protecciones_fallas',
         'datos_confiabilidad', 'entradas_estudios', 'estudio_abierto',   # 117: los estudios en el motor abierto
         'calibracion_abierta'),                       # 117:RF-12: y, sin DIgSILENT, su calibración a la máxima
        (_m('planes/obras_*.json', 'obras', 'las obras aplicadas'),
         _f('interrupciones', 'histórico de interrupciones para la confiabilidad', obligatoria=False)),
        (Salida('planes/estudios_*.json', '.json', False, 'plan de los estudios'),
         Salida('planes/estudio_*.json', '.json', False, 'plan de un estudio por caso'),
         Salida(SALIDA + 'estudio*_*', '.json/.csv', False, 'resultados y violaciones de los estudios'),
         Salida('planes/casos_*.json', '.json', False, 'casos de estudio'),
         Salida(SALIDA + 'casos_*.json', '.json', False, 'informe de los casos'),
         Salida('planes/protecciones_*.json', '.json', False, 'plan de las protecciones'),
         Salida(SALIDA + 'protecciones_*.json', '.json', False, 'informe de las protecciones'),
         Salida(SALIDA + 'protecciones/', 'carpeta', False, 'ajustes de las protecciones'),
         Salida('planes/datos_confiabilidad_*.json', '.json', False, 'plan de la confiabilidad'),
         Salida(SALIDA + 'datos_confiabilidad_*.json', '.json', False, 'datos de la confiabilidad (012)'),
         Salida('estudios/', 'carpeta', False, 'estudios del motor abierto y su comparación con DIgSILENT (117)'),
         Salida('calibraciones_abiertas/', 'carpeta', False,
                'calibraciones con el motor abierto, sin DIgSILENT: informes y redes de sus casos (117:RF-12)')),
        ('digsilent',)),
    Modulo(
        'informes', 'Informes de estudio',
        ('informe_estudio', 'informe_documentos', 'informe_trafo_cargas', 'informe_trafo'),
        (_m(SALIDA + 'estudio*_*', 'estudios', 'lo que guardó la corrida de los estudios'),
         _f('perfil', 'libro y plantilla del perfil (066)', obligatoria=False)),
        (Salida(SALIDA + 'informe_estudio_*', '.docx/.pdf/.xlsx/.json', True, 'informe de estudio con su libro Excel'),
         Salida(SALIDA + 'informe_trafo*', '.docx/.json', True, 'informe de transformadores'),
         Salida(SALIDA + 'imagenes_informe/', 'carpeta', False, 'imágenes de los informes'),
         Salida('informes/', 'carpeta', True, 'informes archivados del espacio'),
         Salida(SALIDA + 'reproduccion_*/', 'carpeta', False, 'informe reproducido con lo que guardó su corrida (017:RF-160)')),
        ('digsilent',)),
    Modulo(
        'corto_plazo', 'Factibilidad de suministro de una carga nueva',
        ('informe_factibilidad',),
        (_f('cargas_nuevas', 'la carga nueva analizada'),
         _f('demanda', 'demanda medida del alimentador'),
         _f('catalogo', 'costos de las obras'),
         Entrada('entradas/', 'operador', None, False, 'PDF del solicitante')),
        (Salida(SALIDA + 'informe_factibilidad_*', '.docx/.pdf/.xlsx/.json', True, 'informe de factibilidad con su libro'),
         Salida(SALIDA + 'factibilidad_*', '.docx/.pdf', True, 'documento de factibilidad')),
        ('digsilent',)),
    Modulo(
        'pide', 'PIDE (plan de inversiones en distribución)',
        ('pide', 'pide_encadenado', 'pide_demanda'),
        (_f('demanda', 'análisis del mercado'), _f('proyeccion', 'proyección de la demanda (F01)'),
         _f('interrupciones', 'F06'), _f('catalogo', 'costos de las obras'),
         _f('pide', 'PIDE vigente de la empresa', obligatoria=False),
         _m('planes/proyeccion_anual/*/', 'proyeccion', 'la proyección evaluada'),
         # 009:RF-20: el PIDE parte de la obra de corto plazo y del plan de largo plazo (vinculos.json).
         _m(SALIDA + 'corto_plazo.json', 'obras', 'la obra de corto plazo y el año en que vuelve a fallar', obligatoria=False),
         _m(SALIDA + 'pide*_*', 'largo_plazo', 'el plan de largo plazo (F01 a F07)', obligatoria=False)),
        (Salida('planes/pide_fuentes/', 'carpeta', False, 'fuentes del PIDE de una corrida'),
         Salida('planes/pide*_*.json', '.json', False, 'plan del PIDE y del PIDE anual'),
         Salida(SALIDA + 'pide*_*', '.json/.xlsx', True, 'F01 a F15 del PIDE'),
         Salida('planes/proyeccion_anual/*/', 'carpeta', False, 'vigente.json de la proyección que fija el PIDE')),
        ('digsilent',)),
    Modulo(
        'largo_plazo', 'Plan de largo plazo',
        (),
        (_f('demanda', 'análisis del mercado'), _f('proyeccion', 'proyección de la demanda'),
         _f('interrupciones', 'calidad del suministro'), _f('catalogo', 'costos de las obras'),
         _m('planes/pide*_*.json', 'pide', 'el plan del PIDE con el horizonte del largo plazo (4 a 20 años)')),
        (Salida(SALIDA + 'pide*_*', '.xlsx', True, 'F01 a F07 del plan de largo plazo'),),
        ('digsilent',), ('pide',)),
    Modulo(
        'pit', 'PIT (plan de inversiones en transmisión, 107)',
        ('pit_diagnostico', 'pit_expediente', 'pit_pfd', 'pit_f100'),
        (_f('perfil', 'área de demanda'), _f('proyeccion', 'demanda a 30 años del área'),
         _f('demanda', 'potencia desde la energía (F-103)'), _f('cargas_nuevas', 'usuarios libres (F-113 a F-118)'),
         _f('sicodi', 'costos estándar'), _f('red_area', 'red del área'),
         _f('alternativas', 'alternativas del PIT', obligatoria=False), _f('pit', 'PIT vigente', obligatoria=False),
         _f('f100_anterior', 'F-100 del periodo del .pfd base, que dice qué carga lleva cada barra (107:RF-242)',
            obligatoria=False),
         _f('red_partida', 'obras ya aprobadas con su documento (107:RF-266)', obligatoria=False),
         _f('f200', 'potencia instalada de cada SET (F-202)', obligatoria=False),
         # El F-100 del periodo nuevo se construye sobre el vigente, con las exógenas y las ventas de sus hojas.
         _f('f100', 'F-100 vigente, plantilla del periodo nuevo', obligatoria=False),
         _f('exogenas', 'variables exógenas (F-104)', obligatoria=False),
         _f('ventas', 'ventas por año (F-105)', obligatoria=False),
         # 107:RF-229: los libros mensuales de clientes importantes del año base llenan el F-113.
         _f('clientes', 'clientes importantes del año base (F-113)', obligatoria=False),
         Entrada('entradas_pit/', 'operador', None, False, 'libro de la red y proyección subidos para el PIT')),
        (Salida('entradas_pit/', 'carpeta', False, 'entradas del PIT subidas desde la web'),
         Salida('derivados/pit_f100/', 'carpeta', False, 'F-100 del periodo nuevo, su estado por hoja y lo calculado'),
         Salida('expedientes_pit/', 'carpeta', True, 'F-001 a F-201, diagnóstico, alternativas y programa por área y '
                'periodo, con su estudio en DIgSILENT')),
        ('digsilent',)),
    Modulo(
        'vad', 'VAD (estudio de costos de la empresa modelo, 108)',
        ('vad_empresa_modelo', 'vad_informe_definitivo'),
        (_f('perfil', 'sector típico'), _f('sicodi', 'costos estándar'), _f('medicion', 'máxima demanda'),
         _f('interrupciones', 'calidad (6.11)'), _f('vad_caso', 'caso del VAD'), _f('tdr', 'términos de referencia'),
         _f('vad', 'VAD vigente', obligatoria=False),
         _m(SALIDA + 'vnr/', 'vnr', 'la anualidad del VNR', obligatoria=False),
         # 108:RF-148: sin el PIDE en el estudio, las obras por año de la última corrida del PIDE.
         _m('planes/pide*_*.json', 'pide', 'las obras por año de la última corrida del PIDE (pide_vad_v2)',
            obligatoria=False)),
        (Salida('vad/', 'carpeta', True, 'estudio.json, Anexo 2 .xlsx e informe .docx por estudio'),)),
    Modulo(
        'vnr', 'VNR (Guía 232-2017) y publicaciones oficiales',
        ('vnr_estudio', 'vnr_publications', 'vnr_download'),
        (_m('derivados/', 'conversion', 'la red VNR-GIS convertida'),
         _f('perfil', 'sector típico'), _f('sicodi', 'costos estándar CEIE'), _f('medicion', 'máxima demanda por SED'),
         _f('otro', 'franja corrosiva, inventario anterior y costos INE', obligatoria=False),
         Entrada('entradas/_vnr_downloads/', 'operador', None, False, 'paquetes descargados de la distribuidora')),
        (Salida(SALIDA + 'vnr/', 'carpeta', True, 'resultado_vnr.json, formatos A1 a D1, mapas .geojson y altas y bajas'),
         Salida('entradas/_vnr_downloads/', 'carpeta', False, 'descargas con su SHA'),
         Salida(COMUN + '_vnr_catalog/', 'carpeta', False, 'catálogo común de publicaciones'),
         Salida(COMUN + '_vnr_uploads/', 'carpeta', False, 'subidas comunes de paquetes VNR-GIS')),
        ('red',)),
    Modulo(
        'gemelo', 'Gemelo digital y oráculo (024, 045)',
        ('gemelo_aprender', 'gemelo_temporal', 'gemelo_entrenar', 'gemelo_evaluar', 'gemelo_deriva'),
        (Entrada(COMUN + '_digital_twin/', 'comun', None, False, 'modelos y datasets del gemelo'),
         # 009:RF-20: simula sobre el proyecto calibrado y toma las obras de la escalera como familia de escenarios.
         _m('workspace.json', 'calibracion', 'el proyecto calibrado', obligatoria=False),
         _m('workspace.json', 'obras', 'las obras de la escalera de los alimentadores', obligatoria=False)),
        (Salida(COMUN + '_digital_twin/', 'carpeta', False, 'modelos, datasets y evaluaciones'),
         Salida(SALIDA + 'gemelo_entrenamiento_*.json', '.json', False, 'informe del entrenamiento')),
        ('digsilent', 'gpu')),
    Modulo(
        'agentes', 'Agentes MADRL en sombra (114)',
        ('agente_sombra',),
        (_m('planes/escalera_*.json', 'obras', 'la escalera de las obras'),
         _m('planes/proyeccion_anual/*/', 'proyeccion', 'la proyección', obligatoria=False)),
        (Salida(COMUN + '_agente_masac/', 'carpeta', False, 'episodios y decisiones en sombra'),)),
    Modulo(
        'asistente', 'Asistente y RAG (026, 070)',
        ('asistente', 'asistente_interpretar', 'asistente_indice', 'asistente_revision', 'agente_proyecto',
         'asistente_control'),
        (Entrada(COMUN + '_asistente/', 'comun', None, True, 'índice, modelos y órdenes'),),
        (Salida(COMUN + '_asistente/', 'carpeta', False, 'planes, recibos, índice y órdenes'),
         Salida(SALIDA + 'agente_proyecto.json', '.json', False, 'estado del agente del proyecto'),
         Salida(SALIDA + 'observacion/', 'carpeta', False, 'operaciones observadas (061)'),
         Salida('asistente_trazas/', 'carpeta', False, 'la traza de cada orden del asistente (043:RF-18)')),
        ('gpu',)),
    Modulo(
        'aprendizaje', 'Aprendizaje continuo y Colab (050, 113)',
        ('asistente_entrenar', 'asistente_mejora', 'colab_preparar', 'dataset_regulatorio', 'pide_dataset'),
        (_m(COMUN + '_asistente/', 'asistente', 'órdenes y datasets'),
         # 027:RF-83: el expediente del PIDE que registra la empresa es el origen del dataset del PIDE.
         _f('pide', 'PIDE vigente de la empresa (origen del dataset del PIDE)', obligatoria=False),
         _m(COMUN + '_agente_masac/', 'agentes', 'episodios', obligatoria=False)),
        (Salida(COMUN + '_asistente/', 'carpeta', False, 'aprendizaje/, candidatos y evaluacion.json'),
         Salida(SALIDA + 'benchmarks/', 'carpeta', False, 'benchmarks reproducibles (112)')),
        ('gpu',), (), ('aprendizaje:',)),
    Modulo(
        'correo', 'Envío de informes por correo (110)',
        ('correo_envio',),
        (_m('informes/', 'informes', 'el informe que se envía'),),
        (Salida('envios/', 'carpeta', False, 'recibos de cada envío con el SHA de sus adjuntos'),),
        ('red',)),
    Modulo(
        'nube', 'Fuentes y expedientes en la nube (109)',
        ('nube_importar', 'nube_versiones', 'nube_traer', 'nube_publicar', 'nube_compartir'),
        (_m('informes/', 'informes', 'el expediente que se publica', obligatoria=False),),
        (Salida('nube/', 'carpeta', False, 'vínculos y versiones de lo traído o publicado'),
         Salida('entradas/', 'carpeta', False, 'lo traído de la nube a las entradas')),
        ('red',)),
    Modulo(
        'plano', 'Plano de la red y su estudio',
        ('plano_estudiar',),
        (_m('derivados/', 'conversion', 'la red convertida'),),
        (Salida('planes/plano_pf_*.json', '.json', False, 'plan del estudio del plano'),
         Salida(SALIDA + 'plano_pf_*.json', '.json', False, 'resultados en el trazo')),
        ('digsilent',)),
    Modulo(
        'datos', 'Copias y descargas',
        ('copia_datos', 'archive', 'download'),
        (_m(SALIDA + '*.dgs', 'conversion', 'los DGS que se empaquetan para descargar'),),
        (Salida('tmp/', 'carpeta', False, 'zips de descarga temporales; la copia de los datos va a la carpeta que '
                'elige el operador, fuera de los espacios (086:RF-85)'),)),
)

#: Lo que escribe el propio espacio y la web, no un módulo: el estado del espacio, el diario de trabajos y la retención.
RUTAS_DEL_ESPACIO: tuple[Salida, ...] = (
    Salida('workspace.json*', '.json', False, 'estado del espacio y su copia (workspace.py)'),
    Salida('workspace.v2.json', '.json', False, 'estado del espacio en su versión 2'),
    Salida('conversiones.json*', '.json', False, 'copia del estado de la conversión'),
    Salida('entradas/_auto/', 'carpeta', False, 'entradas preparadas solas'),
    Salida('fuentes/fuentes.json', '.json', False, 'índice de las fuentes de la empresa (fuentes_empresa.py)'),
    # Sin «/» final: declaran la carpeta, no lo que hay dentro, que es de cada módulo (si no, la comprobación de
    # 002:RF-56 daría por declarado cualquier plan nuevo).
    Salida('planes', 'carpeta', False, 'carpeta de los planes (Workspace.plans_dir); cada plan es de su módulo'),
    Salida('runs', 'carpeta', False, 'carpeta de las ejecuciones; lo de dentro es de cada módulo'),
    Salida('runs/*/salida', 'carpeta', False, 'salida de una ejecución (Workspace.out_dir); lo de dentro es de cada módulo'),
    Salida('salida', 'carpeta', False, 'salida sin ejecución activa (Workspace.out_dir); lo de dentro es de cada módulo'),
    Salida('tmp/', 'carpeta', False, 'temporales que limpia la retención (062)'),
    Salida(COMUN + '_trabajos/', 'carpeta', False, 'diario durable de los trabajos (jobs.py)'),
    Salida(COMUN + '_mantenimiento/', 'carpeta', False, 'estado de la retención diaria (062)'),
    Salida(COMUN + 'vinculos_pf.json', '.json', False, 'vínculo de proyectos de DIgSILENT entre espacios (018)'),
)


@dataclass(frozen=True)
class Capacidad:
    """Un cálculo que comparten varios módulos, con su único punto de entrada (118:RF-22, RF-24).

    ``entrada`` es ``paquete.modulo:nombre``. ``directo`` son los módulos que la llaman y el fichero donde lo hacen;
    ``por``, los que la reciben a través del trabajo de otro módulo; ``no_aplica``, los que no hacen ese cálculo y por qué.
    Los seis módulos de planeamiento (``PLANEAMIENTO``) están siempre en uno de los tres."""
    nombre: str
    que: str
    entrada: str
    directo: tuple[tuple[str, str], ...]
    por: tuple[tuple[str, str], ...] = ()
    no_aplica: tuple[tuple[str, str], ...] = ()


#: 118:RF-24 (usuario, 2026-12-15: «este motor lo usan todos los módulos: corto plazo, PIDE, largo plazo, PIT, VAD, VNR»).
PLANEAMIENTO = ('obras', 'pide', 'largo_plazo', 'pit', 'vad', 'vnr')
_WEB = 'presentacion/web/services.py'
_DE_LA_ESCALERA = (('pide', 'obras'), ('largo_plazo', 'pide'), ('vad', 'pide'))
_PIT_RED = 'la red de transmisión del área es mallada y se calcula con el motor del PIT (adaptadores/pit/motores.py)'
_PIT_DEMANDA = 'su demanda es la del F-100 del área'
_VNR = 'valora lo que existe con el SICODI: no calcula flujo, demanda ni obras'

CAPACIDADES: tuple[Capacidad, ...] = (
    Capacidad('oraculo', 'el flujo de la red y su veredicto de norma sin DIgSILENT',
              'convertersmartgrid.adaptadores.optimizacion_oraculo:Oraculo',
              (('obras', _WEB),), _DE_LA_ESCALERA, (('pit', _PIT_RED), ('vnr', _VNR))),
    Capacidad('sorteos', 'los sorteos de la demanda, juzgados como los juzga DIgSILENT',
              'convertersmartgrid.adaptadores.optimizacion_oraculo:sorteos_como_digsilent',
              (('obras', 'adaptadores/optimizacion_oraculo.py'),), _DE_LA_ESCALERA,
              (('pit', 'su diagnóstico es determinista, con la máxima y el N-1 de cada año'), ('vnr', _VNR))),
    Capacidad('diagnostico', 'qué incumple un alimentador y qué obra lo corrige',
              'convertersmartgrid.dominio.diagnostico_obras:diagnosticar',
              (('obras', _WEB),), _DE_LA_ESCALERA,
              (('pit', 'diagnostica el área con el N-1 y la norma de transmisión (adaptadores/pit/diagnostico.py)'),
               ('vnr', _VNR))),
    Capacidad('busqueda_global', 'la búsqueda de combinaciones de obras con el oráculo',
              'convertersmartgrid.aplicacion.busqueda_global_obras:buscar',
              (('obras', _WEB),), _DE_LA_ESCALERA, (('pit', _PIT_RED), ('vnr', _VNR))),
    Capacidad('optimizador_evolutivo', 'el algoritmo genético de varios objetivos',
              'convertersmartgrid.adaptadores.digital_twin.evolutivo:nsga2',
              (('obras', 'adaptadores/optimizacion_oraculo.py'),), _DE_LA_ESCALERA,
              (('pit', 'compara las alternativas de cada problema una por una'), ('vnr', _VNR))),
    Capacidad('eleccion', 'la elección de la obra entre las que cumplen',
              'convertersmartgrid.aplicacion.escalera_optima:elegir',
              (('obras', _WEB), ('pit', 'adaptadores/pit/escalera.py')), _DE_LA_ESCALERA, (('vnr', _VNR),)),
    Capacidad('calibracion_abierta', 'la calibración de las demandas sin DIgSILENT',
              'convertersmartgrid.adaptadores.motores_estudio.calibracion:calibrar',
              (('calibracion', 'presentacion/web/estudios_abiertos_api.py'),),
              (('obras', 'calibracion'), ('pide', 'calibracion'), ('largo_plazo', 'pide'), ('vad', 'calibracion')),
              (('pit', _PIT_DEMANDA), ('vnr', _VNR))),
    Capacidad('pronostico', 'la demanda de cada año del estudio',
              'convertersmartgrid.adaptadores.proyeccion_anual:pronosticar_estudio',
              (('proyeccion', _WEB), ('obras', _WEB), ('pide', _WEB)), (('largo_plazo', 'pide'), ('vad', 'pide')),
              (('pit', _PIT_DEMANDA), ('vnr', _VNR))),
    Capacidad('crecimiento', 'la tasa de cada alimentador existente, con su origen y su banda',
              'convertersmartgrid.aplicacion.crecimiento_existente:crecimiento_del_existente',
              (('obras', _WEB), ('pide', _WEB)), (('largo_plazo', 'pide'), ('vad', 'pide')),
              (('pit', _PIT_DEMANDA), ('vnr', _VNR))),
    Capacidad('tiempo_por_etapa', 'cuánto tarda cada etapa de un trabajo y cuál pasa de su presupuesto',
              'convertersmartgrid.aplicacion.tiempos_etapa:Cronometro',
              tuple((m, 'presentacion/web/jobs.py') for m in PLANEAMIENTO)),
)


def modulo(nombre: str) -> Modulo:
    """El módulo del registro por su nombre."""
    for m in MODULOS:
        if m.nombre == nombre:
            return m
    raise KeyError(f'«{nombre}» no es un módulo de dominio/contratos_modulos.py')


def rutas_concretas(patron: str) -> tuple[str, ...]:
    """El patrón con ``<salida>/`` desplegado en sus dos raíces."""
    if patron.startswith(SALIDA):
        return tuple(r + patron[len(SALIDA):] for r in RAICES_DE_SALIDA)
    return (patron,)


@cache
def _trozo(patron: str) -> re.Pattern:
    return re.compile(''.join('[^/]*' if c == '*' else re.escape(c) for c in patron) + r'\Z')


def _coinciden(patron: list[str], ruta: list[str]) -> bool:
    """Trozo a trozo; ``**`` es cualquier número de carpetas."""
    if not patron:
        return not ruta
    if patron[0] == '**':
        return any(_coinciden(patron[1:], ruta[i:]) for i in range(len(ruta) + 1))
    return bool(ruta) and bool(_trozo(patron[0]).match(ruta[0])) and _coinciden(patron[1:], ruta[1:])


def ruta_cubierta(ruta: str, patron: str, *, como_carpeta: bool = False) -> bool:
    """La ruta concreta está declarada por el patrón: es ese fichero, está dentro de esa carpeta o, con
    ``como_carpeta``, es una carpeta por la que pasa el patrón (``planes/proyeccion_anual`` lo cubre
    ``planes/proyeccion_anual/*/``)."""
    trozos = [t for t in ruta.strip('/').split('/') if t]
    for concreto in rutas_concretas(patron):
        carpeta = concreto.endswith('/')
        p = [t for t in concreto.strip('/').split('/') if t]
        if _coinciden(p, trozos):
            return True
        if carpeta and len(trozos) > len(p) and _coinciden(p, trozos[:len(p)]):
            return True
        if como_carpeta and len(trozos) < len(p) and '**' not in p[:len(trozos)] and _coinciden(p[:len(trozos)], trozos):
            return True
    return False


def modulos_de_ruta(ruta: str, *, como_carpeta: bool = False, modulos: tuple[Modulo, ...] = MODULOS,
                    del_espacio: tuple[Salida, ...] = RUTAS_DEL_ESPACIO) -> list[str]:
    """Quién declara la ruta: los módulos que la escriben y ``espacio`` si es del propio espacio.

    Escribe un módulo sus salidas y, al subirlas o registrarlas, sus entradas del operador y de las fuentes; una
    entrada que viene de otro módulo no la declara (es la salida de aquel): si contara, una entrada amplia como
    ``<salida>/`` daría por declarado cualquier fichero nuevo."""
    quienes = [m.nombre for m in modulos
               if any(ruta_cubierta(ruta, x.ruta, como_carpeta=como_carpeta)
                      for x in (*(e for e in m.entradas if not e.origen.startswith('modulo:')), *m.salidas))]
    if any(ruta_cubierta(ruta, s.ruta, como_carpeta=como_carpeta) for s in del_espacio):
        quienes.append('espacio')
    return quienes

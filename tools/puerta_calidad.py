"""Puerta de calidad del repositorio (spec 102): ningún commit ni subida con la suite en rojo.

El 2026-11-08 dos commits entraron en ``main`` con tres pruebas en rojo porque nada corría la suite: no había CI y los
ganchos solo regeneraban el catálogo de la arquitectura. Esta herramienta la corren los ganchos y GitHub Actions.

Uso:
    python tools/puerta_calidad.py --commit      # gancho pre-commit: gobierno y las pruebas del commit
    python tools/puerta_calidad.py --push        # gancho pre-push: suite completa, sin fallidas ni omitidas
    python tools/puerta_calidad.py --ci          # GitHub Actions: suite sintética
    python tools/puerta_calidad.py --arbol       # suite entera del árbol del índice; deja su veredicto (102:RF-11)
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from collections.abc import Iterable, Mapping
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
# 106:RF-11: la puerta importa el código del árbol que juzga. Con el .venv del árbol principal, su paquete instalado
# apunta al src del principal: en un worktree, la puerta de la 106 (2026-11-12) importó trabajadores_ml del principal y
# cayó con ImportError; peor aún, podía juzgar la rama con funciones de otro árbol.
if str(RAIZ / 'src') not in sys.path:
    sys.path.insert(0, str(RAIZ / 'src'))

#: Las pruebas de gobierno: inventario, trazabilidad y estado de las specs, auditoría de raíz (102:RF-1).
#: 106:RF-13: ficheros que cambian en casi todos los commits y que ya juzgan las pruebas de GOBIERNO (la trazabilidad,
#: el inventario y la arquitectura). Por su nombre elegirían una docena de pruebas del asistente que solo los citan
#: como texto de su corpus (medido el 2026-11-13: de 8 a 27 pruebas en bd4cc7d2 y de 41 a 53 en c83a1aab).
NOMBRADOS_POR_EL_GOBIERNO = frozenset({'README.md', 'ARQUITECTURA_CATALOGO.md', 'CODIGO_FUENTE.md', 'CLAUDE.md',
                                       'spec.md', 'plan.md', 'tasks.md'})

GOBIERNO = ('tests/test_inventario.py', 'tests/test_trazabilidad_specs.py', 'tests/test_auditoria_raiz.py',
            'tests/test_trazabilidad_candidato.py',
            # 102:RF-21: los procedimientos citan líneas de src/; un cambio en services.py las movió y solo lo vio
            # GitHub Actions (2026-11-11), porque ninguna prueba del commit los leía.
            'tests/test_procedimientos.py',
            # 106:RF-13: las entradas de docs/regresiones citan pruebas que deben existir (081:RF-47). 2026-11-13: la
            # edición ccb81aa8 quitó cuatro que citaba una entrada y ninguna puerta lo vio, porque el commit no tocaba
            # docs/regresiones ni nada que nombrara test_regresiones.
            'tests/test_regresiones.py',
            # 106:RF-13: lo que mira el árbol entero (capas y ciclos, 002:RF-2/3; ningún nombre anterior, 058) tampoco lo elige
            # el commit que lo rompe. 2026-11-14: cad225d0 dejó un ciclo indice -> evaluacion_rag -> embeddings -> indice y una
            # ruta con el nombre anterior en CLAUDE.md, y 38dc1581 otro ciclo y módulos sin capa; ninguna de sus puertas lo vio.
            'tests/test_capas.py', 'tests/test_dominio_numeros_medidos.py', 'tests/test_nombre_converter_smart_grid.py',
            # 102:RF-35: el 2026-11-25 la CI falló en seis pruebas que ningún commit elegía por sus ficheros porque miran
            # el árbol entero: textos de src/ y tools/ sin citas, el C4 al día con las specs, las fuentes de lo sellado y
            # las fugas hacia los conjuntos sellados (unos 50 s en total).
            'tests/test_textos_sin_requisitos.py', 'tests/test_arquitectura_c4_al_dia.py',
            'tests/test_preguntas_entregables.py', 'tests/test_asistente_corpus_ampliado.py',
            # 102:RF-35: lee todos los guiones de tools/ en busca de entrenamientos sin el turno de la GPU. 2026-12-31: el
            # de un guion nuevo solo lo vio la CI, a la hora y tres cuartos; aquí son 11 s.
            'tests/test_training_coordinator.py')

#: Las variables de datos reales de la suite completa (CLAUDE.md, «Pruebas»): sin una, la suite omite pruebas.
#: 102:RF-23: la puerta pasa solo las de esta lista; ``CSG_PF_PYTHON_39`` (spec 103) estaba en el fichero local y no
#: aquí, y la suite de la T31 de la 086 (2026-11-12) habría omitido las dos pruebas del Python 3.9.
VARIABLES = ('CSG_RED', 'CSG_LOADS', 'CSG_EQUIPMENT', 'CSG_MDB', 'CSG_EQUIPMENT_MDB', 'CSG_DEMANDA_DIR',
             'CSG_VNR_BAK', 'CSG_SOLICITUD_PDF', 'CSG_SOLICITUD_DIR', 'CSG_EVIDENCIA_NATIVA', 'CSG_MCP_PYTHON',
             'CSG_PF_PYTHON_39', 'CSG_ASISTENTE_REAL', 'CSG_CATALOGO_PROYECTO',
             'CSG_SICODI', 'CSG_INTERRUPCIONES', 'CSG_TERMINOS_PROHIBIDOS', 'CSG_RED_SISTEMA',
             'CSG_CONCORDANCIA_OBRAS', 'CSG_ANTECEDENTES', 'CSG_FUENTES_NORMATIVAS', 'CSG_PIT_F100',
             'CSG_VNR_PARAM_BAK', 'CSG_PIT_AD08_DIR', 'CSG_EXPEDIENTES_PIDE',
             # El F-100 de una modificación publicada, con otro año base que el vigente: el F-106 que el conversor
             # reproduce sobre su F-105.
             'CSG_PIT_F100_MOD', 'CSG_PFD_DIAGNOSTICO',
             # El diagnóstico del .pfd de esa modificación, con la barra de cada carga (107 T109).
             'CSG_PIT_PFD_DIAG')

#: 102:RF-57 (usuario, 2026-12-06: «Sí, commit ya»): las omitidas que la puerta del commit no cuenta, cada una con su
#: excepción fechada y la condición que la retira. La concordancia de la 082:RF-18 tenía evidencia real, pero no
#: suficiente: 19 variantes medidas desde el arreglo del oráculo (087:RF-74), todas de acuerdo, y un Wilson de 0,95 pide
#: unas 73. La subida a main no la tolera: allí sigue sin omitidas (RF-18).
OMITIDAS_CON_EXCEPCION = {
    'tests.test_concordancia_oraculo::test_082_rf18_concordancia_con_la_evidencia_real':
        'excepción del 2026-12-06 hasta que la 082:RF-18 pase con las variantes medidas de la 082 T13',
}

#: 106:RF-13: lo que cambia lo que ven todas las pruebas: con uno de estos, la puerta del commit corre la suite entera.
DE_TODA_LA_SUITE = ('tests/conftest.py', 'pyproject.toml')

#: PUERTA-CAPAS (c3 vía 82, 15-11): un pyproject.toml que SOLO cambia las capas (registrar un módulo en
#: [tool.convertersmartgrid.capas.modulos]) no toca lo que ven las pruebas; corre lo elegido por los ficheros, las de
#: gobierno y estas, las estructurales de la pre-puerta del integrador (la lista fija de su prepuerta y los ficheros de
#: las pruebas que tumbaron puertas el 15-11). Se toman solo las que existen en el repositorio.
ESTRUCTURALES_DE_CAPAS = (
    'tests/test_capas.py', 'tests/test_arquitectura_generada.py', 'tests/test_interactive_architecture.py',
    'tests/test_inventario.py', 'tests/test_json_atomico.py', 'tests/test_instalacion_programa.py',
    'tests/test_entrega_universal.py', 'tests/test_trazabilidad_specs.py', 'tests/test_contrato_api.py',
    'tests/test_pf_servidor.py', 'tests/test_pf_arnes_sin_atajos.py', 'tests/test_flexibility_and_scale.py',
    'tests/test_asistente_textos_del_plan.py', 'tests/test_pit_registro.py', 'tests/test_vad_costos.py',
    'tests/test_vad_tablas_resultados.py')


def _tabla_de_capas(datos: dict) -> tuple[dict, object]:
    """El pyproject sin la tabla de capas, y la tabla de capas (con sus subtablas)."""
    import copy

    resto = copy.deepcopy(datos)
    propia = resto.get('tool', {}).get('convertersmartgrid', {})
    capas = propia.pop('capas', None) if isinstance(propia, dict) else None
    return resto, capas


def pyproject_cambia_solo_capas(raiz: Path = RAIZ) -> bool:
    """True si pyproject.toml del índice difiere del de HEAD SOLO en [tool.convertersmartgrid.capas*]. Ante cualquier
    duda (sin git, sin HEAD, TOML ilegible, ningún cambio o un cambio fuera de las capas) es False: la suite entera."""
    import tomllib

    def version(ref: str) -> dict:
        salida = subprocess.run(['git', 'show', f'{ref}pyproject.toml'], cwd=raiz, capture_output=True, check=True)
        return tomllib.loads(salida.stdout.decode('utf-8'))

    try:
        antes, despues = version('HEAD:'), version(':')
    except (OSError, subprocess.CalledProcessError, UnicodeDecodeError, tomllib.TOMLDecodeError):
        return False
    resto_antes, capas_antes = _tabla_de_capas(antes)
    resto_despues, capas_despues = _tabla_de_capas(despues)
    return resto_antes == resto_despues and capas_antes != capas_despues


#: 077:RF-76: lo que cambia el servidor MCP. Un commit con uno de estos corre su prueba real con su intérprete y no la
#: tolera omitida: hasta el 2026-11-14 la puerta del commit corría sin ``CSG_MCP_PYTHON`` y la omitía callada.
DEL_MCP = ('tools/mcp_conversor.py', 'requirements-mcp.txt', 'tests/test_mcp_conversor.py', 'docs/MCP_CONVERSOR.md',
           'src/convertersmartgrid/aplicacion/asistente/lectura_proyecto.py')
#: 077:RF-76: las pruebas del servidor MCP real. Sin ellas aprobadas, la suite de ``main``, la que precede a la etiqueta, no
#: se da por buena, aunque nadie las elija o se omitan.
MCP_REAL = ('tests.test_mcp_conversor::test_servidor_real_por_stdio',
            'tests.test_mcp_conversor::test_servidor_real_y_sus_datos_locales')
#: 077:RF-76: el intérprete propio del MCP, si no se indica otro (docs/MCP_CONVERSOR.md).
VENV_MCP = ('.venv_mcp/Scripts/python.exe', '.venv_mcp/bin/python')

#: 106:RF-15: cuántas de las más lentas guarda el resultado, y el umbral de ``faulthandler_timeout`` de pyproject.toml.
LENTAS_GUARDADAS = 30
UMBRAL_PRUEBA_LENTA_S = 1800.0

#: El fichero local de las variables, fuera de git (102:RF-6, RF-15).
FICHERO_VARIABLES = Path('config') / 'suite_completa.json'

#: 102:RF-11 (aclaración del 2026-11-15, PUERTA-ESPECULATIVA): el veredicto de un ÁRBOL (``git write-tree``), que deja
#: ``--arbol`` en ``.git/puerta_calidad/arbol_<árbol>.json``, vale como mucho estas horas. La suite entera tarda ~80 min
#: y el integrador monta y comete el mismo grupo en pocas horas; pasado el tope, los datos, SQL Server o el controlador
#: de la GPU pueden ser otros y se repite. Se cambia con :data:`VARIABLE_HORAS_VEREDICTO`.
HORAS_VEREDICTO_ARBOL = 12.0
VARIABLE_HORAS_VEREDICTO = 'CSG_PUERTA_HORAS_VEREDICTO'
#: La forma del veredicto de árbol: otra forma no se interpreta, se repite la suite.
FORMATO_VEREDICTO_ARBOL = 1
#: 102:RF-49 a RF-55 (orden del usuario del 05-12, 17:55: «adaptable y flexible»): la forma del veredicto de un árbol
#: CON FALLIDAS, y cuántas diferencias se encadenan desde una suite entera antes de volver a correrla.
FORMATO_VEREDICTO_FALLIDAS = 1
MAX_DIFERENCIAS_ENCADENADAS = 3
#: 102:RF-51: lo que, cambiado entre el árbol que cayó y el del arreglo, ven todas las pruebas: la diferencia no basta.
#: Por nombre de fichero (en cualquier carpeta) y por prefijo (requirements.txt, requirements-mcp.txt…).
DE_LA_SUITE_POR_NOMBRE = ('conftest.py', 'pytest.ini', 'setup.cfg', 'tox.ini')
DE_LA_SUITE_POR_PREFIJO = ('requirements',)
#: 102:RF-11 v2 (condición de 0d, 2026-11-15): las únicas ramas en las que el gancho del commit reutiliza un veredicto
#: de árbol: la rama de trabajo y la del integrador (wt_integra comete en ella y la funde por avance rápido en la de
#: trabajo). En main, en cualquier otra rama o sin rama, nunca: «main exige la completa»; y la subida a main
#: (:func:`puerta_push`) no consulta los veredictos de árbol.
RAMAS_CON_VEREDICTO_DE_ARBOL = ('trabajo/puerta-por-ramas', 'trabajo/integra-capas-suite')

#: 102:RF-5 (aclaración del 2026-11-15, PUERTA-XDIST): la suite entera de la puerta, repartida en N procesos de CPU.
#: Memoria de un proceso de pytest de la suite. PROVISIONAL mientras :data:`MEDIDA_T20` sea ``None``: en los ensayos de
#: la 106:RF-16 del 2026-11-14 con -n 2 y sin datos reales, el mayor pico de un trabajador fue 2,74 GiB (y 5,97 GiB el
#: árbol entero). La T20 lo fija con el pico medido de la suite entera (``tools/comparar_suite_repartida.py --fijar``).
#: Se cambia con VARIABLE_GIB_POR_PROCESO.
GIB_POR_PROCESO = 3.0
VARIABLE_GIB_POR_PROCESO = 'CSG_PUERTA_GIB_POR_PROCESO'
#: Lo que se deja libre al equipo: las reglas de recursos piden ≥ 2 GiB libres al lanzar (y 0d, ≥ 1,5 GiB en el pico).
RESERVA_GIB = 2.0
#: Tope de procesos. UNO mientras :data:`MEDIDA_T20` sea ``None`` (auditoría de c2, 2026-11-16: sin medida, hay pruebas
#: que caían con -n 2): todas las puertas corren la suite en una sola sesión, como antes. La T20 de la spec 102 compara
#: la suite entera con -n 1, 2 y 3 sobre el mismo árbol y, solo si da «iguales», ``comparar_suite_repartida.py --fijar``
#: escribe aquí el N medido, su GIB_POR_PROCESO y su medida. Para ensayar 2 o 3 procesos, VARIABLE_PROCESOS; la memoria
#: y las CPU lo siguen limitando.
PROCESOS_MAXIMOS = 1
#: 102 T20: la medida con la que se fijaron PROCESOS_MAXIMOS y GIB_POR_PROCESO (el árbol, las N comparadas, los picos y
#: el informe), o ``None`` si aún no se midió. Lo escribe ``tools/comparar_suite_repartida.py --fijar``; una prueba
#: comprueba que el tope y la memoria por proceso son los de esta medida (lección A7: ningún cambio sin su medida).
MEDIDA_T20 = None
VARIABLE_PROCESOS = 'CSG_PUERTA_PROCESOS'
#: Las tres partes de la suite repartida (marcas de tests/conftest.py, ``EN_SERIE``, y la ``gpu`` de 106:RF-6): «serie»,
#: una sesión sola con lo que no admite paralelo, a la vez que «reparto», con xdist; después, «a_solas», sin nada más.
#: Las tres juntas son la suite entera: toda prueba cae en una y solo una.
SELECCION_SERIE = '(gpu or serie) and not a_solas'
SELECCION_REPARTO = 'not gpu and not serie and not a_solas'
SELECCION_A_SOLAS = 'a_solas'
#: Código de pytest sin pruebas que elegir: en una parte de la suite repartida no es un fallo (el junit lo confirma).
_SIN_PRUEBAS = 5

#: 102:RF-44: las sesiones de la puerta del COMMIT. «sin_gpu» y «gpu» corren a la vez; «a_solas», después y sin nada más.
#: Hasta el 05-12 el commit corría sus ficheros en UNA sesión: con un solo fichero de GPU, esa sesión pedía el turno de
#: la máquina y las demás puertas esperaban en serie aunque la CPU y la memoria daban para todas.
SESION_SIN_GPU = 'sin_gpu'
SESION_GPU = 'gpu'
SESION_A_SOLAS = 'a_solas'
#: 102:RF-47: caídas nativas de Windows vistas el 05-12 con seis puertas a la vez: pytest muere sin dejar su junit.
CAIDAS_NATIVAS = {0xC00000FD: 'desbordamiento de pila', 0xC0000005: 'violación de acceso',
                  0xC0000409: 'rotura del búfer de pila'}


def _codigo(rc: int | None) -> str:
    """El código de salida legible: los de Windows en hexadecimal (3221225477 → 0xC0000005, violación de acceso)."""
    if rc is None:
        return 'desconocido'
    if rc < 0 or rc > 0xFFFF:
        sin_signo = rc & 0xFFFFFFFF
        nombre = CAIDAS_NATIVAS.get(sin_signo)
        return f'0x{sin_signo:08X}' + (f', {nombre}' if nombre else '')
    return str(rc)


def marcas_del_conftest(raiz: Path = RAIZ) -> tuple[tuple[str, ...], dict[str, str]] | None:
    """102:RF-44: ``SEÑALES_GPU`` (106:RF-6) y ``EN_SERIE`` (fichero → recurso) de ``tests/conftest.py``, leídos con ``ast``
    sin importarlo (el conftest crea carpetas y cambia el entorno al importarse). Una sola fuente: la puerta reparte con
    las mismas reglas con las que el conftest marca. ``None`` si no se pueden leer."""
    import ast

    try:
        arbol = ast.parse((raiz / 'tests' / 'conftest.py').read_text(encoding='utf-8'))
    except (OSError, SyntaxError, ValueError):
        return None
    valores = {}
    for nodo in arbol.body:
        if isinstance(nodo, ast.Assign) and len(nodo.targets) == 1 and isinstance(nodo.targets[0], ast.Name):
            nombre, valor = nodo.targets[0].id, nodo.value
        elif isinstance(nodo, ast.AnnAssign) and isinstance(nodo.target, ast.Name) and nodo.value is not None:
            nombre, valor = nodo.target.id, nodo.value
        else:
            continue
        if nombre in ('SEÑALES_GPU', 'EN_SERIE'):
            try:
                valores[nombre] = ast.literal_eval(valor)
            except ValueError:
                return None
    try:
        senales = tuple(str(s).lower() for s in valores['SEÑALES_GPU'])
        en_serie = {str(f): str(fila[0]) for f, fila in valores['EN_SERIE'].items()}
    except (KeyError, TypeError, AttributeError, IndexError):
        return None
    return (senales, en_serie) if senales else None


def sesiones_del_commit(pruebas: Iterable[str], raiz: Path = RAIZ) -> list[list[tuple[str, list[str]]]] | None:
    """102:RF-44: los ficheros de prueba del commit por tandas de sesiones (las de una tanda corren a la vez):
    ``[[('sin_gpu', …), ('gpu', …)], [('a_solas', …)]]``, sin las sesiones vacías.

    Por fichero, como marca el conftest (la marca ``gpu`` y la ``serie`` son de todo el módulo): «a_solas» los de
    ``EN_SERIE`` con ese recurso; «gpu» los que nombran una de ``SEÑALES_GPU``, y con ellos los de «serie», que así no
    corren a la vez que otro del mismo recurso (test_vnr_sqlserver es de GPU y de SQL Server) y van antes que los de GPU
    (106:RF-22), sin el turno; «sin_gpu», el resto. ``None`` si no hay marcas que leer: una sola sesión, como antes."""
    marcas = marcas_del_conftest(raiz)
    if marcas is None:
        return None
    senales, en_serie = marcas
    sin_gpu, gpu, serie, a_solas = [], [], [], []
    for prueba in pruebas:
        fichero = prueba.split('::', 1)[0]       # 102:RF-50: una fallida va con las marcas de su fichero
        recurso = en_serie.get(Path(fichero).name)
        try:
            texto = (raiz / fichero).read_text(encoding='utf-8').lower()
        except OSError:
            texto = ''
        if recurso == 'a_solas':
            a_solas.append(prueba)
        elif any(s in texto for s in senales):
            gpu.append(prueba)
        elif recurso:
            serie.append(prueba)
        else:
            sin_gpu.append(prueba)
    if gpu:
        gpu = serie + gpu
    else:
        sin_gpu += serie
    primera = [(s, f) for s, f in ((SESION_SIN_GPU, sin_gpu), (SESION_GPU, gpu)) if f]
    return [t for t in (primera, [(SESION_A_SOLAS, a_solas)] if a_solas else []) if t]


def _hay_xdist() -> bool:
    import importlib.util

    return importlib.util.find_spec('xdist') is not None


def _memoria_libre_gib() -> float | None:
    try:
        import psutil
    except ImportError:
        return None
    return psutil.virtual_memory().available / 2**30


def procesos_de_la_suite(entorno: Mapping[str, str] | None = None) -> tuple[int, str]:
    """102:RF-5 (PUERTA-XDIST): cuántos procesos usa la suite entera, y por qué. Sale de la memoria libre medida al
    arrancar, menos :data:`RESERVA_GIB`, entre :data:`GIB_POR_PROCESO`, con el tope de procesos y el de CPU. Sin
    pytest-xdist, sin psutil o con poca memoria: 1, la suite en una sola sesión, como siempre."""
    entorno = os.environ if entorno is None else entorno
    if not _hay_xdist():
        return 1, 'pytest-xdist no está instalado: la suite entera en una sola sesión (N=1)'
    libre = _memoria_libre_gib()
    if libre is None:
        return 1, 'sin psutil no se mide la memoria libre: la suite entera en una sola sesión (N=1)'
    try:
        por_proceso = float(entorno.get(VARIABLE_GIB_POR_PROCESO) or GIB_POR_PROCESO)
        tope = int(entorno.get(VARIABLE_PROCESOS) or PROCESOS_MAXIMOS)
    except ValueError:
        return 1, f'{VARIABLE_GIB_POR_PROCESO} o {VARIABLE_PROCESOS} no es un número: una sola sesión (N=1)'
    cpus = os.cpu_count() or 1
    por_memoria = int((libre - RESERVA_GIB) // por_proceso) if por_proceso > 0 else 1
    n = max(1, min(tope, por_memoria, cpus))
    return n, (f'{libre:.1f} GiB libres, {por_proceso:g} GiB por proceso y {RESERVA_GIB:g} GiB de reserva, tope {tope} '
               f'y {cpus} CPU: N={n}')
#: El lock de las dependencias del núcleo; su sha256 va en la firma del entorno del veredicto.
LOCK_DE_DEPENDENCIAS = 'requirements-nucleo.lock'

_CERO = '0' * 40


class PuertaError(Exception):
    """La puerta no puede juzgar: falta una variable, una ruta o el resultado de pytest."""


def pruebas_del_commit(ficheros: Iterable[str], raiz: Path = RAIZ) -> list[str]:
    """Las pruebas que corre el commit (102:RF-1, RF-2, RF-4), sin repetir y en orden estable.

    Las de gobierno siempre; además, los ficheros de prueba del commit y las pruebas que nombran un módulo de ``src/``
    o una herramienta de ``tools/`` del commit.
    """
    ficheros = [f.replace('\\', '/') for f in ficheros]
    # Sin carpeta de pruebas (el repositorio de las pruebas de los ganchos, 102:RF-16) no hay suite que correr.
    if any(f in DE_TODA_LA_SUITE for f in ficheros) and (raiz / 'tests').is_dir():
        # PUERTA-CAPAS: si lo único común que cambia es la tabla de capas de pyproject, no hace falta la suite.
        if 'tests/conftest.py' not in ficheros and pyproject_cambia_solo_capas(raiz):
            propias = pruebas_del_commit([f for f in ficheros if f != 'pyproject.toml'], raiz)
            extra = [e for e in ESTRUCTURALES_DE_CAPAS if (raiz / e).is_file()]
            return list(dict.fromkeys(propias + extra))
        # 106:RF-13: el conftest de la 106 cambió lo que ven todas las pruebas y la puerta corrió solo 16 ficheros.
        return ['tests']
    elegidas = [g for g in GOBIERNO if (raiz / g).is_file()]
    nombres = set()
    ficheros_nombrados: set[str] = set()
    for f in ficheros:
        ruta = Path(f)
        if f.startswith('tests/') and ruta.name.startswith('test_') and ruta.suffix == '.py' and (raiz / f).is_file():
            elegidas.append(f)
        elif f.startswith(('src/', 'tools/')) and ruta.suffix == '.py' and ruta.stem != '__init__':
            nombres.add(ruta.stem)
        elif f.startswith('tests/') and ruta.suffix == '.py' and ruta.parent.as_posix() == 'tests':
            # 106:RF-13: un ayudante de pruebas (apoyo, fake_pf…) elige las pruebas que lo nombran.
            nombres.add(ruta.stem)
        elif ruta.suffix != '.py' and ruta.name not in NOMBRADOS_POR_EL_GOBIERNO:
            # 106:RF-13: un fichero que no es un módulo de Python (el .iss del instalador, un .json, un .ts…) elige las
            # pruebas que nombran su fichero. 2026-11-13: un commit cambió el .iss y su puerta no eligió
            # test_instalador_qa, que lo lee; la regresión entró y la rama quedó en rojo.
            ficheros_nombrados.add(ruta.name)
    partes = [r'\b' + re.escape(n) + r'\b' for n in sorted(nombres)]
    partes += [r'(?<![\w.-])' + re.escape(n) + r'(?![\w-])' for n in sorted(ficheros_nombrados)]
    if partes:
        patron = re.compile('|'.join(partes))
        for prueba in sorted((raiz / 'tests').glob('test_*.py')):
            try:
                if patron.search(prueba.read_text(encoding='utf-8', errors='replace')):
                    elegidas.append(prueba.relative_to(raiz).as_posix())
            except OSError:
                continue
    return list(dict.fromkeys(elegidas))


def variables_de_la_suite(raiz: Path = RAIZ, entorno: Mapping[str, str] | None = None) -> dict[str, str]:
    """Las variables de datos reales del fichero local y del entorno, con cada ruta comprobada (102:RF-6, RF-7).

    Lo que diga el entorno vale sobre el fichero. Falta una o su ruta no existe: :class:`PuertaError` con su nombre.
    """
    entorno = os.environ if entorno is None else entorno
    fichero = fichero_de_variables(raiz)
    leidas: dict[str, str] = {}
    if fichero.is_file():
        try:
            datos = json.loads(fichero.read_text(encoding='utf-8'))
        except ValueError as exc:
            raise PuertaError(f'{FICHERO_VARIABLES} no es JSON válido: {exc}') from exc
        leidas.update({k: str(v) for k, v in (datos.get('variables') or {}).items()})
    leidas.update({k: entorno[k] for k in VARIABLES if entorno.get(k)})
    faltan = [k for k in VARIABLES if not leidas.get(k)]
    if faltan:
        raise PuertaError(f"Faltan variables de datos reales: {', '.join(faltan)}. Póngalas en {FICHERO_VARIABLES} "
                          f'(ejemplo en config/suite_completa.example.json) o en el entorno.')
    sin_ruta = [f'{k}={leidas[k]}' for k in VARIABLES if not Path(leidas[k]).exists()]
    if sin_ruta:
        raise PuertaError('Rutas que no existen: ' + '; '.join(sin_ruta))
    return {k: leidas[k] for k in VARIABLES}


def veredicto(junit: Path, exigidas: Iterable[str] = ()) -> dict:
    """Fallidas y omitidas del XML de JUnit de pytest, cada una con su motivo (102:RF-8, RF-9).

    077:RF-76: ``exigidas`` son pruebas que tienen que haber corrido y pasado (o cada caso de su parametrización); las
    que no, van a ``exigidas_sin_correr``.
    """
    try:
        arbol = ET.parse(junit)
    except (OSError, ET.ParseError) as exc:
        raise PuertaError(f'pytest no dejó su resultado ({junit.name}): {exc}') from exc
    fallidas, omitidas, total, tiempos = [], [], 0, []
    aprobadas: dict[str, bool] = {}
    for caso in arbol.iter('testcase'):
        total += 1
        nombre = f"{caso.get('classname', '')}::{caso.get('name', '')}"
        base = nombre.split('[', 1)[0]
        aprobadas[base] = aprobadas.get(base, True) and not any(caso.find(e) is not None
                                                                 for e in ('failure', 'error', 'skipped'))
        try:
            tiempos.append((float(caso.get('time') or 0), nombre))
        except ValueError:
            pass
        for etiqueta, lista in (('failure', fallidas), ('error', fallidas), ('skipped', omitidas)):
            nodo = caso.find(etiqueta)
            if nodo is not None:
                motivo = (nodo.get('message') or (nodo.text or '')).strip().splitlines()
                lista.append({'prueba': nombre, 'motivo': motivo[0][:300] if motivo else ''})
                break
    # 106:RF-15: las más lentas quedan en el resultado guardado; el junit se borra con su temporal y la suite de
    # 10a80812 (2026-11-12) se quedó sin tiempos que mirar.
    tiempos.sort(key=lambda x: (-x[0], x[1]))
    lentas = [{'prueba': p, 'segundos': round(s, 1)} for s, p in tiempos[:LENTAS_GUARDADAS]]
    return {'total': total, 'fallidas': fallidas, 'omitidas': omitidas, 'lentas': lentas,
            'mas_de_umbral': [x for x in lentas if x['segundos'] > UMBRAL_PRUEBA_LENTA_S],
            'exigidas_sin_correr': [e for e in exigidas if not aprobadas.get(e)]}


def _git(*args: str, raiz: Path = RAIZ) -> str:
    return subprocess.run(['git', *args], cwd=raiz, capture_output=True, text=True, encoding='utf-8',
                          errors='replace', check=True).stdout


def fichero_de_variables(raiz: Path) -> Path:
    """102:RF-56: el fichero local de variables del árbol o, en un worktree sin el suyo, el del árbol principal.

    El 2026-12-06 la puerta del commit de un worktree omitió dos pruebas (``CSG_ANTECEDENTES`` y ``CSG_RED_SISTEMA``)
    con los datos reales en el equipo: el fichero, fuera de git, solo estaba en el árbol principal.
    """
    propio = raiz / FICHERO_VARIABLES
    if propio.is_file():
        return propio
    try:
        comun = Path(_git('rev-parse', '--git-common-dir', raiz=raiz).strip())
    except (OSError, subprocess.CalledProcessError):
        return propio
    principal = (comun if comun.is_absolute() else raiz / comun).resolve().parent / FICHERO_VARIABLES
    return principal if principal.is_file() else propio


def _carpeta_resultados(raiz: Path) -> Path:
    comun = Path(_git('rev-parse', '--git-common-dir', raiz=raiz).strip())
    return (comun if comun.is_absolute() else raiz / comun) / 'puerta_calidad'


def arbol_limpio(raiz: Path = RAIZ) -> bool:
    """Sin cambios en lo versionado ni ficheros nuevos de código, pruebas o specs: lo probado es la revisión."""
    for linea in _git('status', '--porcelain', raiz=raiz).splitlines():
        ruta = linea[3:].strip().strip('"')
        if not linea.startswith('??') or ruta.startswith(('src/', 'tools/', 'tests/', 'specs/', 'config/')):
            return False
    return True


def resultado_guardado(revision: str, raiz: Path = RAIZ) -> dict | None:
    """El resultado aprobado de una revisión (102:RF-11), o ``None``."""
    ruta = _carpeta_resultados(raiz) / f'{revision}.json'
    try:
        datos = json.loads(ruta.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    return datos if datos.get('aprobada') else None


def guardar_resultado(revision: str, juicio: dict, raiz: Path = RAIZ) -> Path:
    """El resultado de la suite completa con la revisión que se probó (102:RF-10)."""
    carpeta = _carpeta_resultados(raiz)
    carpeta.mkdir(parents=True, exist_ok=True)
    ruta = carpeta / f'{revision}.json'
    datos = {'revision': revision, 'fecha': datetime.now().isoformat(timespec='seconds'),
             'aprobada': not juicio['fallidas'] and not juicio['omitidas'] and not juicio.get('exigidas_sin_correr'),
             **juicio}
    ruta.write_text(json.dumps(datos, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    return ruta


# ----------------------------------------------------------------- 102:RF-11: el veredicto de un árbol (especulativa)

def _sha256(ruta: Path) -> str:
    h = hashlib.sha256()
    with Path(ruta).open('rb') as f:
        for bloque in iter(lambda: f.read(1 << 20), b''):
            h.update(bloque)
    return h.hexdigest()


def _variables_del_fichero(raiz: Path) -> dict[str, str]:
    """Todas las variables del fichero local (las de la puerta y las que añade la máquina, como las de los carriles), con
    el entorno por encima; ``{}`` si no hay fichero o no se lee."""
    try:
        datos = json.loads(fichero_de_variables(raiz).read_text(encoding='utf-8'))
        leidas = {k: str(v) for k, v in (datos.get('variables') or {}).items() if v not in (None, '')}
    except (OSError, ValueError, AttributeError):
        return {}
    return {k: os.environ.get(k) or v for k, v in leidas.items()}


def _entorno_de_pytest(entorno: Mapping[str, str]) -> dict[str, str]:
    """El entorno que recibe pytest: el del proceso sin las ``GIT_*`` del gancho (102:RF-19) y, encima, ``entorno``."""
    return {**{k: v for k, v in os.environ.items() if not k.startswith('GIT_')}, **entorno}


def variables_de_la_firma(raiz: Path, entorno_pytest: Mapping[str, str]) -> dict[str, str]:
    """Las variables de datos reales que ve la suite: las de la puerta (:data:`VARIABLES`) y las del fichero local, con
    el valor que les llega a pytest. Un veredicto solo vale con exactamente las mismas, nombre y valor."""
    nombres = set(VARIABLES) | set(_variables_del_fichero(raiz))
    return {k: str(entorno_pytest[k]) for k in sorted(nombres) if entorno_pytest.get(k)}


def entorno_de_la_firma(raiz: Path) -> dict[str, str]:
    """La versión del entorno: el Python, el sha256 del lock de dependencias y el de los paquetes instalados (nombre y
    versión), que es lo que de verdad importa la suite."""
    from importlib import metadata

    lock = raiz / LOCK_DE_DEPENDENCIAS
    paquetes = sorted({f"{(d.metadata.get('Name') or '').lower()}=={d.version}" for d in metadata.distributions()})
    return {'python': f'{platform.python_implementation()} {platform.python_version()}',
            'lock': _sha256(lock) if lock.is_file() else '',
            'paquetes': hashlib.sha256('\n'.join(paquetes).encode('utf-8')).hexdigest()}


def firma_de_la_puerta() -> str:
    """El sha256 de esta herramienta, la que juzga: otra versión de la puerta no reutiliza el veredicto."""
    return _sha256(Path(__file__))


def arbol_del_indice(raiz: Path = RAIZ) -> str:
    """El árbol que se cometería (``git write-tree``). En el gancho, git pone GIT_INDEX_FILE: es el índice del commit."""
    return _git('write-tree', raiz=raiz).strip()


def rama_actual(raiz: Path = RAIZ) -> str:
    """La rama de HEAD (la que recibe el commit), o '' sin rama (HEAD separado) o si git no responde."""
    try:
        return _git('symbolic-ref', '--short', '-q', 'HEAD', raiz=raiz).strip()
    except (OSError, subprocess.CalledProcessError):
        return ''


def ruta_veredicto_de_arbol(arbol: str, raiz: Path = RAIZ) -> Path:
    return _carpeta_resultados(raiz) / f'arbol_{arbol}.json'


def indice_igual_al_disco(raiz: Path = RAIZ) -> bool:
    """Lo del disco es el índice: nada sin preparar en lo versionado ni ficheros nuevos de código, pruebas o specs."""
    for linea in _git('status', '--porcelain', raiz=raiz).splitlines():
        ruta = linea[3:].strip().strip('"')
        if linea.startswith('??'):
            if ruta.startswith(('src/', 'tools/', 'tests/', 'specs/', 'config/')):
                return False
        elif linea[1:2] != ' ':
            return False
    return True


def _edad_horas(fecha: str, ahora: datetime | None) -> float:
    momento = datetime.fromisoformat(fecha)
    if momento.tzinfo is None:
        momento = momento.astimezone()
    return ((ahora or datetime.now().astimezone()) - momento).total_seconds() / 3600


def veredicto_de_arbol(arbol: str, raiz: Path = RAIZ, entorno_pytest: Mapping[str, str] | None = None,
                       ahora: datetime | None = None) -> tuple[dict | None, str]:
    """102:RF-11: el veredicto del árbol si vale para ESTE gancho, o ``(None, motivo)``. Ante cualquier duda, no vale.

    Vale solo si: es de este árbol y de esta forma; lo dio esta misma puerta (sha256); con las mismas variables, nombre
    y valor; con el mismo Python, lock y paquetes; aprobado, sin fallidas ni omitidas; con fecha y dentro del tope de
    horas; y cada junit existe, cuadra con su sha256 y, releído, da el mismo total sin fallidas ni omitidas.
    """
    ruta = ruta_veredicto_de_arbol(arbol, raiz)
    try:
        datos = json.loads(ruta.read_text(encoding='utf-8'))
    except FileNotFoundError:
        return None, 'no hay veredicto de este árbol'
    except (OSError, ValueError) as exc:
        return None, f'veredicto ilegible: {exc}'
    try:
        if not isinstance(datos, dict) or datos.get('formato') != FORMATO_VEREDICTO_ARBOL:
            return None, 'otra forma de veredicto'
        if datos.get('arbol') != arbol:
            return None, f"es de otro árbol ({str(datos.get('arbol'))[:8]})"
        if datos.get('puerta') != firma_de_la_puerta():
            return None, 'lo dio otra versión de tools/puerta_calidad.py'
        esperadas = variables_de_la_firma(raiz, os.environ if entorno_pytest is None else entorno_pytest)
        guardadas = datos.get('variables') or {}
        faltan = [k for k in VARIABLES if not guardadas.get(k)]
        if faltan:
            return None, f"la suite corrió sin {', '.join(faltan)}"
        if guardadas != esperadas:
            distintas = sorted(k for k in set(guardadas) | set(esperadas) if guardadas.get(k) != esperadas.get(k))
            return None, f"otras variables: {', '.join(distintas)}"
        entorno = entorno_de_la_firma(raiz)
        if datos.get('entorno') != entorno:
            distintas = sorted(k for k in entorno if (datos.get('entorno') or {}).get(k) != entorno[k])
            return None, f"otro entorno: {', '.join(distintas) or 'forma'}"
        if datos.get('aprobada') is not True or datos.get('fallidas') or datos.get('omitidas'):
            return None, (f"la suite no aprobó: {len(datos.get('fallidas') or [])} fallidas, "
                          f"{len(datos.get('omitidas') or [])} omitidas")
        tope = float(os.environ.get(VARIABLE_HORAS_VEREDICTO) or HORAS_VEREDICTO_ARBOL)
        edad = _edad_horas(datos['fecha'], ahora)
        if not 0 <= edad <= tope:
            return None, f'veredicto de hace {edad:.1f} h, fuera de 0 a {tope:g} h'
        carpeta, total = _carpeta_resultados(raiz), 0
        junits = datos.get('junits') or []
        if not junits:
            return None, 'sin junit'
        for j in junits:
            nombre = str(j['fichero'])
            if Path(nombre).name != nombre:
                return None, f'junit fuera de la carpeta: {nombre}'
            junit = carpeta / nombre
            if not junit.is_file() or _sha256(junit) != j['sha256']:
                return None, f'el junit {nombre} no cuadra con su sha256'
            relectura = veredicto(junit)
            if relectura['fallidas'] or relectura['omitidas']:
                return None, f'el junit {nombre} trae fallidas u omitidas'
            total += relectura['total']
        if total != datos.get('total') or not total:
            return None, f"el junit da {total} pruebas y el veredicto {datos.get('total')}"
    except (KeyError, TypeError, ValueError, AttributeError, OSError, PuertaError) as exc:
        return None, f'veredicto mal formado: {type(exc).__name__}: {exc}'
    return datos, ''


def _veredicto_del_indice(raiz: Path) -> tuple[str, dict | None, str]:
    """El árbol del índice y su veredicto válido para el gancho (102:RF-11), o el motivo por el que no vale."""
    try:
        arbol = arbol_del_indice(raiz)
    except (OSError, subprocess.CalledProcessError) as exc:
        return '', None, f'sin árbol del índice: {exc}'
    datos, motivo = veredicto_de_arbol(arbol, raiz, _entorno_de_pytest({}))
    return arbol, datos, motivo


def puerta_arbol(raiz: Path = RAIZ) -> int:
    """102:RF-11 (PUERTA-ESPECULATIVA): la suite entera sobre el árbol del índice, con los datos reales, y su veredicto en
    ``.git/puerta_calidad/arbol_<árbol>.json``, firmado. Se corre fuera de wt_integra, en un worktree con el mismo montaje;
    el gancho del commit con ese mismo árbol lo reutiliza y no repite la suite."""
    if not indice_igual_al_disco(raiz):
        print('Veredicto del árbol: el disco no es el índice (cambios sin preparar o ficheros nuevos de código, pruebas '
              'o specs); la suite probaría otra cosa que el árbol. Prepare el montaje entero con git add.')
        return 1
    arbol = arbol_del_indice(raiz)
    try:
        entorno = {**_variables_del_fichero(raiz), **variables_de_la_suite(raiz)}
    except PuertaError as exc:
        print(f'Veredicto del árbol: {exc}')
        return 1
    previo, _motivo = veredicto_de_arbol(arbol, raiz, _entorno_de_pytest(entorno))
    if previo:
        print(f'Veredicto del árbol: {arbol[:8]} ya tiene un veredicto válido ({ruta_veredicto_de_arbol(arbol, raiz)}).')
        return 0
    carpeta = _carpeta_resultados(raiz)
    carpeta.mkdir(parents=True, exist_ok=True)
    print(f'Veredicto del árbol: suite entera de {arbol} con los datos reales.')
    juicio = _pytest([], entorno, raiz, conservar=carpeta / f'arbol_{arbol}', procesos=_procesos_de_la_suite_entera())
    if arbol_del_indice(raiz) != arbol or not indice_igual_al_disco(raiz):
        print(f'Veredicto del árbol: el árbol cambió durante la suite; no se deja veredicto de {arbol[:8]}.')
        return 1
    ruta = ruta_veredicto_de_arbol(arbol, raiz)
    datos = {'formato': FORMATO_VEREDICTO_ARBOL, 'arbol': arbol,
             'fecha': datetime.now().astimezone().isoformat(timespec='seconds'),
             'puerta': firma_de_la_puerta(), 'variables': variables_de_la_firma(raiz, _entorno_de_pytest(entorno)),
             'entorno': entorno_de_la_firma(raiz),
             'aprobada': not juicio['fallidas'] and not juicio['omitidas'], **juicio}
    from convertersmartgrid.dominio import util

    util.write_json_atomic(ruta, datos)              # 001:RF-5: la escritura atómica única, después de los junit
    aprobada = _informar(juicio, omitidas_cuentan=True)
    print(f'Veredicto del árbol {arbol[:8]}: {"aprobado" if aprobada else "NO aprobado"} ({ruta}).')
    return 0 if aprobada else 1


# ------------------------------------------------- 102:RF-49 a RF-55: la puerta por diferencia tras una suite que cayó

def ruta_veredicto_con_fallidas(arbol: str, raiz: Path = RAIZ) -> Path:
    """102:RF-49: el veredicto del árbol que cayó. Aparte de ``arbol_*``: nadie lo puede leer como aprobado (RF-54)."""
    return _carpeta_resultados(raiz) / f'fallidas_{arbol}.json'


def _nodeid(prueba: str, raiz: Path) -> str | None:
    """El nodeid de pytest de una prueba del junit (``tests.test_a.Clase::test_x[p]`` → ``tests/test_a.py::Clase::
    test_x[p]``): el ``classname`` se recorre hasta el fichero que existe; lo que sobra son clases. ``None`` si no es
    una prueba (la fallida «pytest» de una sesión sin junit o sin turno) o su fichero no aparece."""
    clase, _, nombre = prueba.partition('::')
    if not nombre or not clase or clase.startswith('pytest'):
        return None
    partes = clase.split('.')
    for i in range(len(partes), 0, -1):
        fichero = '/'.join(partes[:i]) + '.py'
        if (raiz / fichero).is_file():
            return '::'.join([fichero, *partes[i:], nombre])
    return None


def cubre_la_suite_entera(pruebas: list[str], raiz: Path = RAIZ) -> bool:
    """102:RF-49: ``['tests']`` o una selección que ya nombra cada ``tests/test_*.py``. El 05-12 el lote 2 tocó tantos
    módulos que su selección fueron los 638 ficheros, repartidos en sesiones: corrió la suite entera, cayó en una prueba
    de tiempo y no guardó su veredicto, porque solo se reconocía ``['tests']``; el arreglo habría repetido las 2 h."""
    if pruebas == ['tests']:
        return True
    carpeta = raiz / 'tests'
    todas = {f.relative_to(raiz).as_posix() for f in carpeta.glob('test_*.py')} if carpeta.is_dir() else set()
    return bool(todas) and todas <= set(pruebas)


def guardar_veredicto_con_fallidas(arbol: str, juicio: dict, raiz: Path, entorno_pytest: Mapping[str, str], *,
                                   base: dict | None = None, seleccion: Iterable[str] = ('tests',)) -> Path | None:
    """102:RF-49, RF-53, RF-55: el veredicto del árbol ``arbol`` que cayó, o ``None`` si no hay una lista exacta de
    fallidas que volver a correr (sesión caída, sin turno, una fallida que no es una prueba) o no hay rama. ``base``:
    el veredicto del que esta corrida fue la diferencia (encadenada una más, con la suite de origen). ``seleccion``: lo
    que pedía el commit entero (102:RF-58); ``['tests']`` si fue la suite entera."""
    rama = rama_actual(raiz)
    if juicio.get('caida') or not juicio.get('fallidas') or not juicio.get('total') or rama in ('', RAMA_PRINCIPAL):
        return None
    fallidas = [_nodeid(f['prueba'], raiz) for f in juicio['fallidas']]
    if not all(fallidas):
        return None
    ahora = datetime.now().astimezone().isoformat(timespec='seconds')
    datos = {'formato': FORMATO_VEREDICTO_FALLIDAS, 'arbol': arbol, 'rama': rama,
             'cabeza': _git('rev-parse', 'HEAD', raiz=raiz).strip(), 'fecha': ahora,
             'puerta': firma_de_la_puerta(), 'variables': variables_de_la_firma(raiz, entorno_pytest),
             'entorno': entorno_de_la_firma(raiz), 'aprobada': False,
             'fallidas': list(dict.fromkeys(fallidas)), 'motivos': juicio['fallidas'],
             'omitidas': [o['prueba'] for o in juicio.get('omitidas') or []], 'total': juicio['total'],
             'seleccion': sorted({*seleccion, *((base or {}).get('seleccion') or ())}),
             'encadenadas': 0 if base is None else int(base['encadenadas']) + 1,
             'origen': arbol if base is None else base['origen'],
             'fecha_suite': ahora if base is None else base['fecha_suite'],
             'total_suite': juicio['total'] if base is None else base['total_suite']}
    from convertersmartgrid.dominio import util

    ruta = ruta_veredicto_con_fallidas(arbol, raiz)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    util.write_json_atomic(ruta, datos)              # 001:RF-5
    return ruta


def _claves_de_la_suite(texto: str) -> object:
    """102:RF-51: lo del pyproject que cambia lo que ven todas las pruebas: las dependencias y la configuración de
    pytest. Lo demás (la tabla de capas, la versión…) no obliga a la suite entera."""
    import tomllib

    datos = tomllib.loads(texto)
    proyecto = datos.get('project') or {}
    herramientas = datos.get('tool') or {}
    return ({k: proyecto.get(k) for k in ('dependencies', 'optional-dependencies', 'requires-python')},
            datos.get('build-system'), {k: v for k, v in herramientas.items() if k.startswith('pytest')})


def motivo_de_suite_entera(arbol_a: str, arbol_b: str, raiz: Path = RAIZ) -> tuple[str, list[str]]:
    """102:RF-51: por qué el diff de A a B obliga a la suite entera ('' si no obliga) y los ficheros del diff que la
    selección normal recibe (añadidos, cambiados o renombrados, como ``git diff --cached --diff-filter=ACMR``)."""
    try:
        salida = _git('diff-tree', '-r', '--name-status', '--no-renames', arbol_a, arbol_b, raiz=raiz)
    except (OSError, subprocess.CalledProcessError) as exc:
        return f'sin diff del árbol {arbol_a[:8]}: {exc}', []
    todos, seleccion = [], []
    for linea in salida.splitlines():
        estado, _, ruta = linea.partition('\t')
        if not ruta:
            continue
        todos.append(ruta)
        if estado[:1] in 'ACMR':
            seleccion.append(ruta)
    for ruta in todos:
        nombre = ruta.rsplit('/', 1)[-1]
        if nombre in DE_LA_SUITE_POR_NOMBRE or nombre.startswith(DE_LA_SUITE_POR_PREFIJO) or ruta == LOCK_DE_DEPENDENCIAS:
            return f'el diff cambia {ruta}, que ven todas las pruebas', seleccion
    if 'pyproject.toml' in todos:
        try:
            antes, despues = (_claves_de_la_suite(_git('show', f'{a}:pyproject.toml', raiz=raiz))
                              for a in (arbol_a, arbol_b))
        # Sin uno de los dos o ilegible (TOMLDecodeError es ValueError): ante la duda, la suite entera.
        except (OSError, subprocess.CalledProcessError, ValueError, AttributeError) as exc:
            return f'pyproject.toml no se compara: {type(exc).__name__}', seleccion
        if antes != despues:
            return 'el diff cambia las dependencias o la configuración de pytest de pyproject.toml', seleccion
    return '', seleccion


def veredicto_con_fallidas(arbol: str, raiz: Path = RAIZ, entorno_pytest: Mapping[str, str] | None = None,
                           ahora: datetime | None = None) -> tuple[dict | None, str]:
    """102:RF-50, RF-53, RF-54: el veredicto con fallidas de esta rama y esta cabeza del que el árbol ``arbol`` del
    índice puede ser la diferencia, o ``(None, motivo)``; ``(None, '')`` si la rama no tiene ninguno."""
    rama = rama_actual(raiz)
    if rama in ('', RAMA_PRINCIPAL):
        return None, ''
    try:
        cabeza = _git('rev-parse', 'HEAD', raiz=raiz).strip()
    except (OSError, subprocess.CalledProcessError):
        return None, ''
    candidatos = []
    carpeta = _carpeta_resultados(raiz)
    for ruta in carpeta.glob('fallidas_*.json') if carpeta.is_dir() else ():
        try:
            datos = json.loads(ruta.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
        if isinstance(datos, dict) and datos.get('rama') == rama:
            candidatos.append(datos)
    if not candidatos:
        return None, ''
    # La fecha va en segundos: una diferencia que cae en el mismo segundo que su base gana por encadenada.
    datos = max(candidatos, key=lambda d: (str(d.get('fecha')),
                                           d['encadenadas'] if isinstance(d.get('encadenadas'), int) else -1))
    try:
        if datos.get('formato') != FORMATO_VEREDICTO_FALLIDAS or datos.get('aprobada') is not False:
            return None, 'otra forma de veredicto con fallidas'
        if datos.get('cabeza') != cabeza:
            return None, f"es de otra cabeza ({str(datos.get('cabeza'))[:8]}): no es el commit siguiente"
        if datos.get('puerta') != firma_de_la_puerta():
            return None, 'lo dio otra versión de tools/puerta_calidad.py'
        esperadas = variables_de_la_firma(raiz, os.environ if entorno_pytest is None else entorno_pytest)
        if (datos.get('variables') or {}) != esperadas:
            guardadas = datos.get('variables') or {}
            distintas = sorted(k for k in set(guardadas) | set(esperadas) if guardadas.get(k) != esperadas.get(k))
            return None, f"otras variables: {', '.join(distintas)}"
        if datos.get('entorno') != entorno_de_la_firma(raiz):
            return None, 'otro entorno (Python, lock o paquetes)'
        tope = float(os.environ.get(VARIABLE_HORAS_VEREDICTO) or HORAS_VEREDICTO_ARBOL)
        edad = _edad_horas(datos['fecha_suite'], ahora)
        if not 0 <= edad <= tope:
            return None, f'la suite entera fue hace {edad:.1f} h, fuera de 0 a {tope:g} h'
        if int(datos['encadenadas']) >= MAX_DIFERENCIAS_ENCADENADAS:
            return None, (f"ya lleva {datos['encadenadas']} diferencias desde la suite entera, el máximo: toca otra "
                          'suite entera')
        if not datos.get('fallidas') or not all(isinstance(f, str) and '::' in f for f in datos['fallidas']):
            return None, 'sin la lista exacta de fallidas'
        motivo, ficheros = motivo_de_suite_entera(datos['arbol'], arbol, raiz)
        if motivo:
            return None, motivo
    except (KeyError, TypeError, ValueError, AttributeError, OSError) as exc:
        return None, f'veredicto con fallidas mal formado: {type(exc).__name__}: {exc}'
    return {**datos, 'ficheros_del_diff': ficheros}, ''


def pruebas_de_la_diferencia(base: dict, raiz: Path = RAIZ, pedidas: Iterable[str] = ()) -> list[str]:
    """102:RF-50, RF-51: la selección normal de los ficheros del diff (con las de gobierno; con las estructurales de las
    capas si cambia el pyproject, que RF-51 ya dejó pasar) y las fallidas de la base cuyo fichero existe y no corre ya
    entero. ``['tests']`` si la selección pidiera la suite entera. 102:RF-58: si la base no fue la suite entera, también
    lo que el commit de ahora pide (``pedidas``) y aquella corrida no probó."""
    antes = set(base.get('seleccion') or ['tests'])
    pedidas = [] if 'tests' in antes else list(pedidas)
    if 'tests' in pedidas:
        return ['tests']
    ficheros = list(base['ficheros_del_diff'])
    elegidas = pruebas_del_commit([f for f in ficheros if f not in DE_TODA_LA_SUITE], raiz)
    if elegidas == ['tests']:
        return elegidas
    if 'pyproject.toml' in ficheros:
        elegidas += [e for e in ESTRUCTURALES_DE_CAPAS if (raiz / e).is_file()]
    elegidas = list(dict.fromkeys([*elegidas, *(p for p in pedidas if p not in antes)]))
    for nodeid in base['fallidas']:
        fichero = nodeid.split('::', 1)[0]
        if fichero not in elegidas and (raiz / fichero).is_file():
            elegidas.append(nodeid)
    return elegidas


def _procesos_de_la_suite_entera() -> int:
    """102:RF-5: los procesos de la suite entera, dicho en la salida (con poca memoria o sin xdist, 1)."""
    procesos, motivo = procesos_de_la_suite()
    print(f'Puerta: {motivo}.', flush=True)
    return procesos


def _orden_pytest(junit: Path, argumentos: list[str]) -> list[str]:
    return [sys.executable, '-m', 'pytest', '-q', '-rs', '-p', 'no:cacheprovider', f'--junitxml={junit}', *argumentos]


def _partes_de_la_suite(procesos: int) -> list[list[tuple[str, list[str]]]]:
    """102:RF-5 (PUERTA-XDIST): las sesiones de la suite, por tandas (las de una tanda corren a la vez). Con un proceso,
    una sola sesión, la de siempre. Con N: «serie» (una sesión) a la vez que «reparto» (N-1 procesos: con xdist y
    ``--dist loadfile`` desde dos, que mantiene juntas las pruebas de un fichero y sus fixtures de módulo); después,
    «a_solas»."""
    if procesos <= 1:
        return [[('suite', [])]]
    reparto = ['-m', SELECCION_REPARTO] + (['-n', str(procesos - 1), '--dist', 'loadfile'] if procesos > 2 else [])
    return [[('serie', ['-m', SELECCION_SERIE]), ('reparto', reparto)], [('a_solas', ['-m', SELECCION_A_SOLAS])]]


def _unir(juicios: list[dict]) -> dict:
    """El juicio de la suite repartida: la suma de los de sus sesiones; las lentas, otra vez las 30 mayores."""
    if len(juicios) == 1:
        return juicios[0]
    lentas = sorted((x for j in juicios for x in j.get('lentas') or []), key=lambda x: (-x['segundos'], x['prueba']))
    lentas = lentas[:LENTAS_GUARDADAS]
    # 102:RF-46: una exigida falta solo si no corrió aprobada en NINGUNA sesión (cada junit ve solo las suyas).
    exigidas = [e for e in juicios[0].get('exigidas_sin_correr') or []
                if all(e in (j.get('exigidas_sin_correr') or []) for j in juicios)]
    unido = {'total': sum(j['total'] for j in juicios),
             'fallidas': [f for j in juicios for f in j['fallidas']],
             'omitidas': [o for j in juicios for o in j['omitidas']], 'lentas': lentas,
             'mas_de_umbral': [x for x in lentas if x['segundos'] > UMBRAL_PRUEBA_LENTA_S],
             'exigidas_sin_correr': exigidas}
    if any(j.get('caida') for j in juicios):
        unido['caida'] = True                   # 102:RF-55: una sesión sin junit no deja veredicto con fallidas
    if any('junits' in j for j in juicios):
        unido['junits'] = [x for j in juicios for x in j.get('junits') or []]
    return unido


def _junit_legible(junit: Path) -> bool:
    """102:RF-47: la sesión dejó su junit entero. Una caída nativa no lo deja, o lo deja a medias."""
    try:
        ET.parse(junit)
    except (OSError, ET.ParseError):
        return False
    return True


def _pytest(argumentos: list[str], entorno: Mapping[str, str], raiz: Path, exigidas: Iterable[str] = (), *,
            conservar: Path | None = None, procesos: int = 1,
            sesiones: list[list[tuple[str, list[str]]]] | None = None) -> dict:
    """pytest con su junit; ``conservar`` (ruta sin extensión) guarda una copia de cada junit, ``<nombre>.<sesión>.junit.xml``,
    y su sha256 va en ``juicio['junits']`` (102:RF-11). ``procesos`` > 1 reparte la suite entera (102:RF-5,
    :func:`procesos_de_la_suite`); con 1, la orden de siempre. ``sesiones`` (102:RF-44, la puerta del commit) da las
    tandas de sesiones con sus propios argumentos, en vez de ``argumentos`` y ``procesos``.

    102:RF-47: una sesión que termina sin junit legible (una caída nativa) se reintenta una vez, sola y con sus mismos
    argumentos; si vuelve a caer, es una fallida que nombra la sesión y sus dos códigos. Una sesión con junit no se
    reintenta: sus fallidas son reales."""
    from convertersmartgrid.aplicacion.trabajadores_ml import SALIDA_SIN_TURNO_GPU, quien_tiene_la_gpu

    # 102:RF-19: sin las variables que git pone al gancho (GIT_INDEX_FILE, GIT_DIR…): heredadas, el «git worktree add»
    # de las pruebas del asistente usaba el índice de este repositorio y fallaba solo dentro de la puerta (2026-11-11).
    limpio = {k: v for k, v in os.environ.items() if not k.startswith('GIT_')}
    # 102:RF-48: una caída nativa (0xC0000005…) deja en la salida la traza de cada hilo, también fuera de una prueba.
    env = {**limpio, 'PYTHONFAULTHANDLER': '1', **entorno}
    if sesiones is not None:
        tandas = sesiones
    else:
        tandas = [[(s, [*extra, *argumentos]) for s, extra in t] for t in _partes_de_la_suite(procesos)]
        if procesos > 1:
            con_xdist = f', xdist -n {procesos - 1} --dist loadfile' if procesos > 2 else ''
            print(f'Puerta: suite entera repartida en {procesos} procesos: «serie» ({SELECCION_SERIE}) a la vez '
                  f'que «reparto» ({SELECCION_REPARTO}{con_xdist}); después «a_solas» ({SELECCION_A_SOLAS}).', flush=True)
    juicios = []
    with tempfile.TemporaryDirectory() as tmp:
        def lanzar(sesion: str, args: list[str], junit: Path):
            """La sesión en marcha y cómo esperar su código: la «suite» de una sola sesión, con la orden de siempre."""
            orden = _orden_pytest(junit, args)
            if sesion == 'suite':
                rc = subprocess.run(orden, cwd=raiz, env=env).returncode
                return lambda: rc
            return subprocess.Popen(orden, cwd=raiz, env=env).wait

        resultados = []
        for tanda in tandas:
            lanzados = [(s, a, Path(tmp) / f'junit.{s}.xml') for s, a in tanda]
            esperas = [lanzar(s, a, j) for s, a, j in lanzados]
            for (sesion, args, junit), esperar in zip(lanzados, esperas):
                rc, rc_reintento = esperar(), None
                if rc != SALIDA_SIN_TURNO_GPU and not _junit_legible(junit):
                    print(f'Puerta: la sesión «{sesion}» murió sin junit (código {_codigo(rc)}); se reintenta una vez, '
                          f'sola, con sus mismos {len(args)} argumentos.', flush=True)
                    otro = Path(tmp) / f'junit.{sesion}.reintento.xml'
                    rc_reintento = lanzar(sesion, args, otro)()
                    print(f'Puerta: el reintento de «{sesion}» terminó con el código {_codigo(rc_reintento)}'
                          f"{'' if _junit_legible(otro) else ', otra vez sin junit'}.", flush=True)
                    if rc_reintento == SALIDA_SIN_TURNO_GPU or _junit_legible(otro):
                        junit, rc, rc_reintento = otro, rc_reintento, None
                resultados.append((sesion, junit, rc, rc_reintento))
        for sesion, junit, rc, rc_reintento in resultados:
            if rc == SALIDA_SIN_TURNO_GPU:
                # 106:RF-8: sin el turno de GPU no hay veredicto, y eso es un fallo con su dueño, nunca «0 fallidas».
                from convertersmartgrid.aplicacion.training_coordinator import ruta_guardia_gpu

                dueno = quien_tiene_la_gpu(ruta_guardia_gpu(env))   # la misma que calculó el conftest
                donde = '' if sesion == 'suite' else f' (sesión «{sesion}»)'
                return {'total': 0, 'omitidas': [], 'caida': True,
                        'fallidas': [{'prueba': 'pytest',
                                      'motivo': f'sin el turno de GPU en su plazo{donde}: la tiene {dueno}'}]}
            if rc_reintento is not None:
                # 102:RF-47: dos caídas seguidas no son azar: la puerta cae y nombra la sesión y sus códigos.
                juicios.append({'total': 0, 'omitidas': [], 'lentas': [], 'mas_de_umbral': [], 'caida': True,
                                'exigidas_sin_correr': list(exigidas),
                                'fallidas': [{'prueba': f'pytest ({sesion})',
                                              'motivo': f'la sesión «{sesion}» murió sin junit con el código '
                                                        f'{_codigo(rc)} y, reintentada una vez, otra vez con el código '
                                                        f'{_codigo(rc_reintento)}: su traza (PYTHONFAULTHANDLER) está '
                                                        'en la salida'}]})
                continue
            juicio = veredicto(junit, exigidas)
            if conservar is not None:
                copia = conservar.with_name(f'{conservar.name}.{sesion}.junit.xml')
                shutil.copyfile(junit, copia)
                juicio['junits'] = [{'fichero': copia.name, 'sha256': _sha256(copia)}]
            # 106:RF-16: un código distinto de 0 sin ninguna prueba fallida es una sesión que falló por algo que no es una
            # prueba (una línea de pruebas en un registro real de la web, por ejemplo). Antes solo contaban los códigos
            # distintos de 0 y 1, y con 1 y el junit limpio la puerta daba «0 fallidas» y aprobaba (auditoría del
            # 2026-11-13). En la suite repartida, una parte sin pruebas que elegir (código 5, junit vacío) no lo es.
            sin_pruebas = sesion != 'suite' and rc == _SIN_PRUEBAS and juicio['total'] == 0
            if rc != 0 and not juicio['fallidas'] and not sin_pruebas:
                donde = '' if sesion == 'suite' else f' (sesión «{sesion}»)'
                juicio['fallidas'].append({'prueba': 'pytest', 'motivo': f'terminó con el código {rc}{donde} sin ninguna '
                                           'prueba fallida: mire su salida (p. ej., una prueba que escribió en un '
                                           'registro real)'})
            juicios.append(juicio)
    return _unir(juicios)


def _informar(juicio: dict, *, omitidas_cuentan: bool, excepciones: Mapping[str, str] | None = None) -> bool:
    """El veredicto impreso; ``excepciones``, las omitidas que no cuentan con su motivo (102:RF-57, solo el commit)."""
    for x in juicio.get('mas_de_umbral') or []:
        # 106:RF-15: no falla (faulthandler solo vuelca la pila), pero se dice: o la prueba se cuelga o el umbral es corto.
        print(f"LENTA {x['prueba']}: {x['segundos']:.0f} s, más que los {UMBRAL_PRUEBA_LENTA_S:.0f} s del volcado de pila.")
    for f in juicio['fallidas']:
        print(f"FALLA {f['prueba']}: {f['motivo']}")
    excepciones = excepciones or {}
    cuentan = [o for o in juicio['omitidas'] if o['prueba'] not in excepciones]
    if omitidas_cuentan:
        for o in juicio['omitidas']:
            if o['prueba'] in excepciones:
                print(f"OMITIDA CON EXCEPCIÓN {o['prueba']}: {o['motivo']} ({excepciones[o['prueba']]})")
            else:
                print(f"OMITIDA {o['prueba']}: {o['motivo']}")
    for e in juicio.get('exigidas_sin_correr') or []:
        print(f'SIN CORRER {e}: la puerta la exige corrida y aprobada.')
    malas = (len(juicio['fallidas']) + (len(cuentan) if omitidas_cuentan else 0)
             + len(juicio.get('exigidas_sin_correr') or []))
    print(f"Puerta de calidad: {juicio['total']} pruebas, {len(juicio['fallidas'])} fallidas, "
          f"{len(juicio['omitidas'])} omitidas.")
    return malas == 0


def toca_el_frontend(ficheros: Iterable[str]) -> bool:
    """102:RF-24: el commit cambia algo de ``frontend/``, y entonces pasa también el lint de fronteras."""
    return any(f.replace('\\', '/').startswith('frontend/') for f in ficheros)


def lint_del_frontend(raiz: Path = RAIZ) -> tuple[bool, str]:
    """102:RF-24: las fronteras del frontend (``npm run lint``, que es ``node scripts/fronteras.mjs``).

    Se llama a node directamente, sin npm: es lo mismo que hace el script y no depende de que npm esté en el PATH del
    gancho. Sin node no se da por bueno: el commit se detiene y lo dice (H13, auditoría del 2026-11-14: el lint no corría
    ni en la CI ni en los ganchos, y 002 T11 quedaba sin vigilar).
    """
    carpeta = raiz / 'frontend'
    try:
        r = subprocess.run(['node', 'scripts/fronteras.mjs'], cwd=carpeta, capture_output=True, text=True,
                           encoding='utf-8', errors='replace', check=False)
    except FileNotFoundError:
        return False, 'no se encuentra node para pasar el lint de fronteras del frontend'
    if r.returncode != 0:
        salida = (r.stdout + r.stderr).strip()
        if 'ERR_MODULE_NOT_FOUND' in salida:
            # Un worktree sin frontend/node_modules: el lint no se puede pasar, y no se da por bueno.
            return False, 'faltan las dependencias del frontend: ejecute «npm ci» en frontend/'
        return False, salida or f'el lint de fronteras salió con {r.returncode}'
    return True, ''


def exigencias_mcp(ficheros: Iterable[str], raiz: Path = RAIZ,
                   entorno: Mapping[str, str] | None = None) -> tuple[dict[str, str], tuple[str, ...]]:
    """077:RF-76: si el commit cambia el servidor MCP, su intérprete para pytest y las pruebas reales que exige.

    El intérprete sale del entorno, del fichero local de variables o del ``.venv_mcp`` del repositorio, en ese orden.
    Sin ninguno que exista: :class:`PuertaError` con lo que hay que poner.
    """
    if not any(f.replace('\\', '/') in DEL_MCP for f in ficheros):
        return {}, ()
    entorno = os.environ if entorno is None else entorno
    python = entorno.get('CSG_MCP_PYTHON') or ''
    if not python and fichero_de_variables(raiz).is_file():
        try:
            python = str((json.loads(fichero_de_variables(raiz).read_text(encoding='utf-8')).get('variables') or {})
                         .get('CSG_MCP_PYTHON') or '')
        except ValueError as exc:
            raise PuertaError(f'{FICHERO_VARIABLES} no es JSON válido: {exc}') from exc
    if python and not Path(python).is_file():
        raise PuertaError(f'CSG_MCP_PYTHON={python} no existe: el commit cambia el servidor MCP.')
    if not python:
        python = next((str(raiz / v) for v in VENV_MCP if (raiz / v).is_file()), '')
    if not python:
        raise PuertaError('El commit cambia el servidor MCP y falta su intérprete: ponga CSG_MCP_PYTHON o cree .venv_mcp '
                          'con la orden de docs/MCP_CONVERSOR.md.')
    return {'CSG_MCP_PYTHON': python}, MCP_REAL


def puerta_commit(raiz: Path = RAIZ) -> int:
    """102:RF-1 a RF-4, RF-44 a RF-47, RF-49 a RF-55; 077:RF-76."""
    ficheros = [f for f in _git('diff', '--cached', '--name-only', '--diff-filter=ACMR', raiz=raiz).splitlines() if f]
    pruebas = pruebas_del_commit(ficheros, raiz)
    print(f'Puerta del commit: {len(pruebas)} ficheros de prueba.')
    if toca_el_frontend(ficheros):
        ok, motivo = lint_del_frontend(raiz)
        if not ok:
            print(f'Commit detenido: el lint de fronteras del frontend falla: {motivo}')
            return 1
    if not pruebas:
        # Un repositorio sin pruebas de gobierno (el de las pruebas de los ganchos de la 090): sin pruebas que
        # elegir, pytest correría todo el árbol y saldría con «ninguna prueba» (código 5).
        return 0
    try:
        entorno, exigidas = exigencias_mcp(ficheros, raiz)
    except PuertaError as exc:
        print(f'Commit detenido: {exc}')
        return 1
    if exigidas and 'tests/test_mcp_conversor.py' not in pruebas and 'tests' not in pruebas:
        pruebas.append('tests/test_mcp_conversor.py')
    # 102:RF-56 (usuario, 2026-12-06: «nada debe omitirse, existen datos reales»): con el fichero local de variables, el
    # commit corre con los datos reales y una omitida lo detiene como una fallida. Sin fichero (CI, otro clon), como antes.
    reales = _variables_del_fichero(raiz)
    entorno = {**reales, **entorno}
    # 102:RF-11 (aclaración, PUERTA-ESPECULATIVA): si este mismo árbol ya pasó la suite ENTERA con los datos reales,
    # firmada por esta puerta y en su plazo, lo que elegiría el commit ya está probado; no se repite y se cita.
    arbol, aprobado, motivo = _veredicto_del_indice(raiz)
    rama = rama_actual(raiz)
    if aprobado and rama not in RAMAS_CON_VEREDICTO_DE_ARBOL:
        # 102:RF-11 v2: fuera de la rama de trabajo (main, otra rama o sin rama) la suite corre fresca.
        aprobado, motivo = None, (f"en la rama «{rama or 'sin rama'}» no se reutiliza: solo en "
                                  f"{', '.join(RAMAS_CON_VEREDICTO_DE_ARBOL)}")
    if aprobado:
        junits = ', '.join(j['sha256'][:12] for j in aprobado['junits'])
        print(f"Puerta del commit: el árbol {arbol} ya pasó la suite entera el {aprobado['fecha']}, sin fallidas ni "
              f"omitidas (veredicto {ruta_veredicto_de_arbol(arbol, raiz)}; junit sha256 {junits}; puerta "
              f"{aprobado['puerta'][:12]}); no se repite.")
        _informar({'total': aprobado['total'], 'fallidas': [], 'omitidas': []}, omitidas_cuentan=True)
        return 0
    if arbol and ruta_veredicto_de_arbol(arbol, raiz).exists():
        print(f'Puerta del commit: el veredicto del árbol {arbol[:8]} no vale ({motivo}); se corren las pruebas.')
    # 102:RF-50 a RF-54: si este árbol es el arreglo de uno cuya suite entera cayó (misma rama y cabeza, misma puerta,
    # variables y entorno, en plazo), basta con sus fallidas, la selección del diff y las de gobierno.
    base, motivo_base = (None, '') if not arbol else veredicto_con_fallidas(arbol, raiz, _entorno_de_pytest(entorno))
    if motivo_base:
        print(f'Puerta del commit: hay un veredicto con fallidas de esta rama, pero no vale ({motivo_base}).')
    pedidas = list(pruebas)
    if base:
        seleccion = pruebas_de_la_diferencia(base, raiz, pedidas)
        if seleccion == ['tests']:
            base = None
        else:
            pruebas = seleccion
            if exigidas and not any(p.split('::', 1)[0] == 'tests/test_mcp_conversor.py' for p in pruebas):
                pruebas.append('tests/test_mcp_conversor.py')
            print(f"Puerta del commit por diferencia: el árbol {base['arbol'][:8]} cayó con "
                  f"{len(base['fallidas'])} fallidas; se corren esas, la selección de los {len(base['ficheros_del_diff'])} "
                  f'ficheros de su diff y las de gobierno ({len(pruebas)} ficheros o pruebas).', flush=True)
    procesos, sesiones = 1, None
    if pruebas == ['tests']:
        procesos = _procesos_de_la_suite_entera()       # 102:RF-5: la suite entera, con su reparto de siempre
    else:
        # 102:RF-44, RF-45: los ficheros del commit, sin GPU a la vez que los de GPU, que solos piden el turno.
        sesiones = sesiones_del_commit(pruebas, raiz)
        if sesiones:
            partes = [' a la vez que '.join(f'«{s}» {len(f)}' + (' (la única que pide el turno de GPU)'
                                                                if s == SESION_GPU else '') for s, f in t)
                      for t in sesiones]
            print('Puerta del commit: ' + '; después '.join(partes) + '.', flush=True)
    juicio = _pytest(pruebas, entorno, raiz, exigidas=exigidas, procesos=procesos, sesiones=sesiones)
    if not _informar(juicio, omitidas_cuentan=bool(reales), excepciones=OMITIDAS_CON_EXCEPCION):
        guardado = None
        if arbol:
            # 102:RF-49, RF-53, RF-55, RF-58: la suite entera, una selección o una diferencia que cae deja su veredicto con fallidas;
            # 102:RF-56: con los datos reales, las omitidas se vuelven a correr como las fallidas.
            a_repetir = {**juicio, 'fallidas': [*juicio['fallidas'], *(juicio['omitidas'] if reales else [])]}
            guardado = guardar_veredicto_con_fallidas(arbol, a_repetir, raiz, _entorno_de_pytest(entorno), base=base,
                                                       seleccion=['tests'] if cubre_la_suite_entera(pedidas, raiz)
                                                       else pedidas)
        if guardado:
            print(f'Puerta del commit: veredicto con fallidas guardado ({guardado}); si el próximo commit de esta rama '
                  'solo arregla, correrá sus fallidas y la selección de su diff, no la suite entera.')
        print('Commit detenido: corrija las pruebas que fallan.')
        return 1
    if base:
        # 102:RF-52: qué se reutilizó y cuánto se corrió ahora.
        print(f"Puerta del commit por diferencia: aprobada reutilizando {ruta_veredicto_con_fallidas(base['arbol'], raiz)}"
              f" (suite entera del {base['fecha_suite']}, {base['total_suite']} pruebas; {len(base['fallidas'])} fallidas; "
              f"diferencia {int(base['encadenadas']) + 1} de {MAX_DIFERENCIAS_ENCADENADAS}); ahora corrió "
              f"{juicio['total']} pruebas.")
    return 0


#: La rama que integra: lo que llega a ella pasa la suite completa con los datos reales (102:RF-18).
RAMA_PRINCIPAL = 'main'


def revisiones_por_destino(lineas: Iterable[str]) -> tuple[list[str], list[str]]:
    """102:RF-18: de las líneas del gancho pre-push (``ref_local sha_local ref_remota sha_remota``), las revisiones que
    van a la rama principal y los nombres de las ramas de trabajo.

    El usuario (2026-11-10): «cada vez que voy a hacer un trabajo voy a hacer commit, subir a GitHub y hacer la suite
    completa; eso no sería viable». La suite completa, ~80 min, se corre al integrar en ``main``, no en cada subida.
    """
    a_main, otras = [], []
    for linea in lineas:
        partes = linea.split()
        if len(partes) < 4 or partes[1] == _CERO:      # un borrado de rama no sube código
            continue
        if partes[2] == f'refs/heads/{RAMA_PRINCIPAL}':
            a_main.append(partes[1])
        else:
            otras.append(partes[2].removeprefix('refs/heads/'))
    return a_main, otras


def puerta_push(revisiones: Iterable[str], raiz: Path = RAIZ) -> int:
    """102:RF-5 a RF-11. ``revisiones``: las que se suben (de la entrada del gancho pre-push)."""
    revisiones = [r for r in revisiones if r and r != _CERO]
    if not revisiones:
        return 0
    cabeza = _git('rev-parse', 'HEAD', raiz=raiz).strip()
    otras = [r for r in revisiones if r != cabeza]
    if otras:
        print(f"Subida detenida: se prueba el árbol de HEAD ({cabeza[:8]}) y se sube {', '.join(r[:8] for r in otras)}. "
              'Cambie a esa revisión y vuelva a subir.')
        return 1
    if not arbol_limpio(raiz):
        print('Subida detenida: el árbol tiene cambios sin commit; la suite probaría otra cosa que la revisión.')
        return 1
    if resultado_guardado(cabeza, raiz):
        print(f'Puerta de la subida: {cabeza[:8]} ya pasó la suite completa sin omitidas.')
        return 0
    try:
        entorno = variables_de_la_suite(raiz)
    except PuertaError as exc:
        print(f'Subida detenida: {exc}')
        return 1
    # 102:RF-11 v2: aquí nunca se consulta un veredicto de árbol (arbol_<T>.json): main exige la suite completa.
    print(f'Puerta de la subida: suite completa de {cabeza[:8]} con los datos reales; main exige la suite completa y '
          'aquí no vale ningún veredicto de árbol.')
    juicio = _pytest([], entorno, raiz, exigidas=MCP_REAL, procesos=_procesos_de_la_suite_entera())
    ruta = guardar_resultado(cabeza, juicio, raiz)
    if not _informar(juicio, omitidas_cuentan=True):
        print(f'Subida detenida: la suite completa no pasa sin fallidas ni omitidas. Detalle: {ruta}')
        return 1
    return 0


#: 102:RF-32: dónde deja la CI su JUnit y su veredicto, que el flujo sube como artefacto (``/resultados_ci/`` en .gitignore).
VARIABLE_EVIDENCIA_CI = 'CSG_CI_EVIDENCIA'


def puerta_ci(raiz: Path = RAIZ) -> int:
    """102:RF-12, RF-14: la suite sintética; allí no hay datos reales y sus pruebas se omiten (RF-15).

    102:RF-32 (auditoría del 18-11, H07): el JUnit se conserva en ``CSG_CI_EVIDENCIA`` (por defecto
    ``<raíz>/resultados_ci``) con su sha256, y ``veredicto.json`` se escribe también si la suite falla: antes el JUnit
    vivía en un temporal y la corrida solo dejaba la consola."""
    carpeta = Path(os.environ.get(VARIABLE_EVIDENCIA_CI) or raiz / 'resultados_ci')
    carpeta.mkdir(parents=True, exist_ok=True)
    juicio = _pytest([], {}, raiz, conservar=carpeta / 'ci', procesos=_procesos_de_la_suite_entera())
    ok = _informar(juicio, omitidas_cuentan=False)
    (carpeta / 'veredicto.json').write_text(json.dumps({'ok': ok, **juicio}, indent=2, ensure_ascii=False) + '\n',
                                            encoding='utf-8')
    return 0 if ok else 1


def _salida_segura() -> None:
    """102:RF-8: el veredicto se escribe aunque la consola no tenga un carácter del motivo.

    El 2026-11-24 el gancho del commit murió con UnicodeEncodeError al escribir «→» de un motivo en la consola cp1252 de
    Git, y no dijo qué prueba fallaba. Lo que no cabe en la codificación de la consola sale sustituido, no tumba la puerta."""
    for flujo in (sys.stdout, sys.stderr):
        try:
            flujo.reconfigure(errors='replace')
        except (AttributeError, ValueError):
            pass


def main(argv: list[str] | None = None) -> int:
    _salida_segura()
    parser = argparse.ArgumentParser(description='Puerta de calidad del repositorio (spec 102).')
    modo = parser.add_mutually_exclusive_group(required=True)
    modo.add_argument('--commit', action='store_true', help='gancho pre-commit: gobierno y las pruebas del commit')
    modo.add_argument('--push', action='store_true', help='gancho pre-push: suite completa sin fallidas ni omitidas; '
                      'lee de la entrada estándar las líneas del gancho')
    modo.add_argument('--ci', action='store_true', help='GitHub Actions: suite sintética')
    modo.add_argument('--arbol', action='store_true', help='suite entera del árbol del índice con los datos reales; deja '
                      'su veredicto para el gancho del commit con ese mismo árbol (102:RF-11)')
    args = parser.parse_args(argv)
    try:
        if args.commit:
            return puerta_commit()
        if args.arbol:
            return puerta_arbol()
        if args.push:
            lineas = [] if sys.stdin is None or sys.stdin.isatty() else sys.stdin.read().splitlines()
            if not lineas:                        # a mano, sin el gancho: la revisión actual, como al integrar
                return puerta_push([_git('rev-parse', 'HEAD').strip()])
            a_main, otras = revisiones_por_destino(lineas)
            for rama in otras:
                print(f'Puerta de la subida: {rama} es una rama de trabajo; sube sin la suite completa, que se exige al '
                      f'integrar en {RAMA_PRINCIPAL}. GitHub Actions corre la sintética.')
            return puerta_push(a_main) if a_main else 0
        return puerta_ci()
    except PuertaError as exc:
        print(f'Puerta de calidad: {exc}')
        return 1


if __name__ == '__main__':
    sys.exit(main())

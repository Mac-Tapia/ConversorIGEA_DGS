"""Spec 009: cada fichero en su sitio, cada herramienta usable y cada spec al día.

La revisión del 2026-10-10 encontró 16 herramientas sueltas, un índice del código con
12 de más de 100 módulos y una spec con la validación sin marcar. Estas pruebas hacen
que un fichero nuevo sin índice, una herramienta que no arranca o una spec que miente
sobre su estado dejen la suite en rojo.
"""
from __future__ import annotations

import ast
from collections import Counter
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from apoyo import cargar_herramienta

RAIZ = Path(__file__).resolve().parents[1]
ES = cargar_herramienta('estado_specs.py')
INDICE = (RAIZ / 'CODIGO_FUENTE.md').read_text(encoding='utf-8')
#: Lo que el índice lista: los ficheros versionados de estas carpetas.
CARPETAS = ('src/', 'tools/', 'frontend/src/')
#: Retiradas por RF-4: campañas pasadas que nada usaba.
RETIRADAS = (
    '_enrich_production_readiness_retry.py', '_publish_to_github.py', '_retry_pf_gaps.py',
    '_retry_pf_timeouts.py', '_run_production_pf_batch.py', '_write_production_readiness.py',
    'prod_readiness_sample.py', 'audit_ternas_backbone.py', 'audit_ternas_classify.py',
    'audit_ternas_ug.py',
    # 2026-10-14: emparejaba TXT y bases «de la misma foto» para comparar una fuente con
    # otra; las fuentes son independientes y esas comparaciones se retiraron.
    'emparejar_entradas.py',
)
#: Tareas que no son de código: la prueba en DIgSILENT la hace el usuario.
#: 033:RF-7: la marca ``[DIgSILENT]``; la frase de antes sigue valiendo.
DEL_USUARIO = ES.DIGSILENT


def _versionados() -> list[str]:
    salida = subprocess.run(['git', 'ls-files', *CARPETAS], cwd=RAIZ, capture_output=True,
                            text=True, encoding='utf-8', check=True).stdout
    return sorted(f for f in salida.splitlines() if '__pycache__' not in f)


def _herramientas() -> list[Path]:
    return sorted((RAIZ / 'tools').glob('*.py'))


def test_el_indice_lista_cada_fichero():
    """009:RF-1 / 009:RF-2 — cada módulo de src/, herramienta de tools/ y fichero del front
    versionado está en CODIGO_FUENTE.md."""
    faltan = [f for f in _versionados() if f'`{f}`' not in INDICE]
    assert not faltan, f'Sin entrada en CODIGO_FUENTE.md: {faltan}'


def test_el_indice_no_nombra_ficheros_que_no_existen():
    """009:RF-3 — cada ruta de la primera columna del índice existe."""
    rutas = re.findall(r'^\| `([^`]+)` \|', INDICE, re.M)
    assert len(rutas) > 100
    # «specs/NNN-*/» y «docs/DIAGNOSTICO_*.md» son patrones: basta con que casen con algo.
    fantasmas = [r for r in rutas if not any(RAIZ.glob(r.replace('NNN', '[0-9]' * 3).rstrip('/')))]
    assert not fantasmas, f'El índice nombra ficheros que no existen: {fantasmas}'


def test_herramientas_retiradas():
    """009:RF-4 — las herramientas de campañas pasadas ya no están."""
    quedan = [n for n in RETIRADAS if (RAIZ / 'tools' / n).exists()]
    assert not quedan, quedan


def _importados(path: Path) -> set[str]:
    arbol = ast.parse(path.read_text(encoding='utf-8'))
    nombres = set()
    for n in ast.walk(arbol):
        if isinstance(n, ast.Import):
            nombres |= {a.name.split('.')[0] for a in n.names}
        elif isinstance(n, ast.ImportFrom) and n.module and n.level == 0:
            nombres.add(n.module.split('.')[0])
    return nombres


def test_ninguna_herramienta_importa_de_tests():
    """009:RF-5 — una herramienta que importa de tests/ solo arranca con tests/ en la ruta."""
    de_tests = {p.stem for p in (RAIZ / 'tests').glob('*.py')}
    malas = {p.name: sorted(_importados(p) & de_tests) for p in _herramientas()}
    assert not {k: v for k, v in malas.items() if v}


def test_cada_herramienta_dice_para_que_sirve():
    """009:RF-6 — docstring en español con para qué sirve y cómo se invoca."""
    for p in _herramientas():
        doc = ast.get_docstring(ast.parse(p.read_text(encoding='utf-8'))) or ''
        assert doc, f'{p.name} sin docstring'
        assert re.search(r'\b(de|la|el|que|en|los|las)\b', doc), f'{p.name}: docstring sin español'


@pytest.mark.parametrize('herramienta', [p.name for p in _herramientas()])
def test_help_sin_powerfactory_ni_datos(herramienta, tmp_path):
    """009:RF-7 — ``--help`` termina con 0 sin DIgSILENT ni datos de la distribuidora."""
    env = {k: v for k, v in os.environ.items() if not k.startswith('CSG_')}
    env['PYTHONPATH'] = os.pathsep.join([str(RAIZ / 'src'), str(RAIZ / 'tools')])
    env['PYTHONIOENCODING'] = 'utf-8'
    r = subprocess.run([sys.executable, str(RAIZ / 'tools' / herramienta), '--help'], cwd=tmp_path,
                       env=env, capture_output=True, text=True, encoding='utf-8', timeout=120)
    assert r.returncode == 0, r.stdout + r.stderr
    assert 'usage' in r.stdout.lower()


def test_ninguna_herramienta_fija_rutas_de_datos():
    """009:RF-8 — las rutas de los datos de la distribuidora llegan por argumentos."""
    patron = re.compile(r'referencia[/\\]|BaseDatosElectroDunas|RED_\d{6}\(|BD_Equipo_V\d', re.I)
    for p in _herramientas():
        arbol = ast.parse(p.read_text(encoding='utf-8'))
        doc = ast.get_docstring(arbol, clean=False)
        for n in ast.walk(arbol):
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and n.value != doc:
                assert not patron.search(n.value), f'{p.name}:{n.lineno}: {n.value!r}'


#: Una carpeta de la máquina del desarrollo: las carpetas de trabajo de la unidad, el perfil de un usuario o su forma en
#: Git Bash (/d/…).
RUTA_DE_LA_MAQUINA = re.compile(
    r'(?<![A-Za-z])[A-Za-z]:[/\\]+(csg|converter|Users|BaseDatos\w*)(?![A-Za-z0-9])'
    r'|(?<![A-Za-z0-9.])/[a-z]/(csg|converter)(?![A-Za-z0-9])', re.I)


def test_ninguna_herramienta_ni_modulo_nombra_carpetas_de_esta_maquina():
    """009:RF-8 — ni el código de src/ ni el de tools/ nombran una carpeta de la máquina del desarrollo, tampoco en el
    docstring: el de una herramienta es su ``--help``, y un ejemplo con «--entrada D:/csg/…» manda al usuario a una
    carpeta que en su equipo no existe. Las rutas llegan por argumentos o por configuración."""
    salida = subprocess.run(['git', 'ls-files', 'src/*.py', 'tools/*.py'], cwd=RAIZ, capture_output=True,
                            text=True, encoding='utf-8', check=True).stdout
    halladas = []
    for f in salida.splitlines():
        ruta = RAIZ / f
        if not ruta.is_file():
            continue
        for n, linea in enumerate(ruta.read_text(encoding='utf-8').splitlines(), 1):
            if RUTA_DE_LA_MAQUINA.search(linea):
                halladas.append(f'{f}:{n}: {linea.strip()[:100]}')
    assert not halladas, 'Carpetas de la máquina del desarrollo en el código:\n' + '\n'.join(halladas)


@pytest.mark.parametrize('linea, mala', [
    ('    python tools/x.py --entrada D:/csg/EVAL_FINAL/medidas.json', True),
    (r"base = 'C:\Users\ana\datos'", True),
    ('cd /d/converter/wt_x', True),
    ('    python tools/x.py --entrada <medidas.json>', False),
    ('ruta = Path(args.entrada)', False),
    ("'esquema': 'csg-evaluacion-final-v1'", False),
    ("prefix='csg-harness-candidato-'", False),
])
def test_el_patron_de_carpetas_de_la_maquina_distingue_rutas_de_nombres(linea, mala):
    """009:RF-8 — la guarda anterior marca una carpeta de la máquina y no un nombre que solo empieza por «csg»."""
    assert bool(RUTA_DE_LA_MAQUINA.search(linea)) is mala


# ----------------------------------------------------------------- specs

def _specs():
    for d in sorted((RAIZ / 'specs').iterdir()):
        if (d / 'spec.md').is_file():
            yield d.name[:3], d


def _citas() -> dict[str, set[str]]:
    return ES.citas_de_pruebas(RAIZ)


def _rf(spec: str) -> set[str]:
    # El mismo lector que la 033: sin las aclaraciones ni los huecos declarados («no se usa»).
    return set(ES.definiciones_rf(spec))


def _tareas(d: Path) -> list[tuple[bool, str]]:
    if not (d / 'tasks.md').is_file():
        return []
    return [(t.hecha, t.texto.splitlines()[0])
            for t in ES.tareas_de_texto((d / 'tasks.md').read_text(encoding='utf-8'))]


def test_una_spec_cumplida_no_tiene_tareas_abiertas():
    """009:RF-9 — «cumplida» con tareas sin marcar es mentira."""
    for n, d in _specs():
        estado = re.search(r'^Estado: (.*)$', (d / 'spec.md').read_text(encoding='utf-8'), re.M)
        if estado and estado.group(1).startswith('cumplida'):
            abiertas = [t for hecha, t in _tareas(d) if not hecha]
            assert not abiertas, f'spec {n} dice «cumplida» con tareas abiertas: {abiertas}'


def test_las_pruebas_solo_citan_rf_que_existen():
    """009:RF-10 — una cita a un RF que su spec no define apunta a nada."""
    citas = _citas()
    for n, d in _specs():
        definidos = _rf((d / 'spec.md').read_text(encoding='utf-8'))
        citados = citas.get(n, set())
        assert citados <= definidos, f'spec {n}: se citan RF que no define: {sorted(citados - definidos)}'


def test_una_spec_implementada_tiene_cada_rf_probado():
    """009:RF-11 — con sus tareas de código marcadas, cada RF de la spec lo cita una prueba."""
    citas = _citas()
    for n, d in _specs():
        tareas = _tareas(d)
        de_codigo = [hecha for hecha, t in tareas if not DEL_USUARIO.search(t)]
        if not tareas or not all(de_codigo):
            continue
        definidos = _rf((d / 'spec.md').read_text(encoding='utf-8'))
        citados = citas.get(n, set())
        assert definidos <= citados, f'spec {n}: RF sin prueba: {sorted(definidos - citados)}'


# ----------------------------------------------------------------- documentación

def test_documentacion_del_manual_de_ordenes():
    """009:RF-12 — el manual describe cada orden de ``convertersmartgrid`` y cada herramienta."""
    manual = (RAIZ / 'docs' / 'MANUAL_COMANDOS.md').read_text(encoding='utf-8')
    for orden in ('convertersmartgrid list', 'convertersmartgrid convert', 'convertersmartgrid web'):
        assert orden in manual, orden
    faltan = [p.name for p in _herramientas() if p.name not in manual]
    faltan += [p.name for p in (RAIZ / 'tools').glob('*.bat') if p.name not in manual]
    assert not faltan, f'El manual no describe: {faltan}'


def test_documentacion_del_readme():
    """009:RF-13 — el README explica la pestaña de cargas en tres pasos y el perfil de empresa."""
    readme = (RAIZ / 'README.md').read_text(encoding='utf-8')
    for pieza in ('Cargas en DIgSILENT', '1 · Proyecto de DIgSILENT', '2 · Alimentadores y calibración',
                  '3 · Integración de nuevas', 'perfil_empresa.json'):
        assert pieza in readme, pieza


#: 009:RF-14 (FIX-108a): ficheros de config/ que transcriben una norma de Osinergmin igual para toda
#: distribuidora y viven fuera de config/normativa/. Cada uno va con su nombre exacto y su razón, nunca
#: con un comodín: un fichero al lado, o el mismo con el nombre de una empresa, sigue rechazado.
GENERICOS_CON_RAZON = {
    # 107:RF-175: lo que el conversor emite de cada hoja del expediente del PIT, por su clave de la norma.
    'config/pit_entregables.json':
        '107:RF-175: las hojas de los formatos F-100 a F-300 de la Norma Tarifas de Osinergmin, cada una con lo que '
        'hace el conversor (si, parcial o no) y su causa; igual para toda empresa, sin cifras ni nombres de ninguna.',
    # 108 T10 (S78-T9T10-v3): la estructura del Anexo 9, por su nombre.
    'config/vad/anexo9_estructura.json':
        '108 (S78-T9T10): Anexo N° 9 de los TdR del VAD de Osinergmin (texto de la RCD 033-2026-OS/CD): las '
        'entidades, sus campos y las tablas de códigos que entrega toda distribuidora, sin datos de ninguna.',
    'config/vad/anexo2_formatos.json':
        '108 (S3pp): Anexo N° 2 de los TdR del VAD 2026-2030 y 2027-2031 de Osinergmin (texto de la '
        'RCD 033-2026-OS/CD): los formatos que presenta toda distribuidora, sin cifras de ninguna.',
    'config/vad/tdr_vad_2026.json':
        '108 (S3pp): registro de los TdR del VAD de Osinergmin (RCD 174-2025-OS/CD y RCD 033-2026-OS/CD) '
        'con sus reglas citadas; la relación de empresas no se copia: el grupo lo declara cada perfil.',
    'config/vad/tdr_vad_2026_resultados.json':
        '108 (S3pp): conceptos, fórmulas y listas de los numerales 6.11, 7.5, 8 y 9 y del anexo 3 de los '
        'mismos TdR de Osinergmin, con su cita literal; ninguna regla de una empresa.',
    # REBASE-PUNTA sobre G3+G4: los tres que añade la línea VAD, por su nombre (sustituyen al comodín de VAD-CAL).
    'config/vad/tdr_vad_2026_anexo4.json':
        '108 (VAD-CAR T4): Anexo N° 4 «Estudio de Caracterización de la Carga» de los mismos TdR del VAD de '
        'Osinergmin (RCD 033-2026-OS/CD), con sus reglas citadas; ninguna regla de una empresa.',
    'config/vad/tdr_vad_2026_calidad.json':
        '108 (VAD-CAL): criterio del numeral 6.11 y Cuadros 21, 22 y 23 de los mismos TdR del VAD de '
        'Osinergmin (RCD 033-2026-OS/CD), con su cita literal; ninguna regla de una empresa.',
    'config/vad/tdr_vad_2026_etapas.json':
        '108 (T40, RF-39): las etapas del estudio del numeral 4.1 (numerales 4.1.1 a 4.1.4) de los mismos TdR del VAD '
        'de Osinergmin (amplía tdr-vad-2026-anexo-r033), con su cita literal; ninguna regla de una empresa.',
    'config/vad/tdr_vad_2026_requisitos.json':
        '108 (VAD-REQ): requisitos y cuadros de V11 (numeral 6.11) y V12 (6.8.3, 6.13, 6.14 y 6.15) de los '
        'mismos TdR del VAD de Osinergmin (RCD 033-2026-OS/CD); ninguna regla de una empresa.',
    # E1 (línea VAD sobre la punta de D): los cuatro que añaden VAD-A6, VAD-A7 y VAD-A5U, por su nombre.
    'config/vad/anexo5_urbano.json':
        '108 (VAD-A5U): Anexo N° 5 «Modelo Geométrico para la Optimización de Redes Eléctricas Urbanas» de los '
        'mismos TdR del VAD de Osinergmin (amplía tdr-vad-2026-anexo-r033), con su cita; ninguna regla de una empresa.',
    'config/vad/anexo6_rural.json':
        '108 (VAD-A6 T5): Anexo N° 6 «Modelo Geo-referenciado para la Optimización de Redes Eléctricas Rurales» de '
        'los mismos TdR del VAD de Osinergmin (amplía tdr-vad-2026-anexo-r033), con su cita; ninguna regla de una empresa.',
    'config/vad/anexo7_coym.json':
        '108 (VAD-A7): Anexo N° 7 «Metodología de Costos de Operación y Mantenimiento» y numerales 6.9 de los mismos '
        'TdR del VAD de Osinergmin (amplía tdr-vad-2026-anexo-r033), con su cita; ninguna regla de una empresa.',
    'config/vad/ds_018_2020_em_rlger.json':
        '108 (VAD-A6 T7): Reglamento de la Ley General de Electrificación Rural (DS 018-2020-EM, modificado por el '
        'DS 003-2026-EM), que el costeo del SER de los TdR del VAD de Osinergmin usa para el FFR; norma nacional, '
        'igual para toda distribuidora, con su cita; ninguna regla de una empresa.',
    'config/vnr/anexo2_codigos.json':
        '108 (VNR-232, RF-20): Anexo 2 «Lista de Códigos VNR» y tablas 9 y 11 del Anexo 3 de la Guía del VNR de '
        'Osinergmin (RCD 232-2017-OS/CD), sacados del PDF oficial por su generador con la huella del texto; norma pública del regulador.',
    'config/vnr/anexo5_formatos.json':
        '108 (VNR-232, RF-24): Anexo 5 «Formatos de Valorización y Metrados» de la Guía del VNR de Osinergmin (RCD 232-2017-OS/CD), '
        'sacado del PDF oficial por su generador; igual para toda distribuidora.',
    'config/vnr/anexo6_equivalencias.json':
        '108 (VNR-232, RF-20): Anexo 6 «Tablas de Equivalencia» de la Guía del VNR de Osinergmin (RCD 232-2017-OS/CD), del PDF '
        'oficial por su generador (la Tabla 14 por OCR); norma pública, ninguna regla de una empresa.',
    # cob2-vad (108 T75 a T77): las reglas citadas que faltaban para cubrir los TdR al 100 %.
    'config/vad/tdr_vad_2026_complementos.json':
        '108 (T75 a T77, RF-122 a RF-145): modalidad, Cuadros N° 10 y 11, etapas del SEA, acreditación de pilotos, '
        'expansión de pérdidas, Pfc y Pvc, incidencias del reajuste y plan SMI de los mismos TdR del VAD de Osinergmin '
        '(amplía tdr-vad-2026-anexo-r033), con su cita literal; ninguna regla de una empresa.',
    # 2026-12-08 (072:RF-116, 107:RF-5, 108:RF-81): el registro completo de los TdR del VAD y sus cargos adicionales,
    # y las matrices de cobertura de las cuatro normas: unidad por unidad de la norma, sin datos de una empresa.
    'config/vad/tdr_vad_2026_articulos.json':
        '108 (RF-81): todos los numerales, literales y anexos de los TdR del VAD de Osinergmin, generados por '
        'tools/registro_norma_completa.py desde la copia oficial con su huella; los nombres propios salen como [empresa].',
    'config/vad/tdr_vad_2026_cargos_adicionales.json':
        '108 (RF-88 a RF-95): las reglas citadas de la etapa III de los TdR del VAD de Osinergmin (factor de reajuste '
        'por calidad, plan SMI e innovación), con su cita literal; iguales para toda distribuidora.',
    'config/cobertura_normativa/pide.json':
        '072 (RF-116): matriz de cobertura de cada artículo, numeral y acápite de la Norma Criterios y Metodología del '
        'PIDE de Osinergmin, con su RF, su prueba y su código; ningún dato de una empresa.',
    'config/cobertura_normativa/pit.json':
        '107 (RF-5): matriz de cobertura de cada numeral y formato de la Norma Tarifas del PIT de Osinergmin (RCD '
        '217-2013-OS/CD), con su RF, su prueba y su código; ningún dato de una empresa.',
    'config/cobertura_normativa/vnr.json':
        '108 (RF-83): matriz de cobertura de cada artículo y anexo de la Guía del VNR de Osinergmin (RCD '
        '232-2017-OS/CD), con su RF, su prueba y su código; ningún dato de una empresa.',
    'config/cobertura_normativa/vad.json':
        '108 (RF-81): matriz de cobertura de cada numeral y anexo de los TdR del VAD de Osinergmin, con su RF, su '
        'prueba y su código; ningún dato de una empresa.',
    'config/vnr/guia_tablas.json':
        '108 (RF-96 a RF-108): Anexos 1, 3 (Tablas N° 7 a 31) y 4, art. 19.1 y arts. 45 a 49 de la Guía del VNR de '
        'Osinergmin (RCD 232-2017-OS/CD), sacados del texto oficial por tools/normativa/generar_vnr_anexo3_ine.py con su '
        'línea y su página; norma pública, igual para toda distribuidora (la Tabla N° 6 del Anexo 3, de empresas, no se copia).',
    'config/modulos/vinculos.json':
        '109 (RF-25, RF-26): la matriz de cómo se vinculan los módulos según la norma (qué comparten, qué es propio, qué '
        'entregan y qué consumen), con la cita de cada vínculo a las normas de Osinergmin, del MINEM y la LCE; universal, '
        'ningún dato de una empresa.',
}
_COMODIN = re.compile(r'[*?\[\]]')


def _admitido_por_razon(fichero: str) -> bool:
    """009:RF-14 — solo el nombre exacto, y solo si lleva su razón escrita."""
    return bool(GENERICOS_CON_RAZON.get(fichero, '').strip())


def test_config_sin_datos_de_una_empresa():
    """009:RF-14 — en config/ solo se versionan ejemplos, perfiles genéricos y perfiles de
    empresa con convenciones (los de config/perfiles, que comprueba 002:RF-35)."""
    salida = subprocess.run(['git', 'ls-files', 'config'], cwd=RAIZ, capture_output=True,
                            text=True, encoding='utf-8', check=True).stdout.split()
    # El contrato universal del PIDE es la norma de 2017, sin datos de ninguna empresa
    # (test_pide_dataset lo comprueba).
    # 086:RF-33, RF-34: la lista de lo que se entrega no es de ninguna empresa, y la de términos solo lleva huellas.
    # 086:RF-39 (L5): las vulnerabilidades aceptadas por escrito son de las librerías del lock, no de una empresa.
    # 107:RF-9 (T19b): el mapeo campo → celda es de los formatos de la Norma Tarifas, igual para toda empresa.
    # FIX-NOMBRES-HUELLAS: los sitios de los casos y los códigos VNR van por su huella, como los términos.
    # 100:RF-1: la matriz de aceptación solo nombra variables ${CSG_...}; sus valores van fuera de git.
    genericos = {'config/vnr_dgs_profile.json', 'config/pide_universal_2017.json', 'config/entrega.json',
                 'config/terminos_huellas.json', 'config/vulnerabilidades_justificadas.json',
                 'config/pit_mapeo_formatos.json', 'config/casos_de_prueba/sitios.json',
                 'config/vnr/codigos_empresa_vnr.json', 'config/aceptacion/matriz.json',
                 # 107:RF-227: qué clase de fuente alimenta cada hoja del F-100, por patrones de los formatos de la norma.
                 'config/pit_f100_fuentes.json'}
    malos = [f for f in salida if '.example.' not in f and f not in genericos
             and not (f.startswith('config/perfiles/') and f.endswith('.json'))
             # 020:RF-63: las fichas NTP 370.400 son del conversor (norma técnica nacional), no de una empresa.
             and not (f.startswith('config/fichas/') and f.endswith('.json'))
             # 107:RF-11: el registro normativo transcribe normas públicas del regulador, no datos de una empresa.
             and not (f.startswith('config/normativa/') and f.endswith('.json'))
             # 089:RF-125, RF-127: los feriados del país y las cifras de PBI y población del INEI son públicos, con su
             # fuente en cada fila; los elige el perfil, no son datos de una empresa.
             and not (f.startswith('config/calendarios/') and f.endswith('.csv'))
             and not (f.startswith('config/exogenas/') and f.endswith('/registro_anual.xlsx'))
             # 108 (FIX-108a): el Anexo 2 y los TdR del VAD, por su nombre exacto y con su razón.
             and not _admitido_por_razon(f)
             # 086:RF-44: textos de licencia de terceros y preguntas del maestro sobre los manuales: no son de una empresa.
             and not f.startswith(('config/licencias_terceros/', 'config/pregunta_entregada/'))]
    assert not malos, f'config/ con datos de una empresa en git: {malos}'


def _transcribe_una_norma(datos) -> bool:
    """Un JSON con esquema propio que cita su acto, sus normas o la norma que amplía."""
    if not isinstance(datos, dict) or not datos.get('esquema'):
        return False
    fuente = datos.get('fuente')
    return bool(datos.get('normas') or datos.get('amplia') or (isinstance(fuente, dict) and fuente.get('acto')))


def test_config_genericos_con_razon():
    """009:RF-14 (FIX-108a) — una norma transcrita en config/ fuera de config/normativa/ se admite por su
    nombre exacto y con su razón; el fichero está en git y no lleva ningún término de una empresa según el
    detector de la entrega (086:RF-33: perfiles excluidos y huellas en git)."""
    en_git = subprocess.run(['git', 'ls-files', 'config'], cwd=RAIZ, capture_output=True,
                            text=True, encoding='utf-8', check=True).stdout.split()
    normas = sorted(f for f in en_git if f.endswith('.json') and not f.startswith('config/normativa/')
                    and _transcribe_una_norma(json.loads((RAIZ / f).read_text(encoding='utf-8'))))
    sin_razon = [f for f in normas if not _admitido_por_razon(f)]
    assert not sin_razon, f'norma transcrita en config/ sin su nombre y su razón: {sin_razon}'
    ce = cargar_herramienta('comprobar_entrega.py')
    terminos = ce.cargar_terminos(RAIZ)
    for f, razon in GENERICOS_CON_RAZON.items():
        assert not _COMODIN.search(f), f'comodín en la lista blanca: {f}'
        assert f in en_git, f'genérico que no está en git: {f}'
        assert 'Osinergmin' in razon and len(razon.split()) >= 12, f'razón insuficiente: {f}'
        texto = (RAIZ / f).read_text(encoding='utf-8')
        hallazgos = ce.buscar_en_texto(f, texto, terminos)
        assert not hallazgos, f'{f}: términos de empresa ({sorted({h.categoria for h in hallazgos})})'
        # El detector sí ve un nombre de empresa escrito en ese mismo texto.
        con_nombre = ce.Terminos()
        con_nombre.anadir('Compania Ejemplo Distribuidora', 'empresa')
        assert ce.buscar_en_texto(f, texto + '\n"empresa": "Compañía Ejemplo Distribuidora"\n', con_nombre), f


def test_config_generico_con_nombre_de_empresa_rechazado():
    """009:RF-14 (FIX-108a) — la lista blanca no es un comodín: el nombre exacto entra; el mismo fichero
    con el nombre de una empresa, otro de la misma carpeta o un patrón, no."""
    for f in ('config/vad/anexo2_formatos.json', 'config/vad/tdr_vad_2026.json',
              'config/vad/tdr_vad_2026_resultados.json'):
        assert _admitido_por_razon(f), f'el Anexo 2 o el TdR del VAD no está admitido: {f}'
        raiz, extension = f.rsplit('.', 1)
        for otro in (f'{raiz}_compania_ejemplo.{extension}', f'{raiz}.{extension}.bak',
                     f.rsplit('/', 1)[0] + '/otro.json', f.rsplit('/', 1)[0] + '/*.json'):
            assert not _admitido_por_razon(otro), f'admitido sin nombre exacto: {otro}'


_RUTAS = {'get', 'post', 'put', 'delete', 'patch', 'websocket', 'on_event', 'exception_handler', 'middleware'}


def test_sin_definiciones_que_nada_use():
    """009:RF-15 — cada función o clase de nivel superior de src/ la usa algo."""
    salida = subprocess.run(['git', 'ls-files', 'src', 'tools', 'tests', 'frontend/src'], cwd=RAIZ,
                            capture_output=True, text=True, encoding='utf-8', check=True).stdout.split()
    textos = {f: (RAIZ / f).read_text(encoding='utf-8', errors='replace')
              for f in salida if f.endswith(('.py', '.ts', '.tsx')) and (RAIZ / f).is_file()}
    todo = '\n'.join(textos.values())
    # 009:RF-15: contar palabras una vez conserva el criterio, evitando recorrer
    # todo el repositorio por cada definición (varios minutos tras integrar IA).
    apariciones = Counter(re.findall(r'\b\w+\b', todo))
    muertas = []
    for f, texto in textos.items():
        if not (f.startswith('src/') and f.endswith('.py')):
            continue
        for n in ast.parse(texto).body:
            if not isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) or n.name.startswith('__'):
                continue
            if any(isinstance(d, ast.Call) and getattr(d.func, 'attr', '') in _RUTAS for d in n.decorator_list):
                continue
            # La definición cuenta una vez; cualquier otra aparición es un uso.
            if apariciones[n.name] <= 1:
                muertas.append(f'{f}:{n.lineno} {n.name}')
    assert not muertas, f'Sin uso: {muertas}'

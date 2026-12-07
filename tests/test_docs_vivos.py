"""009:RF-16 — todo fichero versionado de docs/ lo alcanza algo vivo: el código, una prueba, una spec, un manual o una
configuración, directamente o por una cadena de citas.

El 2026-11-24 la auditoría de limpieza halló 50 documentos históricos que solo se citaban entre sí o desde tareas cerradas.
Se retiraron (sus citas apuntan a git); esta prueba impide que vuelva a entrar un documento huérfano.
"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
#: Lo vivo por sí mismo: el producto, sus pruebas, sus specs, los manuales y lo que el código lee por carpeta.
RAICES = ('src/', 'tools/', 'tests/', 'tests_ml/', 'frontend/', '.githooks/', '.github/', 'pyproject.toml', 'instalador/',
          'run_gui.bat', 'specs/', 'CLAUDE.md', 'README.md', '.claude/', 'config/', 'docs/MANUAL_', 'docs/ARQUITECTURA.md',
          'docs/constitution.md', 'docs/procedimientos/', 'docs/regresiones/', 'docs/architecture/', 'input/')
#: Generados: no hacen vivo a nada por citarlo (repiten el inventario entero).
GENERADOS = {'CODIGO_FUENTE.md', 'docs/ARQUITECTURA_CATALOGO.md', 'specs/README.md'}
BINARIOS = {'.png', '.jpg', '.pdf', '.ico', '.xlsx', '.woff2', '.gz', '.zip', '.parquet', '.npz'}


def _versionados() -> list[str]:
    salida = subprocess.run(['git', '-C', str(RAIZ), 'ls-files', '-z'], capture_output=True, check=True).stdout
    return [f for f in salida.decode('utf-8').split('\0') if f]


def _claves(f: str) -> set[str]:
    base = os.path.basename(f)
    raiz = os.path.splitext(base)[0]
    return {f, base} | ({raiz} if len(raiz) > 12 else set())


def test_009_rf16_ningun_fichero_de_docs_huerfano():
    ficheros = _versionados()
    textos = {}
    for f in ficheros:
        if f in GENERADOS or os.path.splitext(f)[1].lower() in BINARIOS:
            continue
        ruta = RAIZ / f
        try:
            if ruta.stat().st_size < 5_000_000:
                textos[f] = ruta.read_text(encoding='utf-8', errors='ignore')
        except OSError:
            pass
    vivo = {f for f in ficheros if f.startswith(RAICES)}
    pendientes = [f for f in ficheros if f.startswith('docs/') and f not in vivo]
    cambio = True
    while cambio:
        cambio = False
        for f in pendientes:
            if f in vivo:
                continue
            claves = _claves(f)
            if any(g != f and any(k in textos.get(g, '') for k in claves) for g in vivo):
                vivo.add(f)
                cambio = True
    huerfanos = sorted(f for f in pendientes if f not in vivo)
    assert huerfanos == [], f'documentos que no alcanza nada vivo (009:RF-16): {huerfanos}'


#: 009:RF-17: los conjuntos y resultados de evaluación, por la spec que los mide; los candados, aparte.
EVALUACIONES = 'docs/evaluaciones/'
CANDADOS = 'docs/candados/'


def _sellado(nombre: str) -> bool:
    """Lo que la lectura del asistente trata como sellado (077:RF-54): la misma lista, para no tener dos."""
    import fnmatch

    from convertersmartgrid.aplicacion.asistente.lectura_proyecto import SELLADOS

    return any(fnmatch.fnmatchcase(nombre.casefold(), p) for p in SELLADOS)


def json_sueltos(ficheros: list[str], textos: dict[str, str]) -> list[str]:
    """Los JSON de la raíz de `docs/` que no ancla ningún sellado de `docs/evaluaciones/` citándolos por su ruta.

    Un sellado no se reescribe (su huella es la medida): si cita `docs/<nombre>`, ese fichero se queda donde lo cita.
    Caso real (2026-12-06): `CONJUNTO_ABSTENCION_CALIBRACION_077.json` nombra `docs/CONJUNTO_MAESTRO_CALIBRACION_077.json`
    en `ampliada_por_el_maestro`."""
    sellados = [f for f in ficheros if f.startswith(EVALUACIONES) and _sellado(f.rsplit('/', 1)[-1])]
    raiz = [f for f in ficheros if f.count('/') == 1 and f.startswith('docs/') and f.casefold().endswith('.json')]
    return sorted(f for f in raiz if not any(f in textos.get(s, '') for s in sellados))


def test_009_rf18_ningun_json_de_evaluacion_suelto_en_la_raiz_de_docs():
    """009:RF-17, RF-18 — en la raíz de `docs/` van los manuales; los JSON de evaluación, en `docs/evaluaciones/<spec>/`,
    y los candados `*_LOCK.json`, en `docs/candados/`. El 2026-12-06 había 37 JSON mezclados con los manuales."""
    ficheros = _versionados()
    textos = {f: (RAIZ / f).read_text(encoding='utf-8', errors='ignore') for f in ficheros
              if f.startswith(EVALUACIONES) and (RAIZ / f).is_file()}
    sueltos = json_sueltos(ficheros, textos)
    assert sueltos == [], f'JSON sueltos en la raíz de docs/ (009:RF-18): {sueltos}'
    candados = sorted(f for f in ficheros if f.startswith('docs/') and f.endswith('_LOCK.json') and not f.startswith(CANDADOS))
    assert candados == [], f'candados fuera de {CANDADOS} (009:RF-17): {candados}'
    specs = {p.name[:3] for p in (RAIZ / 'specs').iterdir() if p.is_dir()}
    sin_spec = sorted(f for f in ficheros if f.startswith(EVALUACIONES) and f.split('/')[2] not in specs)
    assert sin_spec == [], f'evaluaciones fuera de una carpeta docs/evaluaciones/<spec>/ que exista (009:RF-17): {sin_spec}'


def test_009_rf18_un_json_suelto_se_nombra_y_el_anclado_por_un_sellado_se_queda():
    """009:RF-18 — la comprobación nombra un JSON nuevo en la raíz, y deja el que un sellado cita por su ruta."""
    ficheros = ['docs/MANUAL_DE_USO.md', 'docs/EVALUACION_X_099.json', 'docs/CONJUNTO_ANCLADO_099.json',
                'docs/evaluaciones/099/CONJUNTO_SELLADO_099.json', 'docs/evaluaciones/099/notas.json']
    textos = {'docs/evaluaciones/099/CONJUNTO_SELLADO_099.json': '{"fichero": "docs/CONJUNTO_ANCLADO_099.json"}',
              'docs/evaluaciones/099/notas.json': '{"fichero": "docs/EVALUACION_X_099.json"}'}
    assert json_sueltos(ficheros, textos) == ['docs/EVALUACION_X_099.json']

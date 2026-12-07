"""022:RF-124: ``tools/sistema_web.py`` usa el paquete de su propio árbol, nunca el instalado de otro checkout.

Pisco, 2026-12-07: lanzado desde un worktree sin ``PYTHONPATH``, el guion importó el ``src`` del árbol principal (instalado
en modo editable en el ``.venv``), una revisión anterior a la migración de los datos (065:RF-34). Buscó las
calibraciones en la carpeta de ejecución vieja, dio SI112 por «nunca calibrado» un minuto después de calibrarlo y lo
recalibró otra vez antes de «Con proyecto».
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
GUION = RAIZ / 'tools' / 'sistema_web.py'


def test_022_rf124_el_guion_carga_el_paquete_de_su_arbol(tmp_path):
    codigo = (
        'import importlib.util, sys\n'
        f'spec = importlib.util.spec_from_file_location("sistema_web_prueba", {str(GUION)!r})\n'
        'modulo = importlib.util.module_from_spec(spec)\n'
        'spec.loader.exec_module(modulo)\n'
        'import convertersmartgrid\n'
        'print(convertersmartgrid.__file__)\n')
    entorno = {k: v for k, v in os.environ.items() if k != 'PYTHONPATH'}
    salida = subprocess.run([sys.executable, '-c', codigo], cwd=tmp_path, env=entorno, capture_output=True,
                            text=True, timeout=300)
    assert salida.returncode == 0, salida.stderr[-2000:]
    cargado = Path(salida.stdout.strip().splitlines()[-1]).resolve()
    assert cargado.is_relative_to((RAIZ / 'src').resolve()), f'cargó {cargado}, no el de {RAIZ}'

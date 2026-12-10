"""086:RF-186 — cada paquete de terceros que importa ``src/`` está declarado, y por ello lo instala el instalador.

El 2026-12-09 se importaban matplotlib (mapas de densidad del PIT y del PIDE) y scikit-learn (modelo de obras) sin que
ningún requisito los declarara: el entorno de desarrollo los tenía por otra vía y la suite pasaba, pero el lock del
núcleo, que es lo que instala el instalador, no los traía. Los motores de flujo del motor abierto vivían solo en una
carpeta de desarrollo.

Un ``import`` dentro de un ``try`` que captura ``ImportError`` es opcional a propósito (el ejecutor del asistente con
``httpx``) y no cuenta. Se lee con ``ast``, sin importar el producto.
"""
from __future__ import annotations

import ast
import re
import sys
import tomllib
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]

#: El nombre que se importa y el de su distribución, cuando no coinciden y el paquete puede no estar instalado aquí
#: (la integración continua no instala los motores ni torch).
DISTRIBUCION = {
    'PIL': 'pillow', 'cv2': 'opencv-python', 'docx': 'python-docx', 'yaml': 'pyyaml', 'sklearn': 'scikit-learn',
    'dss': 'dss-python', 'lightsim2grid_cpp': 'lightsim2grid', 'python_calamine': 'python-calamine',
    'sb3_contrib': 'sb3-contrib', 'torch_geometric': 'torch-geometric', 'huggingface_hub': 'huggingface-hub',
    'sentence_transformers': 'sentence-transformers', 'power_grid_model': 'power-grid-model',
}
#: Lo que no es de terceros aunque no esté en la biblioteca estándar: el propio paquete y la API de DIgSILENT, que
#: viene con el programa de DIgSILENT y no se instala con pip.
PROPIOS = {'convertersmartgrid', 'vnr_etl', 'powerfactory', '__future__'}


def _normal(nombre: str) -> str:
    return re.sub(r'[-_.]+', '-', nombre).lower()


def _nombres_de(lineas) -> set[str]:
    salida = set()
    for linea in lineas:
        linea = linea.split('#')[0].strip()
        if linea and not linea.startswith('-'):
            salida.add(_normal(re.split(r'[<>=!~;\[ @]', linea, maxsplit=1)[0]))
    return salida


def declarados() -> tuple[set[str], set[str]]:
    """Los del núcleo (``requirements.txt`` y las dependencias de ``pyproject``) y los de los grupos opcionales."""
    proyecto = tomllib.loads((RAIZ / 'pyproject.toml').read_text(encoding='utf-8'))['project']
    nucleo = _nombres_de((RAIZ / 'requirements.txt').read_text(encoding='utf-8').splitlines())
    nucleo |= _nombres_de(proyecto.get('dependencies', []))
    opcionales = set()
    for grupo, lista in proyecto.get('optional-dependencies', {}).items():
        if grupo != 'dev':
            opcionales |= _nombres_de(lista)
    for req in RAIZ.glob('requirements-*.txt'):
        opcionales |= _nombres_de(req.read_text(encoding='utf-8').splitlines())
    return nucleo, opcionales


def _capturan_importerror(nodo: ast.Try) -> bool:
    for h in nodo.handlers:
        tipos = h.type.elts if isinstance(h.type, ast.Tuple) else [h.type]
        if h.type is None or any(isinstance(t, ast.Name) and t.id in ('ImportError', 'ModuleNotFoundError', 'Exception')
                                 for t in tipos):
            return True
    return False


def importados_de_terceros() -> dict[str, set[str]]:
    """Cada paquete de terceros importado por ``src/``, fuera de un ``try`` que lo hace opcional, con quién lo importa."""
    usos: dict[str, set[str]] = {}
    for p in (RAIZ / 'src').rglob('*.py'):
        arbol = ast.parse(p.read_text(encoding='utf-8'))
        opcionales = {id(n) for t in ast.walk(arbol) if isinstance(t, ast.Try) and _capturan_importerror(t)
                      for cuerpo in t.body for n in ast.walk(cuerpo)}
        for n in ast.walk(arbol):
            if id(n) in opcionales:
                continue
            if isinstance(n, ast.Import):
                nombres = [a.name for a in n.names]
            elif isinstance(n, ast.ImportFrom) and not n.level and n.module:
                nombres = [n.module]
            else:
                continue
            for x in nombres:
                raiz = x.split('.')[0]
                if raiz in sys.stdlib_module_names or raiz in PROPIOS:
                    continue
                usos.setdefault(raiz, set()).add(p.relative_to(RAIZ).as_posix())
    return usos


def _distribucion(modulo: str) -> str:
    if modulo in DISTRIBUCION:
        return DISTRIBUCION[modulo]
    from importlib.metadata import packages_distributions
    dists = packages_distributions().get(modulo)
    return dists[0] if dists else modulo


def test_086_rf186_todo_lo_que_importa_src_esta_declarado():
    """086:RF-186 — lo que falte se nombra con el fichero que lo importa."""
    nucleo, opcionales = declarados()
    faltan = {m: sorted(f)[:3] for m, f in importados_de_terceros().items()
              if _normal(_distribucion(m)) not in nucleo | opcionales}
    assert not faltan, ('Paquetes que importa src/ y que ningún requisito declara (el instalador no los instalaría): '
                        f'{faltan}. Añádalos a requirements.txt y al extra de pyproject.toml, y regenere el lock.')


def test_086_rf186_lo_del_nucleo_esta_en_el_lock_que_instala_el_instalador():
    """086:RF-186 — lo declarado en ``requirements.txt`` está en ``requirements-nucleo.lock``, salvo lo de las pruebas."""
    import json
    fuera = {_normal(n) for n in json.loads((RAIZ / 'config' / 'entrega.json').read_text(encoding='utf-8'))
             ['candidato']['fuera_del_nucleo']}
    lock = {_normal(n) for n in re.findall(r'^([A-Za-z0-9._-]+)==', (RAIZ / 'requirements-nucleo.lock')
                                            .read_text(encoding='utf-8'), flags=re.M)}
    nucleo, _ = declarados()
    # pytest viene de requirements.txt para el desarrollo; el programa instalado no lo lleva (086:RF-36).
    faltan = sorted(n for n in nucleo - fuera - {'pytest'} if n not in lock and n != 'pyodbc')
    assert not faltan, f'Declarados en requirements.txt y ausentes del lock del núcleo: {faltan}. Regenere el lock.'
    assert {'matplotlib', 'scikit-learn', 'power-grid-model', 'lightsim2grid', 'dss-python'} <= lock


def test_086_rf186_el_escaner_respeta_los_imports_opcionales():
    """086:RF-186 — un ``import`` protegido por ``except ImportError`` no cuenta como dependencia obligatoria."""
    arbol = ast.parse('try:\n    import httpx\nexcept ImportError:\n    pass\n')
    intento = next(n for n in ast.walk(arbol) if isinstance(n, ast.Try))
    assert _capturan_importerror(intento)
    assert 'httpx' not in importados_de_terceros()

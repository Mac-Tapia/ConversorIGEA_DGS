"""009:RF-19 — ningún módulo de ``src/`` sin un camino desde un punto de entrada del conversor.

El 2026-12-09 se encontraron 31 módulos que solo importaban las pruebas: la escalera y las obras aprobadas del PIT, el
balance y el COyM del VAD, la puerta de control de los agentes, entre otros. Cada uno tenía sus pruebas en verde y
ningún flujo lo llamaba, así que la suite «pasaba» con trabajo que el operador nunca veía. La regla de 009:RF-15
mira funciones sueltas dentro de un módulo; esta mira el módulo entero: tiene que alcanzarse, por importación, desde la
web, la CLI, un entry-point declarado, una herramienta de ``tools/`` o el cuaderno de Colab.

Se lee con ``ast``, sin importar nada: la prueba no carga FastAPI ni torch.
"""
from __future__ import annotations

import ast
import functools
import json
import tomllib
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
SRC = RAIZ / 'src'
PAQUETE = 'convertersmartgrid'


def _nombre(p: Path) -> str:
    partes = list(p.relative_to(SRC).with_suffix('').parts)
    if partes[-1] == '__init__':
        partes = partes[:-1]
    return '.'.join(partes)


MODULOS = {_nombre(p): p for p in (SRC / PAQUETE).rglob('*.py')}
#: Ruta relativa de cada módulo con barras normales, para reconocer las herramientas que lo leen como fichero.
RUTAS = {p.relative_to(SRC / PAQUETE).as_posix(): m for m, p in MODULOS.items()}


def _resolver(nombres: set[str]) -> set[str]:
    """El módulo más largo que nombra cada importación, con sus paquetes padres (también se ejecutan)."""
    salida = set()
    for x in nombres:
        partes = x.split('.')
        for i in range(len(partes), 0, -1):
            candidato = '.'.join(partes[:i])
            if candidato in MODULOS:
                salida.add(candidato)
                salida.update('.'.join(partes[:j]) for j in range(1, i) if '.'.join(partes[:j]) in MODULOS)
                break
    return salida


#: El mismo texto da siempre lo mismo: sin memoria, el cierre de cada herramienta volvía a leer medio paquete y
#: ``test_009_rf21`` pasaba de los 40 s (2026-12-19). Quien lo llama no modifica el conjunto.
@functools.lru_cache(maxsize=None)
def _importados(texto: str, modulo: str | None = None, es_paquete: bool = False) -> set[str]:
    try:
        arbol = ast.parse(texto)
    except SyntaxError:
        return set()
    nombres: set[str] = set()
    for n in ast.walk(arbol):
        if isinstance(n, ast.Import):
            nombres.update(a.name for a in n.names)
        elif isinstance(n, ast.ImportFrom):
            if n.level and modulo:
                base = modulo.split('.')
                if not es_paquete:
                    base = base[:-1]
                if n.level > 1:
                    base = base[:len(base) - (n.level - 1)]
                prefijo = '.'.join(base + ([n.module] if n.module else []))
            else:
                prefijo = n.module or ''
            nombres.add(prefijo)
            nombres.update(f'{prefijo}.{a.name}' for a in n.names)
        elif isinstance(n, ast.Constant) and isinstance(n.value, str):
            v = n.value
            if v.startswith(PAQUETE + '.'):                      # importlib, registros por cadena, `-m`
                nombres.add(v.split(':')[0])
            elif v.endswith('.py'):                              # una herramienta que lee el módulo como fichero
                for ruta, m in RUTAS.items():
                    if v.replace('\\', '/').endswith(ruta) and '/' in v.replace('\\', '/'):
                        nombres.add(m)
    return nombres


def _entradas() -> set[str]:
    entradas: set[str] = set()
    for carpeta in ('tools', 'colab'):
        for p in (RAIZ / carpeta).rglob('*.py') if (RAIZ / carpeta).is_dir() else ():
            entradas |= _resolver(_importados(p.read_text(encoding='utf-8', errors='replace')))
    for cuaderno in (RAIZ / 'notebooks').glob('*.ipynb'):
        celdas = json.loads(cuaderno.read_text(encoding='utf-8')).get('cells', [])
        codigo = '\n'.join(''.join(c.get('source', [])) for c in celdas if c.get('cell_type') == 'code')
        # Las celdas llevan órdenes de la consola («!pip»): se leen línea a línea las que son Python.
        for linea in codigo.splitlines():
            entradas |= _resolver(_importados(linea.strip()))
    proyecto = tomllib.loads((RAIZ / 'pyproject.toml').read_text(encoding='utf-8'))['project']
    declarados = list(proyecto.get('scripts', {}).values())
    for grupo in proyecto.get('entry-points', {}).values():
        declarados += list(grupo.values())
    entradas |= _resolver({d.split(':')[0] for d in declarados})
    entradas |= {m for m in MODULOS if m.endswith('__main__')}
    return entradas


def _alcanzados() -> set[str]:
    vistos: set[str] = set()
    pendientes = list(_entradas())
    while pendientes:
        m = pendientes.pop()
        if m in vistos:
            continue
        vistos.add(m)
        p = MODULOS[m]
        pendientes.extend(_resolver(_importados(p.read_text(encoding='utf-8'), m, p.name == '__init__.py')) - vistos)
    return vistos


def test_009_rf19_todo_modulo_de_src_se_alcanza_desde_un_punto_de_entrada():
    """009:RF-19 — un módulo que solo importan las pruebas es un flujo suelto: se engancha a su flujo o se retira."""
    huerfanos = sorted(set(MODULOS) - _alcanzados())
    assert not huerfanos, ('Módulos de src/ que ningún punto de entrada alcanza (ni la web, ni la CLI, ni un entry-point, '
                           'ni tools/, ni el cuaderno): engánchelos al flujo que los pide su spec o retírelos.\n  '
                           + '\n  '.join(huerfanos))


def test_009_rf19_el_escaner_ve_las_vias_indirectas(tmp_path):
    """009:RF-19 — la importación relativa, la cadena con el nombre del módulo y la ruta del fichero cuentan como uso."""
    assert 'convertersmartgrid.dominio' in _resolver(_importados('from convertersmartgrid.dominio import x'))
    relativos = _importados('from ..dominio import contratos_modulos', 'convertersmartgrid.adaptadores.algo')
    assert 'convertersmartgrid.dominio.contratos_modulos' in _resolver(relativos)
    assert 'convertersmartgrid.dominio.contratos_modulos' in _importados("S + 'dominio/contratos_modulos.py'")
    assert 'convertersmartgrid.presentacion.web.app' in _resolver(
        _importados("importlib.import_module('convertersmartgrid.presentacion.web.app')"))
    assert not _importados("x = 'contratos_modulos.py'"), 'un nombre suelto, sin carpeta, no es una ruta del paquete'

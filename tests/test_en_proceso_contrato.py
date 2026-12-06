"""Cada función que la web corre en el proceso de un trabajo acepta ``progreso``, ``log`` y ``cancelado`` (027:RF-25).

``JobContext.en_proceso`` se los pasa siempre. El 05-12, «Con proyecto» de un sistema real cayó en su primer paso porque
``pronosticar_estudio`` (031) solo aceptaba ``log``: el TypeError no lo atrapaba nada y tumbaba el trabajo entero,
antes de llegar a DIgSILENT. Esta comprobación lee las llamadas del código y no deja entrar otra igual.
"""
from __future__ import annotations

import ast
import importlib
import inspect
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
WEB = RAIZ / 'src' / 'convertersmartgrid' / 'presentacion' / 'web'
PAQUETE = 'convertersmartgrid.presentacion.web'
#: Llamada → posición de la función entre sus argumentos.
LLAMADAS = {'en_proceso': 0, '_en_proceso_con_reintento': 3}
INYECTADOS = ('progreso', 'log', 'cancelado')


def _modulo_absoluto(nodo: ast.ImportFrom) -> str:
    if not nodo.level:
        return nodo.module or ''
    base = PAQUETE.split('.')[: len(PAQUETE.split('.')) - nodo.level + 1]
    return '.'.join(base + ([nodo.module] if nodo.module else []))


def _importados(arbol: ast.AST) -> dict[str, tuple[str, str | None]]:
    """Nombre local → (módulo, atributo), de todos los ``import`` del fichero, también los de dentro de funciones."""
    nombres: dict[str, tuple[str, str | None]] = {}
    for nodo in ast.walk(arbol):
        if isinstance(nodo, ast.ImportFrom):
            modulo = _modulo_absoluto(nodo)
            for a in nodo.names:
                nombres[a.asname or a.name] = (modulo, a.name)
        elif isinstance(nodo, ast.Import):
            for a in nodo.names:
                nombres[a.asname or a.name.split('.')[0]] = (a.name, None)
    return nombres


def _funciones_en_proceso() -> list[tuple[str, int, object]]:
    halladas = []
    for fichero in sorted(WEB.glob('*.py')):
        arbol = ast.parse(fichero.read_text(encoding='utf-8'))
        importados = _importados(arbol)
        propio = f'{PAQUETE}.{fichero.stem}'
        for nodo in ast.walk(arbol):
            if not isinstance(nodo, ast.Call):
                continue
            nombre = nodo.func.attr if isinstance(nodo.func, ast.Attribute) else getattr(nodo.func, 'id', None)
            pos = LLAMADAS.get(nombre)
            if pos is None or len(nodo.args) <= pos or isinstance(nodo.args[pos], ast.Starred):
                continue
            fn = nodo.args[pos]
            if isinstance(fn, ast.Name) and fn.id in {'fn', 'funcion'}:
                continue                                  # el propio envoltorio que la reenvía
            if isinstance(fn, ast.Attribute) and isinstance(fn.value, ast.Name) and fn.value.id in importados:
                modulo, attr = importados[fn.value.id]
                objetivo = getattr(importlib.import_module(modulo if attr is None else f'{modulo}.{attr}'), fn.attr)
            elif isinstance(fn, ast.Name) and fn.id in importados:
                modulo, attr = importados[fn.id]
                objetivo = getattr(importlib.import_module(modulo), attr)
            elif isinstance(fn, ast.Name):
                objetivo = getattr(importlib.import_module(propio), fn.id)
            else:
                raise AssertionError(f'{fichero.name}:{nodo.lineno}: no se sabe qué función corre en el proceso')
            halladas.append((fichero.name, nodo.lineno, objetivo))
    return halladas


def test_027_rf25_lo_que_corre_en_proceso_acepta_progreso_log_y_cancelado():
    halladas = _funciones_en_proceso()
    assert any(getattr(f, '__name__', '') == 'pronosticar_estudio' for _, _, f in halladas), 'la búsqueda no ve la llamada de la 031'
    faltan = []
    for fichero, linea, fn in halladas:
        params = inspect.signature(fn).parameters
        if any(p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values()):
            continue
        sin = [k for k in INYECTADOS if k not in params]
        if sin:
            faltan.append(f'{fichero}:{linea} {fn.__module__}.{fn.__name__} sin {", ".join(sin)}')
    assert not faltan, 'funciones que el trabajo no puede correr:\n' + '\n'.join(faltan)


def test_027_rf25_031_rf36_la_proyeccion_corre_en_el_hijo_del_trabajo(tmp_path):
    """Lo mismo que hace ``en_proceso`` en su hijo: con los tres argumentos, la proyección ya no cae por su firma."""
    import queue
    import threading

    from convertersmartgrid.adaptadores import proyeccion_anual as pa
    from convertersmartgrid.presentacion.web.jobs import _en_hijo

    cola: queue.Queue = queue.Queue()
    _en_hijo(pa.pronosticar_estudio, (None,), dict(carpeta=tmp_path, proyecto='p', anio_base=2026, anio_corto=2030, anio_fin=2046),
             cola, threading.Event())
    tipo, valor = cola.get_nowait()
    assert not (tipo == 'error' and isinstance(valor, TypeError) and 'unexpected keyword' in str(valor)), valor

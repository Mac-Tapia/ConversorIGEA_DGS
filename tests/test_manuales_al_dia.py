"""086:RF-188 — los manuales del operador dicen lo que la web y el asistente hacen hoy.

Usuario, 2026-12-09: «el manual se actualiza antes de todo, según el conversor, para hacer el trabajo según el manual». Ese
día el manual del operador era del 28-11 y el de órdenes del 14-11: no nombraban la recalibración por año, el escaneo, la
escalera, los estudios regulatorios ni el entrenamiento en Colab, y ninguna de las tareas del asistente. Aquí lo que se
comprueba sale del código (las pestañas de ``App.tsx``, las tarjetas y los pasos numerados de ``frontend/src`` y el catálogo
``TAREAS``), no de una lista escrita a mano: una pestaña, un paso o una tarea nueva sin su línea en el manual hace fallar la
suite.
"""
from __future__ import annotations

import re
from pathlib import Path

from convertersmartgrid.aplicacion.asistente.tareas import TAREAS

RAIZ = Path(__file__).resolve().parents[1]
FRONTEND = RAIZ / 'frontend' / 'src'
OPERADOR = RAIZ / 'docs' / 'MANUAL_OPERADOR.md'
ORDENES = RAIZ / 'docs' / 'MANUAL_ORDENES.md'

#: Un paso numerado de la web: «2.1 · Libros de medición»; el título acaba donde empieza una expresión o un elemento.
_PASO = re.compile(r'<h[2-5][^>]*>\s*(\d+(?:\.\d+)*) · ([^<{]+)')
#: El título de una tarjeta; la de la entrada y la de los alimentadores llevan delante su número en un ``<span>``.
_TARJETA = re.compile(r'<h2[^>]*>\s*(?:<span className="step">\d+</span>\s*)?([^<{]+?)\s*</h2>')


def _fuentes() -> list[Path]:
    return sorted(p for p in FRONTEND.rglob('*.tsx') if '.test.' not in p.name and '__tests__' not in p.parts)


def pestanas() -> list[str]:
    """Las etiquetas de ``TABS`` en ``App.tsx``: lo que el operador lee en cada pestaña."""
    texto = (FRONTEND / 'app' / 'App.tsx').read_text(encoding='utf-8')
    bloque = re.search(r'const TABS = \[(.*?)\] as const;', texto, flags=re.S)
    assert bloque, 'App.tsx ya no declara TABS: actualice esta prueba'
    return re.findall(r"label: '([^']+)'", bloque.group(1))


def pasos() -> list[str]:
    """Cada paso numerado, como «N · título»."""
    salida = []
    for p in _fuentes():
        for num, titulo in _PASO.findall(p.read_text(encoding='utf-8')):
            salida.append(f'{num} · {" ".join(titulo.split())}')
    return sorted(set(salida))


def tarjetas() -> list[str]:
    salida = []
    for p in _fuentes():
        salida += [" ".join(t.split()) for t in _TARJETA.findall(p.read_text(encoding='utf-8')) if t.strip()]
    return sorted(set(salida))


def _normal(texto: str) -> str:
    return ' '.join(texto.split())


def test_se_sacan_del_codigo():
    """086:RF-188 — la extracción encuentra lo que la web enseña: si un cambio de forma la deja vacía, la prueba no prueba nada."""
    assert len(pestanas()) >= 10 and 'Cargas en DIgSILENT' in pestanas()
    assert {'1 · Proyecto de DIgSILENT', '2.1 · Libros de medición', '4.4 · Informes'} <= set(pasos())
    assert {'Entrada de datos', 'Alimentadores', 'Perfil de la empresa'} <= set(tarjetas())
    assert len(TAREAS) >= 50


def test_el_manual_del_operador_nombra_cada_pestana_tarjeta_y_paso():
    """086:RF-188 — cada pestaña, tarjeta y paso numerado de la web está en el manual del operador con su mismo texto."""
    manual = _normal(OPERADOR.read_text(encoding='utf-8'))
    faltan = [f'pestaña «{t}»' for t in pestanas() if f'«{t}»' not in manual]
    faltan += [f'tarjeta «{t}»' for t in tarjetas() if t not in manual]
    faltan += [f'paso «{p}»' for p in pasos() if p not in manual]
    assert not faltan, f'MANUAL_OPERADOR.md no nombra: {faltan}'


def test_el_manual_de_ordenes_trae_cada_tarea_del_asistente():
    """086:RF-188 — cada tarea del catálogo del asistente, por su nombre, en el manual de órdenes; y ninguna que ya no exista."""
    manual = ORDENES.read_text(encoding='utf-8')
    seccion = manual.split('## Órdenes del asistente', 1)
    assert len(seccion) == 2, 'MANUAL_ORDENES.md no trae «Órdenes del asistente»'
    cuerpo = seccion[1].split('\n## ', 1)[0]
    faltan = [t for t in TAREAS if f'`{t}`' not in cuerpo]
    assert not faltan, f'MANUAL_ORDENES.md no trae las tareas: {faltan}'
    citadas = set(re.findall(r'^\| `([a-z_0-9]+)` \|', cuerpo, flags=re.M))
    assert citadas <= set(TAREAS), f'el manual cita tareas que ya no existen: {sorted(citadas - set(TAREAS))}'


def test_los_manuales_no_citan_requisitos():
    """086:RF-188 — el texto del operador no cita requisitos ni specs (la misma regla que la web)."""
    cita = re.compile(r'RF-\d|\b\d{3}:RF|\(spec \d{3}\b')
    for ruta in (OPERADOR, ORDENES):
        assert not cita.search(ruta.read_text(encoding='utf-8')), ruta.name

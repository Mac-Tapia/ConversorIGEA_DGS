#!/usr/bin/env python
"""Genera ``docs/DEC_POMDP_CONVERSOR.md``: el conversor entero como Dec-POMDP, extraído del código (114:RF-150 a RF-156).

    python tools/generar_dec_pomdp.py (--escribir | --comprobar) [--raiz RAIZ]

Lee sin importar los guiones de DIgSILENT (``tools/*_pf.py`` y ``tools/pf_*.py``: los métodos de su API y los comandos
que ejecutan), las peticiones de la API de la web y el trabajo que lanza cada una, los motores abiertos, las obras y las
operaciones del oráculo, los orígenes de las correcciones de convergencia y los campos de la norma de la escalera; con
eso construye la tupla de ``dominio/dec_pomdp_conversor.py`` y la comprueba contra el código.

``--comprobar`` sale con 1 si la tupla y el código no casan o si el documento no es el que saldría ahora.
"""
from __future__ import annotations

import argparse
import ast
import sys
from collections.abc import Iterable
from pathlib import Path

_REPO = Path(__file__).resolve().parents[1]
if str(_REPO / 'src') not in sys.path:
    sys.path.insert(0, str(_REPO / 'src'))

DOC = Path('docs') / 'DEC_POMDP_CONVERSOR.md'
WEB = Path('src') / 'convertersmartgrid' / 'presentacion' / 'web'
SRC = Path('src') / 'convertersmartgrid'
#: Las funciones de la API de DIgSILENT cuyo primer argumento es una clase (``GetFromStudyCase('ComLdf')``).
CON_CLASE = ('GetFromStudyCase', 'CreateObject', 'GetContents', 'GetCalcRelevantObjects')


def _arbol(ruta: Path) -> ast.Module:
    return ast.parse(ruta.read_text(encoding='utf-8'))


def guiones_pf(raiz: Path) -> list[Path]:
    return sorted({*(raiz / 'tools').glob('*_pf.py'), *(raiz / 'tools').glob('pf_*.py')})


def operaciones_pf(rutas: Iterable[Path]) -> tuple[set[str], set[str]]:
    """Los métodos con mayúscula que llaman los guiones y las clases que piden por nombre."""
    metodos, clases = set(), set()
    for ruta in rutas:
        for n in ast.walk(_arbol(ruta)):
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr[:1].isupper():
                metodos.add(n.func.attr)
                if n.func.attr in CON_CLASE and n.args and isinstance(n.args[0], ast.Constant) \
                        and isinstance(n.args[0].value, str):
                    clase = n.args[0].value.split('.')[-1].split('*')[-1]
                    if clase:
                        clases.add(clase)
    return metodos, clases


def _constantes(nodo: ast.AST) -> list[str]:
    return [c.value for c in ast.walk(nodo) if isinstance(c, ast.Constant) and isinstance(c.value, str)]


def asignacion(ruta: Path, nombre: str) -> ast.AST | None:
    for n in _arbol(ruta).body:
        destinos = n.targets if isinstance(n, ast.Assign) else [n.target] if isinstance(n, ast.AnnAssign) else []
        if any(isinstance(d, ast.Name) and d.id == nombre for d in destinos) and n.value is not None:
            return n.value
    return None


def claves(ruta: Path, nombre: str) -> set[str]:
    v = asignacion(ruta, nombre)
    if isinstance(v, ast.Dict):
        return {k.value for k in v.keys if isinstance(k, ast.Constant)}
    return set(_constantes(v)) if v is not None else set()


def funciones(ruta: Path) -> set[str]:
    return {n.name for n in _arbol(ruta).body if isinstance(n, ast.FunctionDef)}


def campos_de_clase(ruta: Path, clase: str) -> set[str]:
    for n in _arbol(ruta).body:
        if isinstance(n, ast.ClassDef) and n.name == clase:
            return {c.target.id for c in n.body if isinstance(c, ast.AnnAssign) and isinstance(c.target, ast.Name)}
    return set()


def peticiones(raiz: Path, tipos: set[str], modulo_de_tipo) -> dict[str, str]:
    """Cada clase de petición de la web (``BaseModel`` que no es una respuesta) con el agente de módulo del trabajo que
    lanza la ruta que la recibe; ``operador`` si esa ruta no lanza ninguno (configuración o consulta)."""
    clases: dict[str, ast.ClassDef] = {}
    arboles = {r: _arbol(r) for r in sorted((raiz / WEB).glob('*.py'))}
    for arbol in arboles.values():
        for n in arbol.body:
            if isinstance(n, ast.ClassDef):
                clases[n.name] = n
    modelos: set[str] = set()
    cambio = True
    while cambio:
        cambio = False
        for nombre, n in clases.items():
            bases = {b.id if isinstance(b, ast.Name) else getattr(b, 'attr', '') for b in n.bases}
            if nombre not in modelos and (bases & ({'BaseModel'} | modelos)):
                modelos.add(nombre)
                cambio = True
    pet = {m for m in modelos if not m.endswith('Respuesta')}
    agente = dict.fromkeys(pet, 'operador')
    for arbol in arboles.values():
        for f in ast.walk(arbol):
            if not isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            usadas = {a.annotation.id for a in [*f.args.args, *f.args.kwonlyargs]
                      if isinstance(a.annotation, ast.Name) and a.annotation.id in pet}
            if not usadas:
                continue
            lanzadas = sorted({c for c in _constantes(f) if c in tipos})
            if lanzadas:
                for u in usadas:
                    agente[u] = modulo_de_tipo(lanzadas[0])
    return agente


def extraer(raiz: Path) -> dict:
    from convertersmartgrid.dominio.contratos_modulos import MODULOS
    from convertersmartgrid.presentacion.web.jobs import CARRIL_DE_TIPO

    def modulo_de_tipo(k: str) -> str:
        return next((m.nombre for m in MODULOS if k in m.tipos or any(k.startswith(p) for p in m.prefijos)),
                    'operador')

    tipos = set(CARRIL_DE_TIPO)
    metodos, clases = operaciones_pf(guiones_pf(raiz))
    oraculo = raiz / SRC / 'adaptadores' / 'optimizacion_oraculo.py'
    return {'tipos_web': tipos, 'metodos_pf': metodos, 'clases_pf': clases,
            'motores': claves(raiz / SRC / 'adaptadores' / 'digital_twin' / 'motores_flujo.py', 'MOTORES'),
            'modeladas': claves(oraculo, 'MODELADAS'), 'funciones_oraculo': funciones(oraculo),
            'origenes_correccion': claves(raiz / SRC / 'adaptadores' / 'correcciones_convergencia.py', 'ORIGENES'),
            'campos_norma': campos_de_clase(raiz / SRC / 'aplicacion' / 'escalera_optima.py', 'Parametros'),
            'peticiones': peticiones(raiz, tipos, modulo_de_tipo)}


def tupla_y_problemas(raiz: Path):
    from convertersmartgrid.dominio import dec_pomdp_conversor as dp
    e = extraer(raiz)
    t = dp.construir(metodos_pf=e['metodos_pf'], clases_pf=e['clases_pf'], motores=e['motores'],
                     modeladas=e['modeladas'], peticiones=e['peticiones'])
    problemas = dp.comprobar(t, tipos_web=e['tipos_web'], peticiones_web=e['peticiones'], motores=e['motores'],
                             modeladas=e['modeladas'], origenes_correccion=e['origenes_correccion'],
                             campos_norma=e['campos_norma'], funciones_oraculo=e['funciones_oraculo'])
    return t, problemas


def _celda(texto: object) -> str:
    return str(texto).replace('|', '\\|').replace('\n', ' ')


def documento(t) -> str:
    from convertersmartgrid.dominio import dec_pomdp_conversor as dp
    L = ['# El conversor como Dec-POMDP jerárquico con restricciones', '',
         'Generado por `tools/generar_dec_pomdp.py` desde `src/convertersmartgrid/dominio/dec_pomdp_conversor.py` y '
         'el código (spec 114, RF-150 a RF-156; spec 116, RF-54 a RF-56). No se edita a mano.', '',
         '## La tupla', '',
         '$$\\mathcal{M} = \\langle I, S, \\{A_i\\}_{i\\in I}, T, R, \\{C_k\\}, \\{\\Omega_i\\}_{i\\in I}, O, '
         '\\gamma, h, b_0 \\rangle$$', '',
         f'- **I** = I_mód ∪ I_op: {sum(a.nivel == "modulo" for a in t.agentes)} agentes de módulo (los de '
         '`contratos_modulos.MODULOS`) y '
         f'{sum(a.nivel == "operacion" for a in t.agentes)} agentes de operación (DIgSILENT, oráculo, motor abierto y '
         'corrector).',
         '- **A_i**: en un agente de módulo, sus macroacciones, que son los trabajos de la web (`jobs.CARRIL_DE_TIPO`) '
         'con los parámetros de sus peticiones; terminan cuando termina el trabajo (MacDec-POMDP). En un agente de '
         'operación, sus acciones primitivas: los métodos de la API de DIgSILENT que cambian el estado, sus comandos '
         '(`Com*`), las evaluaciones del oráculo, los flujos del motor abierto y las correcciones.',
         '- **S** = S_módulos × S_red × S_fallos: lo que hay en las salidas de cada módulo, el estado de DIgSILENT '
         '(proyecto, caso, variaciones, etapas, hora de estudio y resultados) y los fallos observables.',
         '- **T**: la cadena de dependencias entre módulos (abajo) y el paso del año o el corte al terminar el '
         'episodio de un año (114:RF-116).',
         f'- **R** = −(costo): el vector {", ".join(f"`{c}`" for c in dp.COMPONENTES)} de '
         '`recompensa_vectorial` y los términos de convergencia y eficiencia (abajo).',
         '- **C_k**: la norma como costos restringidos con multiplicadores de Lagrange (074:RF-4, RF-32; MACPO), no '
         'sumada a la recompensa.',
         '- **Ω_i**, **O**: cada agente de módulo ve las salidas declaradas de su módulo; DIgSILENT ve las lecturas de '
         'su API; el corrector ve los fallos. La observación es parcial: ninguno ve el estado entero.',
         f'- **γ**: {t.gamma}. **h**: {t.horizonte}. **b₀**: {t.creencia_inicial}.', '',
         '## Agentes de módulo y sus macroacciones', '',
         '| Agente | Macroacciones (trabajos de la web) | Consume de | Delega en | Recursos |', '| --- | --- | --- | --- | --- |']
    for a in t.agentes:
        if a.nivel == 'modulo':
            L.append(f'| `{a.nombre}` | {_celda(", ".join(a.acciones) or "(lo lanza otro módulo)")} | '
                     f'{_celda(", ".join(a.consume_de) or "—")} | {_celda(", ".join(a.delega_en) or "—")} | '
                     f'{_celda(", ".join(a.recursos) or "—")} |')
    L += ['', '## Agentes de operación y sus acciones primitivas', '']
    for a in t.agentes:
        if a.nivel == 'operacion':
            L += [f'### `{a.nombre}`: {a.titulo}', '', f'- Acciones ({len(a.acciones)}): '
                  + ', '.join(f'`{x}`' for x in a.acciones), f'- Observa ({len(a.observa)}): '
                  + ', '.join(f'`{x}`' for x in a.observa), '']
    L += ['## Transiciones entre módulos', '', '| Deja | Consume |', '| --- | --- |',
          *(f'| `{o}` | `{d}` |' for o, d in t.transiciones), '',
          '## Fallos observables y su corrección', '', '| Fallo | Se observa | Lo corrigen | Cita |',
          '| --- | --- | --- | --- |',
          *(f'| `{f.nombre}` | {_celda(f.se_observa)} | {_celda(", ".join(f.corrigen))} | {_celda(f.cita)} |'
            for f in t.fallos), '',
          '## Costos restringidos de la norma', '', '| C_k | Campo del perfil | Sentido | Cita |',
          '| --- | --- | --- | --- |',
          *(f'| `{r.nombre}` | `{r.campo}` | {r.sentido} | {_celda(r.cita)} |' for r in t.restricciones), '',
          '## Términos de la recompensa', '', '| Término | Signo | Dónde lo calcula el conversor | Cita |',
          '| --- | --- | --- | --- |',
          *(f'| `{x.nombre}` | {"+" if x.signo > 0 else "−"} | {_celda(x.en_codigo or "**pendiente**")} | '
            f'{_celda(x.cita)} |' for x in t.terminos), '',
          '## Familias de apoyo', '', '| Familia | Entradas | Salidas | La consultan |', '| --- | --- | --- | --- |',
          *(f'| `{f.nombre}` | {_celda(f.entradas)} | {_celda(f.salidas)} | {_celda(", ".join(f.consultan))} |'
            for f in t.familias), '',
          '## Peticiones de la API y su agente', '',
          'Cada petición es el parámetro de la macroacción del agente cuyo trabajo lanza; `operador` si su ruta no '
          'lanza ninguno (configuración o consulta).', '', '| Petición | Agente |', '| --- | --- |',
          *(f'| `{p}` | `{a}` |' for p, a in t.peticiones.items()), '',
          '## Episodios en la base del dataset (116:RF-54 a RF-56)', '',
          '| Fuente | Tarea | Marca | Estado |', '| --- | --- | --- | --- |']
    from convertersmartgrid.dominio import episodios_conversor as ep
    L += [f'| {_celda(f.que)} | `{f.tarea}` | `{f.marca}` | {_celda(f.estado)} |' for f in ep.FUENTES_DE_EPISODIOS]
    L += ['', '## Fuentes', '', '| Fuente | Qué toma el conversor |', '| --- | --- |',
          *(f'| [{_celda(n)}]({u}) | {_celda(q)} |' for n, u, q in dp.FUENTES), '',
          'Lo que ya está en las specs no se repite aquí: el Dec-POMDP por niveles de la red y MASAC (114:RF-1, RF-3), '
          'MAPPO-GAT lagrangiano en obras (074), el asistente estructurado y la revisión por roles (047).', '']
    return '\n'.join(L)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description='El conversor como Dec-POMDP, extraído del código (spec 114)')
    modo = ap.add_mutually_exclusive_group(required=True)
    modo.add_argument('--escribir', action='store_true', help=f'escribe {DOC.as_posix()}')
    modo.add_argument('--comprobar', action='store_true', help='sale con 1 si la tupla o el documento no casan')
    ap.add_argument('--raiz', type=Path, default=_REPO, help='raíz del repositorio')
    a = ap.parse_args(argv)
    t, problemas = tupla_y_problemas(a.raiz)
    for p in problemas:
        print(f'  {p}', file=sys.stderr)
    texto = documento(t)
    ruta = a.raiz / DOC
    if a.escribir:
        ruta.write_text(texto, encoding='utf-8', newline='\n')
        print(f'Escrito {DOC.as_posix()}: {len(t.agentes)} agentes, {len(t.peticiones)} peticiones.')
        return 1 if problemas else 0
    actual = ruta.read_text(encoding='utf-8') if ruta.is_file() else ''
    if actual != texto:
        print(f'{DOC.as_posix()} no es el que sale del código: python tools/generar_dec_pomdp.py --escribir',
              file=sys.stderr)
        return 1
    return 1 if problemas else 0


if __name__ == '__main__':
    raise SystemExit(main())

"""Mejoras del conversor que propone el agente, en una rama que el operador revisa
(spec 026, RF-26 a RF-28, RF-32).

Una propuesta de código lleva su cambio de spec y sus pruebas (P12); una de librería, su
ficha con licencia, mantenimiento y motivo. Se prepara en un ``git worktree`` aparte, no
en la copia de trabajo: el 2026-10-24 otra sesión trabajaba en el mismo repositorio y una
rama del agente no puede mezclarse con su trabajo. Allí se confirma el cambio y se corre la
suite. Nunca se fusiona ni se sube: esas órdenes de git ni siquiera se pueden pedir.

Cada propuesta y cada decisión del operador queda en ``mejoras.jsonl`` (RF-28).
"""
from __future__ import annotations

import ast
import json
import re
import subprocess
import sys
import textwrap
import time
import uuid
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import almacen

PROHIBIDAS = {'merge', 'push', 'rebase', 'pull', 'reset', 'checkout'}


@dataclass
class Propuesta:
    titulo: str
    motivo: str
    tipo: str                                   # 'codigo' | 'libreria'
    cambios: dict[str, str]                     # ruta relativa → contenido nuevo
    evidencia: dict[str, Any] = field(default_factory=dict)
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:10])


class PropuestaInvalida(ValueError):
    """La propuesta no trae lo que la constitución exige."""


def validar(p: Propuesta) -> None:
    """Código con spec y pruebas (P12); librería con su ficha; nada fuera del repositorio."""
    rutas = list(p.cambios)
    if not rutas:
        raise PropuestaInvalida('la propuesta no cambia nada')
    for r in rutas:
        if Path(r).is_absolute() or '..' in Path(r).parts:
            raise PropuestaInvalida(f'{r}: fuera del repositorio')
    if p.tipo == 'codigo':
        if not any(r.startswith('specs/') for r in rutas):
            raise PropuestaInvalida('una mejora de código empieza por su spec (P12): falta el cambio en specs/')
        if not any(r.startswith('tests/') for r in rutas):
            raise PropuestaInvalida('una mejora de código trae sus pruebas: falta el cambio en tests/')
    elif p.tipo == 'libreria':
        if not any(r.startswith('docs/propuestas/') for r in rutas):
            raise PropuestaInvalida('una librería se propone con su ficha en docs/propuestas/')
    else:
        raise PropuestaInvalida(f'tipo desconocido: {p.tipo}')


def _git(repo: Path, *args: str) -> str:
    if args and args[0] in PROHIBIDAS:
        raise PermissionError(f'el asistente no ejecuta «git {args[0]}»: nunca fusiona ni sube')
    r = subprocess.run(['git', *args], cwd=repo, capture_output=True, text=True, encoding='utf-8',
                       errors='replace', timeout=300, check=False)
    if r.returncode != 0:
        raise RuntimeError(f'git {" ".join(args)}: {r.stderr.strip()[:500]}')
    return r.stdout


def preparar_rama(repo: Path, p: Propuesta, *, suite: Sequence[str] | None = ('-q', '-x', '-p', 'no:cacheprovider'),
                  limite_s: float = 3 * 3600, env: Mapping[str, str] | None = None,
                  debe_fallar_sin: str | None = None) -> dict[str, Any]:
    """La rama ``asistente/<id>`` en su worktree, con el cambio confirmado y la suite corrida.

    114:RF-186: con ``debe_fallar_sin`` (la prueba de un arreglo), se corre también sobre el código de antes: si allí pasa,
    no reproduce el fallo y la propuesta queda como no superada."""
    # 086:RF-15 (usuario, 2026-11-13): activa en la edición de producto, salvo en el programa instalado, que no trae
    # git ni el código fuente: allí lo dice en palabras del operador en vez de fallar en «git worktree».
    from ...dominio.edicion import exigir_desarrollo

    exigir_desarrollo()
    validar(p)
    rama = f'asistente/{p.id}'
    destino = almacen.raiz() / 'ramas' / p.id
    destino.parent.mkdir(parents=True, exist_ok=True)
    _git(repo, 'worktree', 'add', '-b', rama, str(destino), 'HEAD')
    for rel, contenido in p.cambios.items():
        f = destino / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(contenido, encoding='utf-8')
    _git(destino, 'add', '--', *p.cambios)
    _git(destino, '-c', 'user.name=Asistente ConverterSmartGrid', '-c', 'user.email=asistente@localhost',
         'commit', '-q', '-m', f'{p.titulo}\n\n{p.motivo}\n\nPropuesta {p.id} del asistente (spec 026), sin fusionar.')
    commit = _git(destino, 'rev-parse', 'HEAD').strip()
    resultado: dict[str, Any] = {'codigo': None, 'resumen': 'sin suite'}
    if suite is not None:
        inicio = time.monotonic()
        try:
            r = subprocess.run([sys.executable, '-m', 'pytest', *suite], cwd=destino, capture_output=True,
                               text=True, encoding='utf-8', errors='replace', timeout=limite_s,
                               env=dict(env) if env is not None else None, check=False)
            salida, codigo = r.stdout + r.stderr, r.returncode
        except subprocess.TimeoutExpired:
            salida, codigo = 'la suite superó el tiempo máximo', -1
        resumen = next((linea for linea in reversed(salida.splitlines())
                        if re.search(r'\d+ (passed|failed)|no tests ran', linea)), salida[-300:])
        resultado = {'codigo': codigo, 'resumen': resumen.strip('= '), 'segundos': round(time.monotonic() - inicio)}
    if debe_fallar_sin is not None and resultado['codigo'] == 0:
        antes = [r for r in p.cambios if r.startswith('src/')]
        try:
            for rel in antes:
                (destino / rel).write_text(_git(destino, 'show', f'HEAD~1:{rel}'), encoding='utf-8')
            r = subprocess.run([sys.executable, '-m', 'pytest', '-q', debe_fallar_sin], cwd=destino, capture_output=True,
                               text=True, encoding='utf-8', errors='replace', timeout=600,
                               env=dict(env) if env is not None else None, check=False)
            sin_arreglo = r.returncode
        except subprocess.TimeoutExpired:
            sin_arreglo = -1
        finally:
            for rel in antes:
                (destino / rel).write_text(p.cambios[rel], encoding='utf-8')
        if sin_arreglo != 1:                            # 1: pytest corrió y la prueba falló, que es reproducir el fallo
            resultado.update(codigo=1, resumen=f"{resultado['resumen']}; la prueba no reproduce el fallo sin el arreglo")
    fila = {'id': p.id, 'evento': 'propuesta', 'titulo': p.titulo, 'motivo': p.motivo, 'tipo': p.tipo,
            'rama': rama, 'worktree': str(destino), 'commit': commit, 'ficheros': sorted(p.cambios),
            'suite': resultado, 'evidencia': p.evidencia}
    almacen.anotar('mejoras', fila)
    return fila


def registrar_decision(propuesta_id: str, decision: str, comentario: str = '') -> dict[str, Any]:
    """Lo que el operador decidió de una propuesta: aceptada, rechazada o modificada (RF-28)."""
    if decision not in ('aceptada', 'rechazada', 'modificada'):
        raise ValueError(f'decisión desconocida: {decision}')
    return almacen.anotar('mejoras', {'id': propuesta_id, 'evento': 'decision', 'decision': decision,
                                      'comentario': comentario})


def historial() -> list[dict[str, Any]]:
    """Cada propuesta con su última decisión, para auditar qué se propuso y qué se aceptó."""
    por_id: dict[str, dict] = {}
    for f in almacen.leer('mejoras'):
        if f.get('evento') == 'propuesta':
            por_id[f['id']] = {**f, 'decision': None}
        elif f.get('evento') == 'decision' and f['id'] in por_id:
            por_id[f['id']]['decision'] = f['decision']
            por_id[f['id']]['comentario'] = f.get('comentario', '')
    return list(por_id.values())


def propuesta_de_libreria(info: Mapping[str, Any], motivo: str) -> Propuesta:
    """La ficha de una librería (RF-32): licencia, mantenimiento y por qué mejora el conversor."""
    nombre = re.sub(r'[^\w.-]', '_', str(info.get('nombre') or 'libreria'))
    ficha = '\n'.join([
        f'# Propuesta de librería: {info.get("nombre")}', '',
        f'- Motivo: {motivo}',
        f'- Licencia: {info.get("licencia") or "sin declarar: no se puede usar sin revisarla"}',
        f'- Última versión: {info.get("version") or "?"} ({info.get("publicada") or "fecha desconocida"})',
        f'- Repositorio: {info.get("url") or "?"}',
        f'- Estrellas: {info.get("estrellas", "?")}', '',
        'No se instala: si se acepta, entra en una spec y en `requirements.txt` con sus pruebas (P8, P12).', ''])
    return Propuesta(f'Propuesta de librería {info.get("nombre")}', motivo, 'libreria',
                     {f'docs/propuestas/libreria-{nombre}.md': ficha}, evidencia=dict(info))


# ------------------------------------------------------------------ arreglos de un trabajo fallido (114:RF-186)
_LINEA_DE_TRAZA = re.compile(r'File "[^"]*?[\\/](src[\\/]convertersmartgrid[\\/][^"]+\.py)", line (\d+), in (\w+)')
#: Lo que un arreglo no puede usar: la prueba y la función las escribe un modelo y se ejecutan en este equipo. Corta lo
#: evidente antes de correrlo; no es un aislamiento, y por eso solo se corre cuando el operador lo pide.
_MODULOS_VETADOS = frozenset({'subprocess', 'socket', 'shutil', 'ctypes', 'multiprocessing', 'urllib', 'requests', 'httpx',
                              'powerfactory', 'os', 'sys', 'importlib', 'pathlib', 'builtins', 'signal', 'winreg',
                              'asyncio', 'runpy', 'pickle', 'http', 'ftplib', 'smtplib', 'inspect', 'gc'})
_LLAMADAS_VETADAS = frozenset({'eval', 'exec', 'compile', '__import__', 'open', 'getattr', 'setattr', 'globals', 'input',
                               'delattr', 'vars', 'breakpoint', 'import_module',
                               'unlink', 'rmtree', 'remove', 'rmdir', 'write_text', 'write_bytes', 'system', 'popen'})
SISTEMA_ARREGLO = (
    'Corriges un fallo de un programa en Python. Recibes una función y la traza de su error. Respondes solo un JSON con '
    'tres claves: "funcion" (la función entera corregida, con la misma firma y el cambio más pequeño que resuelva el '
    'fallo), "prueba" (una prueba de pytest que importa la función, falla con el código de antes y pasa con el corregido) '
    'y "motivo" (una frase en español con la causa). No ocultes el error con un except ni cambies lo que la función calcula.')


def sitio_del_fallo(repo: Path, registro: str) -> tuple[str, int]:
    """El último fichero del conversor que nombra la traza de un trabajo, y su línea."""
    hallados = [(m[1].replace('\\', '/'), int(m[2])) for m in _LINEA_DE_TRAZA.finditer(registro)]
    for rel, linea in reversed(hallados):
        if '..' not in Path(rel).parts and (repo / rel).is_file():
            return rel, linea
    raise PropuestaInvalida('el error no señala ninguna línea del código del conversor: no hay código que arreglar')


def _funcion_en(fuente: str, linea: int) -> ast.FunctionDef | ast.AsyncFunctionDef:
    dentro = [n for n in ast.walk(ast.parse(fuente)) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
              and n.lineno <= linea <= (n.end_lineno or n.lineno)]
    if not dentro:
        raise PropuestaInvalida('el fallo no está dentro de una función')
    return max(dentro, key=lambda n: n.lineno)


def _vetado(arbol: ast.AST) -> set[str]:
    usa: set[str] = set()
    for n in ast.walk(arbol):
        if isinstance(n, ast.Import):
            usa |= {a.name.split('.')[0] for a in n.names} & _MODULOS_VETADOS
        elif isinstance(n, ast.ImportFrom):
            usa |= {(n.module or '').split('.')[0]} & _MODULOS_VETADOS
        elif isinstance(n, (ast.Name, ast.Attribute)):       # el nombre, no solo la llamada: «f = open» también cuenta
            nombre = n.id if isinstance(n, ast.Name) else n.attr
            if nombre in _LLAMADAS_VETADAS or nombre.startswith('__'):
                usa.add(nombre)
    return usa


def propuesta_de_arreglo(repo: Path, registro: str, pedir: Callable[[str, str], str | None]) -> tuple[Propuesta, str]:
    """114:RF-186: el arreglo de la función que falló, escrito por ``pedir(sistema, instrucción)`` (el modelo local), con
    su prueba y su nota en la spec. Devuelve la propuesta y la ruta de su prueba; no toca nada."""
    rel, linea = sitio_del_fallo(repo, registro)
    fuente = (repo / rel).read_text(encoding='utf-8')
    nodo = _funcion_en(fuente, linea)
    lineas = fuente.splitlines(keepends=True)
    desde = min([nodo.lineno, *(d.lineno for d in nodo.decorator_list)]) - 1
    original = ''.join(lineas[desde:nodo.end_lineno])
    modulo = rel.removeprefix('src/').removesuffix('.py').replace('/', '.')
    texto = pedir(SISTEMA_ARREGLO, f'Módulo: {modulo}\nFunción, desde la línea {desde + 1}:\n{original}\n'
                                   f'Traza:\n{registro[-3000:]}')
    try:
        r = json.loads(re.sub(r'^\s*```(?:json)?|```\s*$', '', texto or ''))
        funcion, prueba, motivo = (str(r[k]).strip() for k in ('funcion', 'prueba', 'motivo'))
        nueva = ast.parse(textwrap.dedent(funcion))
        arbol_prueba = ast.parse(prueba)
    except (ValueError, KeyError, TypeError, SyntaxError) as exc:
        raise PropuestaInvalida(f'el modelo no devolvió un arreglo válido ({type(exc).__name__})') from exc
    if len(nueva.body) != 1 or type(nueva.body[0]) is not type(nodo) or nueva.body[0].name != nodo.name or \
            ast.dump(nueva.body[0].args) != ast.dump(nodo.args):
        raise PropuestaInvalida(f'el arreglo tiene que ser la función {nodo.name} con su misma firma')
    # Lo que la función ya usaba no lo añade el arreglo.
    vetado = (_vetado(nueva) - _vetado(nodo)) | _vetado(arbol_prueba)
    if vetado:
        raise PropuestaInvalida(f'el arreglo usa lo que no se permite sin revisión: {", ".join(sorted(vetado))}')
    if not any(isinstance(n, ast.FunctionDef) and n.name.startswith('test_') for n in arbol_prueba.body):
        raise PropuestaInvalida('el arreglo no trae su prueba')
    sangrada = textwrap.indent(textwrap.dedent(funcion).strip('\n'), ' ' * nodo.col_offset) + '\n'
    if sangrada == original:
        raise PropuestaInvalida('el modelo devolvió la función sin cambios')
    corregida = ''.join([*lineas[:desde], sangrada, *lineas[nodo.end_lineno:]])
    ast.parse(corregida)
    p = Propuesta(f'Arreglo de {nodo.name} ({Path(rel).name})', motivo, 'codigo', {})
    ruta_prueba = f'tests/test_arreglo_{p.id}.py'
    p.cambios = {rel: corregida,
                 ruta_prueba: f'"""114:RF-186: reproduce el fallo que corrige la propuesta {p.id} del asistente."""\n{prueba}\n',
                 f'specs/114-agente-masac-del-conversor/arreglos/{p.id}.md':
                     f'# Arreglo {p.id}\n\n- Fallo: `{rel}`, línea {linea}, en `{nodo.name}`.\n- Causa: {motivo}\n'
                     f'- Prueba: `{ruta_prueba}`.\n- Lo propuso el modelo local; lo revisa el operador (026:RF-27).\n'}
    p.evidencia = {'fichero': rel, 'linea': linea, 'funcion': nodo.name, 'prueba': ruta_prueba}
    return p, ruta_prueba


def preparar_arreglo(repo: Path, registro: str, pedir: Callable[[str, str], str | None]) -> dict[str, Any]:
    """El arreglo en su rama, con su prueba y las del mismo módulo. Nunca toca la copia de trabajo ni se fusiona."""
    p, prueba = propuesta_de_arreglo(repo, registro, pedir)
    del_modulo = f"tests/test_{Path(str(p.evidencia['fichero'])).stem}.py"
    return preparar_rama(repo, p, suite=('-q', prueba, *([del_modulo] if (repo / del_modulo).is_file() else [])),
                         limite_s=1800, debe_fallar_sin=prueba)

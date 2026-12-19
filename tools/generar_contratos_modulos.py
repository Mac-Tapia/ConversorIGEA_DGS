"""Genera y comprueba el contrato de los módulos de la web (spec 002, RF-53 a RF-64).

    python tools/generar_contratos_modulos.py --escribir            # reescribe docs/CONTRATOS_MODULOS.md
    python tools/generar_contratos_modulos.py --comprobar           # sale con 1 si no está al día o el registro falla
    python tools/generar_contratos_modulos.py --espacio <carpeta>   # lista lo que un espacio real tiene sin declarar

El registro es ``src/convertersmartgrid/dominio/contratos_modulos.py``. La auditoría del 2026-12-05 halló que la matriz
de vínculos solo describía seis módulos y que la matriz, la tabla de carriles y el código se contradecían; aquí se
compara el registro con todo ello, igual que ``generar_arquitectura.py`` (cuya lectura del índice reutiliza): el
registro se ejecuta aparte porque solo usa la biblioteca estándar, y la tabla de carriles y el código de la web se leen
con ``ast``, sin importar FastAPI. Cada error dice qué falta y dónde completarlo: la lista se cierra al integrar las
ramas en curso (002 T22), y el integrador la completa en la misma fusión.
"""
from __future__ import annotations

import argparse
import ast
import json
import os
import sys
import types
from dataclasses import dataclass
from pathlib import Path

# Sin __pycache__ en tools/: el gancho corre en cualquier clon, y un repositorio sin .gitignore lo vería sin seguimiento.
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import generar_arquitectura as GA

RAIZ = GA.RAIZ
SALIDA = 'docs/CONTRATOS_MODULOS.md'
S = GA.S
REGISTRO = S + 'dominio/contratos_modulos.py'
JOBS = S + 'presentacion/web/jobs.py'
FUENTES_EMPRESA = S + 'aplicacion/fuentes_empresa.py'
VINCULOS = 'config/modulos/vinculos.json'
#: 002:RF-56: dónde se buscan las rutas que el código escribe en el espacio.
CARPETAS_DE_CODIGO = (S + 'presentacion/web/', S + 'aplicacion/')
#: Los atributos tras los que va un nombre de la carpeta del espacio, de una ejecución o de la común.
_ATRIBUTOS = {'plans_dir': 'planes/', 'inputs_dir': 'entradas/', 'root': ''}


@dataclass
class Contexto:
    """Lo que se compara: el registro, la tabla de carriles, las clases de fuentes y la matriz de vínculos."""
    registro: types.ModuleType
    carril_de_tipo: dict[str, str]
    prefijos: dict[str, str]
    usan_digsilent: set[str]
    segun_la_orden: set[str]
    clases: tuple[str, ...]
    vinculos: dict
    #: Los del registro; una prueba los cambia con ``dataclasses.replace`` para sembrar un fallo.
    modulos: tuple = ()

    def __post_init__(self):
        self.modulos = self.modulos or self.registro.MODULOS


def cargar_registro(texto: str) -> types.ModuleType:
    """Ejecuta el registro aparte, sin importar el paquete: el gancho lo lee del índice (090:RF-12)."""
    nombre = '_contratos_modulos_leido'
    modulo = types.ModuleType(nombre)
    sys.modules[nombre] = modulo  # dataclasses busca aquí el módulo de sus clases
    try:
        exec(compile(texto, REGISTRO, 'exec'), modulo.__dict__)  # noqa: S102 (el registro del propio repositorio)
    finally:
        sys.modules.pop(nombre, None)
    return modulo


def cargar(fuente: GA.Fuente) -> Contexto:
    jobs = fuente.leer(JOBS)
    return Contexto(cargar_registro(fuente.leer(REGISTRO)), dict(GA.constante(jobs, 'CARRIL_DE_TIPO')),
                    dict(GA.constante(jobs, 'CARRIL_DE_PREFIJO')), set(GA.constante(jobs, 'USAN_DIGSILENT')),
                    set(GA.constante(jobs, 'DIGSILENT_SEGUN_LA_ORDEN')),
                    tuple(GA.constante(fuente.leer(FUENTES_EMPRESA), 'CLASES')), json.loads(fuente.leer(VINCULOS)))


# ------------------------------------------------------------------- comprobaciones
def errores_tipos(ctx: Contexto) -> list[str]:
    """002:RF-54: cada tipo de la tabla de carriles en un módulo y solo en uno; ninguno inventado."""
    errores, duenos = [], {}
    for m in ctx.modulos:
        for t in m.tipos:
            duenos.setdefault(t, []).append(m.nombre)
        for t in m.lanzado_por:
            if not any(t in o.tipos for o in ctx.modulos if o is not m):
                errores.append(f'el módulo «{m.nombre}» dice que lo lanza el tipo «{t}», que no es de ningún otro módulo')
    for t, carril in sorted(ctx.carril_de_tipo.items()):
        if t not in duenos:
            errores.append(f'el tipo de trabajo «{t}» (carril {carril}) no pertenece a ningún módulo: añádelo a los '
                           f'tipos del módulo que lo lanza en {REGISTRO}')
    for t, ms in sorted(duenos.items()):
        if len(ms) > 1:
            errores.append(f'el tipo de trabajo «{t}» está en más de un módulo: {", ".join(ms)}')
        if t not in ctx.carril_de_tipo:
            errores.append(f'el módulo «{ms[0]}» declara el tipo «{t}», que no está en jobs.CARRIL_DE_TIPO')
    declarados = {p for m in ctx.modulos for p in m.prefijos}
    for p in sorted(set(ctx.prefijos) - declarados):
        errores.append(f'el prefijo de tipo «{p}» (carril {ctx.prefijos[p]}) no pertenece a ningún módulo en {REGISTRO}')
    return errores


def errores_vinculos(ctx: Contexto) -> list[str]:
    """002:RF-55 y RF-62: los mismos módulos que la matriz, y cada fuente que la matriz les da, en su contrato."""
    errores = []
    en_matriz, en_registro = set(ctx.vinculos.get('modulos', {})), {m.nombre for m in ctx.modulos}
    for n in sorted(en_matriz - en_registro):
        errores.append(f'el módulo «{n}» de {VINCULOS} no está en el registro {REGISTRO}')
    for n in sorted(en_registro - en_matriz):
        errores.append(f'el módulo «{n}» del registro no está en {VINCULOS}: añádelo con lo que comparte, lo propio, '
                       'sus entregables y la cita de cada vínculo')
    compartidas = ctx.vinculos.get('compartidas', {})
    for m in ctx.modulos:
        v = ctx.vinculos.get('modulos', {}).get(m.nombre)
        if v is None:
            continue
        declaradas = {e.clase for e in m.entradas if e.clase}
        pedidas = {compartidas.get(x.get('clase'), {}).get('clase') for x in v.get('compartidas', [])}
        pedidas |= {x.get('clase') for x in v.get('propias', [])}
        for clase in sorted(c for c in pedidas if c in ctx.clases and c not in declaradas):
            errores.append(f'la matriz de vínculos da al módulo «{m.nombre}» la fuente «{clase}», y su contrato no la '
                           'declara como entrada')
    return errores


def errores_clases(ctx: Contexto) -> list[str]:
    """002:RF-57: cada clase de ``fuentes_empresa.CLASES`` la usa algún módulo, y ninguno usa una que no existe."""
    errores, usadas = [], set()
    for m in ctx.modulos:
        for e in m.entradas:
            if e.clase is None:
                continue
            usadas.add(e.clase)
            if e.clase not in ctx.clases:
                errores.append(f'el módulo «{m.nombre}» declara la clase de fuente «{e.clase}», que no está en '
                               'fuentes_empresa.CLASES')
    for c in ctx.clases:
        if c not in usadas:
            errores.append(f'la clase de fuente «{c}» de fuentes_empresa.CLASES no es entrada de ningún módulo')
    return errores


def errores_digsilent(ctx: Contexto) -> list[str]:
    """002:RF-61: el recurso DIgSILENT del módulo, como lo dicen sus tipos en la tabla de carriles."""
    errores, usan = [], ctx.usan_digsilent | ctx.segun_la_orden
    for m in ctx.modulos:
        # Los tipos propios que lo usan obligan a declararlo; los de otro módulo que también lo ejecuta (el largo
        # plazo dentro de ``pide``) lo permiten sin obligar: la proyección corre sola sin DIgSILENT.
        propios = set(m.tipos) & usan
        lo_declara = 'digsilent' in m.recursos
        if propios and not lo_declara:
            errores.append(f'el módulo «{m.nombre}» no declara el recurso digsilent y sus tipos '
                           f'{sorted(propios)} lo usan (jobs.USAN_DIGSILENT)')
        if lo_declara and not (set(m.tipos) | set(m.lanzado_por)) & usan:
            errores.append(f'el módulo «{m.nombre}» declara el recurso digsilent y ninguno de sus tipos lo usa')
        for r in m.recursos:
            if r not in ctx.registro.RECURSOS:
                errores.append(f'el módulo «{m.nombre}» declara el recurso «{r}», que no está en RECURSOS')
    return errores


def _sale_de(ctx: Contexto, ruta: str, nombre: str) -> bool:
    """La ruta (con sus comodines) es una salida del módulo ``nombre``, o está dentro de una de sus carpetas."""
    cm = ctx.registro
    salidas = next((m.salidas for m in ctx.modulos if m.nombre == nombre), ())
    return all(any(cm.ruta_cubierta(c.rstrip('/'), s.ruta, como_carpeta=True) for s in salidas)
               for c in cm.rutas_concretas(ruta))


def errores_origenes(ctx: Contexto) -> list[str]:
    """002:RF-63: una entrada de otro módulo nombra uno que existe; los orígenes son los conocidos."""
    errores, nombres = [], {m.nombre for m in ctx.modulos}
    for m in ctx.modulos:
        for e in m.entradas:
            tipo, _, otro = e.origen.partition(':')
            if tipo not in ctx.registro.ORIGENES:
                errores.append(f'el módulo «{m.nombre}» tiene la entrada {e.ruta} con un origen desconocido «{e.origen}»')
            elif tipo == 'modulo' and otro not in nombres:
                errores.append(f'el módulo «{m.nombre}» espera {e.ruta} del módulo «{otro}», que no está en el registro')
            elif tipo == 'modulo' and not _sale_de(ctx, e.ruta, otro):
                errores.append(f'el módulo «{m.nombre}» espera {e.ruta} del módulo «{otro}», y «{otro}» no la declara '
                               'entre sus salidas')
            if tipo == 'fuentes' and not e.clase:
                errores.append(f'el módulo «{m.nombre}» tiene la entrada {e.ruta} de fuentes sin su clase')
    return errores


def _constantes_de_modulo(arbol: ast.Module) -> dict[str, str]:
    return {n.targets[0].id: n.value.value for n in arbol.body
            if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name)
            and isinstance(n.value, ast.Constant) and isinstance(n.value.value, str)}


def _nombre_literal(nodo: ast.AST, locales: dict[str, str], globales: dict[str, list[str]]) -> str | None:
    """El nombre tras el ``/``: un literal, una f-string con prefijo literal (lo variable va como ``x``) o una
    constante de módulo; ``None`` si no se puede saber sin ejecutar."""
    if isinstance(nodo, ast.Constant) and isinstance(nodo.value, str):
        return nodo.value
    if isinstance(nodo, ast.JoinedStr):
        if not nodo.values or not isinstance(nodo.values[0], ast.Constant):
            return None
        return ''.join(v.value if isinstance(v, ast.Constant) else 'x' for v in nodo.values)
    nombre = nodo.id if isinstance(nodo, ast.Name) else nodo.attr if isinstance(nodo, ast.Attribute) else None
    if nombre in locales:
        return locales[nombre]
    if isinstance(nodo, ast.Attribute) and len(globales.get(nombre, [])) == 1:
        return globales[nombre][0]
    return None


def rutas_escritas(textos: dict[str, str]) -> list[tuple[str, int, str, str]]:
    """002:RF-56: (fichero, línea, ruta relativa, ámbito) de cada nombre del espacio que el código escribe.

    ``root`` puede ser el del espacio, el de una ejecución o el de la carpeta común: su ámbito es ``root`` y vale si
    alguno lo declara. ``guion_pf(..., nombre='x')`` deja ``planes/x_<token>.json`` y su informe en la salida."""
    arboles = {f: ast.parse(t) for f, t in textos.items()}
    globales: dict[str, list[str]] = {}
    for arbol in arboles.values():
        for k, v in _constantes_de_modulo(arbol).items():
            globales.setdefault(k, []).append(v)
    salida = []
    for fichero, arbol in sorted(arboles.items()):
        locales = _constantes_de_modulo(arbol)
        for nodo in ast.walk(arbol):
            if isinstance(nodo, ast.BinOp) and isinstance(nodo.op, ast.Div) and isinstance(nodo.left, ast.Attribute) \
                    and nodo.left.attr in _ATRIBUTOS:
                nombre = _nombre_literal(nodo.right, locales, globales)
                if nombre:
                    ambito = 'root' if nodo.left.attr == 'root' else 'espacio'
                    salida.append((fichero, nodo.lineno, _ATRIBUTOS[nodo.left.attr] + nombre.strip('/'), ambito))
            elif isinstance(nodo, ast.Call) and getattr(nodo.func, 'id', getattr(nodo.func, 'attr', '')) in ('guion_pf', '_guion_pf'):
                for k in nodo.keywords:
                    if k.arg == 'nombre' and isinstance(k.value, ast.Constant) and isinstance(k.value.value, str):
                        salida.append((fichero, nodo.lineno, f'planes/{k.value.value}_x.json', 'espacio'))
                        salida.append((fichero, nodo.lineno, f'<salida>/{k.value.value}_x.json', 'espacio'))
    return salida


def _declarada(ctx: Contexto, ruta: str, ambito: str) -> bool:
    cm = ctx.registro

    def hay(concreta: str) -> bool:
        return bool(cm.modulos_de_ruta(concreta, como_carpeta=True, modulos=ctx.modulos))

    if ruta.startswith(cm.SALIDA):
        return any(hay(r + ruta[len(cm.SALIDA):]) for r in cm.RAICES_DE_SALIDA)
    if ambito == 'root':
        # El del espacio, el de una ejecución (``runs/<id>/``) o el de la carpeta común (``<web>/``).
        return any(hay(c) for c in (ruta, f'runs/x/{ruta}', cm.COMUN + ruta))
    return hay(ruta)


def errores_rutas(ctx: Contexto, escritas: list[tuple[str, int, str, str]]) -> list[str]:
    """002:RF-56: cada ruta que el código escribe la declara un módulo o el propio espacio."""
    return [f'{fichero}:{linea} escribe {ruta} en el espacio y ningún módulo la declara en {REGISTRO}'
            for fichero, linea, ruta, ambito in escritas if not _declarada(ctx, ruta, ambito)]


def textos_del_codigo(fuente: GA.Fuente) -> dict[str, str]:
    return {f: fuente.leer(f) for f in fuente.ficheros() if f.endswith('.py') and f.startswith(CARPETAS_DE_CODIGO)}


def ficheros_sin_declarar(ctx: Contexto, carpeta: Path, *, comun: bool = False) -> list[str]:
    """002:RF-58 y RF-64: los ficheros de un espacio (o, con ``comun``, de la carpeta ``output/web`` entera) que no
    declara ningún módulo ni el propio espacio. Solo lee."""
    carpeta = Path(carpeta)
    cm, salida = ctx.registro, []

    def revisar(base: Path, prefijo: str) -> None:
        for raiz, _, ficheros in os.walk(base):
            for f in ficheros:
                rel = Path(raiz, f).relative_to(base).as_posix()
                if not cm.modulos_de_ruta(prefijo + rel, modulos=ctx.modulos):
                    salida.append(prefijo + rel if prefijo else rel)

    if not comun:
        revisar(carpeta, '')
        return sorted(salida)
    for hijo in sorted(carpeta.iterdir()):
        if hijo.is_dir() and (hijo / 'workspace.json').is_file():
            salida.extend(f'{hijo.name}/{r}' for r in ficheros_sin_declarar(ctx, hijo))
        elif hijo.is_dir():
            revisar(hijo, f'{cm.COMUN}{hijo.name}/')
        elif not cm.modulos_de_ruta(cm.COMUN + hijo.name, modulos=ctx.modulos):
            salida.append(cm.COMUN + hijo.name)
    return sorted(salida)


def errores(fuente: GA.Fuente, ctx: Contexto | None = None) -> list[str]:
    ctx = ctx or cargar(fuente)
    return [*errores_tipos(ctx), *errores_vinculos(ctx), *errores_clases(ctx), *errores_digsilent(ctx),
            *errores_origenes(ctx), *errores_rutas(ctx, rutas_escritas(textos_del_codigo(fuente)))]


# ------------------------------------------------------------------- documento
def _celda(texto: str) -> str:
    return texto.replace('|', '/').replace('\n', ' ')


def documento(fuente: GA.Fuente, ctx: Contexto | None = None) -> str:
    """002:RF-59: el documento, igual byte a byte para el mismo registro y la misma tabla de carriles."""
    ctx = ctx or cargar(fuente)
    usan = ctx.usan_digsilent | ctx.segun_la_orden
    lineas = ['# Contratos de los módulos', '',
              f'Generado por `tools/generar_contratos_modulos.py` desde `{REGISTRO}` y la tabla de carriles de',
              '`presentacion/web/jobs.py` (spec 002, RF-53 a RF-64). No se edita a mano: el gancho de commit lo regenera.', '',
              'Rutas relativas a la carpeta del espacio. `<salida>/` es la salida de la ejecución activa (`runs/<id>/salida/`',
              'o `salida/`); `<web>/` es la carpeta común de todos los espacios. `*` es parte de un nombre; una ruta que acaba',
              'en `/` es una carpeta. Entregable: lo que se da a la empresa o al regulador.', '',
              '## Resumen', '']
    lineas += GA._tabla(('Módulo', 'Tipos de trabajo', 'Carriles', 'Recursos', 'Entradas', 'Salidas', 'Entregables'), [
        (f'[`{m.nombre}`](#{m.nombre.replace("_", "-")})', str(len(m.tipos)),
         ', '.join(sorted({ctx.carril_de_tipo[t] for t in m.tipos if t in ctx.carril_de_tipo}
                          | {ctx.prefijos[p] for p in m.prefijos if p in ctx.prefijos})) or '—',
         ', '.join(m.recursos) or '—', str(len(m.entradas)), str(len(m.salidas)),
         str(sum(s.entregable for s in m.salidas)))
        for m in ctx.modulos])
    for m in ctx.modulos:
        lineas += ['', f'## {m.nombre}', '', f'**{m.titulo}.**', '']
        tipos = [f'`{t}` ({ctx.carril_de_tipo.get(t, "sin carril")}{", DIgSILENT" if t in usan else ""})' for t in m.tipos]
        tipos += [f'`{p}*` ({ctx.prefijos.get(p, "sin carril")})' for p in m.prefijos]
        lineas.append('Tipos de trabajo: ' + (', '.join(tipos) or '—') + '.')
        if m.lanzado_por:
            lineas.append('También corre dentro de: ' + ', '.join(f'`{t}`' for t in m.lanzado_por) + '.')
        lineas += ['', 'Recursos: ' + (', '.join(m.recursos) or 'ninguno') + '.', '', '### Entradas', '']
        lineas += GA._tabla(('Ruta', 'Origen', 'Clase', 'Obligatoria', 'Qué'), [
            (f'`{e.ruta}`', e.origen, f'`{e.clase}`' if e.clase else '—', GA._si(e.obligatoria), _celda(e.que))
            for e in m.entradas])
        lineas += ['', '### Salidas', '']
        lineas += GA._tabla(('Ruta', 'Formato', 'Entregable', 'Qué'), [
            (f'`{s.ruta}`', s.formato, GA._si(s.entregable), _celda(s.que)) for s in m.salidas])
    lineas += ['', '## Rutas del propio espacio', '', 'No son de un módulo: el estado del espacio, el diario de trabajos y la retención.', '']
    lineas += GA._tabla(('Ruta', 'Formato', 'Qué'), [(f'`{s.ruta}`', s.formato, _celda(s.que))
                                                     for s in ctx.registro.RUTAS_DEL_ESPACIO])
    lineas += ['', '## Capacidades compartidas', '',
               'Un solo punto de entrada por cálculo, el mismo para todos los módulos (118:RF-22, RF-24).', '']
    lineas += GA._tabla(('Capacidad', 'Punto de entrada', 'La llaman', 'La reciben de otro', 'No la usan'), [
        (f'{c.nombre}: {_celda(c.que)}', f'`{c.entrada}`', ', '.join(m for m, _f in c.directo),
         ', '.join(f'{m} (de {v})' for m, v in c.por) or '—',
         '; '.join(f'{m}: {_celda(x)}' for m, x in c.no_aplica) or '—') for c in ctx.registro.CAPACIDADES])
    return '\n'.join(lineas) + '\n'


# ------------------------------------------------------------------- órdenes
def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    grupo = p.add_mutually_exclusive_group(required=True)
    grupo.add_argument('--escribir', action='store_true', help='reescribe docs/CONTRATOS_MODULOS.md')
    grupo.add_argument('--comprobar', action='store_true',
                       help='sale con 1 si el documento no está al día o el registro no cuadra con el código')
    grupo.add_argument('--espacio', type=Path, help='lista los ficheros de un espacio real sin declarar (solo lee)')
    p.add_argument('--comun', action='store_true', help='con --espacio, la carpeta es output/web con todos los espacios')
    p.add_argument('--desde-indice', action='store_true', help='lee del índice de git: lo usa el gancho de commit')
    p.add_argument('--anadir', action='store_true', help='añade el documento al índice: lo usa el gancho de commit')
    p.add_argument('--raiz', type=Path, default=RAIZ, help='raíz del repositorio')
    args = p.parse_args(argv)

    fuente = GA.Fuente(args.raiz, indice=args.desde_indice)
    ctx = cargar(fuente)
    if args.espacio is not None:
        if not args.espacio.is_dir():
            print(f'no existe la carpeta {args.espacio}')
            return 1
        faltan = ficheros_sin_declarar(ctx, args.espacio, comun=args.comun)
        for f in faltan:
            print(f'sin declarar: {f}')
        print(f'{len(faltan)} ficheros sin declarar en {REGISTRO}' if faltan else 'todo declarado')
        return 1 if faltan else 0
    destino = args.raiz / SALIDA
    nuevo = documento(fuente, ctx)
    if args.comprobar:
        fallos = errores(fuente, ctx)
        for f in fallos:
            print(f)
        if GA._normalizado(destino) != nuevo:
            print(f'{SALIDA} no está al día: python tools/generar_contratos_modulos.py --escribir')
            return 1
        if fallos:
            return 1
        print(f'{SALIDA} al día y el registro cuadra con el código')
        return 0
    if GA._normalizado(destino) != nuevo:
        destino.write_bytes(nuevo.encode('utf-8'))
    if args.anadir:
        fuente._git('add', '--', SALIDA)
    return 0


if __name__ == '__main__':
    sys.exit(main())

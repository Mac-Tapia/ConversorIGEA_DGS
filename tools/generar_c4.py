"""Pone al día las cifras del C4 de ``docs/architecture/`` desde el catálogo generado (spec 090, RF-19).

``workspace.dsl`` y su página interactiva se escriben a mano, salvo sus cifras: los ficheros de cada componente
(la suma de los grupos de ``subsistemas.json`` que nombra su propiedad «Subsistemas»), los módulos y los
subsistemas de la cabecera, las rutas de la API, las tareas del asistente, los carriles de trabajos y la marca
«en implementación» de cada elemento con su «Spec», según el Estado de esa spec. Todo sale de
``docs/ARQUITECTURA_CATALOGO.md``, así que esta orden va después de ``generar_arquitectura.py --escribir``.

Además (090:RF-20, RF-22, RF-24) exige en el DSL una propiedad «Carril <nombre>» por cada carril y una «Motor <nombre>»
por cada motor abierto del catálogo, y en la página un nodo ``lane_<nombre>`` y ``motor_<nombre>``: sin ellos sale con 2
y los nombra, porque su texto se escribe a mano. Y copia a la página, entre sus marcas, el pseudocódigo de
``docs/architecture/pseudocodigo.md``.

Y la inteligencia (090:RF-27 a RF-29): un componente por cada familia del ciclo de aprendizaje y por cada agente MADRL
del catálogo, con su código, las relaciones del ciclo, de Colab y de los agentes, cada carril con sus elementos y la
memoria del conversor como almacenes; y el estado real de cada familia y agente, que ``--estado-desde`` deduce del
registro de modelos, de los punteros en uso, del último ciclo y de las tareas abiertas, y que ``--escribir`` pone en
el DSL, en la página y en la tabla «Estado real» de ``docs/ARQUITECTURA.md``.

Uso: python tools/generar_c4.py --escribir | --comprobar | --estado-desde <carpeta _asistente> [--gemelo <carpeta>]
"""
from __future__ import annotations

import argparse
import ast
import html
import json
import re
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
DSL = 'docs/architecture/workspace.dsl'
HTML = 'docs/architecture/arquitectura-interactiva-c4.html'
CATALOGO = 'docs/ARQUITECTURA_CATALOGO.md'
MAPA = 'docs/architecture/subsistemas.json'
PSEUDO = 'docs/architecture/pseudocodigo.md'
PSEUDO_INICIO, PSEUDO_FIN = '<!-- pseudocodigo:inicio -->', '<!-- pseudocodigo:fin -->'
#: Motores del C4 que no están en ``MOTORES``: pandapower calcula el preflight, el VAD y el PIT por su cuenta.
MOTORES_APARTE = ('pandapower',)
EN_IMPL = 'en implementación'
ORDEN = 'python tools/generar_c4.py --escribir'
ARQ = 'docs/ARQUITECTURA.md'
ESTADO = 'docs/architecture/estado_inteligencia.json'
ESTADO_INICIO, ESTADO_FIN = '<!-- estado-inteligencia:inicio -->', '<!-- estado-inteligencia:fin -->'
ORDEN_ESTADO = 'python tools/generar_c4.py --estado-desde <carpeta _asistente>'

# ------------------------------------------------------------------ 090:RF-27 a RF-29: la inteligencia
#: 090:RF-28: los únicos estados que dice el C4. El usuario, el 2026-12-04: «debe sincerarse de cómo es realmente el
#: diseño»; el C4 del 25-11 dibujaba el gemelo y el asistente como si todo estuviera en uso.
EN_USO, RECHAZADO, BLOQUEADO = 'en uso (promovido en el registro)', 'candidato rechazado por sus puertas', 'bloqueado por datos'
EN_SOMBRA, APROBADO, SIN_CORRIDA = 'en sombra (propone y no actúa)', 'aprobado sin puesta en uso', 'código y pruebas sin corrida real'
PENDIENTE_COLAB = 'pendiente de Colab'
ESTADOS = (EN_USO, RECHAZADO, BLOQUEADO, EN_SOMBRA, APROBADO, SIN_CORRIDA, PENDIENTE_COLAB)
#: Las specs cuyas tareas abiertas dicen lo que le falta a cada elemento. Se escriben aquí: el código no dice qué spec
#: cierra cada familia. Una familia o un agente que no esté aquí no tiene tareas que citar, y no por eso falla.
SPECS_DE = {'transformer': ('069', '070'), 'clasificador': ('043',), 'gru': ('046', '089'), 'pinn': ('045', '083'),
            'evolutivos': ('048',), 'embeddings': ('097',), 'qlora': ('047', '113'), 'masac': ('114',),
            'mappo_gat': ('074', '114')}
#: Los punteros de los modelos en uso que no viven en el registro (``web/services.py::asistente_estado_modelos``).
PUNTEROS = {'transformer': ('asistente', 'modelos/ordenes/promovido.json'),
            'clasificador': ('asistente', 'modelos/informes/promovido.json'),
            'pinn': ('gemelo', 'modelos/promovido.json'), 'gru': ('gemelo', 'modelos_temporales/promovido.json')}
#: 090:RF-27: las relaciones que el C4 no puede perder, entre identificadores del DSL. «agente» es cada componente con
#: la propiedad «Agente»: cada uno se coordina con el oráculo, el pronóstico y el LLM a través del director (114:RF-50).
RELACIONES_DSL = (('episodeStore', 'pzCiclo'), ('pzCiclo', 'pzPuertas'), ('pzPuertas', 'pzRegistro'),
                  ('pzRegistro', 'pzEnUso'), ('pzCiclo', 'pzColab'), ('pzColab', 'pzEvalLocal'),
                  ('pzEvalLocal', 'pzPuertas'), ('pzOraculo', 'calibration'), ('agente', 'pzDirector'),
                  ('pzDirector', 'pzOraculo'), ('pzDirector', 'forecast'), ('pzDirector', 'llm'))
#: Las mismas en la página, entre sus nodos; ``agente`` es cada ``agt_<nombre>``.
RELACIONES_PAGINA = (('episodes', 'ciclo'), ('ciclo', 'puertas'), ('puertas', 'registro'), ('registro', 'enUso'),
                     ('ciclo', 'colab'), ('colab', 'evalLocal'), ('evalLocal', 'puertas'), ('oraculoCal', 'calibration'),
                     ('agente', 'director'), ('director', 'oraculoCal'), ('director', 'forecast'), ('director', 'llm'))
#: 090:RF-29: la memoria del conversor; cada almacén con quien escribe en él y quien lee de él.
ALMACENES = ('assistantStore', 'episodeStore', 'agentEpisodeStore', 'demandStore')
#: 090:RF-29: los pasos del aprendizaje de punta a punta, en su orden, en la vista dinámica «Aprendizaje».
PASOS_APRENDIZAJE = ('pzVigilancia', 'pzCiclo', 'pzPuertas', 'pzRegistro', 'pzEnUso')
_BLOQUE = re.compile(r'^( *)(\w+) = component "([^"]+)" "([^"]*)" "([^"]*)" \{\n(.*?)\n\1\}', re.M | re.S)
_RELACION = re.compile(r'^\s*(\w+) -> (\w+) "', re.M)
_CARRIL_DSL = re.compile(r'^(\s*jobs -> (\w+) "Ejecuta en el carril (\w+)")(?: "[^"]*")?[ \t]*$', re.M)


class SinCifra(ValueError):
    """El catálogo, el DSL o la página no traen algo que esta orden necesita."""


def _busca(patron: str, texto: str, que: str, flags: int = re.M) -> re.Match:
    m = re.search(patron, texto, flags)
    if not m:
        raise SinCifra(f'no encuentro {que}')
    return m


def cifras(raiz: Path) -> dict:
    """Lo que el C4 copia del catálogo generado y de las specs."""
    cat = (raiz / CATALOGO).read_text(encoding='utf-8')
    if '\n## Ficheros\n' not in cat:
        raise SinCifra(f'{CATALOGO} sin la sección «## Ficheros»')
    partes = re.split(r'^### (.+)$', cat.split('\n## Ficheros\n', 1)[1], flags=re.M)
    ficheros = {partes[i].strip(): len(re.findall(r'^\| `', partes[i + 1], flags=re.M)) for i in range(1, len(partes), 2)}
    rutas = _busca(r'^(\d+) en `web/app.py`, (\d+) en sus routers de `presentacion/web/`, y (\d+) bajo', cat,
                   'las rutas de la API en el catálogo')
    carriles = re.findall(r'`([^`]+)`', _busca(r'^### Carriles de trabajos\n\n(.+)$', cat, 'los carriles en el catálogo').group(1))
    if not carriles:
        raise SinCifra('el catálogo no nombra ningún carril')
    linea_motores = _busca(r'^### Motores abiertos de flujo\n\n(.+)$', cat, 'los motores abiertos en el catálogo').group(1)
    motores = re.findall(r'`([^`/]+)`', linea_motores.split(' en `', 1)[0])
    if not motores:
        raise SinCifra('el catálogo no nombra ningún motor abierto')
    # 090:RF-27: las familias y los agentes, como el catálogo los lee del código.
    familias = re.findall(r'`([^`]+)`', _busca(r'^Orden de entrenamiento: (.+)$', cat, 'las familias de modelos en el catálogo').group(1))
    agentes = re.findall(r'`([^`]+)` \(([^)]+)\) en `([^`]+)`',
                         _busca(r'^### Agentes MADRL\n\n(.+)$', cat, 'los agentes MADRL en el catálogo').group(1))
    if not familias or not agentes:
        raise SinCifra('el catálogo no nombra ninguna familia de modelos o ningún agente MADRL')
    # 090:RF-29: los tipos de trabajo de cada carril, de la tabla del catálogo (la de ``CARRIL_DE_TIPO``).
    tabla = cat.split('### Carriles de trabajos', 1)[1].split('\n### ', 1)[0]
    tipos = {c: re.findall(r'`([^`]+)`', t) for c, t in re.findall(r'^\| `(\w+)` \| ([^|]+) \|', tabla, flags=re.M)}
    ruta_estado = raiz / ESTADO
    if not ruta_estado.is_file():
        raise SinCifra(f'falta {ESTADO}: {ORDEN_ESTADO}')
    estado_real = json.loads(ruta_estado.read_text(encoding='utf-8'))
    estados = {}
    for spec in sorted((raiz / 'specs').glob('[0-9][0-9][0-9]-*/spec.md')):
        m = re.search(r'^Estado: *(\w+)', spec.read_text(encoding='utf-8'), flags=re.M)
        if m:
            estados[spec.parent.name[:3]] = m.group(1)
    return {
        'ficheros': ficheros,
        'grupos': [g['titulo'] for g in json.loads((raiz / MAPA).read_text(encoding='utf-8'))['grupos']],
        'modulos': _busca(r'^(\d+) módulos y \d+ excepciones', cat, 'los módulos en el catálogo').group(1),
        # 090:RF-33: las de app.py y las de sus routers, contadas en el código por generar_arquitectura.py.
        'rutas': str(int(rutas.group(1)) + int(rutas.group(2))), 'rutas_vnr': rutas.group(3),
        'tareas': _busca(r'^### Tareas \((\d+)\)', cat, 'las tareas del asistente en el catálogo').group(1),
        'carriles': ', '.join(carriles[:-1]) + (' y ' if len(carriles) > 1 else '') + carriles[-1],
        'lista_carriles': carriles, 'motores': motores,
        'pseudocodigo': pseudocodigo((raiz / PSEUDO).read_text(encoding='utf-8')),
        'estados': estados,
        'familias': familias, 'agentes': agentes, 'tipos_carril': tipos, 'estado_real': estado_real,
    }


def pseudocodigo(texto: str) -> list[tuple[str, str, str]]:
    """Los bloques ``## <id> — <título>`` de ``pseudocodigo.md`` con su código entre vallas (090:RF-23)."""
    bloques = re.findall(r'^## ([a-z0-9-]+) — ([^\n]+)\n\n```text\n(.*?)\n```$', texto, flags=re.M | re.S)
    if not bloques:
        raise SinCifra(f'{PSEUDO} sin bloques «## <id> — <título>» con su código')
    return bloques


def _exige_nombres(prefijo: str, esperados: list[str], hallados: list[str], donde: str, extra: tuple[str, ...] = ()) -> None:
    """090:RF-20, RF-22: cada nombre del código está en el C4, y el C4 no trae uno que el código ya no tiene."""
    faltan = [n for n in esperados if n not in hallados]
    sobran = [n for n in hallados if n not in esperados and n not in extra]
    if faltan or sobran:
        raise SinCifra(f'{donde}: {prefijo} que faltan {faltan} y que sobran {sobran}; '
                       f'añádalos o quítelos a mano, y luego {ORDEN}')


def comprobar_nombres(dsl: str, pagina: str, c: dict) -> None:
    _exige_nombres('carriles', c['lista_carriles'], re.findall(r'^\s*"Carril ([^"]+)" ', dsl, flags=re.M), DSL)
    _exige_nombres('motores', c['motores'], re.findall(r'^\s*"Motor ([^"]+)" ', dsl, flags=re.M), DSL, MOTORES_APARTE)
    _exige_nombres('carriles', c['lista_carriles'], re.findall(r"^\s*lane_(\w+): \{ label:", pagina, flags=re.M), HTML)
    _exige_nombres('motores', c['motores'], re.findall(r"^\s*motor_(\w+): \{ label:", pagina, flags=re.M), HTML, MOTORES_APARTE)


def elementos_ia(dsl: str) -> dict[str, dict]:
    """090:RF-27: los componentes del DSL con «Familia» o «Agente»: nombre → identificador, tipo y propiedades."""
    salida = {}
    for _ind, ident, nombre, _desc, tech, cuerpo in _BLOQUE.findall(dsl):
        props = dict(re.findall(r'^\s*"([^"]+)" "([^"]*)"\s*$', cuerpo, flags=re.M))
        for tipo in ('Familia', 'Agente'):
            if tipo in props:
                salida[props[tipo]] = {'id': ident, 'tipo': tipo.lower(), 'nombre': nombre, 'tech': tech, 'props': props}
    return salida


def _dynamic(dsl: str, clave: str) -> str | None:
    m = re.search(rf'^\s*dynamic \w+ "{clave}" "[^"]*" \{{\n(.*?)^\s*autoLayout', dsl, flags=re.M | re.S)
    return m.group(1) if m else None


def comprobar_inteligencia(dsl: str, pagina: str, c: dict) -> None:
    """090:RF-27 a RF-29: familias, agentes, relaciones, estado real, carriles y memoria; nombra lo que falta o sobra."""
    elementos = elementos_ia(dsl)
    familias, agentes = c['familias'], [a[0] for a in c['agentes']]
    _exige_nombres('familias', familias, [n for n, e in elementos.items() if e['tipo'] == 'familia'], DSL)
    _exige_nombres('agentes', agentes, [n for n, e in elementos.items() if e['tipo'] == 'agente'], DSL)
    _exige_nombres('familias', familias, re.findall(r"^\s*fam_(\w+): \{ label:", pagina, flags=re.M), HTML)
    _exige_nombres('agentes', agentes, re.findall(r"^\s*agt_(\w+): \{ label:", pagina, flags=re.M), HTML)

    def faltan(requeridas, hechas, agentes_ids) -> list[str]:
        salida = []
        for a, b in requeridas:
            for origen in (agentes_ids if a == 'agente' else [a]):
                if (origen, b) not in hechas:
                    salida.append(f'{origen} -> {b}')
        return salida

    # Solo las relaciones del modelo: una vista dinámica repite el paso con su número, y si se contara, borrar la
    # relación del modelo no lo vería nadie (la vista se quedaría con una flecha que el modelo ya no tiene).
    modelo = re.split(r'^\s*views \{', dsl, maxsplit=1, flags=re.M)[0]
    sin = faltan(RELACIONES_DSL, set(_RELACION.findall(modelo)), [elementos[a]['id'] for a in agentes])
    if sin:
        raise SinCifra(f'{DSL}: faltan las relaciones de la inteligencia {sin}; añádalas a mano, y luego {ORDEN}')
    sin = faltan(RELACIONES_PAGINA, set(re.findall(r"e\('(\w+)','(\w+)'", pagina)), [f'agt_{a}' for a in agentes])
    if sin:
        raise SinCifra(f'{HTML}: faltan las relaciones de la inteligencia {sin}; añádalas a mano, y luego {ORDEN}')

    # 090:RF-28: cada familia y cada agente con su estado, y solo los estados que el C4 sabe decir.
    del_fichero = c['estado_real'].get('elementos') or {}
    _exige_nombres('estados reales', familias + agentes, list(del_fichero), ESTADO)
    raros = sorted(n for n, e in del_fichero.items() if e.get('estado') not in ESTADOS)
    if raros:
        raise SinCifra(f'{ESTADO}: estados que no son ninguno de {list(ESTADOS)}: {raros}; {ORDEN_ESTADO}')

    # 090:RF-29: cada carril con al menos un elemento, sin carriles que el código ya no tiene.
    en_dsl = [m[2] for m in _CARRIL_DSL.findall(dsl)]
    _exige_nombres('carriles sin «Ejecuta en el carril»', c['lista_carriles'], list(dict.fromkeys(en_dsl)), DSL)
    relaciones = _RELACION.findall(modelo)
    for almacen in ALMACENES:
        escriben = [a for a, b in relaciones if b == almacen]
        leen = [b for a, b in relaciones if a == almacen]
        if not escriben or not leen:
            raise SinCifra(f'{DSL}: el almacén {almacen} sin quien escribe ({escriben}) o sin quien lee ({leen}); '
                           f'añádalo a mano, y luego {ORDEN}')
    vista = _dynamic(dsl, 'Aprendizaje')
    pasos = [b for _a, b in re.findall(r'^\s*(\w+) -> (\w+) "', vista or '', flags=re.M)]
    orden = [p for p in pasos if p in PASOS_APRENDIZAJE]
    if list(dict.fromkeys(orden)) != list(PASOS_APRENDIZAJE):
        raise SinCifra(f'{DSL}: la vista dinámica «Aprendizaje» no lleva {list(PASOS_APRENDIZAJE)} en su orden '
                       f'(lleva {orden}); corríjala a mano, y luego {ORDEN}')


def _limpio(texto: str, tope: int = 400) -> str:
    """Un valor que cabe en una propiedad del DSL, en una cadena de la página y en una celda de Markdown."""
    texto = re.sub(r'\s+', ' ', str(texto)).replace('"', '«').replace("'", '’').replace('|', '/').replace('\\', '/')
    return texto if len(texto) <= tope else texto[:tope - 1] + '…'


def _sustituye_prop(cuerpo: str, prop: str, valor: str, quien: str) -> str:
    nuevo, n = re.subn(rf'^(\s*"{prop}" )"[^"]*"', lambda m: f'{m.group(1)}"{valor}"', cuerpo, count=1, flags=re.M)
    if not n:
        raise SinCifra(f'el elemento «{quien}» del DSL sin la propiedad «{prop}»')
    return nuevo


def _estado_en_dsl(texto: str, c: dict) -> str:
    """090:RF-28: «Estado real», «En uso», «Desde» y «Evidencia» de cada familia y agente, del fichero de estado."""
    del_fichero = c['estado_real'].get('elementos') or {}

    def bloque(m: re.Match) -> str:
        props = dict(re.findall(r'^\s*"([^"]+)" "([^"]*)"\s*$', m.group(6), flags=re.M))
        nombre = props.get('Familia') or props.get('Agente')
        if nombre is None or nombre not in del_fichero:
            return m.group(0)
        e, cuerpo = del_fichero[nombre], m.group(6)
        for prop, valor in (('Estado real', e['estado']), ('En uso', e['en_uso']), ('Desde', e['fecha']),
                            ('Evidencia', e['evidencia'])):
            cuerpo = _sustituye_prop(cuerpo, prop, _limpio(valor), m.group(3))
        return m.group(0).replace(m.group(6), cuerpo, 1)

    return _BLOQUE.sub(bloque, texto)


def _carriles_en_dsl(texto: str, c: dict) -> str:
    """090:RF-29: cada «Ejecuta en el carril X» lleva como tecnología los tipos de trabajo de ese carril."""
    def tipos(m: re.Match) -> str:
        lista = c['tipos_carril'].get(m.group(3))
        return m.group(0) if lista is None else f'{m.group(1)} "{_limpio("tipos: " + ", ".join(lista), 2000)}"'
    return _CARRIL_DSL.sub(tipos, texto)


def _estado_en_pagina(texto: str, c: dict) -> str:
    del_fichero = c['estado_real'].get('elementos') or {}

    def nodo(m: re.Match) -> str:
        e = del_fichero.get(m.group(2))
        if e is None:
            return m.group(0)
        linea = m.group(0)
        for campo, valor in (('estado', e['estado']), ('evidencia', f"{e['fecha']} · en uso: {e['en_uso']} · {e['evidencia']}")):
            linea, n = re.subn(rf"({campo}: ')[^']*(')", lambda x: f'{x.group(1)}{_limpio(valor, 600)}{x.group(2)}', linea, count=1)
            if not n:
                raise SinCifra(f"el nodo {m.group(1)}_{m.group(2)} de la página sin «{campo}: '…'»")
        return linea

    return re.sub(r"^ +(fam|agt)_(\w+): \{.*$", nodo, texto, flags=re.M)


def tabla_estado(c: dict) -> str:
    """090:RF-28: la tabla «Estado real» de ``docs/ARQUITECTURA.md``, entre sus marcas."""
    real = c['estado_real']
    filas = ['| Elemento | Tipo | Estado real | En uso | Desde | Evidencia |', '| --- | --- | --- | --- | --- | --- |']
    for nombre in c['familias'] + [a[0] for a in c['agentes']]:
        e = (real.get('elementos') or {}).get(nombre)
        if e is None:
            continue
        filas.append(f"| `{nombre}` | {e['tipo']} | {_limpio(e['estado'])} | {_limpio(e['en_uso'])} | {e['fecha']} | "
                     f"{_limpio(e['evidencia'], 600)} |")
    return '\n'.join([ESTADO_INICIO, '', f"Deducido el {real.get('fecha')} por `{ORDEN_ESTADO}` de "
                      f"{', '.join(real.get('fuentes') or [])}; lo escribe `{ORDEN}` desde `{ESTADO}`.", '', *filas, '',
                      ESTADO_FIN])


def arquitectura_al_dia(texto: str, c: dict) -> str:
    if texto.count(ESTADO_INICIO) != 1 or texto.count(ESTADO_FIN) != 1:
        raise SinCifra(f'{ARQ} sin una sola pareja de marcas {ESTADO_INICIO} … {ESTADO_FIN}')
    antes, resto = texto.split(ESTADO_INICIO, 1)
    return antes + tabla_estado(c) + resto.split(ESTADO_FIN, 1)[1]


def _json(ruta: Path) -> dict | None:
    try:
        dato = json.loads(ruta.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    return dato if isinstance(dato, dict) else None


def _fecha(ruta: Path) -> str:
    from datetime import datetime
    return datetime.fromtimestamp(ruta.stat().st_mtime).strftime('%Y-%m-%d')


def _tareas_abiertas(raiz: Path, specs: tuple[str, ...]) -> list[str]:
    """Las tareas sin marcar de esas specs, «NNN Tn» y con «[Colab]» las que se cierran en Colab."""
    salida = []
    for spec in specs:
        for tareas in sorted((raiz / 'specs').glob(f'{spec}-*/tasks.md')):
            for t, resto in re.findall(r'^- \[ \] (T\d+\w*)\.?(.*)$', tareas.read_text(encoding='utf-8'), flags=re.M):
                salida.append(f'{spec} {t}' + (' [Colab]' if 'colab' in resto.lower() else ''))
    return salida


def _registros_de(raiz: Path) -> dict:
    """``_REGISTROS_DE_FAMILIA`` de ``model_registry.py``, leído sin importar el paquete."""
    cuerpo = ast.parse((raiz / 'src/convertersmartgrid/aplicacion/model_registry.py').read_text(encoding='utf-8')).body
    for nodo in cuerpo:
        objetivo = nodo.targets[0] if isinstance(nodo, ast.Assign) else getattr(nodo, 'target', None)
        if getattr(objetivo, 'id', None) == '_REGISTROS_DE_FAMILIA':
            return ast.literal_eval(nodo.value)
    return {}


def estado_real(asistente: Path, gemelo: Path | None, raiz: Path, familias: list[str], agentes: list[str]) -> dict:
    """090:RF-28: el estado de cada familia y agente con su evidencia, de lo que hay en disco; nunca de lo que se espera.

    Por familia: el último ciclo de ``aprendizaje/ciclos`` que la entrenó manda sobre el registro, porque es más
    reciente; si no la entrenó, la última decisión del registro (``latest.json`` de sus nombres). El puntero en uso es
    ``active.json`` del registro o el ``promovido.json`` de su carpeta. Por agente: si el registro no tiene uno activo,
    propone en sombra (114:RF-7). Las tareas abiertas de sus specs completan la evidencia."""
    asistente = Path(asistente)
    if str(Path(raiz) / 'src') not in sys.path:
        sys.path.insert(0, str(Path(raiz) / 'src'))
    from convertersmartgrid.dominio.runtime_paths import ruta_vecina

    def vecina(base: Path, origen: str, *destino: str) -> Path:
        # 065:RF-29: con el almacén de la web, cada pieza en su tipo; con una carpeta dada a mano, como antes.
        return ruta_vecina(base, (origen,), destino)

    gemelo = Path(gemelo) if gemelo else vecina(asistente, '_asistente', '_digital_twin')
    registro = vecina(asistente, '_asistente', '_asistente', 'model_registry')
    raices = {'asistente': asistente, 'gemelo': gemelo}
    ciclos = sorted(vecina(asistente, '_asistente', '_asistente', 'aprendizaje', 'ciclos').glob('*/ciclo.json'),
                    key=lambda p: p.stat().st_mtime)
    ciclo = _json(ciclos[-1]) if ciclos else None
    etapas = {e.get('model'): e for e in (ciclo or {}).get('etapas', []) if isinstance(e, dict)}
    alias = _registros_de(raiz)

    # La etiqueta es la ruta lógica del componente, la misma con cualquier disposición de los datos. Con los tipos
    # separados (065:RF-29) el registro va en ``datos/modelos/model_registry``, fuera de ``_asistente``: el 2026-12-06
    # la puerta escribió «latest.json» a secas donde el árbol tenía «_asistente/model_registry/…/latest.json», y el C4
    # dejó de coincidir según quién lo generara. Cada raíz lógica se resuelve como la usa el programa, la más larga antes.
    logicas = [('_asistente/model_registry', registro),
               ('_asistente/aprendizaje', vecina(asistente, '_asistente', '_asistente', 'aprendizaje')),
               ('_asistente/modelos', vecina(asistente, '_asistente', '_asistente', 'modelos')),
               ('_digital_twin/modelos', vecina(gemelo, '_digital_twin', '_digital_twin', 'modelos')),
               ('_digital_twin/modelos_temporales', vecina(gemelo, '_digital_twin', '_digital_twin',
                                                           'modelos_temporales')),
               ('_asistente', asistente), ('_digital_twin', gemelo)]
    logicas.sort(key=lambda par: len(Path(par[1]).parts), reverse=True)

    def corto(ruta: Path) -> str:
        for nombre, base in logicas:
            try:
                rel = Path(ruta).relative_to(base).as_posix()
            except ValueError:
                continue
            rel = re.sub(r'([0-9a-f]{8})[0-9a-f]{56}', r'\1…', rel)
            return f'{nombre}/{rel}' if rel != '.' else nombre
        return Path(ruta).name

    elementos, fechas = {}, []
    for f in familias:
        decision = fuente = None
        if f in etapas and ciclos:
            e = etapas[f]
            detalle = _json(ciclos[-1].parent / 'etapas' / f'{f}.json') or {}
            fuente = ciclos[-1].parent / 'etapas' / f'{f}.json' if detalle else ciclos[-1]
            decision = {'status': e.get('status') or detalle.get('status'),
                        'motivo': detalle.get('motivo') or e.get('reason') or ''}
        ultimos = [registro / n / 'latest.json' for n in alias.get(f, (f,)) if (registro / n / 'latest.json').is_file()]
        ultimo = max(ultimos, key=lambda p: p.stat().st_mtime) if ultimos else None
        if decision is None and ultimo is not None:
            dato = _json(ultimo) or {}
            cand = registro / ultimo.parent.name / 'candidates' / str(dato.get('candidate_id')) / 'decision.json'
            d = _json(cand) or {}
            fuente = ultimo
            decision = {'status': dato.get('status'), 'motivo': d.get('reason') or '; '.join(d.get('fallos') or ())}
        activos = [registro / n / 'active.json' for n in alias.get(f, (f,)) if (registro / n / 'active.json').is_file()]
        componente = {'asistente': '_asistente', 'gemelo': '_digital_twin'}.get(PUNTEROS.get(f, ('',))[0], '')
        puntero = (vecina(raices[PUNTEROS[f][0]], componente, componente, *PUNTEROS[f][1].split('/'))
                   if f in PUNTEROS else None)
        version = (_json(puntero) or {}).get('version') if puntero and puntero.is_file() else None
        if version and version.startswith('prov-'):
            en_uso, promovido = f'{version}, uso provisional decidido por el usuario sin pasar las puertas (085:RF-26)', False
        elif version:
            en_uso, promovido = f'{version} ({corto(puntero)})', True
        elif activos:
            dato = _json(activos[0]) or {}
            en_uso, promovido = f"{str(dato.get('candidate_id'))[:16]} ({corto(activos[0])})", True
        else:
            en_uso, promovido = 'ninguno', False
        tareas = _tareas_abiertas(raiz, SPECS_DE.get(f, ()))
        status = (decision or {}).get('status')
        if status == 'BLOQUEADO_POR_DATOS':
            estado = BLOQUEADO
        elif status == 'ERROR_ENTORNO':
            estado = PENDIENTE_COLAB if any('[Colab]' in t for t in tareas) else SIN_CORRIDA
        elif promovido:
            estado = EN_USO
        elif status == 'RECHAZADO':
            estado = RECHAZADO
        elif status == 'PROMOVIDO':
            estado = APROBADO
        else:
            estado = SIN_CORRIDA
        partes = [f"{corto(fuente)}: {status}" + (f" ({decision['motivo']})" if decision and decision['motivo'] else '')
                  if fuente else 'sin decisión en el registro ni en el último ciclo']
        if estado == EN_USO and status != 'PROMOVIDO' and fuente:
            # El clasificador del 04-12: el promovido sigue en uso y el candidato siguiente no pasó; las dos cosas son ciertas.
            partes[0] = 'el último candidato no lo sustituye: ' + partes[0]
        if tareas:
            partes.append('tareas abiertas: ' + ', '.join(tareas))
        fecha = _fecha(fuente) if fuente else '—'
        if fuente:
            fechas.append(fecha)
        elementos[f] = {'tipo': 'familia', 'estado': estado, 'en_uso': en_uso, 'fecha': fecha,
                        'evidencia': _limpio('; '.join(partes), 500)}
    for a in agentes:
        activos = registro / a / 'active.json'
        tareas = _tareas_abiertas(raiz, SPECS_DE.get(a, ()))
        if activos.is_file():
            estado, en_uso, fecha = EN_USO, corto(activos), _fecha(activos)
            fechas.append(fecha)
        else:
            estado, en_uso, fecha = EN_SOMBRA, 'ninguno: propone en sombra, fuera del ciclo y del registro (050 T12)', '—'
        partes = [f'sin candidato en {corto(registro)}' if not activos.is_file() else f'promovido en {corto(activos)}']
        if tareas:
            partes.append('tareas abiertas: ' + ', '.join(tareas))
        elementos[a] = {'tipo': 'agente', 'estado': estado, 'en_uso': en_uso, 'fecha': fecha,
                        'evidencia': _limpio('; '.join(partes), 500)}
    fuentes = ['_asistente/model_registry', '_asistente/modelos/*/promovido.json', '_digital_twin/modelos*/promovido.json']
    if ciclos:
        fuentes.append(corto(ciclos[-1]))
    fuentes.append('las tareas abiertas de specs/')
    return {'fecha': max(fechas) if fechas else '—', 'fuentes': fuentes, 'elementos': elementos}


_CITA = re.compile(r'((?:src|tools)/[\w/]+\.py)::([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)?)')


def citas(texto: str) -> list[tuple[str, str]]:
    """Las citas ``ruta.py::función`` (o ``ruta.py::Clase.método``) del pseudocódigo, sin repetir."""
    return sorted(set(_CITA.findall(texto)))


def citas_sin_codigo(texto: str, raiz: Path) -> list[str]:
    """090:RF-23: las citas cuyo fichero no existe o no define esa función, clase o método en su nivel superior."""
    faltan = []
    # Un árbol por fichero: el 05-12 services.py (5 800 líneas) se analizaba 21 veces y, con 2 GB libres, el
    # analizador de Python cayó con un SyntaxError falso en líneas distintas en cada corrida.
    arboles: dict[str, list] = {}
    for ruta, nombre in citas(texto):
        fichero = raiz / ruta
        if not fichero.is_file():
            faltan.append(f'{ruta}::{nombre}')
            continue
        if ruta not in arboles:
            arboles[ruta] = ast.parse(fichero.read_text(encoding='utf-8')).body
        cuerpo = arboles[ruta]
        for parte in nombre.split('.'):
            nodo = next((d for d in cuerpo if isinstance(d, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
                         and d.name == parte), None)
            if nodo is None:
                faltan.append(f'{ruta}::{nombre}')
                break
            cuerpo = nodo.body
    return faltan


def vistas_sin_pestana(pagina: str) -> list[str]:
    """Pestañas de la página (``data-view``) sin su vista en ``views``: la exportación (RF-26) no podría dibujarlas."""
    vistas = set(re.findall(r'^ {8}(\w+): \{\n {10}(?:pseudo|title):', pagina, flags=re.M))
    return [v for v in dict.fromkeys(re.findall(r'data-view="([^"]+)"', pagina)) if v not in vistas]


def _pseudocodigo_html(bloques: list[tuple[str, str, str]]) -> str:
    partes = [PSEUDO_INICIO, '  <section class="c4-pseudo" aria-label="Pseudocódigo de cada flujo">',
              f'    <h3 class="c4-pseudo-title">Pseudocódigo de cada flujo <small>(copiado de {PSEUDO})</small></h3>']
    for ident, titulo, codigo in bloques:
        partes += [f'    <details id="pseudo-{ident}" class="c4-pseudo-block">',
                   f'      <summary>{html.escape(titulo)}</summary>',
                   f'      <pre><code>{html.escape(codigo)}</code></pre>',
                   '    </details>']
    return '\n'.join(partes + ['  </section>', PSEUDO_FIN])


def _cambia(patron: str, nuevo, texto: str, que: str) -> str:
    texto2, n = re.subn(patron, nuevo, texto, count=1, flags=re.M)
    if not n:
        raise SinCifra(f'no encuentro {que}')
    return texto2


def _marca_por_estado(lineas: list[str], estados: dict) -> list[str]:
    """Añade o quita «en implementación» (etiqueta y propiedad «Estado») de cada elemento con «Spec»."""
    salida = list(lineas)
    for h, linea in enumerate(lineas):
        cab = re.match(r'^( *)\w+ = (?:softwareSystem|container|component) ".*\{\s*$', linea)
        if not cab:
            continue
        ind = len(cab.group(1))
        hijo, cierre = ' ' * (ind + 4), ' ' * ind + '}'
        tags = props = spec = None
        k = h + 1
        while k < len(lineas) and lineas[k].rstrip() != cierre:
            if lineas[k].startswith(hijo + 'tags "'):
                tags = k
            elif lineas[k].rstrip() == hijo + 'properties {':
                props = k
                j = k + 1
                while lineas[j].rstrip() != hijo + '}':
                    s = re.search(r'"Spec" "(\d{3})"', lineas[j])
                    spec = s.group(1) if s else spec
                    j += 1
            k += 1
        if spec is None or tags is None or spec not in estados:
            continue
        pendiente = estados[spec] != 'cumplida'
        actuales = re.search(r'tags "([^"]*)"', salida[tags]).group(1).split(',')
        nuevos = [t for t in actuales if t != EN_IMPL] + ([EN_IMPL] if pendiente else [])
        salida[tags] = re.sub(r'tags "[^"]*"', f'tags "{",".join(nuevos)}"', salida[tags])
        j = props + 1
        estado_en = None
        while salida[j].rstrip() != hijo + '}':
            if re.search(r'^\s*"Estado" ', salida[j]):
                estado_en = j
            j += 1
        if pendiente and estado_en is None:
            # Se añade a la misma línea de «properties {» para no mover los índices de las líneas de abajo.
            salida[props] = salida[props] + '\n' + ' ' * (ind + 8) + f'"Estado" "{EN_IMPL}"'
        elif not pendiente and estado_en is not None:
            salida[estado_en] = None
    return [x for x in salida if x is not None]


def dsl_al_dia(texto: str, c: dict) -> str:
    """El DSL con sus cifras al día; lo escrito a mano no se toca."""
    texto = _cambia(r'(\d+) módulos de Python en (\d+) subsistemas', f'{c["modulos"]} módulos de Python en {len(c["grupos"])} subsistemas',
                    texto, 'la cabecera «N módulos de Python en M subsistemas» del DSL')
    texto = _cambia(r'REST y WebSocket: \d+ rutas y \d+ del VNR-GIS', f'REST y WebSocket: {c["rutas"]} rutas y {c["rutas_vnr"]} del VNR-GIS',
                    texto, 'las rutas de la API en el DSL')
    texto = _cambia(r'^(\s*assistant = container "[^"]+" ")\d+ tareas;', rf'\g<1>{c["tareas"]} tareas;', texto,
                    'las tareas del asistente en el DSL')
    texto = _cambia(r'^(\s*jobs = container "[^"]+" ")Carriles [^;"]+;', rf'\g<1>Carriles {c["carriles"]};', texto,
                    'los carriles en el DSL')

    def ficheros(m: re.Match) -> str:
        sub = re.search(r'"Subsistemas" "([^"]+)"', texto[m.end():])
        if not sub:
            raise SinCifra(f'el componente «{m.group(2)}» no tiene «Subsistemas»')
        faltan = [g for g in sub.group(1).split(' | ') if g not in c['ficheros']]
        if faltan:
            raise SinCifra(f'«Subsistemas» de «{m.group(2)}» que no están en el catálogo: {faltan}')
        return f'{m.group(1)}({sum(c["ficheros"][g] for g in sub.group(1).split(" | "))} ficheros)'

    texto = re.sub(r'(component "([^"]+)" "[^"]*?)\(\d+ ficheros\)', ficheros, texto)
    texto = _carriles_en_dsl(_estado_en_dsl(texto, c), c)
    return '\n'.join(_marca_por_estado(texto.split('\n'), c['estados']))


def _rango(specs: list[str]) -> str:
    if not specs:
        return 'ninguna'
    numeros = sorted(int(s) for s in specs)
    if numeros == list(range(numeros[0], numeros[-1] + 1)) and len(numeros) > 1:
        return f'{numeros[0]} a {numeros[-1]}'
    return ', '.join(str(n) for n in numeros)


def html_al_dia(texto: str, dsl: str, c: dict) -> str:
    """La página con las cifras del DSL y del catálogo."""
    marcadas = sorted({s for cuerpo in re.findall(r'tags "[^"]*en implementación[^"]*"(.*?)\n {8,12}\}', dsl, flags=re.S)
                       for s in re.findall(r'"Spec" "(\d{3})"', cuerpo)})
    texto = _cambia(r'en implementación \(specs [^)]*\)\. \d+ módulos de Python en \d+ subsistemas',
                    f'en implementación (specs {_rango(marcadas)}). {c["modulos"]} módulos de Python en {len(c["grupos"])} subsistemas',
                    texto, 'la leyenda de la página')
    texto = _cambia(r"tech: 'FastAPI, \d+ \+ \d+ rutas'", f"tech: 'FastAPI, {c['rutas']} + {c['rutas_vnr']} rutas'", texto,
                    'las rutas de la API en la página')
    texto = _cambia(r"^(\s*assistant: \{.*detail: ')\d+ tareas;", rf"\g<1>{c['tareas']} tareas;", texto,
                    'las tareas del asistente en la página')
    texto = _cambia(r"^(\s*jobs: \{.*detail: ')Carriles [^;']+;", rf"\g<1>Carriles {c['carriles']};", texto,
                    'los carriles en la página')
    componentes = {n: f for n, f in re.findall(r'component "([^"]+)" "[^"]*\((\d+) ficheros\)', dsl)}
    if texto.count(PSEUDO_INICIO) != 1 or texto.count(PSEUDO_FIN) != 1:
        raise SinCifra(f'la página sin una sola pareja de marcas {PSEUDO_INICIO} … {PSEUDO_FIN}')
    antes, resto = texto.split(PSEUDO_INICIO, 1)
    texto = antes + _pseudocodigo_html(c['pseudocodigo']) + resto.split(PSEUDO_FIN, 1)[1]

    def nodo(m: re.Match) -> str:
        if m.group(2) not in componentes:
            raise SinCifra(f'el componente «{m.group(2)}» de la página no está en el DSL')
        return f"{m.group(1)}{componentes[m.group(2)]} ficheros'"

    texto = re.sub(r"^( +c[A-Z]\w*: \{ label: '([^']+)', tech: ')\d+ ficheros'", nodo, texto, flags=re.M)
    texto = _estado_en_pagina(texto, c)

    # 090:RF-31: un nodo con «spec» dice lo que es en su «tech» y su estado solo con el trazo: discontinuo
    # («status: PLAN») mientras su spec no esté cumplida. Hasta el 05-12 el rótulo decía «spec 109 cumplida».
    def plan(m: re.Match) -> str:
        linea = m.group(0).replace(', status: PLAN', '')
        if c['estados'].get(m.group(1), 'cumplida') == 'cumplida':
            return linea
        return linea.replace(f"spec: '{m.group(1)}'", f"spec: '{m.group(1)}', status: PLAN", 1)

    return re.sub(r"^ +\w+: \{ label: '[^']+', tech: '[^']*', spec: '(\d{3})'.*$", plan, texto, flags=re.M)


# ------------------------------------------------------------------ 090:RF-30: textos enteros en cada caja
#: Los anchos medios de letra y los márgenes de la página (``ANCHO_LETRA`` y ``textosDeCaja`` en su guion): la página
#: parte los textos con estas mismas cuentas, así que lo que aquí cabe, allí cabe. El 05-12 el usuario vio
#: «src/convertersmartgrid/pre…» y títulos encimados con su tecnología.
ANCHO_LETRA = {'titulo': 8.2, 'texto': 6.7, 'estado': 7.1}
MARGEN_IZQ, MARGEN_DER = 14, 10
_TAMANOS = {'n': (190, 88), 'g': (170, 92), 'k': (200, 92)}


def partir(texto: str, max_letras: int) -> list[str]:
    """Las líneas de ``partir`` de la página: por palabras, sin cortar ninguna."""
    lineas, linea = [], ''
    for palabra in str(texto).split():
        prueba = f'{linea} {palabra}' if linea else palabra
        if len(prueba) > max_letras and linea:
            lineas.append(linea)
            linea = palabra
        else:
            linea = prueba
    return lineas + ([linea] if linea else [])


def ruta_corta(ruta: str, max_letras: int) -> list[str]:
    """``rutaCorta`` de la página: la ruta entera, la de dentro del paquete, carpeta y fichero o el fichero, partido
    por «_» o «-» si ni así cabe; nunca con puntos suspensivos."""
    partes = [p for p in ruta.split('/') if p]
    formas = [ruta, re.sub(r'^src/convertersmartgrid/', '', ruta), '/'.join(partes[-2:]), partes[-1] if partes else ruta]
    for forma in formas:
        if len(forma) <= max_letras:
            return [forma]
    return [x.replace('_ ', '_').replace('- ', '-') for x in partir(re.sub(r'([_-])', r'\1 ', formas[-1]), max_letras)]


def textos_de_caja(nodo: dict, w: float) -> dict[str, list[str]]:
    ancho = w - MARGEN_IZQ - MARGEN_DER
    return {'titulo': partir(nodo['label'], int(ancho // ANCHO_LETRA['titulo'])),
            'tech': partir(nodo['tech'], int(ancho // ANCHO_LETRA['texto'])),
            'estado': partir(nodo['estado'], int(ancho // ANCHO_LETRA['estado'])) if nodo.get('estado') else [],
            'ruta': ruta_corta(nodo['path'], int(ancho // ANCHO_LETRA['texto']))}


def alto_minimo(textos: dict[str, list[str]]) -> int:
    """El título baja 18 px por línea desde 22; ruta, tecnología y estado suben 15 px por línea desde el fondo."""
    abajo = len(textos['tech']) + len(textos['estado']) + len(textos['ruta'])
    return 48 + 18 * (len(textos['titulo']) - 1) + 15 * (abajo - 1)


def nodos_de_pagina(pagina: str) -> dict[str, dict]:
    """Los nodos de ``common`` con su rótulo, tecnología, ruta y estado."""
    salida = {}
    for ident, cuerpo in re.findall(r"^ +(\w+): \{ (label: .*)\},?$", pagina, flags=re.M):
        campos = dict(re.findall(r"(\w+): '([^']*)'", cuerpo))
        if {'label', 'tech', 'path'} <= set(campos):
            salida[ident] = campos
    return salida


def vistas_de_pagina(pagina: str) -> dict[str, list[tuple[str, float, float]]]:
    """Cada vista de ``views`` con sus cajas (identificador, ancho y alto), de las llamadas ``n``, ``g`` y ``k``."""
    tamanos = dict(_TAMANOS)
    for f, w, h in (('g', 'CW', 'CH'), ('k', 'KW', 'KH')):
        m = re.search(rf'const {w} = (\d+), {h} = (\d+);', pagina)
        if m:
            tamanos[f] = (float(m.group(1)), float(m.group(2)))
    bloque = pagina.split('const views = {', 1)[1].split('\n      };', 1)[0]
    salida = {}
    for nombre, cuerpo in re.findall(r'^ {8}(\w+): \{\n(.*?)^ {8}\}', bloque, flags=re.M | re.S):
        nodos = cuerpo.split('nodes: [', 1)[1].split('edges: [', 1)[0] if 'nodes: [' in cuerpo else ''
        cajas = []
        for f, ident, resto in re.findall(r"\b([ngk])\('(\w+)'((?:,\s*[\d.]+)*)\)", nodos):
            numeros = [float(x) for x in re.findall(r'[\d.]+', resto)]
            w, h = tamanos[f]
            if f == 'n':
                w = numeros[2] if len(numeros) > 2 else w
                h = numeros[3] if len(numeros) > 3 else h
            cajas.append((ident, w, h))
        salida[nombre] = cajas
    return salida


def textos_que_no_caben(pagina: str) -> list[str]:
    """090:RF-30: las cajas cuyo texto, partido como lo parte la página, no cabe en su alto."""
    nodos = nodos_de_pagina(pagina)
    faltan = []
    for vista, cajas in vistas_de_pagina(pagina).items():
        for ident, w, h in cajas:
            if ident not in nodos:
                faltan.append(f'{vista}: la caja {ident} no está en «common»')
                continue
            textos = textos_de_caja(nodos[ident], w)
            if alto_minimo(textos) > h:
                faltan.append(f'{vista}: {ident} pide {alto_minimo(textos)} px de alto y tiene {h:g}')
    return faltan


# ------------------------------------------------------------------ 090:RF-31 y RF-32: fuentes y flujo real
#: 090:RF-31: las tres fuentes de red independientes, en la página y en el DSL.
FUENTES_PAGINA = ('txtSource', 'mdbSource', 'vnrSource')
FUENTES_DSL = ('fuentes', 'fuenteMdb', 'vnrGis')
#: 090:RF-32: los pasos del flujo de hoy en su orden: los corren tools/sistema_web.py (1 a 8) y el orquestador del
#: asistente (9 a 12). Cada paso nombra su carril, que tiene que ser uno de LANES.
PASOS_FLUJO = ('fuente', 'conversión', 'importación y caso base', 'escaneo', 'libros y máximas', 'calibración del año 00',
               'cargas nuevas', 'escalera de obras', 'estudios', 'pide', 'informes', 'pit, vad y vnr')


def comprobar_fuentes_y_flujo(dsl: str, pagina: str, c: dict) -> None:
    vistas = vistas_de_pagina(pagina)
    contexto = [i for i, _w, _h in vistas.get('context', [])]
    faltan = [f for f in FUENTES_PAGINA if f not in contexto]
    faltan += [f'DSL {f}' for f in FUENTES_DSL if not re.search(rf'^\s*{f} = softwareSystem ', dsl, flags=re.M)]
    if faltan:
        raise SinCifra(f'el contexto sin sus tres fuentes de red: {faltan}; añádalas a mano, y luego {ORDEN}')
    nodos = nodos_de_pagina(pagina)
    pasos = [i for i, _w, _h in vistas.get('flujo', [])]
    rotulos = [re.sub(r'^\d+\.\s*', '', nodos[p]['label']).lower() if p in nodos else p for p in pasos]
    if len(rotulos) != len(PASOS_FLUJO) or any(not r.startswith(e) for r, e in zip(rotulos, PASOS_FLUJO)):
        raise SinCifra(f'{HTML}: la vista «flujo» no lleva los pasos {list(PASOS_FLUJO)} en su orden (lleva {rotulos}); '
                       f'corríjala a mano, y luego {ORDEN}')
    for p in pasos:
        carril = re.search(r'[Cc]arril (\w+)', nodos[p]['tech'])
        if not carril or carril.group(1) not in c['lista_carriles']:
            raise SinCifra(f'{HTML}: el paso {p} no nombra un carril de LANES ({nodos[p]["tech"]})')
    vista = _dynamic(dsl, 'FlujoReal') or ''
    numeros = [int(n) for n in re.findall(r'-> \w+ "(\d+)', vista)]
    if not numeros or numeros != sorted(numeros) or numeros[-1] != len(PASOS_FLUJO):
        raise SinCifra(f'{DSL}: la vista dinámica «FlujoReal» no lleva los pasos 1 a {len(PASOS_FLUJO)} en su orden; '
                       f'corríjala a mano, y luego {ORDEN}')


# ------------------------------------------------------------------ 090:RF-34 y RF-35: las imágenes, por huella
#: Lo que dibuja la exportación: si nada de esto cambia, las PNG y el PDF siguen valiendo.
ENTRADAS_IMAGENES = (HTML, DSL, PSEUDO, ESTADO, 'frontend/scripts/exportar-c4.mjs', 'tools/build_interactive_architecture.py')
EXPORTACION = 'docs/architecture/c4_exportacion.json'
ORDEN_IMAGENES = 'node frontend/scripts/exportar-c4.mjs'


def huella_imagenes(raiz: Path) -> str:
    """La huella de las entradas del dibujo, con saltos de línea normalizados (un checkout en Windows no la cambia)."""
    import hashlib
    h = hashlib.sha256()
    for rel in ENTRADAS_IMAGENES:
        h.update(rel.encode('utf-8') + b'\n' + (raiz / rel).read_bytes().replace(b'\r\n', b'\n') + b'\n')
    return h.hexdigest()


def imagenes_viejas(raiz: Path) -> list[str]:
    """090:RF-35: lo que no corresponde a sus entradas: huella distinta, una PNG o el PDF que faltan o no son los
    registrados, una vista sin su PNG o con textos encimados según la exportación."""
    import hashlib
    ruta = raiz / EXPORTACION
    if not ruta.is_file():
        return [f'falta {EXPORTACION}']
    dato = json.loads(ruta.read_text(encoding='utf-8'))
    salida = []
    if dato.get('huella') != huella_imagenes(raiz):
        salida.append('la huella de las entradas cambió desde la última exportación')
    pagina = (raiz / HTML).read_text(encoding='utf-8')
    vistas = list(dict.fromkeys(re.findall(r'data-view="([^"]+)"', pagina)))
    registradas = dato.get('vistas') or {}
    for v in vistas:
        if v not in registradas:
            salida.append(f'la vista {v} sin su PNG')
    for v, e in registradas.items():
        png = raiz / 'docs/architecture' / e.get('png', '')
        if not png.is_file() or hashlib.sha256(png.read_bytes()).hexdigest() != e.get('sha256'):
            salida.append(f'{e.get("png")} falta o no es la exportada')
        if e.get('fallos'):
            salida.append(f'la vista {v} con textos encimados o fuera de su caja: {e["fallos"]}')
    pdf = raiz / 'docs/architecture/plano_flujo_arquitectura_converter_smart_grid.pdf'
    if not pdf.is_file() or hashlib.sha256(pdf.read_bytes()).hexdigest() != (dato.get('pdf') or {}).get('sha256'):
        salida.append('el PDF del plano falta o no es el exportado')
    return salida


def generar(raiz: Path) -> dict[str, str]:
    c = cifras(raiz)
    dsl = dsl_al_dia((raiz / DSL).read_text(encoding='utf-8'), c)
    pagina = html_al_dia((raiz / HTML).read_text(encoding='utf-8'), dsl, c)
    comprobar_nombres(dsl, pagina, c)
    comprobar_inteligencia(dsl, pagina, c)
    comprobar_fuentes_y_flujo(dsl, pagina, c)
    no_caben = textos_que_no_caben(pagina)
    if no_caben:
        raise SinCifra(f'{HTML}: textos que no caben en su caja: {no_caben}; agrande la caja a mano, y luego {ORDEN}')
    sin_codigo = sorted(f"{n}: {e['props'].get('Código')}" for n, e in elementos_ia(dsl).items()
                        if not e['props'].get('Código') or not (raiz / e['props']['Código']).is_file())
    if sin_codigo:
        raise SinCifra(f'{DSL}: familias o agentes sin «Código» que exista: {sin_codigo}; corríjalo a mano, y luego {ORDEN}')
    arquitectura = arquitectura_al_dia((raiz / ARQ).read_text(encoding='utf-8'), c)
    faltan = citas_sin_codigo((raiz / PSEUDO).read_text(encoding='utf-8'), raiz)
    if faltan:
        raise SinCifra(f'{PSEUDO} cita funciones que no existen: {faltan}; corrija la cita y luego {ORDEN}')
    sin_vista = vistas_sin_pestana(pagina)
    if sin_vista:
        raise SinCifra(f'{HTML}: pestañas sin su vista en «views»: {sin_vista}')
    return {DSL: dsl, HTML: pagina, ARQ: arquitectura}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    grupo = p.add_mutually_exclusive_group(required=True)
    grupo.add_argument('--escribir', action='store_true', help='reescribe las cifras del DSL y de la página')
    grupo.add_argument('--comprobar', action='store_true', help='sale con 1 si alguna cifra no está al día')
    grupo.add_argument('--estado-desde', type=Path, metavar='ASISTENTE',
                       help=f'deduce el estado real de cada familia y agente de la carpeta del asistente y escribe {ESTADO} (090:RF-28)')
    grupo.add_argument('--huella', action='store_true', help='imprime la huella de las entradas del dibujo (090:RF-34)')
    grupo.add_argument('--comprobar-imagenes', action='store_true',
                       help=f'sale con 1 si las PNG o el PDF no corresponden a sus entradas (090:RF-35); lo arregla {ORDEN_IMAGENES}')
    p.add_argument('--gemelo', type=Path, help='carpeta del gemelo (por defecto, _digital_twin junto a la del asistente)')
    p.add_argument('--raiz', type=Path, default=RAIZ, help='raíz del repositorio')
    args = p.parse_args(argv)
    if args.huella:
        print(huella_imagenes(args.raiz))
        return 0
    if args.comprobar_imagenes:
        viejas = imagenes_viejas(args.raiz)
        if viejas:
            print(f'Las imágenes del C4 no corresponden al diseño: {"; ".join(viejas)}. Regenérelas: {ORDEN_IMAGENES}')
            return 1
        print('Imágenes del C4 al día')
        return 0
    if args.estado_desde is not None:
        if not args.estado_desde.is_dir():
            print(f'generar_c4: no existe la carpeta del asistente {args.estado_desde}')
            return 2
        cat = (args.raiz / CATALOGO).read_text(encoding='utf-8')
        try:
            familias = re.findall(r'`([^`]+)`', _busca(r'^Orden de entrenamiento: (.+)$', cat, 'las familias en el catálogo').group(1))
            agentes = re.findall(r'^`([^`]+)` \(|; `([^`]+)` \(', _busca(r'^### Agentes MADRL\n\n(.+)$', cat, 'los agentes en el catálogo').group(1))
        except SinCifra as exc:
            print(f'generar_c4: {exc}')
            return 2
        agentes = [a or b for a, b in agentes]
        dato = estado_real(args.estado_desde, args.gemelo, args.raiz, familias, agentes)
        (args.raiz / ESTADO).write_text(json.dumps(dato, ensure_ascii=False, indent=2) + '\n', encoding='utf-8', newline='\n')
        print(f'{ESTADO}: ' + ', '.join(f"{n} {e['estado']}" for n, e in dato['elementos'].items()))
        return 0
    try:
        nuevos = generar(args.raiz)
    except SinCifra as exc:
        print(f'generar_c4: {exc}')
        return 2
    distintos = [r for r, t in nuevos.items() if (args.raiz / r).read_text(encoding='utf-8') != t]
    if args.comprobar:
        if distintos:
            print(f'{", ".join(distintos)} no está al día con {CATALOGO}: {ORDEN}')
            return 1
        print('C4 al día')
        return 0
    for ruta in distintos:
        (args.raiz / ruta).write_text(nuevos[ruta], encoding='utf-8', newline='\n')
    return 0


if __name__ == '__main__':
    sys.exit(main())

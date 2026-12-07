"""La Norma Tarifas (RCD 217-2013-OS/CD) completa en la biblioteca normativa, artículo por artículo (107:RF-59).

Por qué (usuario, 2026-12-06): «para el PIT debe leer la normativa Tarifas ya descargada en la biblioteca de normas» y
«la Norma Tarifas es la base del módulo PIT, y también del dataset de entrenamiento del RAG». La biblioteca solo tenía
las reglas sueltas que el código usaba (11 en ``rcd_217_2013.json`` y las de sus ampliaciones); el resto del texto
(etapas, diagnóstico, alternativas, evaluación, formatos) no estaba, y el asistente no podía citarlo.

Qué hace. Lee la copia de texto de la norma ya descargada (nunca la descarga), comprueba su huella contra la que la
biblioteca registra (``sha256_texto`` de la norma) y escribe una regla por cada unidad del texto: la entrada de cada
artículo, cada numeral (``5.9.1``, ``5.9.3.a``) y cada formato del Título IV (``Formato F-103``), con su texto literal,
sus líneas, su página, su título y su capítulo. Las modificatorias leídas (``--modificatoria ACTO=ruta``) dan el texto
vigente de lo que modifican: su regla lleva la clave del numeral y la del texto original pasa a
``<clave>.texto_original`` con el pendiente que remite a la modificatoria; un numeral que la modificatoria dice tocar
y cuyo texto no se puede separar queda con su clave y el pendiente. Las modificatorias no leídas se nombran en la nota.

Antes de escribir, dice qué reglas entran, salen o cambian frente a los ficheros vigentes (107:RF-22). Sin
``--escribir`` no escribe nada.

Uso:
    python tools/registro_norma_tarifas.py --texto <copia de rcd_217-2013.txt> \
        --modificatoria "RCD 018-2018-OS/CD=<copia de rcd_018-2018.txt>" \
        --modificatoria "RCD 242-2021-OS/CD=<copia de rcd_242-2021_elperuano.txt>" [--escribir]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
ACTO = 'RCD 217-2013-OS/CD'
PREFIJO = 'pit.norma_tarifas.'
ESQUEMA = 'registro_normativo_v1'
#: El fichero de cada norma que se amplía, en ``config/normativa``.
SALIDA = {ACTO: 'rcd_217_2013_articulos.json', 'RCD 018-2018-OS/CD': 'rcd_018_2018_articulos.json',
          'RCD 242-2021-OS/CD': 'rcd_242_2021_articulos.json'}

_PAGINA = re.compile(r'^=+\s*P[ÁA]GINA\s+(\d+)\s*=+\s*$')
_CABECERA = re.compile(r'^(RESOLUCI[ÓO]N DE CONSEJO DIRECTIVO|ORGANISMO SUPERVISOR DE LA INVERSI[ÓO]N EN ENERG[ÍI]A Y '
                       r'MINER[ÍI]A|OSINERGMIN N[°º] 217-2013-OS/CD|\d{1,3})\s*$')
_ARTICULO = re.compile(r'^Art[íi]culo\s+(\d+)\s*º\s*\.?-\s*(.*)$')
_NUMERAL = re.compile(r'^[“"]?(\d{1,2}(?:\.\d{1,2})+(?:\.[a-z])?)\.?\s+(\S.*)$')
_FORMATO = re.compile(r'^Formato\s+F\s*-\s*(\d{3})\b\s*(.*)$')
_TITULO = re.compile(r'^T[ÍI]TULO\s+([IVX]+)\b\s*(.*)$')
_CAPITULO = re.compile(r'^CAP[ÍI]TULO\s+(\w+)\b\s*(.*)$')
_ART_MOD = re.compile(r'^Art[íi]culo\s+(\d+)\s*[°º]\s*\.?\s*-\s*(.*)$')


class NormaError(ValueError):
    """La copia no es la registrada, o no se puede leer."""


@dataclass
class Unidad:
    clave: str
    articulo: int
    numeral: str
    titulo: str
    capitulo: str
    titulo_articulo: str
    desde: int
    hasta: int = 0
    paginas: list[int] = field(default_factory=list)
    lineas: list[str] = field(default_factory=list)

    def texto(self) -> str:
        return re.sub(r'\s+', ' ', ' '.join(self.lineas)).strip()


def sha256(ruta: Path) -> str:
    return hashlib.sha256(ruta.read_bytes()).hexdigest()


def _norma_registrada(acto: str) -> dict:
    """La norma tal como la registra la biblioteca del programa (``config/normativa``)."""
    for f in sorted((RAIZ / 'config' / 'normativa').glob('*.json')):
        datos = json.loads(f.read_text(encoding='utf-8'))
        for n in datos.get('normas') or ():
            if n.get('acto') == acto:
                return n
    raise NormaError(f'{acto} no está registrada en config/normativa: regístrela antes de transcribir sus artículos')


def comprobar_huella(acto: str, ruta: Path) -> str:
    """107:RF-22: la copia tiene que ser la que la biblioteca registra; si no, no se regenera y se dice por qué."""
    if not ruta.is_file():
        raise NormaError(f'{acto}: falta la copia de texto {ruta}; póngala en la carpeta de fuentes normativas')
    esperado = str(_norma_registrada(acto).get('sha256_texto') or '')
    real = sha256(ruta)
    if not esperado:
        raise NormaError(f'{acto}: la biblioteca no registra la huella de su copia de texto (sha256_texto)')
    if real != esperado:
        raise NormaError(f'{acto}: la copia {ruta.name} tiene sha256 {real} y la biblioteca registra {esperado}: no se '
                         'regenera')
    return real


def _rango(paginas: list[int]) -> str:
    p = sorted(set(paginas))
    return str(p[0]) if len(p) == 1 else f'{p[0]}-{p[-1]}'


def unidades(lineas: list[str]) -> list[Unidad]:
    """Las unidades del cuerpo de la norma, desde su «Artículo 1º», en el orden del texto."""
    out: list[Unidad] = []
    pagina, titulo, capitulo, articulo, titulo_art = 0, '', '', 0, ''
    actual: Unidad | None = None
    en_rotulo = ''          # «titulo» o «capitulo» mientras su rótulo sigue en la línea siguiente
    empezado = False
    ultimo_formato = 0
    vistas: set[str] = set()

    def cerrar(n: int) -> None:
        if actual is not None:
            actual.hasta = n

    for n, cruda in enumerate(lineas, start=1):
        linea = cruda.strip()
        m = _PAGINA.match(linea)
        if m:
            pagina = int(m.group(1))
            continue
        if not linea or _CABECERA.match(linea):
            continue
        if not empezado:
            m = _TITULO.match(linea)
            if m:
                titulo = f'Título {m.group(1)} {m.group(2)}'.strip()
            if _ARTICULO.match(linea) and _ARTICULO.match(linea).group(1) == '1':
                empezado = True
            else:
                continue
        m_tit, m_cap, m_art = _TITULO.match(linea), _CAPITULO.match(linea), _ARTICULO.match(linea)
        if m_tit or m_cap:
            cerrar(n - 1)
            actual = None
            if m_tit:
                titulo, capitulo, en_rotulo = f'Título {m_tit.group(1)} {m_tit.group(2)}'.strip(), '', 'titulo'
            else:
                capitulo, en_rotulo = f'Capítulo {m_cap.group(1).capitalize()} {m_cap.group(2)}'.strip(), 'capitulo'
            continue
        if m_art:
            cerrar(n - 1)
            en_rotulo = ''
            articulo, titulo_art = int(m_art.group(1)), m_art.group(2).strip()
            actual = Unidad(f'{PREFIJO}art_{articulo}', articulo, '', titulo, capitulo, titulo_art, n, paginas=[pagina])
            out.append(actual)
            continue
        if en_rotulo and actual is None:
            # El rótulo sigue en mayúsculas («… PARA LA» / «DETERMINACIÓN DEL PLAN DE INVERSIONES»); lo demás hasta el
            # artículo son los rótulos del flujograma (Gráfico 1), que no son texto de la norma.
            if linea.upper() == linea and en_rotulo == 'titulo':
                titulo = f'{titulo} {linea}'
                continue
            if en_rotulo == 'capitulo' and not re.search(r'[.:;]$', capitulo) and len(capitulo) < 80 \
                    and linea[:1].isupper() and len(linea) < 60:
                capitulo = f'{capitulo} {linea}'
            en_rotulo = ''
            continue
        m_num, m_fmt = _NUMERAL.match(linea), _FORMATO.match(linea)
        if m_num and articulo and m_num.group(1).split('.')[0] == str(articulo) and f'{PREFIJO}{m_num.group(1)}' not in vistas:
            cerrar(n - 1)
            numeral = m_num.group(1)
            vistas.add(f'{PREFIJO}{numeral}')
            actual = Unidad(f'{PREFIJO}{numeral}', articulo, numeral, titulo, capitulo, titulo_art, n, paginas=[pagina],
                            lineas=[linea.lstrip('“"')])
            out.append(actual)
            continue
        if m_fmt and int(m_fmt.group(1)) > ultimo_formato and not re.match(r'^\s*[,;y]\b', m_fmt.group(2)):
            cerrar(n - 1)
            ultimo_formato = int(m_fmt.group(1))
            codigo = f'F-{m_fmt.group(1)}'
            actual = Unidad(f'{PREFIJO}formato.{codigo}', articulo, codigo, titulo, capitulo, titulo_art, n,
                            paginas=[pagina], lineas=[linea])
            out.append(actual)
            continue
        if actual is not None:
            actual.lineas.append(linea)
            if pagina not in actual.paginas:
                actual.paginas.append(pagina)
    cerrar(len(lineas))
    return out


def _numerales_de(texto: str) -> list[str]:
    return re.findall(r'\b\d{1,2}(?:\.\d{1,2})+\b', texto)


def modificaciones(texto: str) -> list[dict]:
    """De una modificatoria: por cada artículo que modifica o incorpora numerales de la Norma Tarifas, los numerales
    que nombra y el texto nuevo («conforme al siguiente texto: “…”») separado por numeral."""
    lineas = [x.strip() for x in texto.splitlines()]
    articulos: list[tuple[int, list[str]]] = []
    for i, l in enumerate(lineas):
        if _ART_MOD.match(l):
            articulos.append((i, []))
    out = []
    for k, (i, _) in enumerate(articulos):
        fin = articulos[k + 1][0] if k + 1 < len(articulos) else len(lineas)
        bloque = [x for x in lineas[i:fin] if x and not _PAGINA.match(x)]
        cabecera = ' '.join(bloque)
        corte = cabecera.find('conforme')
        orden = cabecera[:corte if corte > 0 else 400]
        if '217-2013' not in orden or not re.search(r'\b(Modificar|Incorporar)\b', orden):
            continue
        antes = re.split(r'\b(?:en|de) la\s+Norma\b', orden)[0]
        nombrados = _numerales_de(antes)
        accion = 'incorpora' if re.search(r'\bIncorporar\b', antes) else 'modifica'
        # El texto nuevo: desde «siguiente texto:» hasta el fin del artículo, por numeral.
        nuevo: dict[str, list[str]] = {}
        actual = None
        empezado = False
        primeros = {x.split('.')[0] for x in nombrados}
        for l in bloque:
            if not empezado:
                if 'siguiente texto' in l:
                    empezado = True
                continue
            l2 = l.strip().lstrip('“"').strip()
            m = _NUMERAL.match(l2)
            if m and m.group(1).split('.')[0] in primeros and m.group(1) not in nuevo:
                actual = m.group(1)
                nuevo[actual] = [l2]
            elif actual is not None and l2 and not re.fullmatch(r'[…\.\s”"]+', l2):
                nuevo[actual].append(l2)
        textos = {num: re.sub(r'\s+', ' ', ' '.join(ls)).strip().rstrip('”"').strip() for num, ls in nuevo.items()}
        # La página del artículo en la copia (su último marcador); una copia sin marcadores (El Peruano) no la tiene.
        marcas = [int(m.group(1)) for x in lineas[:i + 1] if (m := _PAGINA.match(x))]
        out.append({'articulo': _ART_MOD.match(bloque[0]).group(1), 'accion': accion, 'numerales': nombrados,
                    'textos': textos, 'linea': i + 1, 'pagina': str(marcas[-1]) if marcas else ''})
    return out


def _afectado(numeral: str, nombrados: list[str]) -> bool:
    return any(numeral == n or numeral.startswith(n + '.') for n in nombrados)


def regla_de(u: Unidad) -> dict:
    if u.clave.startswith(f'{PREFIJO}formato.'):
        articulo = f'art. {u.articulo}, Formato {u.numeral}'
    elif u.numeral:
        articulo = f'art. {u.numeral}'
    else:
        articulo = f'art. {u.articulo}'
    valor = {'articulo': u.articulo, 'titulo_articulo': u.titulo_articulo, 'titulo': u.titulo.strip(),
             'capitulo': u.capitulo.strip()}
    if u.numeral:
        valor['numeral'] = u.numeral
    texto = u.texto() or u.titulo_articulo
    return {'articulo_o_anexo': articulo, 'clave': u.clave, 'cita_literal': texto,
            'lineas': f'{u.desde}-{max(u.hasta, u.desde)}', 'pagina': _rango(u.paginas), 'unidad': '', 'valor': valor}


def generar(texto: Path, modificatorias: dict[str, Path]) -> dict[str, dict]:
    """Los ficheros del registro: el de la Norma Tarifas y el de cada modificatoria leída, por nombre."""
    comprobar_huella(ACTO, texto)
    us = unidades(texto.read_text(encoding='utf-8').splitlines())
    if not us:
        raise NormaError(f'{texto.name}: no se encontró ningún artículo de la norma')
    reglas = {u.clave: regla_de(u) for u in us}
    norma = _norma_registrada(ACTO)
    leidas, ficheros = [], {}
    for acto, ruta in sorted(modificatorias.items()):
        huella = comprobar_huella(acto, ruta)
        cambios = modificaciones(ruta.read_text(encoding='utf-8'))
        nuevas = []
        for c in cambios:
            for num, cita in sorted(c['textos'].items()):
                clave = f'{PREFIJO}{num}'
                if clave in reglas:
                    orig = reglas.pop(clave)
                    reglas[f'{clave}.texto_original'] = {
                        **orig, 'clave': f'{clave}.texto_original',
                        'pendientes': [{'id': f'MOD-{acto}', 'descripcion': f'texto original: rige {clave} de {acto} '
                                                                             f'(su art. {c["articulo"]})'}]}
                nuevas.append({'articulo_o_anexo': f'art. {c["articulo"]} de {acto}: {c["accion"]} el num. {num} de la '
                                                   f'{ACTO}', 'clave': clave, 'cita_literal': cita,
                               'lineas': str(c['linea']),
                               'pagina': c['pagina'] or f'copia {ruta.name} (sin paginación)', 'unidad': '',
                               'valor': {'numeral': num, 'accion': c['accion'], 'norma_modificada': ACTO}})
            # Lo que dice tocar y no se separó: el original sigue con su clave y el aviso.
            for clave, r in list(reglas.items()):
                num = r['valor'].get('numeral', '')
                if (num and not clave.endswith('.texto_original') and _afectado(num, c['numerales'])
                        and num not in c['textos']):
                    r.setdefault('pendientes', []).append(
                        {'id': f'MOD-{acto}', 'descripcion': f'{acto} (art. {c["articulo"]}) {c["accion"]} el num. '
                                                             f'{", ".join(c["numerales"])}: su texto nuevo no se '
                                                             'separó; compare con la modificatoria'})
        leidas.append(f'{acto} (sha256 del texto {huella})')
        if nuevas:
            ficheros[SALIDA[acto]] = {'amplia': acto, 'esquema': ESQUEMA,
                                      'nota': f'Texto vigente de los numerales de la {ACTO} que {acto} '
                                              f'modifica o incorpora, leído de su copia (sha256 {huella}). Generado '
                                              'por tools/registro_norma_tarifas.py; no se edita a mano.',
                                      'reglas': sorted(nuevas, key=lambda r: r['clave'])}
    no_leidas = sorted(set(norma.get('modificada_por') or ()) - set(modificatorias))
    ficheros[SALIDA[ACTO]] = {
        'amplia': ACTO, 'esquema': ESQUEMA,
        'nota': (f'La {ACTO} completa, artículo por artículo: la entrada de cada artículo, cada numeral y '
                 f'cada formato del Título IV, con su texto literal de la copia {norma.get("fichero_local")} (sha256 '
                 f'{norma.get("sha256_texto")}), sus líneas y su página. Modificatorias leídas: '
                 f'{"; ".join(leidas) or "ninguna"}. No leídas (sus cambios no están marcados): '
                 f'{", ".join(no_leidas) or "ninguna"}. Generado por tools/registro_norma_tarifas.py; no se edita a '
                 'mano.'),
        'reglas': sorted(reglas.values(), key=lambda r: r['clave'])}
    return ficheros


def comparar(ficheros: dict[str, dict], carpeta: Path) -> list[str]:
    """107:RF-22: qué reglas entran, salen o cambian frente a los ficheros vigentes."""
    lineas = []
    for nombre, datos in sorted(ficheros.items()):
        previo = carpeta / nombre
        antes = {r['clave']: r for r in json.loads(previo.read_text(encoding='utf-8'))['reglas']} if previo.is_file() else {}
        ahora = {r['clave']: r for r in datos['reglas']}
        entran = sorted(set(ahora) - set(antes))
        salen = sorted(set(antes) - set(ahora))
        cambian = sorted(k for k in set(ahora) & set(antes) if ahora[k] != antes[k])
        lineas.append(f'{nombre}: {len(ahora)} reglas; entran {len(entran)}, salen {len(salen)}, cambian {len(cambian)}')
        lineas += [f'  sale {k}' for k in salen] + [f'  cambia {k}' for k in cambian]
    return lineas


def _serializar(datos: dict) -> str:
    return json.dumps(datos, ensure_ascii=False, indent=1, sort_keys=True) + '\n'


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    p.add_argument('--texto', type=Path, required=True, help='copia de texto de la RCD 217-2013-OS/CD ya descargada')
    p.add_argument('--modificatoria', action='append', default=[], metavar='ACTO=RUTA',
                   help='copia de texto de una modificatoria leída (se puede repetir)')
    p.add_argument('--escribir', action='store_true', help='escribe los ficheros en config/normativa')
    p.add_argument('--carpeta', type=Path, default=RAIZ / 'config' / 'normativa', help=argparse.SUPPRESS)
    a = p.parse_args(argv)
    mods = {}
    for m in a.modificatoria:
        acto, _, ruta = m.partition('=')
        if acto.strip() not in SALIDA or not ruta:
            p.error(f'--modificatoria {m!r}: use ACTO=RUTA con un acto de {sorted(set(SALIDA) - {ACTO})}')
        mods[acto.strip()] = Path(ruta)
    try:
        ficheros = generar(a.texto, mods)
    except NormaError as exc:
        print(f'error: {exc}', file=sys.stderr)
        return 1
    for l in comparar(ficheros, a.carpeta):
        print(l)
    if a.escribir:
        for nombre, datos in ficheros.items():
            (a.carpeta / nombre).write_text(_serializar(datos), encoding='utf-8', newline='\n')
            print(f'escrito {a.carpeta / nombre}')
    return 0


if __name__ == '__main__':
    sys.exit(main())

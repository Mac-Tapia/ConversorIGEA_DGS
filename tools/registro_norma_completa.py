"""Las normas del PIDE, del VNR y del VAD completas en la biblioteca normativa: cada artículo o sección, numeral,
literal, viñeta, disposición, anexo y formato, con su texto literal (072:RF-120, 108:RF-80).

Por qué (usuario, 2026-12-08): «el PIDE debe cubrir todos sin excepción ninguna los artículos con sus numerales y
acápites de la norma criterios y metodología de planificación», «igual el PIT debe cumplir» y «haz lo mismo para VNR y
VAD». La biblioteca tenía reglas sueltas de estas normas (42 del PIDE, 95 de la Guía del VNR, las de los anexos de los
TdR del VAD); sin el texto entero no se podía decir qué parte cubre el conversor y cuál no. El PIT ya lo tenía
(``tools/registro_norma_tarifas.py``, 107:RF-59); esta herramienta hace lo mismo con las otras tres, y la matriz de
cobertura (``tools/cobertura_normativa.py``) parte de sus claves.

Qué hace. Lee la copia de texto ya descargada (nunca la descarga), comprueba su huella contra la que la biblioteca
registra (``sha256_texto`` de la norma) y escribe una regla por unidad, en el orden del texto:

- ``pide``: la Norma Criterios y Metodología de Planificación para la Elaboración del PIDE (prepublicada), Anexo:
  arts. 1 a 20, numerales, literales, viñetas de los informes (arts. 10 y 17) y Formatos N° 01 a 15.
- ``vnr``: la Guía de Elaboración del VNR (RCD 232-2017-OS/CD): arts. 1 a 49, numerales, literales, disposiciones
  transitorias, Anexos 1 a 6 con sus numerales y los Formatos N° 1 a 4 del Anexo 5.
- ``vad``: el Anexo de los TdR de los Estudios de Costos del VAD 2026-2030 y 2027-2031 (texto de la RCD 033-2026-OS/CD):
  secciones 1 a 10 con la numeración de su índice (la copia de texto perdió los números de segundo nivel: se
  reconstruyen del índice, que los da en orden), sus literales y enumeraciones, y los Anexos N° 1 a 9.

Las filas de los cuadros (la relación de empresas, las listas de códigos) no se copian: el anexo queda con su título y
el inicio de su texto, y la relación de empresas la declara cada perfil (P13). Fuera del Anexo N° 1, el texto de los
TdR también nombra empresas (los antecedentes y las disposiciones generales enumeran las de cada grupo): en la cita,
cada nombre de una empresa, un sistema o una red de la lista de la entrega (``tools/comprobar_entrega.py``) se cambia
por su categoría entre corchetes («[empresa]»), como en el resto del repositorio (108:RF-13, revisión del 2026-12-08).

Antes de escribir, dice qué reglas entran, salen o cambian frente al fichero vigente. Sin ``--escribir`` no escribe.

Uso:
    python tools/registro_norma_completa.py --norma pide|vnr|vad --texto <copia de texto> [--escribir]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import unicodedata
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
ESQUEMA = 'registro_normativo_v1'
TOPE_ANEXO = 1500   # caracteres del texto de un anexo de cuadros que se guardan con su título

NORMAS = {
    'pide': {
        'acto': 'Norma Criterios y Metodología del PIDE (prepublicada)', 'prefijo': 'pide.norma.',
        'salida': 'normativa/pide_norma_criterios_2017_articulos.json', 'requisito': '072:RF-120',
        'lector': 'articulado', 'articulos': 20, 'transitorias': 0, 'anexos': [''],
        'formatos': [f'F{i:02d}' for i in range(1, 16)], 'cuadro_antes_del_titulo': True,
        'cabecera': r'^(“?Año del Buen Servicio al Ciudadano”?|PREPUBLICACI[ÓO]N|NORMA CRITERIOS Y METODOLOG[ÍI]A DE '
                    r'PLANIFICACI[ÓO]N PARA LA ELABORACI[ÓO]N DEL PLAN DE|INVERSI[ÓO]N EN DISTRIBUCI[ÓO]N EL[ÉE]CTRICA '
                    r'\(PIDE\))\s*$',
        'anexo': r'^Anexo()$',
    },
    'vnr': {
        'acto': 'RCD 232-2017-OS/CD', 'prefijo': 'vnr.guia.', 'salida': 'normativa/rcd_232_2017_articulos.json',
        'requisito': '108:RF-80', 'lector': 'articulado', 'articulos': 49, 'transitorias': 2,
        'anexos': [str(i) for i in range(1, 7)], 'formatos': [f'F{i}' for i in range(1, 5)],
        'cuadro_antes_del_titulo': False,
        'cabecera': r'^(Gu[íi]a de Elaboraci[óo]n del (VNR|Valor Nuevo de Reemplazo) de las.*|Instalaciones de '
                    r'Distribuci[óo]n El[ée]ctrica|Divisi[óo]n de Distribuci[óo]n El[ée]ctrica\s*[-‐–]\s*GRT|'
                    r'Osinergmin\s*[–-]\s*Gerencia de Regulaci[óo]n de Tarifas.*)\s*$',
        'anexo': r'^ANEXO\s+(\d)$',
    },
    'vad': {
        'acto': 'tdr-vad-2026-anexo-r033', 'prefijo': 'vad.tdr.', 'salida': 'vad/tdr_vad_2026_articulos.json',
        'requisito': '108:RF-80', 'lector': 'secciones', 'secciones': 10, 'anexos': [str(i) for i in range(1, 10)],
        'cabecera': r'^T[ée]rminos de Referencia (de los|para la Elaboraci[óo]n del) Estudios? de Costos del VAD.*$',
        # La relación de empresas (Anexo N° 1) no se copia: el grupo de cada empresa lo declara su perfil (P13).
        'anexos_solo_titulo': ('1',),
        'anexo': r'^Anexo\s+N\s*[°º]\s*(\d)\s*[.\-]+\s*\S.*$',
    },
}

_PAGINA = re.compile(r'P[áa]gina\s+(\d+)(?:\s+de\s+\d+)?\s*$')
_ARTICULO = re.compile(r'^Art[íi]culo\s+(\d+)\s*\.?\s*-\s*(.*)$')
_CAPITULO = re.compile(r'^CAP[ÍI]TULO\s+(\w+(?:\s+\w+)?)\s*$')
_NUMERAL = re.compile(r'^(\d{1,2}(?:\.\d{1,2})+)\.?\s+(\S.*)$')
_NUMERAL_ANEXO = re.compile(r'^(\d{1,2}(?:\.\d{1,2})*)\.\s+(\S.*)$')
_ENUMERACION = re.compile(r'^(\d{1,2})\.-\s*(\S.*)$')
_LITERAL = re.compile(r'^([a-z])[\).]\s+(\S.*)$')
# La viñeta de la copia es el carácter privado U+F0A7 (el «§» de Wingdings del original).
_VINETA = re.compile(r'^[•▪]\s*(\S.*)$')
_FORMATO = re.compile(r'^Formato\s+N[°º]\s*(\d{1,2})\s*:?\s*(.*)$')
_TRANSITORIA = re.compile(r'^(Primera|Segunda|Tercera|Cuarta|Quinta|Sexta|S[ée]ptima|Octava)\s*\.?\s*-\s*(.*)$')
_ORDINALES = ('primera', 'segunda', 'tercera', 'cuarta', 'quinta', 'sexta', 'septima', 'octava')
_FILA_CUADRO = re.compile(r'^\d{1,2}\s+[^\d\s.][^.]{0,45}$')


class NormaError(ValueError):
    """La copia no es la registrada, o no se puede leer."""


class Unidad:
    """Una unidad del texto (clase simple: las pruebas cargan la herramienta sin registrarla como módulo)."""

    def __init__(self, clave: str, numeral: str, tipo: str, seccion: str, titulo_seccion: str, capitulo: str,
                 desde: int, hasta: int = 0, paginas: list[int] | None = None, lineas: list[str] | None = None):
        self.clave, self.numeral, self.tipo, self.seccion = clave, numeral, tipo, seccion
        self.titulo_seccion, self.capitulo, self.desde, self.hasta = titulo_seccion, capitulo, desde, hasta
        self.paginas, self.lineas = paginas or [], lineas or []

    def texto(self) -> str:
        t = re.sub(r'\s+', ' ', ' '.join(self.lineas)).strip()
        if self.tipo == 'anexo' and len(t) > TOPE_ANEXO:
            t = t[:TOPE_ANEXO].rsplit(' ', 1)[0] + ' […]'
        return t


def sha256(ruta: Path) -> str:
    return hashlib.sha256(ruta.read_bytes()).hexdigest()


def _carpetas(raiz: Path) -> list[Path]:
    return [raiz / 'config' / 'normativa', raiz / 'config' / 'vad']


def norma_registrada(acto: str, raiz: Path = RAIZ) -> dict:
    for c in _carpetas(raiz):
        for f in sorted(c.glob('*.json')):
            for n in json.loads(f.read_text(encoding='utf-8')).get('normas') or ():
                if n.get('acto') == acto:
                    return n
    raise NormaError(f'{acto} no está registrada en config/normativa ni en config/vad: regístrela antes de '
                     'transcribir su texto')


def comprobar_huella(acto: str, ruta: Path, raiz: Path = RAIZ) -> str:
    """La copia tiene que ser la que la biblioteca registra; si no, no se regenera y se dice por qué."""
    if not ruta.is_file():
        raise NormaError(f'falta la copia de texto {ruta}; póngala en la carpeta de fuentes normativas')
    esperado = str(norma_registrada(acto, raiz).get('sha256_texto') or '')
    real = sha256(ruta)
    if real != esperado:
        raise NormaError(f'la copia {ruta.name} tiene sha256 {real} y la biblioteca registra {esperado}: no se regenera')
    return real


def _orden(numeral: str) -> tuple[int, ...]:
    return tuple(int(x) for x in numeral.split('.'))


def _sucesor(previo: str, nuevo: str) -> bool:
    """«nuevo» sigue a «previo» en una numeración jerárquica: su primer hijo, su hermano o el de un antecesor. Así una
    fila de cuadro («4 Mantenimiento…») no se toma por un numeral."""
    if not previo:
        return nuevo == '1'
    p, n = _orden(previo), _orden(nuevo)
    if n == p + (1,):
        return True
    for k in range(len(p), 0, -1):
        if n == p[:k - 1] + (p[k - 1] + 1,):
            return True
    return False


class _Lector:
    """Lo común: páginas, cabeceras, unidades abiertas y anexos con sus numerales y formatos."""

    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.prefijo = cfg['prefijo']
        self.cabecera = re.compile(cfg['cabecera'])
        self.re_anexo = re.compile(cfg['anexo'])
        self.out: list[Unidad] = []
        self.actual: Unidad | None = None
        self.pagina = 0
        self.capitulo = ''
        self.seccion, self.titulo_seccion = '', ''
        # Anexo en curso
        self.anexo: str | None = None
        self.num_anexo = ''
        self.cuadro: list[str] = []
        self.titulo_pendiente = False
        self.vistas_formato: list[str] = []

    def nueva(self, clave: str, numeral: str, tipo: str, n: int, texto: str) -> Unidad:
        self.cerrar(n - 1)
        self.actual = Unidad(f'{self.prefijo}{clave}', numeral, tipo, self.seccion, self.titulo_seccion,
                             self.capitulo, n, paginas=[self.pagina], lineas=[texto] if texto else [])
        self.out.append(self.actual)
        return self.actual

    def cerrar(self, n: int) -> None:
        if self.actual is not None:
            self.actual.hasta = n

    def anadir(self, linea: str) -> None:
        if self.actual is not None:
            self.actual.lineas.append(linea)
            if self.pagina not in self.actual.paginas:
                self.actual.paginas.append(self.pagina)

    def ruido(self, linea: str) -> bool:
        """Página (la anota), cabecera repetida, índice o línea vacía."""
        m = _PAGINA.search(linea)
        if m and len(linea) < 140 and (linea == m.group(0) or 'Anexo' in linea or 'Gu' in linea
                                       or self.cabecera.match(linea[:m.start()].strip() or '-')):
            self.pagina = int(m.group(1))
            return True
        return not linea or bool(self.cabecera.match(linea)) or '_____' in linea or '.....' in linea

    def empieza_anexo(self, linea: str, n: int) -> bool:
        m = self.re_anexo.match(linea)
        if not m or m.group(1) in self.vistas_anexos():
            return False
        self.anexo, self.num_anexo, self.cuadro = m.group(1), '', []
        self.seccion, self.titulo_seccion, self.capitulo = f'anexo{self.anexo}', f'Anexo {self.anexo}'.strip(), 'Anexos'
        if self.anexo:
            resto = linea[m.end(1):].strip(' .-–:')
            self.nueva(f'anexo.{self.anexo}', f'A{self.anexo}', 'anexo', n, f'Anexo N° {self.anexo}' +
                       (f': {resto}' if resto else ''))
        else:
            self.cerrar(n - 1)
            self.actual = None
        return True

    def vistas_anexos(self) -> set[str]:
        return {u.numeral[1:] for u in self.out if u.tipo == 'anexo'}

    def en_anexo(self, linea: str, n: int) -> None:
        if self.titulo_pendiente:
            self.titulo_pendiente = False
            self.actual.lineas[0] += f' {linea}'
            return
        m = _FORMATO.match(linea)
        if m:
            codigo = (f'F{int(m.group(1)):02d}' if self.cfg['formatos'] and len(self.cfg['formatos'][0]) == 3
                      else f'F{int(m.group(1))}')
            if codigo in self.cfg.get('formatos', ()) and codigo not in self.vistas_formato:
                self.vistas_formato.append(codigo)
                u = self.nueva(f'formato.{codigo}', codigo, 'formato', n, f'Formato N° {m.group(1)}' +
                               (f': {m.group(2).strip()}' if m.group(2).strip() else ''))
                self.titulo_pendiente = not m.group(2).strip()
                if self.cfg.get('cuadro_antes_del_titulo'):
                    # Las columnas del cuadro, que en la copia van antes del título, sin las filas que solo numeran.
                    columnas = [x for x in self.cuadro if not re.fullmatch(r'[\d\s\-]+', x)]
                    if columnas:
                        u.lineas.append('Cuadro: ' + ' | '.join(columnas))
                self.cuadro = []
                return
        if self.cfg.get('cuadro_antes_del_titulo'):
            self.cuadro.append(linea)
            return
        if self.anexo in self.cfg.get('anexos_solo_titulo', ()):
            return
        if self.anexo:
            m = _NUMERAL_ANEXO.match(linea)
            if m and _sucesor(self.num_anexo, m.group(1)):
                self.num_anexo = m.group(1)
                self.nueva(f'anexo{self.anexo}.{m.group(1)}', f'A{self.anexo}.{m.group(1)}', 'numeral', n, linea)
                return
            if _FILA_CUADRO.match(linea):
                return
            if self.actual is not None and self.actual.tipo == 'formato':
                return      # las celdas del formato no son texto de la norma
            self.anadir(linea)


def _articulado(lineas: list[str], cfg: dict) -> list[Unidad]:
    """Normas por artículos (PIDE, Guía del VNR): desde el primer «CAPÍTULO PRIMERO» del cuerpo."""
    L = _Lector(cfg)
    articulo, numeral, literal, letra, vinetas = 0, '', '', '', 0
    enum, padre_enum = 0, ''
    empezado = rotulo = transitorias = False
    for n, cruda in enumerate(lineas, start=1):
        linea = cruda.strip()
        if L.ruido(linea):
            continue
        if not empezado:
            empezado = bool(re.match(r'^CAP[ÍI]TULO\s+PRIMERO\s*$', linea))
            if not empezado:
                continue
        if articulo >= cfg['articulos'] and L.empieza_anexo(linea, n):
            transitorias = False
            continue
        if L.anexo is not None:
            L.en_anexo(linea, n)
            continue
        if articulo >= cfg['articulos'] and re.match(r'^Disposiciones\s+Transitorias\s*$', linea, re.IGNORECASE):
            transitorias = True
            L.seccion, L.titulo_seccion = 'transitorias', 'Disposiciones Transitorias'
            L.cerrar(n - 1)
            L.actual = None
            continue
        if transitorias:
            m = _TRANSITORIA.match(linea)
            if m:
                orden = _ORDINALES.index(unicodedata.normalize('NFKD', m.group(1).lower()).encode('ascii', 'ignore')
                                         .decode()) + 1
                L.nueva(f'transitoria.{orden}', f'T{orden}', 'transitoria', n, linea)
            elif re.match(r'^Anexos\s*$', linea):
                L.cerrar(n - 1)
                L.actual = None
            elif not re.match(r'^Anexo\s+\d\s*:', linea):
                L.anadir(linea)
            continue
        m = _CAPITULO.match(linea)
        if m:
            # La unidad abierta acaba antes del rótulo del capítulo: si no, sus líneas lo incluirían y su cita no
            # (072:RF-111, el art. 5.4 del PIDE antes del «CAPÍTULO SEGUNDO»).
            L.cerrar(n - 1)
            L.actual = None
            L.capitulo, rotulo = f'Capítulo {m.group(1).title()}', True
            continue
        if rotulo:
            rotulo = False
            if linea.upper() == linea:
                L.capitulo = f'{L.capitulo} {linea}'
                continue
        m = _ARTICULO.match(linea)
        if m and int(m.group(1)) == articulo + 1:
            articulo = int(m.group(1))
            numeral, literal, letra, vinetas = '', '', '', 0
            enum, padre_enum = 0, ''
            L.seccion, L.titulo_seccion = str(articulo), m.group(2).strip()
            # La cita del artículo empieza en su rótulo: sus líneas lo incluyen, y una cita que lo saltara no sería el
            # texto de sus líneas (072:RF-111, «Artículo 1.- Objetivo», revisión del 2026-12-08).
            L.nueva(f'art_{articulo}', '', 'articulo', n, linea)
            continue
        if not articulo:
            continue
        u = L.actual
        if (u is not None and u.tipo == 'articulo' and len(u.lineas) == 1
                and (linea[:1].islower() or re.search(r'\b(y|de|del|la|el|en)$', L.titulo_seccion))):
            # El rótulo del artículo sigue en la línea siguiente («… del FONAFE y de» / «OSINERGMIN», art. 4 del PIDE).
            L.titulo_seccion = u.titulo_seccion = f'{L.titulo_seccion} {linea}'
            L.anadir(linea)
            continue
        m = _NUMERAL.match(linea)
        if m and m.group(1).split('.')[0] == str(articulo) and (not numeral or _orden(m.group(1)) > _orden(numeral)):
            numeral, literal, letra, vinetas = m.group(1), '', '', 0
            enum, padre_enum = 0, ''
            L.nueva(numeral, numeral, 'numeral', n, linea)
            continue
        m = _ENUMERACION.match(linea)
        if m and int(m.group(1)) == enum + 1:
            # «1.- Media Tensión.- …», «2.- Subestaciones …» (Guía del VNR, arts. 4, 6, 16): cada una es un acápite y
            # sus literales cuelgan de ella (en el art. 16.4 los literales empiezan de nuevo en «a)» bajo cada una).
            enum, letra, vinetas = enum + 1, '', 0
            padre_enum = f'{numeral or articulo}.i{enum:02d}'
            literal = ''
            L.nueva(padre_enum, padre_enum, 'enumeracion', n, linea)
            continue
        m = _LITERAL.match(linea)
        if m and ord(m.group(1)) == (ord(letra) + 1 if letra else ord('a')):
            letra = m.group(1)
            literal = f'{padre_enum or numeral or articulo}.{letra}'
            vinetas = 0
            L.nueva(literal, literal, 'literal', n, linea)
            continue
        m = _VINETA.match(linea)
        if m and literal:
            vinetas += 1
            clave = f'{literal}.{vinetas:02d}'
            L.nueva(clave, clave, 'vineta', n, m.group(1))
            continue
        L.anadir(linea)
    L.cerrar(len(lineas))
    return L.out


def _normal(s: str) -> str:
    s = unicodedata.normalize('NFKD', s).encode('ascii', 'ignore').decode().lower()
    return re.sub(r'[^a-z0-9]', '', s)


def indice(lineas: list[str], cfg: dict) -> list[tuple[str, str]]:
    """Las secciones del índice («Contenido») con su número; las de segundo nivel, que la copia trae sin número, se
    numeran en su orden bajo la sección de primer nivel en curso (así las cita el propio texto: «numeral 9.2»)."""
    cab = re.compile(cfg['cabecera'])
    entradas: list[tuple[str, str]] = []
    dentro, pendiente = False, ''
    nivel1, hijos = 0, 0
    for cruda in lineas:
        linea = cruda.strip()
        if not dentro:
            dentro = linea == 'Contenido'
            continue
        if linea.startswith('Anexos'):
            break
        if not linea or cab.match(linea):
            continue
        if '___' not in linea and not re.search(r'\s\d{1,3}$', linea[-6:] if len(linea) > 60 else ''):
            pendiente = f'{pendiente} {linea}'.strip()
            continue
        titulo = re.sub(r'[_\s]*\d*\s*$', '', re.split(r'_{2,}', f'{pendiente} {linea}'.strip())[0]).strip()
        titulo = re.sub(r'\d{1,3}$', '', titulo).strip() if '___' not in linea else titulo
        pendiente = ''
        m = re.match(r'^(\d+(?:\.\d+)*)\s+(.*)$', titulo)
        if m and '.' not in m.group(1):
            nivel1, hijos = int(m.group(1)), 0
            entradas.append((m.group(1), m.group(2).strip()))
        elif m:
            entradas.append((m.group(1), m.group(2).strip()))
        else:
            hijos += 1
            entradas.append((f'{nivel1}.{hijos}', titulo))
    return entradas


def _secciones(lineas: list[str], cfg: dict) -> list[Unidad]:
    """Normas por secciones numeradas (TdR del VAD): cada sección del índice, buscada en el cuerpo en su orden."""
    L = _Lector(cfg)
    entradas = indice(lineas, cfg)
    if not entradas or entradas[0][0] != '1' or len({e[0] for e in entradas if '.' not in e[0]}) != cfg['secciones']:
        raise NormaError(f'el índice da las secciones {[e[0] for e in entradas if "." not in e[0]]}; '
                         f'la norma tiene de la 1 a la {cfg["secciones"]}')
    # El cuerpo empieza tras la lista de anexos del índice.
    inicio = next(i for i, l in enumerate(lineas) if l.strip().startswith('Anexos'))
    k = 0
    literal_de, letra, enum = '', '', 0
    for n, cruda in enumerate(lineas, start=1):
        linea = cruda.strip()
        if n <= inicio + 1 or L.ruido(linea):
            continue
        if k >= len(entradas) and L.empieza_anexo(linea, n):
            continue
        if L.anexo is not None:
            L.en_anexo(linea, n)
            continue
        if k < len(entradas):
            num, titulo = entradas[k]
            sin_num = re.sub(rf'^{re.escape(num)}\s+', '', linea) if '.' not in num or num.count('.') >= 2 else linea
            a, b = _normal(sin_num).rstrip(), _normal(titulo)
            explicita = '.' not in num or num.count('.') >= 2
            if (not explicita or linea.startswith(num + ' ')) and a and (a == b or (len(a) >= 25 and b.startswith(a))):
                L.seccion, L.titulo_seccion = num, titulo
                L.nueva(num, num, 'seccion', n, f'{num} {titulo}')
                k += 1
                literal_de, letra, enum = num, '', 0
                continue
        if not L.out:
            continue
        m = _LITERAL.match(linea)
        if m and ord(m.group(1)) == (ord(letra) + 1 if letra else ord('a')):
            letra = m.group(1)
            L.nueva(f'{literal_de}.{letra}', f'{literal_de}.{letra}', 'literal', n, linea)
            continue
        m = re.match(r'^(\d{1,2})\.\s+(\S.*)$', linea)
        if m and int(m.group(1)) == enum + 1:
            enum += 1
            clave = f'{literal_de}.i{enum:02d}'
            L.nueva(clave, clave, 'enumeracion', n, linea)
            continue
        if _FILA_CUADRO.match(linea):
            continue
        L.anadir(linea)
    L.cerrar(len(lineas))
    faltan = [e for e in entradas[k:]]
    if faltan:
        raise NormaError(f'no se encontraron en el cuerpo las secciones del índice {faltan[:5]}…')
    return L.out


def _rango(paginas: list[int]) -> str:
    p = sorted(set(paginas))
    return str(p[0]) if len(p) == 1 else f'{p[0]}-{p[-1]}'


def _comprobar_entrega():
    """La herramienta hermana que sabe qué nombres no se publican (sin instalar: se carga por su ruta)."""
    import importlib.util
    spec = importlib.util.spec_from_file_location('comprobar_entrega', Path(__file__).with_name('comprobar_entrega.py'))
    modulo = importlib.util.module_from_spec(spec)
    sys.modules.setdefault('comprobar_entrega', modulo)
    spec.loader.exec_module(modulo)
    return modulo


def sin_nombres(texto: str, ce=None, terminos=None) -> str:
    """El texto con cada nombre de empresa, sistema o red de la lista de la entrega cambiado por «[categoría]».

    Por qué (revisión del 2026-12-08): los TdR del VAD enumeran las distribuidoras de cada grupo en sus antecedentes y
    disposiciones generales, y la cita literal los copiaba a ``config/vad``, que vale para cualquier distribuidora
    (108:RF-13). El resto de la cita queda literal: la marca dice qué se quitó.
    """
    if ce is None:
        ce = _comprobar_entrega()
        terminos = ce.cargar_terminos(ce.RAIZ, ce.leer_manifiesto())
    de_git = _categorias_en_git(ce)
    hallados = {(h.termino, h.categoria) for h in ce.buscar_en_texto('cita.txt', texto, terminos)}
    for termino, categoria in sorted(hallados, key=lambda x: -len(x[0])):
        categoria = _categoria_de_la_marca(ce, termino, categoria, de_git)
        marca = f'[{categoria}]' if ' ' not in categoria else '[nombre]'  # «cliente, obra o zona» no es una marca
        texto = ce._sustituir_termino(texto, termino).replace(ce._MARCA_NEUTRA, marca)
    return texto


def _categorias_en_git(ce) -> dict[tuple[str, str], set[str]]:
    """(sal, huella) → las categorías con que ``config/terminos_huellas.json`` la declara (puede ser más de una)."""
    try:
        datos = json.loads(Path(ce.HUELLAS).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    salida: dict[tuple[str, str], set[str]] = {}
    for sal, categorias in (datos.get('huellas') or {}).items():
        for categoria, lista in (categorias or {}).items():
            for h in lista:
                salida.setdefault((sal, h), set()).add(categoria)
    return salida


def _categoria_de_la_marca(ce, termino: str, categoria: str, de_git: dict[tuple[str, str], set[str]]) -> str:
    """La categoría que marca el término: la de su huella en ``config/terminos_huellas.json`` si la tiene, con
    «empresa» antes que ninguna.

    Por qué (revisión del 2026-12-09): la sigla de una distribuidora es también el nombre de su paquete VNR-GIS, y la
    lista local o la otra huella la traen como «paquete, base o corpus». En las citas del TdR del VAD nombra a la
    empresa del grupo, y el registro escrito la marca «[empresa]»: sin esto la regeneración daba «[nombre]» y no
    coincidía con el fichero (072:RF-120, 108:RF-80)."""
    plano = ce.normalizar(termino)
    vistas: set[str] = set()
    for sal in {s for s, _ in de_git}:
        for forma in {plano, plano.replace(' ', '')}:                      # «Compania Ejemplo» también junta
            vistas |= de_git.get((sal, ce.huella(forma, sal)), set())
    if 'empresa' in vistas:
        return 'empresa'
    marcas = sorted(c for c in vistas if ' ' not in c)
    return marcas[0] if marcas else categoria


def regla_de(u: Unidad, cfg: dict) -> dict:
    if u.tipo == 'formato':
        donde = f'Anexo, Formato N° {u.numeral[1:]}'
    elif u.tipo == 'anexo':
        donde = f'Anexo N° {u.numeral[1:]}'
    elif u.tipo == 'transitoria':
        donde = f'Disposición Transitoria {u.numeral[1:]}'
    elif u.numeral.startswith('A'):
        donde = f'Anexo N° {u.numeral[1:].split(".")[0]}, num. {u.numeral.split(".", 1)[1]}'
    elif cfg['lector'] == 'secciones':
        donde = f'num. {u.numeral}'
    else:
        donde = f'art. {u.numeral or u.seccion}'
    valor = {'capitulo': u.capitulo, 'seccion': u.seccion, 'tipo': u.tipo, 'titulo_seccion': u.titulo_seccion}
    if u.numeral:
        valor['numeral'] = u.numeral
    return {'articulo_o_anexo': donde, 'clave': u.clave, 'cita_literal': u.texto() or u.titulo_seccion,
            'lineas': f'{u.desde}-{max(u.hasta, u.desde)}', 'pagina': _rango(u.paginas), 'unidad': '', 'valor': valor}


def comprobar_completa(us: list[Unidad], cfg: dict, nombre: str) -> None:
    def falla(que, leidos, esperados):
        if leidos != esperados:
            raise NormaError(f'{nombre}: se leyeron {que} {leidos}; la norma tiene {esperados}')
    if cfg['lector'] == 'articulado':
        falla('los artículos', [int(u.seccion) for u in us if u.tipo == 'articulo'],
              list(range(1, cfg['articulos'] + 1)))
        falla('las transitorias', [u.numeral for u in us if u.tipo == 'transitoria'],
              [f'T{i}' for i in range(1, cfg['transitorias'] + 1)])
    falla('los anexos', [u.numeral[1:] for u in us if u.tipo == 'anexo'], [a for a in cfg['anexos'] if a])
    falla('los formatos', [u.numeral for u in us if u.tipo == 'formato'], cfg.get('formatos', []))
    repetidas = sorted({u.clave for u in us if [x.clave for x in us].count(u.clave) > 1})
    if repetidas:
        raise NormaError(f'{nombre}: claves repetidas {repetidas[:5]}')


def generar(norma: str, texto: Path, raiz: Path = RAIZ) -> dict:
    cfg = NORMAS[norma]
    huella = comprobar_huella(cfg['acto'], texto, raiz)
    lineas = texto.read_text(encoding='utf-8').splitlines()
    us = _articulado(lineas, cfg) if cfg['lector'] == 'articulado' else _secciones(lineas, cfg)
    comprobar_completa(us, cfg, texto.name)
    reg = norma_registrada(cfg['acto'], raiz)
    ce = _comprobar_entrega()
    terminos = ce.cargar_terminos(ce.RAIZ, ce.leer_manifiesto())
    reglas = [regla_de(u, cfg) for u in us]
    for r in reglas:
        r['cita_literal'] = sin_nombres(r['cita_literal'], ce, terminos)
    return {'amplia': cfg['acto'], 'esquema': ESQUEMA,
            'nota': (f'{cfg["requisito"]}. {reg.get("titulo")}, completa: cada artículo o sección, numeral, literal, '
                     'viñeta, disposición, anexo y formato, con su texto literal de la copia '
                     f'{reg.get("fichero_local")} (sha256 {huella}), sus líneas y su página. Los cuadros de los '
                     f'anexos quedan con su título y sus primeros {TOPE_ANEXO} caracteres; la relación de empresas no '
                     'se copia (la declara cada perfil) y en las citas cada nombre de una empresa va como «[empresa]». '
                     'Generado por tools/registro_norma_completa.py; no se edita a mano.'),
            'reglas': reglas}


def comparar(datos: dict, previo: Path) -> list[str]:
    antes = {r['clave']: r for r in json.loads(previo.read_text(encoding='utf-8'))['reglas']} if previo.is_file() else {}
    ahora = {r['clave']: r for r in datos['reglas']}
    entran, salen = sorted(set(ahora) - set(antes)), sorted(set(antes) - set(ahora))
    cambian = sorted(k for k in set(ahora) & set(antes) if ahora[k] != antes[k])
    return ([f'{previo.name}: {len(ahora)} reglas; entran {len(entran)}, salen {len(salen)}, cambian {len(cambian)}']
            + [f'  sale {k}' for k in salen] + [f'  cambia {k}' for k in cambian])


def _serializar(datos: dict) -> str:
    return json.dumps(datos, ensure_ascii=False, indent=1) + '\n'


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    p.add_argument('--norma', choices=sorted(NORMAS), required=True)
    p.add_argument('--texto', type=Path, required=True, help='copia de texto de la norma ya descargada')
    p.add_argument('--escribir', action='store_true', help='escribe el fichero en config/normativa o config/vad')
    p.add_argument('--raiz', type=Path, default=RAIZ, help=argparse.SUPPRESS)
    a = p.parse_args(argv)
    try:
        datos = generar(a.norma, a.texto, a.raiz)
    except NormaError as exc:
        print(f'error: {exc}', file=sys.stderr)
        return 1
    destino = a.raiz / 'config' / NORMAS[a.norma]['salida']
    for l in comparar(datos, destino):
        print(l)
    if a.escribir:
        destino.write_text(_serializar(datos), encoding='utf-8', newline='\n')
        print(f'escrito {destino}')
    return 0


if __name__ == '__main__':
    sys.exit(main())

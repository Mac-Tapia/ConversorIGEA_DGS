"""Informes mensuales de supervisión del PIT de Osinergmin: el cuadro de cumplimiento y los factores de frenaje (116:RF-18).

Usuario, 2026-12-08: «descarga… de todas las empresas del PIT, VNR, VAD para hacer un dataset sólido con datos históricos
para entrenar todos los componentes de la arquitectura de inteligencia artificial». La supervisión del PIT publica cada
mes, para todas las concesionarias, cuántos elementos tenía previstos cada año del periodo (P) y cuántos están en servicio
(S), y qué factores de frenaje reporta cada una. Es la única serie pública de la ejecución real del PIT de todas las
empresas a la vez: con ella se aprende cuánto se retrasa un plan aprobado y por qué.

El formato cambia entre periodos (el de 2017-2021 escribe ``p c %`` en minúsculas, omite el porcentaje cuando no hay
elementos previstos, usa coma decimal y pone los años debajo de las filas; el de 2021-2025, ``P S %`` y los años arriba):
cada fila se lee como una secuencia de pares (previstos, en servicio) con un porcentaje optativo, y solo se acepta si la
suma de los años da el total de la fila. Una fila que no cuadra se descarta y se cuenta, nunca se adivina.

Ningún nombre de empresa está escrito aquí: la clave de cada concesionaria es su nombre tal como lo escribe el informe,
sin espacios, y los alias entre periodos (un mismo concesionario escrito de dos maneras) los da quien construye el dataset.
Sin E/S: el texto del PDF lo pasa ``tools/dataset_regulatorio.py``.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

MESES = {'ENERO': 1, 'FEBRERO': 2, 'MARZO': 3, 'ABRIL': 4, 'MAYO': 5, 'JUNIO': 6, 'JULIO': 7, 'AGOSTO': 8,
         'SETIEMBRE': 9, 'SEPTIEMBRE': 9, 'OCTUBRE': 10, 'NOVIEMBRE': 11, 'DICIEMBRE': 12}
_PERIODO = re.compile(r'(?:PERIODO|PER[IÍ]ODO|PIT)[\s-]*(?:MAYO\s*)?(20\d\d)\s*[-–—]\s*(?:ABRIL\s*)?(20\d\d)', re.I)
_CORTE = re.compile(r'MES\s+DE\s+([A-ZÁÉÍÓÚ]+)\s*(?:DEL?\s*)?(20\d\d)', re.I)
_EMISION = re.compile(r'INFORME\s+T[EÉ]CNICO\s+N[º°o]?\s*[\w-]*?-([A-ZÁÉÍÓÚ]+)[\s-]+(20\d\d)', re.I)
_NUMERO = re.compile(r'^\d+$')
#: Con la errata de algún informe (``4.,2%``, marzo de 2021): la cifra del porcentaje no se usa, solo se salta.
_PORCENTAJE = re.compile(r'^\d+[.,]*\d*%$')
_NOMBRE = re.compile(r'^[A-ZÁÉÍÓÚÑ][A-ZÁÉÍÓÚÑ.&]*$')
#: En el cuadro del total, los informes de 2024 (una imagen, leída por OCR) escriben «Electro Ejemplo», no «ELECTRO EJEMPLO».
_NOMBRE_FILA = re.compile(r'^[A-ZÁÉÍÓÚÑ][A-Za-zÁÉÍÓÚÑáéíóúñ.&]*$')
#: El pie de cada página: el cuadro de 2024 no tiene fila del total y acaba en él.
_PIE = re.compile(r'Informe\s+T[eé]cnico', re.I)
#: Los conectores en minúscula dentro de un nombre ya empezado («Luz del Valle»).
_CONECTOR = re.compile(r'^(?:de|del|la|las|los|y)$')
_FRENAJE = re.compile(r'factores?\s+de\s+frenaje\s+(?:reportados|indicados?)\s+por', re.I)


def clave_empresa(nombre: str) -> str:
    """La clave de una concesionaria: su nombre en mayúsculas sin espacios ni puntos (``ALFA NORTE`` y ``ALFANORTE`` son
    la misma; ``ALFA`` y ``ALFA NORTE``, no)."""
    return re.sub(r'[\s.]+', '', nombre.upper())


@dataclass
class FilaCumplimiento:
    """Una concesionaria en un informe: por año previsto del periodo (None: el periodo entero), elementos previstos y
    en servicio."""
    empresa: str
    periodo: str
    corte: str
    anio: int | None
    previstos: int
    en_servicio: int
    #: Desde 2025 el informe separa los concluidos sin acta de verificación de alta (AVA); antes, None.
    concluido_sin_acta: int | None = None


@dataclass
class Informe:
    """Lo que se lee de un informe: su periodo, su mes de corte, las filas y lo que no se pudo leer."""
    nombre: str
    periodo: str | None
    corte: str | None
    filas: list[FilaCumplimiento] = field(default_factory=list)
    frenaje: list[dict] = field(default_factory=list)
    descartadas: list[str] = field(default_factory=list)


def _mes(nombre: str, anio: str) -> str | None:
    n = MESES.get(nombre.upper().replace('Á', 'A').replace('É', 'E').replace('Í', 'I').replace('Ó', 'O').replace('Ú', 'U'))
    return f'{anio}-{n:02d}' if n else None


def periodo_de(texto: str) -> tuple[int, int] | None:
    m = _PERIODO.search(texto)
    if not m:
        return None
    desde, hasta = int(m.group(1)), int(m.group(2))
    return (desde, hasta) if 0 < hasta - desde <= 6 else None


def corte_de(texto: str) -> str | None:
    """El mes de los datos: «correspondiente al mes de enero 2023»; si el informe no lo dice, el mes anterior al de su
    emisión (los informes se emiten el mes siguiente al de su corte)."""
    m = _CORTE.search(texto)
    if m and _mes(m.group(1), m.group(2)):
        return _mes(m.group(1), m.group(2))
    m = _EMISION.search(texto)
    if m and (emision := _mes(m.group(1), m.group(2))):
        anio, mes = int(emision[:4]), int(emision[5:])
        anio, mes = (anio - 1, 12) if mes == 1 else (anio, mes - 1)
        return f'{anio}-{mes:02d}'
    return None


def _pares(tokens: list[str]) -> list[tuple[int, int]] | None:
    """(previstos, en servicio) seguidos de un porcentaje optativo; None si la secuencia no tiene esa forma."""
    pares, i = [], 0
    while i < len(tokens):
        if i + 1 >= len(tokens) or not (_NUMERO.match(tokens[i]) and _NUMERO.match(tokens[i + 1])):
            return None
        pares.append((int(tokens[i]), int(tokens[i + 1])))
        i += 2
        if i < len(tokens) and _PORCENTAJE.match(tokens[i]):
            i += 1
    return pares


def fila_de(linea: str, n_anios: int) -> tuple[str, list[tuple[int, int]]] | None:
    """Nombre y pares de una línea del cuadro 1; None si no es una fila de concesionaria que cuadre."""
    tokens = linea.split()
    nombre = []
    while tokens and _NOMBRE.match(tokens[0]):
        nombre.append(tokens.pop(0))
    if not nombre or not tokens:
        return None
    pares = _pares(tokens)
    if pares is None or len(pares) != n_anios + 1:
        return None
    total_p, total_s = pares[-1]
    if sum(p for p, _ in pares[:-1]) != total_p or sum(s for _, s in pares[:-1]) != total_s:
        return None
    return ' '.join(nombre), pares[:-1]


def _cuadro_1(texto: str) -> list[str]:
    """Las líneas del cuadro de cumplimiento por concesionaria: desde «Cuadro Nº 1» hasta la fila del total."""
    m = re.search(r'Cuadro\s+N[º°o]\s*1\b', texto)
    if not m:
        return []
    lineas = []
    for linea in texto[m.end():].splitlines():
        if re.match(r'\s*total\b', linea, re.I):
            break
        lineas.append(linea.strip())
    return lineas


def _frenaje(texto: str, corte: str | None) -> list[dict]:
    """Los factores de frenaje de cada concesionaria: la línea del nombre tras su cuadro y las viñetas que siguen."""
    filas = []
    for m in _FRENAJE.finditer(texto):
        lineas = texto[m.end():].splitlines()[1:]
        empresa = next((l.strip() for l in lineas if l.strip()), '')
        if not empresa or not _NOMBRE.match(empresa.split()[0]):
            continue
        actual = None
        for linea in lineas[lineas.index(next(l for l in lineas if l.strip())) + 1:]:
            s = linea.strip()
            if not s or s.startswith('Página') or re.match(r'\d+(\.\d+)+\s', s) or s.startswith('Cuadro'):
                break
            if s.startswith('-'):
                actual = {'empresa': clave_empresa(empresa), 'corte': corte, 'factor': s.lstrip('- ').strip()}
                filas.append(actual)
            elif actual is not None:
                actual['factor'] = f"{actual['factor']} {s}"
    return [f for f in filas if f['factor']]


def leer_texto(nombre: str, texto: str) -> Informe:
    """Un informe ya pasado a texto."""
    periodo = periodo_de(texto)
    corte = corte_de(texto)
    inf = Informe(nombre, f'{periodo[0]}-{periodo[1]}' if periodo else None, corte)
    if periodo is None:
        inf.descartadas.append('sin periodo del PIT')
        return inf
    anios = list(range(periodo[0], periodo[1] + 1))
    for linea in _cuadro_1(texto):
        if (not linea or not _NOMBRE.match(linea.split()[0]) or _ES_CABECERA.match(linea)
                or linea.split()[0].upper() in ('CONCESIONARIA', 'CONCESIONARIAS')):
            continue
        leida = fila_de(linea, len(anios))
        if leida is None:
            inf.descartadas.append(linea)
            continue
        nombre, pares = leida
        inf.filas += [FilaCumplimiento(clave_empresa(nombre), inf.periodo, corte or '', a, p, s)
                      for a, (p, s) in zip(anios, pares)]
    if not inf.filas:
        _por_empresa(texto, inf)
    inf.frenaje = _frenaje(texto, corte)
    return inf


#: La cabecera de columnas del cuadro 1 (``P S % …`` o ``p c % …``): no es una fila.
_ES_CABECERA = re.compile(r'^(?:[PpSsCc%]\s*)+$')


def _por_empresa(texto: str, inf: Informe) -> None:
    """Desde 2023 el informe trae solo el total del periodo por concesionaria («N° Elementos En servicio %»; desde
    2025 con «Concluido (sin AVA)» entre los dos): una fila por empresa con ``anio`` None (el periodo entero)."""
    m = re.search(r'N[°º]\s*Elementos\s+En\s+servicio', texto, re.I)
    if not m:
        inf.descartadas.append('sin cuadro de cumplimiento por concesionaria')
        return
    for linea in texto[m.end():].splitlines():
        s = linea.strip()
        if re.match(r'total\b', s, re.I) or (inf.filas and _PIE.search(s)):
            break
        # Una línea sin cifras (el resto de la cabecera, «Concluido (sin AVA)») no es una fila.
        if (not s or s.startswith('%') or not _NOMBRE_FILA.match(s.split()[0])
                or not re.search(r'\d', s)):
            continue
        partes = s.split()
        nombre = []
        while partes and (_NOMBRE_FILA.match(partes[0]) or (nombre and _CONECTOR.match(partes[0]))):
            nombre.append(partes.pop(0))
        cifras = _cifras(partes)
        if not nombre or cifras is None:
            inf.descartadas.append(s)
            continue
        inf.filas.append(FilaCumplimiento(clave_empresa(' '.join(nombre)), inf.periodo, inf.corte or '', None,
                                          *cifras))


def _cifras(tokens: list[str]) -> tuple[int, int, int | None] | None:
    """(previstos, en servicio, concluidos sin acta) de una fila del total: dos o tres enteros y un porcentaje
    optativo; los en servicio y los concluidos no pueden pasar de los previstos."""
    if tokens and _PORCENTAJE.match(tokens[-1]):
        tokens = tokens[:-1]
    if len(tokens) not in (2, 3) or not all(_NUMERO.match(t) for t in tokens):
        return None
    n = [int(t) for t in tokens]
    if sum(n[1:]) > n[0]:
        return None
    return n[0], n[1], (n[2] if len(n) == 3 else None)

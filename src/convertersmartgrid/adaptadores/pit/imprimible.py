"""La versión impresa del estudio del PIT: volúmenes rotulados y hojas foliadas sin reiniciar (107:RF-112; num. 5.5 y
art. 29.3 de la Norma Tarifas).

Por qué (usuario, 2026-12-08: «el PIT debe cumplir la Norma Tarifas al 100 %»): el expediente calculaba el foliado
con los folios que declaraba el operador, pero no generaba ningún documento imprimible ni estampaba los folios. Ahora
cada documento del expediente se imprime en PDF dentro de su volumen, en el orden que se declara; cada hoja lleva el
rótulo de su volumen y su folio, consecutivo de un volumen al siguiente (regla ``pit.presentacion.foliado``). Los
folios que salen son los de la relación de sustento (``expediente.emitir(volumenes=…)``): ya no se escriben a mano.

Qué se imprime de cada documento:
- un JSON (memoria, resumen, cuadros…), su contenido con sangría, sin quitar ni añadir nada;
- un Word (``.docx``), sus párrafos;
- un PDF (la versión impresa de un libro de formatos, que exporta el motor de hojas), sus páginas;
- un libro (``.xlsx``), el PDF que lo acompaña: sin él (sin Excel ni WPS) es un hueco que lo nombra;
- un KMZ, un DXF o un DWG no se imprimen: son electrónicos (num. 5.6) y lo dice.

El PDF se escribe sin dependencias nuevas: texto en Helvetica (WinAnsi), una página A4 por cada 64 líneas.
"""
from __future__ import annotations

import io
import json
import textwrap
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from ...dominio.registro_normativo import RegistroError, RegistroNormativo
from ...dominio.pit import PitError

__all__ = ['CARPETA_IMPRESA', 'ELECTRONICOS', 'imprimir_expediente', 'organizacion_propuesta', 'pdf_de_texto']

#: Al lado del expediente, no dentro: la relación de sustento no se lista a sí misma impresa.
CARPETA_IMPRESA = '{nombre}_impreso'
ELECTRONICOS = ('.kmz', '.kml', '.dxf', '.dwg')
_ANCHO, _ALTO, _LINEAS, _COLUMNAS = 595, 842, 64, 100


def _texto_pdf(t: str) -> bytes:
    crudo = t.encode('cp1252', 'replace')
    return crudo.replace(b'\\', b'\\\\').replace(b'(', b'\\(').replace(b')', b'\\)')


def _flujo(lineas: list[str], cabecera: str = '', pie: str = '') -> bytes:
    partes = [b'BT /F1 8 Tf 10 TL 42 790 Td']
    for linea in lineas:
        partes.append(b'(' + _texto_pdf(linea) + b") '")
    partes.append(b'ET')
    if cabecera:
        partes.append(b'BT /F1 8 Tf 42 815 Td (' + _texto_pdf(cabecera) + b') Tj ET')
    if pie:
        partes.append(b'BT /F1 9 Tf 470 22 Td (' + _texto_pdf(pie) + b') Tj ET')
    return b'\n'.join(partes)


def pdf_de_texto(paginas: list[list[str]], cabeceras: list[str] | None = None, pies: list[str] | None = None) -> bytes:
    """Un PDF con una página por lista de líneas, y su cabecera y su pie si se dan. Determinista: sin fechas."""
    objetos: list[bytes] = [b'<< /Type /Catalog /Pages 2 0 R >>', b'',
                            b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>']
    hijos = []
    for i, lineas in enumerate(paginas or [[]]):
        flujo = _flujo(lineas, (cabeceras or [])[i] if cabeceras else '', (pies or [])[i] if pies else '')
        objetos.append(b'<< /Length %d >>\nstream\n' % len(flujo) + flujo + b'\nendstream')
        objetos.append(b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %d %d] /Resources << /Font << /F1 3 0 R >> >> '
                       b'/Contents %d 0 R >>' % (_ANCHO, _ALTO, len(objetos)))
        hijos.append(len(objetos))
    objetos[1] = b'<< /Type /Pages /Kids [' + b' '.join(b'%d 0 R' % h for h in hijos) + b'] /Count %d >>' % len(hijos)
    salida = io.BytesIO()
    salida.write(b'%PDF-1.4\n')
    posiciones = []
    for n, cuerpo in enumerate(objetos, start=1):
        posiciones.append(salida.tell())
        salida.write(b'%d 0 obj\n' % n + cuerpo + b'\nendobj\n')
    xref = salida.tell()
    salida.write(b'xref\n0 %d\n0000000000 65535 f \n' % (len(objetos) + 1))
    salida.write(b''.join(b'%010d 00000 n \n' % p for p in posiciones))
    salida.write(b'trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n' % (len(objetos) + 1, xref))
    return salida.getvalue()


def _lineas_de_json(valor: Any, sangria: int = 0) -> list[str]:
    texto = json.dumps(valor, ensure_ascii=False, indent=1, sort_keys=True)
    out = []
    for linea in texto.splitlines():
        out += textwrap.wrap(linea, _COLUMNAS, subsequent_indent=' ' * (len(linea) - len(linea.lstrip()) + 2),
                             drop_whitespace=False) or ['']
    return out


def _lineas_de_word(ruta: Path) -> list[str]:
    from docx import Document
    out = []
    for p in Document(str(ruta)).paragraphs:
        out += textwrap.wrap(p.text, _COLUMNAS) or ['']
    return out


def _paginas_de(ruta: Path) -> tuple[list[Any] | None, str]:
    """Las páginas de un documento (listas de líneas, o páginas de un PDF de pypdf), o el motivo por el que no se
    imprime."""
    sufijo = ruta.suffix.lower()
    if sufijo in ELECTRONICOS:
        return None, 'documento electrónico (num. 5.6): no se imprime'
    if sufijo in ('.xlsx', '.xls'):
        pdf = ruta.with_suffix('.pdf')
        if not pdf.is_file():
            return None, (f'sin la versión impresa de {ruta.name} ({pdf.name}): el motor de hojas no la exportó (sin '
                          'Excel ni WPS)')
        ruta, sufijo = pdf, '.pdf'
    if sufijo == '.pdf':
        from pypdf import PdfReader
        return list(PdfReader(str(ruta)).pages), ''
    if sufijo == '.json':
        lineas = _lineas_de_json(json.loads(ruta.read_text(encoding='utf-8')))
    elif sufijo == '.docx':
        lineas = _lineas_de_word(ruta)
    else:
        lineas = ruta.read_text(encoding='utf-8', errors='replace').splitlines()
    return [lineas[i:i + _LINEAS] for i in range(0, max(len(lineas), 1), _LINEAS)], ''


def organizacion_propuesta(carpeta: Path | str) -> dict[str, Any]:
    """107:RF-324: los volúmenes del expediente cuando nadie los declara. Se imprimen los textos en Word y los PDF (los
    formatos y los unifilares), y se folian (num. 5.5); los libros, los JSON, el KMZ y el DXF van en medio electrónico
    (num. 5.6). Un libro oficial sin su PDF se queda en su volumen, para que la impresión lo nombre como hueco."""
    carpeta = Path(carpeta)
    nombres = sorted(r.relative_to(carpeta).as_posix() for r in carpeta.rglob('*') if r.is_file())
    libros = json.loads((carpeta / 'libros.json').read_text(encoding='utf-8')) if 'libros.json' in nombres else {}
    oficiales = {str(l['fichero']) for l in libros.get('libros') or () if l.get('fichero')}
    oficiales |= {n for n in nombres if '/' not in n and n.startswith('F-000-') and n.endswith('.xlsx')}
    grupos: dict[str, list[str]] = {'Memoria y resumen ejecutivo': [], 'Formatos de la Norma Tarifas': [],
                                    'Unifilares y otros sustentos': []}
    memoria, formatos, otros = grupos.values()
    for n in nombres:
        base, _punto, sufijo = n.rpartition('.')
        if sufijo.lower() == 'docx':
            memoria.append(n)
        elif sufijo.lower() == 'pdf':
            (formatos if f'{base}.xlsx' in oficiales else otros).append(n)
        elif n in oficiales and f'{base}.pdf' not in nombres:
            formatos.append(n)
    volumenes, documentos = [], {}
    for titulo, suyos in grupos.items():
        if suyos:
            volumenes.append({'volumen': ('I', 'II', 'III')[len(volumenes)], 'titulo': titulo})
            documentos |= {n: volumenes[-1]['volumen'] for n in suyos}
    return {'volumenes': volumenes, 'documentos': documentos, 'electronicos': [n for n in nombres if n not in documentos]}


def imprimir_expediente(carpeta: Path | str, organizacion: Mapping[str, Any], registro: RegistroNormativo,
                        *, rotulo: str = '') -> dict[str, Any]:
    """Imprime el expediente por volúmenes (num. 5.5, 107:RF-112).

    ``organizacion``: ``volumenes`` (lista en su orden de ``volumen`` y ``titulo``) y ``documentos`` (fichero →
    ``volumen``; dentro de cada volumen, en el orden en que se declaran). Escribe un PDF por volumen en
    ``<expediente>_impreso/`` y devuelve ``volumenes`` listo para ``expediente.emitir`` (con los folios de cada
    documento), los folios de cada uno y los huecos (lo que no se pudo imprimir)."""
    from pypdf import PdfReader, PdfWriter

    try:
        regla = registro.regla('pit.presentacion.foliado').regla.valor
    except RegistroError as exc:
        raise PitError(f'falta la regla pit.presentacion.foliado (num. 5.5): no se supone cómo se folia ({exc})') from exc
    carpeta = Path(carpeta)
    lista = list(organizacion.get('volumenes') or ())
    if not lista:
        raise PitError('organizacion.volumenes: sin volúmenes no hay versión impresa (num. 5.5)')
    documentos = dict(organizacion.get('documentos') or {})
    conocidos = {str(v.get('volumen')) for v in lista}
    for fichero, volumen in documentos.items():
        if str(volumen) not in conocidos:
            raise PitError(f'{fichero}: el volumen {volumen!r} no está en la lista de volúmenes')
        if not (carpeta / fichero).is_file():
            raise PitError(f'{fichero}: no está en el expediente {carpeta}')
    destino = carpeta.parent / CARPETA_IMPRESA.format(nombre=carpeta.name)
    destino.mkdir(parents=True, exist_ok=True)
    folio = 1
    salida_vol, folios, huecos = [], {}, []
    for n, v in enumerate(lista, start=1):
        nombre_vol, titulo = str(v['volumen']), str(v.get('titulo') or '')
        escritor = PdfWriter()
        cabecera = ' — '.join(x for x in (rotulo, f'Volumen {nombre_vol}: {titulo}') if x)
        desde = folio
        for fichero in [f for f, vol in documentos.items() if str(vol) == nombre_vol]:
            paginas, motivo = _paginas_de(carpeta / fichero)
            if paginas is None:
                huecos.append({'fichero': fichero, 'causa': motivo})
                continue
            inicio = folio
            for pagina in paginas:
                sello = PdfReader(io.BytesIO(pdf_de_texto(
                    [[]], [cabecera if regla.get('rotulo_por_volumen') else ''], [f'Folio {folio:04d}'])))
                if isinstance(pagina, list):
                    hoja = PdfReader(io.BytesIO(pdf_de_texto([pagina], [cabecera], [f'Folio {folio:04d}']))).pages[0]
                    escritor.add_page(hoja)
                else:
                    pagina.merge_page(sello.pages[0])
                    escritor.add_page(pagina)
                folio += 1
            folios[fichero] = {'volumen': nombre_vol, 'folios': folio - inicio, 'folio_desde': inicio,
                               'folio_hasta': folio - 1}
        if not regla.get('folio_consecutivo_sin_reiniciar', True):
            raise PitError('pit.presentacion.foliado: la norma registrada pide reiniciar el folio; no está previsto')
        ruta = destino / f'volumen_{n:02d}_{nombre_vol}.pdf'
        with ruta.open('wb') as f:
            escritor.write(f)
        salida_vol.append({'volumen': nombre_vol, 'titulo': titulo, 'pdf': str(ruta), 'folio_desde': desde,
                           'folio_hasta': folio - 1})
    volumenes = {'volumenes': [{'volumen': str(v['volumen']), 'titulo': str(v.get('titulo') or '')} for v in lista],
                 'documentos': {f: {'volumen': d['volumen'], 'folios': d['folios']} for f, d in folios.items()},
                 'electronicos': list(organizacion.get('electronicos') or ()),
                 'sin_imprimir': {h['fichero']: h['causa'] for h in huecos}}
    return {'carpeta': str(destino), 'volumenes_impresos': salida_vol, 'folios': folios, 'volumenes': volumenes,
            'huecos': huecos}

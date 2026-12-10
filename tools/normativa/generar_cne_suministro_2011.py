"""108:RF-147: el Código Nacional de Electricidad (Suministro 2011) en el registro normativo, con su texto leído.

La Guía del VNR (RCD 232-2017-OS/CD, art. 44.1) solo aplica los criterios de las calles angostas «siempre y cuando, no
se pueda cumplir con las distancias mínimas de seguridad»; esas distancias son las del CNE-Suministro 2011, que hasta
ahora estaba en el catálogo técnico como solo de referencia, sin su texto. Este generador:

- comprueba la huella de las dos fuentes oficiales (el código y su resolución aprobatoria) contra el SHA256SUMS.txt de
  su carpeta y se para si no cuadra;
- extrae el texto con pypdf, página a página separadas por «\\f», y lo guarda junto a cada PDF;
- lee de la resolución su firma, su publicación y su vigencia (art. 2: al día siguiente de la publicación);
- lee de la Tabla 234-1 la distancia horizontal a edificaciones (fila 1.a(1)) de las dos columnas de MT (partes rígidas
  y conductores expuestos de más de 750 V a 23 kV) y se para si no son la misma cifra;
- escribe ``config/normativa/cne_suministro_2011.json`` sin rutas de la máquina.

Uso: python -I -X utf8 tools/normativa/generar_cne_suministro_2011.py --fuentes <carpeta de fuentes> --destino <repo>
"""
from __future__ import annotations

import json
import re
import sys
from datetime import date, timedelta
from pathlib import Path

SUBCARPETA = Path('CNE_SUMINISTRO_2011')
CODIGO = 'RM_214_2011_DM.pdf'
RESOLUCION = 'RM-214-2011-MEM-DM_resolucion.pdf'
ACTO = 'RM 214-2011-MEM/DM'
URL_CODIGO = 'https://cdn.www.gob.pe/uploads/document/file/95751/RM_214_2011_DM.pdf'
URL_RESOLUCION = ('https://www.osinergmin.gob.pe/seccion/centro_documental/PlantillaMarcoLegalBusqueda/'
                  'RM-214-2011-MEM-DM.pdf')
FECHA_CONSULTA = '2026-12-08'
MESES = {m: i for i, m in enumerate(('enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto',
                                     'septiembre', 'octubre', 'noviembre', 'diciembre'), 1)}


class CneError(SystemExit):
    """El texto oficial no trae lo que el generador espera: se para sin escribir."""


def extraer_texto(pdf: Path) -> tuple[str, str]:
    import pypdf
    lector = pypdf.PdfReader(str(pdf))
    return '\n\f'.join((p.extract_text() or '') for p in lector.pages), pypdf.__version__


def _fecha(texto: str, patron: str) -> str:
    m = re.search(patron + r'\s*(\d{1,2}) de ([a-zé]+) de (\d{4})', texto)
    if m is None or m.group(2) not in MESES:
        raise CneError(f'{ACTO}: no está la fecha «{patron}» en la resolución')
    return date(int(m.group(3)), MESES[m.group(2)], int(m.group(1))).isoformat()


def _cita(texto: str, inicio: str, fin: str, desde: int = 0) -> dict:
    """El tramo literal desde ``inicio`` hasta ``fin`` incluido, con sus líneas y su página (cuenta de «\\f»)."""
    i = texto.find(inicio, desde)
    if i < 0:
        raise CneError(f'{ACTO}: no está «{inicio}» en el texto oficial')
    j = texto.find(fin, i)
    if j < 0:
        raise CneError(f'{ACTO}: no está «{fin}» tras «{inicio}»')
    j += len(fin)
    a, b = texto.count('\n', 0, i) + 1, texto.count('\n', 0, j) + 1
    pa, pb = texto.count('\f', 0, i) + 1, texto.count('\f', 0, j) + 1
    return {'cita_literal': re.sub(r'\s+', ' ', texto[i:j].replace('\f', ' ')).strip(), 'lineas': f'{a}-{b}',
            'pagina_pdf': str(pa) if pa == pb else f'{pa}-{pb}', 'inicio': i}


def resolucion(texto: str) -> dict:
    t = re.sub(r'\s+', ' ', texto)
    if 'entrará en vigencia al día siguiente de su publicación en el Diario Oficial El Peruano' not in t:
        raise CneError(f'{ACTO}: el art. 2 de la resolución no dice su vigencia como se espera')
    if 'Resolución Ministerial Nº 366-2001-EM/VME' not in t or 'quedará sin efecto' not in t:
        raise CneError(f'{ACTO}: el art. 3 no deja sin efecto la edición de 2001 como se espera')
    firma, publicacion = _fecha(t, r'Lima,'), _fecha(t, r'Publicado:')
    return {'fecha_emision': firma, 'fecha_publicacion': publicacion,
            'vigencia_desde': (date.fromisoformat(publicacion) + timedelta(days=1)).isoformat()}


def distancia_horizontal_mt(texto: str) -> tuple[float, dict]:
    """Tabla 234-1, fila 1.a(1): «A paredes, cercos, proyecciones, balcones, ventanas y otras áreas fácilmente
    accesibles». Sus dos últimas cifras son las de MT (partes rígidas y conductores expuestos de más de 750 V a 23 kV)."""
    cab = _cita(texto, 'Tabla 234-1', 'instalaciones a excepción de puentes (vehiculares)',
                texto.find('Tabla 234-1  \nDistancia de seguridad de los alambres'))
    fila = _cita(texto, '1. Edificaciones', 'balcones, ventanas y otras áreas', cab['inicio'])
    resto = texto[texto.find('fácilmente accesibles', fila['inicio']):]
    linea = resto.split('\n')[1]
    # Las notas al pie van pegadas a las cifras («2,5 10,11, 17»): solo cuentan las de un decimal.
    cifras = re.findall(r'(?<![\d,])\d+,\d(?!\d)', linea)
    if len(cifras) < 5 or cifras[-1] != cifras[-2]:
        raise CneError(f'{ACTO}: la fila 1.a(1) de la Tabla 234-1 no trae las dos cifras de MT iguales: {linea!r}')
    completa = _cita(texto, 'Tabla 234-1', linea.strip(), cab['inicio'])
    columnas = _cita(texto, 'Partes rígidas, \nbajo tensión no', 'hasta 23 kV \n(m)', cab['inicio'])
    for lit in ('Conductores de', 'más de 750 V', '23 kV'):
        if lit not in columnas['cita_literal']:
            raise CneError(f'{ACTO}: las columnas de MT de la Tabla 234-1 no dicen «{lit}»')
    return float(cifras[-1].replace(',', '.')), completa


def regla_234_c1a(texto: str) -> dict:
    return _cita(texto, '234.C.1.a.', 'Tabla 234-1', texto.find('234.C.1.a. '))


def main(destino: str, fuentes: str) -> None:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from fuentes import comprobar_carpeta, sha256, sin_rutas
    carpeta = Path(fuentes) / SUBCARPETA
    comprobar_carpeta(carpeta, '*.pdf')
    textos = {}
    for pdf in (CODIGO, RESOLUCION):
        texto, version = extraer_texto(carpeta / pdf)
        txt = carpeta / f'{Path(pdf).stem}.txt'
        txt.write_text(texto, encoding='utf-8', newline='\n')
        textos[pdf] = (texto, txt)
    codigo, txt = textos[CODIGO]
    fechas = resolucion(textos[RESOLUCION][0])
    metros, cita = distancia_horizontal_mt(codigo)
    c1a = regla_234_c1a(codigo)
    norma = {
        'acto': ACTO,
        'titulo': 'Código Nacional de Electricidad (Suministro 2011)',
        'estado_juridico': 'vigente_comprobada', **fechas,
        'fecha_consulta': FECHA_CONSULTA,
        'url': URL_CODIGO,
        'fichero_local': (carpeta / CODIGO).as_posix(),
        'sha256': sha256(carpeta / CODIGO),
        'sha256_texto': sha256(txt),
        'version': f'Código Nacional de Electricidad (Suministro 2011), edición del MINEM; texto extraído con pypdf '
                   f'{version}',
        'modifica': ['RM 366-2001-EM/VME'],
        'nota': (f'Resolución aprobatoria leída de la copia de Osinergmin ({URL_RESOLUCION}, sha256 '
                 f'{sha256(carpeta / RESOLUCION)}): firmada en Lima el {fechas["fecha_emision"]}, publicada el '
                 f'{fechas["fecha_publicacion"]}; su art. 2 la hace regir «al día siguiente de su publicación en el '
                 'Diario Oficial El Peruano» y su art. 3 deja sin efecto la edición de 2001 (RM 366-2001-EM/VME). Su '
                 'art. 4 pide actualizarlo en un plazo no mayor de cuatro años; al '
                 f'{FECHA_CONSULTA} no se halló ninguna edición posterior aprobada, y las normas del sector lo siguen '
                 'citando como «CNE-Suministro 2011». La usan: distancias de seguridad y obras de redes (Obras, '
                 'Largo plazo, PIDE) y el art. 44.1 de la Guía del VNR; hasta el 2026-12-08 estaba en '
                 'config/normativa/catalogo_tecnico.json como solo de referencia, sin su texto. Generado por '
                 'tools/normativa/generar_cne_suministro_2011.py.'),
        'reglas': [{
            'clave': 'cne.distancias_seguridad.edificaciones.horizontal_mt_m',
            'valor': metros, 'unidad': 'm',
            'articulo_o_anexo': 'Regla 234.C.1.a y Tabla 234-1, fila 1.a(1)',
            'pagina': cita['pagina_pdf'], 'lineas': cita['lineas'], 'cita_literal': cita['cita_literal'],
            'caracter': 'obligatoria',
            'interpretacion': ('Distancia horizontal de seguridad a paredes, cercos, proyecciones, balcones, ventanas y '
                               'otras áreas fácilmente accesibles de las edificaciones: las dos columnas de MT de la '
                               'tabla (partes rígidas bajo tensión no protegidas y conductores de suministro expuestos '
                               'de más de 750 V hasta 23 kV) dan la misma cifra. La Regla 234.C.1.a (líneas '
                               f'{c1a["lineas"]}) dice que las distancias no serán menores que las de la Tabla 234-1. '
                               'La usa el art. 44.1 de la Guía del VNR para decidir si una instalación en una calle de '
                               '12 m o menos cumple la distancia mínima.')}],
    }
    out = {'esquema': 'registro_normativo_v1',
           'nota': ('El CNE-Suministro 2011 con su texto leído y con huella; sale del catálogo técnico de '
                    'referencia porque ya da una regla citada.'),
           'normas': [norma]}
    salida = Path(destino) / 'config' / 'normativa' / 'cne_suministro_2011.json'
    salida.write_text(json.dumps(sin_rutas(out, Path(fuentes)), ensure_ascii=False, indent=1) + '\n',
                      encoding='utf-8', newline='\n')
    print(salida.name, metros, 'm', fechas)


def _argumentos(descripcion: str):
    sys.path.insert(0, str(Path(__file__).resolve().parent))   # se lanza con -I: su carpeta no está en sys.path
    from fuentes import argumentos_de_generador
    return argumentos_de_generador(descripcion)


if __name__ == '__main__':
    a = _argumentos('El CNE-Suministro 2011 en el registro normativo: huella, vigencia y la distancia horizontal de '
                    'seguridad de MT a edificaciones de la Tabla 234-1.')
    main(a.destino, a.fuentes)

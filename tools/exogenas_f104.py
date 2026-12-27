"""Calcula las explicativas del F-104 (PBI, población y tarifa real del área) con los libros del INEI (107:RF-336 a RF-338).

    python tools/exogenas_f104.py --declaracion exogenas_area.json --libros carpeta --salida exogenas_f104.xlsx --descargar

El libro que deja se carga en la web como la fuente «Exógenas» del F-100. Con ``--comparar`` dice, año a año, cuánto se
aparta de un F-100 publicado.
"""
from __future__ import annotations

import argparse
import hashlib
import re
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))

from convertersmartgrid.adaptadores.pit import exogenas_area as ex  # noqa: E402
from convertersmartgrid.dominio.pit import PitError  # noqa: E402
from convertersmartgrid.dominio.salidas_red import salida_permitida  # noqa: E402


def _bajar(url: str) -> bytes:
    pedido = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
    with urllib.request.urlopen(pedido, timeout=60) as r:  # noqa: S310 - direcciones fijas del INEI
        return r.read()


def descargar(carpeta: Path) -> dict[str, tuple[Path, str]]:
    """Los libros vigentes del INEI: {'pbi' | 'poblacion': (fichero, dirección)}."""
    if not salida_permitida('exogenas_inei'):                                       # 086:RF-66
        raise PitError('la salida a internet del INEI está apagada: deje los libros en la carpeta y quite --descargar')
    carpeta.mkdir(parents=True, exist_ok=True)
    salida = {}
    for que, (pagina, palabras) in ex.PAGINAS_INEI.items():
        url = ex.enlace_del_libro(_bajar(pagina).decode('utf-8', 'replace'), pagina, palabras)
        ruta = carpeta / re.sub(r'[^\w.\-]', '_', url.rsplit('/', 1)[-1])
        ruta.write_bytes(_bajar(url))
        salida[que] = (ruta, url)
    return salida


def reconocer(carpeta: Path) -> dict[str, tuple[Path, str]]:
    """Los libros ya descargados, por su contenido; de dos del mismo dato vale el más reciente."""
    salida = {}
    lectores = {'pbi': ex.leer_pbi, 'poblacion': ex.leer_poblacion}
    for ruta in sorted(carpeta.glob('*.xls*'), key=lambda p: p.stat().st_mtime, reverse=True):
        for que, leer in lectores.items():
            if que in salida:
                continue
            try:
                leer(ruta)
            except Exception as exc:  # noqa: BLE001 - un libro ajeno o dañado no es el que se busca, y se dice
                print(f'{ruta.name}: no es el libro de {que} ({exc})', file=sys.stderr)
                continue
            salida[que] = (ruta, ex.PAGINAS_INEI[que][0])
    if len(salida) < 2:
        raise PitError(f'{carpeta}: faltan los libros del INEI ({", ".join(sorted(set(lectores) - set(salida)))}); '
                       'use --descargar')
    return salida


def comparar(filas: list[dict], f100: Path) -> list[str]:
    import openpyxl

    from convertersmartgrid.adaptadores.pit import f100_econometrico as fe
    from convertersmartgrid.adaptadores.pit import formatos_plantilla as fp
    publicado = fe.historia_del_libro(openpyxl.load_workbook(f100), fp.clasificar_libro(f100), '^F-104')
    lineas = []
    for f in filas:
        for campo in ('pbi', 'poblacion', 'tarifa'):
            suyo = (publicado.get(campo.upper()) or {}).get(f['anio'])
            if suyo and f[campo] is not None:
                lineas.append(f'{f["anio"]} {campo}: {f[campo]:.3f}; publicado {suyo:.3f} ({100 * (f[campo] / suyo - 1):+.3f} %)')
    return lineas


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    p.add_argument('--declaracion', required=True, type=Path, help='JSON con las ventas por departamento, la facturación y el IPC')
    p.add_argument('--libros', required=True, type=Path, help='carpeta de los libros del INEI')
    p.add_argument('--salida', required=True, type=Path, help='libro de Excel que se carga como fuente «Exógenas»')
    p.add_argument('--descargar', action='store_true', help='baja antes los libros vigentes del INEI a la carpeta')
    p.add_argument('--comparar', type=Path, help='F-100 publicado con el que se compara')
    a = p.parse_args(argv)
    try:
        declaracion = ex.leer_declaracion(a.declaracion)
        libros = descargar(a.libros) if a.descargar else reconocer(a.libros)
        pbi, poblacion = ex.leer_pbi(libros['pbi'][0]), ex.leer_poblacion(libros['poblacion'][0])
        filas = ex.calcular(pbi, poblacion, declaracion)
        ex.escribir_libro(a.salida, filas, declaracion, pbi, poblacion, [
            {'dato': f'{que} ({ruta.name})', 'fuente': f'INEI, {url}', 'huella': hashlib.sha256(ruta.read_bytes()).hexdigest()}
            for que, (ruta, url) in libros.items()])
    except (PitError, OSError) as exc:
        print(f'Error: {exc}', file=sys.stderr)
        return 1
    for f in filas:
        print(f['anio'], {k: f[k] and round(f[k], 3) for k in ('pbi', 'poblacion', 'ipc', 'tarifa')},
              'preliminar: ' + ', '.join(f['preliminar']) if f['preliminar'] else '', f['motivos'] or '')
    for linea in comparar(filas, a.comparar) if a.comparar else ():
        print(linea)
    print(a.salida)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

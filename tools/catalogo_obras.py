"""El catálogo único de obras desde la línea de órdenes (118:RF-37 a RF-41).

    python tools/catalogo_obras.py --listar
    python tools/catalogo_obras.py --importar                 # las aplicadas de todos los espacios
    python tools/catalogo_obras.py --cartera <carpeta>        # CSV del PIDE y F-305 de los F-300/400 (zip y rar)
    python tools/catalogo_obras.py --madrl <carpeta>          # parámetros, prior y ejemplos de los MADRL, para Colab
    python tools/catalogo_obras.py --excel <destino.xlsx>

La base vive en ``bases_de_datos/catalogo_obras.sqlite`` de la raíz de datos (fuera de git): sus obras son de las
distribuidoras.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))

from convertersmartgrid.aplicacion import catalogo_obras as co  # noqa: E402
from convertersmartgrid.dominio.runtime_paths import ruta_datos  # noqa: E402

#: Un libro F-300/400 del PIT por su nombre (los hay «F-300_400», «F300AD06…» y «F-300-400 …»).
ES_F300 = re.compile(r'(?i)F-?300.*\.xls[xmb]?$')
#: Una cartera del PIDE en CSV (la de los antecedentes, 116).
ES_CSV_PIDE = re.compile(r'(?i)^obras_pide_.*\.csv$')


def importar_aplicadas(ruta: Path | None = None) -> int:
    total = 0
    for f in sorted(Path(ruta_datos('espacios')).glob('*/indices/escalera_resultados.json')):
        res = json.loads(f.read_text(encoding='utf-8'))
        n = co.ampliar_aplicadas(co.aplicadas_desde_resultados(res, espacio=f.parents[1].name), ruta)
        print(f'{f.parents[1].name}: {len(n)} aplicadas nuevas', flush=True)
        total += len(n)
    return total


def _libros(raiz: Path):
    """Cada F-300/400 de la carpeta, suelto o dentro de un zip o un rar, con sus bytes."""
    try:
        import rarfile
    except ImportError:
        rarfile = None
    for p in sorted(raiz.rglob('*')):
        if not p.is_file():
            continue
        if ES_F300.search(p.name):
            yield p, p.name, p.read_bytes()
            continue
        abrir = (zipfile.ZipFile if p.suffix.lower() == '.zip'
                 else rarfile.RarFile if p.suffix.lower() == '.rar' and rarfile else None)
        if abrir is None:
            continue
        try:
            with abrir(p) as z:
                for m in z.namelist():
                    if ES_F300.search(m):
                        yield p, m, z.read(m)
        except Exception as e:  # noqa: BLE001 — un archivo dañado del corpus no para el resto
            print(f'{p.name}: no se pudo abrir ({e})', flush=True)


def _empresa(raiz: Path, p: Path) -> str:
    partes = p.relative_to(raiz).parts
    return partes[1] if len(partes) > 2 and partes[0] == 'empresas' else partes[0]


def _proceso(texto: str) -> str:
    m = re.search(r'PIT_\d{4}_\d{4}(?:_MODIFICACION)?|PI ?\d{2}-\d{2}|PIDE_\d{4}', texto)
    return m.group(0) if m else ''


def importar_cartera(raiz: Path, ruta: Path | None = None) -> int:
    from convertersmartgrid.adaptadores.pit.obras_aprobadas import leer_obras_del_plan
    from convertersmartgrid.aplicacion.demanda_medida import abrir_libro

    total, vistos = 0, set()
    for p in sorted(raiz.rglob('*.csv')):
        if ES_CSV_PIDE.match(p.name):
            n = co.ampliar_cartera(co.cartera_desde_csv(p, empresa=_empresa(raiz, p)), ruta)
            print(f'{p.name}: {len(n)} obras nuevas', flush=True)
            total += len(n)
    with tempfile.TemporaryDirectory() as tmp:
        for contenedor, nombre, datos in _libros(raiz):
            sha = hashlib.sha256(datos).hexdigest()
            if sha in vistos:      # el mismo libro copiado en otra carpeta o en otro archivo
                continue
            vistos.add(sha)
            f = Path(tmp) / (sha[:16] + Path(nombre).suffix)
            f.write_bytes(datos)
            try:
                hojas = [h for h in abrir_libro(f).sheet_names if re.match(r'(?i)\s*F-?305', h)]
            except Exception as e:  # noqa: BLE001
                print(f'{Path(nombre).name}: ilegible ({e})', flush=True)
                continue
            n = 0
            for h in hojas:
                try:
                    plan = leer_obras_del_plan(f, prefijo=h)
                except Exception as e:  # noqa: BLE001 — una hoja sin cabecera no para las otras
                    print(f'{Path(nombre).name}, {h}: {e}', flush=True)
                    continue
                n += len(co.ampliar_cartera(co.cartera_desde_f305(
                    plan, empresa=_empresa(raiz, contenedor), periodo=_proceso(f'{contenedor} {nombre}'),
                    origen=f'{contenedor.relative_to(raiz)} :: {nombre}', sha256=sha), ruta))
            print(f'{Path(nombre).name}: {n} obras nuevas', flush=True)
            total += n
    return total


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('--base', type=Path, help='otra base (por defecto, la de la raíz de datos)')
    ap.add_argument('--listar', action='store_true', help='cuántas obras hay por tabla y clase')
    ap.add_argument('--importar', action='store_true', help='las aplicadas de todos los espacios')
    ap.add_argument('--cartera', type=Path, help='carpeta con carteras del PIDE y F-300/400 del PIT')
    ap.add_argument('--madrl', type=Path, help='carpeta donde dejar el paquete de los MADRL de obras para Colab')
    ap.add_argument('--excel', type=Path, help='exporta el catálogo como libro Excel')
    a = ap.parse_args(argv)
    if a.importar:
        print(f'aplicadas nuevas: {importar_aplicadas(a.base)}')
    if a.cartera:
        print(f'cartera nueva: {importar_cartera(a.cartera, a.base)}')
    if a.madrl:
        rutas = co.exportar_para_colab(a.madrl, a.base)
        print('MADRL: ' + ', '.join(str(p) for p in rutas.values()))
    if a.excel:
        print(f'Excel: {co.exportar_excel(a.excel, a.base)}')
    if a.listar or not any((a.importar, a.cartera, a.madrl, a.excel)):
        print(json.dumps(co.resumen(a.base), ensure_ascii=False, indent=1))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

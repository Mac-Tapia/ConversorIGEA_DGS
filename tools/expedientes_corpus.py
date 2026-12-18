#!/usr/bin/env python
"""Lee cada fichero del corpus regulatorio, y cada fichero de cada comprimido, para el dataset (116:RF-31 a RF-38).

    python tools/expedientes_corpus.py --corpus CARPETA_DEL_CORPUS [--trabajo CARPETA] [--temporal CARPETA]
                                       [--siglas SIGLAS.json] [--ocr] [--limite N] [--output-json INFORME.json]

``--corpus``: la carpeta con ``indice_corpus.json`` (fuera de git; puede estar en la nube: solo se lee). ``--trabajo``:
donde quedan las lecturas, una por fichero con su huella (por defecto ``<datos del conversor>/datasets/
expedientes_corpus``); ``--temporal``: donde se abren los comprimidos, y se borran al terminar cada uno (por defecto
``<datos del conversor>/tmp/expedientes_corpus``). Las dos tienen que estar fuera del corpus.

La corrida es reanudable: lo ya leído con la misma huella no se abre otra vez (116:RF-36). Al terminar, el dataset se
construye con ``tools/dataset_regulatorio.py --expedientes <trabajo> --corpus <corpus>``, que marca en el índice lo
extraído (116:RF-35). ``--ocr`` lee también los PDF escaneados (lento). ``--limite`` lee como mucho N ficheros nuevos.

Códigos de salida: 0 todo leído; 1 error; 3 quedan ficheros pendientes (por ``--limite``).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

_REPO = Path(__file__).resolve().parents[1]
if str(_REPO / 'src') not in sys.path:
    sys.path.insert(0, str(_REPO / 'src'))


def _argumentos(argv: list[str] | None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(description='Lee los expedientes del corpus regulatorio (spec 116, RF-31 a RF-38)')
    ap.add_argument('--corpus', type=Path, required=True, help='carpeta del corpus, con indice_corpus.json')
    ap.add_argument('--trabajo', type=Path, help='carpeta de las lecturas (fuera del corpus)')
    ap.add_argument('--temporal', type=Path, help='carpeta donde se abren los comprimidos (fuera del corpus)')
    ap.add_argument('--siglas', type=Path, help='siglas.json del corpus: la empresa de los ficheros comunes por su nombre')
    ap.add_argument('--ocr', action='store_true', help='lee con OCR los PDF escaneados sin capa de texto')
    ap.add_argument('--limite', type=int, help='como mucho N ficheros nuevos en esta corrida')
    ap.add_argument('--output-json', type=Path, help='informe local de la corrida (con rutas y direcciones)')
    return ap.parse_args(argv)


def _ocr(ruta: Path) -> list[str]:
    from convertersmartgrid.adaptadores.documentos_solicitud import texto_pdf
    texto, _paginas, _metodo, _avisos = texto_pdf(ruta, forzar_ocr=True)
    return [texto]


def main(argv: list[str] | None = None) -> int:
    a = _argumentos(argv)
    from convertersmartgrid.adaptadores import lector_corpus as lc
    siglas: list[str] = []
    if a.siglas:
        datos = json.loads(a.siglas.read_text(encoding='utf-8'))
        siglas = [str(f.get('sigla') or '') for f in datos.get('siglas') or [] if f.get('sigla')]
    try:
        r = lc.extraer(a.corpus, a.trabajo, temporal=a.temporal, siglas=siglas, ocr=_ocr if a.ocr else None,
                       limite=a.limite, progreso=lambda m: print(f'  {m}', flush=True))
    except (OSError, ValueError) as exc:
        print(f'No se leyó el corpus: {exc}', file=sys.stderr)
        return 1
    resumen = {k: (len(v) if isinstance(v, list) else v) for k, v in r.items()}
    print(json.dumps(resumen, ensure_ascii=False, indent=2))
    for p in r['problemas']:
        print(f"  no se abrió {p['ruta']} ({p['url'] or 'sin dirección'}): {p['causa']}", file=sys.stderr)
    if a.output_json:
        from convertersmartgrid.dominio.util import publicar_duradero
        publicar_duradero(a.output_json, json.dumps(r, ensure_ascii=False, indent=1))
    return 3 if r['pendientes'] else 0


if __name__ == '__main__':
    raise SystemExit(main())

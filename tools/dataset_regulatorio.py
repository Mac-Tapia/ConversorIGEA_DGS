#!/usr/bin/env python
"""Construye el dataset regulatorio de todas las distribuidoras desde los informes de supervisión del PIT (116 T8).

    python tools/dataset_regulatorio.py --informes CARPETA --destino CARPETA_NUEVA [--prueba EMPRESA ...]
                                        [--alias NOMBRE=CANONICO ...] [--output-json INFORME.json]

``--informes``: carpeta con los PDF mensuales de la supervisión del PIT (fuera de git). ``--prueba``: las empresas que
solo examinan (116:RF-19). ``--destino`` se entrega a Colab: lleva seudónimos, nunca nombres. El informe local
(``--output-json``) dice lo que se leyó y, con su texto original, las líneas que no se pudieron leer.

Códigos de salida: 0 hecho; 1 error; 2 sin ninguna fila leída.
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
    ap = argparse.ArgumentParser(description='Dataset regulatorio de todas las distribuidoras (spec 116, T8)')
    ap.add_argument('--informes', type=Path, required=True, help='carpeta con los PDF de la supervisión del PIT')
    ap.add_argument('--destino', type=Path, required=True, help='carpeta nueva del dataset (con seudónimos)')
    ap.add_argument('--prueba', nargs='*', default=[], help='empresas que solo examinan, fuera del entrenamiento')
    ap.add_argument('--alias', nargs='*', default=[], help='NOMBRE=CANONICO: dos escrituras de una misma empresa')
    ap.add_argument('--output-json', type=Path, help='informe local con lo leído y lo descartado')
    return ap.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    a = _argumentos(argv)
    from pypdf import PdfReader

    from convertersmartgrid.dominio.supervision_pit import leer_texto

    def leer_pdf(ruta: Path):
        texto = '\n'.join((p.extract_text() or '') for p in PdfReader(str(ruta)).pages)
        informe = leer_texto(ruta.name, texto)
        if informe.filas or informe.periodo is None:
            return informe
        # Los informes de 2024 llevan texto, pero el cuadro por concesionaria es una imagen: OCR de todas sus
        # páginas, con la capa de texto delante para el periodo y el corte.
        from convertersmartgrid.adaptadores.documentos_solicitud import texto_pdf
        ocr, _paginas, _metodo, _avisos = texto_pdf(ruta, forzar_ocr=True)
        return leer_texto(ruta.name, f'{texto}\n{ocr}')

    from convertersmartgrid.aplicacion import dataset_regulatorio as dr
    from convertersmartgrid.aplicacion.entrenamiento_remoto import sal_colab

    alias = dict(par.split('=', 1) for par in a.alias if '=' in par)
    pdfs = sorted(a.informes.rglob('*.pdf'))
    informes = []
    for ruta in pdfs:
        try:
            informes.append(leer_pdf(ruta))
        except Exception as exc:  # noqa: BLE001 - un PDF dañado se anota y se sigue con los demás
            print(f'  no se leyó {ruta.name}: {exc}', file=sys.stderr)
    try:
        dataset = dr.construir(informes, sal=sal_colab(), prueba=a.prueba, alias=alias)
        manifiesto = dr.escribir(dataset, a.destino)
    except (OSError, ValueError) as exc:
        print(f'No se construyó el dataset: {exc}', file=sys.stderr)
        return 1
    informe = {'destino': str(a.destino), 'pdfs': len(pdfs), **manifiesto,
               'por_informe': [{'informe': i.nombre, 'periodo': i.periodo, 'corte': i.corte, 'filas': len(i.filas),
                                'frenaje': len(i.frenaje), 'descartadas': len(i.descartadas)} for i in informes],
               'descartadas': dataset['descartadas']}
    if a.output_json:
        a.output_json.write_text(json.dumps(informe, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(manifiesto['resumen'], ensure_ascii=False, indent=2))
    return 0 if dataset['cumplimiento'] else 2


if __name__ == '__main__':
    raise SystemExit(main())

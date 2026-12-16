#!/usr/bin/env python
"""Construye el dataset regulatorio de todas las distribuidoras desde los informes de supervisión del PIT (116 T8).

    python tools/dataset_regulatorio.py --informes CARPETA --destino CARPETA_NUEVA [--prueba EMPRESA ...]
                                        [--alias NOMBRE=CANONICO ...] [--output-json INFORME.json]
                                        [--elementos ELEMENTOS.json] [--sanciones SANCIONES.json]

``--informes``: carpeta con los PDF mensuales de la supervisión del PIT (fuera de git). ``--prueba``: las empresas que
solo examinan (116:RF-19). ``--destino`` se entrega a Colab: lleva seudónimos, nunca nombres. El informe local
(``--output-json``) dice lo que se leyó y, con su texto original, las líneas que no se pudieron leer.

``--elementos`` y ``--sanciones`` (116:RF-18): listas JSON, fuera de git, con un registro por elemento (empresa, área,
periodo, elemento, módulo, año previsto, año real, estado, corte) y por sanción (empresa, periodo, elemento si lo nombra,
multa en UIT, año); salen por elemento con seudónimos en la empresa, el área y el código.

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
    ap.add_argument('--siglas', type=Path,
                    help='siglas.json del corpus regulatorio: une las escrituras de cada empresa y da «prueba» (116:RF-28)')
    ap.add_argument('--elementos', type=Path, help='lista JSON de registros por elemento del PIT')
    ap.add_argument('--sanciones', type=Path, help='lista JSON de las sanciones con su multa en UIT')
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
    prueba = list(a.prueba)
    if a.siglas:
        # 116:RF-28, RF-30: las siglas del corpus unen las escrituras de cada empresa; su «prueba», las que solo examinan.
        from convertersmartgrid.adaptadores.entrada import catalogo_regulador as cg
        datos_siglas = json.loads(a.siglas.read_text(encoding='utf-8'))
        siglas = cg.leer_siglas(datos_siglas)
        nombres = {f.empresa for i in informes for f in i.filas} | {fr['empresa'] for i in informes for fr in i.frenaje}
        alias = {**dr.alias_de_siglas(nombres, lambda n: cg._sigla(n, siglas)), **alias}
        prueba = prueba or [str(x) for x in datos_siglas.get('prueba') or []]
    try:
        registros = {campo: json.loads(ruta.read_text(encoding='utf-8')) if ruta else []
                     for campo, ruta in (('elementos', a.elementos), ('sanciones', a.sanciones))}
        dataset = dr.construir(informes, sal=sal_colab(), prueba=prueba, alias=alias, **registros)
        manifiesto = dr.escribir(dataset, a.destino)
    except (OSError, ValueError) as exc:
        print(f'No se construyó el dataset: {exc}', file=sys.stderr)
        return 1
    informe = {'destino': str(a.destino), 'pdfs': len(pdfs), **manifiesto,
               'por_informe': [{'informe': i.nombre, 'periodo': i.periodo, 'corte': i.corte, 'filas': len(i.filas),
                                'frenaje': len(i.frenaje), 'descartadas': len(i.descartadas)} for i in informes],
               'descartadas': dataset['descartadas'], 'descartados_elementos': dataset['descartados_elementos']}
    if a.output_json:
        from convertersmartgrid.dominio.util import publicar_duradero
        publicar_duradero(a.output_json, json.dumps(informe, ensure_ascii=False, indent=2, default=str))
    print(json.dumps(manifiesto['resumen'], ensure_ascii=False, indent=2))
    if not (manifiesto['resumen'].get('empresas_por_particion') or {}).get('prueba'):
        # 116:RF-30: sin una empresa de prueba nada mide lo aprendido con una empresa que el modelo no vio.
        print('Aviso: ninguna empresa en la partición de prueba; dé --prueba o «prueba» en las siglas.', file=sys.stderr)
    return 0 if dataset['cumplimiento'] or dataset['elementos'] else 2


if __name__ == '__main__':
    raise SystemExit(main())

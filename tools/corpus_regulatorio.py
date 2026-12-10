#!/usr/bin/env python
"""Arma y baja el corpus regulatorio público de todas las distribuidoras sin repetir nada (116 T7 y T7b, RF-18).

    python tools/corpus_regulatorio.py --descubrir --catalogo CATALOGO.json --carpeta CARPETA [--semillas S.json]
    python tools/corpus_regulatorio.py --catalogo CATALOGO.json --carpeta CARPETA [--tope-gb 30] [--sin-paquetes-vnr]
                                       [--completo pit_proceso,pit_supervision] [--libre-gb 320]
                                       [--siglas SIGLAS.json] [--output-json INFORME.json]
    python tools/corpus_regulatorio.py --carpeta CARPETA --resumen [--catalogo CATALOGO.json]

``--descubrir`` recorre el sitio del regulador (los procesos del VAD y del PIT, las liquidaciones y las altas y bajas,
los ciclos del VNR y la supervisión mensual del PIT) y escribe en ``--catalogo`` lo publicado
(``{"publicados": [{url, empresa, periodo, clase, nombre, tamano}]}``), con el tamaño de cada fichero por sus
cabeceras. ``--semillas``: ficheros conocidos que ya no enlaza ninguna página (``[{url, clase, periodo?, empresa?}]``);
entran si el sitio los confirma. Solo se pide a los hosts oficiales, con la salida «corpus_regulatorio» encendida
(``CSG_SALIDA_CORPUS_REGULATORIO=1``), un pedido a la vez y ``--pausa`` segundos entre pedidos.

Sin ``--descubrir``, baja uno a uno lo que falta del catálogo a ``--carpeta`` (fuera de git), reanuda lo cortado y deja
``indice_corpus.json`` con la huella de cada fichero: lo ya bajado con la misma huella no se pide otra vez. Con
``--tope-gb`` entra primero el fichero más pequeño de cada clase, empresa y periodo y luego el resto de menor a mayor;
lo que no cabe queda contado en el informe; ``--completo`` baja enteras las clases que nombra, y ``--libre-gb`` (el
espacio libre que informa el proveedor del destino) deja siempre 10 GB libres. Con ``--siglas`` cada fichero va a
``empresas/<SIGLA>/descargas/<PROCESO>/<host>/<ruta>`` y la supervisión del PIT a ``supervision_pit/``; lo que ya
estaba en su ruta no se pisa: se adopta con su huella. ``--resumen`` dice, por clase, qué empresas y periodos hay; con
``--catalogo``, también cuáles del catálogo faltan. Solo se envía la URL; ningún dato del usuario. Correrlo es decisión
del usuario: el conversor no baja nada por su cuenta.

Códigos de salida: 0 hecho; 1 error de uso; 2 alguna descarga falló o el recorrido no halló nada (el informe dice qué).
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from urllib.parse import urlparse

_REPO = Path(__file__).resolve().parents[1]
if str(_REPO / 'src') not in sys.path:
    sys.path.insert(0, str(_REPO / 'src'))

_PAQUETES = ('.zip', '.rar', '.7z')


def _escribir(ruta: Path, datos) -> None:
    from convertersmartgrid.dominio.util import publicar_duradero

    publicar_duradero(ruta, json.dumps(datos, ensure_ascii=False, indent=1) + '\n')


def _descubrir(a) -> int:
    from convertersmartgrid.adaptadores.entrada import catalogo_regulador as cg

    semillas = json.loads(a.semillas.read_text(encoding='utf-8')) if a.semillas else []
    pausa, pedidos = max(0.0, a.pausa), [0]

    def esperar() -> None:
        # Un recorrido entero son miles de pedidos: cada cien se dice por dónde va, para saber que sigue vivo.
        pedidos[0] += 1
        if pedidos[0] % 100 == 0:
            print(f'{pedidos[0]} pedidos', flush=True)
        if pausa:
            time.sleep(pausa)

    cat = cg.descubrir(cg.leer_pagina_oficial, inicios={} if a.solo_semillas or a.proceso else cg.INICIOS,
                       medir=None if a.sin_medir else cg.medir_oficial, semillas=semillas, procesos=a.proceso or (),
                       esperar=esperar)
    cat['fecha'] = datetime.now(UTC).isoformat(timespec='seconds')
    _escribir(a.catalogo, cat)
    pub = cat['publicados']
    total = sum(p['tamano'] or 0 for p in pub)
    print(f"publicados {len(pub)} ({total / 2 ** 30:.2f} GB), páginas {len(cat['paginas'])}, "
          f"errores {len(cat['errores'])}; por clase: {dict(sorted(Counter(p['clase'] for p in pub).items()))}")
    return 0 if pub else 2


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description='Corpus regulatorio de todas las distribuidoras: catálogo desde el sitio '
                                             'del regulador y descarga sin repetir (spec 116, T7 y T7b)')
    ap.add_argument('--catalogo', type=Path, help='JSON con la lista «publicados» (url, empresa, periodo, clase)')
    ap.add_argument('--carpeta', type=Path, required=True, help='carpeta del corpus, fuera de git')
    ap.add_argument('--descubrir', action='store_true', help='recorrer el sitio y escribir el catálogo en --catalogo')
    ap.add_argument('--semillas', type=Path, help='con --descubrir: ficheros conocidos que ninguna página enlaza')
    ap.add_argument('--proceso', action='append',
                    help='con --descubrir: solo esta página de proceso (se repite); no se recorre lo demás')
    ap.add_argument('--sin-medir', action='store_true',
                    help='con --descubrir: no pedir el tamaño de cada fichero (las semillas entran sin confirmar)')
    ap.add_argument('--primero', help='con --siglas: estas siglas se bajan antes, en este orden (p. ej. A,B,C)')
    ap.add_argument('--solo-semillas', action='store_true',
                    help='con --descubrir: no recorrer las páginas, solo confirmar las semillas (un sondeo aparte)')
    ap.add_argument('--pausa', type=float, default=1.0, help='segundos entre pedidos al sitio (1 por defecto)')
    ap.add_argument('--tope-gb', type=float, help='bajar como mucho estos GB (lo demás queda contado en el informe)')
    ap.add_argument('--sin-paquetes-vnr', action='store_true', help='no bajar los paquetes VNR-GIS (.zip, .rar, .7z)')
    ap.add_argument('--completo', help='clases que se bajan enteras, fuera del tope (p. ej. pit_proceso,pit_supervision)')
    ap.add_argument('--libre-gb', type=float, help='espacio libre del destino según su proveedor; se dejan 10 GB')
    ap.add_argument('--siglas', type=Path, help='carpetas por empresa: JSON {"siglas": [{alias, sigla}]}, fuera de git')
    ap.add_argument('--resumen', action='store_true', help='solo decir qué empresas y periodos hay en el índice')
    ap.add_argument('--output-json', type=Path, help='informe de la descarga')
    a = ap.parse_args(argv)
    from convertersmartgrid.adaptadores.entrada import catalogo_regulador as cg
    from convertersmartgrid.aplicacion.corpus_regulatorio import (
        CorpusError,
        descargar,
        faltan,
        leer_catalogo,
        leer_indice,
        resumen,
    )

    if a.descubrir:
        if a.catalogo is None:
            ap.error('--descubrir pide --catalogo, donde se escribe')
        try:
            return _descubrir(a)
        except (cg.CatalogoError, OSError, json.JSONDecodeError) as exc:
            print(f'ERROR: {exc}')
            return 1
    try:
        datos = json.loads(a.catalogo.read_text(encoding='utf-8')) if a.catalogo else None
        if a.resumen:
            res = resumen(leer_indice(a.carpeta))
            if datos is not None:
                res['faltan'] = faltan(leer_catalogo(datos), leer_indice(a.carpeta))
            print(json.dumps(res, ensure_ascii=False, indent=1))
            return 0
        if datos is None:
            ap.error('--catalogo es obligatorio salvo con --resumen')
        leer_catalogo(datos)
    except (CorpusError, OSError, json.JSONDecodeError) as exc:
        print(f'ERROR: {exc}')
        return 1
    # El catálogo de un recorrido anterior puede no traer el proceso: se deduce de su página, igual que al recorrer.
    todos = [{**p, 'proceso': p.get('proceso') or cg.proceso_de(p)} for p in datos['publicados']]

    def excluir(p) -> bool:
        return a.sin_paquetes_vnr and p['clase'] == 'vnr' and \
            PurePosixPath(urlparse(p['url']).path).suffix.lower() in _PAQUETES

    # Usuario (09-12): el destino puede ser una unidad en la nube cuyo espacio libre no dice Windows; --libre-gb es el
    # que informa el proveedor, y la descarga deja siempre 10 GB libres.
    presupuesto = int((a.libre_gb - 10) * 2 ** 30) if a.libre_gb is not None else 2 ** 62
    completos = set(a.completo.split(',')) if a.completo else set()
    publicados, fuera = cg.priorizar([p for p in todos if p['clase'] in completos], presupuesto, excluir=excluir)
    usado = sum(p.get('tamano') or 0 for p in publicados)
    tope = min(int(a.tope_gb * 2 ** 30) if a.tope_gb is not None else 2 ** 62, presupuesto - usado)
    resto, fuera_resto = cg.priorizar([p for p in todos if p['clase'] not in completos], tope, excluir=excluir)
    publicados, fuera = publicados + resto, fuera + fuera_resto
    ruta = None
    lista = leer_catalogo({'publicados': publicados})
    if a.siglas is not None:
        siglas = cg.leer_siglas(json.loads(a.siglas.read_text(encoding='utf-8')))

        def ruta(p) -> str:
            return cg.ruta_por_empresa(p, siglas)
        if a.primero:
            # Usuario (09-12): primero las empresas que pide la tesis, en su orden; las demás después.
            orden = {s.strip(): i for i, s in enumerate(a.primero.split(','))}
            lista.sort(key=lambda p: orden.get(ruta(p).split('/')[1], len(orden)))
    print(f'a bajar {len(publicados)} ({sum(p.get("tamano") or 0 for p in publicados) / 2 ** 30:.2f} GB), '
          f'fuera {len(fuera)}', flush=True)
    previo = sum(e['tamano'] for e in leer_indice(a.carpeta)['ficheros'].values())

    def agotado() -> bool:
        # El tamaño de lo que no se midió se sabe al bajarlo: se para antes de dejar menos de 10 GB libres.
        return sum(e['tamano'] for e in leer_indice(a.carpeta)['ficheros'].values()) - previo > presupuesto

    informe = descargar(lista, a.carpeta, obtener=cg.obtener_oficial, ruta=ruta, cancelado=agotado)
    informe['resumen'] = resumen(leer_indice(a.carpeta))
    informe['sin_bajar'] = {'ficheros': len(fuera), 'bytes': sum(p.get('tamano') or 0 for p in fuera),
                            'por_clase': dict(sorted(Counter(p['clase'] for p in fuera).items())),
                            'urls': [p['url'] for p in fuera]}
    informe['faltan'] = faltan(leer_catalogo(datos), leer_indice(a.carpeta))
    if a.output_json:
        _escribir(a.output_json, informe)
    print(f"bajados {len(informe['bajados'])}, ya estaban {len(informe['ya_estaban'])}, adoptados "
          f"{len(informe['adoptados'])}, repetidos "
          f"{len(informe['repetidos'])}, fallidos {len(informe['fallidos'])}, sin bajar {len(fuera)} "
          f"({informe['sin_bajar']['bytes'] / 2 ** 30:.2f} GB)")
    return 2 if informe['fallidos'] else 0


if __name__ == '__main__':
    raise SystemExit(main())

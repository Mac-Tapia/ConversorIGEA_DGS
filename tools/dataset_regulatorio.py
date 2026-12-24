#!/usr/bin/env python
"""Construye el dataset regulatorio de todas las distribuidoras desde los informes de supervisión del PIT (116 T8).

    python tools/dataset_regulatorio.py [--informes CARPETA] [--expedientes TRABAJO --corpus CORPUS]
                                        [--destino CARPETA_NUEVA] [--prueba EMPRESA ...]
                                        [--alias NOMBRE=CANONICO ...] [--output-json INFORME.json]
                                        [--elementos ELEMENTOS.json] [--sanciones SANCIONES.json]

``--informes``: carpeta con los PDF mensuales de la supervisión del PIT (fuera de git). ``--prueba``: las empresas que
solo examinan (116:RF-19). ``--destino`` se entrega a Colab: lleva seudónimos, nunca nombres. El informe local
(``--output-json``) dice lo que se leyó y, con su texto original, las líneas que no se pudieron leer.

``--elementos`` y ``--sanciones`` (116:RF-18): listas JSON, fuera de git, con un registro por elemento (empresa, área,
periodo, elemento, módulo, año previsto, año real, estado, corte) y por sanción (empresa, periodo, elemento si lo nombra,
multa en UIT, año); salen por elemento con seudónimos en la empresa, el área y el código.

``--expedientes`` (116:RF-31 a RF-42): la carpeta de trabajo que dejó ``tools/expedientes_corpus.py``; sus obras por
entregable, los documentos para el RAG y la estructura de cada expediente entran en el dataset, y si algún fichero del
corpus quedó sin registro no se construye (RF-38). Con ``--corpus``, el índice marca lo extraído con la huella del
dataset (RF-35). Sin ``--destino``, el dataset va junto a los anteriores o a la carpeta de datos del conversor (RF-37).

``--base`` (116:RF-43 a RF-53; lo que se hace si no se da ``--destino``): la base viva ``dataset_regulatorio.sqlite`` de
esa carpeta se actualiza en una transacción (lo nuevo entra, lo cambiado se actualiza, nada se borra), pasa la etapa de
calidad (lo que no, a cuarentena) y exporta su versión ``dataset_regulatorio_v<NNNN>_<fecha>/`` con Parquet, CSV, JSONL
y ``calidad.xlsx``. ``--espacios``: los estudios de la web entran con origen «conversor» (RF-47).

``--historia`` (116:RF-62 a RF-64): la carpeta que dejó ``tools/historia_pit.py``; sus alternativas y observaciones entran
como tablas. Sola, actualiza esas dos y deja las demás de la base como están.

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
    ap.add_argument('--informes', type=Path, help='carpeta con los PDF de la supervisión del PIT')
    ap.add_argument('--destino', type=Path,
                    help='carpeta nueva del dataset (con seudónimos); por defecto, junto a los anteriores (116:RF-37)')
    ap.add_argument('--expedientes', type=Path,
                    help='carpeta de trabajo de tools/expedientes_corpus.py: obras, documentos y estructuras (116:RF-34)')
    ap.add_argument('--historia', type=Path,
                    help='carpeta de tools/historia_pit.py: alternativas y observaciones de los planes anteriores (116:RF-62)')
    ap.add_argument('--corpus', type=Path, help='carpeta del corpus: marca en su índice lo extraído (116:RF-35)')
    ap.add_argument('--base', type=Path,
                    help='carpeta de la base viva dataset_regulatorio.sqlite: la actualiza y exporta su versión (116:RF-43)')
    ap.add_argument('--espacios', type=Path,
                    help='carpeta de los espacios de la web: sus estudios entran con origen «conversor» (116:RF-47)')
    ap.add_argument('--empresa-propia', default='',
                    help='la empresa de los estudios de la web (por defecto, la del perfil de empresa)')
    ap.add_argument('--prueba', nargs='*', default=[], help='empresas que solo examinan, fuera del entrenamiento')
    ap.add_argument('--periodo-prueba', nargs='*', default=[],
                    help='periodos (p. ej. 2025-2029) que solo examinan, de todas las empresas por igual; todo lo '
                         'anterior entrena (116:RF-60; con él, --prueba no cuenta)')
    ap.add_argument('--alias', nargs='*', default=[], help='NOMBRE=CANONICO: dos escrituras de una misma empresa')
    ap.add_argument('--siglas', type=Path,
                    help='siglas.json del corpus regulatorio: une las escrituras de cada empresa y da «prueba» (116:RF-28)')
    ap.add_argument('--elementos', type=Path, help='lista JSON de registros por elemento del PIT')
    ap.add_argument('--sanciones', type=Path, help='lista JSON de las sanciones con su multa en UIT')
    ap.add_argument('--output-json', type=Path, help='informe local con lo leído y lo descartado')
    return ap.parse_args(argv)


def _empresa_del_perfil() -> str:
    from convertersmartgrid.dominio.perfil_empresa import ruta_perfil_activo
    try:
        perfil = json.loads(ruta_perfil_activo().read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return ''
    return str(perfil.get('sigla') or perfil.get('empresa') or perfil.get('nombre') or '').strip()


def _episodios_de_la_web(espacios: Path, empresa: str, sal: bytes, prueba, periodos_prueba=()) -> tuple[list, list]:
    """116:RF-54, RF-55: los estudios de los espacios, sus variantes medidas, sus correcciones de convergencia y los
    trabajos terminados de la web, como episodios del conversor; el mismo registro leído dos veces, una vez."""
    import hashlib

    from convertersmartgrid.adaptadores.estudios_elaborados import estudios_de
    from convertersmartgrid.aplicacion import dataset_regulatorio as dr
    from convertersmartgrid.dominio import episodios_conversor as ec
    from convertersmartgrid.dominio.runtime_paths import junto_a_espacios
    emp = dr.seudonimo(dr.clave_empresa(empresa), sal)
    particion = dr.particion_de(dr.clave_empresa(empresa), prueba={dr.clave_empresa(p) for p in prueba}, sal=sal,
                                periodos_prueba=periodos_prueba)

    def alias(texto: str) -> str:
        return 'N_' + hashlib.sha256(sal + texto.encode('utf-8')).hexdigest()[:10]

    episodios, pasos, malos = [], [], 0
    fuentes = [(ec.episodio_de_estudio, r) for r in estudios_de(espacios)]
    for ruta in sorted(espacios.rglob('variantes_medidas.jsonl')):
        fuentes += [(ec.episodio_de_variante, json.loads(l)) for l in ruta.read_text(encoding='utf-8').splitlines()
                    if l.strip()]
    for ruta in sorted(espacios.rglob('correcciones_convergencia.jsonl')):
        fuentes += [(ec.episodio_de_correccion, json.loads(l)) for l in ruta.read_text(encoding='utf-8').splitlines()
                    if l.strip()]
    trabajos = junto_a_espacios(espacios, '_trabajos') / 'terminados.jsonl'
    if trabajos.is_file():
        fuentes += [(ec.episodio_de_trabajo, json.loads(l)) for l in trabajos.read_text(encoding='utf-8').splitlines()
                    if l.strip()]
    vistos: set[str] = set()
    for hacer, registro in fuentes:
        try:
            e, p = hacer(registro, empresa=emp, particion=particion, alias=alias)
        except ec.EpisodioError:
            malos += 1
            continue
        if e['episodio'] in vistos:
            continue
        vistos.add(e['episodio'])
        episodios.append(e)
        pasos.append(p)
    if malos:
        print(f'Aviso: {malos} registros de la web sin lo mínimo para un episodio.', file=sys.stderr)
    return episodios, pasos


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
    if not a.informes and not a.expedientes and not a.historia:
        print('Diga --informes, --expedientes, --historia o varios.', file=sys.stderr)
        return 1
    # 116:RF-43: sin --destino (una carpeta suelta, como antes), la base viva: la de --base o la carpeta del dataset.
    raiz_base = None if a.destino and not a.base else (a.base or dr.destino_nuevo().parent)     # 116:RF-37
    destino = a.destino
    pdfs = sorted(a.informes.rglob('*.pdf')) if a.informes else []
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
    lecturas, problemas = [], []
    try:
        registros = {campo: json.loads(ruta.read_text(encoding='utf-8')) if ruta else []
                     for campo, ruta in (('elementos', a.elementos), ('sanciones', a.sanciones))}
        expedientes = None
        if a.expedientes:
            # 116:RF-32 a RF-42: las lecturas de cada fichero del corpus; sin todas, la cobertura no deja construir.
            from convertersmartgrid.adaptadores import lector_corpus as lc
            from convertersmartgrid.aplicacion import expedientes_corpus as ec
            lecturas, esperados = lc.cargar_lecturas(a.expedientes)
            cob = ec.cobertura(lecturas, esperados)
            if a.siglas:
                # Cada razón social de las siglas pasa a su sigla: así su nombre en el texto de un documento sale con
                # el seudónimo de su empresa (116:RF-40), no solo el nombre de su carpeta.
                nombres = {str(l['fuente'].get('empresa') or '') for l in lecturas}
                nombres |= {n for aliases, _s in siglas for n in aliases}
                alias = {**dr.alias_de_siglas(nombres, lambda n: cg._sigla(n, siglas)), **alias}
            expedientes = {**ec.tablas_de_expedientes(lecturas, sal=sal_colab(), canon=alias, prueba=prueba,
                                                     periodos_prueba=a.periodo_prueba),
                           'cobertura': cob}
            problemas = [p for l in lecturas for p in l.get('problemas') or ()]
        dataset = dr.construir(informes, sal=sal_colab(), prueba=prueba, alias=alias, expedientes=expedientes,
                               periodos_prueba=a.periodo_prueba, **registros)
        if a.historia:
            from convertersmartgrid.aplicacion import historia_regulatoria as hr
            if a.siglas:
                historia = hr.leer_historia(a.historia)
                nombres = {str(r.get('empresa') or '') for t in historia.values() for f in t.values() for r in f}
                alias = {**dr.alias_de_siglas(nombres, lambda n: cg._sigla(n, siglas)), **alias}
            h = hr.tablas_de_historia(hr.leer_historia(a.historia), sal=sal_colab(), canon=alias, prueba=prueba,
                                      periodos_prueba=a.periodo_prueba)
            dataset.update(h['tablas'])
            dataset['resumen']['historia'] = {**{t: len(f) for t, f in h['tablas'].items()},
                                              'descartadas': len(h['descartadas'])}
            if raiz_base is not None and not a.informes and not a.expedientes:
                # 116:RF-64: una tabla presente y vacía da de baja lo que hay en la base; lo que no se leyó no se toca.
                for t in ('cumplimiento', 'frenaje', *(x for x in ('elementos', 'sanciones') if not registros[x])):
                    dataset.pop(t, None)
        origenes = ['regulador']
        episodios_web: tuple[list, list] = ([], [])
        if a.espacios:
            # 116:RF-47: los estudios que el conversor elaboró desde la web, con su marca.
            from convertersmartgrid.adaptadores.estudios_elaborados import estudios_de
            empresa = a.empresa_propia or _empresa_del_perfil()
            if empresa:
                dataset['documentos'] = [*(dataset.get('documentos') or ()), *dr.documentos_de_estudios(
                    estudios_de(a.espacios), empresa=empresa, sal=sal_colab(), prueba=prueba,
                    periodos_prueba=a.periodo_prueba)]
                origenes.append('conversor')
                # 116:RF-54 a RF-56: los estudios y las variantes medidas de la web como episodios con la tupla del
                # conversor (114:RF-150), con seudónimo en todo texto que no sea una categoría.
                episodios_web = _episodios_de_la_web(a.espacios, empresa, sal_colab(), prueba, a.periodo_prueba)
            else:
                print('Aviso: sin --empresa-propia ni perfil de empresa, los estudios de la web no entran.',
                      file=sys.stderr)
        if any(dataset.get(t) for t in dr.TABLAS_EXPEDIENTES):
            # 116:RF-53: las carteras de obras como episodios de decisión con la tupla del coordinador (114:RF-124).
            from convertersmartgrid.adaptadores.episodios_regulatorios import episodios_de_obras
            dataset['episodios'], dataset['pasos'] = episodios_de_obras(dataset)
        if episodios_web[0]:
            dataset['episodios'] = [*(dataset.get('episodios') or ()), *episodios_web[0]]
            dataset['pasos'] = [*(dataset.get('pasos') or ()), *episodios_web[1]]
        if raiz_base is not None:
            manifiesto = dr.escribir_version(dataset, raiz_base, origenes=origenes)
            destino = Path(manifiesto['carpeta'])
        else:
            manifiesto = dr.escribir(dataset, destino)
        dr.verificar(destino)
    except (OSError, ValueError) as exc:
        print(f'No se construyó el dataset: {exc}', file=sys.stderr)
        return 1
    if a.corpus and lecturas:
        # 116:RF-35: con el dataset escrito y verificado, el índice marca lo extraído con su huella.
        print(f"Marcados como extraídos: {lc.marcar(a.corpus, lecturas, manifiesto['sha256'])}")
    informe = {'destino': str(destino), 'pdfs': len(pdfs), **manifiesto,
               'expedientes_problemas': problemas,                                              # 116:RF-33
               'descartados_expedientes': dataset.get('descartados_expedientes') or [],
               'por_informe': [{'informe': i.nombre, 'periodo': i.periodo, 'corte': i.corte, 'filas': len(i.filas),
                                'frenaje': len(i.frenaje), 'descartadas': len(i.descartadas)} for i in informes],
               'descartadas': dataset['descartadas'], 'descartados_elementos': dataset['descartados_elementos']}
    if a.output_json:
        from convertersmartgrid.dominio.util import publicar_duradero
        publicar_duradero(a.output_json, json.dumps(informe, ensure_ascii=False, indent=2, default=str))
    print(json.dumps(manifiesto['resumen'], ensure_ascii=False, indent=2))
    calidad = manifiesto.get(dr.CALIDAD) or {}
    if calidad:
        vb = manifiesto['version_base']
        print(f"Versión {manifiesto['version']} de la base: {vb['nuevas']} filas nuevas, {vb['cambiadas']} cambiadas, "
              f"{vb['bajas']} de baja; calidad {calidad['puerta']}"
              + (': ' + '; '.join(calidad['motivos']) if calidad['motivos'] else ''))
    if not (manifiesto['resumen'].get('empresas_por_particion') or {}).get('prueba'):
        # 116:RF-30: sin una empresa de prueba nada mide lo aprendido con una empresa que el modelo no vio.
        print('Aviso: ninguna empresa en la partición de prueba; dé --prueba o «prueba» en las siglas.', file=sys.stderr)
    return 0 if any(dataset.get(t) for t in ('cumplimiento', 'elementos', *dr.TABLAS_EXPEDIENTES, *dr.TABLAS_HISTORIA)) else 2


if __name__ == '__main__':
    raise SystemExit(main())

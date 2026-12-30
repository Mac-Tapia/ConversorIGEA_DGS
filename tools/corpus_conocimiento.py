#!/usr/bin/env python
"""El corpus de conocimiento del asistente para la H100 de Colab: normas y estudios elaborados (spec 072, RF-89 a RF-101).

Usuario, 2026-12-06: «el RAG va a entrenar con la biblioteca de normas, CAPEX, SICODI, con PIT ya elaborado, con PIDE
ya elaborado, con las obras ya propuestas, con todo eso ya entrenar» y «debe conocer toda la metodología y normas de
PIDE, PIT, VAD y VNR». Este guion junta la biblioteca normativa entera y los estudios que la web ya elaboró en sus
espacios, los limpia, los tokeniza con el tokenizador de la base fijada, los parte y deja:

* ``<destino>/colab``: entrenamiento y validación con seudónimos, su manifiesto y el informe de calidad (lo que sale a
  Colab con la familia ``asistente_conocimiento``);
* ``<destino>/local``: la prueba y el examen de la metodología, que no salen del equipo.

Sin una de las siete fuentes (normas, capex, sicodi, pit, pide, obras, modulos_pit) o sin una de las cuatro normas
(PIDE, PIT, VAD, VNR) no deja nada y dice cuál falta (código 1). Con los mismos datos no reescribe nada.

Uso:
    python tools/corpus_conocimiento.py construir --destino <carpeta> [--espacios <carpeta>] [--fecha AAAA-MM-DD]
        [--output-json <json>]
    python tools/corpus_conocimiento.py indexar [--espacios <carpeta>]
    python tools/corpus_conocimiento.py examinar --dataset <carpeta> --salida <json> (--respuestas <json> |
        --modelo-ollama <modelo>)

``--espacios`` es la carpeta de los espacios de la web (por defecto, la de ``CSG_WEB_DATA`` o la de ejecución).
``--antecedentes`` es la configuración local de antecedentes de la spec 116 (por defecto, ``CSG_ANTECEDENTES``; fuera
de git): sus PIDE, SICODI y VNR elaborados entran como forma, nunca como cifras de nuestra red (072:RF-19, RF-102). El
PIT aprobado y los módulos que corrige salen de la biblioteca normativa (RF-103).
``construir`` deja también la instantánea de los estudios del índice del asistente, y con ``--output-json`` lo que
imprime (lo lee la web). ``indexar`` deja solo la instantánea de los estudios que lee el índice del asistente (077), en local y sin seudónimos.
``examinar`` es la puerta local (072:RF-97): pregunta qué norma y qué numeral fijan cada regla y aprueba con el 80 % de
citas correctas; ``--respuestas`` es una lista JSON con una respuesta por pregunta, en su orden. Códigos: 0 aprobado,
1 rechazado o corpus que no sale, 2 error.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
if str(REPO / 'src') not in sys.path:
    sys.path.insert(0, str(REPO / 'src'))


def _antecedentes(args) -> tuple[list, list[str]]:
    from convertersmartgrid.adaptadores.estudios_elaborados import estudios_de_antecedentes
    from convertersmartgrid.aplicacion.antecedentes import ruta_configuracion
    ruta = getattr(args, 'antecedentes', None) or ruta_configuracion()
    if not ruta:
        return [], ['sin configuración de antecedentes (ni variable, ni perfil de empresa, ni carpeta de datos)']
    return estudios_de_antecedentes(ruta)


def _espacios(args) -> Path:
    from convertersmartgrid.dominio.runtime_paths import raiz_datos_web
    return Path(args.espacios) if args.espacios else raiz_datos_web()


def _informe(args, datos: dict) -> None:
    print(json.dumps(datos, ensure_ascii=False))
    if getattr(args, 'output_json', None):
        args.output_json.parent.mkdir(parents=True, exist_ok=True)
        args.output_json.write_text(json.dumps(datos, ensure_ascii=False, indent=1), encoding='utf-8')


def _regulatorio(args) -> tuple[dict | None, dict]:
    """113:RF-134: los factores de frenaje del dataset regulatorio vigente (``--regulatorio`` o el que encuentra
    ``dataset_regulatorio.vigente``), por partición, y lo que se dice de ellos en el informe."""
    from convertersmartgrid.aplicacion import dataset_regulatorio as dr
    carpeta = getattr(args, 'regulatorio', None) or dr.vigente()
    if carpeta is None:
        return None, {'incluido': False, 'motivo': 'no hay dataset regulatorio en este equipo'}
    try:
        datos = dr.leer(carpeta, para_colab=True)
        fuera = dr.frenaje_admitido(dr.verificar(carpeta))
    except dr.DatasetRegulatorioError as exc:
        return None, {'incluido': False, 'motivo': str(exc)}
    frenaje = datos['frenaje']
    # 116:RF-40: las páginas y hojas de los expedientes del corpus, ya con seudónimos en su texto.
    documentos = datos.get('documentos') or {}
    # 116:RF-66: lo observado y las alternativas de los planes anteriores, sin texto y con seudónimos.
    historia = {t: datos.get(t) or {} for t in dr.TABLAS_HISTORIA}
    filas_historia = {t: {p: len(v) for p, v in por.items()} for t, por in historia.items()}
    if fuera:
        # 113:RF-136: el corpus sale a Colab; un frenaje con nombres reales en su texto no entra.
        return {'documentos': documentos, 'historia': historia}, {'incluido': False, 'motivo': fuera, 'historia': filas_historia}
    return {'frenaje': frenaje, 'documentos': documentos, 'historia': historia}, {
        'incluido': True, 'factores': {p: len(v) for p, v in frenaje.items()},
        'empresas': {p: len({f['empresa'] for f in v}) for p, v in frenaje.items()},
        'documentos': {p: len(v) for p, v in documentos.items()}, 'historia': filas_historia}


def _construir(args) -> int:
    from convertersmartgrid.adaptadores.estudios_elaborados import estudios_de, recuento
    from convertersmartgrid.aplicacion.asistente import corpus_conocimiento as cc
    from convertersmartgrid.aplicacion.asistente.corpus_normativo import huella as huella_biblioteca
    from convertersmartgrid.aplicacion.biblioteca_normativa import cargar_biblioteca
    from convertersmartgrid.aplicacion.entrenamiento_remoto import sal_colab
    propios = estudios_de(_espacios(args))
    previos, avisos = _antecedentes(args)
    estudios = propios + previos
    por_fuente = {'espacios': recuento(propios), 'antecedentes': recuento(previos)}
    del_dataset, regulatorio = _regulatorio(args)
    supervision = (del_dataset or {}).get('frenaje')
    documentos = (del_dataset or {}).get('documentos')
    print(json.dumps({'estudios_por_fuente': por_fuente, 'avisos_de_lectura': avisos, 'regulatorio': regulatorio},
                     ensure_ascii=False))
    cc.guardar_instantanea(estudios)        # 072:RF-100: el índice local, con lo mismo que entrena
    tok, ficha = cc.tokenizador_base()
    try:
        m = cc.construir_corpus(args.destino, registro=cargar_biblioteca(args.fecha, raiz=REPO), estudios=estudios,
                                sal=sal_colab(), tokenizador=tok, ficha_tokenizador=ficha, fecha=args.fecha,
                                huella_biblioteca=huella_biblioteca(REPO), supervision=supervision,
                                documentos=documentos, historia=(del_dataset or {}).get('historia'))
    except cc.CorpusConocimientoError as exc:
        _informe(args, {'sale': False, 'motivo': str(exc), 'faltan': exc.faltan, 'motivos': exc.motivos,
                        'estudios_por_fuente': por_fuente, 'avisos_de_lectura': avisos, 'regulatorio': regulatorio})
        return 1
    _informe(args, {'sale': True, 'estudios_por_fuente': por_fuente, 'avisos_de_lectura': avisos,
                    'regulatorio': {**regulatorio, 'en_el_corpus': m.get('por_fuente_opcional')},
                    **{k: m[k] for k in ('regenerado', 'dataset_hash', 'por_particion', 'por_fuente', 'por_norma',
                                         'por_fuente_y_uso',
                                         'normas_por_entregable', 'limpieza', 'cortes', 'examen')}})
    return 0


def _indexar(args) -> int:
    from convertersmartgrid.adaptadores.estudios_elaborados import estudios_de
    from convertersmartgrid.aplicacion.asistente import corpus_conocimiento as cc
    print(json.dumps(cc.guardar_instantanea(estudios_de(_espacios(args)) + _antecedentes(args)[0]), ensure_ascii=False))
    return 0


def _examinar(args) -> int:
    from convertersmartgrid.aplicacion.asistente import corpus_conocimiento as cc
    examen = cc.leer_examen(args.dataset)
    if args.respuestas:
        salidas = json.loads(Path(args.respuestas).read_text(encoding='utf-8'))
    else:
        from convertersmartgrid.aplicacion.asistente.ollama import ClienteOllama
        cliente = ClienteOllama(modelo=args.modelo_ollama, tiempo_max_s=300.0)
        salidas = [cliente.redactar(cc.SISTEMA, q['pregunta'], temperatura=0.0, max_nuevos=512) or ''
                   for q in examen]
    informe = cc.examinar_respuestas(examen, salidas)
    args.salida.parent.mkdir(parents=True, exist_ok=True)
    args.salida.write_text(json.dumps(informe, ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps({k: informe[k] for k in ('preguntas', 'acierto_cita', 'umbral', 'aprobado', 'por_norma')},
                     ensure_ascii=False))
    return 0 if informe['aprobado'] else 1


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest='accion', required=True)
    a = sub.add_parser('construir', help='el corpus entero: colab/ y local/ (072:RF-89 a RF-99)')
    a.add_argument('--destino', type=Path, required=True)
    a.add_argument('--espacios', type=Path)
    a.add_argument('--fecha', help='fecha de vigencia de la metodología (AAAA-MM-DD); por defecto, hoy')
    a.add_argument('--output-json', type=Path, help='lo que imprime, también en este JSON')
    a.add_argument('--antecedentes', type=Path, help='configuración local de antecedentes (por defecto, CSG_ANTECEDENTES, el perfil o los datos)')
    a.add_argument('--regulatorio', type=Path,
                   help='carpeta del dataset regulatorio (por defecto, el vigente de CSG_DATASET_REGULATORIO o '
                        'CSG_FUENTES_NORMATIVAS)')
    a = sub.add_parser('indexar', help='la instantánea de los estudios para el índice del asistente (072:RF-100)')
    a.add_argument('--espacios', type=Path)
    a.add_argument('--antecedentes', type=Path, help='configuración local de antecedentes (por defecto, CSG_ANTECEDENTES, el perfil o los datos)')
    a = sub.add_parser('examinar', help='la puerta local del examen de la metodología (072:RF-97)')
    a.add_argument('--dataset', type=Path, required=True, help='la carpeta que dejó «construir»')
    a.add_argument('--salida', type=Path, required=True, help='el JSON del informe del examen')
    g = a.add_mutually_exclusive_group(required=True)
    g.add_argument('--respuestas', type=Path, help='lista JSON con una respuesta por pregunta')
    g.add_argument('--modelo-ollama', help='modelo publicado en Ollama que responde el examen')
    args = p.parse_args(argv)
    try:
        return {'construir': _construir, 'indexar': _indexar, 'examinar': _examinar}[args.accion](args)
    except Exception as exc:  # noqa: BLE001 - el código 2 es el error, con su motivo
        # 072:RF-189 (21-12): el error iba solo a la consola y la web, que lee ``--output-json``, decía «no sale: None».
        _informe(args, {'error': f'{type(exc).__name__}: {exc}'})
        return 2


if __name__ == '__main__':
    sys.exit(main())

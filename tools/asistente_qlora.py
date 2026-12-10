#!/usr/bin/env python
"""Ajuste generativo de un alumno NF4 fijado; conserva candidato sin activarlo (043/047).

Uso: python tools/asistente_qlora.py --help
El corpus de redacción del PIDE sellado (072:RF-50, RF-51) se audita con lo suyo y entrena con su propio prompt.
`evaluar` examina el modelo de redacción en las particiones selladas de selección y prueba frente a la base NF4 y decide
aprobado o rechazado (072:RF-53 a RF-57): 0 aprobado, 1 rechazado, 2 error; no promueve ni activa nada.
`preparar-colab` deja, desde un corpus de redacción sellado, la carpeta que sale a Colab: solo entrenamiento y selección,
sin rutas ni custodia (113:RF-53, RF-54); `entrenar` la acepta en Colab (RF-55) y `evaluar`, aquí con el sellado,
comprueba que el candidato salió de esa exportación (RF-56).
`entrenar` acepta también el corpus de conocimiento (normas y estudios, 072:RF-101) con su lector, su perfil de
8.192 tokens y hasta tres épocas; ese se examina con `tools/corpus_conocimiento.py examinar`.
"""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import sys

REPO=Path(__file__).resolve().parents[1]
if str(REPO/'src') not in sys.path:sys.path.insert(0,str(REPO/'src'))


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest='accion',required=True)
    a=sub.add_parser('entrenar')
    a.add_argument('--dataset',type=Path,required=True)
    a.add_argument('--salida',type=Path,required=True)
    a.add_argument('--modelo')
    a.add_argument('--revision')
    a.add_argument('--epocas',type=int,default=1)
    a.add_argument('--semilla',type=int,default=11)
    # 047:RF-59: el corpus de órdenes solo se ajusta con la decisión de decidir_ajuste («necesaria») o con un
    # experimento autorizado por su id (plan de la 047, T7); la decisión real del 2026-11-03 es «bloqueada».
    a.add_argument('--decision',type=Path,help='JSON de decidir_ajuste/decidir_aceptacion (047:RF-59)')
    a.add_argument('--experimento-autorizado',help='Id del experimento autorizado en el plan (p. ej. 047-T7)')
    a.add_argument('--descargar-base',action='store_true',
                   help='baja antes la base NF4 fijada si no está en la caché (Colab, 113:RF-85); luego entrena sin red')
    a.add_argument('--reanudar',type=Path,help='punto de control (progreso_NNNNNN) desde el que se retoma su época; '
                   'entrenar_epoca verifica que sean los mismos datos, base y configuración (047:RF-84)')
    a=sub.add_parser('preparar-colab',help='la exportación para Colab de un corpus de redacción sellado (113:RF-53) '
                     'o del corpus v7 de órdenes sellado (113:RF-145)')
    a.add_argument('--dataset',type=Path,required=True,help='corpus de redacción o v7 de órdenes, sellado')
    a.add_argument('--destino',type=Path,required=True,help='carpeta nueva que sale a Colab')
    a=sub.add_parser('preflight')
    a.add_argument('--dataset',type=Path,required=True)
    a.add_argument('--salida',type=Path,required=True)
    a=sub.add_parser('evaluar',help='puertas del modelo de redacción del PIDE')
    a.add_argument('--dataset',type=Path,required=True,help='corpus de redacción sellado con el que se entrenó')
    a.add_argument('--salida',type=Path,required=True)
    a.add_argument('--adaptador',type=Path,help='carpeta adaptador del checkpoint final: mide la pérdida (y redacta '
                   'si no hay --modelo-ollama)')
    a.add_argument('--modelo-ollama',help='modelo publicado en Ollama que redacta las salidas que se revisan')
    a.add_argument('--catalogo',type=Path,help='JSON de nombres con el que se selló el corpus')
    a.add_argument('--informe-ordenes',type=Path,help='resultado.json de llm_destilar.py evaluar --parte prueba del '
                   'candidato, solo si se quiere usar también como intérprete de órdenes')
    a.add_argument('--informe-ordenes-en-uso',type=Path,help='el mismo informe del intérprete en uso')
    a.add_argument('--semilla',type=int,default=11)
    args=p.parse_args(argv)
    if args.accion=='preparar-colab':
        return _preparar_colab(args)
    from convertersmartgrid.aplicacion.trabajadores_ml import escribir_informe,fallo,turno_gpu
    reporte=args.salida/'training_manifest.json'
    if args.salida.exists() and (not args.salida.is_dir() or any(args.salida.iterdir())):
        print(json.dumps({'error':'salida existente conservada'}));return 2
    args.salida.mkdir(parents=True,exist_ok=True)
    try:
        from convertersmartgrid.aplicacion.asistente.llm_destilacion import auditar_fuentes_corpus,entrenar_epoca,ficha_base
        from convertersmartgrid.aplicacion.asistente.corpus_redaccion import (TIPO_CORPUS,TIPO_EXPORTACION_COLAB,
            auditar_corpus_redaccion,auditar_exportacion_colab,leer_particion_exportada,leer_particion_redaccion,
            tipo_corpus)
        # 072:RF-51: el lector de cada tipo de corpus; sin tipo, el de órdenes de siempre. 113:RF-55: la exportación
        # para Colab, con el suyo.
        from convertersmartgrid.aplicacion.asistente import corpus_conocimiento
        redaccion=(TIPO_CORPUS,TIPO_EXPORTACION_COLAB,corpus_conocimiento.TIPO_CORPUS)
        lectores=({TIPO_EXPORTACION_COLAB:leer_particion_exportada} if tipo_corpus(args.dataset)==TIPO_EXPORTACION_COLAB
                  else {TIPO_CORPUS:leer_particion_redaccion})
        # 072:RF-101: el corpus de conocimiento (normas y estudios), con su lector, que comprueba sus huellas.
        if tipo_corpus(args.dataset)==corpus_conocimiento.TIPO_CORPUS:
            lectores={corpus_conocimiento.TIPO_CORPUS:corpus_conocimiento.leer_particion}
        # 113:RF-146: la exportación para Colab del corpus v7 de órdenes, con su lector; el ajuste de órdenes sigue
        # pidiendo la decisión «necesaria» o el experimento autorizado (047:RF-59).
        from convertersmartgrid.aplicacion.asistente import corpus_contrato_llm as v7
        if tipo_corpus(args.dataset)==v7.TIPO_EXPORTACION_V7:
            lectores={v7.TIPO_EXPORTACION_V7:v7.leer_particion_exportada_v7}
        epocas_max=3 if tipo_corpus(args.dataset)==corpus_conocimiento.TIPO_CORPUS else 2
        if not args.dataset.is_dir():raise ValueError('no existe el corpus generativo sellado')
        if args.accion=='evaluar':
            reporte=args.salida/'evaluacion_redaccion.json'
            if tipo_corpus(args.dataset)==TIPO_EXPORTACION_COLAB:
                # 113:RF-56: la puerta se examina con lo sellado, que trae la prueba y la calibración.
                raise ValueError('evaluar examina con el corpus sellado del equipo, no con la exportación para Colab')
            if tipo_corpus(args.dataset)!=TIPO_CORPUS:
                raise ValueError('evaluar examina el corpus de redacción del PIDE; el de órdenes se examina con '
                                 'llm_destilar.py evaluar')
        if tipo_corpus(args.dataset)==corpus_conocimiento.TIPO_CORPUS:
            if args.accion=='evaluar':
                raise ValueError('el corpus de conocimiento se examina con tools/corpus_conocimiento.py examinar')
            # 072:RF-93, RF-99: las siete fuentes, las cuatro normas y el informe de calidad, también en Colab.
            auditoria=corpus_conocimiento.auditar_para_colab(args.dataset)
        elif tipo_corpus(args.dataset)==TIPO_CORPUS:
            # 072:RF-50: el corpus de redacción del PIDE tiene su auditoría; entrenar_epoca usa su prompt sellado.
            auditoria=auditar_corpus_redaccion(args.dataset)
        elif tipo_corpus(args.dataset)==TIPO_EXPORTACION_COLAB:
            # 113:RF-55: en Colab, sus huellas y su anonimato; la custodia se queda en el equipo (RF-56).
            auditoria=auditar_exportacion_colab(args.dataset)
        elif tipo_corpus(args.dataset)==v7.TIPO_EXPORTACION_V7:
            auditoria=v7.auditar_exportacion_v7(args.dataset)                       # 113:RF-146
        else:
            # 047:RF-69: el corpus v7 de órdenes se audita con su validador.
            from convertersmartgrid.aplicacion.asistente.corpus_contrato_llm import auditar_v7,es_v7
            auditoria=auditar_v7(args.dataset) if es_v7(args.dataset) else auditar_fuentes_corpus(args.dataset)
        base=ficha_base()
        if args.accion=='evaluar':
            reporte=args.salida/'evaluacion_redaccion.json'
            resultado=_evaluar(args,auditoria,turno_gpu)
            escribir_informe(reporte,resultado)
            print(json.dumps({k:resultado[k] for k in ('status','motivos','promovido','activado')},ensure_ascii=True))
            return 0 if resultado['aprobado'] else 1
        if args.accion=='preflight':
            resultado={'status':'RECHAZADO','reason':'preflight de datos; entrenamiento no solicitado',
                'training_completed':False,'promovido':False,'auditoria':auditoria,'base':base}
        else:
            if (args.modelo is not None and args.modelo!=base['id']) or (args.revision is not None and args.revision!=base['revision']):
                raise ValueError('modelo o revision distintos de la base NF4 fijada')
            if not 1<=args.epocas<=epocas_max or args.semilla<0:
                raise ValueError('presupuesto de 1 a %d epocas y semilla no negativa'%epocas_max)
            decision_ajuste=None
            if tipo_corpus(args.dataset) not in redaccion:
                if args.decision is not None:
                    decision_ajuste=json.loads(args.decision.read_text(encoding='utf-8'))
                d=(decision_ajuste or {}).get('decision')
                if d!='necesaria' and not args.experimento_autorizado:
                    raise ValueError('decidir_ajuste no dice «necesaria» (%s): el ajuste de órdenes pide esa decisión '
                                     'o --experimento-autorizado'%(d or 'sin decisión'))
            # 047:RF-84: una suspensión del equipo cortó 047 T7c a mitad de la época 1 (23-11); se retoma desde su
            # punto de control y no desde cero.
            checkpoints=[];desde=args.reanudar
            if getattr(args,'descargar_base',False):
                # 113:RF-85: en Colab la caché llega vacía: la base fijada se baja antes y se entrena sin red.
                from convertersmartgrid.aplicacion.asistente.llm_destilacion import asegurar_base
                asegurar_base()
            with turno_gpu('qlora-generativo'):
                for epoca in range(1,args.epocas+1):
                    estado=entrenar_epoca(args.dataset,args.salida/f'epoca_{epoca}',epoca=epoca,
                                         desde=desde,semilla=args.semilla,lectores=lectores)
                    desde=Path(estado['checkpoint']);checkpoints.append(estado)
            resultado={'status':'RECHAZADO','candidate_status':'CANDIDATO','entrenado':True,
                'training_completed':True,'promovido':False,'base':base,'auditoria':auditoria,
                'checkpoints':checkpoints,'gates':{'approved':False},
                'decision_ajuste':decision_ajuste,'experimento_autorizado':args.experimento_autorizado,
                'reanudado_desde':str(args.reanudar) if args.reanudar else None,
                'reason':'pesos conservados; faltan seleccion, recarga/exportacion y aceptacion independiente'}
        codigo=0
    except Exception as exc:
        resultado=fallo(exc);codigo=2
    escribir_informe(reporte,resultado)
    print(json.dumps({k:v for k,v in resultado.items() if k not in ('base','checkpoints','auditoria')},ensure_ascii=True))
    return codigo


def _evaluar(args,auditoria,turno_gpu):
    """Las puertas del modelo de redacción: pérdida frente a la base, salidas limpias e intérprete (072:RF-53 a RF-57)."""
    from convertersmartgrid.aplicacion.asistente.corpus_redaccion import (TIPO_CORPUS,PARTES_EVALUACION,DECODIFICACION,
        NO_REPETIR_NGRAMA,catalogo_sellado,decidir_redaccion,leer_particion_redaccion,puerta_interprete)
    from convertersmartgrid.aplicacion.asistente import llm_destilacion
    if args.adaptador is None and not args.modelo_ollama:
        raise ValueError('evaluar pide --adaptador, --modelo-ollama o los dos')
    if args.adaptador is not None and not (args.adaptador/'adapter_config.json').is_file():
        raise ValueError('el adaptador no es la carpeta adaptador de un checkpoint')
    catalogo=json.loads(args.catalogo.read_text(encoding='utf-8')) if args.catalogo else None
    catalogo=catalogo_sellado(args.dataset,catalogo)
    # 113:RF-56: el candidato vale si se entrenó con este sellado o con la exportación para Colab que sale de él.
    from convertersmartgrid.aplicacion.asistente.corpus_redaccion import huella_exportacion_colab
    exportacion=huella_exportacion_colab(args.dataset)
    sellado_hash=json.loads((args.dataset/'dataset_manifest.json').read_text(encoding='utf-8'))['dataset_hash']
    def leer(ruta):
        return json.loads(ruta.read_text(encoding='utf-8')) if ruta else None
    interprete=(puerta_interprete(leer(args.informe_ordenes),leer(args.informe_ordenes_en_uso))
                if args.informe_ordenes or args.informe_ordenes_en_uso else None)
    medida={};ollama=None;salidas={}
    with turno_gpu('evaluacion-redaccion-pide'):  # 071:RF-8: la medida y la redacción usan la GPU
        if args.adaptador is not None:
            medida=llm_destilacion.medir_redaccion(args.dataset,args.adaptador,
                lectores={TIPO_CORPUS:leer_particion_redaccion},partes=PARTES_EVALUACION,
                generar=not args.modelo_ollama,semilla=args.semilla,entrenado_con=(sellado_hash,exportacion),
                # 072:RF-59: la misma penalización de repeticiones que lleva el modelo publicado.
                muestreo={'temperature':DECODIFICACION['temperature'],'top_p':DECODIFICACION['top_p'],
                          'repetition_penalty':DECODIFICACION['repeat_penalty'],
                          'no_repeat_ngram_size':NO_REPETIR_NGRAMA})
            salidas=dict(medida.get('salidas') or {})
        if args.modelo_ollama:
            from convertersmartgrid.aplicacion.asistente.ollama import ClienteOllama
            cliente=ClienteOllama(modelo=args.modelo_ollama,tiempo_max_s=180,pensar=False)
            instalado=next((m for m in (cliente._pedir('/api/tags') or {}).get('models') or []
                            if m.get('name')==args.modelo_ollama),None)
            if instalado is None:raise ValueError('el modelo de Ollama no está instalado o Ollama no responde')
            ollama={'modelo':args.modelo_ollama,'digest':instalado.get('digest')}
            try:
                for parte in PARTES_EVALUACION:
                    registros,meta=leer_particion_redaccion(args.dataset,parte)
                    salidas[parte]=[cliente.redactar(meta['sistema'],r['texto'],semilla=args.semilla+i,
                                        temperatura=DECODIFICACION['temperature'],top_p=DECODIFICACION['top_p'],
                                        repeat_penalty=DECODIFICACION['repeat_penalty'],
                                        repeat_last_n=DECODIFICACION['repeat_last_n'])
                                    for i,r in enumerate(registros)]
            finally:
                cliente.liberar_gpu(solo_actual=True)
    resultado=decidir_redaccion(args.dataset,medida.get('perdidas') or {},salidas,catalogo=catalogo,
                                interprete=interprete)
    resultado.update(auditoria=auditoria,ollama=ollama,
                     medida={k:medida.get(k) for k in ('adaptador','checkpoint','base','device')} if medida else None,
                     redactado_por='ollama' if ollama else ('adaptador' if medida else None),
                     catalogo={'nombres':sum(len(v) for v in catalogo.values())},semilla=args.semilla,
                     exportacion_colab=exportacion,
                     entrenado_con={sellado_hash:'sellado',exportacion:'exportacion_colab'}.get(
                         (medida.get('checkpoint') or {}).get('dataset_hash')) if medida else None)
    return resultado


def _preparar_colab(args):
    """113:RF-53: la exportación para Colab; 0 si queda, 2 con el error. 113:RF-145: también la del corpus v7 de
    órdenes, que se reconoce por su esquema."""
    from convertersmartgrid.aplicacion.asistente.corpus_redaccion import exportar_para_colab
    from convertersmartgrid.aplicacion.asistente.corpus_contrato_llm import es_v7,exportar_para_colab_v7
    try:
        m=(exportar_para_colab_v7 if es_v7(args.dataset) else exportar_para_colab)(args.dataset,args.destino)
    except (OSError,ValueError) as exc:
        print(json.dumps({'error':str(exc)},ensure_ascii=False));return 2
    print(json.dumps({'para_colab':args.destino.name,'dataset_hash':m['dataset_hash'],
                      'por_particion':m['por_particion'],'sellado':m['sellado']['dataset_hash']},ensure_ascii=False))
    return 0


if __name__=='__main__':raise SystemExit(main())
